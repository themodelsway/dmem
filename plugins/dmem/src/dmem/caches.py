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

from dmem import base, ids, registry, render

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
    """Rewrite the index and, when the session has a project store, that project's brief. Never raises."""
    try:
        _write(cache_dir() / "index.json", index(registry_conn, commons_conn))
        if own_conn is not None and project is not None:
            _write(brief_path(project["id"]), brief(own_conn, project))
    except (OSError, sqlite3.Error, ValueError):
        pass                                      # the caches are a convenience; the command goes on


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
    """Projects (name, sharing, git root commits, folders) and the commons' accepted topic counts by project."""
    projects = {p["id"]: {"name": p["name"], "sharing": p["sharing"], "roots": p["roots"],
                          "paths": [row["path"] for row in registry.paths(registry_conn, p["id"])]}
                for p in registry.projects(registry_conn)}
    shared: dict[str, dict[str, int]] = {}
    for key, project_id, count in commons_conn.execute("""SELECT et.topic_key, e.project_id, COUNT(*)
            FROM entry_topics et JOIN entries e ON e.id = et.entry_id WHERE e.status = 'accepted'
            GROUP BY et.topic_key, e.project_id"""):
        shared.setdefault(key, {})[project_id] = count
    return {"version": VERSION, "projects": projects, "shared_topics": shared}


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
