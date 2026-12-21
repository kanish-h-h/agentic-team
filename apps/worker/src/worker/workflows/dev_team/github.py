"""GitHub connector activities.

Every GitHub operation the team performs goes through one of these activities,
backed by the ``github_app`` connector. The activities double as tools for the
team's agents and as helpers the workflow calls directly.

Activities with side effects must stay idempotent: a workflow worker crash can
replay a tool call.
"""

from typing import Any

import pydantic

import mistralai.workflows as workflows
from mistralai.workflows import Depends
from mistralai.workflows.plugins.mistralai.connectors import ConnectorClient, connector

# Resolves to the triggering user's GitHub credential when the workflow runs
# on behalf of a user (OBO), which is how the dev-team workflow is declared.
github_connector = connector("github_app", run_as="auto")


def _unwrap(result: Any) -> Any:
    """Extract a JSON-serializable payload from a connector tool response."""
    if result is None:
        return None
    if isinstance(result, dict):
        return result
    content = getattr(result, "content", None)
    if isinstance(content, list):
        texts = []
        for block in content:
            text = getattr(block, "text", None)
            if text:
                texts.append(text)
        if texts:
            joined = "\n".join(texts)
            import json

            try:
                return json.loads(joined)
            except (ValueError, TypeError):
                return joined
        return str(result)
    return result


class FileSpec(pydantic.BaseModel):
    """One file to write in a commit."""

    path: str
    content: str


@workflows.activity(name="gh-read-file")
async def gh_read_file(
    owner: str,
    repo: str,
    path: str = "/",
    ref: str = "",
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Read a file (or list a directory) from a GitHub repository.

    Use path "/" to list the repository root; a directory path lists its
    entries. Pass ref as a branch name like "main" to read from that branch.
    """
    args: dict[str, Any] = {"owner": owner, "repo": repo, "path": path}
    if ref:
        args["ref"] = ref
    return _unwrap(await github.call_tool(tool_name="get_file_contents", arguments=args))


@workflows.activity(name="gh-search-code")
async def gh_search_code(
    owner: str,
    repo: str,
    query: str,
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Search code in a GitHub repository."""
    return _unwrap(
        await github.call_tool(
            tool_name="search_code",
            arguments={"owner": owner, "repo": repo, "query": query},
        )
    )


@workflows.activity(name="gh-list-branches")
async def gh_list_branches(
    owner: str,
    repo: str,
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """List branches of a repository."""
    return _unwrap(
        await github.call_tool(
            tool_name="list_branches", arguments={"owner": owner, "repo": repo}
        )
    )


@workflows.activity(name="gh-create-branch")
async def gh_create_branch(
    owner: str,
    repo: str,
    branch: str,
    from_branch: str = "",
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Create a branch in the repository. Idempotent: creating an existing branch fails harmlessly."""
    args: dict[str, Any] = {"owner": owner, "repo": repo, "branch": branch}
    if from_branch:
        args["from_branch"] = from_branch
    return _unwrap(await github.call_tool(tool_name="create_branch", arguments=args))


@workflows.activity(name="gh-push-files")
async def gh_push_files(
    owner: str,
    repo: str,
    branch: str,
    message: str,
    files: list[FileSpec],
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Commit files to a branch in one commit."""
    return _unwrap(
        await github.call_tool(
            tool_name="push_files",
            arguments={
                "owner": owner,
                "repo": repo,
                "branch": branch,
                "message": message,
                "files": [{"path": f.path, "content": f.content} for f in files],
            },
        )
    )


@workflows.activity(name="gh-create-pr")
async def gh_create_pr(
    owner: str,
    repo: str,
    title: str,
    head: str,
    base: str,
    body: str = "",
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Open a pull request from head into base and return its number and URL."""
    return _unwrap(
        await github.call_tool(
            tool_name="create_pull_request",
            arguments={
                "owner": owner,
                "repo": repo,
                "title": title,
                "head": head,
                "base": base,
                "body": body,
            },
        )
    )


@workflows.activity(name="gh-get-pr-diff")
async def gh_get_pr_diff(
    owner: str,
    repo: str,
    pr_number: int,
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Get the diff of a pull request."""
    return _unwrap(
        await github.call_tool(
            tool_name="pull_request_read",
            arguments={
                "owner": owner,
                "repo": repo,
                "method": "get_diff",
                "pullNumber": pr_number,
            },
        )
    )


@workflows.activity(name="gh-get-pr-checks")
async def gh_get_pr_checks(
    owner: str,
    repo: str,
    pr_number: int,
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Get CI check runs for the head commit of a pull request."""
    return _unwrap(
        await github.call_tool(
            tool_name="pull_request_read",
            arguments={
                "owner": owner,
                "repo": repo,
                "method": "get_check_runs",
                "pullNumber": pr_number,
            },
        )
    )


@workflows.activity(name="gh-comment-issue")
async def gh_comment_issue(
    owner: str,
    repo: str,
    issue_number: int,
    body: str,
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Comment on an issue or pull request."""
    return _unwrap(
        await github.call_tool(
            tool_name="add_issue_comment",
            arguments={
                "owner": owner,
                "repo": repo,
                "issue_number": issue_number,
                "body": body,
            },
        )
    )


@workflows.activity(name="gh-create-issue")
async def gh_create_issue(
    owner: str,
    repo: str,
    title: str,
    body: str = "",
    labels: list[str] | None = None,
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Create an issue in the repository."""
    args: dict[str, Any] = {
        "owner": owner,
        "repo": repo,
        "method": "create",
        "title": title,
        "body": body,
    }
    if labels:
        args["labels"] = labels
    return _unwrap(await github.call_tool(tool_name="issue_write", arguments=args))


@workflows.activity(name="gh-set-issue-status")
async def gh_set_issue_status(
    owner: str,
    repo: str,
    issue_number: int,
    status: str,
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Set the planning status of an issue (Draft, Backlog, Todo, In progress, In review, Done)."""
    return _unwrap(
        await github.call_tool(
            tool_name="update_issue_status",
            arguments={
                "owner": owner,
                "repo": repo,
                "issue_number": issue_number,
                "status": status,
            },
        )
    )


@workflows.activity(name="gh-merge-pr")
async def gh_merge_pr(
    owner: str,
    repo: str,
    pr_number: int,
    merge_method: str = "squash",
    github: ConnectorClient = Depends(github_connector),
) -> Any:
    """Merge a pull request. Only called after the operator's ship approval."""
    return _unwrap(
        await github.call_tool(
            tool_name="merge_pull_request",
            arguments={
                "owner": owner,
                "repo": repo,
                "pullNumber": pr_number,
                "merge_method": merge_method,
            },
        )
    )
