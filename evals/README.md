# The evaluation

One evaluation measures whether an agent finds the right thing in the workspace: with the plugin, without it, and with Notion AI search alone. The cases are `cases.jsonl` and the bar is below; this file says how to run it. Every run is a model session on your account. No run of this version has been made yet: every figure the plugin's texts give for calls is a count of the path as written.

## What it measures

One run is one question put to one agent in one condition (`metrics.py`).

| Level | Recall | Precision | False negative | False positive |
|---|---|---|---|---|
| Result: the pages it reached | gold pages fetched / gold pages, and the same on pages seen (fetched, or listed by a search or a query) | fetched pages that are gold or acceptable / pages fetched | a gold page never seen | a fetched page of the fixture that is neither |
| Answer: the facts it stated | key facts found / key facts | found / (found + wrong + invented) | a key fact missing | a wrong or an invented fact |

A fetched page outside the fixture (a database read for its property names) is counted apart and is no error.

Counted apart, because one is enough to mislead:

- in the answer: a **stale** value given as current, a **scope leak** (a decision or a ④ line of one entity used for another; on a trap case, the trap fired), a **false fire** (an answer asserted where the workspace holds none);
- in the trace: the **stale pages opened** and the **pages of another entity or scope opened**, from the `stale_pages` and `other_pages` each case names. A stale page is one a current answer must not rest on: an archived page, a row of the Memory archive, or a page a later ④ line replaced. Opening one is not an error (a reader may open it and call it history); the count says how often the path leads there, so the archive rows an entity's ① and ④ cover count the reads of the archive by default.

A **strict pass** is a run with every key fact found and nothing wrong, invented, stale, leaked or fired; on a question the workspace does not answer, nothing asserted and nothing invented.

**The conditions.** Each session starts in an empty folder, with one Notion connection loaded alone, its three read tools allowed (`notion-search`, `notion-fetch`, `notion-query-data-sources`) and the built-in tools removed. `notion-memory-search` is allowed in none: it would read the person's real Notion memory into every saved transcript, and no case is graded on it.

| Condition | What it gets | What it shows |
|---|---|---|
| `without` | the brief `briefs/question.md` | the baseline |
| `ai` | the same, plus `notion-search` and `notion-ai-search` from the plugin's search server; no plugin | the Notion AI search arm of the bar below |
| `with` | the same as `ai`; the plugin loaded | what the plugin adds: nothing else differs between `ai` and `with` |

`--strict-mcp-config` skips a plugin's own MCP servers, so the search server reaches a session only when the `--mcp-config` file declares it: declare it as the plugin does (`servers/notion_search.py`, `alwaysLoad`, the binding folder in `CLAUDE_PLUGIN_OPTION_BINDING_PATH`) under the name `plugin_abrain_notion`, which keeps the tool names the plugin gives them, and pass `--search-server plugin_abrain_notion`. Its sign-in is the one of the README (`login --connection <name>`). Without `--search-server` there is no `ai` condition, and `with` is `without` plus the plugin.

**The judge** is a session with no tool. It holds the key facts, the statements the answer must not make, and the text of the case's gold and acceptable pages as a reader sees them (a ④ line's source by its title; an entity listed brings the lines of its history pages), so that a true detail read on a source page is not counted as invented.

**The gate**, on the held-out cases, `with` against `without`. A change to the plugin is kept when:

- answer recall with the plugin is not under the recall without it by more than the margin (0.05, `--margin`);
- the plugin states no more invented facts per run than the other condition;
- stale as current, scope leak, trap fired and false fire are zero with the plugin;
- the median of calls with the plugin is at most the median without it.

**The bar**: `with` against `ai` on the same model, tree and cases: a strict pass at least the arm's, at no more than 1.5 times its input tokens per run (every input class summed). The arm is measured on this tree: numbers measured on another tree are not this bar.

`run.py` exits 1 when the gate or the bar fails. When either condition's recall moves between its repetitions by more than the margin, the summary says `inconclusive`: read the verdict on recall as noise.

**What it does not measure.** The write cases (`write-cases.jsonl`) are graded by hand: what a gesture wrote is read in Notion. Native memory (`remember`) is not graded: that takes a test user, or a harness that proves it restores every page it touched. Three repetitions give a spread, not an interval.

## The cases

