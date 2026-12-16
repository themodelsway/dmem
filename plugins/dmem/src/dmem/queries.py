"""The read path: what the current workspace can see, ranked and shaped for output.

A read sees the workspace's own project, and the shared tech decisions (tech scope, not retracted, the project
sharing) of the projects its `.dmem/config.toml` refers to that pass the checks on this run: the folder is bound to
that project, it shares, and the folder can be opened from this session (`dmem.workspace`). Every query goes through
the scoping layer with exactly that scope, so no other project's decision is ever selected; links are shown only
when both ends are visible.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dmem import base, caches, config, ids, ledger, operations, projects, registry, render, search, stores, workspace
from dmem.base import ToolError
from dmem.ledger import Scope
from dmem.projects import Place
from dmem.stores import Store

ALL_STATUSES = "any"


@dataclass
class View:
    """The database, the workspace a read answers for, its project (None when the workspace is not set up), and the
    referred projects it may see."""

    store: Store
    place: Place
    project: dict[str, Any] | None
    referred: tuple[str, ...] = ()                 # referred projects whose shared decisions this view shows
    skipped: tuple[workspace.Referred, ...] = ()   # referred projects left out on this run, with the reason
    names: dict[str, str] | None = None            # {referred name in the settings: project id}
    paths: dict[str, str] | None = None            # {usable referred project id: its referred folder}

    @property
    def project_id(self) -> str | None:
        """The current project's id, or None."""
        return self.project["id"] if self.project else None

    @property
    def own(self) -> Scope:
        """The scope of this project's own decisions (empty outside a set-up workspace)."""
        return Scope(own=(self.project["id"],)) if self.project else Scope()

    @property
    def others(self) -> Scope:
        """The scope of the referred projects' shared decisions."""
        return Scope(shared=self.referred)

    @property
    def scope(self) -> Scope:
        """Everything this view may see."""
        return Scope(own=self.own.own, shared=self.referred)


@contextmanager
def reading(cwd: Path, refer: list[str] | None = None) -> Iterator[View]:
    """A read session for the workspace of `cwd` (nothing is bound or created by a read).

    Other projects are visible only when this workspace is a project, refers to them, and they pass the checks on
    this run; with `refer`, only those names (none for `[]`, and then the settings are not read at all).

    Raises:
        ToolError: a name in `refer` is not referred, or cannot be used on this run.
    """
    operations.require_init()
    with stores.opened() as store:
        place, project = operations.project_here(store, cwd)
        found = ([] if project is None or refer == []
                 else workspace.checked(store.conn, projects.settings_folder(store.conn, place) or place.root,
                                        project["id"], refer))
        shown = workspace.visible(found, refer)
        skipped = tuple(r for r in found if r.reason is not None and (refer is None or r.name in refer))
        names = {r.name: r.project_id for r in found if r.project_id}
        paths = {r.project_id: r.folder for r in found if r.project_id in shown}
        yield View(store, place, project, tuple(sorted(shown)), skipped, names, paths)
        caches.refresh(store.conn, project)


# ---------------------------------------------------------------- rows

def _own_rows(view: View, filters: search.Filters, capped: set[str] | None = None) -> list[dict[str, Any]]:
    """This project's rows (projects whose text matches were cut to the newest are added to `capped`)."""
    if view.project is None:
        return []
    rows = search.candidates(view.store.conn, view.own, filters, capped)
    for row in rows:
        row.update(origin=render.THIS)
    return rows


def _other_rows(view: View, filters: search.Filters, only: str | None = None,
                capped: set[str] | None = None) -> list[dict[str, Any]]:
    """Shared decisions of the referred projects (or of the one referred project `only`)."""
    scope = Scope(shared=(only,)) if only else view.others
    if not scope.shared:
        return []
    rows = search.candidates(view.store.conn, scope, filters, capped)
    for row in rows:
        row.update(origin=render.OTHER)
    return rows


def id_pool(view: View) -> list[str]:
    """Every decision id visible to this view (own decisions and the referred projects' shared ones)."""
    return ledger.decision_ids(view.store.conn, view.scope)


