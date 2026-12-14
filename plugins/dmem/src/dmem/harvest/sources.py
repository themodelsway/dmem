"""Finding the current project's history and reading it as turns (harvest spec, design D2).

A conversation belongs to the project only when the working folder it records is this project's by the commands' own
rule (`dmem.identity`: the nearest workspace whose settings this session can read, bound to this project), so a
nested workspace or repository is another project. A folder that no longer exists is this project's only when it is
one of the project's bound folders, or below one. A source that records no working folder, or whose folder cannot be
tied to the project, is left out; a folder name is never proof, because Claude Code's folder names are lossy (`a-b`
and `a_b` get the same one). A file in the project that is a link leading outside its folder is left out. Claude Code
transcripts and their memory folders live under `CLAUDE_CONFIG_DIR` (default `~/.claude`), Codex sessions under
`CODEX_HOME` (default `~/.codex`); instruction files and OpenSpec designs are read from the project's own folder.
Nothing read here leaves this module except as turns of the project's own sources.
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dmem import base, identity

INSTRUCTION_FILES = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md")


@dataclass
class Turn:
    """One step of a conversation: who spoke, what kind of step it was, its text and when."""

    role: str                      # user | assistant
    kind: str                      # text | ask | answer | plan | plan-result
    text: str
    at: str = ""
    anchor: str = ""               # a stable id within the source (record uuid or tool id)
    failed: bool = False           # a tool result that reported an error (a refused plan)


@dataclass
class Source:
    """One file of history: its kind (a source pointer kind), its path, and a key that names it the same wherever
    the project's folder is (window ids are made from it, so a moved project keeps its progress)."""

    kind: str
    path: Path
    key: str = ""


def claude_root() -> Path:
    """Where Claude Code keeps its projects folder."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def codex_root() -> Path:
    """Where Codex keeps its sessions folder."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def slug(path: str) -> str:
    """Claude Code's folder name for a project path: every character other than a letter or digit becomes `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


@dataclass
class Owner:
    """Which recorded working folders are the project's (see the module's rule)."""

    project_id: str
    roots: list[str]                            # the project's bound folders, as real paths
    bound: Mapping[str, str]                    # every bound folder and its project id
    seen: dict[str, bool] = field(default_factory=dict)

    def __call__(self, folder: str | None) -> bool:
        """True when `folder` is the project's."""
        if not folder:
            return False
        if folder not in self.seen:
            if os.path.isdir(folder):
                place = identity.locate(Path(folder), base.home())
                self.seen[folder] = identity.lookup(place, self.bound, base.home()) == self.project_id
            else:
                self.seen[folder] = owns(folder, self.roots)
        return self.seen[folder]


def inside(path: Path, folder: Path) -> bool:
    """True when `path`, with links followed, is `folder` or below it."""
    real, top = os.path.realpath(path), os.path.realpath(folder)
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


def owns(folder: str | None, roots: list[str]) -> bool:
    """True when a source's working folder is one of `roots`, or below one with no other git checkout in between."""
    if not folder:
        return False
    for root in (r.rstrip("/\\") for r in roots):
        if folder == root:
            return True
        if folder.startswith(root + os.sep) and not _nested_checkout(Path(folder), Path(root)):
            return True
    return False


def _nested_checkout(folder: Path, root: Path) -> bool:
    """True when `folder` or a folder between it and `root` (`root` itself excluded) holds `.git`."""
    for candidate in (folder, *folder.parents):
        if candidate == root:
            return False
        if (candidate / ".git").exists():
            return True
    return False


def records(path: Path) -> Iterator[dict[str, Any]]:
    """The JSON objects of a JSON-lines file, skipping lines that do not parse."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    value = json.loads(line)
                except ValueError:
                    continue
                if isinstance(value, dict):
                    yield value
    except OSError:
        pass                                           # a file that vanished or cannot be read has no records


def queued_paths() -> list[Path]:
    """Transcript paths from the hooks' harvest queue."""
    found = [r.get("transcript_path") for r in records(base.home() / "harvest" / "queue.jsonl")]
    return [Path(p) for p in dict.fromkeys(found) if isinstance(p, str) and p]


# ---------------------------------------------------------------- Claude Code

def claude_transcripts(owner: Owner) -> list[Path]:
    """This project's Claude Code transcripts: those whose recorded working folder the project owns."""
    projects = claude_root() / "projects"
    candidates = sorted(projects.glob("*/*.jsonl")) if projects.is_dir() else []
    candidates += [p for p in queued_paths() if p.suffix == ".jsonl" and "sessions" not in p.parts]
    return [path for path in dict.fromkeys(candidates) if owner(_claude_cwd(path))]


def _claude_cwd(path: Path) -> str | None:
    """The working folder of a Claude Code transcript (its first record that names one)."""
    for record in records(path):
        if isinstance(record.get("cwd"), str):
            return os.path.realpath(record["cwd"])
    return None


def claude_turns(path: Path) -> list[Turn]:
    """A Claude Code transcript as turns: text, questions and their answers, plans and their results."""
    turns: list[Turn] = []
    tools: dict[str, str] = {}
    for record in records(path):
        if record.get("type") not in ("user", "assistant") or record.get("isCompactSummary") or record.get("isMeta"):
            continue
        message = record.get("message") or {}
        at, anchor = str(record.get("timestamp") or ""), str(record.get("uuid") or "")
        content = message.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
        for block in blocks:
            turn = _claude_block(record["type"], block, tools)
            if turn is not None:
                turn.at, turn.anchor = at, turn.anchor or anchor
                turns.append(turn)
    return turns


