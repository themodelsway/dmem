# project-isolation Specification

## Purpose

Keep each project's decisions physically separate, so that no business or project-specific information from one project can reach another project's agent. The only data that crosses projects is a derived, tech-only projection held in a separate commons store, and a workspace reads it only for the projects it refers to.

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

### Requirement: Links cross only between visible decisions
The commons SHALL hold a link only when both of its decisions are shareable when it is projected. A read SHALL show a link to or from another project's decision only when both ends are visible to that read, so a decision that later became `project` scope, was retracted, or belongs to a project with `sharing none` is never named, not even by its id.

#### Scenario: Link to a private decision
- **WHEN** a `tech` decision in project A depends on a `project`-scope decision of A, and project B shows the `tech` decision
- **THEN** the card has no link to the private decision, and its id appears nowhere in the commons

#### Scenario: Linked decision made private later
- **WHEN** `tech` decision X supersedes `tech` decision Y in project A, Y is then edited to `scope project`, and `dmem trace X` runs in project B
- **THEN** the trace succeeds and never names Y

### Requirement: Commands for a project open only its store and the commons
A command answering for project B (record, show, recall, trace, export without `--all`, and later check and hooks) SHALL open only B's store, the commons and the registry. It SHALL NOT open any other project's store.

#### Scenario: Cross-project recall stays out of other stores
- **WHEN** `dmem recall --topic area-a` runs inside project B while projects A and C also have stores
- **THEN** the files opened are B's store, the commons and the registry only, as checked in tests by recording every file the process opens

#### Scenario: Naming another project
- **WHEN** `dmem recall --project A` runs inside project B, whose settings refer to A
- **THEN** results come from A's entries in the commons only, and A's store is not opened

