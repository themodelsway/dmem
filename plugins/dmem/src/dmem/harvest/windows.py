"""Cutting sources into windows: anchors found by cheap rules, redacted text, stable ids (harvest spec, D1, D3, D4).

A window is the text around one likely decision, at most `MAX_CHARS` characters, with its source pointer and time.
The agent reads windows and decides whether they hold a decision; nothing here calls a model.
"""
from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from dmem import base
from dmem.harvest import sources
from dmem.harvest.sources import Source, Turn

MAX_CHARS: Final[int] = 1500
BEFORE_CHARS: Final[int] = 500
RULE: Final[re.Pattern[str]] = re.compile(
    r"\b(always|never|don't|do not|from now on|instead( of)?|rather than|prefer|let's (go|use|keep|switch)|"
    r"go with|switch to|stop using|stick (to|with)|we (will|should) use|must not|no more)\b", re.I)
APPROVAL: Final[re.Pattern[str]] = re.compile(
    r"^\s*(yes|yep|yeah|ok|okay|sure|go ahead|do it|sounds good|agreed|lgtm|approved?|go|correct)\b", re.I)
PROPOSAL: Final[re.Pattern[str]] = re.compile(r"\b(recommend|suggest|propose|option|should we|shall i|i'd go)\b", re.I)
SECRET_NAME: Final[str] = (r"(?<![A-Za-z0-9])[\w.-]*(?:password|passwd|pwd|secret|token|api[_ -]?key|access[_ -]?key|"
                           r"private[_ -]?key|credentials?)[\w.-]*")
