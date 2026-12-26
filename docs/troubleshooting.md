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
| The build stops halfway | Type the same `/abrain:build-workspace` line again. It continues from what exists |
| Notion refuses a call during the build | Read the reason it gives. On a plan below Business it can be the hourly allowance: wait, then type the line again |
| The build made fewer databases than the pack declares | "Brand Kit" and "Confidential register" wait for `--place`. See [install.md](install.md#what-the-build-leaves-to-you) |

## Connecting

| You see | Do this |
|---|---|
| "no page titled "abrain settings" was found" | The workspace is not built, or your account cannot open the page. Ask the admin. A search can also miss a new page: try once more |
| The workspace holds several structures | `/abrain:connect --connection <name> --parent <"Data foundation" page>` |
| A connection is missing from the list | It is not signed in. Type `/mcp`. If your Notion server is a connector from claude.ai, check that no settings file has [`disableClaudeAiConnectors`](https://code.claude.com/docs/en/mcp#disable-claude-ai-connectors) set to `true` |
| The doctor says the binding is stale | `/abrain:connect` |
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
| No pointer line for an offer or a tool | A name of one plain word counts only inside a sentence, with its capital: "open it in Figma", not "Figma is down". Add an alias of several words to its page, then run `/abrain:doctor` |
| A pointer line to your own page | Run `/abrain:doctor` once. It finds your page by its `Notion user`, or by your Notion name when that is empty |

## Writing

A refusal always gives its reason. Claude usually corrects itself. When it does not:

| The guard says | Do this |
|---|---|
| The session loaded no write skill | Type `/abrain:ingest` |
| The agent is not enabled, may not write this database, or is limited to a level | Change its row in the Agents registry, then `/abrain:connect` |
| The page was never read, or is too long to read in one fetch | Ask Claude to fetch it. If it is too long, only the compiled truth of an entity page can still be rewritten. For the rest, shorten the page in Notion or split it |
| A property is not declared | You or an older pack added it. Fill it by hand, or [change the pack](workspace.md#changing-the-shape) |
| The company group is missing | Create it in Notion, then the admin types `/abrain:build-workspace` with `--company-group`, and everyone types `/abrain:connect` |
| It reads a harmless text as a secret or a doubt | Say it another way. For a doubt in a row's text, put the person's own words between quotes |
| "abrain guard" fails on every write | It blocks when it cannot read its files. `/abrain:connect` rewrites them |

**Claude recorded something wrong.** Say what is wrong. A timeline row is not edited: a new row corrects it. A fact is retracted, a decision is superseded.

**Claude did not record something.** Say "record that", or type `/abrain:ingest` at the end of the session.

## The reply

| You see | Why |
|---|---|
| A short correction follows Claude's answer | A number in the reply did not match the rows it links, or a replaced value was not looked for in the wikis |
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
