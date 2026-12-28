"""The page templates of the entity databases: made by the build, once, and looked for by the check.

What Notion does with them live was not tried: the stand-in follows the words of the tools' descriptions."""

import json
import re
import unittest

from fixtures import PACKS, checks
import fake_notion_mcp as fake
import notionread
import pagetemplates
import workspace
from test_build_replay import Replay as _Replay


class TestPageTemplates(_Replay):
    def templates(self):
        """database -> its templates' titles, as the stand-in holds them."""
        return {e["name"]: [n for _i, n in e.get("made_templates") or []] for e in self.notion.schemas.values()}

    def wanted(self):
        return {n: self.resolved["databases"][n]["template"]["title"] for n in workspace.templated_databases(self.resolved)}

    def page_of(self, name):
        entry = next(e for e in self.notion.schemas.values() if e["name"] == name)
        return entry["made_templates"][0][0], self.notion.page(entry["made_templates"][0][0])[1]

    def start(self):
        return self.build(self.typed("build-workspace", self.build_args()), until="Next, the page templates")

    def test_each_is_made_once_with_its_parts_in_order_and_a_second_build_makes_none(self):
        note = self.build(self.typed("build-workspace", self.build_args()))
        wanted = self.wanted()
        self.assertEqual({n: t for n, t in self.templates().items() if t}, {n: [t] for n, t in wanted.items()})
        self.assertEqual([r for r in self.notion.rows.values() if r["title"] in wanted.values()], [])  # a template is no row
        page, row = self.page_of("Dossiers")
        parts = [l for l in row["content"].splitlines() if l.startswith(("## ", "### ", "[view "))]
        self.assertEqual(parts, ["## Compiled truth", "## ③ Related", "### People", "[view People of People]", "### Sub-dossiers",
                                 "[view Sub-dossiers of Dossiers]", "### Tasks", "[view Tasks of Tasks]", "### Meetings",
                                 "[view Meetings of Meetings]", "### Documents", "[view Documents of Documents]",
                                 "### Decisions and active facts", "[view Decisions of Decisions]",
                                 "[view Facts & Beliefs of Facts & Beliefs]", "### Timeline", "[view Timeline of Timeline / Evidence]"])
        for view in row["views"]:  # each filtered on the page that holds it
            self.assertIn(checks.normalize_id(page), json.dumps(view["advanced_filter"]).replace("-", ""), view["name"])
        for part in ("the page templates: in Dossier page, Person page, Organization page", "the button « + Log evidence »", "default template",
                     "a linked view « Wiki pages » of Main wiki, filtered on this page by Dossier, once the page is a wiki"):
            self.assertIn(part, note)

        self.connect()
        _first, notes = self.check()
        self.assertNotIn("no page template", "\n".join(notes))
        self.calls = []
        note = self.build(self.typed("build-workspace", self.build_args()))
        self.assertFalse([a for t, a in self.calls if t == "notion-create-view" or any(p.get("as_template") for p in a.get("pages") or [])])
        self.assertIn("the page templates: in Dossier page, Person page, Organization page, under « Compiled truth », the button", note)  # none is its base's default yet

    def test_a_build_stopped_in_a_template_goes_on_with_what_is_left(self):
        note = self.step(self.start())
        self.fill_template(note, limit=3)
        listed = [l for l in note.splitlines() if l.startswith("- ")]
        self.session_id = "replay-after-the-stop"
        note = self.build(self.typed("build-workspace", self.build_args()), until="Next, in the template")
        self.assertEqual([l for l in note.splitlines() if l.startswith("- ")], listed[3:])
        self.build(note)
        self.assertEqual({n: t for n, t in self.templates().items() if t}, {n: [t] for n, t in self.wanted().items()})
        for name in self.wanted():
            _page, row = self.page_of(name)
            headings = [l for l in row["content"].splitlines() if l.startswith("#")]
            self.assertEqual(len(headings), len(set(headings)), name)
            views = [v["name"] for v in row["views"]]
            self.assertEqual(len(views), len(set(views)), name)

    def test_what_notion_refuses_goes_to_the_admins_list_and_the_build_ends(self):
        make, view = fake.Notion.t_create_pages, fake.apply_view_dsl

        def no_person_page(notion, args):
            if args["pages"][0].get("as_template") and "Person page" in args["pages"][0]["properties"].values():
                raise fake._invalid("no template today")
            return make(notion, args)

        def no_meetings(held, schema, configure, creating):
            if held.get("name") == "Meetings" and '"Dossiers" =' in configure:
                raise fake._invalid("no such view")
            return view(held, schema, configure, creating)
        fake.Notion.t_create_pages, fake.apply_view_dsl = no_person_page, no_meetings
        try:
            note = self.build(self.typed("build-workspace", self.build_args()))
        finally:
            fake.Notion.t_create_pages, fake.apply_view_dsl = make, view
        self.assertEqual(self.templates()["People"], [])
        self.assertEqual(len([1 for t, a in self.calls if t.endswith("(refused)")]), 2)  # neither is sent again
        self.assertIn("Person page: not made, Notion refused it (no template today", note)
        self.assertRegex(note, r"Dossier page: the view Meetings, not made, Notion refused it \(no such view")
        self.assertIn("The settings page is written", note)
        self.connect()
        _first, notes = self.check()
        lines = [l for l in "\n".join(notes).splitlines() if "no page template" in l]
        self.assertEqual(len(lines), 1)
        self.assertIn(", People: no page template \"Person page\"", lines[0])
        self.assertIn("/abrain:build-workspace, typed again, makes it", lines[0])
        self.build(self.typed("build-workspace", self.build_args()))
        self.assertEqual(self.templates()["People"], ["Person page"])

    def test_a_result_with_no_id_is_looked_up_never_made_twice(self):
        make = fake.Notion.t_create_pages

        def silent(notion, args):
            made = make(notion, args)
            return json.dumps({"status": "ok"}) if args["pages"][0].get("as_template") else made
        fake.Notion.t_create_pages = silent
        try:
            self.build(self.typed("build-workspace", self.build_args()))
        finally:
            fake.Notion.t_create_pages = make
        self.assertEqual({n: t for n, t in self.templates().items() if t}, {n: [t] for n, t in self.wanted().items()})
        self.assertTrue(self.page_of("Dossiers")[1]["views"])


