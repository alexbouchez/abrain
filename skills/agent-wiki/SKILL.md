---
name: agent-wiki
description: "Where the wiki of Matt Pocock's chief-of-staff skill (renamed ea upstream) lives in this Notion brain, and how its ingest, query and lint run through abrain. Use as soon as the chief-of-staff or ea skill is in use, before its first look for a wiki, and whenever that wiki is read or written."
---

# agent-wiki

The chief-of-staff skill (`ea` in `mattpocock/skills`) keeps its memory in a wiki and looks first for a shared one the agents already keep. Here that shared wiki is in Notion: the hub of the entity the work serves, and the rows related to it. Follow the chief-of-staff skill as written. This page only says where its wiki is and how it is read and written.

**The hub plays `index.md`.** It is the entity page that the abrain lines in the repository's instruction file name: a Projects row (Dossiers on the personal side) or another hub. With no such line, it is the hub of the project the work is about, found by its name; ask when two match. Its Compiled truth and its views (documents; wiki pages; decisions and active facts; timeline) are the index.

**Where each thing goes** (the skill's "one page per topic"):

- A decision: a Decisions row.
- Something else that happened to the project (a merged pull request, a release, an incident): a Timeline / Evidence row.
- A stable fact or a take: a Facts & Beliefs row.
- Where the project stands now: the hub's Compiled truth, rewritten in place.
- A plan, a report or another deliverable of the work: a Documents row (`${CLAUDE_PLUGIN_ROOT}/reference/documents.md`).
- An instruction a person gives to agents: after their yes, this repository's instruction files, or their own user-level instructions when several agents need it.
- A person's own preference: that person's Notion memory, through `/abrain:remember`.
- An explanation no row holds (how a subsystem or a client's process works): a wiki page related to the hub (`${CLAUDE_PLUGIN_ROOT}/reference/knowledge.md`, before it is made).
- How to build, run or change this repository's code: the repository's instruction files, because it tells the agent how to behave. It is not wiki.
- What an agent or a subagent did, tested or concluded: nowhere, whatever it is about (`ingest`, « Never in Notion »). What it found is recorded from the source it read, once this session fetched it, or from the person's own words when they state it.

**The three operations.**

- Ingest: `/abrain:ingest`. It writes each row linked to the hub, and its rules win where they differ from the skill's.
- Query: the hub and what is in force on it, in one message (`${CLAUDE_PLUGIN_ROOT}/reference/read-an-entity.md`), then filtered queries of its other rows (`lookup.md`, beside it). A fetch does not unfold the views.
- Lint: read the hub and its rows, and make each correction through `/abrain:ingest`.

**Write history.** Each row is dated and cites the commit, issue or pull request it rests on by its full GitHub link (`https://github.com/<owner>/<repo>/pull/<n>`): Source URL on a Timeline / Evidence row, a Sources row for a decision or a fact. A changed decision or fact is a new row that supersedes the old one. The Compiled truth is the one place written in the present tense: it is rewritten whole, and each claim about code in it carries its date or commit.

**Nothing of the wiki in the repository.** Write no `wiki/` folder, no `index.md` and no notes file. When abrain or its Notion connection cannot be reached, say so and hold what was learned until it can.
