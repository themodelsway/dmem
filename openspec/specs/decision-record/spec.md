# decision-record Specification

## Purpose

Define what a decision is: a small, self-contained record in the shape of a Nygard Architecture Decision Record (title, status, context, decision, consequences), plus who decided and who approved. It has hard length limits, a status lifecycle, and a period during which it was in effect. This keeps memory crisp and keeps raw transcript text out of it.

## Requirements

### Requirement: Link recorded decisions
`dmem link ID` with exactly one of `--supersedes OTHER`, `--depends-on OTHER` or `--reaffirms OTHER` SHALL link two recorded decisions. The rules SHALL match links at record time: same project, target not retracted, and a supersede makes the target `superseded` and closes its `valid_until` at the time of ID (from an unreviewed ID, once ID is confirmed). A decision SHALL NOT link to itself, and a link that already exists SHALL NOT be added twice.

#### Scenario: Supersede after recording
- **WHEN** decisions 7F3K and 9Q2M of one project exist and `dmem link 9Q2M --supersedes 7F3K` is run
- **THEN** 7F3K is `superseded` with `valid_until` at the decision time of 9Q2M, and each card shows the other

#### Scenario: Link into another project
- **WHEN** ID belongs to project B and OTHER to project A
- **THEN** nothing changes, stderr says that links stay within one project, and the exit status is 1

#### Scenario: Link to itself
- **WHEN** `dmem link 7F3K --depends-on 7F3K` is run
- **THEN** nothing changes and stderr says a decision cannot link to itself

#### Scenario: Repeated link
- **WHEN** the same `dmem link` command is run twice
- **THEN** the second run changes nothing, says the link exists, and exits 0

### Requirement: Decision fields
A decision SHALL have `title`, `problem`, `context`, `decision`, `why`, `decided_by` and 1–6 `topics`. `context` SHALL explain the situation so that a reader new to the project understands the decision without other sources. It MAY have `approved_by`, `scope`, `consequences`, `rejected`, `thread`, `actors`, `decided_at` with `precision`, `source` and `links`. `dmem` SHALL set `id`, `recorded_at`, `status`, `review`, `valid_from` and `valid_until`.

#### Scenario: Minimal record
- **WHEN** `dmem record -` receives JSON with only the required fields
- **THEN** a decision is stored with `scope: project`, `status: accepted`, `review: confirmed`, `source.kind: manual`, `decided_at` set to now with precision `exact`, `valid_from` equal to `decided_at` and no `valid_until`, and its id is printed

#### Scenario: Missing required field
- **WHEN** the input has no `why`
- **THEN** nothing is stored, stderr says `why is required`, and the exit status is 1

### Requirement: Field length limits
`dmem` SHALL refuse a field longer than its limit: title 80, problem 160, context 500, decision 200, why 280, consequences 300, thread 120 characters; `rejected` at most 3 items of 80 characters each. Length is counted in Unicode characters after whitespace is collapsed.

#### Scenario: Over-long why
- **WHEN** `why` is 412 characters
- **THEN** nothing is stored and stderr says `why is 412 characters; keep it to 280 (2-3 lines)`

#### Scenario: Too many rejected alternatives
- **WHEN** `rejected` has 4 items
- **THEN** nothing is stored and stderr says that `rejected` allows at most 3 items

### Requirement: Whitespace normalization
Before validation, `dmem` SHALL trim every text field and collapse each run of whitespace, including newlines, to a single space. An empty value SHALL count as missing.

#### Scenario: Multi-line why
- **WHEN** `why` holds two lines separated by a newline
- **THEN** it is stored as one line, with the newline replaced by a single space

### Requirement: Decision scope
`scope` SHALL be `tech` (a technology, architecture, tooling or engineering-practice choice) or `project` (a business, product, domain or use-case decision). When `scope` is missing, it SHALL be `project`. It MAY be changed later with `dmem edit`.

#### Scenario: Scope defaults to project
- **WHEN** a draft has no `scope`
- **THEN** the decision is stored with `scope: project`, and other projects cannot see it

#### Scenario: Invalid scope
- **WHEN** `scope` is `business`
- **THEN** nothing is stored and stderr lists `tech` and `project`

### Requirement: Batch record is all or nothing
When `dmem record -` receives a JSON array, it SHALL validate every item first. If any item is invalid, it SHALL store none of them, and print one error line per problem, prefixed with the item's index.

