"""Binding a workspace folder to a project: `dmem init` and `dmem project link` (project-identity spec).

`init` first works out the situation, then binds:

  1. already set up (settings found and the folder bound): nothing changes
  2. the kind: a git checkout, a worktree, a worktree of a bare repository, or a folder without git
  3. a worktree joins its main checkout's project (made and bound first when needed) and starts with the main
     checkout's referred projects; anything else gets the project already bound at this exact folder, else a new
     project named after the folder
  4. the settings (`.dmem/config.toml`, with a `.gitignore`) are written when missing

The binding is kept in the database, keyed by the folder's real path; the settings file never holds a database key.
A moved or recloned folder is a new path, so it is a new project unless `dmem project link` attaches it; linking a
moved folder releases its old path when that folder is gone, so a checkout made there later is a new project.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dmem import base, caches, events, ledger, projects, registry, stores, workspace
from dmem.base import ToolError, hide_home
from dmem.ledger import Scope
from dmem.projects import Place

NEXT_STEPS = ("Next: decisions are recorded as you work (the capture-decision skill), or pulled from this project's "
              "history with the harvest-decisions skill. To see them, run `dmem ui`.")


def _create(conn: Any, name: str, folder: str) -> str:
    """Make a project named `name` and bind `folder` to it (inside the caller's transaction); its id."""
    from dmem import ids  # pylint: disable=import-outside-toplevel
    project_id = ids.new_id("P")
    events.append(conn, "project.created", project_id, None, {"name": name or folder}, stores.apply)
    bind(conn, project_id, folder)
    return project_id


def bind(conn: Any, project_id: str, folder: str) -> None:
    """Bind a folder to a project (inside the caller's transaction)."""
    events.append(conn, "folder.bound", project_id, None, {"path": folder}, stores.apply)


def _name(conn: Any, project_id: str) -> str:
    project = registry.project(conn, project_id)
    return str(project["name"]) if project else project_id


def _bind_place(conn: Any, place: Place, lines: list[str]) -> tuple[str, bool]:
    """Bind the workspace folder per the rules above; (its project id, whether a project was made)."""
    own = registry.by_path(conn, place.root)
    if place.kind == "worktree" and place.main:
        main = registry.by_path(conn, place.main)
        made = main is None
        main = main or _create(conn, Path(place.main).name, place.main)
        if own != main:
            bind(conn, main, place.root)
        lines.append(f"This is a worktree of {hide_home(place.main)}: it uses that checkout's project "
                     f"{_name(conn, main)}.")
        return main, made
    if place.kind == "bare-worktree":
        lines.append("This is a worktree of a bare repository, so dmem cannot tell its main checkout: it gets its own "
                     "project. To share another folder's project, run `dmem project link FOLDER` here.")
    if own is not None:
        lines.append(f"This folder is project {_name(conn, own)} (its settings were missing).")
        return own, False
    made = _create(conn, Path(place.root).name, place.root)
    lines.append(f"Created project {_name(conn, made)} for {hide_home(place.root)}.")
    return made, True


def init(cwd: Path) -> list[str]:
    """Set up the workspace of `cwd`: bind it to its project and write its settings; the lines to print."""
    place = projects.locate(cwd)
    lines: list[str] = []
    with stores.opened() as store:
        bound = projects.project_of(store.conn, place)
        if place.set_up and bound is not None:
            workspace.write_first(place.root, {})        # only puts back a missing .gitignore
            return [f"Already set up: this workspace is project {_name(store.conn, bound)} (nothing changed)."]
        if place.set_up:
            lines.append("This folder has dmem settings but is not bound to a project (a copied or moved folder?); "
                         "setting it up now.")
        with store.transaction(write=True) as conn:
            project_id, made = _bind_place(conn, place, lines)
        caches.refresh(store.conn, registry.project(store.conn, project_id))
    lines.append(_settings(place))
    if made:
        lines.append(NEXT_STEPS)
    return lines


def _settings(place: Place) -> str:
    """Write the workspace's settings when missing (a worktree starts with its main checkout's referred projects)."""
    referred: dict[str, str] = {}
    if place.kind == "worktree" and place.main:
        referred = {name: hide_home(workspace.real_folder(written, place.main))
                    for name, written in workspace.entries(place.main).items()}
    existed = workspace.settings_path(place.root).exists()
    written = workspace.write_first(place.root, referred)
    if existed:
        return f"Its settings are in {workspace.FOLDER}/{workspace.FILE} (nothing changed there)."
    if written is None:
        return "This folder holds the data home, so no workspace settings were written."
    return (f"Wrote {workspace.FOLDER}/{workspace.FILE} (referring {len(referred)} other project(s)). Add other "
            f"projects under [{workspace.SECTION}] to see their shared tech decisions here.")


def link(cwd: Path, folder: Path) -> dict[str, Any]:
    """Make the workspace of `cwd` use the project bound to `folder` (a moved or recloned folder); when `folder` no
    longer exists, its binding is released.

    Raises:
        ToolError: `folder` is not bound to a project, or this workspace is already another project that holds
            decisions (nothing is changed then).
    """
    place = projects.locate(cwd)
    target = os.path.realpath(folder)
    with stores.opened() as store:
        with store.transaction(write=True) as conn:
            project_id = projects.project_of(conn, projects.locate(Path(target))) or registry.by_path(conn, target)
            if project_id is None:
                raise ToolError(f"{hide_home(target)} is not bound to a project; nothing was changed.")
            own = registry.by_path(conn, place.root)
            held = ledger.counts(conn, Scope(own=(own,))).get(own, 0) if own and own != project_id else 0
            if held:
                raise ToolError(f"This folder is project {_name(conn, own or "")} with {held} decision(s); nothing was "
                                "changed. To move or merge projects, open the browser: dmem ui.")
            if own != project_id:
                bind(conn, project_id, place.root)
            if not os.path.exists(target) and registry.by_path(conn, target) == project_id:
                events.append(conn, "folder.unbound", project_id, None, {"path": target}, stores.apply)
        project = registry.project(store.conn, project_id) or {"id": project_id, "name": project_id}
        caches.refresh(store.conn, project)
    workspace.write_first(place.root, {})
    return {"project": project["name"], "path": base.hide_home(place.root)}
