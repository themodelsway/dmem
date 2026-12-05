# decision-memory

A local, per-project memory of the decisions made with a coding agent (command `dmem`). Behavior promises are in `openspec/specs/` (and the open change under `openspec/changes/`); the maintainer's plan and design notes are in `review/`, which is git-ignored and may be absent; flags are in `dmem --help`. This file holds only what is not obvious from those or from the code.

## Hard rules
- **Project isolation is a must.** Each project's decisions live only in that project's store (`projects/<id>/store.sqlite`). A command answering for one project opens only that project's store, the commons and the registry (`stores.open_for`). Never write another project's content into a project store, and never copy `project`-scope data, thread names, sources or actors into the commons.
- **Private data never leaves the machine.** User data lives only under the home folder (`~/.dmem`, or `DMEM_HOME`), never in the repository; nothing syncs it anywhere. Committed files hold nothing personal; `tests/meta/test_no_personal.py` enforces it.
- **The `events` table is the source of truth and is append-only.** Change data only by appending events; derived tables are rebuilt from them. Never UPDATE or DELETE events (triggers refuse it); only prune (later phase) may remove events, explicitly.
- Read and write user data only through `dmem` commands, never by opening a store directly; to look at data use `dmem export`.

## Where to start
- The plugin is the `plugins/dmem/` folder: the `dmem` command (`src/`, `pyproject.toml`, `.python-version`), both manifests, and later the skills, hooks and installers. The marketplace catalogs (`.claude-plugin/marketplace.json`, `.agents/plugins/marketplace.json`) stay at the repository root, are named `themodelsway` (the publisher's marketplace, shared with its other plugins) and list the plugin `dmem` with `./plugins/dmem` as the source. Everything else at the root (the uv workspace `pyproject.toml`, `uv.lock`, a `.python-version` equal to the plugin's, tests, docs, `openspec/`, `review/`, `tools/`) is for contributors and must not move into the plugin; `tests/meta/test_plugin.py` enforces this.
- Run the command as `uv run dmem ...` from the repository root (`uv sync` installs the workspace).

## Code conventions
- Code is the `dmem` package in `plugins/dmem/src/dmem/`. Import siblings as `from dmem import stores`; never edit `sys.path`. There is one console command, `dmem`; each subcommand group is a module in `dmem/cli/`.
- No output shows the user's home folder in full or a stack trace: print paths through `common.hide_home`, read every path argument through `common.user_path`, and let `common.run` turn errors into one line and an exit status.
- `dmem/cli/main.py` has `build_parser()` and `main(argv) -> int`; every other `cli/` module adds its subcommands with `register(sub)`, each handler taking the parsed args. No module does work at import time. User mistakes raise `common.ToolError` (status 1) or `common.UsageError` (status 2). Verbs, stdin (`-`), `-o/--output`, JSON by default and exit codes follow the `cli-conventions` spec.
- Every function typed and documented; about 20 lines, 40 at most. Records are `TypedDict`s or dataclasses. Every text file is read and written with `encoding="utf-8"` (ruff `PLW1514`).
- Full-text queries run the FTS match first in a limited subquery, then join and filter (a direct join can make SQLite re-run the match per row; measured in the Phase 0 spike).
- Exact output strings that agents rely on (`direction_of_use`, `ensure`) are constants in `render.py`; tests compare them byte for byte.
- Checks (need `uv sync`, run from the repository root): `uv run python -m unittest discover -s tests -t .`, `uv run pyright --project pyrightconfig.json`, `uv run ruff check plugins/dmem/src plugins/dmem/hooks tests tools`, `uv run pylint --rcfile .pylintrc plugins/dmem/src plugins/dmem/hooks`. The pre-commit hook runs gitleaks, ruff, pyright and the tests; enable it with `git config core.hooksPath .githooks`.
- Tests mirror the package (`tests/test_stores.py` covers `dmem/stores.py`); `tests/meta/` checks the repository's own files. Shared helpers live in each folder's `support.py`, never in a test module, and `tests/__init__.py` points `DMEM_HOME` at a throw-away folder so no test can touch real data.
- Versions: `plugins/dmem/pyproject.toml` is the source; both plugin manifests carry the same version (a test checks it).
- A behavior change updates the matching spec and the docs in the same change.
