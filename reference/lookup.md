# Which call for which lookup

| Lookup | Notion call | Where it sits |
|---|---|---|
| An entity page, by name or alias | `notion-search` with `data_source_url` set to the entity database; or `notion-query-data-sources` in SQL mode (not on a wiki: rows mode there) on its title and `Aliases` | the entity databases (hubs): company pack Projects, People, Organizations, Deals, Concepts; personal pack Dossiers, People, Organizations. The title is `Name`, `Term` in Concepts |
| What is true about it now, and all that is in force on it | its page and one query, in one message: `read-an-entity.md` | the page's properties and its compiled truth; Decisions, Facts & Beliefs and Timeline / Evidence |
| Its timeline: what changed, and when | `notion-query-data-sources` on Timeline / Evidence, filtered on the relation to its database, sorted by `Date`, newest first: the third query below, its `limit` raised to 100 | Timeline / Evidence |
| Its decisions | `notion-query-data-sources` on Decisions, filtered on that relation; read with `Status`, `Scope` and `Why`; a `Proposed` one waits for a person's yes: told as waiting, not as decided; past `Valid until`, over; one that starts later says from when in its title | Decisions |
| Its facts and takes | `notion-query-data-sources` on Facts & Beliefs, filtered on that relation, `Status` `Active`, `Valid to` not past, each holding from its `Valid from`; `Kind` says how firmly each is held | Facts & Beliefs |
| A plan, a brief, an estimate, a report, a guide made for it | `notion-query-data-sources` on Documents, filtered on that relation, with `Status` and `Kind`; its page holds the text, and the table « Versions sent » at its end what went out | Documents |
| A wiki page | `notion-search` or `notion-ai-search` with `page_url` set to the wiki; then `notion-fetch` | the wikis: Brain manual, Main wiki; company pack also Delivery & Clients, and Direction, HR & Legal |
| What the brain knows about a topic | `notion-search` (words) or `notion-ai-search` (meaning), with `data_source_url` (one database), `page_url` (a page and the pages under it), or neither (the whole workspace) | anywhere the person can read |
| Who points to a page | `notion-list-page-backlinks` | the pages that link to it or mention it |

## How each place reads

