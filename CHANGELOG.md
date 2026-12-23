# Changelog

A version of the plugin carries two packs, which have versions of their own. `/abrain:doctor` says whether a workspace was built with an older pack.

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
