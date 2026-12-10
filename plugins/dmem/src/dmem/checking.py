"""Checking a draft against earlier decisions (decision-check spec): candidates, their scores, and their order.

The check returns evidence, never a verdict. The agent reads the close candidates and decides whether a draft
repeats, varies or contradicts an earlier decision.
"""
from __future__ import annotations

from typing import Any, Final

from dmem import model, project_store, render, topics
from dmem.base import ToolError

WEIGHTS: Final[dict[str, float]] = {"text": 0.45, "topics": 0.35, "same_problem": 0.2}
ANCESTOR_WEIGHT: Final[float] = 0.5
TEXT_FIELDS: Final[tuple[str, ...]] = ("title", "problem", "decision")


def read_draft(raw: Any) -> dict[str, Any]:
    """The parts of a draft that a check uses: title, problem, decision (any of them) and normalized topics.

    Raises:
        ToolError: the input is not an object, has none of the text fields, or has an invalid topic.
    """
    if not isinstance(raw, dict):
        raise ToolError("check needs one draft: a JSON object")
    draft: dict[str, Any] = {field: model.clean(raw.get(field)) for field in TEXT_FIELDS}
    if not any(draft.values()):
        raise ToolError("check needs a title, problem or decision")
    errors: list[str] = []
    draft["topics"] = model.check_topics(raw["topics"], errors) if raw.get("topics") else []
    if errors:
        raise ToolError("\n".join(errors))
    return draft


def draft_text(draft: dict[str, Any]) -> str:
    """The draft's searchable text."""
    return " ".join(draft[field] for field in TEXT_FIELDS if draft[field])


def weighted_topics(keys: list[str]) -> dict[str, float]:
    """{topic: weight}: listed keys weigh 1, ancestors added for them weigh ANCESTOR_WEIGHT."""
    out = {parent: ANCESTOR_WEIGHT for key in keys for parent in topics.parents(key)}
    out.update({key: 1.0 for key in keys})
    return out


def topic_overlap(first: list[str], second: list[str]) -> float:
    """Weighted Jaccard index of two topic lists, ancestors included at half weight (0 when either is empty)."""
    a, b = weighted_topics(first), weighted_topics(second)
    union = sum(max(a.get(k, 0.0), b.get(k, 0.0)) for k in a.keys() | b.keys())
    shared = sum(min(a[k], b[k]) for k in a.keys() & b.keys())
    return shared / union if union else 0.0


def match(draft: dict[str, Any], row: dict[str, Any], best_text: float) -> dict[str, Any]:
    """The match object of one candidate: its score and the reasons behind it."""
    text = row["text_score"] / best_text if best_text > 0 else 0.0
    overlap = topic_overlap(draft["topics"], row["topics"])
    same = bool(draft["problem"]) and project_store.norm(draft["problem"]) == project_store.norm(row["problem"])
    score = WEIGHTS["text"] * text + WEIGHTS["topics"] * overlap + WEIGHTS["same_problem"] * same
    shared = sorted(set(weighted_topics(draft["topics"])) & set(weighted_topics(row["topics"])))
    return {"score": round(score, 3), "same_problem": same, "text": round(text, 3), "topics": round(overlap, 3),
            "shared_topics": shared}


def ranked(draft: dict[str, Any], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows with their `match`, best first: the same problem first (so a budget never drops one), then the current
    project's, then score, then the newer decision."""
    best = max((r["text_score"] for r in rows), default=0.0)
    for row in rows:
        row["match"] = match(draft, row, best)
    rows.sort(key=lambda r: r["decided_start"] + r["id"], reverse=True)
    rows.sort(key=lambda r: (not r["match"]["same_problem"], r["origin"] != render.THIS, -r["match"]["score"]))
    return rows
