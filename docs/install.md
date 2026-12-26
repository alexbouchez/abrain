# Install

The README gives the short version. This page has the whole of it: one person, a team, a second workspace, updating and removing.

This page is for Claude Code. For Codex, Cowork or the Claude app, read [hosts.md](hosts.md) first.

- [Before you start](#before-you-start)
- [1. Connect Notion to Claude Code](#1-connect-notion-to-claude-code)
- [2. Install the plugin](#2-install-the-plugin)
- [3. Build the workspace](#3-build-the-workspace)
- [What the build leaves to you](#what-the-build-leaves-to-you)
- [4. Connect each machine](#4-connect-each-machine)
- [5. Sign in to search](#5-sign-in-to-search)
- [6. Tie a repository to its entities](#6-tie-a-repository-to-its-entities)
- [Bring in your team](#bring-in-your-team)
- [Connect a second workspace](#connect-a-second-workspace)
- [Update](#update)
- [Remove](#remove)

## Before you start

- **macOS.** The search sign-in is kept in the macOS Keychain.
- **python3 3.9 or later.** The hooks and the search server use its standard library and nothing else.
- **Claude Code 2.1.328 or later.** Check with `claude --version`.
- **A Notion workspace** where you can create pages. Teamspaces, groups and page-level rules may need more rights, so for a company the builder should be a workspace owner.

Notion's MCP server [works on every plan](https://developers.notion.com/guides/mcp/get-started-with-mcp#faqs). Four things depend on yours:

- Below Business with Notion AI, [database queries share an hourly allowance](https://developers.notion.com/guides/mcp/tools-databases-reference#query-across-data-sources) across the workspace. A build, a `/abrain:connect` and a `/abrain:doctor` each make many.
- Search by meaning needs [Notion AI](https://developers.notion.com/guides/mcp/tools-search-reference). Without it, the search server falls back to search by words and says so.
- [Private teamspaces](https://www.notion.com/help/intro-to-teamspaces) need Business or Enterprise.
- **Rows that only some people may see need Business or Enterprise**, for a company. Only those plans have [page-level access rules on a database](https://www.notion.com/help/sharing-and-permissions). On Free or Plus, everyone who can open a database sees all its rows, so store nothing private in a shared one.

## 1. Connect Notion to Claude Code

Skip this if `/mcp` already lists a Notion server. abrain works with whatever name you gave it. In a terminal:

```bash
claude mcp add --transport http --scope user notion https://mcp.notion.com/mcp
```

Then type `/mcp` in Claude Code, choose the server and sign in. Claude Code's page on [remote MCP servers](https://code.claude.com/docs/en/mcp#option-1-add-a-remote-http-server) covers the other ways to add one.

The name you choose here (`notion` above) is the **connection name**. The commands below take it as `--connection`.

## 2. Install the plugin

In Claude Code:

```text
/plugin marketplace add alexbouchez/abrain
/plugin install abrain@alexbouchez
```

[Install scopes](https://code.claude.com/docs/en/plugins/install#choose-an-install-scope) decide whether it is on for you everywhere or for one repository. The plugin has one option, the folder where it keeps its binding files, `~/.config/abrain` by default. You can change it from the **Installed** tab of `/plugin`, under **Configure options**.

## 3. Build the workspace

One person does this, once. Everyone else goes to [step 4](#4-connect-each-machine).

**a. Choose a pack.** `company` for a team, or for a company of one. `personal` for a workspace that only you read. [What each one builds](workspace.md).

**b. For a company, make the company group in Notion.** Rows are shared with the whole company through one Notion group. [Create a group](https://www.notion.com/help/create-and-manage-groups) and put every member in it. abrain looks for the name "&lt;workspace name&gt; Internal"; give another name with `--company-group`.

**c. Make three empty pages** in Notion, side by side: "Hubs", "Data foundation" and "Agents". "Data foundation" is the parent page. You can start with that one alone and add the two others later, at the cost of moving databases by hand.

**d. Preview.** Nothing is created:

```text
/abrain:build-workspace --pack company --connection notion --parent <Data foundation link> --container "Hubs=<page link>" --container "Agents=<page link>" --company-group "<group name>" --perimeter "Harbor Studio: clients, projects, sales and how we work" --dry-run
```

The **perimeter** is one sentence that says what the workspace is for. Every session reads it to decide what belongs there.

**e. Build.** Type the same line without `--dry-run`. Claude makes the Notion calls one by one, each with the values the plugin gives it. It takes a while: with its default modules, the company pack makes 15 databases and more than 70 views.

If the build stops halfway, type the command again. It continues from what exists. Run on a finished workspace, it adds what is missing and removes nothing. Repeat `--modules` if you chose your own: without it, the pack's default modules come back on.

All the arguments are in [commands.md](commands.md#abrainbuild-workspace).

## What the build leaves to you

Some things cannot be done through Notion's MCP tools, or are a person's decision. The build ends with a numbered list made for your workspace. These are the entries to expect:

| You do, in the Notion app | Why |
|---|---|
| Place the databases in a teamspace, and set its members, the base access and the page-level rules on `Access` | Who sees what is your decision, and Notion enforces it. Until the rules are set, `Access` is only a label. The page-level rules [need Business or Enterprise](https://www.notion.com/help/sharing-and-permissions) |
| Restrict the Inbox before anyone drops a text there | A raw transcript can hold anything. [Which rights to set](feed-the-inbox.md#set-the-rights-first) |
| Set some properties: `Dropped by` in the Inbox, the `Level` formula, a few rollups, "limit to 1 page" on some relations | Not settable through the tools |
| Finish some view filters, such as "this week" or a filter on a formula | The view language of the tools cannot say them |
| Turn the wiki page into a wiki, then type `/abrain:module wiki on` | ["Turn into wiki"](https://www.notion.com/help/wikis-and-verified-pages) is a person's act |
| Make the other wikis, add their properties, and record each one (below) | The same |
| Make "Hubs" and "Agents" and move their databases in, if you skipped them | The build then put everything under "Data foundation" |
| Add Notion's Verification property to the databases the list names, and verify the wiki pages for the days it gives (90 to 180) | Notion then tells a page's owner when it is due for review. On a database this [needs Business or Enterprise](https://www.notion.com/help/wikis-and-verified-pages). Without it, [`/abrain:doctor`](workspace.md#how-a-page-ages) goes by dates |
| In each page template the list names, add the "+ Log evidence" button, then make that template the default of its database | The build makes the templates of the entity databases with their text and linked views. No tool makes a button or chooses the default. Until a template is the default, a page you add by hand starts empty |
| Give the databases their icons | The tools do not keep a database's icon |
| Pin `Written by` under the title of the rows of a database the list names | The build does it where the page layout is Notion's own. [It leaves a layout you made](workspace.md#what-is-yours-what-is-claudes), and Notion refuses to change the layout of a locked database |
| Lock the container pages and the databases, last | Locking is not exposed. `Lock database` also blocks later layout changes |

**Record the wikis.** Once you have made a wiki in the app, tell abrain which page it is. The settings page keeps the address, and nothing is ever found by its title:

```text
/abrain:build-workspace --pack company --connection notion --wiki "Delivery & Clients=<page link>" --wiki "Brain manual=<page link>" --wiki "bootstrap=<page link>"
```

`bootstrap` is a page of the Brain manual that lists every database. Which properties each wiki needs: [workspace.md](workspace.md#wikis). The build adds the five that every wiki has: `Status`, `Written by`, `Author`, `Agent` and `Created`. If a wiki already has one of these under another type, the build stops and says which: rename yours in the app, then type the command again.

**Two databases wait for a place.** "Confidential register" belongs in a private teamspace and "Brand Kit" under the main wiki. Neither is built until you say where: `--place "Confidential register=<page link>"`.

> [!IMPORTANT]
> The guard checks what goes into `Access`. It does not hide anything. A row is private only once you have set Notion's own page-level rules, which [need the Business or Enterprise plan](https://www.notion.com/help/sharing-and-permissions). Test them with a second account before you store anything sensitive.

## 4. Connect each machine

Each person, on each Mac:

```text
/abrain:connect
```

It goes through every Notion connection of the session, or the one named with `--connection`. For each workspace that carries abrain it reads the settings page and the Agents registry, then writes one **binding file**: the ids of the databases and wikis, and who you are. It then builds the list of entity names that the pointer uses. It writes nothing in Notion.

Run it again when the workspace's settings or an agent's rights change. The new map is read by the next session.

## 5. Sign in to search

`/abrain:connect` ends with one line per workspace, to run once in a terminal. It looks like this:

```bash
ABRAIN_BINDING_PATH="<binding folder>" python3 <plugin folder>/servers/notion_search.py login --connection notion
```

Notion's consent page opens. Choose the same workspace, then approve. The sign-in is refused if it is for another person or another workspace.

Why a second sign-in: Notion keeps its search by meaning [out of its tool list](https://developers.notion.com/guides/mcp/tools-search-reference), so the plugin ships a small server that offers it. It forwards searches and nothing else.

| The same line, ending with | Does |
|---|---|
| `status` | Says which workspaces are signed in |
| `logout --connection notion` | Removes the sign-in from the Keychain |

You can skip this step. The two search tools then say they are not signed in, and Claude uses the Notion connection's own search.

## 6. Tie a repository to its entities

Optional. Do it for a repository that works for a client or a project. In that repository:

```text
/abrain:setup --entity "Tidewater booking site"
```

It asks what the agent may write without asking you, shows you a summary, and writes only after your yes ([the questions](commands.md#abrainsetup)).

It writes a few lines in the instruction file Claude Code reads (`CLAUDE.md`, or `AGENTS.md`), with links to the entity pages. It registers the repository as an **agent** in the Agents registry, which holds what you chose. In `.claude/settings.json` it turns off [Claude Code's auto memory](https://code.claude.com/docs/en/memory#enable-or-disable-auto-memory), so that lasting knowledge has one home.

Commit both files: whoever clones the repository gets them. A folder where setup never ran works too. abrain treats it as yours, not as an agent's.

## Bring in your team

Each colleague:

1. Connects their own Notion account to Claude Code ([step 1](#1-connect-notion-to-claude-code)).
2. Installs the plugin ([step 2](#2-install-the-plugin)).
3. Types `/abrain:connect`, runs the sign-in line, and starts a new session.

They never run `build-workspace`, nor `setup` on a repository that already has its abrain lines. They must be members of the Notion workspace, and of the company group for internal rows. Each person's Claude sees what that person sees in Notion.

## Connect a second workspace

One Mac can serve several workspaces, for example a company's and your own. Add a second Notion server under another name, and sign in to the other workspace:

```bash
claude mcp add --transport http --scope user notion-personal https://mcp.notion.com/mcp
```

Then build it if it is new, and type `/abrain:connect` again. Each session now lists both, each with its perimeter, and Claude is told to write each thing in the workspace it belongs to. The guard refuses a write that carries the ids of one workspace into the other.

If one workspace holds two abrain structures, `/abrain:connect` stops and asks for `--parent`, the "Data foundation" page of the one you want.

## Update

1. Update the plugin: **Update now** on the **Installed** tab of `/plugin`, or in a terminal `claude plugin update abrain@alexbouchez`. [How plugin updates work](https://code.claude.com/docs/en/plugins/install#update-plugins-now).
2. In a new session, type `/abrain:doctor`. It says whether your workspace was built with an older pack, and what differs.
3. If it did, or if it says that rows do not show `Written by`, the admin types `/abrain:build-workspace` again. It adds and renames what the new pack changed. The label under the title of [what Claude keeps](workspace.md#what-is-yours-what-is-claudes) needs those databases unlocked first; lock them again after. What a pack no longer declares stays in Notion until you remove it. If a pack places a database under another container, the doctor names it: move it in the app, and its rows, links and views stay.
4. Everyone types `/abrain:connect`, on each Mac. Until then, that Mac's sessions follow the earlier pack: before 0.5.0, they do not see a wiki page marked `Person` in its properties alone, and before 0.6.0, they make wiki pages `Active` without asking you.

The search sign-in survives an update.

### Take the old lines out of the wiki pages

Before abrain 0.5.0, a wiki page said who wrote it in its last line. Once the steps above are done, Claude puts nothing there any more, and the old lines can leave. Nothing breaks if they stay. To take them out, ask Claude, one wiki at a time:

```text
In the wiki "Main wiki", move each line "Written by: Agent" from the text to the property Written by.
```

For each page, Claude reads it, sets `Written by` to `Agent`, then removes the line. The guard holds it to that order, and refuses to touch a line `Written by: Person`. On those pages, set `Written by` to `Person` yourself in the page's properties; you can then delete your line, or leave it.

## Remove

1. Sign out of search, for each workspace: the line of [step 5](#5-sign-in-to-search) ending with `logout --connection <name>`.
2. `/plugin uninstall`, then choose abrain.
3. Delete `~/.config/abrain`. The other local files are listed in [privacy.md](privacy.md#on-your-mac).
4. In each repository where `/abrain:setup` ran, delete the lines between `<!-- abrain setup v1 -->` and `<!-- abrain setup end -->`, and the two settings in `.claude/settings.json`.

Your Notion workspace is untouched. It stays a set of ordinary Notion pages and databases.
