# project-isolation Specification

## Purpose

Keep each project's decisions apart, so that no business or project-specific information from one project can reach another project's agent. All projects live in one database file, so isolation is enforced in dmem's code: every query names the projects it may see. The command line, which agents run, sees only its workspace's project and the shared tech decisions of the projects its settings refer to; only the user's browser sees every project. Referrals follow the agent host's folder permissions; they are not an enforcement boundary against a process that can read the data home directly.

## Requirements

### Requirement: One database, one scoping layer
Every project SHALL live in one database file, `dmem.sqlite` in the data home, with every row of decision content tagged with its project. Only the scoping layer (`ledger`, `search`) SHALL read the decision tables, and every read there SHALL name the one project it reads or a scope (own projects, and shared projects). A test SHALL fail when code outside that layer reads a decision table, or a layer read names no project or scope.

#### Scenario: Layer bypass
- **WHEN** a module outside the scoping layer contains a query on the `decisions` table
- **THEN** the isolation-layer test fails

### Requirement: What a command sees
A command SHALL see every decision of its workspace's own project and, of each referred project used on this run, only decisions of `tech` scope that are not retracted, while that project's sharing is `tech`. For those it SHALL show only: id, project name, title, problem, decision, why, context, consequences, rejected, topics, status, review, decider, validity dates, and links to decisions it can also see. It SHALL NOT show their thread names, source pointers or actors.

#### Scenario: Business decision stays home
- **WHEN** a `project`-scope decision is recorded in project A, and B refers to A
- **THEN** no command in B shows it

#### Scenario: Thread name withheld
- **WHEN** a `tech` decision is recorded on branch `acme-pricing-page` in A, and B shows it
- **THEN** B's card has no thread, source or actor, and does not contain `acme-pricing-page`

### Requirement: Nothing hidden changes what is shown
Nothing a command cannot see SHALL change what it shows, not even a search score.

#### Scenario: Another project's text changes no score
- **WHEN** project C, which A neither refers to nor shares with, gains, edits or deletes decisions using the words of a search in A
- **THEN** that search in A, and in a workspace referring to A, returns the same decisions with the same scores in the same order

### Requirement: Links cross only between visible decisions
A read SHALL show a link to or from another project's decision only when both ends are visible to that read, so a decision that later became `project` scope, was retracted, or belongs to a project with `sharing none` is never named, not even by its id.

#### Scenario: Linked decision made private later
- **WHEN** `tech` decision X supersedes `tech` decision Y in project A, Y is then edited to `scope project`, and `dmem trace X` runs in project B
- **THEN** the trace succeeds and never names Y

