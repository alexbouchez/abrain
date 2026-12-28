# Install

The README gives the short version. This page has the whole of it: one person, a team, a second workspace, updating and removing.

This page is for Claude Code. For Codex, Cowork or the Claude app, read [hosts.md](hosts.md) first.

- [Before you start](#before-you-start)
- [1. Connect Notion to Claude Code](#1-connect-notion-to-claude-code)
- [2. Install the plugin](#2-install-the-plugin)
- [3. Build the workspace](#3-build-the-workspace)
- [4. Hide the private rows](#4-hide-the-private-rows)
- [What the build leaves to you](#what-the-build-leaves-to-you)
- [5. Connect each machine](#5-connect-each-machine)
- [6. Sign in to search](#6-sign-in-to-search)
- [7. Tie a repository to its entities](#7-tie-a-repository-to-its-entities)
- [Bring in your team](#bring-in-your-team)
- [Connect a second workspace](#connect-a-second-workspace)
- [Update](#update), and [from 0.6.0 to 0.7.0](#from-060-to-070)
- [Remove](#remove)

## Before you start

**For a company, look at your Notion plan.** Only Business or Enterprise has [what hides one row of a database](https://www.notion.com/help/sharing-and-permissions). On Free or Plus, nothing recorded here can be hidden from a colleague who can open the databases. [What each plan can keep private](workspace.md#hide-the-private-rows).

**What it costs.** abrain is free. Claude Code needs [a paid Claude plan](https://code.claude.com/docs/en/setup). A first company build took 9 minutes here, and used about 6 dollars of Claude Sonnet at API prices, which your plan counts in its own limits. It leaves [a list of steps by hand](#what-the-build-leaves-to-you); nobody has timed them.

You need:

- **macOS.** The search sign-in is kept in the macOS Keychain.
- **python3 3.9 or later.** Type `python3 --version` in a terminal: a Mac without it offers to install Apple's command line tools, which bring it.
- **Claude Code 2.1.328 or later.** Check with `claude --version`.
- **A Notion workspace** where you can create pages. Teamspaces, groups and page-level rules may need more rights, so for a company the builder should be a workspace owner.

Notion's MCP server [works on every plan](https://developers.notion.com/guides/mcp/get-started-with-mcp#faqs). Three more things depend on yours:

- Below Business with Notion AI, [database queries share an hourly allowance](https://developers.notion.com/guides/mcp/tools-databases-reference#query-across-data-sources) across the workspace. Notion's page does not give its size. Once it is used up, Claude can tell you when it resets.
- Search by meaning needs [Notion AI](https://developers.notion.com/guides/mcp/tools-search-reference). Without it, the search server falls back to search by words and says so.
- [Private teamspaces](https://www.notion.com/help/intro-to-teamspaces) need Business or Enterprise.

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

One person does this, once. Everyone else goes to [step 5](#5-connect-each-machine).

**a. Choose a pack.** `company` for a team, or for a company of one. `personal` for a workspace that only you read. [What each one builds](workspace.md).

**b. For a company, make the company group in Notion.** Rows are shared with the whole company through one Notion group. [Create a group](https://www.notion.com/help/create-and-manage-groups) and put every member in it. abrain looks for the name "&lt;workspace name&gt; Internal"; give another name with `--company-group`.

**c. Make three empty pages** in Notion, side by side: "Hubs", "Data foundation" and "Agents". For a company, where they go depends on the plan: on Business or Enterprise, in a closed teamspace [without your colleagues](workspace.md#hide-the-private-rows), since its members read every row; on Free or Plus, where the group can open them. "Data foundation" is the parent page. You can start with that one alone and add the two others later, at the cost of moving databases by hand.

**d. Preview.** Nothing is created. Type it on one line, with your own words in place of each `<...>`, brackets included. A page's link is under **Share**, **Copy link**:

```text
/abrain:build-workspace --pack company --connection notion --parent <Data foundation link> --container "Hubs=<page link>" --container "Agents=<page link>" --company-group "<group name>" --perimeter "<your company>: clients, projects, sales and how we work" --dry-run
```

The **perimeter** is one sentence that says what the workspace is for. Every session reads it to decide what belongs there.

**e. Build.** Type the same line without `--dry-run`. Claude makes the Notion calls one by one, each with the values the plugin gives it. With its default modules, the company pack makes 15 databases and more than 70 views.

If the build stops halfway, type the command again. It continues from what exists, and makes no database twice. If a database it had made is no longer where it was, it stops, [names it and says what to do](troubleshooting.md#installing). On another Mac, a first build that stopped before it wrote the page "abrain settings" is finished with `--finish` at the end of the same line. It is refused once anybody has written a row there, since the build then looks at [a workspace whose page was missed](troubleshooting.md#connecting). Run on a finished workspace, it adds what is missing, removes nothing and keeps the modules you chose. When nothing is left to add, it ends with the whole list of what a person sets by hand, without what it can see is done: a lost list is asked for again this way.

All the arguments are in [commands.md](commands.md#abrainbuild-workspace).

## 4. Hide the private rows

For a company, before any colleague connects. `Access` says who a row is for. It hides nothing by itself, and neither does the guard, which only checks what goes into it.

- **On Business or Enterprise**, an admin follows [the steps](workspace.md#hide-the-private-rows) in the Notion app, the look with a second account included. Until then, whoever can open a database reads all its rows, private ones included.
- **On Free or Plus**, that is how it stays. Tell your colleagues that they can all read what is recorded there, and keep the rest [somewhere else](workspace.md#hide-the-private-rows).

On every plan, restrict [the Inbox](feed-the-inbox.md#set-the-rights-first) before anyone drops a text there: a raw transcript can hold anything.

## What the build leaves to you

Some things cannot be done through Notion's MCP tools, or are a person's decision. The build ends with a numbered list made for your workspace. These are the entries to expect beside step 4, in its order. From the views on, everything can wait.

| You do, in the Notion app | Why |
|---|---|
| Make "Hubs" and "Agents" and move their databases in, if you skipped them | The build then put everything under "Data foundation" |
| For a company, move the main wiki's page to the top level, beside the three containers | The build makes it under "Data foundation" |
| Turn the wiki page into a wiki, then type `/abrain:module wiki on` | ["Turn into wiki"](https://www.notion.com/help/wikis-and-verified-pages) is a person's act. The module is on already: the command records the wiki's new address |
| Make the other wikis, add their properties, and record each one (below) | The same |
| Make a page for "Confidential register" and one for "Brand Kit", then say where they are (below) | The build does not choose their place |
| Set some properties: `Dropped by` in the Inbox, a few rollups (values Notion computes from linked rows), "limit to 1 page" on some relations | Not settable through the tools |
| Finish some view filters, such as "this week" or a filter on a formula | The view language of the tools cannot say them |
| In each page template the list names, add the "+ Log evidence" button, then make that template the default of its database | The build makes the templates of the entity databases with their text and linked views. No tool makes a button or chooses the default. Until a template is the default, a page you add by hand starts empty. A colleague's Claude cannot read the template of [a closed database](workspace.md#hide-the-private-rows): the client or person it adds has no linked views and no button, it says so, and someone who can open the database adds them |
| Add Notion's Verification property to the databases the list names, and verify the wiki pages for the days it gives (90 to 180) | Notion then tells a page's owner when it is due for review. On a database this [needs Business or Enterprise](https://www.notion.com/help/wikis-and-verified-pages). Without it, [`/abrain:doctor`](workspace.md#how-a-page-ages) goes by dates |
| Give the databases their icons | The tools do not keep a database's icon |
| Pin `Written by` under the title of the rows of a database the list names | The build does it where the page layout is Notion's own. [It leaves a layout you made](workspace.md#what-is-yours-what-is-claudes), and Notion refuses to change the layout of a locked database |
| Lock the container pages and the databases, last | Locking is not exposed. `Lock database` also blocks later layout changes |

**Record the wikis.** Once you have made a wiki in the app, tell abrain which page it is. The settings page keeps the address, and nothing is ever found by its title:

```text
/abrain:build-workspace --pack company --connection notion --wiki "Delivery & Clients=<page link>" --wiki "Brain manual=<page link>" --wiki "bootstrap=<page link>"
```

`bootstrap` is the name for a page you write in the Brain manual, which lists every database. Which properties each wiki needs: [workspace.md](workspace.md#wikis). The build adds the five that every wiki has: `Status`, `Written by`, `Author`, `Agent` and `Created`. If a wiki already has one of these under another type, or an `Agent` that points at another database, the build stops before it changes anything and says which: rename yours in the app, then type the command again. To leave a wiki as it is, type `--wiki "<wiki>=none"`: the settings page keeps that answer, and no later list asks for this wiki again. The pages people marked as theirs in it stay protected. The build writes nothing in it, and Claude is told to make no page there. Naming its page again, `--wiki "<wiki>=<page>"`, brings it back. A wiki outside "Data foundation", "Hubs" and "Agents" that lacks some of the five is completed only when you name it with `--wiki`: without it, the build stops and gives the line to type.

**Two databases wait for a place.** "Confidential register" belongs on a page of a private teamspace, or on Free or Plus, which have none, on a page shared with the people concerned alone. "Brand Kit" goes on a page under the main wiki. Neither is built until you say where: `--place "Confidential register=<page link>"`. The page you give is a plain one, not a wiki itself: the build stops on a wiki and says so.

## 5. Connect each machine

Each person, on each Mac:

```text
/abrain:connect
```

It goes through every Notion connection of the session, or the one named with `--connection`. For each workspace that carries abrain it reads the settings page and the Agents registry, then writes one **binding file** on this Mac: the ids of the databases and wikis, and who you are. It also lists the names of your clients, projects and people, so that Claude gets a page's link when you name one. It writes nothing in Notion.

Run it again when the workspace's settings or an agent's rights change. The new map is read by the next session.

## 6. Sign in to search

Optional. Without it, Claude uses the Notion connection's own search. `/abrain:connect` ends with one line per workspace, to run once in a terminal. It looks like this:

```bash
ABRAIN_BINDING_PATH="<binding folder>" python3 <plugin folder>/servers/notion_search.py login --connection notion
```

Notion's consent page opens. Choose the same workspace, then approve. The sign-in is refused if it is for another person or another workspace.

Why a second sign-in: Notion keeps its search by meaning [out of its tool list](https://developers.notion.com/guides/mcp/tools-search-reference), so the plugin ships a small server that offers it. It forwards searches and nothing else. Notion keeps that search for the tools that already call it, and points new ones to others: if it withdrew it, searches would go by words.

| The same line, ending with | Does |
|---|---|
| `status` | Says which workspaces are signed in |
| `logout --connection notion` | Removes the sign-in from the Keychain |

## 7. Tie a repository to its entities

Optional. A repository is a folder whose history is kept with git. Do it for one that serves a client or a project. In that folder:

```text
/abrain:setup --entity "Tidewater booking site"
```

It asks what the agent may write without asking you, shows you a summary, and writes only after your yes ([the questions](commands.md#abrainsetup)).

It writes a few lines in the instruction file Claude Code reads (`CLAUDE.md`, or `AGENTS.md`), with links to the entity pages. It registers the repository as an **agent** in the Agents registry, which holds what you chose. In `.claude/settings.json` it turns off [Claude Code's auto memory](https://code.claude.com/docs/en/memory#enable-or-disable-auto-memory), so that lasting knowledge has one home. That holds for everyone who works in the repository, with abrain or without.

Commit both files: whoever clones the repository gets them. A folder where setup never ran works too. abrain treats it as yours, not as an agent's.

## Bring in your team

After [step 4](#4-hide-the-private-rows), each colleague:

1. Connects their own Notion account to Claude Code ([step 1](#1-connect-notion-to-claude-code)).
2. Installs the plugin ([step 2](#2-install-the-plugin)).
3. Types `/abrain:connect`, runs the sign-in line, and starts a new session.

They never run `build-workspace`, nor `setup` on a repository that already has its abrain lines. They must be members of the Notion workspace and of the company group and, on Business or Enterprise, not of the teamspace that holds the databases. Each person's Claude sees what that person sees in Notion.

## Connect a second workspace

One Mac can serve several workspaces, for example a company's and your own. Add a second Notion server under another name, and sign in to the other workspace:

```bash
claude mcp add --transport http --scope user notion-personal https://mcp.notion.com/mcp
```

Then build it if it is new, and type `/abrain:connect` again. Each session now lists both, each with its perimeter, and Claude is told to write each thing in the workspace it belongs to. The guard refuses a write that carries the ids of one workspace into the other.

If one workspace holds two abrain structures, `/abrain:connect` stops and asks for `--parent`, the "Data foundation" page of the one you want.

## Update

1. **Update the plugin on every Mac first:** **Update now** on the **Installed** tab of `/plugin`, or in a terminal `claude plugin update abrain@alexbouchez`. [How plugin updates work](https://code.claude.com/docs/en/plugins/install#update-plugins-now).
2. In a new session, type `/abrain:doctor`. It says whether your workspace was built with an older pack, and what differs.
3. If it did, or if it says that rows do not show `Written by`, the admin types `/abrain:build-workspace` again, with the usual arguments. It adds and renames what the new pack changed. The label under the title of [what Claude keeps](workspace.md#what-is-yours-what-is-claudes) needs those databases unlocked first; lock them again after. What a pack no longer declares stays in Notion until you remove it. If a pack places a database under another container, the doctor names it: move it in the app, and its rows, links and views stay.
4. The admin does what the build's last note lists. For this version: [the list](#from-060-to-070).
5. On each Mac whose plugin is updated, type `/abrain:connect`, the admin's first. Never before the update: an earlier plugin that reads the new settings [refuses every write](troubleshooting.md#writing). Until it has connected, a Mac follows the earlier pack: before 0.5.0, its sessions do not see a wiki page marked `Person` in its properties alone, before 0.6.0, they make wiki pages `Active` without asking you, and before 0.7.0, they write each decision twice.

The search sign-in survives an update.

### From 0.6.0 to 0.7.0

Coming from an earlier version, read the steps of [0.6.0](../CHANGELOG.md#060-2026-12-26) and of those before it first: they come before these. One build then does the whole, with a `--wiki` for each wiki not recorded yet.

**Before the update:**

- For a company, [hide the private rows](workspace.md#hide-the-private-rows). This page left out a step until now, so a row marked private may be open to your colleagues.
- Place the lessons of Agent Memory you still need, each as an instruction in a repository, a decision or a fact. Agents stop following them as soon as the plugin is updated.

**If the build stops on a wiki**, it has changed nothing. It names each wiki to settle and gives the line to type. Either rename the property it names, in the app, or complete the wiki with `--wiki "<wiki>=<page>"`, or [leave it as it is](#what-the-build-leaves-to-you) with `--wiki "<wiki>=none"`.

**Once the workspace is upgraded, nobody types the build from an older plugin**, the admin's other Macs included: it would undo part of the upgrade. If it happens, type the build again from 0.7.0, which repairs it.

**After the build, by hand, in this order.** Ask Claude for steps 4 to 6 in the session that typed the build, before you close it: the guard refuses 5 and 6 to another.

| | Step | Can Claude do it? |
|---|---|---|
| 1 | For a company, [hide the private rows](workspace.md#hide-the-private-rows) of the new database, Documents | No |
| 2 | What was missing before, if the note lists it: "Hubs" or "Agents", a wiki to make, "Confidential register" or "Brand Kit" | It records them, once you have made their pages |
| 3 | For a personal workspace, in Documents, open the rollup `Parent dossier` and check that it shows the original | No |
| 4 | In the Agents registry, add `Documents` to `May write` for each agent that makes some | Yes, and it asks you first |
| 5 | Add a linked view of Documents to your page templates, and to the pages that hold documents | Yes, in that session |
| 6 | In Timeline / Evidence, remove the filter of the view `Timeline` | Yes, in that session |
| 7 | In Documents, view `All`, turn on sub-items, with `Parent document` | No |
| 8 | Give Documents its icon, and any other database the note names | No |

Then `/abrain:connect` on each Mac. If you lose the note, type the build line again: it gives the whole list, without what it can see is done. Notion may show the new columns in the tables of Decisions and Facts & Beliefs: hide them where you do not want them.

### Take the old lines out of the wiki pages

Before abrain 0.5.0, a wiki page said who wrote it in its last line. Once the steps above are done, Claude puts nothing there any more, and the old lines can leave. Nothing breaks if they stay. To take them out, ask Claude, one wiki at a time:

```text
In the wiki "Main wiki", move each line "Written by: Agent" from the text to the property Written by.
```

For each page, Claude reads it, sets `Written by` to `Agent`, then removes the line. The guard holds it to that order, and refuses to touch a line `Written by: Person`. On those pages, set `Written by` to `Person` yourself in the page's properties; you can then delete your line, or leave it.

## Remove

1. Sign out of search, for each workspace: the line of [step 6](#6-sign-in-to-search) ending with `logout --connection <name>`.
2. `/plugin uninstall`, then choose abrain.
3. Delete `~/.config/abrain`. The other local files are listed in [privacy.md](privacy.md#on-your-mac).
4. In each repository where `/abrain:setup` ran, delete the lines between `<!-- abrain setup v1 -->` and `<!-- abrain setup end -->`, and the two settings in `.claude/settings.json`.

Your Notion workspace is untouched. It stays a set of ordinary Notion pages and databases.
