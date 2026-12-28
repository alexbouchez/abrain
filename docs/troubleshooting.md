# Troubleshooting

Start with `/abrain:doctor`. It compares this Mac, this repository and the live workspace with what the pack expects, and gives a fix for each difference. It writes nothing in Notion.

- [Installing](#installing)
- [Connecting](#connecting)
- [Searching](#searching)
- [Writing](#writing)
- [The reply](#the-reply)
- [Things to say to Claude](#things-to-say-to-claude)
- [Switches](#switches)
- [Reporting a problem](#reporting-a-problem)

## Installing

| You see | Do this |
|---|---|
| The plugin does not install or load | Check `claude --version`. abrain needs 2.1.328 or later |
| No `/abrain:` command | Run `/reload-plugins`, or start a new session. Check that the plugin is enabled on the **Installed** tab of `/plugin` |
| A hook error that mentions `python3` | Check `python3 --version`: 3.9 or later. |
| The build stops halfway | Type the same `/abrain:build-workspace` line again. It continues from what exists. On another Mac, a first build may ask for `--finish` |
| "An earlier run on this machine made ..., and no page this command reads lists it any more" | Nothing was changed. The database it names is in Notion's trash, deleted, or was moved. Take it out of the trash or put it back, or give the page it is on now with `--container "Hubs=<page>"`, then type the same line again. When a first build stopped and nobody has written in it yet, you can also begin again: type the line with another, empty page as `--parent`, and others as `--container`. In a workspace already in use, a database that is gone for good is made again once you delete the folder the message names, which holds this Mac's notes of the unfinished build |
| "This workspace is built with the ... pack, and this run is for the ... one" | Nothing was changed. Type the line with the workspace's own `--pack`. A workspace of the other pack is a new one: give an empty page as `--parent` |
| "is not the parent page of the workspace it is part of" | You gave the link of "Hubs", "Agents" or a page above them. Type the line again with the page it names |
| "is bound to the workspace under ..., and nothing of it is under the page --parent names" | This Mac is linked to another workspace through the same connection, or to one that was deleted. To make a new one, take the binding file it names out of its folder, type the line again, then `/abrain:connect` |
| The build stops and names a wiki | Nothing was changed. Rename the property it names, in the app, or type the line it gives: `--wiki "<wiki>=<page>"` completes that wiki, `--wiki "<wiki>=none"` [leaves it as it is](install.md#what-the-build-leaves-to-you) |
| Notion refuses a call during the build | Read the reason it gives. On a plan below Business it can be the hourly allowance: wait, then type the line again |
| The build made fewer databases than the pack declares | "Brand Kit" and "Confidential register" wait for `--place`. See [install.md](install.md#what-the-build-leaves-to-you) |

## Connecting

| You see | Do this |
|---|---|
| The page "abrain settings" "was not found" | Nothing was changed, by `/abrain:connect` or by the build. When the message names databases, the workspace is there and only that page was missed: open it in Notion, in "Agents" or under "Data foundation", and give Claude its link. In the trash, restore it, then type the command again. Gone for good, type the build line with `--finish` on a Mac linked to that workspace: [it writes the page again](commands.md#abrainbuild-workspace). If it answers that what this Mac's binding says is "older than the workspace", type it on the Mac linked last. If you cannot open it, ask the admin [to share it with the company group](workspace.md#hide-the-private-rows). When the first build never finished, finish it first. Leave the databases as they are |
| The workspace holds several structures | `/abrain:connect --connection <name> --parent <"Data foundation" page>` |
| A connection is missing from the list | It is not signed in. Type `/mcp`. If your Notion server is a connector from claude.ai, check that no settings file has [`disableClaudeAiConnectors`](https://code.claude.com/docs/en/mcp#disable-claude-ai-connectors) set to `true` |
| The doctor says the binding is stale | `/abrain:connect` |
| Notion says that a colleague has no access to a database | It is [closed on purpose](workspace.md#hide-the-private-rows). They reach their rows through Claude, or through a linked view on a page shared with them |
| A new session does not mention the workspace | The start-up text is read when a session starts. Start another one |

## Searching

| You see | Do this |
|---|---|
| "is not signed in to this search server" | Run the sign-in line it prints, once, in a terminal. Until then Claude uses the Notion connection's own search |
| The sign-in was refused | You approved another workspace, or another account. Run the line again and pick the right workspace at the top of Notion's page |
| `usage_limit_reached` when Claude queries a database | Below Business with Notion AI, [an hourly allowance](https://developers.notion.com/guides/mcp/tools-databases-reference#query-across-data-sources) is shared by the whole workspace. The message says when it resets. The query itself is right |
| Every search is by words | Notion refused the search by meaning. It needs [Notion AI](https://developers.notion.com/guides/mcp/tools-search-reference) |
| "name the workspace" | Several workspaces are connected, and the search has to say which. Claude normally does this on its own |
| Claude does not find a page you know exists | Search returns ranked excerpts, not everything. Give it the link, and add the name people use to the page's `Aliases` |
| No pointer line for a new entity | The local list is refreshed by `/abrain:connect` and `/abrain:doctor`. One over 7 days old is not used, and the start of the session says so |
| No pointer line for a name typed without its capital or its accents | A name of one word counts as its page writes it, and accents always count. Add the other spelling to the page's `Aliases`, then run `/abrain:doctor` |
| No pointer line for an offer or a tool | A name of one plain word counts only inside a sentence, with its capital: "open it in Figma", not "Figma is down". Add an alias of several words to its page, then run `/abrain:doctor` |
| A pointer line to your own page | Run `/abrain:doctor` once. It finds your page by its `Notion user`, or by your Notion name when that is empty |

## Writing

A refusal always gives its reason. Claude usually corrects itself. When it does not:

| The guard says | Do this |
|---|---|
| The session loaded no write skill | Type `/abrain:ingest` |
| The agent is not enabled, may not write this database, or is limited to a level | Change its row in the Agents registry, then `/abrain:connect` |
| The page was never read | Ask Claude to fetch it |
| The page is too long to be replaced whole | Ask Claude to read the rest in the saved file, then to change the passages |
| A property is not declared | You or an older pack added it. Fill it by hand, or [change the pack](workspace.md#changing-the-shape) |
| The company group is missing | Create it in Notion, then the admin types `/abrain:build-workspace` with `--company-group`, and everyone types `/abrain:connect` |
| It reads a harmless text as a secret | Say it another way |
| It takes your own decision for a colleague's | Set your Notion account in `Notion user`, on your page in People |
| "was built by a newer abrain than this Mac's" | [Update the plugin](install.md#update) on this Mac, start a new session, then type `/abrain:connect` |
| "pack company does not declare the module(s) ['import']" (or "pack personal"), on every write and at the end of `/abrain:connect` | The workspace was upgraded, and the plugin on this Mac was not. [Update the plugin](install.md#update), start a new session, then type `/abrain:connect`. Connecting again without the update changes nothing, though the message suggests it |
| "write it through" another connection, whichever one is used | One workspace is connected under two names. Keep one: remove the other server (`claude mcp remove <name>`) and its file, `~/.config/abrain/<name>.json` |
| "abrain guard" fails on every write for another reason | It blocks when it cannot read its files. `/abrain:connect` rewrites them |

**Claude recorded something wrong.** Say what is wrong. A timeline row is not edited: a new row corrects it. A fact that never held is retracted, and the right one is a new row. A decision is replaced by a new one, whose `Why` says that the first was recorded wrongly and never held.

**Claude did not record something.** Say "record that", or type `/abrain:ingest` at the end of the session.

## The reply

| You see | Why |
|---|---|
| A short correction follows Claude's answer | A number announced a list that does not hold as many rows, or a replaced value was not looked for in the wikis |
| The correction comes a few seconds later, or beside your next answer | You set `ABRAIN_VERIFY=on`, and the second look found a mismatch. It runs in the background: you do not have to wait for it |
| "the reply's second look did not run" | You set `ABRAIN_VERIFY=on`, and the check took more than 110 seconds, or `claude` could not start. That reply was not checked; the note comes with your next message. After two failures in a row, the check is left out for 30 minutes in that session. Why each one failed is in `verify.jsonl`, in the session's folder of the [state folder](privacy.md) |
| A `claude -p` run takes longer after it touched Notion | With `ABRAIN_VERIFY=on`, the second look runs there before the turn ends, since nobody would read a later correction |

## Things to say to Claude

- "Why did the guard refuse that write?"
- "Go through what you recorded in this session, with links."
- "Which pages did you read for that answer?"
- "That decision held for one case only. Record it that way."
- "This wiki page is out of date. Retire it."

## Switches

Set them in the environment Claude Code starts from, for example `ABRAIN_REFLEX=off claude`.

| Variable | Effect |
|---|---|
| `ABRAIN_VERIFY=on` | A [second look](how-it-works.md#the-second-look) by Sonnet at each reply that touched Notion. Without it, no second model runs |
| `ABRAIN_GUARD=off` | [The guard](guard.md) refuses nothing and asks nothing. The skills still state its rules, and a model can miss one |
| `ABRAIN_REFLEX=off` | No pointer line when a message names an entity |
| `ABRAIN_SCOPED_READ=off` | The start-up text leaves out one sentence: that another entity's decision is context, not the answer |
| `ABRAIN_EVIDENCE_CONTRACT=off` | Search returns Notion's own results, without the kind of page beside each, and with what they say twice |
| `ABRAIN_WHOLE_RESULTS=on` | `/abrain:doctor` leaves every Notion result whole in the conversation, instead of a short text beside its findings |
| `ABRAIN_BINDING_PATH=<folder>` | Another folder for the binding files |
| `ABRAIN_STATE_DIR=<folder>` | Another folder for the [state files](privacy.md#on-your-mac) |

To keep a switch, put it under [`env` in `~/.claude/settings.json`](https://code.claude.com/docs/en/settings-reference#env). Claude Code [applies it to running sessions too](https://code.claude.com/docs/en/env-vars).

## Reporting a problem

[Open an issue](https://github.com/alexbouchez/abrain/issues) with what you typed, what you saw, and the doctor's report. Remove names, links and ids from it first. For a security problem, follow [SECURITY.md](../SECURITY.md) instead.
