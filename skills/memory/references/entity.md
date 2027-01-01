# Making an entity

An entity is a thing that stays itself while the facts about it change: an organization, a person, a product or a place (`Type` project, where the workspace has no closer one), a repository; a deal, which is one offer with its answer; in a personal workspace, a mission or a matter looked after for years, such as a home or taxes. Everything else is told in the memories of one.

## Is it one?

Look for it first, under its other names too, an acronym or a former name, with the call of « Find », 5, in [the skill](../SKILL.md). A near name may be the same one: ask. When it is not there, it is one if the three hold:

1. **It stays itself.** A company's website does: its pages, host and design change, and it is still the site. The redesign of its home page does not: once done, only the site is left, so the site's memories tell it. All work on a thing that exists is told that way, even with a name, a lead and a deadline, and so are a launch, a migration, an incident, a phase, a theme, a way of working. Work that makes a new thing, such as a film, an app or a training sold to a client, is an entity, for what it makes.
2. **It leads a life of its own**: people, a place, a state or decisions that are not those of the entity it would sit in. A part that only moves with the whole stays in the whole.
3. **We deal with it**: it buys, sells, decides, works with us, is ours to look after, or others have to be tied to it, as a deal to its client. A person or an organization always passes the first two, so this one settles it: somebody met once, with whom nothing is agreed, is a word in a memory.

The first memory is enough, and none is needed when others are tied to it.

## Starting it

Everything else in the workspace rests on its entities, so each one is true and worked out before it exists. You propose it in one or two sentences; the person's interest, or their own request for it, opens the interview.

1. **Gather** what the conversation, the memories and the sources you can open already say of it. Facts are yours to find: the person is asked only what they alone know or decide.
2. **Interview the person**, round after round, until each of these six is settled, by what you found or by their word: what it is, and what it is not; its other names; what it would hold, and what stays with the entity beside it; the work that will start from it; what it is tied to; where it stands today. A round is every question that hangs on no other still open, numbered, each with your best answer, worded so that « yes » accepts it. End your turn on it: the answers bring the next. What nobody knows yet is left out, not guessed.
3. **Show the card** as it will be written, in a message of its own once the last answer is in, with nothing in it silently assumed. Make it on the yes that follows, given for this one. Another entity that came up on the way is proposed next.

## A crowded entity

Split it when one subject in its memories passes the test by itself, whatever the length of the list. A long list about one thing is grouped instead ([split.md](split.md)). Start the new entity as above. Once it is made, link the two, then change `Entity` on that subject's memories, sub-memories included. Done when the ready query shows them all with the new one and none with the old.

## Making it

1. **Make it** with `notion-create-pages`, fields and card in one call. Its memories show by themselves, in the tab MEMORY of its page.
   Several: **one call after another**, from one agent alone. Notion has put pages of calls sent together in the Trash, while answering that they were made. Count the rows at the end: a missing one comes back with `notion-restore-pages`.

```json
{"parent": {"type": "data_source_id", "data_source_id": "<Entities>"}, "allow_async": false, "pages": [{"properties": {"Name": "…", "Description": "…", "Type": "organization", "Links": ["<id>"], "organization.relation": ["prospect"], "Origin": "…", "Last session": "…", "Last repo": "…"}, "content": "…"}]}
```

- `content`: its card, that is what it is, its context and its other names.
- `Description`: one sentence, what it is, to us too.
- `Links`: written here only, Notion shows them on the other side. A project or a deal links to its client, a person to their organization, a repository to what it works for. Our own organization, which the start text names anyway, is linked to its team and to what is about itself, not to each project.
- `External links`: its page in another Notion workspace, `[title](address)`.
- `Access`, in a workspace marked « (shared) » alone: as for a memory ([colleagues.md](colleagues.md)), from the card it is linked to.
- The fields of its type, when known:
  - organization: `"organization.relation": ["client"]` (us, client, prospect, partner, supplier, competitor, other), `"organization.sector"`, `"organization.domain": "https://…"`
  - person: `"person.relation": ["client"]` (team, client, prospect, partner, supplier, other), `"person.role"`, `"person.email"`
  - project: `"project.kind"`, `"project.status"` (planned, active, on hold, done, dropped), `"project.drive": "https://…"`
  - deal: `"deal.stage"` (lead, proposal, won, lost), `"deal.amount": 12500`, `"date:deal.last_contact:start": "2027-01-18"`
  - mission: `"mission.active": "__YES__"`
  - repository: `"repository.github": "https://…"`. Its `Description` says which work is done there, so that an agent finds the right one; how that work is done stays in the repository.
  - those of the workspace's own trade, `<type or kind>.<field>`, and its kinds of project: the `notion-fetch` of the Entities data source shows them.

2. **Bring its memories**: those kept with another entity in the meantime get their `Entity` changed with `update_properties`, each after a `notion-fetch`.

## A task

A row of the base Tasks, `notion-create-pages` in its data source: `Name`, `Entity` and, when there is a day, `"date:Due:start": "2027-01-18"`. On an open card, the same `Access`.

## A file in a page

- **Google Drive**: `<embed source="https://drive.google.com/file/d/<id>/preview"></embed>`, for a folder `https://drive.google.com/embeddedfolderview?id=<id>#grid`, and on the next line its link, `[name](address)`. With `/view`, or in a `<pdf>`, `<video>` or Google Drive block, the reader sees nothing; whoever the file is not shared with sees a sign-in.
- **YouTube**: `<video source="address"></video>`. **Figma**: `<embed source="address"></embed>`.
- **Into the page itself**: `notion-create-file-upload` says where to send the file; then `<pdf source="file-upload://<id>"></pdf>` or `<image source="file-upload://<id>"></image>` in the text. To replace it, a new upload, then `update_content` on its tag. `notion-get-file-content` reads it, by the address in the tag.
