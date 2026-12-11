"""Curation subcommands: `prune` and `topics merge` (moved folders are under `project`)."""
from __future__ import annotations

import argparse
from typing import Any

from dmem import common, render
from dmem.cli import args as shared


def cmd_prune(args: argparse.Namespace) -> None:
    """List (and with --apply, remove permanently) decisions of this project."""
    from dmem import curation  # pylint: disable=import-outside-toplevel
    filters = {"before": args.before, "topic": args.topic, "status": args.status, "unreviewed_only": args.unreviewed_only}
    result = curation.prune(shared.folder(args), args.ids, filters, args.apply)
    if result["applied"]:
        note = (f"Pruned {len(result['items'])} decisions permanently from the live memory. The backup "
                f"{result['backup']} holds a copy, and older backups or exports may too.")
    else:
        note = (f"Dry run: {len(result['items'])} decisions would be pruned. To remove them permanently, run prune again "
                "with their ids and --apply.")
    response = render.envelope("prune", result["project"], result["items"], applied=result["applied"],
                               backup=result["backup"], note=note)
    shared.show(response, args.format)


def cmd_merge(args: argparse.Namespace) -> None:
    """Rename a topic on every decision of this project."""
    from dmem import curation  # pylint: disable=import-outside-toplevel
    changed = curation.merge_topics(shared.folder(args), args.old, args.new)
    if args.format == "json":
        common.emit(common.dump_json({"dmem": 1, "kind": "topics-merge", "changed": changed}))
    else:
        common.emit(f"{len(changed)} decisions now use {args.new} in place of {args.old}.")


def register(sub: Any) -> None:
    """Add `prune`, and `merge` under `topics` (registered after the read subcommands)."""
    from dmem.cli import read  # pylint: disable=import-outside-toplevel
    p = sub.add_parser("prune", help="remove decisions permanently (a dry run unless --apply)",
                       epilog="example: dmem prune --status retracted (then: dmem prune ID... --status retracted --apply)")
    p.add_argument("ids", nargs="*", metavar="ID", help="decisions to prune (with filters: those that also match)")
    p.add_argument("--before", metavar="DATE", help="decided before this date or year-month")
    p.add_argument("--topic", type=read.topic_key, metavar="T", help="under this topic")
    p.add_argument("--status", choices=read.STATUSES, help="in this status (default: any)")
    p.add_argument("--unreviewed-only", action="store_true", help="only unreviewed decisions")
    p.add_argument("--apply", action="store_true",
                   help="remove the decisions named by id, each still matching any filter (a backup is taken first)")
    shared.add_cwd(p)
    shared.add_format(p)
    p.set_defaults(fn=cmd_prune)
    verbs = sub.choices["topics"].add_subparsers(dest="verb", metavar="VERB")
    p = verbs.add_parser("merge", help="rename a topic (and the topics under it) on every decision of this project",
                         epilog="example: dmem topics merge logs logging")
    p.add_argument("old", metavar="OLD", type=read.topic_key, help="the topic to move away from")
    p.add_argument("new", metavar="NEW", type=read.topic_key, help="the topic to keep")
    shared.add_cwd(p)
    shared.add_format(p)
    p.set_defaults(fn=cmd_merge)
