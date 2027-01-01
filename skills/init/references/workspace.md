# A workspace

Each thing is looked for, then made only where it is missing: a run that stopped half-way is taken up the same way. Nothing is renamed, moved or deleted. The calls are in [notion-calls.md](notion-calls.md), under the numbers given here: open it once there is something to make.

## 1. Propose

`fetch` what the table of step 2 names, as far as it exists: the container, the three databases, the page for agents without abrain. Then send, for each base that exists, its line of these with `query-data-sources`: a base that lacks fields refuses, and the refusal names every one (« Cannot return Due, … »). Do not judge it by eye. Where others write too, `"Access"` joins the three lines, and `"Created by"` that of Memory.

```json
{"data": {"mode": "rows", "limit": 1, "data_source_url": "collection://<ENTITIES>", "filter_properties": ["Name", "Description", "Type", "Links", "External links", "Origin", "Last session", "Last repo", "Modified", "Modified by", "organization.relation", "organization.sector", "organization.domain", "person.relation", "person.role", "person.email", "project.kind", "project.status", "project.drive", "deal.stage", "deal.amount", "deal.last_contact", "mission.active", "repository.github"]}}
{"data": {"mode": "rows", "limit": 1, "data_source_url": "collection://<MEMORY>", "filter_properties": ["Name", "Description", "Entity", "Links", "External links", "Parent", "Sub-memories", "Origin", "Last session", "Last repo", "Modified", "Modified by"]}}
{"data": {"mode": "rows", "limit": 1, "data_source_url": "collection://<TASKS>", "filter_properties": ["Name", "Status", "Due", "Entity"]}}
```

When all is there, say so, then do the repository if the request is about one too.

Otherwise, one message in the person's language, and end your turn there. Say what is there, what is missing and what differs, then ask for what the request does not say:

- **where**: the page that holds the bases. A new page « abrain », for abrain's own pages alone, at the root of a teamspace that everybody reads where others write too (`get-teams`), private for a person alone;
- **who reads it**, where others write too: everybody, or closed by default and opened card by card to those who work on it. The second takes a Business or Enterprise plan and some clicks of theirs in Notion, once: [the skill access](../../access/references/walls.md) says which, after the bases are made;
- **which types**: a company's (organization, project, person, deal, repository) or a person's (organization, person, mission, project, finance, real_estate, admin, health, repository);
- **their trade**, in a company: the currency of the amounts, as their country suggests it; their kinds of project; a link or a figure that each one has, kept in a field `<type or kind>.<field>` (`film.rushes`, a link). All may be added later;
- **their own organization**: its name, and the first questions of its interview ([« Starting it »](../../memory/references/entity.md#starting-it)). In a personal workspace there may be none.

Go on only with the person's yes. The page for agents without abrain and the lines that lead to it are abrain's own: made and brought up to date without asking, even when nothing else is missing, and told at the end.

## 2. Make what is missing, in this order

`fetch` the container just before the first call: what it lists exists, even when `search` does not find it yet.

| What | It is there when | Otherwise |
|---|---|---|
| Container | the person named it, or a page holds one of the three bases: ask whether it is that one | `create-pages`, title « abrain », `"icon": "icons/brain_purple"`, `"parent": {"teamspace_id": "<id>"}`, or no parent for a private page |
| Entities, then Memory | on the container | 1.1, then 1.2 and 1.3 |
| The links of Entities, and the tab MEMORY of its pages | `Links` in its schema; in the `fetch` of the database, `savedViews` names a view of Memory | 1.4 |
| Tasks | on the container | 1.5 |
| The view « All », then one for each type of the workspace | among the views of the database Entities: « All » by its name, that of a type by its filter on `Type`, whatever its name (« Real estate » is that of `real_estate`) | 1.6, those that are missing |
| `Access`, and `Created by` in Memory, where others write too | the lines of step 1 | 2 |
| Their organization | the filter of step 2 of SKILL.md gives it | [as the skill memory says](../../memory/references/entity.md#starting-it) |
| The page for agents without abrain | on the container, under the title of [pages/README.md](../../../pages/README.md); its « Guide version », mark included, is that of the text `prepare.py guide` prints, and it names the organization and every type | that file, « Making them » or « Bringing them up to date » |
| The line that leads to it | in the descriptions of Entities and Memory | the same file |

**Icons** are Notion's own, in purple, so that what is abrain's shows among the other pages. A page or a view of this table that has none gets the one of its call (`update-page` with `icon`, `update-view` with `ICON`); one that a person chose stays, and you say so. The connection sets none on a database: step 3 asks for them.

**After 1.3 and after 1.4, look for a second column** (`Links 1`, `Parent 1`, `Sub-memories 1`) in the answer. If there is one, make nothing more: say which, and leave it to the person.

A base that exists:

- A field its line of step 1 names as missing, or a new one of their trade. First keep the `displayProperties` of each view of that base: the `fetch` of the database shows them, that of its data source shows no view, and the call changes them. Then `update-data-source` with `ADD COLUMN` and the column as the call writes it, for `Links` and `Parent` the whole statement of 1.4 or 1.3; the layout takes it by itself. A view that showed every field, as the « Default view » of Memory and of Tasks does, and « All » perhaps, now shows the new one too: `update-view` with `SHOW` and the very list you kept takes it out and keeps the order, which `HIDE` mixes. When one of `Parent` and `Sub-memories` is there without the other, say it and leave it.
- A field of another type than in the call that makes it, or `Links` without a `propertyUrl` (it shows on one side only): say it and leave it, since changing a field can lose what it holds.
- Not in the calls: the person's own, it stays. So does `Access` where a person is alone.

Options are the person's too. Three are needed: `us` in `organization.relation`, `dropped` in `project.status`, and in `Type` the types agreed on, `repository` among them. Add a missing one with call 3.

Done when each of the three lines of step 1 is answered without a refusal, and every line of the table is there.

## 3. Say

- What was made, each with its link, and what was left because it differs.
- Whether the plan answers SQL (`Query`, step 4 of SKILL.md).
- Settings to make by hand in the Notion app, once:
  - on each base that the `fetch` of the container shows without `icon` (the `fetch` of a data source does not tell), open it → Add icon → Icons, in purple: Entities `network`, Memory `bookmark`, Tasks `checkmark square`;
  - in Memory, `Entity` and `Parent` limited to one page: name of the field → Edit property → Limit → 1 page.
- The sub-pages `MEMORY` of before 1.2: the tab shows the same list, they may stay, and you offer to take them away.
- Propose the block of the repository, when the request did not speak of one.

## The old MEMORY pages, once the person wants them gone

1. Make a page « Old MEMORY pages » on the container.
2. `search` « MEMORY » with `page_url` the database Entities, `page_size` 50 and `"filters": {"title_only": true}`. `fetch` each: what somebody added to its line and its list goes on the card first. `move-pages` them, then search again until none is found. Below Business that filter is dropped: `fetch` each entity, whose text names its sub-page.
3. Move the template « Entity » too, or it goes on making them.
4. Give the link and the count. On their yes, `delete-pages` with that one page; in Codex they do it in Notion.
