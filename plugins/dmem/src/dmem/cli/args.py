"""Options and output shared by the subcommands: `--cwd`, `--format`, and printing a response."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from dmem import common, render


def add_cwd(parser: argparse.ArgumentParser) -> None:
    """`--cwd DIR`: answer for the project of that folder instead of the current one."""
    parser.add_argument("--cwd", default=".", metavar="DIR", help="the project folder (default: the current folder)")


def add_format(parser: argparse.ArgumentParser) -> None:
    """`--format json|text` (JSON is the default; text is for people)."""
    parser.add_argument("--format", choices=("json", "text"), default="json",
                        help="json (default, for agents) or text (for people)")


def add_refer(parser: argparse.ArgumentParser) -> None:
    """`--refer-other-projects NAMES`: only these referred projects (comma-separated; `none` for none)."""
    parser.add_argument("--refer-other-projects", dest="refer", metavar="NAMES",
                        help="only these of the workspace's referred projects, comma-separated (none: this project "
                             "only); default: every referred project that passes the checks on this run (its "
                             "folder's settings can be opened, the folder is bound to a project, and that project "
                             "shares tech); one left out is named under referred_skipped")


def refer(args: argparse.Namespace) -> list[str] | None:
    """The names given with `--refer-other-projects` ([] for `none`), or None when not given."""
    if args.refer is None:
        return None
    names = [n.strip() for n in args.refer.split(",") if n.strip()]
    return [] if names == ["none"] else names


def folder(args: argparse.Namespace) -> Path:
    """The `--cwd` folder as a path."""
    return common.user_path(args.cwd)


def show(response: dict[str, Any], fmt: str, output: str | None = None) -> None:
    """Print a response envelope as JSON or text (or write it to `-o`)."""
    printable = {k: v for k, v in response.items() if k != "remaining"}
    common.emit(common.dump_json(printable) if fmt == "json" else render.text(response), output)
