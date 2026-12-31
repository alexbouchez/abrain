# Using abrain

## What it writes

### In Notion

Everything sits on one page, which you choose or the setup makes. The setup touches no other page. At the end it names the few settings to make by hand in the app.

| Database | One row is | Who decides |
|---|---|---|
| **Entities** | A client, a project, a person, a deal, your own company, a repository: which work is done there and its link. In a personal workspace also a mission, or a matter of money, property, papers or health | The agent proposes, and makes it on your yes |
| **Memory** | One subject learned or chosen: a preference, a rule, a fact and its reason. It is kept with one entity and linked to the others it concerns. A long one is split into sub-memories | The agent, on its own judgement. It tells you in its reply |
| **Tasks** | Something a person must do and that no other tool holds | You say it must not be forgotten |

- **Entities opens on the view « All »**, with one more for each type beside it: projects by status, deals by stage, people, repositories.
- **Every entity and memory has a description**, one sentence. The agent reads those before it opens anything.
- **A memory is edited in place**, and says what is true now. When it names who decided and a colleague says the contrary, the agent is told to ask.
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
- **`Query`** says which of two ways your Notion plan allows, [`sql` or `rows`](limits.md#what-it-costs). When your plan changes, run `/abrain:init` again.
- **Several workspaces**, for example the company's and your own, can stand in one block, or come from several repositories, four at most: more do not fit in the text an agent can receive at the start.

## In a team

**Each colleague** installs abrain on their own machine, and gives the Notion connection the same name, `notion` in the commands of the README, because the block names it. A block that is committed serves everyone who has the repository.

In Claude Code, a repository can [switch the plugin on for all of them](https://code.claude.com/docs/en/plugins/install#choose-an-install-scope), and an administrator can [require it](https://code.claude.com/docs/en/plugins/org#pre-install-and-require-plugins).

### Give someone less

You do this in Notion, which applies [the broadest access a person has](https://www.notion.com/help/sharing-and-permissions). We tried [one entity given to a second account](limits.md#an-account-with-fewer-rights): look with such an account before you rely on the other cases.

- **Only some people have the memory**: share the page that holds the databases with them alone, or put it in a [closed teamspace](https://www.notion.com/help/intro-to-teamspaces).
- **Someone reads and does not write**: give them **Can view** on that page. Their agent has the same rights.
- **Someone sees some entities only**, on a Business or Enterprise plan: each entity has a field `Access`, a list of people, empty until somebody fills it. By itself it opens and closes nothing. Fill it, put a [page-level access](https://www.notion.com/help/sharing-and-permissions#database-page-level-access) rule on it in Entities, then take away that person's access to the three databases. Memory has no such field: add one with its rule, and fill it **on each memory** the person may read. Naming the entity does not open a memory. The entity does not show in their sidebar: send them its link.
- **A few matters for a few people**: a second Notion workspace, with its own databases and connection.

### Colleagues without abrain

- **In the Notion app**, they open an entity, read its text, and find its memories on the page `MEMORY` below it. When something is wrong, they correct the page, description included.
- **With another agent connected to Notion**, a page named "AGENTS WITHOUT ABRAIN: READ THIS FIRST" tells it how to read and where to write. Write what is particular to your workspace below its last line, or in a section of your own: an update of the guide leaves both. [We tried it with Claude alone](limits.md#what-we-tried). Nothing refuses what such an agent writes.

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

## What stays when you remove it

- in Notion, the page with the three databases and the guide;
- in each repository, the block, the line `@AGENTS.md`, in a public one the line `CLAUDE.local.md` of `.gitignore`, and what you put in `.claude/settings.json`;
- on your machine, the job of the daily dreaming, to be stopped first as said above, its file `~/.local/state/abrain/dreaming.md`, the marketplace and the Notion connection (`claude plugin marketplace remove alexbouchez`, `claude mcp remove notion`, the same with `codex`), and for Codex the folder `~/.codex/plugins/data/abrain-alexbouchez`, which holds page ids.

### What 0.7.0 leaves

[1.0 takes nothing over from it](../CHANGELOG.md#from-070). For you to delete, once you no longer need it:

- `~/.config/abrain`, `~/Library/Caches/abrain`, and the folder `abrain-<your user id>` in the system's temporary folder;
- in the Keychain Access app, what a search for "abrain Notion search" finds, if you did not sign out before the update;
- in `.claude/settings.json` of each repository, `"autoMemoryEnabled": false`, which `/abrain:setup` wrote and which keeps Claude Code's own memory off there. Take the line out if you want that memory back.

`ABRAIN_GUARD=off`, `ABRAIN_VERIFY` and its other variables have no effect.
