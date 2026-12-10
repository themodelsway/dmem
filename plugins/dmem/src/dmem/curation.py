"""Keeping the memory tidy (curation spec): prune decisions for good, link moved folders, merge topics.

Prune is the one operation that removes events. A backup is taken first, and it still holds what was pruned. Then,
in one write transaction on the live project store (so no other session can commit in between, and a failure
changes nothing), the selection is checked again, the pruned decisions leave the commons, the log is rewritten
without their events (the append-only triggers are lifted and restored inside that transaction), a `store.pruned`
event is appended and the derived tables are rebuilt. `--apply` removes only the ids the user approved from the dry
run.
"""
from __future__ import annotations

import contextlib
import os
import sqlite3
from pathlib import Path
from typing import Any

from dmem import backup, base, caches, commons, events, model, operations, project_store, projects, queries, \
    registry, schema, search, stores
from dmem.base import ToolError


# ---------------------------------------------------------------- prune: selection

def select(conn: sqlite3.Connection, ids_text: list[str], filters: dict[str, Any]) -> list[dict[str, Any]]:
    """The decisions of this project store a prune names: matching every filter given, and among `ids_text` if any.

    Raises:
        ToolError: nothing was named, or an id is not this project's.
    """
    if not ids_text and not any(filters.values()):
        raise ToolError("Name decisions to prune: ids, or --before, --topic, --status or --unreviewed-only.")
    wanted = {operations.resolve_own(conn, t) for t in ids_text}
    found = search.candidates(conn, "project", search.Filters(topic=filters.get("topic"),
                                                              status=filters.get("status") or "any"))
    before = model.period_of(filters["before"])[0] if filters.get("before") else None
    return [r for r in found if (not wanted or r["id"] in wanted) and (before is None or r["decided_start"] < before)
            and (not filters.get("unreviewed_only") or r["review"] == "unreviewed")]


def approved(conn: sqlite3.Connection, ids_text: list[str], filters: dict[str, Any]) -> set[str]:
    """The ids to remove for good: every id the user approved, each still matching the filters given.

    Raises:
        ToolError: no ids were given, or one of them no longer matches (the dry run must be run again).
    """
    if not ids_text:
        raise ToolError("--apply removes only the decisions you approved: give their ids from the dry run "
                        "(for example `dmem prune D-4HXA D-9Q2M --apply`). Nothing was changed.")
    wanted = {operations.resolve_own(conn, t) for t in ids_text}
    matching = {r["id"] for r in select(conn, ids_text, filters)}
    stale = sorted(wanted - matching)
    if stale:
        raise ToolError(f"{', '.join(stale)} no longer match the filters; run the dry run again. Nothing was changed.")
    return wanted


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


def rewrite_log(own: stores.Store, pruned: set[str], note: dict[str, Any]) -> None:
    """Inside the caller's write transaction: keep every other event (original seq, id and time), append a
    `store.pruned` event and rebuild the derived tables."""
    conn = own.conn
    every = list(events.read(conn))
    schema.lift_append_only(conn)
    conn.execute("DELETE FROM events")
    for event in every:
        kept = kept_event(event, pruned)
        if kept is not None:
            conn.execute("INSERT INTO events(seq, id, v, at, type, subject, data) VALUES(?, ?, ?, ?, ?, ?, ?)",
                         (kept["seq"], kept["id"], kept["v"], kept["at"], kept["type"], kept["subject"],
                          events.dump(kept["data"])))
    schema.create_events(conn)                         # the append-only triggers again, in the same transaction
    events.append(conn, "store.pruned", None, note, lambda _c, _e: None)
    stores.rebuild_derived(own)


