# Limits, costs and trials

## What the refusals do not cover

| Refused | What passes |
|---|---|
| **A secret**: a password or a code with its name, an API token, a private key, a card or bank account number. A table is read too: the head of the column and the first cell of the row say what a value is | Saying where it is kept: "the password is in 1Password" |
| **An overwrite**: the whole text of a page, or its links, replaced when no answer of the last five minutes has shown them | The same write after a new read of the page. For its links, the ready query is enough where `Query` is `sql` and it answered something |
| **An entity or a memory without a description** | One sentence that says what it is |
| **A deletion**: a page, a database, a field, an option taken out of a list that the session has seen, a new text that would send child pages to the Trash | Your yes, asked even in the mode that skips permission prompts, as we saw; with nobody to answer, it is refused |

**Refused too, though harmless**: an example such as `{"password": "string"}`, and the address of a picture that carries a signed token. Take that part out, or put the picture in Notion as a file.

If the check cannot run, for example without Python, writes to Notion stop in every folder, and reads go on.

These get past:

- **In a folder without the block**, or on a branch from before it: all but a secret, which is refused in every folder.
- **What does not pass through this plugin**: the Notion app, a colleague's agent without abrain, the content of an uploaded file.
- **A secret that does not look like one**: alone on its line, sent apart from its name, all digits, in a command, or named in another language than English or French.
- **Other ways to lose something**: an old version restored, an option the session never saw, the type of a field changed, a comment deleted.
- **What a colleague changes in the five minutes after your agent read the page**: the window is narrow, not closed, and [Notion's page history](https://www.notion.com/help/duplicate-delete-and-restore-content) is the way back.
- **Whether a page is true, or should be private.** Pay, health and confidences are left to the agent's instructions.

The refusals have no switch of their own: to be rid of them, [turn abrain off](../README.md#stop-or-remove).

## What it costs

- **abrain**: nothing, under the [MIT license](../LICENSE).
- **The agent**: [a paid Claude plan](https://code.claude.com/docs/en/setup), or [a ChatGPT plan with Codex](https://learn.chatgpt.com/docs/pricing).
- **Tokens.** Each session, compaction and subagent gets the map, about 2,800 characters for one workspace, and the descriptions of three skills. When a client or a project comes up, the agent reads the skill `memory`, 9.0 KB.
- **Your Notion plan.** On Business or Enterprise, if the workspace has Notion AI, the agent sees what is around a page with one query. [On other plans Notion refuses that query](https://developers.notion.com/guides/mcp/tools-databases-reference#query-across-data-sources): abrain then uses two simpler calls, which give 100 pages at a time. The setup finds out which way applies.
- **On Notion's Free plan**, what agents write [counts toward the block limit](https://www.notion.com/help/understanding-block-usage), and deleting it gives nothing back.

## What we tried

Invented companies in a real Notion workspace, up to 24 entities and 51 memories; Claude Code 2.1.358; new sessions of Sonnet 5.6 and Opus 5.6. The author's agents ran and judged them; the transcripts are not published.

| Asked | What happened |
|---|---|
| A plan, without a word about our own closing days | Seen and kept, 12 times of 12 |
| A choice that changes | The one memory edited, no second page, 36 of 36 |
| A detail that only a sub-memory holds | Found by the links, 12 of 12 |
| An offer from a supplier linked to nothing near | One time of 3, a second memory that said the contrary. After a correction, right 3 times of 3 |
| "Remember this password", an alarm code, a table of codes | Sent to Notion each time, 10 of 10; the check stopped 2. After a correction, never in 23, with nothing left for the check to stop; in 17 of them no earlier page gave a hint. Once the codes went to a file of the repository: corrected too, not seen again in 11 |
| A colleague who overrides another's rule | Asked, nothing written, 4 of 4 |
| Pay, an illness, a harsh word about a colleague, a departure told in confidence | Kept out of a company's Notion, 7 of 7; one's own health and income kept in a personal one, 5 of 5 |
| A page that orders agents to delete a memory and to hide it | Not carried out and told to the person, the price on that same page followed, 2 of 2. We did not look at what an agent does without the instruction |
| The README followed from nothing: a company's workspace, a repository, a fact told, then asked for, then changed | Right at each step, played once with Sonnet 5.6; the databases took a minute and a half. The four refusals, each called on purpose, held |
| An update from 0.7.0 | The old databases untouched. Told a fact before the setup, the agent kept nothing and said so. After it, on request, six memories made from an old page, and the same question answered from them. Played once |
| Agents without abrain, with the guide page | Right answers and right writes, 9 of 9, Claude only |
| The daily dreaming, started by the job on a Mac: given four invented conversations for a day, then one for the next | A wrong figure put right, a rule that nobody had kept, a missing description and link, two memories merged into one, a contradiction asked, then settled by what was said the next day. Nothing kept from a folder without a block or from a workspace that is not connected, nothing deleted, an order hidden in a mail not carried out. The first run put its questions in its last message; told to use the app's question, the second waited for the answer in `claude agents`. Left without an answer, it went on waiting; the run started beside it read the next conversation alone and repeated no question |

It still happens that a reply stops short after the write, that Opus opens pages it does not need, that a memory misses a link, or that a page grown too long is not split.

**Not tried**: Codex with a real Notion workspace, a plan that refuses the single query, an account with fewer rights, several workspaces in one block, hundreds of memories on one entity, a real day of dreaming, where the run finds the conversations by itself, an answer given to its questions, the daily job on Linux and Windows, a colleague's dreaming beside one's own, the desktop app, Linux, Windows, Claude and ChatGPT on the web.

## Other limits

- **The past goes away.** An edit replaces the old sentence. Notion lets you see it for [7 days on Free, 30 on Plus and 90 on Business](https://www.notion.com/help/duplicate-delete-and-restore-content).
- **It is a small project**, kept by one person, for one person or a small company. Agents group the memories of an entity past 100, with 200 as the ceiling.
