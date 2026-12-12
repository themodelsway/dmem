# decision-browser Specification

## Purpose

Let a person browse, review, correct and clean up their decision memory in a web browser on their own machine, with the same isolation, validation and history as the `dmem` commands.

## Requirements

### Requirement: Start the browser
`dmem ui` SHALL start a local web server, print one line with the page address (JSON by default, the bare address with `--format text`), and open the address in the default browser unless `--no-open` is given. It SHALL keep running until interrupted, then exit 0. It SHALL require an initialized data home.

#### Scenario: Start and open
- **WHEN** `dmem ui` is run after `dmem init`
- **THEN** stdout has one JSON line with `url`, the browser opens that address, and the page lists the decisions

#### Scenario: No data home
- **WHEN** `dmem ui` is run before `dmem init`
- **THEN** no server starts, stderr says to run `dmem init`, and the exit status is 1

#### Scenario: Stop
- **WHEN** the running `dmem ui` receives an interrupt
- **THEN** the server stops and the exit status is 0

### Requirement: Loopback only
The server SHALL listen on 127.0.0.1 only, on a free port chosen at start unless `--port` names one. It SHALL NOT be reachable from other machines.

#### Scenario: Other interface
- **WHEN** a client connects to the machine's network address on the server's port
- **THEN** the connection is refused

#### Scenario: Port in use
- **WHEN** `dmem ui --port N` is run and port N is taken
- **THEN** no server starts, stderr says the port is in use, and the exit status is 1

### Requirement: Session token
Each run SHALL create a new random token, carried by the printed address. Every request SHALL present it. A request without the current run's token SHALL get status 403 and no data.

#### Scenario: Missing token
- **WHEN** a request for decision data has no token
- **THEN** the response is 403 and holds no decision text

#### Scenario: Token from an earlier run
- **WHEN** a request presents the token printed by a previous `dmem ui` run
- **THEN** the response is 403

### Requirement: Host and origin checks
A request SHALL be refused with 403 when its `Host` header is not `127.0.0.1` or `localhost` with the server's port. A request that changes data SHALL use POST and SHALL be refused with 403 unless its `Origin` header is the page's own origin. A refused request SHALL change nothing.

#### Scenario: Rebound host name
- **WHEN** a request arrives with `Host: attacker.example:PORT` and a valid token
- **THEN** the response is 403 and nothing is read or changed

#### Scenario: Cross-site write
- **WHEN** a POST that edits a decision arrives with `Origin: https://other.example`
- **THEN** the response is 403 and the decision is unchanged

### Requirement: No outside content and no cross-origin access
Responses SHALL NOT carry CORS headers. The page SHALL load scripts, styles, fonts and images only from the server itself, enforced by a Content Security Policy. The server SHALL make no network requests of its own.

#### Scenario: Response headers
- **WHEN** the page is requested
- **THEN** the response has a Content-Security-Policy allowing only its own origin and has no `Access-Control-Allow-Origin` header

### Requirement: Idle shutdown
The server SHALL stop by itself after a period without requests: 30 minutes by default, or the minutes given with `--idle`. On stopping it SHALL print one line saying why, and exit 0.

#### Scenario: Idle timeout
- **WHEN** `dmem ui --idle 1` receives no request for one minute
- **THEN** it stops, says it stopped after one idle minute, and exits 0

### Requirement: Every project
The page SHALL show every decision of every known project, with its project name, for the owner of the data home. Projects SHALL be told apart by id: two projects with the same name stay separate in filters, groups and link choices, and their labels differ. The status filter SHALL offer "In effect" (accepted, the default), "No longer in effect" (superseded, deprecated or retracted), each status alone, and "All". Retracted decisions SHALL be hidden unless the status filter asks for them.

#### Scenario: Two projects
- **WHEN** projects alpha and beta each have decisions and `dmem ui` is run
- **THEN** the list holds the decisions of both, each tagged with its project

#### Scenario: Two projects with one name
- **WHEN** two projects are both named `service`
- **THEN** each has its own column, filter and group, labelled with its name and the end of its id, and linking offers only decisions of the record's own project

#### Scenario: Retracted hidden
- **WHEN** a decision is retracted
- **THEN** the list no longer shows it, and the status filter "All" or "No longer in effect" shows it again

#### Scenario: Replaced decision
- **WHEN** a decision is superseded
- **THEN** the default status "In effect" no longer lists it, and "No longer in effect" does

### Requirement: Filters
The page SHALL filter the list by search text, scope, who decided, concern, project, topic and status, combined so that a decision must pass all of them. Every tag shown on a decision SHALL apply its own filter when picked, and remove it when picked again. The page SHALL show how many decisions pass. A decision the filters hide SHALL NOT stay open in the record pane, with its actions.

#### Scenario: Filter hides the open decision
- **WHEN** a decision is open and a filter is changed so that no decision passes
- **THEN** the record pane no longer shows it or its actions

