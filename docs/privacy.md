# Privacy

Where your data is, what leaves your Mac, and how to remove it.

- [In Notion](#in-notion)
- [On your Mac](#on-your-mac)
- [What leaves your Mac](#what-leaves-your-mac)
- [What a colleague can see](#what-a-colleague-can-see)
- [Removing it](#removing-it)

## In Notion

All the knowledge: pages, rows, wikis. abrain keeps no copy of your workspace and has no server of its own.

Every call uses your own Notion sign-in. Claude can read what you can read, and nothing more.

## On your Mac

| What | Where | Holds |
|---|---|---|
| Binding files | `~/.config/abrain/<connection>.json` | The workspace's name and perimeter, the ids of its databases, pages and views, your Notion user id and name, the agents and their rights |
| A build not finished | `~/.config/abrain/builds/<connection>/` | The ids of what a build has made and not yet written to the settings page, and the names and filters of its views. Emptied when the build ends |
| Search sign-in | The macOS Keychain, item `abrain-notion-search` | The Notion tokens for search. Never written to a file, never printed |
| Entity names | `reflex/` in the state folder | The names, aliases and links of your entities, for the pointer line, and which People page is yours. Sensitive rows are left out. If you lose access to a whole database, its list is deleted at the next query Notion refuses. If you lose access to one page, its name stays until `/abrain:doctor` or `/abrain:connect` runs; a list over 7 days old is not used |
| Session files | `sessions/<session id>/` in the state folder | What the guard needs to judge the next write: the properties and compiled truths of the rows this session read, the skills it loaded, the words that matched an entity, the replaced values already checked, and which results `/abrain:doctor` gave back short. With the second look on, also the result of each one, a fingerprint of each finding already sent to Claude, the note still to show you and, when it could not run, how long it took, the size of what it was given, your `claude` version and the start of its error |

The **state folder** is `abrain-<your user id>` in the system's temporary folder, or the folder named by `ABRAIN_STATE_DIR`. Only your account can open it. It holds text from your workspace, so treat it as you treat Claude Code's own transcripts. The plugin does not clean it up: delete it whenever you like, then type `/abrain:connect` to rebuild the entity names. Delete it between sessions, not during one.

In a repository, `/abrain:setup` writes links to entity pages in the instruction file. Anyone who can read the repository sees those links and the names in them. Opening them still needs Notion access. Think of it before you run it in a public repository.

## What leaves your Mac

| To | What | When |
|---|---|---|
| Notion | Reads and writes, through your Notion connection | When Claude makes them |
| Notion | Your search words, through the plugin's search server | On each search |
| Claude | What the session reads, as with anything Claude Code reads | During the session |
| Claude | Your requests, the reply, what was written to and fetched from Notion, the start of what the other tools received and returned (files, commands, web pages), the description of each agent launched, and messages from other sessions. Up to 100,000 characters of the session, this turn first, through your own `claude` command | Only with `ABRAIN_VERIFY=on`: the second look, after a turn that touched Notion |

"Claude" is the provider your Claude Code is set up with, Anthropic by default.

The search server talks to `mcp.notion.com` and the sign-in addresses Notion gives it. The [plugin manifest](https://code.claude.com/docs/en/plugins-reference) names that host. There is no telemetry, no analytics, and no call to the plugin's author.

The second look is off unless you set `ABRAIN_VERIFY=on`. Not signing in to search stops the search server's calls.

## What a colleague can see

- **The rows Notion lets them open.** `Access` says who a row is for. Notion hides it from the others only on a Business or Enterprise plan, once an admin has [kept them out of the databases' teamspace, closed each database and added the rule](workspace.md#hide-the-private-rows). Until then, and always on Free or Plus, a colleague who can open a database reads all its rows.
- **Not your Notion memory.** What `remember` saves is [private to you](https://www.notion.com/help/view-your-notion-agent-memories).
- **Your words, where they count as evidence.** Claude is told to quote what settled a decision in the decision's `Why`, and what mattered in a call on the meeting's page. The whole company reads these rows, unless they are marked private. The rest of the conversation is not copied: a short summary goes in Sources, with you alone in its `Access`, hidden from your colleagues under the same condition.
- **A trace of a hidden row.** Where a row they can open links to a private one, they see that a link exists, without its title. Claude gets its address and cannot open it. In a linked view, they see the database's title and the names of its properties.
- **What someone shares further.** Whoever holds a row through `Access` can add people to it, in Notion, where the guard does not ask. Notion can make a property read-only, but abrain was not tried with that: Claude has to fill `Access` on each row it makes.

Three things to tell your team before they start: Claude records the decisions people state to it, without asking first; it may quote them; and the workspace owner is meant to see private rows too.

## Removing it

The steps are in [install.md](install.md#remove). In short: sign out of search, uninstall the plugin, delete `~/.config/abrain` and the state folder. Your Notion workspace is not touched.
