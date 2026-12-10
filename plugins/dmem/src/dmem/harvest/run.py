"""Harvest runs for the current project: scan, the next windows, ingest, and the done-state (harvest spec, D3).

The done-state lives in the project's own store (meta `harvest`): the ids of windows already handled and the size
and modification time of files whose windows are all handled (those files are not read again until they change).
Window ids do not depend on where the project's folder is, so a moved project keeps its progress. Ingest checks
repeats, records the drafts and marks the windows done in one transaction. Window text is never stored.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from dmem import operations, projects, queries, registry
from dmem.base import ToolError
from dmem.harvest import sources, windows
from dmem.harvest.sources import Source
from dmem.stores import Store

STATE_KEY: Final[str] = "harvest"


@dataclass
class Pending:
    """The project's undone windows, by source."""

    project: dict[str, Any] | None
    by_source: list[tuple[Source, list[dict[str, Any]]]]


def load_state(own: Store | None) -> dict[str, Any]:
    """The project's harvest state ({"done": [...], "files": {...}}), empty without a store or a state."""
    state = own.meta_get(STATE_KEY) if own is not None else None
    if not isinstance(state, dict):
        return {"done": [], "files": {}}
    return {"done": list(state.get("done") or []), "files": dict(state.get("files") or {})}


def save_files(own: Store, files: dict[str, list[int]]) -> None:
    """Remember fully handled files (merged with what another session saved meanwhile)."""
    with own.transaction(write=True):
        state = load_state(own)
        state["files"].update(files)
        own.meta_put(STATE_KEY, state)


def stamp(path: Path) -> list[int]:
    """[modification time in ns, size] of a file ([0, 0] when it is gone)."""
    try:
        info = path.stat()
    except OSError:
        return [0, 0]
    return [info.st_mtime_ns, info.st_size]


def roots_of(view: queries.View, cwd: Path) -> tuple[str, list[str]]:
    """(the project's current folder, every folder it was seen in that is still its own), all as real paths.

    A folder where another project has been seen since (a different repository now at an old path) is left out,
    because its history may be that project's.
    """
    folder = os.path.realpath(projects.resolve(cwd).folder)
    project = view.project
    conn = view.stores.registry.conn
    seen = [p["path"] for p in registry.paths(conn, project["id"])
            if registry.by_path(conn, p["path"]) == project["id"]] if project else []
    return folder, list(dict.fromkeys([folder, *(os.path.realpath(p) for p in seen)]))


def pending(cwd: Path) -> Pending:
    """Every undone window of the project of `cwd`; files found fully done are remembered in its store."""
    with queries.reading(cwd) as view:
        folder, roots = roots_of(view, cwd)
        own = view.stores.own
        state = load_state(own)
        done, files = set(state["done"]), state["files"]
        found: list[tuple[Source, list[dict[str, Any]]]] = []
        finished: dict[str, list[int]] = {}
        for source in sources.discover(roots, Path(folder)):
            key = str(source.path)
            if files.get(key) == stamp(source.path):
                continue
            left = [w for w in windows.of_source(source) if w["id"] not in done]
            if left:
                found.append((source, left))
            else:
                finished[key] = stamp(source.path)
        if finished and own is not None:
            save_files(own, finished)
        return Pending(view.project, found)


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
    """In one transaction: skip drafts whose source is already recorded (or repeated in the batch), record the rest
    as unreviewed (all or nothing), and mark the windows done.

    Raises:
        ToolError: the input is not {"windows": [...], "drafts": [...]}, or a draft is invalid (nothing is stored).
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("windows", []), list) or not isinstance(
            raw.get("drafts", []), list):
        raise ToolError('ingest needs {"windows": [window ids], "drafts": [decision drafts]}')
    window_ids = [str(w) for w in raw.get("windows", [])]
    repeats: list[str] = []

    def before(own: Store, drafts: list[Any]) -> list[Any]:
        known = {r[0] for r in own.conn.execute("SELECT hash FROM sources WHERE hash IS NOT NULL")}
        fresh = []
        for draft in drafts:
            digest = draft["source"].get("hash")
            if digest and digest in known:
                repeats.append(draft["title"])
                continue
            known |= {digest} if digest else set()
            fresh.append(draft)
        state = load_state(own)
        state["done"] = sorted(set(state["done"]) | set(window_ids))
        own.meta_put(STATE_KEY, state)
        return fresh

    stored = operations.record(cwd, raw.get("drafts", []), review="unreviewed", before=before, allow_empty=True)
    return {"recorded": [s["id"] for s in stored], "repeats": repeats}
