"""The label of what agents alone keep: said by Notion's own means, once per database, by the build (lib/labels.py).

What Notion does with them live was not tried: the stand-in follows the words of its documentation."""

import json
import os
import re
import unittest

from fixtures import PACKS
import fake_notion_mcp as fake
import labels
import notionread
import workspace
from test_build_replay import Replay as _Replay

KEPT = ["Timeline / Evidence", "Decisions", "Facts & Beliefs", "Sources", "Agent Memory"]


class TestThePacksSayWhichDatabases(unittest.TestCase):
    def test_the_five_databases_of_both_packs(self):
        for name in PACKS:
            resolved = workspace.resolved_pack(name, workspace.default_modules(name, PACKS), PACKS)
            with self.subTest(name):
                self.assertEqual(sorted(labels.kept(resolved)), sorted(KEPT))
                spec = resolved["kept_by_agents"]
                self.assertIn("agents", spec["description"])
                self.assertIn("not that they are true", spec["description"])
                self.assertLess(len(spec["description"]), 240)
                self.assertNotIn('"', spec["description"])
                for database in KEPT:  # shown under each row's title: hidden nowhere
                    prop = resolved["databases"][database]["properties"][spec["pinned"]]
                    self.assertEqual((prop["type"], prop.get("hidden")), ("select", None), database)
                self.assertEqual(workspace.v3_problems(resolved), [])
                broken = dict(resolved, kept_by_agents=dict(spec, databases=["Nowhere"], pinned="Nothing"))
                self.assertTrue(workspace.v3_problems(broken))


class TestTheLabel(_Replay):
    def sources(self):
        return {e["name"]: e for e in self.notion.schemas.values()}

    def again(self):
        self.calls, self.session_id = [], "replay-label-" + os.urandom(4).hex()
        return self.build(self.typed("build-workspace", self.build_args()))

    def sent(self):
        """What was sent for the label: (database, "description" or "page_layout")."""
        names = {fake._norm(i): e["name"] for i, e in self.notion.schemas.items()}
        return [(names[fake._norm(a["data_source_id"])], k) for t, a in self.calls if t.startswith("notion-update-data-source")
                for k in ("description", "page_layout") if k in a]

    def labelled(self, names=KEPT):
        said = self.resolved["kept_by_agents"]["description"]
        for name, entry in self.sources().items():
            with self.subTest(name):
                self.assertEqual(entry.get("description"), said if name in names else None)
                title = ((entry.get("page_layout") or {}).get("main") or [{}])[0]
                self.assertEqual(title.get("pinnedProperties"), ["Written by"] if name in names else None)

    def test_a_first_build_says_it_as_it_makes_the_databases(self):
        rows = len(self.notion.rows)
        note = self.build(self.typed("build-workspace", self.build_args()))
        self.labelled()
        self.assertEqual(sorted(self.sent()), sorted((n, "page_layout") for n in KEPT))  # the description came with the database
        self.assertGreater(len(self.notion.rows), rows)
        self.assertFalse([r for r in self.notion.rows.values() if self.resolved["kept_by_agents"]["description"] in str(r)])  # on no row
        self.assertNotIn("the label", note.lower().split("left to the admin", 1)[-1])
        self.connect()
        _first, notes = self.check()
        self.assertNotIn("under their title", "\n".join(notes))
        self.again()
        self.assertEqual(self.sent(), [])  # said once

    def older(self):
        """A workspace an earlier version built: no description, Notion's default layout."""
        self.build(self.typed("build-workspace", self.build_args()))
        for entry in self.notion.schemas.values():
            entry.pop("description", None)
            entry.pop("page_layout", None)
        self.connect()

    def test_a_workspace_already_built_gains_it_when_the_admin_types_the_build_again(self):
        self.older()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertEqual(text.count("do not show Written by under their title"), len(KEPT))
        self.assertIn("/abrain:build-workspace", text)
        before = dict(self.notion.rows)
        self.again()
        self.labelled()
        self.assertEqual(sorted(self.sent()), sorted((n, k) for n in KEPT for k in ("description", "page_layout")))
        self.assertEqual(set(self.notion.rows), set(before))

    def test_it_is_one_round_of_calls(self):
        self.older()
        self.session_id = "replay-label-round"
        note = self.build(self.typed("build-workspace", self.build_args()), until="Next, the label")
        self.assertEqual(len([l for l in note.splitlines() if l.startswith("- {")]), 2 * len(KEPT))
        self.assertIn("in one message", note)

    def test_a_stopped_build_goes_on_with_what_is_left(self):
        self.older()
        self.session_id = "replay-label-stop"
        note = self.build(self.typed("build-workspace", self.build_args()), until="Next, the label")
        first = [l for l in note.splitlines() if l.startswith("- {")][:3]
        for line in first:
            self.assertNotIn("Next", self.call("notion-update-data-source", json.loads(line[2:])))  # the others are on their way
        self.again()
        self.labelled()
        self.assertEqual(len(self.sent()), 2 * len(KEPT) - 3)

    def test_what_a_person_set_stays(self):
        self.older()
        own = {"main": [{"type": "title", "pinnedProperties": ["Date"]}, {"type": "editor"}, {"type": "discussions"}]}
        self.sources()["Sources"].update(description="Our mail and files.", page_layout=own)
        note = self.again()
        entry = self.sources()["Sources"]
        self.assertEqual((entry["description"], entry["page_layout"]), ("Our mail and files.", own))
        self.assertNotIn("Sources", [n for n, _k in self.sent()])
        self.assertIn("Written by, pinned under the title of the rows of Sources", note)
        self.assertIn("has a page layout of its own", note)

    def test_a_locked_database_goes_to_the_admins_list_and_the_build_ends(self):
        self.older()
        for entry in self.sources().values():
            entry["locked"] = True
        note = self.again()
        self.assertIn("The settings page is written", note)
        self.assertEqual({e.get("description") for n, e in self.sources().items() if n in KEPT}, {self.resolved["kept_by_agents"]["description"]})
        act = re.search(r"\(\d+\) Written by, pinned under the title of the rows of ([^:]+):", note).group(1)
        for name in KEPT:
            self.assertIn(name, act)
        for words in ("unlock", "type /abrain:build-workspace again", "lock it again"):
            self.assertIn(words, note)


class TestWhatAFetchShows(unittest.TestCase):
    def text(self, **flags):
        return fake.data_source_text("5a" * 16, "Decisions", {"Title": {"type": "title"}}, **flags)

    def test_the_description_and_the_layout_are_read(self):
        found = notionread.parse_schema(self.text())
        self.assertEqual((found["description"], found["page_layout"]), ("", ""))
        layout = {"main": [{"type": "title", "pinnedProperties": ["Written by"]}, {"type": "editor"}, {"type": "discussions"}]}
        found = notionread.parse_schema(self.text(description="Kept by agents.", page_layout=layout))
        self.assertEqual(found["description"], "Kept by agents.")
        self.assertTrue(labels.pins(found["page_layout"], "Written by"))
        self.assertFalse(labels.pins(found["page_layout"], "Date"))
        self.assertFalse(labels.pins("not json", "Written by"))


del _Replay

if __name__ == "__main__":
    unittest.main()
