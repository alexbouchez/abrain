# The workspace

What `/abrain:build-workspace` makes, and what each part is for.

- [Three containers](#three-containers)
- [The entity page](#the-entity-page)
- [Databases](#databases)
- [The rows that hold evidence](#the-rows-that-hold-evidence)
- [Who wrote a page](#who-wrote-a-page)
- [How a page ages](#how-a-page-ages)
- [What is yours, what is Claude's](#what-is-yours-what-is-claudes)
- [Wikis](#wikis)
- [Modules](#modules)
- [Who sees a row](#who-sees-a-row)
- [Changing the shape](#changing-the-shape)

## Three containers

| Page | What is in it | Who opens it |
|---|---|---|
| **Hubs** | Entities, Tasks, Meetings, Content, the Inbox | Everyone, every day |
| **Data foundation** | Timeline / Evidence, Decisions, Facts & Beliefs, Sources | People checking something; agents |
| **Agents** | Agent Memory, Agents registry, the settings page | The admin |

People work in Hubs. The rest is there so that every statement in Hubs can be checked.

Tasks, Meetings and Content are records, not entities: each row links to the project, person or organization it is about.

## The entity page

One entity, one page, in this order:

1. **Properties.** Status, dates, owner, links to other entities, and `Aliases`, the other names people use for it.
2. **Compiled truth.** Where it stands today, in plain text, under 2,048 bytes. The detail goes to the wiki, and this text links to it.

Everything else is linked to it from other databases. Claude reads those rows with a query, since a fetch of the page does not return linked views.

The build makes one [page template](https://www.notion.com/help/database-templates) per entity database, such as "Project page". It holds the "Compiled truth" heading, then linked views filtered on the page: people, tasks, meetings, wiki pages, decisions, active facts, timeline. [Two things are left to you](install.md#what-the-build-leaves-to-you): its button, and making it the default. Pages that exist already are not changed.

What belongs to no entity goes to a catch-all row: "General" in Projects for a company, "Administrative" in Dossiers for a personal workspace.

## Databases

| Database | One row is | Company | Personal | Container |
|---|---|:---:|:---:|---|
| **Projects** | A project | ✓ | | Hubs |
| **Dossiers** | A matter of your own life or work | | ✓ | Hubs |
| **People** | A person | ✓ | ✓ | Hubs |
| **Organizations** | A client, a supplier, any organization | ✓ | ✓ | Hubs |
| **Deals** | A sale in progress | `crm` | | Hubs |
| **Concepts** | An offer, a tool or a term | ✓ | | Hubs |
| **Tasks** | Something to do | ✓ | ✓ | Hubs |
| **Meetings** | A meeting or a call | ✓ | ✓ | Hubs |
| **Inbox** | The link of a message or a call someone dropped, or its text when it has no link, to be [digested](feed-the-inbox.md) | ✓ | ✓ | Hubs |
| **Timeline / Evidence** | Something that happened | ✓ | ✓ | Data foundation |
| **Decisions** | Something decided | ✓ | ✓ | Data foundation |
| **Facts & Beliefs** | A value that can change, or a belief | ✓ | ✓ | Data foundation |
| **Sources** | A mail, a file, a conversation | ✓ | ✓ | Data foundation |
| **Content** | A piece to publish | `content` | `content` | Hubs |
| **Agent Memory** | A lesson other agents need | ✓ | ✓ | Agents |
| **Agents registry** | An agent and its rights | ✓ | ✓ | Agents |
| **Brand Kit** | A brand asset or rule | `content` | | under the main wiki, with `--place` |
| **Confidential register** | A pointer to a confidential matter | ✓ | | in a private teamspace, with `--place` |

A name in code style means the database comes with that module. The full list of properties, values and views is in [`packs/company.yaml`](../packs/company.yaml) and [`packs/personal.yaml`](../packs/personal.yaml).

A row outside the Confidential register never links to it, so nobody learns from a link that a confidential record exists. The guard refuses such a link.

## The rows that hold evidence

**Timeline / Evidence.** A title, a `Date`, a source, and an `Action`: Fact, Decision, Correction or Supersedes. The detail is in the row's text. `Compiled?` says whether the entity page already carries it. Apart from that box and its access, a row is never edited: a mistake is corrected by a new row that points to it.

**Decisions.**

| Property | Values |
|---|---|
| `Status` | Proposed (waits for a person), Accepted, Superseded, Rejected |
| `Scope` | This question · This entity · The whole company (or The whole workspace) |
| `Why` | The reason and the circumstances |
| `Decided by`, `Owner` | Who took it |
| `Evidence` | The timeline row it came from |
| `Supersedes` | The decision it replaces |

A decision you state to Claude is recorded as Accepted. One found anywhere else (a meeting, a mail, a file, a page) enters as Proposed, whoever is said to have taken it. Claude is told to ask you once, at the end of that turn, for all of them. If you say yes, it accepts them and is told to add to `Why` who accepted and when. If nobody answers, it is told to say so on the entity page, where a later session reads it and asks. Until then the earlier decision stays in force.

**Facts & Beliefs.**

| Property | Values |
|---|---|
| `Kind` | Fact · Take (an opinion) · Bet (a wager on what will happen) · Hunch (an untested guess) |
| `Status` | Active, Superseded, Retracted |
| `Weight` | How strongly it is held, from 0 to 1 |
| `Confidence` | How sure the workspace is that it is true, from 0 to 1 |
| `Holder` | Who holds it, for an opinion |
| `Valid from`, `Valid to` | When it holds |
| `Resolved on`, `Outcome` | For a bet: when it was settled, and how |

**Agent Memory.** The title of a row names the lesson; its page holds it. Claude does not copy what you said: it rewords it for the agents that will apply it (what to do, when, and the reason and limits you gave), with your name and the date. What it had to add is marked « Added by the agent ». Claude proposes one only when you say that something holds beyond the work at hand ("always", "never", "from now on"), when you ask to keep it, or when it learned something other agents need. Any other remark is followed in the conversation and not kept as a lesson.

You validate the text once. Before the row is written, [a question shows it to you whole](guard.md#when-it-asks-you): on a yes it is `Active` and other agents follow it, on a no nothing is written. When nobody is there to answer, it enters as `To validate`, and waits for a person's yes, in Notion or by telling Claude. Older rows whose title is the whole lesson still work.

## Who wrote a page

An AI should not read a page it wrote itself the way it reads yours. So a page can say who made it, in `Written by`:

| `Written by` | Meaning | How Claude reads it |
|---|---|---|
| `Agent` | Claude made it, also when it reports your words. The row's source, `Author`, `Decided by` or `Holder` says whose they are | A claim to check against its source, never proof of itself |
| `Person` | A person marked it as theirs. Only a person sets it, in Notion | Your word. On a page of your own, Claude [proposes its changes](#what-is-yours-what-is-claudes) |
| `Import` | The script that brought an earlier system in | History |
| empty | Nobody said. Since abrain 0.3.2 Claude marks every row and wiki page it makes, so a newer one is a person's. An older one is unknown, and so is a page outside the wikis and databases | Not rewritten or contradicted silently. It still [takes direct edits](#what-is-yours-what-is-claudes) |

**One exception.** Before abrain 0.3.2, Claude itself wrote `Person` on some rows. On a row older than your update, Claude reads `Person` as `Agent`, until a person corrects or confirms it. This never concerns an entity page, Brand Kit or the Confidential register: nothing could write the mark there before. Claude can see when a row was created, but nothing in the workspace records the day you updated. So it takes a row created before 24 December 2026, the day of 0.3.2, as older, and asks you about a later one when it matters. Confirming an older row leaves nothing on it, so tell Claude when it matters.

`Written by` is a property of every wiki and of every database but the Agents registry and the Inbox, where `Dropped by` says who left the text. Claude does not write it in the text of a page that has the property.

**On a wiki page**, Notion's tools do not take the property when a page is made under another page, nor show it when they read one page. So Claude sets it just after making the page, and looks it up in the wiki's list of pages before its first edit of a page it did not make.

**A wiki page also says for whom and when.** `Author` is the person Claude wrote it for, `Agent` the registered agent that wrote it, if there is one, and `Created` its date, which Notion fills by itself. The rows of the databases already had them. [What each wiki needs](#wikis).

**Nothing is written about it in the text any more.** Until abrain 0.6.0, a page under a project's or a client's page, or outside the wikis and databases, ended with the line `Written by: Agent`. Now a page about a project or a client goes [in a wiki](#wikis), where it has the properties. A page that is in no wiki and no database says nothing. The old lines still count, and Claude leaves them where they are. [How they leave the wiki pages](install.md#take-the-old-lines-out-of-the-wiki-pages).

The mark says who made the page, not who wrote each sentence since. Notion's version history tells.

## How a page ages

A page can be well written and no longer true. Notion keeps two dates for every page, when it was created and when it was last edited, and neither says that somebody checked it. `/abrain:doctor` uses what says most, in this order:

| Sign | What it tells |
|---|---|
| A timeline row dated after the page's last review | Something happened and the page may not say it. The most telling sign |
| Timeline rows whose `Compiled?` box is not ticked | They are not yet carried into a compiled truth |
| Notion's [verification](https://www.notion.com/help/wikis-and-verified-pages), expired | The review period is over: 90 to 180 days, as the pack sets it. You [turn it on](install.md#what-the-build-leaves-to-you) in Notion |
| `Last reviewed`, on projects and dossiers | When the page's status was last rewritten |
| The last edit | A floor. A page not edited since March says nothing that happened after. A recent edit proves nothing: it may be a typo |

It also lists the lessons that wait for your yes. Each line has its link. When an answer rests on an old page, Claude is told to give the page's date.

## What is yours, what is Claude's

| Kind | Pages | What Claude does |
|---|---|---|
| **Claude's records** | Timeline / Evidence, Decisions, Facts & Beliefs, Sources, Agent Memory | Writes them, under [the guard's rules](guard.md#on-evidence-decisions-and-facts) |
| **Yours, kept up to date by Claude** | Entity pages (projects, people, organizations, deals, dossiers, concepts), Tasks, Meetings, Content | Edits them directly, whatever their mark. One exception: [finishing an earlier session's update](how-it-works.md#an-update-left-unfinished) on an entity page marked `Written by: Person` is proposed |
| **What people drop** | Inbox | Never changes the drop. The digest fills `State`, `Question` and the links to what it made |
| **Your own pages** | A wiki page whose `Written by` is `Person`, or any page outside the databases whose last line is `Written by: Person` | Proposes its change. You accept or refuse it |

**In Notion, Claude's records say so.** The description of each of these five databases reads "Kept by agents", and `Written by` shows under the title of every row, wherever you open it from. Both are settings of the database, made once by the build, so no row is changed and Claude reads nothing more. The label says who keeps the rows, not that they are true: each row links what it rests on. Your entity pages, tasks and meetings carry no such label, because you keep them too. A workspace built earlier [gains it at its next build](install.md#update).

**To make a wiki page your own**, set `Written by` to `Person` in the page's properties, in Notion. On a page that has no such property, type `Written by: Person` as its last line; the typed line also works on a wiki page. Claude cannot do it for you, and an unmarked page is not protected: a page you write and leave unmarked can be edited directly. If a session is already open, tell it: it may have looked before you set the mark.

**How a proposal looks.** Claude makes a [suggested edit](https://developers.notion.com/guides/mcp/tools-comments-reference#suggest-edits): the page stays as it is, and the change waits on it until you accept or refuse it in Notion. Claude's answer says what it proposes, with the page's link. It works the same when you ask for the change yourself, since the guard cannot see who asked. Claude never accepts a suggestion.

Until you accept, other sessions read the old text, and do not see that a change is waiting.

**Suggested edits need Notion's Business or Enterprise plan.** On another plan, Claude leaves its correction as a comment on the page, and gives it in its answer.

**A page with no mark** takes direct edits, one passage at a time: the guard refuses to replace it whole, unless the same session made it. Most pages without a mark are older than the mark, and many were written by Claude or an import. A suggestion on each would leave you a queue to clear, and the wiki out of date meanwhile. Claude is told to propose there too when it can tell that the page is yours, and to say what it changed. The guard cannot tell, so mark the pages you want protected.

## Wikis

An entity page says where things stand. A wiki says how things are done, and has room for it.

| Wiki | Holds | Pack |
|---|---|---|
| **Main wiki** | Procedures, and whatever is too long for an entity page | both |
| **Delivery & Clients** | One page tree per client and project, and business playbooks | company |
| **Direction, HR & Legal** | What only a few people may read. In a private teamspace | company |
| **Brain manual** | How this workspace works, and a page listing every database. Written by its admins, not by agents | both |

For a company, the build makes the main wiki's page. You make the other wikis in the Notion app and record them with [`--wiki`](install.md#what-the-build-leaves-to-you). The name must be the one in the table. For a personal workspace, you make and record both.

**The properties of a wiki:**

| Property | Type | Where |
|---|---|---|
| `Status` | Select: Draft, To validate, Active, Archived | every wiki, added by the build |
| [`Written by`, `Author`, `Agent`, `Created`](#who-wrote-a-page) | Select, person, relation to the Agents registry, date | every wiki, added by the build |
| `Confidence` | Select: Confirmed, Reported, To verify | all but the Brain manual |
| `Organization`, `Project`, `Concept` | Relations to those databases | Delivery & Clients |
| `Decisions` | Relation to Decisions | Delivery & Clients |
| `Dossier` | Relation to Dossiers | the personal main wiki |

You add those the table does not give to the build. If a wiki already has a `Status`, its values and the pages that hold them stay as they are, and the missing values are added.

**A page about a project or a client is written in a wiki, a draft too.** A plain page under the project's own page has no properties, so nothing could say who wrote it or whether it is finished. The guard refuses to make one there, and tells Claude which wiki takes it. The pages already there stay, and Claude still edits them. You can move them into a wiki in the Notion app.

### Is a page finished?

`Status` says it:

| `Status` | Meaning |
|---|---|
| `Draft` | Being written. Something may be missing |
| `To validate` | Complete for whoever wrote it. Waiting for a person's yes |
| `Active` | A person agreed. It is in force |
| `Archived` | Out of date, kept for its history |

A page Claude makes enters as `Draft` or `To validate`, never `Active`. At the end of its turn, Claude is told to ask you once about all the pages that wait, with their links. On your yes they become `Active`. Otherwise they stay `To validate`, and you can set `Active` yourself in Notion.

A later correction leaves the page `Active`, if it comes from a certain source. When an answer rests on a page that is not `Active`, Claude is told to say so.

`Confidence` answers another question: how sure the content is. A draft can hold confirmed facts, and an active page a fact that was only reported.

Pages that were `Active` before abrain 0.6.0 stay `Active`, though nobody may have been asked about them.

A client's page tree is found through its `Organization` or `Project` relation, so set it on the first page of the tree.

### What every page holds

Every wiki page ends with a `Sources` section, and the guard refuses a page without it. A page Claude makes says [who wrote it](#who-wrote-a-page) in its properties. Claude is told to set a page that is out of date to `Archived`, and not to delete it. That is an instruction: the guard lets Claude move to the Trash a wiki page it has read, unless the page is marked `Written by: Person`. You can restore it from there.

> [!NOTE]
> A wiki page is read by everyone who reads that wiki, whatever the access of the client it describes. Keep private matters in the private wiki.

## Modules

| Module | Adds | Company | Personal |
|---|---|:---:|:---:|
| `crm` | Deals, and a link to deals on the other databases | on | not offered |
| `content` | Content, and for a company Brand Kit | on | on |
| `wiki` | The company's main wiki page | on | not needed |

Choose them with `--modules` when you build, or later with [`/abrain:module`](commands.md#abrainmodule). A module turned off keeps its databases and their rows.

## Who sees a row

A personal workspace has one member, so it has no access levels. In a company workspace, each row has a people property, `Access`, that says who may see it:

| Level | `Access` holds |
|---|---|
| private | One person |
| shared | A project's group, or a few named people |
| internal | The company group |
| public | Never set by an agent. A person publishes a page from the app |

**Notion enforces this, not abrain.** You set page-level rules on `Access` once, in the app, after the build. Until then, everyone who can open a database sees its rows. These rules [need the Business or Enterprise plan](https://www.notion.com/help/sharing-and-permissions): on Free or Plus, `Access` stays a label and hides nothing.

Claude is told to share with the company by default, and to narrow only what is sensitive, personal or restricted by a client. The `Sensitive` property marks those rows:

| `Sensitive` | Who may see it |
|---|---|
| HR and pay | The author alone. Written only from the workspace owner's session |
| Health, Personal data, Money and legal | The author alone |
| Client confidence | The project's people |

The guard refuses a sensitive row that holds the company group, and asks you before one is widened or its mark is cleared or lowered. The workspace owner is meant to see every row, private ones included: say so to your team.

## Changing the shape

The shape is in the pack file, not in the code. To change it, edit the pack in a fork, then run `/abrain:build-workspace` again. `/abrain:add-entity-type` prints what a new kind of entity needs.

What you add by hand in Notion stays there. The guard refuses writes to a property the pack does not declare, and `/abrain:doctor` lists it.