def _claude_block(role: str, block: Any, tools: dict[str, str]) -> Turn | None:
    """One content block as a turn, or None for blocks harvest ignores (tool calls, tool output, system text)."""
    if not isinstance(block, dict):
        return None
    kind = block.get("type")
    if kind == "text" and isinstance(block.get("text"), str):
        text = block["text"].strip()
        return None if not text or text.startswith("<") else Turn(role, "text", text)
    if kind == "tool_use" and block.get("name") in ("AskUserQuestion", "ExitPlanMode"):
        tools[str(block.get("id"))] = block["name"]
        if block["name"] == "ExitPlanMode":
            return Turn(role, "plan", str((block.get("input") or {}).get("plan") or ""), anchor=str(block.get("id")))
        return Turn(role, "ask", _questions(block.get("input") or {}), anchor=str(block.get("id")))
    if kind == "tool_result" and str(block.get("tool_use_id")) in tools:
        name = tools[str(block.get("tool_use_id"))]
        return Turn(role, "answer" if name == "AskUserQuestion" else "plan-result", _result_text(block.get("content")),
                    anchor=str(block.get("tool_use_id")), failed=bool(block.get("is_error")))
    return None


def _questions(given: dict[str, Any]) -> str:
    """The questions of an AskUserQuestion call with their options, as text."""
    lines = []
    for question in given.get("questions") or []:
        if isinstance(question, dict):
            options = [str(o.get("label", "")) for o in question.get("options") or [] if isinstance(o, dict)]
            lines.append(f"{question.get('question', '')} Options: {'; '.join(options)}")
    return "\n".join(lines)


def _result_text(content: Any) -> str:
    """The text of a tool result (a string or a list of text blocks)."""
    if isinstance(content, str):
        return content
    parts = [b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(str(p) for p in parts)


def claude_memory(owner: Owner) -> list[Path]:
    """This project's agent memory files (not the index, nor a link leading out of the memory folder), from memory
    folders `memory_owned` accepts."""
    projects = claude_root() / "projects"
    folders = [projects / slug(r) for r in dict.fromkeys(owner.roots)]
    return [p for f in folders if memory_owned(f, owner) for p in sorted((f / "memory").glob("*.md"))
            if p.name != "MEMORY.md" and inside(p, f / "memory")]


def memory_owned(folder: Path, owner: Owner) -> bool:
    """True when a Claude Code project folder's transcripts prove it is this project's: at least one records a
    working folder, and every working folder recorded there is the project's (a folder name alone could be
    another path's, so a folder without transcripts is left out)."""
    if not (folder / "memory").is_dir():
        return False
    found = [_claude_cwd(p) for p in sorted(folder.glob("*.jsonl"))]
    named = [cwd for cwd in found if cwd]
    return bool(named) and all(owner(cwd) for cwd in named)


# ---------------------------------------------------------------- Codex

def codex_sessions(owner: Owner) -> list[Path]:
    """This project's Codex sessions: rollouts whose session_meta working folder the project owns, archived ones
    included. A rollout is named by its file name (its window ids are made from it), so one that Codex moved into
    `archived_sessions` is still the same source, and a stale queued path to it is dropped."""
    candidates: list[Path] = []
    for folder in (codex_root() / "sessions", codex_root() / "archived_sessions"):
        candidates += sorted(folder.glob("**/rollout-*.jsonl")) if folder.is_dir() else []
    candidates += [p for p in queued_paths() if p.name.startswith("rollout-") and p.is_file()]
    unique = {p.name: p for p in reversed(candidates)}   # the first place a name was found wins
    return [p for p in unique.values() if owner(_codex_cwd(p))]


def _codex_cwd(path: Path) -> str | None:
    """The working folder in a Codex rollout's session_meta record."""
    for record in records(path):
        if record.get("type") == "session_meta":
            cwd = (record.get("payload") or {}).get("cwd")
            return os.path.realpath(cwd) if isinstance(cwd, str) else None
    return None


def codex_turns(path: Path) -> list[Turn]:
    """A Codex rollout as text turns of the user and the assistant."""
    turns = []
    for n, record in enumerate(records(path)):
        payload = record.get("payload") or {}
        if record.get("type") != "response_item" or payload.get("type") != "message":
            continue
        role = payload.get("role")
        text = "\n".join(str(c.get("text", "")) for c in payload.get("content") or [] if isinstance(c, dict)).strip()
        if role in ("user", "assistant") and text and not text.startswith("<"):
            turns.append(Turn(role, "text", text, at=str(record.get("timestamp") or ""), anchor=f"line-{n}"))
    return turns


# ---------------------------------------------------------------- files in the project

def instruction_files(folder: Path) -> list[Path]:
    """The project's instruction files that exist inside its folder (a link leading elsewhere is left out)."""
    return [folder / name for name in INSTRUCTION_FILES if (folder / name).is_file() and inside(folder / name, folder)]


def design_files(folder: Path) -> list[Path]:
    """The project's OpenSpec design notes, archived changes included (a link leading outside it is left out)."""
    changes = folder / "openspec" / "changes"
    return sorted(p for p in changes.glob("**/design.md") if inside(p, folder)) if changes.is_dir() else []


def discover(owner: Owner, folder: Path) -> list[Source]:
    """Every source file of this project (conversations are read as turns later, and only when needed).

    Conversations and memory files are keyed by their file name (a session id, or a memory file of this project);
    files in the project by their path inside it.
    """
    found = [Source("claude-transcript", p, p.name) for p in claude_transcripts(owner)]
    found += [Source("codex-session", p, p.name) for p in codex_sessions(owner)]
    found += [Source("memory", p, f"memory/{p.name}") for p in claude_memory(owner)]
    found += [Source("doc", p, p.relative_to(folder).as_posix()) for p in instruction_files(folder)]
    found += [Source("openspec", p, p.relative_to(folder).as_posix()) for p in design_files(folder)]
    return found
