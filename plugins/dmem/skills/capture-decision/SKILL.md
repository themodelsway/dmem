---
name: capture-decision
description: Record a decision in this project's decision memory once a choice is settled. Use when the user states a rule ("always…", "never…", "use X, not Y") or asks you to remember one, when the user changes or drops an earlier choice, when the user picks or approves an option you proposed, when a design, plan or tooling decision is agreed, or when you yourself settle something lasting (a library, a project layout, a convention) even if the user left the choice to you. Not for one-off implementation details.
---

# Capture a decision

Record the decision once the choice is settled, not while it is still open. One decision per record.

<!-- shared:preflight -->
## Running dmem

- The plugin folder is the folder two levels above this skill's folder (the one holding `pyproject.toml`).
- Run every command from the project folder as `uv run --project <plugin folder> dmem ...`. If the plugin folder
  is unknown and a `dmem` command is on the path, run `dmem ...` directly.
- First run `dmem status --setup` on its own, as a single command, and read the word it prints before running any
  other `dmem` command; never chain it with another command. It prints one word:
  - `ok`: go on.
  - `not-initialized`: run `dmem init`, then tell the user in one line:
    > I set up the decision memory; decisions are kept in a data folder on this computer.
  - `no-workspace`: run `dmem init` (it binds this folder to its project and writes `.dmem/config.toml`, never
    committed), then tell the user in one line, with the project it printed:
    > I set up this folder's decision memory as project <name>. It looks at other projects only when its settings
    > name them.

    Say no more about it unless the user asks how to change it: then tell them to edit `[referred-projects]` in
    `.dmem/config.toml` in this folder.
  - `store-error`: stop using the memory for this session and tell the user:
    > The decision memory could not be opened. Run its status check when convenient.
- If `uv` is missing, stop and tell the user:
  > The decision memory needs the uv tool, which is not installed.
- If `dmem status --setup` or `dmem init` fails because it may not write (permission denied, operation not
  permitted, read-only file system, or blocked by a sandbox), do not try to work around it: stop and tell the user
  exactly this:
  > The decision memory has to be set up once from your own terminal, and the agent allowed to write to its data
  > folder, as its install guide describes. Run this in the project folder, then start a new session:

  Then show this command in a code block of its own, with the plugin folder's full path in place of
  `<plugin folder>`: `uv run --project "<plugin folder>" dmem init`.
- **Always say it when you ran `dmem init`.** The setup line above belongs in your reply to the user, even when the
  request was only to record or look something up and nothing else went wrong: it is how the user learns that this
  folder now has a decision memory. Put it before the rest of the answer.
- Output is JSON. Never print the user's home folder in full.
<!-- /shared:preflight -->

<!-- shared:talking -->
## Talking to the user

Everything the user reads is in everyday words. Lines that start with `>` are what to say: reword them lightly if you
like, but keep the meaning and the plain wording. Never show the user JSON, error text, file names or folder paths,
or the internal words below; a decision id (such as D-7F3K) is fine, and so is a command the user must run in their
own terminal. Ask one question at a time, and say what will change before anything is deleted or replaced. When
something fails, say in plain words what went wrong and what to do next.

| Internal term | Say instead |
|---|---|
| scope `tech`, scope `project` | a technology decision, a decision about this project |
| referred project | another project this one looks at |
| workspace, binding | this project folder |
| window, signal, source | a moment in the project's history |
| unreviewed, confirmed | not checked yet, checked |
| superseded, deprecated, retracted | replaced, no longer applies, withdrawn |
| prune | delete permanently |
| sharing `tech`, sharing `none` | shares its technology decisions, shares nothing |
| event, store, cache | (do not name them) |
<!-- /shared:talking -->

## When to record

- **The user states a rule or a choice on their own:** `decided_by: user`.
- **You proposed and the user approved**, by picking your recommended option, saying yes, or approving a plan:
  `decided_by: agent/<model>` with `approved_by: user`.
- **You chose alone, without raising it:** `decided_by: agent/<model>`, and only when the choice sets a lasting
  pattern (a library, a layout, a convention). Skip one-off implementation details.
- **Several choices at once**, such as a project's setup or an approved plan: one record per lasting choice, each
  with its own reason, not one record that bundles them. Record only those that set a lasting pattern.
- **Record as soon as the choice is settled**, before going on with the rest of the work, so it is not lost when the
  task runs long.

