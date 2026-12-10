"""Backup and restore of every store, using SQLite's online backup so copies are consistent while sessions write.

  backups/<UTC timestamp>/registry.sqlite
  backups/<UTC timestamp>/commons/store.sqlite
  backups/<UTC timestamp>/projects/<project id>/store.sqlite
  backups/<UTC timestamp>/manifest.json     every file with its store kind, written last

The project stores are copied before the registry, so every project store in a backup is registered in it; a
project registered while the backup ran has its store copied after the registry, and a registered project that has
no store yet is listed in the manifest as `empty`. A full restore checks that the folder holds exactly the files its
manifest lists, each of the kind listed, every project store registered and every registered project either stored
or listed as empty, before it changes anything; a folder without a manifest can only restore single projects.

Restore always takes a safety backup first, copies into the live files page by page (other sessions simply wait),
and then rebuilds the commons. A full restore makes the live stores exactly the backup's set: a project store the
backup does not have is removed (it stays in the safety backup). If any step fails, the safety backup is copied
back, so the stores are never left part old, part new. Only the newest `backups_keep` folders are kept.
"""
from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any, Final

from dmem import base, config, operations, stores
from dmem.base import ToolError, hide_home

MANIFEST: Final[str] = "manifest.json"
REQUIRED_TABLES: Final[dict[str, tuple[str, ...]]] = {"registry": ("events", "projects", "paths"),
                                                      "commons": ("entries",), "project": ("events", "decisions")}
BUSY_CODES: Final[frozenset[int]] = frozenset({sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED})


class BusyTooLong(sqlite3.OperationalError):
    """A copy waited the busy timeout for another session's lock and gave up."""


def copy_database(source: sqlite3.Connection, target: sqlite3.Connection) -> None:
    """`source.backup(target)`, giving up after the busy timeout (Python's backup would otherwise retry forever).

    Raises:
        BusyTooLong: another session held a lock for longer than that.
    """
    deadline = time.monotonic() + stores.BUSY_TIMEOUT_MS / 1000

    def progress(status: int, _remaining: int, _total: int) -> None:
        if status in BUSY_CODES and time.monotonic() > deadline:
            raise BusyTooLong("database is locked")

    source.backup(target, progress=progress, sleep=0.05)


def live_files() -> dict[str, Path]:
    """{path relative to the data home: file} for every store that exists."""
    found = {"registry.sqlite": base.registry_path(), "commons/store.sqlite": base.commons_path()}
    for project_id in stores.project_ids_on_disk():
        found[f"projects/{project_id}/store.sqlite"] = base.project_store_path(project_id)
    return {rel: path for rel, path in found.items() if path.exists()}


def _stamp() -> str:
    return base.now().strftime("%Y%m%dT%H%M%SZ")


def _new_folder(label: str = "") -> Path:
    """A new, empty, dated backup folder that no earlier backup has."""
    root = base.backups_dir()
    root.mkdir(parents=True, exist_ok=True)
    name = _stamp() + (f"-{label}" if label else "")
    for number in range(1, 1000):
        folder = root / (name if number == 1 else f"{name}-{number}")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder
    raise ToolError("Too many backups with the same time; try again in a second.")


def backup(label: str = "") -> dict[str, Any]:
    """Copy every store into a new dated folder; return {folder, files}. Older folders beyond the limit go.

    Raises:
        ToolError: a store was busy for too long or could not be copied (the partial folder is removed).
    """
    operations.require_init()
    folder = _backup_into(_new_folder(label))
    prune(config.load()["backups_keep"])
    return {"folder": hide_home(str(folder)), "files": sorted(live_files()), "path": folder}


