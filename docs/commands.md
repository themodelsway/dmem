# The `dmem` command

`dmem` records and recalls the decisions made in your projects. Every command answers for the project of the
current workspace (or `--cwd DIR`), and sees no other project except the ones its settings refer to; the browser
(`dmem ui`) is the place to see and manage every project. Output is JSON by default, because the coding agent is the main reader; add
`--format text` for a compact form for people. Problems print one line on standard error with status 1; bad
arguments give status 2.

## Setting up

- `dmem init` creates the data home (`~/.dmem`, or `DMEM_HOME`, holding one database file, `dmem.sqlite`) and sets up
  this workspace. It first works out where it is:
  - already set up (`.dmem/config.toml` here and the folder bound to a project): nothing changes;
  - a git worktree: it joins its main checkout's project (made first when needed) and starts with the main
    checkout's referred projects. A worktree is never a separate project;
  - a git checkout or a folder without git: the project already bound to this exact folder, else a new project named
    after the folder. When it reuses a project because the settings were missing, it names it with its decision
    count: without git, dmem cannot tell deleted settings from a different project at the same path. If it is a
    different project now, `dmem init --new` starts a new one (the earlier project keeps its decisions; see them
    in `dmem ui`).
  It then writes `.dmem/config.toml` and `.dmem/.gitignore` when missing (and `.gitignore` alone whenever it is
  missing). Which folder is which project is kept in the database, keyed by the folder's path; the settings file
  holds no database key. dmem never runs git and never reads a remote: the workspace is the nearest folder holding
  `.dmem/config.toml`, not above a checkout's top folder (or the home folder), else the checkout's top folder, else
  the folder itself.
- A folder is its project only while `.dmem/config.toml` there can be opened by the running session. A folder
  replaced at the same path, or one the agent's sandbox may not read, shows nothing, in commands and in the hooks.
- A command in a folder that is not set up changes nothing and says to run `dmem init`.
- `dmem status` shows the data folder, the workspace and its kind, this project's decision count and the number of
  shared tech decisions visible from the referred projects.
- `dmem status --setup` prints one word: `ok`, `not-initialized`, `store-error` or `no-workspace` (this workspace has
  is not set up yet; `dmem init` sets it up).

## Recording

- `dmem record -` stores one decision, or a list of decisions, given as JSON on standard input (or `dmem record FILE`).
  Required fields: `title`, `problem`, `context` (enough for a newcomer to follow), `decision`, `why`, `decided_by`
  (`user`, `agent` or `agent/<model>`, such as `agent/model-a-1.2`) and 1 to 6 `topics`. Optional: `approved_by`
  (`user`, when the agent proposed and the user approved), `scope` (`tech` or `project`, default `project`),
  `consequences`, `rejected`
  (at most 3), `thread`, `actors`, `decided_at` (`2026-05`, `2026-05-03` or an ISO time with a time zone),
  `precision`, `source`, `links` (`supersedes`, `depends_on`, `reaffirms`) and `problem_id`.
  A list is stored all or nothing.
- `dmem edit 7F3K why "A clearer reason."` changes one field; the earlier value stays in the history.
- `dmem deprecate 7F3K --note "service retired"` marks a decision as no longer applying (`--at DATE` to backdate).
- `dmem retract 7F3K` marks a decision as recorded in error; it is hidden, never deleted.
- `dmem link 9Q2M --supersedes 7F3K` links two decisions of this project recorded apart: 9Q2M replaces 7F3K,
  which becomes superseded. `--depends-on OTHER` and `--reaffirms OTHER` add the other kinds. Linking again changes
  nothing. Links are better given in `links` when recording; this is for connections noticed later.

- `dmem confirm 7F3K 9Q2M` marks unreviewed decisions (such as harvested ones) as reviewed; the history keeps the
  confirmation. It is all or nothing: if any id is unknown, nothing is confirmed. A wrong decision is retracted
  instead. A `supersedes` link from an unreviewed decision takes effect only when that decision is confirmed, so
  the decision it replaces stays in effect until then, and stays in effect if the unreviewed one is retracted.

Ids can be shortened to any unique ending of four or more characters (`7F3K` for `D-01JF…7F3K`).

