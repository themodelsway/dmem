"""Subcommands that change decisions: record, edit, deprecate and retract (each one ledger event per decision)."""
from __future__ import annotations

import argparse
from typing import Any

from dmem import common, operations, queries, render
from dmem.cli import args as shared


def _respond(args: argparse.Namespace, kind: str, decision_ids: list[str]) -> None:
    """Print the changed decisions as listing items."""
    with queries.reading(shared.folder(args)) as view:
        rows = [queries.find(view, d) for d in decision_ids]
        shared.show(render.envelope(kind, view.project, queries.to_items(view, rows)), args.format)


def cmd_record(args: argparse.Namespace) -> None:
    """Store one decision or a list of decisions (JSON), all or nothing."""
    stored = operations.record(shared.folder(args), common.read_json_arg(args.input))
    _respond(args, "record", [s["id"] for s in stored])


def cmd_edit(args: argparse.Namespace) -> None:
    """Change one field of a decision; the earlier value stays in its history."""
    row = operations.edit(shared.folder(args), args.id, args.field, args.value)
    _respond(args, "edit", [row["id"]])


def cmd_deprecate(args: argparse.Namespace) -> None:
    """Mark a decision as no longer applying."""
    row = operations.deprecate(shared.folder(args), args.id, args.note, args.at)
    _respond(args, "deprecate", [row["id"]])


def cmd_retract(args: argparse.Namespace) -> None:
    """Mark a decision as recorded in error (hidden, never deleted)."""
    row = operations.retract(shared.folder(args), args.id)
    _respond(args, "retract", [row["id"]])


def register(sub: Any) -> None:
    """Add the subcommands that change decisions."""
    p = sub.add_parser("record", help="store a decision (or a list) given as JSON")
    p.add_argument("input", metavar="FILE", help="a JSON file, or - for standard input")
    p.set_defaults(fn=cmd_record)
    p = sub.add_parser("edit", help="change one field of a decision")
    p.add_argument("id", metavar="ID")
    p.add_argument("field", metavar="FIELD", help="title, problem, decision, why, context, consequences, scope, "
                                                  "topics (comma-separated) or rejected (JSON list)")
    p.add_argument("value", metavar="VALUE")
    p.set_defaults(fn=cmd_edit)
    p = sub.add_parser("deprecate", help="mark a decision as no longer applying")
    p.add_argument("id", metavar="ID")
    p.add_argument("--note", help="why (at most 120 characters)")
    p.add_argument("--at", metavar="DATE", help="when it stopped applying (default: now)")
    p.set_defaults(fn=cmd_deprecate)
    p = sub.add_parser("retract", help="mark a decision as recorded in error")
    p.add_argument("id", metavar="ID")
    p.set_defaults(fn=cmd_retract)
    for name in ("record", "edit", "deprecate", "retract"):
        parser = sub.choices[name]
        shared.add_cwd(parser)
        shared.add_format(parser)