- **The relation to an entity.** On Timeline / Evidence, Decisions, Facts & Beliefs and Documents, the relation to an entity is named as its database: `Projects`, `People`, `Organizations`, `Deals` (company pack), `Dossiers` (personal pack). A Concepts row is reached through `Products` (Kind Offer), `Tools` (Kind Tool) or `Terms` (Kind Term). The filter is `relation_contains` with the entity page's fetched address. They are one-way, as is `Dossiers` on personal Tasks, Meetings and Sources: an entity page's fetch does not list their rows, a filtered query does.
- **How finished a wiki page is.** Its `Status`: a rows query of the wiki shows it, not a fetch (`filter_properties` `["Written by", "Status"]`, filtered on the title). `Active`: a person agreed. `Draft`, `To validate`: nobody has yet, and an answer that rests on it says so.
- **Who wrote it.** `Written by`, a property (left out by a query whose `filter_properties` do, and by a wiki page's fetch) or last line; a search shows neither.
  - `Agent`: an AI's claim, checked against the source it cites, no proof of itself; two agent-written pages that agree are one claim.
  - `Person`: a person marked it theirs; it is their word; on a wiki page, a change is proposed (`person-pages.md`).
  - Empty: nobody said. A row or a wiki page is then a person's; a page in no wiki and no database, unknown. Like `Person`, not rewritten or contradicted silently.
  - `Import`: the earlier system.
- **What an earlier version wrote.** In a workspace the start-up text says was in use before abrain 0.7.0, an older `Written by`, or none, and an older `Active` read as `older-workspaces.md` says.
- **Age.** An answer that rests on a page not reviewed or edited for months gives that date: `Last reviewed` where the page has it, else its fetch's `page_last_edited_at` (any edit moves it).
- **A fetch.** It returns the page's properties and text, not its linked views: the timeline, decisions, facts and takes at its foot are not in it.
- **Decisions.** `Status` is `Proposed`, `Accepted`, `Superseded` or `Rejected`. An empty `Status` with an `Imported status` is an imported decision not yet reviewed, read with its date. `Scope` says how far a decision holds: `This question` (one case), `This entity` (its entities), `The whole company` (`The whole workspace` in the personal pack); `Why` gives its reason and reach. Another entity's decision holds in its scope only: context named with its scope and why, not the answer nor a condition for this one; when it seems to fit, the person is asked. An imported decision with no Why is no basis either way.
- **Documents.** `Status` speaks of the text being worked on: `Draft`, `To validate` (nobody agreed yet, and an answer that rests on it says so), `Validated`, `Sent`, `Archived`. A part that has its own state is a row under it (`Sub-documents`).
- **Facts & Beliefs.** `Kind` is `Fact`, `Take`, `Bet` or `Hunch`; `Holder` (a person) or `Holder organization` is who holds it, not who it is about, and neither means the brain's own position; `Weight` is how strongly it is held and `Confidence` how sure the brain is that it holds; `Valid from` and `Valid to` date it, and until the day a new value starts the present one stays `Active` beside it; a superseded row shows the one that replaced it in `Superseded by` (none there: a decision replaced it, whose Why links it); a resolved bet carries `Resolved on` and `Outcome`. A value a decision set is in that decision.
- **Search.** `notion-search` matches words, `notion-ai-search` meaning, in any language. A highlight is an excerpt; the fetched page holds the values. A search returns ranked excerpts, not every page that matters.
- **Pointers.** The prompt hook links, once, an entity a prompt names. A name with no line may still be in the brain.
- **Back-links.** `notion-list-page-backlinks` does not name the relation; a named relation is read on the row's properties or by a filtered query.
- **Every row of a kind.** Rows mode: 100 rows, no next page. SQL pages: `ORDER BY createdTime, url LIMIT 100 OFFSET 100`; a view with `start_cursor`, even a wiki's. `SELECT *`, or rows mode without `filter_properties`, returns every column.
- **A refused query.** Refused each time: SQL on a wiki, a rows `filter` that is not a group (a lone condition goes inside one), a column the database does not have. `usage_limit_reached`, or a message on the plan, is not about the query: the allowance is used up, or the plan leaves it out. The error says when the allowance resets; view mode has none.
- **An identity.** A person found by an e-mail address is an exact match on People's address; a search's top hit ranks, it does not identify.

## What is in force, base by base

When Notion refuses the query of `read-an-entity.md` over several bases (it takes its Business or Enterprise plan with Notion AI): these four in one message, `[relation]` and `[entity]` as above, `[today]` a date. A row no page carries yet (`missing` in the other shape) has `Compiled?` unticked and is not an `Import`; a decision or a fact is left out only when its `Evidence` is filled and its `Evidence sources` and `Evidence meeting` are both empty: its timeline row then follows it.

```json
[{"mode": "rows", "data_source_url": "collection://[Decisions]", "limit": 100, "filter_properties": ["Title", "Status", "Scope", "Valid until", "Date", "Compiled?", "Evidence", "Evidence sources", "Evidence meeting", "Written by"],
  "filter": {"type": "group", "operator": "and", "filters": [
    {"type": "property", "property": "[relation]", "propertyType": "relation", "operator": "relation_contains", "value": {"type": "exact", "value": "[entity]"}},
    {"type": "property", "property": "Status", "propertyType": "select", "operator": "enum_is", "value": [{"type": "exact", "value": "Accepted"}, {"type": "exact", "value": "Proposed"}]},
    {"type": "group", "operator": "or", "filters": [
      {"type": "property", "property": "Valid until", "propertyType": "date", "operator": "is_empty"},
      {"type": "property", "property": "Valid until", "propertyType": "date", "operator": "date_is_on_or_after", "value": {"type": "exact", "value": "[today]"}}]}]}},
 {"mode": "rows", "data_source_url": "collection://[Facts & Beliefs]", "limit": 100, "filter_properties": ["Statement", "Kind", "Valid from", "Valid to", "Compiled?", "Evidence", "Evidence sources", "Evidence meeting", "Written by"],
  "filter": {"type": "group", "operator": "and", "filters": [
    {"type": "property", "property": "[relation]", "propertyType": "relation", "operator": "relation_contains", "value": {"type": "exact", "value": "[entity]"}},
    {"type": "property", "property": "Status", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "Active"}},
    {"type": "group", "operator": "or", "filters": [
      {"type": "property", "property": "Valid to", "propertyType": "date", "operator": "is_empty"},
      {"type": "property", "property": "Valid to", "propertyType": "date", "operator": "date_is_on_or_after", "value": {"type": "exact", "value": "[today]"}}]}]}},
 {"mode": "rows", "data_source_url": "collection://[Timeline / Evidence]", "limit": 20, "filter_properties": ["Title", "Action", "Date", "Compiled?", "Written by"],
  "sort": [{"property": "Date", "direction": "descending"}],
  "filter": {"type": "group", "operator": "and", "filters": [
    {"type": "property", "property": "[relation]", "propertyType": "relation", "operator": "relation_contains", "value": {"type": "exact", "value": "[entity]"}}]}},
 {"mode": "rows", "data_source_url": "collection://[Timeline / Evidence]", "limit": 25, "filter_properties": ["Title", "Action", "Date", "Compiled?", "Written by"],
  "sort": [{"property": "Date", "direction": "descending"}],
  "filter": {"type": "group", "operator": "and", "filters": [
    {"type": "property", "property": "[relation]", "propertyType": "relation", "operator": "relation_contains", "value": {"type": "exact", "value": "[entity]"}},
    {"type": "property", "property": "Action", "propertyType": "select", "operator": "is_not_empty"},
    {"type": "property", "property": "Written by", "propertyType": "select", "operator": "enum_is_not", "value": {"type": "exact", "value": "Import"}},
    {"type": "group", "operator": "or", "filters": [
      {"type": "property", "property": "Compiled?", "propertyType": "checkbox", "operator": "checkbox_is", "value": {"type": "exact", "value": false}},
      {"type": "property", "property": "Action", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "Correction"}}]}]}}]
```

The fourth gives, whatever their age, the events no page carries yet and what a person corrected by hand.
