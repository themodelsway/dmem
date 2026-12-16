"""Small JSON files the plugin's hooks read instead of opening the database (session-hooks spec).

`cache/index.json` holds every bound folder with its project id (what the hooks need to tell a folder's project by
the commands' own rule, `dmem.identity`). `cache/brief/<project id>.json` holds one
project's name, its accepted decision count, its topics with their decision ids (no titles or other text), and its
harvest offer: the last harvest and postponement times, and the `[harvest]` schedule of each of its folders with
settings, with the settings file's modification time. Both are written from the database a command
already has open. A failed refresh never fails the command: the caches are a convenience and can be deleted at any
time.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from dmem import base, events, ids, ledger, registry, workspace
from dmem.base import ToolError

VERSION: Final[int] = 3
TOPIC_IDS: Final[int] = 3


def cache_dir() -> Path:
    """The cache folder inside the data home."""
    return base.home() / "cache"


def brief_path(project_id: str) -> Path:
    """The brief cache file of one project."""
    return cache_dir() / "brief" / f"{project_id}.json"


def refresh(conn: sqlite3.Connection, project: dict[str, Any] | None) -> None:
    """Rewrite the index (unless a newer snapshot is already there) and, for a command's own project, its brief.
    Never raises."""
    try:
        fresh = _snapshot(conn, index)
        if fresh["seq"] >= _seq_on_disk():
            _write(cache_dir() / "index.json", fresh)
        if project is not None:
            _write(brief_path(project["id"]), _snapshot(conn, lambda c: brief(c, project)))
    except (OSError, sqlite3.Error, ValueError):
        pass                                      # the caches are a convenience; the command goes on


def _snapshot(conn: sqlite3.Connection, read: Callable[[sqlite3.Connection], dict[str, Any]]) -> dict[str, Any]:
    """`read(conn)` in one read transaction, so a change committed meanwhile by another session is either wholly in
    it or wholly out (joins the caller's transaction when there is one)."""
    if conn.in_transaction:
        return read(conn)
    conn.execute("BEGIN")
    try:
        return read(conn)
    finally:
        conn.execute("COMMIT")


def _seq_on_disk() -> int:
    """The event sequence number of the index on disk (0 when there is none or it cannot be read)."""
    try:
        value = json.loads((cache_dir() / "index.json").read_text(encoding="utf-8")).get("seq", 0)
    except (OSError, ValueError, AttributeError):
        return 0
    return value if isinstance(value, int) else 0


def clear() -> None:
    """Delete every cache file (after a restore or a full rebuild); they fill again as commands run."""
    shutil.rmtree(cache_dir(), ignore_errors=True)


def _write(path: Path, data: dict[str, Any]) -> None:
    """Write JSON under a temporary name, then rename it, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, path)


def index(conn: sqlite3.Connection) -> dict[str, Any]:
    """What the hooks need to tell a folder's project: every bound folder with its project id. `seq` orders
    snapshots, so an older one never replaces a newer one."""
    return {"version": VERSION, "seq": (events.last(conn) or (0, ""))[0], "folders": registry.bindings(conn)}


def brief(conn: sqlite3.Connection, project: dict[str, Any]) -> dict[str, Any]:
    """One project's own accepted decisions: their count, and each topic's count and first ids (for the hints)."""
    pid = project["id"]
    shorts = ids.short_forms(ledger.decision_ids(conn, ledger.Scope(own=(pid,))))
    topics: dict[str, dict[str, Any]] = {}
    for key, decision_id in ledger.accepted_topics(conn, pid):
        entry = topics.setdefault(key, {"count": 0, "ids": []})
        entry["count"] += 1
        if len(entry["ids"]) < TOPIC_IDS:
            entry["ids"].append(shorts[decision_id])
    return {"version": VERSION, "name": project["name"], "count": ledger.accepted_count(conn, pid), "topics": topics,
            "harvest": harvest(conn, pid)}


def harvest(conn: sqlite3.Connection, project_id: str) -> dict[str, Any]:
    """The harvest offer's dates (from the project's harvest state) and each set-up folder's schedule, keyed by the
    folder's real path; a folder whose settings cannot be read as a schedule is marked `error`."""
    state = ledger.meta_get(conn, project_id, "harvest")
    state = state if isinstance(state, dict) else {}
    schedules: dict[str, dict[str, Any]] = {}
    for folder in (f["path"] for f in registry.folders(conn, project_id)):
        try:
            mtime = workspace.settings_path(folder).stat().st_mtime_ns
        except OSError:
            continue
        try:
            found = workspace.schedule(folder)
            schedules[folder] = {"background": found.background, "days": found.days, "mtime": mtime}
        except ToolError:
            schedules[folder] = {"error": True, "mtime": mtime}
    return {"last": state.get("last"), "postponed": state.get("postponed"), "schedules": schedules}
