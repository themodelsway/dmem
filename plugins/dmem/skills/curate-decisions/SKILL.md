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
- First run `dmem status --setup`. It prints one word:
  - `ok`: go on.
  - `not-initialized`: run `dmem init`, then tell the user in one line:
    > I set up the decision memory on this computer; it is stored only here, and it sends nothing anywhere itself.
  - `no-workspace`: run `dmem init` (it binds this folder to its project and writes `.dmem/config.toml`, never
    committed), then tell the user in one line, with the project it printed:
    > I set up this workspace's decision memory as project <name>. It sees no other project until you add one to
    > this workspace's settings.

    To change it, edit `[referred-projects]` in `.dmem/config.toml`.
  - `store-error`: stop using the memory for this session and tell the user:
    > The decision memory could not be opened. Run its status check when convenient.
- If `uv` is missing, stop and tell the user:
  > The decision memory needs the uv tool, which is not installed.
- Output is JSON. Never print the user's home folder in full.
<!-- /shared:preflight -->

## Review unreviewed decisions

List them with `dmem recall --review unreviewed --format text`, read the unclear ones with `dmem show <ids>`, and ask
the user which to keep. Then `dmem confirm D-7F3K D-9Q2M` for those kept and `dmem retract D-4HXA` for those that
were recorded in error.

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
