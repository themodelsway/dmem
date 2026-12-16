"""Subcommands for the data home: init, status, rebuild, backup and restore."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from dmem import backup, base, binding, common, ledger, operations, projects, queries, sandbox_access, schema, search, stores
from dmem.cli import args as shared


def cmd_init(args: argparse.Namespace) -> None:
    """Create the data home (safe to repeat), then set up this workspace."""
    created, moved = operations.init_home()
    where = common.hide_home(str(base.home()))
    print(f"Created {where}." if created else f"Data home {where} (already set up).")
    if moved:
        print(f"Moved {moved} project(s) from the earlier layout into one file; the old files are under "
              f"{common.hide_home(str(base.backups_dir()))}.")
    print("\n".join(binding.init(shared.folder(args), new=args.new)))
    advice = sandbox_access.all_advice(shared.folder(args))
    if advice:
        print("\n" + "\n".join(advice))


def setup_state(cwd: Path) -> str:
    """One word for the skills: ok, not-initialized, store-error or no-workspace."""
    if not base.db_path().exists():
        return "not-initialized"
    try:
        with stores.opened() as store:
            if stores.quick_check(store):
                return "store-error"
            _, project = operations.project_here(store, cwd)
    except stores.StoreError:
        return "store-error"
    return "ok" if project is not None else "no-workspace"    # bound with readable settings (own or main's)


def _location(place: projects.Place) -> str:
    """The workspace kind as shown by status."""
    return {"worktree": "git worktree", "bare-worktree": "worktree of a bare repository", "git": "git checkout",
            "folder": "folder without git"}[place.kind]


def cmd_status(args: argparse.Namespace) -> int:
    """Print the setup state, or a short summary of what this workspace sees."""
    if args.setup:
        print(setup_state(shared.folder(args)))
        return 0
    with queries.reading(shared.folder(args)) as view:
        counts = ledger.counts(view.store.conn, view.scope)
        own = counts.get(view.project_id or "", 0)
        shared_count = sum(n for pid, n in counts.items() if pid != view.project_id)
        info: dict[str, Any] = {
            "dmem": 1, "kind": "status", "data_home": common.hide_home(str(base.home())),
            "workspace": {"folder": common.hide_home(view.place.root), "kind": view.place.kind,
                          "set_up": view.place.set_up},
            "project": {"id": view.project["id"], "name": view.project["name"], "sharing": view.project["sharing"]}
            if view.project else None,
            "decisions": own, "shared_tech_decisions": shared_count,
            "full_text": "fts5" if search.has_fts(view.store.conn) else "built-in", "schema": schema.VERSION,
            "referred_skipped": [{"name": r.name, "reason": r.reason} for r in view.skipped]}
        kind = _location(view.place)
    for access in sandbox_access.check(shared.folder(args)):
        info[f"{access.agent}_sandbox"] = {"state": access.state,
                                           "missing": [common.hide_home(p) for p in access.missing]}
    advice = sandbox_access.all_advice(shared.folder(args))
    if args.format == "json":
        common.emit(common.dump_json(info))
    else:
        name = info["project"]["name"] if info["project"] else "not set up (run `dmem init`)"
        common.emit(f"data home {info['data_home']}\nworkspace {info['workspace']['folder']} ({kind})\n"
                    f"project   {name}\ndecisions {own}\nshared    {shared_count}\n"
                    + "".join(f"(left out {r['name']}: {r['reason']})\n" for r in info["referred_skipped"])
                    + "".join(f"\n{line}" for line in advice) + ("\n" if advice else ""))
    return 0


def cmd_rebuild(args: argparse.Namespace) -> None:
    """Rebuild derived tables from events: this project's, or (--all) the whole file."""
    if args.all:
        count = operations.rebuild_all()
        print(f"Rebuilt the whole database from {count} events.")
    else:
        count = operations.rebuild_one(shared.folder(args))
        print(f"Rebuilt this project's decisions from {count} events.")


def cmd_backup(args: argparse.Namespace) -> None:
    """Copy the database into a dated folder under backups/."""
    del args
    done = backup.backup()
    print(f"Backed up the database to {done['folder']}.")


def cmd_restore(args: argparse.Namespace) -> None:
    """Restore from a backup folder: the whole database, or (--project) this workspace's own project."""
    folder = common.user_path(args.backup)
    if args.project is None:
        done = backup.restore(folder)
        print(f"Restored the whole database. A safety backup is at {done['safety_backup']}.")
        return
    with queries.reading(shared.folder(args)) as view:
        project = queries.own_project(view, args.project)
    done = backup.restore_project(folder, project)
    print(f"Restored project {project['name']} ({done['events']} events). A safety backup is at "
          f"{done['safety_backup']}.")


def register(sub: Any) -> None:
    """Add the admin subcommands."""
    p = sub.add_parser("init", help="create the data home and set up this workspace (safe to repeat)",
                       epilog="example: dmem init --cwd ~/work/my-project")
    p.add_argument("--new", action="store_true", help="start a new project here, even when this folder's path was "
                                                       "another project before (it keeps its decisions)")
    shared.add_cwd(p)
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("status", help="where the data is and what this workspace sees",
                       epilog="example: dmem status --format text")
    p.add_argument("--setup", action="store_true", help="print one word: ok, not-initialized, store-error or no-workspace")
    shared.add_cwd(p)
    shared.add_format(p)
    p.set_defaults(fn=cmd_status)
    p = sub.add_parser("rebuild", help="rebuild this project's derived tables from its stored events",
                       epilog="example: dmem rebuild --all")
    p.add_argument("--all", action="store_true", help="the whole database (maintenance; prints no decisions)")
    shared.add_cwd(p)
    p.set_defaults(fn=cmd_rebuild)
    p = sub.add_parser("backup", help="copy the database into a dated folder under backups/ (the newest 10 are kept)",
                       epilog="example: dmem backup")
    p.set_defaults(fn=cmd_backup)
    p = sub.add_parser("restore", help="restore from a backup folder (a safety backup is taken first)",
                       epilog="example: dmem restore ~/.dmem/backups/20261201T090000Z --project alpha")
    p.add_argument("backup", metavar="BACKUP", help="the backup folder exactly as `dmem backup` printed it")
    p.add_argument("--project", metavar="P", help="restore only this workspace's own project (its name or id)")
    shared.add_cwd(p)
    p.set_defaults(fn=cmd_restore)
