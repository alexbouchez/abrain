# Changelog

## 1.2.0

**A workspace that is already prepared: after the update, one person runs `/abrain:init Prepare our Notion.` once.** On your yes, it gives each card of Entities its tab `MEMORY`; until then, a new card shows no list of its memories in the app, though agents find them. It writes the guide page again. The sub-pages `MEMORY` of before may stay; ask for them to go, and `init` gathers them on one page, which you throw away. The blocks of your repositories stay as they are.

**If you run a company alone**, tell `/abrain:init` « I am the only one who writes here », in each repository. Otherwise abrain goes on taking it for a shared one.

- **A card shows its memories in a tab**, `MEMORY`, with a shorter header: type and description, the rest in a panel beside it. It was a page below each card, brought by a template. A card is now made in one call, where it took two.
- **A company is no longer taken for a team.** « We have a company » and « others write here » were one thing, so a person alone with a company got the rules made for colleagues. Alone, nothing is said of authors or access, no `Access` is made, and each session starts with 700 characters less. [How the block says it](docs/guide.md#in-a-repository).
- **Files are pointed to by a link, and shown.** What Notion can show is embedded, with its link under it. A file that you would look for by itself stays on your drive, and a finished picture or PDF that belongs to the page goes into it. A path of one machine is no longer left as the way to a file.
- **What is left to do is one short query.** Agents used to read the whole list.
- **With several workspaces, an agent loads one at a time**, and before a call, a meeting or a message it looks for the person's name in the others too.
- **The dreaming rewrites a description that only announces its page**, so that it gives the answer.
- **How to keep a copy, and to go back from it**: [we tried Notion's export](docs/guide.md#keep-a-copy-and-go-back).

Corrected:

- **A colleague's memory could be changed** when the name of its entity holds a « | », or when a conversation was taken up again after more than a day.
- **The title of a closed sub-memory** stood unmarked on the line of its open parent. It now says « (closed) ».
- **A memory kept with no entity** was let through, and nothing led to it. It is refused, as one without a description is.
- **« It is written nowhere »** was said of what may only be closed to you. The agent now says that it finds it nowhere.
- **The limits say it**: a password that is an ordinary word in small letters passes the check, so that « Password: stored in the safe » may be written.

[What we tried](docs/limits.md#what-we-tried). [How to update](README.md#update).

## 1.1.1

**A workspace that is already prepared has nothing to do.** Its guide page for agents without abrain is written again the next time `/abrain:init` prepares the workspace or a repository, and keeps what people added to it.

- **An entity is worked out with you before it exists.** All the rest hangs on your clients, projects and people, and the agent used to fill their card from the conversation, then make it on one yes, or at once when you asked for it. It now proposes one in a sentence. If you want it, it looks up what is already written, asks you the rest, each question with its own best answer, shows you the card as it will be written, and makes it on your yes for that one. The daily dreaming proposes, and asks once you have answered. `init` does the same for your own organization and for what a repository lacks. The interview follows the logic of Matt Pocock's skill [grilling](https://github.com/mattpocock/skills/blob/main/skills/productivity/grilling/SKILL.md). [What we tried](docs/limits.md#what-we-tried).

When `init` prepares again a workspace that exists:

- **A view is known by what it shows**, no longer by its name: one called « Real estate » where abrain writes « Property » would have had a second one beside it.
- **Your views keep their fields when one is added**, in Memory and Tasks too: the agent is now told to note them before, and where to read them.
- **The guide page of 1.0.0 is replaced whole.** Its first sentence, which is abrain's own, could be taken for yours, kept, and stand there twice.
- **Without an own organization, the guide page is shorter**: it explained authors and closed pages, which its query never prints there.
- **With one, `init` tries the query that your sessions will send**, and not a shorter one.

[How to update](README.md#update).

## 1.1.0

**A workspace that is already prepared: after the update, one person runs `/abrain:init Prepare our Notion.` once.** It adds the fields `Created by`, `External links` and `Access` where they are missing, on your yes, and writes the guide page again. The blocks of your repositories stay as they are. Until then abrain works as in 1.0.2, with nothing said of authors. Two exceptions. In a company on Notion's Free or Plus plan, the call that lists the memories is refused for want of the field, and the agent sends it again without. And if you had filled `Access` on an entity by hand, a new memory of that entity needs the field first.

For a team:

- **A memory belongs to the person whose agent made it**, as Notion records it in `Created by`. Before, any colleague's agent rewrote it, and took your taste for the company's rule. Now an agent knows which memories are another person's, says whose word it rests on, and leaves a comment there when one should change. abrain refuses the edit if it is tried all the same. abrain leaves a memory made by a robot, an import for instance, open to all. In a workspace without its own organization, where you are alone, nothing changes; in a company's, even of one person, the agent asks Notion once on each machine who you are. [How it works in a team](docs/guide.md#whose-memory-it-is).
- **Open a client to a colleague, and nothing more.** A new skill, `access`: « Open Ostrel to Nora ». The agent reads the card and all its memories, shows you what would open and what stays closed, takes out the sentences that are not for them, and acts on your yes. It closes an access the same way. Notion holds the door, on a Business or Enterprise plan, once you have clicked a few rules that the agent gives you. [Who sees what](docs/guide.md#who-sees-what).
- **What is private stays closed by itself.** On an open client, each new memory says whether it is open too. Money, health, pay and what was told in confidence stay closed, and so does what the agent doubts. abrain refuses a memory that does not say, and a page opened to somebody without having been read.
- **Somebody leaves**: they go through what they wrote first, and take out what is personal. After that abrain lets the team correct their memories. [How a departure goes](docs/guide.md#somebody-leaves).
- **A repository that a client or a subcontractor reads** is treated as a public one: `init` asks, and the names of your clients stay out of it.
- **Every colleague updates**: an abrain of before does not see whose a memory is, and changes it.

For everyone:

- **An agent finds a card said in other words**, or in another language: « who does our bookkeeping? » finds « le comptable en ligne ». Notion's search matches words, and missed it more than half the time.
- **Grouping memories shortens what the agent reads.** The list around a client gave every sub-memory on a line of its own, so that putting them under a theme saved nothing. It now gives the first level, with the names of those under each, and the same query on a memory gives what they say. On a client with 240 memories the list takes a quarter of the tokens. Where your Notion plan refuses that query, the list stays as it was.
- **A study, a plan or a draft that will serve again is kept**, whole, marked « Proposed: » until you decide. It used to stay in the reply or in a file.
- **What deserves an entity is said**: what stays itself while the facts about it change, has a life of its own, and that you deal with. The redesign of a site is told on the site.
- **A memory says no more than you did.** A remark on one mail or one project used to become a rule for all of them, and an agent's idea your choice. It now stays with its case, unless you say « always » or « for all my projects ».
- **External links**: a field of entities and memories for the pages of another Notion workspace on the same thing.
- **The guide page for agents without abrain** names the databases and your organization with links that you can click, in place of ids. `init` also brings it up to date when you prepare a repository: it did so only when asked about the workspace.
- **Before a page's links are written again, the agent opens the page.** The list was enough before, and it leaves out a page that you cannot open: that link would have gone. An empty answer from Notion no longer counts as a page read either.
- **In a public repository, `CLAUDE.local.md` stays out of git** even when a later line of `.gitignore` shows it again. `init` saw the first line and left the file ready to be committed.
- **An amount in dollars stays an amount.** Notion turned what lies between two « $ » of one line into a formula; the agent now writes them so that they show.
- **The tests run on Linux too.** abrain itself has still not been used there.

[What we tried, and what failed](docs/limits.md#what-we-tried). [How to update](README.md#update).

## 1.0.2

- **Google Drive files show inside a page.** The skill `memory` now tells the agent how to put a private Drive file or folder in a Notion page so that it shows on screen, and when a plain link is enough. Before, most agents wrote an address that Notion shows as an empty block.
- **A person's own preferences stay theirs.** Told « never a fade to black in my videos, that's my taste », an agent used to write it in the repository's shared instructions, or in the shared memory. It now goes to that person's own instructions. What a person wants their colleagues to know of how they work is kept with that person in Notion, when they say so.

[How to update](README.md#update).

## 1.0.1

- **A session opened above several repositories**, as [a cloud session or a scheduled task with more than one](https://code.claude.com/docs/en/settings#settings-in-cloud-sessions) is, gets the map of each prepared repository in its folder, and is held to the same four refusals. In 1.0.0 it got no map, and only secrets were refused.
- **Codex without its hooks**: the block that `init` writes in the `AGENTS.md` of a private repository now tells the agent to write nothing when abrain's start text did not come. A block already written keeps its words, even after `init` again. To add the sentence, paste it above the block's first workspace:

  ```
  In Codex with abrain installed, no start text from it means that its hooks did not run and nothing checks a write: write nothing there, and have the person trust them in `/hooks`.
  ```

  And when the block is there without the start text, in Claude Code too, the skill `memory` writes nothing and sends you to `/hooks`. It used to propose `init`.

- **The guide page for agents without abrain keeps what you wrote on it** when `init` updates it: below its last line, above its first one, or in a section of your own. In 1.0.0 an update replaced the whole page. The guide now always lists the type `repository`.
- **abrain shows in Notion**: when `init` prepares a workspace, abrain's page, the guide, each `MEMORY` page and the views get one of Notion's icons, in purple (on screen, a view's tab stayed grey). It asks you to set those of the three databases. For a workspace already prepared, `/abrain:init Prepare our Notion.` adds the missing ones and leaves those you chose: [tried on one](docs/limits.md#what-we-tried).
- **What a colleague with fewer rights sees**: [one trial with a second account](docs/limits.md#an-account-with-fewer-rights), and what to fill for [someone who should see some entities only](docs/guide.md#who-sees-what).
- **What was seen in Codex** is written down: [one short trial](docs/limits.md#what-we-tried), and [how its hooks can stop running](docs/limits.md#in-codex).

[How to update](README.md#update).

## 1.0.0

abrain starts again, much smaller. Three databases replace the fifteen or so of 0.7.0, and four refusals its long list.

- **One kind of page for what is known.** Decisions, facts, events and sources are gone. What is learned or chosen is a memory: one subject on one page, kept with one entity, linked to the others, and edited in place.
- **The agent follows links.** At the start of a session it gets the pages to start from and one query that gives what is around a page: name, type and description, one line each.
- **Four refusals**: a secret, in every folder, then in a prepared one an overwrite of what was not just read, a page without a description, a deletion without a person's yes. [The list, and what it does not cover](docs/limits.md#what-the-refusals-do-not-cover).
- **Three skills**: `memory` finds and keeps, `init` prepares a workspace and a repository, `dreaming` goes back over the day, every day if you say yes when `init` offers it. [What was tried](docs/limits.md#what-we-tried).

### From 0.7.0

1. **Your old databases stay in Notion as they are**, with all they hold, but 1.0 does not know them: no session reads them on its own, and nothing protects their rows from an agent. Clients, projects and people are now rows of one database, Entities, with a view for each type.
2. **Before the update**, on each Mac where you signed in to abrain's own search, sign out: the line you signed in with, ending with [`logout --connection <name>`](https://github.com/alexbouchez/abrain/blob/abrain--v0.7.0/docs/install.md#6-sign-in-to-search) instead. 1.0 has no such line.
3. **[Update the plugin](README.md#update)**, on each Mac. From then on a repository has no map, and only secrets are refused there, until its setup: an agent still follows a link that its old lines hold, and keeps nothing new.
4. **Run `/abrain:init Prepare our Notion.` once, then `/abrain:init Prepare this repository.` in each.** The first makes three databases beside the old ones. The second shows you the lines of `/abrain:setup`, and any other that names an old command, before it takes them away.
5. **Carry over what still holds.** No command does it: give your agent the address of an old page, and read what it keeps. [What 0.7.0 leaves on your Mac](docs/guide.md#what-070-leaves), you delete.

### Stay on 0.7.0

It gets no more fixes. The first line also clears the plugin's own options: if you had moved its folder from `~/.config/abrain`, set `binding_path` again. In Claude Code:

```bash
claude plugin marketplace remove alexbouchez
claude plugin marketplace add alexbouchez/abrain#abrain--v0.7.0
claude plugin install abrain@alexbouchez
```

In Codex:

```bash
codex plugin marketplace remove alexbouchez
codex plugin marketplace add alexbouchez/abrain@abrain--v0.7.0
codex plugin add abrain@alexbouchez
```

A machine has one or the other, not both.

## Before 1.0

[The changelog of 0.7.0](https://github.com/alexbouchez/abrain/blob/abrain--v0.7.0/CHANGELOG.md) and [its documentation](https://github.com/alexbouchez/abrain/tree/abrain--v0.7.0) stay at their tag.
