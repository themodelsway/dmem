"""Helpers shared by every command: errors and exit statuses, input and output, argument types.

Standard library only. Import it as `from dmem import common`.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from collections.abc import Callable
from typing import Any

from dmem.base import TROUBLESHOOT_HINT, ToolError, UsageError, hide_home, user_path

__all__ = ["TROUBLESHOOT_HINT", "ToolError", "UsageError", "dump_json", "emit", "hide_home", "make_parser",
           "positive_int", "read_json_arg", "read_text_arg", "report_failure", "run", "use_utf8_output", "user_path"]


def emit(text: str, output: str | None = None) -> None:
    """Print the text (home folder hidden), or write it to the `-o/--output` file and say so."""
    if output:
        user_path(output).write_text(text, encoding="utf-8")
        print(f"Wrote {hide_home(output)}")
    else:
        print(hide_home(text), end="" if text.endswith("\n") else "\n")


def dump_json(value: Any) -> str:
    """Stable, readable JSON for output (keys in insertion order, UTF-8 kept, two-space indent)."""
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def read_text_arg(arg: str) -> str:
    """Contents of the file named by `arg`, or standard input when `arg` is "-".

    Raises:
        ToolError: the file is missing, unreadable, a folder, or not UTF-8 text.
    """
    if arg == "-":
        return sys.stdin.read()
    try:
        return user_path(arg).read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ToolError(f"{arg} is not a UTF-8 text file.") from exc
    except OSError as exc:
        raise ToolError(f"cannot read {arg}: {exc.strerror or exc}") from exc


def read_json_arg(arg: str) -> Any:
    """The JSON value in the file named by `arg` (or standard input for "-").

    Raises:
        ToolError: the input cannot be read or is not valid JSON.
    """
    text = read_text_arg(arg)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        where = "standard input" if arg == "-" else arg
        raise ToolError(f"{where} is not valid JSON (line {exc.lineno}, column {exc.colno}).") from exc


def positive_int(text: str) -> int:
    """An argparse type: a whole number of 1 or more."""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"expected a whole number of 1 or more, got {text!r}")
    return value


def make_parser(doc: str | None, prog: str | None = None) -> argparse.ArgumentParser:
    """Argument parser whose help shows the docstring (usage examples) as written."""
    return argparse.ArgumentParser(prog=prog, description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)


def use_utf8_output() -> None:
    """Make standard output and error UTF-8, so a console with another code page cannot fail on a long dash."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "utf-8").lower().replace("-", "")
        if encoding != "utf8" and isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")


def run(handler: Callable[[argparse.Namespace], int | None], args: argparse.Namespace) -> int:
    """Call a subcommand handler and return its exit status; every failure becomes one line on standard error."""
    use_utf8_output()
    try:
        status = handler(args)
    except Exception as exc:  # pylint: disable=broad-exception-caught  # every failure ends in a status
        return report_failure(exc)
    return status or 0


def report_failure(exc: Exception) -> int:
    """Print a failed command's error to standard error; return 2 for a usage error, else 1.

    A ToolError prints its message; an unexpected error prints its type and message, never a stack trace. The
    home folder is always shown as `~`.
    """
    if isinstance(exc, ToolError):
        print(hide_home(str(exc)), file=sys.stderr)
        if exc.troubleshoot:
            print(TROUBLESHOOT_HINT, file=sys.stderr)
        return 2 if isinstance(exc, UsageError) else 1
    print(f"error: {type(exc).__name__}: {hide_home(str(exc))}", file=sys.stderr)
    print(TROUBLESHOOT_HINT, file=sys.stderr)
    return 1
