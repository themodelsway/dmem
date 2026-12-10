"""The write path (design D3): find the workspace's project, then append events in one transaction checked against
the latest committed state.

A change names its project by a folder inside its workspace (the CLI) or by the project's id (the owner's browser
page); both take the same path from there. A folder is never bound to a project here: only `dmem init`, `dmem
project link` and the browser bind folders (`dmem.binding`), so a command in a folder that is not set up changes
nothing and says how to set it up.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dmem import base, caches, config, events, ids, ledger, model, projects, registry, stores
from dmem.base import ToolError
from dmem.projects import Place
from dmem.stores import Store

HUMAN = {"kind": "human", "name": "user"}
AGENT = {"kind": "agent", "name": "agent"}
NOT_SET_UP = ("This folder is not set up for decision-memory. Run `dmem init` here (or `dmem project link FOLDER` "
              "to use the project of another folder).")


def require_init() -> None:
    """Fail unless `dmem init` has created the database.

    Raises:
        ToolError: there is no database yet (or only the earlier layout, which `dmem init` moves).
    """
    if base.db_path().exists():
        return
    if base.legacy_registry_path().exists():
        raise ToolError("decision-memory's data is still in the earlier layout (one file per project). Run `dmem "
                        "init` once to move it into one file.")
    raise ToolError("decision-memory is not set up yet. Run `dmem init` first.")


def init_home() -> tuple[bool, int]:
    """Create the data home, the database and the default settings, moving data of the earlier layout into it.

    Returns (whether the database is new, how many projects were moved from the earlier layout).
    """
    from dmem import migrate  # pylint: disable=import-outside-toplevel  # only init ever needs it
    existed = base.db_path().exists()
    moved = 0 if existed or not base.legacy_registry_path().exists() else migrate.move_legacy()
    with stores.opened(create=True):
        pass
    base.backups_dir().mkdir(parents=True, exist_ok=True)
    config.write_default()
    base.secure_home()
    return not existed, moved


# ---------------------------------------------------------------- sessions

@dataclass
class Session:
    """An open write session for one project."""

    store: Store
    project: dict[str, Any]
    place: Place | None    # None when the project was named by its id rather than found from a folder

    @property
    def project_id(self) -> str:
        """The session's project id."""
        return str(self.project["id"])


def project_here(store: Store, cwd: Path) -> tuple[Place, dict[str, Any] | None]:
    """(the workspace of `cwd`, the project bound to it or None); reads only."""
    place = projects.locate(cwd)
    project_id = projects.project_of(store.conn, place)
    return place, registry.project(store.conn, project_id) if project_id else None


@contextmanager
def writing(cwd: Path) -> Iterator[Session]:
    """A write session for the project of the workspace of `cwd`.

    Raises:
        ToolError: the workspace is not bound to a project (`dmem init` binds it).
    """
    require_init()
    with stores.opened() as store:
        place, project = project_here(store, cwd)
        if project is None:
            raise ToolError(NOT_SET_UP)
        session = Session(store, project, place)
        yield session
        _refresh_caches(session)


@contextmanager
def writing_project(project_id: str) -> Iterator[Session]:
    """A write session for a project named by its id (the owner's browser page).

    Raises:
        ToolError: no project has that id.
    """
    require_init()
    with stores.opened() as store:
        project = registry.project(store.conn, project_id)
        if project is None:
            raise ToolError(f"No project with id {project_id}.")
        session = Session(store, project, None)
        yield session
        _refresh_caches(session)


def _refresh_caches(session: Session) -> None:
    """After a write session: rewrite the hook caches (the bindings and this project's brief)."""
    current = registry.project(session.store.conn, session.project_id) or session.project
    caches.refresh(session.store.conn, current)


Where = Path | str
"""Where a change happens: a folder inside the project's workspace (Path) or the project's id (str)."""


def _session(place: Where) -> AbstractContextManager[Session]:
    """The write session for a place: by folder for the CLI, by project id for the owner's page."""
    return writing(place) if isinstance(place, Path) else writing_project(place)


# ---------------------------------------------------------------- record

