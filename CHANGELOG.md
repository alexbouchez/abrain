# Changelog

A version of the plugin carries two packs, which have versions of their own. `/abrain:doctor` says whether a workspace was built with an older pack.

## 0.3.3 (2026-12-24)

On a page you wrote, Claude proposes its change and you accept or refuse it in Notion. The packs do not change: nothing to rebuild.

**Your own pages**

- A wiki page, or any page outside the databases, whose last line is `Written by: Person` is yours. The guard refuses a direct edit of its text or title, and tells Claude to make a Notion suggested edit instead. The page stays as it is until you accept.
- Claude's answer says what it proposes, with the page's link. This also holds when you ask for the change yourself.
- Claude can no longer accept a suggested edit, on any page. You do, in Notion.
- A suggested edit passes the same checks as a direct one: no secret, a page read first, no change to a past record.
- Suggested edits need Notion's Business or Enterprise plan. On another plan, Claude leaves a comment on the page and gives the correction in its answer.

**Everything else**

- Entity pages, tasks, meetings and content take direct edits as before, whatever their mark, and so do pages marked `Agent`.
- A wiki page with no mark takes direct edits, one passage at a time. The guard now refuses to replace it whole. To have changes proposed there, type `Written by: Person` as its last line. [Why](docs/workspace.md#what-is-yours-what-is-claudes).
- A wiki page that Claude only saw listed under another must be read before it is changed.

## 0.3.2 (2026-12-24)

Every page can say who made it, a person or an AI. Claude marks each page it creates, and reads such a page as a claim to check, not as your word. Packs: company 3.0.8, personal 3.0.9.

**Who wrote a page**

- Claude always writes `Written by: Agent`, also when it reports your words, and whether or not its repository is registered. Until now a session from an unregistered repository wrote `Person`. 0.3.1 called that right; it was not.
- `Person` is your own mark: set it in Notion on a page you call yours. Claude never writes it, and never changes it.
- Entity pages (projects, people, organizations, deals, concepts, dossiers), Brand Kit and the Confidential register gain the property, with the same three values: `Person`, `Agent`, `Import`. On a wiki page the mark is the last line of the text, such as `Written by: Agent`.
- An empty mark says that nobody said. A page made since this version is then a person's, since Claude marks its own; an older one is unknown.
- The guard refuses a new page without the mark, and any later change of it. A person can still correct it in Notion.

**Reading**

- The start-up text and the lookup table tell Claude how to read the mark: what an AI wrote is checked against its source and never proves itself; a page marked `Person`, or not marked, is not rewritten or contradicted silently.
- One exception: on a row older than this version, Claude itself may have written `Person`. It reads such a row as `Agent` until you correct or confirm it. Nothing in the workspace records the day you updated, so Claude takes a row created before 24 December 2026 as older, and asks about a later one when it matters.

**If your workspace already exists**

1. Its admin types `/abrain:build-workspace` with the usual arguments. It adds the property to the databases that lack it, and changes no row. `/abrain:doctor` lists what is missing.
2. Everyone updates the plugin, then types `/abrain:connect`. A machine still on 0.3.1 goes on writing `Person`.
3. To correct the older rows: in each database that already had the property (among them Timeline / Evidence, Decisions, Facts & Beliefs, Agent Memory, Meetings, Sources, Tasks, Content), filter `Written by` = `Person`, select the rows Claude wrote, and set them to `Agent`. No session can do it. Leave the ones that are yours: Claude may still ask about them, since a confirmation leaves nothing on the row.

Until then Claude leaves the property out where it does not exist. Existing pages stay as they are: an entity page or a wiki page made before this version has no mark until you give it one.

## 0.3.1 (2026-12-23)

Fixes drawn from real use. The packs do not change: nothing to rebuild in Notion.

**The second look**

- When it flags a point, Claude sends a short correction of that point instead of the whole answer again.
- After two failures in a row it stops for 30 minutes in that session, instead of holding up each reply for almost two minutes. The session's log says more about why it failed.
- In a long session it now sees what this turn read. Before, older writes could take all the room.
- It no longer flags an agent that was launched, an answer another session sent, a doubt inside a quotation, or `Written by` set to `Person` where that is right.

**The guard**

- After it reads or edits an entity page, Claude is told how full the compiled truth is ("1,900 of 2,048 bytes"). A refusal says how many bytes to cut.
- The compiled truth of an entity page too long to fetch whole can be rewritten.
- The session that created an accepted decision may still fill its `Supersedes` or `Evidence`, while empty.
- A page Claude has just created under a wiki page can take its status and confidence at once.
- A refusal for a secret says where it is, without repeating it. A lower-case "pin" is no longer taken for a code; "PIN" still is.

**Finding things**

- No pointer line for your own page.
- An offer or a tool named by one plain word, such as "Hosting", gets its pointer line only when the name stands inside a sentence. At the start of one, any word has a capital, and the line was often wrong.
- The ids in the start-up text all have the form Notion's search accepts, and two examples that led Claude to a refused query are corrected.

**After the update**, type `/abrain:doctor` once in each workspace, so that the pointer line knows which page is yours.

## 0.3.0 (2026-12-23)

The first public version, under the MIT license. Packs: company 3.0.7, personal 3.0.8.

- **The Content database moves from "Data foundation" to "Hubs"** in both packs, beside Tasks and Meetings, with 📣 as its icon.
- The doctor no longer reports the properties an import carried over as missing from rows that a session wrote.
- The build leaves "Turn into wiki" out of its closing list when the pack has no wiki page to turn, or its module is off.
- The build no longer says that the README page is written from a repository: it creates the page, and the workspace's admin keeps it.
- The packs explain themselves: notes that cited private documents are gone, or rewritten as reasons.
- The evaluation's seeding script runs on Python 3.9.
- New documentation: README, `docs/`, contributing and security pages.

**If your workspace already exists.** No command moves a database or changes a database's icon, so its admin does this once, in the Notion app:

1. Move the Content database to the "Hubs" page: `•••`, then **Move to**. Its rows, relations and views stay.
2. Set its icon to 📣.
3. Correct the gray callout at the top of the two pages. "Hubs" now says "…, with Tasks, Meetings and Content." In "Data foundation", the list ends with Sources.
4. Type `/abrain:build-workspace` with your usual arguments: it records the new pack version. Then everyone types `/abrain:connect`.

Until then everything keeps working, and `/abrain:doctor` names the database that sits outside its container.

## 0.2.5 (2026-12-22)

- Personal pack 3.0.7: Tasks, Meetings and Sources link to their dossier in one direction, so a dossier's page no longer lists every one of them.

## 0.2.4 (2026-12-18)

- Retiring a wiki page: a successful change of its status is enough, and the second look no longer flags it.
- Properties carried over by an import are read under their "Imported …" names.
- A decision names who took it, as a link to their page in People.
- An optional `video` module, off by default. Packs 3.0.6.

## 0.2.3 (2026-12-18)

- Every decision carries its scope and its reason. Claude asks when you did not say how far it holds, and the guard refuses a decision without them.
- Another entity's decision is treated as context, never as the answer.
- Three container pages, "Hubs", "Data foundation" and "Agents". Packs 3.0.5.
- The second look: after a turn that touched Notion, a separate call compares the reply with what was fetched.

## 0.2.2 (2026-12-18)

- The guard refuses a second timeline row for the same event in a session, and a doubt written as evidence.
- A number of decisions stated in a reply is checked against the rows.

## 0.2.1 (2026-12-17)

- `ingest` rewritten as short steps, each with an end that can be checked.
- Packs 3.0.4: confidence on facts, an organization as the holder of a view, and the outcome of a bet.

## 0.2.0 (2026-12-17)

- The model that later versions build on: entity pages with a compiled truth, and a timeline, decisions and facts as rows linked to them. Packs 3.0.0 to 3.0.3.
- Three skills Claude uses on its own: `ingest`, `remember` and `agent-wiki`.
- The guard on every Notion write.
- A search server with two tools, one that matches words and one that matches meaning.
- `/abrain:setup` ties a repository to its entities, and `/abrain:doctor` replaces the former check command.
- An evaluation with an invented workspace.
