# cli-conventions Specification

## Purpose

Give the single `dmem` command one predictable shape, so that skills, hooks and people can call every subcommand the same way. Also fix where user data lives, so it never ends up in the repository.

## Requirements

### Requirement: One command with subcommands
The tool SHALL be installed as one console command `dmem`. Each capability SHALL be a subcommand (or a noun with verbs such as `project list`), and no other commands SHALL be added to the PATH.

#### Scenario: Help for every subcommand
- **WHEN** `dmem --help` or `dmem <subcommand> --help` is run for any subcommand
- **THEN** it exits 0 and prints usage

#### Scenario: Help names every argument and shows an example
- **WHEN** the help of any subcommand is printed
- **THEN** every argument has a help line that names its default where it has one, and each subcommand that does work shows one example invocation, which names only real subcommands and options

#### Scenario: Unknown subcommand
- **WHEN** `dmem frobnicate` is run
- **THEN** the exit status is 2 and usage goes to stderr

### Requirement: Exit status and output channels
Results SHALL go to stdout. A user-fixable problem SHALL print one line to stderr and exit 1, with no traceback. Bad arguments SHALL exit 2. Success SHALL exit 0. A command whose output is a file format (`export`) SHALL print its diagnostics, such as a referred project left out, as lines on stderr, so the output stays valid.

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
Commands that return decisions, projects or status SHALL print one JSON document by default, since the coding agent is the main reader. `--format text` SHALL print a compact form for people, with the same items in the same order. Commands with a fixed output keep it (Fixed outputs).

#### Scenario: Default output
- **WHEN** `dmem recall --topic area-a` is run with no `--format`
- **THEN** stdout is a single valid JSON document

#### Scenario: Text for people
- **WHEN** `dmem recall --topic area-a --format text` is run
- **THEN** stdout has one line per decision and no JSON

### Requirement: Fixed outputs
Some commands SHALL print a fixed form instead: `export` writes its chosen format (`jsonl`, `md`, `adr`), `status --setup` prints one word, `backup`, `restore`, `rebuild` and `init` print short confirmation lines, and `ui` prints one JSON line with the page address (`--format text`: the bare address).

#### Scenario: Setup state
- **WHEN** `dmem status --setup` is run in a set-up workspace
- **THEN** stdout is the one word `ok`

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
User data SHALL live under `~/.dmem`, or under `$DMEM_HOME` when that is set, laid out as one database file `dmem.sqlite`, `cache/`, `harvest/`, `backups/` and `config.json`. The only files written elsewhere SHALL be a workspace's own settings, `.dmem/config.toml` and `.dmem/.gitignore` in the workspace folder. Nothing SHALL be written inside the plugin folder.

#### Scenario: Overridden home
- **WHEN** `DMEM_HOME=/tmp/x dmem init` is run
- **THEN** the database and config are created under `/tmp/x`, and nothing is created under `~/.dmem`

### Requirement: Private file modes
On Unix, every folder and file `dmem` and its hooks create SHALL be readable by the user only (folders 0700, files 0600), and `dmem init` SHALL set the data home and the database files to those modes when they are wider. On Windows, the user profile's own permissions apply.

#### Scenario: Private under a permissive umask
- **WHEN** `dmem init` runs with umask 022, or in a data home that is 0755 from an earlier version
- **THEN** the data home is 0700 and `dmem.sqlite`, the caches and the backups are readable by the user only

### Requirement: Idempotent init
`dmem init` SHALL create the data home, the database and a default `config.json` when missing, then set up the current workspace (project-identity, Init works out the situation first). Running `init` again SHALL change nothing and keep all data. When it finds data of the earlier layout (a registry, a commons and one store per project) and no database, it SHALL move every project, its folder, decisions and harvest progress into the database once, and keep the old files in a backup folder.

#### Scenario: Second init
- **WHEN** `dmem init` is run on a home that already has recorded decisions
- **THEN** it exits 0, says the workspace is already set up, and every decision is still present

#### Scenario: Earlier layout
- **WHEN** `dmem init` runs on a home that holds only the earlier layout
- **THEN** every project and decision is in the database afterwards, the old files are under `backups/`, and other commands asked for `dmem init` until then