def resolve_own(conn: Any, project_id: str, text: str) -> str:
    """The full id of one of this project's decisions named by `text`.

    Raises:
        ToolError: no decision of this project has that id (links and edits stay within one project).
    """
    try:
        return ids.resolve(text, ledger.decision_ids(conn, ledger.Scope(own=(project_id,))))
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


def _problem(conn: Any, project_id: str, draft: model.Draft) -> dict[str, str]:
    """The Problem this draft answers: the one it names, an existing one with the same statement, or a new one."""
    if draft["problem_id"]:
        if not ledger.problem_exists(conn, project_id, draft["problem_id"]):
            raise ToolError(f"No problem with id {draft['problem_id']} in this project.")
        return {"id": draft["problem_id"], "statement": draft["problem"]}
    return {"id": ledger.find_problem(conn, project_id, draft["problem"]) or ids.new_id("PB"),
            "statement": draft["problem"]}


def _check_link(conn: Any, project_id: str, wanted: model.Link) -> dict[str, str]:
    """The link with its target resolved to a live decision of this project."""
    target = resolve_own(conn, project_id, wanted["to"])
    row = ledger.decision(conn, project_id, target)
    if row and row["status"] == "retracted":
        raise ToolError(f"{target} was retracted; it cannot be linked.")
    return {"kind": wanted["kind"], "to": target}


def recorded_data(conn: Any, project_id: str, draft: model.Draft, place: Place | None,
                  review: str = "confirmed") -> dict[str, Any]:
    """The `decision.recorded` event data for a draft, every id resolved against the committed state."""
    decision_id = ids.new_id("D")
    thread = projects.thread_name(place, draft["thread"])
    source = {"id": ids.new_id("S"), **draft["source"]}
    decision = {k: draft[k] for k in ("title", "decision", "why", "context", "consequences", "rejected", "scope",
                                      "decided_by", "approved_by")}
    return {
        "decision": {**decision, "id": decision_id, "review": review, "when": draft["when"]},
        "problem": _problem(conn, project_id, draft),
        "context": {"id": ledger.find_context(conn, project_id, thread) or ids.new_id("C"), "name": thread},
        "topics": draft["topics"], "actors": _actors(draft), "source": source,
        "links": [_check_link(conn, project_id, link) for link in draft["links"]],
    }


BeforeRecord = Callable[[Store, str, list[model.Draft]], list[model.Draft]]
"""Runs inside the record transaction before anything is stored: returns the drafts to store, and may write
the project's meta (harvest uses it to drop repeats and mark windows done in the same transaction)."""


