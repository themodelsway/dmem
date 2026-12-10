# curation Specification

## Purpose

Keep the memory tidy and under the user's control: remove decisions for good when they should not be kept (with a dry run first and a backup), follow projects whose folders moved, and merge near-duplicate topics, always through the same validated, recorded paths as every other change.

## Requirements

### Requirement: Prune dry run
`dmem prune [ID…] [--before DATE] [--topic T] [--status S] [--unreviewed-only]` SHALL list the decisions of the current project that match, and change nothing unless `--apply` is given. It SHALL refuse to run with no id and no filter.

#### Scenario: Dry run
- **WHEN** `dmem prune --status retracted` is run in a project with 2 retracted decisions
- **THEN** both are listed, the output says it was a dry run, and both are still in the store

### Requirement: Prune apply
With `--apply`, prune SHALL remove only decisions named by id, the ids the user approved from the dry run, each of which SHALL still match every filter given; with no id, or with an id that no longer matches, it SHALL exit 1 and change nothing. It SHALL take a backup, then, in one write transaction on the live project store (so no other session commits in between, and a failure changes nothing), check the selection again, remove the decisions' commons entries, remove their events and the links to them from the project's event log, append one `store.pruned` event with only the ids and filters, and rebuild the project; then refresh its commons entries. It SHALL use no temporary store. The pruned text SHALL NOT remain in the live project store or the commons. The output SHALL name the backup that still holds it. The browser's delete for good (decision-browser) SHALL remove decisions in this same way.

#### Scenario: Decision retracted after the dry run
- **WHEN** the dry run of `--status retracted` lists D1, the user approves it, D2 is retracted next, and `dmem prune D1 --status retracted --apply` runs
- **THEN** only D1 is removed, and D2 is still in the store

#### Scenario: Apply without ids
- **WHEN** `dmem prune --status retracted --apply` runs
- **THEN** nothing changes, the exit status is 1, and stderr asks for the ids from the dry run

#### Scenario: Write during a prune
- **WHEN** another session records a decision while a prune runs
- **THEN** that decision is kept, whether it committed before the prune's transaction began or waited for it

#### Scenario: Pruned for good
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
`dmem project link PATH --to P` SHALL add the folder to project P when the identity rule (project-identity) would give the folder to P, checking and adding in one registry transaction. It SHALL refuse a folder that belongs to another project, and a folder the rule would not give to P (a fork, another history, or a folder outside git for a git project), since commands there would not use P. `dmem project refresh [--roots DIR…]` SHALL report each project as `ok`, `moved` (linked to a checkout found that the identity rule gives to the project) or `missing`, and SHALL never remove decisions.

#### Scenario: Moved checkout found
- **WHEN** a project's folder was moved to another place under a search root
- **THEN** refresh reports it as moved and adds the new folder

#### Scenario: Folder of another project
- **WHEN** `dmem project link` names a folder that belongs to project B for project A
- **THEN** nothing changes and stderr names project B

#### Scenario: Fork near a moved checkout
- **WHEN** a project's checkout moved outside the search roots and a fork of it (different `origin`) is inside them
- **THEN** refresh reports the project as `missing` and links nothing

#### Scenario: Plain folder for a git project
- **WHEN** `dmem project link` names a folder outside git for a project identified by its git history
- **THEN** nothing changes and stderr says the folder is not a checkout of that project

### Requirement: Topic merge
`dmem topics merge OLD NEW` SHALL replace OLD, and the prefix OLD in keys below it, with NEW on every non-retracted decision of the current project, each through one edit, and report how many decisions changed.

#### Scenario: Merge a near-duplicate
- **WHEN** two decisions have topic `logs` and one has `logging`, and `dmem topics merge logs logging` is run
- **THEN** all three have `logging`, and each changed decision's history lists the edit

### Requirement: Curate skill
`curate-decisions` SHALL tell the agent to run every prune as a dry run first and apply it only after the user says yes, with the ids of exactly the decisions the user approved, to use `project refresh` and `project link` for moved folders, `topics merge` for near-duplicate topics, and `confirm` and `retract` to review unreviewed decisions.

#### Scenario: Skill text
- **WHEN** the skill text is read
- **THEN** it names the dry run before `--apply`, and the commands above
