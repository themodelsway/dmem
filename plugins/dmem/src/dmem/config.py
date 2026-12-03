"""The user's settings (`config.json` in the data home), with defaults for every key.

Unknown keys in the file are kept but ignored; a missing or unreadable file means the defaults.
"""
from __future__ import annotations

import json
from typing import Any, Final, TypedDict

from dmem import base


class Ranking(TypedDict):
    """Weights of the recall score (design D6)."""

    text: float
    topic: float
    recency: float
    half_life_days: float
    project: float
    review: float


class Config(TypedDict):
    """Every setting `dmem` reads."""

    ranking: Ranking
    embedder: str
    backups_keep: int


DEFAULTS: Final[Config] = {
    "ranking": {"text": 1.0, "topic": 0.6, "recency": 0.3, "half_life_days": 180.0, "project": 0.4, "review": 0.2},
    "embedder": "fastembed",
    "backups_keep": 10,
}
EMBEDDERS: Final[tuple[str, ...]] = ("fastembed", "model2vec", "none")


def _merged(stored: dict[str, Any]) -> Config:
    """The defaults overlaid with the stored values of known keys and the right types."""
    ranking = dict(DEFAULTS["ranking"])
    for key, value in (stored.get("ranking") or {}).items():
        if key in ranking and isinstance(value, (int, float)) and not isinstance(value, bool):
            ranking[key] = float(value)
    embedder = stored.get("embedder")
    keep = stored.get("backups_keep")
    return {
        "ranking": Ranking(**ranking),  # type: ignore[typeddict-item]
        "embedder": embedder if embedder in EMBEDDERS else DEFAULTS["embedder"],
        "backups_keep": keep if isinstance(keep, int) and not isinstance(keep, bool) and keep >= 1
        else DEFAULTS["backups_keep"],
    }


def load() -> Config:
    """The settings in effect: the file's values over the defaults."""
    try:
        stored = json.loads(base.config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _merged({})
    return _merged(stored if isinstance(stored, dict) else {})


def write_default() -> bool:
    """Write the default settings file when there is none; True when it was written."""
    path = base.config_path()
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(DEFAULTS, indent=2) + "\n", encoding="utf-8")
    return True
