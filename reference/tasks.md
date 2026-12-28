# Tasks

A task is a unit of work to do, one row per action, its Status changed in place. It belongs to exactly one project (company pack) or one dossier (personal pack).

## Create

Search the open tasks of the project or dossier for the same work first.

- Name; Assignee, the member who does it, when one is named; Status `Backlog`, `Ready` when it can start, or `Waiting` with Waiting on set; Priority `P0` to `P3`; Kind: `Work`, `Follow-up`, `Message to send`, `Deadline` or `Reminder`.
- Projects or Dossiers: exactly one page, the narrowest that carries the work; with none, the standing project or dossier that carries that kind of work, else the catch-all row.
- Due for a deadline or a renewal; Owed to (People); Blocked by (Tasks); Raised in (the meeting it came from).
- Company workspace: Access is a copy of the project's.

## The tasks to take next

Those that are Free (`Ready`, no open blocker, nobody waited on, not delegated), by Priority then Due. Free is a formula, and no read returns its value: a fetch and the rows and view modes give a `formulaResult://` address, and SQL refuses it. Read the Free tasks with `notion-query-data-sources` in rows mode with this filter:

```json
{"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Free", "propertyType": "formula", "resultFilter": {"type": "property", "property": "Free", "propertyType": "checkbox", "operator": "checkbox_is", "value": {"type": "exact", "value": true}}}]}
```

For one project or dossier, add to `filters`: `{"type": "property", "property": "[Projects or Dossiers]", "propertyType": "relation", "operator": "relation_contains", "value": {"type": "exact", "value": "[its page address, as its fetch gave it]"}}`. A view cannot do this: a view filter on a formula sent through the connector is taken and matches no row, so the filter "Free is checked" is added in the app.

## Delegate to an agent

Delegated to: the agent's row of the Agents registry; Status `In progress`; the GitHub issue's address when the work is code. The agent works in the project's repository and pastes its pull request's address on the task.

## Close

Clear Delegated to, then:

- Done: Status `Done`, Done on today.
- Partial or blocked: Status back to `Ready`, or `Waiting` with Waiting on set.
- Dropped: Status `Dropped`, Done on today.

An agent's report of its run stays in its repository or its pull request, not in Notion. When the work done changes its project's or dossier's state (a step reached, a deadline met, a deliverable sent), that entity is ingested: a Timeline / Evidence row when something happened that no other row says, and its compiled truth rewritten. A task's own status change alone is no change of state.

Status is set here, by the agent or the person: Notion's GitHub sync only reads.