### Requirement: Setup state for skills
`dmem status --setup` SHALL print exactly one word: `ok`, `not-initialized`, `store-error` (the database cannot be opened or fails SQLite's quick check) or `no-workspace` (the workspace is not bound to a project or has no `.dmem/config.toml`). Without `--setup`, `dmem status` SHALL report the data path, the workspace folder and its kind, the current project's decision count and the number of shared tech decisions visible from the referred projects.

#### Scenario: Fresh machine
- **WHEN** `dmem status --setup` is run before `dmem init`
- **THEN** it prints `not-initialized` and exits 0

#### Scenario: Damaged database
- **WHEN** the database fails SQLite's integrity check
- **THEN** `dmem status --setup` prints `store-error`, and other commands name the file and suggest `dmem restore`

### Requirement: Codex sandbox advice
When Codex is installed (`CODEX_HOME`, else `~/.codex`, exists) and the command does not run inside Claude Code, `dmem init` and `dmem status --format text` SHALL read Codex's `config.toml`, never write it, and, when its sandbox may not write the data home or uv's cache, end with what to add. JSON status SHALL carry the state under `codex_sandbox`.

#### Scenario: Folders not allowed yet
- **WHEN** `dmem init` runs and Codex's settings have no writable root covering the data home or uv's cache
- **THEN** it ends with the table to add, the home folder written as `~`, and Codex's settings file is unchanged

#### Scenario: Table already there, or profiles
- **WHEN** Codex's settings already have `[sandbox_workspace_write]`, use permission profiles, or cannot be read
- **THEN** the command names only the paths to add to that table's `writable_roots`, or the folders to allow in the profile

#### Scenario: Already allowed
- **WHEN** both folders are under Codex's writable roots or its sandbox mode is full access, and Claude Code's sandbox is off or allows both
- **THEN** neither command says anything about a sandbox

### Requirement: Claude Code sandbox advice
When Claude Code's settings for the folder (user, project, project local) turn its sandbox on and its added write paths and directories do not cover the data home and uv's cache, `dmem init` and `dmem status --format text` SHALL end with the `sandbox.filesystem.allowWrite` entry to add, reading those files and never writing them. JSON status SHALL carry the state under `claude_sandbox`.

#### Scenario: Claude Code's sandbox on
- **WHEN** a Claude Code settings file for the folder sets `sandbox.enabled` to true and allows neither folder
- **THEN** the command ends with `{"sandbox": {"filesystem": {"allowWrite": ["~/.dmem", "~/.cache/uv"]}}}` to add, and no settings file is changed

### Requirement: Backup
`dmem backup` SHALL copy the database into a new dated folder under `backups/`, using SQLite's online backup, so that the copy is consistent even while other sessions are writing. It is whole-file maintenance and prints no decision content.

#### Scenario: Backup during writes
- **WHEN** `dmem backup` runs while another session records a decision
- **THEN** the backup completes, and the copy passes SQLite's integrity check

### Requirement: Restore
`dmem restore BACKUP` SHALL check BACKUP's database (readable, a dmem database, not from a newer version), take a safety backup, and replace the whole database with BACKUP's. If the copy fails, it SHALL put the safety backup back and exit 1.

#### Scenario: Unknown or damaged backup
- **WHEN** the named backup folder does not exist, or its file is damaged or not a dmem database
- **THEN** nothing is changed, and stderr names the file

#### Scenario: Copy fails partway
- **WHEN** the copy fails during `dmem restore BACKUP`
- **THEN** the database is put back from the safety backup, and the command exits 1 naming that backup

### Requirement: Restore one project
`dmem restore BACKUP --project P` SHALL accept only the current project; a referred project is refused, pointing to its own folder and the browser. After the same checks and safety backup, it SHALL replace only P's decision events and harvest progress with BACKUP's, in one transaction, then rebuild P's decisions. Other projects and every folder binding SHALL stay as they are.

#### Scenario: Restore one project
- **WHEN** `dmem restore ~/.dmem/backups/20261201T090000Z --project alpha` is run in alpha's workspace
- **THEN** a safety backup is taken first, alpha's decisions are as they were in the backup, and other projects and folder bindings are unchanged

### Requirement: Repository holds nothing personal
Committed files SHALL NOT contain the contributor's home path, user name, email address or real decision data. A test SHALL fail if they do.

#### Scenario: Personal path committed
- **WHEN** a committed file contains the literal home folder path of the machine running the tests
- **THEN** the test suite fails and names the file

### Requirement: Only reviewed kinds of file are committed
Committed files SHALL be of a listed type (source, docs, settings and the page's assets). Data a test needs SHALL be built in a temporary folder, so no transcript, database, export or image is committed; a test SHALL fail on a file of another type.

#### Scenario: Transcript fixture
- **WHEN** a `.jsonl` file is added to the repository
- **THEN** the test suite fails and names it

### Requirement: Release range and plugin scan
`tools/privacy_scan.py RANGE` SHALL check every file version that a commit in RANGE added or changed, as it was in that commit, and every file of the plugin folder at RANGE's tip, by the same rules, and SHALL exit 1 naming each find.

#### Scenario: Removed again before the release
- **WHEN** a commit in the range adds an email address to a doc and a later commit removes it
- **THEN** the scan names that file and commit
