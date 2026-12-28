"""The brain-first lookup table, reference/lookup.md: GBrain's "which call for which lookup" mapped
to the Notion tools and the v3 places. Information, never a restraint: statements of fact, no order, no sequence."""

import json
import re
import sqlite3
import sys
import unittest
from pathlib import Path

from fixtures import PACKS, checks  # noqa: F401  (puts lib/ on the path)
import workspace  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "servers"))
import notion_search  # noqa: E402

LOOKUP = ROOT / "reference" / "lookup.md"
RECIPE = ROOT / "reference" / "read-an-entity.md"


class TestTheLookupTable(unittest.TestCase):
    def setUp(self):
        self.text = LOOKUP.read_text(encoding="utf-8")

    def test_it_exists_under_its_size_and_cites_gbrains_table(self):
        self.assertLess(len(self.text.split("## What is in force, base by base")[0]), 7100)            # nothing of it loads at start-up
        sources = (ROOT / "docs" / "gbrain.md").read_text(encoding="utf-8")
        self.assertIn("Which gbrain call for which lookup", sources)
        self.assertIn("https://github.com/garrytan/gbrain/blob/555ccfb/skills/conventions/brain-first.md?plain=1#L8-L29", sources)

    def test_who_wrote_a_page_is_read_with_it(self):
        for words in ("an AI's claim, checked against the source it cites, no proof of itself", "`Person`: a person marked it theirs; it is their word",
                      "in use before abrain 0.7.0, an older `Written by`, or none, and an older `Active` read as `older-workspaces.md` says", "Empty: nobody said", "not rewritten or contradicted silently"):
            self.assertIn(words, self.text)
        older = LOOKUP.with_name("older-workspaces.md").read_text(encoding="utf-8")
        for words in ("a row from before the workspace's update to it reads as `Agent` until a person corrects or confirms it", "An SQL query's `createdTime` dates the row; "
                      "nothing records the day of the update", "from before abrain 0.6.0: nobody may have agreed to it"):
            self.assertIn(words, older)

    def test_a_replaced_row_is_followed_to_the_one_that_replaced_it(self):
        """`Supersedes` is on the new row and names the old one; the old one shows its successor in `Superseded by`."""
        line = next(l for l in self.text.splitlines() if l.startswith("- **Facts & Beliefs.**"))
        self.assertIn("a superseded row shows the one that replaced it in `Superseded by`", line)
        for pack in ("company", "personal"):
            dbs = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)["databases"]
            for name in ("Decisions", "Facts & Beliefs"):
                self.assertEqual(dbs[name]["properties"]["Supersedes"]["inverse"], "Superseded by")

    def test_a_proposed_decision_is_read_as_waiting(self):
        row = next(l for l in self.text.splitlines() if l.startswith("| Its decisions"))
        self.assertIn("told as waiting, not as decided", row)

    def test_every_tool_it_names_exists(self):
        """The plugin's search server's two tools, or a tool of Notion's hosted server (HOSTED_TOOLS)."""
        named = set(re.findall(r"`(notion-[a-z-]+)`", self.text))
        known = {t["name"] for t in notion_search.TOOLS} | set(checks.HOSTED_TOOLS)
        self.assertEqual(named - known, set())
        for tool in ("notion-search", "notion-ai-search", "notion-fetch", "notion-query-data-sources", "notion-list-page-backlinks"):
            self.assertIn("`%s`" % tool, self.text)

    def test_the_lookups_it_covers(self):
        for lookup in ("An entity page, by name or alias", "What is true about it now", "Its timeline", "Its decisions",
                       "Its facts and takes", "A wiki page", "What the brain knows about a topic", "Who points to a page", "A plan, a brief"):
            self.assertIn("| %s" % lookup, self.text)

    def test_the_places_and_properties_it_names_are_the_packs(self):
        for pack, extra in (("company", ("Deals", "Concepts")), ("personal", ("Dossiers",))):
            resolved = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)
            dbs = resolved["databases"]
            for name in ("Timeline / Evidence", "Decisions", "Facts & Beliefs", "Documents", "People", "Organizations") + extra:
                with self.subTest(pack=pack, database=name):
                    self.assertIn(name, self.text)
                    self.assertIn(name, dbs)
            for name, props in (("Decisions", ("Status", "Scope", "Imported status", "Valid until")), ("Facts & Beliefs", ("Status", "Kind", "Holder", "Valid from", "Valid to")),
                                ("Documents", ("Status", "Kind", "Sub-documents")), ("Timeline / Evidence", ("Date",)), ("People", ("Aliases",))):
                for prop in props:
                    with self.subTest(pack=pack, database=name, prop=prop):
                        self.assertIn(prop, dbs[name]["properties"])
            for value in ("Proposed", "Accepted", "Superseded", "Rejected"):
                self.assertIn(value, dbs["Decisions"]["properties"]["Status"]["values"])
            for value in ("Fact", "Take", "Bet", "Hunch"):
                self.assertIn(value, dbs["Facts & Beliefs"]["properties"]["Kind"]["values"])
            whole = "The whole company" if pack == "company" else "The whole workspace"
            self.assertEqual(set(dbs["Decisions"]["properties"]["Scope"]["values"]), {"This question", "This entity", whole})
            self.assertIn("`%s`" % whole, self.text)
            for value in ("Draft", "To validate", "Validated", "Sent", "Archived"):
                self.assertIn(value, dbs["Documents"]["properties"]["Status"]["values"])
            self.assertNotIn("Agent Memory", self.text)
            made = sorted(w["name"] for w in resolved["wikis"] if w.get("fate") != "not created")   # a wiki the pack does not create is not named
            self.assertEqual(sorted(w["name"] for w in resolved["wikis"] if w["name"] in self.text), made)
        company = workspace.resolved_pack("company", workspace.default_modules("company", PACKS), PACKS)["databases"]
        for relation in ("Products", "Tools", "Terms"):                      # a Concepts row, reached from the back office
            self.assertEqual(company["Decisions"]["properties"][relation]["to"], "Concepts")
        self.assertEqual(company["Concepts"]["title"], "Term")

    def test_statements_of_fact_with_no_order(self):
        """How to find one's way efficiently is information; no order and no mandatory sequence."""
        for word in (r"\bmust\b", r"\balways\b", r"\bnever\b", r"\bMANDATORY\b", r"(?<!brain-)(?<!newest )\bfirst\b", r"\bthen ask\b", r"\bdo not\b", r"\bshould\b"):
            self.assertIsNone(re.search(word, self.text, re.IGNORECASE), word)

    def test_a_query_that_cannot_work_is_told_from_an_allowance_used_up(self):
        """Notion's page on the tool gives the second kind (https://developers.notion.com/guides/mcp/tools-databases-reference)."""
        row = next(l for l in self.text.splitlines() if l.startswith("- **A refused query.**"))
        never, allowance = row.split("`usage_limit_reached`")
        for words in ("SQL on a wiki", "a rows `filter` that is not a group", "a column the database does not have"):
            self.assertIn(words, never)
        for words in ("not about the query", "The error says when the allowance resets", "view mode has none"):
            self.assertIn(words, allowance)
        self.assertIn("`filter_properties`", next(l for l in self.text.splitlines() if l.startswith("- **Every row of a kind.**")))

    def test_sql_mode_is_not_offered_on_a_wiki(self):
        """Notion answers « SQL queries are not supported for wiki databases »."""
        for line in self.text.splitlines():
            if "SQL mode" in line:
                self.assertIn("not on a wiki: rows mode there", line)


