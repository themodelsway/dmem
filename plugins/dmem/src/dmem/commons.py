"""The commons: a derived, tech-only projection of the decisions of projects that share.

Only these fields cross projects: id, project name, title, problem (linked to a shared Problem), decision, why,
context, consequences, rejected, topics, status, review, decider, dates and links between commons entries. Thread
names, sources and actors never do, and nothing of `project` scope or of a project with `sharing none` does.

Each project store records how far its projection got (`commons_marker`: the commons generation and the last
event projected). The marker only ever names an event read before the projection started, so an event committed
by another session meanwhile is never marked as done. A change that may withdraw an entry removes it from the
commons before it commits (fail closed), so an interruption leaves the entry missing rather than stale; the next
command in the project finds the counts disagree and projects it again. A command running in project A catches A up from A's own
events only; no process ever repairs another project's projection. `rebuild_all` (an owner command) recreates the
commons from every project.

A project's sharing setting is read from the registry inside the commons write transaction, so a writer that
started before `sharing none` cannot put entries back after the switch removed them.
"""
from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable
from typing import Any, Final

from dmem import events, ids, project_store, registry, schema, stores
from dmem.events import dump
from dmem.stores import Store

MARKER: Final[str] = schema.PROJECTION_MARKER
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


def current_sharing(registry_store: Store, project_id: str) -> str:
    """The project's sharing setting as the registry holds it now (`none` for an unknown project)."""
    project = registry.project(registry_store.conn, project_id)
    return str(project["sharing"]) if project else "none"


def _insert(conn: sqlite3.Connection, own: sqlite3.Connection, project: dict[str, Any], row: dict[str, Any],
            sharing: str) -> None:
    """Write one entry (whitelisted fields only), its topics and its links to other shareable decisions."""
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
                     [(row["id"], kind, to) for kind in LINK_KINDS for to in links.get(kind, [])
                      if shareable(project_store.decision(own, to), sharing)])


def project_decisions(commons: Store, own: Store, registry_store: Store, project: dict[str, Any],
                      decision_ids: Iterable[str]) -> int:
    """Bring the commons entries of these decisions in line with the project store; return how many are shared.

    The sharing setting is read after the commons write lock is taken, so `sharing none` always wins.
    """
    shared = 0
    with commons.transaction(write=True) as conn:
        sharing = current_sharing(registry_store, project["id"])
        for decision_id in dict.fromkeys(decision_ids):
            row = project_store.decision(own.conn, decision_id)
            _remove(conn, decision_id)
            if shareable(row, sharing):
                _insert(conn, own.conn, project, row, sharing)  # type: ignore[arg-type]
                shared += 1
        conn.execute("DELETE FROM shared_problems WHERE id NOT IN (SELECT shared_problem_id FROM entries)")
    return shared


def touched(event: events.Event, own: sqlite3.Connection | None = None) -> list[str]:
    """The decisions an event changes: its subject and any decision it links to; with the project store, also the
    decisions linking to the subject (their shared links follow its visibility) and the ones it supersedes (a
    confirmation can close them)."""
    data = event["data"]
    found = [event["subject"]] if event["subject"] else []
    found += [link["to"] for link in data.get("links", [])]
    if "to" in data:
        found.append(data["to"])
    if own is not None and event["subject"]:
        found += project_store.incoming(own, event["subject"])
        found += project_store.links_of(own, event["subject"]).get("supersedes", [])
    return found


def mark(own: Store, commons: Store, through: str) -> None:
    """Record in the project store that its projection is complete up to the event `through` (read beforehand)."""
    with own.transaction(write=True):
        own.meta_put(MARKER, {"generation": generation(commons), "through": through})


def _newest(own: Store) -> tuple[int, str]:
    """(seq, id) of the project's newest event, (0, "") for an empty log."""
    return events.last(own.conn) or (0, "")


