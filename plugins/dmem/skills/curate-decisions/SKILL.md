---
name: curate-decisions
description: Tidy this project's decision memory when the user asks to clean up, prune or delete decisions, to review unreviewed ones, to merge duplicate topics, or to fix a project after its folder moved. Use only when the user asks for one of these.
---

# Curate decisions

Every change here is done only after the user agrees. Retract is the normal way to drop a wrong decision; prune
removes permanently and is for content the user does not want kept at all.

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

## Review unreviewed decisions

List them with `dmem recall --review unreviewed --format text`, read the unclear ones with `dmem show <ids>`, and ask
the user which to keep. Then `dmem confirm D-7F3K D-9Q2M` for those kept and `dmem retract D-4HXA` for those that
were recorded in error. Confirming a decision the agent made on its own records the user as its approver, so
say so when you ask.

## Prune: always a dry run first

1. Run the prune without `--apply`, with ids or filters: `dmem prune --status retracted`,
   `dmem prune --before 2025-01`, `dmem prune --topic area-a`, `dmem prune --unreviewed-only` or `dmem prune D-4HXA`.
   It changes nothing and lists what would go.
2. Show the user the list and ask, in plain words:
   > These 4 decisions would be deleted permanently, not just hidden. Delete them?
3. Only after a clear yes, run prune with the ids of exactly the decisions the user approved, the same filters, and
   `--apply`: `dmem prune D-4HXA D-9Q2M --status retracted --apply`. It removes only those ids. If it says an id
   no longer matches, run the dry run again and ask again. Tell the user that a backup taken just before still
   holds them, and that deleting that backup folder removes them completely.

If prune refuses because a decision replaced one that is kept, prune both or neither, as the user prefers.

## Moved folders

- A moved or recloned folder is a new path, so it is a new project until it is linked. When the other folder still
  exists (another clone), run `dmem project link <other folder>` in the new one. When the old folder is gone (a
  moved folder), you cannot link it: tell the user to run `dmem project link <old folder>` in their own terminal,
  which asks them to confirm by typing the project's name. Other changes to projects (moving or merging them,
  seeing every project) are in the browser: `dmem ui`.

## Topics

Run `dmem topics` to see the keys and their counts. When two keys mean the same thing, ask the user which to keep,
then `dmem topics merge <old> <new>`; every decision moves to the kept key, and its history keeps the change.
