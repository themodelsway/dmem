"""Harvest runs for the current project: scan, the next windows, ingest, and the done-state (harvest spec, D3).

`harvest/state.json` in the data home holds, for each project folder, the ids of windows already handled and the
size and modification time of files whose windows are all handled (those files are not read again until they
change). Window text is never stored.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from dmem import base, operations, projects, queries, registry
from dmem.base import ToolError
from dmem.harvest import sources, windows
from dmem.harvest.sources import Source

STATE_VERSION: Final[int] = 1


@dataclass
class Pending:
    """The project's undone windows, by source, and what a run needs to save afterwards."""

    project: dict[str, Any] | None
    key: str                                           # the project's folder: the state key
    by_source: list[tuple[Source, list[dict[str, Any]]]]


def state_path() -> Path:
    """The harvest state file."""
    return base.home() / "harvest" / "state.json"


def load_state() -> dict[str, Any]:
    """The harvest state ({"projects": {folder: {"done": [...], "files": {...}}}}), empty when missing."""
    try:
        state = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    return state if isinstance(state, dict) and state.get("version") == STATE_VERSION else {
        "version": STATE_VERSION, "projects": {}}


def save_state(state: dict[str, Any]) -> None:
    """Write the state under a temporary name, then rename it."""
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".state.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def stamp(path: Path) -> list[int]:
    """[modification time in ns, size] of a file ([0, 0] when it is gone)."""
    try:
        info = path.stat()
    except OSError:
        return [0, 0]
    return [info.st_mtime_ns, info.st_size]


def roots_of(cwd: Path) -> tuple[dict[str, Any] | None, str, list[str]]:
    """(the project or None, its current folder, every folder it was seen in), all as real paths."""
    folder = os.path.realpath(projects.resolve(cwd).folder)
    with queries.reading(cwd) as view:
        project = view.project
        seen = [p["path"] for p in registry.paths(view.stores.registry.conn, project["id"])] if project else []
    return project, folder, list(dict.fromkeys([folder, *(os.path.realpath(p) for p in seen)]))


def pending(cwd: Path) -> Pending:
    """Every undone window of the project of `cwd`; files found fully done are remembered in the state."""
    project, folder, roots = roots_of(cwd)
    state = load_state()
    entry = state["projects"].setdefault(folder, {"done": [], "files": {}})
    done, files = set(entry["done"]), entry["files"]
    found: list[tuple[Source, list[dict[str, Any]]]] = []
    for source in sources.discover(roots, Path(folder)):
        key = str(source.path)
        if files.get(key) == stamp(source.path):
            continue
        left = [w for w in windows.of_source(source) if w["id"] not in done]
        if left:
            found.append((source, left))
        else:
            files[key] = stamp(source.path)
    save_state(state)
    return Pending(project, folder, found)


def scan(cwd: Path) -> dict[str, Any]:
    """Files, undone windows and characters per source kind, without any window text."""
    run = pending(cwd)
    totals: dict[str, dict[str, int]] = {}
    for source, left in run.by_source:
        entry = totals.setdefault(source.kind, {"files": 0, "windows": 0, "chars": 0})
        entry["files"] += 1
        entry["windows"] += len(left)
        entry["chars"] += sum(len(w["text"]) for w in left)
    rows = [{"kind": kind, **counts} for kind, counts in sorted(totals.items())]
    total = {k: sum(r[k] for r in rows) for k in ("files", "windows", "chars")}
    return {"project": run.project, "sources": rows, "total": total}


def next_windows(cwd: Path, limit: int) -> tuple[dict[str, Any] | None, list[dict[str, Any]], int]:
    """(project, up to `limit` undone windows oldest first, how many more remain)."""
    run = pending(cwd)
    every = sorted((w for _, left in run.by_source for w in left), key=lambda w: (w["at"], w["id"]))
    return run.project, every[:limit], max(0, len(every) - limit)


def ingest(cwd: Path, raw: Any) -> dict[str, Any]:
    """Record the drafts as unreviewed (all or nothing), skipping repeated sources, then mark the windows done.

    Raises:
        ToolError: the input is not {"windows": [...], "drafts": [...]}, or a draft is invalid (nothing is stored).
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("windows", []), list) or not isinstance(
            raw.get("drafts", []), list):
        raise ToolError('ingest needs {"windows": [window ids], "drafts": [decision drafts]}')
    known = recorded_hashes(cwd)
    drafts = raw.get("drafts", [])
    fresh = [d for d in drafts if not (isinstance(d, dict) and _hash(d) in known)]
    repeats = [str(d.get("title")) for d in drafts if isinstance(d, dict) and _hash(d) in known]
    stored = operations.record(cwd, fresh, review="unreviewed") if fresh else []
    mark_done(cwd, [str(w) for w in raw.get("windows", [])])
    return {"recorded": [s["id"] for s in stored], "repeats": repeats}


def _hash(draft: dict[str, Any]) -> str | None:
    """The source hash a draft names, or None."""
    source = draft.get("source")
    return source.get("hash") if isinstance(source, dict) and source.get("hash") else None


def recorded_hashes(cwd: Path) -> set[str]:
    """The source hashes already recorded in this project."""
    with queries.reading(cwd) as view:
        if view.stores.own is None:
            return set()
        return {r[0] for r in view.stores.own.conn.execute("SELECT hash FROM sources WHERE hash IS NOT NULL")}


def mark_done(cwd: Path, window_ids: list[str]) -> None:
    """Add window ids to the project's done set."""
    folder = os.path.realpath(projects.resolve(cwd).folder)
    state = load_state()
    entry = state["projects"].setdefault(folder, {"done": [], "files": {}})
    entry["done"] = sorted(set(entry["done"]) | set(window_ids))
    save_state(state)
