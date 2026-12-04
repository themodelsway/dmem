"""Subcommands for the data home: init, status, rebuild, backup and restore."""
from __future__ import annotations

import argparse
from typing import Any

from dmem import backup, base, common, operations, project_store, queries, schema, search, stores
from dmem.cli import args as shared


def cmd_init(args: argparse.Namespace) -> None:
    """Create the data home; safe to repeat."""
    del args
    created = operations.init_home()
    where = common.hide_home(str(base.home()))
    print(f"Created {where}." if created else f"Already set up at {where} (nothing changed).")


def setup_state() -> str:
    """One word for the skills: ok, not-initialized or store-error."""
    if not base.registry_path().exists():
        return "not-initialized"
    paths = [base.registry_path(), base.commons_path(), *(base.project_store_path(p) for p in stores.project_ids_on_disk())]
    for path in paths:
        if path.exists():
            try:
                store = stores.open_store(path, "registry" if path == base.registry_path() else
                                          "commons" if path == base.commons_path() else "project")
            except stores.StoreError:
                return "store-error"
            try:
                if stores.quick_check(store):
                    return "store-error"
            finally:
                store.close()
    return "ok"


def cmd_status(args: argparse.Namespace) -> int:
    """Print the setup state, or a short summary of the data."""
    if args.setup:
        print(setup_state())
        return 0
    with queries.reading(shared.folder(args)) as view:
        own = len(project_store.decision_ids(view.stores.own.conn)) if view.stores.own else 0
        entries = view.stores.commons.conn.execute("SELECT count(*) FROM entries").fetchone()[0]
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
    p = sub.add_parser("init", help="create the data home (safe to repeat)")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("status", help="where the data is and how much there is")
    p.add_argument("--setup", action="store_true", help="print one word: ok, not-initialized or store-error")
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
