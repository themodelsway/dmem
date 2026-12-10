# decision-memory plugin

Decision memory for Claude Code and Codex. It records the decisions made with a coding agent, one store per project,
and brings the relevant ones back when similar work comes up. This folder is the installable plugin.

## What is here

- `src/`, `pyproject.toml`, `.python-version`: the `dmem` command the skills run.
- `skills/recall-decisions`: the agent looks up earlier decisions before it proposes or settles a choice, and when
  you ask what was decided or why.
- `skills/capture-decision`: the agent records a decision once a choice is settled (a rule you state, an option you
  approve, an agreed plan), and tells you in one line with its id. It asks first only when an earlier decision on
  the same problem answered it differently.
- `skills/harvest-decisions`: imports the decisions already made in the project from agent transcripts, agent
  memory, instruction files and OpenSpec designs, as unreviewed records, and asks you only about conflicts and
  unclear ones.
- `skills/curate-decisions`: on request, reviews unreviewed decisions, prunes (always a dry run first), links moved
  folders and merges duplicate topics.
- `hooks/`: at session start, a short brief of this project's decisions; on each prompt, a one-line pointer when
  it names a decided topic; at session end, the session is queued for a later harvest. The hook script uses only
  the standard library, reads cache files that `dmem` keeps up to date, and prints nothing when there is nothing
  useful. It needs `python3` (3.9 or newer) on the path. Codex runs a plugin's bundled hooks only after you trust
  them: when Codex lists the dmem hooks for review, trust them, or there are no briefs, hints or harvest queue (the
  skills work either way). Claude Code runs them once the plugin is enabled.
- Installers arrive in a later release.

## Using it now

The skills run the command as `uv run --project <this folder> dmem ...` from your project folder, so no install step
is needed yet. It needs [uv](https://docs.astral.sh/uv/), which installs the pinned Python (see `.python-version`)
and the dependencies on first use; that first run may need the network once, and creates `.venv` and `uv.lock` in
this folder. To use the command yourself, from this folder:

```
uv run dmem init          # creates the data folder, ~/.dmem
uv run dmem --help        # every command
```

Run a command for another project folder with `--cwd DIR`. The commands are described in `docs/commands.md` in the
repository.

## Privacy

Decisions are stored on the user's own computer, in `~/.dmem` (or the folder named by `DMEM_HOME`), with one
file per project. Business and project-specific decisions never leave their project's file. Only technology decisions
from projects that share them are copied into a separate shared store, without branch names, sources or people. A
workspace sees them only from the projects its `.dmem/config.toml` refers to, and only while the session can open
that project's folder; `dmem init` writes that file the first time, referring the projects it can open.

The plugin sends nothing anywhere and calls no model or network service. What it prints (the session brief, prompt
hints, command output and harvest windows) goes to the agent session you run, which treats it like any file it reads;
what happens to that session's context is governed by your agent host's own data handling. So the plugin prints only
the current project's decisions and the technology decisions of the projects it refers to, redacts secrets from harvest
excerpts, asks before a first harvest reads a project's history, and shows no brief when it cannot tell for certain
which project a folder belongs to.
