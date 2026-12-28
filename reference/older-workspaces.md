# A workspace, or a page, from an earlier version

Read when the start-up text says that a workspace was in use before abrain 0.7.0 and one of its older marks, rows or pages matters to the work; when the note that opened `ingest` names a pack before 3.1.0; when Notion says a column is missing; or when an entity page has no heading « Compiled truth ».

## The pack is older than the plugin's

The note that opened `ingest` gives the pack.

- **Before 3.1.0** (abrain 0.7.0): Decisions and Facts & Beliefs have no `Valid until`, `Compiled?` nor `Evidence sources`. The query of `read-an-entity.md` is sent without the end (`Valid until`), with NULL for their `page`; the note says how their rows are written. A decision that starts later says from when in its Title, and so does the compiled truth, until when the old one holds; the old one goes to `Superseded` by the first work on the entity from that day on.
- **Before 3.0.12 (company) or 3.0.13 (personal)**: its wikis have no Author, Agent or `To validate` yet. A new page there is Active, or Draft while it is written, with Written by `Agent`.
- **Before 3.0.11 (company) or 3.0.12 (personal)**: its wikis have no Written by either. A page ends with the line `Written by: Agent`, under its `Sources`, and an edit leaves that line as it is.
- **Before 3.0.8 (company) or 3.0.9 (personal)**: its entity databases and Brand Kit have no Written by yet: leave it out there, and say once that its admin types `/abrain:build-workspace`.

## Who wrote an older row or page

- **`Person`** was written by sessions before abrain 0.3.2, but not on an entity page, Brand Kit or the Confidential register. Elsewhere, a row from before the workspace's update to it reads as `Agent` until a person corrects or confirms it. An SQL query's `createdTime` dates the row; nothing records the day of the update. 0.3.2 came out on 24-12-2026: a row created before that day is older; since, the person is asked when it matters.
- **No mark**: on a row or a wiki page from before that same update, nobody knows who wrote it. The sentence concerned is edited; a suggestion is needed only when the person calls the page theirs.
- **A last line `Written by: Agent`** on a wiki page leaves the text when the person asks for it, page by page: the property set to `Agent` first (`update_properties`), then the line removed (`update_content`). A line `Written by: Person` stays: the last message says that the person can set the property and delete the line.
- **An `Active` wiki page** from before abrain 0.6.0: nobody may have agreed to it.

## Older rows

- **A Timeline / Evidence row of Action `Decision`**: each decision had one before abrain 0.7.0. The decisions it links say what becomes of it. `Accepted`: the compiled truth carries it. `Rejected`: nothing to carry. `Proposed`: it waits for the person (`waiting-decisions.md`). Tick such a row only when none of its decisions is Proposed, since a ticked row is never listed again. One that links no Decisions row gets it first, `Proposed`.
- **The Imported columns** (type, status, confidence, evidence) are the earlier system's: a new row leaves them empty.

## Older pages

- **An entity page headed « ① Current state »**: that heading is its compiled truth's, in `old_str` and `new_str` alike. Nothing is written under its leftover « ② Knowledge » and « ④ History », which stay as they are.
- **An entity page with neither heading** gets « ## Compiled truth » at its start, with `insert_content`.
- **A knowledge page nested under an entity page** is edited where it is until a person moves it into a wiki: it keeps its last line `Written by: Agent` and its `Sources` section, and takes no new page beneath it.
