"""The `project` subcommand: list, show, set (sharing), link and refresh (moved folders)."""
from __future__ import annotations

import argparse
from typing import Any

from dmem import common, operations, project_store, queries, registry, stores
from dmem.cli import args as shared


def _counts(view: queries.View, every: bool) -> dict[str, int]:
    """{project id: decision count}: own store for this project, commons entries for others, stores with --all."""
    counts = {r[0]: r[1] for r in view.stores.commons.conn.execute(
        "SELECT project_id, count(*) FROM entries GROUP BY project_id") if r[0] not in view.hidden}
    if view.stores.own is not None and view.project_id:
        counts[view.project_id] = len(project_store.decision_ids(view.stores.own.conn))
    if every:
        stores.open_all_projects(lambda pid, store: counts.__setitem__(pid, len(project_store.decision_ids(store.conn))))
    return counts


def _row(view: queries.View, project: dict[str, Any], counts: dict[str, int]) -> dict[str, Any]:
    paths = registry.paths(view.stores.registry.conn, project["id"])
    return {"id": project["id"], "name": project["name"], "strength": project["strength"], "sharing": project["sharing"],
            "current_path": common.hide_home(paths[0]["path"]) if paths else None, "decisions": counts.get(project["id"], 0),
            "this_project": project["id"] == view.project_id}


def cmd_list(args: argparse.Namespace) -> None:
    """The current project and the referred projects visible here; with --all, every project."""
    with queries.reading(shared.folder(args)) as view:
        known = registry.projects(view.stores.registry.conn)
        visible = [p for p in known if args.all or p["id"] == view.project_id or p["id"] not in view.hidden]
        counts = _counts(view, args.all)
        items = [_row(view, p, counts) for p in visible]
        response = {"dmem": 1, "kind": "project-list", "items": items}
    _print(response, args.format, lambda i: f"{i['id']} {i['name']} ({i['strength']}, sharing {i['sharing']}) "
                                            f"{i['decisions']} decisions {i['current_path'] or ''}".rstrip())


def cmd_show(args: argparse.Namespace) -> None:
    """One project with every folder it was seen in."""
    with queries.reading(shared.folder(args)) as view:
        project = operations.project_by_ref(view.stores.registry, args.project)
        item = _row(view, project, _counts(view, False))
        item.update(remote=project["remote"], roots=project["roots"], first_seen=project["first_seen"],
                    paths=[{**p, "path": common.hide_home(p["path"])}
                           for p in registry.paths(view.stores.registry.conn, project["id"])])
    _print({"dmem": 1, "kind": "project-show", "items": [item]}, args.format,
           lambda i: "\n".join([f"{i['id']} {i['name']} ({i['strength']}, sharing {i['sharing']})"] +
                               [f"  {p['path']}  first {p['first_seen'][:10]}  last {p['last_seen'][:10]}"
                                + ("  (current)" if p["current"] else "") for p in i["paths"]]))


def cmd_set(args: argparse.Namespace) -> None:
    """Change a project setting (sharing tech or none)."""
    if args.field != "sharing":
        raise common.UsageError("only `sharing` can be set (tech or none)")
    project = operations.set_sharing(args.project, args.value)
    print(f"{project['name']}: sharing is now {project['sharing']}.")


def cmd_link(args: argparse.Namespace) -> None:
    """Add a folder to a project (a moved folder, or one that is not a git checkout)."""
    from dmem import curation  # pylint: disable=import-outside-toplevel
    done = curation.link_folder(common.user_path(args.path), args.to)
    _print({"dmem": 1, "kind": "project-link", "items": [done]}, args.format,
           lambda i: f"{i['path']} now belongs to {i['project']}.")


def cmd_refresh(args: argparse.Namespace) -> None:
    """Check every project's folder; link moved checkouts found under the roots; report missing ones."""
    from dmem import curation  # pylint: disable=import-outside-toplevel
    found = curation.refresh([common.user_path(r) for r in args.roots] if args.roots else None)
    _print({"dmem": 1, "kind": "project-refresh", "items": found}, args.format,
           lambda i: f"{i['project']}: {i['status']} {i['path']}".rstrip())


def _print(response: dict[str, Any], fmt: str, line: Any) -> None:
    if fmt == "json":
        common.emit(common.dump_json(response))
    else:
        common.emit("\n".join(line(i) for i in response["items"]) or "No projects.")


def register(sub: Any) -> None:
    """Add `project list|show|set`."""
    project = sub.add_parser("project", help="projects: list, show, set sharing, link and refresh moved folders")
    verbs = project.add_subparsers(dest="verb", required=True, metavar="VERB")
    p = verbs.add_parser("list", help="this project and the projects that share")
    p.add_argument("--all", action="store_true", help="every project, including private ones")
    p.set_defaults(fn=cmd_list)
    p = verbs.add_parser("show", help="one project and its folders")
    p.add_argument("project", metavar="P", help="a project name or id")
    p.set_defaults(fn=cmd_show)
    p = verbs.add_parser("link", help="add a folder to a project (a moved folder)")
    p.add_argument("path", metavar="PATH")
    p.add_argument("--to", required=True, metavar="P", help="a project name or id")
    p.set_defaults(fn=cmd_link)
    p = verbs.add_parser("refresh", help="check every project's folder and find moved checkouts")
    p.add_argument("--roots", nargs="+", metavar="DIR", help="where to look (default: around the known folders)")
    p.set_defaults(fn=cmd_refresh)
    for name in ("link", "refresh"):
        shared.add_format(verbs.choices[name])
    for name in ("list", "show"):
        shared.add_cwd(verbs.choices[name])
        shared.add_format(verbs.choices[name])
    p = verbs.add_parser("set", help="change a setting: sharing tech|none")
    p.add_argument("project", metavar="P")
    p.add_argument("field", metavar="FIELD", choices=("sharing",))
    p.add_argument("value", metavar="VALUE")
    p.set_defaults(fn=cmd_set)
