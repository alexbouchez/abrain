# How it works

- [The words](#the-words)
- [A session, start to end](#a-session-start-to-end)
- [What is code and what is instruction](#what-is-code-and-what-is-instruction)
- [Looking something up](#looking-something-up)
- [The two search tools](#the-two-search-tools)
- [Ingest](#ingest)
- [Remember](#remember)
- [The second look](#the-second-look)
- [Agents and repositories](#agents-and-repositories)
- [What is never written](#what-is-never-written)
- [What is in the repository](#what-is-in-the-repository)

## The words

| Word | Meaning |
|---|---|
| **Entity** | A named thing your work is about: a project, a person, an organization, a deal, an offer, a tool, a term. One entity is one row in the database of its kind. |
| **Entity page** | The page of that row. It is the first place to look. |
| **Compiled truth** | The short text at the top of an entity page that says where it stands today. Under 2,048 bytes. Rewritten whole when something changes. |
| **Timeline** | The dated rows of Timeline / Evidence linked to an entity. Added to, never edited. |
| **Decision** | A row of Decisions, with how far it holds (`Scope`) and its reason (`Why`). |
| **Fact, take, bet, hunch** | A row of Facts & Beliefs. A fact is known, a take is an opinion, a bet is a wager on what will happen, a hunch is an untested guess. |
| **Source** | A meeting, or a capture (a mail, a file, a conversation), that the other rows cite. |
| **Wiki** | Knowledge that lasts and needs room: how a thing is done, who does what, what is signed. |
| **Pack** | The file that declares a workspace's shape: databases, properties, views and rules. |
| **Binding** | A local file, one per workspace, with the ids the plugin needs. `/abrain:connect` writes it. |
| **Perimeter** | One sentence that says what a workspace is for. |
| **Agent** | A repository registered with `/abrain:setup`, with its own rights. |

## A session, start to end

**1. The session starts.** A hook adds a text to Claude's context: how each workspace is laid out, where each kind of answer sits, how something is kept, and the ids. It says what is where. It does not tell Claude how to search. The text itself stays under 3,200 characters, and the ids come on top.

**2. You type.** A second hook looks for entity names and aliases in your message. When it finds one, it adds a line such as:

```text
Tidewater booking site is an entity page in Projects: https://app.notion.com/p/<32 hex> (aliases: booking site).
```

It reads a local list, so it makes no call to Notion. It adds three lines at most, and points to each entity once per session. Sensitive rows are left out of the list. Your own page in People gets no line either: a message that names you is not asking who you are.

An offer or a tool may be named by one plain word, such as "Hosting" or "Figma". That name counts only inside a sentence, written with its capital: "open it in Figma" gives a line. "Hosting is down" gives none, because any word takes a capital there. The same holds at the start of a line, a list item or a quotation, and after a colon.

**3. Claude looks things up**, with Notion's tools and the plugin's search.

**4. Claude writes.** The write skill gives the steps. Before each call leaves, the [guard](guard.md) checks it.

**5. The turn ends.** One hook makes two checks on the reply. It compares the numbers it states with the rows it links: "three decisions" beside two links is sent back. Then comes the [second look](#the-second-look).

## What is code and what is instruction

It helps to know which promises are enforced.

| Enforced by code | Asked of the model |
|---|---|
| The start-up text and the pointer line | Which pages to read, and how many |
| Every rule in [guard.md](guard.md) | Noticing that something is worth recording |
| The ids and values the commands send to Notion | What a row says, and that it is true |
| The binding files | Linking sources, saying what was not found |
| Running the second look, once per turn that touched Notion | Fixing what the second look found |

An instruction can be missed. That is why the shape of what is written is checked by code, and why the reply is told to link every page it wrote.

## Looking something up

The start-up text and `reference/lookup.md` tell Claude where each kind of answer sits:

| Question | Where the answer is |
|---|---|
| What is true now? | The entity page: its properties and its compiled truth |
| What happened, and when? | The entity's timeline rows, then the meeting or source they cite |
| What was decided, and why? | Decisions |
| What is the current price, date or value? | Facts & Beliefs, `Active` rows |
| How is this done? | The wikis |
| What have agents learned? | Agent Memory: the global rows, and the agent's own |

Five habits go with it:

- An answer links its Notion pages.
- What was not found is said plainly, with the pages read and whom to ask.
- When an entity page and a newer row disagree, the answer says so and links both.
- What an AI wrote is a claim, checked against its source. What you marked as yours is your word, and Claude [proposes its changes there](workspace.md#what-is-yours-what-is-claudes) instead of making them. [How a page says which](workspace.md#who-wrote-a-page).
- A decision made for another client is context. If it seems to fit, Claude asks you. It does not apply it.

## The two search tools

The plugin ships a small local server with two tools.

| Tool | Finds pages by | Good for |
|---|---|---|
| `notion-search` | Words | A name, a reference, an exact term |
| `notion-ai-search` | Meaning, in any language | A question whose words you do not know |

Both take `connection` (which workspace), and optionally `data_source_url` (one database) or `page_url` (one page and those under it). With neither, they search the whole workspace, including pages abrain did not build. Each result says what kind of page it is, for example an entity page or a wiki page.

Searches run with your own sign-in, so Notion applies your rights. When Notion refuses the search by meaning, the server searches by words and says so.

## Ingest

`ingest` is the skill that records work. Claude is told to use it as soon as a lasting fact changes where an entity stands: a decision, a status, a date, an amount, an owner, a next step. `/abrain:ingest` goes through a whole session, and `/abrain:ingest <entity>` handles one entity.

For each entity whose own state changed:

1. **Find its page** before creating anything. If several match, ask.
2. **Find or write the source**: the meeting, the mail, or a short row for this conversation.
3. **Add the timeline row**: one dated line of what happened, with who said what, linked to the source.
4. **Record the decision**, if there is one, with its scope and its reason.
5. **Record the changed value or the belief**, if there is one. The new row is written first, then the old one is marked superseded.
6. **Rewrite the compiled truth**, whole.
7. **Tick `Compiled?`** on the timeline row, to show it was carried over.
8. **Correct the wiki**, only if lasting knowledge changed and it is certain.
9. **Propose a lesson** in Agent Memory, if other agents need it. A person validates it.

It also creates the people, organizations, tasks and deals the work brings up.

If you did not say how far a decision holds, Claude is told to ask one question before writing it: this time, for this entity, or as a rule?

A wiki page that is out of date is retired by setting its status to `Archived`. It is not deleted.

## Remember

`remember` keeps something for you alone: a preference, an impression, a working note. It saves to [Notion's own memory](https://developers.notion.com/guides/mcp/tools-skills-agents-reference#search-personal-memories), which is [private to you](https://www.notion.com/help/view-your-notion-agent-memories). It needs that feature to be on for you and for the workspace. A memory is context for your agents. It is never cited as evidence about a client.

It runs when you type `/abrain:remember`, or when you say Notion is where to keep it. Otherwise it asks once.

## The second look

After a turn that read or wrote Notion, the plugin runs a separate `claude -p` call on Sonnet. It has no tools. It receives the reply, what the session wrote, fetched or was told, and the agents it launched: 100,000 characters at most, this turn first. It looks for:

- dates, values and links that do not match what was read or said;
- a doubt, outside a quotation, written as a fact in the timeline, a compiled truth or a wiki;
- a page it read that still states an old value, and that the reply does not mention;
- a claim about a page, a task or a date that was never read;
- another client's reason offered as the reason here.

If it finds something, the reply goes back to Claude once, with the finding. Claude is told to send a short correction of that point, and the whole answer again only when it would mislead without it. If the finding is wrong, one line says the point stands. If the check cannot run, or takes more than 110 seconds, the reply goes through with a one-line note. After two failures in a row, it is not tried again for 30 minutes in that session.

`ABRAIN_VERIFY=off` turns it off. See [the switches](troubleshooting.md#switches).

## Agents and repositories

`/abrain:setup` turns a repository into an agent. Its id is computed from the address of its git origin, so it is the same on every clone. Its row in the **Agents registry** holds what a person allows:

| Property | Meaning |
|---|---|
| `Enabled` | Unticked, the agent writes nothing |
| `May write` | The databases it may write to |
| `Highest level` | The widest audience it may give a row: private, shared or internal |

Setup leaves these as they are on an existing row, and never ticks `Enabled` again. A person changes them in Notion.

In a company workspace, an agent whose row this Mac does not know yet writes rows that only you can read; `/abrain:connect` reads the registry again. A session in a folder that is not an agent writes as you, without these limits.

One test decides where something goes: *is it still true if the agent changes?* If yes, it belongs in Notion. If no, it belongs in the agent's repository.

If you use Matt Pocock's `chief-of-staff` skill, the `agent-wiki` skill tells it to keep its wiki in this workspace, through the same guard.

## What is never written

- **Run reports.** What an agent did, its calls, its tokens. Claude is told to say this in its reply and nowhere else.
- **Secrets.** The guard refuses [the shapes it knows](guard.md#in-any-text).
- **Guesses as evidence.** A doubt is a hunch in Facts & Beliefs, with a weight.

## What is in the repository

```text
.claude-plugin/   the manifest and the marketplace entry
skills/           ingest, remember and agent-wiki, plus one folder per command
reference/        what the skills read: where things are, how each kind of row is written
packs/            company.yaml and personal.yaml
hooks/            start-up text, pointer, guard, session record, reply checks
lib/              the code behind the hooks, and its tests
servers/          the search server
evals/            the evaluation: questions, invented data, runner, metrics
```