## Finding

- `dmem recall` lists this project's decisions, best first. Wherever other projects' decisions appear, this
  project's come first.
- `dmem recall --topic area-a --since 2026-11` filters by topic (topics below it included) and time; also `--until`,
  `--query TEXT`, `--problem TEXT`, `--status accepted|superseded|deprecated|retracted|any`, `--project P`.
  Filters combine. With `--query` or `--problem`, the 200 best text matches are taken from the decisions that
  pass every other filter; scores count only the decisions this command can see, so other projects never change them. Recall scores at most
  the 10,000 newest text matches of each project and adds a `note` when a project had more; `dmem check` scores all.
- `dmem recall --review unreviewed` lists the decisions still to review (also `--review confirmed`).
- `dmem recall --as-of 2026-03-15` shows the decisions that were in effect on that date.
- `dmem recall --topic area-a/item-a --page 2` shows the next page; `--budget 20` changes the page size.
- `dmem show 7F3K --history` shows one decision with every field and every change to it. `dmem show 7F3K 9Q2M`
  shows several in the order given; if any id is unknown, nothing is shown and each bad id is named.
- `dmem check -` takes a draft decision (the JSON `dmem record` takes; only one of `title`, `problem` or `decision`
  is needed) and stores nothing. It lists the accepted decisions closest to it, best first (`--budget 5` by
  default), each with a `match`: `score` from 0 to 1, `same_problem` (the same problem statement), `text` (word
  match relative to the best), `topics` (topic overlap, parents counted at half weight) and `shared_topics`.
  Decisions on the same problem (statements equal after case and spacing) are always looked up and listed first,
  so the budget never drops one. It gives evidence, not a verdict: the agent reads the close ones with `dmem show`
  before recording.
- `dmem topics` lists the topic keys this project can see (its own and the shared tech ones), with the number of
  accepted decisions under each; `--prefix area-a` keeps only `area-a` and the topics below it. Reuse a listed key
  rather than inventing a near-duplicate.
- `dmem trace 7F3K` shows a decision's supersedes chain, dependencies, and the same problem answered in other projects.
- `dmem trace --topic area-a/item-b` shows where a topic first came up and what followed.
- `recall`, `show`, `check`, `topics` and `trace` show other projects' shared decisions only from the referred
  projects that pass the checks on that run. `--refer-other-projects backend,infra` uses only those (each must be
  referred and usable, or the command fails); `--refer-other-projects none` shows this project only. A referred
  project left out is named, with the reason, under `referred_skipped`.

## Browsing

- `dmem ui` opens every project's decisions in your web browser. It has three views:
  - **Decisions**: every decision with filters, the concerns of each project, related decisions, and each decision in
    full. The status filter starts at "In effect"; "No longer in effect" shows replaced, deprecated and retracted ones.
    You can correct a decision there: edit a field, deprecate, retract, or link it to another decision of the same
    project.
  - **To review**: decisions an agent drew from past conversations and nobody has checked yet. Confirm, edit or
    retract each one, or select several and confirm or retract them together.
  - **Clean up**: decisions no longer in effect, optionally only those decided before a date. Select the ones you do
    not need and delete them permanently. The page asks first, then removes them exactly as `dmem prune ID… --apply`
    does, after one backup, which it names. That backup holds a copy, and so may older backups and files you
    exported. Any decision can also be deleted permanently from its own record.

  Each change is stored exactly as the matching command would store it, and a change to a decision that changed
  elsewhere after the page showed it is refused.
- To see what an agent in a project gets, run `dmem recall --status any` there.
- The server listens on this machine only (127.0.0.1), on a free port (`--port N` to choose one). It prints one JSON
  line with the page address (`--format text` prints the bare address) and opens it unless `--no-open` is given.
  The address carries a token, valid until the server stops, that the page swaps for a session cookie. Other web
  pages cannot reach the server; keep the address to yourself while it runs.
- It stops on Ctrl+C, or by itself after 30 minutes without requests (`--idle 10` for 10 minutes).

## Exporting, backing up, rebuilding

- `dmem export --format jsonl -o decisions.jsonl` writes this project's decisions as JSON lines; `--format md` writes
  one Markdown document; `dmem export --format adr -o docs/adr` writes one ADR-style Markdown file per decision.
