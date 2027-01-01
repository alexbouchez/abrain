*{{LOCAL_SENTENCE}} Guide version {{VERSION}}. Others write here: {{OTHERS}}.*

This page is the guide of this workspace's memory, for an agent that works here without the abrain plugin.

## The three bases

- [Entities]({{ENTITIES}}): one row per thing known by name ({{TYPES}}). The row's page is its card: general information. Its field `Links` ties it to other entities and shows on both sides.
- [Memory]({{MEMORY}}): one row per subject learned or chosen, edited in place. `Entity` is the one it is kept with, `Links` the other entities it touches, `Parent` makes it a sub-memory of another memory{{#OTHERS}}, `Created by` is its author{{/OTHERS}}.
- [Tasks]({{TASKS}}): what people have to do and no other tool holds.

{{#OTHERS}}`Access`, in all three, lists the people a page is open to. The workspace may be closed by default: a page that you cannot see may exist, so say « nothing that I can open » rather than « nothing ».

{{/OTHERS}}Every page of Entities and Memory has a `Description`, one sentence, so that you choose what to open without opening it, and `External links`: pages of other Notion workspaces on the same thing, each as `[title](address)`.

{{US_BLOCK}}

## Read: see what is around a page, then open only what serves

1. Find a first page: `notion-search` with the name of the thing.
2. Run the query below with its id, the last 32 characters of its address, before any `?`. Each line is one neighbour: type or kind, name, description, id. {{#OTHERS}}« by user 1a2b3c4d5e6f » after the kind is the author of a memory, by the end of their id (`notion-get-users` names them): a fact or a decision in it holds for your work whoever wrote it, but a taste, a wish or a way of working is its author's alone, not your person's. A first line « Access » lists the people the card is open to, and « (closed: stays out of open pages) » marks the memories that are not open to the same people, « (closed) » the sub-memories. {{/OTHERS}}« [sub-memories: …] » after a description names more precise memories under that one: when one of them may be about your case, run the query with the id of that line too.
3. `fetch` only the pages whose description serves. Run the query again on a neighbour that matters: it gives one step, not two.
4. Stop when you have the answer.

The `MEMORY` tab of a card shows in the app only: a `fetch` shows none of its memories. This call of `query-data-sources` does, with your page id in `params`; a query of your own misses the links, and stops at 100 rows.

```json
{{QUERY}}
```

If the workspace refuses that query (its plan may), use these two calls. The page is given by its full address, `https://app.notion.com/p/` then its id without dashes. First the linked entities, then the memories kept with it or pointing to it. An answer with a `next_cursor` is cut at 100 rows: ask for the rest, the same call with it as `start_cursor` inside `data`, before you say that something is nowhere or make a new page.

```json
{{ROWS_ENTITIES}}
```

```json
{{ROWS_MEMORY}}
```

## Write a memory

Write what was learned or chosen and is written nowhere else. First run the query on the entity it concerns, then on the memory nearest to your subject when it has sub-memories, and read what is there.

{{#OTHERS}}**Before you change a memory, `fetch` it and look whose it is.** Its author is in `Created by`, and `notion-get-self` says who your person is.

- **Another person's**: only their agent changes it. Leave the page as it is, and say in a comment on it that mentions them, `notion-create-comment`, what would change and why. If `notion-get-users`, asked for that `user_id`, finds nobody, they have left: the page is the team's to correct, and keeps their name on what they said.
- **Your person's, or without a `Created by`** (a robot made it, it is nobody's): yours to edit.

{{/OTHERS}}**The subject already has a memory: `fetch` it and edit that page.** No second page for the new value: the old one stays in Notion's page history. Make two calls, because fields sent together with the text are lost without an error. The fields go first: the description is what readers take, and an edit may stop half-way.

1. `update-page`, `"command": "update_properties"`: `Description`, and `Name` if it states what changed.
2. `update-page`, `"command": "update_content"`: change the words the news makes wrong, and only these.

**Otherwise make one**, `create-pages`:

```json
{"parent": {"type": "data_source_id", "data_source_id": "{{MEMORY_DS}}"}, "allow_async": false,
 "pages": [{"properties": {"Name": "...", "Description": "one sentence that says what it says", "Entity": ["id of its entity"], "Links": ["id of every other entity it touches"], "Origin": "your name, the date, who said it"}, "content": "..."}]}
```

- `Name`: the subject alone, without the name of its entity.
{{#OTHERS}}- `Access`, on a card that begins with the line « Access »: the same list when all of them may read all of the memory, else `[]`, closed. Closed in doubt, and for money and legal, people and pay, health and private life, what a client reserves, what was told in confidence. What you read in a closed page stays out of an open one, its title and links included.
{{/OTHERS}}- `Entity` is the one thing it is most about. Put in `Links` every other entity it concerns: a name written only in the text is not linked. Leave out `Links` when there is none.
- **Sub-memory**, when it makes one part of an existing memory more precise: add `"Parent": ["id of that memory"]`, and still fill `Entity`, with the parent's.{{#OTHERS}} That memory may be another person's.{{/OTHERS}}
- **A file**: a link that opens from anywhere, not a path of this machine. What Notion can show (Google Drive by its address in `/preview`, YouTube, Figma) goes in as an `<embed>`, its link under it. Would anyone look for it without the page? If so, or in doubt, it stays on the person's drive. A finished image or PDF that only makes sense with the page, or whose reader has no access to that drive, goes into the page itself, as does any file where there is no drive.
- **A relation is written whole.** To add a link to a page that has some, send the present ones and the new one together, or the others are lost.

## A new entity

Everything else rests on the entities, so each is true and worked out before it exists. Search its name and its other names in Entities. Not there: propose it to the person in a sentence. If they want it, interview them, a few questions at a time, each with your best answer: what it is, and what it is not; its other names; what it would hold; the work that will start from it; what it is tied to; where it stands today. Look up yourself what can be looked up, and leave out what nobody knows yet. Then show the card as it will be written, and make it on their yes.

Several: one call after another, Notion has lost pages made at the same moment. `create-pages`, its parent `"data_source_id": "{{ENTITIES_DS}}"`, with the properties `Name`, `Description`, `Type`, `Links`, and the card's text in `content`.

## What does not go here

- A password, a code, a key, a card or account number: write where it is kept.
- What is private to someone (pay, health, a judgement on them, what was told in confidence): ask the person where it goes.
- A copy of what another tool holds (mail, calendar, files, code): write where it is.
- A wiki, another base, a document that is not about one entity: beside the page « abrain », never in it.
- Rules on how an agent must behave in a repository: they live in the repository.
- A plain "yes, go ahead".

**A memory that names who decided changes on their word:** if somebody else says the contrary, ask.

**Delete nothing and move nothing to the trash without the person saying yes to it.**

*End of abrain's guide: an update writes again what stands above, and leaves what people add below this line.*
