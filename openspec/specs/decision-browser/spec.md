# decision-browser Specification

## Purpose

Let a person browse, review and correct their decision memory in a web browser on their own machine, with the same isolation, validation and history as the `dmem` commands.

## Requirements

### Requirement: Start the browser
`dmem ui` SHALL start a local web server, print one line with the page address (JSON by default, the bare address with `--format text`), and open the address in the default browser unless `--no-open` is given. It SHALL keep running until interrupted, then exit 0. It SHALL require an initialized data home.

#### Scenario: Start and open
- **WHEN** `dmem ui` is run after `dmem init`
- **THEN** stdout has one JSON line with `url` and `view: owner`, the browser opens that address, and the page lists the decisions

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

### Requirement: Owner view
By default the page SHALL show every decision of every known project, with its project name, for the owner of the data home. Retracted decisions SHALL be hidden unless the status filter asks for them.

#### Scenario: Two projects
- **WHEN** projects alpha and beta each have decisions and `dmem ui` is run
- **THEN** the list holds the decisions of both, each tagged with its project

#### Scenario: Retracted hidden
- **WHEN** a decision is retracted
- **THEN** the list no longer shows it, and the status filter `any` shows it again

### Requirement: Agent view
`dmem ui --as-agent [PATH]` SHALL show exactly the decisions that `dmem recall --status any`, run in the project of PATH (default the current folder), would return. Items from other projects SHALL carry the same origin labels and notes as in recall. The agent view SHALL be read-only.

#### Scenario: Another project's own decisions stay hidden
- **WHEN** project alpha has a `project`-scope decision and `dmem ui --as-agent` is run in project beta
- **THEN** that decision does not appear, and alpha's shared `tech`-scope decisions appear marked as reference only

#### Scenario: Edit refused in the agent view
- **WHEN** a request to edit a decision reaches a server started with `--as-agent`
- **THEN** the response is 403 and the decision is unchanged

### Requirement: Filters
The page SHALL filter the list by search text, scope, who decided, concern, project, topic and status, combined so that a decision must pass all of them. Every tag shown on a decision SHALL apply its own filter when picked, and remove it when picked again. The page SHALL show how many decisions pass.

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
Scope SHALL be shown as "Generic" for `tech` and "Project-specific" for `project`. Who decided SHALL be shown as "User", "Agent + user" (an agent proposed, the user approved) or "Agent", and the agent's model when it is known. The record SHALL show "Approved by" as "User" or "Not needed".

#### Scenario: Agent proposal approved
- **WHEN** a decision has `decided_by: agent/model-a-1.2` and `approved_by: user`
- **THEN** its record shows decided by the agent with model-a-1.2, approved by User, and it passes the "Agent + user" filter

### Requirement: Concern overview
A concern is a topic under `concern/`, such as `concern/cost`. The page SHALL offer a table of decision counts by concern and project, counted under the current filters except concern and project. Picking a cell, a row or a column SHALL filter the list. The table and the topic index SHALL be collapsible, and the page SHALL remember that choice in the browser.

#### Scenario: Pick a cell
- **WHEN** the cell for concern Security and project beta is picked
- **THEN** the list shows only beta's decisions with the Security concern

#### Scenario: Collapsed overview remembered
- **WHEN** the overview is hidden and the page is reloaded
- **THEN** the overview stays hidden and the list is visible without scrolling past it

### Requirement: Decision record
Opening a decision SHALL show its title, status, date, who decided and who approved, then context, decision and why, consequences, and alternatives considered, followed by its topics, links and history. A field the decision does not have SHALL be left out.

#### Scenario: Superseded decision
- **WHEN** a decision that another one superseded is opened
- **THEN** its status reads superseded, the record names the decision that replaced it, and that name opens it

### Requirement: Related decisions
The record SHALL show up to nine related decisions from the same view, linked through the topics they share with the open decision or through similar wording, with the shared topics in between. Picking a shared topic SHALL filter the list. Picking a related decision SHALL open it. Relatedness SHALL never reveal a decision the view cannot show.

#### Scenario: Shared topic
- **WHEN** two decisions of one project share the topic `area-a/item-a` and one is opened
- **THEN** the other appears among its related decisions, linked through that topic

#### Scenario: Isolation in the agent view
- **WHEN** the agent view for project beta opens a decision
- **THEN** no related decision is a `project`-scope decision of another project

### Requirement: Edit from the page
In the owner view, any editable field of a decision SHALL be changeable from its record. The change SHALL be checked and stored exactly as `dmem edit` would, and kept in the history. A refused change SHALL leave the decision unchanged and show the same message the command prints.

#### Scenario: Edit a field
- **WHEN** the context of a decision is changed on the page and saved
- **THEN** the record shows the new context, the history lists the earlier one, and `dmem show ID --history` agrees

#### Scenario: Over the limit
- **WHEN** a title of 81 characters is saved
- **THEN** the title is unchanged and the page shows the length limit message

### Requirement: Lifecycle actions from the page
In the owner view, a decision SHALL be deprecable with an optional note, retractable after a confirmation, and linkable as superseding, depending on or reaffirming another decision of the same project. Each action SHALL have the same effect as its `dmem` command. Who decided and who approved SHALL be shown as recorded and SHALL NOT be changeable from the page.

#### Scenario: Supersede from the page
- **WHEN** decision 9Q2M is marked on the page as superseding 7F3K of the same project
- **THEN** 7F3K is superseded, as after `dmem link 9Q2M --supersedes 7F3K`

#### Scenario: Supersede across projects refused
- **WHEN** a decision of alpha is marked as superseding a decision of beta
- **THEN** nothing changes, and the page says links stay within one project

### Requirement: Changes made elsewhere
A change from the page SHALL name the version of the decision it was made on. When the decision changed after that version, for example through a `dmem` command or an agent, the change SHALL be refused, the decision left as it is, and the page SHALL show the current record.

#### Scenario: Edited from the command line meanwhile
- **WHEN** a record is open on the page, its why is changed with `dmem edit`, and the page then saves a new why
- **THEN** the page's change is refused, the why from `dmem edit` stays, and the page shows it with a message
