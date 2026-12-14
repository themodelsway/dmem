"""Table definitions of the one database file, and its schema version.

  events        the source of truth for every project: one append-only log, each event tagged with its project
  meta          settings of the file itself
  project_meta  per-project state that is not an event (harvest progress)
  derived       projects and their folders, and every project's decision graph and full-text index

Every table that holds a project's content carries `project_id`; only the scoping layer (`dmem.ledger` and
`dmem.search`) reads them, and every read names the projects it may see (project-isolation spec). Derived tables
are dropped and rebuilt from the events when the version changes (design D14); the events table itself only changes
through numbered migrations, and never loses events.
"""
from __future__ import annotations

import sqlite3
from typing import Final

VERSION: Final[int] = 3   # 3: a replayed confirmation makes the user an agent decision's approver

EVENTS: Final[str] = """
CREATE TABLE IF NOT EXISTS events(
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  id TEXT NOT NULL UNIQUE,
  v INTEGER NOT NULL,
  at TEXT NOT NULL,
  type TEXT NOT NULL,
  project_id TEXT NOT NULL,
  subject TEXT,
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_project ON events(project_id, seq);
CREATE INDEX IF NOT EXISTS events_subject ON events(subject);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
  BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
  BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS project_meta(project_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
  PRIMARY KEY(project_id, key));
"""

# The registry part: which projects exist and which folder is bound to which project (no decision content).
REGISTRY: Final[dict[str, str]] = {
    "projects": """CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, sharing TEXT NOT NULL,
      first_seen TEXT NOT NULL)""",
    "folders": """CREATE TABLE folders(path TEXT PRIMARY KEY, project_id TEXT NOT NULL, bound_at TEXT NOT NULL,
      seq INTEGER NOT NULL)""",
}

# The ledger part: every project's decisions, each row tagged with its project.
LEDGER: Final[dict[str, str]] = {
    "problems": """CREATE TABLE problems(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, statement TEXT NOT NULL,
      norm TEXT NOT NULL, UNIQUE(project_id, norm))""",
    "contexts": """CREATE TABLE contexts(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT NOT NULL,
      started_at TEXT NOT NULL, UNIQUE(project_id, name))""",
    "sources": """CREATE TABLE sources(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT,
      hash TEXT)""",
    "actors": """CREATE TABLE actors(project_id TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL,
      name TEXT NOT NULL, model TEXT, PRIMARY KEY(project_id, id))""",
    "decisions": """CREATE TABLE decisions(
      rid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, project_id TEXT NOT NULL, title TEXT NOT NULL,
      problem TEXT NOT NULL, problem_id TEXT NOT NULL, decision TEXT NOT NULL, why TEXT NOT NULL, context TEXT,
      consequences TEXT, rejected TEXT NOT NULL, scope TEXT NOT NULL, status TEXT NOT NULL, review TEXT NOT NULL,
      decided_by TEXT NOT NULL, approved_by TEXT, decided_at TEXT NOT NULL, precision TEXT NOT NULL,
      decided_start TEXT NOT NULL, decided_end TEXT NOT NULL, valid_until TEXT, recorded_at TEXT NOT NULL,
      context_id TEXT NOT NULL, source_id TEXT NOT NULL, note TEXT, primary_topic TEXT NOT NULL,
      words INTEGER NOT NULL DEFAULT 0, problem_words INTEGER NOT NULL DEFAULT 0)""",
    "decision_topics": """CREATE TABLE decision_topics(project_id TEXT NOT NULL, decision_id TEXT NOT NULL,
      topic_key TEXT NOT NULL, role TEXT NOT NULL, PRIMARY KEY(decision_id, topic_key))""",
    "decision_actors": """CREATE TABLE decision_actors(project_id TEXT NOT NULL, decision_id TEXT NOT NULL,
      actor_id TEXT NOT NULL, role TEXT NOT NULL, PRIMARY KEY(decision_id, actor_id, role))""",
    "links": """CREATE TABLE links(project_id TEXT NOT NULL, from_id TEXT NOT NULL, kind TEXT NOT NULL,
      to_id TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(from_id, kind, to_id))""",
    "decision_history": """CREATE TABLE decision_history(project_id TEXT NOT NULL, decision_id TEXT NOT NULL,
      seq INTEGER NOT NULL, event_id TEXT NOT NULL, at TEXT NOT NULL, change TEXT NOT NULL,
      PRIMARY KEY(decision_id, seq, change))""",
}