def _backup_into(folder: Path) -> Path:
    """Copy every live store into `folder`, project stores first and the registry last, then write the manifest
    (the folder is removed again when a copy fails); return the folder.

    Raises:
        ToolError: a store was busy for too long or could not be copied.
    """
    live = live_files()
    order = sorted(live, key=lambda rel: (rel == "registry.sqlite", rel))
    try:
        for rel in order:
            _copy_out(live[rel], folder / rel)
        late, empty = _late_projects(folder, set(order))
        for rel in late:
            _copy_out(base.home() / rel, folder / rel)
        manifest = {"version": 1, "files": {rel: kind_of(rel) for rel in [*order, *late]}, "empty": empty}
        (folder / MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    except (OSError, sqlite3.Error) as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise ToolError(f"Backup failed ({exc}); nothing was kept.") from exc
    return folder


def _copy_out(live: Path, target_path: Path) -> None:
    """Copy one live store to `target_path` in a backup folder."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(live, timeout=stores.BUSY_TIMEOUT_MS / 1000)) as source, \
            contextlib.closing(sqlite3.connect(target_path)) as target:
        copy_database(source, target)


def _registered(registry_file: Path) -> set[str]:
    """The ids of the projects a registry file knows."""
    with contextlib.closing(sqlite3.connect(f"file:{registry_file}?mode=ro", uri=True)) as conn:
        return {r[0] for r in conn.execute("SELECT id FROM projects")}


def _late_projects(folder: Path, copied: set[str]) -> tuple[list[str], list[str]]:
    """After the registry was copied: the stores of projects it knows that were not copied yet but exist now, and
    the ids of the projects it knows that have no store at all."""
    late, empty = [], []
    for project_id in sorted(_registered(folder / "registry.sqlite")):
        rel = f"projects/{project_id}/store.sqlite"
        if rel in copied:
            continue
        if (base.home() / rel).exists():
            late.append(rel)
        else:
            empty.append(project_id)
    return late, empty


def kind_of(rel: str) -> str:
    """The store kind of a file in a backup, from its relative path."""
    return "registry" if rel == "registry.sqlite" else "commons" if rel.startswith("commons/") else "project"


def prune(keep: int) -> list[str]:
    """Remove all but the newest `keep` backup folders; return the removed names."""
    root = base.backups_dir()
    folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name) if root.is_dir() else []
    removed = folders[:-keep] if keep and len(folders) > keep else []
    for folder in removed:
        shutil.rmtree(folder, ignore_errors=True)
    return [f.name for f in removed]


def _backup_files(folder: Path) -> dict[str, Path]:
    """{relative path: file} of the stores in a backup folder.

    Raises:
        ToolError: the folder does not exist or holds no stores.
    """
    if not folder.is_dir():
        raise ToolError(f"No backup folder at {hide_home(str(folder))}.")
    files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*.sqlite")}
    if not files:
        raise ToolError(f"{hide_home(str(folder))} holds no stores; nothing was changed.")
    return files


def _check(path: Path, kind: str) -> None:
    """Fail unless the backed-up file passes SQLite's integrity check and holds a store of `kind`."""
    try:
        with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
            result = conn.execute("PRAGMA quick_check").fetchone()[0]
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.DatabaseError as exc:
        result, tables = str(exc), set()
    if result != "ok":
        raise ToolError(f"{hide_home(str(path))} in the backup is damaged ({result}); nothing was changed.")
    if not set(REQUIRED_TABLES[kind]) <= tables:
        raise ToolError(f"{hide_home(str(path))} in the backup is not a {kind} store; nothing was changed.")


def _check_full(folder: Path, files: dict[str, Path]) -> None:
    """Fail unless the folder is a complete backup: a manifest that lists exactly its files, and a registry that
    knows every project store in it.

    Raises:
        ToolError: naming what is missing or extra; nothing is changed then.
    """
    shown = hide_home(str(folder))
    try:
        manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        listed = manifest["files"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ToolError(f"{shown} has no readable list of its stores, so it cannot be checked as a full backup; "
                        "restore single projects from it with --project. Nothing was changed.") from exc
    missing, extra = sorted(set(listed) - set(files)), sorted(set(files) - set(listed))
    if missing or extra or "registry.sqlite" not in files:
        detail = "; ".join(filter(None, [f"missing {', '.join(missing)}" if missing else "",
                                         f"not listed {', '.join(extra)}" if extra else ""])) or "no registry"
        raise ToolError(f"{shown} is not a complete backup ({detail}); nothing was changed.")
    for rel, path in files.items():
        _check(path, listed[rel])
    registered = _registered(files["registry.sqlite"])
    stored = {rel.split("/")[1] for rel in files if kind_of(rel) == "project"}
    unknown = sorted(stored - registered)
    if unknown:
        raise ToolError(f"{shown} holds project stores its registry does not know ({', '.join(unknown)}); nothing "
                        "was changed.")
    lacking = sorted(registered - stored - set(manifest.get("empty", [])))
    if lacking:
        raise ToolError(f"{shown} lacks the stores of registered projects ({', '.join(lacking)}); nothing was "
                        "changed.")


def restore(folder: Path, project_ref: str | None = None) -> dict[str, Any]:
    """Restore all stores, or only one project's, from a backup folder; a safety backup is taken first.

    Raises:
        ToolError: the folder is missing or damaged, or does not hold what is asked for; nothing is changed then.
            Or a copy failed; the safety backup was then put back.
    """
    operations.require_init()
    files = _backup_files(folder)
    if project_ref is not None:
        files = {rel: path for rel, path in files.items() if rel == f"projects/{_project_id(project_ref)}/store.sqlite"}
        if not files:
            raise ToolError(f"The backup has no store for project {project_ref}; nothing was changed.")
    elif "registry.sqlite" not in files:
        raise ToolError(f"{hide_home(str(folder))} holds no registry, so it is not a full backup; nothing was changed.")
    else:
        _check_full(folder, files)
    for rel, path in files.items():
        _check(path, kind_of(rel))
    safety = backup("before-restore")
    extra = [] if project_ref is not None else [rel for rel in live_files() if rel.startswith("projects/") and rel not in files]
    try:
        _copy_in(files)
        for rel in extra:
            _remove_store(base.home() / rel)
    except (OSError, sqlite3.Error) as exc:
        _put_back(safety["path"])
        raise ToolError(f"Restore failed ({exc}); the stores were put back from {safety['folder']}.") from exc
    entries = operations.rebuild_all()
    return {"restored": sorted(files), "removed": sorted(extra), "safety_backup": safety["folder"],
            "commons_entries": entries}


def _copy_in(files: dict[str, Path]) -> None:
    """Copy each backed-up store over its live file (created when missing)."""
    for rel, path in files.items():
        live = base.home() / rel
        live.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(sqlite3.connect(path)) as source, \
                contextlib.closing(sqlite3.connect(live, timeout=stores.BUSY_TIMEOUT_MS / 1000)) as target:
            copy_database(source, target)


def _remove_store(store_file: Path) -> None:
    """Delete a live store file and its SQLite side files."""
    for suffix in ("", "-wal", "-shm"):
        store_file.with_name(store_file.name + suffix).unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        store_file.parent.rmdir()                      # the project's folder, when nothing else is in it


def _put_back(safety: Path) -> None:
    """After a failed restore: make the live stores the safety backup's set again."""
    files = _backup_files(safety)
    _copy_in(files)
    for rel in live_files():
        if rel.startswith("projects/") and rel not in files:
            _remove_store(base.home() / rel)


def _project_id(ref: str) -> str:
    """The id of a registered project named by id or name."""
    registry_store, commons_store = stores.open_shared()
    try:
        return operations.project_by_ref(registry_store, ref)["id"]
    finally:
        registry_store.close()
        commons_store.close()
