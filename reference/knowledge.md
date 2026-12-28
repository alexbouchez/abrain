# Knowledge: the wikis

An entity page holds where the entity stands, its compiled truth under 2,048 bytes; what stays true beyond one job and needs more room (how a thing is done, what is signed, who does what) is a page of a wiki. What one job makes, for one use or one recipient (a plan, a brief, a report), is a row of Documents (`documents.md`); a project's pages already in a wiki stay there. A wiki page says what is true today, cites the evidence for what can change, carries how firmly it is held, and links the entities it documents.

## The wikis

| Wiki | What it holds | Who reads it |
|---|---|---|
| the main wiki | Company pack: the company wiki (`company-wiki.md`): internal procedures, what overflows a compiled truth and is not client documentation, the « Brand Kit » page, « To move to a repository ». Personal pack: the person's own wiki, one root per dossier, client work under its « Delivery & Clients » root | every member of the workspace |
| Delivery & Clients (company pack) | business playbooks; one root per client and per project, with what lasts about it (how we work with them, how what we built works); internal projects without a client | the members of its teamspace |
| Direction, HR & Legal (company pack) | legal, HR, board and finance pages, and the knowledge of Sensitive matters | its private teamspace only |
| the Brain manual | how the brain works: « Where to file what », the bootstrap page (each base, its id, its role), the verification charter, the access rules | everyone; written by its admins only, never by a session |

The start-up text gives each wiki's data source and the Brain manual's bootstrap page; the note that opened `ingest` gives the wikis' pages. A wiki neither names is not written in this session: the reply says so and names `/abrain:doctor`, which lists what the binding lacks. One said to be left aside is read and corrected, and takes no new page.

## Certain only

A wiki page holds what a person said, a signed or sent document shows, or a meeting decided, once that decision is Accepted. A guess, an inference, a raw note or an impression stays out; a fact still to confirm waits until it is confirmed, or enters as To verify (below). A draft may be incomplete, never unsure: it holds what is certain so far and says what is missing.

## The place

One question: of which entities is this true? Of one project: that project's root (Delivery & Clients in a company workspace, the dossier's root in the main wiki in a personal one). Of a client as a whole: the client's root. Of every client, or of how the company works: Business playbooks or the main wiki. A Sensitive matter, or one fewer people may read than the wiki's readers: Direction, HR & Legal. An information is written once, at the lowest place where it is true for everything beneath.

It is a wiki page from its first draft, never a page under the entity's own page: there no property can say who wrote it, for whom or how finished it is. The guard refuses that page and names the wiki. An older one found there: `older-workspaces.md`.

A page in a shared wiki is read by everyone who reads that wiki, whatever the Access of the entity it documents, and the guard cannot see a page's sharing: this is the writer's check, never a refusal. A private or Sensitive matter goes to Direction, HR & Legal, never to a shared wiki; a page that must be narrower than its wiki is restricted by a person in the app first (the connector cannot restrict a page).

## Find the page

One topic has one page.

1. A client's or a project's page: its root is the row of the wiki's data source (its id is in the start-up text) whose Organization or Project relation (Dossier in a personal workspace) holds the entity page, found by a rows query of the wiki's data source filtered on that relation, `relation_contains` with the entity page's address as its fetch gave it (the relation's name as a fetch of the data source gives it); then fetch the root, which lists the pages below it. The relation is one-way, so the entity page's fetch does not list its wiki pages, and its « Wiki pages » view shows them in the app only. Any other topic: `notion-search` with `page_url` set to the wiki's page. A search that returns nothing is no proof that a page is missing: the rows query decides. The page that covers the topic is fetched.
2. No page covers it: create one. A root, a row of the wiki itself, is created by the wiki's data source (its id is in the start-up text), then given its title and its properties, its Status, Author, Written by and Agent going in the create already: a wiki's property names, its title's among them, follow the workspace's language, so they are read by type from a fetch of the data source. A page below a root is created under the page it details (`page_id`), a page of that wiki this session has fetched; it comes with every wiki property empty, so they are all set, its Confidence among them, by one `update_properties` right after.

## The properties

Properties do not inherit inside a wiki: each page carries its own.