"""A field name that holds a secret (`password`, `DB_PASSWORD`, `"client_secret"`, `api-key`), in any case."""
SECRETS: Final[list[tuple[re.Pattern[str], str]]] = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S), "[private key]"),
    (re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{16,}"), "[key]"),
    (re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"), "[key]"),
    (re.compile(r"\b(ghp|gho|ghs|ghu|github_pat|glpat)_[A-Za-z0-9_]{16,}"), "[token]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "[token]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[token]"),
    (re.compile(rf"(?im)({SECRET_NAME}[\"']?\s*[:=]\s*)[|>][-+]?[ \t]*\n(?:[ \t]+\S.*(?:\n|$))+"),
     r"\1[redacted]\n"),
    (re.compile(rf"(?i)({SECRET_NAME}[\"']?\s*[:=]\s*)(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[^\s,;}}]+)"),
     r"\1[redacted]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), "[hex]"),
]


def redact(text: str) -> str:
    """Text with secrets, keys, tokens, email addresses and long hex strings replaced, and the home folder as `~`."""
    for pattern, mark in SECRETS:
        text = pattern.sub(mark, text)
    return base.hide_home(text)


def cut(text: str, limit: int) -> str:
    """Text shortened to `limit` characters, ending in `…` when cut."""
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def tail(text: str, limit: int) -> str:
    """The last `limit` characters of a text, starting with `…` when cut."""
    return text if len(text) <= limit else "…" + text[-(limit - 1):].lstrip()


def window(source: Source, signal: str, anchor: str, text: str, at: str, precision: str,
           edited: bool = False) -> dict[str, Any]:
    """One window: a stable id from the source and anchor, redacted text, and its source pointer. For a part of a
    file that can be `edited` (a section, a memory file), the id also covers the text, so an edited part is a new
    window; a message in a conversation never changes, so its id stays the same as the conversation grows."""
    clean = cut(redact(text.strip()), MAX_CHARS)
    ref = cut(f"{base.hide_home(str(source.path))}#{anchor}", 300)
    version = f"|{hashlib.sha256(text.strip().encode()).hexdigest()}" if edited else ""
    key = hashlib.sha256(f"{source.kind}|{source.key or source.path}|{anchor}{version}".encode()).hexdigest()[:16].upper()
    return {"id": f"W-{key}", "signal": signal, "at": at, "precision": precision, "text": clean,
            "source": {"kind": source.kind, "ref": ref, "hash": hashlib.sha256(clean.encode()).hexdigest()}}


# ---------------------------------------------------------------- conversations

def conversation(source: Source, turns: list[Turn]) -> list[dict[str, Any]]:
    """Windows of a transcript: answered questions, approved plans, user rules and short approvals."""
    out: list[dict[str, Any]] = []
    said = ""                                          # the assistant's latest text
    asked: dict[str, Turn] = {}
    for turn in turns:
        if turn.role == "assistant" and turn.kind == "text":
            said = turn.text
        elif turn.kind in ("ask", "plan"):
            asked[turn.anchor] = turn
        elif turn.kind in ("answer", "plan-result") and turn.anchor in asked:
            found = _answered(source, asked.pop(turn.anchor), turn)
            out += [found] if found else []
        elif turn.role == "user" and turn.kind == "text":
            found = _user_text(source, said, turn)
            out += [found] if found else []
    return out


def _answered(source: Source, asked: Turn, answer: Turn) -> dict[str, Any] | None:
    """The window of a question and its answer, or of a plan the user approved (None for a refused plan)."""
    if asked.kind == "ask":
        text = f"Agent asked: {asked.text}\nUser answered: {answer.text}"
        return window(source, "ask-answer", asked.anchor, text, answer.at, "exact")
    if answer.failed:
        return None
    return window(source, "plan-approval", asked.anchor, f"Agent's plan, approved by the user:\n{asked.text}",
                  answer.at, "exact")


def _user_text(source: Source, said: str, turn: Turn) -> dict[str, Any] | None:
    """The window of a user rule, or of a short approval after a proposal; None for other messages."""
    if RULE.search(turn.text):
        signal = "rule"
    elif len(turn.text) <= 60 and APPROVAL.match(turn.text) and PROPOSAL.search(said):
        signal = "approval"
    else:
        return None
    before = f"Agent: {tail(redact(said), BEFORE_CHARS)}\n" if said else ""  # redacted whole: a cut can drop a label
    return window(source, signal, turn.anchor, f"{before}User: {turn.text}", turn.at, "exact")


# ---------------------------------------------------------------- files

def file_date(path: Path) -> str:
    """The date of a file: from an archived change folder (`2026-01-02-name`), else its modification day."""
    for part in reversed(path.parts):
        found = re.match(r"(\d{4}-\d{2}-\d{2})-", part)
        if found:
            return found.group(1)
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).date().isoformat()


def sections(text: str, level: int) -> list[tuple[str, str]]:
    """(heading, body) for each heading of exactly `level` hashes; bodies run to the next heading of that level."""
    marker = "#" * level + " "
    out: list[tuple[str, str]] = []
    for block in re.split(rf"(?m)^(?={re.escape(marker)})", text):
        if block.startswith(marker):
            heading, _, body = block.partition("\n")
            out.append((heading[len(marker):].strip(), body.strip()))
    return out


def document(source: Source) -> list[dict[str, Any]]:
    """Windows of a file: memory as one window, instruction files by `##` section, designs by `###` heading."""
    try:
        text = source.path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    day = file_date(source.path)
    if source.kind == "memory":
        body = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S).strip()
        return [window(source, "memory", "file", body, day, "day", edited=True)] if body else []
    level, signal = (3, "design") if source.kind == "openspec" else (2, "instruction")
    return [window(source, signal, re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-"), f"{heading}\n{body}", day, "day",
                   edited=True)
            for heading, body in sections(text, level) if len(body) >= 40]


def of_source(source: Source) -> list[dict[str, Any]]:
    """Every window of one source."""
    if source.kind == "claude-transcript":
        return conversation(source, sources.claude_turns(source.path))
    if source.kind == "codex-session":
        return conversation(source, sources.codex_turns(source.path))
    return document(source)