### Requirement: Referred projects
A workspace SHALL see other projects' shared tech decisions only from the projects named in its settings, `.dmem/config.toml`, under `[referred-projects]` as `name = "folder"`. On every command, a referred project SHALL be used only when the workspace itself is a project and (1) the running process can open the referred folder's `.dmem/config.toml` (a real open, so the agent's sandbox decides), (2) that folder is bound to a project (project-identity), and (3) that project's sharing is `tech`.

#### Scenario: Not referred
- **WHEN** project B has shared tech decisions and project A's settings do not name B
- **THEN** no read in A shows B's decisions, and `dmem recall --project B` in A fails, pointing to the settings and to `dmem ui`

#### Scenario: Folder the session cannot open
- **WHEN** A refers to B, and the agent's sandbox denies reading B's folder
- **THEN** reads in A show none of B's decisions, list `{"name": "B", "reason": "folder not accessible from this session"}` under `referred_skipped`, and `--refer-other-projects B` fails

### Requirement: No referrals without a project
A folder that is no project SHALL get no referred projects, even from settings copied into it.

#### Scenario: Copied settings
- **WHEN** settings that refer to B are copied into a folder that is not set up
- **THEN** reads there show none of B's decisions

### Requirement: Choosing referred projects per command
The read commands (`recall`, `show`, `check`, `topics`, `trace`) SHALL accept `--refer-other-projects NAMES` (comma-separated, `none` for none) to use only those referred projects; a name not in the settings, or one that fails a check, SHALL be an error. Only the named entries SHALL be checked, and with `none` (and for commands that read only the current project) the settings SHALL NOT be read at all, so a broken settings file never stops them.

#### Scenario: Only this project
- **WHEN** `--refer-other-projects none` is given
- **THEN** only the current project's decisions are shown

#### Scenario: Broken settings
- **WHEN** the settings file is not valid TOML and `dmem recall --refer-other-projects none` runs
- **THEN** it lists the current project's decisions

### Requirement: Referred projects left out are named
A response SHALL list each referred project left out, with its reason, under `referred_skipped`; so SHALL `status` and `project show`. `export --all` SHALL name each on stderr, so its output stays in its format.

#### Scenario: Export with a referral left out
- **WHEN** `dmem export --all` runs in A, which refers to B, and B no longer shares its decisions
- **THEN** stderr says B was left out and why, and the output holds none of B's decisions

### Requirement: First workspace settings
`dmem init` SHALL write `.dmem/config.toml` and `.dmem/.gitignore` when the workspace has no settings, and `init` and `project link` SHALL write a `.dmem/.gitignore` that ignores the whole folder whenever it is missing, so copied settings are never committed. The settings SHALL refer to no other project, except that a worktree's start with its main checkout's referred projects. It SHALL never change existing settings, and SHALL write none when the folder's `.dmem` is the data home itself.

#### Scenario: New workspace
- **WHEN** `dmem init` runs in a new folder while other projects exist
- **THEN** its settings refer to none of them, and its output names none of them

### Requirement: The command line stays within the settings
No command-line path SHALL query, list or name a project other than the workspace's own and its referred ones: `export --all` adds only the referred projects' shared decisions, and `project list` and `project show` accept only those projects (for a referred project, `project show` names only the folder referred here, never its other folders). A refusal SHALL point to the browser (`dmem ui`).

#### Scenario: Export with --all
- **WHEN** `dmem export --all` runs in A, which refers to B, while C also exists
- **THEN** the output holds A's decisions and B's shared tech decisions, and nothing of C

### Requirement: A referral grants reading only
`project set` and `restore --project` SHALL accept only the workspace's own project: a referral grants reading a project's shared decisions, never changing it.

#### Scenario: A referred project is read, never changed
- **WHEN** `dmem project set B sharing none` or `dmem restore BACKUP --project B` runs in A, which refers to B
- **THEN** it exits 1, B is unchanged, and the message points to B's own folder and the browser

### Requirement: What spans every project
Only whole-file maintenance (`backup`, a full `restore`, `rebuild --all`), which SHALL print no decision content, and the browser SHALL span every project.

#### Scenario: Backup output
- **WHEN** `dmem backup` runs while several projects exist
- **THEN** its output names the backup folder and no decision

### Requirement: Sharing none takes effect at once
Once `sharing none` is stored for a project, no read in another project SHALL show any of its decisions; the check is part of every shared query.

#### Scenario: Sharing turned off
- **WHEN** `dmem project set client_app sharing none` is run
- **THEN** no other project's read shows client_app's decisions, and client_app's own decisions are unchanged

### Requirement: Trust boundary
dmem SHALL NOT send, sync or upload any data, and SHALL NOT call a model or a network service. Everything it prints (hook output, command output, harvest windows) goes to the agent session the user runs, which treats it like any file it reads and is governed by that agent host's own data handling.

#### Scenario: Docs state the boundary
- **WHEN** the README, the plugin README and the manual are read
- **THEN** each says that dmem sends nothing anywhere and that its output goes to the agent session, under the agent host's own data handling

### Requirement: What reaches the session
Within that boundary, dmem SHALL print only what the command may see (What a command sees), SHALL redact secrets from harvest windows, SHALL have the harvest skill ask before a first harvest shows any of a project's history to the agent (the scan before it reads the history locally and shows only counts), and the hooks SHALL print nothing in a folder that is not bound to a project.

#### Scenario: Folder that is not set up
- **WHEN** a session starts, or a prompt is sent, in a folder that is not bound to a project
- **THEN** the hooks print nothing

### Requirement: Hooks run with the host's permissions
The hooks run under the agent host's hook permissions, not the agent's sandbox, so the README SHALL say that trusting them lets the current project's brief and hints reach the session, and how to turn them off while keeping the skills.

#### Scenario: Docs name the hook permissions
- **WHEN** the README is read
- **THEN** it says the hooks run under the host's own permissions, and how to turn them off