- `dmem export --all` adds the shared tech decisions of the referred projects. To see every project, use `dmem ui`.
- `dmem backup` copies the database into a dated folder under `backups/` (the newest 10 are kept).
- `dmem restore ~/.dmem/backups/20261201T090000Z` restores the whole database: give the folder exactly as
  `dmem backup` printed it (a relative path is read from the folder you run the command in). A safety backup is taken
  first, and if the copy fails it is put back. `--project alpha` restores only this workspace's own project, in one
  transaction; other projects and every folder binding stay as they are. A referred project is restored from its
  own folder.
- `dmem rebuild` rebuilds this project's decisions from its events; `dmem rebuild --all` rebuilds the whole database.
  Backup, full restore and `rebuild --all` are whole-file maintenance and print no decisions.

## Harvesting history

Harvest turns the decisions already made in a project into unreviewed records. Code finds the likely moments and
cuts them into windows; the agent (with the `harvest-decisions` skill) decides which hold a decision and writes them.

- `dmem harvest scan` counts, per source, the files, windows not yet handled, and characters, without any text.
- `dmem harvest windows --limit 10` gives the next windows, oldest first, each with an `id`, a `signal` (`ask-answer`,
  `plan-approval`, `rule`, `approval`, `memory`, `instruction`, `design`), its time, a source pointer and at most
  1,500 characters of redacted text (keys, tokens, passwords, email addresses and long hex strings are replaced,
  and the home folder is shown as `~`).
- `dmem harvest ingest -` takes `{"windows": [ids read], "drafts": [decision drafts]}`: it records the drafts as
  unreviewed (all or nothing), skips a draft whose `source.hash` is already recorded (listed under `repeats`), and
  marks the windows done so they are not handed out again. A draft without `decided_at` is dated now and listed
  under `undated`, with a note: give each draft its window's `at` and `precision`.
- Ingest checks repeats, records the drafts and marks the windows done in one transaction, so two drafts with one
  source store one, and a retried or concurrent ingest never records a window twice.
- Sources, only those of the current project: Claude Code transcripts (under `CLAUDE_CONFIG_DIR`, default
  `~/.claude`) and Codex sessions (under `CODEX_HOME`, default `~/.codex`) whose recorded working folder is one of
  the project's folders or below one with no other git checkout in between, the sessions queued by the hooks, the
  project's agent memory files, its `CLAUDE.md`, `CLAUDE.local.md` and `AGENTS.md` (by section), and its OpenSpec
  `design.md` files (by `###` heading). Every folder bound to the project counts; a folder bound to another project
  does not (its history is that project's). A transcript that records no working folder is left out, and an agent memory
  folder counts only when its transcripts show it is this project's (a folder name alone is not proof).
- The database remembers, per project, the windows handled and the files with nothing left, so a later run reads only
  what is new. Window ids do not depend on where the project's folder is, so a moved project keeps its progress.
  Window text is never stored.

## Hooks and caches

The plugin's hooks run a small script with the first `python3` on the path (3.9 or newer). Codex runs a plugin's
bundled hooks only after the user trusts them, so a Codex user trusts the dmem hooks once after installing; Claude
Code runs them once the plugin is enabled. The script reads only cache files and never opens the database or runs
git. It tells the session's project by the same rule as the commands (the workspace folder, read from the files on
disk, and the project bound to it) and prints nothing when no project is bound there; it also prints nothing when it
has nothing useful to say:

- **Session start:** a brief of at most 8 lines: the project, how many decisions it has, the 5 most recent, and a
  line naming the two skills.
- **Each prompt:** when the prompt names a topic of this project's decisions, up to 3 lines with the topic, the count
  and the ids. Other projects' topics are never hinted: the hooks run outside the agent's sandbox, so they cannot
  tell which referred projects the session may read.
- **Session end:** one line in `harvest/queue.jsonl` in the data home (session id, transcript path, folder, time),
  for the harvest to read later.

