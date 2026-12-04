"""Project identity: which project a working folder belongs to, from its git history and `origin` remote.

  strong  git root commits (all, sorted) + normalized origin; clones and worktrees match, forks (different origin) don't
  weak    the folder path, for folders outside git, repositories without commits, and untrusted shallow clones

Git is run through an injectable runner so tests can answer for it. Identity is resolved when data is written and
stored in events, so rebuilding never runs git.
"""
from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dmem.base import ToolError

GitRunner = Callable[[Sequence[str], Path], str | None]


def run_git(args: Sequence[str], cwd: Path) -> str | None:
    """The trimmed output of `git <args>` in `cwd`, or None when git is missing or the command fails."""
    try:
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=10, check=False,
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


def resolve(cwd: Path, git: GitRunner = run_git) -> Identity:
    """The identity of the project the folder `cwd` belongs to."""
    folder = cwd.resolve()
    top_text = git(["rev-parse", "--show-toplevel"], folder)
    if not top_text:
        return Identity(folder=str(folder), name=folder.name or str(folder), strength="weak")
    top = Path(top_text)
    remote = normalize_remote(git(["config", "--get", "remote.origin.url"], top))
    roots_text = git(["rev-list", "--max-parents=0", "HEAD"], top)
    shallow = git(["rev-parse", "--is-shallow-repository"], top) == "true"
    branch = git(["rev-parse", "--abbrev-ref", "HEAD"], top)
    identity = Identity(folder=str(top), name=top.name, strength="strong", remote=remote,
                        branch=None if branch in (None, "HEAD") else branch, default_branch=_default_branch(git, top))
    if roots_text and not shallow:
        identity.roots = sorted(set(roots_text.split()))
    else:
        identity.strength = "weak"
    return identity


def match(identity: Identity, known: list[dict[str, Any]], path_owner: str | None) -> str | None:
    """The id of the known project this identity belongs to, or None.

    `known` are registry projects; `path_owner` is the project last seen at exactly this folder.
    """
    if identity.strength == "strong":
        same_root = [p for p in known if p["strength"] == "strong" and set(p["roots"]) & set(identity.roots)]
        for project in same_root:
            if project["remote"] == identity.remote:
                return project["id"]
        open_remote = [p for p in same_root if not p["remote"] or not identity.remote]
        return _one_of(open_remote, path_owner)
    if identity.remote:
        for project in known:
            if project["remote"] == identity.remote and project["strength"] == "strong":
                return project["id"]
    owner = next((p for p in known if p["id"] == path_owner), None)
    return owner["id"] if owner and owner["strength"] == "weak" else None


def _one_of(candidates: list[dict[str, Any]], path_owner: str | None) -> str | None:
    """The only candidate; with several, the one last seen at this folder.

    Raises:
        ToolError: several projects share this history and none was seen at this folder, so the folder could
            belong to any of them (for example a checkout without `origin` of a repository and its fork).
    """
    if len(candidates) <= 1:
        return candidates[0]["id"] if candidates else None
    owned = [p for p in candidates if p["id"] == path_owner]
    if owned:
        return owned[0]["id"]
    names = ", ".join(f"{p['name']} ({p['id']})" for p in candidates)
    raise ToolError(f"This folder's git history belongs to several projects: {names}. Nothing was read or "
                    "changed. Give the repository the `origin` of the project it belongs to (`git remote add origin "
                    "URL`), then try again.")


def thread_name(identity: Identity, thread: str | None) -> str:
    """The Context a new decision goes into: the draft's thread, else a non-default branch, else `general`."""
    if thread:
        return thread
    if identity.branch and identity.branch != identity.default_branch:
        return identity.branch
    return "general"
