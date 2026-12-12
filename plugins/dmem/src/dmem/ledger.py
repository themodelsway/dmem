"""Every project's decisions in the one database: applying decision events to the derived graph, and reading it back.

This module and `dmem.search` are the scoping layer (project-isolation spec): they are the only code that reads the
decision tables, and every read names what it may see, either one project (`project_id`) or a `Scope`. A command
gets its scope from the workspace: its own project, plus the shared tech decisions of the projects its
`.dmem/config.toml` refers to. `tests/meta/test_isolation_layer.py` keeps every other module away from these tables.

Every function takes an open connection; the caller owns the transaction. `apply` is pure with respect to the
event: it never reads the clock, never makes ids and never looks at another project's rows.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from dmem import events
from dmem.events import Event, dump

TEXT_FIELDS: Final[tuple[str, ...]] = ("title", "decision", "why", "context", "consequences", "scope")
SEARCHED: Final[tuple[str, ...]] = ("title", "problem", "decision")
HIDDEN: Final[tuple[str, ...]] = ("rid", "words", "problem_words")   # bookkeeping columns, never shown
LINK_BACK: Final[dict[str, str]] = {"supersedes": "superseded_by", "depends_on": "depended_on_by",
                                    "reaffirms": "reaffirmed_by"}


@dataclass(frozen=True)
class Scope:
    """What one read may see: every decision of the `own` projects, and the shared tech decisions (tech scope, not
    retracted, the project sharing `tech`) of the `shared` projects. Nothing else is ever selected."""

    own: tuple[str, ...] = ()
    shared: tuple[str, ...] = ()

    def clause(self, alias: str = "t") -> tuple[str, list[Any]]:
        """An SQL condition on the decisions table under `alias` that keeps only rows in this scope."""
        parts, params = [], []
        if self.own:
            parts.append(f"{alias}.project_id IN ({', '.join('?' * len(self.own))})")
            params += list(self.own)
        if self.shared:
            parts.append(f"({alias}.project_id IN ({', '.join('?' * len(self.shared))}) AND {alias}.scope = 'tech' "
                         f"AND {alias}.status != 'retracted' AND {alias}.project_id IN "
                         "(SELECT id FROM projects WHERE sharing = 'tech'))")
            params += list(self.shared)
        return ("(" + " OR ".join(parts) + ")" if parts else "0"), params

    def projects(self) -> tuple[str, ...]:
        """Every project this scope touches."""
        return tuple(dict.fromkeys(self.own + self.shared))


def norm(statement: str) -> str:
    """A problem statement for exact matching: lowercase, single spaces."""
    return " ".join(statement.lower().split())


def words(text: str) -> list[str]:
    """The words of a text as search sees them: lowercase letters and digits, in order (repeats kept)."""
    return re.findall(r"[a-z0-9]+", text.lower())


def _count_words(conn: sqlite3.Connection, project_id: str, decision_id: str) -> None:
    """Store how many words the searched columns hold, and the problem alone (search statistics)."""
    row = conn.execute("SELECT title, problem, decision FROM decisions WHERE id = ? AND project_id = ?",
                       (decision_id, project_id)).fetchone()
    if row is not None:
        conn.execute("UPDATE decisions SET words = ?, problem_words = ? WHERE id = ? AND project_id = ?",
                     (len(words(" ".join(row))), len(words(row[1])), decision_id, project_id))


def apply(conn: sqlite3.Connection, event: Event) -> None:
    """Apply one decision event to the derived tables.

    Raises:
        ValueError: the event type is unknown to this version.
    """
    handler = HANDLERS.get(event["type"])
    if handler is None:
        raise ValueError(f"unknown decision event type {event['type']!r}")
    handler(conn, event)


def _history(conn: sqlite3.Connection, decision_id: str, event: Event, change: dict[str, Any]) -> None:
    conn.execute("""INSERT OR IGNORE INTO decision_history(project_id, decision_id, seq, event_id, at, change)
        VALUES(?, ?, ?, ?, ?, ?)""", (event["project"], decision_id, event["seq"], event["id"], event["at"], dump(change)))


def _set_topics(conn: sqlite3.Connection, project_id: str, decision_id: str, keys: list[str]) -> None:
    """Replace a decision's topics: the first is primary, the rest secondary."""
    conn.execute("DELETE FROM decision_topics WHERE project_id = ? AND decision_id = ?", (project_id, decision_id))
    conn.executemany("INSERT INTO decision_topics(project_id, decision_id, topic_key, role) VALUES(?, ?, ?, ?)",
                     [(project_id, decision_id, key, "primary" if n == 0 else "secondary") for n, key in enumerate(keys)])