def _columns(spec, name):
    """The SQL columns of a property, as Notion's tool gives them: a date in three, a checkbox as '__YES__' or '__NO__' text."""
    return ["date:%s:%s" % (name, part) for part in ("start", "end", "is_datetime")] if spec["type"] == "date" else [name]


class TestTheOneRead(unittest.TestCase):
    """``reference/read-an-entity.md``: the query runs here on SQLite tables with the packs' own columns, as Notion's SQL mode names
    them (tried on Notion too, on a scratch workspace, 27-12-2026). Invented rows."""

    PAGE, OTHER = "a" * 32, "b" * 32
    BASES = {"DECISIONS": "Decisions", "FACTS": "Facts & Beliefs", "TIMELINE": "Timeline / Evidence"}

    def setUp(self):
        self.text = RECIPE.read_text(encoding="utf-8")
        self.query = re.search(r"```sql\n(.*?)```", self.text, re.DOTALL).group(1)

    def tables(self, pack):
        base = sqlite3.connect(":memory:")
        dbs = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)["databases"]
        for name in self.BASES.values():
            columns = ["url"] + [c for prop, spec in dbs[name]["properties"].items() for c in _columns(spec, prop)]
            base.execute('CREATE TABLE "%s" (%s)' % (name, ", ".join('"%s" TEXT' % c for c in columns)))
        return base

    def row(self, base, table, relation, title, page=None, **more):
        values = dict({"url": "https://app.notion.com/p/" + title.replace(" ", "-"), {"Facts & Beliefs": "Statement"}.get(table, "Title"): title,
                       relation: json.dumps(["https://app.notion.com/p/" + (page or self.PAGE)]), "Written by": "Agent"}, **more)
        base.execute('INSERT INTO "%s" (%s) VALUES (%s)' % (table, ", ".join('"%s"' % k for k in values), ", ".join("?" * len(values))), list(values.values()))

    def read(self, base, relation, today="2026-12-27"):
        self.assertIn('"RELATION" LIKE', self.query)
        query = self.query.replace("ID", self.PAGE).replace("TODAY", today).replace('"RELATION"', '"%s"' % relation)
        for word, name in self.BASES.items():
            query = query.replace("collection://%s" % word, name)
        return base.execute(query).fetchall()

    def relations(self):
        """(pack, relation) of each entity database of each pack, by the pack's own relations: the text names every one."""
        found = []
        for pack in PACKS:
            dbs = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)["databases"]
            names = {base: {n for n in dbs[base]["linked"] if dbs[base]["properties"][n]["active"]} for base in self.BASES.values()}
            self.assertEqual(len({frozenset(n) for n in names.values()}), 1)  # one name serves the three bases
            found += [(pack, name) for name in sorted(names["Decisions"])]
        self.assertTrue({("personal", "Dossiers"), ("company", "Projects"), ("company", "Terms")} <= set(found))
        return found

    def test_what_is_in_force_what_waits_and_what_the_page_misses(self):
        for pack, relation in self.relations():
            with self.subTest(pack=pack, relation=relation):
                base = self.tables(pack)
                put = lambda *a, **k: self.row(base, a[0], relation, *a[1:], **k)  # noqa: E731,B023
                put("Decisions", "In force", Status="Accepted", Scope="This entity", **{"Compiled?": "__YES__"})
                put("Decisions", "Cut short", Status="Accepted", **{"Compiled?": "__NO__"})
                put("Decisions", "Followed by its event", Status="Accepted", Evidence='["x"]', **{"Compiled?": "__NO__"})  # as before 0.7.0
                put("Decisions", "Rests on a vote", Status="Accepted", Evidence='["x"]', **{"Compiled?": "__NO__", "Evidence meeting": '["y"]'})
                put("Decisions", "Rests on an incident", Status="Accepted", Evidence='["x"]', **{"Compiled?": "__NO__", "Evidence sources": '["y"]'})
                put("Facts & Beliefs", "A cost after the incident", Status="Active", Evidence='["x"]', **{"Compiled?": "__NO__", "Evidence sources": '["y"]'})
                put("Decisions", "Until friday", Status="Accepted", **{"Compiled?": "__YES__", "date:Valid until:start": "2026-12-27"})
                put("Decisions", "By hand", Status="Accepted", **{"Written by": None})
                put("Decisions", "Over", Status="Accepted", **{"date:Valid until:start": "2026-12-26"})
                put("Decisions", "Waits", Status="Proposed", **{"Compiled?": "__NO__"})
                put("Decisions", "Replaced", Status="Superseded")
                put("Decisions", "Refused", Status="Rejected")
                put("Decisions", "Of the earlier system", **{"Written by": "Import"})
                put("Decisions", "Another entity", self.OTHER, Status="Accepted")
                put("Facts & Beliefs", "A price", Status="Active", Kind="Fact", **{"Compiled?": "__YES__"})
                put("Facts & Beliefs", "A bet", Status="Active", Kind="Bet", **{"Compiled?": "__NO__"})
                put("Facts & Beliefs", "An old price", Status="Superseded", Kind="Fact")
                for day in range(1, 26):
                    put("Timeline / Evidence", "Event %02d" % day, **{"date:Date:start": "2026-11-%02d" % day, "Compiled?": "__NO__" if day > 21 else "__YES__",
                        "Action": {24: None, 23: "Correction"}.get(day, "Fact"), "Written by": "Import" if day == 22 else "Agent"})
                rows = self.read(base, relation)
                by_title = {r[1]: (r[0], r[5]) for r in rows}
                self.assertEqual({t: v for t, v in by_title.items() if not str(t).startswith("Event") and isinstance(t, str)}, {
                    "In force": ("Accepted", None), "Cut short": ("Accepted", "missing"), "Followed by its event": ("Accepted", None), "Rests on a vote": ("Accepted", "missing"),
                    "Rests on an incident": ("Accepted", "missing"), "A cost after the incident": ("Fact", "missing"),
                    "Until friday": ("Accepted", None), "By hand": ("Accepted", "missing"), "Waits": ("Proposed", None), "A price": ("Fact", None), "A bet": ("Bet", "missing")})
                events = [r for r in rows if r[0] in ("Event", "Correction")]
                self.assertEqual([r[1] for r in events if r[0] == "Correction"], ["Event 23"])
                self.assertEqual(sorted(r[1] for r in events), ["Event %02d" % d for d in range(6, 26)])  # the latest twenty
                events.sort(key=lambda r: r[1], reverse=True)
                self.assertEqual([r[5] for r in events], ["missing", None, "missing"] + [None] * 17)  # one older than Compiled?, one imported
                self.assertIn(("Imported, not reviewed", 1, None, None, None, None), rows)
                self.assertTrue(all(r[4] for r in rows if r[0] != "Imported, not reviewed"))  # each with its address
                self.assertEqual([r[3] for r in rows if r[0] == "Event"], sorted((r[3] for r in rows if r[0] == "Event"), reverse=True))
                self.assertEqual(next(r[2] for r in rows if r[1] == "In force"), "This entity")

    def test_a_long_answer_is_read_by_pages_that_leave_no_row_out(self):
        """Notion stops an answer at 100 rows; the next pages are cut from the same order, so the query fixes one (28-12-2026)."""
        for pack, relation in (("company", "Projects"), ("personal", "Dossiers")):
            with self.subTest(pack):
                base = self.tables(pack)
                for number in range(230):
                    self.row(base, "Decisions", relation, "Rule %03d" % number, Status="Accepted", **{"date:Date:start": "2026-11-%02d" % (number % 9 + 1)})
                whole, pages, query = self.read(base, relation), [], self.query
                for start in (0, 100, 200):
                    self.query = query.rstrip() + "\nLIMIT 100 OFFSET %d" % start
                    pages += self.read(base, relation)
                self.query = query
                self.assertEqual(pages, whole)
                self.assertEqual(len({r[4] for r in pages}), 231)

    def test_a_choice_with_an_end_suspends_the_rule_and_says_until_when(self):
        """The rule stays Accepted under the exception: both come back until the end, which is said, and the rule alone after it."""
        for pack, relation in (("company", "Projects"), ("personal", "Dossiers")):
            with self.subTest(pack):
                base = self.tables(pack)
                self.row(base, "Decisions", relation, "We answer within one day", Status="Accepted", Scope="This entity")
                self.row(base, "Decisions", relation, "We answer within two hours", Status="Accepted", Scope="This entity", **{"date:Valid until:start": "2027-01-15"})
                said = lambda day: {r[1]: r[2] for r in self.read(base, relation, day) if r[0] == "Accepted"}  # noqa: E731,B023
                self.assertEqual(said("2027-01-14"), {"We answer within one day": "This entity", "We answer within two hours": "This entity, until 2027-01-15"})
                self.assertEqual(said("2027-01-16"), {"We answer within one day": "This entity"})
        for words in ("`reach`: how far it holds, and until when", "One with an end wins until that day, over the rule it sets aside or the one that follows"):
            self.assertIn(words, " ".join(self.text.split()))

    def test_a_value_that_starts_later_and_the_one_it_replaces_say_which_holds(self):
        """Both stand until the day, the old one with its end; after it the new one alone. No one has to retire the old row that morning."""
        for pack, relation in (("company", "Projects"), ("personal", "Dossiers")):
            with self.subTest(pack):
                base = self.tables(pack)
                self.row(base, "Decisions", relation, "The day rate is 640 EUR", Status="Accepted", Scope="This entity", **{"date:Valid until:start": "2026-12-31"})
                self.row(base, "Decisions", relation, "From 1 January 2027 the day rate is 700 EUR", Status="Accepted", Scope="This entity", **{"date:Date:start": "2026-12-28"})
                self.row(base, "Facts & Beliefs", relation, "Hosting is 45 EUR", Status="Active", Kind="Fact", **{"date:Valid from:start": "2024-01-01", "date:Valid to:start": "2026-12-31"})
                self.row(base, "Facts & Beliefs", relation, "Hosting is 52 EUR", Status="Active", Kind="Fact", **{"date:Valid from:start": "2027-01-01"})
                said = lambda day: {r[1]: (r[2], r[3]) for r in self.read(base, relation, day) if r[4]}  # noqa: E731,B023
                self.assertEqual(said("2026-12-31"), {
                    "The day rate is 640 EUR": ("This entity, until 2026-12-31", None), "From 1 January 2027 the day rate is 700 EUR": ("This entity", "2026-12-28"),
                    "Hosting is 45 EUR": ("until 2026-12-31", "2024-01-01"), "Hosting is 52 EUR": (None, "2027-01-01")})
                self.assertEqual(sorted(said("2027-01-01")), ["From 1 January 2027 the day rate is 700 EUR", "Hosting is 52 EUR"])
        self.assertIn("A fact holds from its `day`", " ".join(self.text.split()))
        by_base = json.loads(re.search(r"```json\n(.*?)```", LOOKUP.read_text(encoding="utf-8").split("## What is in force, base by base")[1], re.DOTALL).group(1))
        facts = next(q for q in by_base if q["data_source_url"].endswith("[Facts & Beliefs]"))
        self.assertIn("Valid to", facts["filter_properties"])
        ends = next(f for f in facts["filter"]["filters"] if f.get("operator") == "or")["filters"]
        self.assertEqual([(f["property"], f["operator"]) for f in ends], [("Valid to", "is_empty"), ("Valid to", "date_is_on_or_after")])

    def test_an_old_event_left_open_and_an_old_correction_come_back(self):
        """An unticked event of August and a person's correction, under twenty-one later events."""
        for pack, relation in (("company", "Projects"), ("personal", "Dossiers")):
            with self.subTest(pack):
                base = self.tables(pack)
                put = lambda title, day, **k: self.row(base, "Timeline / Evidence", relation, title, **dict({"date:Date:start": day, "Compiled?": "__YES__", "Action": "Fact"}, **k))  # noqa: E731,B023
                put("Left open", "2026-08-03", **{"Compiled?": "__NO__"})
                put("Corrected by hand", "2026-08-04", Action="Correction")
                put("Imported", "2026-08-05", **{"Compiled?": "__NO__", "Written by": "Import"})
                for day in range(1, 22):
                    put("Event %02d" % day, "2026-11-%02d" % day)
                rows = [(r[0], r[1], r[5]) for r in self.read(base, relation) if r[0] in ("Event", "Correction")]
                self.assertEqual(sorted(rows), sorted([("Event", "Left open", "missing"), ("Correction", "Corrected by hand", None)]
                                                      + [("Event", "Event %02d" % d, None) for d in range(2, 22)]))  # beside the latest twenty, never in their place

    def test_the_same_rows_by_one_query_per_base(self):
        """The other shape, for a plan that refuses a query over several bases: the three queries of lookup.md, on the stand-in and
        against the tool's recorded input schema."""
        import fake_notion_mcp as fake
        block = LOOKUP.read_text(encoding="utf-8").split("## What is in force, base by base", 1)[1]
        block = re.search(r"```json\n(.*?)```", block, re.DOTALL).group(1)
        notion = fake.Notion({})
        parent = json.loads(notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Home"}}]}))["pages"][0]["id"]
        made = {}

        def base(title, schema):
            before = set(notion.schemas)
            notion.call("notion-create-database", {"title": title, "parent": {"type": "page_id", "page_id": parent}, "schema": schema})
            made[title] = next(iter(set(notion.schemas) - before))
        base("Projects", 'CREATE TABLE ("Name" TITLE)')
        about = '"Projects" RELATION(\'%s\')' % made["Projects"]
        base("Decisions", 'CREATE TABLE ("Title" TITLE, "Status" SELECT(\'Accepted\', \'Proposed\', \'Superseded\'), "Valid until" DATE, %s)' % about)
        base("Facts & Beliefs", 'CREATE TABLE ("Statement" TITLE, "Status" SELECT(\'Active\', \'Superseded\'), %s)' % about)
        base("Timeline / Evidence", 'CREATE TABLE ("Title" TITLE, "Date" DATE, "Action" SELECT(\'Fact\', \'Correction\'), "Compiled?" CHECKBOX, '
             '"Written by" SELECT(\'Agent\', \'Import\'), %s)' % about)
        here, other = [self.PAGE], [self.OTHER]
        rows = {"Decisions": [{"Title": "In force", "Status": "Accepted", "Projects": here}, {"Title": "Waits", "Status": "Proposed", "Projects": here},
                              {"Title": "Ends later", "Status": "Accepted", "date:Valid until:start": "2027-01-31", "Projects": here},
                              {"Title": "Over", "Status": "Accepted", "date:Valid until:start": "2026-12-01", "Projects": here},
                              {"Title": "Replaced", "Status": "Superseded", "Projects": here}, {"Title": "Another's", "Status": "Accepted", "Projects": other}],
                "Facts & Beliefs": [{"Statement": "A price", "Status": "Active", "Projects": here}, {"Statement": "An old price", "Status": "Superseded", "Projects": here}],
                "Timeline / Evidence": [dict({"date:Date:start": "2026-08-04", "Action": "Fact", "Written by": "Agent", "Compiled?": "__YES__", "Projects": here}, **r) for r in [
                    {"Title": "Left open", "Compiled?": "__NO__"}, {"Title": "Corrected by hand", "Action": "Correction"}, {"Title": "Another's", "Compiled?": "__NO__", "Projects": other},
                    {"Title": "Imported", "Compiled?": "__NO__", "Written by": "Import"}, {"Title": "Older than the box", "Compiled?": "__NO__", "Action": None}]
                    + [{"Title": "Event %02d" % d, "date:Date:start": "2026-11-%02d" % d} for d in range(1, 26)]]}
        for name, some in rows.items():
            notion.call("notion-create-pages", {"parent": {"type": "data_source_id", "data_source_id": made[name]}, "pages": [{"properties": r} for r in some]})
            block = block.replace("collection://[%s]" % name, "collection://%s" % made[name])
        block = block.replace("[relation]", "Projects").replace("[entity]", "https://app.notion.com/p/" + self.PAGE).replace("[today]", "2026-12-27")
        asked = json.loads(block)
        self.assertIn("Valid until", asked[0]["filter_properties"])  # an exception is not read as a plain decision
        for query in asked:
            self.assertEqual(misfits({"data": query}, TestTheExamplesFitTheTool.SCHEMA), [])
        found = [[r.get("Title") or r.get("Statement") for r in json.loads(notion.call("notion-query-data-sources", {"data": q}))["results"]] for q in asked]
        self.assertEqual([sorted(found[0]), found[1]], [["Ends later", "In force", "Waits"], ["A price"]])
        self.assertEqual(len(found[2]), 20)
        self.assertEqual(sorted(found[3]), ["Corrected by hand", "Left open"])  # whatever their age
        said = " ".join(LOOKUP.read_text(encoding="utf-8").split("## What is in force, base by base", 1)[1].split("```", 1)[0].split())
        self.assertIn("A row no page carries yet (`missing` in the other shape) has `Compiled?` unticked and is not an `Import`; a decision or a fact is left out only "
                      "when its `Evidence` is filled and its `Evidence sources` and `Evidence meeting` are both empty", said)
        self.assertTrue(all({"Evidence", "Evidence sources", "Evidence meeting", "Compiled?", "Written by"} <= set(q["filter_properties"]) for q in asked[:2]))
        for pack in PACKS:  # each property they name is the packs'
            dbs = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)["databases"]
            for query, name in zip(asked, list(self.BASES.values()) + ["Timeline / Evidence"]):
                for prop in query["filter_properties"] + (["Valid until", "Status"] if name == "Decisions" else []):
                    self.assertIn(prop, dbs[name]["properties"])

    def test_the_other_shape_and_the_rest_of_a_long_answer_are_said(self):
        for words in ("one rows query per base, sent together, ready in `lookup.md`", "TODAY today's date",
                      "the same query ending `LIMIT 100 OFFSET 100`, then 200, until under 100 rows come", "told as waiting, never as decided nor acted on", "Refused, a column missing: `older-workspaces.md`"):
            self.assertIn(words, self.text)
        for words in ("Rows mode: 100 rows, no next page", "`ORDER BY createdTime, url LIMIT 100 OFFSET 100`", "a view with `start_cursor`, even a wiki's",
                      "it takes its Business or Enterprise plan with Notion AI"):
            self.assertIn(words, LOOKUP.read_text(encoding="utf-8"))
        self.assertIn("sent without the end (`Valid until`), with NULL for their `page`", (ROOT / "reference" / "older-workspaces.md").read_text(encoding="utf-8"))
        self.assertLess(len(self.text.encode()), 3000)  # read before each piece of work: a small file of its own


