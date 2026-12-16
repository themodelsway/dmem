# agent-skills Specification

## Purpose

Let the coding agent use the decision memory without being asked: look up earlier decisions before it proposes or settles a choice, and record a decision once a choice is settled, with honest deciders, a title that carries its meaning in a one-line scan, and a question to the user only when an earlier decision on the same problem is in the way.

## Requirements

### Requirement: Two skills in the plugin
The plugin SHALL ship two skills, `recall-decisions` and `capture-decision`, each as `skills/<name>/SKILL.md` with front matter holding `name` (equal to the folder name) and `description`. The `description` SHALL name the situations in which the skill loads.

#### Scenario: Skill files present
- **WHEN** the plugin folder is read
- **THEN** both `SKILL.md` files exist, and each has a `name` equal to its folder and a non-empty `description`

### Requirement: Shared preflight
Every skill SHALL carry the same preflight block, between `<!-- shared:preflight -->` and `<!-- /shared:preflight -->`. It SHALL tell the agent how to find the plugin folder from the skill's own folder, how to run `dmem` from the project folder, and to check `dmem status --setup` first: continue on `ok`, run `dmem init` and say so on `not-initialized`, run `dmem init` and name the project it printed on `no-workspace`, and tell the user and stop on `store-error` or when uv is missing.

#### Scenario: Copies drift
- **WHEN** the preflight block in one skill differs from another's
- **THEN** the test suite fails and names the block


### Requirement: Setup blocked by a sandbox
When the setup check or `dmem init` fails because it may not write (a sandbox, a read-only file system, a permission error), the preflight SHALL tell the user in fixed words to set dmem up once from their own terminal, followed by the exact `dmem init` command with the plugin folder's full path filled in, and SHALL NOT try to work around the block.

#### Scenario: First use inside a sandbox
- **WHEN** `dmem status --setup` fails with "permission denied" in a sandboxed session
- **THEN** the agent tells the user the fixed sentence and shows `uv run --project "<the plugin folder>" dmem init` in a code block
### Requirement: Setup check on its own, setup said first
The preflight SHALL tell the agent to run `dmem status --setup` as a command of its own and read its word before running any other `dmem` command, so a memory that is not set up yet causes no failed command. Whenever the agent ran `dmem init`, the setup line SHALL come first in its reply, even when the request was only to record or look something up.

#### Scenario: First use
- **WHEN** a skill runs in a folder on a computer where dmem was never set up
- **THEN** the agent runs the setup check alone, runs `dmem init`, and its reply starts with the setup line

### Requirement: Where the data is kept, in the user's words
The preflight's line for the user SHALL say where the decisions are kept, and SHALL NOT say that they stay on the computer or are sent nowhere.

#### Scenario: A line that claims too much
- **WHEN** a line the skills tell the agent to say claims that the data never leaves the computer
- **THEN** the test suite fails and names the skill

### Requirement: Talking to the user
Every skill SHALL carry the same block, between `<!-- shared:talking -->` and `<!-- /shared:talking -->`, telling the agent to speak in everyday words, to show the user no JSON, error text, file names, folder paths or internal terms (a decision id, and a command the user must run in their own terminal, are allowed), to ask one question at a time, and to say what will change before anything is deleted or replaced. It SHALL hold a table of the internal terms and the plain words to use instead.

#### Scenario: Plain words
- **WHEN** a skill's lines for the user are read
- **THEN** none holds a command, a file name or a path, and none claims the data never leaves the computer

### Requirement: Recall before deciding
`recall-decisions` SHALL tell the agent to do four things:
- look up earlier decisions before it proposes or settles a choice in a project, and when the user asks what was decided or why;
- query with two or three short queries and a topic where one fits, and merge the results by id;
- cite decision ids, and treat earlier decisions as defaults to follow or to depart from on purpose;
- follow the direction of use given with items from other projects.

#### Scenario: Recall commands are real
- **WHEN** the skill text contains a `dmem` command
- **THEN** it names a real subcommand and only options of that subcommand

### Requirement: Scan, then read in full
`recall-decisions` SHALL tell the agent to scan with `dmem recall --format text`, one line per decision, and then read only the few relevant decisions in full with one `dmem show` call naming their ids.

