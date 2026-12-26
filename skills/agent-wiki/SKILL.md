---
name: agent-wiki
description: "Where the wiki of Matt Pocock's chief-of-staff skill (renamed ea upstream) lives in this Notion brain, and how its ingest, query and lint run through abrain. Use as soon as the chief-of-staff or ea skill is in use, before its first look for a wiki, and whenever that wiki is read or written."
---

# agent-wiki

The chief-of-staff skill (`ea` in `mattpocock/skills`) keeps its memory in a wiki and looks first for a shared one the agents already keep. Here that shared wiki is in Notion: the hub of the entity the work serves, and the rows related to it. Follow the chief-of-staff skill as written. This page only says where its wiki is and how it is read and written.

**The hub plays `index.md`.** It is the entity page that the abrain lines in the repository's instruction file name: a Projects row (Dossiers on the personal side) or another hub. With no such line, it is the hub of the project the work is about, found by its name; ask when two match. Its Compiled truth and its three views (wiki pages; decisions and active facts; timeline) are the index.

**Where each thing goes** (the skill's "one page per topic"):

- A decision: a Decisions row.
- A dated event or claim (a merged pull request, a test result, what a subagent found about the project): a Timeline / Evidence row.
- A stable fact or a take: a Facts & Beliefs row.
- Where the project stands now: the hub's Compiled truth, rewritten in place.
- A lesson for other agents: an Agent Memory row, a short title and the lesson in its page (`${CLAUDE_PLUGIN_ROOT}/reference/lessons.md`), scoped to this agent or to the project.
- A person's own preference: that person's Notion memory, through `/abrain:remember`.
- An explanation no row holds (how a subsystem or a client's process works): a wiki page related to the hub.
- How to build, run or change this repository's code: the repository's instruction files, because it tells the agent how to behave. It is not wiki.
- What an agent or subagent did (its run): nowhere.

**The three operations.**

- Ingest: `/abrain:ingest`. It writes each row linked to the hub, and its rules win where they differ from the skill's.
- Query: one fetch of the hub, then filtered queries of its rows (`${CLAUDE_PLUGIN_ROOT}/reference/lookup.md`). A fetch does not unfold the views.
- Lint: read the hub and its rows, and make each correction through `/abrain:ingest`.

**Write history.** Each row is dated and cites the commit, issue or pull request it rests on by its full GitHub link (`https://github.com/<owner>/<repo>/pull/<n>`). A changed decision or fact is a new row that supersedes the old one. The Compiled truth is the one place written in the present tense: it is rewritten whole, and each claim about code in it carries its date or commit.

**Nothing of the wiki in the repository.** Write no `wiki/` folder, no `index.md` and no notes file. When abrain or its Notion connection cannot be reached, say so and hold what was learned until it can.