DERIVED: Final[dict[str, str]] = {**REGISTRY, **LEDGER}

INDEXES: Final[str] = """
CREATE INDEX folders_project ON folders(project_id, seq);
CREATE INDEX decisions_project ON decisions(project_id, status, decided_start);
CREATE INDEX decision_topics_topic ON decision_topics(project_id, topic_key);
CREATE INDEX links_to ON links(to_id);
CREATE INDEX sources_hash ON sources(project_id, hash);
CREATE VIRTUAL TABLE decisions_fts USING fts5(title, problem, decision, content='decisions', content_rowid='rid');
CREATE TRIGGER decisions_ai AFTER INSERT ON decisions BEGIN
  INSERT INTO decisions_fts(rowid, title, problem, decision) VALUES (new.rid, new.title, new.problem, new.decision);
END;
CREATE TRIGGER decisions_ad AFTER DELETE ON decisions BEGIN
  INSERT INTO decisions_fts(decisions_fts, rowid, title, problem, decision)
  VALUES ('delete', old.rid, old.title, old.problem, old.decision);
END;
CREATE TRIGGER decisions_au AFTER UPDATE OF title, problem, decision ON decisions BEGIN
  INSERT INTO decisions_fts(decisions_fts, rowid, title, problem, decision)
  VALUES ('delete', old.rid, old.title, old.problem, old.decision);
  INSERT INTO decisions_fts(rowid, title, problem, decision) VALUES (new.rid, new.title, new.problem, new.decision);
END;
"""

FTS_TABLE: Final[str] = "decisions_fts"


def create_events(conn: sqlite3.Connection) -> None:
    """Create the events, meta and project_meta tables and the append-only triggers (inside the caller's
    transaction)."""
    _run_script(conn, EVENTS)


def lift_append_only(conn: sqlite3.Connection) -> None:
    """Drop the append-only triggers inside the caller's transaction. Only prune and a one-project restore call
    this, and they restore them with `create_events` before the same transaction commits."""
    conn.execute("DROP TRIGGER IF EXISTS events_no_update")
    conn.execute("DROP TRIGGER IF EXISTS events_no_delete")


class _Fts:
    """Whether this Python's SQLite has the FTS5 module (checked once)."""

    available: bool | None = None


def fts5_available() -> bool:
    """True when SQLite here can create FTS5 tables (without it, search uses the built-in BM25 scorer)."""
    if _Fts.available is None:
        probe = sqlite3.connect(":memory:")
        try:
            probe.execute("CREATE VIRTUAL TABLE probe USING fts5(x)")
            _Fts.available = True
        except sqlite3.OperationalError:
            _Fts.available = False
        finally:
            probe.close()
    return _Fts.available


def create_derived(conn: sqlite3.Connection) -> None:
    """Create the derived tables and indexes, and (where FTS5 exists) the full-text index and its triggers, inside
    the caller's transaction."""
    for ddl in DERIVED.values():
        conn.execute(ddl)
    script = INDEXES if fts5_available() else INDEXES[:INDEXES.index("CREATE VIRTUAL TABLE")]
    _run_script(conn, script)


def drop_derived(conn: sqlite3.Connection) -> None:
    """Drop every derived table, with the full-text index (inside the caller's transaction)."""
    conn.execute(f"DROP TABLE IF EXISTS {FTS_TABLE}")
    for table in reversed(list(DERIVED)):
        conn.execute(f"DROP TABLE IF EXISTS {table}")


def _run_script(conn: sqlite3.Connection, script: str) -> None:
    """Execute a script of statements one by one (keeps the caller's transaction; triggers hold `;` inside)."""
    buffer: list[str] = []
    for line in script.strip().splitlines():
        buffer.append(line)
        text = "\n".join(buffer).strip()
        if text.endswith(";") and (not text.upper().startswith("CREATE TRIGGER") or text.upper().endswith("END;")):
            conn.execute(text)
            buffer = []
    if "\n".join(buffer).strip():
        conn.execute("\n".join(buffer))


def derived_tables() -> list[str]:
    """The derived tables, in creation order (for dumps and rebuilds)."""
    return list(DERIVED)
