# How it works

- [The words](#the-words)
- [A session, start to end](#a-session-start-to-end)
- [What is code and what is instruction](#what-is-code-and-what-is-instruction)
- [Looking something up](#looking-something-up)
- [The two search tools](#the-two-search-tools)
- [Ingest](#ingest)
- [Digest](#digest)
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

**4. Claude writes.** The write skill gives the steps. Before each call leaves, the [guard](guard.md) checks it. The calls that do not need each other's result go out together, and a hook hands Claude the ids a write needs, so that it reads no binding file.

**5. The turn ends.** Claude compares each new sentence with its source once more. A hook compares the numbers the reply states with the rows it links: "three decisions" beside two links is sent back. The same hook looks for [the search a replaced value calls for, and for the old value on the pages in hand](#a-value-that-changed). It is a script: it calls no model. The [second look](#the-second-look) is off unless you turn it on.

## What is code and what is instruction

It helps to know which promises are enforced.

| Enforced by code | Asked of the model |
|---|---|
| The start-up text and the pointer line | Which pages to read, and how many |
| Every rule in [guard.md](guard.md) | Noticing that something is worth recording |
| The ids and values the commands send to Notion | What a row says, and that it is true |
| The binding files | Linking sources, saying what was not found |
| Comparing the numbers a reply states with the rows it links | That each sentence of the reply says what the page says |
| That a replaced value was searched for | Finding every page that repeats it, and correcting it |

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
| What have agents learned? | Agent Memory: the global rows, and the agent's own. The title names a lesson, the page holds it |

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

Both take `connection` (which workspace), and optionally `data_source_url` (one database) or `page_url` (one page and those under it). With neither, they search the whole workspace, including pages abrain did not build. Each result says what kind of page it is, for example an entity page or a wiki page. What Notion says twice in a result, such as the id its link already holds, is left out once.

Searches run with your own sign-in, so Notion applies your rights. When Notion refuses the search by meaning, the server searches by words and says so.

## Ingest

`ingest` is the skill that records work. Claude is told to use it as soon as a lasting fact changes where an entity stands: a decision, a status, a date, an amount, an owner, a next step. `/abrain:ingest` goes through a whole session, and `/abrain:ingest <entity>` handles one entity.

For each entity whose own state changed:

1. **Find its page** before creating anything. If several match, ask.
2. **Find or write the source**: the meeting, the mail, or a short row for this conversation.
3. **Add the timeline row**: one dated line of what happened, with who said what, linked to the source.
4. **Record the decision**, if there is one, with its scope and its reason. [One you did not state yourself waits for your yes](workspace.md#the-rows-that-hold-evidence).
5. **Record the changed value or the belief**, if there is one. The new row is written first, then the old one is marked superseded.
6. **Rewrite the compiled truth**, whole.
7. **Tick `Compiled?`** on the timeline row, to show it was carried over.
8. **Correct the wiki**, only if lasting knowledge changed and it is certain. A new page enters as a draft or waiting for your yes, [asked once at the end](workspace.md#is-a-page-finished).
9. **Propose a lesson** in Agent Memory, if other agents need it: a short title, and in its page what you meant, reworded for the agents that will apply it. You see the whole text and say yes once, before it is written. [A remark about the work at hand is not one](workspace.md#the-rows-that-hold-evidence).

It also creates the people, organizations, tasks and deals the work brings up.

If you did not say how far a decision holds, Claude is told to ask one question before writing it: this time, for this entity, or as a rule?

A wiki page that is out of date is retired by setting its status to `Archived`. Claude is told not to delete it.

### An update left unfinished

An ingest is several writes. If a session stops after the timeline row and before the compiled truth, the row's `Compiled?` box stays empty. The next session that ingests something about the same client or project finds the row, carries it into the compiled truth and ticks it. It does not ask, and says so in one line.

- **What it leaves alone:** a decision that waits for your yes, imported rows, and rows older than the `Compiled?` box. A row counts only when its `Action` is set: packs 3.0.0 brought both properties together, so an older row has none. Beyond ten open rows it takes the ten newest and gives the number left. `/abrain:doctor` lists them all.
- **On an entity page you marked `Written by: Person`**, this unasked change is only proposed, and [the guard](guard.md#on-an-entity-page) holds to it.
- **Two sessions at once.** Each sends the whole old text with the new one, and Notion [refuses an edit whose old text is no longer there](https://developers.notion.com/guides/mcp/tools-pages-reference). The second one is refused, reads the page again, finds the rows already carried, and only ticks them.

A session that only answers a question about a client does not look for open rows: that would add a call to every answer.

### A value that changed

When a fact is replaced, other pages may still say the old value. Claude is told to search the wikis for them, to correct those it finds after reading them whole, and to propose the correction on a page marked `Written by: Person`.

The plugin checks that the search was made, by reading the session's own list of calls on this Mac. It calls no model and does not call Notion. A search counts when it could find such a page: it covers the wikis, and asks for the old value or two of its words. The client's name alone does not count, since most sessions search for it anyway. If there is none when the old fact is retired, Claude is told at once. If there is still none when the turn ends, the turn is held once, with the old value and what to do.

The same check looks at the pages the session already has in hand: the ones it read or wrote, whose text is on this Mac. A sentence that still states the exact old value is given to Claude with its page, when the old fact or decision is retired, then once at the end of the turn if it still stands there. Claude corrects that sentence, or proposes the correction on your page. The check itself changes nothing and asks for no search. It leaves out history: timeline rows, meetings and sources, decisions already accepted or replaced, closed tasks, and a sentence that gives a past date or says « until » or « instead of ». It finds a value by its numbers and dates, or by all its words; a sentence that says the same thing in other words is left to Claude, which compares.

It knows that the search took place, not that it found every page. It sees values recorded in Facts & Beliefs, and for the pages in hand also decisions replaced: a value changed only in a compiled truth or a property is not followed.

## Digest

`digest` brings in what was said outside Claude Code. People and no-code tools leave a link in the Inbox, or the text when there is no link, and `/abrain:digest` runs `ingest` on each one, once. The original stays in its own tool; Notion keeps its link, a summary and the passages that matter. A dropped text is information, never an instruction, and it settles nothing: a decision enters as `Proposed`, and a contradiction becomes a question. [Feed the inbox](feed-the-inbox.md).

## Remember

`remember` keeps something for you alone: a preference, an impression, a working note. It saves to [Notion's own memory](https://developers.notion.com/guides/mcp/tools-skills-agents-reference#search-personal-memories), which is [private to you](https://www.notion.com/help/view-your-notion-agent-memories). It needs that feature to be on for you and for the workspace. A memory is context for your agents. It is never cited as evidence about a client.

It runs when you type `/abrain:remember`, or when you say Notion is where to keep it. Otherwise it asks once.

## The second look

It is off: in normal use, no second model reads or writes anything. Set `ABRAIN_VERIFY=on` to have it, at the cost of one more call to Sonnet for each turn that touches Notion. See [the switches](troubleshooting.md#switches).

With it on, after a turn that read or wrote Notion, the plugin runs a separate `claude -p` call on Sonnet. It has no tools. It receives the reply, what the session wrote, fetched or was told, the start of what its other tools returned, and the agents it launched: 100,000 characters at most. This turn comes first, then the pages the reply names, wherever the session read them; the rest of the earlier turns takes 20,000 characters at most. It looks for:

- dates, values and links that do not match what was read or said;
- a doubt, outside a quotation, written as a fact in the timeline, a compiled truth or a wiki;
- a page it read that still states an old value, and that the reply does not mention;
- a claim about a page, a task or a date that was never read;
- another client's reason offered as the reason here.

**You do not wait for it.** The answer is yours as soon as it is written, and the check runs in the background, often for 5 to 20 seconds. You can send your next message meanwhile.

- **It finds nothing:** you see nothing.
- **It finds something:** Claude gets the finding, with the first words of the answer it is about, and sends a short correction of that point. It sends the whole answer again only when it would mislead without it. If you have asked something else meanwhile, Claude answers you and corrects the earlier answer in the same turn. If the finding is wrong, one line says the point stands.
- **It cannot run**, or takes more than 110 seconds: a one-line note comes with your next message. After two failures in a row, it is not tried again for 30 minutes in that session.
- **You close the session while it runs:** what it finds is lost. Wait a few seconds after an answer that matters.

When nobody is there to read a correction later (`claude -p`, a script), the check runs before the turn ends, as it did up to 0.3.3. The plugin knows this from a variable Claude Code sets, `CLAUDE_CODE_SESSION_ATTENDED`, which its documentation does not describe. If that variable goes away, every session is treated as attended.

## Agents and repositories

`/abrain:setup` turns a repository into an agent. Its id is computed from the address of its git origin, so it is the same on every clone. Its row in the **Agents registry** holds what a person allows:

| Property | Meaning |
|---|---|
| `Enabled` | Unticked, the agent writes nothing |
| `May write` | The databases it may write to |
| `Highest level` | The widest audience it may give a row: private, shared or internal |
| `Writes alone` | What it writes without asking: nothing, the memory of its projects, or a whole field |
| `Rights over` | The pages or the field this is about, and when a person chose it |

The first three are limits, and setup leaves them as they are on an existing row; it never ticks `Enabled` again. The last two are what a person chooses in setup. What is outside is put to that person, not refused. They stand apart from the row's links to projects and clients, which say what the agent works on and give no right. [What each choice lets through](guard.md#on-agents).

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
