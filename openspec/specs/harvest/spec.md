# harvest Specification

## Purpose

Turn the decisions already made in a project (in agent transcripts and sessions, agent memory, instruction files and OpenSpec designs) into unreviewed records before the transcripts expire. Code finds the likely moments, redacts them and cuts them into windows; the agent decides which hold a lasting decision and writes them; the user reviews only what needs them.

## Requirements

### Requirement: Windows from the project's history
`dmem harvest windows [--limit N]` SHALL return up to N (default 10) windows not yet done for the current project, oldest first, with the number remaining. Each window SHALL have an `id`, a `signal`, a `source` (`kind`, `ref`, `hash`), a time with its precision, and `text` of at most 1,500 characters.

#### Scenario: Question and answer in a transcript
- **WHEN** a Claude Code transcript of this project has the agent asking a question with options and the user's answer
- **THEN** one window with signal `ask-answer` holds the question and the answer, with the transcript's time

#### Scenario: User rule
- **WHEN** a user message in this project's transcript says "always use option A, never option B"
- **THEN** a window with signal `rule` holds the message and the agent's text before it

#### Scenario: Another project's transcript
- **WHEN** a transcript's working folder belongs to another project
- **THEN** no window comes from it

### Requirement: Stable window ids
Window ids SHALL be the same on every run, and SHALL NOT depend on where the project's folder is: a conversation or memory file SHALL be named by its file name, a file in the project by its path inside the project. A window from a part of a file that can be edited (a section of an instruction file or design note, a memory file) SHALL also be named by its text, so an edited part is offered again as a new window.

#### Scenario: Same ids after a move
- **WHEN** the project's folder is moved and linked, and `harvest windows` runs in the new place
- **THEN** the windows not yet done have the same ids as before the move

#### Scenario: Edited section
- **WHEN** a section of `AGENTS.md` was harvested and is then edited
- **THEN** the next harvest offers it again as a new window with the new text

### Requirement: Source ownership
A conversation SHALL be a source of the project only when the working folder it records is the project's by the project-identity rule (the nearest workspace whose settings the running process can open, bound to the project), so a nested workspace or checkout is another project. A conversation that records no working folder SHALL be left out, and a folder name SHALL never be proof of ownership.

#### Scenario: Same lossy folder name
- **WHEN** two folders `a-b` and `a_b` exist, the first is a project, and Claude Code's folder for that name holds a transcript and memory of the second
- **THEN** harvest in the first returns no window from them

#### Scenario: Nested repository
- **WHEN** a transcript's working folder is a git checkout inside the project's folder
- **THEN** no window comes from it

#### Scenario: Nested workspace without git
- **WHEN** a transcript's working folder is another project's workspace inside the project's folder
- **THEN** harvest in the outer project returns no window from it, and harvest in the inner one does

### Requirement: Folders that no longer exist
A recorded folder that no longer exists SHALL count only when it is one of the project's bound folders, or below one with no other git checkout in between. A folder bound to another project SHALL NOT count, because its history is that project's.

#### Scenario: Old folder now another repository's
- **WHEN** project A moved away from a folder, and another repository has since been used as a project at that folder
- **THEN** harvest in A returns no window from conversations at that folder

### Requirement: Memory folders and linked files
An agent memory folder SHALL count only when its folder holds at least one transcript and every working folder its transcripts record is one of the project's folders. An instruction file, design note or memory file that is a link leading outside its folder SHALL be left out.

#### Scenario: Linked file
- **WHEN** the project's `AGENTS.md` is a link to a file outside the project
- **THEN** no window comes from it

### Requirement: Sources
Windows SHALL come from:
- Claude Code transcripts (`CLAUDE_CONFIG_DIR`, default `~/.claude`);
- Codex sessions (`CODEX_HOME`, default `~/.codex`), from `sessions/` and `archived_sessions/`;
- the sessions in the harvest queue;
- the project's agent memory files;
- `CLAUDE.md`, `CLAUDE.local.md` and `AGENTS.md` in the project's folder, by section;
- OpenSpec `design.md` files in the project's folder, by decision heading.

#### Scenario: Archived Codex session
- **WHEN** a Codex rollout of this project is harvested, and Codex then moves it to `archived_sessions/`
- **THEN** a later harvest still finds it under the same window ids, and gives no window again for those already done

#### Scenario: Design decisions
- **WHEN** the project has `openspec/changes/archive/2026-01-02-x/design.md` with two `### D…` headings
- **THEN** two windows with signal `design` and date 2026-01-02 come from it

### Requirement: Redaction
Window text SHALL have private keys, common API key and token formats, password and secret assignments, email addresses, and long hex strings replaced by a redaction mark, and the home folder shown as `~`. An assignment SHALL be recognized with the field name quoted or not and with a prefix (`DB_PASSWORD`, `"client_secret"`), and its whole value SHALL be replaced, whether bare, quoted (several words, escaped quotes or line breaks) or a YAML block.

