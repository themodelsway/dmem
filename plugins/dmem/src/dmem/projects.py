"""Project identity for the package: the rule itself is in `dmem.identity` (shared with the agent hooks); this module
turns its outcomes into the package's errors and names a new decision's Context.

Identity is resolved when data is written and stored in events, so rebuilding never runs git.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from dmem import identity as _identity
from dmem.base import ToolError
from dmem.identity import GitRunner, Identity, normalize_remote, run_git

__all__ = ["GitRunner", "Identity", "match", "normalize_remote", "resolve", "run_git", "thread_name"]


def resolve(cwd: Path, git: GitRunner = run_git) -> Identity:
    """The identity of the project the folder `cwd` belongs to (branch details included)."""
    return _identity.resolve(cwd, git)


def match(identity: Identity, known: list[dict[str, Any]], path_owner: str | None) -> str | None:
    """The id of the known project this identity belongs to, or None (the rule is in `dmem.identity`).

    Raises:
        ToolError: several projects share this history and none was seen at this folder, so the folder could
            belong to any of them (for example a checkout without `origin` of a repository and its fork).
    """
    try:
        return _identity.match(identity, known, path_owner)
    except _identity.Ambiguous as exc:
        names = ", ".join(f"{p['name']} ({p['id']})" for p in exc.candidates)
        raise ToolError(f"This folder's git history belongs to several projects: {names}. Nothing was read or "
                        "changed. Give the repository the `origin` of the project it belongs to (`git remote add "
                        "origin URL`), then try again.") from exc


def thread_name(identity: Identity, thread: str | None) -> str:
    """The Context a new decision goes into: the draft's thread, else a non-default branch, else `general`."""
    if thread:
        return thread
    if identity.branch and identity.branch != identity.default_branch:
        return identity.branch
    return "general"
