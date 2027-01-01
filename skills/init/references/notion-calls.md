# The calls that make the bases

Each was sent to Notion as written here and gave what is said: copy it, fill the placeholders, change nothing else.

| Placeholder | What it is |
|---|---|
| `<CONTAINER>` | the page that holds the bases |
| `<ENTITIES_DB>` | the database Entities: `database url="…/p/<ENTITIES_DB>"` in the answer of 1.1 |
| `<ENTITIES>`, `<MEMORY>`, `<TASKS>` | the data sources: `collection://<ENTITIES>` in the same answers, with their dashes |
| `<BY TYPE>` | `{"property": "<field>", "visibility": "hide_if_empty"}` for each field with a dot in its name, those of their trade included, and for `Access` where the base has it |
| `<CURRENCY>` | the person's, [in Notion's word](https://developers.notion.com/reference/property-object#number): `euro`, `dollar`, `pound`, `franc`, `yen`… |

## 1. The bases

One after the other: each needs an id of the one before.

### 1.1 `create-database`, Entities

```json
{"parent": {"type": "page_id", "page_id": "<CONTAINER>"}, "title": "Entities",
 "schema": "CREATE TABLE (\"Name\" TITLE, \"Description\" RICH_TEXT COMMENT 'One sentence: what this is. Required.', \"Type\" SELECT('organization':blue, 'project':green, 'person':yellow, 'deal':orange, 'repository':pink), \"External links\" RICH_TEXT COMMENT 'Pages of other Notion workspaces that speak of the same thing, or that this one leans on.', \"Origin\" RICH_TEXT, \"Last session\" RICH_TEXT, \"Last repo\" RICH_TEXT, \"Modified\" LAST_EDITED_TIME, \"Modified by\" LAST_EDITED_BY, \"organization.relation\" MULTI_SELECT('us':blue, 'client':green, 'prospect':yellow, 'partner':purple, 'supplier':orange, 'competitor':red, 'other':gray), \"organization.sector\" RICH_TEXT, \"organization.domain\" URL, \"person.relation\" MULTI_SELECT('team':blue, 'client':green, 'prospect':yellow, 'partner':purple, 'supplier':orange, 'other':gray), \"person.role\" RICH_TEXT, \"person.email\" EMAIL, \"project.kind\" SELECT('client project':blue), \"project.status\" SELECT('planned':gray, 'active':blue, 'on hold':yellow, 'done':green, 'dropped':red), \"project.drive\" URL, \"deal.stage\" SELECT('lead':gray, 'proposal':yellow, 'won':green, 'lost':red), \"deal.amount\" NUMBER FORMAT '<CURRENCY>', \"deal.last_contact\" DATE, \"mission.active\" CHECKBOX, \"repository.github\" URL)"}
```

These are the types of a company. In a personal workspace, replace the `Type` column alone: `"Type" SELECT('organization':blue, 'person':yellow, 'mission':purple, 'project':green, 'finance':orange, 'real_estate':brown, 'admin':gray, 'health':red, 'repository':pink)`.

Their trade: their kinds in place of `client project`, and each field as a last column, `"film.rushes" URL`.

### 1.2 `create-database`, Memory

```json
{"parent": {"type": "page_id", "page_id": "<CONTAINER>"}, "title": "Memory",
 "schema": "CREATE TABLE (\"Name\" TITLE, \"Description\" RICH_TEXT COMMENT 'One sentence: what it says. Required.', \"Entity\" RELATION('<ENTITIES>') COMMENT 'The one entity it is kept with, on a sub-memory too.', \"Links\" RELATION('<ENTITIES>') COMMENT 'Every other entity it touches.', \"External links\" RICH_TEXT COMMENT 'Pages of other Notion workspaces that speak of the same thing, or that this one leans on.', \"Origin\" RICH_TEXT, \"Last session\" RICH_TEXT, \"Last repo\" RICH_TEXT, \"Modified\" LAST_EDITED_TIME, \"Modified by\" LAST_EDITED_BY)"}
```

### 1.3 `update-data-source`, the tree of memories and the page layout

```json
{"data_source_id": "collection://<MEMORY>",
 "statements": "ADD COLUMN \"Parent\" RELATION('<MEMORY>', DUAL 'Sub-memories' 'sub_memories') COMMENT 'The memory this one makes more precise. Empty on a memory of the first level.'",
 "page_layout": {"main": [
   {"type": "title"},
   {"type": "properties", "sections": [
     {"name": "About", "properties": [{"property": "Description"}, {"property": "Entity"}, {"property": "Links", "visibility": "hide_if_empty"}, {"property": "External links", "visibility": "hide_if_empty"}, {"property": "Parent", "visibility": "hide_if_empty"}, {"property": "Sub-memories", "visibility": "hide_if_empty"}]},
     {"name": "Trace", "properties": [{"property": "Origin", "visibility": "hide_if_empty"}, {"property": "Last session", "visibility": "hide_if_empty"}, {"property": "Last repo", "visibility": "hide_if_empty"}, {"property": "Modified"}, {"property": "Modified by"}]}]},
   {"type": "editor"}, {"type": "discussions"}]}}
```

**Check the answer before you go on**: the schema holds `Parent` and `Sub-memories`, and no `Parent 1` or `Sub-memories 1`.

### 1.4 `update-data-source`, the links and the page layout of Entities, in one call

```json
{"data_source_id": "collection://<ENTITIES>",
 "statements": "ADD COLUMN \"Links\" RELATION('<ENTITIES>', DUAL 'Links' 'Links') COMMENT 'Every entity it touches. One field, seen on both sides.'",
 "page_layout": {"main": [{"type": "title", "pinnedProperties": ["Type"]}, {"type": "property", "property": "Description"}],
   "sidebar": [{"type": "properties", "sections": [
     {"name": "About", "properties": [{"property": "Links"}, {"property": "External links", "visibility": "hide_if_empty"}]},
     {"name": "By type", "properties": ["<BY TYPE>"]},
     {"name": "Trace", "properties": [{"property": "Origin", "visibility": "hide_if_empty"}, {"property": "Last session", "visibility": "hide_if_empty"}, {"property": "Last repo", "visibility": "hide_if_empty"}, {"property": "Modified"}, {"property": "Modified by"}]}]}],
   "tab": {"modules": [{"type": "editor"}, {"type": "discussions"}],
     "views": [{"name": "MEMORY", "dataSourceUrl": "collection://<MEMORY>", "thisPageRelation": "Entity",
       "filter": {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Parent", "propertyType": "relation", "operator": "is_empty"}]}}]}}}
```

**Check the answer before you go on**: the schema holds `Links`, with a `propertyUrl`, and no `Links 1`. Notion documents this statement nowhere; the words after `DUAL` must be the column's own name, capitals included. A `cover` that Notion adds to a layout is normal.

Then `update-view` on that tab, whose address the `fetch` of the database Entities gives in `savedViews`:

```json
{"view_id": "<the address, view://…>", "configure": "SORT BY \"Name\" ASC; SHOW \"Name\", \"Description\"; WIDTH \"Name\" 280, \"Description\" 620; WRAP CELLS true; ICON \"icons/bookmark_purple\""}
```

`views` is sent once: each time, it adds a tab. A base that has its `Links` and no such tab gets this call without `statements`. If Notion refuses the tab (plans below Business are untried), send its two modules at the end of `main`, without `tab`, and say so.

### 1.5 `create-database`, Tasks

```json
{"parent": {"type": "page_id", "page_id": "<CONTAINER>"}, "title": "Tasks",
 "schema": "CREATE TABLE (\"Name\" TITLE, \"Status\" STATUS('to do':gray:to_do, 'doing':blue:in_progress, 'done':green:complete), \"Due\" DATE, \"Entity\" RELATION('<ENTITIES>'))"}
```

### 1.6 The views of Entities

In this order: it is that of the tabs. First `update-view`, on the view that Notion made with the database: the only one in its `fetch`.

```json
{"view_id": "<DEFAULT_VIEW>", "name": "All",
 "configure": "GROUP BY \"Type\" HIDE EMPTY; SORT BY \"Name\" ASC; SHOW \"Name\", \"Description\", \"Links\", \"Modified\"; WIDTH \"Name\" 260, \"Description\" 460, \"Links\" 320; WRAP CELLS true; ICON \"icons/grid_purple\""}
```

Then `create-view`, once for each type of the workspace, `<FIELDS>` as in the table:

```json
{"database_id": "<ENTITIES_DB>", "data_source_id": "<ENTITIES>", "name": "<VIEW>", "type": "table",
 "configure": "FILTER \"Type\" = \"<TYPE>\"; SORT BY \"Name\" ASC; SHOW \"Name\", \"Description\", <FIELDS> \"Links\"; WIDTH \"Name\" 260, \"Description\" 460, \"Links\" 320; WRAP CELLS true; ICON \"icons/<ICON>_purple\""}
```

| `<VIEW>` | `<TYPE>` | `<ICON>` | `<FIELDS>`, each followed by a comma |
|---|---|---|---|
| Projects | `project` | `rocket` | `"project.kind", "project.status", "project.drive",` and before `SORT BY`: `GROUP BY "project.status" HIDE EMPTY ORDER "active", "planned", "on hold", "done", "dropped", EMPTY;` |
| Organizations | `organization` | `city` | `"organization.relation", "organization.sector", "organization.domain",` |
| People | `person` | `user` | `"person.relation", "person.role", "person.email",` |
| Deals | `deal` | `target` | the board below |
| Missions | `mission` | `flag` | `"mission.active",` |
| Finance | `finance` | `credit-card` | none |
| Property | `real_estate` | `home` | none |
| Admin | `admin` | `archive` | none |
| Health | `health` | `first-aid-kit` | none |
| Repositories | `repository` | `code` | `"repository.github",` |

A field of their trade goes with those of its type. Deals follow their stage, in an order that Notion does not keep unless it is written:

```json
{"database_id": "<ENTITIES_DB>", "data_source_id": "<ENTITIES>", "name": "Deals", "type": "board",
 "configure": "FILTER \"Type\" = \"deal\"; GROUP BY \"deal.stage\" SHOW EMPTY ORDER \"lead\", \"proposal\", \"won\", \"lost\", EMPTY; SORT BY \"deal.last_contact\" ASC; SHOW \"Name\", \"deal.amount\", \"deal.last_contact\"; ICON \"icons/target_purple\""}
```

## 2. Where others write too

`update-data-source`, on Entities, Memory and Tasks; on Memory, `; ADD COLUMN \"Created by\" CREATED_BY COMMENT 'Whose memory it is: they alone change it. Notion fills it.'` follows in the same `statements`.

```json
{"data_source_id": "collection://<ENTITIES>", "statements": "ADD COLUMN \"Access\" PEOPLE COMMENT 'Who may open it. It opens and closes nothing until a rule of Notion rests on it.'"}
```

## 3. An option that a field does not have

`update-data-source`, with **every** option, those that are there and the new one; the values on the pages stay: `"statements": "ALTER COLUMN \"Type\" SET SELECT('organization':blue, …, '<the new one>':gray)"`, and `SET MULTI_SELECT(…)` for a field that takes several.
