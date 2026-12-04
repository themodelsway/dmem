# The `dmem` command

`dmem` records and recalls the decisions made in your projects. Every command answers for the project of the
current folder (or `--cwd DIR`). Output is JSON by default, because the coding agent is the main reader; add
`--format text` for a compact form for people. Problems print one line on standard error with status 1; bad
arguments give status 2.

## Setting up

- `dmem init` creates the data home (`~/.decision-memory`, or `DMEM_HOME`). Running it again changes nothing.
- `dmem status` shows the data folder, this project's decision count and the number of shared tech decisions.
- `dmem status --setup` prints one word: `ok`, `not-initialized` or `store-error`.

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

Ids can be shortened to any unique ending of four or more characters (`7F3K` for `D-01JF…7F3K`).

## Finding

- `dmem recall` lists this project's decisions, best first.
- `dmem recall --topic area-a --since 2026-11` filters by topic (topics below it included) and time; also `--until`,
  `--query TEXT`, `--problem TEXT`, `--status accepted|superseded|deprecated|retracted|any`, `--project P`.
- `dmem recall --as-of 2026-03-15` shows the decisions that were in effect on that date.
- `dmem recall --topic area-a/item-a --page 2` shows the next page; `--budget 20` changes the page size.
- `dmem show 7F3K --history` shows one decision with every field and every change to it.
- `dmem trace 7F3K` shows a decision's supersedes chain, dependencies, and the same problem answered in other projects.
- `dmem trace --topic area-a/item-b` shows where a topic first came up and what followed.

## Browsing

- `dmem ui` opens every project's decisions in your web browser: filters, the concerns of each project, related
  decisions, and each decision in full. You can correct a decision there: edit a field, deprecate, retract, or link it
  to another decision of the same project. Each change is stored exactly as the matching command would store it.
- `dmem ui --as-agent` shows, read-only, exactly what the agent of the current project sees through `dmem recall`
  (`--as-agent DIR` for another project folder). Use it to check what crosses projects.
- The server listens on this machine only (127.0.0.1), on a free port (`--port N` to choose one). It prints one JSON
  line with the page address (`--format text` prints the bare address) and opens it unless `--no-open` is given.
  The address carries a one-time token that the page swaps for a session cookie; other web pages cannot reach it.
- It stops on Ctrl+C, or by itself after 30 minutes without requests (`--idle 10` for 10 minutes).

## Exporting, backing up, rebuilding

- `dmem export --format jsonl -o decisions.jsonl` writes this project's decisions as JSON lines; `--format md` writes
  one Markdown document; `dmem export --format adr -o docs/adr` writes one ADR-style Markdown file per decision.
- `dmem export --all --format jsonl -o all.jsonl` exports every project (an owner command; it needs `-o`).
- `dmem backup` copies every store into a dated folder under `backups/` (the newest 10 are kept).
- `dmem restore backups/20261201T090000Z --project alpha` restores one project's store (or all stores without
  `--project`); a safety backup is taken first.
- `dmem rebuild` rebuilds this project's derived tables from its events; `dmem rebuild --all` rebuilds every project
  and the shared store.

## Projects

- `dmem project list` lists this project and the projects that share; `dmem project list --all` lists every project.
- `dmem project show alpha` shows a project's identity and every folder it was seen in.
- `dmem project set alpha sharing none` keeps a project's decisions out of other projects entirely;
  `dmem project set alpha sharing tech` shares its technology decisions again.

## What crosses projects

Each project has its own store. Business and project-specific decisions (`scope: project`) never leave it. Technology
decisions (`scope: tech`) of projects that share are copied into a separate shared store, without thread names,
sources or people, and only that store is read when another project looks across.

Items from another project are labelled. Each carries `"origin": "other-project"`, its `project` name and
`"direction_of_use": "only for tech and reasoning reference"`. A response that holds any of them also carries, once:

```
"ensure": "No business or project-specific details from other projects are merged into this project or your memory."
```

Items from the current project carry neither field.
