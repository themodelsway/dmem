---
name: harvest-decisions
description: Import the decisions already made in this project from its history (agent transcripts and sessions, agent memory, the agent instruction files, OpenSpec design notes) into the decision memory as unreviewed records. Use on first use of the decision memory in a project, when the session brief or the user mentions a harvest, or when the user asks to import or catch up past decisions.
---

# Harvest decisions

Code finds the likely moments in the project's history and cuts them into short, redacted windows. You decide
which windows hold a lasting decision and write the records. dmem stores everything on this computer and sends
nothing; the windows you read reach this session the way any file you open does, so read them only once the user
has said yes.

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

## Background mode (offered in the session note)

When the session note says a harvest is due, the main agent asks the user exactly this, with the period from the
note, and nothing else about it:
> I might have missed invoking dmem in certain cases, so running a harvest periodically picks up any such
> decisions from our recent conversations and notes. I can run it now in the background, and you can review what
> it finds in the browser. Should I go ahead? I ask every <period>; tell me if you'd like it more often, less
> often, or not at all.

- **Yes:** start a background subagent (an agent that runs alongside you while you go on) that runs this skill in
  background mode, and go on with the user's request. If you cannot start one, run it yourself once the user's
  request is done.
- **Not now:** run `dmem harvest later`.
- **More often, less often, or not at all:** run `dmem harvest schedule <n>d` (such as `3d` or `30d`) or
  `dmem harvest schedule off`, and say in one line what changed.

In background mode, the subagent follows steps 2 to 4 below without asking anything: the user already said yes, so
skip the question of step 1 and the review of step 5. It reads every window not yet done, batch by batch, until
`remaining` is 0, then runs `dmem harvest windows` once more, which marks the harvest complete. Conflicts and unclear
windows stay unreviewed for the browser. When it recorded something, the main agent says only this line about it,
with the count, and nothing more: no ids, titles, commands, folders or how to open the browser:
> The harvest picked up 3 decisions; you can review them in the browser.

For one decision: "The harvest picked up 1 decision; you can review it in the browser." When it recorded nothing,
say nothing about it.

## 1. Estimate first

Run `dmem harvest scan`. It reads the history on this computer only to count windows and characters per source,
and shows you no text. Before reading any window in a project for the first time, ask, giving the count and the
kinds of source, for example:
> There are 34 moments in this project's history (agent transcripts, agent memory, instruction files) that may hold
> decisions. I'd read short, redacted excerpts of them in this session and note the ones that do. Go ahead?

Go on only after a yes. If there are more than 50 windows, say that reading them all takes a while. Later harvests in
the same project only read what is new; state the estimate in one line and go on.

## 2. Read windows in batches

Run `dmem harvest windows --limit 10`. Each window has an `id`, a `signal`, a time (`at`, `precision`), a `source`
and `text` (at most 1,500 characters, secrets already redacted). For each window decide whether it holds a
**lasting** decision: a choice of technology, design, convention or rule that should guide later work. Most windows
do not; skip one-off fixes, questions about wording, and anything still open.

For each decision, write a draft as in the capture-decision skill (same fields, limits, title rule and scope rule),
plus:
- `source`: the window's `source`, unchanged (it lets the memory drop repeats).
- `decided_at`: the window's `at`; set `precision` to the window's `precision`.
- `decided_by` from the signal:
  - `rule`: `user` (the user stated it).
  - `ask-answer`, `plan-approval`, `approval`: `agent/<model>` with `approved_by: user`, unless the user picked
    an option the agent did not offer (then `user`).
  - `memory`, `instruction`, `design`: judge from the text; when unsure, `user`.
- Never copy secrets, personal data or long quotes into a field; write the decision in your own words.

## 3. Drop what is already recorded

A decision may already be in the memory: the agent recorded it during that very session (the capture-decision
skill), or an earlier harvest found it elsewhere. Before ingesting, pipe each draft on its own to `dmem check -` and
read its result (never chain it with `dmem harvest ingest -`). Ignore candidates with `"origin": "other-project"`.
For this project's candidates with `same_problem` true, or a `score` of 0.5 or more, read them with `dmem show <ids>`:
- **Same problem, same answer:** drop the draft; the decision is already recorded. Still list its window id in the
  batch, so it is not handed out again.
- **Same problem, different answer:** keep the draft, and note it as a conflict for the review (step 5).
- **Nothing on the same problem:** keep the draft.

## 4. Ingest each batch

Pipe `{"windows": [every window id you read in this batch], "drafts": [the drafts]}` to `dmem harvest ingest -`.
List every window id you read, including those with no decision, so they are not handed out again. Drafts are
stored as unreviewed; a draft whose source is already recorded is skipped and listed under `repeats`. If ingest
refuses a draft, fix what the message names and send the batch again.

Repeat steps 2 to 4 until `remaining` is 0.

## 5. Review with the user

Ask only about what needs the user:
- **Conflicts:** the drafts noted in step 3 that answer the same problem as an existing decision differently; ask
  the change-of-mind question from the capture-decision skill.
- **Unclear extractions:** windows where you were unsure it was a decision.
- **The first 10 decisions of a project that had none:** list them as one-liners
  (`dmem recall --review unreviewed --format text`) and ask which to keep.

Then mark what the user keeps with `dmem confirm D-7F3K D-9Q2M`, and retract what they reject with
`dmem retract D-4HXA`. The rest stay unreviewed but usable. Finish with one line:
> I noted 12 earlier decisions from this project's history; 3 are confirmed and the rest are marked for review.
