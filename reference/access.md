# Access: who a row of a company workspace is for

Read this for what not every colleague may read (« Sensitive », below, says what that is), when a write widens Access, or when someone asks who can read a row. The common case is in `writes.md`. A workspace of the personal pack has one member and no Access field: nothing here applies to it.

Access says who a row is for, and is a mark: Notion hides the row from the others only on a Business or Enterprise plan, once the admin has closed the databases to them, which no session can tell. So a reply says « marked private », never that only one person can read it. The level is read from who is in Access; no other field holds or copies it.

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
- The default has two limits the guard holds. An agent writes at most at the Highest level its Agents registry row gives (private, shared or internal): a row above it is refused with « agent <id> writes at most at the <level> level; this row would be <level> ». An agent the start-up text names that has no registry row writes private only, Access holding the person writing and no one else. A folder for which it names none is its person's, and the default holds whole. In the first two cases write at the level allowed, say so in the reply, and leave the widening to a person; do not retry wider. A binding that names no company group gives no group to write: the same, until `/abrain:connect` records it.
- A task copies its project's Access. An entity row is internal, narrower only for a Sensitive or personal matter, or a deal (below).
- A Sources row follows what cites it: the company group by default; when a citing row is narrower because it is Sensitive, personal or restricted by a client, the Sources row takes that narrower audience and keeps the Sensitive mark. The row of a Claude conversation is the person writing alone.
- A wiki page is read by everyone who reads its wiki, the company wiki by every member; an older page nested in an entity page inherits that page's sharing. Before writing something narrower than its parent, say so: a nested page cannot be restricted through the connector, so a person restricts it in the app first.
- What an entity's compiled truth and its timeline rows say is seen by whoever sees them: a fact narrower than the entity's Access goes on a narrower entity, or stays off the page (« Sensitive », below).
- An open row, any row outside the Confidential register, never points to a register row: its readers would see that a confidential record exists. A session never writes its Confidential meeting, Confidential report or Confidential source (what a row already holds stays as the import restored it), and a new link lives on the register's side, the register row naming the open row in its text. The guard refuses a session's write that names one of those relations; it does not see a mention in a row's text, so that is the writer's check.

## Sensitive

Each row of People, Organizations and the record databases carries Sensitive: `None` unless one of these applies.

- HR and pay, Health, Personal data, Money and legal: the author alone (private).
- **Money and legal** takes in what a client is charged (a price, a rate, an estimate, an invoice), what a deal is worth, a margin, and the company's own finances (its cash, its results, its debts). A public price and an ordinary running cost (a tool, hosting) are `None`. A decision that sets a client's price holds it: its row is then the narrow one, and no deal is made for it.
- Client confidence, only when the client restricts the matter: the project's people, never wider; the author alone when there is no project.
- What someone thinks of a client or a person is for its author alone unless they say otherwise, and stays off every page more people read.
- A row about an employee's pay or performance is written from the workspace owner's session only.

**The row that holds the matter is narrowed, and nothing else.** What the same meeting or mail also brought stays on open rows, which leave the figure out. So does every page more people read than that row, the client's among them: its compiled truth does not give it, and the row's `Compiled?` is ticked all the same, or a later session would carry it there.

Projects, Deals and Concepts have no such property. What a Sensitive source says never goes on the page of a project or a concept, but on a narrower record. A Deals row says what the sale is worth: its Access is the author alone, or the people of the sale a person names, never the company group.

A Sensitive row never holds the company group. Widening one, or clearing or lowering its mark, brings the guard's question, which the person present answers. So does a row that cites a Sensitive record this session read, when the row's readers cannot all open that record.

## What the owner sees

The workspace owner sees every row of a company workspace, private ones included. Say so plainly when someone asks who can read a row, with what the mark alone does (above).

## What the guard does not see

The guard checks what this session sends to Notion, in either workspace. A Notion Custom Agent, started with `notion-spawn-session`, given a task with `notion-send-message-to-session`, or set up in the app, writes with its own permissions inside Notion, and its writes do not pass the guard: nothing refuses a compiled truth over 2,048 bytes or an edited timeline row it makes. Say so when a Custom Agent is asked to write to the brain.
