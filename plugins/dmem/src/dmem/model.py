"""The decision record: fields, limits, and the validation that turns a raw draft into a clean one.

Validation collects every problem at once, so one command reports them all. Text is trimmed and each run of
whitespace (newlines included) becomes one space before limits are checked; an empty value counts as missing.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Final, NotRequired, TypedDict

from dmem import base, topics

LIMITS: Final[dict[str, int]] = {"title": 80, "problem": 160, "context": 500, "decision": 200, "why": 280,
                                 "consequences": 300, "thread": 120}
SHAPE: Final[dict[str, str]] = {"title": "one line", "thread": "one line", "why": "2-3 lines", "context": "3-5 lines"}
REJECTED_MAX: Final[int] = 3
REJECTED_LIMIT: Final[int] = 80
NOTE_LIMIT: Final[int] = 120
TOPICS_MIN, TOPICS_MAX = 1, 6
DECIDERS: Final[tuple[str, ...]] = ("user", "agent", "agent/<model>")
AGENT_MODEL: Final[re.Pattern[str]] = re.compile(r"agent/[a-z0-9][a-z0-9.-]{0,39}")
APPROVERS: Final[tuple[str, ...]] = ("user",)
SCOPES: Final[tuple[str, ...]] = ("tech", "project")
STATUSES: Final[tuple[str, ...]] = ("accepted", "superseded", "deprecated", "retracted")
PRECISIONS: Final[tuple[str, ...]] = ("exact", "day", "month")
LINK_KINDS: Final[tuple[str, ...]] = ("supersedes", "depends_on", "reaffirms")
SOURCE_KINDS: Final[tuple[str, ...]] = ("manual", "claude-transcript", "codex-session", "memory", "doc", "openspec")
ACTOR_KINDS: Final[tuple[str, ...]] = ("human", "agent")
REQUIRED: Final[tuple[str, ...]] = ("title", "problem", "context", "decision", "why", "decided_by", "topics")
OPTIONAL: Final[tuple[str, ...]] = ("approved_by", "scope", "consequences", "rejected", "thread", "actors", "decided_at",
                                    "precision", "source", "links", "problem_id")
EDITABLE: Final[tuple[str, ...]] = ("title", "problem", "decision", "why", "context", "consequences", "scope",
                                    "topics", "rejected")


class Actor(TypedDict):
    """Who took part: a human or an agent (with the model it ran, when known)."""

    kind: str
    name: str
    model: NotRequired[str]


class Source(TypedDict):
    """Where a decision came from: a pointer, never the text."""

    kind: str
    ref: NotRequired[str]
    hash: NotRequired[str]


class Link(TypedDict):
    """A link from the new decision to an earlier one of the same project."""

    kind: str
    to: str


class When(TypedDict):
    """A decision time: as shown, its precision, and the start and end (exclusive) of the period it names."""

    shown: str
    precision: str
    start: str
    end: str


class Draft(TypedDict):
    """A validated, normalized decision draft (what `record` stores)."""

    title: str
    problem: str
    decision: str
    why: str
    decided_by: str
    approved_by: str | None
    topics: list[str]
    scope: str
    context: str | None
    consequences: str | None
    rejected: list[str]
    thread: str | None
    actors: list[Actor]
    when: When
    source: Source
    links: list[Link]
    problem_id: str | None


def clean(value: Any) -> str | None:
    """Text trimmed, with each whitespace run made one space; None when empty or not text."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text or None


def length_error(field: str, text: str, limit: int) -> str | None:
    """The message for an over-long field, or None."""
    if len(text) <= limit:
        return None
    shape = f" ({SHAPE[field]})" if field in SHAPE else ""
    return f"{field} is {len(text)} characters; keep it to {limit}{shape}"


# ---------------------------------------------------------------- dates

def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _next_month(moment: datetime) -> datetime:
    return moment.replace(year=moment.year + (moment.month == 12), month=moment.month % 12 + 1)


