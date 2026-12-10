"""Table definitions for the three kinds of store, and their schema versions.

  project   events (source of truth) + derived decision graph + full-text index
  registry  events (source of truth) + derived projects and paths
  commons   derived only: the shareable tech projection of every sharing project

Derived tables are dropped and rebuilt from events when their version changes (design D14); the events table
itself only changes through numbered migrations, and never loses events.
"""
from __future__ import annotations

import sqlite3
from typing import Final

KINDS: Final[tuple[str, ...]] = ("project", "registry", "commons")
VERSION: Final[dict[str, int]] = {"project": 3, "registry": 2, "commons": 1}
# Meta key in a project store: how far its projection into the commons is complete. Deleted when the store's
# derived tables are rebuilt, since a replay under new rules can change what the commons should hold.
PROJECTION_MARKER: Final[str] = "commons_marker"

EVENTS: Final[str] = """
CREATE TABLE IF NOT EXISTS events(
  seq INTEGER PRIMARY KEY,
  id TEXT NOT NULL UNIQUE,
  v INTEGER NOT NULL,
  at TEXT NOT NULL,
  type TEXT NOT NULL,
  subject TEXT,
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_subject ON events(subject);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
  BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
  BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

PROJECT_DERIVED: Final[dict[str, str]] = {
    "problems": "CREATE TABLE problems(id TEXT PRIMARY KEY, statement TEXT NOT NULL, norm TEXT NOT NULL UNIQUE)",
    "contexts": "CREATE TABLE contexts(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, started_at TEXT NOT NULL)",
    "sources": "CREATE TABLE sources(id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, hash TEXT)",
    "actors": "CREATE TABLE actors(id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, model TEXT)",
    "decisions": """CREATE TABLE decisions(
      rid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, title TEXT NOT NULL, problem TEXT NOT NULL,
      problem_id TEXT NOT NULL REFERENCES problems(id), decision TEXT NOT NULL, why TEXT NOT NULL, context TEXT,
      consequences TEXT, rejected TEXT NOT NULL, scope TEXT NOT NULL, status TEXT NOT NULL, review TEXT NOT NULL,
      decided_by TEXT NOT NULL, approved_by TEXT, decided_at TEXT NOT NULL, precision TEXT NOT NULL,
      decided_start TEXT NOT NULL, decided_end TEXT NOT NULL, valid_until TEXT, recorded_at TEXT NOT NULL,
      context_id TEXT NOT NULL REFERENCES contexts(id), source_id TEXT NOT NULL REFERENCES sources(id), note TEXT,
      primary_topic TEXT NOT NULL)""",
    "topics": "CREATE TABLE topics(key TEXT PRIMARY KEY)",
    "topic_parents": "CREATE TABLE topic_parents(child TEXT NOT NULL, parent TEXT NOT NULL, PRIMARY KEY(child, parent))",
    "decision_topics": """CREATE TABLE decision_topics(decision_id TEXT NOT NULL, topic_key TEXT NOT NULL,
      role TEXT NOT NULL, PRIMARY KEY(decision_id, topic_key))""",
    "decision_actors": """CREATE TABLE decision_actors(decision_id TEXT NOT NULL, actor_id TEXT NOT NULL,
      role TEXT NOT NULL, PRIMARY KEY(decision_id, actor_id, role))""",
    "links": """CREATE TABLE links(from_id TEXT NOT NULL, kind TEXT NOT NULL, to_id TEXT NOT NULL, at TEXT NOT NULL,
      PRIMARY KEY(from_id, kind, to_id))""",
    "decision_history": """CREATE TABLE decision_history(decision_id TEXT NOT NULL, seq INTEGER NOT NULL,
      event_id TEXT NOT NULL, at TEXT NOT NULL, change TEXT NOT NULL, PRIMARY KEY(decision_id, seq, change))""",
}

PROJECT_INDEXES: Final[str] = """
CREATE INDEX decisions_status ON decisions(status, decided_start);
CREATE INDEX decision_topics_topic ON decision_topics(topic_key);
CREATE INDEX links_to ON links(to_id);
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

REGISTRY_DERIVED: Final[dict[str, str]] = {
    "projects": """CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, roots TEXT NOT NULL,
      remote TEXT, strength TEXT NOT NULL, sharing TEXT NOT NULL, first_seen TEXT NOT NULL)""",
    "paths": """CREATE TABLE paths(project_id TEXT NOT NULL REFERENCES projects(id), path TEXT NOT NULL,
      first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, last_seq INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(project_id, path))""",
}

