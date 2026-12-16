# dmem manual

dmem gives Claude Code and Codex four skills and three session hooks for a memory of the decisions made in your
projects. Requests use plain language, and the skills run the commands; typing a command is never required. Each
guide describes the workflow first and then the commands it uses.

| Skill | Purpose | Page |
| --- | --- | --- |
| capture-decision | Records a decision once a choice is settled, after checking it against earlier ones. | [capture-decision.md](guides/capture-decision.md) |
| recall-decisions | Looks up earlier decisions before a choice, and answers "what did we decide" and "why". | [recall-decisions.md](guides/recall-decisions.md) |
| harvest-decisions | Imports the decisions already made in a project from its history, as unreviewed records. | [harvest-decisions.md](guides/harvest-decisions.md) |
| curate-decisions | Reviews unreviewed decisions, prunes, merges topics and links a moved folder. | [curate-decisions.md](guides/curate-decisions.md) |

The `SKILL.md` files in `plugins/dmem/skills/` are the agent's instructions; these pages are for people. The
read-only commands to look around are in [explore.md](explore.md), and the stored data is described in
[references/data-structures.md](references/data-structures.md).

## Running the commands directly

There is one command, `dmem`, with subcommands. `--help` works on every command and subcommand, and each
subcommand's help ends with an example.

- **From a checkout:** run `uv run dmem ...` from the repository root ([contributing.md](contributing.md)).
- **From an installed plugin:** run `uv run --project "PLUGIN_FOLDER" dmem ...` from your project folder, where
  `PLUGIN_FOLDER` is the installed plugin's folder (the one holding `pyproject.toml`). Put the path in quotes, since
  it may contain spaces. The first run creates the plugin's environment, which needs [uv](https://docs.astral.sh/uv/)
  and may need the network once.
- **Another folder:** on the commands that accept `--cwd DIR`, it names the workspace to work on instead of the
  current folder.

Conventions shared by all commands:

- Output is one JSON document by default, because the agent is the main reader; `--format text` prints a compact
  form for people with the same items in the same order. Commands with a fixed output are the exceptions: `export`
  writes the format it is given, `status --setup` prints one word, `init`, `backup`, `restore` and `rebuild` print
  short confirmation lines, and `ui` prints one line with the page address.
- Results go to stdout. A problem you can fix prints one line on stderr and exits with status 1; bad arguments exit
  with status 2. `export` prints its own notes (such as a referred project left out) on stderr, so its output stays
  valid.
- A file argument written as `-` reads standard input; `-o/--output PATH` writes a file instead of stdout.
- Paths in output show the home folder as `~`.
- Decision ids look like `D-01JF…7F3K`; any unique ending of four or more characters works (`7F3K`).
- Notation: `[x]` is optional, `x...` repeatable, `A|B` one of.
- All data lives in one database file, `dmem.sqlite`, in the data home (`~/.dmem`, or the folder named by
  `DMEM_HOME`), readable only by you on macOS and Linux (the folder is `0700`, the database files `0600`, and every file dmem writes is created private). It is read and written only through
  these commands. Each command's changes are stored together or not at all, and several commands can run at once.

