---
name: connect
description: "Binds this machine to the connected Notion workspaces: reads each one's settings page (its databases, wikis and bootstrap page) and Agents registry into a local binding file. Creates nothing in Notion."
disable-model-invocation: true
argument-hint: "[--connection <name>] [--parent <page>] [--dry-run]"
---

# connect

Each person runs it once per machine, and again when a workspace's settings or its Agents registry change. It binds every Notion connection the session holds, whatever the person named it, or the one `--connection` names. It reads Notion and writes one binding file per connection on this machine; it writes nothing in Notion.

**Notes.** The plugin's hook answers the command, and each Notion read below, with a note that begins `abrain connect`. The notes hold the deterministic part: what each read gave, what is still to read, and the binding file the hook writes. The binding is the hook's to write.

## Steps

1. Read the first note: the connections to bind, the binding folder, whether this is a dry run.
2. For each connection it names, or, when it names none, for each server of this session that has a `notion-get-self` tool (search where tools load on demand), in order:
   1. Find the connection's tools (`mcp__[connection]__notion-get-self`). A named connection whose tools are absent is not connected in this session: record it and go to the next connection.
   2. `notion-get-self`, then `notion-get-tool-access`, whose features reported as not available go to the end report.
   3. `notion-fetch` of the settings page the first note gives, on a machine already bound. With none given, or one Notion refuses, `notion-search` for "abrain settings" (`page_size` 50, no `page_url`: that page may sit beside the parent page, in « Agents »), then `notion-fetch` of each page found, as the notes name them. The one bound is the workspace `--parent` names, else the one this machine is bound to; with neither, a workspace that holds several such pages stops and asks for `--parent`. A search may miss a page: the notes then name the pages that would list it. When none is found, their last words say what the person does, and go in the report as they are; then the next connection.
   4. `notion-query-data-sources` in rows mode, limit 100, on the Agents registry data source the note names, then each page its note names.
   5. Once the binding is written, each `notion-query-data-sources` the note names for the alias table (push-based context: the prompt hook's pointer lines), then each next page a later note names, until a note says the table is complete; and each `notion-fetch` it names of a database beyond the pack: one Notion refuses as « not found » is closed to this person, stays in the binding, and leaves nothing to do.
   A connection is done when a note says its binding is written and its alias table complete, or why the binding is not written.

   The binding records the wikis and the Brain manual's bootstrap page the settings page names: each wiki's page and data source under `wikis`, so that `ingest` writes a wiki page by its data source, and the bootstrap page under `pages.bootstrap`; the company's main wiki is its wiki page. They are never looked up by their title: a workspace may hold another structure. The note that writes the binding says which wikis it records and which it lacks, with the fix.
3. With `--dry-run`, the notes say what each binding would hold, and no file is written.

## End

A workspace a note says was built by a newer abrain comes first, with the update it asks for: this Mac's plugin comes before the binding. Then one line per connection: bound (the file, its databases and agents, the wikis and the bootstrap page it records or lacks, the problems the note names, the plan features not available, and the start-up text's room for the perimeters when the note says they are shortened), not connected in this session, or not set up. The guard reads a new binding at once; the start-up text names it from the next session. For each connection bound, the line ends with the search server's sign-in, which the person runs once in a terminal so that searches run as them and no session asks again: `ABRAIN_BINDING_PATH="${user_config.binding_path}" python3 "${CLAUDE_PLUGIN_ROOT}/servers/notion_search.py" login --connection <connection>`, which checks first that the macOS Keychain answers; the same line with `status` in place of `login --connection <connection>` says which connections are signed in.
