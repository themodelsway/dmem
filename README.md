# decision-memory

decision-memory is a plugin for Claude Code and Codex that remembers the decisions you make with your coding agent:
what was decided, why, in which context, and what it replaced. It brings the relevant ones back when similar work
comes up, in the same project or, for technology decisions, in another one.

Status: in development. The `dmem` command, four agent skills (recall before deciding, capture once settled with a
check against earlier decisions, harvest past decisions, curate), the session hooks (a brief at start, topic
pointers on prompts) and a browser view (`dmem ui`) work; installers come in a later release.

To start using it (load the plugin, then get decisions in as you work, from past work or by hand), see
[Getting started](plugins/dmem/README.md#getting-started).

## How data is kept

- Everything stays on your computer, under `~/.dmem` (or the folder named by `DMEM_HOME`).
- All projects live in one database file, and isolation is enforced in dmem's code: every query names the projects
  it may see. Business and project-specific decisions never reach another project.
- dmem sends nothing anywhere and calls no model; what it prints goes only to the agent session you run.
- A project is a folder, told by its local path only (dmem never runs git or reads a remote); a git worktree belongs
  to its main checkout's project.
- On the command line (what agents run), a workspace sees its own project, plus the technology decisions of the
  projects its `.dmem/config.toml` (never committed) refers to, without branch names, sources or people, and only
  while the session can open that project's folder. A project can turn sharing off.
- The browser (`dmem ui`) is yours: it shows every project, to review, correct and delete permanently.
- Every change is kept as an append-only event, so decisions are superseded or retracted, never silently rewritten.

## Development

```
uv sync                                          # the contributor environment (Python 3.14.10)
uv run dmem --help
uv run python -m unittest discover -s tests -t .
```

Contributor rules are in `AGENTS.md`; behavior promises are in `openspec/`.

## License

Apache 2.0.
