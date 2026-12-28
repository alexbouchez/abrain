---
name: setup
description: "Sets up an agent's repository: asks what the agent works on and what it writes alone, shows a summary, and on the person's yes writes the abrain lines (the agent id, the workspace, a link per entity the agent is tied to) in the instruction file Claude Code reads, records the agent and those entities in the Agents registry, turns Claude Code's automatic memory off and, when the marketplace is known, enables abrain in the repository's settings. A re-run keeps what is recorded; --entity adds an entity, --untie removes one."
disable-model-invocation: true
argument-hint: "[--connection <name>] [--entity <entity page URL or name>]... [--untie <entity page URL or name>]... [--writes nothing|projects|keep|<field>] [--highest-level private|shared|internal] [--confirm <code>] [--dry-run]"
---

# setup

The person who starts an agent runs it once, in the agent's repository, after `/abrain:connect`, and answers two questions: what the agent works on (pages of any entity type: a project, a client, a product, a dossier, a person, a deal, a tool, or none), and what it writes alone. `--entity`, one per page, and `--writes` answer them in advance. A collaborator's clone or a second machine runs `/abrain:connect` only, never setup: the lines and the settings come with the clone. No session needs setup: a folder where it never ran is its person's, and abrain serves it all the same.

The agent id comes from the repository's origin address, and the folder is an agent only once its abrain lines name that id. A repository with no origin gets the lines without an agent id (the entity pointers and the settings) and no registry row; what is written from it stays its person's. Run again, setup keeps the entities the lines hold and the scope a person set on the registry row (May write, Highest level, Enabled, Access): `--entity` adds an entity, `--untie` removes one, and a disabled agent is never ticked again. What it writes alone changes only by the person's choice here (`--writes keep`, « As it is today », leaves it), and never follows from its links. An agent registered before this choice existed goes on as it was.

**Notes.** The plugin's hook answers the command, and each Notion read below, with a note that begins `abrain setup`. Nothing is written before the person's yes to the summary, in Notion or in the repository. Then comes the registry row and, once it is written, the hook writes the repository's files. `.claude/settings.json`, which the whole repository shares, gets `autoMemoryEnabled: false`, so that Claude Code's own memory is off there for everyone who works in it, with abrain or without, and, when the binding names the marketplace abrain is installed from, `enabledPlugins` with abrain on; enabling it installs nothing. The abrain lines go to the instruction file Claude Code reads: `CLAUDE.md`, `.claude/CLAUDE.md` when it is the only one, or `AGENTS.md` when `CLAUDE.md` only imports it or is absent, through a link to its target and never out of the repository. They name no connection: each machine finds its own.

## Steps

1. Read the first note: the agent id or why there is none, the workspace, the entities kept, added and untied. A note that says nothing was written ends the command there. With an agent id, it names the next call: `notion-query-data-sources` in rows mode on the Agents registry, filtered on Agent id.
2. The next note gives the questions the person has not answered with a flag. Before asking what the agent works on, find by `notion-search` up to three pages this repository is about, and give their exact titles as options. Explain the questions in the person's language, then ask them with AskUserQuestion, texts and labels word for word: the hook reads the answers. Never answer for the person, and never choose what the agent writes alone from what the repository seems to need.
3. For each entity still waiting, take the address given, or find its row by `notion-search` on its name in the entity databases (several equal matches: ask which one), then `notion-fetch` it through the connection of its workspace. An entity of the other workspace gets its own line; the registry row records only this workspace's entities, and no right goes over the other's. When the repository held no lines, a note may also name entities of the registry row to fetch for their titles.
4. The summary comes as one more question. Say in the person's language what it means, Claude Code's own memory turned off for the others too when the repository has some, then ask it word for word. On anything but « Yes, write it », nothing is written: what they want changed is a new `/abrain:setup` line, which they type.
5. On the yes, the note gives one call, which the guard lets through once: send it exactly as given, with its properties, its icon and `"allow_async": false`.
   - with no row, `notion-create-pages` under the registry's data source;
   - with a row, `notion-update-page` on it, command `update_properties`;
   - for a row that is not Enabled, or a repository with no agent id, no call: the hook writes the files at once.
6. Setup is done when a note says the agent is in the binding, or, for a disabled agent or a folder with no agent id, once a note says the lines are written. With `--dry-run`, nothing is asked nor written, and the note after the reads shows the summary and the lines.

## End

- The agent id, or why there is none.
- The instruction file and how it changed, with the entity pages it links, and the note's warning when Claude does not read that file.
- `.claude/settings.json`, and whether `enabledPlugins` was written or why not.
- The registry row as a Notion link, and whether it is Enabled; what the agent writes alone, in the summary's words; the binding.
- What to commit: the instruction file and `.claude/settings.json`. What each collaborator does: the note's two commands, which add the marketplace, then install abrain at project scope (`claude plugin marketplace add <its address>`, `claude plugin install abrain@<marketplace> --scope project`), then `/abrain:connect`.
- What the lines cost each session, as the note gives it.

The abrain lines and the settings take effect from the next session.
