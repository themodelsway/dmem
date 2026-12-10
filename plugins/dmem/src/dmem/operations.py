"""The write path (design D3): resolve the project, append events in one transaction checked against the latest
committed state, then bring the commons projection in line.

Every function here answers for exactly one project and opens only that project's store, the commons and the
registry (`stores.open_for`). A change names its project by a folder inside it (the CLI) or by the project's id (the
owner's browser page); both take the same path from there.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dmem import base, caches, commons, config, events, ids, model, project_store, projects, registry, stores
from dmem.base import ToolError
from dmem.projects import GitRunner, Identity
from dmem.stores import Store, Stores

HUMAN = {"kind": "human", "name": "user"}
AGENT = {"kind": "agent", "name": "agent"}


def require_init() -> None:
    """Fail unless `dmem init` has created the data home.

    Raises:
        ToolError: there is no registry yet.
    """
    if not base.registry_path().exists():
        raise ToolError("decision-memory is not set up yet. Run `dmem init` first.")


def init_home() -> bool:
    """Create the data home, the registry, the commons and the default settings; False when they already existed."""
    existed = base.registry_path().exists()
    registry_store, commons_store = stores.open_shared(create=True)
    registry_store.close()
    commons_store.close()
    base.backups_dir().mkdir(parents=True, exist_ok=True)
    base.projects_dir().mkdir(parents=True, exist_ok=True)
    config.write_default()
    return not existed


# ---------------------------------------------------------------- project resolution

def find_project(registry_store: Store, identity: Identity) -> str | None:
    """The id of the registered project for this identity, or None (reads only)."""
    known = registry.projects(registry_store.conn)
    return projects.match(identity, known, registry.by_path(registry_store.conn, identity.folder))


def ensure_project(registry_store: Store, identity: Identity) -> str:
    """The project id for this identity, registering the project, a new folder or a new remote when needed."""
    with registry_store.transaction(write=True) as conn:
        project_id = find_project(registry_store, identity)
        apply = stores.applier("registry")
        if project_id is None:
            project_id = ids.new_id("P")
            events.append(conn, "project.seen", project_id, {
                "id": project_id, "name": identity.name, "roots": identity.roots, "remote": identity.remote,
                "strength": identity.strength, "path": identity.folder}, apply)
            return project_id
        project = registry.project(conn, project_id) or {}
        if identity.remote and not project.get("remote"):
            events.append(conn, "project.updated", project_id, {"id": project_id, "field": "remote",
                                                                "value": identity.remote}, apply)
        seen = {p["path"]: p for p in registry.paths(conn, project_id)}
        today = base.now_text()[:10]
        if identity.folder not in seen or seen[identity.folder]["last_seen"][:10] < today:
            events.append(conn, "project.path", project_id, {"id": project_id, "path": identity.folder}, apply)
    return project_id


@dataclass
class Session:
    """An open write session for one project."""

    stores: Stores
    project: dict[str, Any]
    identity: Identity | None    # None when the project was named by its id rather than found from a folder

    @property
    def own(self) -> Store:
        """The project's own store (always present in a write session)."""
        assert self.stores.own is not None
        return self.stores.own


@contextmanager
def writing(cwd: Path, git: GitRunner = projects.run_git) -> Iterator[Session]:
    """A write session for the project of `cwd`: registered and its store created when needed, commons caught up."""
    require_init()
    identity = projects.resolve(cwd, git)
    registry_store, commons_store = stores.open_shared()
    try:
        project_id = ensure_project(registry_store, identity)
    finally:
        registry_store.close()
        commons_store.close()
    with stores.open_for(project_id, create_own=True) as opened:
        project = registry.project(opened.registry.conn, project_id)
        assert project is not None
        session = Session(opened, project, identity)
        commons.reconcile(session.own, opened.commons, opened.registry, project)
        yield session
        _refresh_caches(session)