def misfits(value, schema, where="data"):
    """What of value the JSON schema refuses, as "place: why"; the keywords the recorded schema uses, no others."""
    if "anyOf" in schema:
        tried = [misfits(value, option, where) for option in schema["anyOf"]]
        return min(tried, key=len) if all(tried) else []
    kinds = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float), "null": type(None)}
    kind = schema.get("type")
    if kind and (not isinstance(value, kinds[kind]) or (kind in ("integer", "number") and isinstance(value, bool))):
        return ["%s: not %s" % (where, kind)]
    out = []
    if "enum" in schema and value not in schema["enum"]:
        out.append("%s: %r is none of %s" % (where, value, schema["enum"]))
    if isinstance(value, dict):
        known = schema.get("properties") or {}
        out += ["%s: %s missing" % (where, key) for key in schema.get("required") or [] if key not in value]
        for key, item in value.items():
            if key in known:
                out += misfits(item, known[key], "%s.%s" % (where, key))
            elif schema.get("additionalProperties") is False:
                out.append("%s: %s unknown" % (where, key))
    if isinstance(value, list):
        if len(value) > schema.get("maxItems", len(value)):
            out.append("%s: too long" % where)
        for at, item in enumerate(value):
            out += misfits(item, schema.get("items") or {}, "%s[%d]" % (where, at))
    if kind == "integer" and not schema.get("minimum", value) <= value <= schema.get("maximum", value):
        out.append("%s: out of bounds" % where)
    return out


