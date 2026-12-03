"""dmem: record and recall the decisions made in your projects.

The subcommands (init, record, recall, show, trace, export, project) arrive with the command layer.
"""
from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence


def build_parser() -> argparse.ArgumentParser:
    """The `dmem` parser (help only, until the subcommands are added)."""
    return argparse.ArgumentParser(prog="dmem", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)


def main(argv: Sequence[str] | None = None) -> int:
    """Run `dmem` with the given arguments; return the exit status."""
    build_parser().parse_args(argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
