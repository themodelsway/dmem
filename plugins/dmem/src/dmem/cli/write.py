"""Subcommands that change decisions: record, edit, deprecate, retract, link and confirm (one event per change)."""
from __future__ import annotations

import argparse
from typing import Any

from dmem import common, model, operations, queries, render
from dmem.cli import args as shared


def _respond(args: argparse.Namespace, kind: str, decision_ids: list[str], **extra: Any) -> None:
    """Print the changed decisions as listing items (with any extra fields, such as a note).

    A change is always to this project's own decisions, so the response reads no referral settings: a broken
    `.dmem/config.toml` must not turn a change already stored into an error (and a repeated, duplicate write).
    """
    with queries.reading(shared.folder(args), refer=[]) as view:
        rows = [queries.find(view, d) for d in decision_ids]
        shared.show(render.envelope(kind, view.project, queries.to_items(view, rows), **extra), args.format)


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


def cmd_link(args: argparse.Namespace) -> None:
    """Link two recorded decisions of this project (supersedes, depends on or reaffirms)."""
    kind, other = next((k, getattr(args, k)) for k in model.LINK_KINDS if getattr(args, k))
    row, changed = operations.link(shared.folder(args), args.id, kind, other)
    extra = {} if changed else {"note": "That link already exists; nothing was changed."}
    _respond(args, "link", [row["id"]], **extra)


def cmd_confirm(args: argparse.Namespace) -> None:
    """Mark unreviewed decisions (such as harvested ones) as reviewed."""
    changed = operations.confirm_all(shared.folder(args), args.ids)
    same = [row["id"] for row, did in changed if not did]
    extra = {"note": f"Already confirmed: {', '.join(same)}."} if same else {}
    _respond(args, "confirm", [row["id"] for row, _ in changed], **extra)


def register(sub: Any) -> None:
    """Add the subcommands that change decisions."""
    p = sub.add_parser("record", help="store a decision (or a list) given as JSON",
                       epilog="example: dmem record draft.json (fields: docs/references/data-structures.md)")
    p.add_argument("input", metavar="FILE", help="a JSON file, or - for standard input")
    p.set_defaults(fn=cmd_record)
    p = sub.add_parser("edit", help="change one field of a decision (the earlier value stays in the history)",
                       epilog='example: dmem edit 7F3K why "A clearer reason."')
    p.add_argument("id", metavar="ID", help="the decision")
    p.add_argument("field", metavar="FIELD", help="title, problem, decision, why, context, consequences, scope, "
                                                  "topics (comma-separated) or rejected (JSON list)")
    p.add_argument("value", metavar="VALUE", help="the new value")
    p.set_defaults(fn=cmd_edit)
    p = sub.add_parser("deprecate", help="mark a decision as no longer applying",
                       epilog='example: dmem deprecate 7F3K --note "service retired"')
    p.add_argument("id", metavar="ID", help="the decision")
    p.add_argument("--note", help="why (at most 120 characters)")
    p.add_argument("--at", metavar="DATE", help="when it stopped applying (default: now)")
    p.set_defaults(fn=cmd_deprecate)
    p = sub.add_parser("retract", help="mark a decision as recorded in error (hidden, never deleted)",
                       epilog="example: dmem retract 7F3K")
    p.add_argument("id", metavar="ID", help="the decision")
    p.set_defaults(fn=cmd_retract)
    p = sub.add_parser("link", help="link two recorded decisions of this project",
                       epilog="example: dmem link 9Q2M --supersedes 7F3K")
    p.add_argument("id", metavar="ID", help="the later decision")
    kinds = p.add_mutually_exclusive_group(required=True)
    kinds.add_argument("--supersedes", metavar="OTHER", help="ID replaces OTHER (OTHER becomes superseded)")
    kinds.add_argument("--depends-on", dest="depends_on", metavar="OTHER", help="ID builds on OTHER")
    kinds.add_argument("--reaffirms", metavar="OTHER", help="ID confirms OTHER")
    p.set_defaults(fn=cmd_link)
    p = sub.add_parser("confirm", help="mark unreviewed decisions (such as harvested ones) as reviewed; for an agent's decision with no "
                            "approver, this records you as its approver",
                       epilog="example: dmem confirm 7F3K 9Q2M")
    p.add_argument("ids", nargs="+", metavar="ID", help="the decisions (all or nothing)")
    p.set_defaults(fn=cmd_confirm)
    for name in ("record", "edit", "deprecate", "retract", "link", "confirm"):
        parser = sub.choices[name]
        shared.add_cwd(parser)
        shared.add_format(parser)