@contextmanager
def writing_project(project_id: str) -> Iterator[Session]:
    """A write session for a registered project named by its id (owner use): its store, the commons, the registry.

    Raises:
        ToolError: no project has that id, or it has no decisions yet.
    """
    require_init()
    with stores.open_for(project_id) as opened:
        project = registry.project(opened.registry.conn, project_id)
        if project is None or opened.own is None:
            raise ToolError(f"No project with id {project_id} has decisions.")
        session = Session(opened, project, None)
        commons.reconcile(session.own, opened.commons, opened.registry, project)
        yield session
        _refresh_caches(session)


def _refresh_caches(session: Session) -> None:
    """After a write session: rewrite the hook caches from the stores it has open (the project, commons, registry)."""
    current = registry.project(session.stores.registry.conn, session.project["id"]) or session.project
    caches.refresh(session.stores.registry.conn, session.own.conn, current)


Place = Path | str
"""Where a change happens: a folder inside the project (Path) or the project's id (str)."""


def _session(place: Place, git: GitRunner) -> AbstractContextManager[Session]:
    """The write session for a place: by folder for the CLI, by project id for the owner's page."""
    return writing(place, git) if isinstance(place, Path) else writing_project(place)


def _project_changes(session: Session) -> None:
    """After a commit: catch the commons up with every event not yet projected, this session's included."""
    commons.reconcile(session.own, session.stores.commons, session.stores.registry, session.project)


# ---------------------------------------------------------------- record

def resolve_own(conn: Any, text: str) -> str:
    """The full id of one of this project's decisions named by `text`.

    Raises:
        ToolError: no decision of this project has that id (links and edits stay within one project).
    """
    try:
        return ids.resolve(text, project_store.decision_ids(conn))
    except ToolError as exc:
        if str(exc).startswith("No decision"):
            raise ToolError(f"No decision with id {text} in this project (links and changes stay within one "
                            "project).") from exc
        raise


def _actor_id(actor: dict[str, Any]) -> str:
    key = "|".join([actor["kind"], actor["name"], actor.get("model", "")])
    return "A-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16].upper()


def _actors(draft: model.Draft) -> list[dict[str, Any]]:
    """The actors with their roles: the user decides or approves; an agent decides, or proposes what the user approved."""
    given = [dict(a) for a in draft["actors"]]
    by, approved = draft["decided_by"], draft["approved_by"]
    if (by == "user" or approved) and not any(a["kind"] == "human" for a in given):
        given.append(dict(HUMAN))
    if by.startswith("agent") and not any(a["kind"] == "agent" for a in given):
        given.append({**AGENT, **({"model": by.split("/", 1)[1]} if "/" in by else {})})
    human_role = "decided" if by == "user" else "approved" if approved else "took part"
    agent_role = "proposed" if approved else "decided" if by.startswith("agent") else "took part"
    return [{**a, "id": _actor_id(a), "role": human_role if a["kind"] == "human" else agent_role} for a in given]


def _problem(conn: Any, draft: model.Draft) -> dict[str, str]:
    """The Problem this draft answers: the one it names, an existing one with the same statement, or a new one."""
    if draft["problem_id"]:
        if not project_store.problem_exists(conn, draft["problem_id"]):
            raise ToolError(f"No problem with id {draft['problem_id']} in this project.")
        return {"id": draft["problem_id"], "statement": draft["problem"]}
    return {"id": project_store.find_problem(conn, draft["problem"]) or ids.new_id("PB"), "statement": draft["problem"]}


def _check_link(conn: Any, wanted: model.Link) -> dict[str, str]:
    """The link with its target resolved to a live decision of this project."""
    target = resolve_own(conn, wanted["to"])
    row = project_store.decision(conn, target)
    if row and row["status"] == "retracted":
        raise ToolError(f"{target} was retracted; it cannot be linked.")
    return {"kind": wanted["kind"], "to": target}


def recorded_data(conn: Any, draft: model.Draft, identity: Identity, review: str = "confirmed") -> dict[str, Any]:
    """The `decision.recorded` event data for a draft, every id resolved against the committed state."""
    decision_id = ids.new_id("D")
    thread = projects.thread_name(identity, draft["thread"])
    source = {"id": ids.new_id("S"), **draft["source"]}
    decision = {k: draft[k] for k in ("title", "decision", "why", "context", "consequences", "rejected", "scope",
                                      "decided_by", "approved_by")}
    return {
        "decision": {**decision, "id": decision_id, "review": review, "when": draft["when"]},
        "problem": _problem(conn, draft),
        "context": {"id": project_store.find_context(conn, thread) or ids.new_id("C"), "name": thread},
        "topics": draft["topics"], "actors": _actors(draft), "source": source,
        "links": [_check_link(conn, link) for link in draft["links"]],
    }


