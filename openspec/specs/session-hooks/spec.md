# session-hooks Specification

## Purpose

Keep the decision memory present without anyone asking: a short brief at session start, a one-line pointer when a prompt names a decided topic, and a queue of finished sessions for the harvest. All of this comes from a small standard-library script that reads only caches, never a store, and never gets in the agent's way.

## Requirements

### Requirement: Session brief
At session start, the hook SHALL print a brief for the project of the session's folder, in at most 8 lines:
- the project name and the number of its accepted decisions;
- up to 5 of its most recent accepted decisions as listing lines;
- one line saying to use `recall-decisions` before settling a choice and `capture-decision` once one is settled.

It SHALL print nothing when the folder belongs to no project with decisions.

#### Scenario: Project with decisions
- **WHEN** a session starts in a project with 7 accepted decisions
- **THEN** the output names the project and the count, lists the 5 most recent, and names both skills

#### Scenario: Unknown folder
- **WHEN** a session starts in a folder no project was seen in
- **THEN** the hook prints nothing and exits 0

### Requirement: Topic hint on a prompt
On each prompt, the hook SHALL print at most 3 lines when the prompt's words match topics of the project's own decisions. Each line gives the topic, the number of decisions and up to 3 short ids. It SHALL never hint at other projects' topics: the hook runs outside the agent's sandbox, so it cannot tell which referred projects the session may read. It SHALL print nothing when no topic matches.

#### Scenario: Prompt about a decided topic
- **WHEN** the project has 2 decisions under `logging` and the prompt asks to change the logging format
- **THEN** one line names `logging`, the count 2 and both ids, and points at `recall-decisions`

#### Scenario: Unrelated prompt
- **WHEN** no topic word appears in the prompt
- **THEN** the hook prints nothing

### Requirement: Harvest queue
At session end, the hook SHALL append one JSON line to `harvest/queue.jsonl` in the data home, with the session id, the transcript path, the folder and the time. It SHALL do nothing when the data home does not exist.

#### Scenario: Session ends
- **WHEN** a session ends in an initialized data home
- **THEN** the queue gains one line with that session's id and transcript path

### Requirement: Hooks never get in the way
The hook script SHALL exit 0 in every case, SHALL NOT open a store, SHALL read only the cache files and its input (besides loading the plugin's own identity module and asking git about the folder), and SHALL finish within 100 ms on a cached data home, in a plain folder and in a git checkout. Its git calls SHALL share one time budget per run that ends well before the hook's declared timeout; when git does not answer within it, the hook SHALL print nothing rather than guess the project. Every hook SHALL declare a timeout of at most 3 seconds, which every supported agent host accepts unchanged. It SHALL use only the Python standard library and run on Python 3.9 or newer.

#### Scenario: Broken input
- **WHEN** the hook gets invalid JSON on stdin or the caches are missing
- **THEN** it prints nothing and exits 0

#### Scenario: Git is slow
- **WHEN** every git call takes longer than the hook's git budget
- **THEN** the hook prints nothing and exits 0 before its declared timeout

### Requirement: Caches follow every session
`dmem` SHALL refresh the hook caches at the end of every read or write session, using only the stores that session has open, and SHALL write each file under a temporary name and then rename it. The index SHALL carry the registry's last event number, and a refresh SHALL NOT replace an index made from a newer registry state. A failure to write a cache SHALL NOT fail the command. `restore` and the full `rebuild` SHALL delete the caches, and a sharing change SHALL rewrite the index. The caches SHALL hold no other project's decisions or topics: the index names projects, their identity and folders only, and a brief holds one project's own decisions.

#### Scenario: Record updates the brief
- **WHEN** a decision is recorded in a project
- **THEN** that project's brief cache counts it and lists it first

#### Scenario: Private decisions stay out of other briefs
- **WHEN** project B records a `project`-scope decision under `area-c`
- **THEN** no cache file used for project A mentions `area-c` or the decision

#### Scenario: Another project's topic in a prompt
- **WHEN** project A refers to project B, B has a shared decision under `caching`, and a prompt in A mentions caching
- **THEN** the hook prints nothing about B

### Requirement: Same identity rule as the commands
The hook SHALL tell the session's project by the same rule and the same code as the commands (project-identity: git root commits and the normalized `origin`, else the exact folder for a weak identity), using the identities and folders the cache index holds. When that rule finds no project, or finds several projects that could claim the folder, the hook SHALL print nothing. A parent folder SHALL NOT lend its project to a folder inside a different git checkout.

#### Scenario: Same repository in a new place
- **WHEN** a project's checkout is cloned with the same `origin` to a folder dmem has never seen and a session starts there
- **THEN** the brief of that project is printed

#### Scenario: Fork of a project
- **WHEN** a fork of a project (same history, different `origin`) that dmem has never seen opens a session
- **THEN** the hook prints nothing, as `dmem recall` there shows none of that project's decisions

#### Scenario: Nested repository
- **WHEN** a git checkout lies inside a project's plain folder and a session starts in it
- **THEN** the hook prints nothing

#### Scenario: Checkout several projects could claim
- **WHEN** a repository and its fork are both projects and a session starts in a new checkout of that history without `origin`
- **THEN** the hook prints nothing
