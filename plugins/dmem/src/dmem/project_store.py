"""A project's own store: applying decision events to the derived graph, and reading it back.

Every function takes an open connection; the caller owns the transaction. `apply` is pure with respect to the
event: it never reads the clock, never makes ids and never looks outside this store.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any, Final

from dmem import topics
from dmem.events import Event, dump

TEXT_FIELDS: Final[tuple[str, ...]] = ("title", "decision", "why", "context", "consequences", "scope")
LINK_BACK: Final[dict[str, str]] = {"supersedes": "superseded_by", "depends_on": "depended_on_by",
                                    "reaffirms": "reaffirmed_by"}


def norm(statement: str) -> str:
    """A problem statement for exact matching: lowercase, single spaces."""
    return " ".join(statement.lower().split())


def apply(conn: sqlite3.Connection, event: Event) -> None:
    """Apply one project event to the derived tables.

    Raises:
        ValueError: the event type is unknown to this version.
    """
    handler = HANDLERS.get(event["type"])
    if handler is None:
        raise ValueError(f"unknown event type {event['type']!r} in a project store")
    handler(conn, event)


def _history(conn: sqlite3.Connection, decision_id: str, event: Event, change: dict[str, Any]) -> None:
    conn.execute("INSERT OR IGNORE INTO decision_history(decision_id, seq, event_id, at, change) VALUES(?, ?, ?, ?, ?)",
                 (decision_id, event["seq"], event["id"], event["at"], dump(change)))


def _ensure_topics(conn: sqlite3.Connection, keys: list[str]) -> None:
    """Every topic key and its ancestors exist, each linked to its parent."""
    for key in topics.with_ancestors(keys):
        conn.execute("INSERT OR IGNORE INTO topics(key) VALUES(?)", (key,))
        parents = topics.parents(key)
        if parents:
            conn.execute("INSERT OR IGNORE INTO topic_parents(child, parent) VALUES(?, ?)", (key, parents[-1]))


def _set_topics(conn: sqlite3.Connection, decision_id: str, keys: list[str]) -> None:
    """Replace a decision's topics: the first is primary, the rest secondary."""
    _ensure_topics(conn, keys)
    conn.execute("DELETE FROM decision_topics WHERE decision_id = ?", (decision_id,))
    conn.executemany("INSERT INTO decision_topics(decision_id, topic_key, role) VALUES(?, ?, ?)",
                     [(decision_id, key, "primary" if n == 0 else "secondary") for n, key in enumerate(keys)])


def _ensure_problem(conn: sqlite3.Connection, problem: dict[str, str]) -> None:
    conn.execute("INSERT OR IGNORE INTO problems(id, statement, norm) VALUES(?, ?, ?)",
                 (problem["id"], problem["statement"], norm(problem["statement"])))


def _recorded(conn: sqlite3.Connection, event: Event) -> None:
    data = event["data"]
    d, when, ctx, src = data["decision"], data["decision"]["when"], data["context"], data["source"]
    _ensure_problem(conn, data["problem"])
    conn.execute("INSERT OR IGNORE INTO contexts(id, name, started_at) VALUES(?, ?, ?)", (ctx["id"], ctx["name"], when["start"]))
    conn.execute("UPDATE contexts SET started_at = min(started_at, ?) WHERE id = ?", (when["start"], ctx["id"]))
    conn.execute("INSERT OR IGNORE INTO sources(id, kind, ref, hash) VALUES(?, ?, ?, ?)",
                 (src["id"], src["kind"], src.get("ref"), src.get("hash")))
    conn.execute("""INSERT OR IGNORE INTO decisions(id, title, problem, problem_id, decision, why, context, consequences, rejected,
        scope, status, review, decided_by, approved_by, decided_at, precision, decided_start, decided_end, valid_until,
        recorded_at, context_id, source_id, note, primary_topic)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'accepted', ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, NULL, ?)""",
                 (d["id"], d["title"], data["problem"]["statement"], data["problem"]["id"], d["decision"], d["why"],
                  d.get("context"), d.get("consequences"), dump(d.get("rejected", [])), d["scope"], d["review"],
                  d["decided_by"], d.get("approved_by"), when["shown"], when["precision"], when["start"], when["end"], event["at"], ctx["id"],
                  src["id"], data["topics"][0]))
    _set_topics(conn, d["id"], data["topics"])
    for actor in data.get("actors", []):
        conn.execute("INSERT OR IGNORE INTO actors(id, kind, name, model) VALUES(?, ?, ?, ?)",
                     (actor["id"], actor["kind"], actor["name"], actor.get("model")))
        conn.execute("INSERT OR IGNORE INTO decision_actors(decision_id, actor_id, role) VALUES(?, ?, ?)",
                     (d["id"], actor["id"], actor["role"]))
    _history(conn, d["id"], event, {"kind": "recorded"})
    for link in data.get("links", []):
        _link(conn, event, d["id"], link["kind"], link["to"], when["start"])


