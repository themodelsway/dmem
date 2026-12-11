"""Subcommands that read decisions: recall, show, trace, topics, check and export."""
from __future__ import annotations

import argparse
import json
import shlex
import sys
from typing import Any

from dmem import common, model, queries, render, search
from dmem.base import ToolError, UsageError
from dmem.cli import args as shared

STATUSES = ("accepted", "superseded", "deprecated", "retracted", "any")
RECALL_OPTIONS = (("refer", "--refer-other-projects"), ("project", "--project"), ("topic", "--topic"),
                  ("problem", "--problem"), ("query", "--query"), ("since", "--since"), ("until", "--until"),
                  ("as_of", "--as-of"))


def period(text: str | None, flag: str) -> tuple[str, str] | None:
    """(start, end) of a date, year-month or ISO time given after `flag`, or None when not given.

    Raises:
        UsageError: the text is not a date (status 2, like other bad arguments).
    """
    if text is None:
        return None
    try:
        return model.period_of(text)
    except ValueError as exc:
        raise UsageError(f"{flag}: {exc}") from exc


def topic_key(text: str) -> str:
    """An argparse type: a normalized topic key."""
    from dmem import topics  # pylint: disable=import-outside-toplevel
    try:
        return topics.normalize(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def next_page(args: argparse.Namespace) -> str:
    """The exact command for the next page of this recall."""
    parts = ["dmem", "recall"]
    for name, flag in RECALL_OPTIONS:
        value = getattr(args, name)
        if value:
            parts += [flag, value if isinstance(value, str) else str(value)]
    for name, flag, default in (("status", "--status", "accepted"), ("review", "--review", None), ("budget", "--budget", 10),
                                ("format", "--format", "json"), ("cwd", "--cwd", ".")):
        if getattr(args, name) != default:
            parts += [flag, str(getattr(args, name))]
    parts += ["--page", str(args.page + 1)]
    return " ".join(shlex.quote(p) for p in parts)


def skipped(response: dict[str, Any], view: queries.View) -> dict[str, Any]:
    """The response with `referred_skipped` (name and reason of each referred project left out) when any was."""
    if view.skipped:
        response["referred_skipped"] = [{"name": r.name, "reason": r.reason} for r in view.skipped]
    return response


def cmd_recall(args: argparse.Namespace) -> None:
    """Ranked decisions by project, topic, problem, text, time or status."""
    filters = search.Filters(query=args.query, problem=args.problem, topic=args.topic,
                             since=period(args.since, "--since"), until=period(args.until, "--until"),
                             as_of=period(args.as_of, "--as-of"), status=args.status, review=args.review,
                             recent=search.RECENT_LIMIT)
    capped: set[str] = set()
    with queries.reading(shared.folder(args), refer=shared.refer(args)) as view:
        rows = queries.recall_rows(view, filters, args.project, capped)
        start = (args.page - 1) * args.budget
        page = rows[start:start + args.budget]
        remaining = max(0, len(rows) - start - len(page))
        response = skipped(render.envelope("recall", view.project, queries.to_items(view, page),
                                           next_page(args) if remaining else None), view)
    response["remaining"] = remaining
    if capped:
        response["note"] = render.RECENT_NOTE.format(limit=search.RECENT_LIMIT)
    shared.show(response, args.format)


def cmd_show(args: argparse.Namespace) -> None:
    """One or more decisions with every field (and with --history, their history), in the order given.

    Raises:
        ToolError: any id is unknown or ambiguous; nothing is shown, and each bad id gets its own line.
    """
    with queries.reading(shared.folder(args), refer=shared.refer(args)) as view:
        rows, problems = [], []
        for id_text in dict.fromkeys(args.ids):
            try:
                rows.append(queries.find(view, id_text))
            except ToolError as exc:
                problems.append(str(exc))
        if problems:
            raise ToolError("\n".join(problems))
        cards = [queries.card(view, row, args.history) for row in rows]
        shared.show(skipped(render.envelope("show", view.project, cards), view), args.format)


def cmd_check(args: argparse.Namespace) -> None:
    """The accepted decisions closest to a draft (stored nowhere), best first, each with its match."""
    from dmem import checking  # pylint: disable=import-outside-toplevel
    draft = checking.read_draft(common.read_json_arg(args.input))
    with queries.reading(shared.folder(args), refer=shared.refer(args)) as view:
        found = queries.candidate_rows(view, checking.draft_text(draft), draft["topics"], draft["problem"])
        rows = checking.ranked(draft, found)
        page = rows[:args.budget]
        items = queries.to_items(view, page)
        for item, row in zip(items, page, strict=True):
            item["match"] = row["match"]
        response = skipped(render.envelope("check", view.project, items), view)
    shared.show(response, args.format)


def cmd_topics(args: argparse.Namespace) -> None:
    """The topic keys this project can see, with the number of accepted decisions under each."""
    with queries.reading(shared.folder(args), refer=shared.refer(args)) as view:
        found = queries.topic_counts(view, args.prefix)
        response = skipped(render.envelope("topics", view.project, [],
                                           topics=[{"topic": k, "count": n} for k, n in found]), view)
    shared.show(response, args.format)


def _sections(view: queries.View, row: dict[str, Any], depth: int) -> dict[str, list[dict[str, Any]]]:
    """The neighbourhood of a decision, as listing items per relation."""
    found = {"supersedes": queries.chain(view, row, "supersedes", depth),
             "superseded_by": queries.chain(view, row, "superseded_by", depth)}
    for kind in ("depends_on", "depended_on_by", "reaffirms", "reaffirmed_by"):
        found[kind] = queries.neighbours(view, row, kind)
    found["same_problem_elsewhere"] = queries.same_problem_elsewhere(view, row)
    return {name: queries.to_items(view, rows) for name, rows in found.items()}


def cmd_trace(args: argparse.Namespace) -> None:
    """A decision's chain and neighbours, or where a topic first came up and what followed."""
    if bool(args.id) == bool(args.topic):
        raise UsageError("give either a decision ID or --topic T")
    with queries.reading(shared.folder(args), refer=shared.refer(args)) as view:
        if args.id:
            row = queries.find(view, args.id)
            response = render.envelope("trace", view.project, [queries.card(view, row)],
                                       sections=_sections(view, row, args.depth))
        else:
            response = _topic_trace(view, args)
        skipped(response, view)
    shared.show(response, args.format)


def _topic_trace(view: queries.View, args: argparse.Namespace) -> dict[str, Any]:
    """Where a topic first appeared among visible decisions, then later decisions in date order."""
    rows = queries.visible_with_topic(view, args.topic)
    if not rows:
        return render.envelope("trace", view.project, [], first=None)
    first, later = rows[0], rows[1:]
    where = {"project": first["project_name"], "item": queries.card(view, first)}
    if first["origin"] == render.THIS and view.project is not None:
        from dmem import ledger  # pylint: disable=import-outside-toplevel
        where["context"] = ledger.context_name(view.store.conn, view.project["id"], first["context_id"])
    shown_rows = later[:args.budget]
    response = render.envelope("trace", view.project, queries.to_items(view, shown_rows), first=where)
    response["remaining"] = len(later) - len(shown_rows)
    return response


def cmd_export(args: argparse.Namespace) -> None:
    """Write this project's decisions (with --all, also the shared decisions of the referred projects) as JSON
    lines, Markdown or ADR files."""
    if args.format == "adr" and not args.output:
        raise UsageError("--format adr needs -o FOLDER")
    with queries.reading(shared.folder(args), refer=None if args.all else []) as view:
        if view.project is None:
            raise ToolError("This folder is not set up for decision-memory (run `dmem init`). To export every "
                            "project, open the browser: dmem ui.")
        items = queries.own_cards(view) + (queries.referred_cards(view) if args.all else [])
        for left in view.skipped:              # the export itself is a file format; diagnostics go to stderr
            print(f"Left out referred project {left.name}: {left.reason}", file=sys.stderr)
    if args.format == "adr":
        folder = common.user_path(args.output)
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in render.adr_files(items).items():
            (folder / name).write_text(text, encoding="utf-8")
        print(f"Wrote {len(items)} ADR files to {common.hide_home(str(folder))}")
        return
    clean = [{k: v for k, v in i.items() if k != "decided_start"} for i in items]
    if args.format == "md":
        body = render.markdown(items, "Decisions")
    else:
        body = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in clean)
    common.emit(body, args.output)