BeforeRecord = Callable[[Store, list[model.Draft]], list[model.Draft]]
"""Runs inside the record transaction before anything is stored: returns the drafts to store, and may write
the project's meta (harvest uses it to drop repeats and mark windows done in the same transaction)."""


def record(cwd: Path, raw: Any, git: GitRunner = projects.run_git, review: str = "confirmed",
           before: BeforeRecord | None = None, allow_empty: bool = False) -> list[dict[str, str]]:
    """Validate and store one draft or a list of drafts (all or nothing); return [{id, title}] in order.

    Harvested drafts are stored with `review="unreviewed"`; everything else is confirmed. With `allow_empty`, an
    empty list is accepted (the transaction then only runs `before`).

    Raises:
        ToolError: any draft is invalid (every problem is listed), or a link target is not usable.
    """
    drafts, problems = ([], []) if allow_empty and raw == [] else model.validate_batch(raw)
    if problems:
        raise ToolError("\n".join(problems))
    with writing(cwd, git) as session:
        apply = stores.applier("project")
        stored: list[events.Event] = []
        identity = session.identity
        assert identity is not None
        with session.own.transaction(write=True) as conn:
            for draft in before(session.own, drafts) if before else drafts:
                data = recorded_data(conn, draft, identity, review)
                stored.append(events.append(conn, "decision.recorded", data["decision"]["id"], data, apply))
        _project_changes(session)
    return [{"id": e["data"]["decision"]["id"], "title": e["data"]["decision"]["title"],
             "project": session.project["name"]} for e in stored]


# ---------------------------------------------------------------- edit, deprecate, retract

class Conflict(ToolError):
    """The decision changed after the version a change was made on (design D6)."""

    def __init__(self, decision_id: str) -> None:
        super().__init__(f"{decision_id} changed since it was opened; nothing was changed. Reload it and try again.")
        self.decision_id = decision_id


Build = Callable[[Any, dict[str, Any]], dict[str, Any] | None]
"""Makes a change event's data from the committed row; None means there is nothing to change."""


WITHDRAWING = frozenset({"decision.edited", "decision.retracted"})
"""Changes that can take a decision out of the commons or change what it shows there."""


def _change(place: Place, id_text: str, kind: str, build: Build, git: GitRunner,
            version: str | None = None) -> tuple[dict[str, Any], bool]:
    """Append one change event to a decision (built from the current row), then project it.

    A withdrawing change removes the decision's commons entry before it commits, so an interruption leaves the
    entry missing (restored by the next command) and never stale for other projects.

    Returns the decision afterwards and whether an event was stored.

    Raises:
        Conflict: `version` is given and the decision has changed since that version.
    """
    with _session(place, git) as session:
        with session.own.transaction(write=True) as conn:
            decision_id = resolve_own(conn, id_text)
            if version is not None and version != project_store.version(conn, decision_id):
                raise Conflict(decision_id)
            row = project_store.decision(conn, decision_id)
            assert row is not None
            data = build(conn, row)
            if data is not None and kind in WITHDRAWING:
                commons.remove_decisions(session.stores.commons, [decision_id])
            event = None if data is None else events.append(conn, kind, decision_id, data, stores.applier("project"))
        if event is not None:
            _project_changes(session)
        return project_store.decision(session.own.conn, decision_id) or {}, event is not None


def edit(place: Place, id_text: str, field: str, value: str, git: GitRunner = projects.run_git,
         version: str | None = None) -> dict[str, Any]:
    """Change one editable field (checked against its limits); the earlier value stays in the history.

    Raises:
        ToolError: the field cannot be edited, the value breaks a limit, or the decision is not in this project.
    """
    try:
        new = model.edit_value(field, value)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc

    def build(conn: Any, row: dict[str, Any]) -> dict[str, Any]:
        old = row["topics"] if field == "topics" else row[field]
        if old == new:
            raise ToolError(f"{field} already has that value; nothing was changed.")
        data = {"id": row["id"], "field": field, "old": old, "new": new}
        if field == "problem":
            data["problem"] = {"id": project_store.find_problem(conn, new) or ids.new_id("PB"), "statement": new}
        return data
    return _change(place, id_text, "decision.edited", build, git, version)[0]


