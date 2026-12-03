"""Topic keys: lowercase slug paths such as `area-a/item-b`, where each `/` prefix is a parent topic."""
from __future__ import annotations

import re
from typing import Final

SEGMENT: Final[re.Pattern[str]] = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
HINTS: Final[dict[str, str]] = {"c++": "cpp", "c#": "csharp", "f#": "fsharp", ".net": "dotnet", "node.js": "nodejs"}


def normalize(text: str) -> str:
    """The topic key for `text`: lowercased, each run of spaces made one dash, segments split by `/`.

    Raises:
        ValueError: a segment is empty or holds characters other than letters, digits and single dashes; the
            message names the topic and, for well-known names, suggests a key.
    """
    raw = text.strip()
    key = "/".join("-".join(part.split()) for part in raw.lower().split("/"))
    for segment in key.split("/"):
        if not SEGMENT.fullmatch(segment):
            hint = HINTS.get(segment) or HINTS.get(raw.lower())
            suggestion = f" (for example `{hint}`)" if hint else ""
            raise ValueError(f"topic {text!r} is not valid: use lowercase letters, digits and dashes, with `/` "
                             f"between levels{suggestion}")
    return key


def parents(key: str) -> list[str]:
    """Every ancestor of a topic key, nearest last (`a/b/c` gives `a`, `a/b`)."""
    parts = key.split("/")
    return ["/".join(parts[:n]) for n in range(1, len(parts))]


def with_ancestors(keys: list[str]) -> list[str]:
    """The keys and all their ancestors, each once, in first-seen order."""
    out: list[str] = []
    for key in keys:
        for item in [*parents(key), key]:
            if item not in out:
                out.append(item)
    return out
