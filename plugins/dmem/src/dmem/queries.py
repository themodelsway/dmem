"""The read path: what the current project can see, ranked and shaped for output.

A read opens only the current project's store (when it has one), the commons and the registry. Items from other
projects always come from the commons, so they are always shareable tech decisions, and only from the projects this
workspace refers to (`dmem.workspace`) that pass the checks on this run: the folder is still theirs, they share, and
the folder can be opened from this session. Commons entries of every other project are never selected, and links
between entries are shown only when both ends are visible.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dmem import base, caches, commons, config, ids, operations, project_store, projects, registry, render, search, stores
from dmem import workspace
from dmem.base import ToolError
from dmem.projects import GitRunner
from dmem.stores import Stores


@dataclass
class View:
    """The stores a read may use and the project it answers for (None outside any known project)."""

    stores: Stores
    project: dict[str, Any] | None
    hidden: frozenset[str] = frozenset()   # projects whose commons entries this view never shows
    skipped: tuple[workspace.Referred, ...] = ()   # referred projects left out on this run, with the reason

    @property
    def project_id(self) -> str | None:
        """The current project's id, or None."""
        return self.project["id"] if self.project else None


@contextmanager
def reading(cwd: Path, git: GitRunner = projects.run_git, refer: list[str] | None = None) -> Iterator[View]:
    """A read session for the project of `cwd` (no project is registered or created by a read).

    Other projects are visible only when this workspace refers to them and they pass the checks on this run; with
    `refer`, only those names (none for `[]`).

    Raises:
        ToolError: a name in `refer` is not referred, or cannot be used on this run.
    """
    operations.require_init()
    identity = projects.resolve(cwd, git)
    registry_store, commons_store = stores.open_shared()
    try:
        project_id = operations.find_project(registry_store, identity)
        project = registry.project(registry_store.conn, project_id) if project_id else None
    finally:
        registry_store.close()
        commons_store.close()
    if project_id and not base.project_store_path(project_id).exists():
        raise stores.StoreError(f"The store of project {project['name'] if project else project_id} is missing; "
                                "restore it with `dmem restore`.")
    with stores.open_for(project_id) as opened:
        if opened.own is not None and project is not None:
            _catch_up(opened, project)
        found = workspace.checked(opened.registry.conn, identity.folder, project_id)
        shown = workspace.visible(found, refer)
        skipped = tuple(r for r in found if r.reason is not None and (refer is None or r.name in refer))
        yield View(opened, project, _hidden(opened, shown), skipped)
        caches.refresh(opened.registry.conn, opened.own.conn if opened.own else None, project)


def _catch_up(opened: Stores, project: dict[str, Any]) -> None:
    """Catch this project's commons projection up, but only when no other session holds a lock (readers never
    wait); when one does, the next command in this project catches up instead."""
    assert opened.own is not None
    try:
        with opened.own.no_wait(), opened.commons.no_wait():
            commons.reconcile(opened.own, opened.commons, opened.registry, project)
    except stores.StoreBusy:
        pass                                      # the next command in this project catches up instead


def _hidden(opened: Stores, shown: frozenset[str]) -> frozenset[str]:
    """The projects whose commons entries a view never shows: every project but the referred ones in `shown` (its
    own included, which is read from its store)."""
    known = {p["id"] for p in registry.projects(opened.registry.conn)}
    known |= {r[0] for r in opened.commons.conn.execute("SELECT DISTINCT project_id FROM entries")}
    return frozenset(known - shown)


# ---------------------------------------------------------------- rows

def _own_rows(view: View, filters: search.Filters) -> list[dict[str, Any]]:
    if view.stores.own is None or view.project is None:
        return []
    rows = search.candidates(view.stores.own.conn, "project", filters)
    for row in rows:
        row.update(origin=render.THIS, project_name=view.project["name"], project_id=view.project["id"])
    return rows


def _commons_rows(view: View, filters: search.Filters) -> list[dict[str, Any]]:
    filters.exclude_projects = tuple(sorted(view.hidden))
    rows = search.candidates(view.stores.commons.conn, "commons", filters)
    for row in rows:
        row.update(origin=render.OTHER, scope="tech")
    return rows


