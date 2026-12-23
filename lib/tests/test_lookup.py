"""The brain-first lookup table, reference/lookup.md: GBrain's "which call for which lookup" mapped
to the Notion tools and the v3 places. Information, never a restraint: statements of fact, no order, no sequence."""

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
        self.assertLess(len(self.text), 6000)            # about 1,500 tokens when read; nothing of it loads at start-up
        self.assertIn("Which gbrain call for which lookup", self.text)
        self.assertIn("https://github.com/garrytan/gbrain/blob/555ccfb/skills/conventions/brain-first.md?plain=1#L8-L29", self.text)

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
                                ("Agent Memory", ("Scope", "Agent", "Status")), ("Timeline / Evidence", ("Date",)), ("People", ("Aliases",))):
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


if __name__ == "__main__":
    unittest.main()
