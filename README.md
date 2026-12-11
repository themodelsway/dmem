# decision-memory

decision-memory (`dmem`) is a plugin for Claude Code and Codex that remembers the decisions you make with your agent:
what was decided, why, in which situation, and what it replaced. It brings the relevant ones back when similar work
comes up, in the same project or, for technology decisions, in another project you choose.

Claude Code and Codex are coding agents, referred to as **agents** here for short. The agent loads dmem's skills and
runs its command within its permission settings. The **model** is the language model the agent uses: it reads the
conversation, decides what counts as a decision and writes the records. dmem itself calls no model.

```
                                          Agent
                    ┌───────────────────────────────────────────────┐
  Your requests ──► │            Claude Code / Codex                │
  Past sessions ──► │        (Skills + hooks + dmem command)        │
                    └─────────────┬──────────────────────┬──────────┘
                  (record settled │                      │ (bring back earlier
                       choices)   │                      │  decisions when relevant)
                                  ▼                      ▼
                         dmem database:             session brief, cited
                         every project's            decisions, the browser
                         decisions and history      (dmem ui)
```

Status: in development. The `dmem` command, the four skills, the session hooks and the browser work; dmem is not yet
listed in the themodelsway marketplace.

**Where to go next**

- Using dmem with Claude Code: [Install on Claude Code](#install-on-claude-code)
- Using dmem with Codex: [Install on Codex](#install-on-codex)
- Using the command directly: [Command-line use](#command-line-use)
- Contributing: [docs/contributing.md](docs/contributing.md)

## Quick start

Install dmem in [Claude Code](#install-on-claude-code) or [Codex](#install-on-codex), then work as usual in a
project folder. If installation or a first request does not work, see [Troubleshooting](#troubleshooting).

The first time a skill needs the memory in a project, the agent sets up the data folder and the project, and says so
in one line. From then on:

1. **Decisions are recorded as you work.** When a choice is settled (a rule you state, an option you approve, an
   agreed plan), the agent checks it against earlier decisions and records it, telling you in one line with its id.
   Ask "record that decision" to do it on purpose.
2. **Earlier decisions come back.** Each session starts with a short brief of the project's recent decisions, and
   before settling a choice the agent looks up what was decided before. Ask "what did we decide about X?" or "why
   did we choose Y?".
3. **Past work can be imported.** Ask the agent to harvest the project's past decisions: it counts the history
   first, asks before reading any of it, and stores what it finds as unreviewed.
4. **You stay in charge.** `dmem ui` opens every project's decisions in your web browser, to browse, correct, review
   and delete them.

## Features

### Capture

The capture-decision skill records one decision per record once a choice is settled: a title that names the choice
and what it solves, the problem, the situation, the decision and why, the alternatives rejected, who decided, topics,
and whether it is a technology decision or a project-specific one. Before recording it compares the draft with the
earlier decisions; when one on the same problem answered it differently, it asks whether this is a change of mind, a
different situation or a slip. See [docs/guides/capture-decision.md](docs/guides/capture-decision.md).

### Recall

The recall-decisions skill looks up earlier decisions before the agent proposes a choice, and cites them by id. They
are defaults, not rules: the agent follows them or says why it departs. A replaced decision is history, and its
replacement is followed. See [docs/guides/recall-decisions.md](docs/guides/recall-decisions.md).

### Harvest

The harvest-decisions skill turns a project's history (agent conversations, agent memory, instruction files and
OpenSpec design notes) into unreviewed decisions, and asks you only about conflicts and unclear ones. See
[docs/guides/harvest-decisions.md](docs/guides/harvest-decisions.md).

### Curate and browse

The curate-decisions skill reviews unreviewed decisions, deletes what is no longer needed (always a dry run first),
merges duplicate topics and links a moved folder to its project. The browser does the same across every project.
See [docs/guides/curate-decisions.md](docs/guides/curate-decisions.md) and the [manual](docs/manual.md#ui).

### Session hooks

At session start, a brief of at most 8 lines; on each prompt that names a decided topic, a one-line pointer; at
session end, the session is queued for a later harvest. See [Hooks and caches](docs/manual.md#hooks-and-caches).

### Projects

A project is a folder, told by its local path; a git worktree belongs to its main checkout's project. A project sees
only its own decisions, plus the technology decisions of the projects its settings refer to. See
[How dmem tells projects apart](docs/manual.md#how-dmem-tells-projects-apart).

## Supported agents and systems

| Agent | Where | macOS | Linux | Windows |
|---|---|---|---|---|
| Claude Code | terminal, desktop app, IDE extensions | ✅ | ✔️ | not yet |
| Codex | command line (`codex`), running locally | ✅ | ✔️ | not yet |

✅ supported · ✔️ expected to work, validation in progress

## Before you begin

| Prerequisite | Purpose | Install |
|---|---|---|
| Claude Code or Codex, signed in and recent enough to have plugin commands (`claude plugin --help` or `codex plugin --help` lists them) | the agent that runs dmem | the agent's official documentation |
| [uv](https://github.com/astral-sh/uv) | installs the Python version dmem needs, and its packages, on first use | instructions at https://github.com/astral-sh/uv |
| `python3` 3.9 or newer on the path | runs the session hooks | usually already there on macOS and Linux |

The first use needs the network once, to download Python and the packages ([What setup installs](#what-setup-installs)).

## Install on Claude Code

dmem is not yet listed in the themodelsway marketplace. Until it is, install it from a checkout of this repository:

1. Clone the repository.
2. Start Claude Code with the plugin for one session: `claude --plugin-dir PATH-OF-THE-CHECKOUT/plugins/dmem`.
3. Check: the four skills are listed in `/plugin`, and a new session in a set-up project starts with the dmem brief.
4. First request, for example:
   > What did we decide in this project so far?

   The skill sets up the memory first and says so in one line.

- **Skills installed:** `recall-decisions`, `capture-decision`, `harvest-decisions` and `curate-decisions`.
- **Hooks installed:** session start, each prompt, and session end. Claude Code runs them once the plugin is
  enabled; `"disableAllHooks": true` in settings turns off every hook, dmem's included.

## Install on Codex

dmem is not yet listed in the themodelsway marketplace. Until it is, install it from a checkout of this repository:

1. Clone the repository, and add its folder as a plugin marketplace: it carries `.agents/plugins/marketplace.json`.
2. Install `dmem` from it, and start `codex`.
3. Trust the dmem hooks when Codex lists them for review. Without that there is no brief, no hints and no harvest
   queue; the skills work either way.
4. First request: the same as for Claude Code.

Codex runs commands in a sandbox that, by default, cannot write outside the folder you started it in. dmem keeps its
data in `~/.dmem`, so the sandbox must allow writing to that one folder: approve the request when Codex asks, or add
the full path that `echo ~/.dmem` prints to `writable_roots` under `[sandbox_workspace_write]` in
`~/.codex/config.toml` (add it to the existing list if the table is already there; never add a second table). The
first use also downloads Python and packages, which the sandbox blocks unless it may go online.

## Troubleshooting

- **The agent does not know a plugin command:** the agent is too old. Update it and try again.
- **The skills do not respond:** start a new session after installing, and name the decision memory in the request.
- **"The decision memory needs the uv tool":** install [uv](https://github.com/astral-sh/uv), then start a new
  session.
- **No brief at session start:** the folder is not set up yet (ask the agent anything about past decisions, and it
  sets it up), the hooks are not trusted (Codex) or are turned off, or `python3` is missing.
- **"The decision memory could not be opened":** run `dmem status` in a terminal; it names the problem.
- **A save was not allowed:** the agent's sandbox may not write to `~/.dmem`; allow that folder (see
  [Install on Codex](#install-on-codex)).
- **A moved project lost its decisions:** a moved folder is a new path. Run `dmem project link OLD-FOLDER` in your
  own terminal in the new folder; it asks you to type the project's name to confirm.

## What setup installs

The skills run the command as `uv run --project PLUGIN-FOLDER dmem`. On first use uv installs:

| What | Version | From |
|---|---|---|
| Python | the exact version in `plugins/dmem/.python-version`, only when uv finds none | uv's own Python builds |
| Python packages | the versions uv resolves for `plugins/dmem/pyproject.toml` | PyPI |

uv creates the environment in the plugin's folder (`.venv`), so that folder must be writable. It does not edit your
shell settings, and installs nothing else.

dmem's data is kept in `~/.dmem` (or the folder named by `DMEM_HOME`): one SQLite database file, `dmem.sqlite`, with
every project's decisions, plus `config.json`, backups, the hooks' cache files and the harvest queue
([data structures](docs/references/data-structures.md)). Each project folder gets a `.dmem/` folder with its settings,
ignored by git.

## Using both agents

Claude Code and Codex share one `~/.dmem`. A decision recorded in one is recalled in the other, in the same project.
A harvest reads both agents' history of the project.

## Command-line use

Every skill step is a `dmem` command, which you can run yourself from your project folder (`uv run dmem ...` in a
checkout, `uv run --project PLUGIN-FOLDER dmem ...` otherwise):

```
dmem init                                    # set up this folder's project (safe to repeat)
dmem status --format text                    # what this workspace sees
dmem recall --query "retry failed calls" --format text
dmem show 7F3K --history
dmem export --format md -o decisions.md
dmem ui                                      # every project in your web browser
```

The read-only commands to look around are in [docs/explore.md](docs/explore.md); every command and option is in
[docs/manual.md](docs/manual.md), and the stored data in
[docs/references/data-structures.md](docs/references/data-structures.md). Every command has `--help`.

## Contributing

Setting up a checkout, the layout, the checks and the pre-commit hook are in
[docs/contributing.md](docs/contributing.md).

## Privacy

dmem's data is stored in the `~/.dmem` folder (or the folder named by `DMEM_HOME`), readable only by you on macOS
and Linux: every project's decisions and their history, backups, and the hooks' cache files. The files are not
encrypted; deleting the folder removes all of it. Each project's settings are in its own `.dmem/` folder, which git
ignores. Files you write with `dmem export` are yours to keep or share.

dmem sends nothing anywhere and calls no model or network service. The skills, hooks and command are installed on
your computer with the plugin, so you can review what they do before you use them: each skill is a `SKILL.md` file
in the plugin's `skills/` folder, the hooks are in `hooks/`, and the command has `--help` and its source in `src/`.

- **Projects.** All projects are in one database, and isolation is enforced in dmem's code: a command run in a
  project sees its own decisions and, of the projects its settings refer to, only their technology decisions,
  without branch names, sources or people. A new project refers to none; a git worktree starts with its main
  checkout's. Business and project-specific decisions never reach another project's commands. Only the browser
  (`dmem ui`, on this computer only) and whole-file maintenance (backup, a full restore, a full rebuild) span every
  project. These checks follow the agent's folder permissions; anything that can read `~/.dmem` can read every
  project.
- **The agent and the model.** What dmem prints (the session brief, prompt hints, command output and the excerpts a
  harvest reads) goes into the agent session, which may send it to the model. How the model provider (by default
  Anthropic for Claude Code and OpenAI for Codex) handles that content depends on the privacy settings you have
  configured with them. The agent may also keep the conversation on your computer, as its memory or in other logs.
  dmem therefore prints only what the current project may see, replaces secrets in harvest excerpts, asks before a
  first harvest shows any of a project's history, and prints no brief in a folder it cannot tell for certain.
- **The hooks.** The agent host runs them, under its own hook permissions rather than the agent's sandbox: once you
  trust or enable them, the current project's brief and topic hints reach the session even where the agent's own
  commands could not read the data folder.

What the agent, the model provider and other tools do with your data is beyond the scope of dmem; read your agent's
privacy policy and permission settings.

Look at your data with `dmem export` or `dmem ui`; save a copy with `dmem backup`.

## License

dmem is licensed under the [Apache License 2.0](LICENSE). The software is provided "as is", without warranty of any
kind.
