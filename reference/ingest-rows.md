# The rows ingest writes

The guard refuses a row that lacks a required field and names the field.

Three things are called Confidence: Facts & Beliefs' Confidence, a number from 0 to 1 that ingest sets; a wiki page's Confidence, the select Confirmed, Reported or To verify; and an older Timeline / Evidence row's, which a new row leaves empty.

## The six rounds

One round is one message with all its calls. Skip a round that has nothing to send. The rounds group the calls: none of the skill's steps is left out.

1. **Look up**: this file, `writes.md`, the references the work needs (`meetings.md` when a meeting or a call is the source, also one the person only reports), and every search (each entity, the source, the rows a new one replaces, open tasks).
2. **Fetch**: each entity page and what waits for it (below), each page or row a write will change or replace, and, for a value that changes, the wiki search of rule 4.
3. **What the timeline rows link**: the source row (step 2: a call the person reports is a Meetings row, not the conversation's), a new entity's row.
4. **The Timeline / Evidence rows** of every entity (step 3): the rows below link them.
5. **What cites them** (steps 4 to 6, 8 to 10): each decision; a fact for each value that can change (a price, a date, an owner), also when a decision states it; wiki pages, lessons, tasks; the compiled truth and properties of every entity whose own state changed; Processed on the source.
6. **What waits for the fifth**: Compiled? (step 7), an earlier decision or value to Superseded, a new wiki page's Status and Confidence.

The rows of one database go in one `notion-create-pages` call: `pages` takes up to 100. A refusal writes none of that call: correct the row it names and send the call again. One page gets at most one edit of its text in a round.

## The compiled truth (steps 1 and 6)

- **The older blocks.** An older entity page's leftover ② and ④ headings stay as they are: nothing is written under them.
- **How it is sent.** Command `update_content`, its `content_updates` a list of one object with `old_str` and `new_str`: `old_str` the heading and its text as the fetch gave it, ending where the text ends, before the first block (the Log evidence button, its line « The Log evidence button adds … » and the views are the template's, made in the app, and stay; the guard refuses an edit that drops one); `new_str` the same heading and the new text.
- **What waits for this page.** In the second round, `writes.md`'s query of its timeline, `limit` 25, `filter_properties` `["Title", "Date", "Action", "Compiled?", "Source URL", "Imported type"]`, these filters after the relation's:

  ```
  {"type": "property", "property": "Action", "propertyType": "select", "operator": "is_not_empty"},
  {"type": "property", "property": "Written by", "propertyType": "select", "operator": "enum_is_not", "value": {"type": "exact", "value": "Import"}},
  {"type": "group", "operator": "or", "filters": [
    {"type": "property", "property": "Compiled?", "propertyType": "checkbox", "operator": "checkbox_is", "value": {"type": "exact", "value": false}},
    {"type": "property", "property": "Action", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "Correction"}}]}
  ```

  A `Correction` whose Source URL is this page quotes a person's change here: the new text keeps it, unless a newer row says otherwise. A row left unticked is an earlier session's unfinished update: read `unfinished.md`, beside this file.
- **A page too long for one fetch.** Its fetch was saved to a file, a JSON object whose `text` holds the page. Read the section there, from its heading to the next heading or block, then send the same edit, as one update: `old_str` the heading and the whole text, character for character.
- **Compiled? (step 7).** `update_properties`, `Compiled?` true.

## The conversation's Sources row (step 2)

Only when no meeting, call, mail or file is the source.

Title « Claude conversation DD-MM-YYYY — [entity] », Channel `Chat`, Date today, the entities through their relations (the guard wants one at least, here and on a Meetings row), found or created; its page a short summary, then each decision with who took it, in their words; in a company workspace, Access the person writing alone. Tick Processed once every entity it changed has its Timeline / Evidence row.

## A Timeline / Evidence row (step 3)

- Title, one line of what happened; Date; Action `Fact`, `Decision`, `Correction` or `Supersedes`.
- Its source: Evidence meeting or Evidence sources, or Source URL for an outside page.
- Each entity through the relation named as its database.
- Leave the archive's own Imported type, Imported status and Imported confidence empty: they are the old system's.

## A Decisions row (step 4)

- Title, the decision in one sentence; Date; Status; Scope and Why, both required (below); Owner, who took it, as a member; Decided by, the same person's People page; Evidence, the Timeline row of step 3; Supersedes for the decision it replaces.
- Scope, how far it holds: `This question` (the one case it answered), `This entity` (the entities its relations name), or the widest (`The whole company`, `The whole workspace` in the personal pack) on the person's own words only.
- Its entities, each through its relation.
- Why, a few sentences of rich text: the reason it was taken and the circumstances, and whether its reach is targeted (this case only) or generalisable, with the person's words quoted where they carry it, or the fetched source's.
- The reach, as the person's words say it: tied to one case (« not this time », « for this delivery », « nothing starts before this quote is signed »): Scope « This question » for one case, « This entity » for the entity its relations name. Made to hold for every case (« from now on », « for every client »): the widest Scope, which the guard asks the person present to confirm. Neither: step 4's one short question first, « this time, for this entity, or as a rule? » (« cette fois, pour ce client, ou en règle générale ? »).

## A Facts & Beliefs row (step 5)

- Statement, one claim; Kind `Fact`, `Take`, `Bet` or `Hunch`; Status `Active`; Valid from; its entities; Evidence, the Timeline row of step 3.
- Weight and Confidence, each from 0 to 1, Weight on the 0.05 grid.
  - Weight: 1 for what a signed or sent source or the person's own words establish, lower as they hedge or as it rests on a guess: a hunch below a bet below a take.
  - Confidence: 1 for a signed or sent document or the person's own words, lower for a second-hand report.
- Holder (People) or Holder organization (Organizations): who holds a take; both empty for the brain's own position.

## A wiki page (step 8)

A page of the wiki itself (a root) is created by that wiki's data source, then given its title and its properties; a page below it goes under a page of that wiki the session has fetched, then gets its Status and Confidence by `update_properties` (it comes with every wiki property empty). Only a root carries the Organization, Project or Concept it documents (Dossier in a personal workspace's main wiki). A wiki the binding does not record is not written, and the last message says so.

## An Agent Memory row (step 9)

Observation, one sentence; Scope `Global`, `Project` or `Person` (`Agent` for a lesson only this agent needs); Agent, this repository's agent (its Agents registry row); Kind `Lesson`, `Guardrail`, `Preference` or `Episode`; Status `To validate`; Expires at only when a date is given. Status goes to `Active` only when the person asks for it: the guard has them confirm.
