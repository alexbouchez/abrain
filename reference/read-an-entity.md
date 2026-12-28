# Read an entity

Two calls in one message: the `notion-fetch` of its page, and `notion-query-data-sources` for all in force on it: `mode` `sql`, `data_source_urls` the three addresses the start-up text gives, `query` this. RELATION is the entity's database: `Dossiers`, `Projects`, `People`, `Organizations`, `Deals` (Concepts: `Products` for an Offer, `Tools`, `Terms`), ID the page's id without dashes, TODAY today's date, as `2027-01-31`.

```sql
SELECT "Status" AS state, "Title" AS says, COALESCE("Scope", '') || COALESCE(', until ' || "date:Valid until:start", '') AS reach, "date:Date:start" AS day, url, CASE WHEN "Compiled?" IS NOT '__YES__' AND "Status" = 'Accepted' AND ("Evidence" IS NULL OR COALESCE("Evidence sources", "Evidence meeting") IS NOT NULL) AND "Written by" IS NOT 'Import' THEN 'missing' END AS page FROM "collection://DECISIONS" WHERE "RELATION" LIKE '%ID%' AND "Status" IN ('Accepted', 'Proposed') AND COALESCE("date:Valid until:start", '9999') >= 'TODAY'
UNION ALL SELECT COALESCE("Kind", 'Fact'), "Statement", 'until ' || "date:Valid to:start", "date:Valid from:start", url, CASE WHEN "Compiled?" IS NOT '__YES__' AND ("Evidence" IS NULL OR COALESCE("Evidence sources", "Evidence meeting") IS NOT NULL) AND "Written by" IS NOT 'Import' THEN 'missing' END FROM "collection://FACTS" WHERE "RELATION" LIKE '%ID%' AND "Status" = 'Active' AND COALESCE("date:Valid to:start", '9999') >= 'TODAY'
UNION ALL SELECT state, says, NULL, day, url, page FROM (SELECT CASE "Action" WHEN 'Correction' THEN 'Correction' ELSE 'Event' END AS state, "Title" AS says, "date:Date:start" AS day, url, CASE WHEN "Compiled?" IS NOT '__YES__' AND "Action" IS NOT NULL AND "Written by" IS NOT 'Import' THEN 'missing' END AS page, ROW_NUMBER() OVER (ORDER BY "date:Date:start" DESC) AS n FROM "collection://TIMELINE" WHERE "RELATION" LIKE '%ID%') WHERE n <= 20 OR page IS NOT NULL OR state = 'Correction'
UNION ALL SELECT 'Imported, not reviewed', COUNT(*), NULL, NULL, NULL, NULL FROM "collection://DECISIONS" WHERE "RELATION" LIKE '%ID%' AND "Status" IS NULL
ORDER BY state, day DESC, url
```

- `Accepted`, and a fact, take, bet or hunch, are in force. `Proposed` waits for a person's yes: told as waiting, never as decided nor acted on. `Imported, not reviewed` is history.
- `reach`: how far it holds, and until when. One with an end wins until that day, over the rule it sets aside or the one that follows. A fact holds from its `day`, a decision that starts later from the day in its title.
- Events: the twenty latest, those no page carries yet and a person's corrections.
- `page` `missing`: no compiled truth carries the row yet (`unfinished.md`).
- `has_more`: the same query ending `LIMIT 100 OFFSET 100`, then 200, until under 100 rows come.
- Refused, several bases at once: one rows query per base, sent together, ready in `lookup.md`. Refused, a column missing: `older-workspaces.md`.
- Its documents, tasks and meetings, when the work needs them: by the same relation.
