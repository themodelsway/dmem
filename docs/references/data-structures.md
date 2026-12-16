# dmem data structures

dmem's decisions and their history are in one SQLite database in the data home, next to its settings, backups, the
hooks' caches and the harvest queue (table below). The data home is outside your projects and outside the
repository, so nothing personal is committed. This page describes what is stored where, the shape of each record
and which command writes it. Examples use made-up values. The commands are in [manual.md](../manual.md).

Rules that hold for all data:

- Dates are `YYYY-MM-DD`, month values `YYYY-MM`, timestamps ISO 8601 in UTC.
- The data is changed only by the commands (or the browser), never by hand. To look at it, run `dmem export`.
- Every change is an event appended to one log; nothing in the log is updated or deleted, except by `prune`. The
  other tables are derived from the log and can be rebuilt from it (`dmem rebuild`).
- A command's changes are stored together or not at all; several commands can run at once.
- Ids are made of a kind prefix and a time-ordered random part: `P-` a project, `D-` a decision, `PB-` a problem,
  `C-` a thread, `S-` a source, `A-` an actor, `E-` an event.

| Where | Holds | Written by |
|---|---|---|
| `~/.dmem/dmem.sqlite` (or `$DMEM_HOME/dmem.sqlite`) | every project's events, the derived tables and the harvest progress | every command that changes data, and the browser |
| `~/.dmem/config.json` | settings: ranking weights and how many backups to keep | `dmem init` writes the defaults; you may edit it |
| `~/.dmem/backups/<timestamp>/` | copies of the database | `dmem backup`, and before `restore` and `prune --apply` |
| `~/.dmem/cache/` | the files the hooks read: `index.json` and `brief/<project id>.json` | every command; safe to delete |
| `~/.dmem/harvest/queue.jsonl` | sessions that ended, for a later harvest | the session-end hook |
| `<project>/.dmem/config.toml` | this workspace's referred projects | `dmem init` writes it; you edit it |
| `<project>/.dmem/.gitignore` | `*`, so the folder is never committed | `dmem init` |

---

## The database (`dmem.sqlite`)

### Events (`events`)

The source of truth, append-only (triggers refuse updates and deletes):

| Column | Holds |
|---|---|
| `seq` | the order of the event in the log |
| `id` | the event id, `E-...` |
| `v` | the event format version |
| `at` | when it was stored |
| `type` | one of the types below |
| `project_id` | the project it belongs to |
| `subject` | the decision or folder it is about, when there is one |
| `data` | the event's content, as JSON |

| Type | Data |
|---|---|
| `project.created` | the project's name (the event carries the project id and time) |
| `project.updated` | a changed name or sharing |
| `folder.bound` | a folder path now bound to the project |
| `folder.unbound` | a folder path released |
| `decision.recorded` | the decision (fields, id, review state, decision time), its problem, its thread, topics, actors, source and links |
| `decision.edited` | the decision id, the field, its old and new value |
| `decision.deprecated` | the decision id, from when, and the note |
| `decision.retracted` | the decision id |
| `decision.linked` | the two decision ids and the kind of link |
| `decision.confirmed` | the decision id |
| `store.pruned` | the pruned decision ids and the filters used; their own events are removed |

`meta` holds the database's own settings, and `project_meta` per-project state, such as the windows a harvest has
handled.

### Derived tables

Rebuilt from the events. `projects` and `folders` say which projects exist and which folder path is bound to which
project. Every other table carries the project id of each row: `decisions` (one row per decision, its current
state), `problems`, `contexts` (threads), `sources`, `actors`, `decision_topics`, `decision_actors`, `links` and
`decision_history`, plus the full-text index `decisions_fts`. Only dmem's scoping layer reads them, and every read
names the projects it may see.

---

## Decision draft

The JSON that `dmem record` and `dmem check` take, and the drafts in `dmem harvest ingest`. `record` takes one
object or a list.

```json
{"title": "Option A for sync: each node polls once a minute, no push server",
 "problem": "How should records sync between nodes?",
 "context": "Nodes keep copies of the same records and drift apart when offline. Nobody runs a central server.",
 "decision": "Use option A: each node polls the others once a minute.",
 "why": "Option B needs a push server nobody runs; a minute of delay is acceptable here.",
 "rejected": ["Option B: push from a central server"],
 "decided_by": "agent", "approved_by": "user", "scope": "tech", "topics": ["area-a/item-a"],
 "decided_at": "2026-11-03"}
```

