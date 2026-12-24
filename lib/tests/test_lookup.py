"""The brain-first lookup table, reference/lookup.md: GBrain's "which call for which lookup" mapped
to the Notion tools and the v3 places. Information, never a restraint: statements of fact, no order, no sequence."""

import json
import re
import sys
import unittest
from pathlib import Path

from fixtures import PACKS, checks  # noqa: F401  (puts lib/ on the path)
import workspace  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "servers"))
import notion_search  # noqa: E402

LOOKUP = ROOT / "reference" / "lookup.md"


class TestTheLookupTable(unittest.TestCase):
    def setUp(self):
        self.text = LOOKUP.read_text(encoding="utf-8")

    def test_it_exists_under_its_size_and_cites_gbrains_table(self):
        self.assertLess(len(self.text), 6450)            # nothing of it loads at start-up
        sources = (ROOT / "docs" / "gbrain.md").read_text(encoding="utf-8")
        self.assertIn("Which gbrain call for which lookup", sources)
        self.assertIn("https://github.com/garrytan/gbrain/blob/555ccfb/skills/conventions/brain-first.md?plain=1#L8-L29", sources)

    def test_who_wrote_a_page_is_read_with_it(self):
        for words in ("an AI's claim, checked against the source it cites, no proof of itself", "`Person`: a person marked it theirs; it is their word",
                      "a row from before the workspace's update reads as `Agent` until a person corrects or confirms it", "An SQL query's `createdTime` dates the row; "
                      "nothing records the day of the update", "Empty: nobody said", "not rewritten or contradicted silently"):
            self.assertIn(words, self.text)

    def test_a_lesson_past_its_date_is_left_and_the_persons_own_are_read(self):
        row = next(l for l in self.text.splitlines() if l.startswith("| Agent memory"))
        for words in ("`Expires at` empty or not yet past", "`Scope` `Person` with `Person` the person of this session", "`Status` `Active`"):
            self.assertIn(words, row)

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
                       "Its facts and takes", "A wiki page", "What the brain knows about a topic", "Who points to a page", "Agent memory"):
            self.assertIn("| %s" % lookup, self.text)

    def test_the_places_and_properties_it_names_are_the_packs(self):
        for pack, extra in (("company", ("Deals", "Concepts")), ("personal", ("Dossiers",))):
            resolved = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)
            dbs = resolved["databases"]
            for name in ("Timeline / Evidence", "Decisions", "Facts & Beliefs", "Agent Memory", "People", "Organizations") + extra:
                with self.subTest(pack=pack, database=name):
                    self.assertIn(name, self.text)
                    self.assertIn(name, dbs)
            for name, props in (("Decisions", ("Status", "Scope", "Imported status")), ("Facts & Beliefs", ("Status", "Kind", "Holder", "Valid from", "Valid to")),
                                ("Agent Memory", ("Scope", "Agent", "Person", "Status", "Expires at")), ("Timeline / Evidence", ("Date",)), ("People", ("Aliases",))):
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
            self.assertIn("Global", dbs["Agent Memory"]["properties"]["Scope"]["values"])
            made = sorted(w["name"] for w in resolved["wikis"] if w.get("fate") != "not created")   # a wiki the pack does not create is not named
            self.assertEqual(sorted(w["name"] for w in resolved["wikis"] if w["name"] in self.text), made)
        company = workspace.resolved_pack("company", workspace.default_modules("company", PACKS), PACKS)["databases"]
        for relation in ("Products", "Tools", "Terms"):                      # a Concepts row, reached from the back office
            self.assertEqual(company["Decisions"]["properties"][relation]["to"], "Concepts")
        self.assertEqual(company["Concepts"]["title"], "Term")

    def test_agent_memory_bears_on_a_text_written_for_a_person(self):
        """Without it, a session writes a note for a person and never reads Agent Memory. Said as a fact about its rows."""
        self.assertIn("its Active rows bear on a text written for a person (a note, a message, a report) and are read before it is written", self.text)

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
                with self.subTest(file=path.name, example=example[:60]):
                    self.assertEqual(misfits({"data": self.data_of(json.loads(example))}, self.SCHEMA), [])
        self.assertGreaterEqual(found, 3)

    def test_a_condition_alone_is_no_filter(self):
        """The form Notion refuses: a filter is a group, even of one condition."""
        condition = {"type": "property", "property": "Projects", "propertyType": "relation", "operator": "relation_contains",
                     "value": {"type": "exact", "value": "https://app.notion.com/p/x"}}
        self.assertTrue(misfits({"data": dict(self.DATA, filter=condition)}, self.SCHEMA))
        self.assertEqual(misfits({"data": self.data_of(condition)}, self.SCHEMA), [])


if __name__ == "__main__":
    unittest.main()
