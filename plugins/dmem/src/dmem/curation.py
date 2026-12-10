"""Keeping the memory tidy (curation spec): prune decisions permanently and merge topics.

Prune is the one operation that removes events. A backup is taken first, and it still holds what was pruned. Then,
in one write transaction (so no other session can commit in between, and a failure changes nothing), the selection
is checked again, the pruned decisions' events leave the log (the append-only triggers are lifted and restored
inside that transaction), a `store.pruned` event is appended and the project's decision rows are rebuilt. `--apply`
removes only the ids the user approved from the dry run. The browser's delete permanently may span projects; it is
still one transaction, so it removes all of the choice or nothing.
"""
from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path
from typing import Any

from dmem import backup, caches, events, ledger, model, operations, queries, registry, schema, search, stores
from dmem.base import ToolError
from dmem.ledger import Scope


# ---------------------------------------------------------------- prune: selection

def select(conn: sqlite3.Connection, project_id: str, ids_text: list[str],
           filters: dict[str, Any]) -> list[dict[str, Any]]:
    """The decisions of this project a prune names: matching every filter given, and among `ids_text` if any.

    Raises:
        ToolError: nothing was named, or an id is not this project's.
    """
    if not ids_text and not any(filters.values()):
        raise ToolError("Name decisions to prune: ids, or --before, --topic, --status or --unreviewed-only.")
    wanted = {operations.resolve_own(conn, project_id, t) for t in ids_text}
    found = search.candidates(conn, Scope(own=(project_id,)),
                              search.Filters(topic=filters.get("topic"), status=filters.get("status") or "any"))
    before = model.period_of(filters["before"])[0] if filters.get("before") else None
    return [r for r in found if (not wanted or r["id"] in wanted) and (before is None or r["decided_start"] < before)
            and (not filters.get("unreviewed_only") or r["review"] == "unreviewed")]


def approved(conn: sqlite3.Connection, project_id: str, ids_text: list[str], filters: dict[str, Any]) -> set[str]:
    """The ids to remove permanently: every id the user approved, each still matching the filters given.

    Raises:
        ToolError: no ids were given, or one of them no longer matches (the dry run must be run again).
    """
    if not ids_text:
        raise ToolError("--apply removes only the decisions you approved: give their ids from the dry run "
                        "(for example `dmem prune D-4HXA D-9Q2M --apply`). Nothing was changed.")
    wanted = {operations.resolve_own(conn, project_id, t) for t in ids_text}
    matching = {r["id"] for r in select(conn, project_id, ids_text, filters)}
    stale = sorted(wanted - matching)
    if stale:
        raise ToolError(f"{', '.join(stale)} no longer match the filters; run the dry run again. Nothing was changed.")
    return wanted


def check_kept_history(conn: sqlite3.Connection, project_id: str, pruned: set[str]) -> None:
    """Refuse when a pruned decision superseded a kept one (the kept one would silently come back into effect).

    Raises:
        ToolError: naming both decisions.
    """
    for decision_id in sorted(pruned):
        for target in ledger.links_of(conn, project_id, decision_id).get("supersedes", []):
            if target not in pruned:
                raise ToolError(f"{decision_id} replaced {target}, which would come back into effect. "
                                "Prune both or neither.")


# ---------------------------------------------------------------- prune: rewrite

def kept_event(event: events.Event, pruned: set[str]) -> events.Event | None:
    """An event as it is kept after a prune: None when it belongs to a pruned decision, links to them removed."""
    data = event["data"]
    if event["subject"] in pruned or (event["type"] == "decision.linked" and data.get("to") in pruned):
        return None
    if event["type"] == "decision.recorded" and data.get("links"):
        data = {**data, "links": [link for link in data["links"] if link.get("to") not in pruned]}
    return {**event, "data": data}


def rewrite_log(store: stores.Store, project_id: str, pruned: set[str], note: dict[str, Any]) -> None:
    """Inside the caller's write transaction: remove the pruned decisions' events from the project's log (every other
    event keeps its seq, id and time; links to pruned decisions leave the events that held them), append a
    `store.pruned` event and rebuild the project's decision rows."""
    conn = store.conn
    touched = [(e, kept_event(e, pruned)) for e in events.read(conn, project=project_id)]
    touched = [(e, k) for e, k in touched if k != e]
    schema.lift_append_only(conn)
    for event, kept in touched:
        conn.execute("DELETE FROM events WHERE seq = ?", (event["seq"],))
        if kept is not None:
            events.insert(conn, kept)
    schema.create_events(conn)                         # the append-only triggers again, in the same transaction
    events.append(conn, "store.pruned", project_id, None, note, lambda _c, _e: None)
    ledger.replay(conn, project_id)


