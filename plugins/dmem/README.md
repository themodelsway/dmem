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
- Hooks and installers arrive in later releases.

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
from projects that share them are copied into a separate shared store, without branch names, sources or people. Nothing
is sent anywhere by the plugin.
