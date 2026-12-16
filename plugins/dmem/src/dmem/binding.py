"""Binding a workspace folder to a project: `dmem init` and `dmem project link` (project-identity spec).

`init` first works out the situation, then binds:

  1. already set up (settings found and the folder bound): nothing changes
  2. the kind: a git checkout, a worktree, a worktree of a bare repository, or a folder without git
  3. a worktree joins its main checkout's project (made and bound first when needed, with the main checkout's
     settings written) and uses the main checkout's settings, writing none of its own; anything else gets the project
     already bound at this exact folder (named, with its decision count; `--new` starts a new project instead),
     else a new project named after the folder
  4. the settings (`.dmem/config.toml`, with a `.gitignore`) are written when missing

The binding is kept in the database, keyed by the folder's real path; the settings file never holds a database key,
and a binding counts only while its settings can be read (`dmem.identity`). A moved or recloned folder is a new
path, so it is a new project unless `dmem project link` attaches it: to another workspace the session can read, or,
confirmed by the user in a terminal, to a moved folder whose old path is gone (that path is then released, so a
checkout made there later is a new project).
"""
from __future__ import annotations

import os
from collections.abc import Callable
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


def _count(conn: Any, project_id: str) -> int:
    return ledger.counts(conn, Scope(own=(project_id,))).get(project_id, 0)


def _join_main(conn: Any, place: Place, main: str, own: str | None, lines: list[str]) -> tuple[str, bool]:
    """Bind a worktree to its main checkout's project (made and bound first when needed)."""
    main_id = registry.by_path(conn, main)
    made = main_id is None
    main_id = main_id or _create(conn, Path(main).name, main)
    if own != main_id:
        bind(conn, main_id, place.root)
    lines.append(f"This is a worktree of {hide_home(main)}: it uses that checkout's project {_name(conn, main_id)}.")
    return main_id, made


def _bind_place(conn: Any, place: Place, lines: list[str], new: bool) -> tuple[str, bool]:
    """Bind the workspace folder per the rules above; (its project id, whether a project was made)."""
    own = registry.by_path(conn, place.root)
    if place.kind == "worktree":
        main = projects.main_checkout(conn, place)
        if main is not None:
            return _join_main(conn, place, main, own, lines)
        lines.append("This is a worktree whose main checkout keeps its git folder elsewhere and is not set up, so dmem "
                     "cannot tell it: it gets its own project. To use the main checkout's project, run `dmem init` "
                     "there, then `dmem project link MAIN_FOLDER` here.")
    if place.kind == "bare-worktree":
        lines.append("This is a worktree of a bare repository, so dmem cannot tell its main checkout: it gets its own "
                     "project. To share another folder's project, run `dmem project link FOLDER` here.")
    if own is not None and not new:
        lines.append(f"This folder was already project {_name(conn, own)} ({_count(conn, own)} decisions) and its "
                     "settings were missing, so it uses that project again. If it holds a different project now, "
                     "run `dmem init --new` here to start a new one.")
        return own, False
    made = _create(conn, Path(place.root).name, place.root)
    lines.append(f"Created project {_name(conn, made)} for {hide_home(place.root)}.")
    if own is not None:
        lines.append(f"The earlier project {_name(conn, own)} keeps its {_count(conn, own)} decisions; open the "
                     "browser to see them: dmem ui.")
    return made, True


def init(cwd: Path, new: bool = False) -> list[str]:
    """Set up the workspace of `cwd`: bind it to its project (a new one with `new`) and write its settings; the lines
    to print.

    Raises:
        ToolError: `new` in a worktree (a worktree is never a separate project).
    """
    place = projects.locate(cwd)
    if place.root == os.path.realpath(Path.home()):
        raise ToolError("dmem is set up per project, not for the whole home folder: run `dmem init` in a project "
                        "folder. Nothing was changed.")
    if new and place.kind == "worktree":
        raise ToolError("A worktree always uses its main checkout's project, so --new does not apply; nothing was "
                        "changed.")
    lines: list[str] = []
    with stores.opened() as store:
        bound = projects.project_of(store.conn, place)
        uses = projects.settings_folder(store.conn, place)
        if not place.set_up and bound is not None and uses is not None and uses != place.root:
            return [f"This worktree uses the project and settings of {hide_home(uses)}: project "
                    f"{_name(store.conn, bound)} (nothing changed)."]
        if place.set_up and bound is not None and not new:
            workspace.write_first(place.root, {})        # only puts back a missing .gitignore
            return [f"Already set up: this workspace is project {_name(store.conn, bound)} (nothing changed)."]
        if place.set_up and bound is None:
            lines.append("This folder has dmem settings but is not bound to a project (a copied or moved folder?); "
                         "setting it up now.")
        with store.transaction(write=True) as conn:
            project_id, made = _bind_place(conn, place, lines, new)
        caches.refresh(store.conn, registry.project(store.conn, project_id))
        main = projects.main_checkout(store.conn, place)
    if main is not None:
        workspace.write_first(main, {})                  # the main checkout counts only with its own settings
    if main is not None and identity_readable(main):
        lines.append(f"It uses the settings in {hide_home(main)}/{workspace.FOLDER}/{workspace.FILE}.")
    else:
        lines.append(_settings(place, main))
    with stores.opened() as store:                       # the caches see the settings just written
        caches.refresh(store.conn, registry.project(store.conn, project_id))
    if made:
        lines.append(NEXT_STEPS)
    return lines