def _prune_in(conn: sqlite3.Connection, store: stores.Store, project_id: str, ids_text: list[str],
              filters: dict[str, Any], versions: dict[str, str] | None) -> list[str]:
    """Inside the caller's write transaction: check the approved ids again (and their versions), then rewrite the
    project's log without them; return the pruned ids.

    Raises:
        ToolError: the selection changed since the dry run, or a prune would bring a kept decision back.
        operations.Conflict: a decision's version is not the one in `versions`.
    """
    pruned = approved(conn, project_id, ids_text, filters)
    for decision_id, seen in (versions or {}).items():
        if seen != ledger.version(conn, project_id, decision_id):
            raise operations.Conflict(decision_id)
    check_kept_history(conn, project_id, pruned)
    rewrite_log(store, project_id, pruned, {"ids": sorted(pruned), "filters": {k: v for k, v in filters.items() if v}})
    return sorted(pruned)


def apply_prune(project: dict[str, Any], ids_text: list[str], filters: dict[str, Any]) -> tuple[list[str], str]:
    """Remove the approved decisions of one project permanently: a backup, then one locked rewrite.

    Returns (the pruned ids, the backup folder shown with `~`, which still holds the pruned content).

    Raises:
        ToolError: the selection changed since the dry run, or a prune would bring a kept decision back.
    """
    folder = backup.backup("before-prune")["folder"]
    with stores.opened() as store:
        with store.transaction(write=True) as conn:
            pruned = _prune_in(conn, store, project["id"], ids_text, filters, None)
        _clear_leftovers(store)
        caches.refresh(store.conn, project)
    return pruned, folder


def prune_seen(chosen: list[dict[str, str]]) -> dict[str, Any]:
    """The owner page's delete permanently: the decisions `chosen` ({project_id, id, version} each, from any projects),
    each as it was seen. One backup is taken first; then every project's decisions go in one transaction, so either
    all of them are deleted or none is.

    Returns {pruned: ids, backup: folder}.

    Raises:
        ToolError: nothing chosen, an unknown project, or a prune that would bring a kept decision back.
        operations.Conflict: a decision changed since it was seen.
    """
    if not chosen:
        raise ToolError("Choose the decisions to delete permanently.")
    by_project: dict[str, dict[str, str]] = {}
    for item in chosen:
        by_project.setdefault(item["project_id"], {})[item["id"]] = item["version"]
    operations.require_init()
    with stores.opened() as store:
        unknown = sorted(pid for pid in by_project if registry.project(store.conn, pid) is None)
        if unknown:
            raise ToolError(f"No project with id {', '.join(unknown)}.")
    folder = backup.backup("before-prune")["folder"]
    with stores.opened() as store:
        done: list[str] = []
        with store.transaction(write=True) as conn:
            for project_id, versions in by_project.items():
                done += _prune_in(conn, store, project_id, list(versions), {}, versions)
        _clear_leftovers(store)
        for project_id in by_project:              # the index, and each brief, so none keeps a deleted title
            caches.refresh(store.conn, registry.project(store.conn, project_id))
    return {"pruned": done, "backup": folder}


def _clear_leftovers(store: stores.Store) -> None:
    """After a prune: empty the write-ahead log and compact the file, so no freed page keeps pruned text (best
    effort: a reader in another session can delay it until its next checkpoint)."""
    with contextlib.suppress(sqlite3.Error):
        store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        store.conn.execute("VACUUM")
        store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def prune(cwd: Path, ids_text: list[str], filters: dict[str, Any], apply: bool) -> dict[str, Any]:
    """List (and with `apply`, remove permanently) decisions of the project of `cwd`.

    Raises:
        ToolError: nothing named, an unknown id, a prune that would bring a kept decision back into effect, or
            (with `apply`) no ids, or ids that no longer match.
    """
    with queries.reading(cwd, refer=[]) as view:
        if view.project is None:
            raise ToolError(operations.NOT_SET_UP)
        conn, pid = view.store.conn, view.project["id"]
        rows = select(conn, pid, ids_text, filters)
        check_kept_history(conn, pid, approved(conn, pid, ids_text, filters) if apply else {r["id"] for r in rows})
        project, items = view.project, queries.to_items(view, [{**r, "origin": "this-project"} for r in rows])
    if not apply:
        return {"project": project, "items": items, "applied": False, "backup": None}
    pruned, folder = apply_prune(project, ids_text, filters)
    return {"project": project, "items": [i for i in items if i["id"] in pruned], "applied": True, "backup": folder}


# ---------------------------------------------------------------- topics

def renamed(keys: list[str], old: str, new: str) -> list[str]:
    """Topic keys with `old` (and the prefix `old/`) replaced by `new`, without repeats, order kept."""
    out = [new + k[len(old):] if k == old or k.startswith(old + "/") else k for k in keys]
    return list(dict.fromkeys(out))


def merge_topics(cwd: Path, old: str, new: str) -> list[str]:
    """Rename a topic on every non-retracted decision of this project (one edit each); return the changed ids."""
    with queries.reading(cwd, refer=[]) as view:
        if view.project is None:
            raise ToolError(operations.NOT_SET_UP)
        rows = search.candidates(view.store.conn, view.own, search.Filters(status="any"))
    changed = []
    for row in rows:
        keys = renamed(row["topics"], old, new)
        if row["status"] != "retracted" and keys != row["topics"]:
            operations.edit(cwd, row["id"], "topics", ",".join(keys))
            changed.append(row["id"])
    return changed