#### Scenario: One bad item
- **WHEN** an array of 3 drafts has a too-long title in item 2
- **THEN** no decision is stored and stderr has a line starting `[2] title is`

### Requirement: A stored change is reported as stored
After `record`, `edit`, `deprecate`, `retract`, `link` or `confirm` stores its change, the command SHALL print the changed decisions of this project and exit 0, without reading the workspace's referral settings, so that a settings file it cannot parse never reports a stored change as an error.

#### Scenario: Broken referral settings
- **WHEN** the workspace's `.dmem/config.toml` cannot be parsed and `dmem record` stores a valid draft
- **THEN** the command prints the new decision and exits 0, and the decision is stored once

### Requirement: Decided-by values
`decided_by` SHALL be `user`, `agent`, or `agent/<model>`, where `<model>` is a short lowercase name of the model the agent ran (letters, digits, dots and hyphens, at most 40 characters). `approved_by` MAY be `user`, and only when an agent decided: the agent proposed and the user approved. Any other value SHALL be refused, with a message that lists the allowed values.

#### Scenario: Invalid decider
- **WHEN** `decided_by` is `team`
- **THEN** nothing is stored and stderr lists `user`, `agent`, `agent/<model>`

#### Scenario: Agent proposal approved by the user
- **WHEN** a draft has `decided_by: agent/model-a-1.2` and `approved_by: user`
- **THEN** the decision is stored with both values, the agent's role is `proposed` and the user's role is `approved`

#### Scenario: Approval of the user's own decision
- **WHEN** a draft has `decided_by: user` and `approved_by: user`
- **THEN** nothing is stored and stderr says that `approved_by` applies only when an agent decided

### Requirement: Decision time and precision
`decided_at` SHALL be an ISO 8601 timestamp with a time zone, and `precision` SHALL be `exact`, `day` or `month`. A date-only value SHALL be accepted as precision `day`, and a year-month value as precision `month`.

#### Scenario: Month precision
- **WHEN** `decided_at` is `2026-05`
- **THEN** the decision is stored with precision `month` and is shown as `2026-05`

### Requirement: Status lifecycle
`status` SHALL be `accepted`, `superseded`, `deprecated` or `retracted`. `superseded` means a newer decision replaced it. `deprecated` means it no longer applies and nothing replaced it. `retracted` means it was recorded in error. `review` (`confirmed` or `unreviewed`) SHALL be kept separately from `status`.

#### Scenario: Unreviewed but accepted
- **WHEN** a decision is stored with `review: unreviewed`
- **THEN** its status is `accepted`, and listings flag it as unreviewed

### Requirement: Validity period
`valid_from` SHALL equal `decided_at`. `valid_until` SHALL be empty while the decision is in effect, and SHALL be closed by a supersede or a deprecate. A retracted decision SHALL count as never in effect.

#### Scenario: Superseded decision closes
- **WHEN** a decision dated 2026-11-27 supersedes one dated 2026-03-02
- **THEN** the older decision's `valid_until` is 2026-11-27 and its status is `superseded`

### Requirement: Decision ids and short ids
Each decision SHALL get the id `D-` followed by a ULID. Displays SHALL use the shortest unique suffix of at least 4 characters. Commands SHALL accept the full id or any unique suffix of 4 or more characters.

#### Scenario: Short id lookup
- **WHEN** `dmem show 7F3K` is run and exactly one id ends in `7F3K`
- **THEN** that decision is shown

#### Scenario: Ambiguous short id
- **WHEN** two ids end in `7F3K`
- **THEN** the exit status is 1 and stderr lists both candidates by their longer unique suffix

### Requirement: Topic keys
A topic key SHALL be one or more lowercase segments of `a-z`, `0-9` and `-`, separated by `/`. Input SHALL be lowercased and have spaces replaced by `-`. Each `/` prefix SHALL become a parent topic, so `area-a/item-a` is part of `area-a`.

#### Scenario: Normalized topic
- **WHEN** a draft has topic `AREA-A/Item B`
- **THEN** it is stored as `area-a/item-b`, and topic `area-a` exists as its parent

#### Scenario: Invalid topic
- **WHEN** a draft has topic `area-a//item-a` or `c++`
- **THEN** nothing is stored and stderr names the topic and the allowed characters

