# Edits people make by hand on entity pages

A person who corrects a compiled truth in Notion leaves no timeline row, so the next rewrite could drop their correction. `/abrain:digest --edits` finds such corrections and records each one, so that it lasts. The page itself is not touched: the person already changed it.

## Find them

1. The first note gives one `notion-search` per entity database: the pages edited since a day, the latest first. Notion filters by date on its Business and Enterprise plans only. When the result says the filter was dropped, look only at the pages the person names, and say so in the last message.
2. For each page, `notion-get-version-changes` with the start time the note gives (https://developers.notion.com/guides/mcp/tools-comments-reference). It needs edit access to the page and goes back no further than the plan's page history. It returns records of what changed, with `before`, `after`, `first_edit_time`, `last_edit_time` and `contributors`.
3. Sort each record by its contributors. Claude writes with its user's own Notion account, so the name proves nothing: the `source` does.
   - **No contributor has a `source`:** made in the app, by the person named.
   - **Every contributor has one** (such as `mcp`): Claude or another tool. Leave it.
   - **Both, on one record:** a person's edit and Claude's are merged. Name the page in the last message, quote the record, record nothing.
4. Keep a person's record when it changes the compiled truth (`type` `block`, its text inside that section) or a property that says the entity's state: a status, a stage, a date, an amount, an owner, a next step. Leave the rest: a relation filled by its other side shows no source either, and so do Last reviewed, a layout, a typo.

## Record each one

Its key is the page's address and the record's `last_edit_time`. First query that entity's Timeline / Evidence rows whose Action is `Correction` and whose Source URL is the page's address: a body that already gives that time means it is recorded.

Else one row (`ingest-rows.md`):

- Title, what the person changed; Action `Correction`; Date, the day of the edit; Source URL, the entity page's address; the entity through its relation; Author, the person who made the edit.
- Body: « Edited by hand in Notion by [name], [last_edit_time] », then the text before and the text after, quoted.
- Compiled? ticked: the page already says it.

A correction that contradicts an Active fact or an Accepted decision is a question for the person, with both links: the row records what they wrote, the fact and the decision stay until they answer.
