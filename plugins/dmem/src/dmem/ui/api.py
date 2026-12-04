"""The page's JSON API: one snapshot of what the view may show, and changes made through the CLI's write path.

The page filters and relates decisions itself, over the snapshot only, so it can never reveal more than the view
holds. The owner view holds every project; the agent view holds exactly what one project's `dmem recall` returns.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from dmem import base, ids, operations, project_store, queries, registry, render, search, stores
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
        rows = search.candidates(store.conn, "project", search.Filters(status="any"))
        forms = ids.short_forms([r["id"] for r in rows])
        items.extend(_owner_item(store.conn, project, r, forms[r["id"]]) for r in rows
                     if include_retracted or r["status"] != "retracted")

    stores.open_all_projects(each)
    return {"dmem": render.FORMAT_VERSION, "kind": "ui", "view": "owner", "project": None, "items": items}


def owner_item(project_id: str, decision_id: str) -> dict[str, Any]:
    """One decision of the owner view, read fresh (after a change, or with a conflict)."""
    with stores.open_for(project_id) as opened:
        project = registry.project(opened.registry.conn, project_id)
        if opened.own is None or project is None:
            raise ToolError(f"No project with id {project_id} has decisions.")
        row = project_store.decision(opened.own.conn, decision_id)
        if row is None:
            raise ToolError(f"No decision with id {decision_id} in this project.")
        short = ids.short_forms(project_store.decision_ids(opened.own.conn))[decision_id]
        return _owner_item(opened.own.conn, project, row, short)


def agent_view(folder: Path) -> dict[str, Any]:
    """Exactly what `dmem recall --status any` returns in the project of `folder`, with links and own history."""
    with queries.reading(folder) as view:
        rows = queries.recall_rows(view, search.Filters(status="any"), None)
        items = queries.to_items(view, rows, full=True)
        for item, row in zip(items, rows, strict=True):
            item["links"] = queries.links_of(view, row)
            if row["origin"] == render.THIS and view.stores.own is not None and view.project is not None:
                item.update(project=view.project["name"], history=project_store.history(view.stores.own.conn, row["id"]))
        out = render.envelope("ui", view.project, items)
    out["view"] = "agent"
    return out


# ---------------------------------------------------------------- endpoints

def snapshot(agent_folder: Path | None) -> Callable[[Request], Any]:
    """`GET /api/view`: the whole view (`?status=any` also shows retracted decisions in the owner view)."""
    def endpoint(request: Request) -> JSONResponse:
        try:
            if agent_folder is not None:
                return JSONResponse(agent_view(agent_folder))
            return JSONResponse(owner_view(request.query_params.get("status") == "any"))
        except ToolError as exc:
            return JSONResponse({"error": base.hide_home(str(exc))}, status_code=400)
    return endpoint


ACTIONS: dict[str, Callable[[str, str, dict[str, Any], int], Any]] = {
    "edit": lambda p, d, b, v: operations.edit(p, d, str(b["field"]), str(b["value"]), version=v),
    "deprecate": lambda p, d, b, v: operations.deprecate(p, d, b.get("note") or None, b.get("at") or None, version=v),
    "retract": lambda p, d, _b, v: operations.retract(p, d, version=v),
    "link": lambda p, d, b, v: operations.link(p, d, str(b["kind"]), str(b["other"]), version=v),
}


async def change(request: Request) -> JSONResponse:
    """`POST /api/decisions/{project}/{decision}/{action}`: one change, made on the version the page saw."""
    project_id, decision_id = request.path_params["project"], request.path_params["decision"]
    action = ACTIONS.get(request.path_params["action"])
    try:
        body = await request.json()
        version = body["version"]
        if action is None or not isinstance(body, dict) or not isinstance(version, int):
            raise KeyError("version")
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"error": "Send a JSON object with the fields of this change and its version."},
                            status_code=400)
    return await run_in_threadpool(_apply, action, project_id, decision_id, body, version)


def _apply(action: Callable[..., Any], project_id: str, decision_id: str, body: dict[str, Any],
           version: int) -> JSONResponse:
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