def deprecate(place: Place, id_text: str, note: str | None, at: str | None,
              git: GitRunner = projects.run_git, version: str | None = None) -> dict[str, Any]:
    """Mark an accepted decision as no longer applying, closing its validity at `at` (default now).

    Raises:
        ToolError: the note is too long, the date is invalid, or the decision is not accepted.
    """
    try:
        clean_note = model.note_value(note)
        until = model.parse_when(at)["start"] if at else base.now_text()
    except ValueError as exc:
        raise ToolError(str(exc)) from exc

    def build(_conn: Any, row: dict[str, Any]) -> dict[str, Any]:
        if row["status"] != "accepted":
            raise ToolError(f"{row['id']} is {row['status']}; only an accepted decision can be deprecated.")
        return {"id": row["id"], "until": until, "note": clean_note}
    return _change(place, id_text, "decision.deprecated", build, git, version)[0]


def confirm(place: Place, id_text: str, git: GitRunner = projects.run_git,
            version: str | None = None) -> tuple[dict[str, Any], bool]:
    """Mark an unreviewed decision as reviewed; (the decision, whether it changed).

    Raises:
        ToolError: the decision is not in this project.
        Conflict: `version` is given and the decision has changed since that version.
    """
    return confirm_all(place, [id_text], git, None if version is None else {id_text: version})[0]


def confirm_all(place: Place, ids_text: list[str], git: GitRunner = projects.run_git,
                versions: dict[str, str] | None = None) -> list[tuple[dict[str, Any], bool]]:
    """Mark several unreviewed decisions as reviewed, all or nothing: every id is resolved before anything is
    written, and the confirmations are one transaction. Returns (decision, whether it changed) per id, in order.

    Raises:
        ToolError: any id is not a decision of this project (every unknown id is listed; nothing is changed).
        Conflict: a version in `versions` (by id as given) no longer matches its decision; nothing is changed.
    """
    with _session(place, git) as session:
        with session.own.transaction(write=True) as conn:
            resolved, problems = [], []
            for text in dict.fromkeys(ids_text):
                try:
                    resolved.append(resolve_own(conn, text))
                except ToolError as exc:
                    problems.append(str(exc))
            if problems:
                raise ToolError("\n".join(problems) + "\nNothing was confirmed.")
            for text, decision_id in zip(dict.fromkeys(ids_text), resolved, strict=True):
                if versions and text in versions and versions[text] != project_store.version(conn, decision_id):
                    raise Conflict(decision_id)
            changed = {}
            for decision_id in dict.fromkeys(resolved):
                row = project_store.decision(conn, decision_id)
                changed[decision_id] = bool(row) and row["review"] != "confirmed"
                if changed[decision_id]:
                    events.append(conn, "decision.confirmed", decision_id, {"id": decision_id}, stores.applier("project"))
        if any(changed.values()):
            _project_changes(session)
        return [(project_store.decision(session.own.conn, d) or {}, changed[d]) for d in dict.fromkeys(resolved)]


def retract(place: Place, id_text: str, git: GitRunner = projects.run_git,
            version: str | None = None) -> dict[str, Any]:
    """Mark a decision as recorded in error (it is hidden, never deleted).

    Raises:
        ToolError: it is already retracted or not in this project.
    """
    def build(_conn: Any, row: dict[str, Any]) -> dict[str, Any]:
        if row["status"] == "retracted":
            raise ToolError(f"{row['id']} is already retracted.")
        return {"id": row["id"]}
    return _change(place, id_text, "decision.retracted", build, git, version)[0]


