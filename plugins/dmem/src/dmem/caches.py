"""Small JSON files the plugin's hooks read instead of opening a store (session-hooks spec).

`cache/index.json` holds every project's name, sharing setting and folders, and the topic counts of the commons by
project. `cache/brief/<project id>.json` holds one project's own decision count, recent listing lines and topic
counts. Both are written from the stores a session already has open, so a refresh opens nothing more. A failed
refresh never fails the command: the caches are a convenience and can be deleted at any time.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Final

from dmem import base, events, ids, registry, render

VERSION: Final[int] = 1
BRIEF_LINES: Final[int] = 5
TOPIC_IDS: Final[int] = 3


def cache_dir() -> Path:
    """The cache folder inside the data home."""
    return base.home() / "cache"


def brief_path(project_id: str) -> Path:
    """The brief cache file of one project."""
    return cache_dir() / "brief" / f"{project_id}.json"


def refresh(registry_conn: sqlite3.Connection, commons_conn: sqlite3.Connection,
            own_conn: sqlite3.Connection | None, project: dict[str, Any] | None) -> None:
    """Rewrite the index (unless a newer snapshot is already there) and, when the session has a project store,
    that project's brief. Never raises."""
    try:
        fresh = index(registry_conn, commons_conn)
        if fresh["registry_seq"] >= _seq_on_disk():
            _write(cache_dir() / "index.json", fresh)
        if own_conn is not None and project is not None:
            _write(brief_path(project["id"]), _snapshot(own_conn, project))
    except (OSError, sqlite3.Error, ValueError):
        pass                                      # the caches are a convenience; the command goes on


def _snapshot(own_conn: sqlite3.Connection, project: dict[str, Any]) -> dict[str, Any]:
    """The brief read in one read transaction, so a decision committed meanwhile by another session is either
    wholly in it or wholly out (joins the caller's transaction when there is one)."""
    if own_conn.in_transaction:
        return brief(own_conn, project)
    own_conn.execute("BEGIN")
    try:
        return brief(own_conn, project)
    finally:
        own_conn.execute("COMMIT")


def _seq_on_disk() -> int:
    """The registry sequence number of the index on disk (0 when there is none or it cannot be read)."""
    try:
        value = json.loads((cache_dir() / "index.json").read_text(encoding="utf-8")).get("registry_seq", 0)
    except (OSError, ValueError, AttributeError):
        return 0
    return value if isinstance(value, int) else 0


def withdraw_index() -> None:
    """Delete the index before a change that withdraws shared data (sharing turned off), so no hook can read the
    old one afterwards; the change then writes a new one.

    Raises:
        OSError: the index exists and could not be deleted (the change must not go ahead).
    """
    (cache_dir() / "index.json").unlink(missing_ok=True)


def clear() -> None:
    """Delete every cache file (after a restore or a full rebuild); they fill again as commands run."""
    shutil.rmtree(cache_dir(), ignore_errors=True)


def _write(path: Path, data: dict[str, Any]) -> None:
    """Write JSON under a temporary name, then rename it, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, path)


def index(registry_conn: sqlite3.Connection, commons_conn: sqlite3.Connection) -> dict[str, Any]:
    """What the hooks need to tell a folder's project by the same rule as the commands (`dmem.identity`): each
    project's name, sharing, identity and folders, the project last seen at each folder, and the commons' accepted
    topic counts by project. `registry_seq` orders snapshots, so an older one never replaces a newer one."""
    projects = {p["id"]: {"name": p["name"], "sharing": p["sharing"], "roots": p["roots"], "remote": p["remote"],
                          "strength": p["strength"],
                          "paths": [row["path"] for row in registry.paths(registry_conn, p["id"])]}
                for p in registry.projects(registry_conn)}
    owners = {path: registry.by_path(registry_conn, path) for project in projects.values() for path in project["paths"]}
    shared: dict[str, dict[str, int]] = {}
    for key, project_id, count in commons_conn.execute("""SELECT et.topic_key, e.project_id, COUNT(*)
            FROM entry_topics et JOIN entries e ON e.id = et.entry_id WHERE e.status = 'accepted'
            GROUP BY et.topic_key, e.project_id"""):
        shared.setdefault(key, {})[project_id] = count
    return {"version": VERSION, "registry_seq": (events.last(registry_conn) or (0, ""))[0], "projects": projects,
            "owners": owners, "shared_topics": shared}


def brief(own_conn: sqlite3.Connection, project: dict[str, Any]) -> dict[str, Any]:
    """One project's own accepted decisions: the count, the most recent as listing lines, and topic counts."""
    rows = own_conn.execute("""SELECT id, title, decided_at, precision, decided_by, approved_by, status, review,
        primary_topic FROM decisions WHERE status = 'accepted' ORDER BY decided_start DESC, id DESC""").fetchall()
    shorts = ids.short_forms([r[0] for r in own_conn.execute("SELECT id FROM decisions")])
    lines = [render.line({**dict(row), "short": shorts[row["id"]], "origin": render.THIS,
                          "topics": [row["primary_topic"]] if row["primary_topic"] else []})
             for row in rows[:BRIEF_LINES]]
    topics: dict[str, dict[str, Any]] = {}
    for key, decision_id in own_conn.execute("""SELECT dt.topic_key, d.id FROM decision_topics dt
            JOIN decisions d ON d.id = dt.decision_id WHERE d.status = 'accepted'
            ORDER BY d.decided_start DESC, d.id DESC"""):
        entry = topics.setdefault(key, {"count": 0, "ids": []})
        entry["count"] += 1
        if len(entry["ids"]) < TOPIC_IDS:
            entry["ids"].append(shorts[decision_id])
    return {"version": VERSION, "name": project["name"], "count": len(rows), "lines": lines, "topics": topics}
