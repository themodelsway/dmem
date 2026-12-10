"""dmem's agent hooks: a session brief, a topic hint on each prompt, and the harvest queue at session end.

Run by the agent as `python3 dmem_hook.py session-start|user-prompt|session-end` with the hook's JSON on standard
input. It uses only the standard library and runs on Python 3.9 or newer, so it needs no environment of its own. It
reads only the cache files that `dmem` writes, never a store. It tells the session's project by the commands' own
identity rule (`src/dmem/identity.py`, which asks git for the checkout's root commits and `origin`) and shows nothing
when that rule cannot tell or git does not answer within GIT_BUDGET. It prints nothing when it has nothing useful to say, and always exits 0.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BRIEF_LINES = 5
HINT_LINES = 3
GIT_BUDGET = 1.5          # seconds for all git calls of one run; the hooks are declared with a 3-second timeout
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


def identity_rule() -> Any:
    """The package's identity module (`src/dmem/identity.py` in this plugin), loaded by its path: the same rule the
    commands use, without the package's environment."""
    name = "dmem_identity"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parent.parent / "src" / "dmem" / "identity.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module                       # dataclasses look the module up while the class is made
    spec.loader.exec_module(module)
    return module


class OutOfTime(Exception):
    """The git calls of this run used up GIT_BUDGET; the hook then shows nothing."""


DEADLINE: list[float] = []       # set once per run by `start_clock`


def start_clock() -> None:
    """Start the run's git budget."""
    DEADLINE[:] = [time.monotonic() + GIT_BUDGET]


def quick_git(args: list[str], cwd: Path) -> str | None:
    """`git <args>` in `cwd` within what is left of the run's budget.

    Raises:
        OutOfTime: the budget ran out before or during the call (a timed-out call would otherwise look like "not a
            git checkout" and could match the wrong project).
    """
    left = (DEADLINE[0] if DEADLINE else time.monotonic() + GIT_BUDGET) - time.monotonic()
    if left <= 0:
        raise OutOfTime
    out = identity_rule().run_git(args, cwd, timeout=left)
    if DEADLINE and time.monotonic() >= DEADLINE[0]:
        raise OutOfTime
    return out


def project_of(cwd: str, index: dict[str, Any]) -> str | None:
    """The id of the project of `cwd` by the commands' own rule (git root commits and `origin`, else the exact
    folder), or None when it belongs to no known project or the rule cannot tell which (then no brief is shown)."""
    rule = identity_rule()
    known = [{"id": pid, "roots": p.get("roots") or [], "remote": p.get("remote"), "strength": p.get("strength"),
              "name": p.get("name")} for pid, p in index.get("projects", {}).items()]
    found = rule.resolve(Path(cwd), quick_git, details=False)
    try:
        return rule.match(found, known, index.get("owners", {}).get(found.folder))
    except rule.Ambiguous:
        return None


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


def user_prompt(cwd: str, prompt: str, home: Path) -> list[str]:
    """At most HINT_LINES lines naming this project's decided topics the prompt touches. Other projects' topics are
    never hinted: the hook runs outside the agent's sandbox, so it cannot tell which of them the session may read."""
    index = read_json(home / "cache" / "index.json") or {}
    project_id = project_of(cwd, index)
    if not project_id or not prompt:
        return []
    prompt_words = words(prompt)
    brief = read_json(home / "cache" / "brief" / f"{project_id}.json") or {}
    return own_hints(brief, prompt_words)[:HINT_LINES]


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
    start_clock()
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
