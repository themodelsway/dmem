"""Finding decisions inside one store: full-text relevance, topic trees, and the shared filters.

Works on a project store (`decisions`) or the commons (`entries`). Text queries run the FTS match first, in a
materialized subquery, and only then join and filter (a direct join can make SQLite re-run the match per row).
Every other filter applies before the text limit, so the best `TEXT_LIMIT` matches are always matches that pass
every filter. Without FTS5 a built-in BM25 scorer gives the same kind of ranking.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any, Final

from dmem import project_store

TEXT_LIMIT: Final[int] = 200
TABLES: Final[dict[str, tuple[str, str]]] = {"project": ("decisions", "decisions_fts"), "commons": ("entries", "entries_fts")}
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


def has_fts(conn: sqlite3.Connection, kind: str) -> bool:
    """True when the store has its full-text index."""
    name = TABLES[kind][1]
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone() is not None


def match_scores(conn: sqlite3.Connection, kind: str, text: str, column: str | None = None,
                 limit: int = TEXT_LIMIT) -> dict[str, float]:
    """{id: relevance} (higher is better) for the best `limit` rows matching any term of `text`."""
    table, fts = TABLES[kind]
    if not has_fts(conn, kind):
        return fallback_scores(conn, kind, text, column, limit)
    query = fts_query(text, column)
    if query is None:
        return {}
    rows = conn.execute(f"""SELECT t.id, f.score FROM (SELECT rowid, bm25({fts}) AS score FROM {fts} WHERE {fts} MATCH ?
        ORDER BY score LIMIT ?) f JOIN {table} t ON t.rid = f.rowid""", (query, limit))
    return {row[0]: -float(row[1]) for row in rows}


def fallback_scores(conn: sqlite3.Connection, kind: str, text: str, column: str | None = None,
                    limit: int | None = TEXT_LIMIT) -> dict[str, float]:
    """BM25 computed in Python, for SQLite builds without FTS5 (same prefix-matching rule)."""
    wanted = terms(text)
    columns = [column] if column else ["title", "problem", "decision"]
    docs = {row[0]: re.findall(r"[a-z0-9]+", " ".join(c or "" for c in row[1:]).lower())
            for row in conn.execute(f"SELECT id, {', '.join(columns)} FROM {TABLES[kind][0]}")}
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


def topic_keys(conn: sqlite3.Connection, kind: str, key: str) -> list[str]:
    """The topic and every topic below it: through PART_OF in a project store, by key prefix in the commons."""
    if kind == "project":
        return project_store.descendants(conn, key)
    rows = conn.execute("SELECT DISTINCT topic_key FROM entry_topics WHERE topic_key = ? OR topic_key LIKE ? ESCAPE '\\'",
                        (key, key.replace("%", "\\%").replace("_", "\\_") + "/%"))
    return sorted(r[0] for r in rows)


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
    project_id: str | None = None
    exclude_projects: tuple[str, ...] = ()


def _where(kind: str, f: Filters, conn: sqlite3.Connection) -> tuple[list[str], list[Any]]:
    """SQL conditions and parameters for every filter except text."""
    clauses: list[str] = []
    params: list[Any] = []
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
        keys = topic_keys(conn, kind, f.topic) or [f.topic]
        link, col = ("decision_topics", "decision_id") if kind == "project" else ("entry_topics", "entry_id")
        clauses.append(f"t.id IN (SELECT {col} FROM {link} WHERE topic_key IN ({', '.join('?' * len(keys))}))")
        params += keys
    if f.same_problem:
        problems = "SELECT id FROM problems" if kind == "project" else "SELECT id FROM shared_problems"
        column = "problem_id" if kind == "project" else "shared_problem_id"
        clauses.append(f"t.{column} IN ({problems} WHERE norm = ?)")
        params.append(project_store.norm(f.same_problem))
    if kind == "commons" and f.project_id:
        clauses.append("t.project_id = ?")
        params.append(f.project_id)
    if kind == "commons" and f.exclude_projects:
        clauses.append(f"t.project_id NOT IN ({', '.join('?' * len(f.exclude_projects))})")
        params += list(f.exclude_projects)
    return clauses, params


def candidates(conn: sqlite3.Connection, kind: str, f: Filters) -> list[dict[str, Any]]:
    """Rows of this store that pass every filter, each with `text_score` (0 without a text filter) and `topics`.

    With a text filter, the best `TEXT_LIMIT` rows by text score among the rows that pass every other filter.
    """
    clauses, params = _where(kind, f, conn)
    texts = [(text, column) for text, column in ((f.query, None), (f.problem, "problem")) if text]
    if texts and not has_fts(conn, kind):
        return _fallback_candidates(conn, kind, texts, clauses, params)
    queries = [fts_query(text, column) for text, column in texts]
    if any(q is None for q in queries):
        return []
    table, fts = TABLES[kind]
    ctes = [f"m{i} AS MATERIALIZED (SELECT rowid, bm25({fts}) AS score FROM {fts} WHERE {fts} MATCH ?)"
            for i in range(len(queries))]
    joins = "".join(f" JOIN m{i} ON m{i}.rowid = t.rid" for i in range(len(queries)))
    score = " + ".join(f"-m{i}.score" for i in range(len(queries))) or "0.0"
    sql = (("WITH " + ", ".join(ctes) + " ") if ctes else "") + f"SELECT t.*, {score} AS text_score FROM {table} t{joins}"
    sql += (" WHERE " + " AND ".join(clauses) if clauses else "")
    sql += " ORDER BY text_score DESC, t.id LIMIT ?" if queries else ""
    return [_item(conn, kind, row) for row in conn.execute(sql, [*queries, *params, *([TEXT_LIMIT] if queries else [])])]


def _item(conn: sqlite3.Connection, kind: str, row: sqlite3.Row, score: float | None = None) -> dict[str, Any]:
    """One result row as a dict, with its rejected list decoded, its text score and its topics."""
    item = {k: row[k] for k in row.keys() if k not in ("rid", "text_score")}
    item["rejected"] = json.loads(item["rejected"])
    item["text_score"] = float(row["text_score"]) if score is None else score
    item["topics"] = entry_topics(conn, kind, item["id"])
    return item


def _fallback_candidates(conn: sqlite3.Connection, kind: str, texts: list[tuple[str, str | None]],
                         clauses: list[str], params: list[Any]) -> list[dict[str, Any]]:
    """`candidates` without FTS5: score every row in Python, keep those passing the filters, then the best ones."""
    scores: dict[str, float] | None = None
    for text, column in texts:
        found = fallback_scores(conn, kind, text, column, limit=None)
        scores = found if scores is None else {k: v + found[k] for k, v in scores.items() if k in found}
    if not scores:
        return []
    sql = f"SELECT * FROM {TABLES[kind][0]} t" + (" WHERE " + " AND ".join(clauses) if clauses else "")
    rows = [r for r in conn.execute(sql, params).fetchall() if r["id"] in scores]
    rows.sort(key=lambda r: (-scores[r["id"]], r["id"]))
    return [_item(conn, kind, r, scores[r["id"]]) for r in rows[:TEXT_LIMIT]]


def entry_topics(conn: sqlite3.Connection, kind: str, item_id: str) -> list[str]:
    """The topics of one row, primary first."""
    if kind == "project":
        return project_store.topics_of(conn, item_id)
    primary = conn.execute("SELECT primary_topic FROM entries WHERE id = ?", (item_id,)).fetchone()
    keys = sorted(r[0] for r in conn.execute("SELECT topic_key FROM entry_topics WHERE entry_id = ?", (item_id,)))
    first = str(primary[0]) if primary else ""
    return ([first] if first in keys else []) + [k for k in keys if k != first]
