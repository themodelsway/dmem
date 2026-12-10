# curation Specification

## Purpose

Keep the memory tidy and under the user's control: remove decisions permanently when they should not be kept (with a dry run first and a backup), follow projects whose folders moved, and merge near-duplicate topics, always through the same validated, recorded paths as every other change.

## Requirements

### Requirement: Prune dry run
`dmem prune [ID…] [--before DATE] [--topic T] [--status S] [--unreviewed-only]` SHALL list the decisions of the current project that match, and change nothing unless `--apply` is given. It SHALL refuse to run with no id and no filter.

#### Scenario: Dry run
- **WHEN** `dmem prune --status retracted` is run in a project with 2 retracted decisions
- **THEN** both are listed, the output says it was a dry run, and both are still in the store

### Requirement: Prune apply
With `--apply`, prune SHALL remove only decisions named by id, the ids the user approved from the dry run, each of which SHALL still match every filter given; with no id, or with an id that no longer matches, it SHALL exit 1 and change nothing. It SHALL take a backup, then, in one write transaction on the database (so no other session commits in between, and a failure changes nothing), check the selection again, remove their events and the links to them from the project's event log, append one `store.pruned` event with only the ids and filters, and rebuild the project's decisions. The pruned text SHALL NOT remain in the live database file. The output SHALL name the backup taken first as holding a copy, and say that older backups and exports may hold one too. The browser's delete permanently (decision-browser) SHALL remove decisions in this same way, for every project chosen in one transaction, so all of the choice goes or none.

#### Scenario: Decision retracted after the dry run
- **WHEN** the dry run of `--status retracted` lists D1, the user approves it, D2 is retracted next, and `dmem prune D1 --status retracted --apply` runs
- **THEN** only D1 is removed, and D2 is still in the store

#### Scenario: Apply without ids
- **WHEN** `dmem prune --status retracted --apply` runs
- **THEN** nothing changes, the exit status is 1, and stderr asks for the ids from the dry run

#### Scenario: Write during a prune
- **WHEN** another session records a decision while a prune runs
- **THEN** that decision is kept, whether it committed before the prune's transaction began or waited for it

#### Scenario: Pruned permanently
- **WHEN** a decision whose why contains a phrase is pruned with `--apply`
- **THEN** `dmem show` cannot find it, the phrase is in no event of the live store, the log ends with a `store.pruned` event, and a rebuild gives the same state

#### Scenario: Kept decision loses its link
- **WHEN** a kept decision superseded a pruned one
- **THEN** the kept decision stays accepted and no longer lists the link

### Requirement: Prune keeps history honest
Prune SHALL refuse to remove a decision that superseded a decision that is kept.

#### Scenario: Newer decision alone
- **WHEN** D2 superseded D1 and only D2 is pruned
- **THEN** nothing changes, and stderr names both and says to prune both or neither

### Requirement: Moved projects
`dmem project link FOLDER`, run in a workspace, SHALL bind the workspace to the project bound at FOLDER (project-identity, Moved and recloned folders), and release FOLDER's binding when FOLDER no longer exists. It SHALL refuse a FOLDER bound to no project, and a workspace that is already a project holding decisions. Moving or merging projects otherwise is done in the browser.

#### Scenario: Moved folder
- **WHEN** a project's folder was moved and `dmem project link <old path>` runs in the new place
- **THEN** the new place uses the project and its decisions

#### Scenario: Workspace already holding decisions
- **WHEN** `dmem project link` runs in a workspace whose project has decisions
- **THEN** nothing changes and stderr names that project and points to the browser

### Requirement: Topic merge
`dmem topics merge OLD NEW` SHALL replace OLD, and the prefix OLD in keys below it, with NEW on every non-retracted decision of the current project, each through one edit, and report how many decisions changed.

#### Scenario: Merge a near-duplicate
- **WHEN** two decisions have topic `logs` and one has `logging`, and `dmem topics merge logs logging` is run
- **THEN** all three have `logging`, and each changed decision's history lists the edit

### Requirement: Curate skill
`curate-decisions` SHALL tell the agent to run every prune as a dry run first and apply it only after the user says yes, with the ids of exactly the decisions the user approved, to use `project link` for moved folders, `topics merge` for near-duplicate topics, and `confirm` and `retract` to review unreviewed decisions.

#### Scenario: Skill text
- **WHEN** the skill text is read
- **THEN** it names the dry run before `--apply`, and the commands above
