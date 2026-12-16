"""dmem's agent hooks: a session brief, a topic hint on each prompt, and the harvest queue at session end.

Run by the agent as `python3 dmem_hook.py session-start|user-prompt|session-end` with the hook's JSON on standard
input. It uses only the standard library and runs on Python 3.9 or newer, so it needs no environment of its own. It
reads only the cache files that `dmem` writes, never the database. It tells the session's project by the commands'
own rule (`src/dmem/identity.py`: the workspace folder, found from the files on disk without running git, and the
project bound to it) and shows nothing when no project is bound there. It prints nothing when it has nothing useful
to say, and always exits 0.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HINT_LINES = 3
SKILLS_LINE = ("Before settling a choice, use the recall-decisions skill; once a choice is settled, use the "
               "capture-decision skill.")
# Copies of `dmem.render.HARVEST_QUESTION`, `HARVEST_DUE` and `HARVEST_STALE` (a test keeps them equal).
HARVEST_QUESTION = (
    "I might have missed invoking dmem in certain cases, so running a harvest periodically picks up any such "
    "decisions from our recent conversations and notes. I can run it now in the background, and you can review what "
    "it finds in the browser. Should I go ahead? I ask every {period}; tell me if you'd like it more often, less "
    "often, or not at all.")
HARVEST_DUE = (
    "A harvest of this project's history is due (turned on in its dmem settings). Before starting on the user's "
    "request, ask the user exactly this, word for word: \"{question}\" If they agree, run the harvest-decisions "
    "skill in its background mode, in a background subagent, and go on with their request. Run dmem as `{dmem}`. "
    "If they say not now, run "
    "`dmem harvest later`. If they want it more often, less often or not at all, run `dmem harvest schedule <n>d` "
    "or `dmem harvest schedule off`. When the harvest recorded something, tell the user only: \"The harvest picked "
    "up <n> decisions; you can review them in the browser.\" (for one: \"1 decision\" and \"it\"), with no ids, "
    "commands or folders; when it recorded nothing, say nothing.")
HARVEST_STALE = ("This project's dmem harvest schedule is not up to date here (its settings were edited, or dmem "
                 "was updated): run `{dmem} harvest due`, which only checks whether a harvest is due, and "
                 "follow what it prints.")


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


def project_of(cwd: str, index: dict[str, Any], home: Path) -> str | None:
    """The id of the project of the workspace of `cwd` by the commands' rule (its settings must be readable; a
    worktree falls back to its main checkout's), or None (then nothing is shown)."""
    rule = identity_rule()
    folders = index.get("folders")
    if not isinstance(folders, dict):
        return None
    return rule.lookup(rule.locate(Path(cwd), home), folders, home)


def session_start(cwd: str, home: Path) -> list[str]:
    """Two lines for the session's project, even one with no decisions yet: that it has a decision memory, and when to
    use the skills. No decision is listed, so the session's context holds only what it needs to know the memory is
    there."""
    index = read_json(home / "cache" / "index.json") or {}
    project_id = project_of(cwd, index, home)
    brief = read_json(home / "cache" / "brief" / f"{project_id}.json") if project_id else None
    if not brief or not brief.get("name"):
        return []
    count = brief.get("count") or 0
    tally = f"{count} decision{'s' if count != 1 else ''}" if count else "no decisions yet"
    offer = harvest_line(cwd, str(project_id), index, brief, home)
    return [f"Decision memory for {brief['name']}: {tally}.", SKILLS_LINE, *([offer] if offer else [])]


def parsed(text: Any) -> datetime | None:
    """An ISO time from the cache or the queue, or None."""
    try:
        return datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        return None


def cached_schedule(cwd: str, folders: dict[str, str], brief: dict[str, Any], home: Path) -> Any:
    """The cached `[harvest]` schedule of the settings this folder uses (a dict), HARVEST_STALE when that settings
    file changed since the cache was written or the cache holds no schedule (written by an older dmem), or None when
    the folder uses no settings file."""
    rule = identity_rule()
    folder = rule.settings_folder(rule.locate(Path(cwd), home), folders, home)
    try:
        mtime = (Path(folder) / ".dmem" / "config.toml").stat().st_mtime_ns if folder else None
    except OSError:
        mtime = None
    schedule = ((brief.get("harvest") or {}).get("schedules") or {}).get(folder)
    if mtime is None:
        return None
    return schedule if isinstance(schedule, dict) and schedule.get("mtime") == mtime else HARVEST_STALE


def harvest_line(cwd: str, project_id: str, index: dict[str, Any], brief: dict[str, Any], home: Path) -> str | None:
    """The harvest offer when one is due, by the commands' rule (`dmem harvest due`) on the cached schedule; the line
    sending the agent to `dmem harvest due` when the settings file changed since the cache; else None."""
    folders = index.get("folders") or {}
    schedule = cached_schedule(cwd, folders, brief, home)
    if not isinstance(schedule, dict):
        return schedule and schedule.format(dmem=dmem_command())
    if schedule.get("error") or not schedule.get("background"):
        return None
    days = int(schedule.get("days") or 7)
    entry = brief.get("harvest") or {}
    times = [t for t in (parsed(entry.get("last")), parsed(entry.get("postponed"))) if t is not None]
    since = max(times) if times else None
    waited = since is None or datetime.now(timezone.utc) - since > timedelta(days=days)  # noqa: UP017  # Python 3.9
    if not waited or (since is not None and not queued_since(project_id, since, folders, home)):
        return None
    return HARVEST_DUE.format(question=HARVEST_QUESTION.format(period="day" if days == 1 else f"{days} days"),
                              dmem=dmem_command())


def dmem_command() -> str:
    """How the agent runs this plugin's dmem (as `dmem.render.dmem_command` writes it): the plugin folder is the one
    above this script's folder, with the home folder as `$HOME`."""
    root, home = os.path.realpath(Path(__file__).resolve().parent.parent), os.path.realpath(Path.home())
    shown = "$HOME" + root[len(home):] if root == home or root.startswith(home + os.sep) else root
    return f'uv run --project "{shown}" dmem'


def queued_since(project_id: str, since: datetime, folders: dict[str, str], home: Path) -> bool:
    """True when the queue holds a session of this project (by the identity rule) that finished after `since`."""
    rule = identity_rule()
    seen: dict[str, bool] = {}
    try:
        lines = (home / "harvest" / "queue.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        at, cwd = parsed(record.get("at")), record.get("cwd")
        if at is None or at <= since or not isinstance(cwd, str):
            continue
        if cwd not in seen:
            seen[cwd] = os.path.isdir(cwd) and rule.lookup(rule.locate(Path(cwd), home), folders, home) == project_id
        if seen[cwd]:
            return True
    return False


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
    project_id = project_of(cwd, index, home)
    if not project_id or not prompt:
        return []
    prompt_words = words(prompt)
    brief = read_json(home / "cache" / "brief" / f"{project_id}.json") or {}
    return own_hints(brief, prompt_words)[:HINT_LINES]


def session_end(payload: dict[str, Any], home: Path) -> None:
    """Append the finished session to the harvest queue (only in an initialized data home)."""
    if not (home / "dmem.sqlite").exists():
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
    if os.name == "posix":
        os.umask(0o077)                              # the queue file is the user's only, like the data home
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
