# The rows ingest writes

Each row's fields, in the pack's exact names, and the exact form of each edit, for the `ingest` skill's steps. A property this file does not give is in the pack the skill names; the ids are in the binding file it names. The guard refuses a row that lacks a required field and names the field.

Three things are called Confidence: Facts & Beliefs' Confidence, a number from 0 to 1 that ingest sets; a wiki page's Confidence, the select Confirmed, Reported or To verify; and the archive's own Confidence on older Timeline / Evidence rows, which a new row leaves empty.

## The compiled truth (steps 1 and 6)

- **The older blocks.** An older entity page's leftover ② and ④ headings stay as they are: nothing is written under them.
- **How it is sent.** `update_content`: `old_str` the heading and its text as the fetch gave it, ending where the text ends, before the first block (the Log evidence button, its line « The Log evidence button adds … » and the views are the template's, made in the app, and stay; the guard refuses an edit that drops one); `new_str` the same heading and the new text. GBrain's rule is "REWRITE means rewrite, not append" (https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/compiled-truth.md?plain=1#L103-L106).
- **A page too long for one fetch.** Its fetch was saved to a file, a JSON object whose `text` holds the page. Read the section there, from its heading to the next heading or block (a short script prints it; the page is not needed whole), then send the same edit, as one update: `old_str` the heading and the whole text, character for character. The guard takes that edit alone on such a page.
- **Compiled? (step 7).** `update_properties` with `Compiled?` true, on each Timeline / Evidence row the compiled truth now carries.

## The conversation's Sources row (step 2)

Title « Claude conversation DD-MM-YYYY — [entity] », Channel `Chat`, Date today, found or created; its page a short summary, then each decision with who took it, in their words; in a company workspace, Access the person writing alone. Tick Processed once every entity it changed has its Timeline / Evidence row.

## A Timeline / Evidence row (step 3)

- Title, one line of what happened; Date, the day it happened; Action `Fact`, `Decision`, `Correction` or `Supersedes`.
- Its body, the detail: who said what, in which conversation or document, what was measured.
- Its source: Evidence meeting or Evidence sources, or Source URL for an outside page.
- Each entity through its relation, named as its database (`Projects`, `People`, `Organizations`…).
- Leave the archive's own Imported type, Imported status and Imported confidence empty: they are the old system's.

## A Decisions row (step 4)

- Title, the decision in one sentence; Date; Status; Owner, who took it, as a member; Decided by, the same person's People page; Evidence, the Timeline row of step 3; Supersedes for the decision it replaces.
- Scope, how far it holds: `This question` (the one case it answered), `This entity` (the entities its relations name), or the widest (`The whole company`, `The whole workspace` in the personal pack) on the person's own words only.
- Its entities, each through its relation: the case or the entity it holds for.
- Why, a few sentences of rich text: the reason it was taken and the circumstances (who asked, about what), and whether its reach is targeted (this case only) or generalisable, with the person's words quoted where they carry it, or the fetched source's.
- The reach, as the person's words say it: tied to one case (« not this time », « for this delivery », « nothing starts before this quote is signed »): Scope « This question » for one case, « This entity » for the entity its relations name. Made to hold for every case (« from now on », « for every client »): the widest Scope, which the guard asks the person present to confirm. Neither: step 4's one short question first, « this time, for this entity, or as a rule? » (« cette fois, pour ce client, ou en règle générale ? »).

## A Facts & Beliefs row (step 5)

- Statement, one claim; Kind `Fact`, `Take`, `Bet` or `Hunch`; Status `Active`; Valid from; its entities; Evidence, the Timeline row of step 3.
- Weight (GBrain's takes weight, https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/fence-format.md?plain=1#L90-L92) and Confidence (GBrain's facts confidence, L44), each from 0 to 1, Weight on the 0.05 grid.
  - Weight: 1 for what a signed or sent source or the person's own words establish, lower as they hedge or as it rests on a guess: a hunch below a bet below a take.
  - Confidence: 1 for a signed or sent document or the person's own words, lower for a second-hand report.
- Holder (People) or Holder organization (Organizations): who holds a take (GBrain's `who`, L91); both empty for the brain's own position.
- A changed value: Supersedes on the new row, then Status `Superseded` and Valid to on the old one. A claim found wrong: Status `Retracted`.
- A resolved bet: Resolved on and Outcome (`Correct`, `Incorrect`, `Partial`, `Unresolvable`; GBrain's takes `resolved` and `quality`, L95-L96), together: the guard refuses an Outcome without its date.

## A wiki page (step 8)

A page of the wiki itself (a root) is created by the data source the binding's `wikis` gives for that wiki, then given its title and its properties; a page below it goes under a page of that wiki the session has fetched, then gets its Status and Confidence by `update_properties` (it comes with every wiki property empty). Only a root carries the Organization, Project or Concept it documents (Dossier in a personal workspace's main wiki). A wiki the binding does not record is not written, and the last message says so.

## An Agent Memory row (step 9)

A lesson or guardrail other agents need: about a client's systems, a tool's limits, how the workspace behaves.

Observation, one sentence; Scope `Global`, `Project` or `Person` (`Agent` for a lesson only this agent needs); Agent, this repository's agent (its Agents registry row); Kind `Lesson`, `Guardrail`, `Preference` or `Episode`; Status `To validate`; Expires at only when a date is given.
