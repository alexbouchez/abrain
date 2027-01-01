---
name: init
description: "Prepares a Notion workspace (the bases Entities, Memory and Tasks) or a repository (its block in AGENTS.md) for abrain, and starts or stops the daily dreaming. Use it when the person asks for one of these, to leave abrain 0.7.0, or when the start text says that the block is not whole."
---

# Init

A **repository** gets a block that says where its knowledge is in Notion. A **workspace** gets the three bases that hold that knowledge. Do the one the request is about; a repository whose workspace has no bases needs both, the workspace first.

Look, propose once, write on the yes, say what changed. When everything is whole already, write nothing, ask nothing, and say so.

`prepare.py` below is `python3 -I <folder of this file>/scripts/prepare.py`, its whole path written out, one command per call. It never reaches Notion: you do, with the tools of the connection, and not with `get-context`, which does not know these bases. `fetch` stands for `mcp__<connection>__notion-fetch`, and so on.

On an entity you make, `Origin` and `Last session` are this conversation: `${CLAUDE_SESSION_ID}`, or in Codex the value of `$CODEX_THREAD_ID`. `Last repo` is the name of the repository, if there is one.

## 1. Look

This step writes nothing.

1. **The repository**, unless the request is about a workspace alone. In `AGENTS.md`, `CLAUDE.md`, `.claude/CLAUDE.md` and `CLAUDE.local.md`, those that exist: the block (`<!-- abrain:begin -->` to `<!-- abrain:end -->`), the marked lines of 0.7.0 (`<!-- abrain setup v1 -->` to `<!-- abrain setup end -->`), and every other line that names abrain. In `.claude/settings.json`, an abrain of another marketplace: with both on, the hooks of one alone run. Then who reads the repository besides this person: anyone (`gh repo view --json visibility`), or some (`gh api repos/{owner}/{repo}/collaborators --jq '.[].login'`). Without a remote, or with no account but theirs (`gh api user --jq .login`), nobody does. Otherwise step 3 asks whether one of them is from outside, a client or a subcontractor: the block names clients and projects. What step 3 and 4 say of a public repository holds for one that somebody outside reads.
2. **The connection**: each Notion connection of the session is one workspace. Take the one that the person or the block names; when several fit, ask in step 3. A repository may work in several: each is looked at, and gets its own list in the block. **Others write too** in one that has its own organization, unless the person, the block or the guide page says that they write there alone. There, call `get-self`: abrain keeps who the person is, to tell their memories from their colleagues'. Codex changes the dashes in the names of tools: there, `codex mcp list` gives the connection's name.
   No Notion tool in the session: say how to sign in (`/mcp` in Claude Code; `codex mcp add <name> --url https://mcp.notion.com/mcp`, then `codex mcp login <name>`), and go on only with ids and names that the person gives.
3. **The bases**, by the first of these that applies:
   - the ids of the block;
   - the page that the person names: `fetch` it, and the page « abrain » on it when there is one. Only the databases directly on one of these two count, not those of other sub-pages;
   - otherwise `search` for « Entities » and « Memory »: two databases of exactly these names on one same page. Databases of other names, such as those of 0.7.0, are another model: leave them.

   The `fetch` of their page, or of a database, gives each data source: `collection://…`, the id that the block and the calls use. Then try the plan, as step 4 says for `Query`: it may have changed.
4. **The version that prepared the workspace**: `fetch` Memory, then the guide page « AGENTS WITHOUT ABRAIN… » that its description leads to. Its « Guide version » is what `prepare.py version` prints, or the workspace is not up to date, even when the block is whole. Its « Others write here » holds for the block too.

A base that is absent, a guide page that is absent or of another version, or a request about the workspace: follow [references/workspace.md](references/workspace.md), then come back for the repository.

## 2. Choose the entities

The block names the entities whose memories the agents of this repository need in nearly every session: usually one to three, such as its project and the client it is for.

