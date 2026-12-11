"""Harvest runs for the current project: scan, the next windows, ingest, and the done-state (harvest spec, D3).

The done-state is the project's own state in the database (`harvest`): the ids of windows already handled and the size
and modification time of files whose windows are all handled (those files are not read again until they change).
Window ids do not depend on where the project's folder is, so a moved project keeps its progress. Ingest checks
repeats, records the drafts and marks the windows done in one transaction. Window text is never stored.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from dmem import ledger, operations, queries, registry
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


def load_state(store: Store, project_id: str | None) -> dict[str, Any]:
    """The project's harvest state ({"done": [...], "files": {...}}), empty without a project or a state."""
    state = ledger.meta_get(store.conn, project_id, STATE_KEY) if project_id else None
    if not isinstance(state, dict):
        return {"done": [], "files": {}}
    return {"done": list(state.get("done") or []), "files": dict(state.get("files") or {})}


def save_files(store: Store, project_id: str, files: dict[str, list[int]]) -> None:
    """Remember fully handled files (merged with what another session saved meanwhile)."""
    with store.transaction(write=True) as conn:
        state = load_state(store, project_id)
        state["files"].update(files)
        ledger.meta_put(conn, project_id, STATE_KEY, state)


def stamp(path: Path) -> list[int]:
    """[modification time in ns, size] of a file ([0, 0] when it is gone)."""
    try:
        info = path.stat()
    except OSError:
        return [0, 0]
    return [info.st_mtime_ns, info.st_size]


def roots_of(view: queries.View) -> tuple[str, list[str]]:
    """(the workspace folder, every folder bound to its project), all as real paths. A folder bound to another
    project is never among them, because its history is that project's."""
    folder = os.path.realpath(view.place.root)
    bound = [f["path"] for f in registry.folders(view.store.conn, view.project["id"])] if view.project else []
    return folder, list(dict.fromkeys([folder, *(os.path.realpath(p) for p in bound)]))


def pending(cwd: Path) -> Pending:
    """Every undone window of the project of `cwd`; files found fully done are remembered in its store."""
    with queries.reading(cwd, refer=[]) as view:
        if view.project is None:
            raise ToolError(operations.NOT_SET_UP)
        folder, roots = roots_of(view)
        owner = sources.Owner(view.project["id"], roots, registry.bindings(view.store.conn))
        state = load_state(view.store, view.project_id)
        done, files = set(state["done"]), state["files"]
        found: list[tuple[Source, list[dict[str, Any]]]] = []
        finished: dict[str, list[int]] = {}
        for source in sources.discover(owner, Path(folder)):
            key = str(source.path)
            if files.get(key) == stamp(source.path):
                continue
            left = [w for w in windows.of_source(source) if w["id"] not in done]
            if left:
                found.append((source, left))
            else:
                finished[key] = stamp(source.path)
        if finished and view.project_id:
            save_files(view.store, view.project_id, finished)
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
    as unreviewed (all or nothing), and mark the windows done. `undated` names the recorded drafts that had no
    `decided_at` and so are dated now.

    Raises:
        ToolError: the input is not {"windows": [...], "drafts": [...]}, or a draft is invalid (nothing is stored).
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("windows", []), list) or not isinstance(
            raw.get("drafts", []), list):
        raise ToolError('ingest needs {"windows": [window ids], "drafts": [decision drafts]}')
    window_ids = [str(w) for w in raw.get("windows", [])]
    repeats: list[str] = []
    undated = [str(d.get("title")) for d in raw.get("drafts", []) if isinstance(d, dict) and not d.get("decided_at")]

    def before(store: Store, project_id: str, drafts: list[Any]) -> list[Any]:
        known = ledger.source_hashes(store.conn, project_id)
        fresh = []
        for draft in drafts:
            digest = draft["source"].get("hash")
            if digest and digest in known:
                repeats.append(draft["title"])
                continue
            known |= {digest} if digest else set()
            fresh.append(draft)
        state = load_state(store, project_id)
        state["done"] = sorted(set(state["done"]) | set(window_ids))
        ledger.meta_put(store.conn, project_id, STATE_KEY, state)
        return fresh

    stored = operations.record(cwd, raw.get("drafts", []), review="unreviewed", before=before, allow_empty=True)
    return {"recorded": [s["id"] for s in stored], "repeats": repeats,
            "undated": [t for t in undated if t not in repeats]}