def register(sub: Any) -> None:
    """Add the subcommands that read decisions."""
    p = sub.add_parser("recall", help="ranked decisions by project, topic, problem, text or time",
                       description="Ranked decisions, best first. With no filter, this project's accepted decisions "
                                   "only; with any filter, also the shared tech decisions of the referred projects. "
                                   "Filters combine.",
                       epilog='example: dmem recall --query "retry failed calls" --format text')
    p.add_argument("--project", metavar="P", help="a project name or id")
    p.add_argument("--topic", type=topic_key, metavar="T", help="a topic; topics below it are included")
    p.add_argument("--problem", metavar="TEXT", help="words of the problem statement")
    p.add_argument("--query", metavar="TEXT", help="words of the title, problem or decision")
    for flag, name in (("--since", "since"), ("--until", "until"), ("--as-of", "as_of")):
        p.add_argument(flag, dest=name, metavar="DATE", help="a date or year-month")
    p.add_argument("--status", choices=STATUSES, default="accepted", help="decisions in this status (default accepted)")
    p.add_argument("--review", choices=("confirmed", "unreviewed"), help="only decisions in this review state")
    p.add_argument("--budget", type=common.positive_int, default=10, metavar="N", help="items per page (default 10)")
    p.add_argument("--page", type=common.positive_int, default=1, metavar="N", help="page number (default 1)")
    p.set_defaults(fn=cmd_recall)
    p = sub.add_parser("show", help="one or more decisions with every field", epilog="example: dmem show 7F3K --history")
    p.add_argument("ids", nargs="+", metavar="ID", help="decision ids, or unique endings of 4 or more characters")
    p.add_argument("--history", action="store_true", help="also list every change to each")
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("trace", help="a decision's chain and neighbours, or where a topic first came up",
                       epilog="example: dmem trace --topic area-a")
    p.add_argument("id", nargs="?", metavar="ID", help="the decision to trace (or give --topic)")
    p.add_argument("--topic", type=topic_key, metavar="T", help="where this topic first came up, and what followed")
    p.add_argument("--depth", type=common.positive_int, default=5, metavar="N", help="chain steps (default 5)")
    p.add_argument("--budget", type=common.positive_int, default=10, metavar="N", help="at most N items (default 10)")
    p.set_defaults(fn=cmd_trace)
    p = sub.add_parser("check", help="the earlier decisions closest to a draft decision (stores nothing)",
                       epilog="example: dmem check draft.json")
    p.add_argument("input", metavar="FILE", help="a draft as JSON, or - for standard input")
    p.add_argument("--budget", type=common.positive_int, default=5, metavar="N", help="at most N decisions (default 5)")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("topics", help="the topic keys this project can see, with counts",
                       epilog="example: dmem topics --prefix area-a")
    p.add_argument("--prefix", type=topic_key, metavar="P", help="only this topic and topics below it")
    p.set_defaults(fn=cmd_topics)
    for name in ("recall", "show", "trace", "topics", "check"):
        shared.add_cwd(sub.choices[name])
        shared.add_format(sub.choices[name])
        shared.add_refer(sub.choices[name])
    p = sub.add_parser("export", help="write decisions as JSON lines, Markdown or ADR files",
                       description="This project's decisions, to standard output or a file. Referred projects left "
                                   "out under --all are named on standard error.",
                       epilog="example: dmem export --format adr -o docs/adr")
    p.add_argument("--format", choices=("jsonl", "md", "adr"), default="jsonl",
                   help="jsonl (default, one decision per line), md (one document) or adr (one file per decision)")
    p.add_argument("--all", action="store_true", help="also the shared decisions of the projects this workspace "
                                                      "refers to (every project: use `dmem ui`)")
    p.add_argument("-o", "--output", metavar="PATH", help="a file (a folder for adr)")
    shared.add_cwd(p)
    p.set_defaults(fn=cmd_export)
