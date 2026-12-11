"""Finding decisions: full-text relevance, topic trees, and the shared filters. Part of the scoping layer with
`dmem.ledger`: every search takes a `Scope` and never selects a row outside it.

Relevance is BM25, scored here, with every statistic (how many rows, their average length, how many hold each term)
taken from the rows the scope can see, so another project's text never changes a score or an order. FTS5, when the
build has it, only finds the matching rows: its match runs first, in a materialized subquery, and only then are rows
joined and filtered (a direct join can make SQLite re-run the match per row). The scope and every other filter apply
before the text limit, so the best `TEXT_LIMIT` matches are always matches that pass every filter. Without FTS5 the
rows are matched here, with the same scores.
"""
from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any, Final

from dmem import ledger
from dmem.ledger import Scope

TEXT_LIMIT: Final[int] = 200
FTS: Final[str] = "decisions_fts"
K1, B = 1.2, 0.75
RECENT_LIMIT: Final[int] = 10_000   # recall scores at most this many text matches per project, the newest


def terms(text: str) -> list[str]:
    """The search terms in free text: lowercase letters and digits, in order, each once."""
    return list(dict.fromkeys(ledger.words(text)))


def fts_query(text: str, column: str | None = None) -> str | None:
    """An FTS5 query matching any of the terms as a prefix (`token` finds `tokens`), optionally in one column."""
    found = terms(text)
    if not found:
        return None
    expression = " OR ".join(f'"{t}"*' for t in found)
    return f"{column} : ({expression})" if column else expression