def to_items(view: View, rows: list[dict[str, Any]], full: bool = False) -> list[dict[str, Any]]:
    """Output items for rows, with short ids unique among everything this view can see."""
    forms = render.shorts(rows, id_pool(view))
    return [render.item(r, r["origin"], forms[r["id"]], full) for r in rows]


# ---------------------------------------------------------------- recall

def is_unfiltered(f: search.Filters) -> bool:
    """True when a recall asks for nothing in particular (it then lists the current project only)."""
    return not any((f.query, f.problem, f.topic, f.since, f.until, f.as_of)) and f.status == "accepted"


def recall_rows(view: View, f: search.Filters, project_ref: str | None,
                capped: set[str] | None = None) -> list[dict[str, Any]]:
    """Every row a recall matches, ranked best first (projects whose text matches were cut to the newest
    `f.recent` are added to `capped`)."""
    target = project_ref and visible_project(view, project_ref)
    if target and target["id"] != view.project_id:
        rows = _other_rows(view, f, target["id"], capped)
    elif target or is_unfiltered(f):
        rows = _own_rows(view, f, capped)
    else:
        rows = _own_rows(view, f, capped) + _other_rows(view, f, capped=capped)
    return rows_ranked(rows, f.topic)


def rows_ranked(rows: list[dict[str, Any]], topic: str | None) -> list[dict[str, Any]]:
    """Rows in recall order: this project's decisions first, each group by score."""
    from dmem import ranking  # pylint: disable=import-outside-toplevel  # keeps import light for hooks later
    ranked = ranking.rank(rows, topic, config.load()["ranking"], base.now())
    return sorted(ranked, key=lambda r: r["origin"] != render.THIS)


def candidate_rows(view: View, text: str | None, topic_keys: list[str],
                   problem: str | None = None) -> list[dict[str, Any]]:
    """Accepted rows this view can see that answer the same `problem` (exact, normalized), match `text` or sit
    under any of `topic_keys`, each once.

    A row found by text keeps its text score; a row found otherwise has a text score of 0.
    """
    found: dict[str, dict[str, Any]] = {}
    searches = [search.Filters(same_problem=problem)] if problem else []
    searches += [search.Filters(query=text)] if text else []
    searches += [search.Filters(topic=key) for key in topic_keys]
    for filters in searches:
        for row in _own_rows(view, filters) + _other_rows(view, filters):
            kept = found.get(row["id"])
            if kept is None or row["text_score"] > kept["text_score"]:
                found[row["id"]] = row
    return list(found.values())


def visible_project(view: View, ref: str) -> dict[str, Any]:
    """This project or a referred project usable on this run, named by its name, its name in the settings, or its
    id (or a unique end of it). No other project is ever looked up.

    Raises:
        ToolError: the name is not this project or a referred one, or the referred one cannot be used now.
    """
    candidates = [p for p in (view.project, *(registry.project(view.store.conn, pid) for pid in view.referred)) if p]
    by_setting = (view.names or {}).get(ref)
    for project in candidates:
        if ref in (project["name"], project["id"]) or project["id"] == by_setting:
            return project
    try:
        found = ids.resolve(ref, [p["id"] for p in candidates], kind="project")
    except ToolError as exc:
        raise ToolError(f"Project {ref} is not visible here: the command line sees only this project and the "
                        f"projects referred in [{workspace.SECTION}] of {workspace.FOLDER}/{workspace.FILE} that can "
                        f"be used now. To see every project, open the browser: dmem ui.") from exc
    return next(p for p in candidates if p["id"] == found)


def own_project(view: View, ref: str) -> dict[str, Any]:
    """This workspace's own project, named as `visible_project` accepts: a referred project can be read here but
    never changed (its settings and its ledger belong to its own workspace).

    Raises:
        ToolError: the name is not this project.
    """
    project = visible_project(view, ref)
    if project["id"] != view.project_id:
        raise ToolError(f"Project {project['name']} is referred here, so it can only be read from this workspace. "
                        "To change or restore it, run the command in its own folder, or open the browser: dmem ui.")
    return project


# ---------------------------------------------------------------- show and trace

