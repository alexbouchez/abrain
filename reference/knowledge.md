# Knowledge: the wikis

An entity page holds where the entity stands, its compiled truth under 2,048 bytes; what lasts and needs more room (how a thing is done, what is signed, who does what) is a page of a wiki. A wiki page says what is true today, cites the evidence for what can change, carries how firmly it is held, and links the entities it documents.

## The wikis

| Wiki | What it holds | Who reads it |
|---|---|---|
| the main wiki | Company pack: the company wiki (`company-wiki.md`): internal procedures, what overflows a compiled truth and is not client documentation, the « Brand Kit » page, « To move to a repository ». Personal pack: the person's own wiki, one root per dossier, client work under its « Delivery & Clients » root | every member of the workspace |
| Delivery & Clients (company pack) | business playbooks; one root per client and per project, with its documentation; internal projects without a client | the members of its teamspace |
| Direction, HR & Legal (company pack) | legal, HR, board and finance pages, and the knowledge of Sensitive matters | its private teamspace only |
| the Brain manual | how the brain works: « Where to file what », the bootstrap page (each base, its id, its role), the verification charter, the access rules | everyone; written by its admins only, never by a session |

The start-up text gives each wiki's data source and the Brain manual's bootstrap page; the note that opened `ingest` gives the wikis' pages. A wiki neither names is not written in this session: the reply says so and names `/abrain:doctor`, which lists what the binding lacks.

## Certain only

A wiki page holds what a person said, a signed or sent document shows, or a meeting decided. A guess, an inference, a raw note or an impression stays out; a fact still to confirm waits until it is confirmed, or enters as To verify (below).

## The place

One question: of which entities is this true? Of one project: that project's root (Delivery & Clients in a company workspace, the dossier's root in the main wiki in a personal one). Of a client as a whole: the client's root. Of every client, or of how the company works: Business playbooks or the main wiki. A Sensitive matter, or one fewer people may read than the wiki's readers: Direction, HR & Legal. An information is written once, at the lowest place where it is true for everything beneath.

A page in a shared wiki is read by everyone who reads that wiki, whatever the Access of the entity it documents, and the guard cannot see a page's sharing: this is the writer's check, never a refusal. A private or Sensitive matter goes to Direction, HR & Legal, never to a shared wiki; a page that must be narrower than its wiki is restricted by a person in the app first (the connector cannot restrict a page).

## Find the page

One topic has one page.

1. A client's or a project's page: its root is the row of the wiki's data source (its id is in the start-up text) whose Organization or Project relation (Dossier in a personal workspace) holds the entity page, found by a rows query of the wiki's data source filtered on that relation, `relation_contains` with the entity page's address as its fetch gave it (the relation's name as a fetch of the data source gives it); then fetch the root, which lists the pages below it. The relation is one-way, so the entity page's fetch does not list its wiki pages, and its « Wiki pages » view shows them in the app only. Any other topic: `notion-search` with `page_url` set to the wiki's page. A search that returns nothing is no proof that a page is missing: the rows query decides. The page that covers the topic is fetched.
2. No page covers it: create one. A root, a row of the wiki itself, is created by the wiki's data source (its id is in the start-up text), then given its title and its properties, Written by `Agent` going in the create already: a wiki's property names, its title's among them, follow the workspace's language, so they are read by type from a fetch of the data source. A page below a root is created under the page it details (`page_id`), a page of that wiki this session has fetched; it comes with every wiki property empty, so its Status, its Confidence and Written by `Agent` are set by one `update_properties` right after.

## The properties

Properties do not inherit inside a wiki: each page carries its own.

- **Status: Active, Draft or Archived.** A new page is Active; a retired page is Archived (`ingest`, « Retiring a page »).
- **Confidence: Confirmed, Reported or To verify**: how firmly the page is held, beside Notion's verification. Confirmed only for a signed document or the person's own words; Reported for what someone reported (a meeting's account, a mail); To verify for what is still to check.
- **Relations: only a root carries Organization, Project or Concept** (Delivery & Clients; Dossier in the personal main wiki), the entities it documents, so that their « Wiki pages » view finds it; the pages below a root carry no relation of their own. Delivery & Clients' Decisions links the decisions a page rests on.
- AI summary is Notion's autofill: a session does not write it.

## Write for a person who was not there

A page states how things are today: how a thing is done, what is signed, who does what, in prose, numbered steps, or a table where one helps. It holds no dated entries: what happened is the entity's timeline (Timeline / Evidence), and when a fact changes the sentence is rewritten to say what is true now, as a compiled truth is. A value that can change (a price, a date, a window) is a row of Facts & Beliefs or Decisions: the page cites that row rather than restating its figure, or restates it with that row in its `Sources`.

- Change the smallest part that makes the page right (`update_content`): the sentence the change concerns, rewritten, or one sentence added where its topic sits. Every other sentence stays word for word.
- On a page marked `Written by: Person`, that change is proposed as a suggested edit, never made (`person-pages.md`).
- Mention people, entities and other pages where they are named.

## Sources

The last section, titled `Sources`, lists each row the page rests on (Meetings, Sources, Timeline / Evidence, Decisions or Facts & Beliefs), as a Notion mention or an address; add the row behind this change. A person's memory is never listed: it is context, not evidence. The guard refuses a new page, and a rewrite of one, without this section; a page that only lists the pages beneath it writes there "None: this page lists the pages beneath it." Nothing follows it.

## Who wrote it

A wiki page says it in its property Written by, never in its text.

- **A page this session makes**: `Agent`, with its Status and Confidence, in the `update_properties` right after the create, or in the create when the parent is the wiki's data source.
- **A page it did not make**, before the first edit: its fetch does not show the property, a query of the wiki does. `notion-query-data-sources`, `"mode": "rows"` (SQL is refused on a wiki), `data_source_url` the wiki's, `filter_properties` `["Written by"]`, filtered on the title; a note after the fetch, or the guard's refusal, gives the whole call. A row without the column is empty. `Person`: `person-pages.md`.
- **An old last line `Written by: Agent`** leaves the text when the person asks for it, page by page: the property set to `Agent` first (`update_properties`), then the line removed (`update_content`). A line `Written by: Person` stays: the last message says that the person can set the property and delete the line.
- **A workspace whose binding names a pack before 3.0.11 (company) or 3.0.12 (personal)** has no such property on its wikis: there a page ends with the line `Written by: Agent`, under its `Sources`, and an edit leaves that line as it is.

## Agents and tools

An entity that has an agent, a tool or skills has a page « Agents and tools » in its wiki: what exists, what it is for, and where it is found. The detail stays in the agent's repository; the page links to it. What belongs to a repository and is not there yet waits on the main wiki's « To move to a repository ».

## Verification

A fetch gives the page's `verification`. After an edit, say in the reply whether the page is still verified. Mark a page verified (`notion-update-page`, command `update_verification`) only when a person says it is right as it stands: Notion records whoever verifies as the page's owner, so an agent's verification would sign for a person.

## Retiring a page

As `ingest`'s « Retiring a page », a page marked `Written by: Person` only when the person asks: its Status goes to Archived, a Timeline / Evidence row on the entity it documents records it, and the page is never deleted. The update's success confirms the Status: a hosted fetch of a page below a wiki root shows none of its wiki properties, so a fetch that lists none proves nothing missing, and the page's text stays as it was.

## Older pages

An entity page made before v3 may hold its old knowledge pages nested under it until they move into a wiki: such a page is edited where it is, held to its `Sources` section the same way, and the leftover « ② Knowledge » and « ④ History » headings of an older entity page stay as they are: nothing is written under them.
