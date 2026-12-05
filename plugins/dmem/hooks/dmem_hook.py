"""dmem's agent hooks: a session brief, a topic hint on each prompt, and the harvest queue at session end.

Run by the agent as `python3 dmem_hook.py session-start|user-prompt|session-end` with the hook's JSON on standard
input. It uses only the standard library and runs on Python 3.9 or newer, so it needs no environment of its own. It
reads only the cache files that `dmem` writes (and asks git for a checkout's root commit), never a store, prints nothing when it has nothing useful to say, and
always exits 0.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BRIEF_LINES = 5
HINT_LINES = 3
SKILLS_LINE = ("Before settling a choice, use the recall-decisions skill; once a choice is settled, use the "
               "capture-decision skill.")


def data_home() -> Path:
    """The data home: DMEM_HOME, or ~/.dmem."""
    return Path(os.environ.get("DMEM_HOME") or Path.home() / ".dmem")


def read_json(path: Path) -> Any:
    """A JSON file's content, or None when it is missing or unreadable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def project_of(cwd: str, index: dict[str, Any]) -> str | None:
    """The id of the project whose folder holds `cwd` (the nearest listed folder), else the project with the same git
    root commit (a moved or new checkout), or None."""
    owners = {path: pid for pid, p in index.get("projects", {}).items() for path in p.get("paths", [])}
    folder = Path(os.path.realpath(cwd))
    for candidate in (folder, *folder.parents):
        if str(candidate) in owners:
            return owners[str(candidate)]
    roots = git_roots(str(folder))
    for pid, project in index.get("projects", {}).items():
        if roots and roots & set(project.get("roots") or []):
            return pid
    return None


def git_roots(folder: str) -> set[str]:
    """The root commits of the git checkout holding `folder` (empty when it is not one, or git is missing)."""
    try:
        found = subprocess.run(["git", "-C", folder, "rev-list", "--max-parents=0", "HEAD"], capture_output=True,
                               text=True, timeout=2, check=False)
    except (OSError, subprocess.SubprocessError):
        return set()
    return set(found.stdout.split()) if found.returncode == 0 else set()


def session_start(cwd: str, home: Path) -> list[str]:
    """The brief for the session's project: name, count, recent decisions, and the skills line."""
    index = read_json(home / "cache" / "index.json") or {}
    project_id = project_of(cwd, index)
    brief = read_json(home / "cache" / "brief" / f"{project_id}.json") if project_id else None
    if not brief or not brief.get("count"):
        return []
    count = brief["count"]
    head = f"Decision memory for {brief['name']}: {count} decision{'s' if count != 1 else ''}. Most recent:"
    return [head, *brief.get("lines", [])[:BRIEF_LINES], SKILLS_LINE]


def words(text: str) -> set[str]:
    """Lowercase words of letters and digits, with a trailing `s` dropped."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower())}


def topic_words(key: str) -> set[str]:
    """The words a prompt must contain to match a topic: its last segment's parts of 3 letters or more."""
    return {w for w in words(key.split("/")[-1].replace("-", " ")) if len(w) >= 3}


def matches(key: str, prompt_words: set[str]) -> bool:
    """True when every word of the topic appears in the prompt."""
    needed = topic_words(key)
    return bool(needed) and needed <= prompt_words


def own_hints(brief: dict[str, Any], prompt_words: set[str]) -> list[str]:
    """Hint lines for the project's own topics that the prompt mentions."""
    out = []
    for key, entry in sorted(brief.get("topics", {}).items(), key=lambda kv: (-kv[1]["count"], kv[0])):
        if matches(key, prompt_words):
            out.append(f"Earlier decisions on {key}: {entry['count']} ({', '.join(entry['ids'])}). "
                       "Use the recall-decisions skill before choosing.")
    return out


def shared_hints(index: dict[str, Any], project_id: str, prompt_words: set[str], skip: set[str]) -> list[str]:
    """Hint lines for topics that other sharing projects decided (as reference only), leaving out the `skip` keys."""
    sharing = {pid for pid, p in index.get("projects", {}).items() if p.get("sharing") == "tech" and pid != project_id}
    out = []
    for key, by_project in sorted(index.get("shared_topics", {}).items()):
        count = sum(n for pid, n in by_project.items() if pid in sharing)
        if count and key not in skip and matches(key, prompt_words):
            out.append(f"Other projects made {count} technical decision{'s' if count != 1 else ''} on {key} "
                       "(reference only). The recall-decisions skill can list them.")
    return out


def user_prompt(cwd: str, prompt: str, home: Path) -> list[str]:
    """At most HINT_LINES lines naming decided topics the prompt touches: own topics first, then shared ones."""
    index = read_json(home / "cache" / "index.json") or {}
    project_id = project_of(cwd, index)
    if not project_id or not prompt:
        return []
    prompt_words = words(prompt)
    brief = read_json(home / "cache" / "brief" / f"{project_id}.json") or {}
    own = own_hints(brief, prompt_words)
    shared = shared_hints(index, project_id, prompt_words, set(brief.get("topics", {})))
    return (own + shared)[:HINT_LINES]


def session_end(payload: dict[str, Any], home: Path) -> None:
    """Append the finished session to the harvest queue (only in an initialized data home)."""
    if not (home / "registry.sqlite").exists():
        return
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),  # noqa: UP017  # runs on Python 3.9
             "session_id": payload.get("session_id"),
             "transcript_path": payload.get("transcript_path"), "cwd": payload.get("cwd")}
    queue = home / "harvest" / "queue.jsonl"
    queue.parent.mkdir(parents=True, exist_ok=True)
    with queue.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run(event: str, payload: dict[str, Any], home: Path) -> list[str]:
    """The lines to print for one hook event."""
    cwd = str(payload.get("cwd") or os.getcwd())
    if event == "session-start":
        return session_start(cwd, home)
    if event == "user-prompt":
        return user_prompt(cwd, str(payload.get("prompt") or ""), home)
    if event == "session-end":
        session_end(payload, home)
    return []


def main(argv: list[str]) -> int:
    """Read the hook input, print what is useful, and always return 0."""
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        lines = run(argv[1] if len(argv) > 1 else "", payload if isinstance(payload, dict) else {}, data_home())
        if lines:
            sys.stdout.write("\n".join(lines) + "\n")
    except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught  # a hook never fails the agent
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
