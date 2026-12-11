"""`dmem harvest`: scan the project's history, hand out windows, and ingest the drafts written from them."""
from __future__ import annotations

import argparse
from typing import Any

from dmem import common, queries, render
from dmem.cli import args as shared


def _envelope(kind: str, project: dict[str, Any] | None, **extra: Any) -> dict[str, Any]:
    """A harvest response in the usual envelope (no decision items unless given)."""
    items = extra.pop("items", [])
    return render.envelope(kind, project, items, **extra)


def cmd_scan(args: argparse.Namespace) -> None:
    """How much undone history there is, per source kind (no text)."""
    from dmem.harvest import run  # pylint: disable=import-outside-toplevel
    found = run.scan(shared.folder(args))
    response = _envelope("harvest-scan", found["project"], sources=found["sources"], total=found["total"])
    if args.format == "json":
        shared.show(response, "json")
        return
    lines = [f"{r['kind']}: {r['files']} files, {r['windows']} windows, {r['chars']} characters" for r in found["sources"]]
    total = found["total"]
    lines.append(f"total: {total['windows']} windows, {total['chars']} characters")
    common.emit("\n".join(lines) + "\n", None)


def cmd_windows(args: argparse.Namespace) -> None:
    """The next undone windows, oldest first."""
    from dmem.harvest import run  # pylint: disable=import-outside-toplevel
    project, found, remaining = run.next_windows(shared.folder(args), args.limit)
    response = _envelope("harvest-windows", project, windows=found, remaining=remaining)
    if args.format == "json":
        common.emit(common.dump_json(response), None)
        return
    blocks = [f"[{w['id']}] {w['signal']} {w['at']} {w['source']['kind']}\n{w['text']}" for w in found]
    blocks.append(f"({remaining} more)" if remaining else "(no more)")
    common.emit("\n\n".join(blocks) + "\n", None)


def cmd_ingest(args: argparse.Namespace) -> None:
    """Record drafts from windows as unreviewed, and mark the windows done."""
    from dmem.harvest import run  # pylint: disable=import-outside-toplevel
    folder = shared.folder(args)
    raw = common.read_json_arg(args.input)
    result = run.ingest(folder, raw)
    done = len(raw.get("windows", []))
    with queries.reading(folder, refer=[]) as view:        # its own new decisions: no referral is needed
        rows = [queries.find(view, d) for d in result["recorded"]]
        response = render.envelope("harvest-ingest", view.project, queries.to_items(view, rows),
                                   repeats=result["repeats"], windows_done=done, undated=result["undated"])
    if result["undated"]:
        response["note"] = render.UNDATED_NOTE.format(count=len(result["undated"]))
    shared.show(response, args.format)


def register(sub: Any) -> None:
    """Add `dmem harvest scan|windows|ingest`."""
    harvest = sub.add_parser("harvest", help="turn this project's history into unreviewed decisions")
    verbs = harvest.add_subparsers(dest="verb", metavar="VERB", required=True)
    p = verbs.add_parser("scan", help="how many windows each source would give (no text)",
                         epilog="example: dmem harvest scan --format text")
    p.set_defaults(fn=cmd_scan)
    p = verbs.add_parser("windows", help="the next windows to read, oldest first",
                         epilog="example: dmem harvest windows --limit 10")
    p.add_argument("--limit", type=common.positive_int, default=10, metavar="N", help="at most N windows (default 10)")
    p.set_defaults(fn=cmd_windows)
    p = verbs.add_parser("ingest", help='record drafts as unreviewed: {"windows": [ids], "drafts": [...]}',
                         epilog="example: dmem harvest ingest batch.json")
    p.add_argument("input", metavar="FILE", help="JSON, or - for standard input")
    p.set_defaults(fn=cmd_ingest)
    for name in ("scan", "windows", "ingest"):
        shared.add_cwd(verbs.choices[name])
        shared.add_format(verbs.choices[name])
