# Using abrain

## What it writes

### In Notion

Everything sits on one page, which you choose or the setup makes. The setup touches no other page. At the end it names the few settings to make by hand in the app.

| Database | One row is | Who decides |
|---|---|---|
| **Entities** | A client, a project, a person, a deal, your own company, a repository: which work is done there and its link. In a personal workspace also a mission, or a matter of money, property, papers or health | The agent proposes one in a sentence. If you want it, it asks you what it needs to know, each question with its own best answer, shows you the card, and makes it on your yes |
| **Memory** | One subject learned or chosen: a preference, a rule, a fact and its reason. It is kept with one entity and linked to the others it concerns. A long one is split into sub-memories, and many on one theme are put under one: the agent then sees that one, with the names of those under it | The agent, on its own judgement. It tells you in its reply. [A colleague's is theirs](#whose-memory-it-is) |
| **Tasks** | Something a person must do and that no other tool holds | You say it must not be forgotten |

- **Entities opens on the view « All »**, with one more for each type beside it: projects by status, deals by stage, people, repositories.
- **Every entity and memory has a description**, one sentence. The agent reads those before it opens anything.
- **A memory is edited in place**, and says what is true now. When it names who decided and a colleague says the contrary, the agent is told to ask.
- **`External links`**, on an entity and a memory, leads to pages of another Notion workspace on the same thing, or that the page leans on: the company's page of a client from your personal workspace. Whoever cannot open that workspace sees the link and not the page.
- **A file** is shown in the page that speaks of it, with its link, when Notion can show it (Google Drive, YouTube, Figma). It stays on your drive when you would look for it there; a finished picture or PDF that only makes sense with the page is put into the page itself. The agent points to nothing by a path of your machine, which nobody else can open.
- **Each page keeps where it came from**: the id of the conversation and the name of the repository. Your colleagues see both.
- **Left out**, by instruction: what a tool already holds (mail, tickets, commits), the progress of the work, a plain "yes", secrets, and in a company's workspace what is private to someone.

The setup asks for your currency, your kinds of project, and the links or figures of your own trade, each kept in a field such as `film.rushes`. To add one later, ask `/abrain:init`. Leave the names of the other fields as they are: a second setup looks for them.

[Notion's own memory](https://www.notion.com/help/view-your-notion-agent-memories), private to you, and Claude Code's stay as they are.

### In a repository

One block in `AGENTS.md`, and a line `@AGENTS.md` at the top of `CLAUDE.md`, so that [Claude Code](https://code.claude.com/docs/en/memory#agents-md) and [Codex](https://learn.chatgpt.com/docs/agent-configuration/agents-md) read the same text. Your own rules stay as they are, and the setup lists the lines it took away.

```markdown
<!-- abrain:begin -->
## Notion

What is known about this work is there. The ids are those of the data sources.
In Codex with abrain installed, no start text from it means that its hooks did not run and nothing checks a write: write nothing there, and have the person trust them in `/hooks`.

- **notion**
  - Entities: `11111111-1111-1111-1111-111111111111`
  - Memory: `22222222-2222-2222-2222-222222222222`
  - Tasks: `33333333-3333-3333-3333-333333333333`
  - Query: sql
  - Own organization: [Moulin Bleu Studio](https://app.notion.com/p/44444444444444444444444444444444)
  - Start from:
    - [Ostrel spring catalogue](https://app.notion.com/p/66666666666666666666666666666666)
<!-- abrain:end -->
```

At the start of a session, after a compaction and in each subagent, abrain turns this block into the map the agent gets.

- **In a public repository** the block goes in `CLAUDE.local.md`, left out of git, so that your links and the names in them are not published. A worktree uses the one of the main folder.
- **A branch from before the block** has no map, and only secrets are refused. Without git, the block counts for that very folder, not for the ones inside it.
- **A session opened above several repositories**, as [a cloud session given more than one](https://code.claude.com/docs/en/settings#settings-in-cloud-sessions) is, gets the maps of those that stand directly in its folder, each workspace once, and is held to the same refusals. The folder itself is outside git and has no block. [Tried on a Mac only](limits.md#what-we-tried).
- **`Others write here`** stands in the block only where your own organization does not say it: `no` when you run a company alone, `yes` when several of you write without one. With `no`, nothing is said of authors or access, and the field `Access` is not made. Tell `/abrain:init` « I am the only one who writes here », or that somebody joins you, in each repository.
- **`Query`** says which of two ways your Notion plan allows, [`sql` or `rows`](limits.md#what-it-costs). When your plan changes, run `/abrain:init` again.
- **Several workspaces**, for example the company's and your own, can stand in one block, or come from several repositories, four at most: more do not fit in the text an agent can receive at the start.

## In a team

**Each colleague** installs abrain on their own machine, and gives the Notion connection the same name, `notion` in the commands of the README, because the block names it. A block that is committed serves everyone who has the repository.

In Claude Code, a repository can [switch the plugin on for all of them](https://code.claude.com/docs/en/plugins/install#choose-an-install-scope), and an administrator can [require it](https://code.claude.com/docs/en/plugins/org#pre-install-and-require-plugins).

### Whose memory it is

**A memory belongs to the person whose agent made it**, as Notion records it in the field `Created by`, which nobody fills.

- **Your agent reads your colleagues' memories** and sees which are not yours. What they say of a client or a project holds for your work too, and the agent tells you whose word it is. Their tastes and ways of working stay theirs.
- **It changes yours, and leaves theirs.** When one of theirs should change, it leaves a comment there that names them. When you ask for the edit all the same, [abrain refuses it](../README.md#what-it-refuses).
- **Your agent reads what others left on yours** when it opens the page, and settles it with you.
- **A memory that a robot made**, with an integration's key or by an import, is nobody's: every agent may edit it, and no name is shown. In a Notion closed by default, whoever has full access edits it, and the others comment.
- **When someone leaves**, their memories become the team's to correct, with their name kept on what they said. [How a departure goes](#somebody-leaves).

The first time your agent is about to change a memory on a new machine, it asks Notion once who you are. This holds where others write: in a workspace with its own organization, unless [you said that you write there alone](#in-a-repository). Where you are alone, nothing is asked. [What gets past](limits.md#what-the-refusals-do-not-cover), [what we tried](limits.md#what-we-tried).

### Who sees what

Everybody reads everything, until you decide otherwise. Notion applies [the broadest access a person has](https://www.notion.com/help/sharing-and-permissions), and abrain works inside it.

- **Only some people have the memory**: share the page that holds the databases with them alone, or put it in a [closed teamspace](https://www.notion.com/help/intro-to-teamspaces).
- **Someone reads and does not write**: give them **Can view** on that page. Their agent has the same rights.
- **Closed by default, and opened card by card**, on a Business or Enterprise plan. Where others write, each entity, memory and task has a field `Access`, the list of people it is open to. Once you have put [a page-level rule](https://www.notion.com/help/sharing-and-permissions#database-page-level-access) on it, Notion shows each person what names them, what they wrote, and nothing else. Those clicks are yours, once: ask `/abrain:access Close our Notion by default.` and the agent goes through them with you. We did them [with a second account](limits.md#an-account-with-fewer-rights).
- **A few matters for a few people**: a second Notion workspace, with its own databases and connection.

**Open a client to somebody**: « Open Ostrel to Nora, she takes over the retouching until March. » The agent reads the card and every one of its memories, and shows you one table: what opens, what stays closed, and the sentences that leave a page so that the rest of it can open. It acts on your yes, checks what now names them, and tells you what it cannot see. The card does not show in their sidebar: send them its link. « Close Ostrel to Nora » does the reverse.

**What stays closed without your saying so**: money and legal, people and pay, health and private life, what a client reserves for itself, what somebody told in confidence. On an open card, a new memory says whether it is open too: abrain refuses one that does not. In doubt it is closed, and you open it.

These are instructions to an agent, not a lock: read the table before you say yes. [What we tried, and where a smaller model slipped](limits.md#what-we-tried).

### Somebody leaves

Before they go, they say so to their own agent. It goes through what they wrote and lists what is personal to them and what was told to them in confidence, which they take out as they like. A fact on a client stays. One that worries them, they flag to you, and you decide.

Once they have gone, ask your own agent: « Theo has left. » It makes the same list from what they wrote, you decide, and it takes their name out of what was open to them. From then on every colleague's agent may correct their memories, as far as Notion lets it: if you closed it by default, that is yours to do, and the others comment. abrain knows that they have left because Notion no longer finds them among the members. It answers the same for a guest, so the agent asks you.

### Colleagues without abrain

- **In the Notion app**, they open an entity, read its text, and find its memories in the tab `MEMORY` of its page. When something is wrong in their own, they correct the page, description included; in a colleague's, they leave a comment.
- **With another agent connected to Notion**, a page named "AGENTS WITHOUT ABRAIN: READ THIS FIRST" tells it how to read, whose a memory is and where to write. `/abrain:init` makes it with the databases, and brings it up to date whenever it prepares the workspace or a repository. Write what is particular to your workspace below its last line, or in a section of your own: an update of the guide leaves both. [We tried it with Claude alone](limits.md#what-we-tried). Nothing refuses what such an agent writes.

## Every day

The skill `dreaming` goes back over the conversations you had with your agents and the pages you changed. It keeps what deserved a memory and has none, corrects what was written wrong, puts in missing links and descriptions, and merges two memories that say the same thing. It asks you the rest. It deletes nothing: a merged page is emptied into the other and stays, marked, until you say yes.

**Nothing runs it until you say so.** Type `/abrain:dreaming` when you like. In Claude Code, `/abrain:init` also offers to run it every day, and only your yes makes the job: one for the machine, named `abrain-dreaming`, in the system's own scheduler. Its questions wait in [`claude agents`](https://code.claude.com/docs/en/agent-view), where you answer them. `/abrain:init Stop the daily dreaming.` takes the job away. By hand:

| | How to stop it |
|---|---|
| macOS | `launchctl bootout gui/$(id -u)/abrain-dreaming`, then delete `~/Library/LaunchAgents/abrain-dreaming.plist` |
| Linux | `crontab -e`, then delete the line that ends with `# abrain-dreaming` |
| Windows | in PowerShell, `Unregister-ScheduledTask -TaskName abrain-dreaming` |

**We tried the job on macOS alone**, on invented conversations given to it: [what happened](limits.md#what-we-tried). On Linux and Windows the setup tells the agent which scheduler to use, and nobody has seen it run there.

- **The machine must be on** at that hour. A Mac that slept starts the job when it wakes; `cron` on Linux skips the day.
- **It uses your Claude plan**, in [auto mode](https://code.claude.com/docs/en/permission-modes#eliminate-prompts-with-auto-mode), from a repository that you have [trusted](https://code.claude.com/docs/en/permissions#project-allow-rules-and-workspace-trust). What still needs your permission waits in `claude agents` too.
- **A day you do not answer** leaves its run waiting there. The next day's starts beside it, and does not ask the same again.
- **A conversation feeds only the workspaces named by its own repository.** One held in a folder without a block feeds none. This is an instruction, not a lock.
- **In a team, each person has their own.** It looks at that person's conversations, and at the pages they were the last to change.
- **What one run leaves to the next**, how far it read and what it asked you, is in `~/.local/state/abrain/dreaming.md`.

## Keep a copy, and go back

**A mistake** is undone in Notion: [the page's history and the Trash](https://www.notion.com/help/duplicate-delete-and-restore-content) keep the past for 7 to 90 days, by your plan.

**A copy of your own** is Notion's [export](https://www.notion.com/help/export-your-content): on the page that holds the databases, ••• → Export → Markdown & CSV, with « Include subpages », which starts off. We did it once, on a few invented pages:

- **What it gives**: each card and each memory as a file, texts, descriptions and attached files whole; each database as a table, `…_all.csv`, where the other table holds the view you were on alone. A link is the name of a file, and the ids are in the names of the files.
- **What it leaves out**: the page's history, the views, and who may open what. Comments we did not try; Notion offers them in its HTML export. It holds all that you can open, closed pages included: mind where you keep it.
- **How to go back**: not by Notion's own import, which gave us each database twice, its links as plain text and its pages apart. Have `/abrain:init` prepare an empty page, then tell your agent: « Here is the export of our old Notion, in this folder. Put back every entity and every memory as they were, with their links. » Three entities and four memories came back so, with new addresses, and with the agent's account as their author.

## What stays when you remove it

- in Notion, the page with the three databases and the guide;
- in each repository, the block, the line `@AGENTS.md`, in a public one the line `CLAUDE.local.md` of `.gitignore`, and what you put in `.claude/settings.json`;
- on your machine, the job of the daily dreaming, to be stopped first as said above, its file `~/.local/state/abrain/dreaming.md`, the marketplace and the Notion connection (`claude plugin marketplace remove alexbouchez`, `claude mcp remove notion`, the same with `codex`), and for Codex the folder `~/.codex/plugins/data/abrain-alexbouchez`, which holds page ids and your Notion user id.

### What 0.7.0 leaves

[1.0 takes nothing over from it](../CHANGELOG.md#from-070). For you to delete, once you no longer need it:

- `~/.config/abrain`, `~/Library/Caches/abrain`, and the folder `abrain-<your user id>` in the system's temporary folder;
- in the Keychain Access app, what a search for "abrain Notion search" finds, if you did not sign out before the update;
- in `.claude/settings.json` of each repository, `"autoMemoryEnabled": false`, which `/abrain:setup` wrote and which keeps Claude Code's own memory off there. Take the line out if you want that memory back.

`ABRAIN_GUARD=off`, `ABRAIN_VERIFY` and its other variables have no effect.
