"""The dev-team conversational workflow.

The operator chats with this workflow in Vibe Work. It runs the team:

    researcher -> architect -> GATE 1 (plan approval)
    -> per task: issue -> coder -> reviewer -> tester -> GATE 2 (ship approval)
      -> merge -> next task
    -> auditor -> final report

Nothing is merged without the operator's explicit approval at GATE 2.
"""

import pydantic

import mistralai.workflows as workflows
import mistralai.workflows.plugins.mistralai as workflows_mistralai
from mistralai.workflows.plugins.mistralai.connectors import uses_connectors

from .github import (
    gh_comment_issue,
    gh_create_branch,
    gh_create_issue,
    gh_create_pr,
    gh_get_pr_checks,
    gh_get_pr_diff,
    gh_merge_pr,
    gh_push_files,
    gh_read_file,
    gh_search_code,
    gh_set_issue_status,
    github_connector,
)
from .parsing import agent_text, branch_for_task, extract_json_block, is_approval, parse_repo
from .roles import ARCHITECT, AUDITOR, CODER, MAX_TURNS, MODEL, RESEARCHER, REVIEWER, TESTER

GATE_SUGGESTIONS = ["Approve", "Revise"]
SHIP_SUGGESTIONS = ["Ship it", "Hold"]
MAX_REVISIONS = 5
MAX_FIX_ROUNDS = 3


class DevTeamInput(pydantic.BaseModel):
    """Input of one dev-team run."""

    brief: str = ""
    repo: str = "kanish-h-h/ascii-art-generator"


def _new_session() -> workflows_mistralai.RemoteSession:
    return workflows_mistralai.RemoteSession(stream=True)


def _build_agents(branch: str) -> dict[str, workflows_mistralai.Agent]:
    """The team's agents. Coders get their own branch name."""
    researcher = workflows_mistralai.Agent(
        model=MODEL,
        name="researcher",
        description="Researches the repository and the best approach for the brief",
        instructions=RESEARCHER,
        tools=[gh_read_file, gh_search_code],
    )
    architect = workflows_mistralai.Agent(
        model=MODEL,
        name="architect",
        description="Senior architect: writes the plan and the task breakdown",
        instructions=ARCHITECT,
        tools=[gh_read_file, gh_search_code],
    )
    coder = workflows_mistralai.Agent(
        model=MODEL,
        name="coder",
        description="Software engineer implementing one task on a branch and opening a PR",
        instructions=CODER.format(name="coder", branch=branch),
        tools=[gh_read_file, gh_create_branch, gh_push_files, gh_create_pr],
    )
    reviewer = workflows_mistralai.Agent(
        model=MODEL,
        name="reviewer",
        description="Senior reviewer judging a pull request",
        instructions=REVIEWER,
        tools=[gh_get_pr_diff, gh_read_file, gh_comment_issue],
    )
    tester = workflows_mistralai.Agent(
        model=MODEL,
        name="tester",
        description="Tester verifying a pull request against acceptance criteria",
        instructions=TESTER,
        tools=[gh_get_pr_diff, gh_get_pr_checks, gh_read_file, gh_comment_issue],
    )
    auditor = workflows_mistralai.Agent(
        model=MODEL,
        name="auditor",
        description="Auditor reviewing the merged codebase and filing a report issue",
        instructions=AUDITOR,
        tools=[gh_read_file, gh_search_code, gh_create_issue],
    )
    return {
        "researcher": researcher,
        "architect": architect,
        "coder": coder,
        "reviewer": reviewer,
        "tester": tester,
        "auditor": auditor,
    }


async def _run_agent(agent: workflows_mistralai.Agent, prompt: str) -> str:
    """Run one agent turn and return its final text."""
    outputs = await workflows_mistralai.Runner.run(
        agent=agent,
        inputs=prompt,
        session=_new_session(),
        max_turns=MAX_TURNS,
    )
    return agent_text(outputs)


