# project-isolation Specification

## Purpose

Keep each project's decisions physically separate, so that no business or project-specific information from one project can reach another project's agent. The only data that crosses projects is a derived, tech-only projection held in a separate commons store.

## Requirements

### Requirement: One store per project
Each project SHALL have its own store file under `projects/<project-id>/`. It holds all of that project's decisions, of either scope, and everything derived from them. No decision content of one project SHALL be written into another project's store.

#### Scenario: Business decision stays home
- **WHEN** a `project`-scope decision is recorded in project A
- **THEN** it exists only in project A's store, and no other file under the data home contains its text

### Requirement: Commons holds only the tech projection
The commons store SHALL hold, for each `tech` decision of a project whose `sharing` is `tech`, only: id, project name, title, problem, decision, why, context, consequences, rejected, topics, status, decider, validity dates and links to other commons entries. It SHALL NOT hold thread names, source pointers, actors or any `project`-scope data.

#### Scenario: Thread name withheld
- **WHEN** a `tech` decision is recorded on branch `acme-pricing-page` in a sharing project
- **THEN** its commons entry has no thread, context name, source or actor, and the text `acme-pricing-page` appears nowhere in the commons

#### Scenario: Business decision never projected
- **WHEN** a `project`-scope decision is recorded
- **THEN** the commons is unchanged

### Requirement: Commands for a project open only its store and the commons
A command answering for project B (record, show, recall, trace, export without `--all`, and later check and hooks) SHALL open only B's store, the commons and the registry. It SHALL NOT open any other project's store.

#### Scenario: Cross-project recall stays out of other stores
- **WHEN** `dmem recall --topic area-a` runs inside project B while projects A and C also have stores
- **THEN** the files opened are B's store, the commons and the registry only, as checked in tests by recording every file the process opens

#### Scenario: Naming another project
- **WHEN** `dmem recall --project A` runs inside project B
- **THEN** results come from A's entries in the commons only, and A's store is not opened

### Requirement: Owner commands are explicit
Only commands that explicitly target other projects SHALL open their stores: `export --all`, `backup`, `restore`, `rebuild --all`, `project set` for the named project, and the owner view of the browser. Skills SHALL NOT use these flags.

#### Scenario: Export of everything
- **WHEN** `dmem export --all -o all.jsonl` is run
- **THEN** every project's store is read, and the output holds every decision of every project

### Requirement: Projection follows scope and sharing
The commons SHALL be kept in step when a decision's scope or a project's sharing changes. A move from `tech` to `project`, a retract, or a switch to `sharing none` SHALL remove the affected entries. A move to `tech`, or a switch back to `sharing tech`, SHALL add them.

#### Scenario: Sharing turned off
- **WHEN** `dmem project set client_app sharing none` is run
- **THEN** every client_app entry is removed from the commons, and client_app's own store is unchanged

#### Scenario: Scope corrected
- **WHEN** a `tech` decision is edited to `scope project`
- **THEN** its commons entry is removed in the same command

### Requirement: Commons reconciliation without crossing
Each project's store SHALL record the last event projected into the commons. When a `dmem` command runs for project A and finds A's projection behind, it SHALL catch up from A's own events only. A process serving another project SHALL never repair A's projection.

#### Scenario: Crash after commit
- **WHEN** a `tech` decision committed in project A but the process stopped before updating the commons
- **THEN** the next `dmem` command run in project A adds the missing commons entry

### Requirement: Commons is rebuildable
The commons SHALL be derived data. `dmem rebuild --all` SHALL recreate it from every project store's events, applying the scope and sharing rules. Deleting the commons file SHALL lose nothing that this rebuild cannot restore.

#### Scenario: Commons deleted
- **WHEN** the commons file is deleted and `dmem rebuild --all` is run
- **THEN** the commons holds exactly the shareable tech entries it held before
