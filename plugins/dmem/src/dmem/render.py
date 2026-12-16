"""Output: the JSON envelope, items and cards, their text form for people, and the Markdown and ADR exports.

The exact strings agents rely on are the constants below; tests compare them byte for byte. Items from another
project always carry `direction_of_use`, and a response holding any of them carries `ensure` once.
"""
from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from dmem import ids

FORMAT_VERSION: Final[int] = 1
UNDATED_NOTE: Final[str] = ("{count} draft(s) had no decided_at, so they are dated now; give every draft its "
                             "window's time as decided_at, and its precision.")
RECENT_NOTE: Final[str] = ("Text matches were scored among the newest {limit:,} of each project; narrow the search "
                            "with --topic, --since or --until to reach older decisions.")
THIS: Final[str] = "this-project"
OTHER: Final[str] = "other-project"
DIRECTION_OF_USE: Final[str] = "only for tech and reasoning reference"
ENSURE: Final[str] = ("No business or project-specific details from other projects are merged into this project "
                      "or your memory.")
SUMMARY_FIELDS: Final[tuple[str, ...]] = ("title", "problem", "decision", "why", "consequences")
CARD_FIELDS: Final[tuple[str, ...]] = ("context", "rejected", "note")
LINE_WIDTH: Final[int] = 120
HARVEST_QUESTION: Final[str] = (
    "I might have missed invoking dmem in certain cases, so running a harvest periodically picks up any such "
    "decisions from our recent conversations and notes. I can run it now in the background, and you can review what "
    "it finds in the browser. Should I go ahead? I ask every {period}; tell me if you'd like it more often, less "
    "often, or not at all.")
HARVEST_DUE: Final[str] = (
    "A harvest of this project's history is due (turned on in its dmem settings). Before starting on the user's "
    "request, ask the user exactly this, word for word: \"{question}\" If they agree, run the harvest-decisions "
    "skill in its background mode, in a background subagent, and go on with their request. Run dmem as `{dmem}`. "
    "If they say not now, run "
    "`dmem harvest later`. If they want it more often, less often or not at all, run `dmem harvest schedule <n>d` "
    "or `dmem harvest schedule off`. When the harvest recorded something, tell the user only: \"The harvest picked "
    "up <n> decisions; you can review them in the browser.\" (for one: \"1 decision\" and \"it\"), with no ids, "
    "commands or folders; when it recorded nothing, say nothing.")
HARVEST_STALE: Final[str] = ("This project's dmem harvest schedule is not up to date here (its settings were edited, or dmem "
                             "was updated): run `{dmem} harvest due`, which only checks whether a harvest is due, and "
                             "follow what it prints.")
HARVEST_DONE: Final[str] = "The harvest picked up {count} {noun}; you can review {them} in the browser."
"""The fixed texts of the harvest offer (harvest and session-hooks specs); the hook script holds copies of the first
three, and tests compare them byte for byte."""


def item(row: dict[str, Any], origin: str, short: str, card: bool = False) -> dict[str, Any]:
    """One decision for output: a listing item, or with `card` every field the row holds."""
    out: dict[str, Any] = {"id": row["id"], "short": short, "origin": origin}
    if origin == OTHER:
        out["project"] = row["project_name"]
        out["direction_of_use"] = DIRECTION_OF_USE
    out.update({"scope": row.get("scope", "tech"), "status": row["status"], "review": row["review"],
                "decided_by": row["decided_by"], "approved_by": row.get("approved_by"), "decided_at": row["decided_at"], "precision": row["precision"],
                "valid_from": row["decided_at"], "valid_until": row["valid_until"]})
    out.update({k: row.get(k) for k in SUMMARY_FIELDS})
    out["topics"] = row.get("topics", [])
    if card:
        out.update({k: row.get(k) for k in CARD_FIELDS})
    return out


def envelope(kind: str, project: dict[str, Any] | None, items: Sequence[dict[str, Any]],
             more: str | None = None, **extra: Any) -> dict[str, Any]:
    """The response object: format version, command, current project, `ensure` when needed, items, next page."""
    out: dict[str, Any] = {"dmem": FORMAT_VERSION, "kind": kind,
                           "project": {"id": project["id"], "name": project["name"]} if project else None}
    if needs_ensure(items, extra):
        out["ensure"] = ENSURE
    out["items"] = list(items)
    out.update(extra)
    out["more"] = more
    return out


def needs_ensure(items: Sequence[dict[str, Any]], extra: dict[str, Any]) -> bool:
    """True when any item, in the list or in extra sections, comes from another project."""
    found = list(items)
    for value in extra.values():
        if isinstance(value, dict):
            found += [v for vals in value.values() if isinstance(vals, list) for v in vals if isinstance(v, dict)]
            if "item" in value and isinstance(value["item"], dict):
                found.append(value["item"])
    return any(i.get("origin") == OTHER for i in found)


