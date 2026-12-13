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
ones. See
[docs/guides/harvest-decisions.md](docs/guides/harvest-decisions.md).

### Curate and browse

The curate-decisions skill reviews unreviewed decisions, deletes what is no longer needed (always a dry run first),
merges duplicate topics and links a moved folder to its project. The browser (`dmem ui`) shows
every project's decisions, where you can edit, retract, confirm and permanently delete them; merging topics and
linking a moved folder are done through the skill or the command line.
See [docs/guides/curate-decisions.md](docs/guides/curate-decisions.md) and the [manual](docs/manual.md#ui).

### Session hooks

Three hooks. At session start, when the project has decisions, two lines give their number and name the skills that
use them. On a prompt that names a topic of the project's decisions, up to three one-line pointers to them. At
session end, the session is queued for a later harvest. A hook prints nothing in a folder whose project it cannot
tell for certain. See [Hooks and caches](docs/manual.md#hooks-and-caches).

### Projects

dmem tells a workspace (a project folder) by its local path. Each workspace is bound to a project; several
workspaces, such as two clones, can be linked to the same project, and a git worktree belongs to its main checkout's
project. A project sees only its own decisions, plus the technology decisions of the projects its settings refer to. See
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

## Install on Claude Code

dmem is not yet listed in the themodelsway marketplace. Until it is, install it from a checkout of this repository (its own catalog is named `dmem-dev`, so it never replaces the `themodelsway` marketplace):

### macOS and Linux

1. Clone the repository. In a terminal, set `DMEM_CHECKOUT` to the full path of the checkout, then register it as a
   marketplace and install the plugin (the quotes keep a path with spaces in one piece):

   ```sh
   claude plugin marketplace add "$DMEM_CHECKOUT"
   claude plugin install dmem@dmem-dev
   ```

2. Check: `claude plugin details dmem@dmem-dev`, or the Installed tab of `/plugin`, shows dmem installed and enabled.
3. Start a new Claude Code session in your project folder.
4. First request, for example:
   > Use the decision memory to record that this project keeps two retry attempts.

   The skill sets up the memory first and says so in one line, then records the decision and gives its id. In a new
   session, "What did we decide about retries?" brings it back.

To try the checkout for one session only, without installing it: `claude --plugin-dir "$DMEM_CHECKOUT/plugins/dmem"`.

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

## Install on Codex

dmem is not yet listed in the themodelsway marketplace. Until it is, install it from a checkout of this repository (its own catalog is named `dmem-dev`, so it never replaces the `themodelsway` marketplace):

1. Clone the repository. In a terminal, set `DMEM_CHECKOUT` to the full path of the checkout, then register it as a
   marketplace (it carries `.agents/plugins/marketplace.json`) and install the plugin:

   ```sh
   codex plugin marketplace add "$DMEM_CHECKOUT"
   codex plugin add dmem@dmem-dev
   ```

2. Check: `codex plugin list --marketplace dmem-dev` shows dmem installed.
3. Start `codex` in your project folder, open `/hooks` and trust the three dmem hooks. Codex may ask again after an
   update changes a hook. Without the hooks there is no brief, no hints and no harvest queue; the skills work either
   way.
4. First request: the same as for Claude Code.

Codex runs commands in a sandbox that, by default, cannot write outside the folder you started it in. The skills run
dmem through uv, so a dmem command in Codex writes to two places outside your project: dmem's data in `~/.dmem` and
uv's cache (`uv cache dir` prints where it is). The first run also creates the plugin's Python environment (`.venv`
in the installed plugin folder, under `~/.codex/plugins/cache/`) and downloads Python and packages, which the sandbox
blocks. So set dmem up once from your own terminal, then allow the two folders:

1. In a terminal, in your project folder: `uv run --project "PLUGIN-FOLDER" dmem init`, where `PLUGIN-FOLDER` is
   `~/.codex/plugins/cache/dmem-dev/dmem/VERSION` (`ls ~/.codex/plugins/cache/dmem-dev/dmem/` shows the version).
2. Add the full paths that `echo ~/.dmem` and `uv cache dir` print to `writable_roots` under
   `[sandbox_workspace_write]` in `~/.codex/config.toml` (add them to the existing list if the table is already
   there; never add a second table), or approve each request when Codex asks.

An update installs the plugin in a new version folder, so repeat step 1 after updating.

## Troubleshooting

- **Plugin command unavailable:** `claude plugin --help` or `codex plugin --help` does not list it, so the agent is
  too old. Update it and try again.
- **dmem skills missing from the session:** check that dmem is installed and enabled (`claude plugin details
  dmem@dmem-dev`, or `codex plugin list --marketplace dmem-dev`), start a new session, and name the decision memory
  in the request.
- **"The decision memory needs the uv tool":** install [uv](https://github.com/astral-sh/uv), then start a new
  session.
- **No brief at session start:** the brief appears only once the project has decisions. Otherwise the folder is not
  set up yet (ask the agent anything about past decisions, and it sets it up), the hooks are not trusted in Codex's
  `/hooks` or are turned off, or `python3` is missing.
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
