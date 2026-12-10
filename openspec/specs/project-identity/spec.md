# project-identity Specification

## Purpose

Tell which project a working folder belongs to, from the local folder alone, the same way with and without git. Decisions then belong to a project, a git worktree shares its main checkout's project, and each project controls what it shares.

## Requirements

### Requirement: The workspace folder
A command SHALL use the current directory, or `--cwd DIR` when given, and find its workspace: the nearest folder at or above it that holds `.dmem/config.toml`, never above a git checkout's top folder (the first folder holding `.git`) nor above the home folder; when none is found, the checkout's top folder, else the folder itself. A `.dmem` folder that is the data home SHALL NOT count.

#### Scenario: Subfolder of a set-up folder
- **WHEN** a command runs in `notes/` inside a set-up folder without git
- **THEN** it answers for that folder's project

#### Scenario: Nested repository
- **WHEN** a command runs inside a git checkout nested in a set-up folder
- **THEN** the workspace is the nested checkout's top folder, which is not set up

### Requirement: Local path only, no git calls
dmem SHALL tell a workspace's kind from the files on disk and SHALL NOT run git or read any remote. A `.git` folder, or a `.git` file pointing into `.git/modules/` (a submodule), is a `git` checkout; a `.git` file pointing into another checkout's `.git/worktrees/` is a `worktree` of that main checkout; a `.git` file pointing into a bare repository's `worktrees/` is a `bare-worktree`; no `.git` is a `folder`. The checked-out branch SHALL be read from `HEAD`.

#### Scenario: Git is never run
- **WHEN** any command or hook runs in a git checkout while running git would fail
- **THEN** it works the same

### Requirement: Binding by path
Which project a workspace is SHALL be kept in the database as a binding from the workspace folder's real path to a project, stored as events (`project.created`, `folder.bound`, `folder.unbound`). A folder is bound to at most one project. Only `dmem init`, `dmem project link` and the browser SHALL bind a folder. The settings file SHALL NOT hold a database key. A command in a folder that is not bound SHALL change nothing and say to run `dmem init`.

#### Scenario: Not set up
- **WHEN** `dmem record` runs in a folder that is not bound
- **THEN** it exits 1, names `dmem init`, and nothing is created

### Requirement: Init works out the situation first
`dmem init` SHALL first find whether the workspace is already set up (settings present and the folder bound), then its kind, then bind: a worktree to its main checkout's project (creating and binding the main checkout's project first when needed), a checkout or folder to the project already bound at that exact path, else to a new project named after the folder. A worktree SHALL never be a separate project. Settings found in a folder that is not bound (a copied folder) SHALL be said and set up as new. A worktree of a bare repository gets its own project, and init says how to share another folder's instead.

#### Scenario: Run twice
- **WHEN** `dmem init` runs again in a set-up workspace
- **THEN** it says the workspace is already set up as its project and changes nothing

#### Scenario: Worktree
- **WHEN** `dmem init` runs in a `git worktree`
- **THEN** the worktree uses its main checkout's project, and a worktree that was never set up also finds that project

#### Scenario: Deleted settings
- **WHEN** a bound folder's `.dmem` is deleted and `dmem init` runs there
- **THEN** the folder keeps its project and the settings are written again

### Requirement: Moved and recloned folders
A moved or recloned folder SHALL be a new path and so a new project, unless `dmem project link OLD_FOLDER`, run in it, attaches it to the project bound at the old folder. When the old folder no longer exists, its binding SHALL be released. Linking SHALL be refused when the workspace is already a project that holds decisions.

#### Scenario: Moved folder
- **WHEN** a set-up folder is moved and `dmem project link <old path>` runs in the new place
- **THEN** the new place is that project, and a folder created later at the old path is a new project

### Requirement: Registry holds no decision content
The `projects` and `folders` tables SHALL hold project ids, names, sharing settings and bound folders only, never decision content.

#### Scenario: Registry content
- **WHEN** the registry tables are inspected after decisions were recorded in two projects
- **THEN** they hold ids, names, sharing settings and folders, and no decision text

### Requirement: Project id and name
Each project SHALL get a stable id `P-` followed by a ULID when it is created, and a name taken from its folder name. Either SHALL be accepted where a command names a project it may see.

#### Scenario: Name or id
- **WHEN** `dmem project show alpha` or `dmem project show P-...` runs in alpha's workspace
- **THEN** both show the same project

### Requirement: Identity resolved at write time
The project id SHALL be stored in every event, so that rebuild never looks at a folder.

#### Scenario: Rebuild without the folder
- **WHEN** a project's folder is deleted and `dmem rebuild --all` is run
- **THEN** the project and its decisions are rebuilt unchanged

### Requirement: Sharing setting
Each project SHALL have `sharing` set to `tech` (the default) or `none`, changed with `dmem project set P sharing tech|none` (for this project or a referred one) and stored as an event (see project-isolation for its effect).

#### Scenario: Default sharing
- **WHEN** a project is created
- **THEN** its sharing is `tech`, and `dmem project show` reports it

### Requirement: Project listing respects isolation
`dmem project list` SHALL list the current project and the referred projects used on this run, name each referred project left out with its reason, and point to the browser for every project. `dmem project show P` SHALL list P's bound folders. The command line SHALL NOT list or name any other project.

#### Scenario: Unreferred project
- **WHEN** `dmem project show beta` runs in a workspace that does not refer to beta
- **THEN** it exits 1 and points to `dmem ui`
