# Changelog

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
- **What a colleague with fewer rights sees**: [one trial with a second account](docs/limits.md#an-account-with-fewer-rights), and what to fill for [someone who should see some entities only](docs/guide.md#give-someone-less).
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
