<h1><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/abrain-wordmark-dark.svg"><img src="docs/images/abrain-wordmark.svg" alt="abrain" height="52"></picture></h1>

**Turn a Notion workspace into the shared brain of your company and its Claude Code agents.** Each client, project and person gets one page that says what is true now, with the decisions and the evidence behind it. Claude Code starts every session knowing where to look, and records what you decide while you work.

abrain is a Claude Code plugin, MIT-licensed. There is nothing to host and no second database: the knowledge stays in your Notion, where your team reads and edits it. It follows the model of [GBrain](https://github.com/garrytan/gbrain).

**Once it is installed and a workspace is connected:**

- **Every session starts with a map.** Claude knows where a project's current state, its decisions, its changing values and its how-tos are kept, before you type anything.
- **A decision said in passing gets recorded.** Claude is told to write down what was decided, how far it holds, why, and where it came from, without waiting to be asked.
- **Answers carry their sources.** Claude is told to link the Notion pages it used, to say what it did not find, and to say when two pages disagree.
- **Bad writes stop before they reach Notion.** A guard refuses to edit past evidence, to record a decision without its reason, or to write what looks like a password into a page.

**Is it for you?** Yes, if you use Claude Code and Notion, alone or in a team, and you are tired of explaining the same context in every session. It also runs in Codex; the Claude app loads its skills without its guard ([where abrain runs](docs/hosts.md)). Not yet, if you work on Windows or Linux, or if you want your existing Notion pages sorted for you: abrain builds a new structure beside them and imports nothing.

## Install

**Requirements:** macOS, python3 3.9 or later, Claude Code 2.1.328 or later, and a Notion workspace where you can create pages. [Notion's MCP server works on every plan](https://developers.notion.com/guides/mcp/get-started-with-mcp#faqs), with [limits below Business](#limits).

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

**3. Build the workspace.** One person does this, once. In Notion, create three empty pages, "Hubs", "Data foundation" and "Agents". For a team, also [create a group](https://www.notion.com/help/create-and-manage-groups) with everyone in it. Then preview the build:

```text
/abrain:build-workspace --pack company --connection notion --parent <Data foundation link> --container "Hubs=<link>" --container "Agents=<link>" --company-group "<group name>" --perimeter "Harbor Studio: clients, projects, sales and how we work" --dry-run
```

The preview lists every database and view, and what will be left for you to do by hand. Nothing is created. Type the same line without `--dry-run` to build it. For a workspace that is yours alone, use `--pack personal` and leave out the group.

**4. Connect this machine.** Each person does this, on each Mac:

```text
/abrain:connect
```

It reads the workspace's settings page, writes a small local file with the ids Claude needs, and ends with a sign-in line. Run that line once in a terminal: Notion asks for your consent, and searches then run as you.

**5. Start a new session and ask something.** Your colleagues only do steps 1, 2 and 4.

> [!NOTE]
> The build does not finish everything. Notion's MCP tools cannot turn a page into a wiki, lock a database or set some view filters, so the build ends with a numbered list of clicks for you to make in the Notion app. [What the build leaves to you](docs/install.md#what-the-build-leaves-to-you).

Optional, in a repository that serves one client or project: `/abrain:setup --entity "<project name>"` ties the repository to its page. The full walk-through is in [docs/install.md](docs/install.md).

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

Sources: Tidewater booking site (project page) · timeline row of
22-11-2026 · Tidewater booking site: cancellation call (meeting)

One page is out of date: the wiki page "How it works" still says 24 hours.
Shall I correct it?
```

Nothing clever happened. The old value is a row marked `Superseded`, and the new one points to it. The change is a dated timeline row, linked to the call it came from. The project page says what holds today. And Claude is told to name a stale page with its link and offer to correct it.

*Both blocks are illustrations on invented data, written from the plugin's own instructions. They are not a recorded session.*

## A day with it

You keep working as usual. In the middle of something else, you say:

> "Nadia just called. On the booking site, reminders for under-16s go to the parent's number: many of them don't have a phone."

You did not ask for a record. Here is what Claude is told to write:

| Where in Notion | What |
|---|---|
| **Meetings** | The call with Nadia Okoye, from your account of it |
| **Timeline / Evidence** | "Reminders for under-16s: patient → parent's number", dated, linked to the project, to the call and to this conversation |
| **Decisions** | The decision, `Accepted`, decided by Nadia Okoye. **Scope:** this entity. **Why:** many under-16s have no phone |
| **Tidewater booking site** | Its *compiled truth*, the short text that says where the project stands, rewritten whole to include the new rule |
| **Wiki, "How it works"** | The sentence about reminders, corrected |

Its reply then links every page it wrote. Next week, a colleague asks how reminders work and gets the rule, its reason and the call.

**Other things you might say:**

| You say | What Claude is told to do |
|---|---|
| "Marlow can pay at 45 days, for this invoice only." | Record it with the scope *This question*, so nobody reads it as a rule later. |
| "We'll skip the deposit for Marlow." | Ask one short question first: this time, for this entity, or as a rule? |
| "Our day rate goes to 760 EUR in January." | Add the new value and mark the old one superseded, not erased. Then find wiki pages that still state the old rate. |
| "I have a feeling Marlow will drop the loyalty app." | Keep it as a hunch, with its weight, never as evidence. |
| "Do we bill travel to Tidewater Clinic?" | Tell you travel was not billed *to another client*, say that this was a one-off, and ask what holds here. |
| "Remember in Notion that I like short answers." | Save it to [your own Notion memory](https://www.notion.com/help/view-your-notion-agent-memories), which is private to you. |

## How the workspace is shaped

An **entity** is a named thing your work is about: a client, a project, a person. One entity is one page. What happened, what was decided and what was believed are rows linked to that page.

```mermaid
flowchart TB
    subgraph hubs["Hubs: what people read every day"]
        entity["Entity pages<br/>Projects, People, Organizations, Deals, Concepts<br/><b>compiled truth</b>: where it stands today"]
        daily["Tasks, Meetings, Content, Inbox"]
    end
    subgraph foundation["Data foundation: the evidence behind them"]
        sources["Sources<br/>mails, files, conversations"]
        timeline["Timeline / Evidence<br/>what happened, never edited"]
        decisions["Decisions<br/>scope and why"]
        facts["Facts & Beliefs<br/>values, takes, bets, hunches"]
    end
    wiki["Wikis<br/>how things are done"]
    subgraph agents["Agents"]
        memory["Agent Memory<br/>lessons, active once a person says yes"]
        registry["Agents registry<br/>what each agent may write"]
    end
    daily -->|"a meeting"| timeline
    sources --> timeline
    timeline --> decisions
    timeline --> facts
    timeline -->|"rewrites"| entity
    decisions --> entity
    facts --> entity
    entity -->|"what lasts"| wiki
```

- **Compiled truth** is short on purpose: under 2,048 bytes, about one screen. It is rewritten when something changes, never added to.
- **The timeline** only grows. A wrong row stays, and a new row corrects it.
- **Decisions** carry a scope (this question, this entity, the whole company) and a reason. One client's exception does not become everyone's rule.
- **Facts & Beliefs** keep what can change, such as a price, and what someone thinks, with how strongly they hold it.

Every database, wiki and access level: [docs/workspace.md](docs/workspace.md).

## The loop

```text
you type → pointer  → look up → answer  → ingest   → guard     → end check
           (it has    (page,    (with     (what      (each       (counts,
           a page)    then      links)    changed)   write is    old values)
                      proof)                         checked)
```

- **Pointer.** When your message names a known entity, a local hook adds one line with its link. No call to Notion.
- **Look up.** Claude chooses how to search. abrain gives it the map and two search tools: one matches words, one matches meaning.
- **Ingest.** A lasting change goes to the timeline first, then to decisions and facts, then to the compiled truth.
- **Guard.** A hook checks each Notion write before it leaves your Mac.
- **End check.** Before the turn ends, a script on your Mac compares the numbers the reply gives with the rows it links, and looks for the search a replaced value calls for. It calls no model. A [second look](docs/how-it-works.md#the-second-look) at the reply by another model exists too; it is off unless you turn it on.

The detail, with what is code and what is instruction: [docs/how-it-works.md](docs/how-it-works.md).

## Skills

Claude uses three on its own. You can also type the first two.

| Skill | What it does |
|---|---|
| `ingest` | Records what changed: evidence, decision, fact, compiled truth, wiki. `/abrain:ingest` goes through a whole session. |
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
| `/abrain:digest` | whoever may read the Inbox | Files what the messages and calls hold whose links, or texts, colleagues or no-code tools dropped in Notion. [Feed the inbox](docs/feed-the-inbox.md). |
| `/abrain:open` | owner | After an import made elsewhere, opens a project's private rows to its team. |

Arguments and examples: [docs/commands.md](docs/commands.md).

## The guard

Skills are instructions, and a model can miss one. The guard is code. It runs before each Notion write and [refuses the call](https://code.claude.com/docs/en/hooks#pretooluse-decision-control) with the reason and the fix, so Claude can correct itself. If the guard itself fails, [the write is blocked](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails).

| It refuses | Because |
|---|---|
| Editing a timeline row, or rewriting an accepted decision | A record that can be edited proves nothing |
| A decision with no scope or no reason | Someone would later read it as a rule for every case |
| Recording as decided what was found in a meeting or a mail | It waits for your yes |
| "Maybe" or "I think" in a timeline row | A doubt is a hunch, not evidence |
| A timeline row with no source | Nobody could check it |
| Marking a fact superseded before its replacement exists | The current value would be lost |
| A compiled truth over 2,048 bytes, or an entity page replaced whole | The page has to stay readable at a glance |
| Moving an entity page to the Trash | Its history would go with it |
| Text shaped like a password, an API token, a card or an account number | It does not belong in a shared page |
| A sensitive row shared with the whole company | Pay and health are not everyone's business |

It asks you before it accepts a decision that waited, records one for the whole company, widens access to a sensitive row, or clears its mark.

A real refusal, on invented data:

```text
abrain guard refused this write: the row 'Tidewater booking site''s compiled truth
would hold 2999 bytes of text, over its 2048: it says where the entity stands today
in plain Markdown, one screen at most, and the detail goes to its wiki page, linked
from it. Rewrite it shorter, as one section: [...]
```

If it gets in your way, [`ABRAIN_GUARD=off`](docs/troubleshooting.md#switches) turns it off and leaves the skills. Every rule, and what the guard cannot see: [docs/guard.md](docs/guard.md).

## Company and personal

A **pack** is a file that declares a workspace's shape. Two come with the plugin.

| | `company` | `personal` |
|---|---|---|
| For | A team, or a company of one | One person's own workspace |
| Entities | Projects, People, Organizations, Deals, Concepts | Dossiers, People, Organizations |
| Who sees a row | Private, shared or internal, on each row, once you have set [Notion's page rules](docs/workspace.md#who-sees-a-row). They need Business or Enterprise | One member, so no access levels |
| Wikis | Main wiki, Delivery & Clients, Direction, HR & Legal, Brain manual | Main wiki, Brain manual |
| Modules | `crm`, `content` and `wiki`, on by default | `content`, on by default |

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
- **It uses tokens.** Each session gets the map, about 3,200 characters plus your workspace's ids. No other model is called. With `ABRAIN_VERIFY=on`, each turn that touches Notion adds one call to Sonnet, the second look.
- **Your Notion plan matters.** Below Business with Notion AI, [database queries share an hourly allowance](https://developers.notion.com/guides/mcp/tools-databases-reference#query-across-data-sources) across the whole workspace, and abrain makes many. Without Notion AI, expect search by words rather than by meaning. [Private teamspaces](https://www.notion.com/help/intro-to-teamspaces), where the company pack places its HR and legal wiki, need Business or Enterprise.
- **"Private" on a row needs Business or Enterprise.** Only those plans have [the rules that hide one row of a database](https://www.notion.com/help/sharing-and-permissions) from people who can open the database. On Free or Plus, everyone who can open it sees all its rows, whatever their `Access` says.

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
- **Not taken:** the code, the server and the database. abrain does not need GBrain installed. Storage, search and access rights are Notion's. The scope and the reason on each decision are abrain's own.