def _leftover(commons: Store, registry_store: Store, project_id: str) -> bool:
    """True when the commons still holds entries of a project whose sharing is now `none`."""
    if current_sharing(registry_store, project_id) != "none":
        return False
    return commons.conn.execute("SELECT 1 FROM entries WHERE project_id = ? LIMIT 1", (project_id,)).fetchone() is not None


def reconcile(own: Store, commons: Store, registry_store: Store, project: dict[str, Any]) -> int:
    """Catch this project's projection up from its own events; return how many decisions were re-projected.

    It holds the project store's write lock throughout, so it never interleaves with a change that withdrew an
    entry before committing (see `operations`). When the commons holds a different number of this project's
    entries than the project shares, everything is projected again.
    """
    with own.transaction(write=True):
        marker = own.meta_get(MARKER) or {}
        upto, through = _newest(own)
        current = generation(commons)
        if _leftover(commons, registry_store, project["id"]):
            remove_project(commons, project["id"])
        if marker.get("generation") == current and marker.get("through", "") == through \
                and _counts_agree(own, commons, registry_store, project["id"]):
            return 0
        if marker.get("generation") != current or marker.get("through", "") == through:  # new commons, or counts off
            remove_project(commons, project["id"])
            todo = project_store.decision_ids(own.conn)
        else:
            after = events.seq_of(own.conn, marker.get("through", ""))
            todo = [d for e in events.read(own.conn, after) if e["seq"] <= upto for d in touched(e, own.conn)]
        project_decisions(commons, own, registry_store, project, todo)
        mark(own, commons, through)
        return len(set(todo))


def _counts_agree(own: Store, commons: Store, registry_store: Store, project_id: str) -> bool:
    """True when the commons holds as many entries of this project as it has shareable decisions."""
    sharing = current_sharing(registry_store, project_id)
    expected = 0 if sharing != "tech" else own.conn.execute(
        "SELECT count(*) FROM decisions WHERE scope = 'tech' AND status != 'retracted'").fetchone()[0]
    held = commons.conn.execute("SELECT count(*) FROM entries WHERE project_id = ?", (project_id,)).fetchone()[0]
    return int(expected) == int(held)


def project_all(own: Store, commons: Store, registry_store: Store, project: dict[str, Any]) -> int:
    """Re-project every decision of the project and mark the projection complete; return how many are shared."""
    through = _newest(own)[1]
    shared = project_decisions(commons, own, registry_store, project, project_store.decision_ids(own.conn))
    mark(own, commons, through)
    return shared


def remove_project(commons: Store, project_id: str) -> None:
    """Delete every commons entry of a project (sharing turned off)."""
    with commons.transaction(write=True) as conn:
        for (entry_id,) in conn.execute("SELECT id FROM entries WHERE project_id = ?", (project_id,)).fetchall():
            _remove(conn, entry_id)
        conn.execute("DELETE FROM shared_problems WHERE id NOT IN (SELECT shared_problem_id FROM entries)")


def remove_decisions(commons: Store, decision_ids: Iterable[str]) -> None:
    """Delete the commons entries of these decisions (before a change that may withdraw them commits)."""
    with commons.transaction(write=True) as conn:
        for decision_id in dict.fromkeys(decision_ids):
            _remove(conn, decision_id)
        conn.execute("DELETE FROM shared_problems WHERE id NOT IN (SELECT shared_problem_id FROM entries)")


def rebuild_all(commons: Store, registry_store: Store, projects_by_id: dict[str, dict[str, Any]]) -> int:
    """Owner command: recreate the commons from every project store; return how many entries it holds."""
    with commons.transaction(write=True):
        schema.drop_derived(commons.conn, "commons")
        schema.create_derived(commons.conn, "commons")

    def each(project_id: str, store: Store) -> None:
        project = projects_by_id.get(project_id)
        if project is not None:
            project_all(store, commons, registry_store, project)

    stores.open_all_projects(each)
    return int(commons.conn.execute("SELECT count(*) FROM entries").fetchone()[0])