@workflows.workflow.define(name="dev-team-lead", on_behalf_of=True)
@uses_connectors(github_connector)
class DevTeamLeadWorkflow(workflows.InteractiveWorkflow):
    @workflows.workflow.entrypoint
    async def run(self, input: DevTeamInput) -> workflows_mistralai.ChatAssistantWorkflowOutput:
        owner, repo = parse_repo(input.repo)
        await workflows_mistralai.send_assistant_message(
            f"Dev team assembled for **{owner}/{repo}**."
        )

        brief = (input.brief or "").strip()
        if not brief:
            await workflows_mistralai.send_assistant_message(
                "What should the team build? Describe the project."
            )
            user_input = await self.wait_for_input(workflows_mistralai.ChatInput())
            brief = (user_input.message[0].text if user_input.message else "").strip()
            if not brief:
                return workflows_mistralai.ChatAssistantWorkflowOutput(
                    content=[workflows_mistralai.TextOutput(text="No brief given, stopping here.")]
                )

        # ---- Research and planning ------------------------------------
        await workflows_mistralai.send_assistant_message(
            "Researcher is inspecting the repository and the brief..."
        )
        agents = _build_agents(branch="pending")
        research = await _run_agent(
            agents["researcher"],
            f"Repository: {owner}/{repo}\nProject brief:\n{brief}",
        )
        await workflows_mistralai.send_assistant_message(
            f"Research complete:\n\n{research}\n\nArchitect is drafting the plan..."
        )

        plan_prompt = (
            f"Repository: {owner}/{repo}\nProject brief:\n{brief}\n\nResearcher's report:\n{research}"
        )
        plan = await _run_agent(agents["architect"], plan_prompt)
        plan_data = extract_json_block(plan)
        tasks = plan_data.get("tasks", [])
        if not tasks:
            return workflows_mistralai.ChatAssistantWorkflowOutput(
                content=[
                    workflows_mistralai.TextOutput(
                        text="The architect produced no tasks; nothing to build. Ask again with a clearer brief."
                    )
                ]
            )

        # ---- GATE 1: plan approval ------------------------------------
        for _ in range(MAX_REVISIONS):
            await workflows_mistralai.send_assistant_message(
                f"## Proposed plan\n\n{plan_data.get('summary', '')}\n\n"
                + "\n".join(
                    f"{i + 1}. **{t.get('title', '')}** — {t.get('description', '')}"
                    for i, t in enumerate(tasks)
                )
                + "\n\nApprove the plan, or tell me what to change."
            )
            gate = await self.wait_for_input(
                workflows_mistralai.ChatInput(suggestions=GATE_SUGGESTIONS)
            )
            reply = gate.message[0].text if gate.message else ""
            if is_approval(reply):
                break
            feedback = reply
            await workflows_mistralai.send_assistant_message(
                "Architect is revising the plan with your feedback..."
            )
            plan = await _run_agent(
                agents["architect"], f"{plan_prompt}\n\nOperator feedback:\n{feedback}"
            )
            plan_data = extract_json_block(plan)
            tasks = plan_data.get("tasks", [])
        else:
            return workflows_mistralai.ChatAssistantWorkflowOutput(
                content=[
                    workflows_mistralai.TextOutput(
                        text="Plan never approved. Run again when you have decided."
                    )
                ]
            )

        # ---- Build: one task at a time ---------------------------------
        shipped = []
        for index, task in enumerate(tasks, start=1):
            title = task.get("title", f"Task {index}")
            description = task.get("description", "")
            acceptance = task.get("acceptance", "")
            branch = branch_for_task(index, title)
            await workflows_mistralai.send_assistant_message(
                f"**Task {index}/{len(tasks)}: {title}** — filing the issue and assigning the coder..."
            )

            issue_result = await gh_create_issue(
                owner,
                repo,
                title=f"[task {index}] {title}",
                body=f"{description}\n\n**Acceptance:** {acceptance}",
                labels=["team"],
            )
            issue_number = _number_from(issue_result)

            task_agents = _build_agents(branch=branch)
            task_prompt = (
                f"Repository: {owner}/{repo}\nIssue: #{issue_number}\n"
                f"Task: {title}\nDescription: {description}\nAcceptance: {acceptance}"
            )
            code_result = await _run_agent(task_agents["coder"], task_prompt)
            code_data = extract_json_block(code_result)
            pr_number = int(code_data.get("pr_number", 0))

            # Review and test loops until both pass, with capped fix rounds.
            for round_index in range(MAX_FIX_ROUNDS):
                review = await _run_agent(
                    task_agents["reviewer"],
                    f"Review PR #{pr_number} in {owner}/{repo} against its task:\n{task_prompt}",
                )
                if extract_json_block(review).get("verdict") != "approve":
                    await workflows_mistralai.send_assistant_message(
                        f"Reviewer requested changes on PR #{pr_number}; coder is fixing them"
                        f" (round {round_index + 1}/{MAX_FIX_ROUNDS})..."
                    )
                    await _run_agent(
                        task_agents["coder"],
                        f"{task_prompt}\n\nThe reviewer requested changes on PR #{pr_number}."
                        f"Fix them on the same branch and re-check. Review:\n{review}",
                    )
                    continue

                test = await _run_agent(
                    task_agents["tester"],
                    f"Verify PR #{pr_number} in {owner}/{repo} against its acceptance criteria:\n"
                    f"Acceptance: {acceptance}\nTask: {task_prompt}",
                )
                if extract_json_block(test).get("verdict") != "pass":
                    await workflows_mistralai.send_assistant_message(
                        f"Tester failed PR #{pr_number}; coder is fixing it"
                        f" (round {round_index + 1}/{MAX_FIX_ROUNDS})..."
                    )
                    await _run_agent(
                        task_agents["coder"],
                        f"{task_prompt}\n\nThe tester failed PR #{pr_number}. Fix the failures"
                        f" on the same branch. Tester report:\n{test}",
                    )
                    continue
                break
            else:
                await workflows_mistralai.send_assistant_message(
                    f"PR #{pr_number} could not pass review and testing within {MAX_FIX_ROUNDS}"
                    f" rounds. I am leaving it open for you to inspect."
                )
                continue

            # ---- GATE 2: ship approval -------------------------------
            await workflows_mistralai.send_assistant_message(
                f"## Ship PR #{pr_number}?\n\n**Task:** {title}\n**Coder:** "
                f"{code_data.get('summary', '')}\n**Tester:** passed\n**Reviewer:** approved\n\n"
                f"Approve the merge, or tell me what to change."
            )
            gate = await self.wait_for_input(
                workflows_mistralai.ChatInput(suggestions=SHIP_SUGGESTIONS)
            )
            reply = gate.message[0].text if gate.message else ""
            if not is_approval(reply):
                await workflows_mistralai.send_assistant_message(
                    "Holding the merge. Tell me when to continue with this task."
                )
                gate = await self.wait_for_input(workflows_mistralai.ChatInput())
                reply = gate.message[0].text if gate.message else ""
                if not is_approval(reply):
                    await workflows_mistralai.send_assistant_message(
                        f"PR #{pr_number} left open for manual review."
                    )
                    continue

            await gh_merge_pr(owner, repo, pr_number)
            if issue_number:
                await gh_set_issue_status(owner, repo, issue_number, "Done")
            shipped.append({"title": title, "pr": pr_number})
            await workflows_mistralai.send_assistant_message(
                f"PR #{pr_number} merged. **{len(shipped)}/{len(tasks)} tasks shipped.**"
            )

        # ---- Audit -----------------------------------------------------
        await workflows_mistralai.send_assistant_message(
            "Auditor is reviewing the merged codebase..."
        )
        audit = await _run_agent(
            _build_agents(branch="audit")["auditor"],
            f"Audit the merged codebase of {owner}/{repo} on branch main."
            f" Brief was:\n{brief}",
        )
        audit_data = extract_json_block(audit)
        findings = audit_data.get("findings", [])

        summary = "\n".join(
            f"- **{s.get('title', '')}** (PR #{s['pr']})" for s in shipped
        ) or "- No tasks shipped this run."
        report = (
            f"## Run complete\n\n**Shipped:**\n{summary}\n\n**Audit report:** issue #"
            f"{audit_data.get('issue_number', '?')} — {len(findings)} finding(s)."
        )
        return workflows_mistralai.ChatAssistantWorkflowOutput(
            content=[workflows_mistralai.TextOutput(text=report)]
        )


def _number_from(result) -> int:
    """Best-effort extraction of an issue/PR number from a connector result."""
    if not isinstance(result, dict):
        return 0
    for key in ("number", "issue_number", "id"):
        value = result.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return 0
