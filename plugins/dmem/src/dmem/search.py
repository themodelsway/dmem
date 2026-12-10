"""Finding decisions: full-text relevance, topic trees, and the shared filters. Part of the scoping layer with
`dmem.ledger`: every search takes a `Scope` and never selects a row outside it.

Text queries run the FTS match first, in a materialized subquery, and only then join and filter (a direct join can
make SQLite re-run the match per row). The scope and every other filter apply before the text limit, so the best
`TEXT_LIMIT` matches are always matches that pass every filter. Without FTS5 a built-in BM25 scorer gives the same
kind of ranking.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any, Final

from dmem import ledger
from dmem.ledger import Scope

TEXT_LIMIT: Final[int] = 200
FTS: Final[str] = "decisions_fts"
K1, B = 1.2, 0.75


def terms(text: str) -> list[str]:
    """The search terms in free text: lowercase letters and digits, in order, each once."""
    return list(dict.fromkeys(re.findall(r"[a-z0-9]+", text.lower())))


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


def match_scores(conn: sqlite3.Connection, scope: Scope, text: str, column: str | None = None,
                 limit: int = TEXT_LIMIT) -> dict[str, float]:
    """{id: relevance} (higher is better) for the best `limit` rows in the scope matching any term of `text`."""
    if not has_fts(conn):
        return fallback_scores(conn, scope, text, column, limit)
    query = fts_query(text, column)
    if query is None:
        return {}
    where, params = scope.clause()
    rows = conn.execute(f"""WITH m AS MATERIALIZED (SELECT rowid, bm25({FTS}) AS score FROM {FTS} WHERE {FTS} MATCH ?)
        SELECT t.id, m.score FROM m JOIN decisions t ON t.rid = m.rowid WHERE {where} ORDER BY m.score LIMIT ?""",
                        (query, *params, limit))
    return {row[0]: -float(row[1]) for row in rows}


def _documents(conn: sqlite3.Connection, scope: Scope, column: str | None) -> dict[str, list[str]]:
    """{id: words} of the searched columns of every row in the scope."""
    columns = [column] if column else ["title", "problem", "decision"]
    where, params = scope.clause()
    sql = f"SELECT t.id, {', '.join('t.' + c for c in columns)} FROM decisions t WHERE {where}"
    return {row[0]: re.findall(r"[a-z0-9]+", " ".join(c or "" for c in row[1:]).lower())
            for row in conn.execute(sql, params)}


def fallback_scores(conn: sqlite3.Connection, scope: Scope, text: str, column: str | None = None,
                    limit: int | None = TEXT_LIMIT) -> dict[str, float]:
    """BM25 computed in Python over the rows in the scope, for SQLite builds without FTS5 (same prefix rule)."""
    wanted = terms(text)
    docs = _documents(conn, scope, column)
    if not wanted or not docs:
        return {}
    average = sum(len(d) for d in docs.values()) / len(docs) or 1.0
    scores: dict[str, float] = {}
    for term in wanted:
        hits = {i: sum(n for w, n in Counter(d).items() if w.startswith(term)) for i, d in docs.items()}
        having = sum(1 for n in hits.values() if n)
        idf = math.log(1 + (len(docs) - having + 0.5) / (having + 0.5))
        for doc_id, freq in hits.items():
            if freq:
                norm = freq * (K1 + 1) / (freq + K1 * (1 - B + B * len(docs[doc_id]) / average))
                scores[doc_id] = scores.get(doc_id, 0.0) + idf * norm
    best = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]  # limit None keeps every match
    return dict(best)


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


def candidates(conn: sqlite3.Connection, scope: Scope, f: Filters) -> list[dict[str, Any]]:
    """Rows in the scope that pass every filter, each with `text_score` (0 without a text filter), `topics` and
    `project_name`.

    With a text filter, the best `TEXT_LIMIT` rows by text score among the rows that pass every other filter.
    """
    clauses, params = _where(scope, f)
    texts = [(text, column) for text, column in ((f.query, None), (f.problem, "problem")) if text]
    if texts and not has_fts(conn):
        return _fallback_candidates(conn, scope, texts, clauses, params)
    queries = [fts_query(text, column) for text, column in texts]
    if any(q is None for q in queries):
        return []
    ctes = [f"m{i} AS MATERIALIZED (SELECT rowid, bm25({FTS}) AS score FROM {FTS} WHERE {FTS} MATCH ?)"
            for i in range(len(queries))]
    joins = "".join(f" JOIN m{i} ON m{i}.rowid = t.rid" for i in range(len(queries)))
    score = " + ".join(f"-m{i}.score" for i in range(len(queries))) or "0.0"
    sql = (("WITH " + ", ".join(ctes) + " ") if ctes else "") + (
        f"SELECT t.*, p.name AS project_name, {score} AS text_score FROM decisions t{joins} "
        "JOIN projects p ON p.id = t.project_id")
    sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY text_score DESC, t.id LIMIT ?" if queries else ""
    return [_item(conn, row) for row in conn.execute(sql, [*queries, *params, *([TEXT_LIMIT] if queries else [])])]


def _item(conn: sqlite3.Connection, row: sqlite3.Row, score: float | None = None) -> dict[str, Any]:
    """One result row as a dict, with its rejected list decoded, its text score and its topics."""
    item = {k: row[k] for k in row.keys() if k not in ("rid", "text_score")}
    item["rejected"] = json.loads(item["rejected"])
    item["text_score"] = float(row["text_score"]) if score is None else score
    item["topics"] = ledger.topics_of(conn, item["project_id"], item["id"])
    return item


def _fallback_candidates(conn: sqlite3.Connection, scope: Scope, texts: list[tuple[str, str | None]],
                         clauses: list[str], params: list[Any]) -> list[dict[str, Any]]:
    """`candidates` without FTS5: score every row in Python, keep those passing the filters, then the best ones."""
    scores: dict[str, float] | None = None
    for text, column in texts:
        found = fallback_scores(conn, scope, text, column, limit=None)
        scores = found if scores is None else {k: v + found[k] for k, v in scores.items() if k in found}
    if not scores:
        return []
    sql = ("SELECT t.*, p.name AS project_name, 0.0 AS text_score FROM decisions t JOIN projects p "
           "ON p.id = t.project_id WHERE " + " AND ".join(clauses))
    rows = [r for r in conn.execute(sql, params).fetchall() if r["id"] in scores]
    rows.sort(key=lambda r: (-scores[r["id"]], r["id"]))
    return [_item(conn, r, scores[r["id"]]) for r in rows[:TEXT_LIMIT]]