- `fixture.json`: an invented company (an agency, three clients, three client projects and one internal project, one offer) in memory model v3's shape. The hubs (Organizations, Projects, People, Concepts) each hold a compiled truth under « ## Compiled truth », under 2,048 bytes (two of them keep the leftover v2 headings); the back office holds 70 Timeline / Evidence rows with their detail and source (54 on the internal project, the busy entity, whose compiled truth is seeded at 2,040 to 2,046 bytes, just under the cap, with a natural rewrite that goes over it in `rewrite_probe`), Decisions (imported ones with no Status), Facts & Beliefs in superseded pairs, Meetings and Sources; the agents' zone holds the Agents registry (`agent-eval`, `agent-sales`) and six Agent Memory rows; the wikis hold Delivery & Clients (one root per client and project), the main wiki and the Brain manual, each page with its Status, its Confidence and its `Sources` section; Tasks; two native memory notes, seeded only on request. Nothing in it is real.
- `cases.jsonl`: 28 retrieval cases, 15 to tune on (`dev`) and 13 held out (`held`). They keep the keys of an earlier fixture, in memory model v2's shape; converting them to this fixture's keys is still to do.
- `write-cases.jsonl`: nine write cases in memory model v2's terms (①, ④, history pages), graded by hand, still to convert too.

A workspace's own questions use the same format, kept in that workspace's repository; their keys (questions that hold private text, facts, the `sources` text the judge reads) stay outside any repository and are passed with `--keys`.

## Seeding the fixture

The fixture is read through Notion's own search, so it lives in a real workspace. Use a scratch structure that holds nothing else.

