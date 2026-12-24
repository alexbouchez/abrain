# An update an earlier session left unfinished

Read when the query of `ingest-rows.md` returned a Timeline / Evidence row this session did not write, with Compiled? unticked: the row was written, and the session stopped before the compiled truth said it. Finish it with this session's own change, without asking.

**Which rows.** Those the query returned, less:

- a row of Action `Decision` whose decision is still `Proposed`: the entity page's line « Waits for your yes » links it, or a query of Decisions by its Evidence shows it. It waits for the person (`waiting-decisions.md`). One with no Decisions row gets it first, `Proposed`;
- a row with an Imported type or status. A row with no Action is imported or older than the checkbox, and the query leaves it out: neither is ever carried;
- beyond the ten newest: the last message says how many are left, and that `/abrain:doctor` lists them.

**Carry them.** Fetch each row, all in one message. The compiled truth is rewritten once, with what they change and what this session changes, in the order of their dates. A row the text already says, or that a newer row replaced, changes nothing and is only ticked. Also write what else the row calls for and lacks: the property it changes, the value's Facts & Beliefs row.

**Two sessions at once.** Always send the whole section as `old_str`: Notion refuses an edit whose text is no longer on the page, so the second session's fails. It must then fetch the page again: the text now says the rows, which are only ticked. Tick a row only after Notion took the edit that carries it.

**A page marked `Written by: Person`.** With nothing of its own to record there, the session proposes: one `notion-create-suggested-edit` on the compiled truth (`person-pages.md`), and each row stays unticked until the person has accepted it. The guard refuses the direct edit. A fetch shows no pending suggestion, so `notion-get-comments` first lists them: when one that carries the row already waits, no second one is sent, and the last message gives the page's link.

**Say it** in one line of the last message: the entity page's link, and each row carried, with its date and link (« Finished an update left open on 12-12-2026: … »).