### Requirement: Referred projects
A workspace SHALL see other projects' shared tech decisions only from the projects named in its settings file, `.dmem/config.toml` in the project's folder, under `[referred-projects]` as `name = "folder"`. On every command, a referred project SHALL be used only when (1) its folder is the folder dmem last saw that project in, (2) its sharing is `tech`, and (3) the running process can open the folder (a real listing attempt, so the agent's sandbox decides). The commons query SHALL select no entry of any other project. The read commands (`recall`, `show`, `check`, `topics`, `trace`) SHALL accept `--refer-other-projects NAMES` (comma-separated, `none` for none) to use only those referred projects; a name not in the settings, or one that fails a check, SHALL be an error. A response SHALL list each referred project left out, with its reason, under `referred_skipped`. Without settings, a workspace SHALL see only its own decisions. The `.dmem` folder SHALL hold a `.gitignore` ignoring everything in it.

This follows the agent host's folder permissions; it is not an enforcement boundary against a process that can read the data home directly.

#### Scenario: Not referred
- **WHEN** project B has shared tech decisions and project A's settings do not name B
- **THEN** no read in A shows B's decisions, and `dmem recall --project B` in A fails, naming the settings

#### Scenario: Folder the session cannot open
- **WHEN** A refers to B, and the agent's sandbox denies reading B's folder
- **THEN** reads in A show none of B's decisions, list `{"name": "B", "reason": "folder not accessible from this session"}` under `referred_skipped`, and `--refer-other-projects B` fails

#### Scenario: Only this project
- **WHEN** `--refer-other-projects none` is given
- **THEN** only the current project's decisions are shown

### Requirement: First workspace settings
`dmem init` run in a project folder without settings SHALL write `.dmem/config.toml` and `.dmem/.gitignore`. It SHALL refer every other project whose sharing is `tech` and that has a folder the process can open and that the identity rule still gives to that project, and print the names it referred. It SHALL never change existing settings, and SHALL write none when the folder's `.dmem` is the data home itself.

#### Scenario: Sandboxed first run
- **WHEN** `dmem init` runs in project A under a sandbox that can read B's folder but not C's, and both share
- **THEN** the settings refer to B and not to C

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

### Requirement: Sharing none takes effect at once
Once `sharing none` is stored for a project, no read in another project SHALL show that project's entries, even while the commons still holds them, for example after the command stopped before clearing the commons. A projection SHALL read the sharing setting after taking the commons write lock, so a session that started before the switch cannot put entries back. The next `dmem` command in that project SHALL remove any entries left behind.

#### Scenario: Switch stopped halfway
- **WHEN** `dmem project set A sharing none` stores the setting but stops before clearing the commons
- **THEN** recall in project B shows none of A's entries, and the next command in A removes them from the commons

#### Scenario: Writer started before the switch
- **WHEN** a session in project A opened while sharing was `tech`, sharing is switched to `none`, and the session then projects its change
- **THEN** the commons holds no entry of A

### Requirement: Commons reconciliation without crossing
Each project's store SHALL record the last event projected into the commons, and SHALL only ever record an event that was read before that projection started, so an event another session committed meanwhile is never marked as projected. When a `dmem` command runs for project A and finds A's projection behind, it SHALL catch up from A's own events only. A process serving another project SHALL never repair A's projection.

#### Scenario: Crash after commit
- **WHEN** a `tech` decision committed in project A but the process stopped before updating the commons
- **THEN** the next `dmem` command run in project A adds the missing commons entry

#### Scenario: Another session's change during a projection
- **WHEN** session 1 is catching up project A's projection and session 2 tries to change a decision of A
- **THEN** session 2 waits until the catch-up has finished (a catch-up holds A's store), so the marker never covers its change

### Requirement: Withdrawal fails closed
A change that can withdraw a decision from the commons or change what it shows there (an edit, a retraction, a prune) SHALL remove the decision's commons entry before the change commits. A command that catches up project A SHALL also project A again in full when the commons holds a different number of A's entries than A shares. So an interruption at any point leaves a withdrawn decision missing from the commons, never visible to another project, and the next command in A restores whatever is still shareable.

#### Scenario: Stopped after a scope change committed
- **WHEN** a `tech` decision of project A is edited to `project` scope and the process stops before updating the commons
- **THEN** a command in project B never shows the decision, and the next command in A leaves it out

#### Scenario: Stopped before the change committed
- **WHEN** the same edit fails after the entry was removed and before the change was stored
- **THEN** the decision is still `tech`, and the next command in A puts its entry back

### Requirement: Shared links follow visibility
When a decision becomes shareable or stops being shareable, the commons entries of the decisions linking to it SHALL be projected again, so a shared card lists a link exactly when both ends are shareable.

#### Scenario: Dependency made shareable later
- **WHEN** a `tech` decision depends on a `project`-scope decision of the same project, and that dependency is then edited to `tech`
- **THEN** the shared card of the first decision lists the dependency

### Requirement: Trust boundary
dmem SHALL NOT send, sync or upload any data, and SHALL NOT call a model or a network service. Everything it prints (hook output, command output, harvest windows) goes to the agent session the user runs, which treats it like any file it reads and is governed by that agent host's own data handling. Within that boundary, dmem SHALL print only the current project's decisions and the commons entries of the referred projects visible to it, SHALL redact secrets from harvest windows, SHALL have the harvest skill ask before a first harvest reads a project's history, and the hooks SHALL print nothing when the project of a folder cannot be told for certain.

#### Scenario: Docs state the boundary
- **WHEN** the plugin README and the command reference are read
- **THEN** both say that dmem sends nothing anywhere and that its output goes to the agent session, under the agent host's own data handling

### Requirement: Reads catch up without waiting
A command that only reads SHALL catch its project's projection up only when it can do so without waiting for another session's lock. Otherwise it SHALL answer without catching up and leave that to a later command.

#### Scenario: Read while the commons is locked
- **WHEN** project A's projection is behind, another session holds the commons write lock, and `dmem recall` runs in A
- **THEN** recall answers without waiting, and a later command catches A's projection up

### Requirement: Commons is rebuildable
The commons SHALL be derived data. `dmem rebuild --all` SHALL recreate it from every project store's events, applying the scope and sharing rules. Deleting the commons file SHALL lose nothing that this rebuild cannot restore. When a project store's derived tables are rebuilt (a schema upgrade, `dmem rebuild` or prune), the next command for that project SHALL publish its whole shareable state to the commons again.

#### Scenario: Commons deleted
- **WHEN** the commons file is deleted and `dmem rebuild --all` is run
- **THEN** the commons holds exactly the shareable tech entries it held before

#### Scenario: Schema upgrade changes a replayed status
- **WHEN** a project store is opened by a version whose replay gives a shared decision a different status
- **THEN** the next command for that project shows the new status in the commons
