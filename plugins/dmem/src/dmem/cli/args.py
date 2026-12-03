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


def folder(args: argparse.Namespace) -> Path:
    """The `--cwd` folder as a path."""
    return common.user_path(args.cwd)


def show(response: dict[str, Any], fmt: str, output: str | None = None) -> None:
    """Print a response envelope as JSON or text (or write it to `-o`)."""
    printable = {k: v for k, v in response.items() if k != "remaining"}
    common.emit(common.dump_json(printable) if fmt == "json" else render.text(response), output)
