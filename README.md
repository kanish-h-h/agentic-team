# agentic-team

A team of AI agents that ships software to a GitHub repository, coordinated by a
conversational workflow you talk to as the **operator**.

## The team

| Role | Agent | What it does |
| --- | --- | --- |
| Researcher | `researcher` | Inspects the repo, recommends approach and libraries |
| Senior architect | `architect` | Writes the plan and the task breakdown (JSON) |
| Coders | `coder` | One task per run: branch, commit, open PR |
| Senior reviewer | `reviewer` | Approves the PR or requests changes |
| Tester | `tester` | Checks acceptance criteria, tests and CI; pass/fail |
| Auditor | `auditor` | Audits the merged codebase, files a report issue |
| Team lead | `dev-team-lead` workflow | Orchestrates everyone and talks to you |

## How a run goes

1. You start `dev-team-lead` in Vibe Work with a brief
   (default repo: `kanish-h-h/ascii-art-generator`).
2. Researcher + architect produce a plan. **Gate 1:** you approve or revise.
3. Per task: an issue is filed, the coder implements and opens a PR, the
   reviewer and tester must both pass it (up to 3 fix rounds).
   **Gate 2:** you approve the merge. Nothing merges without it.
4. After all tasks the auditor files its report as an issue.

Everything runs on your GitHub credential (`github_app` connector, OBO), so
commits, PRs and merges happen as you.

## Layout

```
apps/worker/src/worker/
  entrypoints/worker.py        # worker entrypoint (managed deployment CMD)
  workflows/dev_team/
    team.py                    # the conversational workflow + gates
    roles.py                   # the 8 role prompts (edit to grow the team)
    github.py                  # GitHub connector activities (also agent tools)
    parsing.py                 # pure helpers (tested)
apps/worker/tests/             # unit tests
deploy/docker/Dockerfile.worker# image for the managed deployment
```

## Develop

```bash
cd apps/worker
uv sync
uv run pytest
MISTRAL_API_KEY=... uv run python -m worker.entrypoints.worker
```

## Deploy (managed, OBO)

1. Install the Mistral GitHub App on this repository.
2. Create the deployment in Studio (or API) with
   `dockerfile_path = deploy/docker/Dockerfile.worker`, branch `main`,
   hardened (required for the on-behalf-of conversational runs).
3. In Vibe Work, attach the published `dev-team-lead` assistant from the `+`
   menu and start a run.

To grow the team (a second coder, a UI/UX agent, animators later), add a prompt
in `roles.py`, wire its tools in `team.py`, and redeploy.

> Note: the conversational gate helpers and the agent harness follow the
> Workflows SDK v4 durable-agents plugin. That plugin is slated for
> deprecation in favor of the Agents SDK; when it retires, `roles.py` prompts
> move over unchanged.
