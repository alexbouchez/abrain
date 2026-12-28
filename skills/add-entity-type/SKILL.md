---
name: add-entity-type
description: "Adds an entity type to a workspace: shows its database, the relation it adds to every record database, and the pack change; builds them with --apply once the pack holds it."
disable-model-invocation: true
argument-hint: "<Name> [--connection <name>] [--parent <page>] [--apply]"
---

# add-entity-type

The workspace's admin runs it when a kind of thing keeps arriving at the catch-all. An entity type is a change of the pack, which ships with the plugin: the plugin's next version carries it to every machine, and the guard accepts the new database and its relations only from then.

**Notes.** The plugin's hook answers the command, and each Notion call below, with a note that begins `abrain add-entity-type`. Each note ends with the next call, after "Next:", with its exact values.

## Steps

1. Read the first note.
   - **The pack does not hold the type yet:** the note gives the change to the pack. The command ends there with that change, for a pull request on the plugin's repository; nothing is created.
   - **The pack holds it, without `--apply`:** the note shows the database and the relation on every record database; the command ends there, nothing created.
   - **With `--apply`:** go on.
2. Make the call the latest note names after "Next:", with exactly the values it gives, and read the note that answers it. Repeat until a note says the settings page is written, or that the run stops.
   - **Views.** A note gives each view its name, its type and its exact configure: make it with `notion-create-view` as written, the configure unchanged (none when the note says so), then fetch the database the note names. Never write a filter of your own: a part the view DSL cannot say (a calendar week, month or year, a filter on a formula) is listed for the app, and a refused relative date is reported, never replaced by another window. The hook compares each view Notion returns with what was sent and says what to do.
   - **A refused call.** When the hook answers a refusal, do what it says. Otherwise correct only what the reason names in the values you chose (a page's properties or content) and make the call again; never change a statement, a formula, a view's configure or a date window a note gave. A call that cannot be corrected ends the command there: report the step and its reason word for word; the command run again continues from what exists.
   - **A note with no "Next:"** (the type already there, a parent page missing) ends the command there, reported in its words.
3. The type is added when a note says the settings page is written.

## End

The database and its relations, or the pack change to propose. After a build, each person runs `/abrain:connect`, then anyone `/abrain:doctor`.
