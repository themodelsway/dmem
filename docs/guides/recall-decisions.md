# recall-decisions

The recall-decisions skill looks up the decisions already made before the agent proposes or settles a choice, and
answers questions about them. The [capture-decision](capture-decision.md) skill records new ones. This page explains
how recall works, then lists the commands it uses.

## How to use it

The skill runs on its own at the start of work in a project and when a topic comes up that may have been decided
before (a library, a design, a convention, a tool). It also answers plain questions, for example:

> What did we decide about retries?

> Why did we choose option A for sync?

**Defaults, not rules.** Earlier decisions guide the agent: it follows them, or departs from one on purpose and
says why before going ahead. It cites the id of a decision that shapes what it proposes ("as decided in D-7F3K"). A
superseded decision is history and the agent follows its replacement; a deprecated one no longer applies. When nothing relevant is found,
the agent goes on without mentioning the memory.

**How it looks.** The agent runs two or three short searches (your words, the words a stored title would likely use,
and a topic), reads the one-line results, then reads the one to three relevant decisions in full: only the full
record has the context, the rejected alternatives and the links. Each line reads `id date who [topic] title`, where
`who` is `u` (you decided), `a` (the agent decided) or `a+u` (the agent proposed and you approved).

**Other projects.** Lines ending in `(reference only: <project>)` come from your other projects: only the projects
this workspace refers to, and only their technology decisions. The agent uses them for technical reasoning only and
never carries their business, product or domain details into this project. Saying "this project only" leaves them
out; naming projects uses only those. When a referred project is left out (its folder cannot be opened from the
session, or it stopped sharing), the agent says so once.

## Commands it uses

The shared commands `init` and `status` are in the [manual](../manual.md#commands-every-skill-uses). Every command
below takes `--cwd DIR`, `--format json|text` and `--refer-other-projects NAMES` (see
[Referred projects](../manual.md#referred-projects)).

### `recall`

`dmem recall` lists decisions, best first: this project's first, then the shared decisions of the referred
projects. With no filter it lists this project's accepted decisions only. Filters combine:

| Option | What it keeps |
|---|---|
| `--topic T` | decisions about `T` or a topic below it |
| `--query TEXT` | decisions whose title, problem or decision match any of the words (each word as a prefix) |
| `--problem TEXT` | decisions whose problem statement matches the words |
| `--since DATE`, `--until DATE` | decided in that period (a date or year-month; a month overlaps a range that touches it) |
| `--as-of DATE` | the decisions that were in effect on that date |
| `--status accepted\|superseded\|deprecated\|retracted\|any` | that status (default `accepted`) |
| `--review confirmed\|unreviewed` | that review state (harvested decisions start `unreviewed`) |
| `--project P` | only `P`: this project or a referred one |

Every filter applies before any limit: with `--query` or `--problem`, the 200 best text matches are taken from
the decisions that pass every other filter. Text scores count only the decisions this command can see, so other
projects never change them. Recall scores at most the 10,000 newest text matches of each project and adds a `note`
when a project had more; narrow with `--topic`, `--since` or `--until` to reach older ones.

The order combines the text match, the topic match, recency, being in this project and being confirmed; the
weights are under `ranking` in `config.json` ([data-structures.md](../references/data-structures.md#settings)).
`--budget N` sets the page size (default 10) and `--page N` the page (default 1); a response with more pages
carries the command for the next one.

```
dmem recall --query "retry failed calls" --format text
dmem recall --topic area-a --since 2026-11
```

### `show`

`dmem show ID...` shows each decision with every field, in the order given; `--history` adds every change to it.
If any id is unknown, nothing is shown and each bad id is named.

### `trace`

`dmem trace ID` shows a decision's chain: what it replaced and what replaced it, what it depends on, and the same
problem answered in referred projects (`--depth N` chain steps, default 5). `dmem trace --topic T` shows where a
topic first came up and what followed. `--budget N` caps the items (default 10).

### `topics`

`dmem topics` lists the topic keys this project can see (its own and the shared tech ones), with the number of
accepted decisions under each; `--prefix P` keeps only `P` and the topics below it. A new record reuses a listed key
rather than inventing a near-duplicate. Renaming a topic is `topics merge`, in
[curate-decisions.md](curate-decisions.md#topics-merge).
