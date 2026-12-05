"""Finding the current project's history and reading it as turns (harvest spec, design D2).

A source belongs to the project when its working folder is inside one of the project's folders. Claude Code
transcripts and their memory folders live under `CLAUDE_CONFIG_DIR` (default `~/.claude`), Codex sessions under
`CODEX_HOME` (default `~/.codex`); instruction files and OpenSpec designs are read from the project's own folder.
Nothing read here leaves this module except as turns of the project's own sources.
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dmem import base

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
    """One file of history: its kind (a source pointer kind) and path."""

    kind: str
    path: Path


def claude_root() -> Path:
    """Where Claude Code keeps its projects folder."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def codex_root() -> Path:
    """Where Codex keeps its sessions folder."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def slug(path: str) -> str:
    """Claude Code's folder name for a project path: every character other than a letter or digit becomes `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def inside(folder: str | None, roots: list[str]) -> bool:
    """True when `folder` is one of `roots` or below one of them."""
    if not folder:
        return False
    return any(folder == r or folder.startswith(r.rstrip("/\\") + os.sep) for r in roots)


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

def claude_transcripts(roots: list[str]) -> list[Path]:
    """This project's Claude Code transcripts: in a folder named after a project path, or whose cwd is inside it."""
    projects = claude_root() / "projects"
    names = {slug(r) for r in roots}
    candidates = sorted(projects.glob("*/*.jsonl")) if projects.is_dir() else []
    candidates += [p for p in queued_paths() if p.suffix == ".jsonl" and "sessions" not in p.parts]
    out = []
    for path in dict.fromkeys(candidates):
        if path.parent.name in names or inside(_claude_cwd(path), roots):
            out.append(path)
    return out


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


def claude_memory(roots: list[str]) -> list[Path]:
    """This project's agent memory files (not the index), in the memory folder named after a project path."""
    projects = claude_root() / "projects"
    folders = [projects / slug(r) / "memory" for r in roots]
    return [p for f in folders if f.is_dir() for p in sorted(f.glob("*.md")) if p.name != "MEMORY.md"]


# ---------------------------------------------------------------- Codex

def codex_sessions(roots: list[str]) -> list[Path]:
    """This project's Codex sessions: rollouts whose session_meta cwd is inside a project folder."""
    sessions = codex_root() / "sessions"
    candidates = sorted(sessions.glob("**/rollout-*.jsonl")) if sessions.is_dir() else []
    candidates += [p for p in queued_paths() if p.name.startswith("rollout-")]
    return [p for p in dict.fromkeys(candidates) if inside(_codex_cwd(p), roots)]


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
    """The project's instruction files that exist."""
    return [folder / name for name in INSTRUCTION_FILES if (folder / name).is_file()]


def design_files(folder: Path) -> list[Path]:
    """The project's OpenSpec design notes, archived changes included."""
    changes = folder / "openspec" / "changes"
    return sorted(changes.glob("**/design.md")) if changes.is_dir() else []


def discover(roots: list[str], folder: Path) -> list[Source]:
    """Every source file of this project (conversations are read as turns later, and only when needed)."""
    found = [Source("claude-transcript", p) for p in claude_transcripts(roots)]
    found += [Source("codex-session", p) for p in codex_sessions(roots)]
    found += [Source("memory", p) for p in claude_memory(roots)]
    found += [Source("doc", p) for p in instruction_files(folder)]
    found += [Source("openspec", p) for p in design_files(folder)]
    return found
