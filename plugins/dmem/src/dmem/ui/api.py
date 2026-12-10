"""The page's JSON API: one snapshot of what the view may show, and changes made through the CLI's write path.

The page filters and relates decisions itself, over the snapshot only, so it can never reveal more than the view
holds: every decision of every project.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from dmem import base, curation, ids, operations, project_store, registry, render, search, stores
from dmem.base import ToolError


def _owner_item(conn: sqlite3.Connection, project: dict[str, Any], row: dict[str, Any], short: str) -> dict[str, Any]:
    """One decision of the owner view: its card plus project, links, history and version."""
    item = render.item(row, render.THIS, short, card=True)
    item.update(project=project["name"], project_id=project["id"], links=project_store.links_of(conn, row["id"]),
                history=project_store.history(conn, row["id"]), version=project_store.version(conn, row["id"]))
    return item


def _project_names() -> dict[str, dict[str, Any]]:
    """{project id: project} from the registry."""
    registry_store, commons_store = stores.open_shared()
    try:
        return {p["id"]: p for p in registry.projects(registry_store.conn)}
    finally:
        registry_store.close()
        commons_store.close()


def owner_view(include_retracted: bool) -> dict[str, Any]:
    """Every decision of every project (owner use: opens each project store in turn)."""
    known = _project_names()
    items: list[dict[str, Any]] = []

    def each(project_id: str, store: stores.Store) -> None:
        project = known.get(project_id, {"id": project_id, "name": project_id})
        with store.transaction(write=False) as conn:  # cards, links, histories and versions from one state
            rows = search.candidates(conn, "project", search.Filters(status="any"))
            forms = ids.short_forms([r["id"] for r in rows])
            items.extend(_owner_item(conn, project, r, forms[r["id"]]) for r in rows
                         if include_retracted or r["status"] != "retracted")

    stores.open_all_projects(each)
    return {"dmem": render.FORMAT_VERSION, "kind": "ui", "items": items}


def owner_item(project_id: str, decision_id: str) -> dict[str, Any]:
    """One decision of the owner view, read fresh (after a change, or with a conflict)."""
    with stores.open_for(project_id) as opened:
        project = registry.project(opened.registry.conn, project_id)
        if opened.own is None or project is None:
            raise ToolError(f"No project with id {project_id} has decisions.")
        with opened.own.transaction(write=False) as conn:  # the card and its version from one state
            row = project_store.decision(conn, decision_id)
            if row is None:
                raise ToolError(f"No decision with id {decision_id} in this project.")
            short = ids.short_forms(project_store.decision_ids(conn))[decision_id]
            return _owner_item(conn, project, row, short)


# ---------------------------------------------------------------- endpoints

def snapshot(request: Request) -> JSONResponse:
    """`GET /api/view`: the whole view (`?status=any` also shows retracted decisions)."""
    try:
        return JSONResponse(owner_view(request.query_params.get("status") == "any"))
    except ToolError as exc:
        return JSONResponse({"error": base.hide_home(str(exc))}, status_code=400)


ACTIONS: dict[str, Callable[[str, str, dict[str, Any], str], Any]] = {
    "edit": lambda p, d, b, v: operations.edit(p, d, str(b["field"]), str(b["value"]), version=v),
    "deprecate": lambda p, d, b, v: operations.deprecate(p, d, b.get("note") or None, b.get("at") or None, version=v),
    "retract": lambda p, d, _b, v: operations.retract(p, d, version=v),
    "link": lambda p, d, b, v: operations.link(p, d, str(b["kind"]), str(b["other"]), version=v),
    "confirm": lambda p, d, _b, v: operations.confirm(p, d, version=v),
}


async def change(request: Request) -> JSONResponse:
    """`POST /api/decisions/{project}/{decision}/{action}`: one change, made on the version the page saw."""
    project_id, decision_id = request.path_params["project"], request.path_params["decision"]
    action = ACTIONS.get(request.path_params["action"])
    try:
        body = await request.json()
        version = body["version"]
        if action is None or not isinstance(body, dict) or not isinstance(version, str):
            raise KeyError("version")
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"error": "Send a JSON object with the fields of this change and its version."},
                            status_code=400)
    return await run_in_threadpool(_apply, action, project_id, decision_id, body, version)


def _apply(action: Callable[..., Any], project_id: str, decision_id: str, body: dict[str, Any],
           version: str) -> JSONResponse:
    """Run one change and answer with the decision afterwards, or why it was refused."""
    try:
        result = action(project_id, decision_id, body, version)
    except operations.Conflict as exc:
        return JSONResponse({"error": str(exc), "item": owner_item(project_id, exc.decision_id)}, status_code=409)
    except stores.StoreBusy as exc:
        return JSONResponse({"error": base.hide_home(str(exc))}, status_code=503)
    except ToolError as exc:
        return JSONResponse({"error": base.hide_home(str(exc))}, status_code=400)
    except KeyError as exc:
        return JSONResponse({"error": f"This change needs the field {exc.args[0]}."}, status_code=400)
    row = result[0] if isinstance(result, tuple) else result
    return JSONResponse({"item": owner_item(project_id, row["id"])})


async def prune(request: Request) -> JSONResponse:
    """`POST /api/prune`: delete decisions for good, each as the page saw it (`{"items": [{project_id, id,
    version}]}`); a backup is taken first and named in the answer."""
    try:
        body = await request.json()
        chosen = [{"project_id": str(i["project_id"]), "id": str(i["id"]), "version": str(i["version"])}
                  for i in body["items"]]
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"error": "Send a JSON object with the items to delete, each with its project_id, id and "
                                      "version."}, status_code=400)
    return await run_in_threadpool(_prune, chosen)


def _prune(chosen: list[dict[str, str]]) -> JSONResponse:
    """Run a delete for good and answer with what went and the backup that still holds it, or why it was refused."""
    try:
        result = curation.prune_seen(chosen)
    except operations.Conflict as exc:
        return JSONResponse({"error": str(exc), "changed": exc.decision_id}, status_code=409)
    except stores.StoreBusy as exc:
        return JSONResponse({"error": base.hide_home(str(exc))}, status_code=503)
    except ToolError as exc:
        return JSONResponse({"error": base.hide_home(str(exc))}, status_code=400)
    return JSONResponse(result)
