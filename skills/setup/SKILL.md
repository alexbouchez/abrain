---
name: setup
description: "Sets up an agent's repository from what the agent is assigned: writes the abrain lines (the agent id, the workspace, a link per entity the agent is tied to) in the instruction file Claude Code reads, records the agent and those entities in the Agents registry, turns Claude Code's automatic memory off and, when the marketplace is known, enables abrain in the repository's settings. A re-run keeps what is recorded; --entity adds an entity, --untie removes one."
disable-model-invocation: true
argument-hint: "[--connection <name>] [--entity <entity page URL or name>]... [--untie <entity page URL or name>]... [--highest-level private|shared|internal] [--dry-run]"
---

# setup

The person who starts an agent runs it once, in the agent's repository, after `/abrain:connect`, naming what the agent is assigned: one `--entity` per entity, of any type the workspace holds (a project, a client, a product, a dossier, a person, a deal, a tool), or none. A collaborator's clone or a second machine runs `/abrain:connect` only, never setup: the lines and the settings come with the clone. No session needs setup: a folder where it never ran is its person's, and abrain serves it all the same.

The agent id comes from the repository's origin address, and the folder is an agent only once its abrain lines name that id. A repository with no origin gets the lines without an agent id (the entity pointers and the settings) and no registry row; what is written from it stays its person's. Run again, setup keeps the entities the lines hold and the scope a person set on the registry row (May write, Highest level, Enabled, Access): `--entity` adds an entity, `--untie` removes one, `--highest-level` counts only when the agent is first registered (a person changes it later, on the row in Notion), and a disabled agent is never ticked again.

**Notes.** The plugin's hook answers the command, and each Notion read below, with a note that begins `abrain setup`. The hook writes the repository's files. `.claude/settings.json` gets `autoMemoryEnabled: false` at once and, when the binding names the marketplace abrain is installed from, `enabledPlugins` with abrain on; enabling it installs nothing. The abrain lines go to the instruction file Claude Code reads: `CLAUDE.md`, `.claude/CLAUDE.md` when it is the only one, or `AGENTS.md` when `CLAUDE.md` only imports it or is absent, through a link to its target and never out of the repository. They are written once every entity named is read and, when the repository holds no lines yet, once the Agents registry query has answered, since a row may already hold this agent's entities. They name no connection: each machine finds its own.

## Steps

1. Read the first note: the agent id or why there is none, the workspace, the entities kept, added and untied, the settings written, and what the lines wait for. A note that says nothing was written ends the command there.
2. With `--entity`: for each entity still waiting, take the address given, or find its row by `notion-search` on its name in the entity databases the first note lists (several equal matches: ask which one), then `notion-fetch` it through the connection of its workspace. An entity of the other workspace is fetched through that workspace's connection and gets its own line; the registry row records only this workspace's entities. Each note says which entity the row is and what still waits.
3. With an agent id: `notion-query-data-sources` in rows mode on the Agents registry data source the notes name, filtered on Agent id equal to this agent's id. Its note says what comes next:
   - a `notion-fetch` of each of the row's entities whose title the alias table lacks, when the repository held no lines;
   - with no row, `notion-create-pages` under that data source with exactly the properties and the icon the note gives, and `"allow_async": false`;
   - with a row, `notion-update-page` on it, command `update_properties`, with exactly the properties the note gives, and `"allow_async": false`;
   - for a row that is not Enabled, no call: the agent stays disabled.
4. Setup is done when a note says the agent is in the binding, or, for a disabled agent or a folder with no agent id, once a note says the lines are written. With `--dry-run`, steps 2 and 3 read only, nothing is written, and the command is done after the query.

## End

- The agent id, or why there is none.
- The instruction file and how it changed, with the entity pages it links, and the note's warning when Claude does not read that file.
- `.claude/settings.json`, and whether `enabledPlugins` was written or why not.
- The registry row as a Notion link, and whether it is Enabled; the binding.
- What to commit: the instruction file and `.claude/settings.json`. What each collaborator does: install abrain at project scope (`claude plugin install abrain@<marketplace> --scope project`), then `/abrain:connect`.
- What the lines cost each session, as the note gives it.

The abrain lines and the settings take effect from the next session.