#### Scenario: Tag as filter
- **WHEN** the concern tag Cost is picked on any decision
- **THEN** the list shows only decisions with the Cost concern, the count updates, and picking the tag again restores the list

#### Scenario: Combined filters
- **WHEN** scope Generic and project alpha are both picked
- **THEN** only alpha's `tech`-scope decisions are listed

### Requirement: Topic and subtype
A topic key with a parent, such as `area-a/item-a`, SHALL be shown as the broad topic and the subtype. Picking the broad topic SHALL show every decision under it, at any depth. Picking the subtype SHALL show only that topic and the topics below it.

#### Scenario: Broad topic
- **WHEN** decisions have topics `area-a/item-a` and `area-a/item-b` and the broad topic `area-a` is picked
- **THEN** both decisions are listed

### Requirement: Labels
Scope SHALL be shown as "Generic" for `tech` and "Project-specific" for `project`. Who decided SHALL be shown as "User", "Agent (approved by user)" (an agent proposed, the user approved) or "Agent (not approved by user)" (an agent decided without approval), and the agent's model when it is known; the filter's first button is "All". An unreviewed decision SHALL carry an "Unreviewed" tag in the list and in its record.

#### Scenario: Agent proposal approved
- **WHEN** a decision has `decided_by: agent/model-a-1.2` and `approved_by: user`
- **THEN** its record shows decided by the agent with model-a-1.2, approved by User, and it passes the "Agent (approved by user)" filter

### Requirement: Approved by
The record SHALL show "Approved by" as "User", "Not needed" (the user decided), "Not yet: awaiting review" (an unreviewed agent decision) or "No one" (an agent decision kept without approval).

#### Scenario: Agent draft confirmed on the page
- **WHEN** an unreviewed agent decision with no approver is confirmed on the page
- **THEN** its record shows "Approved by" as "User", and it passes the "Agent (approved by user)" filter

#### Scenario: Decided by the user
- **WHEN** a decision has `decided_by: user`
- **THEN** its record shows "Approved by" as "Not needed"

### Requirement: Concern overview
A concern is a topic under `concern/`, such as `concern/cost`. The page SHALL offer a table of decision counts by concern and project, counted under the current filters except concern and project. Picking a cell, a row or a column SHALL filter the list. The table and the topic index SHALL be collapsible, and the page SHALL remember that choice in the browser.

#### Scenario: Pick a cell
- **WHEN** the cell for concern Security and project beta is picked
- **THEN** the list shows only beta's decisions with the Security concern

#### Scenario: Collapsed overview remembered
- **WHEN** the overview is hidden and the page is reloaded
- **THEN** the overview stays hidden and the list is visible without scrolling past it

### Requirement: Overview heading
The heading of the overview SHALL read "Project overview" when the page shows one project and "Overview by project" when it shows more, and SHALL follow the number of projects as the page loads.

#### Scenario: One project
- **WHEN** the page shows decisions of one project
- **THEN** the overview heading reads "Project overview"

#### Scenario: Several projects
- **WHEN** the page shows decisions of two projects
- **THEN** the overview heading reads "Overview by project"

### Requirement: Decision record
Opening a decision SHALL show its title, status, date, who decided and who approved, its project and the id the `dmem` commands accept, then context, decision and why, consequences, and alternatives considered, followed by its topics, links and history. A decision named in the links or the history SHALL be shown by its title and open when picked. A field the decision does not have SHALL be left out.

#### Scenario: Superseded decision
- **WHEN** a decision that another one superseded is opened
- **THEN** its status reads superseded, the record names the decision that replaced it, and that name opens it

### Requirement: Related decisions
The record SHALL show up to nine related decisions linked through the topics they share with the open decision or through similar wording, with the shared topics in between. Picking a shared topic SHALL filter the list. Picking a related decision SHALL open it.

#### Scenario: Shared topic
- **WHEN** two decisions of one project share the topic `area-a/item-a` and one is opened
- **THEN** the other appears among its related decisions, linked through that topic

### Requirement: Edit from the page
Any editable field of a decision SHALL be changeable from its record. The change SHALL be checked and stored exactly as `dmem edit` would, and kept in the history. A refused change SHALL leave the decision unchanged and show the same message the command prints.

#### Scenario: Edit a field
- **WHEN** the context of a decision is changed on the page and saved
- **THEN** the record shows the new context, the history lists the earlier one, and `dmem show ID --history` agrees

#### Scenario: Over the limit
- **WHEN** a title of 81 characters is saved
- **THEN** the title is unchanged and the page shows the length limit message

### Requirement: Lifecycle actions from the page
A decision SHALL be deprecable with an optional note, retractable, and linkable as superseding, depending on or reaffirming another decision of the same project. An unreviewed decision SHALL be confirmable. Each action SHALL have the same effect as its `dmem` command. Who decided and who approved SHALL be shown as recorded and SHALL NOT be changeable from the page.

#### Scenario: Supersede from the page
- **WHEN** decision 9Q2M is marked on the page as superseding 7F3K of the same project
- **THEN** 7F3K is superseded, as after `dmem link 9Q2M --supersedes 7F3K`

