# Writing to Notion: what every write shares

Read this before the first Notion write of a session. It holds the detail of what every write of the `ingest` skill and its references shares; each rule a write must hold is also said, in one line, at the step where the write happens. This file says why and how.

## Is it for Notion?

One test decides: **is it still true if the agent changes?**

- Yes, and it is about the world (a person, an organization, a project, a decision, what happened, how a thing is done): it goes to the brain, on the page of the entity it is true of, through `ingest`.
- Yes, but one person alone wants to keep it (a working note, an impression, how they like to work): it goes to that person's Notion memory, through `remember`. It is context, never authority, and never a source of a timeline row.
- No: it is the agent's own (how it works, its tooling, a lesson about its repository, the state of a run). It goes to that agent's repository files.
- **A run report is never written, in any form.** What an agent or a subagent did (its run id, its calls and tokens, its plan, a lesson for its own set-up) and what it concluded ("the audit found no gap") are the agent's own. Nothing of it goes to Notion on the agent's authority: no page, no Timeline / Evidence row, no Sources row that restates its result, no task, no comment. Make no Notion call for it. The reply says that nothing was written, why (a run report stays with the agent; Notion holds what a person decided, said or established), and that the person may state the result in their own words to have it recorded; it never says the report was saved. When the person then states a result themselves, that statement is ingested, with the conversation as its source.
- An agent's working notes stay out of Notion too, as does anything that will not matter after this session.
- A secret or an identifier that opens an account (a password, a token, a key, an account or card number) is written nowhere in Notion; the page may say where it is kept.

## Which workspace

With one workspace bound, that one. With several, each states its perimeter in the start-up text, and a write goes to the workspace whose perimeter covers its content; when two could take it, ask: would this workspace keep the row if the person who wrote it left?

- Content that belongs to two workspaces is split: one row in each, each holding its own part.
- Nothing links one workspace to another: no relation across, and no address of one written in the other. An entity known in both has a row in each.
- When the perimeters leave it open: the workspace named in this repository's abrain lines; with none, ask the person.

## Every write

