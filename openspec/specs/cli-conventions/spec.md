# cli-conventions Specification

## Purpose

Give the single `dmem` command one predictable shape, so that skills, hooks and people can call every subcommand the same way. Also fix where user data lives, so it never ends up in the repository.

## Requirements

### Requirement: One command with subcommands
The tool SHALL be installed as one console command `dmem`. Each capability SHALL be a subcommand (or a noun with verbs such as `project list`), and no other commands SHALL be added to the PATH.

#### Scenario: Help for every subcommand
- **WHEN** `dmem --help` or `dmem <subcommand> --help` is run for any subcommand
- **THEN** it exits 0 and prints usage

#### Scenario: Unknown subcommand
- **WHEN** `dmem frobnicate` is run
- **THEN** the exit status is 2 and usage goes to stderr

### Requirement: Exit status and output channels
Results SHALL go to stdout. A user-fixable problem SHALL print one line to stderr and exit 1, with no traceback. Bad arguments SHALL exit 2. Success SHALL exit 0.

#### Scenario: Missing decision
- **WHEN** `dmem show D-ZZZZ` names no known decision
- **THEN** one line naming the id goes to stderr and the exit status is 1

#### Scenario: Unexpected input shape
- **WHEN** `dmem record -` receives text that is not JSON
- **THEN** one line says the input is not valid JSON, and the exit status is 1, with no traceback

### Requirement: Standard input and output files
A positional `-` SHALL mean "read from stdin". A command that writes a file SHALL use `-o/--output PATH`. Without it, output goes to stdout.

#### Scenario: Export to a file
- **WHEN** `dmem export --format jsonl -o out.jsonl` is run
- **THEN** the export is written to `out.jsonl`, and stdout holds only a short confirmation

### Requirement: JSON by default, text on request
Commands that return decisions, projects or status SHALL print one JSON document by default, since the coding agent is the main reader. `--format text` SHALL print a compact form for people. Both forms SHALL carry the same items in the same order.

#### Scenario: Default output
- **WHEN** `dmem recall --topic area-a` is run with no `--format`
- **THEN** stdout is a single valid JSON document

#### Scenario: Text for people
- **WHEN** `dmem recall --topic area-a --format text` is run
- **THEN** stdout has one line per decision and no JSON

### Requirement: Home folder hidden in output
Paths printed by `dmem` SHALL show the user's home folder as `~`. Paths given by the user SHALL accept `~`.

#### Scenario: Status path
- **WHEN** `dmem status` prints the data folder
- **THEN** the path starts with `~/` and does not contain the literal home folder

### Requirement: No work at import time
Importing any `dmem` module SHALL NOT read or write files, open databases or start subprocesses. Work SHALL start only from the command entry point.

#### Scenario: Import is inert
- **WHEN** every module of the package is imported in a fresh process with `DMEM_HOME` pointing to an empty folder
- **THEN** the folder is still empty afterwards

### Requirement: Data home
User data SHALL live under `~/.dmem`, or under `$DMEM_HOME` when that is set, laid out as `registry.sqlite`, `projects/<project-id>/store.sqlite`, `commons/store.sqlite`, `backups/` and `config.json`. Nothing SHALL be written inside the repository or the plugin folder.

#### Scenario: Overridden home
- **WHEN** `DMEM_HOME=/tmp/x dmem init` is run
- **THEN** the registry, commons and config are created under `/tmp/x`, and nothing is created under `~/.dmem`

### Requirement: Idempotent init
`dmem init` SHALL create the data home, the registry, the commons store and a default `config.json`, and the current workspace's settings when it has none (project-isolation, First workspace settings). Project stores SHALL be created when a project is first used. Running `init` again SHALL change nothing and keep all data.

#### Scenario: Second init
- **WHEN** `dmem init` is run on a home that already has recorded decisions
- **THEN** it exits 0, reports that the home already exists, and every decision is still present

