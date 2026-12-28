---
name: doctor
description: "Checks the brain's health, as gbrain doctor does: compares each binding with its pack and the live workspace (identity, stale ids, schema drift, icons, the wikis recorded, rows missing a required field, Sensitive rows open to a group, catch-all rows), says what waits for a person and what grew old (decisions to accept, decisions, facts and timeline rows not carried into a compiled truth, pages past their review), checks this repository's abrain lines and settings, and lists what differs, with each fix. Typed as /abrain:doctor; the bare /doctor stays Claude Code's own checkup."
disable-model-invocation: true
argument-hint: "[--connection <name>] [--dry-run]"
---

# doctor

GBrain's `gbrain doctor` checks a brain's health and gives the fix of each finding (https://github.com/garrytan/gbrain/blob/555ccfb/docs/tutorials/company-brain.md?plain=1#L72); this is abrain's counterpart, for a Notion brain. Anyone runs it, at any time. It only reads Notion: nothing is written there, on this machine only the alias table is refreshed (step 3), and `--dry-run` changes nothing. It is typed `/abrain:doctor`: the bare `/doctor` is Claude Code's own setup checkup.

**Notes.** The plugin's hook answers the command, and each Notion read below, with a note that begins `abrain doctor`. The notes hold the comparison: the first one the local findings and the reads to make, each later one the findings of its read. A result the hook has read whole may come back short, saying what was compared and what was not: the same call sent again returns it whole, when a finding needs more than its note.

## Steps

1. Read the first note: each binding's local findings, this repository's section, and the reads for each bound connection.
2. For each bound connection, make every read the first note lists, in its order: `notion-get-self`, the settings page, then each database (`notion-fetch` of the id the note gives: its result holds the schema, the views and the icon), then each wiki and each page it names. A note that names a `collection://` fetch for a schema the result lacked, or a page to fetch, adds that read. A database whose fetch Notion refuses as « not found », while the query of its rows in step 3 answers, is closed to this person by the company's rights and is not missing: the report names those in one line, and says that the doctor of someone who can open them compares them.
3. For each record database of that connection, `notion-query-data-sources` in rows mode, limit 100, on its data source (Timeline / Evidence sorted as the note says); then fetch the rows its note names as a sample (no query returns a row's icon). Those the note gives with « limit 1 » (the Agents registry, the Inbox) take that one row: it tells a database closed to this person from a missing one. Then each entity database's query the first note names for the alias table (push-based context), and each next page a later note names: their notes refresh the table, never a row audit.
4. Then what waits for a person: each query the note of `notion-get-self` gives, its `data` unchanged and in its order, each query a database's note adds for its expired pages, and each page a note asks for its last edit. A query Notion refuses is reported with its reason.
5. The comparison is complete when every read of steps 2 to 4 has its note, or its refusal in the report.

## End

The report, by connection, in the notes' words:

- **A workspace newer than this Mac's plugin**, or **a build stopped halfway**, when a note says so: first, with what it says to do.
- **Repository:** the abrain lines' markers and format, whether Claude reads the file that holds them, the agent against the origin (or a person's folder), its registry row and whether it is Enabled, each entity line against the alias table, the settings keys, and a `disableClaudeAiConnectors: true` in this repository's settings, each with its fix as the first note gives it.
- **Binding:** identity, stale ids, local problems, the wikis and the bootstrap page the binding records or lacks. A stale binding, or one that lacks a wiki its settings page names, is rebuilt by `/abrain:connect`.
- **Schema:** each difference from the pack, with its fix statement where the note gives one. A view the binding does not list, a database in the trash, and an entity database with no page template, a wiki the next build stops on or asks about, as the notes name them. The admin's `/abrain:build-workspace` or `/abrain:module` run again adds what is missing; a changed type or an undeclared property is the admin's decision.
- **Icons:** each database or page whose icon is missing or differs from the pack's, with its fix (a database's is set by the admin, in the app or through Notion's REST API); the settings page's pack version when it is older than the plugin's; the rows with no icon on the sample, as the notes count them.
- **Rows:** rows missing a required field, Sensitive rows open to a group (each is a person's correction), rows filed under the catch-all, and sources with no link to their original. A kind of row that keeps arriving at the catch-all is the sign the pack needs a type (`/abrain:add-entity-type`).
- **Waiting for a person, and age:** first in the report when there is any, a few lines with the notes' links: the decisions waiting for a yes, the decisions, facts and timeline rows not yet carried into a compiled truth, the pages with a timeline row later than their last review, the pages past their review. The databases whose review period is not on, in one line: the admin adds Notion's Verification property (Business or Enterprise plan). A last edit is a floor: any edit moves it, so it never proves that a page is up to date.

Where a query returned its first rows only, the report says so.