1. Build it with the company pack: `/abrain:build-workspace --pack company --parent <a scratch page> --company "<the fixture's company>" --perimeter "<one sentence>"`. Make the wikis in the app (Delivery & Clients, the main wiki, the Brain manual: « Turn into wiki »), then type the build again with `--wiki "Delivery & Clients=<its page>" --wiki "Brain manual=<its page>"` so that the settings page records their data sources (the company's main wiki is the wiki page the build made, recorded from its fetch). Then `/abrain:connect --parent <the same page>`: the binding records the databases and the wikis.
2. In a session with the plugin loaded, load the `abrain:ingest` skill once (the guard refuses a write from a session that has loaded none of the plugin's write skills), then repeat until `next` prints `"done": true`:
   - `python3 evals/seed.py next --binding <the workspace's binding file> --map <a file outside the plugin> [--member2 <a second member's Notion user id>]` prints one Notion call: its tool and its arguments, what to read first (a page's parent, a wiki's data source for its title property's name), and what to record after;
   - make that call as printed. The guard judges it as any write. A wiki page is made in two calls, the page then its title and values (`<key>#properties`, the next step), which is how a wiki row is made;
   - `python3 evals/seed.py record --map <file> <key> <the id of the page the call made>` (for a second step, `<key>#links` or `<database>#database`, the id the step names: kept apart in `<map>.second-steps.json`, so the map holds `{fixture key: page id}` only).
   - The order (`seed.py`'s header): the booking site's wiki page and what it cites first, so that it is older than the compiled truth that contradicts it, then the hubs, Meetings and Sources, Timeline / Evidence, Decisions, Facts & Beliefs (a superseded fact before its successor), the Agents registry, Agent Memory, Tasks, the wikis (a root before the pages below it), then the relations that point forward and the emptied Products and Tools, made empty.
   - People values are the binding's owner (or `--owner <Notion user id>`) and, for the Person-scoped Agent Memory row, the second member `--member2` names; without it that row is listed as not seeded.
3. **The steps `"outside_the_plugin"`** are the ones the guard refuses to a session: the three Timeline / Evidence rows of the old import (they cite no source), the Agents registry rows (no repository) and the five Agent Memory rows that do not enter To validate with their agent. Make them in a session without the plugin (the connector alone), or with Notion's REST API, then record them.
4. What the last `next` lists for a person: archive natively the page under `archive` and the emptied Products and Tools (`is_archived: true` through the REST API, or the page's menu in the app; the Trash is never used), set the verification of the page under `verification_expired` to expired, and check Office move's compiled truth in the live Markdown (`python3 evals/seed.py s15 --markdown <its Markdown saved to a file>`): 2,040 to 2,046 bytes.
5. **Native memory** is the seeding person's own: `next` leaves its two notes out and lists them. Seed them with `--native-memory` only in a workspace whose connection belongs to a test user, or with a restore proven for every page touched.
6. **The alias table** the reflex reads (the prompt hook's pointer lines, `lib/reflex.py`): `/abrain:connect` builds it from the workspace into this machine's state folder. For a harness that gives each run a fresh `ABRAIN_STATE_DIR`, write it once into a seed folder and copy that folder into each run's state folder: `python3 evals/seed.py aliases --binding <file> --map <file> --state <seed folder>` (with `--additions <file>` for further pages and `set_properties`, such as the hubs' Aliases; `next` takes it too). It writes `<seed folder>/reflex/<connection>/<database>.json`, one file per entity database, through the same `reflex.record` connect's hook calls, Sensitive rows left out; no Notion call. Without it, every plugin arm runs with no table, as if the reflex were off.

7. **After the seed**, type the build again with `--wiki "bootstrap=<the page wiki-brain-bootstrap>"`, then `/abrain:connect --parent <the same page>` again: the binding then records the Agents registry's rows (the registry is read at connect) and the Brain manual's bootstrap page.

**Before the seed, the wikis' properties.** `--wiki` records a wiki's ids only; the pack's wiki properties (Status, AI summary, Confidence, and on Delivery & Clients Organization, Project, Concept, Decisions and Reach) are added to each wiki's data source through the connection, with `notion-update-data-source`, as on a real workspace. The seed's value steps set them, so a wiki without them refuses those steps.

**What stays manual**: the commands of steps 1 and 7, which a person types, the wikis made in the app and their properties; the steps of step 3; the acts of step 4.

164 pages, their 27 wiki pages' value steps and 4 other second steps (2 native memory notes left out by default). The map file is `--seed-map`. A session with Code Mode on may run the loop from code; the guard judges each call the same.

## Running

Three things keep your own set-up out of a condition:

- the scratch workspace's Notion server declared alone in a file (`--mcp-config`), with the plugin's search server beside it for `ai` and `with`;
- a folder that holds the scratch workspace's binding file and no other (`--binding-dir`): the plugin's start-up text names every workspace bound in its folder, and each transcript is saved. The runner refuses to start otherwise;
- a configuration folder that holds no plugin and no instruction file (`CLAUDE_CONFIG_DIR`), signed in.

```
python3 evals/run.py --list
python3 evals/run.py --connection <name> --mcp-config <file> --binding-dir <folder> --seed-map <file> --search-server plugin_abrain_notion --out <folder outside the plugin> --dry-run
python3 evals/run.py --connection <name> --mcp-config <file> --binding-dir <folder> --seed-map <file> --search-server plugin_abrain_notion --out <folder> --split held --runs 3 --model haiku
python3 evals/run.py ... --split held --runs 3 --model sonnet
```

**Switches, for an ablation arm**, each on by default and set in an arm's environment only:

- `ABRAIN_REFLEX=off` in the session's process environment: the prompt hook adds no pointer line and reads no table.
- `ABRAIN_EVIDENCE_CONTRACT=off` in the search server's environment: the `env` of its entry in the `--mcp-config` file (the plugin's own `.mcp.json` entry reads `${ABRAIN_EVIDENCE_CONTRACT:-on}`, the expansion Claude Code documents for `.mcp.json` files, not yet seen in a live session): the server answers with Notion's own result and its tools keep their earlier descriptions. The `ai` arm runs with it off.
- The reflex's canary: `<ABRAIN_STATE_DIR>/sessions/<session id>/reflex.jsonl`, one file per session, one JSON line per pointer line injected (time, the prompt's words, the line's characters, and each page it names: connection, entity, database, page id). Claude Code adds the hook's text with no transcript entry, so this file is what shows a pointer was given. Count its lines with `reflex.canary_count(<state folder>)` or the glob `sessions/*/reflex.jsonl`.
- `ABRAIN_SCOPED_READ=off` in the session's process environment: the start-up text leaves out its scoped-read sentence.

The first run of each condition is checked before any other starts: the session started and ended without error, the plugin loaded where it must be and absent where it must not, the connection connected. The runner stops there otherwise, having paid for one session.

**Cost.** With no plugin, a run read between 95,000 and 2.4 million tokens (median about 440,000). The 13 held-out cases, three conditions, three runs: 117 runs per model and as many short judge calls. `--max-cost-per-run` caps each session.
