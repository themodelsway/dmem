"""The recall score (design D6): text match, topic match, recency, being in this project, and review state.

  score = w_text * text + w_topic * topic + w_recency * 0.5 ** (age_days / half_life) + w_project * same + w_review * confirmed

Text relevance is scaled to 0..1 within each store, because full-text scores of two stores are not comparable.
Ties go to the newer decision, then the id.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from dmem.config import Ranking


def _scaled(rows: Sequence[dict[str, Any]]) -> dict[str, float]:
    """{id: text score / best text score of the same store}."""
    out: dict[str, float] = {}
    for origin in {r["origin"] for r in rows}:
        group = [r for r in rows if r["origin"] == origin]
        best = max((r["text_score"] for r in group), default=0.0)
        out.update({r["id"]: (r["text_score"] / best if best > 0 else 0.0) for r in group})
    return out


def topic_match(row: dict[str, Any], topic: str | None) -> float:
    """1 when the row is about the asked topic itself, 0.5 when only about a topic below it, else 0."""
    if not topic:
        return 0.0
    return 1.0 if topic in row["topics"] else 0.5


def score(row: dict[str, Any], text: float, topic: str | None, weights: Ranking, now: datetime) -> float:
    """The recall score of one row."""
    age_days = max(0.0, (now - datetime.fromisoformat(row["decided_start"])).total_seconds() / 86400)
    recency = 0.5 ** (age_days / weights["half_life_days"]) if weights["half_life_days"] > 0 else 0.0
    return (weights["text"] * text + weights["topic"] * topic_match(row, topic) + weights["recency"] * recency
            + weights["project"] * (row["origin"] == "this-project") + weights["review"] * (row["review"] == "confirmed"))


def rank(rows: list[dict[str, Any]], topic: str | None, weights: Ranking, now: datetime) -> list[dict[str, Any]]:
    """The rows, best first."""
    scaled = _scaled(rows)
    keyed = [(score(r, scaled[r["id"]], topic, weights, now), r) for r in rows]
    keyed.sort(key=lambda pair: (-pair[0], _negated(pair[1]["decided_start"]), pair[1]["id"]))
    return [r for _, r in keyed]


def _negated(text: str) -> str:
    """A sort key that orders ISO times newest first."""
    return "".join(chr(0x10FFFF - ord(c)) for c in text)