- What the repository is about: its README, its instruction files, its name. An « Entity page » in the lines of 0.7.0 gives a name to look for; its address is that of another base.
- What the workspace holds, `query-data-sources` on Entities (more than 100: `search` by name):

```json
{"data": {"mode": "rows", "data_source_url": "collection://<ENTITIES>", "filter_properties": ["Name", "Type", "Description"], "limit": 100}}
```

- The own organization, whose rules apply to all the work, is the one that the same call gives with `"filter": {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "organization.relation", "propertyType": "multi_select", "operator": "enum_contains", "value": {"type": "exact", "value": "us"}}]}`. It has its own line, and is not repeated under « Start from ».
- An entity that the repository plainly needs and the workspace does not have: propose it in a sentence, with its reason. Read [« Starting it » of the skill memory](../memory/references/entity.md#starting-it) before you propose: it is worked out with the person, then made, before the block that names it is written. The repository itself is one, of the type `repository`, when agents of other repositories read this workspace.

## 3. Propose

One short message in the person's language, and end your turn there: the answer comes in the conversation.

- the entities, each with its reason in a few words, and the organization;
- the files that change, and that the repository's own rules stay word for word: the block goes in `AGENTS.md`, which `CLAUDE.md` imports with one line at its top; in a public repository it goes in `CLAUDE.local.md`, left out of git;
- the marked lines of 0.7.0, quoted: `write` takes them away. Among the other lines that name abrain, quote those that send to the old model (a hub, a workspace's old bases, `~/.config/abrain`, a command such as `/abrain:ingest`), with what you would put in their place: a pointer to the block, or nothing for an old command. The other abrain gets `false` in `enabledPlugins`;
- when others read the repository: does somebody from outside, a client or a subcontractor, now or when it is handed over?
- one question: is it right?

A request that already names the entities and asks to write is the yes for the block and for the marked lines of 0.7.0: quote those in your last message instead. An entity still to be made is worked out with them all the same, and who reads the repository is asked. The other lines are the repository's own: they change only once the person has read your wording of each and said yes. When the block is whole and none of them is left, there is nothing to propose.

## 4. Write

```bash
prepare.py write <root of the repository> <--private or --public> <<'END'
- **team-notion**
  - Entities: <ENTITIES>
  - Memory: <MEMORY>
  - Tasks: <TASKS>
  - Query: sql
  - Others write here: yes
  - Own organization: [Name](address)
  - Start from:
    - [Name](address)
END
```

- These are all the lines of the block: a workspace you leave out leaves it. The name in bold is the connection.
- `Query` is `sql` when the workspace's plan answers the ready query, else `rows`. Send the input printed by `prepare.py query <ENTITIES> <MEMORY>`, `--others` added where others write too, with the id of any entity in place of `<page id>`: an answer, even empty, is `sql`; a refusal because of the plan is `rows`.
- Leave out « Own organization » where the workspace has none.
- `Others write here` is `no` for a person alone (step 1). The script leaves the line out where the organization says as much. When it changes, say which other repositories to prepare again.

The script writes the block in its place, the import and the ignored line where they are missing, takes away the marked lines of 0.7.0, and prints the block, then the lines it took away: a sentence of the person's among them goes back above the lists, where it stays. When it refuses, its sentence says what to do. Then edit the other lines, those that the person agreed to change and no other.

Done when the same command answers « Nothing to change. »

## 5. Say

What changed, file by file; that nothing is committed; that agents get the map from their next session on. In a public repository: that the block is on this machine alone, and that a block published before stays in its past commits. In a private one: that `init` is to be run again before it is published, or opened or handed to somebody outside, since the block has to leave it.

## 6. Offer the dreaming

In Claude Code, on a machine that has no daily dreaming yet: offer it at the end of that message. Every day, on this machine and under their own plan, an agent goes back over the conversations this person had, puts right what was kept, and asks them the rest; the first run starts at once. Only their yes to this offer makes the job, as [references/daily.md](references/daily.md) says; the same file stops it.
