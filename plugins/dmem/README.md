# decision-memory plugin

Decision memory for Claude Code and Codex: it records the decisions made with your agent, per project, and brings the
relevant ones back when similar work comes up. This folder is the installable plugin; the full documentation is in
the repository's `README.md` and `docs/`.

## What is here

- `skills/`: the four skills. `recall-decisions` looks up earlier decisions before a choice; `capture-decision`
  records one once a choice is settled; `harvest-decisions` imports the decisions already made in a project from its
  history, as unreviewed; `curate-decisions` reviews, prunes, merges topics and links a moved folder.
- `hooks/`: a session brief at start, a one-line pointer on prompts that name a decided topic, and the harvest queue
  at session end. The script uses only the standard library and needs `python3` 3.9 or newer on the path.
- `src/`, `pyproject.toml`, `.python-version`: the `dmem` command the skills run.

## Installing

dmem is not yet listed in the themodelsway marketplace. Until it is, load this folder from a checkout: in Claude
Code, `claude --plugin-dir PATH-OF-THIS-FOLDER`; in Codex, add the repository as a plugin marketplace, install
`dmem` and trust its hooks. The repository's `README.md` has the steps.

## Privacy

Decisions are stored in `~/.dmem` (or the folder named by `DMEM_HOME`), in one database file, readable only by the
user on macOS and Linux. A project sees its own decisions and, of the projects its settings refer to, only their
technology decisions; isolation is enforced in the plugin's code. dmem sends nothing anywhere and calls no model;
what it prints goes into the agent session, and content the agent sends to a model is handled under the policies and
privacy settings of the provider serving it. The repository's `README.md` has the details.

## License

Apache License 2.0. See `LICENSE`.
