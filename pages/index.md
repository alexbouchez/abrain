*{{LOCAL_SENTENCE}} Guide version {{VERSION}}.*

This page is the guide of this workspace's memory, for an agent that works here without the abrain plugin. Agents that have abrain already know it.

## The three bases

- **Entities** `{{ENTITIES_DS}}`: one row per thing known by name ({{TYPES}}). The row's page is its card: general information. Its field `Links` ties it to other entities and shows on both sides; `Access` says who has access to it, and says nothing when it is empty.
- **Memory** `{{MEMORY_DS}}`: one row per subject learned or chosen, edited in place. `Entity` is the one it is kept with, `Links` the other entities it touches, `Parent` makes it a sub-memory of another memory.
- **Tasks** `{{TASKS_DS}}`: what people have to do and no other tool holds.

Every page of Entities and Memory has a `Description`, one sentence, so that you choose what to open without opening it.

{{US_BLOCK}}

## Read: see what is around a page, then open only what serves

1. Find a first page: `notion-search` with the name of the thing.
2. Run the query below with its id. Each line is one neighbour: type or kind, name, description, id.
3. `fetch` only the pages whose description serves. Run the query again on a neighbour that matters: the query gives one step, not the neighbours of neighbours.
4. Stop when you have the answer.

The `MEMORY` sub-page of a card shows its list in the app only: a `fetch` shows you none of its memories. Use the query.

`query-data-sources`, with your page id in `params`. Use this query rather than one of your own: a plain one misses the links and the sub-memories, and stops at 100 rows.

```json
{{QUERY}}
```

If the workspace refuses that query (its plan may), use these two calls. The page is given by its full address, `https://app.notion.com/p/` then its id without dashes. First the linked entities, then the memories kept with it or pointing to it. An answer with a `next_cursor` is cut at 100 rows: ask for the rest, the same call with it as `start_cursor` inside `data`, before you say that something is written nowhere or make a new page.

```json
{{ROWS_ENTITIES}}
```

```json
{{ROWS_MEMORY}}
```

## Write a memory

Write what was learned or chosen and is written nowhere else. First run the query on the entity it concerns and read what is there.

**The subject already has a memory: edit that page.** No second page for the new value: the old one stays in Notion's page history. `fetch` it, then make two calls, because fields sent together with the text are lost without an error. The fields go first: the description is what readers take, and an edit may stop half-way.

1. `update-page`, `"command": "update_properties"`: `Description`, and `Name` if it states what changed.
2. `update-page`, `"command": "update_content"`: change the words the news makes wrong, and only these.

**Otherwise make one**, `create-pages`:

```json
{"parent": {"type": "data_source_id", "data_source_id": "{{MEMORY_DS}}"}, "allow_async": false,
 "pages": [{"properties": {"Name": "...", "Description": "one sentence that says what it says", "Entity": ["id of its entity"], "Links": ["id of every other entity it touches"], "Origin": "your name, the date, who said it"}, "content": "..."}]}
```

- `Name`: the subject alone, without the name of its entity.
- `Entity` is the one thing it is most about. Put in `Links` every other entity it concerns: a name written only in the text is not linked. Leave out `Links` when there is none.
- **Sub-memory**, when it makes one part of an existing memory more precise: add `"Parent": ["id of that memory"]`, and still fill `Entity`, with the parent's.
- **A relation is written whole.** To add a link to a page that has some, send the present ones and the new one together, or the others are lost.

## A new entity

Search its name in Entities, then ask the person before making one. Several: one call after another, Notion has lost pages made at the same moment. `create-pages` in `{{ENTITIES_DS}}` with `"template_id": "{{TEMPLATE_ID}}"` (it brings the `MEMORY` sub-page) and the properties `Name`, `Description`, `Type`, `Links`; then add the card's text at the top of the page with `insert_content`.

## What does not go here

- A password, a code, a key, a card or account number: write where it is kept.
- What is private to someone (pay, health, a judgement on them, what was told in confidence): ask the person where it goes.
- A copy of what another tool holds (mail, calendar, files, code): write where it is.
- Rules on how an agent must behave in a repository: they live in the repository.
- A plain "yes, go ahead".

**A memory that names who decided changes on their word:** if somebody else says the contrary, ask.

**Delete nothing and move nothing to the trash without the person saying yes to it.**

*End of abrain's guide: an update writes again what stands above, and leaves what people add below this line.*