def apply_prune(project: dict[str, Any], ids_text: list[str], filters: dict[str, Any],
                versions: dict[str, str] | None = None, taken: str | None = None) -> tuple[list[str], str]:
    """Remove the approved decisions for good: backup (unless the caller already took one, `taken`), then one locked
    rewrite, then the commons and caches. With `versions` (by full id), a decision changed since it was seen stops it.

    Returns (the pruned ids, the backup folder shown with `~`, which still holds the pruned content).

    Raises:
        ToolError: the selection changed since the dry run, or a prune would bring a kept decision back.
        operations.Conflict: a decision's version is not the one in `versions`; nothing is pruned.
    """
    folder = taken or backup.backup("before-prune")["folder"]
    with stores.open_for(project["id"]) as opened:
        own = opened.own
        if own is None:
            raise ToolError(f"Project {project['name']} has no decisions.")
        with own.transaction(write=True) as conn:
            pruned = approved(conn, ids_text, filters)
            for decision_id, seen in (versions or {}).items():
                if seen != project_store.version(conn, decision_id):
                    raise operations.Conflict(decision_id)
            check_kept_history(conn, pruned)
            commons.remove_decisions(opened.commons, pruned)     # fail closed: gone from the commons first
            rewrite_log(own, pruned, {"ids": sorted(pruned), "filters": {k: v for k, v in filters.items() if v}})
        _clear_leftovers(own)
        commons.remove_project(opened.commons, project["id"])
        commons.project_all(own, opened.commons, opened.registry, project)
        caches.refresh(opened.registry.conn, own.conn, project)
    return sorted(pruned), folder


def prune_seen(chosen: list[dict[str, str]]) -> dict[str, Any]:
    """The owner page's delete for good: the decisions `chosen` ({project_id, id, version} each, from any projects),
    each as it was seen. One backup is taken first; then each project's decisions go in one locked rewrite.

    Returns {pruned: ids, backup: folder}.

    Raises:
        ToolError: nothing chosen, an unknown project, or a prune that would bring a kept decision back; the
            projects handled before it stay pruned (they are named in the message).
        operations.Conflict: a decision changed since it was seen, before anything was pruned.
    """
    if not chosen:
        raise ToolError("Choose the decisions to delete for good.")
    by_project: dict[str, dict[str, str]] = {}
    for item in chosen:
        by_project.setdefault(item["project_id"], {})[item["id"]] = item["version"]
    projects_by_id = {pid: _owned_project(pid) for pid in by_project}
    folder = backup.backup("before-prune")["folder"]
    done: list[str] = []
    for project_id, versions in by_project.items():
        try:
            pruned, _ = apply_prune(projects_by_id[project_id], list(versions), {}, versions, folder)
        except ToolError as exc:
            if done:                                   # not a plain conflict any more: part of the choice is gone
                raise ToolError(f"{exc} Already deleted for good: {', '.join(done)}.") from exc
            raise
        done += pruned
    return {"pruned": done, "backup": folder}


def _owned_project(project_id: str) -> dict[str, Any]:
    """A registered project by id.

    Raises:
        ToolError: no project has this id.
    """
    registry_store, commons_store = stores.open_shared()
    try:
        project = registry.project(registry_store.conn, project_id)
    finally:
        registry_store.close()
        commons_store.close()
    if project is None:
        raise ToolError(f"No project with id {project_id}.")
    return project


def _clear_leftovers(own: stores.Store) -> None:
    """After a prune: empty the write-ahead log and compact the file, so no freed page keeps pruned text (best
    effort: a reader in another session can delay it until its next checkpoint)."""
    with contextlib.suppress(sqlite3.Error):
        own.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        own.conn.execute("VACUUM")
        own.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def prune(cwd: Path, ids_text: list[str], filters: dict[str, Any], apply: bool) -> dict[str, Any]:
    """List (and with `apply`, remove for good) decisions of the project of `cwd`.

    Raises:
        ToolError: nothing named, an unknown id, a prune that would bring a kept decision back into effect, or
            (with `apply`) no ids, or ids that no longer match.
    """
    with queries.reading(cwd) as view:
        if view.stores.own is None or view.project is None:
            raise ToolError("This folder's project has no decisions.")
        conn = view.stores.own.conn
        rows = select(conn, ids_text, filters)
        check_kept_history(conn, approved(conn, ids_text, filters) if apply else {r["id"] for r in rows})
        project, items = view.project, queries.to_items(view, [{**r, "origin": "this-project"} for r in rows])
    if not apply:
        return {"project": project, "items": items, "applied": False, "backup": None}
    pruned, folder = apply_prune(project, ids_text, filters)
    return {"project": project, "items": [i for i in items if i["id"] in pruned], "applied": True, "backup": folder}