def id_pool(view: View) -> list[str]:
    """Every decision id visible to this view (own decisions and other projects' commons entries)."""
    own = project_store.decision_ids(view.stores.own.conn) if view.stores.own else []
    others = [r[0] for r in view.stores.commons.conn.execute("SELECT id, project_id FROM entries")
              if r[1] not in view.hidden]
    return own + others


def to_items(view: View, rows: list[dict[str, Any]], full: bool = False) -> list[dict[str, Any]]:
    """Output items for rows, with short ids unique among everything this view can see."""
    forms = render.shorts(rows, id_pool(view))
    return [render.item(r, r["origin"], forms[r["id"]], full) for r in rows]


# ---------------------------------------------------------------- recall

def is_unfiltered(f: search.Filters) -> bool:
    """True when a recall asks for nothing in particular (it then lists the current project only)."""
    return not any((f.query, f.problem, f.topic, f.since, f.until, f.as_of)) and f.status == "accepted"


def recall_rows(view: View, f: search.Filters, project_ref: str | None) -> list[dict[str, Any]]:
    """Every row a recall matches, ranked best first."""
    target = operations.project_by_ref(view.stores.registry, project_ref) if project_ref else None
    if target is not None and target["id"] != view.project_id and target["id"] in view.hidden:
        raise ToolError(f"Project {target['name']} is not visible here: this workspace does not refer to it, or it "
                        f"cannot be referred now (see [{workspace.SECTION}] in {workspace.FOLDER}/{workspace.FILE}).")
    if target is not None and target["id"] != view.project_id:
        f.project_id = target["id"]
        rows = _commons_rows(view, f)
    elif target is not None or is_unfiltered(f):
        rows = _own_rows(view, f)
    else:
        rows = _own_rows(view, f) + _commons_rows(view, f)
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
        for row in _own_rows(view, filters) + _commons_rows(view, filters):
            kept = found.get(row["id"])
            if kept is None or row["text_score"] > kept["text_score"]:
                found[row["id"]] = row
    return list(found.values())


# ---------------------------------------------------------------- show and trace

def find(view: View, id_text: str) -> dict[str, Any]:
    """The row of one visible decision (own or commons).

    Raises:
        ToolError: no visible decision has that id, or the id is ambiguous.
    """
    try:
        decision_id = ids.resolve(id_text, id_pool(view))
    except ToolError as exc:
        if str(exc).startswith("No decision"):
            raise ToolError(f"No decision with id {id_text} is visible here.") from exc
        raise
    own = project_store.decision(view.stores.own.conn, decision_id) if view.stores.own else None
    if own is not None and view.project is not None:
        return {**own, "origin": render.THIS, "project_name": view.project["name"], "project_id": view.project["id"]}
    filters = search.Filters(status="any", exclude_projects=tuple(sorted(view.hidden)))
    row = next(r for r in search.candidates(view.stores.commons.conn, "commons", filters) if r["id"] == decision_id)
    return {**row, "origin": render.OTHER, "scope": "tech"}


def card(view: View, row: dict[str, Any], history: bool = False) -> dict[str, Any]:
    """A full card: every field, links both ways, and for this project's decisions thread, source and actors."""
    (out,) = to_items(view, [row], full=True)
    out["links"] = links_of(view, row)
    if row["origin"] == render.THIS and view.stores.own is not None:
        conn = view.stores.own.conn
        out["thread"] = project_store.context_name(conn, row["context_id"])
        out["source"] = project_store.source(conn, row["source_id"])
        out["actors"] = project_store.actors_of(conn, row["id"])
        out["recorded_at"] = row["recorded_at"]
        if history:
            out["history"] = project_store.history(conn, row["id"])
    return out