REGISTRY_INDEXES: Final[str] = "CREATE INDEX paths_path ON paths(path);"

COMMONS_TABLES: Final[dict[str, str]] = {
    "shared_problems": "CREATE TABLE shared_problems(id TEXT PRIMARY KEY, statement TEXT NOT NULL, norm TEXT NOT NULL UNIQUE)",
    "entries": """CREATE TABLE entries(
      rid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, project_id TEXT NOT NULL, project_name TEXT NOT NULL,
      title TEXT NOT NULL, problem TEXT NOT NULL, shared_problem_id TEXT NOT NULL REFERENCES shared_problems(id),
      decision TEXT NOT NULL, why TEXT NOT NULL, context TEXT, consequences TEXT, rejected TEXT NOT NULL,
      status TEXT NOT NULL, review TEXT NOT NULL, decided_by TEXT NOT NULL, approved_by TEXT, decided_at TEXT NOT NULL,
      precision TEXT NOT NULL, decided_start TEXT NOT NULL, decided_end TEXT NOT NULL, valid_until TEXT,
      primary_topic TEXT NOT NULL)""",
    "entry_topics": """CREATE TABLE entry_topics(entry_id TEXT NOT NULL, topic_key TEXT NOT NULL,
      PRIMARY KEY(entry_id, topic_key))""",
    "entry_links": """CREATE TABLE entry_links(from_id TEXT NOT NULL, kind TEXT NOT NULL, to_id TEXT NOT NULL,
      PRIMARY KEY(from_id, kind, to_id))""",
    "meta": "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)",
}

COMMONS_INDEXES: Final[str] = """
CREATE INDEX entries_project ON entries(project_id);
CREATE INDEX entries_problem ON entries(shared_problem_id);
CREATE INDEX entry_topics_topic ON entry_topics(topic_key);
CREATE VIRTUAL TABLE entries_fts USING fts5(title, problem, decision, content='entries', content_rowid='rid');
CREATE TRIGGER entries_ai AFTER INSERT ON entries BEGIN
  INSERT INTO entries_fts(rowid, title, problem, decision) VALUES (new.rid, new.title, new.problem, new.decision);
END;
CREATE TRIGGER entries_ad AFTER DELETE ON entries BEGIN
  INSERT INTO entries_fts(entries_fts, rowid, title, problem, decision)
  VALUES ('delete', old.rid, old.title, old.problem, old.decision);
END;
"""

DERIVED: Final[dict[str, dict[str, str]]] = {"project": PROJECT_DERIVED, "registry": REGISTRY_DERIVED,
                                             "commons": COMMONS_TABLES}
INDEXES: Final[dict[str, str]] = {"project": PROJECT_INDEXES, "registry": REGISTRY_INDEXES, "commons": COMMONS_INDEXES}
FTS_TABLES: Final[dict[str, str]] = {"project": "decisions_fts", "commons": "entries_fts"}


def has_events(kind: str) -> bool:
    """True for the store kinds whose source of truth is an events table."""
    return kind != "commons"


def create_events(conn: sqlite3.Connection) -> None:
    """Create the events and meta tables and the append-only triggers (inside the caller's transaction)."""
    _run_script(conn, EVENTS)


def lift_append_only(conn: sqlite3.Connection) -> None:
    """Drop the append-only triggers inside the caller's transaction. Only prune calls this, and it restores them
    with `create_events` before the same transaction commits."""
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


def create_derived(conn: sqlite3.Connection, kind: str) -> None:
    """Create the derived tables and indexes, and (where FTS5 exists) the full-text index and its triggers, inside
    the caller's transaction."""
    for ddl in DERIVED[kind].values():
        conn.execute(ddl)
    script = INDEXES[kind]
    if not fts5_available() and kind in FTS_TABLES:
        script = script[:script.index("CREATE VIRTUAL TABLE")]
    _run_script(conn, script)


def drop_derived(conn: sqlite3.Connection, kind: str) -> None:
    """Drop every derived table of the kind, with its full-text index (inside the caller's transaction)."""
    fts = FTS_TABLES.get(kind)
    if fts:
        conn.execute(f"DROP TABLE IF EXISTS {fts}")
    for table in reversed(list(DERIVED[kind])):
        if kind == "commons" or table != "meta":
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


def derived_tables(kind: str) -> list[str]:
    """The derived tables of a kind, in creation order (for dumps and rebuilds)."""
    return [t for t in DERIVED[kind] if t != "meta"]
