# harvest Specification

## Purpose

Turn the decisions already made in a project (in agent transcripts and sessions, agent memory, instruction files and OpenSpec designs) into unreviewed records before the transcripts expire. Code finds the likely moments, redacts them and cuts them into windows; the agent decides which hold a lasting decision and writes them; the user reviews only what needs them.

## Requirements

### Requirement: Windows from the project's history
`dmem harvest windows [--limit N]` SHALL return up to N (default 10) windows not yet done for the current project, oldest first, with the number remaining. Each window SHALL have an `id`, a `signal`, a `source` (`kind`, `ref`, `hash`), a time with its precision, and `text` of at most 1,500 characters. Window ids SHALL be the same on every run.

#### Scenario: Question and answer in a transcript
- **WHEN** a Claude Code transcript of this project has the agent asking a question with options and the user's answer
- **THEN** one window with signal `ask-answer` holds the question and the answer, with the transcript's time

#### Scenario: User rule
- **WHEN** a user message in this project's transcript says "always use option A, never option B"
- **THEN** a window with signal `rule` holds the message and the agent's text before it

#### Scenario: Another project's transcript
- **WHEN** a transcript's working folder belongs to another project
- **THEN** no window comes from it

### Requirement: Sources
Windows SHALL come from:
- Claude Code transcripts (`CLAUDE_CONFIG_DIR`, default `~/.claude`);
- Codex sessions (`CODEX_HOME`, default `~/.codex`);
- the sessions in the harvest queue;
- the project's agent memory files;
- `CLAUDE.md`, `CLAUDE.local.md` and `AGENTS.md` in the project's folder, by section;
- OpenSpec `design.md` files in the project's folder, by decision heading.

#### Scenario: Design decisions
- **WHEN** the project has `openspec/changes/archive/2026-01-02-x/design.md` with two `### D…` headings
- **THEN** two windows with signal `design` and date 2026-01-02 come from it

### Requirement: Redaction
Window text SHALL have private keys, common API key and token formats, password and secret assignments, email addresses, and long hex strings replaced by a redaction mark, and the home folder shown as `~`.

#### Scenario: Key in a transcript
- **WHEN** a user message holds `api_key = sk-abcdefghijklmnopqrstuvwx`
- **THEN** the window text holds neither the key nor `sk-abc`

### Requirement: Scan before reading
`dmem harvest scan` SHALL report, for each source kind, the number of files, windows not yet done and characters, without printing any window text.

#### Scenario: Estimate
- **WHEN** the project has 3 undone windows from one transcript
- **THEN** scan reports 1 file and 3 windows for `claude-transcript`

### Requirement: Ingest
`dmem harvest ingest FILE|-` SHALL take an object with `windows` (ids) and `drafts`. It SHALL record the drafts all or nothing as `unreviewed`, skip a draft whose source hash is already recorded in this project, and mark the windows done. A done window SHALL NOT be returned again.

#### Scenario: Window done
- **WHEN** a batch of windows is ingested with one draft
- **THEN** the draft is stored as unreviewed, and `harvest windows` no longer returns those windows

#### Scenario: Repeated source
- **WHEN** a draft with the same source hash as a recorded decision is ingested
- **THEN** it is skipped and listed as a repeat

### Requirement: Harvest skill
`harvest-decisions` SHALL tell the agent to run `dmem harvest scan` first and to state the estimate in one line. It SHALL ask before a first harvest of more than 50 windows. It SHALL then extract drafts from batches of windows and ingest each batch with every window id it read. Finally it SHALL ask the user only about conflicts, unclear extractions and the first 10 decisions of a new project, using `dmem confirm` for those the user approves.

#### Scenario: Skill text
- **WHEN** the skill text is read
- **THEN** it names `dmem harvest scan`, `dmem harvest windows`, `dmem harvest ingest -` and `dmem confirm`
