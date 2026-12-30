# Making an entity

An entity is a thing with a name that will gather memories of its own: an organization, a person, a project, a deal, a repository, in a personal workspace a mission or a matter of finance, real estate, admin or health. A name met once is a word in a memory, not an entity.

1. **Look for it first**: `notion-search` with its name, `data_source_url` set to Entities. A near name may be the same one: ask.
2. **Propose it in one sentence**: name, type, description, links. Make it on the person's yes, given for this one.
3. **Make it** with `notion-create-pages`. The template brings the MEMORY page and its list, already pointed at the new entity: `<Template>` is the « Entity » of `page_templates` in the `notion-fetch` of the Entities data source, which also shows its fields and the options they accept.
   Several: **one call after another**, from one agent alone. Notion has put pages of calls sent together in the Trash, while answering that they were made. Count the rows at the end: a missing one comes back with `notion-restore-pages`, then `apply_template`.

```json
{"parent": {"type": "data_source_id", "data_source_id": "<Entities>"}, "allow_async": false, "pages": [{"template_id": "<Template>", "properties": {"Name": "…", "Description": "…", "Type": "organization", "Links": ["<id>"], "organization.relation": ["prospect"], "Origin": "…", "Last session": "…", "Last repo": "…"}}]}
```

- `Description`: one sentence, what it is, to us too.
- `Links`: written here only, Notion shows them on the other side. A project or a deal links to its client, a person to their organization, a repository to what it works for. Our own organization, which the start text names anyway, is linked to its team and to what is about itself, not to each project.
- `Access`, when the person says who has access: `["<user id>"]`, from `notion-get-users`. Empty says nothing.
- The fields of its type, when known:
  - organization: `"organization.relation": ["client"]` (us, client, prospect, partner, supplier, competitor, other), `"organization.sector"`, `"organization.domain": "https://…"`
  - person: `"person.relation": ["client"]` (team, client, prospect, partner, supplier, other), `"person.role"`, `"person.email"`
  - project: `"project.kind"`, `"project.status"` (planned, active, on hold, done, dropped), `"project.drive": "https://…"`
  - deal: `"deal.stage"` (lead, proposal, won, lost), `"deal.amount": 12500`, `"date:deal.last_contact:start": "2027-01-18"`
  - mission: `"mission.active": "__YES__"`
  - repository: `"repository.github": "https://…"`. Its `Description` says which work is done there, so that an agent finds the right one; how that work is done stays in the repository.
  - those of the workspace's own trade, `<type or kind>.<field>`: the same `notion-fetch` shows them.

4. **Write its card**, what it is, its context and its other names, above MEMORY. `content` together with `template_id` is refused, hence a second call to `notion-update-page`:

```json
{"page_id": "<entity>", "command": "insert_content", "position": {"type": "start"}, "content": "…", "allow_async": false}
```

5. **Bring its memories**: those kept with another entity while waiting for the yes get their `Entity` changed with `update_properties`, each after a `notion-fetch`.

## A task

A row of the base Tasks, `notion-create-pages` in its data source: `Name`, `Entity` and, when there is a day, `"date:Due:start": "2027-01-18"`.
