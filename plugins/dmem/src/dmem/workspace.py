"""A workspace's own settings: `.dmem/config.toml` in the project's folder (project-isolation spec).

Its `[referred-projects]` table names the other projects whose shared tech decisions a command in this workspace
may show, as `name = "folder"`. A referred project is used on a run only when its folder is still that project's
(as last seen by dmem), the project still shares, and the folder can be opened from the running process: `dmem`
runs inside the agent's sandbox, so a folder the agent may not read is left out. The `.dmem` folder carries a
`.gitignore` that ignores everything in it, so these settings are never committed.
"""
from __future__ import annotations

import json
import os
import sqlite3
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from dmem import base, projects, registry
from dmem.base import ToolError

FOLDER: Final[str] = ".dmem"
FILE: Final[str] = "config.toml"
SECTION: Final[str] = "referred-projects"
NOT_ACCESSIBLE: Final[str] = "folder not accessible from this session"
HEADER: Final[str] = """\
# dmem settings for this workspace. This folder is never committed (see .gitignore).
# [referred-projects]: other projects whose shared tech decisions dmem may show here, as name = "folder".
# A referred project is used only while its folder can be opened from the session and it shares its tech decisions.
"""


@dataclass
class Referred:
    """One entry of `[referred-projects]` as checked on this run."""

    name: str
    project_id: str | None
    reason: str | None = None          # why it is left out on this run; None when it is used


def settings_path(folder: str | Path) -> Path:
    """The settings file of the workspace at `folder`."""
    return Path(folder) / FOLDER / FILE


def entries(folder: str | Path) -> dict[str, str]:
    """{name: folder as written} from `[referred-projects]`; empty when there is no settings file.

    Raises:
        ToolError: the file exists but is not valid TOML, or the table is not names to folder strings.
    """
    path = settings_path(folder)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ToolError(f"{base.hide_home(str(path))} cannot be read ({exc}); fix or delete it.") from exc
    table = data.get(SECTION, {})
    if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
        raise ToolError(f"[{SECTION}] in {base.hide_home(str(path))} must map names to folders "
                        '(name = "folder"); fix it.')
    return {str(k): str(v) for k, v in table.items()}


def real_folder(written: str, workspace: str | Path) -> str:
    """A folder as written in the settings (`~` and relative to the workspace allowed), as a real path."""
    return os.path.realpath(Path(workspace) / base.user_path(written))


def folder_accessible(folder: str) -> bool:
    """True when this process can open the folder (a sandbox or privacy denial shows only on a real open, not in
    `os.access` or `stat`)."""
    try:
        os.close(os.open(folder, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)))
    except OSError:
        return False
    return True


def checked(conn: sqlite3.Connection, workspace: str | Path, own_id: str | None) -> list[Referred]:
    """Every referred project with the reason it is left out on this run, if any."""
    out = []
    for name, written in entries(workspace).items():
        folder = real_folder(written, workspace)
        project_id = registry.by_path(conn, folder)
        project = registry.project(conn, project_id) if project_id else None
        reason = ("not a folder dmem knows as a project" if project is None
                  else "this project itself" if project_id == own_id
                  else "it does not share its decisions" if project["sharing"] != "tech"
                  else NOT_ACCESSIBLE if not folder_accessible(folder) else None)
        out.append(Referred(name, project_id, reason))
    return out


def visible(found: list[Referred], names: list[str] | None) -> frozenset[str]:
    """The ids of the referred projects to use: every usable one, or only those `names` (none for `[]`).

    Raises:
        ToolError: a name is not referred in the settings, or it is referred but cannot be used on this run.
    """
    if names is None:
        return frozenset(r.project_id for r in found if r.reason is None and r.project_id)
    by_name = {r.name: r for r in found}
    problems = [f"{n} is not in [{SECTION}] of this workspace's {FOLDER}/{FILE}" if n not in by_name
                else f"{n} cannot be referred now: {by_name[n].reason}" for n in names
                if n not in by_name or by_name[n].reason is not None]
    if problems:
        raise ToolError("\n".join(problems))
    return frozenset(pid for n in names if (pid := by_name[n].project_id))


# ---------------------------------------------------------------- first settings

def proposed(conn: sqlite3.Connection, own_id: str | None) -> dict[str, str]:
    """{name: folder} of every other sharing project with a folder this process can open that is still its own
    under the identity rule (a fork or another checkout at that path does not count)."""
    known = registry.projects(conn)
    out: dict[str, str] = {}
    for project in known:
        if project["id"] == own_id or project["sharing"] != "tech":
            continue
        folder = next((p["path"] for p in registry.paths(conn, project["id"])
                       if folder_accessible(p["path"]) and _still_its(p["path"], project["id"], known, conn)), None)
        if folder is not None:
            name = project["name"] if project["name"] not in out else f"{project['name']}-{project['id'][-4:]}"
            out[name] = base.hide_home(folder)
    return out


def _still_its(folder: str, project_id: str, known: list[dict[str, Any]], conn: sqlite3.Connection) -> bool:
    """True when the identity rule gives `folder` to `project_id` today."""
    try:
        found = projects.resolve(Path(folder))
        return projects.match(found, known, registry.by_path(conn, found.folder)) == project_id
    except ToolError:
        return False


def write_first(workspace: str | Path, referred: dict[str, str]) -> Path | None:
    """Write the workspace's settings with `referred`, and a `.gitignore` that ignores the folder; None (nothing
    written) when the settings exist already or the folder would be the data home itself."""
    folder = Path(workspace) / FOLDER
    if settings_path(workspace).exists() or os.path.realpath(folder) == os.path.realpath(base.home()):
        return None
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    lines = [f"{json.dumps(name)} = {json.dumps(path)}" for name, path in sorted(referred.items())]
    text = HEADER + f"\n[{SECTION}]\n" + "".join(line + "\n" for line in lines)
    temporary = folder / f".{FILE}.{os.getpid()}.tmp"
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, settings_path(workspace))
    return settings_path(workspace)
