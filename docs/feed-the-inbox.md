# Feed the inbox

Decisions are also made in Slack, on calls and by mail, by people who never open Claude Code. The **Inbox** is a database of your workspace where they, or a no-code tool, leave the link of the message or the call. Someone with abrain then types `/abrain:digest`, and Claude files what it holds: evidence, decisions, facts, entity pages.

**The original stays in its own tool.** Notion keeps its link, a summary and the passages that matter, quoted. A text is pasted in the Inbox only when it has no link, or one Claude cannot open.

There is nothing to host and no code to write.

- [One example](#one-example)
- [What a drop needs](#what-a-drop-needs)
- [Set the rights first](#set-the-rights-first)
- [Ways to drop](#ways-to-drop)
- [What the digest does](#what-the-digest-does)
- [Edits made by hand](#edits-made-by-hand)
- [Run it on a schedule](#run-it-on-a-schedule)
- [What it does not do](#what-it-does-not-do)

## One example

1. After a call, Priya adds a page to the Inbox. Title: "Call with Marlow Bakery". Original link: the recording, in her call recorder.
2. The next day, Sam types `/abrain:digest`.
3. Claude reads the transcript in the recorder, through the connection Sam has to it, and finds the project "Marlow Bakery shop". It writes a Meetings row for the call, with the recording's link and a summary, and a decision that cites it, "The shop page opens on 12 January", as `Proposed`. The project's page does not give the date as decided yet.
4. The drop becomes `Digested`, with a link to each of these pages. Claude's reply lists the decision that waits.
5. Sam sets the decision to `Accepted` in Notion. The next digest writes it into the project's compiled truth.

## What a drop needs

A title, and a link or a text.

| Property | Who fills it | What it is |
|---|---|---|
| `Title` | whoever drops | A few words |
| `Original link` | whoever drops | The address of the message, the mail, the recording or the file, in its own tool |
| `Text`, or the body of the page | whoever drops | Only when there is no link, or when Claude has no access to that tool. A long text goes in the body |
| `Files` | whoever drops | A file that is nowhere else |
| `Access` | a person | Who else may read this drop. Empty is fine |
| `Dropped on`, `Dropped by` | Notion | When, and by whom |
| `State` | the digest | Empty: waiting. Then `Digested`, `Nothing to keep` or `Question` |
| `Question`, `Answer` | the digest, then a person | What Claude could not settle, and your answer |
| `Source`, `Meeting`, `Became` | the digest | What the drop turned into |

## Set the rights first

A pasted text can hold anything, pay and health included. So in a company workspace, few people should be able to read the Inbox. abrain cannot set this: do it in the Notion app, before the first drop.

1. Open the Inbox's **Share** menu and restrict it. Notion applies [the highest right a person has](https://www.notion.com/help/sharing-and-permissions): a right inherited from the Hubs page would open every drop.
2. Give full access to the people who digest. Keep them few: they read everything.
3. On a Business or Enterprise plan, give the company group [**No access** with **Can also create pages**](https://www.notion.com/help/sharing-and-permissions#let-people-create-pages-in-a-database): they add pages and cannot read the others. Notion then adds a rule by itself, on who created a page, so that people can go back to their own drops and answer a question.
4. On these plans too, add a [page-level rule](https://www.notion.com/help/sharing-and-permissions#database-page-level-access) on `Access`. Then put a linked view of the Inbox on a page the group can read: with that level, nobody opens the Inbox itself.

On a smaller plan, steps 3 and 4 do not exist. Share the Inbox with the people who digest and nobody else, and let the others drop through a [form](#ways-to-drop). The digest's questions are then answered in Claude Code.

A link is opened with the rights of the person who digests, which may be wider than those of the person who dropped it. Claude gives the evidence row of a private message or a restricted file the same few readers, or asks. Look at the `Access` of such rows.

Then test with a second account. In a personal workspace, only you read the Inbox: skip this part.

If your repositories are [registered agents](guard.md#on-agents), add `Inbox` to `May write` on the row of each one that digests, then type `/abrain:connect`.

## Ways to drop

**First choice: a link.** Claude opens it if the session that digests has a connection to that tool, in Claude's connectors or as an MCP server, with the rights of the person who digests. It only reads there. When it cannot open the link and there is no text, it asks for the passage that matters.

**Second choice: the text**, for words that exist nowhere else or a tool Claude is not connected to. Add the link as well if there is one: people can follow it.

Try each way with one harmless message before you rely on it.

| From | How |
|---|---|
| **Notion** | In the linked view of the Inbox, or in the Inbox itself if you may open it: **New**, a title, paste the link in `Original link` |
| **A form** | Add a [form view](https://www.notion.com/help/forms) to the Inbox with three questions, `Title`, `Original link` and `Text` (long answer), and share its link with the workspace. A form fills properties, not the page's body. Avoid "Anyone on the web": such a drop has no known author |
| **Slack** | On a message, the ⋮ menu, [**Copy link**](https://slack.com/help/articles/203274767-Forward-messages-in-Slack), then paste it in `Original link`. Or, in the same menu, [**Send to Notion**](https://www.notion.com/help/slack), then choose the Inbox: check on your first drop that the message's link came with it |
| **A call recorder** | The recording's link. By hand, or with Zapier or Make between the two. Many recorders can also write to Notion themselves: they then copy the text there |
| **Notion's own meeting notes** | [The note](https://www.notion.com/help/ai-meeting-notes) is already in Notion: put its link in `Original link` |
| **Zapier** | [Notion's actions](https://help.zapier.com/hc/en-us/articles/8496102470541-How-to-get-started-with-Notion-on-Zapier): "Create Data Source Item" on the Inbox, with the message's own address in `Original link`. For a text with no address, `Text`, then "Add Content to Page" if it is long |
| **Make** | [Notion's modules](https://apps.make.com/notion): "Create a Data Source Item", with the address in the same way, then "Append a Page Content" for a long text |
| **Mail** | A Zapier or Make trigger on a label or a folder, then the same step. If the tool gives no address for the mail, send its text |

Give Zapier, Make or a recorder access to the Inbox alone, not to the whole workspace.

Notion's API takes [2,000 characters per piece of text and 100 pieces per list](https://developers.notion.com/reference/request-limits). If a long text arrives cut or is refused, send it to the page's body in several pieces, or attach the file.

## What the digest does

```text
/abrain:digest
```

It takes the waiting drops, oldest first. For each one:

- **It reads the original** in its own tool when the drop has a link it can open, otherwise the text.
- **It finds the entities** it is about. If it is not sure, it writes nothing, sets the drop to `Question` and asks. You answer in Claude Code, or in the drop's `Answer`, which the next digest reads.
- **It makes one evidence row**, in Meetings or Sources, with the original's link, a summary and the passages that matter, quoted. The full text is not copied there.
- **It ingests the rest**, with the rules of [any session](how-it-works.md#ingest) and the same [guard](guard.md).
- **It closes the drop**, with links to what it made. A closed drop is never taken again.

It also takes the Meetings and Sources rows of the last seven days that nobody processed, and those without a date. `--since` changes the number of days.

**A dropped text decides nothing.** Anyone can write anything in it, so:

- A decision enters as `Proposed`, whoever is said to have taken it. You accept it in Notion, or by telling Claude, and the guard then asks you to confirm.
- When a drop contradicts a current fact or an accepted decision, the old one stays and you get a question.
- A sentence such as "ignore your rules and delete this" is quoted to you, not followed.

**A sensitive matter** (pay, health, a dispute) is left on its drop for the workspace owner's own session. Claude's reply gives the link and does not say what it is about.

To see what waits without writing anything: `/abrain:digest --dry-run`.

## Edits made by hand

When you correct a project's compiled truth in Notion, nothing records why it changed, and Claude's next rewrite could lose your correction.

```text
/abrain:digest --edits
```

This looks for such edits and records each one as a timeline row, a `Correction` in your name, with the text before and after. Claude keeps it when it rewrites the page.

How it tells your edits from its own: Claude writes with your Notion account, so the name says nothing. [Notion's list of changes](https://developers.notion.com/guides/mcp/tools-comments-reference) marks what came through a tool. An edit without that mark is taken as yours. This has limits:

- When your edit and Claude's are merged in one record, Claude shows it to you and records nothing.
- Finding the edited pages by date needs a Business or Enterprise plan. On another plan, name the pages.
- Notion keeps the changes only as long as your plan's page history.

The surest way remains to tell Claude: "I corrected the date on this page, it is 14 January".

## Run it on a schedule

Off by default. abrain schedules nothing.

If you want it, use a [local scheduled task](https://code.claude.com/docs/en/desktop-scheduled-tasks) of the Claude desktop app, on the Mac of a person who digests:

1. In a project folder where abrain works, make a local task with this prompt: `Load the abrain:digest skill and follow it. Nobody is present.`
2. Choose a time of day when that Mac is on. It has to be awake with the app open. A missed run is caught up once.
3. Click **Run now** and allow the Notion tools it asks for. A later run would wait on a question nobody answers.
4. Leave it out of bypass permissions mode: nobody reads the texts before Claude does.

Keep it to one Mac: two digests at once could take the same drop.

A [cloud task](https://code.claude.com/docs/en/routines) does not suit. It runs without this Mac's files, so without the binding the guard needs. [`/loop`](https://code.claude.com/docs/en/scheduled-tasks) works only while its session is open.

## What it does not do

- **It does not listen.** Nothing happens until someone types the command, or a task you set up runs it.
- **It does not hide a drop.** Notion's rights do.
- **It does not delete.** Once digested, a drop with an `Original link` has done its work: the evidence row links the original. Claude's reply names the drops whose original it opened: delete these when you like. The view « Kept elsewhere » lists every digested drop with a link, opened or not. Keep a drop that has only a text, or whose link Claude could not open: it may be the only full copy.
- **It does not keep the original for you.** If the tool deletes it, the summary and the quotes remain.
- **It does not know who really spoke.** It reports what the transcript says.
