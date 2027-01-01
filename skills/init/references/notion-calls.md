# The calls that make the bases

Each was sent to Notion as written here and gave what is said: copy it, fill the placeholders, change nothing else. They need no reading of Notion's Markdown specification first. `create-database` stands for `mcp__<connection>__notion-create-database`, and so on.

| Placeholder | What it is |
|---|---|
| `<CONTAINER>` | the page that holds the bases |
| `<ENTITIES_DB>` | the database Entities: `database url="…/p/<ENTITIES_DB>"` in the answer of 1.1 |
| `<ENTITIES>`, `<MEMORY>`, `<TASKS>` | the data sources: `collection://<ENTITIES>` in the same answers, with their dashes |
| `<TEMPLATE>`, `<TEMPLATE_MEMORY>` | the pages that 2.1 and 2.2 make |
| `<CURRENCY>` | the person's, [in Notion's word](https://developers.notion.com/reference/property-object#number): `euro`, `dollar`, `pound`, `franc`, `yen`… |

## 1. The bases

One after the other: each needs an id of the one before.

### 1.1 `create-database`, Entities

```json
{"parent": {"type": "page_id", "page_id": "<CONTAINER>"}, "title": "Entities",
 "schema": "CREATE TABLE (\"Name\" TITLE, \"Description\" RICH_TEXT COMMENT 'One sentence: what this is. Required.', \"Type\" SELECT('organization':blue, 'project':green, 'person':yellow, 'deal':orange, 'repository':pink), \"Access\" PEOPLE COMMENT 'Who may open it. It opens and closes nothing until a rule of Notion rests on it.', \"External links\" RICH_TEXT COMMENT 'Pages of other Notion workspaces that speak of the same thing, or that this one leans on.', \"Origin\" RICH_TEXT, \"Last session\" RICH_TEXT, \"Last repo\" RICH_TEXT, \"Modified\" LAST_EDITED_TIME, \"Modified by\" LAST_EDITED_BY, \"organization.relation\" MULTI_SELECT('us':blue, 'client':green, 'prospect':yellow, 'partner':purple, 'supplier':orange, 'competitor':red, 'other':gray), \"organization.sector\" RICH_TEXT, \"organization.domain\" URL, \"person.relation\" MULTI_SELECT('team':blue, 'client':green, 'prospect':yellow, 'partner':purple, 'supplier':orange, 'other':gray), \"person.role\" RICH_TEXT, \"person.email\" EMAIL, \"project.kind\" SELECT('client project':blue), \"project.status\" SELECT('planned':gray, 'active':blue, 'on hold':yellow, 'done':green, 'dropped':red), \"project.drive\" URL, \"deal.stage\" SELECT('lead':gray, 'proposal':yellow, 'won':green, 'lost':red), \"deal.amount\" NUMBER FORMAT '<CURRENCY>', \"deal.last_contact\" DATE, \"mission.active\" CHECKBOX, \"repository.github\" URL)"}
```

These are the types of a company. In a personal workspace, replace the `Type` column alone: `"Type" SELECT('organization':blue, 'person':yellow, 'mission':purple, 'project':green, 'finance':orange, 'real_estate':brown, 'admin':gray, 'health':red, 'repository':pink)`.

Their trade: their kinds in place of `client project`, and each field as a last column, `"film.rushes" URL`, with its line at the end of « By type » in 1.2.

### 1.2 `update-data-source`, the links and the page layout, in one call

```json
{"data_source_id": "collection://<ENTITIES>",
 "statements": "ADD COLUMN \"Links\" RELATION('<ENTITIES>', DUAL 'Links' 'Links') COMMENT 'Every entity it touches. One field, seen on both sides.'",
 "page_layout": {"main": [
   {"type": "title", "pinnedProperties": ["Type"]},
   {"type": "properties", "sections": [
     {"name": "About", "properties": [{"property": "Description"}, {"property": "Links"}, {"property": "External links", "visibility": "hide_if_empty"}, {"property": "Access", "visibility": "hide_if_empty"}]},
     {"name": "By type", "properties": [
       {"property": "organization.relation", "visibility": "hide_if_empty"}, {"property": "organization.sector", "visibility": "hide_if_empty"}, {"property": "organization.domain", "visibility": "hide_if_empty"},
       {"property": "person.relation", "visibility": "hide_if_empty"}, {"property": "person.role", "visibility": "hide_if_empty"}, {"property": "person.email", "visibility": "hide_if_empty"},
       {"property": "project.kind", "visibility": "hide_if_empty"}, {"property": "project.status", "visibility": "hide_if_empty"}, {"property": "project.drive", "visibility": "hide_if_empty"},
       {"property": "deal.stage", "visibility": "hide_if_empty"}, {"property": "deal.amount", "visibility": "hide_if_empty"}, {"property": "deal.last_contact", "visibility": "hide_if_empty"},
       {"property": "mission.active", "visibility": "hide_if_empty"},
       {"property": "repository.github", "visibility": "hide_if_empty"}]},
     {"name": "Trace", "properties": [{"property": "Origin", "visibility": "hide_if_empty"}, {"property": "Last session", "visibility": "hide_if_empty"}, {"property": "Last repo", "visibility": "hide_if_empty"}, {"property": "Modified"}, {"property": "Modified by"}]}]},
   {"type": "editor"}, {"type": "discussions"}]}}
```

**Check the answer before you go on**: the schema holds `Links`, with a `propertyUrl`, and no `Links 1`. Notion documents this statement nowhere; the words after `DUAL` must be the column's own name, capitals included. A `cover` that Notion adds to the layout is normal, here and in 1.4.

### 1.3 `create-database`, Memory

```json
{"parent": {"type": "page_id", "page_id": "<CONTAINER>"}, "title": "Memory",
 "schema": "CREATE TABLE (\"Name\" TITLE, \"Description\" RICH_TEXT COMMENT 'One sentence: what it says. Required.', \"Entity\" RELATION('<ENTITIES>') COMMENT 'The one entity it is kept with, on a sub-memory too.', \"Links\" RELATION('<ENTITIES>') COMMENT 'Every other entity it touches.', \"Access\" PEOPLE COMMENT 'Who may open it. It opens and closes nothing until a rule of Notion rests on it.', \"External links\" RICH_TEXT COMMENT 'Pages of other Notion workspaces that speak of the same thing, or that this one leans on.', \"Origin\" RICH_TEXT, \"Last session\" RICH_TEXT, \"Last repo\" RICH_TEXT, \"Created by\" CREATED_BY COMMENT 'Whose memory it is: they alone change it. Notion fills it.', \"Modified\" LAST_EDITED_TIME, \"Modified by\" LAST_EDITED_BY)"}
```

### 1.4 `update-data-source`, the tree of memories and the page layout

```json
{"data_source_id": "collection://<MEMORY>",
 "statements": "ADD COLUMN \"Parent\" RELATION('<MEMORY>', DUAL 'Sub-memories' 'sub_memories') COMMENT 'The memory this one makes more precise. Empty on a memory of the first level.'",
 "page_layout": {"main": [
   {"type": "title"},
   {"type": "properties", "sections": [
     {"name": "About", "properties": [{"property": "Description"}, {"property": "Entity"}, {"property": "Links", "visibility": "hide_if_empty"}, {"property": "Access", "visibility": "hide_if_empty"}, {"property": "External links", "visibility": "hide_if_empty"}, {"property": "Parent", "visibility": "hide_if_empty"}, {"property": "Sub-memories", "visibility": "hide_if_empty"}]},
     {"name": "Trace", "properties": [{"property": "Origin", "visibility": "hide_if_empty"}, {"property": "Last session", "visibility": "hide_if_empty"}, {"property": "Last repo", "visibility": "hide_if_empty"}, {"property": "Created by"}, {"property": "Modified"}, {"property": "Modified by"}]}]},
   {"type": "editor"}, {"type": "discussions"}]}}
```

**Check the answer before you go on**: the schema holds `Parent` and `Sub-memories`, and no `Parent 1` or `Sub-memories 1`.

### 1.5 `create-database`, Tasks

```json
{"parent": {"type": "page_id", "page_id": "<CONTAINER>"}, "title": "Tasks",
 "schema": "CREATE TABLE (\"Name\" TITLE, \"Status\" STATUS('to do':gray:to_do, 'doing':blue:in_progress, 'done':green:complete), \"Due\" DATE, \"Entity\" RELATION('<ENTITIES>'), \"Access\" PEOPLE COMMENT 'Who may open it. It opens and closes nothing until a rule of Notion rests on it.')"}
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
| Repositories | `repository` | `code` | `"repository.github", "Access",` |

A field of their trade goes with those of its type. Deals follow their stage, in an order that Notion does not keep unless it is written:

```json
{"database_id": "<ENTITIES_DB>", "data_source_id": "<ENTITIES>", "name": "Deals", "type": "board",
 "configure": "FILTER \"Type\" = \"deal\"; GROUP BY \"deal.stage\" SHOW EMPTY ORDER \"lead\", \"proposal\", \"won\", \"lost\", EMPTY; SORT BY \"deal.last_contact\" ASC; SHOW \"Name\", \"deal.amount\", \"deal.last_contact\"; ICON \"icons/target_purple\""}
```

## 2. The template that gives each entity its MEMORY

### 2.1 `create-pages`

```json
{"parent": {"type": "data_source_id", "data_source_id": "<ENTITIES>"}, "allow_async": false,
 "pages": [{"as_template": true, "properties": {"Name": "Entity"}}]}
```

The `fetch` of the database gives its name; the answer of an `update-data-source` may call it « Untitled », in the app's language: it is the same one.

### 2.2 `create-pages`

```json
{"parent": {"type": "page_id", "page_id": "<TEMPLATE>"}, "allow_async": false, "pages": [{"icon": "icons/bookmark_purple", "properties": {"title": "MEMORY"}}]}
```

The template "Entity" itself gets no icon: Notion copies it to every new entity (seen in a workspace), whose icon is the person's choice.

### 2.3 `create-view`

The filter names the template itself: Notion puts each new entity in its place.

```json
{"parent_page_id": "<TEMPLATE_MEMORY>", "data_source_id": "<MEMORY>", "name": "MEMORY", "type": "table", "show_data_source_title": false,
 "configure": "FILTER \"Entity\" = \"<TEMPLATE>\" AND \"Parent\" IS EMPTY; SORT BY \"Name\" ASC; SHOW \"Name\", \"Description\"; WIDTH \"Name\" 280, \"Description\" 620; WRAP CELLS true"}
```

## 3. An entity made by hand, which has no MEMORY

`update-page`: it adds the template's content under what the page holds. To make an entity: [as the skill memory says](../../memory/references/entity.md).

```json
{"page_id": "<entity>", "command": "apply_template", "template_id": "<TEMPLATE>", "allow_async": false}
```

## 4. An option that a field does not have

`update-data-source`, with **every** option, those that are there and the new one; the values on the pages stay: `"statements": "ALTER COLUMN \"Type\" SET SELECT('organization':blue, …, '<the new one>':gray)"`, and `SET MULTI_SELECT(…)` for a field that takes several.
