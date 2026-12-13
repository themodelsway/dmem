# curate-decisions

The curate-decisions skill tidies a project's decision memory on request: it reviews unreviewed decisions, deletes
what is no longer needed, merges duplicate topics and links a project whose folder moved. The browser (`dmem ui`,
in the [manual](../manual.md#ui)) reviews, edits, retracts and permanently deletes decisions with buttons, across
every project; merging topics and linking a moved folder are done only here. This page explains how curating
works, then lists the commands it uses.

## How to use it

The skill runs only when you ask, for example:

> Review the unreviewed decisions.

> Delete the retracted decisions.

> Merge the logs topic into logging.

> This project's folder moved; link it to its decisions.

**Reviewing.** The agent lists the unreviewed decisions (harvested ones start that way), reads the unclear ones in
full and asks which to keep. It confirms those you keep and retracts those recorded in error.

**Deleting for good.** Pruning is permanent, so it always starts with a dry run that changes nothing and lists what
would go. The agent shows you the list and asks; only after a clear yes does it delete exactly the decisions you
approved. A backup is taken first. That backup still holds a copy, and so may older backups and exported files: to
remove every copy, delete those too. Retracting is different: it hides a decision and keeps it.

**Topics.** When two topic keys mean the same thing, the agent asks which to keep and renames the other key, and its
subtopics, on this project's decisions; each decision's history keeps the change.

**Moved folders.** A moved or recloned folder is a new path, so it is a new workspace with no decisions until it is
linked to its project. When the
other folder still exists (another clone), the agent links the new one to it. When the old folder is gone, the
agent cannot link it: it asks you to run `dmem project link` in your own terminal, which asks you to type the
project's name to confirm (see [`project`](../manual.md#project)).

## Commands it uses

The shared commands `init` and `status` are in the [manual](../manual.md#commands-every-skill-uses); `recall`,
`show` and `topics` in [recall-decisions.md](recall-decisions.md); `retract` in
[capture-decision.md](capture-decision.md#edit-deprecate-retract); `project link` in the
[manual](../manual.md#project).

### `confirm`

`dmem confirm ID...` marks unreviewed decisions as reviewed; the history keeps the confirmation, and an agent's
decision that had no approver now counts as approved by you. It is all or
nothing: if any id is unknown, nothing is confirmed. A wrong decision is retracted instead. A `supersedes` link from
an unreviewed decision takes effect only when that decision is confirmed, so the decision it replaces stays in
effect until then, and stays in effect if the unreviewed one is retracted. Options: `--cwd DIR`, `--format
json|text`.

```
dmem confirm 7F3K 9Q2M
```

### `prune`

`dmem prune [ID...]` with any of `--before DATE` (decided before a date or year-month), `--topic T` (under a
topic), `--status accepted|superseded|deprecated|retracted|any` (default `any`) and `--unreviewed-only` lists the
decisions that would be removed permanently, matching every filter given (and among the ids, if any). Nothing
changes without `--apply`.

`--apply` removes only the decisions named by id (those approved from the dry run), each still matching any filter
given; if one no longer matches, nothing changes. A backup is taken first; then, in one transaction that holds the
database so no other session can write meanwhile, they and every link to them are removed from the project's event
log, and one `store.pruned` event records only the ids and filters. A decision that replaced one that is kept cannot
be pruned alone. Options: `--cwd DIR`, `--format json|text`.

```
dmem prune --status retracted
dmem prune D-4HXA D-9Q2M --status retracted --apply
```

### `topics merge`

`dmem topics merge OLD NEW` moves every decision of this project from `OLD` (and the topics below it) to `NEW`, one
edit each. Options: `--cwd DIR`, `--format json|text`.

```
dmem topics merge logs logging
```
