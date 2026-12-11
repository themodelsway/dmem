# decision-check Specification

## Purpose

Before a decision is recorded, show the earlier decisions closest to it, with the evidence for each (same problem, word match, shared topics), so the agent can tell a repeat, a variation and a change of mind apart and ask the user only when it matters. The command gives evidence, never a verdict.

## Requirements

### Requirement: Check a draft against earlier decisions
`dmem check FILE|-` SHALL read a draft as JSON, store nothing, and return the accepted decisions the current project can see that are closest to it, best first, at most `--budget N` (default 5). Each item SHALL be a listing item with a `match` object holding `score` (0 to 1), `same_problem`, `text`, `topics` and `shared_topics`. Items from other projects SHALL carry the same labels as in recall.

#### Scenario: Same problem, different answer
- **WHEN** the project has an accepted decision on "How should records sync between nodes?" choosing option A, and the draft answers the same problem with option B
- **THEN** that decision is listed first with `same_problem: true`

#### Scenario: Nothing close
- **WHEN** no decision shares a word or a topic with the draft
- **THEN** `items` is empty and the exit status is 0

#### Scenario: Nothing stored
- **WHEN** `dmem check -` runs
- **THEN** the number of decisions in the project is unchanged

### Requirement: Candidates
Candidates SHALL be the accepted decisions with the same normalized problem statement as the draft (looked up directly, not through text search), plus those matching the draft's title, problem and decision text, plus those under any of the draft's topics. Other projects' candidates SHALL come only from the referred projects (project-isolation).

#### Scenario: Topic only
- **WHEN** a decision shares the draft's topic but no word
- **THEN** it is listed with `text: 0` and a positive `topics`

### Requirement: Candidate order
Decisions on the same problem SHALL come first, whatever their score, so `--budget` never drops one for a closer word match; then the current project's decisions SHALL come before other projects'; then the score orders them, and ties go to the newer decision.

#### Scenario: Same problem under a small budget
- **WHEN** the project has a decision on the draft's exact problem with few shared words, another project shares a decision with many shared words and topics, and `dmem check - --budget 1` runs
- **THEN** the one item is the decision on the same problem

### Requirement: Score
The score SHALL be `0.45·text + 0.35·topics + 0.2·same_problem`, where:
- `text` is the BM25 score relative to the best candidate;
- `topics` is a weighted Jaccard index over the topic sets with ancestors, weighing listed keys 1 and added ancestors 0.5;
- `same_problem` is 1 when the normalized problem statements are equal.

#### Scenario: Identical draft
- **WHEN** the draft repeats a recorded decision's title, problem, decision and topics
- **THEN** that decision's score is 1.0

### Requirement: Lenient draft
`dmem check` SHALL need only one of `title`, `problem` or `decision`, SHALL refuse an invalid topic with the same message as `record`, and SHALL ignore other fields.

#### Scenario: Empty draft
- **WHEN** the draft has none of title, problem or decision
- **THEN** stderr says that check needs a title, problem or decision, and the exit status is 1

### Requirement: Check follows project isolation
`dmem check` SHALL see only what the workspace may see (project-isolation), and SHALL NOT list another project's `project`-scope decisions or those of a project whose sharing is `none`.

#### Scenario: Private decision elsewhere
- **WHEN** project B has a `project`-scope decision on the same problem as a draft in project A
- **THEN** `dmem check` in project A does not list it
