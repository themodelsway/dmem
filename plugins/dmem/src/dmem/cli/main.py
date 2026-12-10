"""dmem: record and recall the decisions made in your projects.

  dmem init                         # create the data home (safe to repeat)
  dmem record -                     # store a decision (JSON on standard input)
  dmem recall --topic area-a --since 2026-11
  dmem show 7F3K --history          # one decision, every field
  dmem trace 7F3K                   # its chain and neighbours; or: dmem trace --topic area-a/item-a
  dmem export --format adr -o docs/adr
  dmem project list                 # this project and the projects that share
  dmem harvest scan                 # how much of this project's history can be harvested
  dmem ui                           # browse and correct decisions in your web browser

Output is JSON by default (for agents); add --format text for people.
"""
from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from dmem import base, common
from dmem.cli import admin, curate, harvest, project, read, ui, write


def build_parser() -> argparse.ArgumentParser:
    """The `dmem` parser with every subcommand."""
    parser = common.make_parser(__doc__, prog="dmem")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    admin.register(sub)
    write.register(sub)
    read.register(sub)
    project.register(sub)
    harvest.register(sub)
    curate.register(sub)
    ui.register(sub)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run `dmem` with the given arguments; return the exit status (0 ok, 1 problem, 2 bad arguments)."""
    args = build_parser().parse_args(argv)
    base.private_files()
    return common.run(args.fn, args)


if __name__ == "__main__":
    sys.exit(main())