class TestTheNotes(unittest.TestCase):
    def test_the_templates_a_fetch_lists_are_read(self):
        entry = {"name": "Projects", "schema": {"Name": {"type": "title"}}, "templates": True, "_ds": "1" * 32}
        found = notionread.parse_database(fake._database_tag("2" * 32, entry, False))
        self.assertEqual([(t["name"], t["default"]) for t in found["templates"]], [("Example template", True), ("Other template", False)])

    def test_the_longest_note_of_each_pack_stays_under_the_limit(self):
        import runs
        for pack in PACKS:
            resolved = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)
            ident = "%032x"
            state = {"resolved": resolved, "connection": "notion-company", "plan": {"kind": "build", "pack": pack}, "pages": {},
                     "ids": {n: {"database_id": ident % (i + 1), "data_source_id": ident % (i + 500)} for i, n in enumerate(workspace.build_order(resolved))},
                     "wikis": {w["name"]: {"data_source_id": ident % (i + 900)} for i, w in enumerate(resolved["wikis"])}}
            for name in workspace.templated_databases(resolved):
                held = {pagetemplates.KEY + name: {"page_id": ident % 7}}

                class Book:
                    def get(self, key):
                        return held.get(key)

                    def put(self, key, value):
                        held[key] = value
                only = dict(state, journal=Book(), resolved=dict(resolved, databases={
                    n: (d if n == name else dict(d, template=None)) for n, d in resolved["databases"].items()}))
                note = pagetemplates.step(only)
                self.assertIn("- view", note)
                self.assertLess(len(note), runs.LIMIT - 400, "%s, %s" % (pack, name))
                self.assertFalse(re.search(r"\{this page\}", note))


if __name__ == "__main__":
    unittest.main()
