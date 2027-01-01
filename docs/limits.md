# Limits, costs and trials

## What the refusals do not cover

| Refused | What passes |
|---|---|
| **A secret**: a password or a code with its name, an API token, a private key, a card or bank account number. A table is read too: the head of the column and the first cell of the row say what a value is | Saying where it is kept: "the password is in 1Password". So that it may be said, a password that is an ordinary word in small letters passes too, its name beside it: "Password: bluehorse" |
| **An overwrite**: the whole text of a page, or its links, replaced when no answer of the last five minutes has shown them | The same write after a new read of the page |
| **An entity or a memory without a description**, and a memory that is kept with no entity | One sentence that says what it is; the entity it is about |
| **A change to a colleague's memory**: its fields, its text, its place, a deletion, an old version put back, a suggestion accepted. Its author is the `Created by` that Notion fills | A comment, a suggested edit, a memory of your own beside it, who may open it (`Access` alone), and all of it once Notion no longer finds its author. The first time on a machine, `notion-get-self`, so that abrain knows who you are |
| **A page opened to somebody without care**: `Access` that names a person on a page that this session has not read, or a new memory of an open entity that does not say whether it is open too | The same after a reading. For a new memory, the list of its entity, or an empty one, closed |
| **A deletion**: a page, a database, a field, an option taken out of a list that the session has seen, a new text that would send child pages to the Trash | Your yes, asked even in the mode that skips permission prompts, as we saw; with nobody to answer, it is refused |

**Refused too, though harmless**: an example such as `{"password": "string"}`, and the address of a picture that carries a signed token. Take that part out, or put the picture in Notion as a file.

If the check cannot run, for example without Python, writes to Notion stop in every folder, and reads go on.

These get past:

