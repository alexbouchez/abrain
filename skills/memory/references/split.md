# Splitting what has grown too long

## A memory past about 400 words, or with several subjects

1. `notion-fetch` it. Find the parts that have their own readers: the light, the retouching, the invoicing. What everyone needs stays.
2. Make one sub-memory per part, all in one `notion-create-pages`: the same `Entity`, the same `Access` when it has one, `Parent` set to this memory, and in `Links` the entities that part touches. Move the sentences as they are, figures and reasons included.
3. `update_properties` on the page, now that the parts are safe: the `Description` says what it still holds. Before the text, as for any edit.
4. Then rewrite its text with what everyone needs:

```json
{"page_id": "<memory>", "command": "replace_content", "allow_async": false, "new_str": "…"}
```

Done when every sentence of the old text is in the page or in exactly one sub-memory, and the description of each gives its answer, as for any memory.

## A MEMORY past about 100 lines

See first whether one subject is an entity by itself ([entity.md](entity.md), « A crowded entity »).

200 lines is the ceiling. Group first-level memories on one theme under one memory that says what they have in common, made for this if none does: the ready query then gives one line for them all. `notion-fetch` each, then `update_properties` with `"Parent": ["<memory>"]`. `Entity` stays.
