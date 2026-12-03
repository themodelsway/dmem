"""Helpers for the store tests: an empty project store, and decisions recorded into it as events."""
import sqlite3
from typing import Any

from dmem import base, events, ids, model, project_store, stores
from dmem.stores import Store
from tests.support import sample_draft


def new_store(project_id: str = "P-TEST") -> Store:
    """An empty project store under the throw-away data home (the caller closes it)."""
    return stores.open_store(base.project_store_path(project_id), "project", create=True)


def recorded_data(conn: sqlite3.Connection, **changes: object) -> dict[str, Any]:
    """The `decision.recorded` event data for `sample_draft(**changes)`: fresh ids, a known problem reused."""
    drafts, problems = model.validate_batch(sample_draft(**changes))
    assert not problems, problems
    draft = drafts[0]
    decision = {k: draft[k] for k in ("title", "decision", "why", "context", "consequences", "rejected", "scope",
                                      "decided_by", "approved_by")}
    return {"decision": {**decision, "id": ids.new_id("D"), "review": "confirmed", "when": draft["when"]},
            "problem": {"id": project_store.find_problem(conn, draft["problem"]) or ids.new_id("P"),
                        "statement": draft["problem"]},
            "context": {"id": "C-GENERAL", "name": "general"}, "topics": draft["topics"], "actors": [],
            "source": {"id": ids.new_id("S"), **draft["source"]}, "links": list(draft["links"])}


def record(store: Store, **changes: object) -> str:
    """Append and apply one recorded decision; return its id."""
    with store.transaction() as conn:
        data = recorded_data(conn, **changes)
        events.append(conn, "decision.recorded", data["decision"]["id"], data, stores.applier("project"))
    return data["decision"]["id"]
