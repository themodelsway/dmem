# decision-memory plugin

Decision memory for Claude Code and Codex. It records the decisions made with a coding agent, per project, and brings the relevant ones back when similar work comes up. This folder is the installable plugin.

## What is here

- `src/`, `pyproject.toml`, `.python-version`: the `dmem` command the skills run.
- `skills/recall-decisions`: the agent looks up earlier decisions before it proposes or settles a choice, and when
  you ask what was decided or why.
- `skills/capture-decision`: the agent records a decision once a choice is settled (a rule you state, an option you
  approve, an agreed plan), and tells you in one line with its id. It asks first only when an earlier decision on
  the same problem answered it differently.
- `skills/harvest-decisions`: imports the decisions already made in the project from agent transcripts, agent
  memory, instruction files and OpenSpec designs, as unreviewed records, and asks you only about conflicts and
  unclear ones.
- `skills/curate-decisions`: on request, reviews unreviewed decisions, prunes (always a dry run first), links a moved
  folder to its project and merges duplicate topics.
- `hooks/`: at session start, a short brief of this project's decisions; on each prompt, a one-line pointer when
  it names a decided topic; at session end, the session is queued for a later harvest. The hook script uses only
  the standard library, reads cache files that `dmem` keeps up to date, and prints nothing when there is nothing
  useful. It needs `python3` (3.9 or newer) on the path. Codex runs a plugin's bundled hooks only after you trust
  them: when Codex lists the dmem hooks for review, trust them, or there are no briefs, hints or harvest queue (the
  skills work either way). Claude Code runs them once the plugin is enabled.
- Installers arrive in a later release.

## Getting started

A new data home is empty: nothing appears in it, or in the browser, until decisions are recorded or harvested. Each
project folder is set up once with `dmem init`; commands in a folder that is not set up change nothing and say so.

1. **Load the plugin.** In Claude Code, start it with `claude --plugin-dir <this folder>`, or add the repository as a
   plugin marketplace (`/plugin marketplace add <repository folder>`) and install `dmem` from it. In Codex, add the
   repository as a plugin marketplace (it carries `.agents/plugins/marketplace.json`), install `dmem`, and trust its
   hooks when Codex lists them.
2. **Set up the data home and your project.** From your project folder, run
   `uv run --project <this folder> dmem init`. It binds the folder to a project (a git worktree joins its main
   checkout's project) and writes `.dmem/config.toml`, where you can list other projects whose technology decisions
   this one may see. The skills also do this the first time they need it.
3. **Get decisions in.** There are three ways:
   - *As you work.* When a choice is settled in a session (a rule you state, an option you approve, an agreed plan),
     the capture-decision skill records it and tells you in one line. Ask the agent to "record that decision" to do
     it on purpose.
   - *From past work.* Ask the agent to harvest this project's decisions. The harvest-decisions skill reads earlier
     agent conversations, agent memory, instruction files and OpenSpec designs in the project, after asking you
     first, and stores what it finds as unreviewed. Check those in the browser's **To review** view, or with
     `dmem confirm` and `dmem retract`.
   - *By hand.* Pipe one decision as JSON to `dmem record -` from the project folder:

     ```
     echo '{"title": "Use option A for sync", "problem": "How should records sync?",
       "context": "Nodes drift apart when offline.", "decision": "Each node polls once a minute.",
       "why": "Option B needs a server nobody runs.", "topics": ["area-a/item-a"], "scope": "tech",
       "decided_by": "user"}' | uv run --project <this folder> dmem record -
     ```
4. **Look at them.** `uv run --project <this folder> dmem ui` opens every project's decisions in your browser:
   **Decisions** to browse and correct them, **To review** for harvested ones, and **Clean up** to delete what you no
   longer need permanently. Agents find them the same way, through the recall-decisions skill.

The skills run the command as `uv run --project <this folder> dmem ...` from your project folder, so no install step
is needed yet. It needs [uv](https://docs.astral.sh/uv/), which installs the pinned Python (see `.python-version`)
and the dependencies on first use; that first run may need the network once, and creates `.venv` and `uv.lock` in
this folder. Run a command for another project folder with `--cwd DIR`; `dmem --help` lists every command, and
`docs/commands.md` in the repository describes them.

## Privacy

Decisions are stored on the user's own computer, in `~/.dmem` (or the folder named by `DMEM_HOME`), in one database
file. Isolation is enforced in the plugin's code: every query names the projects it may see. On the command line,
which the agent runs, a workspace sees its own project and, of the projects its `.dmem/config.toml` refers to, only
technology decisions of projects that share them, without branch names, sources or people, and only while the
session can open that project's folder. `dmem init` refers to no other project; you add them. Business and
project-specific decisions never reach another project. The browser (`dmem ui`) runs on your computer only and shows
you every project.

The plugin sends nothing anywhere and calls no model or network service. What it prints (the session brief, prompt
hints, command output and harvest windows) goes to the agent session you run, which treats it like any file it reads;
what happens to that session's context is governed by your agent host's own data handling. So the plugin prints only
the current project's decisions and the technology decisions of the projects it refers to, redacts secrets from harvest
excerpts, asks before a first harvest shows any of a project's history to the agent, and shows no brief in a folder
that is not set up. Before asking, the harvest reads the history on your computer only to count it; the count is all
the agent sees.
The folder check is not an operating-system boundary: anything that can read `~/.dmem` can read every project.

The hooks are run by the agent host itself, not by the agent, so they work under the host's hook permissions rather
than the agent's sandbox: once you trust or enable them, the current project's brief and topic hints reach the
session even where the agent's own commands could not read the data home. To keep the skills but turn off the brief
and hints: in Codex, do not trust the dmem hooks; in Claude Code, `"disableAllHooks": true` in settings turns off
every hook, dmem's included. The harvest queue then stays empty, and harvest still finds sessions in the agents'
own history.
