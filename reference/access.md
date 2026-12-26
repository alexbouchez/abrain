# Access: who sees a row of a company workspace

Read this when a write sets or widens Access, or when someone asks who can read a row. A workspace of the personal pack has one member and no Access field: nothing here applies to it.

Access is the one property that says who sees a row. The level is read from who is in it; no other field holds or copies it.

| Level | Access holds |
|---|---|
| private | one person |
| shared | the Notion group of one project, or a few named people |
| internal | the company group named on the settings page |
| public | nothing an agent sets: a person publishes a page to the web from the app |

## Setting Access

Access holds each person as `user://` and the id with its dashes, and a group as `space_permission_group-` and its id: the start-up text gives the person writing in that form, and the note that opened `ingest` the company group. Notion refuses any other form, and so does the guard.

Share with the company group by default: what the company knows is the company's. Narrow it only when the information is Sensitive or personal, or a client restricts it; then take the smallest audience that matter needs, so that a row is never wider than what it was written from.

- Nothing sensitive or personal: the company group, whatever the project. A matter that is Sensitive, personal or restricted by a client: the project's group or the people concerned, or the author alone when no one else is concerned (`Sensitive`, below).
- The default has two limits the guard holds. An agent writes at most at the Highest level its Agents registry row gives (private, shared or internal): a row above it is refused with « agent <id> writes at most at the <level> level; this row would be <level> ». An agent with no registry row writes private only, Access holding the person writing and no one else. In both cases write at the level allowed, say so in the reply, and leave the widening to a person; do not retry wider. A binding that names no company group gives no group to write: the same, until `/abrain:connect` records it.
- A task copies its project's Access. An entity row is internal, narrower only for a Sensitive or personal matter.
- A Sources row follows what cites it: the company group by default; when a citing row is narrower because it is Sensitive, personal or restricted by a client, the Sources row takes that narrower audience and keeps the Sensitive mark. The row of a Claude conversation is the person writing alone.
- A wiki page is read by everyone who reads its wiki, the company wiki by every member; an older page nested in an entity page inherits that page's sharing. Before writing something narrower than its parent, say so: a nested page cannot be restricted through the connector, so a person restricts it in the app first.
- What an entity's compiled truth and its timeline rows say is seen by whoever sees them: a fact narrower than the entity's Access goes on a narrower entity, or stays out.
- An open row, any row outside the Confidential register, never points to a register row: its readers would see that a confidential record exists. A session never writes its Confidential meeting, Confidential report or Confidential source (what a row already holds stays as the import restored it), and a new link lives on the register's side, the register row naming the open row in its text. The guard refuses a session's write that names one of those relations; it does not see a mention in a row's text, so that is the writer's check.

## Sensitive

Each row of People, Organizations and the record databases carries Sensitive. Projects, Deals and Concepts have no such property: what a Sensitive source says never goes on their pages, but on a narrower record. `None` unless one of these applies.

- HR and pay, Health, Personal data, Money and legal: the author alone (private).
- Client confidence, only when the client restricts the matter: the project's people, never wider; the author alone when there is no project.
- A row about an employee's pay or performance is written from the workspace owner's session only.

A Sensitive row never holds the company group. Widening one, or clearing or lowering its mark, brings the guard's question, which the person present answers. So does a row that cites a Sensitive record this session read, when the row's readers cannot all open that record.

## What the owner sees

The workspace owner sees every row of a company workspace, private ones included: private hides a row from colleagues, not from the owner. Say so plainly when someone asks who can read a row.

## What the guard does not see

The guard checks what this session sends to Notion, in either workspace. A Notion Custom Agent, started with `notion-spawn-session`, given a task with `notion-send-message-to-session`, or set up in the app, writes with its own permissions inside Notion, and its writes do not pass the guard: nothing refuses a compiled truth over 2,048 bytes or an edited timeline row it makes. Say so when a Custom Agent is asked to write to the brain.
