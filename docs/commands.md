# Commands

You type these. Claude cannot start them on its own, except `ingest`, `remember` and `digest`. It starts `digest` only when you, or a scheduled task you made, ask for it.

| Command | Who | Writes to Notion |
|---|---|---|
| [`/abrain:build-workspace`](#abrainbuild-workspace) | the workspace's admin | yes |
| [`/abrain:connect`](#abrainconnect) | each person, on each Mac | no |
| [`/abrain:setup`](#abrainsetup) | whoever starts an agent | its registry row only |
| [`/abrain:doctor`](#abraindoctor) | anyone | no |
| [`/abrain:module`](#abrainmodule) | the admin | yes |
| [`/abrain:add-entity-type`](#abrainadd-entity-type) | the admin | with `--apply` only |
| [`/abrain:open`](#abrainopen) | the workspace owner | with `--apply` only |
| [`/abrain:ingest`](#abrainingest) | anyone | yes |
| [`/abrain:remember`](#abrainremember) | anyone | your own memory only |
| [`/abrain:digest`](#abraindigest) | whoever may read the Inbox | yes, except with `--dry-run` |

Three arguments mean the same everywhere:

- `--connection <name>`: the name of the Notion server in Claude Code. Needed when more than one workspace is connected.
- `--parent <page>`: the link or id of the "Data foundation" page. Needed when one workspace holds several abrain structures.
- `--dry-run`: shows what would happen and changes nothing.

Where a command takes `[...]...`, you can repeat the argument.

## /abrain:build-workspace

```text
/abrain:build-workspace --pack company|personal --connection <name> [--parent <page>] --perimeter "<sentence>"
    [--company "<name>"] [--modules <a,b>] [--company-group "<name>"]
    [--place "<database>=<page>"]... [--wiki "<wiki>=<page>"]... [--container "<container>=<page>"]... [--finish] [--dry-run]
```

Builds a workspace from a pack: databases, relations, views, the catch-all row, the settings page. Type it on one line.

| Argument | What it is |
|---|---|
| `--pack` | `company` or `personal`. For a workspace already built, its own pack: with the other one, the command stops and changes nothing |
| `--connection` | The Notion server to build through |
| `--parent` | The page to build under, "Data foundation". Needed the first time. Without it, the command completes the workspace this Mac is linked to; on a Mac that is not, the one structure the workspace already holds |
| `--perimeter` | What the workspace is for, in one sentence. A later run keeps it if you leave it out |
| `--company` | The company's name, for the title of its wiki. By default, the name that opens the perimeter |
| `--modules` | The modules to build, such as `crm,wiki`. By default, the pack's own defaults; on a later run, the ones the workspace has |
| `--company-group` | The Notion group that holds everyone. By default, "&lt;workspace name&gt; Internal" |
| `--place` | Where to put a database that lives elsewhere: `--place "Brand Kit=<page>"` |
| `--wiki` | A wiki you made in the app, to record: `--wiki "Delivery & Clients=<page>"`. `--wiki "bootstrap=<page>"` records the Brain manual's index page. `--wiki "Delivery & Clients=none"` leaves a wiki as it is: [what that keeps](install.md#what-the-build-leaves-to-you) |
| `--container` | The page for "Hubs" or "Agents": `--container "Hubs=<page>"` |
| `--finish` | Says that the page "abrain settings" does not exist. On another Mac, it finishes a first build that stopped before writing it; it is refused once anybody has written a row there. When the page is gone for good, a Mac linked to the workspace writes it again from what it knew at its last `/abrain:connect`. It stops when that Mac does not know one of the databases that are there: use the Mac linked last. What you had added to the page by hand and the company group's name are lost |

Run again, it adds what is missing and renames what a newer pack renamed. It removes nothing, and leaves an icon already there. What could stop it is read before its first write. A workspace in use is known by its page "abrain settings"; when that page is not found and the databases are there, the build [stops and changes nothing](troubleshooting.md#connecting). It ends with [what is left for you to do](install.md#what-the-build-leaves-to-you).

## /abrain:connect

```text
/abrain:connect [--connection <name>] [--parent <page>] [--dry-run]
```

Links this machine to every workspace the session is connected to, or to one. A Mac already linked keeps its workspace; `--parent` links it to another. Writes a binding file per workspace and the list of entity names. Ends with the [sign-in line](install.md#6-sign-in-to-search) for search.

Run it again when the settings, a module, a wiki or an agent's rights change. It changes no agent's rights.

## /abrain:setup

```text
/abrain:setup [--connection <name>] [--entity <page link or name>]... [--untie <page link or name>]...
    [--writes nothing|projects|keep|<field>] [--highest-level private|shared|internal] [--confirm <code>] [--dry-run]
```

Run it in a repository, after `/abrain:connect`. It asks two questions:

1. **What the agent works on:** the pages of its clients and projects. You can pick none, and add some later.
2. **What it writes alone:** nothing, the memory of its projects (the recommended choice), or a whole field, such as sales. A whole field asks which one. For an agent that is already registered, "As it is today" changes nothing.

Then it shows you a summary in plain words: what the agent works on, what it writes alone, what is put to you first, who can read what it writes, and that it can still read everything your Notion account can read. **Nothing is written before you say yes**, in Notion or in the repository. After your yes come the agent's row in the registry, then the abrain lines and the settings. [What each choice lets through](guard.md#on-agents).

An argument answers a question in advance:

| Argument | What it does |
|---|---|
| `--entity` | Ties the repository to an entity of any kind. The entity can be in another connected workspace |
| `--untie` | Removes one |
| `--writes` | What the agent writes alone: `nothing`, `projects`, a field (`"field Sales"`), or `keep` to leave it as it is |
| `--highest-level` | The widest audience this agent may give a row |
| `--confirm` | Your yes to the summary that shows this code, where Claude cannot ask you a question (Codex, for example): type the same line again with it |

A repository without a git origin gets the links and the settings, but no agent id and no registry row. Running it again keeps the entities, and changes only what you choose. A disabled agent stays disabled.

For example, one repository for a client's project:

```text
/abrain:setup --entity "Tidewater booking site" --entity "Tidewater Clinic"
```

## /abrain:doctor

```text
/abrain:doctor [--connection <name>] [--dry-run]
```

Compares what should be with what is, and gives a fix for each difference:

- **This repository:** its abrain lines, its agent row, its settings.
- **This machine:** whether the binding still matches the settings page.
- **The workspace**, from an account that can open the databases, such as the admin's ([a colleague's cannot](workspace.md#hide-the-private-rows)): each database against the pack, its views, its icons, a database in the Trash, the wikis not recorded, a wiki the next build would stop on, a build that stopped halfway.
- **The rows, on a sample:** a missing required field, a sensitive row open to a group, rows filed under the catch-all.
- **What waits for you, and age:** decisions that wait for a yes, decisions, facts and timeline rows not carried into a compiled truth, pages with a newer timeline row than their last review, pages past their review period. [How a page ages](workspace.md#how-a-page-ages).

A result it has compared stays in the conversation as a short text, beside the findings, the counts and what was not covered; Claude can ask for it whole again.

It refreshes the local list of entity names, except in a dry run. (`/doctor` alone is Claude Code's own check.)

## /abrain:module

```text
/abrain:module <name> on|off [--connection <name>] [--parent <page>] [--dry-run]
```

Turns an optional part of a pack on or off: [`crm`, `content`, `wiki`, `video` or `import`](workspace.md#modules). Turning one on also adds its views to the databases already there. Turning one off deletes nothing: the databases stay, and the guard refuses new writes to them. Everyone then runs `/abrain:connect`.

After you turn the wiki page into a Notion wiki, `/abrain:module wiki on` records its new address.

## /abrain:add-entity-type

```text
/abrain:add-entity-type <Name> [--connection <name>] [--parent <page>] [--apply]
```

For when a kind of thing keeps landing in the catch-all. A new kind of entity is a change to the pack, so there are two cases:

- **The pack does not have it.** The command prints the change to make in the pack file, for a pull request or your own fork. It creates nothing.
- **The pack has it.** The command shows the database and the relations it would add. With `--apply`, it creates them.

## /abrain:open

```text
/abrain:open <project name or link> [--to internal|<group name>] [--estimates <file>] [--except <id>,<id>] [--connection <name>] [--apply]
/abrain:open --entities <database> [--to internal|<group name>] [--except <id>,<id>] [--connection <name>] [--apply]
```

For the workspace owner, after an import that made every row private to them. It widens a project's rows to the people who should see them, and keeps sensitive rows closed. Without `--apply` it only lists.

`--except` leaves out the pages you name. `--estimates` is a JSON file that gives, for each page id, the level it should have.

The plugin ships no importer. If you did not write one, you do not need this command.

## /abrain:ingest

```text
/abrain:ingest [entity]
```

Goes through the session and records what changed, for every entity or for one. Claude also uses the skill on its own as you work. [What it writes](how-it-works.md#ingest).

## /abrain:remember

```text
/abrain:remember
```

Saves a note to your own Notion memory. Say what to keep, in the same message or before. [When it is used](how-it-works.md#remember).

## /abrain:digest

```text
/abrain:digest [--connection <name>] [--since <days>] [--edits] [--dry-run]
```

Takes each link or text waiting in the Inbox, reads the original, files what it holds, and closes the drop. A decision found in one enters as `Proposed`. [The guide](feed-the-inbox.md) says how texts get there and who may read them.

| Argument | What it does |
|---|---|
| `--since` | How many days back to look for unprocessed meetings and sources, and for edits: 1 to 90, 7 by default |
| `--edits` | Also records the [corrections people made by hand](feed-the-inbox.md#edits-made-by-hand) on entity pages |
| `--dry-run` | Lists what waits and writes nothing |
