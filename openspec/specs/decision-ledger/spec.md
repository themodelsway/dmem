# decision-ledger Specification

## Purpose

Keep one append-only `events` table in the SQLite database as the single source of truth, each event tagged with its project. Everything else in the database is derived from it and can be rebuilt, and a later move to another engine (such as Postgres) means replaying events, not migrating data.

## Requirements

### Requirement: Every change is an event
Every change to stored data SHALL be written as one row in the `events` table, tagged with the project it belongs to: record, edit, deprecate, retract, link, confirm, prune, project created, folder bound or released, and project setting. Derived tables SHALL be changed only by applying events.

#### Scenario: Record writes an event
- **WHEN** `dmem record -` stores a decision
- **THEN** the project's `events` table has a new row of type `decision.recorded` that carries the decision's id and fields

### Requirement: Event envelope
Each event SHALL carry a schema version, an event id that sorts by time, a UTC timestamp, a type and a JSON data object. Every id that the event creates SHALL be inside the event, so that replay never generates new ids.

#### Scenario: Replay keeps ids
- **WHEN** the derived tables are rebuilt from the events
- **THEN** every decision, problem, topic and context has the same id it had before

### Requirement: One transaction per change
An event and all the derived rows it causes SHALL be written in one SQLite transaction. Either both are stored or neither is.

#### Scenario: Failure during apply
- **WHEN** applying an event fails partway, for example on a constraint violation
- **THEN** neither the event nor any derived row is stored, and the command reports the failure

### Requirement: Events are append-only
Stored events SHALL NOT be updated or deleted. The database SHALL refuse such changes itself, with triggers. Only prune, and restoring one project from a backup, may remove events, explicitly, inside one transaction that restores the triggers before it commits. Event sequence numbers are never reused.

#### Scenario: Attempt to rewrite history
- **WHEN** any code path issues an UPDATE or DELETE on the `events` table outside prune
- **THEN** SQLite aborts the statement and the event is unchanged

### Requirement: Concurrent writers
Two `dmem` processes writing to the database SHALL both succeed. The second waits for the first, up to a busy timeout of at least 5 seconds. A writer SHALL check its change against the latest committed state inside its own transaction.

#### Scenario: Two sessions record at once
- **WHEN** two sessions in the same project record a decision at the same moment
- **THEN** both decisions are stored as separate events, and neither command fails

#### Scenario: Link to a decision retracted a moment ago
- **WHEN** session A retracts D-7F3K, and session B then records a draft that supersedes D-7F3K
- **THEN** B sees A's change inside its transaction, refuses the draft, and names the retracted id

### Requirement: Readers are not blocked
Commands that only read SHALL NOT wait for writers. They SHALL see every change committed before they started.

#### Scenario: Read during a write
- **WHEN** `dmem recall` runs while another session is recording
- **THEN** it returns without waiting, with every decision committed before it started

### Requirement: Deterministic rebuild
`dmem rebuild` SHALL clear the current project's derived decision rows and replay its events in order; `dmem rebuild --all` SHALL do so for the whole database. A canonical dump of the derived tables SHALL be byte-identical before and after.

#### Scenario: Rebuild gives identical tables
- **WHEN** decisions are recorded, edited, linked, deprecated and retracted, and then `dmem rebuild` is run
- **THEN** the canonical dump before and after the rebuild is byte-identical

### Requirement: Damaged database detection
When the database cannot be opened or fails SQLite's integrity check, the command SHALL stop with one line naming the file and suggesting `dmem restore`. It SHALL NOT modify the file.

#### Scenario: Corrupt database
- **WHEN** the database file is damaged
- **THEN** commands exit 1 with the file named and `dmem restore` suggested
