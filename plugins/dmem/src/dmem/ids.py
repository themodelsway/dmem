"""Identifiers: time-sortable ULIDs with a kind prefix (`D-` decision, `P-` project, `E-` event, ...), and the
shortest-unique-suffix form used in listings and accepted as input.

Standard library only. The id source is injectable so that tests get the same ids every run.
"""
from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterable
from typing import Final

from dmem.base import ToolError

ALPHABET: Final[str] = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"     # Crockford base32
MIN_SHORT: Final[int] = 4
_RANDOM_BITS: Final[int] = 80


def _encode(value: int, length: int) -> str:
    """`value` in Crockford base32, left-padded to `length` characters."""
    chars = []
    for _ in range(length):
        value, digit = divmod(value, 32)
        chars.append(ALPHABET[digit])
    return "".join(reversed(chars))


class UlidSource:
    """Makes ULIDs: 48 bits of milliseconds then 80 random bits, strictly increasing within one source."""

    def __init__(self, millis: Callable[[], int] | None = None, rng: random.Random | None = None) -> None:
        self._millis = millis or (lambda: time.time_ns() // 1_000_000)
        self._rng = rng or random.SystemRandom()
        self._last_ms = -1
        self._last_rand = 0

    def next(self) -> str:
        """A new 26-character ULID, greater than every earlier one from this source."""
        ms = max(self._millis(), self._last_ms)
        if ms == self._last_ms:
            self._last_rand += 1                          # same millisecond: count up to stay ordered
        else:
            self._last_ms, self._last_rand = ms, self._rng.getrandbits(_RANDOM_BITS)
        return _encode(ms, 10) + _encode(self._last_rand % (1 << _RANDOM_BITS), 16)


class _Source:
    """The process id source; tests replace it with a seeded one."""

    current: UlidSource = UlidSource()


def use_source(source: UlidSource) -> UlidSource:
    """Replace the id source (tests); returns the previous one."""
    previous = _Source.current
    _Source.current = source
    return previous


def new_id(prefix: str) -> str:
    """A new id such as `D-01JF...` (prefix without the dash)."""
    return f"{prefix}-{_Source.current.next()}"


def body(identifier: str) -> str:
    """The id without its kind prefix (`D-01JF...` gives `01JF...`)."""
    return identifier.split("-", 1)[1] if "-" in identifier else identifier


def short_forms(identifiers: Iterable[str]) -> dict[str, str]:
    """{id: short form}: each id's prefix plus the shortest suffix (at least MIN_SHORT characters) that no other id
    in the set ends with."""
    ids = sorted(set(identifiers), key=lambda i: body(i)[::-1])
    out: dict[str, str] = {}
    for n, ident in enumerate(ids):
        rev = body(ident)[::-1]
        common = 0
        for other in (ids[n - 1] if n else None, ids[n + 1] if n + 1 < len(ids) else None):
            if other is not None:
                orev = body(other)[::-1]
                same = next((k for k, (a, b) in enumerate(zip(rev, orev, strict=False)) if a != b), min(len(rev), len(orev)))
                common = max(common, same)
        length = min(len(rev), max(MIN_SHORT, common + 1))
        prefix = ident.split("-", 1)[0] + "-" if "-" in ident else ""
        out[ident] = prefix + rev[:length][::-1]
    return out


def resolve(text: str, candidates: Iterable[str], kind: str = "decision") -> str:
    """The one id among `candidates` that `text` names: a full id, or a suffix of MIN_SHORT or more characters
    (with or without the prefix, in any letter case).

    Raises:
        ToolError: no candidate matches, the suffix is too short, or several match (they are listed).
    """
    wanted = body(text.strip()).upper()
    pool = list(candidates)
    if len(wanted) < MIN_SHORT:
        raise ToolError(f"{text} is too short: give at least {MIN_SHORT} characters of the {kind} id.")
    matches = [c for c in pool if body(c).upper().endswith(wanted)]
    if not matches:
        raise ToolError(f"No {kind} with id {text} is visible here.")
    if len(matches) > 1:
        forms = short_forms(pool)
        listed = ", ".join(sorted(_longer(forms, m, wanted) for m in matches))
        raise ToolError(f"{text} matches several {kind}s: {listed}. Give more characters.")
    return matches[0]


def _longer(forms: dict[str, str], ident: str, wanted: str) -> str:
    """The short form of `ident`, made long enough to be longer than the ambiguous input."""
    form = forms[ident]
    suffix = body(form)
    if len(suffix) <= len(wanted):
        suffix = body(ident)[-(len(wanted) + 1):]
    return ident.split("-", 1)[0] + "-" + suffix