#### Scenario: Key in a transcript
- **WHEN** a user message holds `api_key = sk-abcdefghijklmnopqrstuvwx`
- **THEN** the window text holds neither the key nor `sk-abc`

#### Scenario: JSON value of several words
- **WHEN** a message holds `{"password": "correct horse battery staple"}`
- **THEN** no word of the value is in the window text

### Requirement: Redact before cutting
Text SHALL be redacted whole before any part of it is cut for a window, so a cut never separates a value from the label that marks it.

#### Scenario: Secret across the cut
- **WHEN** the agent's message before a user rule holds a quoted password longer than the part of the message a window keeps
- **THEN** no part of the value is in the window text

### Requirement: Scan before reading
`dmem harvest scan` SHALL report, for each source kind, the number of files, windows not yet done and characters, without printing any window text. Scanning reads the project's sources on the user's computer to count them; it SHALL show the agent only the counts, and the harvest skill's first-harvest question is permission to show the agent excerpts, not to read the files locally.

#### Scenario: Estimate
- **WHEN** the project has 3 undone windows from one transcript
- **THEN** scan reports 1 file and 3 windows for `claude-transcript`

### Requirement: Ingest
`dmem harvest ingest FILE|-` SHALL take an object with `windows` (ids) and `drafts`. In one transaction it SHALL skip a draft whose source hash is already recorded in this project or repeated earlier in the batch, record the other drafts all or nothing as `unreviewed`, and mark the windows done. The done state SHALL be kept per project in the database. A done window SHALL NOT be returned again, also after the project's folder moved.

#### Scenario: Window done
- **WHEN** a batch of windows is ingested with one draft
- **THEN** the draft is stored as unreviewed, and `harvest windows` no longer returns those windows

#### Scenario: Repeated source
- **WHEN** a draft with the same source hash as a recorded decision is ingested
- **THEN** it is skipped and listed as a repeat

#### Scenario: Repeated source in one batch
- **WHEN** a batch holds two drafts with the same source hash
- **THEN** the first is stored and the second is listed as a repeat

#### Scenario: Moved project
- **WHEN** an instruction-file window was ingested and the project's folder then moves and is linked
- **THEN** `harvest windows` in the new folder does not return it again

### Requirement: Drafts without their time
The ingest response SHALL list under `undated` the recorded drafts that had no `decided_at`, which are dated at ingest time, with a `note` asking for the window's time.

#### Scenario: Draft without its time
- **WHEN** a draft without `decided_at` is ingested
- **THEN** it is recorded with the current time, named under `undated`, and the response's `note` asks for the window's time

### Requirement: Unreviewed records change nothing in effect
A `supersedes` link from an unreviewed decision SHALL be stored but SHALL NOT close its target until the decision is confirmed; confirming it SHALL then close the target at the link's time. Retracting the unreviewed decision SHALL leave the target in effect. Unreviewed decisions MAY enter the commons, marked unreviewed.

#### Scenario: Harvested replacement rejected
- **WHEN** a harvested draft supersedes a confirmed decision and the user retracts the draft
- **THEN** the confirmed decision is still `accepted`, and other projects see it as before

### Requirement: Harvest skill
`harvest-decisions` SHALL tell the agent to run `dmem harvest scan` first. Before reading any window of a project for the first time, it SHALL ask the user, giving the count and the kinds of source, and go on only after a yes; later harvests in the project state the estimate in one line. It SHALL then extract drafts from batches of windows and ingest each batch with every window id it read.

#### Scenario: Skill text
- **WHEN** the skill text is read
- **THEN** it names `dmem harvest scan`, `dmem harvest windows`, `dmem check -`, `dmem harvest ingest -` and `dmem confirm`

### Requirement: Already recorded decisions in a harvest
Before ingesting, `harvest-decisions` SHALL check each draft with `dmem check -` and drop a draft that this project already records with the same answer to the same problem (such as one captured during that session), still listing its window id. A draft with a different answer SHALL stay, as a conflict for the review.

#### Scenario: Decision captured during the session
- **WHEN** a window holds a decision that the agent already recorded during that session, with the same answer
- **THEN** the harvest drops its draft, records nothing new, and marks the window done

### Requirement: Review after a harvest
After ingesting, `harvest-decisions` SHALL ask the user only about conflicts, unclear extractions and the first 10 decisions of a new project, using `dmem confirm` for those the user approves.

#### Scenario: First harvest of a project
- **WHEN** the first harvest of a project records more than 10 drafts with no conflict
- **THEN** the agent asks the user about the first 10, and confirms only those the user approves
