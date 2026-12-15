# session-hooks Specification

## Purpose

Keep the decision memory present without anyone asking: a two-line note at session start, a one-line pointer when a prompt names a decided topic, and a queue of finished sessions for the harvest. All of this comes from a small standard-library script that reads only caches, never a store, and never gets in the agent's way.

## Requirements

### Requirement: Session brief
At session start, the hook SHALL print two lines for the project of the session's folder: the project name with the number of its accepted decisions (`no decisions yet` when it has none, so the agent knows to record the first), and a line saying to use `recall-decisions` before settling a choice and `capture-decision` once one is settled. It SHALL list no decision. It SHALL print nothing when the folder belongs to no project.

#### Scenario: Project with decisions
- **WHEN** a session starts in a project with 7 accepted decisions
- **THEN** the output is two lines, naming the project, the count and both skills, and no decision

#### Scenario: Project with no decisions yet
- **WHEN** a session starts in a set-up project that has no accepted decisions
- **THEN** the output is two lines, the first `Decision memory for <name>: no decisions yet.` and the second naming both skills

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
The hook script SHALL exit 0 in every case, SHALL NOT open the database, SHALL NOT run git or any other program, SHALL read only the cache files, its input and the folders' `.dmem` and `.git` entries (besides loading the plugin's own identity module), and SHALL finish within 100 ms on a cached data home, in a plain folder and in a git checkout. It SHALL use only the Python standard library and run on Python 3.9 or newer.

#### Scenario: Broken input
- **WHEN** the hook gets invalid JSON on stdin or the caches are missing
- **THEN** it prints nothing and exits 0

#### Scenario: Git unavailable
- **WHEN** running git would fail and a session starts in a set-up checkout
- **THEN** the brief is printed as usual

### Requirement: Hook timeouts
Every hook SHALL declare a timeout of at most 3 seconds, which every supported agent host accepts unchanged.

#### Scenario: Hook manifest
- **WHEN** the plugin's hook manifest is read
- **THEN** every hook has a timeout of at most 3 seconds

### Requirement: Caches follow every session
`dmem` SHALL refresh the hook caches at the end of every read or write session, using only the database that session has open, and SHALL write each file under a temporary name and then rename it. A failure to write a cache SHALL NOT fail the command. `restore` and the full `rebuild` SHALL delete the caches, and a prune, from the command line or the browser, SHALL refresh the brief of every project it removed decisions from.

#### Scenario: Record updates the brief
- **WHEN** a decision is recorded in a project
- **THEN** that project's brief cache counts it and lists its topics

#### Scenario: Deleted from the browser
- **WHEN** a decision is deleted permanently on the page and a session starts in its project right after
- **THEN** the brief does not mention it

### Requirement: Caches are eventually consistent
The index SHALL carry the database's last event number, and a refresh SHALL NOT replace an index it can see is from a newer state. Two commands refreshing at the same moment can leave the older copy on disk (no lock is taken); the next command in that project, or any command for the index, corrects it. Commands SHALL never read the caches, so their answers are always current.

#### Scenario: An older refresh finishes last
- **WHEN** a refresh from an older state of the database finds an index written from a newer one
- **THEN** it leaves that index in place

### Requirement: Caches hold one project's data
The caches SHALL hold no other project's decisions, topics or names: the index maps bound folders to project ids only, and a brief holds one project's own count and topics.

#### Scenario: Private decisions stay out of other briefs
- **WHEN** project B records a `project`-scope decision under `area-c`
- **THEN** no cache file used for project A mentions `area-c` or the decision

#### Scenario: Another project's topic in a prompt
- **WHEN** project A refers to project B, B has a shared decision under `caching`, and a prompt in A mentions caching
- **THEN** the hook prints nothing about B

### Requirement: Same identity rule as the commands
The hook SHALL tell the session's project by the same rule and the same code as the commands (project-identity: the workspace folder, read from the files on disk, and the project bound to it; a worktree falls back to its main checkout's), using the bindings the cache index holds. When no project is bound there, the hook SHALL print nothing. A parent folder SHALL NOT lend its project to a folder inside a different git checkout.

#### Scenario: Clone in a new place
- **WHEN** a project's checkout is cloned to a folder that is not set up and a session starts there
- **THEN** the hook prints nothing, as `dmem recall` there answers for no project

#### Scenario: Worktree
- **WHEN** a session starts in a worktree of a set-up checkout
- **THEN** the brief of the checkout's project is printed

#### Scenario: Nested repository
- **WHEN** a git checkout lies inside a project's plain folder and a session starts in it
- **THEN** the hook prints nothing
