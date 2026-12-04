# decision-memory plugin

Decision memory for Claude Code and Codex. It records the decisions made with a coding agent, one store per project,
and brings the relevant ones back when similar work comes up. This folder is the installable plugin.

## What is here

- `src/`, `pyproject.toml`, `.python-version`: the `dmem` command the skills run.
- Skills, hooks and installers arrive in later releases.

## Using it now

This release ships the `dmem` command only; the skills that let an agent call it come later. It needs
[uv](https://docs.astral.sh/uv/), which installs the pinned Python (see `.python-version`) on first use. From this
folder:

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