# ---------------------------------------------------------------- moved folders

def link_folder(path: Path, ref: str) -> dict[str, Any]:
    """Add a folder (its git top level, or the folder itself) to a project, when the identity rule agrees that the
    folder can belong to it; the check and the change happen in one registry transaction.

    Raises:
        ToolError: the project is unknown, the folder belongs to another project, or its git history or `origin`
            say it is not that project's checkout.
    """
    operations.require_init()
    found = projects.resolve(path)
    registry_store, commons_store = stores.open_shared()
    try:
        with registry_store.transaction(write=True) as conn:
            project = operations.project_by_ref(registry_store, ref)
            _check_link_target(registry_store, found, project)
            events.append(conn, "project.path", project["id"], {"id": project["id"], "path": found.folder},
                          stores.applier("registry"))
        caches.refresh(registry_store.conn, None, None)
        return {"project": project["name"], "path": base.hide_home(found.folder)}
    finally:
        registry_store.close()
        commons_store.close()


def _check_link_target(registry_store: stores.Store, found: projects.Identity, project: dict[str, Any]) -> None:
    """Refuse a folder seen in another project, or one the identity rule would not give to `project`.

    Raises:
        ToolError: naming the project the folder belongs to, or saying why it cannot be this project's.
    """
    shown = base.hide_home(found.folder)
    owner = registry.by_path(registry_store.conn, found.folder)
    claimed = projects.match(found, registry.projects(registry_store.conn), project["id"])
    other_id = owner if owner and owner != project["id"] else claimed if claimed and claimed != project["id"] else None
    if other_id:
        other = registry.project(registry_store.conn, other_id) or {"name": other_id}
        raise ToolError(f"{shown} belongs to project {other['name']}; nothing was changed.")
    if claimed is None:
        raise ToolError(f"{shown} is not a checkout of project {project['name']}: its git history, its `origin` or "
                        "its being outside git differ, so commands there would not use that project. Nothing was "
                        "changed.")


def git_folders(roots: list[Path]) -> list[Path]:
    """Folders holding `.git`, at most two levels below each root."""
    found: list[Path] = []
    for root in roots:
        for depth in ("*", "*/*"):
            found += [p for p in root.glob(depth) if p.is_dir() and (p / ".git").exists()]
    return list(dict.fromkeys(found))


def refresh(roots: list[Path] | None) -> list[dict[str, Any]]:
    """Check each project's current folder: ok, moved (a checkout found that the identity rule gives to the
    project, then linked) or missing."""
    operations.require_init()
    registry_store, commons_store = stores.open_shared()
    try:
        every = registry.projects(registry_store.conn)
        known = [(p, registry.paths(registry_store.conn, p["id"])) for p in every]
        search_roots = roots or sorted({Path(paths[0]["path"]).parent for _, paths in known if paths})
        candidates = {}
        for folder in git_folders([r for r in search_roots if r.is_dir()]):
            found = projects.resolve(folder)
            candidates[found.folder] = _owner_by_rule(found, every, registry.by_path(registry_store.conn, found.folder))
    finally:
        registry_store.close()
        commons_store.close()
    return [_refresh_one(project, paths, candidates) for project, paths in known]


def _owner_by_rule(found: projects.Identity, every: list[dict[str, Any]], path_owner: str | None) -> str | None:
    """The project the identity rule gives this folder to, or None (unknown, or several could claim it)."""
    try:
        return projects.match(found, every, path_owner)
    except ToolError:
        return None


def _refresh_one(project: dict[str, Any], paths: list[dict[str, Any]], candidates: dict[str, str | None]) -> dict[str, Any]:
    """The refresh result of one project, linking a moved folder when one is found."""
    current = paths[0]["path"] if paths else None
    if current and os.path.isdir(current):
        return {"project": project["name"], "status": "ok", "path": base.hide_home(current)}
    found = next((f for f, owner in candidates.items() if owner == project["id"]), None)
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
