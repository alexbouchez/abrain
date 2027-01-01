# Tidying

The `Origin` of a memory that you make is the conversation it comes from, not yours.

## What this person changed

`notion-query-data-sources`, both calls in each workspace. `<ENTITIES>` and `<MEMORY>` are the ids of the start text; for another repository, those of the abrain block in its `AGENTS.md` or `CLAUDE.local.md`. `<DAY>` is that of the last run: `2027-01-18`.

```json
{"data": {"mode": "rows", "limit": 100, "data_source_url": "collection://<ENTITIES>", "filter_properties": ["Name", "Type", "Description", "Links", "Modified"], "filter": {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Modified by", "propertyType": "last_edited_by", "operator": "person_contains", "value": {"type": "relative", "value": "me"}}, {"type": "property", "property": "Modified", "propertyType": "last_edited_time", "operator": "date_is_on_or_after", "value": {"type": "exact", "value": "<DAY>"}}]}}}
{"data": {"mode": "rows", "limit": 100, "data_source_url": "collection://<MEMORY>", "filter_properties": ["Name", "Description", "Entity", "Links", "Parent", "Modified"], "filter": {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Modified by", "propertyType": "last_edited_by", "operator": "person_contains", "value": {"type": "relative", "value": "me"}}, {"type": "property", "property": "Modified", "propertyType": "last_edited_time", "operator": "date_is_on_or_after", "value": {"type": "exact", "value": "<DAY>"}}]}}}
```

## What one run leaves to the next

How far the conversations were read, and each question asked, with its answer once it is given. One without an answer still waits in the run that asked it: do not ask it again. Your caller says where it is kept; otherwise it is `~/.local/state/abrain/dreaming.md`.

## The entities of the day

Put to the test of `entity.md` in `abrain:memory` those made since the last run, and any that has no memory and no tie. In the one that received the most memories, look for a subject that passes it by itself. Propose at most one a run, in one or two sentences: nobody is there to be interviewed. « Starting it » begins when the person answers that they want it. A no is kept with the other answers.

## Merging two memories

Both are this person's, or nobody's, and open to the same people: two authors keep a memory each, and a comment on the other's says what does not agree. In this order, a stop half-way loses nothing:

1. Fetch both again. Leave them if one has changed since you compared them, or if a description begins with « Merged into ».
2. Bring into the page kept every fact, reason and link that only the other holds, its `Entity` among the links when it differs. The sub-memories of the other get the page kept as `Parent`; if the page kept is one of them, it first takes the other's own `Parent`, or none.
3. Empty the other: `replace_content` with « Merged into <mention url="…"/>. », then `update_properties` with `Description` « Merged into « <name> », waits for a yes to be deleted. », `Parent` the page kept, `Links` empty.
