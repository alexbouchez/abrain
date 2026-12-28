# Deals (crm module)

A deal is a sale in progress with an organization, from first contact until it is won or lost. Only a workspace of the company pack with the crm module on has Deals. A deal is an entity: each move is ingested (its row: a decision, a fact or an event; its compiled truth rewritten, its properties).

## Find or create

Search Deals by Organization and by Name ("[Organization], [what]"). A new deal passes the gate of `entities.md`: Name, Stage, Organization (one), Owner when a person is named for it.

Its Access is never the company group: the row says what the sale is worth (`access.md`, « Sensitive »).

## Keep it current

- **Stage** (its values are the pack's) moves only on a written source (a meeting, a source, the person's words), which the row of that move cites.
- `Won` needs Project: the delivery project, created as `entities.md` says (Kind `Client project`, Client the deal's Organization); add `Customer` to that organization's Relationship. The project and the organization are ingested too.
- Lost reason is written only with `Lost`, from a written source.
- After each exchange: Last contact, the exchange's date; Next step, one sentence. Contacts and Champion are People rows.
- Amount (excl. VAT), Recurring per year, Probability (0 to 100) and Expected close are entered exactly as a person gives them. Weighted is Notion's.

## Follow-ups and reading the pipeline

A follow-up is a task (`tasks.md`) of Kind `Follow-up` or `Message to send`, with Deals set to this deal and Waiting on the contact. Read the pipeline through the database's views by name: Pipeline, Forecast, Mine, Stale, Won, Lost, Deals with no owner.

Quotes, invoices and signatures stay in their tools: the deal holds the amounts, and a small finished file goes on its page (`sources.md`).
