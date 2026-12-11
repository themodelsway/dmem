# decision-recall Specification

## Purpose

Bring decisions back out in the smallest form that is useful: ranked listings, cards and traces in a JSON envelope, all held to a budget. Decisions from other projects are labelled so that the agent uses them only for technical reasoning and never carries their business details into the current project.

## Requirements

### Requirement: Response envelope
Each JSON response SHALL be an object with `dmem` (format version), `kind` (command name), `project` (id and name of the current project, or null), `items` and `more` (the command for the next page, or null).

#### Scenario: Envelope fields
- **WHEN** `dmem recall --topic area-a` is run inside a project
- **THEN** the JSON has `dmem`, `kind: "recall"`, `project`, `items` and `more`

### Requirement: Item origin
Every item SHALL carry `origin`: `this-project` or `other-project`. An `other-project` item SHALL also carry `project` (the name of its project). A `this-project` item SHALL NOT carry `project`.

#### Scenario: Mixed origins
- **WHEN** a recall returns one decision from the current project and one from `project-b`
- **THEN** the first has `origin: "this-project"` and no `project`, and the second has `origin: "other-project"` and `project: "project-b"`

### Requirement: Direction of use on other-project items
Every `other-project` item SHALL carry `"direction_of_use": "only for tech and reasoning reference"`. A `this-project` item SHALL NOT carry `direction_of_use`.

#### Scenario: Other-project item labelled
- **WHEN** an item comes from another project
- **THEN** it has `direction_of_use` with exactly that text

### Requirement: Ensure line when other projects appear
When at least one item is `other-project`, the response SHALL carry one top-level `"ensure": "No business or project-specific details from other projects are merged into this project or your memory."`. When no item is `other-project`, `ensure` SHALL be absent.

#### Scenario: Only this project
- **WHEN** every item in a response is `this-project`
- **THEN** the JSON has no `ensure` key, and no item has `direction_of_use`

#### Scenario: Other project present
- **WHEN** one of five items is `other-project`
- **THEN** the JSON has exactly one `ensure` key with exactly that text

### Requirement: Text form carries the same labels
In `--format text`, the `ensure` text SHALL be the first line when present, and each `other-project` line SHALL end with `(reference only: <project>)`.

#### Scenario: Text with another project
- **WHEN** `dmem recall --topic area-a/item-a --format text` returns an item from `project-b`
- **THEN** the first line is the ensure text, and that item's line ends with `(reference only: project-b)`

### Requirement: L1 line format
A text listing line SHALL show the short id, the decision date at its precision, the decider (`u`, `a` or `u+a`), the primary topic and the title, and SHALL fit in 120 characters (plus the reference suffix). Unreviewed, superseded or deprecated decisions SHALL carry a marker.

#### Scenario: Listing line
- **WHEN** a confirmed this-project decision is listed as text
- **THEN** its line reads like `D-7F3K 2026-11-27 u+a [area-a/item-a] Option A for sync: each node polls once a minute`

### Requirement: Decision card
`dmem show ID` SHALL return every field of the decision: title, problem, decision, why, context, consequences, rejected, decider and date, validity, topics, scope, project and context, source pointer, status, supersedes and superseded-by links, and any deprecation note. No raw source text SHALL be included.

#### Scenario: Show a superseded decision
- **WHEN** `dmem show 7F3K` is run for a decision that D-9Q1C superseded
- **THEN** the card includes `status: superseded`, its `valid_until`, and `superseded_by: D-9Q1C`

### Requirement: Show history
`dmem show ID --history` SHALL add the decision's events in order (record, edits with earlier values, links, deprecate or retract), each with its time.

#### Scenario: History of an edited decision
- **WHEN** `dmem show 7F3K --history` is run after one edit
- **THEN** the history lists the recording and the edit, with the earlier and the new value

### Requirement: Recall filters
`dmem recall` SHALL filter by any combination of `--project`, `--topic` (subtopics included), `--problem TEXT`, `--query TEXT`, `--since`/`--until` (date or year-month) and `--status` (`accepted` by default, `superseded`, `deprecated`, `retracted` or `any`). With no filter it SHALL list the current project's decisions.

#### Scenario: Topic and time
- **WHEN** `dmem recall --topic area-a --since 2026-11` is run
- **THEN** only accepted decisions about `area-a` or its subtopics, decided in or after November 2026, are listed, from this project and from the shared decisions of the referred projects

#### Scenario: Month precision in a range
- **WHEN** a decision has precision `month` for `2026-10`, and `--since 2026-10-15` is given
- **THEN** it is included, because its month overlaps the range

### Requirement: Filters before limits
Every recall filter SHALL apply before any limit: with a text filter, the 200 best text matches SHALL be taken from the decisions that pass every other filter, each scored only against the decisions the command can see.

#### Scenario: Weak text match that passes every filter
- **WHEN** more than 200 decisions match `--query queue`, and the only one about `topic-z` matches it weakly
- **THEN** `dmem recall --query queue --topic topic-z` lists that decision

### Requirement: The newest matches are scored
Recall SHALL score at most the 10,000 newest text matches of each project (by decision time, then the later recorded); when a project had more, the response SHALL carry a `note` saying so. `dmem check` SHALL score every match.

#### Scenario: More text matches than the cap
- **WHEN** a project has more than 10,000 decisions matching `--query queue`
- **THEN** recall ranks only its 10,000 newest matches, and the response's `note` says the matches were cut to the newest and how to narrow the search