`<model>` is the short lowercase name of the model you run as (letters, digits, dots and hyphens), or plain `agent`
if you do not know it.

## Before recording: look for an earlier decision

1. Write the draft first (below), then pipe it to `dmem check -`. It stores nothing and lists the closest
   accepted decisions, each with a `match`: `score` (0 to 1), `same_problem`, and the `shared_topics`. Run it on
   its own and read its result before recording; never chain it with `dmem record -` in one command.
2. Read every close candidate (`same_problem` is true, or `score` is 0.5 or more) in full with
   `dmem show <ids>`; its context tells you whether it is the same situation. The score is evidence, not a verdict:
   two decisions can share every word and still disagree.
3. Candidates are listed with the same problem first. Links (`reaffirms`, `supersedes`) can point only at this
   project's decisions; a candidate with `"origin": "other-project"` is reference only: never link to it, never ask
   whether it is replaced, and treat it as "nothing on the same problem" here (mention it in `context` if it
   helped). Then, for this project's candidates:
   - **Nothing on the same problem:** record.
   - **Same problem, same answer:** record with a `reaffirms` link to it, without asking. If nothing new was
     said, skip the record.
   - **Same problem, different answer, and the user's own words already say it replaces the earlier choice**
     ("instead", "switch to", "from now on"): that is a change of mind; record with a `supersedes` link and say so.
   - **Same problem, different answer, otherwise:** ask the user before recording, in plain words, for example:
     > Earlier you chose option A for this, because option B needs a server nobody runs. Now we're choosing
     > option B. Is this a change of mind, a different situation, or a slip?
     - **Change of mind:** record with a `supersedes` link; the earlier one becomes superseded.
     - **Different situation:** record, and say in `context` what differs from the earlier one.
     - **Slip:** do not record; keep the earlier choice.

## Write the draft

Fields and limits (characters): `title` 80, `problem` 160, `context` 500, `decision` 200, `why` 280,
`consequences` 300, `rejected` at most 3 items of 80. Required: `title`, `problem`, `context`, `decision`, `why`,
`decided_by`, and 1 to 6 `topics`.

- **Title: the choice and what it solves**, so that the one-line scan alone shows whether it is relevant. Put the
  choice first, then the reason or the problem after a colon. No "Decision to…".

  | Weak (only the choice) | Strong (the choice and what it solves) |
  |---|---|
  | Use option A | Option A for sync: each node polls once a minute, no push server |
  | Add retries | Retry outbound calls 3 times with backoff: the remote service drops a few calls |
  | Change the cache | Cache results for 5 minutes: repeated lookups were the slowest step |
  | Linter switch | One linter for style and imports: two tools disagreed on every change |

- **problem:** the question, phrased neutrally ("How should records sync between nodes?").
- **context:** the situation, so a newcomer understands the decision without other sources.
- **scope:** `tech` for a technology, architecture, tooling or engineering-practice choice that other projects may
  learn from; `project` for a business, product, domain or use-case decision. When unsure, use `project`.
- **topics:** run `dmem topics` first and reuse an existing key; add a new key only when none fits. Keys are
  lowercase words joined by `-`, nested with `/` (`area-a/item-a`).
- **rejected:** the alternatives that were actually considered, briefly; leave it out when none were named.
- Never put secrets, credentials, personal data or pasted transcript text in any field.

Example draft:

```json
{"title": "Option A for sync: each node polls once a minute, no push server",
 "problem": "How should records sync between nodes?",
 "context": "Nodes keep copies of the same records and drift apart when offline. Nobody runs a central server.",
 "decision": "Use option A: each node polls the others once a minute.",
 "why": "Option B needs a push server nobody runs; a minute of delay is acceptable here.",
 "rejected": ["Option B: push from a central server"],
 "decided_by": "agent", "approved_by": "user", "scope": "tech", "topics": ["area-a/item-a"]}
```

Links go in the draft as `"links": [{"kind": "supersedes", "to": "D-7F3K"}]` (or `reaffirms`, `depends_on`).

## Record and report

Pipe the JSON to `dmem record -`. If it is refused, fix what the message names (usually a length) and try again.
Then tell the user in one line, with the short id from the output (`short`, such as D-7F3K, never the long `id`):
> Noted as D-7F3K: option A for sync. Say if you'd rather not keep it.

If the user says to drop it, run `dmem retract D-7F3K`.