def identity_readable(folder: str) -> bool:
    """True when `folder`'s settings can be read by this process (so a worktree can use them)."""
    return projects.settings_state(folder) == projects.READABLE


def _settings(place: Place, main: str | None) -> str:
    """Write the workspace's settings when missing (a worktree starts with its main checkout's referred projects)."""
    referred: dict[str, str] = {}
    if main is not None:
        referred = {name: hide_home(workspace.real_folder(written, main))
                    for name, written in workspace.entries(main).items()}
    existed = workspace.settings_path(place.root).exists()
    written = workspace.write_first(place.root, referred)
    if existed:
        return f"Its settings are in {workspace.FOLDER}/{workspace.FILE} (nothing changed there)."
    if written is None:
        return "This folder holds the data home, so no workspace settings were written."
    return (f"Wrote {workspace.FOLDER}/{workspace.FILE} (referring {len(referred)} other project(s)). Add other "
            f"projects under [{workspace.SECTION}] to see their shared tech decisions here.")


GONE = ("{folder} no longer exists, so dmem cannot check that this folder is the same project. Run this command in "
        "your own terminal: it asks you to type the project's name. Nothing was changed.")


def _target(conn: Any, target: str, confirm: Callable[[str, int], bool]) -> str:
    """The project of the folder `target`: a workspace this session can read, or (a moved folder) the project still
    bound at a path that is gone, once `confirm(its name, its decision count)` says yes.

    Raises:
        ToolError: `target` is not such a workspace, is not bound, or the move was not confirmed.
    """
    if os.path.exists(target):
        found = projects.project_of(conn, projects.locate(Path(target)))
        if found is None:
            raise ToolError(f"{hide_home(target)} is not a dmem workspace this session can read (a readable "
                            f"{workspace.FOLDER}/{workspace.FILE}, bound to a project); nothing was changed.")
        return found
    found = registry.by_path(conn, target)
    if found is None:
        raise ToolError(f"{hide_home(target)} is not bound to a project; nothing was changed.")
    if not confirm(_name(conn, found), _count(conn, found)):
        raise ToolError(GONE.format(folder=hide_home(target)))
    return found


def link(cwd: Path, folder: Path, confirm: Callable[[str, int], bool]) -> dict[str, Any]:
    """Make the workspace of `cwd` use the project of `folder`: another workspace of the same project (a second
    clone), or a moved folder whose old path is gone (`confirm` must say yes; that old path is then released, so a
    checkout made there later is a new project).

    Raises:
        ToolError: `folder` is not usable (see `_target`), or this workspace is already another project that holds
            decisions (nothing is changed then).
    """
    place = projects.locate(cwd)
    target = os.path.realpath(folder)
    with stores.opened() as store:
        project_id = _target(store.conn, target, confirm)    # before the write: confirm may wait for the user
        with store.transaction(write=True) as conn:
            gone = not os.path.exists(target)
            if gone and registry.by_path(conn, target) != project_id:
                raise ToolError(f"{hide_home(target)} changed meanwhile; nothing was changed.")
            own = registry.by_path(conn, place.root)
            held = _count(conn, own) if own and own != project_id else 0
            if held:
                raise ToolError(f"This folder is project {_name(conn, own or '')} with {held} decision(s); nothing was "
                                "changed. To move or merge projects, open the browser: dmem ui.")
            if own != project_id:
                bind(conn, project_id, place.root)
            if gone:
                events.append(conn, "folder.unbound", project_id, None, {"path": target}, stores.apply)
        project = registry.project(store.conn, project_id) or {"id": project_id, "name": project_id}
        caches.refresh(store.conn, project)
    workspace.write_first(place.root, {})
    return {"project": project["name"], "path": base.hide_home(place.root)}
