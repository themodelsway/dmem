"""Which project a working folder belongs to: the one identity rule for every command and for the agent hooks.

  strong  git root commits (all, sorted) + normalized origin; clones and worktrees match, forks (different origin) don't
  weak    the folder path, for folders outside git, repositories without commits, and untrusted shallow clones

This module uses only the standard library, imports nothing from `dmem` and runs on Python 3.9, because the hook
script loads it by its file path (the hook has no environment of its own). `projects` re-exports it for the package.
Git is run through an injectable runner so tests can answer for it.
"""
from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GitRunner = Callable[[Sequence[str], Path], "str | None"]


class Ambiguous(Exception):  # noqa: N818  # the name reads as the outcome, like StopIteration
    """Several known projects share this folder's history and none was seen at the folder."""

    def __init__(self, candidates: list[dict[str, Any]]) -> None:
        super().__init__("several projects share this history")
        self.candidates = candidates


def run_git(args: Sequence[str], cwd: Path, timeout: float = 10) -> str | None:
    """The trimmed output of `git <args>` in `cwd`, or None when git is missing or the command fails."""
    try:
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False,
                              encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


@dataclass
class Identity:
    """What a working folder says about its project."""

    folder: str
    name: str
    strength: str
    roots: list[str] = field(default_factory=list)
    remote: str | None = None
    branch: str | None = None
    default_branch: str | None = None


def normalize_remote(url: str | None) -> str | None:
    """`host/owner/repo` for an origin URL: host lowercased, credentials, port, scheme and `.git` removed, and the
    ssh form (`git@host:owner/repo`) made equal to the https one."""
    if not url:
        return None
    text = url.strip()
    scp = re.fullmatch(r"(?:[^@/]+@)?([^:/]+):(?!//)(.+)", text)
    if scp and "://" not in text:
        host, path = scp.group(1), scp.group(2)
    else:
        found = re.fullmatch(r"[a-zA-Z][\w+.-]*://(?:[^@/]*@)?([^/:]+)(?::\d+)?/(.+)", text)
        if not found:
            return text.rstrip("/").removesuffix(".git")
        host, path = found.group(1), found.group(2)
    return f"{host.lower()}/{path.strip('/').removesuffix('.git')}"


def _default_branch(git: GitRunner, top: Path) -> str | None:
    """The remote's default branch, else `main` or `master` when the repository has one."""
    head = git(["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"], top)
    if head:
        return head.split("/", 1)[-1]
    for name in ("main", "master"):
        if git(["rev-parse", "--verify", "--quiet", f"refs/heads/{name}"], top) is not None:
            return name
    return None


def resolve(cwd: Path, git: GitRunner = run_git, details: bool = True) -> Identity:
    """The identity of the project the folder `cwd` belongs to.

    `details` adds the branch and the default branch (used to name a Context); the hooks leave them out.
    """
    folder = cwd.resolve()
    answer = (git(["rev-parse", "--is-shallow-repository", "--show-toplevel"], folder) or "").splitlines()
    if len(answer) < 2:                                # one call for both, so the hooks stay fast
        return Identity(folder=str(folder), name=folder.name or str(folder), strength="weak")
    shallow, top = answer[0] == "true", Path(answer[-1])
    remote = normalize_remote(git(["config", "--get", "remote.origin.url"], top))
    roots_text = git(["rev-list", "--max-parents=0", "HEAD"], top)
    identity = Identity(folder=str(top), name=top.name, strength="strong", remote=remote)
    if details:
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], top)
        identity.branch = None if branch in (None, "HEAD") else branch
        identity.default_branch = _default_branch(git, top)
    if roots_text and not shallow:
        identity.roots = sorted(set(roots_text.split()))
    else:
        identity.strength = "weak"
    return identity


def match(identity: Identity, known: list[dict[str, Any]], path_owner: str | None) -> str | None:
    """The id of the known project this identity belongs to, or None.

    `known` are registry projects (id, roots, remote, strength); `path_owner` is the project last seen at exactly
    the identity's folder.

    Raises:
        Ambiguous: several projects share this history (one side without `origin`) and none was seen here.
    """
    if identity.strength == "strong":
        same_root = [p for p in known if p["strength"] == "strong" and set(p["roots"]) & set(identity.roots)]
        for project in same_root:
            if project["remote"] == identity.remote:
                return str(project["id"])
        open_remote = [p for p in same_root if not p["remote"] or not identity.remote]
        return _one_of(open_remote, path_owner)
    if identity.remote:
        for project in known:
            if project["remote"] == identity.remote and project["strength"] == "strong":
                return str(project["id"])
    owner = next((p for p in known if p["id"] == path_owner), None)
    return str(owner["id"]) if owner and owner["strength"] == "weak" else None


def _one_of(candidates: list[dict[str, Any]], path_owner: str | None) -> str | None:
    """The only candidate; with several, the one last seen at this folder.

    Raises:
        Ambiguous: several candidates and none was seen at this folder.
    """
    if len(candidates) <= 1:
        return str(candidates[0]["id"]) if candidates else None
    owned = [p for p in candidates if p["id"] == path_owner]
    if owned:
        return str(owned[0]["id"])
    raise Ambiguous(candidates)
