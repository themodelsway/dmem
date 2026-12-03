"""The commons: a derived, tech-only projection of the decisions of projects that share.

Only these fields cross projects: id, project name, title, problem (linked to a shared Problem), decision, why,
context, consequences, rejected, topics, status, review, decider, dates and links between commons entries. Thread
names, sources and actors never do, and nothing of `project` scope or of a project with `sharing none` does.

Each project store records how far its projection got (`commons_marker`: the commons generation and the last
event projected). A command running in project A catches A up from A's own events only; no process ever repairs
another project's projection. `rebuild_all` (an owner command) recreates the commons from every project.
"""
from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable
from typing import Any, Final

from dmem import events, ids, project_store, schema, stores
from dmem.events import dump
from dmem.stores import Store

MARKER: Final[str] = "commons_marker"
LINK_KINDS: Final[tuple[str, ...]] = ("supersedes", "depends_on", "reaffirms")


def shared_problem_id(statement: str) -> str:
    """The shared Problem id for a statement: the same for the same normalized text, in every rebuild."""
    digest = hashlib.sha1(project_store.norm(statement).encode("utf-8")).hexdigest()[:16].upper()
    return f"SP-{digest}"


def generation(commons: Store) -> str:
    """The commons' generation id (made when the commons file is new, so a recreated commons is detected)."""
    current = commons.meta_get("generation")
    if current:
        return str(current)
    with commons.transaction(write=True):
        current = commons.meta_get("generation")
        if not current:
            current = ids.new_id("G")
            commons.meta_put("generation", current)
    return str(current)


def shareable(row: dict[str, Any] | None, sharing: str) -> bool:
    """True when a project decision may be projected: tech scope, not retracted, project sharing tech."""
    return bool(row) and sharing == "tech" and row["scope"] == "tech" and row["status"] != "retracted"


def _remove(conn: sqlite3.Connection, decision_id: str) -> None:
    conn.execute("DELETE FROM entry_topics WHERE entry_id = ?", (decision_id,))
    conn.execute("DELETE FROM entry_links WHERE from_id = ?", (decision_id,))
    conn.execute("DELETE FROM entries WHERE id = ?", (decision_id,))


def _insert(conn: sqlite3.Connection, own: sqlite3.Connection, project: dict[str, Any], row: dict[str, Any]) -> None:
    """Write one entry (whitelisted fields only), its topics and its links."""
    problem_id = shared_problem_id(row["problem"])
    conn.execute("INSERT OR IGNORE INTO shared_problems(id, statement, norm) VALUES(?, ?, ?)",
                 (problem_id, row["problem"], project_store.norm(row["problem"])))
    conn.execute("""INSERT INTO entries(id, project_id, project_name, title, problem, shared_problem_id, decision, why,
        context, consequences, rejected, status, review, decided_by, approved_by, decided_at, precision, decided_start,
        decided_end, valid_until, primary_topic) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                 (row["id"], project["id"], project["name"], row["title"], row["problem"], problem_id, row["decision"],
                  row["why"], row["context"], row["consequences"], dump(row["rejected"]), row["status"], row["review"],
                  row["decided_by"], row["approved_by"], row["decided_at"], row["precision"], row["decided_start"], row["decided_end"],
                  row["valid_until"], row["primary_topic"]))
    conn.executemany("INSERT INTO entry_topics(entry_id, topic_key) VALUES(?, ?)", [(row["id"], t) for t in row["topics"]])
    links = project_store.links_of(own, row["id"])
    conn.executemany("INSERT OR IGNORE INTO entry_links(from_id, kind, to_id) VALUES(?, ?, ?)",
                     [(row["id"], kind, to) for kind in LINK_KINDS for to in links.get(kind, [])])


def project_decisions(commons: Store, own: Store, project: dict[str, Any], decision_ids: Iterable[str]) -> int:
    """Bring the commons entries of these decisions in line with the project store; return how many are shared."""
    shared = 0
    with commons.transaction(write=True) as conn:
        for decision_id in dict.fromkeys(decision_ids):
            row = project_store.decision(own.conn, decision_id)
            _remove(conn, decision_id)
            if shareable(row, project["sharing"]):
                _insert(conn, own.conn, project, row)  # type: ignore[arg-type]
                shared += 1
        conn.execute("DELETE FROM shared_problems WHERE id NOT IN (SELECT shared_problem_id FROM entries)")
    return shared


def touched(event: events.Event) -> list[str]:
    """The decisions an event changes (its subject and any decision it links to)."""
    data = event["data"]
    found = [event["subject"]] if event["subject"] else []
    found += [link["to"] for link in data.get("links", [])]
    if "to" in data:
        found.append(data["to"])
    return found


def mark(own: Store, commons: Store) -> None:
    """Record in the project store that its projection is complete up to its newest event."""
    newest = events.last(own.conn)
    with own.transaction(write=True):
        own.meta_put(MARKER, {"generation": generation(commons), "through": newest[1] if newest else ""})


def reconcile(own: Store, commons: Store, project: dict[str, Any]) -> int:
    """Catch this project's projection up from its own events; return how many decisions were re-projected."""
    marker = own.meta_get(MARKER) or {}
    newest = events.last(own.conn)
    current = generation(commons)
    if marker.get("generation") == current and marker.get("through", "") == (newest[1] if newest else ""):
        return 0
    if marker.get("generation") != current:
        remove_project(commons, project["id"])
        todo = project_store.decision_ids(own.conn)
    else:
        after = events.seq_of(own.conn, marker.get("through", ""))
        todo = [d for e in events.read(own.conn, after) for d in touched(e)]
    project_decisions(commons, own, project, todo)
    mark(own, commons)
    return len(set(todo))


def remove_project(commons: Store, project_id: str) -> None:
    """Delete every commons entry of a project (sharing turned off)."""
    with commons.transaction(write=True) as conn:
        for (entry_id,) in conn.execute("SELECT id FROM entries WHERE project_id = ?", (project_id,)).fetchall():
            _remove(conn, entry_id)
        conn.execute("DELETE FROM shared_problems WHERE id NOT IN (SELECT shared_problem_id FROM entries)")


def rebuild_all(commons: Store, projects_by_id: dict[str, dict[str, Any]]) -> int:
    """Owner command: recreate the commons from every project store; return how many entries it holds."""
    with commons.transaction(write=True):
        schema.drop_derived(commons.conn, "commons")
        schema.create_derived(commons.conn, "commons")

    def each(project_id: str, store: Store) -> None:
        project = projects_by_id.get(project_id)
        if project is not None:
            project_decisions(commons, store, project, project_store.decision_ids(store.conn))
            mark(store, commons)

    stores.open_all_projects(each)
    return int(commons.conn.execute("SELECT count(*) FROM entries").fetchone()[0])
