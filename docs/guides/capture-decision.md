# capture-decision

The capture-decision skill records a decision once a choice is settled, after checking it against the decisions
already made. The [recall-decisions](recall-decisions.md) skill looks them up before a choice. This page explains how
capturing works, then lists the commands it uses.

## How to use it

Nothing needs to be asked: the skill records on its own when a choice is settled in a session. It also records on
request, for example:

> Record that decision.

**When it records.** One decision per record, once the choice is settled, not while it is still open:

- You state a rule or a choice ("always…", "never…", "use X, not Y"), ask the agent to remember one, or change or
  drop an earlier choice: you decided it.
- The agent proposed and you approved, by picking its recommended option, saying yes or approving a plan: the agent
  decided and you approved.
- The agent chose alone something lasting, such as a library, a project layout or a convention. One-off
  implementation details are not recorded.
- Several choices at once, such as a new project's setup: one record for each lasting choice, with its own reason.

**Checking first.** Before recording, the skill compares the draft with the earlier decisions:

- Nothing on the same problem: it records.
- The same problem with the same answer: it records the new one as reaffirming the earlier one, without asking.
- The same problem with a different answer, when your words already say it replaces the earlier choice ("instead",
  "switch to", "from now on"): it records the new one as replacing the earlier one, which becomes superseded.
- The same problem with a different answer otherwise: it asks whether this is a change of mind, a different
  situation or a slip, and records (or not) accordingly.

A decision from another project is reference only: it is never linked to or replaced.

**Telling you.** After recording, the agent says so in one line with the id, for example:

> Noted as D-7F3K: option A for sync. Say if you'd rather not keep it.

Saying to drop it retracts the decision.

**What a record holds.** A title that names the choice and what it solves, the problem as a neutral question, the
context a newcomer needs, the decision, why, the alternatives rejected, who decided, 1 to 6 topics and a scope:
`tech` for a technology, architecture, tooling or practice choice other projects may learn from, `project` for a
business, product or domain decision (the default when unsure). The fields and their limits are in
[data-structures.md](../references/data-structures.md#decision-draft). Secrets, personal data and pasted transcript
text never go in a record.

## Commands it uses

The shared commands `init` and `status` are in the [manual](../manual.md#commands-every-skill-uses).

### `record`

`dmem record FILE|-` stores one decision, or a list of decisions, given as JSON (a file, or `-` for standard
input); a list is stored all or nothing. A decision recorded by hand is `confirmed`; one recorded by a harvest is
`unreviewed`. A refused draft changes nothing, and the message names each field to fix (usually a length). Options:
`--cwd DIR`, `--format json|text`.

```
dmem record draft.json
```

### `check`

`dmem check FILE|-` takes a draft (the JSON `record` takes; only one of `title`, `problem` or `decision` is needed)
and stores nothing. It lists the accepted decisions closest to it, best first, at most `--budget N` (default 5),
each with a `match`: `score` from 0 to 1, `same_problem` (the same problem statement, after case and spacing),
`text` (word match relative to the best), `topics` (topic overlap, parents counted at half weight) and
`shared_topics`. Decisions on the same problem are always looked up and listed first, so a closer word match never
pushes one out; the budget still caps the list. Every text match is scored, however old. It gives evidence, not a verdict: the agent reads the close ones with
`dmem show` before recording. Options: `--budget N`, `--cwd DIR`, `--format json|text`, `--refer-other-projects
NAMES` (see [Referred projects](../manual.md#referred-projects)).

### `edit`, `deprecate`, `retract`

| Command | Arguments and options | What it does |
|---|---|---|
| `dmem edit ID FIELD VALUE` | `--cwd DIR`, `--format json\|text` | Change one field: `title`, `problem`, `decision`, `why`, `context`, `consequences`, `scope`, `topics` (comma-separated) or `rejected` (a JSON list). The earlier value stays in the history. The decision time cannot be edited. |
| `dmem deprecate ID` | `--note TEXT`, `--at DATE`, `--cwd DIR`, `--format json\|text` | Mark a decision as no longer applying, with why (`--note`, at most 120 characters) and from when (`--at`, default now). |
| `dmem retract ID` | `--cwd DIR`, `--format json\|text` | Mark a decision as recorded in error. It is hidden, never deleted; [prune](curate-decisions.md#prune) deletes for good. |

### `link`

`dmem link ID --supersedes OTHER|--depends-on OTHER|--reaffirms OTHER` links two recorded decisions of this
project: `ID` replaces `OTHER` (which becomes superseded), builds on it, or confirms it. Linking again changes
nothing. Links are better given in the draft's `links` when recording; this is for connections noticed later. A
`supersedes` link from an unreviewed decision takes effect only when that decision is confirmed. Options: `--cwd
DIR`, `--format json|text`.

```
dmem link 9Q2M --supersedes 7F3K
```