| Command | What it does | Described in |
|---|---|---|
| `init` | Create the data home and set up this workspace | [below](#init) |
| `status` | Where the data is and what this workspace sees | [below](#status) |
| `record` | Store a decision, or a list of them | [capture-decision.md](guides/capture-decision.md#record) |
| `check` | The earlier decisions closest to a draft (stores nothing) | [capture-decision.md](guides/capture-decision.md#check) |
| `edit` | Change one field of a decision | [capture-decision.md](guides/capture-decision.md#edit-deprecate-retract) |
| `deprecate` | Mark a decision as no longer applying | [capture-decision.md](guides/capture-decision.md#edit-deprecate-retract) |
| `retract` | Mark a decision as recorded in error | [capture-decision.md](guides/capture-decision.md#edit-deprecate-retract) |
| `link` | Link two recorded decisions of this project | [capture-decision.md](guides/capture-decision.md#link) |
| `recall` | Ranked decisions by topic, problem, text, time or status | [recall-decisions.md](guides/recall-decisions.md#recall) |
| `show` | One or more decisions with every field | [recall-decisions.md](guides/recall-decisions.md#show) |
| `trace` | A decision's chain, or where a topic first came up | [recall-decisions.md](guides/recall-decisions.md#trace) |
| `topics` | The topic keys this project can see; `topics merge` renames one | [recall-decisions.md](guides/recall-decisions.md#topics), [curate-decisions.md](guides/curate-decisions.md#topics-merge) |
| `harvest` | Turn the project's history into unreviewed decisions: `scan`, `windows`, `ingest` | [harvest-decisions.md](guides/harvest-decisions.md#harvest) |
| `confirm` | Mark unreviewed decisions as reviewed; an agent's decision then counts as approved by you | [curate-decisions.md](guides/curate-decisions.md#confirm) |
| `prune` | Remove decisions permanently (a dry run unless `--apply`) | [curate-decisions.md](guides/curate-decisions.md#prune) |
| `project` | This project and the referred ones: `list`, `show`, `set`, `link` | [below](#project) |
| `export` | Write decisions as JSON lines, Markdown or ADR files | [below](#export) |
| `backup`, `restore`, `rebuild` | Copies of the database, and rebuilding from the stored events | [below](#backup-restore-rebuild) |
| `ui` | Browse and correct every project's decisions in your web browser | [below](#ui) |

---

## Commands every skill uses

### `init`

| Subcommand | Arguments and options | What it does |
|---|---|---|
| `dmem init` | `--new`, `--cwd DIR` | Create the data home if it is missing and set up this workspace; safe to repeat. It works out where it is: a folder already set up changes nothing; a git worktree joins its main checkout's project (made first when needed) and uses the main checkout's settings, writing none of its own; a git checkout or a folder without git uses the project already bound to this exact folder, else a new project named after the folder. When it reuses a project because the settings were missing, it names the project and its decision count: without git, dmem cannot tell deleted settings from a different project at the same path. `--new` starts a new project instead (the earlier one keeps its decisions; see them in `dmem ui`); it is refused in a worktree. It then writes `.dmem/config.toml` and `.dmem/.gitignore` when missing, and `.gitignore` alone whenever it is missing. When Codex is installed, or Claude Code's sandbox is turned on, and that sandbox may not write dmem's data folder or uv's cache, it ends with the lines to add to Codex's `config.toml` or to Claude Code's `settings.json` (`sandbox.filesystem.allowWrite`); dmem reads those files and never writes them. |

### `status`

| Subcommand | Arguments and options | What it does |
|---|---|---|
| `dmem status` | `--setup`, `--cwd DIR`, `--format json\|text` | The data home, the workspace and its kind (git checkout, git worktree or folder without git), this project and its sharing, its decision count, the number of shared tech decisions visible from the referred projects, in JSON only, for diagnostics, the search engine (`fts5`, or `built-in` when SQLite has no FTS5) and the schema version, each referred project left out on this run with its reason (`referred_skipped`), and whether each agent's sandbox may write dmem's folders (`codex_sandbox` and `claude_sandbox`: `state` absent, ok, missing, profiles or unreadable, and the `missing` folders; the text output ends with the lines to add, as `init` prints them). With `--setup`, one word only, for the skills: `ok`, `not-initialized` (no data home yet), `store-error` (the database cannot be opened) or `no-workspace` (this folder is not set up; `dmem init` sets it up). A worktree that uses its set-up main checkout's settings is `ok`. |

A command in a folder that is not set up changes nothing and says to run `dmem init`.

## Projects and maintenance

### `project`

The command line names only this project and the projects its settings refer to; the browser (`dmem ui`) shows
every project.

| Subcommand | Arguments and options | What it does |
|---|---|---|
| `dmem project list` | `--cwd DIR`, `--format json\|text` | This project and the referred projects used here, with their sharing and decision counts; names any referred project left out on this run, with the reason. |
| `dmem project show P` | `--cwd DIR`, `--format json\|text` | One project, `P` (this one or a referred one, by name or id): every folder bound to it, or for a referred project only the folder this workspace refers to; also lists referred projects left out on this run. |
| `dmem project set P sharing tech\|none` | `--cwd DIR` | Change this project's sharing. `none` keeps its decisions out of every other project from that moment; `tech` shares its technology decisions again with the workspaces that refer to it. Only this workspace's own project can be changed; a referred project is changed from its own folder. |
| `dmem project link FOLDER` | `--cwd DIR`, `--format json\|text` | Make this workspace use the project of another folder (a new path is otherwise a new project). The other folder must be a set-up workspace this session can read, such as another clone. For a moved folder whose old path is gone, run it in your own terminal: dmem cannot check a folder that is gone, so it asks you to type the project's name, then releases the old path, so a checkout made there later is a new project. From an agent's shell, which has no terminal, it is refused. It is also refused when this workspace is already a project with decisions. |

### `export`

| Subcommand | Arguments and options | What it does |
|---|---|---|
| `dmem export` | `--format jsonl\|md\|adr`, `--all`, `-o/--output PATH`, `--cwd DIR` | This project's decisions with every field: `jsonl` (default) one JSON object per line, `md` one Markdown document, `adr` one ADR-style Markdown file per decision into the folder `-o` names (required for `adr`). `--all` adds the shared tech decisions of the referred projects, and names each referred project left out on stderr. Without `-o` it prints to stdout; with `-o` it writes the file and replaces one with the same name. To see every project, use `dmem ui`. |

### `backup`, `restore`, `rebuild`

Backup, a full restore and `rebuild --all` are whole-file maintenance: they work on every project and print no
decisions.

| Subcommand | Arguments and options | What it does |
|---|---|---|
| `dmem backup` | none | Copy the database into a dated folder under `backups/` in the data home, also while other commands run, and print that folder. The newest 10 are kept (`backups_keep` in `config.json`). |
| `dmem restore BACKUP` | `--project P`, `--cwd DIR` | Replace the whole database with a backup. Give the folder exactly as `dmem backup` printed it (`~/.dmem/backups/20261201T090000Z`); a relative path is read from the folder you run the command in. A safety backup is taken first, and if the copy fails the database is put back. With `--project P` only this workspace's own project is restored, in one transaction; other projects and every folder binding stay as they are. A referred project is restored from its own folder. |
| `dmem rebuild` | `--all`, `--cwd DIR` | Rebuild this project's derived tables from its stored events; `--all` rebuilds the whole database. A newer version of dmem that changes the tables rebuilds them by itself on first use. |

### `ui`

| Subcommand | Arguments and options | What it does |
|---|---|---|
| `dmem ui` | `--port N`, `--idle MINUTES`, `--no-open`, `--format json\|text` | Open the dmem database in your web browser, with the decisions of every project; changes made there are saved to the database directly, as the `dmem` commands would save them. The server listens on this computer only (127.0.0.1), on a free port unless `--port` names one, prints one JSON line with the page address (`--format text`: the bare address) and opens it unless `--no-open` is given. The address carries a token, valid until the server stops, that the page swaps for a session cookie; other web pages cannot reach the server. Keep the address to yourself while it runs. It stops on Ctrl+C, or by itself after `--idle` minutes without requests (default 30). |

The browser has three views:

- **Decisions:** every decision with filters, the concerns of each project, related decisions, and each decision in
  full. The status filter starts at "In effect"; "No longer in effect" shows replaced, deprecated and retracted
  ones. A decision can be corrected there: edit a field, deprecate, retract, or link it to another decision of the
  same project.
  The "Decided by" switch offers All, User, "Agent (approved by user)" (the agent proposed it and you approved it) and
  "Agent (not approved by user)" (the agent decided and recorded it on its own). In a window narrower than 1700 pixels
  the two agent buttons read "Agent (approved)" and "Agent (not approved)"; their tooltips give the full wording.
- **To review:** decisions an agent drew from past conversations that nobody has checked yet. Open one to edit,
  confirm or retract it, or select several to confirm or retract them together.
- **Clean up:** decisions no longer in effect, optionally only those decided before a date, to delete permanently.
  The page asks first, then removes them as `dmem prune ID... --apply` does, after one backup, which it names. That
  backup holds a copy, and so may older backups and exported files. Any decision can also be deleted permanently
  from its own record.

Each change is stored exactly as the matching command would store it, and a change to a decision that changed
elsewhere after the page showed it is refused. To see what an agent in a project gets, run
`dmem recall --status any` there.

---

## How dmem tells projects apart

A project is told by its folder's local path. `dmem init` binds a workspace folder to a project in the database;
the settings file never holds a database key, and dmem never runs git or reads a remote.

- Inside a git checkout, the workspace is the nearest folder holding `.dmem/config.toml`, not above the checkout's
  top folder; else the top folder. Outside git, it is the folder itself: dmem looks at no folder above it, the way
  Codex finds its project root. So a session started in a subfolder of a non-git project is a workspace of its own.
- A folder is its project only while `.dmem/config.toml` there can be opened by the running session. A folder
  replaced at the same path, or one the agent's sandbox may not read, shows nothing, in commands and in the hooks.
- A git worktree belongs to its main checkout's project; it is never a separate project. Without settings of its
  own, it uses the main checkout's settings file (referred projects included), and `dmem init` there changes nothing.
- `dmem init` refuses your home folder: set up each project folder instead.
- A moved or recloned folder is a new path, so it is a new project until it is linked ([`project link`](#project)).

## Referred projects

A workspace sees other projects' shared tech decisions only from the projects its settings file refers to:
`.dmem/config.toml` in the workspace folder. `.dmem/.gitignore` ignores the whole folder, so it is never committed.

```toml
[referred-projects]
backend = "~/work/backend"
infra = "../infra"
```

- A folder may start with `~` or be relative to the workspace. The name is a label for `--refer-other-projects`.
- On every command, a referred project is used only when this workspace is itself a project, the referred
  folder's `.dmem/config.toml` can be opened from the running session, that folder is bound to a project, and that
  project shares (`sharing tech`). `dmem` runs inside the agent's sandbox, so a folder the agent may not read is
  left out. This follows the agent host's folder permissions; it does not stop a process that can read the data
  home directly.
- `recall`, `show`, `check`, `topics` and `trace` take `--refer-other-projects NAMES` (comma-separated): only
  those referred projects are used, and each must pass the checks or the command fails. `--refer-other-projects
  none` shows this project only and does not read the settings file at all. A referred project left out is named,
  with the reason, under `referred_skipped`.
- `dmem init` writes the file with no referred project (a worktree uses its main checkout's file and gets none of
  its own). It never changes an existing file; edit it to add or remove projects.

## What crosses projects

All projects live in one database file, and isolation is enforced in dmem's code: every query names the projects it
may see. A command sees its own project's decisions and, of the projects its settings refer to, only the technology
decisions (`scope: tech`, not retracted, of a project that shares), without thread names, sources or people.
Business and project-specific decisions (`scope: project`) never reach another project's command, and another
project's text never changes a search score. Only the browser and whole-file maintenance (backup, a full restore,
`rebuild --all`) span every project.

dmem sends nothing anywhere and calls no model or network service. What it prints (hook lines, command output,
harvest windows) goes to the agent session that runs it, which is governed by that agent host's own data handling:
that is the trust boundary. Output therefore holds only the current project's decisions and the shared technology
entries, harvest windows are redacted, and the hooks print nothing when the project of a folder cannot be told for
certain. Files you write with `export` or `backup` are yours to keep or share.

Items from another project are labelled. Each carries `"origin": "other-project"`, its `project` name and
`"direction_of_use": "only for tech and reasoning reference"`. A response that holds any of them also carries, once:

```
"ensure": "No business or project-specific details from other projects are merged into this project or your memory."
```

Items from the current project carry neither field.

## Hooks and caches

Claude Code and Codex read the same `hooks/hooks.json`. Its commands name the plugin folder as
`${CLAUDE_PLUGIN_ROOT}`, which both hosts set: Codex sets it, next to its own `PLUGIN_ROOT`, for compatibility with
Claude Code plugins. The hooks run only where the plugin is installed on your computer, not in a cloud session.

The plugin's hooks run a small script with the first `python3` on the path (3.9 or newer). Codex runs a plugin's
bundled hooks only after you trust them, so a Codex user trusts the dmem hooks in `/hooks` after installing, and again when an update changes one; Claude Code
runs them once the plugin is enabled. The hooks are run by the agent host, not by the agent, so they work under the
host's hook permissions rather than the agent's sandbox. The script reads only cache files and never opens the
database or runs git. It tells the session's project by the same rule as the commands and prints nothing when no
project is bound there, or when it has nothing useful to say:

- **Session start:** two lines: the project and how many decisions it has (`no decisions yet` before the first), and a
  line naming the recall and capture skills. No decision is listed, to keep the session's context small; the agent looks decisions up when it needs them.
  When a harvest is due, a third line asks the agent to offer one in fixed words (see
  [harvest-decisions](guides/harvest-decisions.md#harvest-on-a-schedule)); when the settings file was edited since dmem
  last ran there, or dmem was just updated, the line sends the agent to `dmem harvest due` instead.
- **Each prompt:** when the prompt names a topic of this project's decisions, up to 3 lines with the topic, the
  count and the ids. Other projects' topics are never hinted: the hooks cannot tell which referred projects the
  session may read.
- **Session end:** one line in `harvest/queue.jsonl` in the data home (session id, transcript path, folder, time),
  for a later harvest.

Every `dmem` command refreshes the caches in `cache/` from the database it already has open: `index.json` (the
bound folders and their project ids; no names, decisions or topics) and `brief/<project>.json` (one project's own
decision count and topics, and its harvest dates and schedule). The caches are eventually consistent: when two commands refresh at the same moment, the
next command in that project corrects them. `dmem rebuild --all` and `dmem restore` clear them, and they can be deleted at any time.

To keep the skills but turn off the brief and hints: in Codex, do not trust the dmem hooks, or turn them off one by one
in `/hooks`; in Claude Code, `"disableAllHooks": true` in settings turns off every hook, dmem's included. The harvest
queue then gets no new entries (those already queued stay), and harvest still finds sessions in the agents' own
history.
