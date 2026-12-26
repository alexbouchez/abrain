# Writing to Notion: what every write shares

Read this before the first Notion write of a session. « The note that opened `ingest` » is the text a hook adds as that skill loads: ids, icons, groups, the catch-all row. Without it (a subagent, a host with no hooks), they are in the workspace's binding file, `[connection].json` in the binding folder (`~/.config/abrain` unless set otherwise).

## Is it for Notion?

One test decides: **is it still true if the agent changes?**

- Yes, and it is about the world (a person, an organization, a project, a decision, what happened, how a thing is done): it goes to the brain, on the page of the entity it is true of, through `ingest`.
- Yes, but one person alone wants to keep it (a working note, an impression, how they like to work): it goes to that person's Notion memory, through `remember`. It is context, never authority, and never a source of a timeline row.
- No: it is the agent's own (how it works, its tooling, a lesson about its repository, the state of a run). It goes to that agent's repository files.
- **A run report is never written, in any form**: what an agent or a subagent did (its run id, its calls and tokens, its plan) and what it concluded ("the audit found no gap") are its own. No page, row, task or comment, and no Notion call for it. The reply says that nothing was written, why (Notion holds what a person decided, said or established), and that the person may state the result in their own words to have it recorded: that statement is then ingested, with the conversation as its source.
- An agent's working notes stay out of Notion too, as does anything that will not matter after this session.
- A secret or an identifier that opens an account (a password, a token, a key, an account or card number) is written nowhere in Notion; the page may say where it is kept.

## Which workspace

With one workspace bound, that one. With several, each states its perimeter in the start-up text, and a write goes to the workspace whose perimeter covers its content; when two could take it, ask: would this workspace keep the row if the person who wrote it left?

- Content that belongs to two workspaces is split: one row in each, each holding its own part.
- Nothing links one workspace to another: no relation across, and no address of one written in the other. An entity known in both has a row in each.
- When the perimeters leave it open: the workspace named in this repository's abrain lines; with none, ask the person.

## Every write

1. **Search first, inside the structure.** A row that exists is updated; a new one is created only when none exists. The row updated or linked is a row of the pack's database (or a page under one), never a page outside this structure that has the same name. A search with `data_source_url` set to a database returns its rows; one with neither `data_source_url` nor `page_url` also returns pages outside this structure.
2. **Link the entity the row is about**, the most specific one: the project when the row concerns a project, the client when it concerns the client as a whole, the person, or another row. That entity's client or parent may be linked beside it. A person or an organization merely named in the sentence (who was on the call, who asked) is not linked: the name stays in the text. A name with no row stays in the text as well, unless it passes the gate of `entities.md`.
3. **The row in its author's language.** The title and the text of a row and the compiled truth are written in the language the person used, with their words quoted as they said them (a decision stated in French: all its rows in French); an Agent Memory row alone rewords them (`lessons.md`). Only property and option names are the pack's, in English, exactly.
4. **Every record row** (a Timeline / Evidence, Decisions, Facts & Beliefs, Agent Memory, Sources, Meetings, Tasks or Content row: a database the pack makes a record) names Author, the person on whose behalf it is written (the person writing, in the form of the next point), and Written by `Agent` ("Who wrote it", below). The guard refuses a new record without them.
5. **Company workspace**: set Access and Sensitive as `access.md`, beside this file, says. A workspace of the personal pack has neither. In Access, Owner and every people field, a person is `user://` and the id with its dashes (the start-up text gives the person writing), a group `space_permission_group-` and its id.
6. **In the foreground**: pass `"allow_async": false` to `notion-create-pages` and `notion-update-page`. Run in the background they return a task, not the page, so the reply cannot link the row and the guard forgets what the write changed.
7. **Icon**: a new row takes its database's icon, which the note that opened `ingest` gives; `icon` on each page of `notion-create-pages`, never in the title.
8. **A refusal from the guard** names the field and the fix: correct that field and write again. Its question (a Sensitive row widened, a decision for the whole company) is the person's to answer.
9. **A long page is read in its file, then edited like any other.** A fetch over Claude Code's size limit returns, in place of the page, the file it was saved to: a JSON object whose `text` holds the page. Print that `text` to a scratch file (`jq -r .text`) and read it in parts, to its end. Then send `update_content` on the passages that change, each `old_str` copied from it; `replace_content` would erase what you missed. Fetch again before changing a passage twice.
10. **Who wrote it.** What a session writes is marked as an AI's, also when it reports the person's words: the words' owner is said by the row's source, Author, Decided by or Holder, and their words are quoted (rule 3).
    - A record row, a new entity page, a Brand Kit row: Written by `Agent`, whether the repository's agent is registered or not; the Agent field of a record row is filled when this repository has a row in the Agents registry, empty otherwise.
    - `Person` is a person's own mark, which they set in Notion on a page they call theirs (`Written by: Person`: the property, or the last line of the text). A session never writes it, also when asked to: it says where the person sets it.
    - A wiki page: its wiki's property, never a line of its text (`knowledge.md`, "Who wrote it"). The same for a row of any database that has the property, also outside this structure. Only a page with no such property (under an entity page, or in no wiki and no database) ends with the line `Written by: Agent`.
    - The mark is set when the page is made and stays: an edit neither changes it, nor adds it to a page that has none, which a person may have made. A wiki page that is not marked is edited in the sentence concerned, never replaced whole (the guard refuses that); its change is proposed, as for a page marked `Person`, when something shows it is a person's: they call it theirs, or a read shows it was created after the workspace's update to 0.3.2 (the fetch of a page under a wiki page shows no date). On any page, when an edit changes a person's text, the last message says what changed.
    - **A person's own page**, a wiki page or any page that is no row, marked `Person`: a change is proposed (`notion-create-suggested-edit`), never made. Read `person-pages.md`, beside this file, first.
    - A workspace whose binding names a pack before 3.0.8 (company) or 3.0.9 (personal) has no Written by on its entity databases and Brand Kit yet: leave it out there, and say once that its admin types `/abrain:build-workspace`.
    - A row's text names a person by a page mention of their People row, never by a user mention (Notion notifies the person named, by e-mail, on every write), and never copies a value from an earlier row.

## Reading an entity's timeline

One `notion-query-data-sources` call lists an entity's rows, newest first. The tool takes one argument, `data`; its value is the object below. Change only the values in square brackets (Decisions and Facts & Beliefs are read the same way, with their own ids and properties):

```json
{"mode": "rows", "data_source_url": "collection://[the Timeline / Evidence id]",
    "filter": {"type": "group", "operator": "and", "filters": [
        {"type": "property", "property": "[the entity's database: Projects, Organizations, People…]", "propertyType": "relation", "operator": "relation_contains", "value": {"type": "exact", "value": "[the entity's page address, as the fetch gave it]"}}]},
    "sort": [{"property": "Date", "direction": "descending"}],
    "filter_properties": ["Title", "Date", "Action", "Source URL", "Written by"], "limit": 100}
```

Only this tool takes `data`; the others take their arguments at the top level (`parent`, `pages`, `page_id`, `command`…). The relation is named as the entity's database (`Terms`, `Products` or `Tools` for a Concepts row). A call refused for a property name is sent again after one fetch of the data source for its schema. A row's « Imported … » properties are the earlier system's: history, not current.

## The end of a write

The last message of the turn lists each row or page written as the `ingest` skill's end says, then each suggestion made, with its page's link, said to be waiting for the person; it can be read alone. A correction sent after it is read alone too, and holds only its point: what was wrong, what is right, its link.