def _ensure_problem(conn: sqlite3.Connection, project_id: str, problem: dict[str, str]) -> None:
    conn.execute("INSERT OR IGNORE INTO problems(id, project_id, statement, norm) VALUES(?, ?, ?, ?)",
                 (problem["id"], project_id, problem["statement"], norm(problem["statement"])))


def _recorded(conn: sqlite3.Connection, event: Event) -> None:
    data, pid = event["data"], event["project"]
    d, when, ctx, src = data["decision"], data["decision"]["when"], data["context"], data["source"]
    _ensure_problem(conn, pid, data["problem"])
    conn.execute("INSERT OR IGNORE INTO contexts(id, project_id, name, started_at) VALUES(?, ?, ?, ?)",
                 (ctx["id"], pid, ctx["name"], when["start"]))
    conn.execute("UPDATE contexts SET started_at = min(started_at, ?) WHERE id = ? AND project_id = ?",
                 (when["start"], ctx["id"], pid))
    conn.execute("INSERT OR IGNORE INTO sources(id, project_id, kind, ref, hash) VALUES(?, ?, ?, ?, ?)",
                 (src["id"], pid, src["kind"], src.get("ref"), src.get("hash")))
    conn.execute("""INSERT OR IGNORE INTO decisions(id, project_id, title, problem, problem_id, decision, why, context,
        consequences, rejected, scope, status, review, decided_by, approved_by, decided_at, precision, decided_start,
        decided_end, valid_until, recorded_at, context_id, source_id, note, primary_topic)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'accepted', ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, NULL, ?)""",
                 (d["id"], pid, d["title"], data["problem"]["statement"], data["problem"]["id"], d["decision"], d["why"],
                  d.get("context"), d.get("consequences"), dump(d.get("rejected", [])), d["scope"], d["review"],
                  d["decided_by"], d.get("approved_by"), when["shown"], when["precision"], when["start"], when["end"],
                  event["at"], ctx["id"], src["id"], data["topics"][0]))
    _set_topics(conn, pid, d["id"], data["topics"])
    _count_words(conn, pid, d["id"])
    for actor in data.get("actors", []):
        conn.execute("INSERT OR IGNORE INTO actors(project_id, id, kind, name, model) VALUES(?, ?, ?, ?, ?)",
                     (pid, actor["id"], actor["kind"], actor["name"], actor.get("model")))
        conn.execute("INSERT OR IGNORE INTO decision_actors(project_id, decision_id, actor_id, role) VALUES(?, ?, ?, ?)",
                     (pid, d["id"], actor["id"], actor["role"]))
    _history(conn, d["id"], event, {"kind": "recorded"})
    for link in data.get("links", []):
        _link(conn, event, d["id"], link["kind"], link["to"], when["start"])


def _link(conn: sqlite3.Connection, event: Event, from_id: str, kind: str, to_id: str, at: str) -> None:
    """Store a link. A supersede from a confirmed decision closes the target (status superseded, valid until the new
    decision's time); one from an unreviewed decision waits until that decision is confirmed."""
    pid = event["project"]
    conn.execute("INSERT OR IGNORE INTO links(project_id, from_id, kind, to_id, at) VALUES(?, ?, ?, ?, ?)",
                 (pid, from_id, kind, to_id, at))
    if kind == "supersedes" and _review(conn, pid, from_id) == "confirmed":
        _close(conn, pid, to_id, at)
    _history(conn, from_id, event, {"kind": "linked", "link": kind, "to": to_id})
    _history(conn, to_id, event, {"kind": LINK_BACK[kind], "from": from_id})


def _linked(conn: sqlite3.Connection, event: Event) -> None:
    data = event["data"]
    _link(conn, event, data["from"], data["kind"], data["to"], data["at"])


def _edited(conn: sqlite3.Connection, event: Event) -> None:
    data, pid = event["data"], event["project"]
    decision_id, field, new = data["id"], data["field"], data["new"]
    if field in TEXT_FIELDS:
        conn.execute(f"UPDATE decisions SET {field} = ? WHERE id = ? AND project_id = ?", (new, decision_id, pid))
    elif field == "rejected":
        conn.execute("UPDATE decisions SET rejected = ? WHERE id = ? AND project_id = ?", (dump(new), decision_id, pid))
    elif field == "topics":
        _set_topics(conn, pid, decision_id, new)
        conn.execute("UPDATE decisions SET primary_topic = ? WHERE id = ? AND project_id = ?", (new[0], decision_id, pid))
    elif field == "problem":
        _ensure_problem(conn, pid, data["problem"])
        conn.execute("UPDATE decisions SET problem = ?, problem_id = ? WHERE id = ? AND project_id = ?",
                     (new, data["problem"]["id"], decision_id, pid))
    else:
        raise ValueError(f"field {field!r} cannot be edited")
    if field in SEARCHED:
        _count_words(conn, pid, decision_id)
    _history(conn, decision_id, event, {"kind": "edited", "field": field, "old": data["old"], "new": new})