#### Scenario: Supersede across projects refused
- **WHEN** a decision of alpha is marked as superseding a decision of beta
- **THEN** nothing changes, and the page says links stay within one project

### Requirement: Retract after the page's own dialog
Before retracting, the page SHALL ask in its own dialog, never the browser's confirmation box. The dialog SHALL name the decision, say that a retracted decision cannot be put back into effect, and keep it by default.

#### Scenario: Retract dismissed
- **WHEN** retract is chosen on a record and the dialog is answered with its default choice
- **THEN** the decision is unchanged

### Requirement: Changes made elsewhere
A change from the page SHALL name the version of the decision it was made on. When the decision changed after that version, for example through a `dmem` command or an agent, the change SHALL be refused, the decision left as it is, and the page SHALL show the current record.

#### Scenario: Edited from the command line meanwhile
- **WHEN** a record is open on the page, its why is changed with `dmem edit`, and the page then saves a new why
- **THEN** the page's change is refused, the why from `dmem edit` stays, and the page shows it with a message

### Requirement: Decision versions
A version SHALL be opaque, SHALL be read together with the card it belongs to from one state of the database, SHALL change with every event that changes the decision, including a confirmation that supersedes it, and SHALL never repeat after a restore.

#### Scenario: Replacement confirmed meanwhile
- **WHEN** a record is open on the page, and an unreviewed decision that supersedes it is then confirmed
- **THEN** a change to the open record is refused, and the page shows it as superseded

#### Scenario: Restored and edited meanwhile
- **WHEN** a record was changed on the page, the database was then restored from an earlier backup, and the record was edited again with `dmem edit`
- **THEN** a change made on the page's copy is refused

### Requirement: Views
The page SHALL offer three views, named in its navigation: "Decisions" (every decision, the filters and the concern overview), "To review" (the unreviewed decisions that are not retracted, with how many wait shown in the navigation) and "Clean up" (the decisions no longer in effect, which can also be limited to those decided before a date). Each view SHALL say in one line what it holds and what to do there.

#### Scenario: Waiting for review
- **WHEN** two decisions were stored as unreviewed and one of them is retracted
- **THEN** "To review" lists the other one, and the navigation shows 1 next to it

### Requirement: Acting on a selection
"To review" and "Clean up" SHALL let decisions be selected, with a choice to select every decision shown, and SHALL act only on selected decisions that the list still shows. A decision the filters hide SHALL NOT stay open in the record.

#### Scenario: Selection outside the filters
- **WHEN** two decisions are selected in "Clean up" and a filter then hides one of them
- **THEN** an action on the selection affects only the one still listed

#### Scenario: Open record filtered out
- **WHEN** a record is open and a filter then leaves no decision listed
- **THEN** no record and none of its actions are shown

### Requirement: Review from the page
A selected set of unreviewed decisions SHALL be confirmable or retractable in one action, each change made on the version the page showed, with the same effect as `dmem confirm` or `dmem retract`. The page SHALL report how many changed and name each one that did not, with why.

#### Scenario: Confirm what was checked
- **WHEN** two unreviewed decisions are selected in "To review" and confirmed
- **THEN** both are confirmed, as after `dmem confirm`, and "To review" no longer lists them

### Requirement: Empty views say why
When "To review" or "Clean up" is empty because no decision at all is unreviewed, or none is out of effect, the page SHALL say so with the number of decisions and what would make one appear, rather than suggest clearing filters.

#### Scenario: Everything in effect
- **WHEN** every decision is accepted and "Clean up" is opened
- **THEN** the page says that all of them are still in effect and that replaced, deprecated or retracted decisions show up there

### Requirement: Delete permanently from the page
A decision SHALL be deletable permanently from its record, and several from a selection in "Clean up". The page SHALL first ask in a dialog that names every chosen decision with its project and status (in a list that scrolls), says which are still in effect, and says that the backup taken first, and any older backup or export, may still hold them. Keeping them SHALL be the default.

#### Scenario: Delete retracted decisions
- **WHEN** two retracted decisions of different projects are selected in "Clean up" and deleted permanently
- **THEN** neither can be found with `dmem show`, one backup folder was added, and the page names it as holding a copy (not as the only one)

### Requirement: Deletion is all or nothing
The page SHALL remove the chosen decisions as `dmem prune ID… --apply` does (curation), with one backup taken first for the whole choice, and SHALL name that backup. Every chosen decision, of every project, SHALL be removed in one transaction: when any of them changed after the page showed it, or cannot be removed, nothing SHALL be deleted.

#### Scenario: Changed meanwhile
- **WHEN** a decision is chosen for deletion on the page and edited with `dmem edit` before the deletion is confirmed
- **THEN** nothing is deleted, and the page says one of them changed and shows the current list

#### Scenario: Replacement without what it replaced
- **WHEN** a decision that superseded a kept decision is deleted alone
- **THEN** nothing is deleted, and the page says to delete both or neither
