"""The `project` subcommand: list, show, set (sharing) and link (a moved folder).

The command line sees only this workspace's project and the projects its `.dmem/config.toml` refers to; every
project is in the browser (`dmem ui`).
"""
from __future__ import annotations

import argparse
from typing import Any

from dmem import binding, common, ledger, queries, registry, workspace
from dmem.cli import args as shared

BROWSER_HINT = "Only this project and the projects referred in .dmem/config.toml are listed; to see every project, run `dmem ui`."


def _row(view: queries.View, project: dict[str, Any], counts: dict[str, int]) -> dict[str, Any]:
    folders = registry.folders(view.store.conn, project["id"])
    return {"id": project["id"], "name": project["name"], "sharing": project["sharing"],
            "current_path": common.hide_home(folders[0]["path"]) if folders else None,
            "decisions": counts.get(project["id"], 0), "this_project": project["id"] == view.project_id}


def cmd_list(args: argparse.Namespace) -> None:
    """This project and the referred projects (with why any is left out on this run)."""
    with queries.reading(shared.folder(args)) as view:
        counts = ledger.counts(view.store.conn, view.scope)
        used = [p for p in (view.project, *(registry.project(view.store.conn, pid) for pid in view.referred)) if p]
        items = [_row(view, p, counts) for p in used]
        response = {"dmem": 1, "kind": "project-list", "items": items,
                    "referred_skipped": [{"name": r.name, "reason": r.reason} for r in view.skipped],
                    "note": BROWSER_HINT}
    _print(response, args.format, lambda i: f"{i['id']} {i['name']} (sharing {i['sharing']}) "
                                            f"{i['decisions']} decisions {i['current_path'] or ''}".rstrip())


def cmd_show(args: argparse.Namespace) -> None:
    """This project or a referred one, with every folder bound to it."""
    with queries.reading(shared.folder(args)) as view:
        project = queries.visible_project(view, args.project)
        item = _row(view, project, ledger.counts(view.store.conn, view.scope))
        item.update(first_seen=project["first_seen"],
                    folders=[{**f, "path": common.hide_home(f["path"])}
                             for f in registry.folders(view.store.conn, project["id"])])
    _print({"dmem": 1, "kind": "project-show", "items": [item]}, args.format,
           lambda i: "\n".join([f"{i['id']} {i['name']} (sharing {i['sharing']})"] +
                               [f"  {f['path']}  bound {f['bound_at'][:10]}" + ("  (current)" if f["current"] else "")
                                for f in i["folders"]]))


def cmd_set(args: argparse.Namespace) -> None:
    """Change this project's (or a referred project's) sharing: tech or none."""
    from dmem import operations  # pylint: disable=import-outside-toplevel
    if args.field != "sharing":
        raise common.UsageError("only `sharing` can be set (tech or none)")
    with queries.reading(shared.folder(args)) as view:
        project = queries.visible_project(view, args.project)
        project = operations.set_sharing(view.store, project, args.value)
    print(f"{project['name']}: sharing is now {project['sharing']}.")


def cmd_link(args: argparse.Namespace) -> None:
    """Make this workspace use the project bound to another folder (a moved or recloned folder)."""
    done = binding.link(shared.folder(args), common.user_path(args.folder))
    _print({"dmem": 1, "kind": "project-link", "items": [done]}, args.format,
           lambda i: f"{i['path']} now uses project {i['project']}.")


def _print(response: dict[str, Any], fmt: str, line: Any) -> None:
    if fmt == "json":
        common.emit(common.dump_json(response))
        return
    lines = [line(i) for i in response["items"]] or ["No project here (run `dmem init`)."]
    lines += [f"{r['name']}: left out ({r['reason']})" for r in response.get("referred_skipped", [])]
    lines += [response["note"]] if response.get("note") else []
    common.emit("\n".join(lines))


def register(sub: Any) -> None:
    """Add `project list|show|set|link`."""
    project = sub.add_parser("project", help="this project and the referred ones: list, show, set sharing, link a "
                                             "moved folder")
    verbs = project.add_subparsers(dest="verb", required=True, metavar="VERB")
    p = verbs.add_parser("list", help="this project and the projects this workspace refers to")
    p.set_defaults(fn=cmd_list)
    p = verbs.add_parser("show", help="one project (this or a referred one) and its folders")
    p.add_argument("project", metavar="P", help="a project name or id")
    p.set_defaults(fn=cmd_show)
    p = verbs.add_parser("link", help="use the project of another folder here (a moved or recloned folder)")
    p.add_argument("folder", metavar="FOLDER", help="the folder whose project this workspace should use")
    p.set_defaults(fn=cmd_link)
    p = verbs.add_parser("set", help=f"change a setting: sharing tech|none (this or a referred project; see "
                                     f"{workspace.FOLDER}/{workspace.FILE})")
    p.add_argument("project", metavar="P")
    p.add_argument("field", metavar="FIELD", choices=("sharing",))
    p.add_argument("value", metavar="VALUE")
    p.set_defaults(fn=cmd_set)
    for name in ("list", "show", "link", "set"):
        shared.add_cwd(verbs.choices[name])
    for name in ("list", "show", "link"):
        shared.add_format(verbs.choices[name])