#### Scenario: Two-pass look-up
- **WHEN** the skill text is read
- **THEN** it shows a `dmem recall --format text` scan followed by a `dmem show` with several ids

### Requirement: Capture a settled decision
`capture-decision` SHALL tell the agent to record a decision when a choice is settled: when the user states a rule or asks to remember one, changes or drops an earlier choice, picks an option the agent proposed, or agrees a design or plan decision. The agent SHALL keep the draft within the field limits, choose `tech` or `project` scope, and reuse topic keys listed by `dmem topics`. After recording, it SHALL tell the user in one line what was recorded, with its id.

#### Scenario: Topic reuse
- **WHEN** the skill text is read
- **THEN** it tells the agent to run `dmem topics` before choosing topic keys

### Requirement: Record at once, one choice per record
`capture-decision` SHALL tell the agent to record as soon as a choice is settled, before going on with the rest of the work, and to record several lasting choices made at once (such as a project's setup or an approved plan) one per record, each with its own reason.

#### Scenario: Several choices at once
- **WHEN** a project's setup settles a package manager, a layout and a test runner together
- **THEN** each lasting choice is its own record, with its own reason

### Requirement: Meaningful title
`capture-decision` SHALL tell the agent to write a title that names the choice and what it solves or why, so that the one-line scan alone tells a reader whether the decision is relevant. The skill SHALL give one weak and one strong example.

#### Scenario: Title rule present
- **WHEN** the skill text is read
- **THEN** it states the title rule and shows a weak title (only the choice) next to a strong one (the choice and what it solves)

### Requirement: Who decided
`capture-decision` SHALL set `decided_by` by three rules:
- `user` when the user decided on their own initiative;
- `agent/<model>` with `approved_by: user` when the user approved the agent's proposal;
- `agent/<model>` alone only for a choice the agent made by itself that sets a lasting pattern.

#### Scenario: Recommended option picked
- **WHEN** the skill text is read
- **THEN** it says that picking the agent's recommended option is `decided_by: agent/<model>` with `approved_by: user`

### Requirement: Earlier decision on the same problem
Before recording, `capture-decision` SHALL tell the agent to run `dmem check -` with the draft and read the close candidates in full with `dmem show`. When one answers the same problem differently, the agent SHALL ask the user whether this is a change of mind, a different situation, or a slip, and then act on the answer:
- **change of mind:** record with a `supersedes` link;
- **different situation:** record with the difference stated in `context`;
- **slip:** don't record.

#### Scenario: Earlier decision in the way
- **WHEN** the skill text is read
- **THEN** it runs `dmem check -`, and gives the three answers and the action for each

### Requirement: Earlier decision with the same answer
When an earlier accepted decision answers the same problem the same way, `capture-decision` SHALL tell the agent to record with a `reaffirms` link without asking the user. Links and the change-of-mind question SHALL apply only to the current project's candidates; a candidate from another project is reference only and is never linked to.

#### Scenario: Same answer again
- **WHEN** the skill text is read
- **THEN** it says to record with `reaffirms` and not to ask

### Requirement: Skill text rules
Skill text that the user reads SHALL be plain English in `>` lines with no commands or file names. No skill SHALL name a specific agent product or model.

#### Scenario: Agent named
- **WHEN** a skill contains the name of a specific agent product
- **THEN** the test suite fails and names the skill and the word

### Requirement: Close candidates
A close candidate SHALL be one with `same_problem` or a score of 0.5 or more.

#### Scenario: Threshold stated
- **WHEN** the skill text is read
- **THEN** it names `same_problem` and the 0.5 score as the reasons to read a candidate in full

### Requirement: Harvest skill ships
The plugin SHALL also ship `skills/harvest-decisions/SKILL.md`, with the same front matter rules and the same shared preflight block as the other skills.

#### Scenario: Three skills
- **WHEN** the plugin's skills folder is read
- **THEN** it holds `recall-decisions`, `capture-decision` and `harvest-decisions`, each with an identical preflight block

### Requirement: Curate skill ships
The plugin SHALL also ship `skills/curate-decisions/SKILL.md`, with the same front matter rules and the same shared preflight block as the other skills.

#### Scenario: Four skills
- **WHEN** the plugin's skills folder is read
- **THEN** it holds `recall-decisions`, `capture-decision`, `harvest-decisions` and `curate-decisions`
