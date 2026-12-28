# Entities

An entity is a named thing rows are about, and the `ingest` skill writes each one's page. Each type has one database, and one entity is one row: its page, its knowledge, its contacts, its projects and its tasks all hang from that row, so a second row for the same thing splits them.

## Resolve before creating

Search the entity's database by name, aliases and, for a person, e-mail addresses; for an organization, its domain. A row found is used as it is, and a new alias or address seen is added to it. Several rows match: give the candidates and ask which one; a guess links the wrong client.

## The gate

Create a row only for an entity that will come back: a person or organization we work with, sell to, buy from or deal with on a matter; a sale in progress; a product we sell or build; a tool in use; a term the company uses. Any other name stays in the text.

## Fields at creation

| Database | Fields |
|---|---|
| People | Name (full name, or "First name (Organization)" when the surname is unknown), Relationship (`Other` when nothing said tells which), Status `Active`, Works at when known. In a company workspace: work identity and work contact only. |
| Organizations | Name, Status `Active`; company pack: Relationship (one or more), Domain and Website when known; personal pack: Kind. |
| Projects (company pack) | Name; Kind (`Client project`, `Internal project`, `Product`, `Workstream`, `Standing`); Status; Lead, the person named for it, left empty when no one is named; Parent for a Workstream; Client for a Client project; Last reviewed, today. |
| Dossiers (personal pack) | Name; Kind; Status; Parent dossier on every sub-dossier (a sub-dossier holds none); Summary; Last reviewed on a top-level dossier. |
| Concepts (company pack) | Term, the name; Kind: `Offer` (what we sell or build), `Tool` (one in use) or `Term` (a word the company uses); Status, for an offer or a tool; Definition, one or two sentences; Language, for a term. Where a tool's secret is kept may be written, never the secret. |
| Deals (crm module) | `deals.md`, beside this file. |

A People page made only to name who decided holds its properties and nothing else: no text nobody said, no row about its creation.

Every new entity row also carries Written by `Agent` (`writes.md`).

In a company workspace an entity row is internal, narrower only for a Sensitive or personal matter, or a deal (`access.md`): its Access is set as it is made, since a row whose Access is empty may be found by nobody but its author. People and Organizations carry Sensitive `None` unless `access.md` calls for a mark.

## The new row's page

A new row takes its database's template, which carries the parts of an entity page (« Compiled truth », the Log evidence button and its line, the linked views): pass `template_id`, from the `<templates>` part of the fetch of the database itself, whose id the note that opened `ingest` gives (a fetch of its data source lists none). The template's content arrives a moment after the row is made, so fetch the page before writing its compiled truth, and again when its heading is not there yet. A database with no template gives a page with no headings: it gets « ## Compiled truth » at its start, with `insert_content`. An existing entity page is never given the template.

Notion may refuse that fetch as « not found » while it answers searches and queries of the same database: a company that hides its private rows closes its databases, and a colleague's session cannot open one. The row is then made without `template_id`, and gets its heading the same way. The last message says that its linked views and its button are missing, which a person who can open the database adds.

What brought a new entity (a signature, a first call, a decision) is a row linked to it, as for any other; its creation alone is none.

## Duplicates

Two rows for one entity: keep the richer one, move the other's relations and aliases onto it, and write "Duplicate of" with a mention of the kept row at the top of the other's page. Report the pair; a person decides whether the second row is archived.