def link(place: Place, id_text: str, kind: str, other_text: str, git: GitRunner = projects.run_git,
         version: str | None = None) -> tuple[dict[str, Any], bool]:
    """Link two recorded decisions of one project; a supersede closes the other at this decision's time.

    Returns the linking decision afterwards and whether the link is new (an existing link changes nothing).

    Raises:
        ToolError: an unknown kind, a decision of another project, a retracted one, or a link to itself.
    """
    if kind not in model.LINK_KINDS:
        raise ToolError(f"a link kind must be one of {', '.join(model.LINK_KINDS)}")

    def build(conn: Any, row: dict[str, Any]) -> dict[str, Any] | None:
        if row["status"] == "retracted":
            raise ToolError(f"{row['id']} was retracted; it cannot be linked.")
        target = _check_link(conn, {"kind": kind, "to": other_text})["to"]
        if target == row["id"]:
            raise ToolError("A decision cannot link to itself.")
        if target in project_store.links_of(conn, row["id"]).get(kind, []):
            return None
        return {"from": row["id"], "kind": kind, "to": target, "at": row["decided_start"]}
    return _change(place, id_text, "decision.linked", build, git, version)


# ---------------------------------------------------------------- owner commands

def project_by_ref(registry_store: Store, ref: str) -> dict[str, Any]:
    """The registered project named by an id (or a unique suffix of one) or a name.

    Raises:
        ToolError: no project, or several projects, have that name (they are listed with their ids).
    """
    known = registry.projects(registry_store.conn)
    named = [p for p in known if p["name"] == ref]
    if len(named) > 1:
        listed = "; ".join(f"{p['id']} ({_current_path(registry_store, p['id'])})" for p in named)
        raise ToolError(f"Several projects are named {ref}: {listed}. Use the id.")
    if named:
        return named[0]
    project_id = ids.resolve(ref, [p["id"] for p in known], kind="project")
    return next(p for p in known if p["id"] == project_id)


def _current_path(registry_store: Store, project_id: str) -> str:
    paths = registry.paths(registry_store.conn, project_id)
    return base.hide_home(paths[0]["path"]) if paths else "no path"


def set_sharing(ref: str, value: str) -> dict[str, Any]:
    """Owner command: turn a project's sharing to `tech` or `none` and update the commons to match.

    Raises:
        ToolError: the value is not tech or none, or the project is unknown.
    """
    if value not in registry.SHARING:
        raise ToolError(f"sharing must be one of {', '.join(registry.SHARING)}")
    require_init()
    registry_store, commons_store = stores.open_shared()
    try:
        project = project_by_ref(registry_store, ref)
        if project["sharing"] != value:
            with registry_store.transaction(write=True) as conn:
                events.append(conn, "project.updated", project["id"], {"id": project["id"], "field": "sharing",
                                                                         "value": value}, stores.applier("registry"))
            project = {**project, "sharing": value}
        if value == "none":
            commons.remove_project(commons_store, project["id"])
        elif base.project_store_path(project["id"]).exists():
            own = stores.open_store(base.project_store_path(project["id"]), "project")
            try:
                commons.project_all(own, commons_store, registry_store, project)
            finally:
                own.close()
        caches.refresh(registry_store.conn, None, None)
        return project
    finally:
        registry_store.close()
        commons_store.close()


def rebuild_all() -> int:
    """Owner command: rebuild every project store's derived tables from its events, then recreate the commons.

    Returns how many commons entries there are afterwards.
    """
    require_init()

    def each(_project_id: str, store: Store) -> None:
        with store.transaction(write=True):
            stores.rebuild_derived(store)

    stores.open_all_projects(each)
    caches.clear()
    registry_store, commons_store = stores.open_shared()
    try:
        by_id = {p["id"]: p for p in registry.projects(registry_store.conn)}
        return commons.rebuild_all(commons_store, registry_store, by_id)
    finally:
        registry_store.close()
        commons_store.close()


def rebuild_one(cwd: Path, git: GitRunner = projects.run_git) -> int:
    """Rebuild this project's derived tables from its events and refresh its part of the commons; return events."""
    with writing(cwd, git) as session:
        with session.own.transaction(write=True):
            count = stores.rebuild_derived(session.own)
        commons.project_all(session.own, session.stores.commons, session.stores.registry, session.project)
        return count
