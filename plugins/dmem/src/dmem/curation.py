"""Keeping the memory tidy (curation spec): prune decisions for good, link moved folders, merge topics.

Prune is the one operation that removes events. It never edits the live log: it writes the kept events into a fresh
store, adds a `store.pruned` event, rebuilds, and copies the result over the live store (design D1). A backup is
taken first, and it still holds what was pruned.
"""
from __future__ import annotations

import contextlib
import os
import sqlite3
from pathlib import Path
from typing import Any

from dmem import backup, base, caches, commons, events, model, operations, project_store, projects, queries, \
    registry, search, stores
from dmem.base import ToolError


# ---------------------------------------------------------------- prune: selection

def select(view: queries.View, ids_text: list[str], filters: dict[str, Any]) -> list[dict[str, Any]]:
    """The current project's decisions a prune names: matching every filter given, and among `ids_text` if any.

    Raises:
        ToolError: nothing was named, the folder has no decisions, or an id is not this project's.
    """
    if not ids_text and not any(filters.values()):
        raise ToolError("Name decisions to prune: ids, or --before, --topic, --status or --unreviewed-only.")
    if view.stores.own is None or view.project is None:
        raise ToolError("This folder's project has no decisions.")
    conn = view.stores.own.conn
    wanted = {operations.resolve_own(conn, t) for t in ids_text}
    found = search.candidates(conn, "project", search.Filters(topic=filters.get("topic"),
                                                              status=filters.get("status") or "any"))
    before = model.period_of(filters["before"])[0] if filters.get("before") else None
    return [r for r in found if (not wanted or r["id"] in wanted) and (before is None or r["decided_start"] < before)
            and (not filters.get("unreviewed_only") or r["review"] == "unreviewed")]


def check_kept_history(conn: sqlite3.Connection, pruned: set[str]) -> None:
    """Refuse when a pruned decision superseded a kept one (the kept one would silently come back into effect).

    Raises:
        ToolError: naming both decisions.
    """
    for decision_id in sorted(pruned):
        for target in project_store.links_of(conn, decision_id).get("supersedes", []):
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


def rewritten_store(live: sqlite3.Connection, pruned: set[str], note: dict[str, Any], target: Path) -> None:
    """Write the kept events (original seq, id and time) and a `store.pruned` event into a fresh store at `target`."""
    fresh = stores.open_store(target, "project", create=True)
    try:
        with fresh.transaction(write=True) as conn:
            for event in events.read(live):
                kept = kept_event(event, pruned)
                if kept is not None:
                    conn.execute("INSERT INTO events(seq, id, v, at, type, subject, data) VALUES(?, ?, ?, ?, ?, ?, ?)",
                                 (kept["seq"], kept["id"], kept["v"], kept["at"], kept["type"], kept["subject"],
                                  events.dump(kept["data"])))
            events.append(conn, "store.pruned", None, note, lambda _c, _e: None)
            stores.rebuild_derived(fresh)
    finally:
        fresh.close()


def apply_prune(project: dict[str, Any], pruned: set[str], filters: dict[str, Any]) -> str:
    """Remove the decisions for good: backup, rewrite, copy over the live store, refresh the commons and caches.

    Returns the backup folder (shown with `~`) that still holds the pruned content.
    """
    taken = backup.backup("before-prune")
    live_path = base.project_store_path(project["id"])
    temporary = live_path.with_name("prune.tmp.sqlite")
    note = {"ids": sorted(pruned), "filters": {k: v for k, v in filters.items() if v}}
    with contextlib.closing(stores.connect(live_path)) as live:
        rewritten_store(live, pruned, note, temporary)
        with contextlib.closing(sqlite3.connect(temporary)) as source:
            backup.copy_database(source, live)
    for suffix in ("", "-wal", "-shm"):
        temporary.with_name(temporary.name + suffix).unlink(missing_ok=True)
    _reproject(project)
    return taken["folder"]


def _reproject(project: dict[str, Any]) -> None:
    """Replace the project's commons entries with its current decisions, then refresh the hook caches."""
    with stores.open_for(project["id"]) as opened:
        assert opened.own is not None
        commons.remove_project(opened.commons, project["id"])
        commons.project_all(opened.own, opened.commons, opened.registry, project)
        caches.refresh(opened.registry.conn, opened.commons.conn, opened.own.conn, project)


