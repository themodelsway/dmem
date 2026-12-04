# graph-store Specification

## Purpose

Hold the decision graph (decisions linked by problems, topics, contexts and chains) as derived tables inside each store, behind one storage contract. Commands then never depend on how the store is built, and a Postgres backend can be added later without changing behaviour.

## Requirements

### Requirement: Node and edge model
Each project store SHALL hold `Decision`, `Problem`, `Topic`, `Context`, `Actor` and `Source` records, with `ANSWERS`, `ABOUT`, `IN_CONTEXT`, `DECIDED_BY`, `PROPOSED_BY`, `FROM`, `SUPERSEDES`, `REAFFIRMS`, `DEPENDS_ON` and `PART_OF` links, as described in plan section 3. Projects and Paths live in the registry.

#### Scenario: Recorded decision is linked
- **WHEN** a decision with two topics is recorded from inside a git project
- **THEN** the project's store has the decision linked to a Problem, both topics, a Context, an Actor and a Source

### Requirement: Problem reuse within a project
A decision whose problem matches an existing Problem of the same project exactly, after case and whitespace are normalized, SHALL link to it. A draft MAY name a `problem_id`. Otherwise a new Problem SHALL be created in the project's store.

#### Scenario: Same problem twice in one project
- **WHEN** two decisions in one project have the problem `How should nodes sync records?` with different letter case
- **THEN** both link to one Problem in that project's store

### Requirement: Shared problems in the commons
A shareable `tech` decision SHALL also link to a shared Problem in the commons. That Problem is matched there by exact normalized statement, or created there. This is how the same problem answered in different projects becomes one lookup.

#### Scenario: Same tech problem in two projects
- **WHEN** shareable `tech` decisions in two projects answer `How should nodes sync records?`
- **THEN** the commons has one shared Problem linking both projections

### Requirement: Context resolution
A decision SHALL be placed in a Context of its project. The Context is named by the draft's `thread` when given, otherwise by the current git branch, unless that branch is the default branch. Otherwise the project's `general` context SHALL be used.

#### Scenario: Branch as context
- **WHEN** a decision without `thread` is recorded on branch `feature-x`
- **THEN** it is in the Context `feature-x` of the current project, and that Context's `started_at` is the time of its first decision

### Requirement: Full-text search
Each store SHALL rank decisions by full-text relevance (BM25) over `title`, `problem` and `decision`, using SQLite FTS5. If FTS5 is missing from the running Python, an equivalent built-in BM25 scorer SHALL be used, and status SHALL say so. No embedding model is needed.

#### Scenario: Keyword query
- **WHEN** a decision's title contains `refresh tokens` and `dmem recall --query "refresh token lifetime"` is run
- **THEN** that decision is among the results

### Requirement: Topic hierarchy traversal
Looking up a topic SHALL include decisions about every topic below it through `PART_OF`, to a depth of at least 4.

#### Scenario: Parent topic lookup
- **WHEN** decisions exist about `area-a/item-a` and `area-a/item-b`, and decisions are looked up by `area-a`
- **THEN** both decisions are returned

### Requirement: Shared contract suite
Every implementation of the storage contract SHALL pass one contract test suite. It covers applying events, re-applying without change, lookups, full-text search, traversals and the canonical dump. The suite runs against SQLite files and in-memory SQLite.

#### Scenario: Contract passes
- **WHEN** the contract suite runs against a file store and an in-memory store
- **THEN** every test passes, and both canonical dumps for the same events are identical