def parse_when(value: Any, precision: Any = None) -> When:
    """A decision time from `YYYY-MM`, `YYYY-MM-DD` or an ISO timestamp with a time zone; now when missing.

    An explicit `precision` may make the time coarser (exact to day to month), never finer.

    Raises:
        ValueError: the text is not one of those forms, has no time zone, or the precision is invalid.
    """
    if value is None:
        moment = base.now()
        found = "exact"
    elif not isinstance(value, str):
        raise ValueError("decided_at must be text such as 2026-11-27")
    else:
        moment, found = _parse_text(value.strip())
    wanted = found if precision is None else precision
    if wanted not in PRECISIONS:
        raise ValueError(f"precision must be one of {', '.join(PRECISIONS)}")
    if PRECISIONS.index(wanted) < PRECISIONS.index(found):
        raise ValueError(f"{value} is only precise to the {found}; it cannot be {wanted}")
    return _period(moment, wanted)


def _parse_text(text: str) -> tuple[datetime, str]:
    """(UTC moment, precision found) for the three accepted forms."""
    try:
        if len(text) == 7:
            return datetime.strptime(text, "%Y-%m").replace(tzinfo=UTC), "month"
        if len(text) == 10:
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=UTC), "day"
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{text!r} is not a date: use 2026-05, 2026-05-03 or an ISO time with a "
                         "time zone") from exc
    if moment.tzinfo is None:
        raise ValueError(f"{text!r} needs a time zone, such as 2026-11-27T10:00:00+00:00")
    return moment.astimezone(UTC), "exact"


def _period(moment: datetime, precision: str) -> When:
    """The When for a moment at a precision."""
    if precision == "month":
        start = moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return When(shown=start.strftime("%Y-%m"), precision="month", start=_iso(start), end=_iso(_next_month(start)))
    if precision == "day":
        start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
        return When(shown=start.strftime("%Y-%m-%d"), precision="day", start=_iso(start),
                    end=_iso(start + timedelta(days=1)))
    start = moment.replace(microsecond=0)
    return When(shown=_iso(start), precision="exact", start=_iso(start), end=_iso(start + timedelta(seconds=1)))


def period_of(text: str) -> tuple[str, str]:
    """(start, end) in UTC ISO for a date or year-month given on the command line (`--since`, `--as-of`).

    Raises:
        ValueError: the text is not a date, a year-month, or an ISO time with a time zone.
    """
    when = parse_when(text)
    return when["start"], when["end"]


# ---------------------------------------------------------------- field checks

def _text_field(raw: dict[str, Any], field: str, required: bool, errors: list[str]) -> str | None:
    """A cleaned text field, adding a message to `errors` when it is missing, not text or too long."""
    value = raw.get(field)
    text = clean(value)
    if value is not None and not isinstance(value, str):
        errors.append(f"{field} must be text")
        return None
    if text is None:
        if required:
            errors.append(f"{field} is required")
        return None
    problem = length_error(field, text, LIMITS[field])
    if problem:
        errors.append(problem)
    return text


def check_topics(value: Any, errors: list[str]) -> list[str]:
    """Normalized, de-duplicated topic keys (1 to 6)."""
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        errors.append("topics must be a list of topic names, such as [\"area-a/item-a\"]")
        return []
    keys: list[str] = []
    for item in value:
        try:
            key = topics.normalize(item)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if key not in keys:
            keys.append(key)
    if not TOPICS_MIN <= len(value) <= TOPICS_MAX:
        errors.append(f"topics needs {TOPICS_MIN} to {TOPICS_MAX} topics, not {len(value)}")
    return keys