Every `dmem` command refreshes the caches in `cache/` from the database it already has open: `index.json` (the bound
folders and their project ids; no names, decisions or topics) and `brief/<project>.json` (one project's own decisions). `dmem rebuild --all`
and `dmem restore` clear them, and the next command in a project fills its part again. The caches can be deleted at
any time.

## Pruning and tidying

- `dmem prune --status retracted` lists the decisions that would be removed permanently (also by id, `--before DATE`,
  `--topic T` and `--unreviewed-only`, combined); nothing changes without `--apply`. `--apply` removes only the
  decisions named by id (those approved from the dry run), each still matching any filter given: `dmem prune D-4HXA
  D-9Q2M --status retracted --apply`. If one no longer matches, nothing changes. A backup is taken first; then, in one
  transaction that holds the database so no other session can write meanwhile, they and every link to them are
  removed from the project's event log, and one `store.pruned` event records
  only the ids and filters. The backup taken first holds a copy, and so may older backups
  and exports: to remove every copy, delete those too. A decision that replaced one that is kept cannot be pruned alone. The browser's
  Clean up view does the same across projects, in one transaction: all of the choice goes, or none (see Browsing).
- `dmem topics merge logs logging` moves every decision of this project from `logs` (and the topics below it) to
  `logging`, one edit each.

## Projects

- `dmem project list` lists this project and the referred projects used here, and names any referred project left
  out on this run with the reason. The command line never lists other projects; the browser (`dmem ui`) shows them
  all.
- `dmem project show alpha` shows this project and every folder bound to it; for a referred project, only the
  folder this workspace refers to.
- `dmem project set alpha sharing none` keeps this project's decisions out of other projects entirely, from that
  moment on; `dmem project set alpha sharing tech` shares its technology decisions again. It works on this
  workspace's own project only: a referred project can be read here, never changed.
- `dmem project link ../other-clone` makes this workspace use the project of another folder (a new path is a new
  project otherwise). The other folder must be a set-up workspace this session can read. For a moved folder, whose
  old path is gone, run `dmem project link ~/old/place` in your own terminal: dmem cannot check a folder that is
  gone, so it asks you to type the project's name, and then releases the old path, so a checkout made there later is
  a new project. From an agent's shell, which has no terminal, it is refused. It is also refused when this workspace
  is already a project with decisions; move or merge projects in the browser.

## Referred projects

A workspace sees other projects' shared tech decisions only from the projects its settings file refers to:
`.dmem/config.toml` in the project's folder. `.dmem/.gitignore` ignores the whole folder, so it is never committed.

```toml
[referred-projects]
backend = "~/work/backend"
infra = "../infra"
```

- A folder may start with `~` or be relative to the workspace. The name is a label for `--refer-other-projects`.
- On every command, a referred project is used only when this workspace is itself a project, the referred
  folder's `.dmem/config.toml` can be opened from the running session, that folder is bound to a project, and the
  project shares (`sharing tech`). `dmem` runs inside the agent's sandbox, so a folder the agent may not read is
  left out. With `--refer-other-projects none` the file is not read at all. This follows the agent host's folder permissions;
  it does not stop a process that can read the data home directly.
- `dmem init` writes the file with no referred project (a worktree starts with its main checkout's), so the command
  line never names a project the workspace was not given. It never changes an existing file; edit it to add or
  remove projects.

## What crosses projects

All projects live in one database file, and isolation is enforced in dmem's code: every query names the projects it
may see. A command sees its own project's decisions, and of the projects its settings refer to only the technology
decisions (`scope: tech`, not retracted, of a project that shares), without thread names, sources or people.
Business and project-specific decisions (`scope: project`) never reach another project's command.

dmem sends nothing anywhere and calls no model or network service. Its output (hook lines, command output, harvest
windows) goes to the agent session that runs it, which is governed by that agent host's own data handling: that is
the trust boundary. Output therefore holds only the current project's decisions and the shared technology entries,
harvest windows are redacted, and the hooks print nothing when the project of a folder cannot be told for certain.

Items from another project are labelled. Each carries `"origin": "other-project"`, its `project` name and
`"direction_of_use": "only for tech and reasoning reference"`. A response that holds any of them also carries, once:

```
"ensure": "No business or project-specific details from other projects are merged into this project or your memory."
```

Items from the current project carry neither field.