def _link(conn: sqlite3.Connection, event: Event, from_id: str, kind: str, to_id: str, at: str) -> None:
    """Store a link. A supersede from a confirmed decision closes the target (status superseded, valid until the new
    decision's time); one from an unreviewed decision waits until that decision is confirmed."""
    conn.execute("INSERT OR IGNORE INTO links(from_id, kind, to_id, at) VALUES(?, ?, ?, ?)", (from_id, kind, to_id, at))
    if kind == "supersedes" and _review(conn, from_id) == "confirmed":
        _close(conn, to_id, at)
    _history(conn, from_id, event, {"kind": "linked", "link": kind, "to": to_id})
    _history(conn, to_id, event, {"kind": LINK_BACK[kind], "from": from_id})


def _linked(conn: sqlite3.Connection, event: Event) -> None:
    data = event["data"]
    _link(conn, event, data["from"], data["kind"], data["to"], data["at"])


def _edited(conn: sqlite3.Connection, event: Event) -> None:
    data = event["data"]
    decision_id, field, new = data["id"], data["field"], data["new"]
    if field in TEXT_FIELDS:
        conn.execute(f"UPDATE decisions SET {field} = ? WHERE id = ?", (new, decision_id))
    elif field == "rejected":
        conn.execute("UPDATE decisions SET rejected = ? WHERE id = ?", (dump(new), decision_id))
    elif field == "topics":
        _set_topics(conn, decision_id, new)
        conn.execute("UPDATE decisions SET primary_topic = ? WHERE id = ?", (new[0], decision_id))
    elif field == "problem":
        _ensure_problem(conn, data["problem"])
        conn.execute("UPDATE decisions SET problem = ?, problem_id = ? WHERE id = ?",
                     (new, data["problem"]["id"], decision_id))
    else:
        raise ValueError(f"field {field!r} cannot be edited")
    _history(conn, decision_id, event, {"kind": "edited", "field": field, "old": data["old"], "new": new})


def _deprecated(conn: sqlite3.Connection, event: Event) -> None:
    data = event["data"]
    conn.execute("UPDATE decisions SET status = 'deprecated', valid_until = ?, note = ? WHERE id = ?",
                 (data["until"], data.get("note"), data["id"]))
    _history(conn, data["id"], event, {"kind": "deprecated", "until": data["until"], "note": data.get("note")})


def _retracted(conn: sqlite3.Connection, event: Event) -> None:
    conn.execute("UPDATE decisions SET status = 'retracted' WHERE id = ?", (event["data"]["id"],))
    _history(conn, event["data"]["id"], event, {"kind": "retracted"})


def _review(conn: sqlite3.Connection, decision_id: str) -> str | None:
    row = conn.execute("SELECT review FROM decisions WHERE id = ?", (decision_id,)).fetchone()
    return row[0] if row else None


def _close(conn: sqlite3.Connection, decision_id: str, at: str) -> bool:
    """Supersede an accepted decision at `at`; True when it was accepted until now."""
    done = conn.execute("UPDATE decisions SET status = 'superseded', valid_until = ? WHERE id = ? AND status = 'accepted'",
                        (at, decision_id))
    return done.rowcount > 0


def _confirmed(conn: sqlite3.Connection, event: Event) -> None:
    """Mark the decision reviewed; the supersedes it was waiting on now take effect (unless it was retracted)."""
    decision_id = event["data"]["id"]
    conn.execute("UPDATE decisions SET review = 'confirmed' WHERE id = ?", (decision_id,))
    _history(conn, decision_id, event, {"kind": "confirmed"})
    row = conn.execute("SELECT status FROM decisions WHERE id = ?", (decision_id,)).fetchone()
    if row and row[0] != "retracted":
        for to_id, at in conn.execute("SELECT to_id, at FROM links WHERE from_id = ? AND kind = 'supersedes'",
                                      (decision_id,)).fetchall():
            if _close(conn, to_id, at):                # its history (and so its version) shows why it changed
                _history(conn, to_id, event, {"kind": "closed", "by": decision_id})


def _pruned(_conn: sqlite3.Connection, _event: Event) -> None:
    """A prune's record (its ids and filters); the pruned decisions' own events are already gone."""


HANDLERS: Final[dict[str, Callable[[sqlite3.Connection, Event], None]]] = {
    "decision.recorded": _recorded, "decision.edited": _edited, "decision.deprecated": _deprecated,
    "decision.retracted": _retracted, "decision.linked": _linked, "decision.confirmed": _confirmed,
    "store.pruned": _pruned,
}


# ---------------------------------------------------------------- reading

