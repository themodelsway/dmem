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

### Requirement: A binding counts only with readable settings
A workspace SHALL be its bound project only while the running process can open its `.dmem/config.toml` (a real open, so the agent's sandbox decides). The same rule SHALL decide every command, the hooks, the harvest's sources and referred projects. A worktree without its own settings SHALL use its main checkout's project only while those can be opened. A bound folder without readable settings SHALL show nothing and change nothing until `dmem init` restores it.

#### Scenario: Folder replaced at the same path
- **WHEN** a set-up folder is deleted and a new, empty folder is made at the same path
- **THEN** `recall` there answers for no project, the session hooks print nothing, and `record` exits 1 naming `dmem init`

#### Scenario: Settings the session cannot open
- **WHEN** the agent's sandbox denies reading a bound workspace's `.dmem/config.toml`
- **THEN** commands and hooks there act as in a folder that is not set up

### Requirement: Local path only, no git calls
dmem SHALL tell a workspace's kind from the files on disk and SHALL NOT run git or read any remote. A `.git` folder, a submodule's `.git` file, or a `.git` file that does not prove a worktree is a `git` checkout; no `.git` is a `folder`. The checked-out branch SHALL be read from `HEAD`.

#### Scenario: Git is never run
- **WHEN** any command or hook runs in a git checkout while running git would fail
- **THEN** it works the same

### Requirement: Telling a worktree
A `.git` file SHALL be a linked worktree only when the git folder it names has a `commondir` and a `gitdir` that names this folder's `.git` back: a `worktree` when the shared git folder is not bare, else a `bare-worktree`. A worktree's main checkout SHALL be the folder holding its shared git folder when that is named `.git`, else the bound folder whose `.git` file names the shared git folder (a main checkout made with `--separate-git-dir`).

#### Scenario: Copied pointer
- **WHEN** a folder holds only a copy of a real worktree's `.git` file
- **THEN** it is not that worktree, and it gets nothing of the main checkout's project

#### Scenario: Main checkout with its git folder elsewhere
- **WHEN** a worktree is added to a checkout made with `git init --separate-git-dir`, whose folder is set up
- **THEN** the worktree uses that checkout's project

### Requirement: Binding by path
Which project a workspace is SHALL be kept in the database as a binding from the workspace folder's real path to a project, stored as events (`project.created`, `folder.bound`, `folder.unbound`). A folder is bound to at most one project. Only `dmem init`, `dmem project link` and the browser SHALL bind a folder. The settings file SHALL NOT hold a database key. A command in a folder that is not bound SHALL change nothing and say to run `dmem init`.

#### Scenario: Not set up
- **WHEN** `dmem record` runs in a folder that is not bound
- **THEN** it exits 1, names `dmem init`, and nothing is created

### Requirement: Init works out the situation first
`dmem init` SHALL first find whether the workspace is already set up (settings readable and the folder bound), then its kind, then bind: a worktree to its main checkout's project (creating and binding that project first when needed, and writing the main checkout's settings when it has none), a checkout or folder to the project already bound at that exact path, else to a new project named after the folder. A worktree whose main checkout dmem can tell SHALL never be a separate project.

#### Scenario: Run twice
- **WHEN** `dmem init` runs again in a set-up workspace
- **THEN** it says the workspace is already set up as its project and changes nothing

#### Scenario: Worktree
- **WHEN** `dmem init` runs in a `git worktree`
- **THEN** the worktree uses its main checkout's project, and a worktree that was never set up also finds that project

### Requirement: Init names a reused project
Reusing a project bound at the path SHALL name it with its decision count and say that `dmem init --new` starts a new project instead (without git, dmem cannot tell a folder whose settings were deleted from a different project at the same path). `--new` SHALL bind the folder to a new project, the earlier project keeping its decisions, and SHALL be refused in a worktree.

#### Scenario: Deleted settings
- **WHEN** a bound folder's `.dmem` is deleted and `dmem init` runs there
- **THEN** the folder keeps its project, init names it with its decision count and mentions `--new`, and the settings are written again

#### Scenario: A different project at an old path
- **WHEN** `dmem init --new` runs in a folder whose path was bound to another project
- **THEN** the folder is a new project, and the earlier project keeps its decisions

### Requirement: Copied settings and worktrees init cannot place
Settings found in a folder that is not bound (a copied folder) SHALL be said and set up as new. A worktree of a bare repository, or one whose main checkout dmem cannot tell, SHALL get its own project, and init SHALL say how to share another folder's instead.

#### Scenario: Copied folder
- **WHEN** a set-up folder's settings are copied into another folder and `dmem init` runs there
- **THEN** init says the folder is not bound to a project, and the copy becomes a new project

### Requirement: Moved and recloned folders
A moved or recloned folder SHALL be a new path and so a new project, unless `dmem project link FOLDER`, run in it, attaches it to another folder's project. When FOLDER exists, it SHALL be a workspace whose settings the running process can open, and its project is used. Linking SHALL be refused when the workspace is already a project that holds decisions.

#### Scenario: Link to a folder the session cannot read
- **WHEN** `dmem project link FOLDER` names a bound folder whose settings are missing or cannot be opened
- **THEN** it exits 1 and nothing changes

### Requirement: Linking a folder that is gone
When FOLDER no longer exists (a moved folder), dmem cannot check it, so the user SHALL confirm in their own terminal by typing the project's name; without a terminal (an agent's shell) the link SHALL be refused without naming the project. A confirmed link SHALL release the old path, so a folder created there later is a new project.

#### Scenario: Moved folder
- **WHEN** a set-up folder is moved and `dmem project link <old path>` runs in the new place, in the user's terminal, and the user types the project's name
- **THEN** the new place is that project, and a folder created later at the old path is a new project

#### Scenario: Link from an agent's shell
- **WHEN** an agent runs `dmem project link <a path that is gone>` without a terminal
- **THEN** it exits 1, names no project, and nothing changes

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
Each project SHALL have `sharing` set to `tech` (the default) or `none`, changed with `dmem project set P sharing tech|none` (for this workspace's own project only) and stored as an event (see project-isolation for its effect).

#### Scenario: Default sharing
- **WHEN** a project is created
- **THEN** its sharing is `tech`, and `dmem project show` reports it

### Requirement: Project listing respects isolation
`dmem project list` SHALL list the current project and the referred projects used on this run, name each referred project left out with its reason, and point to the browser for every project. `dmem project show P` SHALL list P's bound folders for the current project, and for a referred project only the folder referred here. The command line SHALL NOT list or name any other project.

#### Scenario: Unreferred project
- **WHEN** `dmem project show beta` runs in a workspace that does not refer to beta
- **THEN** it exits 1 and points to `dmem ui`
