---
name: module
description: "Switches a module on or off in a workspace: on adds its databases, properties and values; off deletes nothing. Records it on the settings page. The admin's act."
disable-model-invocation: true
argument-hint: "<crm|content|wiki|import|video> on|off [--connection <name>] [--parent <page>] [--dry-run]"
---

# module

The workspace's admin runs it. Switched off, a module's databases and values stay in Notion, and the guard refuses writes to them once each person's binding is rebuilt. Run again with `wiki on` after the wiki page was turned into a wiki in the app, it records the wiki's data source.

**Notes.** The plugin's hook answers the command, and each Notion call below, with a note that begins `abrain module`. Each note ends with the next call, after "Next:", with its exact values.

## Steps

1. Read the first note. A note naming wrong arguments, or a dry run, ends the command there: a dry run creates nothing and rewrites nothing.
2. Make the call the latest note names after "Next:", with exactly the values it gives, and read the note that answers it. Repeat until a note says the settings page is written, or that the run stops.
   - **Views.** A note gives each view its name, its type and its exact configure: make it with `notion-create-view` as written, the configure unchanged (none when the note says so), then fetch the database the note names. Never write a filter of your own: a part the view DSL cannot say (a calendar week, month or year, a filter on a formula) is listed for the app, and a refused relative date is reported, never replaced by another window. The hook compares each view Notion returns with what was sent and says what to do.
   - **A refused call.** When the hook answers a refusal, do what it says. Otherwise correct only what the reason names in the values you chose (a page's properties or content) and make the call again; never change a statement, a formula, a view's configure or a date window a note gave. A call that cannot be corrected ends the command there: report the step and its reason word for word; the command run again continues from what exists.
   - **A note with no "Next:"** (a parent page missing) ends the command there, reported in its words; the command run again with `--parent <page>` continues from what exists.
3. The change is done when a note says the settings page is written.

## End

What the module added or left in place, and the settings page as a Notion link. Each person then runs `/abrain:connect`, so that their binding and their guard know the change.