def has_fts(conn: sqlite3.Connection) -> bool:
    """True when the database has its full-text index."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (FTS,)).fetchone() is not None


Where = tuple[list[str], list[Any]]   # SQL conditions on `decisions t`, and their parameters
ROW: Final[str] = "t.id, t.title, t.problem, t.decision, t.project_id, t.decided_start, t.rid"


@dataclass(frozen=True)
class Stats:
    """The statistics BM25 needs, all from the rows a search may see: how many, their average length in words, and
    for each search term how many of them hold it."""

    rows: int
    average: float
    holding: dict[str, int]

    def idf(self, term: str) -> float:
        """How rare a term is among the visible rows (BM25's inverse document frequency)."""
        having = self.holding[term]
        return math.log(1 + (self.rows - having + 0.5) / (having + 0.5))


def _visible(conn: sqlite3.Connection, scope: Scope, column: str | None) -> tuple[int, float]:
    """How many rows the scope holds and their average length in words (of the searched columns)."""
    length = "t.problem_words" if column else "t.words"
    where, params = scope.clause()
    count, average = conn.execute(f"SELECT COUNT(*), AVG({length}) FROM decisions t WHERE {where}", params).fetchone()
    return int(count), float(average or 0.0) or 1.0


def _bm25(docs: dict[str, list[str]], kept: list[str], stats: Stats) -> dict[str, float]:
    """{id: BM25 score} of each document (its words) for the kept terms, every term a prefix."""
    scores: dict[str, float] = {}
    for doc_id, words in docs.items():
        counts, total = Counter(words), 0.0
        for term in kept:
            freq = sum(n for w, n in counts.items() if w.startswith(term))
            if freq:
                norm = freq * (K1 + 1) / (freq + K1 * (1 - B + B * len(words) / stats.average))
                total += stats.idf(term) * norm
        scores[doc_id] = total
    return scores


def _words(row: sqlite3.Row | tuple[Any, ...], column: str | None) -> list[str]:
    """The words of a row's searched columns (`ROW`: id, title, problem, decision, ...)."""
    return ledger.words(row[2] if column else " ".join(c or "" for c in row[1:4]))


def _fts_matches(conn: sqlite3.Connection, scope: Scope, query: str, select: str,
                 where: Where | None = None) -> list[Any]:
    """Rows in the scope (and passing `where`) whose text matches the FTS query: the match runs first, in a
    materialized subquery."""
    scoped, params = scope.clause()
    clauses, extra = where or ([], [])
    return conn.execute(f"""WITH m AS MATERIALIZED (SELECT rowid FROM {FTS} WHERE {FTS} MATCH ?)
        SELECT {select} FROM m JOIN decisions t ON t.rid = m.rowid WHERE {' AND '.join([scoped, *clauses])}""",
                        (query, *params, *extra)).fetchall()


def _fts_scores(conn: sqlite3.Connection, scope: Scope, wanted: list[str], column: str | None,
                where: Where | None, recent: int | None, capped: set[str]) -> dict[str, float]:
    """Scores with FTS5 finding the matches: per term, the visible rows holding it; then the matching rows that pass
    `where`, split into words here."""
    holding = {t: _fts_matches(conn, scope, str(fts_query(t, column)), "COUNT(*)")[0][0] for t in wanted}
    stats = Stats(*_visible(conn, scope, column), holding)
    kept = [t for t, n in holding.items() if n]
    if not kept:
        return {}
    rows = _fts_matches(conn, scope, str(fts_query(" ".join(kept), column)), ROW, where)
    return _bm25({row[0]: _words(row, column) for row in _newest(rows, recent, capped)}, kept, stats)


def _plain_scores(conn: sqlite3.Connection, scope: Scope, wanted: list[str], column: str | None,
                  where: Where | None, recent: int | None, capped: set[str]) -> dict[str, float]:
    """Scores without FTS5: every visible row split into words here (same statistics, same prefix rule)."""
    where_scope, params = scope.clause()
    rows = conn.execute(f"SELECT {ROW} FROM decisions t WHERE {where_scope}", params).fetchall()
    docs = {row[0]: _words(row, column) for row in rows}
    holding = {t: sum(1 for d in docs.values() if any(w.startswith(t) for w in d)) for t in wanted}
    stats = Stats(*_visible(conn, scope, column), holding)
    kept = [t for t, n in holding.items() if n]
    clauses, extra = where or ([], [])
    passing = {row[0] for row in conn.execute(
        f"SELECT t.id FROM decisions t WHERE {' AND '.join([where_scope, *clauses])}", [*params, *extra])}
    matched = [r for r in rows if r[0] in passing and any(w.startswith(t) for t in kept for w in docs[r[0]])]
    return _bm25({row[0]: docs[row[0]] for row in _newest(matched, recent, capped)}, kept, stats)


def _newest(rows: list[Any], recent: int | None, capped: set[str]) -> list[Any]:
    """The rows (`ROW` columns) cut to the `recent` newest of each project (by decision time, then the later
    recorded), adding to `capped` each project that had more; all of them when `recent` is None."""
    if recent is None:
        return rows
    kept: list[Any] = []
    by_project: dict[str, list[Any]] = {}
    for row in rows:
        by_project.setdefault(row[4], []).append(row)
    for project_id, group in by_project.items():
        group.sort(key=lambda r: (r[5], r[6]), reverse=True)
        if len(group) > recent:
            capped.add(project_id)
        kept += group[:recent]
    return kept


def text_scores(conn: sqlite3.Connection, scope: Scope, text: str, column: str | None = None,  # pylint: disable=too-many-arguments,too-many-positional-arguments
                where: Where | None = None, recent: int | None = None,
                capped: set[str] | None = None) -> dict[str, float]:
    """{id: relevance} (higher is better) of every row in the scope that matches any term of `text` (as a prefix,
    optionally in one column) and passes `where` (more conditions on `decisions t`).

    BM25 with every statistic taken from the rows the scope can see, so no other project's text changes a score.
    With `recent`, only the `recent` newest matches of each project are scored; the projects that had more are added
    to `capped`.
    """
    wanted = terms(text)
    if not wanted:
        return {}
    finder = _fts_scores if has_fts(conn) else _plain_scores
    return finder(conn, scope, wanted, column, where, recent, set() if capped is None else capped)


@dataclass
class Filters:  # pylint: disable=too-many-instance-attributes  # a plain record: one field per filter
    """What a recall asks for. Periods are (start, end) in UTC ISO text."""

    query: str | None = None
    problem: str | None = None
    topic: str | None = None
    since: tuple[str, str] | None = None
    until: tuple[str, str] | None = None
    as_of: tuple[str, str] | None = None
    status: str = "accepted"
    review: str | None = None
    same_problem: str | None = None
    recent: int | None = None   # score only this many newest text matches per project (recall); None: all


def _where(scope: Scope, f: Filters) -> tuple[list[str], list[Any]]:
    """SQL conditions and parameters for the scope and every filter except text."""
    where, params = scope.clause()
    clauses: list[str] = [where]
    if f.as_of:
        clauses.append("t.status != 'retracted' AND t.decided_start < ? AND (t.valid_until IS NULL OR t.valid_until > ?)")
        params += [f.as_of[1], f.as_of[0]]
    elif f.status != "any":
        clauses.append("t.status = ?")
        params.append(f.status)
    if f.review:
        clauses.append("t.review = ?")
        params.append(f.review)
    if f.since:
        clauses.append("t.decided_end > ?")
        params.append(f.since[0])
    if f.until:
        clauses.append("t.decided_start < ?")
        params.append(f.until[1])
    if f.topic:
        clauses.append("t.id IN (SELECT dt.decision_id FROM decision_topics dt WHERE dt.project_id = t.project_id "
                       "AND (dt.topic_key = ? OR dt.topic_key LIKE ? ESCAPE '\\'))")
        params += [f.topic, f.topic.replace("%", "\\%").replace("_", "\\_") + "/%"]
    if f.same_problem:
        clauses.append("t.problem_id IN (SELECT p.id FROM problems p WHERE p.project_id = t.project_id AND p.norm = ?)")
        params.append(ledger.norm(f.same_problem))
    return clauses, params


def candidates(conn: sqlite3.Connection, scope: Scope, f: Filters,
               capped: set[str] | None = None) -> list[dict[str, Any]]:
    """Rows in the scope that pass every filter, each with `text_score` (0 without a text filter), `topics` and
    `project_name`.

    With a text filter, the best `TEXT_LIMIT` rows by text score among the rows that pass every other filter (with
    `f.recent`, among the newest matches of each project; those with more are added to `capped`).
    """
    clauses, params = _where(scope, f)
    base = "SELECT t.*, p.name AS project_name FROM decisions t JOIN projects p ON p.id = t.project_id WHERE "
    texts = [(text, column) for text, column in ((f.query, None), (f.problem, "problem")) if text]
    if not texts:
        return _items(conn, scope, conn.execute(base + " AND ".join(clauses), params).fetchall(), {})
    scores: dict[str, float] | None = None
    for text, column in texts:
        found = text_scores(conn, scope, text, column, (clauses, params), f.recent, capped)
        scores = found if scores is None else {k: v + found[k] for k, v in scores.items() if k in found}
    best = sorted((scores or {}).items(), key=lambda kv: (-kv[1], kv[0]))[:TEXT_LIMIT]
    if not best:
        return []
    marks = ", ".join("?" * len(best))
    rows = {row["id"]: row for row in conn.execute(base + " AND ".join([*clauses, f"t.id IN ({marks})"]),
                                                    [*params, *(k for k, _ in best)])}
    return _items(conn, scope, [rows[k] for k, _ in best], dict(best))


def _items(conn: sqlite3.Connection, scope: Scope, rows: list[sqlite3.Row],
           scores: dict[str, float]) -> list[dict[str, Any]]:
    """Result rows as dicts, in order: rejected list decoded, text score (0 when unscored) and topics added."""
    topics = ledger.topics_in(conn, scope, [row["id"] for row in rows])
    items = []
    for row in rows:
        item = {k: row[k] for k in row.keys() if k not in ledger.HIDDEN}
        item["rejected"] = json.loads(item["rejected"])
        item["text_score"] = scores.get(item["id"], 0.0)
        item["topics"] = topics.get(item["id"], [])
        items.append(item)
    return items
