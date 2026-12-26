# Changelog

A version of the plugin carries two packs, which have versions of their own. `/abrain:doctor` says whether a workspace was built with an older pack.

## 0.6.0 (2026-12-26)

Every page Claude writes about your work says who wrote it, for whom, when, and whether it is finished, in its properties. Packs: company 3.0.12, personal 3.0.13.

- **You can see whether a wiki page is finished.** `Status` now has four values: `Draft`, `To validate`, `Active`, `Archived`. A page Claude makes enters as `Draft` or `To validate`, never `Active`. [What each one means](docs/workspace.md#is-a-page-finished).
- **You say yes once.** At the end of its turn, Claude is told to ask you about all the pages that wait, in one question, with their links. On a yes they become `Active`. With nobody there to answer, and in Codex, they stay `To validate`: set `Active` yourself in Notion.
- **An answer says when its page is not agreed.** Claude is told to say so when what it reports comes from a page that is not `Active`.
- **Three new properties on every wiki**: `Author` (the person the page was written for), `Agent` (the registered agent that wrote it) and `Created` (its date, filled by Notion).
- **A page about a project or a client goes in a wiki, a draft too.** Claude no longer makes a plain page under the project's own page, where nothing can hold a property. The guard refuses it and names the wiki. The pages already there stay, and Claude still edits them.
- **The line « Written by: Agent » is gone from every new page.** Old lines still count and stay where they are. A page in no wiki and no database says nothing, so Claude does not replace such a page whole unless the same session made it.

If your workspace already exists:

1. Update abrain on every Mac.
2. The admin types `/abrain:build-workspace` with the usual arguments, and a `--wiki` for each wiki not recorded yet. It adds the properties and the missing values of `Status`. The values you have, and the pages that hold them, stay as they are: a page that is `Active` stays `Active`. It edits none of your views, but Notion may show the new columns in a wiki's tables: hide them where you do not want them.
3. Everyone types `/abrain:connect`, on every Mac. Until then, a session on that Mac works as in 0.5.2.

If a wiki already has one of these properties under another type, for example a `Status` of Notion's own « Status » type, the build stops and names it. Rename yours in the app, then type the command again.

## 0.5.2 (2026-12-26)

- **Claude can edit a very long page.** Past 50,000 characters, Claude Code saves a page to a file instead of showing it, and abrain then forbade any change to its text. Claude now reads the rest in that file and changes the passages like on any other page. Only one thing is still refused: replacing the whole text of such a page at once, which would erase what was not read.

## 0.5.1 (2026-12-26)

- **You can turn the guard off.** With `ABRAIN_GUARD=off`, no Notion write is refused or put to you, in Claude Code and in Codex. The skills, the start-up map and the search stay. The rules are then only instructions, and a model can miss one. The guard stays on by default. [Where to set it](docs/troubleshooting.md#switches).

## 0.5.0 (2026-12-26)

Who wrote a wiki page moves from its text to its properties. Packs: company 3.0.11, personal 3.0.12.

- **No more « Written by: Agent » at the foot of your wiki pages.** Every wiki gains the property `Written by`, with the same three values as elsewhere: `Person`, `Agent`, `Import`. Claude sets it when it makes a page, and the guard refuses the line in the text. A session that forgets the property is told at once, and once more before its turn ends.
- **To make a wiki page your own**, set `Written by` to `Person` in its properties, in Notion. The line `Written by: Person`, typed at the end of the text, still works.
- **Your pages stay protected.** Reading a wiki page does not show who wrote it, so the guard now refuses any direct edit until the session has looked it up in the wiki. The session is given the exact query as soon as it may write, and again in the refusal. This adds one short call the first time a session edits a wiki page it did not make, and one for each recorded wiki on an ordinary page that sits two levels deep or more outside the databases.
- **Database rows never take the line**, whoever made them: they have the property. Claude had written both on some rows. This holds in your own databases too, once the session has seen that they have the property.
- **What a session does not know for certain counts as unknown.** A session left open during the update, a page moved since it was read, or a wiki recorded later: the guard asks again before an edit.
- The line stays only where a page has no such property: under a client's or a project's page, and outside the wikis and databases. The documentation said that Notion could not hold the mark on a wiki page. That is true when a page is made or read alone, not when it is updated or when the wiki is queried.
- **`/abrain:build-workspace` adds `Written by` to the wikis by itself**, before it writes the settings page. You still add the other wiki properties by hand.

If your workspace already exists:

1. Its admin types `/abrain:build-workspace` with the usual arguments, and a `--wiki` for each wiki not recorded yet. The build edits none of your views, but Notion itself shows the new column in a wiki's table views: hide it where you do not want it.
2. Everyone types `/abrain:connect`, on every Mac, before anyone sets `Person` in a page's properties. Until then, a session on that Mac works as in 0.4.1: it writes the line, and does not see a mark that is only in the properties.
3. When you want, [have the old lines taken out](docs/install.md#take-the-old-lines-out-of-the-wiki-pages). Nothing breaks if they stay.

Update abrain on every Mac before step 1, for the same reason.

**Lessons for agents**

- **A lesson has a short title, and its text is in its page.** Claude used to put your whole remark in the title of the Agent Memory row, over an empty page. The guard now refuses a new row with an empty page or a title over 80 characters.
- **Agents read the page.** A query of Agent Memory returns titles only, so Claude is told to open each lesson that applies, and reminded after the query. Your older rows need nothing: a long title over an empty page is still the whole lesson.
- **A lesson says what you meant.** Claude rewords your remark for the agents that will apply it: what to do, when, and the reason and limits you gave. What it had to add is marked « Added by the agent ».
- **You validate it once, before it is written.** The question shows the title and the whole text. On a yes the row is `Active`; on a no there is no row. When nobody can answer (a run with no one there, a subagent, Codex), it enters `To validate`, and Claude gives you its text and link.
- **Later changes are shown too.** Before a waiting lesson becomes `Active`, the question shows its text (its start and its link, over 3,000 characters). When the text of an active lesson changes, it shows the change. Moving or deleting an active lesson, or restoring an old version of it, is refused.
- **A passing remark is no longer kept as a lesson.** Claude proposes one only when your words make it hold beyond the work at hand, when you ask to keep it, or when it learned something other agents need.

## 0.4.1 (2026-12-24)

In the Inbox, the original now stays where it was made. Packs: company 3.0.10, personal 3.0.11.

- **A drop is first a link.** The Inbox has a new property, `Original link`: the message, the mail, the recording or the file, in its own tool. `/abrain:digest` reads it there, through a connection you have, and only reads. A text is pasted only when it has no link, or one Claude cannot open. In 0.4.0, the whole text was copied into Notion and kept there. [The guide](docs/feed-the-inbox.md#ways-to-drop).
- **Evidence rows link the original**, with a summary and the exact passages the brain relies on. This holds for every Sources and Meetings row, not only the digest's: the whole text goes on the row only when it exists nowhere else. Rows already written stay as they are.
- **A new view, « Kept elsewhere »**, lists the digested drops that have a link. Claude's reply says whose original it opened: a person can delete those. Claude deletes none.
- **Fixed: a false alarm in `/abrain:build-workspace`.** It said that Notion had not kept the filters of the page templates' lists, when Notion had only written the page's address in place of its id.

If your workspace already has an Inbox, its admin types `/abrain:build-workspace` with the usual arguments, then everyone types `/abrain:connect`. It adds the property and the view, and touches no other view. Coming from an older version, follow [the steps of 0.4.0](#if-your-workspace-already-exists).

## 0.4.0 (2026-12-24)

Same answers for less, and more of the work finished alone. Packs: company 3.0.9, personal 3.0.10; [what to do on a workspace that exists](#if-your-workspace-already-exists).

- **Faster and lighter to read.** Over 30 questions on a real workspace, asked twice of each version with Haiku 5.5: 27% fewer input tokens and 42% less time than 0.3.3, and as many right answers, 96.6% for both (from question to question, between 3 points less and 7 more).
- **No second model checks each answer any more.** In invented writing sessions with Opus 5.6, 18 with 0.3.3 and its second model, 30 with this version without it, we found no wrong fact left among those listed beforehand. That is a small trial: a rare error could still have escaped it.
- **You choose what each agent may write without asking you**, and an update left half done is finished by the next session.
- **An Inbox** takes what comes from outside Claude Code, and abrain now runs in Codex too.

**What an agent writes alone**

- `/abrain:setup` now asks what the repository's agent works on, then what it writes alone: nothing, the memory of its projects, or a whole field, such as sales. What is outside is put to you, not refused.
- It shows a summary in plain words and waits for your yes. Before, it changed the repository's settings at once. [The questions](docs/commands.md#abrainsetup).
- Only a person changes an agent's rights: Claude's write to them in the registry is refused to a registered agent, and put to you in any other session. A project linked to the agent says what it works on and gives no right.
- An event about two projects still makes one timeline row. The page of the project that is not the agent's is put to you. [What goes through](docs/guard.md#on-agents).
- Agents already registered write as before until you type `/abrain:setup` in their repository. A disabled one stays disabled.
- When the rights change on one Mac, another that has pulled the repository refuses the agent's writes until `/abrain:connect`.
- The rights limit what an agent writes, not what it reads.

If your workspace already exists, its admin types `/abrain:build-workspace`, which adds two properties to the Agents registry, then everyone types `/abrain:connect`. Until then `/abrain:setup` cannot register a new agent.

**What the guard asks you**

- Clearing or lowering the `Sensitive` mark of a row is now put to you, as adding someone to it was. Before, one write could clear the mark and share the row with everyone, unseen.
- Making an Agent Memory lesson `Active`, or changing an active one, is put to you too. The documentation said only a person did this; nothing held a session to it. You no longer have to do it by hand in Notion: tell Claude, and say yes to its question.
- In Claude Code's bypass mode, where a guard's question may not show, the guard now refuses such a write until you say yes to a question Claude asks you. This holds for sensitive rows and decisions for the whole company as well. [What is guaranteed in each mode](docs/guard.md#when-it-asks-you).

**Who settles a decision**

- A decision you state to Claude is recorded as `Accepted`, as before. One found anywhere else (a meeting, a mail, a file, a page) now enters as `Proposed`, whoever is said to have taken it. Facts, timeline rows and compiled truths are still written directly.
- Claude is told to ask you once, at the end of that turn, for all of them. One yes accepts them all. It is also told to write in `Why` who accepted and when, and, when nobody answers, to say on the entity page that a decision waits, so that a later session asks. The guard checks the yes, not these two notes.
- The guard refuses an accepted decision that does not say who took it or where it comes from, and keeps the old decision in force until the new one is accepted. Rows already accepted do not change. [What it cannot tell](docs/guard.md#what-it-does-not-cover).
- When the person who decides has no People page yet, Claude creates it, so that their decision is `Accepted` and says who took it.
- `/abrain:doctor` lists the decisions that wait.

**Lessons for agents**

- The lookup table now leaves out an expired lesson, and reads the lessons that concern the person of the session. It did neither.

**A sensitive source repeated in a wider row**

- The guard asks you before a row is created, shared or linked while it cites a record marked `Sensitive` that some of its readers cannot open. Before, it looked at the row's own mark alone. [What it does not see](docs/guard.md#what-it-does-not-cover).
- `/abrain:open` keeps such rows closed, and reads the project's own sources before it opens the project's page.
- `reference/access.md` said that every row carries `Sensitive`. Projects, Deals and Concepts do not.

**Names kept on this machine**

- The local list of entity names, used for the pointer line, outlived the access to a page. When Notion no longer finds a database, its list is now deleted. A list over 7 days old is not used any more, and the start of the session says to run `/abrain:doctor`. No message waits for a refresh.

**The second look**, for those who turn it on (see below)

- An answer of the checker that says nothing on one of its five points counted as "passed". It now counts as not checked.
- The privacy page lists everything this check sends to Claude: your requests and the start of other tools' results were missing.

**Your Notion plan**

- The README, the install guide and the build's closing list now say that hiding one row of a database from some people needs Notion's Business or Enterprise plan. On Free or Plus, a row marked private is seen by everyone who can open its database.

**How pages age**

- `/abrain:doctor` now says what waits for a person and what may be out of date, with links: lessons waiting for a yes, timeline rows not yet carried into a compiled truth, active projects and dossiers with a timeline row later than their last review, pages past their review period.
- The review periods of the packs (90 to 180 days) are in the build's closing list and in the install guide. Nothing said how to turn them on before.
- When an answer rests on an old page, Claude is told to give the page's date. [What each date tells](docs/workspace.md#how-a-page-ages).

**Back to the original**

- A new Sources row (a mail, a message, a file) must say where the original is: its link, or a line with the file's path or the message's id. The guard refuses it otherwise, and `/abrain:doctor` lists the older ones that have no link. Notes of a conversation with Claude need none.

**Page templates**

- `/abrain:build-workspace` now makes the page template of each entity database (project, person, organization and so on): the "Compiled truth" heading and the linked views. The packs described these templates and nothing made them. On a workspace already built, type the command again: a template that is there under the pack's name is left alone, and existing pages do not change.
- Two parts stay yours, and the closing list names them: the "+ Log evidence" button, and making the template the default of its database. `/abrain:doctor` says when a template is missing.

**Databases of an older pack**

- A database that an earlier pack made and that you moved to Notion's trash no longer makes the set-up "incomplete": `/abrain:build-workspace` takes it off the settings page, `/abrain:connect` takes it out of this Mac's list, and `/abrain:doctor` names it in one line. One that is not in the trash stays listed, as before.

**What the pages of this repository claim**

- The evaluation's questions were written for an earlier set of example data: most named pages it no longer holds. The 28 retrieval questions now name its pages, chosen by reading them, and each expected fact quotes the page it rests on; the tests fail when a page does not exist or a quote is not on it. Several questions changed with the data: the kick-off, the day rate on the 2025 pricing page, the dates of the old rate, and who accepted the online shop's first version. The nine write cases are restated in today's memory model. No run has been made.
- "Never deleted", for an outdated wiki page, is an instruction Claude receives, not something the guard holds. Secrets are looked for in pages, rows and suggested edits, not in comments or attachments. The guide says both.

**abrain runs in Codex.** The same plugin installs there: its skills, its start-up text, its search, the pointer line, and the guard on each Notion write. Until now Codex installed abrain but ran none of its hooks, so its writes were not checked. Two things differ: what the guard asks you in Claude Code, it refuses in Codex; and the second look at the reply cannot be turned on. How to install it, and what each app protects: [docs/hosts.md](docs/hosts.md). Nothing changes in Claude Code.

**No second model in normal use**

- The second look, a call to Sonnet that compared each answer with what was read, is now off. It added a call to each turn that touched Notion, and no such call is made any more. The check that compares the numbers of a reply with the rows it links stays: it is a script.
- `ABRAIN_VERIFY=on` turns the second look back on; `ABRAIN_VERIFY=off` still works. [What it looks for](docs/how-it-works.md#the-second-look).
- When you turn it on, you no longer wait for it: the answer is yours as soon as it is written, and the check runs in the background. When it finds something, Claude sends a short correction that names the answer it is about. When it could not run, a line says so with your next message. If you close the session while it runs, what it finds is lost. `claude -p` and scripts wait for it, as before.

**What a session leaves open is finished**

- When a session stops between the timeline row and the entity page's summary, the next session that ingests something about that client or project finishes the update: it carries the row, ticks it, and says so in one line. Decisions that wait for your yes, imported rows and rows older than the `Compiled?` box are left alone. [How, and what holds when two sessions do it at once](docs/how-it-works.md#an-update-left-unfinished).
- On an entity page you marked `Written by: Person`, that unasked change is proposed, never made: the guard refuses the direct edit.
- When a fact is replaced, a check on this Mac reads the session's own calls for a search of the pages that still say the old value. Without one, Claude is told as it retires the old fact, then held once at the end of its turn. It corrects the pages it finds, and proposes on yours. The same check now reads the pages the session already has in hand (a parent page, an open decision, a task, a wiki page): where the exact old value still stands, Claude is given the page and the sentence, with no search more. It leaves out what is history, and changes nothing itself. [What the check sees](docs/how-it-works.md#a-value-that-changed).
- `ingest` compares each new sentence with its source before it writes and again before it answers: « may », « only if », « for this client » and who decided are kept.
- Nothing is added to a session that only reads, nor to a turn with nothing left open: the search for open rows takes the place of a query `ingest` already made.

**What agents keep says so in Notion**

- The rows of Timeline / Evidence, Decisions, Facts & Beliefs, Sources and Agent Memory are made and kept by agents. The build now says it: in each database's description, and by showing `Written by` under the title of every row. Your client and project pages carry no such label. [What it means](docs/workspace.md#what-is-yours-what-is-claudes).
- It is a setting of the database, made once: no row changes, and Claude reads nothing more. A description or a page layout you made stays as it is, and the closing list names what is left to do.
- `/abrain:doctor` names the databases that do not show it yet.

**Recording takes fewer steps and fewer tokens**

- `ingest` now tells Claude to send together the calls that do not need each other's result, in six rounds at most.
- As `ingest` loads, a hook gives Claude the ids and icons a write needs. Claude no longer opens the binding file, most of which it never used.
- Before its first write, a session now reads about 11,000 tokens of instructions and ids, instead of 14,500 in our test workspace. The links to GBrain's sources moved to [their own page](docs/gbrain.md).
- Claude now aims at about 1,700 bytes when it rewrites a compiled truth: written up to the limit, the text was often refused and sent again. The limit stays at 2,048 bytes, and an exception or a condition is never cut to fit.
- The files now say what smaller models often left out: a call you report is a meeting row, a decision needs its reason, a price or a date is also a fact. When an argument is sent in the wrong form, the guard now says which one; until now it only said that it had failed.
- When it is on, the second look receives first the pages the answer names, and a page read twice only once.

In a trial with Haiku 5.5, which recorded the same phone call many times in an invented workspace, a session used from 15% to a third fewer tokens than with 0.3.3, and the rows it should write were there as often or more often. The trial is small, and two of its runs with this version recorded nothing: they answered before opening `ingest`.

**`/abrain:doctor` leaves less in the conversation**

- A hook compares each database and its rows with the pack, and gives Claude the findings. The raw results stayed in the conversation all the same, often more than half of what a check reads. A result compared whole now comes back as a short text: what was compared, what was not, and what comes next. The findings and their counts are given as before. The same call sent again returns the whole result, and so does any failure of the hook. A result the hook did not cover whole stays as it was. On the stand-in workspace, the Notion results of one check go from 183,522 to 21,121 characters, with the same 31 reads and the same findings.
- The guard counts a page given back short as not read: an edit of its text asks for a fetch first. `ABRAIN_WHOLE_RESULTS=on` leaves every result whole.

**Fewer queries sent for nothing**

- The start of the session now says which queries Notion refuses each time: SQL on a wiki, and a title column asked for by a name it does not have. One line, under 200 characters whatever the number of workspaces, its names taken from the pack. The lookup reference adds the filter that is not a group, and tells these apart from an allowance used up, where the query is right and only has to wait.

**A search answer says each thing once**

- Notion gives a page's id twice in each result, alone and at the end of its link, and repeats a database's address on each of its rows. The id stays in the link, and a database that several results share gives its address once, at the end. Ten results of the stand-in workspace go from 3,558 to 3,044 characters. No result, title, link, path, date, excerpt or place in the order changes, and a result from a connected source such as Google Drive keeps everything.

**Fixed**

- `/abrain:connect` no longer drops the projects and clients a set-up agent is tied to from this Mac's list ([#4](https://github.com/alexbouchez/abrain/issues/4)).
- When Claude sent several writes at once, the record the guard keeps of a page could lose some of them. In a test with 12 at once, 3 to 5 were kept. All are now.

**Faster underneath**

- The hooks read a pack in half the time, and the hook that follows a command ends at once when no command is running.
- The tests take about 18 seconds instead of 42 on the same Mac, with every earlier test kept. GitHub now runs them in parallel, and once per commit instead of twice at a release.

What is decided outside Claude Code reaches the workspace: people and no-code tools drop texts in an Inbox, and `/abrain:digest` files them.

**The Inbox**

- A new database in both packs. A title is enough: a message, a transcript, a file. [How Slack, a form, a recorder, Zapier or Make reach it, and which rights to set first](docs/feed-the-inbox.md).
- `/abrain:digest` takes each drop once: it finds the entities, makes the evidence row, ingests, and closes the drop with links to what it made. What it cannot place becomes a question on the drop.
- A decision found in a drop enters as `Proposed`: you accept it. An instruction found in one is quoted to you, not followed.
- `/abrain:digest --edits` records the corrections people made by hand on entity pages, so that Claude's next rewrite keeps them.
- Nothing runs on its own. The guide says how to schedule it if you want to.

**The guard**

- It keeps a drop as it was dropped, and refuses to digest it twice.
- In a session that digests, it refuses a new decision that is not `Proposed`, and asks you before a decision or a fact is settled, in bypass permissions mode too.

### If your workspace already exists

1. Its admin unlocks Timeline / Evidence, Decisions, Facts & Beliefs, Sources and Agent Memory if they are locked, since Notion changes no layout of a locked database, types `/abrain:build-workspace` with the usual arguments, then locks them again. It adds the Inbox and the label of what agents keep, and changes no row.
2. The admin restricts the Inbox in Notion before anyone drops a text there, and adds it to `May write` for the agents that will digest.
3. Everyone types `/abrain:connect`.

## 0.3.3 (2026-12-24)

On a page you wrote, Claude proposes its change and you accept or refuse it in Notion. The packs do not change: nothing to rebuild.

**Your own pages**

- A wiki page, or any page outside the databases, whose last line is `Written by: Person` is yours. The guard refuses a direct edit of its text or title, and tells Claude to make a Notion suggested edit instead. The page stays as it is until you accept.
- Claude's answer says what it proposes, with the page's link. This also holds when you ask for the change yourself.
- Claude can no longer accept a suggested edit, on any page. You do, in Notion.
- A suggested edit passes the same checks as a direct one: no secret, a page read first, no change to a past record.
- Suggested edits need Notion's Business or Enterprise plan. On another plan, Claude leaves a comment on the page and gives the correction in its answer.

**Everything else**

- Entity pages, tasks, meetings and content take direct edits as before, whatever their mark, and so do pages marked `Agent`.
- A wiki page with no mark takes direct edits, one passage at a time. The guard now refuses to replace it whole. To have changes proposed there, type `Written by: Person` as its last line. [Why](docs/workspace.md#what-is-yours-what-is-claudes).
- A wiki page that Claude only saw listed under another must be read before it is changed.

## 0.3.2 (2026-12-24)

Every page can say who made it, a person or an AI. Claude marks each page it creates, and reads such a page as a claim to check, not as your word. Packs: company 3.0.8, personal 3.0.9.

**Who wrote a page**

- Claude always writes `Written by: Agent`, also when it reports your words, and whether or not its repository is registered. Until now a session from an unregistered repository wrote `Person`. 0.3.1 called that right; it was not.
- `Person` is your own mark: set it in Notion on a page you call yours. Claude never writes it, and never changes it.
- Entity pages (projects, people, organizations, deals, concepts, dossiers), Brand Kit and the Confidential register gain the property, with the same three values: `Person`, `Agent`, `Import`. On a wiki page the mark is the last line of the text, such as `Written by: Agent`.
- An empty mark says that nobody said. A page made since this version is then a person's, since Claude marks its own; an older one is unknown.
- The guard refuses a new page without the mark, and any later change of it. A person can still correct it in Notion.

**Reading**

- The start-up text and the lookup table tell Claude how to read the mark: what an AI wrote is checked against its source and never proves itself; a page marked `Person`, or not marked, is not rewritten or contradicted silently.
- One exception: on a row older than this version, Claude itself may have written `Person`. It reads such a row as `Agent` until you correct or confirm it. Nothing in the workspace records the day you updated, so Claude takes a row created before 24 December 2026 as older, and asks about a later one when it matters.

**If your workspace already exists**

1. Its admin types `/abrain:build-workspace` with the usual arguments. It adds the property to the databases that lack it, and changes no row. `/abrain:doctor` lists what is missing.
2. Everyone updates the plugin, then types `/abrain:connect`. A machine still on 0.3.1 goes on writing `Person`.
3. To correct the older rows: in each database that already had the property (among them Timeline / Evidence, Decisions, Facts & Beliefs, Agent Memory, Meetings, Sources, Tasks, Content), filter `Written by` = `Person`, select the rows Claude wrote, and set them to `Agent`. No session can do it. Leave the ones that are yours: Claude may still ask about them, since a confirmation leaves nothing on the row.

Until then Claude leaves the property out where it does not exist. Existing pages stay as they are: an entity page or a wiki page made before this version has no mark until you give it one.

## 0.3.1 (2026-12-23)

Fixes drawn from real use. The packs do not change: nothing to rebuild in Notion.

**The second look**

- When it flags a point, Claude sends a short correction of that point instead of the whole answer again.
- After two failures in a row it stops for 30 minutes in that session, instead of holding up each reply for almost two minutes. The session's log says more about why it failed.
- In a long session it now sees what this turn read. Before, older writes could take all the room.
- It no longer flags an agent that was launched, an answer another session sent, a doubt inside a quotation, or `Written by` set to `Person` where that is right.

**The guard**

- After it reads or edits an entity page, Claude is told how full the compiled truth is ("1,900 of 2,048 bytes"). A refusal says how many bytes to cut.
- The compiled truth of an entity page too long to fetch whole can be rewritten.
- The session that created an accepted decision may still fill its `Supersedes` or `Evidence`, while empty.
- A page Claude has just created under a wiki page can take its status and confidence at once.
- A refusal for a secret says where it is, without repeating it. A lower-case "pin" is no longer taken for a code; "PIN" still is.

**Finding things**

- No pointer line for your own page.
- An offer or a tool named by one plain word, such as "Hosting", gets its pointer line only when the name stands inside a sentence. At the start of one, any word has a capital, and the line was often wrong.
- The ids in the start-up text all have the form Notion's search accepts, and two examples that led Claude to a refused query are corrected.

**After the update**, type `/abrain:doctor` once in each workspace, so that the pointer line knows which page is yours.

## 0.3.0 (2026-12-23)

The first public version, under the MIT license. Packs: company 3.0.7, personal 3.0.8.

- **The Content database moves from "Data foundation" to "Hubs"** in both packs, beside Tasks and Meetings, with 📣 as its icon.
- The doctor no longer reports the properties an import carried over as missing from rows that a session wrote.
- The build leaves "Turn into wiki" out of its closing list when the pack has no wiki page to turn, or its module is off.
- The build no longer says that the README page is written from a repository: it creates the page, and the workspace's admin keeps it.
- The packs explain themselves: notes that cited private documents are gone, or rewritten as reasons.
- The evaluation's seeding script runs on Python 3.9.
- New documentation: README, `docs/`, contributing and security pages.

**If your workspace already exists.** No command moves a database or changes a database's icon, so its admin does this once, in the Notion app:

1. Move the Content database to the "Hubs" page: `•••`, then **Move to**. Its rows, relations and views stay.
2. Set its icon to 📣.
3. Correct the gray callout at the top of the two pages. "Hubs" now says "…, with Tasks, Meetings and Content." In "Data foundation", the list ends with Sources.
4. Type `/abrain:build-workspace` with your usual arguments: it records the new pack version. Then everyone types `/abrain:connect`.

Until then everything keeps working, and `/abrain:doctor` names the database that sits outside its container.

## 0.2.5 (2026-12-22)

- Personal pack 3.0.7: Tasks, Meetings and Sources link to their dossier in one direction, so a dossier's page no longer lists every one of them.

## 0.2.4 (2026-12-18)

- Retiring a wiki page: a successful change of its status is enough, and the second look no longer flags it.
- Properties carried over by an import are read under their "Imported …" names.
- A decision names who took it, as a link to their page in People.
- An optional `video` module, off by default. Packs 3.0.6.

## 0.2.3 (2026-12-18)

- Every decision carries its scope and its reason. Claude asks when you did not say how far it holds, and the guard refuses a decision without them.
- Another entity's decision is treated as context, never as the answer.
- Three container pages, "Hubs", "Data foundation" and "Agents". Packs 3.0.5.
- The second look: after a turn that touched Notion, a separate call compares the reply with what was fetched.

## 0.2.2 (2026-12-18)

- The guard refuses a second timeline row for the same event in a session, and a doubt written as evidence.
- A number of decisions stated in a reply is checked against the rows.

## 0.2.1 (2026-12-17)

- `ingest` rewritten as short steps, each with an end that can be checked.
- Packs 3.0.4: confidence on facts, an organization as the holder of a view, and the outcome of a bet.

## 0.2.0 (2026-12-17)

- The model that later versions build on: entity pages with a compiled truth, and a timeline, decisions and facts as rows linked to them. Packs 3.0.0 to 3.0.3.
- Three skills Claude uses on its own: `ingest`, `remember` and `agent-wiki`.
- The guard on every Notion write.
- A search server with two tools, one that matches words and one that matches meaning.
- `/abrain:setup` ties a repository to its entities, and `/abrain:doctor` replaces the former check command.
- An evaluation with an invented workspace.
