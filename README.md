<h1><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/abrain-wordmark-dark.svg"><img src="docs/images/abrain-wordmark.svg" alt="abrain" height="52"></picture></h1>

**A shared brain for your company and its Claude Code agents, kept in Notion.** Each client, project and person gets one page that says what is true now, with the decisions and the evidence behind it. Claude Code starts every session knowing where to look, and records what you decide while you work.

abrain is a Claude Code plugin, MIT-licensed. There is nothing to host and no second database: the knowledge stays in your Notion, where your team reads and edits it. It follows the model of [GBrain](https://github.com/garrytan/gbrain).

**Once it is installed and a workspace is connected:**

- **Every session starts with a map.** Claude knows where a project's current state, its decisions, its changing values and its how-tos are kept, before you type anything.
- **A decision you mention to Claude Code gets recorded.** Claude is told to write down what was decided, how far it holds, why, and where it came from, without waiting to be asked.
- **Answers carry their sources.** Claude is told to link the Notion pages it used, to say what it did not find, and to say when two pages disagree.
- **Bad writes stop before they reach Notion.** A guard refuses to edit past evidence, to record a decision without its reason, or to write a password that is named as one.

**Is it for you?** Yes, if you use Claude Code and Notion, alone or in a team, and you are tired of explaining the same context in every session. It also runs in Codex; the Claude app loads its skills without its guard ([where abrain runs](docs/hosts.md)). Not yet, if you work on Windows or Linux, or if you want your existing Notion pages sorted for you: abrain builds a new structure beside them and imports nothing.

## Install

**For a team, read this first.** On Notion's Free or Plus plan, nothing recorded here can be hidden from a colleague who can open the databases, whatever a row says. Business or Enterprise can hide a row, once an admin has done [step 4](docs/workspace.md#hide-the-private-rows).

**Requirements:** macOS, python3 3.9 or later (type `python3 --version` in a terminal: a Mac without it offers to install it), Claude Code 2.1.328 or later, and a Notion workspace where you can create pages. [Notion's MCP server works on every plan](https://developers.notion.com/guides/mcp/get-started-with-mcp#faqs), with [limits below Business](#limits).

**What it costs.** abrain is free. Claude Code needs [a paid Claude plan](https://code.claude.com/docs/en/setup). A first company build took 9 minutes here. It leaves [a list of steps by hand](docs/install.md#what-the-build-leaves-to-you), most of which can wait; nobody has timed them.

**1. Connect Notion to Claude Code**, if it is not connected yet. In a terminal:

```bash
claude mcp add --transport http --scope user notion https://mcp.notion.com/mcp
```

Then type `/mcp` in Claude Code and sign in to Notion.

**2. Install the plugin.** In Claude Code:

```text
/plugin marketplace add alexbouchez/abrain
/plugin install abrain@alexbouchez
```

**3. Build the workspace.** One person does this, once. In Notion, create three empty pages, "Hubs", "Data foundation" and "Agents". For a team, also [create a group](https://www.notion.com/help/create-and-manage-groups) with everyone in it, and choose where the pages go: on Business or Enterprise, in a closed teamspace [without your colleagues](docs/workspace.md#hide-the-private-rows); on Free or Plus, where the group can open them. Then preview the build, on one line, with your own words in place of each `<...>`, brackets included:

```text
/abrain:build-workspace --pack company --connection notion --parent <Data foundation link> --container "Hubs=<link>" --container "Agents=<link>" --company-group "<group name>" --perimeter "<your company>: clients, projects, sales and how we work" --dry-run
```

The preview lists every database and view, and most of what will be left for you to do by hand. Nothing is created. Type the same line without `--dry-run` to build it. For a workspace that is yours alone, use `--pack personal` and leave out the group.

**4. For a team, hide the private rows**, before any colleague connects. On Business or Enterprise, an admin follows [the steps](docs/workspace.md#hide-the-private-rows) in the Notion app. Until then, whoever can open a database reads all its rows, private ones included. On Free or Plus, that is how it stays. On every plan, restrict [the Inbox](docs/feed-the-inbox.md#set-the-rights-first) before anyone drops a text in it.

**5. Connect this machine.** Each person does this, on each Mac:

```text
/abrain:connect
```

It reads the workspace's settings page and writes a small local file with the ids Claude needs. It ends with a line to run once in a terminal, so that Claude can also search by meaning, as you. That line can wait: without it, Claude searches through your Notion connection.

**6. Start a new session and tell it something**, such as "We decided to close the studio from 3 to 14 August." Then ask for it in another session. A new workspace is empty, and learns only what is said to Claude Code or [left in its Inbox](docs/feed-the-inbox.md).

Your colleagues only do steps 1, 2 and 5. Optional, in the folder of one client or project: `/abrain:setup --entity "<project name>"` ties the folder to its page. The full walk-through is in [docs/install.md](docs/install.md).

## What this looks like

Harbor Studio is an invented web agency that ships with abrain's test data. One of its projects is a booking site for a clinic. You are about to answer the client.

**You ask:**

> "What is the cancellation rule on the Tidewater booking site, and why?"

**A search gives you pages.** Something like:

```text
1. How it works                    "...A cancellation is free until 24 hours before."
2. Free cancellation until 24 hours before
3. Free cancellation until 12 hours before
4. Tidewater booking site: cancellation call    "...free until 12 hours before..."
5. Tidewater booking site          "Booking site for Tidewater Clinic. Reminder by..."
```

The rule is in there, twice, with two different values. The first result is the wrong one.

**With abrain, Claude is told how those pages relate, so it can answer:**

```text
Cancellation is free until 12 hours before the appointment.

It was 24 hours until 22 November 2026. Nadia Okoye, the clinic's practice
manager, changed it on a call that day because the slots stayed empty.

Sources: Tidewater booking site (project page) · Free cancellation until
12 hours before (fact) · Tidewater booking site: cancellation call (meeting)

One page is out of date: the wiki page "How it works" still says 24 hours.
Shall I correct it?
```

Nothing clever happened. The old value is a fact marked `Superseded`, and the new one points to it, with its date. The call it came from gives the reason. The project page says what holds today. And Claude is told to name a stale page with its link and offer to correct it.

*Both blocks are illustrations on invented data, written from the plugin's own instructions. They are not a recorded session.*

## A day with it

You keep working as usual. In the middle of something else, you say:

> "Nadia just called. On the booking site, reminders for under-16s go to the parent's number: many of them don't have a phone."

You did not ask for a record. Here is what Claude is told to write:

| Where in Notion | What |
|---|---|
| **Meetings** | The call with Nadia Okoye, from your account of it |
| **Sources** | This conversation: a short summary of what you said, marked private to you |
| **Decisions** | "Reminders for under-16s go to the parent's number", `Accepted`, decided by Nadia Okoye, linked to the project, to the call and to this conversation. **Scope:** this entity. **Why:** many under-16s have no phone, with your words quoted: the whole company can read them |
| **Tidewater booking site** | Its *compiled truth*, the short text that says where the project stands, rewritten whole to include the new rule, linked to the decision |
| **Wiki, "How it works"** | The sentence about reminders, corrected |

Its reply then links every page it wrote. Next week, a colleague asks how reminders work and gets the rule, its reason and the call. A row marked private is hidden from them only after [step 4](#install), and never on Free or Plus.

**Other things you might say:**

| You say | What Claude is told to do |
|---|---|
| "Marlow can pay at 45 days, for this invoice only." | Record it with the scope *This question*, so nobody reads it as a rule later. |
| "We'll skip the deposit for Marlow." | Ask one short question first: this time, or each time for them? |
| "Marlow's day rate goes to 760 EUR in January." | Record it once, marked private to you: what a client is charged is [*Money and legal*](docs/workspace.md#what-is-private). The present rate stays in force until 31 December. |
| "Our booking tool's subscription is now 24 EUR a month." | Record it once, for the whole company, and mark the old value superseded, not erased. Then find the wiki pages that still state it, and link the new row in its place. |
| "Write me the launch plan." | Keep it in Documents, linked to the project, as `To validate`, and ask you once whether you agree to it. |
| "Put the training first, it reads better." | Change the document. A choice for the work at hand is not recorded as a decision. |
| "From now on, show me the total before you write to a client." | Propose the exact sentence for the agent's own instructions, and write it there after your yes. |
| "I have a feeling Marlow will drop the loyalty app." | Keep it as a hunch, with its weight, never as evidence, and marked private to you, as what someone thinks of a client is. |
| "Do we bill travel to Tidewater Clinic?" | Tell you travel was not billed *to another client*, say that this was a one-off, and ask what holds here. |
| "Remember in Notion that I like short answers." | You named Notion, so save it to [your own Notion memory](https://www.notion.com/help/view-your-notion-agent-memories), which is private to you. |

## How the workspace is shaped

An **entity** is a named thing your work is about: a client, a project, a person. One entity is one page. What happened, what was decided and what was believed are rows linked to that page.

```mermaid
flowchart TB
    subgraph hubs["Hubs: what people read every day"]
        entity["Entity pages<br/>Projects, People, Organizations, Deals, Concepts<br/><b>compiled truth</b>: where it stands today"]
        documents["Documents<br/>plans, estimates, reports, with their state"]
        daily["Tasks, Meetings, Content, Inbox"]
    end
    subgraph foundation["Data foundation: the evidence behind them"]
        sources["Sources<br/>mails, files, conversations"]
        decisions["Decisions<br/>scope and why"]
        facts["Facts & Beliefs<br/>values, takes, bets, hunches"]
        timeline["Timeline / Evidence<br/>what else happened, never edited"]
    end
    wiki["Wikis<br/>how things are done"]
    subgraph agents["Agents"]
        registry["Agents registry<br/>what each agent may write"]
    end
    daily -->|"a meeting"| decisions
    sources --> decisions
    sources --> facts
    sources --> timeline
    decisions -->|"rewrites"| entity
    facts --> entity
    timeline --> entity
    documents --> entity
    entity -->|"what lasts"| wiki
```

- **Compiled truth** is short on purpose: under 2,048 bytes, about one screen. It is rewritten when something changes, never added to.
- **Decisions** carry a scope (this question, this entity, the whole company), a reason, their source, and an end when they have one. One client's exception does not become everyone's rule.
- **One thing, one row.** A decision is not repeated on the timeline or as a fact. The page links to it.
- **The timeline** holds what else happened, and only grows. A wrong row stays, and a new row corrects it.
- **Documents** hold what the work makes, each with its state: draft, to validate, validated, sent.
- **Facts & Beliefs** keep what can change, such as what a tool costs, and what someone thinks, with how strongly they hold it.

Every database, wiki and access level: [docs/workspace.md](docs/workspace.md).

## The loop

```text
you type → pointer  → look up → answer  → ingest   → guard     → end check
           (it has    (page,    (with     (what      (each       (counts,
           a page)    then      links)    changed)   write is    old values)
                      proof)                         checked)
```

- **Pointer.** When your message names a known entity, a local hook adds one line with its link. No call to Notion.
- **Look up.** Before the work, one message brings the page and everything in force on it. Beyond that, Claude chooses how to search: abrain gives it the map and two search tools: one matches words, one matches meaning.
- **Ingest.** A lasting change gets one row, in the place it belongs to, then the compiled truth links to it.
- **Guard.** A hook checks each Notion write before it leaves your Mac.
- **End check.** Before the turn ends, a script on your Mac checks that a number announcing a list is the number of rows listed, and looks for the search a replaced value calls for. It calls no model. A [second look](docs/how-it-works.md#the-second-look) at the reply by another model exists too; it is off unless you turn it on.

The detail, with what is code and what is instruction: [docs/how-it-works.md](docs/how-it-works.md).

## Skills

Claude uses three on its own. You can also type the first two.

| Skill | What it does |
|---|---|
| `ingest` | Records what changed: decision, fact, event, document, compiled truth, wiki. `/abrain:ingest` goes through a whole session. |
| `remember` | Saves a personal note to your own Notion memory. |
| `agent-wiki` | Tells Matt Pocock's `chief-of-staff` skill, if you use it, to keep its wiki in this workspace. |

You type the others:

| Command | Who | What it does |
|---|---|---|
| `/abrain:build-workspace` | admin, once | Builds the databases, relations, views, page templates and settings page. Run again, it adds what is missing and removes nothing. |
| `/abrain:connect` | everyone, per Mac | Links this machine to the workspace. Writes nothing in Notion. |
| `/abrain:setup` | whoever starts an agent | Ties a repository to the entities it works on, and registers it as an agent. |
| `/abrain:doctor` | anyone | Checks the machine, the repository and the workspace, and gives the fix for each problem. Says what waits for you and which pages may be out of date. |
| `/abrain:module` | admin | Turns an optional part on or off. |
| `/abrain:add-entity-type` | admin | Shows what a new kind of entity would add. |
| `/abrain:digest`, or ask Claude for it | whoever may read the Inbox | Files what the messages and calls hold whose links, or texts, colleagues or no-code tools dropped in Notion. [Feed the inbox](docs/feed-the-inbox.md). |
| `/abrain:open` | owner | After an import made elsewhere, opens a project's private rows to its team. |

Arguments and examples: [docs/commands.md](docs/commands.md).

## The guard

Skills are instructions, and a model can miss one. The guard is code. It runs before each Notion write and [refuses the call](https://code.claude.com/docs/en/hooks#pretooluse-decision-control) with the reason and the fix, so Claude can correct itself. If the guard itself fails, [the write is blocked](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails).

| It refuses | Because |
|---|---|
| Editing a timeline row, or rewriting an accepted decision | A record that can be edited proves nothing |
| A decision with no scope or no reason | Someone would later read it as a rule for every case |
| Recording as decided what was found in a meeting or a mail | It waits for your yes |
| A timeline row or a fact with no source | Nobody could check it |
| Marking a document sent before you agreed to its text | Nobody would have read it |
| Marking a fact superseded before its replacement exists | The current value would be lost |
| A compiled truth over 2,048 bytes, or an entity page replaced whole | The page has to stay readable at a glance |
| Moving an entity page to the Trash | Its history would go with it |
| A password or a key written beside its name, an API token, a password inside an address, a card or an account number | It does not belong in a shared page |
| A row marked sensitive, shared with the whole company | Pay, health and what a client is charged are not everyone's business |

It asks you before it accepts a decision that waited, records one for the whole company, changes a colleague's decision or records one in their name, marks a document validated, widens access to a sensitive row, or clears its mark.

It checks shapes, not meaning. It knows the usual ways of writing a password, [not all of them](docs/guard.md#in-any-text), and cannot tell a doubt from a fact or see that a row should have been marked sensitive.

A real refusal, on invented data:

```text
abrain guard refused this write: the row 'Tidewater booking site''s compiled truth
would hold 2999 bytes of text, over its 2048: cut at least 951 bytes. It says where
the entity stands today in plain Markdown, one screen at most, and the detail goes to
its wiki page, linked from it. Aim at 1700: detail goes, an exception or a condition
stays. Rewrite it as one section: [...]
```

If it gets in your way, [`ABRAIN_GUARD=off`](docs/troubleshooting.md#switches) turns it off: each line above is then only an instruction, which Claude can miss. Every rule, and what the guard cannot see: [docs/guard.md](docs/guard.md).

## Company and personal

A **pack** is a file that declares a workspace's shape. Two come with the plugin.

| | `company` | `personal` |
|---|---|---|
| For | A team, or a company of one | One person's own workspace |
| Entities | Projects, People, Organizations, Deals, Concepts | Dossiers, People, Organizations |
| Who sees a row | Private, shared or internal, on each row. Notion hides a private one only on Business or Enterprise, once an admin has done [every step](docs/workspace.md#hide-the-private-rows), colleagues out of the teamspace included | One member, so no access levels |
| Wikis | Main wiki, Delivery & Clients, Direction, HR & Legal, Brain manual | Main wiki, Brain manual |
| [Modules](docs/workspace.md#modules) | `crm`, `content` and `wiki`, on by default; `video` and `import`, off | `content`, on by default; `import`, off |

One Mac can be connected to both. Each workspace states in one sentence what it is for, and Claude is told to write each thing where it belongs. Nothing links one workspace to the other.

## Privacy

- **In Notion:** all the knowledge. Reads, writes and searches run with your own Notion sign-in, so Claude sees only what you can see.
- **On your Mac:** the ids of your workspace, a list of entity names, and, for the guard, the properties and short texts of the rows each session read. These session files stay in a temporary folder until you delete them. The search sign-in is kept in the macOS Keychain, never in a file.
- **To Claude:** what a session reads from Notion, as with anything Claude Code reads. If you turn the second look on, it sends part of the session to Claude again, through your own `claude` command.
- **Nowhere else.** The plugin has no server of its own, no telemetry and no analytics. Its own network calls go to Notion.

What is stored, where, and how to remove it: [docs/privacy.md](docs/privacy.md).

## Limits

- **macOS only.** The search sign-in needs the macOS Keychain. abrain is built for Claude Code; what works in Codex, Cowork and the Claude app is in [docs/hosts.md](docs/hosts.md).
- **The guard sees the Claude Code and Codex sessions that run this plugin, and nothing else.** Edits made in the Notion app, in the Claude app, by another AI tool or by a Notion Custom Agent do not pass through it.
- **Skills steer a model. They do not bind it.** Claude can miss a fact worth recording. Read what it says it wrote.
- **Nothing here is measured yet.** The repository holds an [evaluation](evals/README.md) on invented data, and no run of this version has been made. So this page gives no score, and no proof that Claude answers better with abrain.
- **It uses tokens.** Each session gets the map, about 3,200 characters plus your workspace's ids. To record something, Claude then reads 22 to 40 KB of abrain's instructions, sometimes more. No other model is called. With `ABRAIN_VERIFY=on`, each turn that touches Notion adds one call to Sonnet, the second look.
- **Your Notion plan matters.** Below Business with Notion AI, [database queries share an hourly allowance](https://developers.notion.com/guides/mcp/tools-databases-reference#query-across-data-sources) across the whole workspace, and abrain makes many. Without Notion AI, expect search by words rather than by meaning. [Private teamspaces](https://www.notion.com/help/intro-to-teamspaces), where the company pack places its HR and legal wiki, need Business or Enterprise.
- **"Private" on a row hides nothing by itself.** An admin has to keep colleagues out of the databases' teamspace, close each database, add a rule on `Access`, then look with a second account: [the steps, and what was tried](docs/workspace.md#hide-the-private-rows). Only Business or Enterprise [has what they need](https://www.notion.com/help/sharing-and-permissions). On Free or Plus, everyone who can open a database reads all its rows, whatever their `Access` says.

## Troubleshooting

Start with:

```text
/abrain:doctor
```

It compares this machine, this repository and the live workspace with what the pack expects, and lists each difference with its fix. It writes nothing in Notion.

**Say to Claude:** *"Why did the guard refuse that write?"* or *"Run through what you recorded in this session, with links."*

Common problems and every switch: [docs/troubleshooting.md](docs/troubleshooting.md).

## Docs

- [Install](docs/install.md): the full setup, for one person or a team, and how to update or remove it
- [How it works](docs/how-it-works.md): the words, the session from start to end, search, ingest
- [The workspace](docs/workspace.md): databases, wikis, modules, access levels
- [Feed the inbox](docs/feed-the-inbox.md): bring in Slack, calls and mail without Claude Code
- [Commands](docs/commands.md): each command with its arguments
- [The guard](docs/guard.md): every refusal, and what it does not cover
- [Privacy](docs/privacy.md): what is stored, and where
- [Troubleshooting](docs/troubleshooting.md): symptoms, fixes, switches
- [Sources in GBrain](docs/gbrain.md): where each rule comes from
- [Evaluation](evals/README.md): how a run is made and graded

## Contributing

Issues and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) says how to run the plugin from a clone and test it; the tests need Python's standard library and nothing else. To report a security problem, see [SECURITY.md](SECURITY.md).

## License and credit

[MIT](LICENSE). Maintained by Alexandre Bouchez.

abrain is built on the model of [GBrain](https://github.com/garrytan/gbrain) by Garry Tan.

- **Taken from it:** the ideas and the words. A page with a compiled truth that is rewritten and a timeline that is only added to. Facts, takes, bets and hunches, each with a weight. Looking in the brain first. A pointer when a message names a known entity. The names `ingest` and `doctor`. The plugin's files link to the GBrain pages they follow.
- **Not taken:** the code, the server and the database. abrain does not need GBrain installed. Storage, search and access rights are Notion's. Recording without being asked, and the register of decisions with their scope, are [abrain's own](docs/gbrain.md#what-is-abrains-own).
