# decision-memory

decision-memory (`dmem`) is a plugin for Claude Code and Codex that remembers the decisions you make with your agent:
what was decided, why, in which situation, and what it replaced. It brings the relevant ones back when similar work
comes up, in the same project or, for technology decisions, in another project you choose.

Claude Code and Codex are coding agents, referred to as **agents** here for short. The agent loads dmem's skills and
runs its command within its permission settings. The **model** is the language model the agent uses: it reads the
conversation, decides what counts as a decision and writes the records. dmem itself calls no model.

![License: Apache 2](https://img.shields.io/badge/License-Apache_2-2ea44f?labelColor=555555) ![macOS: Claude Code and Codex](https://img.shields.io/badge/macOS-Claude_Code_and_Codex-2ea44f?logo=apple&logoColor=white&labelColor=555555) ![Linux: Claude Code and Codex](https://img.shields.io/badge/Linux-Claude_Code_and_Codex-2ea44f?labelColor=555555&logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI%2BPGVsbGlwc2UgY3g9IjEyIiBjeT0iMTQuNSIgcng9IjcuMiIgcnk9IjguNiIgZmlsbD0iIzM2MzYzNiIvPjxjaXJjbGUgY3g9IjEyIiBjeT0iNy41IiByPSI1IiBmaWxsPSIjMzYzNjM2Ii8%2BPGVsbGlwc2UgY3g9IjEyIiBjeT0iMTUuOCIgcng9IjQuMiIgcnk9IjYiIGZpbGw9IiNmZmYiLz48Y2lyY2xlIGN4PSIxMC4yIiBjeT0iNi42IiByPSIxLjIiIGZpbGw9IiNmZmYiLz48Y2lyY2xlIGN4PSIxMy44IiBjeT0iNi42IiByPSIxLjIiIGZpbGw9IiNmZmYiLz48Y2lyY2xlIGN4PSIxMC40IiBjeT0iNi43IiByPSIuNSIgZmlsbD0iIzAwMCIvPjxjaXJjbGUgY3g9IjEzLjYiIGN5PSI2LjciIHI9Ii41IiBmaWxsPSIjMDAwIi8%2BPGVsbGlwc2UgY3g9IjEyIiBjeT0iOS4yIiByeD0iMi4yIiByeT0iMS4xIiBmaWxsPSIjZjVhNjIzIi8%2BPGVsbGlwc2UgY3g9IjgiIGN5PSIyMi42IiByeD0iMyIgcnk9IjEuMiIgZmlsbD0iI2Y1YTYyMyIvPjxlbGxpcHNlIGN4PSIxNiIgY3k9IjIyLjYiIHJ4PSIzIiByeT0iMS4yIiBmaWxsPSIjZjVhNjIzIi8%2BPC9zdmc%2B) ![Windows: Claude Code](https://img.shields.io/badge/Windows-Claude_Code-007ec6?labelColor=555555&logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI%2BPHBhdGggZmlsbD0iI2ZmZiIgZD0iTTAgMy40IDkuOCAydjkuNEgwek0xMSAxLjggMjQgMHYxMS40SDExek0wIDEyLjZoOS44VjIyTDAgMjAuNnpNMTEgMTIuNmgxM1YyNGwtMTMtMS44eiIvPjwvc3ZnPg==)

```
                                         Agent
                    ┌───────────────────────────────────────────────┐
  User prompts ───► │              Claude Code / Codex              │
  Decisions    ───► │        (Skills + hooks + dmem command)        │
                    └─────────────┬──────────────────────▲──────────┘
                     (record each │                      │ (look up earlier
                settled decision) │                      │  decisions)
                                  ▼                      │
                         ┌───────────────────────────────┴──┐
                         │  dmem database                   │ ◄─── dmem ui: view, search,
                         │  decisions of all your projects, │      edit and delete decisions
                         │  with their history              │      in a browser
                         └──────────────────────────────────┘
```

Status: in development. dmem is listed in the themodelsway marketplace; the `dmem` command, the four skills, the
session hooks and the browser work.

**Where to go next**

- Using dmem with Claude Code: [Install on Claude Code](#install-on-claude-code)
- Using dmem with Codex: [Install on Codex](#install-on-codex)
- Using the command directly: [Command-line use](#command-line-use)
- Contributing: [docs/contributing.md](docs/contributing.md)

## Quick start

Install dmem in [Claude Code](#install-on-claude-code) or [Codex](#install-on-codex), then work as usual in a
project folder. If installation or a first request does not work, see [Troubleshooting](#troubleshooting).

The first time dmem is needed in a project, the agent creates the dmem database if it does not exist yet, registers
the project, and tells you in one line that it has done so. From then on, dmem supports your work in four ways:

1. **Recording decisions.** When you and the agent settle a choice, such as a rule you state, an option you approve
   or a plan you agree on, the agent compares it with the project's earlier decisions and records it. It confirms
   each new record in one line, with the decision's id. To record a decision explicitly, ask the agent to "record
   that decision".
2. **Reusing earlier decisions.** When the project has decisions, each session opens with a short note giving their
   number and naming the skills that use them; the decisions themselves are looked up when needed. Before the agent
   proposes a choice, it looks up what was decided before and cites it. You can also ask directly, for
   example "What did we decide about X?" or "Why did we choose Y?".
3. **Importing past work.** To capture decisions made before dmem was installed, ask the agent to import them from
   the project's history. dmem first counts the history on your computer; the agent reports that count and asks for
   your permission before it reads any excerpt. Imported decisions are marked as unreviewed until you confirm them.
4. **Viewing and editing in a browser.** The `dmem ui` command opens the dmem database in a web browser, where you
   can view, search, edit and delete the decisions of all your projects, and confirm imported ones. Each change is
   saved directly to the database.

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

The harvest-decisions skill imports decisions from a project's history (agent conversations, agent memory,
instruction files and OpenSpec design notes) as unreviewed decisions, and asks you only about conflicts and unclear
ones. Every 7 days, when you have worked in the project, the agent offers to run it in the background; you can make
it more or less often, or turn it off, by telling the agent. See
[docs/guides/harvest-decisions.md](docs/guides/harvest-decisions.md).

### Curate and browse

The curate-decisions skill reviews unreviewed decisions, deletes what is no longer needed (always a dry run first),
merges duplicate topics and links a moved folder to its project. The browser (`dmem ui`) shows
every project's decisions, where you can edit, retract, confirm and permanently delete them; merging topics and
linking a moved folder are done through the skill or the command line.
See [docs/guides/curate-decisions.md](docs/guides/curate-decisions.md) and the [manual](docs/manual.md#ui).

### Session hooks

Three hooks. At session start in a set-up project, two lines give its number of decisions (none yet, at first) and
name the skills that use them, and, when a harvest is due, ask the agent to offer one. On a prompt that names a
topic of the project's decisions, up to three one-line pointers to them. At session end, the session is queued for a
later harvest. A hook prints nothing in a folder whose project it cannot tell for certain. See
[Hooks and caches](docs/manual.md#hooks-and-caches).

### Projects

dmem tells a workspace (a project folder) by its local path. Each workspace is bound to a project; several
workspaces, such as two clones, can be linked to the same project, and a git worktree belongs to its main checkout's
project and uses its settings. Inside a git checkout the workspace is the checkout (or a set-up folder within it);
outside git it is the folder itself, never a folder above it. A project sees only its own decisions, plus the
technology decisions of the projects its settings refer to. See
[How dmem tells projects apart](docs/manual.md#how-dmem-tells-projects-apart).

## Supported agents and systems

| Agent | Where | macOS | Linux | Windows |
|---|---|---|---|---|
| Claude Code | terminal, desktop app, IDE extensions | ✅ | ✔️ | ✔️ (with Git for Windows) |
| Codex | command line (`codex`), running locally | ✅ | ✔️ | not yet |

✅ supported · ✔️ supported, validation in progress: please report any issues in [dmem GitHub issues](https://github.com/themodelsway/dmem/issues)

Not supported: Codex on Windows, the Codex IDE extension and hosted (cloud) Codex. Validated with Claude Code 2.1 and Codex CLI 0.174 on macOS.

## Before you begin

| Prerequisite | Purpose | Install |
|---|---|---|
| Claude Code or Codex, signed in and recent enough to have plugin commands (`claude plugin --help` or `codex plugin --help` lists them) | the agent that runs dmem | the agent's official documentation |
| [uv](https://github.com/astral-sh/uv) 0.13.7 or newer | installs the Python version dmem needs, and its packages, on first use | instructions at https://github.com/astral-sh/uv |
| `python3` 3.9 or newer on the path | runs the session hooks | usually already there on macOS and Linux |
| Git for Windows (Windows only) | runs the agent's commands on Windows | [Windows](#windows) |

The first use needs the network once, to download Python and the packages ([What setup installs](#what-setup-installs)).

Installation has two steps in either agent. dmem is listed in the themodelsway marketplace, which is its own
repository, so the marketplace is first registered in the agent, and dmem is then installed from it. Three names are
involved: `themodelsway/plugins` is the GitHub repository of the marketplace, `themodelsway` is the marketplace and
`dmem` is the plugin. `themodelsway/dmem` (this repository) holds the plugin's code and documentation. Cloning is not
needed; installing from a checkout, to try unpublished changes, is in
[docs/contributing.md](docs/contributing.md#installing-the-plugin-from-a-checkout).

## Install on Claude Code

### macOS and Linux

1. Marketplace registration, in Claude Code: `/plugin marketplace add themodelsway/plugins`
2. Plugin installation: `/plugin install dmem@themodelsway`. When asked for a scope, choose user scope ("install for
   you"), so dmem works in every folder. The terminal equivalent is
   `claude plugin install dmem@themodelsway --scope user`.
3. Check: `claude plugin details dmem@themodelsway`, or the Installed tab of `/plugin`, shows dmem installed and
   enabled, with four skills and three hooks.
4. Start a new Claude Code session in your project folder.
5. First decision, stated as you normally would, for example:
   > Let's keep two retry attempts: more only hides a real outage.

   The agent records settled decisions on its own (the capture-decision skill). In a folder not set up yet, the skill
   sets up the memory first and says so in one line, then records the decision and gives its id; from then on each
   session starts with a short note that the memory is there. To be sure the first one is recorded, name the memory:
   "Use the decision memory to record that…". In a new session, "What did we decide about retries?" brings it
   back.

### Windows

Claude Code on Windows runs its commands through Git for Windows, a prerequisite that is not needed again when already installed:

1. Git installation, in a terminal: `winget install --id Git.Git -e`, or the installer from [git-scm.com](https://git-scm.com/download/win) with the standard options.
2. Restarting Claude Code makes Git available to it.
3. The same steps as for macOS and Linux follow.

uv and `python3` are prerequisites on Windows as on the other systems ([Before you begin](#before-you-begin)).

### After installing

- **Skills installed:** `recall-decisions`, `capture-decision`, `harvest-decisions` and `curate-decisions`.
- **Hooks installed:** session start, each prompt, and session end. Claude Code runs them once the plugin is
  enabled; `"disableAllHooks": true` in settings turns off every hook, dmem's included.
- **Update:** in a terminal, `claude plugin marketplace update themodelsway`, then
  `claude plugin update dmem@themodelsway`. A new session applies it.
- **Remove:** `/plugin uninstall dmem@themodelsway`. Your decisions in `~/.dmem` are left alone.
- **If you turned on Claude Code's sandbox:** it lets commands write only inside the project, and dmem also writes
  to its data folder and uv's cache. `dmem status --format text` then ends with the entry to add to
  `sandbox.filesystem.allowWrite` in `~/.claude/settings.json`, such as `"~/.dmem", "~/.cache/uv"`. Without it,
  Claude asks to run each dmem command outside the sandbox. dmem reads these settings and never changes them.

## Install on Codex

Codex support is for the Codex command line on macOS and Linux, running locally. Codex runs commands in a sandbox
that, by default, cannot write outside the folder you started it in, so dmem is set up once from your own terminal
before its first use in Codex. Do the steps in this order: setting dmem up changes files in the installed plugin
folder, and Codex asks you to review the hooks again whenever those files change.

1. In a terminal, register the marketplace and install the plugin:

   ```sh
   codex plugin marketplace add themodelsway/plugins
   codex plugin add dmem@themodelsway
   codex plugin list --marketplace themodelsway
   ```

   The last command shows dmem installed and enabled.
2. Set dmem up from the same terminal, in your project folder. Copy the two lines as they are: the second finds the
   newest installed version of the plugin by itself (if you set `CODEX_HOME`, put it in place of `~/.codex`).

   ```sh
   cd path/to/your-project
   uv run --project "$(ls -td ~/.codex/plugins/cache/themodelsway/dmem/*/ | head -1)" dmem init
   ```

   In a git worktree whose main checkout is already set up, it changes nothing and says so. This creates the
   plugin's Python environment, downloads Python and the packages if needed, and creates dmem's data folder. Run it
   outside Codex: the sandbox blocks all three.
3. Codex's sandbox lets commands write only inside your project, and dmem also writes to its data folder and uv's
   cache. When Codex may not write them yet, step 2 ends by printing the lines to add to `~/.codex/config.toml`,
   for example:

   ```toml
   [sandbox_workspace_write]
   writable_roots = ["~/.dmem", "~/.cache/uv"]
   ```

   Paste them in (when the file already has that table, step 2 names only the paths to add to its list). dmem reads
   Codex's settings and never changes them. If you use named permission profiles, it names the two folders to allow
   in your profile instead. You can also approve each request when Codex asks.
4. Check the setup from the same folder; it prints `ok`:

   ```sh
   uv run --project "$(ls -td ~/.codex/plugins/cache/themodelsway/dmem/*/ | head -1)" dmem status --setup
   ```

   The same command with `status --format text` in place of `status --setup` shows the lines from step 3 again
   while they are still missing. If you skip these steps, Codex tells you the command to run in your terminal the
   first time it needs dmem.
5. Start a new session, open `/hooks` and trust the three dmem hooks. Without them there is no brief, no hints and
   no harvest queue; the skills work either way.
6. First decision: the same as for Claude Code.

### After installing on Codex

- **Skills installed:** `recall-decisions`, `capture-decision`, `harvest-decisions` and `curate-decisions`. They work
  without the hooks.
- **Hooks installed:** session start, each prompt, and session end ([Session hooks](#session-hooks)). Codex runs them
  only once you trust them in `/hooks`, and asks again whenever the plugin's files change: after setup and after
  each update. To keep the skills without the hooks, leave them untrusted or turn them off one by one in `/hooks`.
- **Update:** `codex plugin marketplace upgrade themodelsway`, then `codex plugin add dmem@themodelsway`. An update
  installs the plugin in a new version folder, so repeat steps 2, 4 and 5 for it, in that order.
- **Remove:** `codex plugin remove dmem@themodelsway`. Your decisions in `~/.dmem` are left alone.

## Troubleshooting

- **Plugin command unavailable:** `claude plugin --help` or `codex plugin --help` does not list it, so the agent is
  too old. Update it and try again.
- **dmem skills missing from the session:** check that dmem is installed and enabled (`claude plugin details
  dmem@themodelsway`, or `codex plugin list --marketplace themodelsway`), start a new session, and name the decision memory
  in the request.
- **"The decision memory needs the uv tool":** install [uv](https://github.com/astral-sh/uv), then start a new
  session.
- **Some decisions are missing:** the agent might have missed invoking dmem in certain cases, and decisions made
  before you installed dmem are not in the memory yet. Run a harvest once by asking the agent to "harvest decisions
  from this project's history". It is suggested to run it periodically to pick up any such decisions: the agent
  offers it every 7 days by default (change it by telling the agent, or with `[harvest]` in the project's
  `.dmem/config.toml`).
- **No brief at session start:** the folder is not set up yet (ask the agent anything about past decisions, and it
  sets it up), the hooks are not trusted in Codex's `/hooks` or are turned off, or `python3` is missing.
- **"The decision memory could not be opened":** run `dmem status` in a terminal; it names the problem.
- **Permission denied when running dmem:** the agent's sandbox may not write to `~/.dmem` or to uv's folders; allow
  them (see [Install on Codex](#install-on-codex)).
- **After moving a project folder:** the decisions are still in the database, but the new path is a new workspace.
  Run `dmem project link OLD-FOLDER` in your own terminal in the new folder; it asks you to type the project's name
  to confirm.

## What setup installs

The skills run the command as `uv run --project PLUGIN-FOLDER dmem`. On first use uv installs:

| What | Version | From |
|---|---|---|
| Python | the exact version in `plugins/dmem/.python-version`, downloaded only when uv does not find it on your computer | uv's own Python builds |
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
encrypted; deleting the folder removes them, but not files you exported or copied elsewhere, nor what the agents
keep in their own logs. Each project's settings are in its own `.dmem/` folder, which git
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
  dmem therefore prints only what the current project may see, replaces recognizable secrets in harvest excerpts, asks before a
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
