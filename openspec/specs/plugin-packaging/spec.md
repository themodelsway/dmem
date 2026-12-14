# plugin-packaging Specification

## Purpose

Keep the repository installable as one plugin for both Claude Code and Codex. Everything a user installs lives in one plugin folder, and contributor files stay outside it.

## Requirements

### Requirement: Dependencies load only where needed
A runtime dependency used by one command SHALL be imported only when that command runs. Importing the `dmem` package, printing help, and running any other command SHALL NOT import it.

#### Scenario: Recall without the browser's dependencies
- **WHEN** `dmem recall` runs
- **THEN** none of the web server's modules are imported

#### Scenario: Help stays fast
- **WHEN** `dmem --help` runs
- **THEN** none of the web server's modules are imported and it exits 0

### Requirement: Page files ship in the package
The files the browser page needs SHALL be inside the plugin's `src/dmem/` package and included when the package is built, so that an installed plugin serves the page without the repository.

#### Scenario: Built package
- **WHEN** the plugin is built into a wheel
- **THEN** the wheel contains the page, its script and its styles

### Requirement: Pinned dependency ranges
Every runtime dependency SHALL have a lower and an upper version bound in the plugin's `pyproject.toml`, and the lock file SHALL hold the resolved versions.

#### Scenario: Unbounded dependency
- **WHEN** a runtime dependency is listed without an upper bound
- **THEN** the test suite fails and names it

### Requirement: Marketplace catalogs for both agents
The repository root SHALL hold a Claude Code catalog at `.claude-plugin/marketplace.json` and a Codex catalog at `.agents/plugins/marketplace.json`. Each lists one plugin, `dmem`, with source `./plugins/dmem`. The Codex entry SHALL carry an installation policy and a category.

#### Scenario: Catalog points at the plugin
- **WHEN** either catalog is read
- **THEN** it lists exactly one plugin named `dmem` whose source folder exists and holds a manifest

### Requirement: Development catalog name
Both catalogs SHALL be named `dmem-dev`, for installing from a checkout, so that adding this repository never replaces the publisher's `themodelsway` marketplace, which lives in its own repository and pins this repository's plugin folder at a commit.

#### Scenario: Catalog name
- **WHEN** either catalog is read
- **THEN** its name is `dmem-dev`

### Requirement: Manifests carry one version
The plugin folder SHALL hold a Claude Code manifest at `.claude-plugin/plugin.json` and a Codex manifest at `plugin.json`. Both SHALL carry the name `dmem`, a description, and the version from the plugin's `pyproject.toml`. No other manifest SHALL exist.

#### Scenario: Version bump
- **WHEN** the version in `plugins/dmem/pyproject.toml` changes and a manifest still has the old one
- **THEN** the test suite fails and names the manifest

### Requirement: Plugin folder is complete on its own
The plugin folder SHALL hold `pyproject.toml`, `.python-version`, `LICENSE`, `README.md` and the `src/dmem/` package. Its `LICENSE` SHALL be identical to the repository's.

#### Scenario: Missing file
- **WHEN** `plugins/dmem/README.md` is removed
- **THEN** the test suite fails and names the missing file

### Requirement: Contributor files stay outside the plugin
Tests, docs, specs, tools, contributor guidance (`AGENTS.md`, `CLAUDE.md`), lint and type-check configs, git hooks and the lock file SHALL NOT be inside the plugin folder. Plugin files (`src`, `skills`, `setup`, `hooks`) SHALL NOT be at the repository root.

#### Scenario: Test folder moved into the plugin
- **WHEN** a `tests` folder appears inside `plugins/dmem/`
- **THEN** the test suite fails and says it must stay at the repository root

### Requirement: Contributor workspace
The repository root SHALL be a uv workspace whose only member is the plugin, with one `uv.lock`, and no console scripts of its own. The root and plugin `.python-version` files SHALL be equal, and so SHALL the uv minimum versions at the root and in the plugin.

#### Scenario: Python pin drift
- **WHEN** the root `.python-version` differs from the plugin's
- **THEN** the test suite fails and shows both values

### Requirement: Skills ship in the plugin
The skills SHALL be in the plugin's `skills/` folder, and both agents SHALL find them when the plugin is installed. If the Codex manifest must name the skills folder, it SHALL do so.

#### Scenario: Skills folder
- **WHEN** the plugin folder is read
- **THEN** it has a `skills/` folder holding `recall-decisions` and `capture-decision`, and no `skills/` folder exists at the repository root

### Requirement: Hooks ship in the plugin
The plugin SHALL hold `hooks/hooks.json` declaring SessionStart, UserPromptSubmit and SessionEnd, each running `hooks/dmem_hook.py` through `python3` with the plugin folder taken from `CLAUDE_PLUGIN_ROOT`. The script SHALL NOT import the `dmem` package.

#### Scenario: Hook file
- **WHEN** `hooks/hooks.json` is read
- **THEN** it declares the three events, and each command names `${CLAUDE_PLUGIN_ROOT}/hooks/dmem_hook.py`