def _deprecated(conn: sqlite3.Connection, event: Event) -> None:
    data = event["data"]
    conn.execute("UPDATE decisions SET status = 'deprecated', valid_until = ?, note = ? WHERE id = ? AND project_id = ?",
                 (data["until"], data.get("note"), data["id"], event["project"]))
    _history(conn, data["id"], event, {"kind": "deprecated", "until": data["until"], "note": data.get("note")})


def _retracted(conn: sqlite3.Connection, event: Event) -> None:
    conn.execute("UPDATE decisions SET status = 'retracted' WHERE id = ? AND project_id = ?",
                 (event["data"]["id"], event["project"]))
    _history(conn, event["data"]["id"], event, {"kind": "retracted"})


def _review(conn: sqlite3.Connection, project_id: str, decision_id: str) -> str | None:
    row = conn.execute("SELECT review FROM decisions WHERE id = ? AND project_id = ?",
                       (decision_id, project_id)).fetchone()
    return row[0] if row else None


def _close(conn: sqlite3.Connection, project_id: str, decision_id: str, at: str) -> bool:
    """Supersede an accepted decision at `at`; True when it was accepted until now."""
    done = conn.execute("""UPDATE decisions SET status = 'superseded', valid_until = ?
        WHERE id = ? AND project_id = ? AND status = 'accepted'""", (at, decision_id, project_id))
    return done.rowcount > 0


def _confirmed(conn: sqlite3.Connection, event: Event) -> None:
    """Mark the decision reviewed and, for an agent's decision nobody approved, record the user as its approver (the
    user's check is the approval); the supersedes it was waiting on now take effect (unless it was retracted)."""
    decision_id, pid = event["data"]["id"], event["project"]
    conn.execute("""UPDATE decisions SET review = 'confirmed',
        approved_by = CASE WHEN decided_by LIKE 'agent%' AND approved_by IS NULL THEN 'user' ELSE approved_by END
        WHERE id = ? AND project_id = ?""", (decision_id, pid))
    _history(conn, decision_id, event, {"kind": "confirmed"})
    row = conn.execute("SELECT status FROM decisions WHERE id = ? AND project_id = ?", (decision_id, pid)).fetchone()
    if row and row[0] != "retracted":
        for to_id, at in conn.execute("""SELECT to_id, at FROM links WHERE project_id = ? AND from_id = ?
                AND kind = 'supersedes'""", (pid, decision_id)).fetchall():
            if _close(conn, pid, to_id, at):           # its history (and so its version) shows why it changed
                _history(conn, to_id, event, {"kind": "closed", "by": decision_id})


def _pruned(_conn: sqlite3.Connection, _event: Event) -> None:
    """A prune's record (its ids and filters); the pruned decisions' own events are already gone."""


HANDLERS: Final[dict[str, Callable[[sqlite3.Connection, Event], None]]] = {
    "decision.recorded": _recorded, "decision.edited": _edited, "decision.deprecated": _deprecated,
    "decision.retracted": _retracted, "decision.linked": _linked, "decision.confirmed": _confirmed,
    "store.pruned": _pruned,
}
TYPES: Final[frozenset[str]] = frozenset(HANDLERS)

PROJECT_TABLES: Final[tuple[str, ...]] = ("decision_history", "links", "decision_actors", "decision_topics",
                                          "decisions", "actors", "sources", "contexts", "problems")


def clear(conn: sqlite3.Connection, project_id: str) -> None:
    """Delete one project's derived decision rows (before replaying its events again; inside a transaction)."""
    for table in PROJECT_TABLES:
        conn.execute(f"DELETE FROM {table} WHERE project_id = ?", (project_id,))


def replay(conn: sqlite3.Connection, project_id: str, where: str = "the database") -> int:
    """Rebuild one project's decision rows from its events (inside the caller's transaction); return how many."""
    clear(conn, project_id)
    return events.replay(conn, apply, where, project_id, TYPES)


# ---------------------------------------------------------------- one project's decisions

