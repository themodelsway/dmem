# project-identity Specification

## Purpose

Resolve a working folder to a stable project identity. Decisions then belong to the project rather than to a folder path, clones, worktrees and moves keep their history, and each project controls what it shares.

## Requirements

### Requirement: Identity from git history
For a folder inside a git repository with at least one commit, the project identity SHALL be its root commits (all of them, sorted) plus the normalized `origin` URL. The `origin` URL is normalized by lowercasing the host, removing credentials and a trailing `.git`, and treating ssh and https forms as equal.

#### Scenario: Clone in another folder
- **WHEN** a decision is recorded from a clone of a repository that already has decisions, in a different folder, with the same `origin`
- **THEN** the decision goes into the existing project's store, and a new Path is added to the project

#### Scenario: Worktree
- **WHEN** a decision is recorded from a `git worktree` of a known repository
- **THEN** it belongs to the same project as the main checkout

### Requirement: Forks and late remotes
The same root commit with different `origin` URLs SHALL resolve to different projects. The same root commit where one side has no `origin` SHALL resolve to the existing project. When more than one known project could match that way, the folder SHALL resolve to the project it was last seen in; if it was never seen, the command SHALL exit 1 without reading or changing anything, list the candidate projects, and ask for the repository's `origin` to be set.

#### Scenario: Fork
- **WHEN** a repository and its fork share a root commit and have different `origin` URLs
- **THEN** they are two projects, with two separate stores

#### Scenario: Checkout without origin of a repository and its fork
- **WHEN** a repository and its fork are both known projects, and a decision is recorded from a new checkout of the same history with no `origin`
- **THEN** the command exits 1, names both projects, asks for `git remote add origin URL`, and records nothing

#### Scenario: Remote added later
- **WHEN** a local repository with decisions later gets an `origin`
- **THEN** new decisions still go to the same project, and its stored remote is updated

### Requirement: Weak identity fallback
A folder that is not in a git repository, that is in a repository with no commits, or that is in a shallow clone whose root cannot be trusted, SHALL use its absolute path as identity, flagged `weak`. A shallow clone whose normalized `origin` matches a known project SHALL resolve to that project.

#### Scenario: Plain folder
- **WHEN** a decision is recorded from a folder that is not in a git repository
- **THEN** the project is created with identity strength `weak`, and `dmem project show` says so

### Requirement: Registry holds identity only
Project identities, names, paths and sharing settings SHALL be kept in the registry store as events. The registry SHALL NOT hold any decision content.

#### Scenario: Registry content
- **WHEN** the registry is inspected after decisions were recorded in two projects
- **THEN** it holds project ids, names, identities, paths and sharing settings, and no decision text

### Requirement: Project id and name
Each project SHALL get a stable id `P-` followed by a ULID when it is first seen, and a name taken from the repository folder name. Either SHALL be accepted by `--project`.

#### Scenario: Ambiguous name
- **WHEN** two projects share the name `app`
- **THEN** `--project app` exits 1 and lists both projects with their ids

### Requirement: Identity resolved at write time
Commands that need a project SHALL use the current directory, or `--cwd DIR` when given. The resolved project id SHALL be stored in the events, so that rebuild never runs git.

#### Scenario: Rebuild without the repository
- **WHEN** a project's folder is deleted and `dmem rebuild --all` is run
- **THEN** the project and its decisions are rebuilt unchanged

### Requirement: Sharing setting
Each project SHALL have `sharing` set to `tech` (the default) or `none`, changed with `dmem project set P sharing tech|none` and stored as a registry event (see project-isolation for its effect on the commons).

#### Scenario: Default sharing
- **WHEN** a project is first seen
- **THEN** its sharing is `tech`, and `dmem project show` reports it

### Requirement: Project listing respects isolation
Inside a project, `dmem project list` SHALL list the current project and the projects whose sharing is `tech`. Projects with `sharing none` SHALL appear only with `--all`. `dmem project show P` SHALL list P's paths, with first and last seen dates.

#### Scenario: Private project hidden
- **WHEN** `client_app` has `sharing none` and `dmem project list` runs inside another project
- **THEN** client_app is not listed, and `dmem project list --all` lists it
