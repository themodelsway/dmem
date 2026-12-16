"""A workspace's own settings: `.dmem/config.toml` in the project's folder (project-isolation spec).

Its `[referred-projects]` table names the other projects whose shared tech decisions a command in this workspace
may show, as `name = "folder"`; the command line never sees any other project. A referred project is used on a run
only when its folder is bound to a project in the database, the project still shares, and the folder can be opened
from the running process: `dmem` runs inside the agent's sandbox, so a folder the agent may not read is left out.
The file holds no database key: which project a folder is, is kept in the database, keyed by the folder's path.
The `.dmem` folder carries a `.gitignore` that ignores everything in it, so these settings are never committed.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dmem import base, identity, projects, registry
from dmem.base import ToolError

FOLDER: Final[str] = identity.FOLDER
FILE: Final[str] = identity.FILE
SECTION: Final[str] = "referred-projects"
NOT_ACCESSIBLE: Final[str] = "folder not accessible from this session"
HEADER: Final[str] = """\
# dmem settings for this workspace. This folder is never committed (see .gitignore).
# [referred-projects]: other projects whose shared tech decisions dmem may show here, as name = "folder".
# A referred project is used only while its folder can be opened from the session and it shares its tech decisions.
# The command line sees only this project and the ones referred here; to see every project, run `dmem ui`.
# [harvest]: background = true lets the agent offer, every `frequency` days, to look through this project's recent
# conversations and notes for decisions it did not record; false turns the offer off.
"""


@dataclass
class Referred:
    """One entry of `[referred-projects]` as checked on this run."""

    name: str
    project_id: str | None
    reason: str | None = None          # why it is left out on this run; None when it is used
    folder: str = ""                   # the referred folder, as a real path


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


def _reason(conn: sqlite3.Connection, folder: str, own_id: str | None) -> tuple[str | None, str | None]:
    """(the referred folder's project id, why it is left out on this run or None), by the commands' own rule: the
    folder's settings must be readable from this session and it must be a workspace bound to a project."""
    state = identity.settings_state(folder)
    if state == identity.DENIED:
        return None, NOT_ACCESSIBLE
    project_id = projects.project_of(conn, projects.locate(Path(folder))) if state == identity.READABLE else None
    project = registry.project(conn, project_id) if project_id else None
    if project is None:
        return None, "not a dmem workspace bound to a project (run `dmem init` there)"
    return project_id, ("this project itself" if project_id == own_id
                        else "it does not share its decisions" if project["sharing"] != "tech" else None)


def checked(conn: sqlite3.Connection, workspace: str | Path, own_id: str | None,
            names: list[str] | None = None) -> list[Referred]:
    """The referred projects (all, or only `names`) with the reason each is left out on this run, if any."""
    out = []
    for name, written in entries(workspace).items():
        if names is not None and name not in names:
            continue
        folder = real_folder(written, workspace)
        project_id, reason = _reason(conn, folder, own_id)
        out.append(Referred(name, project_id, reason, folder))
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

def write_first(workspace: str | Path, referred: dict[str, str]) -> Path | None:
    """Write the workspace's settings with `referred` (as written in another workspace's settings, or none), and a
    `.gitignore` that ignores the folder; None (nothing written) when the settings exist already or the folder
    would be the data home itself. The `.gitignore` is written whenever it is missing, so settings copied or
    written by hand are never committed."""
    folder = Path(workspace) / FOLDER
    if os.path.realpath(folder) == os.path.realpath(base.home()):
        return None
    folder.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    if settings_path(workspace).exists():
        return None
    lines = [f"{json.dumps(name)} = {json.dumps(path)}" for name, path in sorted(referred.items())]
    text = (HEADER + f"\n[{SECTION}]\n" + "".join(line + "\n" for line in lines)
            + f'\n[{HARVEST}]\nbackground = true\nfrequency = "{DEFAULT_DAYS}d"\n')
    temporary = folder / f".{FILE}.{os.getpid()}.tmp"
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, settings_path(workspace))
    return settings_path(workspace)


# ---------------------------------------------------------------- harvest schedule

HARVEST: Final[str] = "harvest"
DEFAULT_DAYS: Final[int] = 7
PERIOD: Final[re.Pattern[str]] = re.compile(r"^([1-9][0-9]{0,2})d$")


@dataclass
class Schedule:
    """A workspace's `[harvest]` table: whether a harvest is offered on schedule, and every how many days."""

    background: bool = True
    days: int = DEFAULT_DAYS


def schedule(folder: str | Path) -> Schedule:
    """The `[harvest]` schedule of the settings at `folder` (the defaults when the table or the file is missing).

    Raises:
        ToolError: the file is not valid TOML, or a key has a bad value (named in the message).
    """
    path = settings_path(folder)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Schedule()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ToolError(f"{base.hide_home(str(path))} cannot be read ({exc}); fix or delete it.") from exc
    table = data.get(HARVEST, {})
    background, frequency = table.get("background", True), table.get("frequency", f"{DEFAULT_DAYS}d")
    if not isinstance(table, dict) or not isinstance(background, bool):
        raise ToolError(f"[{HARVEST}] background in {base.hide_home(str(path))} must be true or false; fix it.")
    found = PERIOD.match(frequency) if isinstance(frequency, str) else None
    if found is None:
        raise ToolError(f'[{HARVEST}] frequency in {base.hide_home(str(path))} must be a number of days such as '
                        '"7d"; fix it.')
    return Schedule(background, int(found.group(1)))


def write_schedule(folder: str | Path, wanted: Schedule) -> None:
    """Replace the `[harvest]` table of the settings at `folder` with `wanted`, keeping the rest of the file.

    Raises:
        ToolError: the workspace has no settings file.
    """
    path = settings_path(folder)
    if not path.exists():
        raise ToolError("This folder is not set up; run `dmem init` first.")
    kept, skipping = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        header = line.strip()
        if header.startswith("["):
            skipping = header == f"[{HARVEST}]"
        if not skipping:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    table = [f"[{HARVEST}]", f"background = {'true' if wanted.background else 'false'}",
             f'frequency = "{wanted.days}d"']
    temporary = path.parent / f".{FILE}.{os.getpid()}.tmp"
    temporary.write_text("\n".join([*kept, "", *table]) + "\n", encoding="utf-8")
    os.replace(temporary, path)
