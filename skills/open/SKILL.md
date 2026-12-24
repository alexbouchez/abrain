---
name: open
description: "Opens an imported company project: lists its rows still private to the owner, with the import's level estimates and Drive links; with --apply, sets the project's Access and widens them."
disable-model-invocation: true
argument-hint: "<project> | --entities <database> [--to internal|<group name>] [--estimates <file>] [--except <id>,<id>] [--connection <name>] [--apply]"
---

# open

The workspace owner runs it, project by project, and entity database by entity database, after an import that wrote every company row private to the owner; opening widens a project and its rows to the project's audience. A workspace that never imported has no use for it. Without `--apply` it only lists.

**Notes.** The plugin's hook answers the command, and each Notion read below, with a note that begins `abrain open`. The notes hold the selection: the target Access, the rows to widen, the rows kept with their reason, and the Drive links of each page. A row is widened only when a note lists it to widen.

## Steps

1. Read the first note: the target Access, the estimates, the reads. A note that ends the command (not the owner, a project that stays private, wrong arguments) is the report.
2. **Target and project.** With `--to <group name>`, `notion-get-groups` with that name. With a project: find its row in Projects by `notion-search` on its name, or take the address given, and `notion-fetch` it. Its own Access is not touched yet.
3. **Rows.** For each database the first note lists: `notion-query-data-sources` in rows mode, limit 100, filtered on Projects containing the project's page and Access containing the owner. Sources comes first, without the filter on Access: its note says whether the project's own row is to widen, or kept because a source of it is Sensitive. With `--entities`, the one database it names, filtered on Access containing the owner.
4. **Widen** (`--apply` only), once every database of step 3 has its note, since a later note can keep a row an earlier one listed. The project's own row first, when its note says so. For each row a note lists to widen: `notion-fetch` it, so the hook lists its Drive links, then `notion-update-page`, command `update_properties`, Access set to the target. When a query returned 100 rows, query again after widening them: the rows widened no longer match.
5. Opening is done when every database of step 3 has its note and, with `--apply`, every row listed to widen has been updated or refused.

## End

Per database: rows widened, rows kept with their reason. The Drive links of each widened page: its new readers learn the file exists, and Drive's own sharing is changed by a person on Drive. A Sensitive row is widened one at a time later, with the guard's warning; a refused update, with the guard's reason.
