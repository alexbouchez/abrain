# Commands

You type these. Claude cannot start them on its own, except `ingest` and `remember`.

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

Three arguments mean the same everywhere:

- `--connection <name>`: the name of the Notion server in Claude Code. Needed when more than one workspace is connected.
- `--parent <page>`: the link or id of the "Data foundation" page. Needed when one workspace holds several abrain structures.
- `--dry-run`: shows what would happen and changes nothing.

Where a command takes `[...]...`, you can repeat the argument.

## /abrain:build-workspace

```text
/abrain:build-workspace --pack company|personal --connection <name> [--parent <page>] --perimeter "<sentence>"
    [--company "<name>"] [--modules <a,b>] [--company-group "<name>"]
    [--place "<database>=<page>"]... [--wiki "<wiki>=<page>"]... [--container "<container>=<page>"]... [--dry-run]
```

Builds a workspace from a pack: databases, relations, views, the catch-all row, the settings page. Type it on one line.

| Argument | What it is |
|---|---|
| `--pack` | `company` or `personal` |
| `--connection` | The Notion server to build through |
| `--parent` | The page to build under. Needed the first time. Without it, the command completes the one structure the workspace already holds |
| `--perimeter` | What the workspace is for, in one sentence. A later run keeps it if you leave it out |
| `--company` | The company's name, for the title of its wiki. By default, the name that opens the perimeter |
| `--modules` | The modules to build, such as `crm,wiki`. By default, the pack's own defaults, on a later run too: repeat yours |
| `--company-group` | The Notion group that holds everyone. By default, "&lt;workspace name&gt; Internal" |
| `--place` | Where to put a database that lives elsewhere: `--place "Brand Kit=<page>"` |
| `--wiki` | A wiki you made in the app, to record: `--wiki "Delivery & Clients=<page>"`. `--wiki "bootstrap=<page>"` records the Brain manual's index page |
| `--container` | The page for "Hubs" or "Agents": `--container "Hubs=<page>"` |

Run again, it adds what is missing and renames what a newer pack renamed. It removes nothing. It ends with [what is left for you to do](install.md#what-the-build-leaves-to-you).

## /abrain:connect

```text
/abrain:connect [--connection <name>] [--parent <page>] [--dry-run]
```

Links this machine to every workspace the session is connected to, or to one. Writes a binding file per workspace and the list of entity names. Ends with the [sign-in line](install.md#5-sign-in-to-search) for search.

Run it again when the settings, a module, a wiki or an agent's rights change.

## /abrain:setup

```text
/abrain:setup [--connection <name>] [--entity <page link or name>]... [--untie <page link or name>]...
    [--highest-level private|shared|internal] [--dry-run]
```

Run it in a repository, after `/abrain:connect`.

| Argument | What it does |
|---|---|
| `--entity` | Ties the repository to an entity of any kind. The entity can be in another connected workspace |
| `--untie` | Removes one |
| `--highest-level` | The widest audience this agent may give a row, set when the agent is first registered. Later, a person changes it on the row in Notion |

A repository without a git origin gets the links and the settings, but no agent id and no registry row. Running it again keeps the entities and the rights already set.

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
- **The workspace:** each database against the pack, its views, its icons, a database in the Trash, the wikis not recorded.
- **The rows, on a sample:** a missing required field, a sensitive row open to a group, rows filed under the catch-all.

It refreshes the local list of entity names, except in a dry run. (`/doctor` alone is Claude Code's own check.)

## /abrain:module

```text
/abrain:module <name> on|off [--connection <name>] [--parent <page>] [--dry-run]
```

Turns an optional part of a pack on or off: [`crm`, `content` or `wiki`](workspace.md#modules). Turning one off deletes nothing: the databases stay, and the guard refuses new writes to them. Everyone then runs `/abrain:connect`.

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
