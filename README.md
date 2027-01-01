# abrain

abrain gives Claude Code and Codex a memory that your whole team shares, kept in your own Notion. Each client, project and person has a page. What is learned or chosen about it goes into short pages beside it, its memories, and links tie them together. The agent follows the links to an answer, and writes down what is worth keeping, without being asked.

It is a plugin: a few pages of instructions and some Python. There is no server, no account to create, and no second copy of your knowledge.

| | |
|---|---|
| **What you get** | You stop repeating the same context. What you tell your agent today, a colleague's agent finds next week |
| **It fits** | You use Notion, with Claude Code or Codex on your own Mac, alone or in a small team |
| **It does not fit** | You must hide some clients from some colleagues on a Free or Plus plan: [Notion does it](docs/guide.md#who-sees-what) from Business up. You want your existing Notion pages sorted: abrain starts empty and imports nothing. You need a dated record of every past state |
| **What it costs** | abrain is free. You need a Claude or ChatGPT plan, and Notion, [whose plan matters](docs/limits.md#what-it-costs) |

## An example

Moulin Bleu Studio is an invented photo studio. Boxes are **entities**, things with a name. Rounded shapes are **memories**, one subject each.

```mermaid
flowchart LR
    project["Ostrel spring catalogue<br/>project"] --- client["Ostrel Ceramics<br/>organization, a client"] --- nora["Nora Quill<br/>person"]
    project --> shot(["How the tableware is shot"]) --> light(["Light for the glazed bowls"])
    client --> terms(["Payment terms"])
    client --> approval(["Approval of the pictures"])
    approval -.-> project
    terms -.-> project
```

In the repository of the catalogue, you ask: *"What do I put on the invoice?"* The agent asks Notion what is around the project, one line per page. What was learned about the client is kept with the client, and linked to the project it touches:

```text
organization | Ostrel Ceramics | Maker of tableware, client of the studio.
memory | How the tableware is shot | White background, daylight from the left, three views for each piece. [sub-memories: Light for the glazed bowls]
memory of Ostrel Ceramics | Approval of the pictures | Nora Quill approves in writing, within five working days.
memory of Ostrel Ceramics | Payment terms | 45 days after the invoice; the order number must be on it.
```

It has the answer and gives you the link of "Payment terms". It opened no page: the description says what the page says. For a glazed bowl, the same question asked of "How the tableware is shot" gives the memory under it.

Later you mention: *"By the way, we close from 15 to 19 February."* The agent adds a memory to Moulin Bleu Studio, your own company, whose rules it reads whenever it plans something. If you move the dates, it edits that same page.

*The lines are what abrain's query gives on these invented pages, run in a local database, without the id that ends each line.* [What we tried, and what failed](docs/limits.md#what-we-tried).

## Install

You need:

- **A Mac** with Python 3.9 or later (`python3 --version`) and git. On Linux abrain's own tests pass, but nobody has used it there; Windows was not tried.
- **Claude Code 2.1.295 or later**, because older versions ignore [the setting that stops a write when the check itself fails](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails). Or **Codex**, in its command line or in the ChatGPT desktop app: [its IDE extension has no plugins](https://learn.chatgpt.com/docs/plugins).
- **A Notion workspace where you are a member.** [Guests cannot connect an agent](https://developers.notion.com/guides/mcp/get-started-with-mcp#faqs).

### Claude Code

```bash
claude mcp add --transport http --scope user notion https://mcp.notion.com/mcp
claude plugin marketplace add alexbouchez/abrain
claude plugin install abrain@alexbouchez
```

The first line connects Notion, as [Notion's own page](https://developers.notion.com/guides/mcp/get-started-with-mcp#manual-setup) says. If `claude mcp list` already shows such a connection, keep it: its name is the one abrain will use, unless your colleagues already have abrain, since [the name is the same for all](docs/guide.md#in-a-team). Then start `claude`, type `/mcp` and sign in to Notion.

**The install may print a warning**: two hooks "may approve or rewrite" calls to Notion. [Claude Code says so](https://code.claude.com/docs/en/plugins/security#permissions-warning-after-you-install) because it cannot check what a hook does. These two make [the refusals](#what-it-refuses), and hold no code that approves or rewrites a call: see [`hooks/guard.py`](hooks/guard.py).

### Codex

```bash
codex mcp add notion --url https://mcp.notion.com/mcp
codex plugin marketplace add alexbouchez/abrain
codex plugin add abrain@alexbouchez
```

The first line starts the sign-in to Notion in your browser. Then start `codex`, type `/hooks`, read abrain's hooks and trust them. **Until you do, [Codex skips them](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks)**: the agent gets no map and nothing is refused.

**Codex is less proven than Claude Code**: [one short trial on a real Notion workspace](docs/limits.md#what-we-tried). Its hooks can [stop running](docs/limits.md#in-codex), and `codex exec` hardly says so.

### First use

In Codex, type `$abrain:init` where you read `/abrain:init`.

**1. Prepare the workspace.** One person does this, once, from any folder:

```text
/abrain:init Prepare our company's Notion. We are Moulin Bleu Studio, a photo studio.
```

The agent looks at what is there, says what it would make and where, and waits for your yes: three databases and a guide page, on one page of your choice.

**2. Prepare a repository**, or any folder you work in; it needs no git. In that folder:

```text
/abrain:init Prepare this repository. It is about the Ostrel spring catalogue.
```

This writes [a short block](docs/guide.md#in-a-repository) that says where the knowledge is. **In a folder without that block, there is no map, and only secrets are refused.** Nothing is committed for you.

**3. Start a new session and work.** Tell it something worth keeping. Its reply ends with what it wrote and the link.

### Update

In Claude Code, updates are [not automatic](https://code.claude.com/docs/en/plugins/install#keep-plugins-updated) unless you turn them on for this marketplace. Type both lines, then start a new session:

```bash
claude plugin marketplace update alexbouchez
claude plugin update abrain@alexbouchez
```

In Codex, `codex plugin marketplace upgrade alexbouchez`, then `/hooks` to trust again what changed.

**Coming from 0.7.0?** Read [the changelog](CHANGELOG.md#from-070) first: 1.0 works another way and takes nothing over.

## What it refuses

abrain checks each write before it reaches Notion. It refuses **a secret**, **an overwrite** of what the session has not just read, **an entity or a memory without a description**, a memory that no entity keeps, **a change to a colleague's memory**, **a page opened to somebody** without a word on it or without having been read, and **a deletion** you did not agree to: Claude Code [asks you](https://code.claude.com/docs/en/hooks#pretooluse-decision-control), [Codex cannot](https://learn.chatgpt.com/docs/hooks#pretooluse), so you do it yourself in Notion.

It says each time what would pass. It stops an agent's mistakes; it is not access control, and [some things get past](docs/limits.md#what-the-refusals-do-not-cover).

## Before you share it

- **Whoever can open the three databases reads all of them**, and so does their agent, which [acts with that person's rights in Notion](https://www.notion.com/help/notion-mcp). You can close it by default and [open it card by card](docs/guide.md#who-sees-what): the agent sorts what opens, and Notion holds the door.
- **The agent writes without asking first.** Its instructions keep secrets out, and in a company's workspace pay, health, opinions about people and what was told in confidence. Only secrets are also checked by code. Read what each reply says was kept.
- **A memory steers every colleague's agent, and belongs to whoever made it.** Your colleagues' agents read yours, and leave you a comment when it should change. [In a team](docs/guide.md#whose-memory-it-is) says how. In the Notion app, whoever can edit it still can.

[In a team](docs/guide.md#in-a-team) says how colleagues join. [Every day](docs/guide.md#every-day) says how the skill `dreaming` goes back over your conversations and puts the memories right; the setup offers to run it daily, and nothing does until you say yes.

## Stop or remove

**In one repository**, delete the block: secrets alone stay refused there. In Claude Code, [`claude plugin disable abrain@alexbouchez --scope local`](https://code.claude.com/docs/en/plugins/cli-reference#plugin-disable) in that folder turns off the rest. **Everywhere**, `claude plugin uninstall abrain@alexbouchez`, or `codex plugin remove abrain@alexbouchez`. Your pages stay in Notion as ordinary pages. [What stays, and where](docs/guide.md#what-stays-when-you-remove-it).

## More

[Using abrain](docs/guide.md), [limits, costs and trials](docs/limits.md), [changelog](CHANGELOG.md), [security](SECURITY.md), [contributing](CONTRIBUTING.md). Ask on [the issues page](https://github.com/alexbouchez/abrain/issues).

The interview before an entity is made follows [grilling](https://github.com/mattpocock/skills/blob/main/skills/productivity/grilling/SKILL.md), a skill by Matt Pocock, under the [MIT license](https://github.com/mattpocock/skills/blob/main/LICENSE).
