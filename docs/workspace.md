# The workspace

What `/abrain:build-workspace` makes, and what each part is for.

- [Three containers](#three-containers)
- [The entity page](#the-entity-page)
- [Databases](#databases)
- [One thing, one row](#one-thing-one-row)
- [Documents](#documents)
- [The rows that hold evidence](#the-rows-that-hold-evidence)
- [Who wrote a page](#who-wrote-a-page)
- [How a page ages](#how-a-page-ages)
- [What is yours, what is Claude's](#what-is-yours-what-is-claudes)
- [Wikis](#wikis)
- [Modules](#modules)
- [Who sees a row](#who-sees-a-row), and [how to hide the private ones](#hide-the-private-rows)
- [Changing the shape](#changing-the-shape)

## Three containers

| Page | What is in it | Who opens it |
|---|---|---|
| **Hubs** | Entities, Documents, Tasks, Meetings, Content, the Inbox | Everyone, every day. In a company that hides rows, colleagues do so [through linked views](#hide-the-private-rows) |
| **Data foundation** | Timeline / Evidence, Decisions, Facts & Beliefs, Sources | People checking something; agents |
| **Agents** | Agents registry, the settings page | The admin |

People work in Hubs. The rest is there so that every statement in Hubs can be checked.

Documents, Tasks, Meetings and Content are records, not entities: each row links to the project, person or organization it is about.

## The entity page

One entity, one page, in this order:

1. **Properties.** Status, dates, owner, links to other entities, and `Aliases`, the other names people use for it.
2. **Compiled truth.** Where it stands today, in plain text, under 2,048 bytes. The detail goes to the wiki, and this text links to it. Each value is there once, as a link to the row it comes from: click it to see what to correct.

Everything else is linked to it from other databases. Claude reads those rows with a query, since a fetch of the page does not return linked views.

The build makes one [page template](https://www.notion.com/help/database-templates) per entity database, such as "Project page". It holds the "Compiled truth" heading, then linked views filtered on the page: people, tasks, meetings, documents, wiki pages, decisions, active facts, timeline. [Two things are left to you](install.md#what-the-build-leaves-to-you): its button, and making it the default. Pages that exist already are not changed.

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
| **Documents** | Something the work made to be read or used: a plan, a brief, an estimate, a report | ✓ | ✓ | Hubs |
| **Tasks** | Something to do | ✓ | ✓ | Hubs |
| **Meetings** | A meeting or a call | ✓ | ✓ | Hubs |
| **Inbox** | The link of a message or a call someone dropped, or its text when it has no link, to be [digested](feed-the-inbox.md) | ✓ | ✓ | Hubs |
| **Timeline / Evidence** | Something that happened, that no decision or fact already says | ✓ | ✓ | Data foundation |
| **Decisions** | Something decided | ✓ | ✓ | Data foundation |
| **Facts & Beliefs** | A value no decision sets, or a belief | ✓ | ✓ | Data foundation |
| **Sources** | A mail, a file, a conversation | ✓ | ✓ | Data foundation |
| **Content** | A piece to publish | `content` | `content` | Hubs |
| **Générations** | A video or an image made with a generation tool | `video` | | Data foundation |
| **Agents registry** | An agent and its rights | ✓ | ✓ | Agents |
| **Brand Kit** | A brand asset or rule | `content` | | under the main wiki, with `--place` |
| **Confidential register** | A pointer to a confidential matter | ✓ | | in a private teamspace, with `--place` |

A name in code style means the database comes with that module. The full list of properties, values and views is in [`packs/company.yaml`](../packs/company.yaml) and [`packs/personal.yaml`](../packs/personal.yaml).

A row outside the Confidential register never links to it, so nobody learns from a link that a confidential record exists. The guard refuses such a link.

## One thing, one row

Each thing is written in one place, and other pages link to it. Claude is told to ask, for each change, in this order:

| Is it… | It goes to |
|---|---|
| 1. something to do, owed or awaited? | Tasks |
| 2. a choice that binds, or an idea refused? | Decisions |
| 3. a value or an opinion no decision sets? | Facts & Beliefs |
| 4. something else that happened? | Timeline / Evidence |
| 5. a page to read or use? | Content when it is published on a channel, Documents for one job or one recipient, a wiki when it stays true for later work |
| 6. only how an agent works? | Its repository, after your yes |

What was received (a mail, a file, a call) is kept in Sources or Meetings when something above rests on it. A passing message may leave nothing.

If your Brain manual has a page « Where to file what », give it this same list: two orders would send the same thing to two places.

**Agent Memory is closed.** Until 0.7.0, a database kept the lessons agents learned. An instruction to an agent now goes where agents already read their instructions, and what is true or decided is a fact or a decision. A new workspace has no such database. In an older one, its rows stay and can still be read, but no session adds any or follows them: place those you still need. A session of such a workspace is told so in one line. To take the database off, put it in Notion's trash, then type `/abrain:build-workspace`, and `/abrain:connect` on each Mac, before the trash is emptied.

### What deserves a decision

A choice is recorded as a decision when someone will rely on it, when it commits money, work or someone outside, accepts a risk, settles a disagreement, or would cost real work to undo. An idea you refuse with its reason counts when it would come back in later work: a supplier, a tool, a feature, a way of working, a format for a client. It counts for Claude's own proposals too, and for what you refused alone. A remark on the piece in hand, such as a headline, a colour or when to send a mail, is followed and not recorded, whatever its reason. Everything else is written where it applies: in the document, in the task, on the project's page. Picking one of the options Claude offers settles the work at hand, and makes no rule by itself.

**How far it holds.** Naming a client or a project says whom a decision concerns. What lasts about them, such as their hosting or how their site works, holds for them, and Claude does not ask. A favour or an exception to how you work, such as "we'll skip the deposit for Marlow", is asked: this time, or each time for them? Only words that name every case make a rule for the whole company.

How long it lasts does not matter. "This encoder until Friday" is a decision with an end, in `Valid until`: after that day it is no longer read as in force. The rule it sets aside is not replaced: it holds again.

A decision that starts later, "from 1 January, 700 EUR", does not retire the present one before that day. Both stand: the new one says from when, the present one takes its last day in `Valid until`. A value in Facts & Beliefs works the same way, with `Valid from` and `Valid to`. What Claude reads as in force follows these dates, so nobody has to change anything on 1 January. If the date or the value to come was wrong, the right row takes its place at once, and the last day of the present one moves.

**A decision or an instruction?** If it would bind a person doing the same work, it is a decision. If it only tells an agent how to behave, it is an instruction.

## Documents

One row is one document, and its page holds the text. A heavy file stays on your drive, and the row links to it.

| Property | Values |
|---|---|
| `Kind` | Plan, Brief, Estimate, Study, Report, Guide, Presentation, Media, Other |
| `Status` | Draft (being written) · To validate (complete, waits for a yes) · Validated (a person agreed) · Sent (it went out as it stands, set after Validated alone) · Archived |
| `Recipient` | Who receives it |
| `Parent document` | The document it is part of, shown as [sub-items](https://www.notion.com/help/tasks-and-dependencies) |
| `Rests on` | The decisions it applies |
| `File` | The link of the heavy or live file |

- **« Validated » stays true.** When Claude changes the text of a validated document, its status goes back to `To validate` first.
- **What the client received.** The page ends with a table, « Versions sent »: the version, the date, to whom, the file as it was sent, the answer. With no file, the text that was sent is kept on the page, under its date, before anything changes. The status speaks of the text being worked on now.
- **A tree.** A part with its own state is a row under its document. A chapter is a heading. A weekly report is a new row each week.
- **Who may read it** is set on the row, in `Access`, with people or groups.
- **When it proves useful elsewhere**, its general part is rewritten as a wiki page. Project pages already in a wiki stay there.

## The rows that hold evidence

**Timeline / Evidence.** A title, a `Date`, a source, and an `Action`: Fact, Correction or Supersedes. Rows written before 0.7.0 may say Decision. The detail is in the row's text. `Compiled?` says whether the entity page already carries it. Apart from that box and its access, a row is never edited: a mistake is corrected by a new row that points to it.

**Decisions.**

| Property | Values |
|---|---|
| `Status` | Proposed (waits for a person), Accepted, Superseded, Rejected |
| `Scope` | This question · This entity · The whole company (or The whole workspace) |
| `Why` | The reason, or that none was given, the circumstances, and the words that settled it |
| `Decided by`, `Owner` | Who took it, a client included. `Owner` stays empty when that person is not a member of the workspace |
| `Evidence sources`, `Evidence meeting` | The mail, the conversation or the meeting it came from. `Evidence` names a timeline row, when an event led to it |
| `Valid until` | The day it ends, when it has one |
| `Supersedes` | The decision it replaces, also one that was recorded wrongly: `Why` then says that it never held |
| `Compiled?` | Whether the entity page already carries it, or has nothing to say of it |

A decision you state to Claude is recorded as Accepted. When a colleague took it, or when yours replaces theirs, the guard asks you first, with their name. One found anywhere else (a meeting, a mail, a file, a page) enters as Proposed, whoever is said to have taken it. Claude is told to ask you once for all of them, once the rows are written and before it rewrites the page. If you say yes, it accepts them and is told to add to `Why` who accepted and when. If nobody answers, it is told to say so on the entity page, where a later session reads it and asks. Until then the earlier decision stays in force.

**Facts & Beliefs.**

| Property | Values |
|---|---|
| `Kind` | Fact · Take (an opinion) · Bet (a wager on what will happen) · Hunch (a guess, also about the future, that nobody wagers on) |
| `Status` | Active, Superseded, Retracted (it never held) |
| `Weight` | How strongly it is held, from 0 to 1 |
| `Confidence` | How sure the workspace is that it is true, from 0 to 1 |
| `Holder` | Who holds it, for an opinion |
| `Evidence sources`, `Evidence meeting`, `Evidence` | Where it comes from. The guard asks a new row for one of them, or for a line `Source: ...` in its text |
| `Valid from`, `Valid to` | When it holds |
| `Resolved on`, `Outcome` | For a bet: when it was settled, and how |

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
| Decisions, facts and timeline rows whose `Compiled?` box is not ticked | They are not yet carried into a compiled truth |
| Notion's [verification](https://www.notion.com/help/wikis-and-verified-pages), expired | The review period is over: 90 to 180 days, as the pack sets it. You [turn it on](install.md#what-the-build-leaves-to-you) in Notion |
| `Last reviewed`, on projects and dossiers | When the page's status was last rewritten |
| The last edit | A floor. A page not edited since March says nothing that happened after. A recent edit proves nothing: it may be a typo |

It also lists the decisions that wait for your yes. Each line has its link. Nothing does this between sessions: type the command from time to time. When an answer rests on an old page, Claude is told to give the page's date.

## What is yours, what is Claude's

| Kind | Pages | What Claude does |
|---|---|---|
| **Claude's records** | Timeline / Evidence, Decisions, Facts & Beliefs, Sources | Writes them, under [the guard's rules](guard.md#on-evidence-decisions-and-facts) |
| **Yours, kept up to date by Claude** | Entity pages (projects, people, organizations, deals, dossiers, concepts), Tasks, Meetings, Content | Edits them directly, whatever their mark. One exception: [finishing an earlier session's update](how-it-works.md#an-update-left-unfinished) on an entity page marked `Written by: Person` is proposed |
| **What people drop** | Inbox | Never changes the drop. The digest fills `State`, `Question` and the links to what it made |
| **What the work makes** | Documents | Writes them, and [asks you to validate](#documents). A document whose `Written by` is `Person` takes proposals |
| **Your own pages** | A wiki page whose `Written by` is `Person`, or any page outside the databases whose last line is `Written by: Person` | Proposes its change. You accept or refuse it |

**In Notion, Claude's records say so.** The description of each of these four databases reads "Kept by agents", and `Written by` shows under the title of every row, wherever you open it from. Both are settings of the database, made once by the build, so no row is changed and Claude reads nothing more. The label says who keeps the rows, not that they are true: each row links what it rests on. Your entity pages, tasks and meetings carry no such label, because you keep them too. A workspace built earlier [gains it at its next build](install.md#update).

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
| **Direction, HR & Legal** | What only a few people may read. In a private teamspace, or on a smaller plan on a page shared with them alone | company |
| **Brain manual** | How this workspace works, and a page listing every database. Written by its admins, not by agents | both |

For a company, the build makes the main wiki's page. You make the other wikis in the Notion app and record them with [`--wiki`](install.md#what-the-build-leaves-to-you). The name must be the one in the table. For a personal workspace, you make and record both.

**The properties of a wiki:**

| Property | Type | Where |
|---|---|---|
| `Status` | Select: Draft, To validate, Active, Archived | every wiki, added by the build |
| [`Written by`, `Author`, `Agent`, `Created`](#who-wrote-a-page) | Select, person, relation to the Agents registry, date | every wiki, added by the build |
| `Confidence` | Select: Confirmed, Reported, To verify | all but the Brain manual |
| `AI summary` | Text: one sentence, written by Notion AI once you turn on its autofill | every wiki |
| `Organization`, `Project`, `Concept` | Relations to those databases | Delivery & Clients |
| `Decisions` | Relation to Decisions | Delivery & Clients |
| `Reach` | Select: Durable client, Project execution, Standardisable. How far the page can serve again | Delivery & Clients |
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
| `video` | Générations, a database of the videos and images made with generation tools, and the fields of a video project on Projects | off | not offered |
| `import` | The columns an import from an earlier system fills: "Imported …", `Original path`, `Folder` | off | off |

Choose them with `--modules` when you build, or later with [`/abrain:module`](commands.md#abrainmodule). A module turned off keeps its databases and their rows. abrain ships no importer. A workspace built before 0.7.0 has the columns of `import`: it keeps them, and the module is on there without your doing anything.

**The values of `video` are in French**, in an otherwise English workspace. On Projects: the `Kind` Vidéo; `Étape`, the stage (Brief, Prévisualisation, Génération, Montage, Livré); `Format` (Court, Publicité, Tutoriel, Film, Autre). On Générations: `Verdict` (Retenue, kept; À revoir, to look at again; Rejetée, rejected), and three views, Toutes, Retenues and À revoir.

## Who sees a row

A personal workspace has one member, so it has no access levels. In a company workspace, each row has a people property, `Access`, that says who may see it:

| Level | `Access` holds |
|---|---|
| private | One person |
| shared | A project's group, or a few named people |
| internal | The company group |
| public | Never set by an agent. A person publishes a page from the app |

**`Access` hides nothing by itself.** Notion decides who opens a row, from its **Share** menus, and [applies the broadest right a person has](https://www.notion.com/help/sharing-and-permissions#permission-overrides). A rule on `Access` only gives a right: someone who can already open the whole database still reads every row. Such a rule needs a Business or Enterprise plan.

### Hide the private rows

**On a Business or Enterprise plan**, an admin does this in the Notion app, before anything private is written.

1. **Keep your colleagues out of the teamspace that holds the databases.** Use a closed teamspace, never the workspace's default one. Its only members are the people meant to read every row, the workspace owner first: a member of it opens every database inside, and no rule takes that back.
2. **Close each database that has `Access`**: in the company pack, all of them. The Inbox has [its own steps](feed-the-inbox.md#set-the-rights-first). In the **Share** menu, add the company group at **No access** and turn on **Can also create pages**. The level then reads **Can only create**. Notion proposes **Full access** first: change it before you confirm. **General access** stays at **Only people invited**, and the workspace owner keeps **Full access**. Notion then adds a rule by itself, on who created a row, so that people see the rows they made: leave it.
3. **Add the rule on `Access`.** In the same menu, under **Page-level access**, let it give **Can edit**, so that the Claude of the people it names can keep those rows up to date.
4. **Open a way in.** Your colleagues cannot open a closed database. They reach the rows shared with them through Claude, or through a linked view on a page they can read. So share two pages with the group at **Can view**: "abrain settings", which `/abrain:connect` reads, and one you make with linked views. Share the wikis they use too, at the level you choose. Do not share "Hubs", "Data foundation" or "Agents": what is given on a page can pass to the databases inside.
5. **Look with a second account**, a plain member of the group, in Notion and then through Claude. It has to find the rows shared with that person or with the company, and nothing of a private one, by its address or by a word of its title. Take a private row it has never opened, since a browser keeps the title of a page it has shown.

Notion's own pages: [Can also create pages](https://www.notion.com/help/sharing-and-permissions#let-people-create-pages-in-a-database) and [page-level access](https://www.notion.com/help/sharing-and-permissions#database-page-level-access), both for Business or Enterprise.

**What was tried.** These steps were run on 4 December 2026 in a Business workspace, with a second account that was a plain member, in Notion and through the MCP server Claude connects to. The account found the rows shared with it and nothing of the others, by address, search or query. In Notion, rows shared with the group opened too, and closed when the account left it. With **Can view** on the database instead, it saw every row. Not tried: abrain itself from such an account, so neither `/abrain:connect` nor a row its Claude creates, changes, or reads through the group alone. [What a colleague can still see](privacy.md#what-a-colleague-can-see) of a hidden row.

**On Free or Plus**, neither **Can also create pages** nor the rule exists. Whoever can open a database reads all its rows, whatever `Access` says, the summaries of your conversations in Sources included. So share the whole databases with the company group, or your colleagues read nothing, and count on them reading what Claude records there. What these plans can keep to a few people is a whole page or a whole database, through its **Share** menu. For what is yours alone, use [a workspace of your own](install.md#connect-a-second-workspace), with the personal pack.

### What is private

Claude is told to share with the company by default, and to narrow only what is sensitive, personal or restricted by a client. The `Sensitive` property marks those rows:

| `Sensitive` | Who may see it |
|---|---|
| HR and pay | The author alone. Written only from the workspace owner's session |
| Money and legal | The author alone. What a client is charged, what a deal is worth, a margin and the company's own finances (cash, results, debts) belong here. A public price or a running cost, such as a tool or hosting, does not |
| Health, Personal data | The author alone |
| Client confidence | The project's people |

The guard refuses a sensitive row that holds the company group, and asks you before one is widened or its mark is cleared or lowered. It cannot see that a mark is missing. The workspace owner is meant to see every row, private ones included: say so to your team.

What someone thinks of a client or a person is for its author alone too, by default.

Projects, Deals and Concepts have no such mark. A deal's row holds its amount, so Claude is told to keep it to its author, or to the people of the sale you name. The guard does not check that: look at the row's `Access`.

What is private stays on its row: a decision that sets a client's price holds the price, and is then the private row. Claude is told to leave it off every page that more people read, the client's page included.

## Changing the shape

The shape is in the pack file, not in the code. To change it, edit the pack in a fork, then run `/abrain:build-workspace` again. `/abrain:add-entity-type` prints what a new kind of entity needs.

What you add by hand in Notion stays there. The guard refuses writes to a property the pack does not declare, and `/abrain:doctor` lists it.
