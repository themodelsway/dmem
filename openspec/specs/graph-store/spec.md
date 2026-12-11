# graph-store Specification

## Purpose

Hold the decision graph (decisions linked by problems, topics, contexts and chains) as derived tables in the database, every row tagged with its project, behind one storage contract. Commands then never depend on how the database is built, and a Postgres backend can be added later without changing behaviour.

## Requirements

### Requirement: Node and edge model
For each project, the database SHALL hold `Decision`, `Problem`, `Topic`, `Context`, `Actor` and `Source` records, with `ANSWERS`, `ABOUT`, `IN_CONTEXT`, `DECIDED_BY`, `PROPOSED_BY`, `FROM`, `SUPERSEDES`, `REAFFIRMS`, `DEPENDS_ON` and `PART_OF` links, as described in plan section 3. Projects and their bound folders live in the registry tables. A topic's parent is the key before its last `/` (`PART_OF`).

#### Scenario: Recorded decision is linked
- **WHEN** a decision with two topics is recorded from inside a git project
- **THEN** the database has the decision linked to a Problem, both topics, a Context, an Actor and a Source

### Requirement: Problem reuse within a project
A decision whose problem matches an existing Problem of the same project exactly, after case and whitespace are normalized, SHALL link to it. A draft MAY name a `problem_id`. Otherwise a new Problem SHALL be created in the project. A Problem is never shared between projects.

#### Scenario: Same problem twice in one project
- **WHEN** two decisions in one project have the problem `How should nodes sync records?` with different letter case
- **THEN** both link to one Problem of that project

### Requirement: Same problem across projects
The same problem answered in a referred project SHALL be found by exact normalized statement, within the scope the command may see (project-isolation).

#### Scenario: Same tech problem in two projects
- **WHEN** shareable `tech` decisions in projects A and B answer `How should nodes sync records?`, and A refers to B
- **THEN** `dmem trace` of A's decision lists B's under `same_problem_elsewhere`

### Requirement: Context resolution
A decision SHALL be placed in a Context of its project. The Context is named by the draft's `thread` when given, otherwise by the current git branch (read from `HEAD`), unless that branch is `main` or `master`. Otherwise the project's `general` context SHALL be used.

#### Scenario: Branch as context
- **WHEN** a decision without `thread` is recorded on branch `feature-x`
- **THEN** it is in the Context `feature-x` of the current project, and that Context's `started_at` is the time of its first decision

### Requirement: Full-text search
The database SHALL rank decisions by full-text relevance (BM25) over `title`, `problem` and `decision`, every search term matching as a prefix. SQLite FTS5 SHALL find the matching decisions; if FTS5 is missing from the running Python, they SHALL be matched without it, with the same scores, and status SHALL say so. No embedding model is needed.

#### Scenario: Keyword query
- **WHEN** a decision's title contains `refresh tokens` and `dmem recall --query "refresh token lifetime"` is run
- **THEN** that decision is among the results

#### Scenario: Same scores without FTS5
- **WHEN** the same query is run with and without FTS5 over the same decisions
- **THEN** both find the same decisions with the same scores

### Requirement: Scores from the decisions the search may see
Every statistic of a score (how many decisions, their average length, how many hold each term) SHALL come from the decisions the search may see, never from the whole database, so FTS5's own ranking SHALL NOT be used.

#### Scenario: A large unrelated project
- **WHEN** a project the search may not see holds many decisions using the search's words
- **THEN** the scores are the same as without that project

### Requirement: Topic hierarchy traversal
Looking up a topic SHALL include decisions about every topic below it through `PART_OF`, at any depth.

#### Scenario: Parent topic lookup
- **WHEN** decisions exist about `area-a/item-a` and `area-a/item-b`, and decisions are looked up by `area-a`
- **THEN** both decisions are returned

### Requirement: Shared contract suite
Every implementation of the storage contract SHALL pass one contract test suite. It covers applying events, re-applying without change, lookups, full-text search, traversals and the canonical dump. The suite runs against SQLite files and in-memory SQLite.

#### Scenario: Contract passes
- **WHEN** the contract suite runs against a database file and an in-memory database
- **THEN** every test passes, and both canonical dumps for the same events are identical
