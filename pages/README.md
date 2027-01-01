# Pages for agents without abrain

One page per workspace, `index.md`, and one line that leads to it, set where an agent looking for memories passes: the `MEMORY` page of each entity and the descriptions of the two bases. Not on the cards. `init` creates them and brings them up to date.

## The title

`AGENTS WITHOUT ABRAIN: READ THIS FIRST`

## The line

The same sentence everywhere, `INDEX_URL` being the address of the page:

```
AGENTS WITHOUT ABRAIN: READ THIS FIRST, before you answer from these bases or write in them: INDEX_URL
```

## The text of the page

`index.md` holds placeholders. This fills them and prints the page, with the ready query as the start text of the plugin has it, which is the one copy (`prepare.py` is `skills/init/scripts/prepare.py`, run as the skill « init » says):

```bash
prepare.py guide --entities <ENTITIES> <address of its database> --memory <MEMORY> <address of its database> \
  --tasks <address of its database> --template <TEMPLATE> --types "<the options of Type, read from the workspace>" \
  --own "<name>" <address> --sentence "<sentence>"
```

The `fetch` of the container shows each database with its address and its data source. In the page, what a person or an agent opens is a link; an id stays in the calls alone. `--own` is the organization whose `organization.relation` holds `us`: leave it out where there is none, and the page is printed without what stands between `{{#OWN}}` and `{{/OWN}}`, which its query never shows there. The sentence is « For any agent that does not have abrain: read this first. » in the person's language. `PAGE_ID` in the calls is for the agent that reads: it stays.

## Making them

After the bases and the template "Entity". `<CONTAINER>` is the page that holds the bases.

1. The index, at the top of the container. Its address in the answer is `INDEX_URL`.

```json
{"parent": {"type": "page_id", "page_id": "<CONTAINER>"}, "position": {"type": "start"}, "allow_async": false,
 "pages": [{"icon": "icons/directional-sign_purple", "properties": {"title": "AGENTS WITHOUT ABRAIN: READ THIS FIRST"}, "content": "<the text of the page>"}]}
```

Tool: `create-pages`.

2. The line in the description of Entities, then of Memory (`update-data-source`). The call replaces the description: `fetch` the data source first and keep what a person wrote there.

```json
{"data_source_id": "collection://<ENTITIES>", "description": "<the line>"}
```

3. The line at the top of the `MEMORY` page of each entity that exists already: the template gives them nothing. List them 100 at a time (rows mode, `start_cursor`). For each, `fetch` the entity, `fetch` its `MEMORY` sub-page, and make the call of 4 on that page where the line is missing. An entity without that sub-page gets it first (call 3 of `skills/init/references/notion-calls.md`).

4. Last, the line at the top of the `MEMORY` page of the template "Entity" (`update-page`).

```json
{"page_id": "<TEMPLATE_MEMORY>", "command": "insert_content", "position": {"type": "start"}, "content": "<the line>", "allow_async": false}
```

A template whose `MEMORY` has the line means that 3 is done: entities are not opened again to look for it.

## Bringing them up to date

`fetch` the container, take its child page of that title, `fetch` it and compare its "Guide version" with that of the text `prepare.py guide` prints: the number of the plugin, then a mark of the text. When either differs, or the page does not name their own organization or one of the types, write it again with the whole text printed, never a patch: the mark vouches for all of it. A page with a higher number stays, and it is this plugin that needs its update.

**What people added stays.** `update-page` replaces the whole page, so send theirs with it, word for word, as the `fetch` shows it (its `<mention>` and `<page>` tags as they are, `<code>` as backquotes):

- what stands above the guide's first line, which is the sentence of `--sentence` in italics, or below its last one, « End of abrain's guide… ». In a page of 1.0.0, that sentence in italics is alone on its line, the version coming in the next paragraph: it is abrain's own all the same. Its last line is « Delete nothing and move nothing to the trash… »;
- each section, from its title to the next, whose title is not in the text printed: somebody wrote it between ours. It goes below the last line.

```json
{"page_id": "<INDEX>", "command": "replace_content", "new_str": "<theirs that stood above, the text printed, then the rest of theirs>", "allow_async": false}
```

Done when a new `fetch` shows the version printed, once, and every sentence of theirs. The page keeps its address, so the lines that lead to it stay right. Only what a person changed inside our own sections is replaced: say so when you see one, Notion's page history keeps it.

`fetch` returns bold and code as HTML tags: compare the version, not the text.
