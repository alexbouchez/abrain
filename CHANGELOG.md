# Changelog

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