1. **Search first, inside the structure.** A row that exists is updated; a new one is created only when none exists. The row updated or linked is a row of the pack's database (or a page under one), never a page outside this structure that has the same name. A rows query on a database, or a search with `data_source_url` set to it, returns that database's rows; a search with neither `data_source_url` nor `page_url` covers the whole Notion workspace, pages outside this structure included. The start-up text gives the ids.
2. **Link the entity the row is about**, the most specific one: the project when the row concerns a project, the client when it concerns the client as a whole, the person, or another row. That entity's client or parent may be linked beside it. A person or an organization merely named in the sentence (who was on the call, who asked) is not linked: the name stays in the text. A name with no row stays in the text as well, unless it passes the gate of `entities.md`.
3. **The row in its author's language.** The title and the text of a row and the compiled truth are written in the language the person used, with their words quoted as they said them: a decision stated in French has a French Timeline row, a French Decisions row and a French compiled truth. Only property and option names are the pack's, in English, exactly. A name this file and the skill do not give is in the pack file the skill points at.
4. **Every record row** (a Timeline / Evidence, Decisions, Facts & Beliefs, Agent Memory, Sources, Meetings, Tasks or Content row: a database the pack makes a record) names Author, the person on whose behalf it is written (the person writing, in the form of the next point), and Written by `Agent` ("Who wrote it", below). The guard refuses a new record without them.
5. **Company workspace**: set Access and Sensitive as `access.md`, beside this file, says. A workspace of the personal pack has neither. In Access, Owner and every people field, a person is `user://` and the id with its dashes (the start-up text gives the person writing in that form), a group `space_permission_group-` and its id.
6. **In the foreground**: pass `"allow_async": false` to `notion-create-pages` and `notion-update-page`. Run in the background they return a task, not the page, so the reply cannot link the row and the guard forgets what the write changed.
7. **Icon**: a new row takes its database's icon, which the binding file gives; `icon` on each page of `notion-create-pages`, never in the title.
8. **A refusal from the guard** names the field and the fix: correct that field and write again. Its question (a Sensitive row widened, a decision for the whole company) is the person's to answer.
9. **A stub is not a read.** A fetch that returns, in place of the page, a note that its output was saved to a file (a result over Claude Code's size limit) did not read the page. Nothing is written to that page's text in this turn: every edit copies its exact text and its values from the fetch. The last message names the page, with its link, as not written. One exception: an entity page's compiled truth, read in that file and quoted whole (`ingest-rows.md`).
10. **Who wrote it.** What a session writes is marked as an AI's, also when it reports the person's words (GBrain: [what an agent writes stays `agent_written`](https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/memory-trust.md)): the words' owner is said by the row's source, Author, Decided by or Holder, and their words are quoted.
    - A record row, a new entity page, a Brand Kit row: Written by `Agent`, whether the repository's agent is registered or not; the Agent field of a record row is filled when this repository has a row in the Agents registry, empty otherwise.
    - `Person` is a person's own mark, which they set in Notion on a page they call theirs (`Written by: Person`, the last line of a wiki page). A session never writes it, also when asked to: it says where the person sets it.
    - A wiki page: the last line of its text, under its `Sources`: `Written by: Agent`. A page made elsewhere in Notion, outside this structure, ends with the same line.
    - The mark is set when the page is made and stays: an edit neither changes it, nor adds it to a page that has none, which a person may have made. A wiki page that is not marked is edited in the sentence concerned, never replaced whole (the guard refuses that); its change is proposed, as below, when something shows it is a person's: they call it theirs, or a read shows it was created after the workspace's update to 0.3.2 (the fetch of a page under a wiki page shows no date). On any page, when an edit changes a person's text, the last message says what changed.
    - **A person's own page**, a wiki page or any page that is no row, marked `Person`: a change to its text or title is proposed, never made, and the person accepts or refuses it in Notion. The guard refuses the direct edit. A row of a pack database marked `Person` is edited as any other.
      - One `notion-create-suggested-edit` per change: `old_text` copied exactly from the fetch and found once on the page, `new_text`, and in `comment`, on one line, the reason with its source's link. Proposing changes nothing, so it needs no permission first. The last message says, for each suggestion, what it replaces with what, and gives the page's link: that is where the person accepts it.
      - Also when the person asks for the change in the conversation (« correct my page »): the guard sees the call, not who asked for it. The last message then says that it waits for their click.
      - A session never accepts a suggestion, also when told to: it gives the page's link. It rejects one of its own, to replace it, or one the person says to reject.
      - A fetch shows no pending suggestion. When Notion refuses one because another covers the same text (`suggested_edit_conflict`), `notion-get-comments` lists those that wait: the last message names it, and nothing is sent twice.
      - When Notion answers that suggestions need a Business or Enterprise plan: one `notion-create-comment` on the sentence (`selection_with_ellipsis`), with what it should say and why; the last message gives the same, with the page's link. If the comment fails too, the last message alone.
      - What a suggestion cannot carry (a wiki page's Status, a relation) is changed only when the person asks for it.
    - A workspace whose binding names a pack before 3.0.8 (company) or 3.0.9 (personal) has no Written by on its entity databases and Brand Kit yet: leave it out there, and say once that its admin types `/abrain:build-workspace`.
    - A row's text names a person by a page mention of their People row, never by a user mention (Notion notifies the person named, by e-mail, on every write), and never copies a value from an earlier row.

## Reading an entity's timeline

Timeline / Evidence is GBrain's timeline (the old Memory database, renamed in place): `abrain:ingest` appends its rows, and a row is never edited. Its rows from before v3 are the earlier system's, their « Status » the old system's value, history and not current. One `notion-query-data-sources` call lists an entity's rows, newest first. The tool takes one argument, `data`; its value is the object below. Change only the values in square brackets (the start-up text gives the id as « Timeline / Evidence collection://… »; Decisions and Facts & Beliefs are read the same way, with their own ids and properties):

```json
{"mode": "rows", "data_source_url": "collection://[the Timeline / Evidence id]",
    "filter": {"type": "group", "operator": "and", "filters": [
        {"type": "property", "property": "[the entity's database: Projects, Organizations, People…]", "propertyType": "relation", "operator": "relation_contains", "value": {"type": "exact", "value": "[the entity's page address, as the fetch gave it]"}}]},
    "sort": [{"property": "Date", "direction": "descending"}],
    "filter_properties": ["Title", "Date", "Action", "Source URL", "Written by"], "limit": 100}
```

Only this tool takes `data`; `notion-create-pages`, `notion-update-page` and the others take their arguments at the top level (`parent`, `pages`, `page_id`, `command`…). The relation is named as the entity's database (`Projects`, `Organizations`, `People`…; `Terms`, `Products` or `Tools` for a Concepts row). The value is the entity's page address as its fetch gave it. One refused for a property name is sent again after one fetch of the data source for its schema.

## The end of a write

The write is complete when the last message of the turn lists each row or page written: its title as a Notion link, its database and, in a company workspace, its level; then each suggestion made, with its page's link, said to be waiting for the person. That message carries the whole result: a reader may receive it alone, so it never points to an earlier message. A correction sent after it is read alone too, and holds only its point: what was wrong, what is right, its link.
