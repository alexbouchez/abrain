# Where abrain's rules come from in GBrain

abrain follows the model of [GBrain](https://github.com/garrytan/gbrain). The files a session reads state each rule alone, to stay short; this page gives the source of each, at commit 555ccfb.

| Rule in abrain | Source in GBrain |
|---|---|
| The compiled truth is rewritten when the evidence changes, the timeline appended | [compiled-truth.md L100-L110](https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/compiled-truth.md?plain=1#L100-L110) |
| "REWRITE means rewrite, not append" | [compiled-truth.md L103-L106](https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/compiled-truth.md?plain=1#L103-L106) |
| A take's `who`, `weight`, `resolved` and `quality` (here Holder, Weight, Resolved on, Outcome); a fact's `confidence` | [fence-format.md L90-L96](https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/fence-format.md?plain=1#L90-L96), and L44 |
| What an agent writes stays marked as written by an agent | [memory-trust.md](https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/memory-trust.md) |
| The brain is looked up first, by a table, "Which gbrain call for which lookup" | [brain-first.md L8-L29](https://github.com/garrytan/gbrain/blob/555ccfb/skills/conventions/brain-first.md?plain=1#L8-L29) |
| A search's count does not say that everything was found | brain-first.md L112-L116 |
| A search's first result ranks, it does not identify a person | brain-first.md L57-L76 |

## What is abrain's own

- **Recording without being asked.** GBrain's automatic capture is [off by default](https://github.com/garrytan/gbrain/blob/555ccfb/skills/signal-detector/SKILL.md?plain=1#L76-L81): until its user has turned it on, it [writes only what they ask to save](https://github.com/garrytan/gbrain/blob/555ccfb/skills/ingest/SKILL.md?plain=1#L76-L80). abrain records from the first session what you decide and what lastingly changes. [What to tell your team](privacy.md#what-a-colleague-can-see).
- **The register of decisions.** GBrain's base model has no decision. Its company pack has [a page type for one](https://github.com/garrytan/gbrain/blob/555ccfb/src/core/schema-pack/base/company-brain.yaml?plain=1#L74-L79), with [its owner and what it replaces](https://github.com/garrytan/gbrain/blob/555ccfb/src/core/schema-pack/base/company-brain.yaml?plain=1#L170-L175). abrain keeps one row for each, written nowhere else, and asks of it how far it holds, why, and whether it is in force or waits for a person's yes.

## The lookups, call by call

`reference/lookup.md` is this Notion brain's version of GBrain's table.

| Lookup | GBrain's call |
|---|---|
| An entity page, by name or alias | `find_pages`, `entity` |
| What is true about it now | `get_page` |
| Its timeline | `get_timeline` |
| Its decisions | none of their own: `recall`, or `list_pages` by type |
| Its facts and takes | `recall` for facts, the takes fence for takes |
| A wiki page | `query`, `get_page` |
| What the brain knows about a topic | `search`, `query` |
| Who points to a page | `get_backlinks` |
| All that is in force on it, in one message | none: `get_page`, then `recall` |
| A plan, a report, a document | `find_pages` by type |
