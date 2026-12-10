"""The pieces every module needs and that depend on nothing else: the error type, the data home, paths, the clock.

Import these through `common` in command code; storage modules import this module directly.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path, PurePath
from typing import Final

HOME_ENV: Final[str] = "DMEM_HOME"
TROUBLESHOOT_HINT: Final[str] = "For details, run `dmem status`."
WINDOWS_HOME: Final[str] = "%USERPROFILE%"


class ToolError(Exception):
    """A problem the user can fix (bad argument, missing data); `common.run` prints it and returns status 1.

    A subclass sets `troubleshoot` when its message alone does not say what to fix; the hint is then added.
    """

    troubleshoot: bool = False


class UsageError(ToolError):
    """A bad combination of arguments; `common.run` returns status 2 for it, like argparse does."""


# ---------------------------------------------------------------- home folder in output

def _home_forms(user_home: PurePath, windows: bool) -> list[str]:
    """Patterns for one home folder: either slash, and on Windows also the Git Bash form (`/c/...` for `C:\\...`)."""
    text = str(user_home)
    parts = [re.escape(p) for p in re.split(r"[\\/]+", text) if p]
    forms = [(r"[\\/]" if text[:1] in "\\/" else "") + r"[\\/]+".join(parts)]
    if windows and re.fullmatch(r"[A-Za-z]:", parts[0] if parts else ""):
        forms.append("/" + parts[0][0] + "/" + "/".join(parts[1:]))
    return forms


def _home_pattern(homes: Sequence[PurePath], windows: bool) -> re.Pattern[str]:
    """The user's home folders as they may appear in text; a match must start and end where a folder name does."""
    forms = sorted({f for h in homes for f in _home_forms(h, windows)}, key=len, reverse=True)
    return re.compile(r"(?<![\w.-])(?:" + "|".join(forms) + r")(?![\w.-])", re.IGNORECASE if windows else 0)


def _known_homes() -> list[PurePath]:
    """The home folder as Python reports it and, when it is reached through a link, where it really is."""
    home_dir = Path.home()
    try:
        real = home_dir.resolve()
    except OSError:
        real = home_dir
    return [home_dir] if real == home_dir else [home_dir, real]


def _is_windows(windows: bool | None) -> bool:
    """`windows` when given (tests), else whether this is Windows."""
    return os.name == "nt" if windows is None else windows


def hide_home(text: str, user_home: PurePath | None = None, windows: bool | None = None) -> str:
    """The text with the user's home folder written as `~` (on Windows `%USERPROFILE%`)."""
    homes = _known_homes() if user_home is None else [user_home]
    shown = WINDOWS_HOME if _is_windows(windows) else "~"
    return _home_pattern(homes, _is_windows(windows)).sub(lambda _: shown, text)


def user_path(text: str, user_home: Path | None = None, windows: bool | None = None) -> Path:
    """A path the user or the agent gave, where a leading `~` (and on Windows `%USERPROFILE%`) means the home folder."""
    if _is_windows(windows) and text[:len(WINDOWS_HOME)].upper() == WINDOWS_HOME:
        return (Path.home() if user_home is None else user_home) / text[len(WINDOWS_HOME):].lstrip("\\/")
    return Path(text).expanduser()


# ---------------------------------------------------------------- data home layout

PRIVATE_UMASK = 0o077


def private_files() -> None:
    """Make every file and folder this process creates readable by the user only (Unix; on Windows the user's
    profile folder's own permissions apply)."""
    if os.name == "posix":
        os.umask(PRIVATE_UMASK)


def secure_home() -> None:
    """Make the data home and the database files the user's only, repairing an earlier, wider setting (Unix)."""
    if os.name != "posix":
        return
    folder = home()
    for path in (folder, *(folder / f"dmem.sqlite{end}" for end in ("", "-wal", "-shm"))):
        if path.exists():
            path.chmod(0o700 if path.is_dir() else 0o600)

def home() -> Path:
    """The folder that holds all user data: `DMEM_HOME`, else `~/.dmem` (read at call time)."""
    return Path(os.environ.get(HOME_ENV) or Path.home() / ".dmem")


def db_path() -> Path:
    """The one database file: every project, its folders and its decisions."""
    return home() / "dmem.sqlite"


def legacy_registry_path() -> Path:
    """The registry of the earlier layout (one store per project); `dmem init` moves it into `db_path`."""
    return home() / "registry.sqlite"


def backups_dir() -> Path:
    """Where `dmem backup` writes its dated folders."""
    return home() / "backups"


def config_path() -> Path:
    """The user's settings file."""
    return home() / "config.json"


# ---------------------------------------------------------------- clock

class _Clock:
    """The process clock; tests replace `now` with a fixed clock."""

    def __init__(self) -> None:
        self.now: Callable[[], datetime] = lambda: datetime.now(UTC)


_CLOCK = _Clock()


def now() -> datetime:
    """The current time, timezone-aware, in UTC."""
    return _CLOCK.now().astimezone(UTC)


def now_text() -> str:
    """The current UTC time as ISO text to the second (the one timestamp format stored)."""
    return now().isoformat(timespec="seconds")


def set_clock(clock: Callable[[], datetime]) -> Callable[[], datetime]:
    """Replace the clock (tests); returns the previous one."""
    previous = _CLOCK.now
    _CLOCK.now = clock
    return previous
