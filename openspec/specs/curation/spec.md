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
With `--apply`, prune SHALL take a backup, remove the matched decisions' events and the links to them from the project's event log, append one `store.pruned` event with only the ids and filters, rebuild the project, and refresh its commons entries. The pruned text SHALL NOT remain in the live project store or the commons. The output SHALL name the backup that still holds it.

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
`dmem project link PATH --to P` SHALL add the folder to project P, and SHALL refuse a folder that belongs to another project. `dmem project refresh [--roots DIR…]` SHALL report each project as `ok`, `moved` (linked to the folder found with the same git root commit) or `missing`, and SHALL never remove decisions.

#### Scenario: Moved checkout found
- **WHEN** a project's folder was moved to another place under a search root
- **THEN** refresh reports it as moved and adds the new folder

#### Scenario: Folder of another project
- **WHEN** `dmem project link` names a folder that belongs to project B for project A
- **THEN** nothing changes and stderr names project B

### Requirement: Topic merge
`dmem topics merge OLD NEW` SHALL replace OLD, and the prefix OLD in keys below it, with NEW on every non-retracted decision of the current project, each through one edit, and report how many decisions changed.

#### Scenario: Merge a near-duplicate
- **WHEN** two decisions have topic `logs` and one has `logging`, and `dmem topics merge logs logging` is run
- **THEN** all three have `logging`, and each changed decision's history lists the edit

### Requirement: Curate skill
`curate-decisions` SHALL tell the agent to run every prune as a dry run first and apply it only after the user says yes, to use `project refresh` and `project link` for moved folders, `topics merge` for near-duplicate topics, and `confirm` and `retract` to review unreviewed decisions.

#### Scenario: Skill text
- **WHEN** the skill text is read
- **THEN** it names the dry run before `--apply`, and the commands above
