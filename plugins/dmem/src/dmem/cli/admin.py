"""Subcommands for the data home: init, status, rebuild, backup and restore."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from dmem import backup, base, common, operations, project_store, projects, queries, schema, search, stores
from dmem import workspace
from dmem.cli import args as shared


def cmd_init(args: argparse.Namespace) -> None:
    """Create the data home (safe to repeat), and this workspace's settings when it has none."""
    created = operations.init_home()
    where = common.hide_home(str(base.home()))
    print(f"Created {where}." if created else f"Already set up at {where} (nothing changed).")
    print(init_workspace(shared.folder(args)))


def init_workspace(cwd: Path) -> str:
    """Write the workspace's settings, referring every other sharing project this session can open; one line
    saying what was done."""
    identity = projects.resolve(cwd)
    folder = identity.folder
    if workspace.settings_path(folder).exists():
        return f"This workspace's settings are in {workspace.FOLDER}/{workspace.FILE} (nothing changed)."
    registry_store, commons_store = stores.open_shared()
    try:
        own = operations.find_project(registry_store, identity)
        referred = workspace.proposed(registry_store.conn, own)
    finally:
        registry_store.close()
        commons_store.close()
    if workspace.write_first(folder, referred) is None:
        return "This folder holds the data home, so no workspace settings were written."
    names = ", ".join(sorted(referred)) or "none"
    return (f"Referred {len(referred)} other project(s) for this workspace: {names}. Edit "
            f"{workspace.FOLDER}/{workspace.FILE} to change it.")


def setup_state(cwd: Path) -> str:
    """One word for the skills: ok, not-initialized, store-error or no-workspace. Only the registry, the commons
    and this project's store are opened."""
    if not base.registry_path().exists():
        return "not-initialized"
    identity = projects.resolve(cwd)
    paths = [(base.registry_path(), "registry"), (base.commons_path(), "commons")]
    for path, kind in paths:
        if store_damaged(path, kind):
            return "store-error"
    registry_store, commons_store = stores.open_shared()
    try:
        own = operations.find_project(registry_store, identity)
    finally:
        registry_store.close()
        commons_store.close()
    if own and store_damaged(base.project_store_path(own), "project"):
        return "store-error"
    return "ok" if workspace.settings_path(identity.folder).exists() else "no-workspace"


def store_damaged(path: Path, kind: str) -> bool:
    """True when the store at `path` exists and cannot be opened or fails its quick check."""
    if not path.exists():
        return False
    try:
        store = stores.open_store(path, kind)
    except stores.StoreError:
        return True
    try:
        return bool(stores.quick_check(store))
    finally:
        store.close()


def cmd_status(args: argparse.Namespace) -> int:
    """Print the setup state, or a short summary of the data."""
    if args.setup:
        print(setup_state(shared.folder(args)))
        return 0
    with queries.reading(shared.folder(args)) as view:
        own = len(project_store.decision_ids(view.stores.own.conn)) if view.stores.own else 0
        entries = sum(1 for (pid,) in view.stores.commons.conn.execute("SELECT project_id FROM entries")
                      if pid not in view.hidden)
        info: dict[str, Any] = {
            "dmem": 1, "kind": "status", "data_home": common.hide_home(str(base.home())),
            "project": {"id": view.project["id"], "name": view.project["name"], "sharing": view.project["sharing"]}
            if view.project else None,
            "decisions": own, "shared_tech_decisions": entries,
            "full_text": "fts5" if search.has_fts(view.stores.commons.conn, "commons") else "built-in",
            "schema": schema.VERSION}
    if args.format == "json":
        common.emit(common.dump_json(info))
    else:
        name = info["project"]["name"] if info["project"] else "none here"
        common.emit(f"data home {info['data_home']}\nproject   {name}\ndecisions {own}\nshared    {entries}\n"
                    f"search    {info['full_text']}\n")
    return 0


def cmd_rebuild(args: argparse.Namespace) -> None:
    """Rebuild derived tables from events: this project's, or (owner) every project's and the commons."""
    if args.all:
        entries = operations.rebuild_all()
        print(f"Rebuilt every project store and the commons ({entries} shared entries).")
    else:
        count = operations.rebuild_one(shared.folder(args))
        print(f"Rebuilt this project's store from {count} events.")


def cmd_backup(args: argparse.Namespace) -> None:
    """Copy every store into a dated folder under backups/."""
    del args
    done = backup.backup()
    print(f"Backed up {len(done['files'])} stores to {done['folder']}.")


def cmd_restore(args: argparse.Namespace) -> None:
    """Restore from a backup folder (all stores, or one project's)."""
    done = backup.restore(common.user_path(args.backup), args.project)
    removed = (f" Removed {len(done['removed'])} project store(s) the backup does not have; they are in the safety "
               "backup." if done["removed"] else "")
    print(f"Restored {', '.join(done['restored'])}.{removed} A safety backup is at {done['safety_backup']}; "
          f"the commons holds {done['commons_entries']} shared entries.")


def register(sub: Any) -> None:
    """Add the admin subcommands."""
    p = sub.add_parser("init", help="create the data home and this workspace's settings (safe to repeat)")
    shared.add_cwd(p)
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("status", help="where the data is and how much there is")
    p.add_argument("--setup", action="store_true", help="print one word: ok, not-initialized, store-error or no-workspace")
    shared.add_cwd(p)
    shared.add_format(p)
    p.set_defaults(fn=cmd_status)
    p = sub.add_parser("rebuild", help="rebuild derived tables from the stored events")
    p.add_argument("--all", action="store_true", help="every project store and the commons (owner)")
    shared.add_cwd(p)
    p.set_defaults(fn=cmd_rebuild)
    p = sub.add_parser("backup", help="copy every store into a dated folder")
    p.set_defaults(fn=cmd_backup)
    p = sub.add_parser("restore", help="restore stores from a backup folder (a safety backup is taken first)")
    p.add_argument("backup", metavar="BACKUP", help="a folder under backups/")
    p.add_argument("--project", metavar="P", help="restore only this project's store (name or id)")
    p.set_defaults(fn=cmd_restore)