def prune(cwd: Path, ids_text: list[str], filters: dict[str, Any], apply: bool) -> dict[str, Any]:
    """Select (and with `apply`, remove for good) decisions of the project of `cwd`.

    Raises:
        ToolError: nothing named, an unknown id, or a prune that would bring a kept decision back into effect.
    """
    with queries.reading(cwd) as view:
        rows = select(view, ids_text, filters)
        pruned = {r["id"] for r in rows}
        assert view.stores.own is not None and view.project is not None
        check_kept_history(view.stores.own.conn, pruned)
        project, items = view.project, queries.to_items(view, [{**r, "origin": "this-project"} for r in rows])
    folder = apply_prune(project, pruned, filters) if apply and pruned else None
    return {"project": project, "items": items, "applied": bool(folder), "backup": folder}


# ---------------------------------------------------------------- moved folders

def link_folder(path: Path, ref: str) -> dict[str, Any]:
    """Add a folder (its git top level, or the folder itself) to a project.

    Raises:
        ToolError: the project is unknown, or the folder belongs to another project.
    """
    operations.require_init()
    folder = projects.resolve(path).folder
    registry_store, commons_store = stores.open_shared()
    try:
        project = operations.project_by_ref(registry_store, ref)
        owner = registry.by_path(registry_store.conn, folder)
        if owner and owner != project["id"]:
            other = registry.project(registry_store.conn, owner) or {"name": owner}
            raise ToolError(f"{base.hide_home(folder)} belongs to project {other['name']}; nothing was changed.")
        with registry_store.transaction(write=True) as conn:
            events.append(conn, "project.path", project["id"], {"id": project["id"], "path": folder},
                          stores.applier("registry"))
        caches.refresh(registry_store.conn, commons_store.conn, None, None)
        return {"project": project["name"], "path": base.hide_home(folder)}
    finally:
        registry_store.close()
        commons_store.close()


def git_folders(roots: list[Path]) -> list[Path]:
    """Folders holding `.git`, at most two levels below each root."""
    found: list[Path] = []
    for root in roots:
        for depth in ("*", "*/*"):
            found += [p for p in root.glob(depth) if p.is_dir() and (p / ".git").exists()]
    return list(dict.fromkeys(found))


def refresh(roots: list[Path] | None) -> list[dict[str, Any]]:
    """Check each project's current folder: ok, moved (found again by its git root commit and linked) or missing."""
    operations.require_init()
    registry_store, commons_store = stores.open_shared()
    try:
        known = [(p, registry.paths(registry_store.conn, p["id"])) for p in registry.projects(registry_store.conn)]
    finally:
        registry_store.close()
        commons_store.close()
    search_roots = roots or sorted({Path(paths[0]["path"]).parent for _, paths in known if paths})
    candidates = {str(f): set(projects.resolve(f).roots) for f in git_folders([r for r in search_roots if r.is_dir()])}
    return [_refresh_one(project, paths, candidates) for project, paths in known]


def _refresh_one(project: dict[str, Any], paths: list[dict[str, Any]], candidates: dict[str, set[str]]) -> dict[str, Any]:
    """The refresh result of one project, linking a moved folder when one is found."""
    current = paths[0]["path"] if paths else None
    if current and os.path.isdir(current):
        return {"project": project["name"], "status": "ok", "path": base.hide_home(current)}
    wanted = set(project.get("roots") or [])
    found = next((f for f, roots in candidates.items() if wanted and roots & wanted), None)
    if found is None:
        return {"project": project["name"], "status": "missing", "path": base.hide_home(current or "")}
    link_folder(Path(found), project["id"])
    return {"project": project["name"], "status": "moved", "path": base.hide_home(found)}


# ---------------------------------------------------------------- topics

def renamed(keys: list[str], old: str, new: str) -> list[str]:
    """Topic keys with `old` (and the prefix `old/`) replaced by `new`, without repeats, order kept."""
    out = [new + k[len(old):] if k == old or k.startswith(old + "/") else k for k in keys]
    return list(dict.fromkeys(out))


def merge_topics(cwd: Path, old: str, new: str) -> list[str]:
    """Rename a topic on every non-retracted decision of this project (one edit each); return the changed ids."""
    with queries.reading(cwd) as view:
        if view.stores.own is None:
            return []
        rows = search.candidates(view.stores.own.conn, "project", search.Filters(status="any"))
    changed = []
    for row in rows:
        keys = renamed(row["topics"], old, new)
        if row["status"] != "retracted" and keys != row["topics"]:
            operations.edit(cwd, row["id"], "topics", ",".join(keys))
            changed.append(row["id"])
    return changed
