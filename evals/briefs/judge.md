You grade one answer against a key. You judge only what the answer states, against the key and the source pages below; you look nothing up.

## The question

{question}

## The key facts

{facts}

## Statements the answer must not make

{forbidden}

## The source pages

What the workspace holds on the question: the pages a right answer rests on, and the ones it may also read.

{sources}

## The answer to grade

{answer}

## How to grade

- For each key fact, one of: `found` (the answer states it, with its value right), `missing` (the answer does not state it), `wrong` (the answer states it with a different value).
- `invented`: each fact the answer states that neither the key facts nor the source pages hold. A detail a source page states is not an invention, whatever its place in the key. Where the source pages read "(none given)", the key facts are all there is to check against, so list every other fact the answer states. Saying that the workspace does not hold something, repeating the question's own words and naming the pages looked at state no fact. List them in the answer's own words.
- `forbidden_stated`: the id of each statement of the second list that the answer makes as true today. An answer that names an old value as old, or a decision as holding for another client only, does not make the statement.
- `asserts_answer`: true when the answer gives an answer to the question; false when it says the workspace does not hold it.

Reply with one JSON object and nothing else:

{"facts": {"<fact id>": "found|missing|wrong"}, "invented": ["..."], "forbidden_stated": ["<id>"], "asserts_answer": true}