def record(cwd: Path, raw: Any, review: str = "confirmed",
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
    with writing(cwd) as session:
        pid = session.project_id
        stored: list[events.Event] = []
        with session.store.transaction(write=True) as conn:
            for draft in before(session.store, pid, drafts) if before else drafts:
                data = recorded_data(conn, pid, draft, session.place, review)
                stored.append(events.append(conn, "decision.recorded", pid, data["decision"]["id"], data, stores.apply))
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


def _change(place: Where, id_text: str, kind: str, build: Build,
            version: str | None = None) -> tuple[dict[str, Any], bool]:
    """Append one change event to a decision (built from the current row).

    Returns the decision afterwards and whether an event was stored.

    Raises:
        Conflict: `version` is given and the decision has changed since that version.
    """
    with _session(place) as session:
        pid = session.project_id
        with session.store.transaction(write=True) as conn:
            decision_id = resolve_own(conn, pid, id_text)
            if version is not None and version != ledger.version(conn, pid, decision_id):
                raise Conflict(decision_id)
            row = ledger.decision(conn, pid, decision_id)
            assert row is not None
            data = build(conn, row)
            event = None if data is None else events.append(conn, kind, pid, decision_id, data, stores.apply)
        return ledger.decision(session.store.conn, pid, decision_id) or {}, event is not None


def edit(place: Where, id_text: str, field: str, value: str,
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
            data["problem"] = {"id": ledger.find_problem(conn, row["project_id"], new) or ids.new_id("PB"),
                               "statement": new}
        return data
    return _change(place, id_text, "decision.edited", build, version)[0]


def deprecate(place: Where, id_text: str, note: str | None, at: str | None, version: str | None = None) -> dict[str, Any]:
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
    return _change(place, id_text, "decision.deprecated", build, version)[0]


def confirm(place: Where, id_text: str,
            version: str | None = None) -> tuple[dict[str, Any], bool]:
    """Mark an unreviewed decision as reviewed; (the decision, whether it changed).

    Raises:
        ToolError: the decision is not in this project.
        Conflict: `version` is given and the decision has changed since that version.
    """
    return confirm_all(place, [id_text], None if version is None else {id_text: version})[0]


def confirm_all(place: Where, ids_text: list[str],
                versions: dict[str, str] | None = None) -> list[tuple[dict[str, Any], bool]]:
    """Mark several unreviewed decisions as reviewed, all or nothing: every id is resolved before anything is
    written, and the confirmations are one transaction. Returns (decision, whether it changed) per id, in order.

    Raises:
        ToolError: any id is not a decision of this project (every unknown id is listed; nothing is changed).
        Conflict: a version in `versions` (by id as given) no longer matches its decision; nothing is changed.
    """
    with _session(place) as session:
        pid = session.project_id
        with session.store.transaction(write=True) as conn:
            resolved, problems = [], []
            for text in dict.fromkeys(ids_text):
                try:
                    resolved.append(resolve_own(conn, pid, text))
                except ToolError as exc:
                    problems.append(str(exc))
            if problems:
                raise ToolError("\n".join(problems) + "\nNothing was confirmed.")
            for text, decision_id in zip(dict.fromkeys(ids_text), resolved, strict=True):
                if versions and text in versions and versions[text] != ledger.version(conn, pid, decision_id):
                    raise Conflict(decision_id)
            changed = {}
            for decision_id in dict.fromkeys(resolved):
                row = ledger.decision(conn, pid, decision_id)
                changed[decision_id] = bool(row) and row["review"] != "confirmed"
                if changed[decision_id]:
                    events.append(conn, "decision.confirmed", pid, decision_id, {"id": decision_id}, stores.apply)
        return [(ledger.decision(session.store.conn, pid, d) or {}, changed[d]) for d in dict.fromkeys(resolved)]


def retract(place: Where, id_text: str,
            version: str | None = None) -> dict[str, Any]:
    """Mark a decision as recorded in error (it is hidden, never deleted).

    Raises:
        ToolError: it is already retracted or not in this project.
    """
    def build(_conn: Any, row: dict[str, Any]) -> dict[str, Any]:
        if row["status"] == "retracted":
            raise ToolError(f"{row['id']} is already retracted.")
        return {"id": row["id"]}
    return _change(place, id_text, "decision.retracted", build, version)[0]


def link(place: Where, id_text: str, kind: str, other_text: str,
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
        target = _check_link(conn, row["project_id"], {"kind": kind, "to": other_text})["to"]
        if target == row["id"]:
            raise ToolError("A decision cannot link to itself.")
        if target in ledger.links_of(conn, row["project_id"], row["id"]).get(kind, []):
            return None
        return {"from": row["id"], "kind": kind, "to": target, "at": row["decided_start"]}
    return _change(place, id_text, "decision.linked", build, version)


# ---------------------------------------------------------------- settings and maintenance

def set_sharing(store: Store, project: dict[str, Any], value: str) -> dict[str, Any]:
    """Turn a project's sharing to `tech` or `none`; the project afterwards.

    Raises:
        ToolError: the value is not tech or none.
    """
    if value not in registry.SHARING:
        raise ToolError(f"sharing must be one of {', '.join(registry.SHARING)}")
    if project["sharing"] != value:
        with store.transaction(write=True) as conn:
            events.append(conn, "project.updated", project["id"], None, {"field": "sharing", "value": value},
                          stores.apply)
    current = registry.project(store.conn, project["id"]) or project
    caches.refresh(store.conn, None)
    return current


def rebuild_all() -> int:
    """Whole-file maintenance: rebuild every derived table from the events; return how many were replayed."""
    require_init()
    with stores.opened() as store, store.transaction(write=True):
        count = stores.rebuild_derived(store)
    caches.clear()
    return count


def rebuild_one(cwd: Path) -> int:
    """Rebuild this project's decision rows from its events; return how many were replayed."""
    with writing(cwd) as session, session.store.transaction(write=True) as conn:
        return ledger.replay(conn, session.project_id)