def find(view: View, id_text: str) -> dict[str, Any]:
    """The row of one visible decision (own, or a referred project's shared one).

    Raises:
        ToolError: no visible decision has that id, or the id is ambiguous.
    """
    try:
        decision_id = ids.resolve(id_text, id_pool(view))
    except ToolError as exc:
        if str(exc).startswith("No decision"):
            raise ToolError(f"No decision with id {id_text} is visible here.") from exc
        raise
    own = ledger.decision(view.store.conn, view.project["id"], decision_id) if view.project else None
    if own is not None and view.project is not None:
        return {**own, "origin": render.THIS, "project_name": view.project["name"]}
    row = next(r for r in _other_rows(view, search.Filters(status=ALL_STATUSES)) if r["id"] == decision_id)
    return row


def card(view: View, row: dict[str, Any], history: bool = False) -> dict[str, Any]:
    """A full card: every field, links both ways, and for this project's decisions thread, source and actors."""
    (out,) = to_items(view, [row], full=True)
    out["links"] = links_of(view, row)
    if row["origin"] == render.THIS and view.project is not None:
        conn, pid = view.store.conn, view.project["id"]
        out["thread"] = ledger.context_name(conn, pid, row["context_id"])
        out["source"] = ledger.source(conn, pid, row["source_id"])
        out["actors"] = ledger.actors_of(conn, pid, row["id"])
        out["recorded_at"] = row["recorded_at"]
        if history:
            out["history"] = ledger.history(conn, pid, row["id"])
    return out


def links_of(view: View, row: dict[str, Any]) -> dict[str, list[str]]:
    """{kind: [ids]} for a row: every link of an own decision; for another project's, only links to decisions this
    view can also see."""
    found = ledger.links_of(view.store.conn, row["project_id"], row["id"])
    if row["origin"] == render.THIS:
        return found
    pool = set(id_pool(view))
    kept = {kind: [i for i in targets if i in pool] for kind, targets in found.items()}
    return {kind: targets for kind, targets in kept.items() if targets}


def chain(view: View, row: dict[str, Any], kind: str, depth: int) -> list[dict[str, Any]]:
    """Following one link kind from a row, up to `depth` steps: e.g. what it superseded, and what that superseded."""
    found: list[dict[str, Any]] = []
    current = row
    for _ in range(depth):
        targets = links_of(view, current).get(kind, [])
        if not targets:
            break
        current = find(view, targets[0])
        found.append(current)
    return found


def neighbours(view: View, row: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    """The visible decisions one link kind points at (one step)."""
    out = []
    for target in links_of(view, row).get(kind, []):
        try:
            out.append(find(view, target))
        except ToolError:
            continue                                   # a link into something not visible here is left out
    return out


def same_problem_elsewhere(view: View, row: dict[str, Any]) -> list[dict[str, Any]]:
    """Shared decisions of the referred projects that answer the same Problem (same normalized statement)."""
    found = _other_rows(view, search.Filters(status=ALL_STATUSES, same_problem=row["problem"]))
    return [r for r in found if r["id"] != row["id"] and r["project_id"] != row.get("project_id")]


def visible_with_topic(view: View, topic: str) -> list[dict[str, Any]]:
    """Every non-retracted visible decision about a topic or a topic below it, oldest first."""
    filters = search.Filters(topic=topic, status=ALL_STATUSES)
    rows = [r for r in _own_rows(view, filters) + _other_rows(view, filters) if r["status"] != "retracted"]
    return sorted(rows, key=lambda r: (r["decided_start"], r["id"]))


# ---------------------------------------------------------------- topics

def topic_counts(view: View, prefix: str | None = None) -> list[tuple[str, int]]:
    """(topic key, accepted decisions tagged with it) for every key this view can see, sorted by key; with
    `prefix`, only that key and keys below it."""
    return ledger.topic_counts(view.store.conn, view.scope, prefix)


# ---------------------------------------------------------------- export and status

def own_cards(view: View) -> list[dict[str, Any]]:
    """Every decision of the current project, any status, as full cards."""
    rows = _own_rows(view, search.Filters(status=ALL_STATUSES))
    return [{**card(view, r), "decided_start": r["decided_start"]} for r in rows]


def referred_cards(view: View) -> list[dict[str, Any]]:
    """The shared decisions of the referred projects visible here, as cards (what `export --all` adds)."""
    rows = _other_rows(view, search.Filters(status=ALL_STATUSES))
    return [{**card(view, r), "decided_start": r["decided_start"]} for r in rows]