class TestTheExamplesFitTheTool(unittest.TestCase):
    """Each JSON example of reference/ is one a session copies into notion-query-data-sources: it fits the input schema the
    hosted server lists (``query_data_sources_schema.json``), so that an example the tool refuses is caught here."""

    SCHEMA = json.loads((Path(__file__).resolve().parent / "query_data_sources_schema.json").read_text(encoding="utf-8"))["inputSchema"]
    DATA = {"mode": "rows", "data_source_url": "collection://x"}

    def data_of(self, example):
        """The tool's ``data`` an example stands for: whole, a filter, or one condition to add to a filter's group."""
        if "mode" in example:
            return example
        if example.get("type") == "property":
            example = {"type": "group", "operator": "and", "filters": [example]}
        return dict(self.DATA, filter=example)

    def test_each_example_is_accepted(self):
        found = 0
        for path in sorted((ROOT / "reference").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            blocks = re.findall(r"```json\n(.*?)```", text, re.DOTALL)
            inline = re.findall(r"`(\{\".*?\})`", re.sub(r"```.*?```", "", text, flags=re.DOTALL))
            for example in blocks + inline:
                found += 1
                read = json.loads(example)
                with self.subTest(file=path.name, example=example[:60]):
                    for one in read if isinstance(read, list) else [read]:  # several calls of one message
                        self.assertEqual(misfits({"data": self.data_of(one)}, self.SCHEMA), [])
        self.assertGreaterEqual(found, 3)

    def test_a_condition_alone_is_no_filter(self):
        """The form Notion refuses: a filter is a group, even of one condition."""
        condition = {"type": "property", "property": "Projects", "propertyType": "relation", "operator": "relation_contains",
                     "value": {"type": "exact", "value": "https://app.notion.com/p/x"}}
        self.assertTrue(misfits({"data": dict(self.DATA, filter=condition)}, self.SCHEMA))
        self.assertEqual(misfits({"data": self.data_of(condition)}, self.SCHEMA), [])


class TestTheColumnsOfEachDatabase(unittest.TestCase):
    """reference/columns-<pack>.md: one line a database, found by its name. Searching the packs for a value cost up to 87 KB in one recording, and a name
    that holds « & » or « / » is quoted there, so that the obvious search found nothing."""

    def test_the_files_are_the_packs(self):
        import columns
        for path, wanted in columns.files().items():
            with self.subTest(path.name):
                self.assertEqual(path.read_text(encoding="utf-8"), wanted, "the packs changed: python3 lib/columns.py writes these files again")

    def test_one_search_gives_one_database_with_what_a_session_may_write_there(self):
        import columns
        import session
        packs = checks.load_packs()
        for name, pack in packs.items():
            lines = (columns.FOLDER / ("columns-%s.md" % name)).read_text(encoding="utf-8").splitlines()
            modules = [m for m, s in pack["modules"].items() if s.get("offered", True) is not False and m != session.IMPORT]
            for base, db in checks.resolve_pack(pack, modules, packs)["databases"].items():
                with self.subTest(pack=name, database=base):
                    found = [line for line in lines if re.search("^%s:" % base, line)]  # as the skill says to search, the name as it is
                    self.assertEqual(len(found), 1)
                    self.assertLess(len(found[0].encode("utf-8")), 1200)
                    self.assertTrue(found[0].startswith("%s:" % base))
                    self.assertIn("title: %s · " % db["title"], found[0])
                    for prop, spec in db["properties"].items():
                        if spec["active"] and "agent" in (spec.get("filled_by") or []) and not spec.get("carried"):
                            self.assertIn(prop, found[0])
                            for value in spec.get("values") or []:
                                self.assertIn(str(value), found[0])
        self.assertNotIn("Imported ", "".join(columns.files().values()))
        skill = (columns.FOLDER.parent / "skills" / "ingest" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("search `^Sources:` (the database's name, a colon) in `columns-[pack].md`, beside `writes.md`", skill)


if __name__ == "__main__":
    unittest.main()
