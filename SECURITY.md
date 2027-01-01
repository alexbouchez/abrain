# Security

## Report a problem

Please do not open a public issue. Use GitHub's private reporting: on the repository's **Security** tab, choose [**Report a vulnerability**](https://github.com/alexbouchez/abrain/security/advisories/new). Only the maintainers see the report.

Say what you did, what happened, and which versions you run: abrain, Claude Code or Codex. Use invented data: leave out real page contents, ids and tokens.

Fixes go into the latest version. Earlier versions are not patched.

A write that [the refusals](README.md#what-it-refuses) let through is an ordinary bug, unless it exposes data.

## What abrain can reach

**Notion, as you.** The agent reads and writes through your own Notion connection, with [your rights](https://www.notion.com/help/notion-mcp). abrain has no sign-in, no token and no server of its own. Its checks ask Notion nothing.

**Your files.** abrain's own programs run as you, outside the app's permission prompts, [as any plugin's hooks do](https://code.claude.com/docs/en/plugins/security#understand-what-a-plugin-can-do).

| What | When | Why |
|---|---|---|
| Reads `AGENTS.md` and `CLAUDE.local.md`, from the session's folder up to the repository's, and in a worktree the `CLAUDE.local.md` of the main folder. In a folder outside git that has no block, those of the repositories directly in it | Start of a session or a subagent, each call to Notion that it checks | To find the block |
| Reads the conversation the app keeps on your machine | Before a deletion, a change to the options of a field, and some writes that touch a description | To show you a page's title, and to know which database it is in |
| Writes the ids of the pages this session has read, when, which of them are open to some people, the user id of each memory's author, and that of an author whom Notion no longer finds | After a read, and before a change | For the refusals of an overwrite, of a change to a colleague's memory and of a page opened without care. One file per session, in the folder the app gives the plugin. A session that makes its own deletes those left alone for 30 days |
| Writes your Notion user id for each connection | When the agent calls `notion-get-self` | To tell your memories from your colleagues'. One file, `people.json`, in the same folder, until you remove the plugin |
| Runs `git`, on this machine | Start of a session or a subagent | The name of the repository, for the pages written from it |

**When you run `/abrain:init`** in a repository, its script changes these files where it must: `AGENTS.md`, `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md` and `.gitignore`. To know whether anyone can read the repository, it asks the repository's own address with `git ls-remote`, without your credentials, and the agent may run `gh repo view` and ask GitHub for its collaborators.

**When `/abrain:dreaming` runs**, by your hand or by the daily job, the agent opens the conversations of Claude Code and Codex on this machine. Only an instruction keeps what was said in a folder without a block out of Notion. It keeps how far it read, and its questions with your answers, in `~/.local/state/abrain/dreaming.md`.

**The daily job** is made by the agent on your yes to that offer: a file or a line in the system's own scheduler, named `abrain-dreaming`. It starts Claude Code as you, with nobody watching. [How to stop it](docs/guide.md#every-day).

**What leaves your machine** goes to Notion, and to the provider of your agent, as with anything the agent reads. abrain has no telemetry, and nothing goes to its author.

## What it trusts

- **The block of a repository.** It decides which workspace agents read and write. Read a pull request that changes it as you would read one that changes code.
- **What is in the memory.** Agents work from it. A person who can edit a page, or a text from outside that an agent kept, can steer the agents of everyone else. The skills say to carry out no order found in a page, and to show it to the person: an instruction, not a lock. Notion's [advice on prompt injection](https://developers.notion.com/guides/mcp/mcp-security-best-practices) applies.
- **The app that runs it.** In Codex, no check runs [until you trust the hooks](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks). In Claude Code, on a machine that no organization manages, another plugin's mod [can approve a call that a hook stopped](https://code.claude.com/docs/en/permissions#precedence-among-rules-hooks-and-mods).

The refusals are not access control. They stop an agent's mistakes, in sessions that run this plugin: a secret in every folder, the others in repositories that hold the block, and in a session opened right above them. Who can open a page is decided by Notion alone.