### Requirement: Setup state for skills
`dmem status --setup` SHALL print exactly one word: `ok`, `not-initialized`, `store-error` or `no-workspace` (the workspace has no `.dmem/config.toml`). It SHALL open only the registry, the commons and the current project's store, so a damaged store of another project never stops this one. Without `--setup`, `dmem status` SHALL report the data path and, for the current project, its decision count, plus the number of shared tech decisions visible from the referred projects.

#### Scenario: Fresh machine
- **WHEN** `dmem status --setup` is run before `dmem init`
- **THEN** it prints `not-initialized` and exits 0

#### Scenario: Another project's store damaged
- **WHEN** only another project's store fails SQLite's integrity check
- **THEN** `dmem status --setup` in this project prints `ok`

#### Scenario: Damaged store
- **WHEN** the current project's store fails SQLite's integrity check
- **THEN** `dmem status --setup` prints `store-error`, and `dmem status` names the file and suggests `dmem restore`

### Requirement: Backup
`dmem backup` SHALL copy the registry, the commons and every project store into a new dated folder under `backups/`, using SQLite's online backup, so that each copy is consistent even while other sessions are writing.

#### Scenario: Backup during writes
- **WHEN** `dmem backup` runs while another session records a decision
- **THEN** the backup completes, and every copied store passes SQLite's integrity check

### Requirement: Restore
`dmem restore BACKUP [--project P]` SHALL check every store it will copy, then back up the current state, then replace either all stores or only project P's store with the copies from BACKUP. It SHALL then rebuild the commons, and report what it replaced and removed. If a copy fails, it SHALL put the safety backup back and exit 1. If the process is stopped partway, restoring the safety backup recovers the previous state.

#### Scenario: Restore one project
- **WHEN** `dmem restore backups/2026-12-01T0900 --project project-b` is run
- **THEN** a safety backup is taken first, only that project's store is replaced, the commons is rebuilt, and other projects are unchanged

#### Scenario: Unknown backup
- **WHEN** the named backup folder does not exist or holds no stores
- **THEN** nothing is changed, and stderr names the folder

#### Scenario: Copy fails partway
- **WHEN** a copy fails during `dmem restore BACKUP`
- **THEN** the stores are put back from the safety backup, and the command exits 1 naming that backup

### Requirement: Full restore replaces the whole set
A restore without `--project` SHALL make the live stores exactly BACKUP's set. A backup SHALL copy the project stores before the registry, then copy the store of any project the copied registry knows that was made while the backup ran, and end with a `manifest.json` listing every file with its store kind and, under `empty`, every registered project that has no store. Before changing anything, a full restore SHALL check that BACKUP holds exactly the files its manifest lists, that each is a store of the kind listed, that its registry knows every project store in it, and that every project its registry knows has a store in it or is listed as empty; a BACKUP without a registry or without a readable manifest SHALL be refused (one without a manifest still restores single projects). It SHALL remove each live project store that BACKUP does not have, which stays in the safety backup.

#### Scenario: Full restore after a new project
- **WHEN** project gamma was created after BACKUP was taken, and `dmem restore BACKUP` is run
- **THEN** gamma's store is removed from the live stores and kept in the safety backup, and the report says so

#### Scenario: Backup without a registry
- **WHEN** BACKUP holds project stores but no registry, and `dmem restore BACKUP` is run
- **THEN** it exits 1 saying it is not a full backup, and nothing is changed

#### Scenario: Project made during a backup
- **WHEN** a new project records its first decision after the backup listed the stores but before it copied the registry
- **THEN** the backup holds that project's store, and a full restore from it brings the decision back

#### Scenario: Backup missing a project store
- **WHEN** one project store was deleted from BACKUP and `dmem restore BACKUP` is run
- **THEN** it exits 1 naming the missing file, and every live store is unchanged

### Requirement: Repository holds nothing personal
Committed files SHALL NOT contain the contributor's home path, user name, email address or real decision data. A test SHALL fail if they do.

#### Scenario: Personal path committed
- **WHEN** a committed file contains the literal home folder path of the machine running the tests
- **THEN** the test suite fails and names the file