def check_rejected(value: Any, errors: list[str]) -> list[str]:
    """Cleaned rejected alternatives: at most 3, each at most 80 characters."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        errors.append("rejected must be a list of short texts")
        return []
    items = [t for t in (clean(v) for v in value) if t]
    if len(items) > REJECTED_MAX:
        errors.append(f"rejected allows at most {REJECTED_MAX} items, not {len(items)}")
    for n, item in enumerate(items, 1):
        if len(item) > REJECTED_LIMIT:
            errors.append(f"rejected item {n} is {len(item)} characters; keep it to {REJECTED_LIMIT}")
    return items


def _choice(raw: dict[str, Any], field: str, allowed: tuple[str, ...], default: str | None,
            errors: list[str]) -> str:
    """A value that must be one of `allowed` (or the default when missing)."""
    value = raw.get(field)
    if value is None and default is not None:
        return default
    if value not in allowed:
        errors.append(f"{field} must be one of {', '.join(allowed)}" if value is not None else f"{field} is required")
        return default or allowed[0]
    return str(value)


def check_deciders(raw: dict[str, Any], errors: list[str]) -> tuple[str, str | None]:
    """(decided_by, approved_by): `user`, `agent` or `agent/<model>`; an agent's decision may be approved by the user."""
    by, approved = raw.get("decided_by"), raw.get("approved_by")
    if by is None:
        errors.append("decided_by is required")
    elif not isinstance(by, str) or not (by in ("user", "agent") or AGENT_MODEL.fullmatch(by)):
        errors.append(f"decided_by must be one of {', '.join(DECIDERS)}, where <model> is a short lowercase name "
                      "such as claude-opus-5.5")
    if approved is None:
        return str(by or "user"), None
    if approved not in APPROVERS:
        errors.append(f"approved_by must be {' or '.join(APPROVERS)}")
    elif by == "user":
        errors.append("approved_by applies only when an agent decided")
    return str(by or "user"), str(approved)


def check_actors(value: Any, errors: list[str]) -> list[Actor]:
    """Actors as given: kind human or agent, a name, and an optional model."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        errors.append("actors must be a list of objects with kind and name")
        return []
    out: list[Actor] = []
    for item in value:
        name, model = clean(item.get("name")), clean(item.get("model"))
        if not _actor_ok(item, name, model):
            errors.append("each actor needs kind (human or agent) and a short name, and may have a model")
            continue
        actor: Actor = {"kind": item["kind"], "name": name or ""}
        if model:
            actor["model"] = model
        out.append(actor)
    return out


def _actor_ok(item: dict[str, Any], name: str | None, model: str | None) -> bool:
    """True when an actor object has only known keys, a valid kind and short name and model."""
    if set(item) - {"kind", "name", "model"} or item.get("kind") not in ACTOR_KINDS:
        return False
    return bool(name) and len(name or "") <= 80 and len(model or "") <= 80


def check_source(value: Any, errors: list[str]) -> Source:
    """The source pointer (kind, and optional ref and hash); manual when missing."""
    if value is None:
        return {"kind": "manual"}
    if not isinstance(value, dict) or set(value) - {"kind", "ref", "hash"} or value.get("kind") not in SOURCE_KINDS:
        errors.append(f"source needs kind (one of {', '.join(SOURCE_KINDS)}) and may have ref and hash, nothing else")
        return {"kind": "manual"}
    source: Source = {"kind": value["kind"]}
    for key, limit in (("ref", 300), ("hash", 128)):
        text = clean(value.get(key))
        if text and len(text) > limit:
            errors.append(f"source {key} is {len(text)} characters; keep it to {limit}")
        elif text:
            source[key] = text
    return source


def check_links(value: Any, errors: list[str]) -> list[Link]:
    """Links to earlier decisions: kind supersedes, depends_on or reaffirms, and the target id."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        errors.append("links must be a list of objects with kind and to")
        return []
    out: list[Link] = []
    for item in value:
        target = clean(item.get("to"))
        if set(item) - {"kind", "to"} or item.get("kind") not in LINK_KINDS or not target:
            errors.append(f"each link needs kind (one of {', '.join(LINK_KINDS)}) and to (a decision id)")
            continue
        out.append({"kind": item["kind"], "to": target})
    return out


# ---------------------------------------------------------------- drafts

