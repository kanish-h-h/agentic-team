"""Pure helpers: gate-reply parsing, JSON extraction, branch naming.

Kept free of SDK imports so tests run without the Workflows SDK installed.
"""

import json
import re

_APPROVE = re.compile(
    r"\b(approve|approved|yes|y|ok|okay|lgtm|looks good|ship it|go ahead|proceed|accept)\b",
    re.IGNORECASE,
)
_REJECT = re.compile(
    r"\b(reject|rejected|no|n|revise|revision|change|deny|decline|stop|abort|hold)\b",
    re.IGNORECASE,
)


def is_approval(text: str) -> bool:
    """True when an operator reply approves a gate.

    Rejection words win over approval words, so "no, don't ship" rejects even
    though it contains no direct rejection of the plan itself.
    """
    if _REJECT.search(text or ""):
        return False
    return bool(_APPROVE.search(text or ""))


def extract_json_block(text: str) -> dict:
    """Extract the last fenced ```json block from an agent's final message.

    Falls back to the outermost {...} object. Raises ValueError when no JSON
    object is found.
    """
    blocks = re.findall(r"```json\s*(.*?)```", text or "", re.DOTALL)
    candidates = [b.strip() for b in blocks if b.strip()]
    for candidate in reversed(candidates):
        try:
            parsed = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed
    if candidates:
        raise ValueError("json block present but not valid")
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("no json object found in message")


def slugify(text: str, max_length: int = 24) -> str:
    """Turn a task title into a short, lowercase branch-safe slug."""
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    slug = ""
    for word in words:
        candidate = f"{slug}-{word}" if slug else word
        if len(candidate) > max_length:
            break
        slug = candidate
    return slug or "task"


def branch_for_task(index: int, title: str) -> str:
    """Deterministic branch name for a task, namespaced per task index."""
    return f"team/task-{index:02d}-{slugify(title)}"


def agent_text(outputs) -> str:
    """Join the text chunks of a Runner.run output list into one string."""
    texts = []
    for output in outputs:
        text = getattr(output, "text", None)
        if text:
            texts.append(text)
    return "\n".join(texts)


def parse_repo(repo: str) -> tuple[str, str]:
    """Split 'owner/repo' into its parts, ignoring a trailing .git."""
    cleaned = (repo or "").strip().removesuffix(".git").strip("/")
    if "/" not in cleaned:
        raise ValueError(f"repository must be 'owner/repo', got {repo!r}")
    owner, name = cleaned.split("/", 1)
    if not owner or not name:
        raise ValueError(f"repository must be 'owner/repo', got {repo!r}")
    return owner, name
