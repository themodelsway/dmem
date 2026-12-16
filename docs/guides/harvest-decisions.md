# harvest-decisions

The harvest-decisions skill imports the decisions already made in a project from its history, as unreviewed
records. Code finds the likely moments and cuts them into short excerpts, called windows; the agent decides which
hold a decision and writes it. This page explains how a harvest works, then lists the commands it uses.

## How to use it

Ask in plain words, for example:

> Harvest this project's past decisions.

**Asking first.** The harvest first counts the history on this computer: how many windows, from which kinds of
source, and how many characters. The count is all the agent sees at that point. Before reading any window of a
project for the first time, the agent asks, giving that count. It goes on only after a yes. Later harvests in the
same project read only what is new (new conversations and messages, and file sections that were added or edited
since), and the agent states the estimate in one line.

**Reading.** The agent reads windows in batches of 10. Each window holds at most 1,500 characters, with recognizable
secrets already replaced (keys, tokens, passwords, email addresses, long hex strings) and the home folder shown as `~`. It
keeps only lasting decisions (a choice of technology, design, convention or rule that should guide later work) and
skips one-off fixes and anything still open. Each decision is written in the agent's own words, dated by its window
and marked with who decided, from the kind of moment: a rule you stated, an answer to a question, an approved plan
or option, or a note in agent memory, an instruction file or a design document.

**Storing.** Before storing, the agent checks each decision against the project's memory and drops one that is
already recorded with the same answer, such as a decision it captured during that session; one with a different
answer is kept as a conflict for the review. Each batch is then stored as unreviewed decisions. A decision whose
source was already recorded is skipped, so a harvest can be repeated. Unreviewed decisions are usable at once and are
marked as such.

**Reviewing with you.** At the end the agent asks only about what needs you: a decision that conflicts with an
earlier one on the same problem, an excerpt it was unsure about, and the first 10 decisions of a project that had
none. What you keep is confirmed and what you reject is retracted; the rest stay unreviewed. The browser's
**To review** view (`dmem ui`) does the same.

**Where it looks.** Only the current project's history:

- Claude Code conversations (under `CLAUDE_CONFIG_DIR`, default `~/.claude`) and Codex sessions, archived ones
  included (under `CODEX_HOME`, default `~/.codex`), whose recorded working folder is one of the project's folders, or below one with
  no other git checkout in between. A conversation that records no working folder is left out, and a folder bound
  to another project is that project's.
- The sessions queued by the hooks at session end.
- The project's agent memory files, counted only when their conversations show they are this project's (a folder
  name alone is not proof).
- Its `CLAUDE.md`, `CLAUDE.local.md` and `AGENTS.md` (by section), and its OpenSpec `design.md` files (by `###`
  heading). A file that is a link leading outside its folder is left out.

The database remembers, per project, the windows handled and the files with nothing left, so a later run reads only
what is new. Window ids do not depend on where the project's folder is, so a moved project keeps its progress.
Window text is never stored.

## Harvest on a schedule

Every 7 days, when you have worked in the project since the last harvest, the session note asks the agent to offer
one, in these words:

> I might have missed invoking dmem in certain cases, so running a harvest periodically picks up any such decisions
> from our recent conversations and notes. I can run it now in the background, and you can review what it finds in
> the browser. Should I go ahead? I ask every 7 days; tell me if you'd like it more often, less often, or not at all.

- **Yes:** the harvest runs in a background subagent and asks nothing more; you go on with your request. It reads
  every new excerpt; conflicts and unclear ones wait in the browser's **To review** view. If it found something, the
  agent says how many: "The harvest picked up 3 decisions; you can review them in the browser."
- **Not now:** the offer comes back after one more period.
- **More often, less often, or not at all:** say so, and the agent changes the `[harvest]` table of the project's
  `.dmem/config.toml` (`dmem harvest schedule 30d`, or `off`). You can also edit the table yourself.

A project that was never harvested gets the offer at its first session. The harvest counts as done only once no
excerpt is left, so one that stops early (the session ends) is offered again at the next session.

## Commands it uses

The shared commands `init` and `status` are in the [manual](../manual.md#commands-every-skill-uses); `confirm` and
`retract` are in [curate-decisions.md](curate-decisions.md#confirm) and
[capture-decision.md](capture-decision.md#edit-deprecate-retract).

### `harvest`

| Subcommand | Arguments and options | What it does |
|---|---|---|
| `dmem harvest scan` | `--cwd DIR`, `--format json\|text` | Per kind of source: the files, the windows not yet handled, and their characters. No text. |
| `dmem harvest windows` | `--limit N`, `--cwd DIR`, `--format json\|text` | The next windows, oldest first, at most `--limit` (default 10), and how many remain. Each has an `id`, a `signal` (`ask-answer`, `plan-approval`, `rule`, `approval`, `memory`, `instruction`, `design`), its time (`at`, `precision`), a `source` pointer and its redacted `text`. |
| `dmem harvest ingest FILE\|-` | `--cwd DIR`, `--format json\|text` | Takes `{"windows": [ids read], "drafts": [decision drafts]}`. In one transaction it skips a draft whose `source.hash` is already recorded (or repeated in the batch; listed under `repeats`), records the rest as unreviewed, all or nothing, and marks the windows done so they are not handed out again. A draft without `decided_at` is dated now and listed under `undated`, with a note: give each draft its window's `at` and `precision`. |
| `dmem harvest schedule PERIOD` | `--cwd DIR`, `--format json\|text` | How often the agent offers a harvest of this project: `<n>d` (every n days, such as `7d` or `30d`) or `off`. It writes the `[harvest]` table of the settings this folder uses (a worktree without its own: the main checkout's), keeping the rest of the file; `off` keeps the period. |
| `dmem harvest later` | `--cwd DIR`, `--format json\|text` | Postpones the offer by one period, for when the user says not now. |
| `dmem harvest due` | `--cwd DIR` | Prints the offer line for the agent when a harvest is due, else nothing, and refreshes what the hooks read. The session note sends the agent here when the settings file was edited by hand or dmem was just updated. |

The drafts are the same as for `record` ([data-structures.md](../references/data-structures.md#decision-draft)),
with the window's `source` copied unchanged.

```
dmem harvest scan --format text
dmem harvest windows --limit 10
dmem harvest ingest batch.json
```
