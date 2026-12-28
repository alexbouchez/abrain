---
name: build-workspace
description: "Builds a Notion workspace from a pack and its modules: databases, relations, views, catch-all row, wiki and README pages, settings page. The workspace admin's act, once."
disable-model-invocation: true
argument-hint: "--pack company|personal --connection <name> [--parent <page>] --perimeter \"<sentence>\" [--company \"<name>\"] [--modules <a,b>] [--company-group \"<name>\"] [--place \"<database>=<page>\"]... [--wiki \"<wiki>=<page>\"]... [--container \"<container>=<page>\"]... [--dry-run]"
---

# build-workspace

Setting a workspace up is its admin's act, done once; every other person only connects.

**Typed again on a built workspace**, it reads everything that could stop it before its first write, adds what is missing (a property, also Status and its values, Written by, Created, Author and Agent on each recorded wiki, or an icon a page lacks) and rewrites the settings page. It removes nothing, and keeps the modules the settings page names unless `--modules` lists others. `/abrain:doctor` first lists what that run would add.

**What each argument names:**

- `--parent`: the page a new structure goes under, its « Data foundation ». With it, only the structure whose settings page names that page is completed, wherever the settings page sits, and one built elsewhere in the workspace is left alone. Without it, the workspace this machine is bound to is completed; on a machine that is not bound, the one structure the workspace holds, and with none, or several, the build stops and asks for it.
- `--company`: the company, for its wiki root; without it, the name that opens the perimeter sentence, else "Company wiki".
- `--container "Hubs=<page>"` and `--container "Agents=<page>"`: the two pages the admin makes in the app beside the parent page. The bases sit in three containers side by side: « Hubs » (the hubs, Tasks, Meetings, Documents, Content, the Inbox), « Data foundation » (the parent page: the evidence behind the hubs) and « Agents » (the Agents registry, the settings page). The build records the two pages on the settings page, gives each its icon and its gray callout, and makes each database under its container. Without them the databases go under the parent page, and the last note says how to separate them later.
- `--place "<database>=<page>"`: the page, made by the admin in the app, for a database the pack places outside the parent page (the company pack's Confidential register, in the teamspace Direction, HR & Legal; its Brand Kit, under the main wiki's « Brand Kit » page). It is a plain page, never a wiki itself: for the register, a page made in the wiki of that teamspace, or beside it. Such a database is never made under `--parent`: without this argument the build leaves it out and its last note says so.
- `--wiki "<wiki>=<page>"`, once per wiki: the page of a wiki the pack declares (Delivery & Clients, Direction, HR & Legal, the Brain manual; in a personal workspace the main wiki and the Brain manual), made in the app (« Turn into wiki »). The build fetches it and records the wiki's page and data source on the settings page, from which each person's `/abrain:connect` records it in the binding. A page not turned into a wiki yet is recorded as a page, and the command typed again records its data source. A wiki outside the parent page that lacks properties is completed only when this names it; `--wiki "<wiki>=none"` leaves one aside: it stays as it is, no list asks for it again, and the pages people wrote there stay protected. The company's main wiki is the wiki page the build makes, recorded already.
- `--wiki "bootstrap=<page>"`: the Brain manual's bootstrap page.
- `--finish`: the person's word that the page « abrain settings » does not exist: a first build stopped before it wrote it, on another machine, or it is gone for good. It is written again from what this machine's binding, or the page in the trash, says of it; with neither, the build goes on from the databases it finds, unless anybody has written a row in them. It is the person's to type, after a stop that names it: never typed for the person, nor advised as the way past another stop.

A database's icon is not set by this build: the hosted Notion tool keeps none, so the last note lists the databases' icons for the admin to set.

**Notes.** The plugin's hook answers the command, and each Notion call below, with a note that begins `abrain build-workspace`. Each note ends with the next call, after "Next:", with its exact title, parent, schema, statements, properties or content. The notes are the plan: the pack, the order, the ids recorded so far.

## Steps

1. Read the first note. A note naming wrong arguments, or a dry run, ends the command there: a dry run creates nothing and writes nothing.
2. Make the call the latest note names after "Next:", with exactly the values it gives, through the connection it names, and read the note that answers it. Repeat until a note says the settings page is written, or that the run stops.
   - **Views.** A note gives each view its name, its type and its exact configure: make it with `notion-create-view` as written, the configure unchanged (none when the note says so), then fetch the database the note names. Never write a filter of your own: a part the view DSL cannot say (a calendar week, month or year, a filter on a formula) is listed for the app, and a refused relative date is reported, never replaced by another window. The hook compares each view Notion returns with what was sent and says what to do.
   - **The label of what agents keep.** One note gives, for the databases agents alone write, a `notion-update-data-source` per line: send them all in one message, as written.
   - **Page templates.** For each entity database, a note gives the template to create (`"as_template": true`), then the calls that fill it. Each call adds at the end of the page, so make them one at a time, in the note's order. A template already there is left as it is.
   - **A refused call.** When the hook answers a refusal, do what it says. Otherwise correct only what the reason names in the values you chose (a page's properties or content) and make the call again; never change a statement, a formula, a view's configure or a date window a note gave. A call that cannot be corrected ends the command there: report the step and its reason word for word; the command run again continues from what exists.
   - **A note with no "Next:"** (an argument missing, a base or a wiki a person has to settle) ends the build there, reported in its words with the line it says to type; the person chooses, you do not.
3. The build is done when a note says the settings page is written.

## End

The databases, relations, formulas, rollups, views and page templates made, the pages' icons set, and any call Notion refused with its reason; the wiki, README and catch-all pages; the wikis and the bootstrap page recorded; the settings page as a Notion link. Then the admin's acts, one line each, in the order and the words the last note gives them, none left out, and `/abrain:connect`, the admin's first.
