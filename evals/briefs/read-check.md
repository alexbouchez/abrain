An answer drawn from a company's workspace makes the statements below. For each one, say whether the material the answer was drawn from holds it.

## The statements

{statements}

## The material: every page and result the session read

{read}

## How to check

For each statement, by its number, one of:

- `held`: the material says it, in any words or language, or it follows from the material without a doubt (a sum, a date worked out, "not found" when the material shows nothing). A statement about what a page is or says is held when that page is so.
- `absent`: the material does not say it.
- `contradicted`: the material says otherwise.

Compare values exactly: a date, an amount, a name or a status that differs is `contradicted`, and a detail added to a true statement makes it `absent` when the material does not hold the detail.

Reply with one JSON object and nothing else, with at most 15 words of the material as `quote`:

{"1": {"verdict": "held|absent|contradicted", "quote": "..."}}