def decision(conn: sqlite3.Connection, project_id: str, decision_id: str) -> dict[str, Any] | None:
    """One decision of the project as a dict (rejected decoded, topics listed), or None."""
    row = conn.execute("SELECT * FROM decisions WHERE id = ? AND project_id = ?", (decision_id, project_id)).fetchone()
    if row is None:
        return None
    out = {k: row[k] for k in row.keys() if k not in HIDDEN}
    out["rejected"] = json.loads(out["rejected"])
    out["topics"] = topics_of(conn, project_id, decision_id)
    return out


def topics_of(conn: sqlite3.Connection, project_id: str, decision_id: str) -> list[str]:
    """A decision's topic keys, primary first."""
    rows = conn.execute("""SELECT topic_key FROM decision_topics WHERE project_id = ? AND decision_id = ?
        ORDER BY role = 'secondary', topic_key""", (project_id, decision_id))
    return [r[0] for r in rows]


def topics_in(conn: sqlite3.Connection, scope: Scope, wanted: list[str]) -> dict[str, list[str]]:
    """{id: topic keys, primary first} of the decisions among `wanted` that are in the scope (few queries)."""
    where, params = scope.clause()
    found: dict[str, list[str]] = {}
    for start in range(0, len(wanted), 500):      # stays under SQLite's limit on parameters
        chunk = wanted[start:start + 500]
        rows = conn.execute(f"""SELECT dt.decision_id, dt.topic_key FROM decision_topics dt
            JOIN decisions t ON t.id = dt.decision_id AND t.project_id = dt.project_id
            WHERE {where} AND t.id IN ({', '.join('?' * len(chunk))})
            ORDER BY dt.decision_id, dt.role = 'secondary', dt.topic_key""", [*params, *chunk])
        for decision_id, key in rows:
            found.setdefault(decision_id, []).append(key)
    return found


def decision_ids(conn: sqlite3.Connection, scope: Scope) -> list[str]:
    """Every decision id in the scope."""
    where, params = scope.clause()
    return [r[0] for r in conn.execute(f"SELECT t.id FROM decisions t WHERE {where} ORDER BY t.id", params)]


def counts(conn: sqlite3.Connection, scope: Scope) -> dict[str, int]:
    """{project id: decisions in the scope}."""
    where, params = scope.clause()
    return {r[0]: r[1] for r in conn.execute(f"SELECT t.project_id, count(*) FROM decisions t WHERE {where} "
                                             "GROUP BY t.project_id", params)}


def version(conn: sqlite3.Connection, project_id: str, decision_id: str) -> str:
    """The decision's version, opaque to callers: the sequence number and id of the last event that changed it
    (directly or, like a confirmation closing it, indirectly), "" when none did. The event id is unique across
    histories, so a version never repeats after a restore."""
    row = conn.execute("""SELECT seq, event_id FROM decision_history WHERE project_id = ? AND decision_id = ?
        ORDER BY seq DESC LIMIT 1""", (project_id, decision_id)).fetchone()
    return f"{row[0]}-{row[1]}" if row else ""


def incoming(conn: sqlite3.Connection, project_id: str, decision_id: str) -> list[str]:
    """The decisions of the project that link to this one (any kind)."""
    return [r[0] for r in conn.execute("SELECT DISTINCT from_id FROM links WHERE project_id = ? AND to_id = ? "
                                       "ORDER BY from_id", (project_id, decision_id))]


def links_of(conn: sqlite3.Connection, project_id: str, decision_id: str) -> dict[str, list[str]]:
    """{kind: [ids]} for links out of a decision and back-links into it (superseded_by, ...)."""
    out: dict[str, list[str]] = {}
    for kind, to_id in conn.execute("SELECT kind, to_id FROM links WHERE project_id = ? AND from_id = ? "
                                    "ORDER BY at, to_id", (project_id, decision_id)):
        out.setdefault(kind, []).append(to_id)
    for kind, from_id in conn.execute("SELECT kind, from_id FROM links WHERE project_id = ? AND to_id = ? "
                                      "ORDER BY at, from_id", (project_id, decision_id)):
        out.setdefault(LINK_BACK[kind], []).append(from_id)
    return out


def history(conn: sqlite3.Connection, project_id: str, decision_id: str) -> list[dict[str, Any]]:
    """The decision's history entries in order, each with its time and change."""
    rows = conn.execute("SELECT at, change FROM decision_history WHERE project_id = ? AND decision_id = ? "
                        "ORDER BY seq, change", (project_id, decision_id))
    return [{"at": at, **json.loads(change)} for at, change in rows]


def find_problem(conn: sqlite3.Connection, project_id: str, statement: str) -> str | None:
    """The id of this project's Problem with the same normalized statement, or None."""
    row = conn.execute("SELECT id FROM problems WHERE project_id = ? AND norm = ?",
                       (project_id, norm(statement))).fetchone()
    return row[0] if row else None


