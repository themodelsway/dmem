"""`dmem harvest`: scan the project's history, hand out windows, and ingest the drafts written from them."""
from __future__ import annotations

import argparse
from typing import Any

from dmem import common, queries, render, workspace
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


def _period(text: str) -> int | None:
    """`off` as None, `<n>d` as n days.

    Raises:
        argparse.ArgumentTypeError: anything else.
    """
    if text == "off":
        return None
    found = workspace.PERIOD.match(text)
    if found is None:
        raise argparse.ArgumentTypeError('give a number of days such as "7d", or "off"')
    return int(found.group(1))


def _said(response: dict[str, Any], fmt: str) -> None:
    """Print a short response: JSON, or (text) its message line."""
    common.emit(common.dump_json(response) if fmt == "json" else response["message"] + "\n", None)


def cmd_schedule(args: argparse.Namespace) -> None:
    """Turn the harvest offer off, or set how often it comes."""
    from dmem.harvest import run  # pylint: disable=import-outside-toplevel
    wanted = (workspace.Schedule(background=False) if args.period is None
              else workspace.Schedule(background=True, days=args.period))
    folder, wanted = run.set_schedule(shared.folder(args), wanted)
    said = f"every {render.period(wanted.days)}" if wanted.background else "off"
    _said({"dmem": render.FORMAT_VERSION, "kind": "harvest-schedule", "background": wanted.background,
           "days": wanted.days, "settings": common.hide_home(folder), "message": f"Harvest offer: {said}."},
          args.format)


def cmd_later(args: argparse.Namespace) -> None:
    """Postpone the harvest offer by one period (the user said not now)."""
    from dmem.harvest import run  # pylint: disable=import-outside-toplevel
    days = run.postpone(shared.folder(args))
    _said({"dmem": render.FORMAT_VERSION, "kind": "harvest-later", "days": days,
           "message": f"The harvest offer is postponed by {render.period(days)}."}, args.format)


def cmd_due(args: argparse.Namespace) -> None:
    """Print the harvest offer when one is due, else nothing."""
    from dmem.harvest import run  # pylint: disable=import-outside-toplevel
    found = run.due_line(shared.folder(args))
    if found:
        common.emit(found + "\n", None)


def register(sub: Any) -> None:
    """Add `dmem harvest scan|windows|ingest|schedule|later|due`."""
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
    p = verbs.add_parser("schedule", help="how often the agent offers a harvest: a number of days such as 7d, or off",
                         epilog="example: dmem harvest schedule 30d")
    p.add_argument("period", type=_period, metavar="PERIOD", help='"<n>d" (every n days) or "off"')
    p.set_defaults(fn=cmd_schedule)
    p = verbs.add_parser("later", help="postpone the harvest offer by one period (the user said not now)",
                         epilog="example: dmem harvest later")
    p.set_defaults(fn=cmd_later)
    p = verbs.add_parser("due", help="print the harvest offer when one is due, else nothing",
                         epilog="example: dmem harvest due")
    p.set_defaults(fn=cmd_due)
    for name in ("scan", "windows", "ingest", "schedule", "later", "due"):
        shared.add_cwd(verbs.choices[name])
        shared.add_format(verbs.choices[name])