def validate(raw: Any) -> tuple[Draft | None, list[str]]:
    """(clean draft, []) for a valid raw draft, else (None, every problem found)."""
    if not isinstance(raw, dict):
        return None, ["a decision must be a JSON object"]
    errors = [f"{key} is not a decision field" for key in raw if key not in REQUIRED + OPTIONAL]
    texts = {f: _text_field(raw, f, f in REQUIRED, errors) for f in LIMITS}
    draft_topics = check_topics(raw.get("topics"), errors) if "topics" in raw else []
    if "topics" not in raw:
        errors.append("topics is required")
    when = _when(raw, errors)
    problem_id = clean(raw.get("problem_id"))
    decided_by, approved_by = check_deciders(raw, errors)
    draft: Draft = {
        "title": texts["title"] or "", "problem": texts["problem"] or "", "decision": texts["decision"] or "",
        "why": texts["why"] or "", "context": texts["context"], "consequences": texts["consequences"],
        "thread": texts["thread"], "topics": draft_topics,
        "decided_by": decided_by, "approved_by": approved_by,
        "scope": _choice(raw, "scope", SCOPES, "project", errors),
        "rejected": check_rejected(raw.get("rejected"), errors), "actors": check_actors(raw.get("actors"), errors),
        "when": when, "source": check_source(raw.get("source"), errors), "links": check_links(raw.get("links"), errors),
        "problem_id": problem_id,
    }
    return (None, errors) if errors else (draft, [])


def _when(raw: dict[str, Any], errors: list[str]) -> When:
    """The decision time, adding a message to `errors` when it is invalid."""
    try:
        return parse_when(raw.get("decided_at"), raw.get("precision"))
    except ValueError as exc:
        errors.append(f"decided_at {exc}")
        return parse_when(None)


def validate_batch(raw: Any) -> tuple[list[Draft], list[str]]:
    """Drafts from one object or a list of objects; every error is prefixed with its 1-based item number for a list.

    The result has either all drafts and no errors, or errors (and the drafts are not to be stored).
    """
    if isinstance(raw, list):
        if not raw:
            return [], ["the list holds no decisions"]
        drafts: list[Draft] = []
        errors: list[str] = []
        for n, item in enumerate(raw, 1):
            draft, problems = validate(item)
            errors.extend(f"[{n}] {p}" for p in problems)
            if draft:
                drafts.append(draft)
        return (drafts, []) if not errors else ([], errors)
    draft, problems = validate(raw)
    return ([draft], []) if draft else ([], problems)


def edit_value(field: str, value: str) -> Any:
    """The checked, normalized new value of an editable field given as command-line text.

    `topics` takes a comma-separated list; `rejected` a JSON list or a single text.

    Raises:
        ValueError: the field cannot be edited, or the value breaks its limits (the message says which).
    """
    if field not in EDITABLE:
        raise ValueError(f"{field} cannot be edited; editable fields: {', '.join(EDITABLE)}")
    errors: list[str] = []
    if field == "topics":
        result: Any = check_topics([v for v in value.split(",") if v.strip()], errors)
    elif field == "rejected":
        result = check_rejected(_list_value(value), errors)
    elif field == "scope":
        result = _choice({"scope": value.strip()}, "scope", SCOPES, None, errors)
    else:
        result = _text_field({field: value}, field, field in REQUIRED, errors)
    if errors:
        raise ValueError("; ".join(errors))
    return result


def _list_value(value: str) -> Any:
    """A JSON list given as text, or the text as a one-item list."""
    text = value.strip()
    if text.startswith("["):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    return [text] if text else []


def note_value(text: str | None) -> str | None:
    """A cleaned deprecation note.

    Raises:
        ValueError: it is longer than NOTE_LIMIT characters.
    """
    note = clean(text)
    if note and len(note) > NOTE_LIMIT:
        raise ValueError(f"note is {len(note)} characters; keep it to {NOTE_LIMIT}")
    return note