| Field | Required | What it holds |
|---|---|---|
| `title` | yes | the choice and what it solves, one line, at most 80 characters |
| `problem` | yes | the question, phrased neutrally, at most 160 characters; decisions with the same statement (after case and spacing) answer the same problem |
| `context` | yes | the situation, so a newcomer understands the decision, at most 500 characters |
| `decision` | yes | what was decided, at most 200 characters |
| `why` | yes | the reason, at most 280 characters |
| `decided_by` | yes | `user`, `agent` or `agent/<model>` (lowercase letters, digits, dots and hyphens) |
| `topics` | yes | 1 to 6 keys: lowercase words joined by `-`, nested with `/` (`area-a/item-a`); the first is the primary topic |
| `approved_by` | no | `user`, when the agent proposed and the user approved; `dmem confirm` (or Confirm in the browser) also sets it for an agent's decision that had no approver |
| `scope` | no | `tech` (other projects may learn from it) or `project` (business, product or domain); default `project` |
| `consequences` | no | what follows from it, at most 300 characters |
| `rejected` | no | the alternatives considered, at most 3, each at most 80 characters |
| `decided_at` | no | when it was decided: `2026-05`, `2026-05-03` or an ISO time with a time zone; default now |
| `precision` | no | `exact`, `day` or `month`; only coarser than `decided_at` itself |
| `thread` | no | the thread it belongs to (one line, at most 120 characters); default the workspace's branch when it is not `main` or `master`, else `general` |
| `actors` | no | who took part, a list: `[{"kind": "human"\|"agent", "name": "...", "model": "..."}]`; `model` is optional |
| `source` | no | where it came from, a pointer only: `{"kind": "manual"\|"claude-transcript"\|"codex-session"\|"memory"\|"doc"\|"openspec", "ref": "...", "hash": "..."}`; default `manual` |
| `links` | no | earlier decisions of this project: `[{"kind": "supersedes"\|"depends_on"\|"reaffirms", "to": "D-7F3K"}]` |
| `problem_id` | no | the id of an existing problem to answer, instead of matching the statement |

`check` needs only one of `title`, `problem` or `decision`. A refused draft changes nothing, and the message names
each field to fix.

## Decision in output

`recall` and the other read commands give one item per decision; `show` and `export` add the full card.

| Field | Holds |
|---|---|
| `id`, `short` | the full id and its shortest unique form |
| `origin` | `this-project` or `other-project`; another project's item also has `project` and `direction_of_use` |
| `scope`, `status`, `review` | `tech` or `project`; `accepted`, `superseded`, `deprecated` or `retracted`; `confirmed` or `unreviewed` |
| `decided_by`, `approved_by` | as in the draft |
| `decided_at`, `precision` | the decision time as given, and its precision |
| `valid_from`, `valid_until` | when it took effect, and when it stopped (null while in effect) |
| `title`, `problem`, `decision`, `why`, `consequences`, `topics` | as recorded or last edited |
| card: `context`, `rejected`, `note` | the situation, the alternatives, and a deprecation note |
| card: `links` | the linked decisions this command can see, by kind |
| card: `thread`, `source`, `actors`, `recorded_at` | this project's decisions only; never shown for another project's |

`export --format jsonl` writes one such card per line.

---

## Settings

### `config.json` (data home)

```json
{"ranking": {"text": 1.0, "topic": 0.6, "recency": 0.3, "half_life_days": 180.0, "project": 0.4, "review": 0.2},
 "backups_keep": 10}
```

`ranking` holds the weights of the recall order: text match, topic match, recency (halving every `half_life_days`),
being in this project, and being confirmed. `backups_keep` is how many backups `dmem backup` keeps. A missing or
unreadable file means these defaults.

### `.dmem/config.toml` (workspace)

```toml
[referred-projects]
backend = "~/work/backend"
infra = "../infra"
```

Each entry is a label and a folder (absolute, starting with `~`, or relative to the workspace). See
[Referred projects](../manual.md#referred-projects) for when one is used.

```toml
[harvest]
background = true     # false: the agent never offers a harvest of this project
frequency = "7d"      # offer one once more than this many days have passed since the last harvest
```

A missing table means these defaults. A worktree without settings of its own uses its main checkout's file.

## Hook files

- `cache/index.json`: the bound folders and their project ids, and the event number they reflect; no names,
  decisions or topics.
- `cache/brief/<project id>.json`: one project's name, its accepted decision count, and its topics with their
  decision ids, for the session-start lines and the prompt hints. It holds no titles or other decision text. Its
  `harvest` entry holds the last complete harvest and the last postponement, and the `[harvest]` schedule of each of
  the project's folders with settings, with that file's modification time.
- `harvest/queue.jsonl`: one line per ended session: session id, transcript path, folder and time.