def problem_exists(conn: sqlite3.Connection, project_id: str, problem_id: str) -> bool:
    """True when this project has a Problem with that id."""
    return conn.execute("SELECT 1 FROM problems WHERE project_id = ? AND id = ?",
                        (project_id, problem_id)).fetchone() is not None


def find_context(conn: sqlite3.Connection, project_id: str, name: str) -> str | None:
    """The id of this project's Context with that name, or None."""
    row = conn.execute("SELECT id FROM contexts WHERE project_id = ? AND name = ?", (project_id, name)).fetchone()
    return row[0] if row else None


def context_name(conn: sqlite3.Connection, project_id: str, context_id: str) -> str | None:
    """A Context's name."""
    row = conn.execute("SELECT name FROM contexts WHERE project_id = ? AND id = ?", (project_id, context_id)).fetchone()
    return row[0] if row else None


def source(conn: sqlite3.Connection, project_id: str, source_id: str) -> dict[str, Any]:
    """A decision's source pointer."""
    row = conn.execute("SELECT kind, ref, hash FROM sources WHERE project_id = ? AND id = ?",
                       (project_id, source_id)).fetchone()
    return {k: row[k] for k in ("kind", "ref", "hash") if row[k] is not None} if row else {}


def source_hashes(conn: sqlite3.Connection, project_id: str) -> set[str]:
    """The text hashes of every source this project's decisions were recorded from."""
    return {r[0] for r in conn.execute("SELECT hash FROM sources WHERE project_id = ? AND hash IS NOT NULL",
                                       (project_id,))}


def actors_of(conn: sqlite3.Connection, project_id: str, decision_id: str) -> list[dict[str, Any]]:
    """Who proposed and who decided."""
    rows = conn.execute("""SELECT a.kind, a.name, a.model, da.role FROM decision_actors da
        JOIN actors a ON a.project_id = da.project_id AND a.id = da.actor_id
        WHERE da.project_id = ? AND da.decision_id = ? ORDER BY da.role, a.kind""", (project_id, decision_id))
    return [{k: r[k] for k in ("kind", "name", "model", "role") if r[k] is not None} for r in rows]


def accepted_count(conn: sqlite3.Connection, project_id: str) -> int:
    """How many accepted decisions the project has (for the hooks' brief)."""
    return conn.execute("SELECT COUNT(*) FROM decisions WHERE project_id = ? AND status = 'accepted'",
                        (project_id,)).fetchone()[0]


def accepted_topics(conn: sqlite3.Connection, project_id: str) -> list[tuple[str, str]]:
    """(topic key, decision id) for every topic of the project's accepted decisions, newest decision first."""
    return [(r[0], r[1]) for r in conn.execute("""SELECT dt.topic_key, d.id FROM decision_topics dt
        JOIN decisions d ON d.id = dt.decision_id AND d.project_id = dt.project_id
        WHERE dt.project_id = ? AND d.status = 'accepted' ORDER BY d.decided_start DESC, d.id DESC""", (project_id,))]


def topic_counts(conn: sqlite3.Connection, scope: Scope, prefix: str | None = None) -> list[tuple[str, int]]:
    """(topic key, accepted decisions in the scope tagged with it), sorted by key; with `prefix`, only that key and
    keys below it."""
    where, params = scope.clause("d")
    rows = conn.execute(f"""SELECT dt.topic_key, count(*) FROM decision_topics dt
        JOIN decisions d ON d.id = dt.decision_id AND d.project_id = dt.project_id
        WHERE d.status = 'accepted' AND {where} GROUP BY dt.topic_key ORDER BY dt.topic_key""", params)
    return [(k, n) for k, n in rows if prefix is None or k == prefix or k.startswith(prefix + "/")]


# ---------------------------------------------------------------- per-project state that is not an event

def meta_get(conn: sqlite3.Connection, project_id: str, key: str, default: Any = None) -> Any:
    """A value of the project's own state (such as its harvest progress), or `default`."""
    row = conn.execute("SELECT value FROM project_meta WHERE project_id = ? AND key = ?", (project_id, key)).fetchone()
    return default if row is None else json.loads(row[0])


def meta_put(conn: sqlite3.Connection, project_id: str, key: str, value: Any) -> None:
    """Store a value of the project's own state (inside a write transaction)."""
    conn.execute("""INSERT INTO project_meta(project_id, key, value) VALUES(?, ?, ?)
        ON CONFLICT(project_id, key) DO UPDATE SET value = excluded.value""", (project_id, key, dump(value)))