def shorts(rows: Sequence[dict[str, Any]], pool: Sequence[str]) -> dict[str, str]:
    """Short forms for the rows' ids, unique among every id in `pool`."""
    return ids.short_forms([*pool, *(r["id"] for r in rows)])


# ---------------------------------------------------------------- text

def day(item_: dict[str, Any]) -> str:
    """The decision date at its precision (an exact time shows its day)."""
    return item_["decided_at"][:10] if item_["precision"] == "exact" else item_["decided_at"]


def decider_code(item_: dict[str, Any]) -> str:
    """u (the user decided), a (an agent decided) or a+u (an agent proposed and the user approved)."""
    code = "u" if item_["decided_by"] == "user" else "a"
    return code + ("+u" if item_.get("approved_by") else "")


def deciders(item_: dict[str, Any]) -> str:
    """Who decided, and who approved when an agent's proposal was approved."""
    approved = f", approved by {item_['approved_by']}" if item_.get("approved_by") else ""
    return f"{item_['decided_by']}{approved}"


def line(item_: dict[str, Any]) -> str:
    """One listing line: short id, date, decider, primary topic, title, markers."""
    topic = item_["topics"][0] if item_["topics"] else "-"
    out = f"{item_['short']} {day(item_)} {decider_code(item_)} [{topic}] {item_['title']}"
    markers = [m for m in (item_["status"] if item_["status"] != "accepted" else None,
                           "unreviewed" if item_["review"] == "unreviewed" else None) if m]
    if markers:
        out += f" ({', '.join(markers)})"
    if len(out) > LINE_WIDTH:
        out = out[:LINE_WIDTH - 1] + "…"
    if item_["origin"] == OTHER:
        out += f" (reference only: {item_['project']})"
    return out


def match_suffix(item_: dict[str, Any]) -> str:
    """For a check result: its score and the reasons, after the listing line; empty for other listings."""
    found = item_.get("match")
    if not found:
        return ""
    reasons = ["same problem"] if found["same_problem"] else []
    reasons += [f"topics {', '.join(found['shared_topics'])}"] if found["shared_topics"] else []
    return f" — score {found['score']:.2f}" + (f" ({'; '.join(reasons)})" if reasons else "")


def card_lines(item_: dict[str, Any]) -> list[str]:
    """A decision card for people: one labelled line per field that has a value."""
    head = f"{item_['short']}  {item_['title']}"
    if item_["origin"] == OTHER:
        head += f"  (reference only: {item_['project']})"
    rows = [head, f"status    {item_['status']}, {item_['review']}, scope {item_['scope']}",
            f"decided   {day(item_)} by {deciders(item_)}; valid from {item_['valid_from']} until "
            f"{item_['valid_until'] or 'now'}"]
    for field in ("problem", "decision", "why", "context", "consequences", "note", "thread"):
        if item_.get(field):
            rows.append(f"{field:<9} {item_[field]}")
    if item_.get("rejected"):
        rows.append(f"rejected  {'; '.join(item_['rejected'])}")
    rows.append(f"topics    {', '.join(item_['topics'])}")
    for kind, targets in (item_.get("links") or {}).items():
        rows.append(f"{kind.replace('_', ' '):<9} {', '.join(targets)}")
    if item_.get("source"):
        rows.append("source    " + " ".join(str(v) for v in item_["source"].values()))
    for entry in item_.get("history") or []:
        rows.append(f"history   {entry['at']} {_history_text(entry)}")
    return rows


def _history_text(entry: dict[str, Any]) -> str:
    kind = entry["kind"]
    if kind == "edited":
        return f"edited {entry['field']}: {entry['old']!r} -> {entry['new']!r}"
    if kind == "linked":
        return f"{entry['link']} {entry['to']}"
    if kind in ("superseded_by", "depended_on_by", "reaffirmed_by"):
        return f"{kind.replace('_', ' ')} {entry['from']}"
    if kind == "closed":
        return f"superseded when {entry['by']} was confirmed"
    if kind == "deprecated":
        return f"deprecated until {entry['until']}" + (f" ({entry['note']})" if entry.get("note") else "")
    return kind


def text(response: dict[str, Any]) -> str:
    """The text form of a response: `ensure` first, then lines or cards, then the next-page command."""
    out = [ENSURE] if response.get("ensure") else []
    items = response["items"]
    if response["kind"] in ("show", "trace"):
        for one in items:
            out += card_lines(one)
    else:
        out += [line(i) + match_suffix(i) for i in items]
    first = response.get("first")
    if first:
        where = first.get("context") or first["project"]
        out.insert(len(out) - len(items), f"first appeared in {where} ({first['project']})")
        out += card_lines(first["item"])
    out += [f"{t['topic']} ({t['count']})" for t in response.get("topics") or []]
    for name, section in (response.get("sections") or {}).items():
        if section:
            out.append(f"{name.replace('_', ' ')}:")
            out += ["  " + line(i) for i in section]
    if response.get("more"):
        out.append(f"(+{response.get('remaining', 0)} more: {response['more']})")
    if response.get("note"):
        out.append(response["note"])
    out += [f"(left out {r['name']}: {r['reason']})" for r in response.get("referred_skipped") or []]
    if not out:
        out.append("No topics yet." if response["kind"] == "topics" else "No decisions found.")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- exports

