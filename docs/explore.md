# Top commands to explore

These commands show what dmem holds for a project from the command line. They leave stored decisions unchanged, can
be run in any order once a project is set up, and use no AI. The one exception to display-only output is
`dmem export` with `-o`, which writes a file and replaces one with the same name; `dmem ui`, at the end, also lets you change decisions.

The four skills run these commands on request, from plain questions (see [manual.md](manual.md)). Running a command
directly shows the same information the skill uses.

Run them from your project folder, as `uv run dmem ...` in a checkout or `uv run --project "PLUGIN_FOLDER" dmem ...`
with an installed plugin ([Running the commands directly](manual.md#running-the-commands-directly)); add
`--cwd DIR` for another folder. `--help` on any command lists its options. `--format text` gives the compact form
used below; without it the output is JSON.

---

## Setup and projects

| Command | What it shows |
|---|---|
| `dmem status --format text` | Where the data is kept, this workspace and its project, how many decisions it has and how many shared ones it sees |
| `dmem project list --format text` | This project and the projects this workspace refers to, with any left out and why |
| `dmem project show alpha --format text` | Every folder bound to a project |

## Decisions

| Command | What it shows |
|---|---|
| `dmem recall --format text` | This project's decisions in effect, best first, one line each |
| `dmem recall --review unreviewed --format text` | The decisions still to review, such as harvested ones |
| `dmem recall --status any --format text` | Every decision, also replaced, deprecated and retracted ones: what an agent in this project can see |
| `dmem recall --query "retry failed calls" --format text` | Decisions matching some words |
| `dmem recall --as-of 2026-03-15 --format text` | The decisions in effect on a date |
| `dmem show 7F3K --history --format text` | One decision in full, with every change to it |
| `dmem trace 7F3K --format text` | What a decision replaced and what replaced it |

Each line reads `id date who [topic] title`: `who` is `u` (you decided), `a` (the agent decided) or `a+u` (the
agent proposed and you approved). A line ending in `(reference only: <project>)` comes from a referred project.

## Topics

| Command | What it shows |
|---|---|
| `dmem topics --format text` | The topic keys and how many decisions are under each |
| `dmem trace --topic area-a --format text` | Where a topic first came up, and what followed |

## History not yet harvested

| Command | What it shows |
|---|---|
| `dmem harvest scan --format text` | How much of the project's history has not been read, per kind of source (no text) |

## Everything at once

| Command | What it shows |
|---|---|
| `dmem export --format md` | This project's decisions as one Markdown document |
| `dmem export --format jsonl -o decisions.jsonl` | Every field of every decision, one JSON object per line, written to a file |
| `dmem ui` | Every project's decisions in your web browser, to browse, review and clean up |

## Plain-language requests

Asked of the agent instead (the last two change data):

- "What did we decide about retries?"
- "Why did we choose option A for sync?"
- "Which decisions are still unreviewed?"
- "Harvest this project's past decisions."
- "Delete the retracted decisions."