### Requirement: Cross-project results are shared decisions of referred projects
Items from other projects SHALL be only shareable `tech` decisions (project-isolation, What a command sees), and only from the projects the workspace refers to that pass the checks on that run (project-isolation, Referred projects). From inside project B, naming a referred project A with `--project` SHALL return only A's shared decisions; naming a project B does not refer to SHALL fail and point to `dmem ui`.

#### Scenario: Naming another project
- **WHEN** `dmem recall --project A` is run from inside project B
- **THEN** only A's shared decisions are listed, each marked `other-project`

#### Scenario: Show by id from another project
- **WHEN** `dmem show` names a `project`-scope decision of project A from inside project B
- **THEN** the exit status is 1, and stderr says that no decision with that id is visible here

### Requirement: As-of recall
`dmem recall --as-of DATE` SHALL return the decisions that were in effect on that date (`valid_from` on or before it, and `valid_until` empty or after it), excluding retracted ones, regardless of their current status.

#### Scenario: Stance in March
- **WHEN** a decision valid from 2026-01-10 was superseded on 2026-06-01, and `--as-of 2026-03-15` is given
- **THEN** that decision is returned, and its replacement is not

### Requirement: Ranking without embeddings
Recall results SHALL list the current project's decisions before other projects' decisions. Within each group they SHALL be ranked by a weighted score of text match (BM25), topic match, recency (with a half-life), and `confirmed` over `unreviewed`. The weights SHALL be read from `config.json`, with defaults written by `dmem init`.

#### Scenario: Current project first
- **WHEN** a decision of a referred project matches a query better than one of the current project
- **THEN** the current project's decision is listed first

### Requirement: Budget and paging
Listings SHALL return at most `--budget N` items (default 10) and accept `--page N`. When more items exist, `more` (and the last text line) SHALL give the exact command for the next page.

#### Scenario: More results
- **WHEN** 22 decisions match `--topic area-a/item-a` with the default budget
- **THEN** 10 items are returned and `more` is `dmem recall --topic area-a/item-a --page 2`

### Requirement: Trace a decision
`dmem trace ID [--depth N]` SHALL return the decision's card, followed by its supersedes chain in both directions, the decisions it depends on and that depend on it, reaffirmations, and the referred projects' shared decisions answering the same problem (exact normalized statement).

#### Scenario: Supersedes chain
- **WHEN** C supersedes B and B supersedes A, and `dmem trace C` is run
- **THEN** the response has C's card, then B and A, in order, under `supersedes`

### Requirement: First context of a topic
`dmem trace --topic T` SHALL name where topic T (or a topic under it) first appeared among the decisions the current project can see, with that decision's card, followed by later ones in date order, within the budget. For this project it names the Context; for another project it names only the project.

#### Scenario: Topic first seen in this project
- **WHEN** `area-a/item-b` first appeared in this project's context `auth-setup`
- **THEN** `dmem trace --topic area-a/item-b` names `auth-setup` and shows that decision's card

#### Scenario: Topic first seen in another project
- **WHEN** `area-a/item-b` first appeared in a shareable `tech` decision of project A
- **THEN** the trace names project A, without any context or thread name, and marks the item `other-project` with `direction_of_use`

### Requirement: Export
`dmem export --format jsonl|md|adr` SHALL write the current project's decisions of every status, each marked: `jsonl` one object per decision, `md` one document, and `adr` one Markdown file per decision into the `-o` folder, with the sections Status, Context, Decision, Consequences and Alternatives considered. `--all` SHALL add the shared decisions of the referred projects visible on this run, and nothing of any other project (project-isolation).

#### Scenario: Export with the referred projects
- **WHEN** `dmem export --all --format jsonl -o out.jsonl` runs in A, which refers to B, while C also exists
- **THEN** the file holds A's decisions and B's shared tech decisions, and none of C's

#### Scenario: ADR files for this project
- **WHEN** `dmem export --format adr -o docs/adr` is run inside a project
- **THEN** one Markdown file per decision of that project is written, with title, status, context, decision, consequences and considered options, and with supersedes links between the files

### Requirement: Show several decisions
`dmem show` SHALL accept one or more ids and return the card of each, in the order given. When any id is unknown or ambiguous, it SHALL return nothing, report each bad id on its own line, and exit 1. `--history` SHALL apply to every id.

#### Scenario: Two ids
- **WHEN** `dmem show 7F3K 9Q2M` is run and both exist
- **THEN** both cards are returned, 7F3K first

#### Scenario: One unknown id
- **WHEN** `dmem show 7F3K ZZZZ` is run and ZZZZ does not exist
- **THEN** no card is returned, stderr names ZZZZ, and the exit status is 1

### Requirement: Topic list
`dmem topics [--prefix P]` SHALL list the topic keys of the decisions the current project can see: its own and the shared tech decisions of the referred projects. Each key comes with the number of accepted decisions under it, sorted by key. `--prefix P` SHALL keep only keys equal to P or under it.

#### Scenario: Own and shared topics
- **WHEN** this project has decisions under `area-a/item-a`, and another project shares a tech decision under `area-b`
- **THEN** both keys are listed with their counts

#### Scenario: Other project's private topic
- **WHEN** another project has a `project`-scope decision under `area-c`
- **THEN** `area-c` is not listed

#### Scenario: Prefix
- **WHEN** `dmem topics --prefix area-a` is run
- **THEN** only `area-a` and keys under it are listed

### Requirement: Review filter
`dmem recall --review confirmed|unreviewed` SHALL keep only decisions in that review state. It combines with every other filter.

#### Scenario: Still to review
- **WHEN** a project has 2 unreviewed and 3 confirmed decisions
- **THEN** `dmem recall --review unreviewed` lists exactly the 2