def decision(conn: sqlite3.Connection, decision_id: str) -> dict[str, Any] | None:
    """One decision as a dict (rejected decoded, topics listed), or None."""
    row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
    if row is None:
        return None
    out = {k: row[k] for k in row.keys() if k != "rid"}
    out["rejected"] = json.loads(out["rejected"])
    out["topics"] = topics_of(conn, decision_id)
    return out


def topics_of(conn: sqlite3.Connection, decision_id: str) -> list[str]:
    """A decision's topic keys, primary first."""
    rows = conn.execute("SELECT topic_key FROM decision_topics WHERE decision_id = ? ORDER BY role = 'secondary', topic_key",
                        (decision_id,))
    return [r[0] for r in rows]


def decision_ids(conn: sqlite3.Connection) -> list[str]:
    """Every decision id in this store."""
    return [r[0] for r in conn.execute("SELECT id FROM decisions ORDER BY id")]


def version(conn: sqlite3.Connection, decision_id: str) -> str:
    """The decision's version, opaque to callers: the sequence number and id of the last event that changed it
    (directly or, like a confirmation closing it, indirectly), "" when none did. The event id is unique across
    histories, so a version never repeats after a restore."""
    row = conn.execute("SELECT seq, event_id FROM decision_history WHERE decision_id = ? ORDER BY seq DESC LIMIT 1",
                       (decision_id,)).fetchone()
    return f"{row[0]}-{row[1]}" if row else ""


def incoming(conn: sqlite3.Connection, decision_id: str) -> list[str]:
    """The decisions that link to this one (any kind)."""
    return [r[0] for r in conn.execute("SELECT DISTINCT from_id FROM links WHERE to_id = ? ORDER BY from_id",
                                       (decision_id,))]


def links_of(conn: sqlite3.Connection, decision_id: str) -> dict[str, list[str]]:
    """{kind: [ids]} for links out of a decision and back-links into it (superseded_by, ...)."""
    out: dict[str, list[str]] = {}
    for kind, to_id in conn.execute("SELECT kind, to_id FROM links WHERE from_id = ? ORDER BY at, to_id", (decision_id,)):
        out.setdefault(kind, []).append(to_id)
    for kind, from_id in conn.execute("SELECT kind, from_id FROM links WHERE to_id = ? ORDER BY at, from_id", (decision_id,)):
        out.setdefault(LINK_BACK[kind], []).append(from_id)
    return out


def history(conn: sqlite3.Connection, decision_id: str) -> list[dict[str, Any]]:
    """The decision's history entries in order, each with its time and change."""
    rows = conn.execute("SELECT at, change FROM decision_history WHERE decision_id = ? ORDER BY seq, change", (decision_id,))
    return [{"at": at, **json.loads(change)} for at, change in rows]


def find_problem(conn: sqlite3.Connection, statement: str) -> str | None:
    """The id of this project's Problem with the same normalized statement, or None."""
    row = conn.execute("SELECT id FROM problems WHERE norm = ?", (norm(statement),)).fetchone()
    return row[0] if row else None


def problem_exists(conn: sqlite3.Connection, problem_id: str) -> bool:
    """True when this project has a Problem with that id."""
    return conn.execute("SELECT 1 FROM problems WHERE id = ?", (problem_id,)).fetchone() is not None


def find_context(conn: sqlite3.Connection, name: str) -> str | None:
    """The id of this project's Context with that name, or None."""
    row = conn.execute("SELECT id FROM contexts WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def context_name(conn: sqlite3.Connection, context_id: str) -> str | None:
    """A Context's name."""
    row = conn.execute("SELECT name FROM contexts WHERE id = ?", (context_id,)).fetchone()
    return row[0] if row else None


def descendants(conn: sqlite3.Connection, key: str, depth: int = 8) -> list[str]:
    """The topic and every topic below it through PART_OF, to `depth` levels."""
    rows = conn.execute("""WITH RECURSIVE below(key, level) AS (
            SELECT ?, 0 UNION SELECT tp.child, below.level + 1 FROM topic_parents tp JOIN below ON tp.parent = below.key
            WHERE below.level < ?) SELECT DISTINCT key FROM below""", (key, depth))
    return sorted(r[0] for r in rows)


def source(conn: sqlite3.Connection, source_id: str) -> dict[str, Any]:
    """A decision's source pointer."""
    row = conn.execute("SELECT kind, ref, hash FROM sources WHERE id = ?", (source_id,)).fetchone()
    return {k: row[k] for k in ("kind", "ref", "hash") if row[k] is not None} if row else {}


def actors_of(conn: sqlite3.Connection, decision_id: str) -> list[dict[str, Any]]:
    """Who proposed and who decided."""
    rows = conn.execute("""SELECT a.kind, a.name, a.model, da.role FROM decision_actors da JOIN actors a ON a.id = da.actor_id
        WHERE da.decision_id = ? ORDER BY da.role, a.kind""", (decision_id,))
    return [{k: r[k] for k in ("kind", "name", "model", "role") if r[k] is not None} for r in rows]
