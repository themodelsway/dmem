# Contributing to dmem

This page is for contributors who work on dmem from a checkout of the repository. Conventions for contributors and
for coding agents are in `AGENTS.md`, which `CLAUDE.md` imports; the plugin's skills carry their own rules, because
a plugin does not load either file. The promised behavior is in `openspec/specs/`. Using dmem is described in the
[README](../README.md) and the [manual](manual.md).

## Setting up a checkout

Requirements: macOS or Linux, [uv](https://docs.astral.sh/uv/) (it installs the pinned Python, see
`.python-version`), and, for contributors who commit, [gitleaks](https://github.com/gitleaks/gitleaks) and the
OpenSpec command line (`openspec`).

```
uv sync                                    # creates the environment and installs dmem into it
uv run dmem --help
```

Commands in a checkout run as `uv run dmem ...` from the repository root: its `pyproject.toml` is a uv workspace
around `plugins/dmem`, so the one `uv.lock` and its environment are there. Tests and experiments never use your real
data: `tests/__init__.py` points `DMEM_HOME` at a throw-away folder, and a manual try-out can do the same
(`DMEM_HOME=/tmp/dmem-try uv run dmem init --cwd /tmp/some-folder`). A test never writes `.dmem` into this
repository: it gives `init` a `--cwd`.

## Installing the plugin from a checkout

This is for trying changes before they are published. The repository carries its own catalogs, named `dmem-dev`, so
adding it never replaces the published `themodelsway` marketplace.

- **One session in Claude Code:** `claude --plugin-dir plugins/dmem` loads the four skills and the hooks for that
  session only. Start it from the repository root, so `CLAUDE.md` and the OpenSpec skills stay loaded too.
- **Installed, in Claude Code or Codex:** set `DMEM_CHECKOUT` to the full path of the checkout (the quotes keep a
  path with spaces in one piece), then:

| Step | Claude Code | Codex |
|---|---|---|
| Register the checkout | `claude plugin marketplace add "$DMEM_CHECKOUT"` | `codex plugin marketplace add "$DMEM_CHECKOUT"` |
| Install the plugin | `claude plugin install dmem@dmem-dev` | `codex plugin add dmem@dmem-dev` |
| Pick up later changes | `claude plugin uninstall dmem@dmem-dev`, then install it again | `codex plugin add dmem@dmem-dev` again |

`claude plugin update` does nothing while the version number stays the same, hence the reinstall. In Codex, follow
the README's [Install on Codex](../README.md#install-on-codex) setup steps with `dmem-dev` in place of
`themodelsway`: set dmem up from a terminal before trusting the hooks.

Keep only one copy of dmem enabled. With both `dmem@dmem-dev` and `dmem@themodelsway` installed, every hook runs
twice: the hints come twice and each session is queued twice. To go back to the published plugin, remove the
checkout copy first (`claude plugin uninstall dmem@dmem-dev`, or `codex plugin remove dmem@dmem-dev`).

Never test against your real agent configuration: use a throw-away `CLAUDE_CONFIG_DIR` and `CODEX_HOME`, and a
throw-away `DMEM_HOME`.

## Layout

The plugin is the `plugins/dmem/` folder, which holds everything used at run time; the repository root holds the
marketplace catalogs and everything for contributors, none of which an installed plugin needs
(`tests/meta/test_plugin.py` checks this).

| Path | Holds |
|---|---|
| `plugins/dmem/src/dmem/` | the `dmem` package: one module per concern, `cli/` with one module per subcommand group, `harvest/`, `ui/` (the browser's server and page) |
| `plugins/dmem/skills/` | the four skills, one `SKILL.md` each |
| `plugins/dmem/hooks/` | `hooks.json` and `dmem_hook.py`, standard library only, Python 3.9 or newer |
| `plugins/dmem/.claude-plugin/plugin.json`, `plugins/dmem/plugin.json` | the plugin manifests: Claude Code's and Codex's |
| `plugins/dmem/pyproject.toml`, `.python-version` | the package and its pinned Python; the version is the plugin's version |
| `.claude-plugin/marketplace.json`, `.agents/plugins/marketplace.json` | the marketplace catalogs |
| `tests/` | tests mirroring the package (`tests/test_stores.py` covers `dmem/stores.py`), `tests/meta/` for the repository's own files |
| `docs/` | these pages |
| `openspec/` | the specs (`specs/`) and open changes (`changes/`) |
| `tools/` | contributor scripts: `privacy_scan.py` |
| `review/` | the maintainer's notes; ignored by git and may be absent |

Inside the package, only the scoping layer (`ledger.py`, `search.py`) reads the decision tables, and every read
names its project or a scope; `tests/meta/test_isolation_layer.py` enforces it. The `events` table is the source of
truth and append-only; change data only by appending events.

## Development

Checks, from the repository root:

```
uv run python -m unittest discover -s tests -t .
uv run pyright --project pyrightconfig.json
uv run ruff check plugins/dmem/src plugins/dmem/hooks tests tools
uv run pylint --rcfile .pylintrc plugins/dmem/src plugins/dmem/hooks
openspec validate --all --strict
```

`tests/ui/test_page_state.py` runs the browser's page script in Node.js; without `node` on the path it is skipped.

- Every function is typed and documented, about 20 lines and 40 at most; records are `TypedDict`s or dataclasses;
  every text file is read and written as UTF-8.
- A behavior change updates the matching spec and these docs in the same change. `tests/meta/test_docs.py` checks
  that every `dmem` command written in the docs and skills is real, and that every subcommand's help names each
  argument and shows a real example.
- Versions: `plugins/dmem/pyproject.toml` is the source; both plugin manifests carry the same version (a test checks
  it).

The pre-commit hook runs gitleaks, ruff, pyright, the tests, and strict OpenSpec validation of the staged specs.
Enable it once per clone:

```
git config core.hooksPath .githooks
```

## Keeping personal data out of commits

User data lives only in the data home, never in the repository; a workspace's `.dmem/` folder is ignored by its own
`.gitignore`. Committed files must hold nothing personal:

- Examples in specs, skills, docs and tests use generic placeholders (`alpha`, `area-a/item-a`, `option A`), never
  a real project or a real conversation.
- `tests/meta/test_no_personal.py` scans every file git would commit for home-folder paths, email addresses, phone
  numbers, and the contributor's login name and git email (read at test time, never stored). It also fails on a file
  of a type `tools/privacy_scan.py` does not list: data a test needs (a transcript, a database) is built in a
  temporary folder, never committed.
- Before a release, scan its range and the plugin as shipped: `uv run python tools/privacy_scan.py TAG..HEAD`, with
  TAG the last release, checks every file each commit added or changed (so text added and removed again is still
  found) and every file under `plugins/dmem/`. With no range it scans all of the history.
- The pre-commit hook runs gitleaks on the staged changes for secrets.
- To look at real data, use `dmem export`; never open the database directly, and never paste its content into a
  committed file.