- **Status: Draft, To validate, Active or Archived**: how finished the page is. `Draft`, being written; `To validate`, complete for its writer, waiting for a person's yes; `Active`, a person agreed and it is in force; `Archived`, retired (« Retiring a page », below). A page a session makes enters as Draft or To validate, never Active. A correction to an Active page, from a certain source, leaves its Status out of the write: it stays Active.
- **Confidence: Confirmed, Reported or To verify**: how sure what the page says is, where Status says how finished the page is (a draft can hold confirmed facts, an Active page a reported one). Confirmed only for a signed document or the person's own words; Reported for what someone reported (a meeting's account, a mail); To verify for what is still to check.
- **Relations: only a root carries Organization, Project or Concept** (Delivery & Clients; Dossier in the personal main wiki), the entities it documents, so that their « Wiki pages » view finds it; the pages below a root carry no relation of their own. Delivery & Clients' Decisions links the decisions a page rests on.
- **Author**: the person the page is written for, most often the person writing. **Written by**: `Agent`. **Agent**: this repository's row in the Agents registry, left out when it has none. Created is filled by Notion.
- AI summary is Notion's autofill: a session does not write it.

## A page that waits for a yes

- **Asked once, together**, at the end of the turn: every page it made or finished that is To validate, in one `AskUserQuestion` question, in the person's language: does each become Active? The word `Active`, then a line for each with its title word for word and its link. The options: `Yes, accept them` (or `Oui, les accepter`), and one that leaves them waiting. A Draft is not asked about: the last message gives its link and what it lacks.
- **On that yes**, one `update_properties` a page: Status `Active`, alone. The guard finds the title and the link in the question, so it does not ask again; a page this session made is fetched before the question, or its yes is not recognised.
- **On any other answer, or none, or with nobody there** (a scheduled run, `claude -p`, a subagent, an app without that tool, such as Codex), they stay To validate, and the last message says so with each link: the person can set Active in Notion.

## Write for a person who was not there

A page states how things are today: how a thing is done, what is signed, who does what, in prose, numbered steps, or a table where one helps. It holds no dated entries: what happened is the entity's timeline (Timeline / Evidence), and when a fact changes the sentence is rewritten to say what is true now, as a compiled truth is. A value that can change (a price, a date, a window) is a row of Facts & Beliefs or Decisions: the page links that row rather than restating its figure.

- Change the smallest part that makes the page right (`update_content`): the sentence the change concerns, rewritten, or one sentence added where its topic sits. Every other sentence stays word for word.
- On a page marked `Written by: Person`, that change is proposed as a suggested edit, never made (`person-pages.md`).
- Mention people, entities and other pages where they are named.

## Sources

The last section, titled `Sources`, lists each row the page rests on (Meetings, Sources, Timeline / Evidence, Decisions or Facts & Beliefs), as a Notion mention or an address; add the row behind this change. A person's memory is never listed: it is context, not evidence. The guard refuses a new page, and a rewrite of one, without this section; a page that only lists the pages beneath it writes there "None: this page lists the pages beneath it." Nothing follows it.

## Who wrote it

A wiki page says it in its property Written by, never in its text; a page in no wiki and no database says nothing.

- **A page it did not make**, before the first edit: its fetch does not show the property, a query of the wiki does. `notion-query-data-sources`, `"mode": "rows"` (SQL is refused on a wiki), `data_source_url` the wiki's, `filter_properties` `["Written by", "Status"]`, filtered on the title; a note after the fetch, or the guard's refusal, gives the whole call. A row without the column is empty. `Person`: `person-pages.md`.
- **A page that is not marked** is edited in the sentence concerned, never replaced whole. The change is proposed, as on a page marked `Person`, when something shows that it is a person's: they call it theirs, or it is in a wiki (an older one says nothing by it: `older-workspaces.md`).
- **An old last line `Written by: Agent`** still counts, and no new page takes one; `older-workspaces.md` says when it leaves the text.

## Agents and tools

An entity that has an agent, a tool or skills has a page « Agents and tools » in its wiki: what exists, what it is for, and where it is found. The detail stays in the agent's repository; the page links to it. What belongs to a repository and is not there yet waits on the main wiki's « To move to a repository ».

## Verification

A fetch gives the page's `verification`. After an edit, say in the reply whether the page is still verified. Mark a page verified (`notion-update-page`, command `update_verification`) only when a person says it is right as it stands: Notion records whoever verifies as the page's owner, so an agent's verification would sign for a person.

## Retiring a page

A page that is stale, wrong or no longer belongs where it is, is retired, never deleted, one marked `Written by: Person` only when the person asks. Its Status property goes to Archived; its text and title stay. The update's success confirms it, since a fetch of a page under a wiki root shows no properties. A Timeline / Evidence row on the entity it documents (the catch-all row for a page about the company as a whole) records it, Action Fact, with its source. Notion's native Archive is a person's act or the workspace's script; the Trash is never used. The last message names the page with its link and says it was not deleted.

## A page found out of date while answering

With nothing to ingest, the answer names it, with both links, and offers to correct it. It is corrected once the person asks, after reading it whole; one marked `Written by: Person` is proposed to at once.
