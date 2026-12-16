"""Whether an agent's sandbox lets dmem write the two folders a command uses outside a project (the data home and
uv's cache), and the settings to add when it does not. dmem reads the agents' settings files and never writes them:
the user adds what this prints.

- Codex (`CODEX_HOME`, else `~/.codex`, `config.toml`): checked when Codex is installed and the command does not run
  inside Claude Code.
- Claude Code (`CLAUDE_CONFIG_DIR`, else `~/.claude`, `settings.json`, then the project's `.claude/settings.json` and
  `.claude/settings.local.json`): checked only when one of them turns its sandbox on (`sandbox.enabled`)."""
from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from dmem import base

TABLE: Final[str] = "sandbox_workspace_write"
ADVICE: Final[str] = ("Codex lets commands write only inside the project. For dmem to keep decisions there, add "
                      "this to {config}:")
ADVICE_LIST: Final[str] = ("Codex lets commands write only inside the project. For dmem to keep decisions there, add "
                           "{paths} to writable_roots under [sandbox_workspace_write] in {config}.")
ADVICE_PROFILES: Final[str] = ("Codex uses permission profiles in {config}: give the profile you use write access "
                               "to {paths}, so dmem can keep decisions there.")
ADVICE_UNREADABLE: Final[str] = ("dmem could not read {config}. Codex lets commands write only inside the project: "
                                 "allow it to write to {paths} as well.")
ADVICE_CLAUDE: Final[str] = ("Claude Code's sandbox is on, and it lets commands write only inside the project. For "
                             "dmem to keep decisions there, add {paths} to sandbox.filesystem.allowWrite in {config}, "
                             "for example:")


@dataclass(frozen=True)
class Access:
    """What an agent's sandbox allows: `state` is absent (not installed, sandbox off, or not checked here), ok,
    missing, profiles or unreadable; `missing` the folders not yet writable; `table` whether Codex's config already
    has `[sandbox_workspace_write]`; `agent` codex or claude."""
    state: str
    config: Path
    missing: list[str] = field(default_factory=list)
    table: bool = False
    agent: str = "codex"


def codex_home() -> Path:
    """Codex's settings folder: `CODEX_HOME`, else `~/.codex`."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def claude_home() -> Path:
    """Claude Code's settings folder: `CLAUDE_CONFIG_DIR`, else `~/.claude`."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def uv_cache() -> Path:
    """uv's cache folder by uv's own rule on macOS and Linux: `UV_CACHE_DIR`, else `$XDG_CACHE_HOME/uv`, else
    `~/.cache/uv`."""
    if os.environ.get("UV_CACHE_DIR"):
        return Path(os.environ["UV_CACHE_DIR"])
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "uv"


def needed() -> list[Path]:
    """The two folders a dmem command writes outside the project."""
    return [base.home(), uv_cache()]


def _covered(folder: Path, roots: list[Path]) -> bool:
    """Whether a root is the folder or one above it."""
    real = Path(os.path.realpath(folder))
    return any(real == r or r in real.parents for r in (Path(os.path.realpath(x)) for x in roots))


def _missing(roots: list[Path]) -> list[str]:
    """The needed folders no root covers."""
    return [str(f) for f in needed() if not _covered(f, roots)]


def codex() -> Access:
    """Read Codex's settings and tell which of dmem's two folders its sandbox may not write yet."""
    config = codex_home() / "config.toml"
    if os.environ.get("CLAUDECODE") or not codex_home().is_dir():
        return Access("absent", config)
    try:
        data = tomllib.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return Access("unreadable", config, [str(f) for f in needed()])
    if data.get("sandbox_mode") == "danger-full-access":
        return Access("ok", config)
    table = data.get(TABLE)
    listed = table.get("writable_roots", []) if isinstance(table, dict) else []
    roots = [Path(os.path.expanduser(r)) for r in listed if isinstance(r, str) and r.strip()] \
        if isinstance(listed, list) else []
    missing = _missing(roots)                    # Codex expands a leading `~` in writable roots
    if "default_permissions" in data or "permissions" in data:
        return Access("profiles" if missing else "ok", config, missing)
    return Access("missing" if missing else "ok", config, missing, isinstance(table, dict))


def _claude_files(folder: Path) -> list[tuple[Path, Path]]:
    """Claude Code's settings files, lowest precedence first, each with the folder its relative paths start from."""
    project = folder / ".claude"
    return [(claude_home() / "settings.json", claude_home()), (project / "settings.json", folder),
            (project / "settings.local.json", folder)]


def _claude_root(entry: str, start: Path) -> Path | None:
    """A sandbox write path as Claude Code reads it (`~/` home, `/` or `//` absolute, else relative to `start`),
    without a trailing `/**` or `*`; None for anything else."""
    text = entry.strip().removesuffix("/**").removesuffix("/*").removesuffix("*")
    if not text:
        return None
    if text.startswith("~"):
        return Path(os.path.expanduser(text))
    return Path("/" + text.lstrip("/")) if text.startswith("/") else start / text.removeprefix("./")


def claude(folder: Path) -> Access:
    """Read Claude Code's settings for this folder and, when its sandbox is on, tell which of dmem's two folders it
    may not write yet (added write paths and added working directories both count)."""
    config = claude_home() / "settings.json"
    enabled, roots = False, []
    for path, start in _claude_files(folder):
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        sandbox = data.get("sandbox") if isinstance(data, dict) else None
        sandbox = sandbox if isinstance(sandbox, dict) else {}
        enabled = sandbox.get("enabled", enabled) is True
        perms = data.get("permissions") if isinstance(data, dict) else None
        listed = [*((sandbox.get("filesystem") or {}).get("allowWrite") or []),
                  *((perms or {}).get("additionalDirectories") or [] if isinstance(perms, dict) else [])]
        roots += [r for r in (_claude_root(e, start) for e in listed if isinstance(e, str)) if r is not None]
    if not enabled:
        return Access("absent", config, agent="claude")
    missing = _missing(roots)
    return Access("missing" if missing else "ok", config, missing, agent="claude")


def check(folder: Path) -> list[Access]:
    """Both agents' sandboxes for a command run in `folder`."""
    return [codex(), claude(folder)]


def advice(access: Access) -> list[str]:
    """The lines to show the user (no line when nothing is to be done), with the home folder written as `~`."""
    if access.state in ("absent", "ok"):
        return []
    shown = [base.hide_home(p) for p in access.missing]
    config, quoted = base.hide_home(str(access.config)), ", ".join(f'"{p}"' for p in shown)
    if access.agent == "claude":
        return [ADVICE_CLAUDE.format(paths=quoted, config=config), "",
                json.dumps({"sandbox": {"filesystem": {"allowWrite": shown}}})]
    if access.state == "profiles":
        return [ADVICE_PROFILES.format(config=config, paths=", ".join(shown))]
    if access.state == "unreadable":
        return [ADVICE_UNREADABLE.format(config=config, paths=", ".join(shown))]
    if access.table:
        return [ADVICE_LIST.format(config=config, paths=quoted)]
    return [ADVICE.format(config=config), "", f"[{TABLE}]", f"writable_roots = [{quoted}]"]


def all_advice(folder: Path) -> list[str]:
    """Every agent's advice for a command run in `folder`, a blank line between agents."""
    blocks = [lines for lines in (advice(a) for a in check(folder)) if lines]
    return [line for i, lines in enumerate(blocks) for line in ([""] if i else []) + lines]