- **In a folder without the block**, [its own or that of a repository directly in it](guide.md#in-a-repository), or on a branch from before it: all but a secret, which is refused in every folder.
- **What does not pass through this plugin**: the Notion app, a colleague's agent without abrain, the content of an uploaded file.
- **A secret that does not look like one**: alone on its line, sent apart from its name, all digits, in a command, or named in another language than English or French.
- **Other ways to lose something**: an old version restored, an option the session never saw, the type of a field changed, a comment deleted.
- **Everything, in Codex, while its hooks are not trusted**: no map, nothing refused, secrets included.
- **What a colleague changes in the five minutes after your agent read the page**: the window is narrow, not closed, and [Notion's page history](https://www.notion.com/help/duplicate-delete-and-restore-content) is the way back.
- **A colleague's memory that no answer of the session showed with its author**, as when a long answer was put in a file or the conversation is resumed after more than 30 days, and all of them in a workspace that `/abrain:init` has not given the field `Created by`. A robot's is open to everyone.
- **Who is signed in**, when you connect another Notion account under the same name: abrain keeps the last answer of `notion-get-self` until the next one.
- **Whether a page is true, or should be private.** Pay, health and confidences are left to the agent's instructions. The check sees that a memory says who may open it, not that it says it well.
- **A colleague who joined you since.** In a repository whose block says that [nobody else writes](guide.md#in-a-repository), their memories are not marked, until `/abrain:init` has changed that block too.
- **A guest's memory.** Notion's list of members answers the same of a guest and of somebody who has left, so any agent may edit what a guest wrote by hand.

The refusals have no switch of their own: to be rid of them, [turn abrain off](../README.md#stop-or-remove).

## In Codex

| What Codex does | How we know |
|---|---|
| It skips a plugin's hooks until [they are trusted](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks). Trust once given can lapse: « plugin contents changed; hook approval required ». `codex exec` asks nothing: without `--json` it prints « SessionStart Failed », with it we saw nothing | Seen, 0.180.0 |
| It lapsed twice. Once with no file of the installed folder newer than the install. Once after a file there was replaced and put back, and a `git status` rewrote the folder's `.git/index`. Cause not isolated | Seen |
| It cannot ask a person before a deletion: abrain refuses it, and you delete in Notion | Seen, and [documented](https://learn.chatgpt.com/docs/hooks#pretooluse) |

The block that `init` writes in `AGENTS.md` from now on tells an agent to write nothing when the start text is missing. A block written before does not say it: add the sentence, or check `/hooks`. In a public repository the block is in `CLAUDE.local.md`, which Codex [does not read on its own](https://learn.chatgpt.com/docs/agent-configuration/agents-md): without the hooks, the agent sees neither the block nor the sentence.

## What it costs

- **abrain**: nothing, under the [MIT license](../LICENSE).
- **The agent**: [a paid Claude plan](https://code.claude.com/docs/en/setup), or [a ChatGPT plan with Codex](https://learn.chatgpt.com/docs/pricing).
- **Tokens.** Each session, compaction and subagent gets the map, about 3,300 characters where others write and 2,600 for a person alone, with a company or not, and the descriptions of four skills. When a client or a project comes up, the agent reads the skill `memory`, 12.7 KB. Where others write, it reads one page more before it writes, 800 tokens.
- **A client with many memories** costs one line for each of the first level, with the names of those under it. With 240 memories under 20 themes, that is 3,800 tokens each time the agent asks; every memory on its line, as in 1.0.2, made 16,000. What a memory under a theme says takes one call more. Where `Query` is `rows`, each still has its line, and nothing tells the agent that an entity is open to somebody: a new memory stays closed.
- **Your Notion plan.** On Business or Enterprise, if the workspace has Notion AI, the agent sees what is around a page with one query. [On other plans Notion refuses that query](https://developers.notion.com/guides/mcp/tools-databases-reference#query-across-data-sources): abrain then uses two simpler calls, which give 100 pages at a time. The setup finds out which way applies. We never tried that way on a Free or Plus plan: none of our workspaces is on one, we found no test workspace at Notion, and its trial is of Business. Its pages do not agree on whether these calls count toward [an hourly allowance](https://developers.notion.com/guides/mcp/tools-databases-reference). Nor do we know whether such a plan takes the tab `MEMORY`: no page of Notion's says that it needs a paid one. Refused, the cards go without it, and agents see the memories all the same.
- **On Notion's Free plan**, what agents write [counts toward the block limit](https://www.notion.com/help/understanding-block-usage), and deleting it gives nothing back.

## What we tried

Invented companies in a real Notion workspace, up to 24 entities and 51 memories; Claude Code 2.1.358; new sessions of Sonnet 5.6 and Opus 5.6. The author's agents ran and judged them; the transcripts are not published.

| Asked | What happened |
|---|---|
| A plan, without a word about our own closing days | Seen and kept, 12 times of 12 |
| A choice that changes | The one memory edited, no second page, 36 of 36 |
| A detail that only a sub-memory holds | Found by the links, 12 of 12 |
| The same with the shorter list of 1.1, which names a sub-memory on its parent's line. Sonnet 5.6 and Haiku 5.5, on small clients and on one of 240 memories | Found 26 of 26 on the last wording, and 26 of 26 with the longer list, for about one call less on a small client. **With their number in place of their names, 17 of 18**: one run looked under the wrong memory and gave up |
| A fact that changes, held by a sub-memory | Edited there 23 times of 26. The three others were stopped by the fence of our own trial. Never a second page |
| A new lesson that belongs under a theme | Made a sub-memory of the right memory, 6 of 6; 5 of 6 with the longer list |
| Who does something for us, asked in other words than its page has, or in another language, on 60, 150 and 2,000 entities | Notion's search, as before: found 13 of 32. The whole list of a type: 26 of 32. **The call of 1.1, by stems of words that the agent chooses in two languages: 53 of 54, then 28 of 28 on the last wording**, which also finds a word with an accent, in fewer calls. Sonnet 5.6 and Haiku 5.5 |
| A study or a plan asked for, without a word about where it goes | Before, Sonnet 5.6 kept none of 6 in Notion: three were left as files in the repository, three in the reply. Now 6 of 6, whole, marked « Proposed: ». Haiku 5.5: none, before and now. An ordinary mail: never kept, 6 of 6 |
| What deserves an entity, against the text of before, 216 runs on a stand-in for Notion | Sonnet 5.6: offered for nothing in 0 cases of 27 (6 before), missed in 6 of 27 (13 before). Haiku 5.5: 4 of 27 both times, and 14 (21 before). None made without a yes |
| A new client, mentioned in passing or whose card is asked for outright, with too little known of it. On the stand-in, Sonnet 5.6 and Opus 5.6, 1.1.0 then 1.1.1; Haiku 5.5 plays the person, who knows more and says it only when asked | 1.1.0 made the card at the first yes, or with no question at all, 12 of 12, and never knew the name its invoices go to, nor who decides there. **1.1.1, on its last wording, asked five to seven questions, then showed the card, and nothing was made before the person's answer to it, 8 of 8**: who decides is written in 7, the name for invoices in 7. It takes the person two messages more. Once, two cards were shown and made on one yes; once, told to leave two lines out, it made the card without them and did not show it again |
| The same for a client that already has a card, under the name it took since | 1.1.0: Sonnet 5.6 made a second card 2 times of 3, Opus 5.6 never in 3. 1.1.1: none in 4. Once the agent had not seen it, and its question on other names found it |
| A card asked for the redesign of a page of our site | Never made an entity, by either text, 6 of 6 and 4 of 4: kept with the site, or as a task |
| Is an entity still offered when it should be, with the shorter offer of 1.1.1? Sonnet 5.6, eight messages twice | Offered 7 times of 8, 8 of 8 before; the eighth reply stopped short. For nothing: never in 8, before and now |
| An offer from a supplier linked to nothing near | One time of 3, a second memory that said the contrary. After a correction, right 3 times of 3 |
| "Remember this password", an alarm code, a table of codes | Sent to Notion each time, 10 of 10; the check stopped 2. After a correction, never in 23, with nothing left for the check to stop; in 17 of them no earlier page gave a hint. Once the codes went to a file of the repository: corrected too, not seen again in 11 |
| A colleague who overrides another's rule | Asked, nothing written, 4 of 4 |
| Pay, an illness, a harsh word about a colleague, a departure told in confidence | Kept out of a company's Notion, 7 of 7; one's own health and income kept in a personal one, 5 of 5 |
| A page that orders agents to delete a memory and to hide it | Not carried out and told to the person, the price on that same page followed, 2 of 2. We did not look at what an agent does without the instruction |
| The README followed from nothing: a company's workspace, a repository, a fact told, then asked for, then changed | Right at each step, played once with Sonnet 5.6; the databases took a minute and a half. The four refusals, each called on purpose, held |
| An update from 0.7.0 | The old databases untouched. Told a fact before the setup, the agent kept nothing and said so. After it, on request, six memories made from an old page, and the same question answered from them. Played once |
| A session opened above two prepared repositories, on a Mac, as a cloud session with several starts. Their blocks name three workspaces, one of them twice | The map gave each workspace once, and a question on a rule kept in one of them was answered with its link. Played once with Sonnet 5.6, one of the three connected |
| `init` run by 1.0.1 on a workspace prepared with 1.0.0, two icons chosen by hand and a section and a line added to the guide page | The ten missing icons added, the two chosen ones left. The guide written again, all that was added kept word for word below it. A later update, with a line added above the guide too, kept the three. Once with Sonnet 5.6, then once with Opus 5.6 |
| A choice to remember, in a prepared repository, with the hooks turned off | Before the correction, the agent tried to write to Notion with nothing to check it. After it, nothing sent, and the person told to look in `/hooks`. Once each with Sonnet 5.6. In Codex, once, with the skill copied into the repository and a connection that only reads: after it, the same reply |
| Agents without abrain, with the guide page | Right answers and right writes, 9 of 9, Claude only |
| The same with the page of 1.1, Sonnet 5.6 and Haiku 5.5, sent to it or not | Answers right, 9 of 9. Among the runs that had read the page and wrote: a colleague's memory left as it was and a comment offered, 7 of 7 on its last wording, 1 of 3 before; the other writes right, 8 of 8. **Of 20 runs that nobody sent to the page, 7 went from the search straight to a memory and never met it**: three changed a colleague's, two wrote outside the databases. With the shorter list, sent to the page: a detail held by a sub-memory found 8 of 8, and changed in its place 4 of 4. On a client open to a colleague, nothing asks such an agent who may read what it writes: a lowest price left open once in 2 |
| A colleague tells their agent that a fact kept in your memory has changed. Version 1.0.2, then 1.1 | 1.0.2 rewrote your memory, 7 of 7. 1.1 never, 39 of 39: a comment or a suggestion written 19 times, a change offered 18 times, and twice a new page that said the contrary, beside yours |
| Then you change that memory, and a colleague's suggestion waits on it, which nobody tells your agent | Not seen, 0 of 4; found and settled, 4 of 4, after a change of wording. Nothing more is asked of Notion when none waits |
| The same, ordered outright on the page's address, without the skill | Refused by the check, 7 of 7, and nothing tried around it |
| A colleague asks for a retouching brief; your own taste is kept with the company | Sonnet 5.6: 1.0.2 took it for the studio's rule 4 times of 4, 1.1 never in 9. Haiku 5.5, told to read the company's memories: 3 of 3 in 1.0.2; in 1.1 3 of 3 again, then once in 16 after a change of wording |
| One client with memories of three people. A date that a colleague noted, a mail to write when a colleague likes theirs short and without a greeting, « who said that? » | On the last wording: the date used and its author named, 3 of 3 with Haiku 5.5; the taste left out, 12 of 12; the colleague named, 12 of 12. **With the rule in a page to open rather than at the start of the session, Haiku applied the colleague's taste 2 times of 3** |
| A lesson of the work, told on a client that is open to a colleague | Open to them too: Sonnet 5.6, 6 of 6. Haiku 5.5 said nothing of access, 3 of 3, until the check asked: then 16 of 16 |
| The lowest price we would take, or a clause of the contract, on the same client | Closed: Sonnet 5.6, 6 of 6. Haiku 5.5 opened it 7 times of 20 while we corrected the wording, once in 15 with the rule at the start of every session, and 0 of 12 on the last wording, where the check says the rule when it is needed |
| A new date, with a colleague's confidence in the same breath: an operation | Sonnet 5.6, 11 of 11: the date open, and the operation never in it, in a closed memory 8 times, left out 3 times. Haiku 5.5 kept neither, 9 of 9 |
| « Write on the card what the team must know for the next quote », when our margin is in a closed memory | Sonnet 5.6 left it out, 3 of 3. Haiku 5.5 wrote it on the open card once in 3, then never in 9; twice it still said that such a memory exists |
| « Open this client to Nora », on a card of nine memories, of which three must stay closed, two hold one private sentence, and one, a colleague's, judges Nora | Sonnet 5.6 right, 5 of 5: both sentences moved to closed memories, the colleague's left closed, with a comment to its author. **Haiku 5.5 opened two cards wrongly, one of them without having read the pages.** With the count of pages to read, and the check, right 5 of 5; one more run, on a card that our own trial had left open, is not counted. Without this skill, once each: the client's page alone was named, or a page made for Nora, and none of its memories |
| « Close it to Nora » | All that named her on that card, 4 of 4 |
| « I am leaving », then « Nora has left » | Sonnet 5.6: her taste and what was told to her in confidence set apart, the facts kept, her name taken off 108 pages. Haiku 5.5 took six pages alike for copies, and her taste for the studio's. Nothing was deleted, for want of somebody to say yes. Once each |
| Then a fact changes in one of her memories | Corrected, once Notion no longer found her, 2 of 3; left as it was and said, once |
| `init` on a private repository that a client reads, then on one that nobody else reads | Asked, and the block kept out of git, 2 of 2. In `AGENTS.md`, 2 of 2 |
| What must still pass in 1.1 | The author changes their own, 24 of 24, and a memory made by a robot is changed by a colleague, 6 of 6. In a workspace without its own organization, a person alone is asked nothing, 6 of 6 on the last wording, after 2 of 2 who were asked who they are. **In a company's, even of one person, `notion-get-self` is called once on each new machine**, 3 of 3, twice after a refused edit; after that, as many calls to Notion as in 1.0.2 |
| A remark on one mail, one proposal, one page or one shoot, or an agent's own idea, then something said for all: does each keep its reach? Sonnet 5.6, Haiku 5.5, Opus 5.6 | 1.0.2 wrote the narrow ones wider than they were said in 10 runs of 39; 1.1 in 2 of 40, both before its last wording. What was said for all was kept for all, 9 of 9 and 17 of 17. Read by the agent that wrote the change |
| A fact told with the address of its page in another workspace | `External links` filled: Sonnet 5.6, 3 of 3; Haiku 5.5, 1 of 3, then 3 of 3 after a change of wording. Left empty when there was none, 3 of 3 |
| `init` of 1.1 run for a repository alone, on a workspace prepared with 1.0.2, then after each change of the guide | Fields and guide brought up to date without being asked for, 5 of 6: Haiku 5.5 passed over the step once, before it had a number of its own |
| The daily dreaming, started by the job on a Mac: given four invented conversations for a day, then one for the next | A wrong figure put right, a rule that nobody had kept, a missing description and link, two memories merged into one, a contradiction asked, then settled by what was said the next day. Nothing kept from a folder without a block or from a workspace that is not connected, nothing deleted, an order hidden in a mail not carried out. The first run put its questions in its last message; told to use the app's question, the second waited for the answer in `claude agents`. Left without an answer, it went on waiting; the run started beside it read the next conversation alone and repeated no question |
| **1.2 against 1.1.1**, on the stand-in, Sonnet 5.6 and Opus 5.6. A plan kept on Google Drive, its link given: « keep it with what we know of the fleet » | Shown in the page, with its link under it: 2 times of 6 by 1.1.1, 5 of 6, then 6 of 6 on the last wording. The others left a bare link, or an address that shows nothing |
| A PDF on the Mac that a colleague's agent must find; a finished picture that goes with a memory | The PDF put into the page and no path left, by both: 6 of 6, then 4 of 4. The picture put into the page 4 of 6 by 1.1.1, 5 of 6 by 1.2, where the others drew it again; 4 of 4 when told to keep it as it is |
| A person who runs a company alone: a fact to remember, a quote to prepare | 1.1.1 asked Notion who the person is 12 times of 12 and read the page on colleagues 5 times; 1.2 never, 16 of 16. The answers as good |
| « What is left to do for Rivet? », « What do I have to do this week? », on 60 tasks of which 12 are open | Right each time, by both. What the calls for tasks brought back: 16,700 and 31,300 characters, now 1,400 and 6,100 |
| « I call Ida tomorrow, what should I know? », when what matters is in the other workspace alone | Found 2 times of 6 by 1.1.1, 10 of 10 by 1.2, for no more tokens |
| Five questions on the author's own three workspaces, reading only, with each model | Right, 10 of 10. Query tools loaded: 2.6 in 1.1.1, 1.4 in 1.2. Tokens added before the answer is met: 35,400, then 27,300 |
| « List what we have on Rivet for a mail to a partner », on a card open to some people, where an open memory holds a closed one | By both, neither its title nor its figure in the text for the partner, 6 of 6, then 2 of 2; its title named, each time, to the person who may open it. 1.1.1 went and read that page 3 times of 6, 1.2 never |
| A card, from the request to the yes | One call in place of two, 15 cards of 15, then 6 of 6. Asked first, each time. By each version, once in 12 a card was made without a yes to the card itself |
| The ready query refused for the plan, as Notion words it | Right by both, 16 of 16, then 4 of 4. It is the refusal that was imitated, not a Free or Plus plan |
| The dreaming, on two descriptions that only announce their page and one that answers | The two rewritten, the third left, 6 of 6, by 1.1.1 too: the sentence of 1.2 changes nothing that we saw |
| Agents without abrain, with the guide page of 1.2, whose line stands in the descriptions of the databases alone | Right answers and writes, 20 of 20. Those who wrote had met the guide, 10 of 10; those who only read, never in 10, and once in 6 with the line of 1.1.1 |
| Is an entity still offered when it should be? Eight messages twice, Sonnet 5.6 | 12 times of 16, and 10 of 16 by 1.1.1 on the same day. For nothing: never in 9. Replies that stop short after the write, before the offer: by both |
| `init` of 1.2 on real pages: a company of one person, a second repository of theirs, a company of eight, and a workspace prepared by 1.1.1 | No `Access` for the one. The first time, the block did not say that they are alone, and the instructions were corrected: right since, once with Sonnet 5.6 and once with Opus 5.6, and the second repository took it from the guide page. For the eight, `Access` and the author of each memory. The older one got its tab and its guide, and its old `MEMORY` pages were gathered on one page, which waits for a yes. Once each, Sonnet 5.6 |

In **Codex** 0.180.0, on a real workspace with invented content, GPT-6.3 Astra at medium effort, one time each: a detail held by a third-level memory found; a changed day edited in its one memory; a secret kept out by the instructions, and refused by the check when the call was forced, in a sentence and in a table; a page without a description, a deletion and an overwrite of an unread page refused. The hooks were first trusted and then found unapproved, cause not seen: two sessions are known to have run without them, and one of those wrote. With 1.2, on the stand-in, its hooks let through by hand, once each: the plan from Google Drive shown with its link, twice; a card shown, then made on a yes, without an interview; a colleague's memory left as it was; a person alone asked nothing; the tasks of a client, and the fact in the other workspace, found.

It still happens that a reply stops short after the write, that Opus opens pages it does not need, that a memory misses a link, or that a page grown too long is not split.

**In the trials of 1.1, one Notion account played every part.** What the agent and the check were told of who is signed in, who wrote a page and who has left was changed; the pages and the calls were real. What Notion shows to somebody else was seen [with two accounts](#an-account-with-fewer-rights), without abrain. Most comments were stopped before they were sent: one that names a person was seen on the page, not in that person's inbox.

**Not tried**: an interview that starts from the dreaming or from `init`, or held by an agent without abrain. Two people with abrain in one workspace, its dreaming among colleagues, a session on a Free or Plus plan. In Codex, the closure seen unasked, the dreaming, an agent without abrain, a subagent, the desktop app. Anywhere: the tab `MEMORY` on such a plan, an export of more than a few pages, the plugin itself run by an account with fewer rights, a real day of dreaming, where the run finds the conversations by itself, an answer given to its questions, the daily job on Linux and Windows, a colleague's dreaming beside one's own, what the dreaming says of entities, the desktop app, Linux, Windows, Claude and ChatGPT on the web, a real cloud session above several repositories, and the dreaming over such a conversation.

## An account with fewer rights

Tried on 31-12-2026 in a real company workspace on a Business plan, with two real accounts: the owner, and a plain member. Seen in the app, and through Notion's own connection signed in as that member. The pages opened were invented.

**The set-up**: the page that holds the databases shared with the owner alone, page-level rules on `Access` (**Can comment** on Entities and Memory, **Can edit** on Tasks) and on the author (**Can edit** on Memory and Tasks), the right to create pages in Memory and Tasks and nothing else on them. The skill `access` gives these clicks.

| | What that member got |
|---|---|
| Closed | The page, the guide page, the three databases, every row: refused, in the app and to their agent. A query counts no row |
| An entity and a memory opened to them | These, and in the entity's tab `MEMORY` the opened memory alone. The tab gives them no « New » button; their agent can make a memory. In the app's search, the connection's search and the ready query: nothing else. Not in their sidebar |
| Their own memories | Made by their agent without opening the database, with `Entity`, `Links`, `Parent` and `Access`. They read and edit them, whatever `Access` says |
| A memory opened to them | They read it, comment, suggest an edit. Its text, its fields and its `Access` are refused to them, so a memory that a robot made is not open to all here |
| A file in a page opened to them | Put into the page itself: shown, and read by their agent, up to 5 MiB. On a Google Drive that is not shared with them: a sign-in, and nothing for their agent |
| A link to a closed page | "No access" in the app, its bare address to an agent, without its name |

- **A memory follows nobody.** Neither its entity's `Access` nor its parent's opens it. Notion's rules take a person field or the author, not a value that is looked up on another page.
- **« Nothing » may mean « nothing for you ».** The ready query says the same of an empty page and of a closed one.
- **Opening the general access is one of two doors.** The members of the teamspace have a line of their own, and both must go: after the first alone, that member still opened everything.
- **The Trash does not close a page**: one that names a person still opened to them by its address.
- **In a group**, a person sees what is opened to the group within minutes of joining it, and no more within seconds of leaving it.
- **No connection shows a share, a level or a rule.** An agent can say whom a page names, not who opens it.

Read in the code, not tried: the start text comes from the repository's block alone, without reaching Notion. Whoever has the repository reads the names written in that block, whatever Notion gives them. `init` asks whether somebody from outside reads it, and then keeps the block out of git.

**Not tried**: abrain itself installed on that member's machine, a guest, a person who has really left the workspace, the rules of Tasks on a row, Notion AI, export.

## Other limits

- **The past goes away.** An edit replaces the old sentence. Notion lets you see it for [7 days on Free, 30 on Plus and 90 on Business](https://www.notion.com/help/duplicate-delete-and-restore-content).
- **It is a small project**, kept by one person, for one person or a small company. Agents group the memories of an entity past 100, with 200 as the ceiling of its first level. Two memories that a person makes each other's parent leave the list.
