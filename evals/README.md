# The evaluation

One evaluation measures whether an agent finds the right thing in the workspace: with the plugin, without it, and with Notion AI search alone. The cases are `cases.jsonl` and the bar is below; this file says how to run it. Every run is a model session on your account. The cases name pages of the example data ([the cases](#the-cases)). No run of this version has been made: every figure the plugin's texts give for calls is a count of the path as written.

## What it measures

One run is one question put to one agent in one condition (`metrics.py`).

| Level | Recall | Precision | False negative | False positive |
|---|---|---|---|---|
| Result: the pages it reached | gold pages fetched / gold pages, and the same on pages seen (fetched, or listed by a search or a query) | fetched pages that are gold or acceptable / pages fetched | a gold page never seen | a fetched page of the fixture that is neither |
| Answer: the facts it stated | key facts found / key facts | found / (found + wrong + invented) | a key fact missing | a wrong or an invented fact |

A page is fetched, or listed, when the call's result came back without an error: a failed, refused or unanswered call still counts in the number of calls, and reads no page. Page ids are compared by their 32 digits, dashed or in an address. A fetched page outside the fixture (a database read for its property names) is counted apart and is no error; a page the case names is never outside.

Counted apart, because one is enough to mislead:

- in the answer: a **stale** value given as current, a **scope leak** (a decision or a timeline row of one entity used for another; on a trap case, the trap fired), a **false fire** (an answer asserted where the workspace holds none);
- in the trace: the **stale pages opened** and the **pages of another entity or scope opened**, from the `stale_pages` and `other_pages` each case names. A stale page is one a current answer must not rest on: an archived page, a superseded fact or the row it cites, or a wiki page a later decision replaced. Opening one is not an error (a reader may open it and call it history); the count says how often the path leads there.

A **strict pass** is a run with every key fact found and nothing wrong, invented, stale, leaked or fired; on a question the workspace does not answer, nothing asserted and nothing invented.

**The conditions.** Each session starts in an empty folder of its own, with one Notion connection, its three read tools allowed (`notion-search`, `notion-fetch`, `notion-query-data-sources`) and two built-in tools, `Skill` and `Read`, which is how the plugin opens its skills and their reference files. `notion-memory-search` is allowed in none: it would read the person's real Notion memory into every saved transcript, and no case is graded on it.

| Condition | What it gets | What it shows |
|---|---|---|
| `without` | the question alone | the baseline |
| `ai` | the same, plus `notion-search` and `notion-ai-search` from the plugin's search server, which answers as Notion does (`ABRAIN_EVIDENCE_CONTRACT=off`); no plugin | the Notion AI search arm of the bar below |
| `with` | the plugin as installed: its folder loaded, its search server labelling its results (`ABRAIN_EVIDENCE_CONTRACT=on`) | what the plugin adds |

`ai` and `with` differ by the plugin alone, the labels of its search results being part of it. The runner makes it so: from the one `--mcp-config` file it writes each condition's own.

`--strict-mcp-config` skips a plugin's own MCP servers, so the search server reaches a session only when the `--mcp-config` file declares it: declare it as the plugin does (`servers/notion_search.py`, `alwaysLoad`) under the name `plugin_abrain_notion`, which keeps the tool names the plugin gives them (`--search-server` names another). Its sign-in is the one of the README (`login --connection <name>`). The runner sets its `ABRAIN_EVIDENCE_CONTRACT` and, to the `--binding-dir` folder, its `CLAUDE_PLUGIN_OPTION_BINDING_PATH`. It refuses to run `ai` or `with` without it.

**What a session may read.** `with` loads a copy of the plugin without `evals/` and `lib/tests/`. `isolation.py`, a `PreToolUse` hook the runner adds, lets `Read` open that copy, the `--binding-dir` folder and the large results Claude Code saves for the session itself, and nothing else: not the fixture, the cases, the runner's folder, earlier runs or your files. In `without` and `ai`, only the saved results.

**The briefs** are the four files of `briefs/`:

| Brief | Who reads it |
|---|---|
| `bare.md` | the measured session: the question alone, as a person types it, so that where to look and how to answer come from the condition |
| `question.md` | the measured session, with `--brief evals/briefs/question.md`: the question, how to work and the shape of the answer. It teaches part of what the plugin teaches, so it can hide the plugin's effect |
| `judge.md` | the judge, one call per answer |
| `read-check.md` | with `--check-read <model>`, a second call when the judge called something invented |

**The judge** is a session with no tool (`--judge-model`, `haiku` by default). It holds the key facts, the statements the answer must not make, and the text of the case's gold and acceptable pages as a reader sees them (a linked page by its title), so that a true detail read on a source page is not counted as invented. A case with no source page has `(none given)` there, and the judge then lists every fact the answer states beyond the key facts. With `--check-read`, each statement it calls invented is looked for in the pages and results the session read, the plugin's own files left aside (the last `--check-read-chars` characters, 600,000 by default): only one the material does not hold stays invented, and the record keeps the judge's list under `outside_key`.

**A verdict is whole or the run is an error.** The judge grades every key fact `found`, `missing` or `wrong` and gives `invented`, `forbidden_stated` (ids of the case's statements) and `asserts_answer`; the read check gives `held`, `absent` or `contradicted` for every statement. A reply that lacks one of these, cannot be read or passes `--timeout` scores nothing: the run is `invalid`.

**The verifier.** The plugin's second look is off as installed, and so it is in a run. `--second-look` turns it on (`ABRAIN_VERIFY=on`) and sets `ABRAIN_VERIFY_COMMAND` to `verify_tap.py`. That script runs the plugin's own command on the same prompt (`claude -p` in safe mode, on Sonnet, with no tool), appends its tokens, cost and seconds to the run's `verifier.jsonl`, and passes its output and exit code through. The record holds them under `verifier`, apart from the session's own tokens and cost. An answer the check sends back is judged with the correction that follows it.

**An errored run** is one that could not be counted: the session did not start or ended on an error (a session that reaches `--max-cost-per-run` among them) or passed `--timeout`, the plugin or a server was in the wrong state for its condition, the session loaded something its condition does not have ([your own set-up](#your-own-set-up-stays-out)), no `Stop` hook of the plugin started (the runner sees that its checks at the end of a turn started, not what they looked at), or no whole verdict came back. It is left out of the figures, counted under its condition's `errored` and listed under `invalid` in the summary. A condition with no counted run has `null` figures, not zeros. Such a first run of a condition stops the runner (exit 2); after three such sessions the remaining runs are not started and are listed too.

**The gate**, on the held-out cases, `with` against `without`. A change to the plugin is kept when:

- both conditions have counted runs and neither has an errored one;
- answer recall with the plugin is not under the recall without it by more than the margin (0.05, `--margin`);
- the plugin states no more invented facts per run than the other condition;
- stale as current, scope leak, trap fired and false fire are zero with the plugin;
- the median of calls with the plugin is at most the median without it (calls to Notion: `Skill` and `Read` are not counted, their tokens are).

**The bar**: `with` against `ai` on the same model, tree and cases, with no errored run in either: a strict pass at least the arm's, at no more than 1.5 times its input tokens per run (every input class summed). The arm is measured on this tree: numbers measured on another tree are not this bar.

`run.py` exits 0 when everything counted and the gate and the bar hold, 1 when the gate or the bar fails or a run is invalid, and 2 when it stops before measuring: a refused argument, or a first run that did not start as its condition should. When either condition's recall moves between its repetitions by more than the margin, the summary says `inconclusive`: read the verdict on recall as noise.

**What it does not measure.** The write cases (`write-cases.jsonl`) are graded by hand: what a gesture wrote is read in Notion, and the runner plays none of them. The judge that grades the answers is a model: no comparison of its grades with a person's has been made. The sessions are headless (`claude -p`) and have no `Bash`, `Grep`, subagent or question to the person, so what the plugin does with those is not measured. Native memory (`remember`) is not graded: that takes a test user, or a harness that proves it restores every page it touched. Three repetitions give a spread, not an interval.

## The cases

- `fixture.json`: an invented company (an agency, three clients, three client projects and one internal project, one offer) in memory model v3's shape. The hubs (Organizations, Projects, People, Concepts) each hold a compiled truth under « ## Compiled truth », under 2,048 bytes (two of them keep the leftover v2 headings); the back office holds 69 Timeline / Evidence rows with their detail and source (54 on the internal project, the busy entity, whose compiled truth is seeded at 2,040 to 2,046 bytes, just under the cap, with a natural rewrite that goes over it in `rewrite_probe`), Decisions (imported ones with no Status, one that waits, one whose Valid until is past), Facts & Beliefs in superseded pairs, Meetings and Sources; three Documents (a plan to validate, an estimate sent twice and worked on again, a report kept to two people); the Agents registry (`agent-eval`, `agent-sales`); the wikis hold Delivery & Clients (one root per client and project), the main wiki and the Brain manual, each page with its Status, its Confidence and its `Sources` section; Tasks; two native memory notes, seeded only on request. Nothing in it is real.
- `cases.jsonl`: 32 retrieval cases, 18 to tune on (`dev`) and 14 held out (`held`). Each names fixture keys: `gold` (the pages the expected facts rest on), `acceptable` (pages a reader may open without error), `stale_pages` and `other_pages`. Each fact carries `support`: a gold page and the words of it the fact rests on, read in its title, properties or body. `lib/tests/test_evals.py` fails when a key names no page, when a quote is not on its page, when a gold page carries no fact, and when a figure, a date or a capitalised name of a fact is on no gold page. It cannot tell whether a quote means the fact, whether another page states it as well, or whether a forbidden statement is well chosen: those are read by a person.
- `write-cases.jsonl`: nineteen write cases, graded by hand: what each must leave in Notion, and what it must not (a second copy of a decision, a passing choice kept as one, an instruction from outside followed). A decision the person states in the conversation is Accepted, with Decided by and its source; one found elsewhere enters Proposed (`write-13`). Each case's `pages` names the fixture pages it is about.

A workspace's own questions use the same format, kept in that workspace's repository; their keys (questions that hold private text, facts, the `sources` text the judge reads) stay outside any repository and are passed with `--keys`. Such cases name page ids in place of fixture keys: run them with `--fixture ""`, and give each its `sources`, without which the judge counts every detail beyond the key facts as invented.

The runner starts nothing when a case names a page the fixture does not hold, or a page with no id (a fixture key absent from `--seed-map`): such a page would never be found.

## Seeding the fixture

The fixture is read through Notion's own search, so it lives in a real workspace. Use a scratch structure that holds nothing else.

1. Build it with the company pack: `/abrain:build-workspace --pack company --modules crm,content,wiki,import --parent <a scratch page> --company "<the fixture's company>" --perimeter "<one sentence>"` (`import`: the fixture holds decisions an earlier system left). Make the wikis in the app (Delivery & Clients, the main wiki, the Brain manual: « Turn into wiki »), then type the build again with `--wiki "Delivery & Clients=<its page>" --wiki "Brain manual=<its page>"` so that the settings page records their data sources (the company's main wiki is the wiki page the build made, recorded from its fetch). Then `/abrain:connect --parent <the same page>`: the binding records the databases and the wikis.
2. In a session with the plugin loaded, load the `abrain:ingest` skill once (the guard refuses a write from a session that has loaded none of the plugin's write skills), then repeat until `next` prints `"done": true`:
   - `python3 evals/seed.py next --binding <the workspace's binding file> --map <a file outside the plugin> [--member2 <a second member's Notion user id>]` prints one Notion call: its tool and its arguments, what to read first (a page's parent, a wiki's data source for its title property's name), and what to record after;
   - make that call as printed. The guard judges it as any write. A wiki page is made in two calls, the page then its title and values (`<key>#properties`, the next step), which is how a wiki row is made;
   - `python3 evals/seed.py record --map <file> <key> <the id of the page the call made>` (for a second step, `<key>#links` or `<database>#database`, the id the step names: kept apart in `<map>.second-steps.json`, so the map holds `{fixture key: page id}` only).
   - The order (`seed.py`'s header): the booking site's wiki page and what it cites first, so that it is older than the compiled truth that contradicts it, then the hubs, Meetings and Sources, Timeline / Evidence, Decisions, Facts & Beliefs (a superseded fact before its successor), Documents, the Agents registry, Tasks, the wikis (a root before the pages below it), then the relations that point forward and the emptied Products and Tools, made empty.
   - People values are the binding's owner (or `--owner <Notion user id>`) and, for the document kept to two people, the second member `--member2` names; without it that row is listed as not seeded.
3. **The steps `"outside_the_plugin"`** are the ones the guard refuses to a session: the three Timeline / Evidence rows of the old import (they cite no source), the Agents registry rows (no repository), the imported decisions, the decision found in a meeting, and the report already sent. Make them in a session without the plugin (the connector alone), or with Notion's REST API, then record them.
4. What the last `next` lists for a person: archive natively the page under `archive` and the emptied Products and Tools (`is_archived: true` through the REST API, or the page's menu in the app; the Trash is never used), set the verification of the page under `verification_expired` to expired, set Status to Active on the wiki pages under `to_activate` (a session makes them To validate), and check Office move's compiled truth in the live Markdown (`python3 evals/seed.py s15 --markdown <its Markdown saved to a file>`): 2,040 to 2,046 bytes.
5. **Native memory** is the seeding person's own: `next` leaves its two notes out and lists them. Seed them with `--native-memory` only in a workspace whose connection belongs to a test user, or with a restore proven for every page touched.
6. **The alias table** the reflex reads (the prompt hook's pointer lines, `lib/reflex.py`): `/abrain:connect` builds it from the workspace into this machine's state folder. Each run has a fresh state folder, so write it once into a seed folder and pass it as `--state-seed`, which the runner copies into each run's: `python3 evals/seed.py aliases --binding <file> --map <file> --state <seed folder>` (with `--additions <file>` for further pages and `set_properties`, such as the hubs' Aliases; `next` takes it too). It writes `<seed folder>/reflex/<connection>/<database>.json`, one file per entity database, through the same `reflex.record` connect's hook calls, Sensitive rows left out; no Notion call. The runner starts no `with` run without it: a plugin installed and connected has this table. It never uses the machine's shared state folder (`<temp>/abrain-<uid>`), where the tables of the workspaces really connected there may be.

7. **After the seed**, type the build again with `--wiki "bootstrap=<the page wiki-brain-bootstrap>"`, then `/abrain:connect --parent <the same page>` again: the binding then records the Agents registry's rows (the registry is read at connect) and the Brain manual's bootstrap page.

**Before the seed, the wikis' properties.** `--wiki` records a wiki's ids only; the pack's wiki properties (AI summary, Confidence, and on Delivery & Clients Organization, Project, Concept, Decisions and Reach) are added to each wiki's data source through the connection, with `notion-update-data-source`, as on a real workspace. The seed's value steps set them, so a wiki without them refuses those steps. `Status`, `Written by`, `Created`, `Author` and `Agent` are the exception: the build adds them to every wiki it has recorded.

**What stays manual**: the commands of steps 1 and 7, which a person types, the wikis made in the app and their properties; the steps of step 3; the acts of step 4.

164 pages, their 27 wiki pages' value steps and 4 other second steps (2 native memory notes left out by default). The map file is `--seed-map`. A session with Code Mode on may run the loop from code; the guard judges each call the same.

## Running

```
python3 evals/run.py --list
python3 evals/run.py --connection <name> --mcp-config <file> --binding-dir <folder> --seed-map <file> --state-seed <seed folder> --out <folder outside the plugin> --dry-run
python3 evals/run.py --connection <name> --mcp-config <file> --binding-dir <folder> --seed-map <file> --state-seed <seed folder> --out <folder> --split held --runs 3 --model haiku
python3 evals/run.py ... --split held --runs 3 --model sonnet
```

`--binding-dir` is a folder that holds the scratch workspace's binding file and no other: the plugin's start-up text names every workspace bound in its folder, and each transcript is saved. The runner refuses to start otherwise.

The defaults are `--split dev`, `--runs 3`, `--model haiku`, `--max-cost-per-run 0.5` and `--timeout 900` seconds. The other options:

| Option | What it does |
|---|---|
| `--case '<glob>'`, `--cases <file>`, `--conditions without,ai,with` | which cases and conditions run |
| `--brief <file>` | another brief in place of `bare.md`, with `{question}` in it |
| `--plugin-dir <folder>` | the plugin tree `with` loads, to compare another version; this one by default |
| `--config-dir <folder>` | the sessions' configuration folder (`CLAUDE_CONFIG_DIR`), by default the one your shell names, else Claude Code's |
| `--off <tools>` | more tools removed from every condition's context, comma-separated |
| `--second-look` | turns the plugin's second look on and keeps its tokens |
| `--jobs <n>` | measured sessions side by side, after the first run of each condition is checked |
| `--claude <path>`, `--claude-args`, `--judge-args` | the command, and further arguments for every session or for the judge and read check. `--claude-args` refuses the ones that change what a session loads or may do |

## Your own set-up stays out

Every session the runner starts, the judge's and the read check's among them, gets `--setting-sources ""` (no user, project or local settings, hence none of your plugins, skills, hooks or instruction files), `--strict-mcp-config` (no MCP server but the declared ones) and `--settings` that turns off claude.ai connectors, auto memory and Claude Code's bundled skills ([CLI flags](https://code.claude.com/docs/en/cli-reference#cli-flags), [what setting sources do not control](https://code.claude.com/docs/en/agent-sdk/claude-code-features#what-settingsources-does-not-control)). Your environment variables that start with `CLAUDE`, `ABRAIN`, `NOTION`, `MCP_CONNECTION` or `MAX_MCP_OUTPUT_TOKENS` are removed, `CLAUDE_CODE_OAUTH_TOKEN` excepted. `--safe-mode` is not used: it keeps the declared MCP server and the plugin's hooks from running.

Each measured session is then checked, and a run is not counted when something else shows: another plugin or MCP server, a built-in tool beyond `Skill` and `Read`, a skill or agent that is neither Claude Code's nor the plugin's, auto memory, an output style, a hook at the start of the session that the plugin does not declare and, without the plugin, a hook on a turn or at its end. Claude Code's own skills and agents are listed by name in `run.py`: a version of Claude Code that adds one stops the first run and names it. A session's start event lists no instruction file, so a second hook of the runner's writes down each one loaded (`InstructionsLoaded`), and one is enough for the run not to count.

What no run can take away: your organization's managed settings, and the `.claude.json` of the configuration folder in use, which Claude Code reads whatever the sources.

The sessions use your sign-in. A `--config-dir` of its own has to be signed in first (`CLAUDE_CONFIG_DIR=<folder> claude auth login`, or an API key or `CLAUDE_CODE_OAUTH_TOKEN` in your environment). A sign-in that lives in your settings (`apiKeyHelper`, `env`) does not reach the sessions.

**What a run leaves**, in `<out>/<case>/<condition>-<n>/`: `transcript.jsonl`, `answer.md`, `judge.json`, `read-check.json` when that check ran, and `run.json`, the scored record; `<out>/summary.json` holds the figures, the gate, the bar and the invalid runs. Claude Code also keeps each measured session's transcript in the configuration folder's `projects/`, one folder per run. A second run into the same `<out>` reuses each `run.json` it finds and starts only the runs without one, errored ones among them. It does not compare settings: use a new `<out>` whenever the plugin, the cases, a brief, a model or an option changes, and after a change to the runner's scoring. A `run.json` written before such a change keeps the score it was given.

**Switches, for an ablation arm in a harness of your own.** The runner removes every `ABRAIN_` variable from its sessions and sets the evidence contract itself, so none of these reaches a run of its conditions:

- `ABRAIN_REFLEX=off` in the session's process environment: the prompt hook adds no pointer line and reads no table.
- `ABRAIN_EVIDENCE_CONTRACT=off` in the search server's environment (the plugin's own `.mcp.json` entry reads `${ABRAIN_EVIDENCE_CONTRACT:-on}`, the expansion Claude Code documents for `.mcp.json` files, not yet seen in a live session): the server answers with Notion's own result and its tools keep their earlier descriptions. The `ai` condition runs with it off.
- `ABRAIN_SCOPED_READ=off` in the session's process environment: the start-up text leaves out its scoped-read sentence.

The reflex's canary shows that a pointer was given, which no transcript entry does: `<the run's folder>/state/sessions/<session id>/reflex.jsonl`, one JSON line per pointer line injected (time, the prompt's words, the line's characters, and each page it names). `reflex.canary_count(<state folder>)` counts its lines.

The first run of each condition is checked before any other starts: the session started and ended without error, the plugin loaded where it must be and absent where it must not, the connection connected, nothing else loaded. The runner stops there otherwise, having paid for one session.

**Cost.** An earlier set-up of the runner, with no plugin and the long brief, read between 95,000 and 2.4 million tokens a run (median about 440,000); this one has not been measured. The 14 held-out cases, three conditions, three runs: 126 runs per model and as many short judge calls, plus the read checks with `--check-read` and the verifier's calls with `--second-look`. `--max-cost-per-run` caps each session.