def slug(title: str) -> str:
    """A file-name slug from a title."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "decision"


def adr_files(items: Sequence[dict[str, Any]]) -> dict[str, str]:
    """{file name: Markdown} for an ADR-style export, numbered by decision date, with supersedes links."""
    ordered = sorted(items, key=lambda i: (i["decided_start"], i["id"]))
    names = {i["id"]: f"{n:04d}-{slug(i['title'])}.md" for n, i in enumerate(ordered, 1)}
    return {names[i["id"]]: _adr(i, names) for i in ordered}


def _adr(item_: dict[str, Any], names: dict[str, str]) -> str:
    """One ADR-style Markdown file."""
    rows = [f"# {item_['title']}", "", f"- Date: {item_['decided_at']}", f"- Decided by: {item_['decided_by']}"]
    if item_.get("approved_by"):
        rows.append(f"- Approved by: {item_['approved_by']}")
    rows += [f"- Topics: {', '.join(item_['topics'])}", f"- Id: {item_['id']}"]
    for kind, targets in (item_.get("links") or {}).items():
        label = kind.replace("_", " ").capitalize()
        rows.append(f"- {label}: " + ", ".join(f"[{t}]({names[t]})" if t in names else t for t in targets))
    rows += ["", "## Status", "", item_["status"].capitalize(), "", "## Context", "", item_["problem"]]
    if item_.get("context"):
        rows += ["", item_["context"]]
    rows += ["", "## Decision", "", item_["decision"], "", item_["why"]]
    if item_.get("consequences"):
        rows += ["", "## Consequences", "", item_["consequences"]]
    if item_.get("rejected"):
        rows += ["", "## Alternatives considered", ""] + [f"- {r} (rejected)" for r in item_["rejected"]]
    return "\n".join(rows) + "\n"


def markdown(items: Sequence[dict[str, Any]], title: str) -> str:
    """One Markdown document listing decisions, grouped by project, newest first."""
    out = [f"# {title}", ""]
    by_project: dict[str, list[dict[str, Any]]] = {}
    for one in items:
        by_project.setdefault(one.get("project") or "this project", []).append(one)
    for name, group in by_project.items():
        out += [f"## {name}", ""]
        for one in sorted(group, key=lambda i: i["decided_start"], reverse=True):
            marker = "" if one["status"] == "accepted" else f" ({one['status']})"
            context = " ".join(t for t in (one["problem"], one.get("context")) if t)
            out += [f"### {one['title']}{marker}", "", f"{one['decided_at']} · {deciders(one)} · "
                    f"{', '.join(one['topics'])} · {one['id']}", "", f"**Context.** {context}", "",
                    f"**Decision.** {one['decision']} {one['why']}", ""]
            if one.get("consequences"):
                out += [f"**Consequences.** {one['consequences']}", ""]
    return "\n".join(out)


def period(days: int) -> str:
    """A harvest period in words: `day`, `7 days`."""
    return "day" if days == 1 else f"{days} days"


def harvest_done(count: int) -> str:
    """The closing line of a background harvest that recorded `count` decisions."""
    return HARVEST_DONE.format(count=count, noun="decision" if count == 1 else "decisions",
                               them="it" if count == 1 else "them")


def dmem_command(plugin_root: Path) -> str:
    """How the agent runs this plugin's dmem: `uv run --project "<plugin folder>" dmem`, the home folder as `$HOME`."""
    root, home = os.path.realpath(plugin_root), os.path.realpath(Path.home())
    shown = "$HOME" + root[len(home):] if root == home or root.startswith(home + os.sep) else root
    return f'uv run --project "{shown}" dmem'


def harvest_stale(plugin_root: Path | None = None) -> str:
    """The session-note line that sends the agent to `dmem harvest due` when the cached schedule is out of date, with
    the command that runs this plugin's dmem."""
    return HARVEST_STALE.format(dmem=dmem_command(plugin_root or Path(__file__).resolve().parents[2]))


def harvest_due(days: int, plugin_root: Path | None = None) -> str:
    """The session-note line that asks the agent to offer a harvest, with the fixed question for `days` and the
    command that runs this plugin's dmem (the plugin this package belongs to, unless given)."""
    root = plugin_root or Path(__file__).resolve().parents[2]
    return HARVEST_DUE.format(question=HARVEST_QUESTION.format(period=period(days)), dmem=dmem_command(root))
