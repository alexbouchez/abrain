# Documents

What the work makes to be read or used: a plan, a brief, an estimate, a study, a report, a guide, a presentation, a finished media. One row is one document, its text in its page. A source comes in, a decision or a fact is kept, a document goes out.

**Is it one?** A piece published on a channel is a Content row, and only that. A method or a reference that stays true beyond this job is a wiki page. A specification that only a code agent reads stays in its repository. A choice made while writing it is written in it.

## The row

- Title: what it is, for whom; a report that comes back also carries its date.
- Kind, from the pack's values; Recipient, who receives it, when someone does; Rests on, the decisions it applies (one of this same turn: by an update, once its row is made).
- Its entities, each through its relation: the project, else the client or the person; not one the text only names.
- File: the link of a heavy or live file (a video, a slide deck, a spreadsheet still edited), which stays on the drive. The page then says in a few lines what it holds. A small finished file goes on the page (`sources.md`, "Files").
- Author, Written by, Agent, and in a company workspace Access and Sensitive, as on every row (`writes.md`, `access.md`). The company group by default; an estimate or an invoice says what a client is charged, and is Sensitive (`access.md`); a document for fewer people names them, or their project's group, so that a subcontractor sees their project and nothing else.

## Status: the text being worked on

| Status | It says | Who sets it |
|---|---|---|
| `Draft` | being written | the session |
| `To validate` | complete, waiting for a person's yes | the session |
| `Validated` | a person agreed to this text | the session, on their yes; the guard asks |
| `Sent` | it went to its recipient as it stands | the session, once it went, from `Validated` alone: a text the person sent themselves is put to them first |
| `Archived` | no longer used | the person, or the session when they say so |

- **An agent's change to a text Validated or Sent, or to its File, brings it back**: its Status to `To validate` first, then the change. When it was sent and no file holds it, its text as sent is first copied under « ## Sent on DD-MM-YYYY », above the table that ends the page. A correction the person dictates goes back to `Validated` on their yes to the result.
- **Asked once, together**, at the turn's end: every document this turn left To validate, in one `AskUserQuestion` question, the word `Validated` in it, a line for each with its title word for word and its link, and the options `Yes, accept them` (or `Oui, les accepter`) and one that leaves them waiting: the guard counts no other yes. On it, `update_properties`, Status `Validated`, alone. Otherwise it stays, and the last message gives the link.
- **A document marked `Written by: Person`** takes a suggested edit, never a direct one (`person-pages.md`).

## When it is sent

1. Make the file as it was sent (a PDF of the page, or the file itself) and keep it: on the page when small and finished, on the drive otherwise.
2. Add its line to the table that ends the page, under the heading « ## Versions sent »: `| Version | Date | To | File | Answer |`. The first line comes with the heading and the table, by `insert_content`, its `position` of type `end`; a later one by an edit from that heading (`old_str` begins with it) that changes lines of the table alone, so that the text, and its Status, stay.
3. Status `Sent`, and one Timeline / Evidence row on its entity: what was sent, to whom, which version.

An answer received later goes in that line's Answer; what it decides or changes is ingested as its own row. The text then worked on for a next version is `Draft` or `To validate` again: the table keeps what the client holds.

## Several at once

- **A part with its own state** (its own recipient, its own yes) is a row whose Parent document names the whole, two levels at most under it. A chapter is a heading of the page.
- **A report that comes back** (each week, each month) is a new row each time; the earlier ones stay as they were.
- **Many pieces of one shape** (forty product texts) are a table or a database in the document's page, not forty rows.

## When it proves useful elsewhere

The part that holds beyond the job is rewritten as a wiki page (`knowledge.md`), which names no client; the document stays as it was, and links to it. Project documents already in a wiki stay there.
