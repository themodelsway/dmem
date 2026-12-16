---
name: recall-decisions
description: Look up the decisions already made in this project (and shared technical decisions from the user's other projects) before proposing or settling a choice. Use at the start of work in a project, when a topic comes up that may have been decided before (a library, a design, a convention, a tool), or when the user asks "what did we decide about…" or "why did we…".
---

# Recall decisions

Earlier decisions are defaults: follow them, or depart from them on purpose and say why. They are not rules.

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

## Look up before deciding

1. **Scan.** Run two or three short queries, one line per decision:
   - the words the user used: `dmem recall --query "retry failed calls" --format text`
   - the words a stored title would likely use, such as the technology or the failure: `dmem recall --query "backoff timeout" --format text`
   - a topic, when one fits: run `dmem topics` once to see the keys, then `dmem recall --topic area-a --format text`

   Merge the lines by id. Each line reads `id date who [topic] title`, where `who` is `u` (the user decided),
   `a` (the agent decided) or `a+u` (the agent proposed and the user approved).
2. **Read in full.** Pick the one to three relevant ids and read them with one call:
   `dmem show D-7F3K D-9Q2M`. Only the full card has the context, the rejected alternatives and the links.
3. **Use what you found.**
   - Cite the id when a decision shapes what you propose ("as decided in D-7F3K").
   - If you are about to go against an accepted decision, say so and why before going ahead.
   - A superseded or deprecated decision is history. Follow its replacement instead.

## Decisions from other projects

Lines ending in `(reference only: <project>)` and items with `direction_of_use` come from the user's other projects.
Use them only for technical reasoning: what worked, what failed, and why. Never carry that project's business,
product or domain details into this project, its files, or your memory. When the output starts with the `ensure`
line, follow it.

They come only from the projects this workspace refers to (its `.dmem/config.toml`) that this session can open.
When the user wants this project only, add `--refer-other-projects none`; when they name other projects, add
`--refer-other-projects <names>` (comma-separated) and keep it on the follow-up `show` and `trace` calls. If a
response lists `referred_skipped`, tell the user once which project was left out and why.

## When the user asks

For "what did we decide about X" or "why did we choose Y", scan as above and answer from the cards in plain words,
with the ids. Use `dmem trace D-7F3K` for what a decision replaced and what replaced it, and
`dmem trace --topic area-a` for where a topic first came up.

If nothing relevant is found, go on without mentioning the memory.