def links_of(view: View, row: dict[str, Any]) -> dict[str, list[str]]:
    """{kind: [ids]} for a row: from the project store for own decisions, from the commons for others."""
    if row["origin"] == render.THIS and view.stores.own is not None:
        return project_store.links_of(view.stores.own.conn, row["id"])
    conn = view.stores.commons.conn
    out: dict[str, list[str]] = {}
    for kind, to_id, project_id in conn.execute("""SELECT l.kind, l.to_id, e.project_id FROM entry_links l
            JOIN entries e ON e.id = l.to_id WHERE l.from_id = ? ORDER BY l.to_id""", (row["id"],)):
        if project_id not in view.hidden:
            out.setdefault(kind, []).append(to_id)
    for kind, from_id, project_id in conn.execute("""SELECT l.kind, l.from_id, e.project_id FROM entry_links l
            JOIN entries e ON e.id = l.from_id WHERE l.to_id = ? ORDER BY l.from_id""", (row["id"],)):
        if project_id not in view.hidden:
            out.setdefault(project_store.LINK_BACK[kind], []).append(from_id)
    return out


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
    """Commons entries of other projects that answer the same (shared) Problem."""
    filters = search.Filters(status="any", exclude_projects=tuple(sorted(view.hidden)))
    problem = commons.shared_problem_id(row["problem"])
    return [{**r, "origin": render.OTHER, "scope": "tech"} for r in search.candidates(view.stores.commons.conn,
                                                                                      "commons", filters)
            if r["shared_problem_id"] == problem and r["id"] != row["id"] and r["project_id"] != row.get("project_id")]


def visible_with_topic(view: View, topic: str) -> list[dict[str, Any]]:
    """Every non-retracted visible decision about a topic or a topic below it, oldest first."""
    rows = [r for r in _own_rows(view, search.Filters(topic=topic, status="any")) +
            _commons_rows(view, search.Filters(topic=topic, status="any")) if r["status"] != "retracted"]
    return sorted(rows, key=lambda r: (r["decided_start"], r["id"]))


# ---------------------------------------------------------------- topics

def topic_counts(view: View, prefix: str | None = None) -> list[tuple[str, int]]:
    """(topic key, accepted decisions tagged with it) for every key this view can see, sorted by key.

    Own decisions come from the project store and other projects' from the commons, without hidden projects.
    With `prefix`, only that key and keys below it.
    """
    counts: dict[str, int] = {}
    sources = [(view.stores.commons.conn, """SELECT et.topic_key, e.project_id FROM entry_topics et
               JOIN entries e ON e.id = et.entry_id WHERE e.status = 'accepted'""")]
    if view.stores.own is not None:
        sources.append((view.stores.own.conn, """SELECT dt.topic_key, NULL FROM decision_topics dt
               JOIN decisions d ON d.id = dt.decision_id WHERE d.status = 'accepted'"""))
    for conn, sql in sources:
        for key, project_id in conn.execute(sql):
            if project_id not in view.hidden and (prefix is None or key == prefix or key.startswith(prefix + "/")):
                counts[key] = counts.get(key, 0) + 1
    return sorted(counts.items())


# ---------------------------------------------------------------- export and status

def own_cards(view: View) -> list[dict[str, Any]]:
    """Every decision of the current project, any status, as full cards."""
    if view.stores.own is None or view.project is None:
        return []
    rows = _own_rows(view, search.Filters(status="any"))
    return [{**card(view, r), "decided_start": r["decided_start"]} for r in rows]


def all_cards() -> list[dict[str, Any]]:
    """Owner export: every decision of every project, any status (opens every project store)."""
    registry_store, commons_store = stores.open_shared()
    try:
        names = {p["id"]: p["name"] for p in registry.projects(registry_store.conn)}
    finally:
        registry_store.close()
        commons_store.close()
    out: list[dict[str, Any]] = []

    def each(project_id: str, store: stores.Store) -> None:
        rows = search.candidates(store.conn, "project", search.Filters(status="any"))
        forms = ids.short_forms([r["id"] for r in rows])
        for row in rows:
            row.update(project_name=names.get(project_id, project_id))
            item = render.item(row, render.THIS, forms[row["id"]], card=True)
            item.update(project=names.get(project_id, project_id), decided_start=row["decided_start"],
                        links=project_store.links_of(store.conn, row["id"]))
            out.append(item)

    stores.open_all_projects(each)
    return out