### Requirement: No raw text stored
A decision SHALL hold only its own summary fields and a source pointer (`kind`, `ref`, `hash`). `dmem` SHALL refuse unknown fields, so that transcript text cannot be stored in extra fields.

#### Scenario: Unknown field
- **WHEN** a draft has a field `excerpt`
- **THEN** nothing is stored and stderr says `excerpt is not a decision field`

### Requirement: Links at record time
A draft MAY carry `links` of kind `supersedes`, `depends_on` or `reaffirms`, each pointing at an existing, non-retracted decision of the same project. A `supersedes` link SHALL make the target `superseded` and close its `valid_until`; from an unreviewed decision it does so only when that decision is confirmed (harvest).

#### Scenario: Supersede an earlier decision
- **WHEN** a draft has `links: [{kind: supersedes, to: D-…7F3K}]`
- **THEN** the new decision is stored, D-…7F3K is `superseded`, and each card shows the other (supersedes / superseded by)

#### Scenario: Link to unknown decision
- **WHEN** a link points at an id that does not exist
- **THEN** nothing is stored and stderr names the unknown id

#### Scenario: Link into another project
- **WHEN** a draft in project B links to a decision of project A
- **THEN** nothing is stored, and stderr says that links stay within one project

### Requirement: Edit keeps history
`dmem edit ID FIELD VALUE` SHALL change one editable field, checked against the same limits. The earlier value SHALL be kept in the event history and shown by `dmem show ID --history`. Nothing SHALL be deleted.

#### Scenario: Edit over the limit
- **WHEN** `dmem edit 7F3K title "<81 characters>"` is run
- **THEN** the title is unchanged and stderr reports the limit

#### Scenario: History after edit
- **WHEN** a decision's `why` is edited twice
- **THEN** `dmem show 7F3K --history` lists the original value and both edits, each with its time

### Requirement: Deprecate
`dmem deprecate ID [--note TEXT] [--at DATE]` SHALL set the status to `deprecated`, close `valid_until` at `--at` (default now), and store the note (at most 120 characters).

#### Scenario: Deprecate with note
- **WHEN** `dmem deprecate 7F3K --note "service retired"` is run
- **THEN** the decision is `deprecated`, `valid_until` is now, and the card shows the note

### Requirement: Retract
`dmem retract ID` SHALL set the status to `retracted`. A retracted decision SHALL be hidden from listings and from `--as-of` results unless `--status retracted` or `--status any` is given.

#### Scenario: Retracted decision hidden
- **WHEN** a decision is retracted
- **THEN** `dmem recall` no longer lists it, and `dmem recall --status any` does

### Requirement: Confirm reviewed decisions
`dmem confirm ID…` SHALL set `review` to `confirmed` for each unreviewed decision of this project, through a `decision.confirmed` event that adds a history line, and SHALL apply the decision's waiting `supersedes` links. It SHALL resolve every id before writing and confirm them in one transaction: when any id is unknown, nothing is confirmed and each unknown id is named. A decision already confirmed SHALL be left as it is, and the command reports that.

#### Scenario: Confirm a harvested decision
- **WHEN** an unreviewed decision is confirmed
- **THEN** its `review` is `confirmed`, its history lists the confirmation, and listings drop the unreviewed marker

#### Scenario: One unknown id
- **WHEN** `dmem confirm VALID UNKNOWN` runs
- **THEN** the exit status is 1, stderr names UNKNOWN, and VALID is still unreviewed

### Requirement: Confirming records the approval
Confirming an unreviewed decision that an agent decided, and that has no approver, SHALL record `approved_by: user` through the same `decision.confirmed` event, because confirming is the user's check. A decision the user decided, and one that already has an approver, SHALL keep its fields. Rebuilding from the events SHALL give the same result.

#### Scenario: Agent draft confirmed
- **WHEN** an unreviewed decision with `decided_by: agent/model-a-1.2` and no approver is confirmed
- **THEN** `approved_by` is `user`, and it is still `user` after `dmem rebuild --all`

#### Scenario: The user's own draft confirmed
- **WHEN** an unreviewed decision with `decided_by: user` is confirmed
- **THEN** `approved_by` stays empty

#### Scenario: Confirmed before this rule
- **WHEN** a database last opened by a version without this rule holds a confirmed agent decision with no approver
- **THEN** the first command that opens it rebuilds the derived tables, and the decision shows `approved_by: user`
