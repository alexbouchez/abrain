"""The packs' icons, the checkbox filter's two forms, the relation calls of the dry run, the
company group's name, and a setup run again without --entity. The build's own replay of the icons is in
test_build_replay.py (TestIcons). Every id and name here is invented."""

import json
import tempfile
import unittest
from pathlib import Path

from fixtures import COMPANY, EMPLOYEE, OWNER, PACKS, PERSONAL, bindings, call, checks, company_binding, create, memory, new_id, task  # noqa: F401
import fake_notion_mcp as fake  # noqa: E402
import notionread  # noqa: E402
import runs  # noqa: E402
import viewdsl  # noqa: E402
import workspace  # noqa: E402

# One emoji a database, each one code point (⚖ without its selector).
TABLE = {"Projects": "🚀", "Dossiers": "📁", "People": "📇", "Organizations": "🏢", "Deals": "🤝", "Concepts": "🧩",
         "Tasks": "✅", "Timeline / Evidence": "📝", "Decisions": "⚖", "Facts & Beliefs": "🧬", "Agent Memory": "🤖",
         "Confidential register": "🔒", "Meetings": "📅", "Sources": "📎", "Content": "📣", "Brand Kit": "🎨", "Agents registry": "🦾",
         "Générations": "icons/camera_gray", "Inbox": "📮"}  # 3.0.6: a hidden base, a native icon on it and its rows
PAGES = {"settings": "icons/gear_gray", "wiki": "📚", "readme": "📘"}
# Packs 3.0.5: what is hidden takes a native Notion icon, gray; its rows keep the emoji of TABLE (``rows_icon``).
NATIVE = {"Timeline / Evidence": "icons/timeline_gray", "Decisions": "icons/gavel_gray", "Facts & Beliefs": "icons/checkmark_gray",
          "Sources": "icons/inbox_gray", "Agent Memory": "icons/brain_gray", "Agents registry": "icons/badge_gray"}
ROWS = {"General": "📥", "Administrative": "📥"}


def resolved(name):
    return workspace.resolved_pack(name, [m for m, s in PACKS[name]["modules"].items() if s.get("offered", True) is not False], PACKS)


class TestThePacksIcons(unittest.TestCase):
    def test_the_table_in_both_packs(self):
        """The icons of TABLE and NATIVE, in both packs; the same database the same icon in both."""
        for name in ("company", "personal"):
            pack = resolved(name)
            with self.subTest(name):
                self.assertEqual(checks.icon_problems(pack), [])
                for db_name, db in pack["databases"].items():
                    self.assertEqual(db["icon"], NATIVE.get(db_name, TABLE[db_name]), db_name)
                    self.assertEqual(checks.row_icon(pack, db_name), TABLE[db_name], db_name)  # its rows keep the emoji
                for page_name, page in pack["pages"].items():
                    self.assertEqual(page["icon"], PAGES[page_name])
                # 3.0.5: the « Data foundation » container in both packs, a native icon.
                self.assertEqual(pack["parent_page"]["icon"], "icons/database_gray")
                for row in pack["starting_rows"]:
                    self.assertEqual(row["icon"], ROWS[row["row"]])
        personal = resolved("personal")
        self.assertEqual([r["row"] for r in personal["starting_rows"]], ["Administrative"])
        self.assertEqual(PACKS["personal"]["version"], "3.0.13")
        self.assertEqual(PACKS["company"]["version"], "3.0.12")

    def test_one_emoji_and_never_twice(self):
        pack = resolved("personal")
        pack["databases"]["Tasks"]["icon"] = "📁"  # the Dossiers' (3.0.5: Timeline / Evidence's own icon is native)
        pack["databases"]["Meetings"]["icon"] = "⚙️"  # two code points: a selector Notion may echo otherwise
        pack["databases"]["Sources"]["icon"] = None
        found = checks.icon_problems(pack)
        self.assertTrue(any("share the icon 📁" in p for p in found), found)
        self.assertTrue(any("database Meetings has the icon '⚙️', not one emoji" in p for p in found), found)
        pack["databases"]["Tasks"]["icon"] = "icons/timeline_gray"  # a native icon used twice, then one of no colour Notion takes
        pack["databases"]["Meetings"]["icon"] = "icons/calendar_teal"
        found = checks.icon_problems(pack)
        self.assertTrue(any("share the icon icons/timeline_gray" in p for p in found), found)
        self.assertTrue(any("database Meetings has the icon 'icons/calendar_teal', not one emoji or one Notion icon" in p for p in found), found)
        self.assertTrue(any("database Sources has no icon" in p for p in found), found)

    def test_a_row_takes_its_database_icon_unless_the_pack_names_it(self):
        pack = resolved("personal")
        self.assertEqual(checks.row_icon(pack, "Dossiers", " Administrative "), "📥")
        self.assertEqual(checks.row_icon(pack, "Dossiers", "Tax return 2026"), "📁")
        self.assertEqual(checks.row_icon(pack, "Timeline / Evidence", "anything"), "📝")
        self.assertEqual(checks.row_icon(resolved("company"), "Projects", "General"), "📥")

    def test_icons_compare_without_their_selectors(self):
        self.assertTrue(checks.same_icon("⚙️", "⚙"))
        self.assertTrue(checks.same_icon(" ✅", "✅"))
        self.assertFalse(checks.same_icon(None, "✅"))
        self.assertFalse(checks.same_icon("/icons/calendar_gray.svg", "📅"))

    def test_a_native_icon_reads_the_same_in_each_form_a_fetch_shows(self):
        """A fetch shows « icons/archive_gray » on a page and « /icons/database_gray.svg » on a child
        database's tag; Notion's REST object and the public address name the same icon; an unknown colour is no native icon."""
        for form in ("icons/database_gray", "/icons/database_gray.svg", "https://www.notion.so/icons/database_gray.svg"):
            self.assertTrue(checks.same_icon(form, "icons/database_gray"), form)
        self.assertEqual(notionread._icon_value({"type": "icon", "icon": {"name": "database"}}), "icons/database_gray")
        self.assertEqual(notionread._icon_value({"type": "external", "external": {"url": "https://www.notion.so/icons/gavel_gray.svg"}}), "icons/gavel_gray")
        self.assertFalse(checks.native_icon("icons/database_teal"))
        self.assertFalse(checks.same_icon("icons/database_gray", "🗄"))
        page = '<page url="https://app.notion.com/p/%s" icon="icons/archive_gray">\n</page>' % ("c" * 32)
        self.assertEqual(notionread.page_icon(json.dumps({"text": page})), (True, "icons/archive_gray"))

    def test_the_entity_type_patch_asks_for_an_icon(self):
        self.assertIn("    icon: ", workspace.entity_type_patch("company", "Contracts"))
        self.assertIn("    container: Hubs", workspace.entity_type_patch("company", "Contracts"))  # 3.0.5: a new hub goes to « Hubs »

    def test_the_read_map_names_the_containers_or_else_the_parent_page(self):
        """Once the bases sit in three containers side by side, a search narrowed to the parent page reaches the back
        office only, so the read map names the containers; a binding of 3.0.4 or earlier still names the parent page."""
        import starttext
        older = company_binding(parent_page_id=new_id("p0p0"))
        self.assertIn("parent page %s" % older["parent_page_id"], starttext.read_map(older))
        held = {"Hubs": {"page_id": new_id("h0h0")}, "Data foundation": {"page_id": older["parent_page_id"]}, "Agents": {"page_id": new_id("a0a0")}}
        text = starttext.read_map(dict(older, containers=held))
        self.assertIn("containers Hubs %s, Data foundation %s, Agents %s (page_url set to one covers its own pages only)" % (
            held["Hubs"]["page_id"], older["parent_page_id"], held["Agents"]["page_id"]), text)
        self.assertNotIn("parent page", text)
        partial = starttext.read_map(dict(older, containers={"Hubs": held["Hubs"], "Agents": held["Agents"]}))
        self.assertIn("parent page %s" % older["parent_page_id"], partial)  # the back office stays named


class TestNotionShowsIcons(unittest.TestCase):
    """The forms recorded on 02-12-2026 (a database with an emoji icon; a page's fetch with
    "icon": null): read back here with invented ids and values."""

    def test_a_database_fetch(self):
        db, ds = "aaaa0000" * 4, "bbbb0000-0000-0000-0000-00000000000b"
        state = {"icon": "🍋", "name": "Example name ", "schema": {"Name": {"description": "", "name": "Name", "type": "title"}},
                 "url": "collection://%s" % ds}
        text = ('<database url="{{https://app.notion.com/p/%s}}" inline="false" icon="🍋">\nThe title of this Database is: 🍋 Example name \n'
                '<ancestor-path>\n</ancestor-path>\n<data-sources>\n<data-source url="{{collection://%s}}">\n<data-source-state>\n%s\n'
                '</data-source-state>\n</data-source>\n</data-sources>\n</database>' % (db, ds, json.dumps(state, ensure_ascii=False)))
        found = notionread.parse_database(json.dumps({"metadata": {"type": "database"}, "title": "🍋 Example name ", "text": text}))
        self.assertEqual(found["icon"], "🍋")
        self.assertEqual(found["title"], "Example name ")  # the state's name: the emoji never enters a title the plan matches
        without = text.replace(' icon="🍋"', "")
        self.assertEqual(notionread.parse_database(json.dumps({"text": without}))["icon"], "🍋")  # the state says it too
        bare = without.replace('"icon": "🍋", ', "")
        self.assertIsNone(notionread.parse_database(json.dumps({"text": bare}))["icon"])

    def test_a_page_fetch(self):
        page = '<page url="https://app.notion.com/p/%s">\n<properties>\n{"title":"x"}\n</properties>\n</page>' % ("c" * 32)
        self.assertEqual(notionread.page_icon(json.dumps({"metadata": {"type": "page"}, "text": page, "icon": None})), (True, None))
        self.assertEqual(notionread.page_icon(json.dumps({"metadata": {"type": "page"}, "text": page, "icon": "🧠"})), (True, "🧠"))
        self.assertEqual(notionread.page_icon(json.dumps({"metadata": {"type": "page"}, "text": page})), (False, None))

    def test_a_page_fetch_with_its_icon_as_an_object(self):
        """The real form (03-12-2026): a top-level object, the tag's attribute and the iconMetadata JSON."""
        page = ('<page url="https://app.notion.com/p/%s" icon="🧠">\n<properties>\n{"title":"x"}\n</properties>\n'
                '<iconMetadata>\n{"type":"emoji","emoji":"🧠"}\n</iconMetadata>\n</page>' % ("c" * 32))
        top = {"metadata": {"type": "page"}, "text": page, "icon": {"type": "emoji", "emoji": "🧠"}}
        self.assertEqual(notionread.page_icon(json.dumps(top)), (True, "🧠"))
        self.assertEqual(notionread.page_icon(json.dumps(dict(top, icon=None))), (True, "🧠"))  # the tag still says it
        self.assertEqual(notionread.page_icon(json.dumps({"text": page})), (True, "🧠"))  # no top-level key: the tag
        meta_only = page.replace(' icon="🧠"', "")
        self.assertEqual(notionread.page_icon(json.dumps({"text": meta_only})), (True, "🧠"))  # the metadata alone
        none = '<page url="https://app.notion.com/p/%s">\n<iconMetadata>\nnull\n</iconMetadata>\n</page>' % ("c" * 32)
        self.assertEqual(notionread.page_icon(json.dumps({"text": none, "icon": None})), (True, None))
        self.assertEqual(notionread.page_icon(json.dumps({"text": none})), (False, None))

    def test_a_whole_page_fetch_with_an_icon(self):
        """The whole form of 03-12-2026 (ids and values invented): the tag's icon, the metadata on one
        line, the top-level object. Read as no icon, /abrain:doctor would list the page."""
        text = ('Here is the result of "fetch" for the Page with URL https://app.notion.com/p/%s as of 2026-01-02T03:04:05.678Z:\n'
                '<page url="https://app.notion.com/p/%s" icon="📚">\n<ancestor-path>\n</ancestor-path>\n<properties>\n{"title":"Example wiki"}\n'
                '</properties>\n<iconMetadata>{"type":"emoji","emoji":"📚"}</iconMetadata>\n<blank-page>This page is blank and has no content.</blank-page>\n</page>'
                % ("c" * 32, "c" * 32))
        real = json.dumps({"metadata": {"type": "page"}, "title": "Example wiki", "text": text, "cover": None, "icon": {"type": "emoji", "emoji": "📚"}})
        self.assertEqual(notionread.page_icon(real), (True, "📚"))

    def test_a_page_icon_of_another_type_is_not_none(self):
        page = '<page url="https://app.notion.com/p/%s">\n</page>' % ("c" * 32)
        for icon, shown in (({"type": "external", "external": {"url": "https://example.org/a.png"}}, "https://example.org/a.png"),
                            ({"type": "icon", "icon": {"name": "pizza", "color": "gray"}}, "icons/pizza_gray"),  # 3.0.5: as the packs write it
                            ({"type": "custom_emoji", "custom_emoji": {"id": "x1"}}, "x1")):
            known, found = notionread.page_icon(json.dumps({"text": page, "icon": icon}))
            self.assertEqual((known, found), (True, shown))
            self.assertFalse(checks.same_icon(found, "🧠"))

    def test_a_database_state_icon_may_be_an_object(self):
        db, ds = "aaaa0000" * 4, "bbbb0000-0000-0000-0000-00000000000b"
        state = {"icon": {"type": "emoji", "emoji": "🍋"}, "name": "N", "schema": {"Name": {"name": "Name", "type": "title"}}}
        text = ('<database url="{{https://app.notion.com/p/%s}}" inline="false">\n<ancestor-path>\n</ancestor-path>\n<data-sources>\n'
                '<data-source url="{{collection://%s}}">\n<data-source-state>\n%s\n</data-source-state>\n</data-source>\n</data-sources>\n</database>'
                % (db, ds, json.dumps(state, ensure_ascii=False)))
        self.assertEqual(notionread.parse_database(json.dumps({"text": text}))["icon"], "🍋")

    def test_a_child_database_tag(self):
        content = ('<page url="https://app.notion.com/p/%s">\n<content>\n<database url="https://app.notion.com/p/%s" data-source-url="collection://%s" '
                   'inline="false" icon="🍋">Example </database>\n</content>\n</page>' % ("c" * 32, "d" * 32, "e" * 32))
        child = notionread.parse_child_databases(json.dumps({"text": content}))[0]
        self.assertEqual((child["name"], child["icon"]), ("Example", "🍋"))


class TestTheStandInsIcons(unittest.TestCase):
    def setUp(self):
        self.notion = fake.Notion()
        made = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Home"}, "icon": "🧠"}]}))
        self.page = made["pages"][0]["id"]
        self.notion.call("notion-create-database", {"title": "Example", "parent": {"page_id": self.page}, "schema": 'CREATE TABLE ("Name" TITLE)'})
        self.ds, self.entry = next(iter(self.notion.schemas.items()))

    def test_pages_take_and_show_their_icon(self):
        self.assertEqual(json.loads(self.notion.call("notion-fetch", {"id": self.page}))["icon"], {"type": "emoji", "emoji": "🧠"})
        self.assertEqual(notionread.page_icon(self.notion.call("notion-fetch", {"id": self.page})), (True, "🧠"))
        self.notion.call("notion-update-page", {"page_id": self.page, "command": "update_properties", "icon": "📚"})
        self.assertEqual(notionread.page_icon(self.notion.call("notion-fetch", {"id": self.page})), (True, "📚"))

    def test_a_database_icon_is_dropped_by_default_kept_or_refused_on_request(self):
        args = {"page_id": self.entry["database_id"], "command": "update_properties", "icon": "📁"}
        self.notion.call("notion-update-page", args)  # Notion accepted it and kept none (03-12-2026)
        self.assertIsNone(notionread.parse_database(self.notion.call("notion-fetch", {"id": self.entry["database_id"]}))["icon"])
        self.notion.state["database_icon"] = "kept"
        self.notion.call("notion-update-page", args)
        fetched = self.notion.call("notion-fetch", {"id": self.entry["database_id"]})
        self.assertEqual(notionread.parse_database(fetched)["icon"], "📁")
        self.assertEqual(json.loads(fetched)["title"], "📁 Example")
        self.notion.state["database_icon"] = "refused"
        with self.assertRaises(ValueError):
            self.notion.call("notion-update-page", args)

    def test_a_database_icon_set_by_rest_reads_back(self):
        self.entry["icon"] = "📁"  # what a REST call leaves (the fetch's form is the app's, observed 02-12-2026)
        self.assertEqual(notionread.parse_database(self.notion.call("notion-fetch", {"id": self.entry["database_id"]}))["icon"], "📁")


class TestTheGuardAndIcons(unittest.TestCase):
    def test_a_row_with_or_without_an_icon_is_not_refused(self):
        self.assertEqual(create(COMPANY, "Tasks", task()).outcome, checks.ALLOW)
        self.assertEqual(create(COMPANY, "Tasks", task(), icon="✅").outcome, checks.ALLOW)

    def test_a_row_with_or_without_a_folder_is_not_refused(self):
        """Folder (pack 1.2.0) is never required, never guarded."""
        self.assertEqual(create(COMPANY, "Tasks", task()).outcome, checks.ALLOW)
        self.assertEqual(create(COMPANY, "Tasks", dict(task(), Folder="example-report/notes")).outcome, checks.ALLOW)
        self.assertEqual(create(COMPANY, "Tasks", dict(task(), Folder="")).outcome, checks.ALLOW)

    def test_an_icon_only_update_needs_no_present_state(self):
        """From a session not bound to the owner, any update of a company row needs its Sensitive
        read first; an icon-only update writes nothing the state decides."""
        employee = bindings(company=company_binding(bound_user_id=EMPLOYEE))
        icon_only = {"page_id": new_id("e0e0"), "command": "update_properties", "icon": "📝"}
        self.assertEqual(call(COMPANY, "notion-update-page", icon_only, all_bindings=employee).outcome, checks.ALLOW)
        with_property = dict(icon_only, properties={"Title": "x"})
        self.assertIn("unseen-row", call(COMPANY, "notion-update-page", with_property, all_bindings=employee).checks)


class TestTheBindingCarriesIcons(unittest.TestCase):
    def test_connect_writes_each_database_icon(self):
        settings = {"pack": "personal", "pack_version": "1.2.0", "modules": workspace.default_modules("personal", PACKS),
                    "databases": {n: {"database_id": new_id("d1d1"), "data_source_id": new_id("d2d2")} for n in TABLE if n in resolved("personal")["databases"]},
                    "parent_page_id": new_id("d3d3")}
        binding = workspace.binding_icons(workspace.compose_binding(PERSONAL, settings, {"user_id": OWNER}, {}, None), PACKS)
        self.assertEqual({n: e["icon"] for n, e in binding["databases"].items()}, {n: NATIVE.get(n, TABLE[n]) for n in binding["databases"]})
        self.assertEqual(binding["parent_page_id"], settings["parent_page_id"])


class TestTheCheckboxFilter(unittest.TestCase):
    """Notion's echo of Meetings' view To process (03-12-2026), ids left out."""
    ECHO = {"type": "table", "name": "To process", "advancedFilter": {"type": "group", "operator": "and", "filters": [
        {"type": "property", "property": "Processed", "propertyType": "checkbox", "operator": "checkbox_is_not",
         "value": {"type": "exact", "value": True}}]}}

    def test_is_not_checked_is_unchecked(self):
        self.assertEqual(viewdsl.differences('FILTER "Processed" = FALSE', self.ECHO), [])
        self.assertEqual(viewdsl.differences('FILTER "Processed" != TRUE', self.ECHO), [])
        self.assertTrue(viewdsl.differences('FILTER "Processed" = TRUE', self.ECHO))
        self.assertTrue(viewdsl.differences('FILTER "Processed" IS EMPTY', self.ECHO))
        # A relation's page: sent as its id, returned as its address (24-12-2026).
        page, other = "44022d67-0000-81e2-ae4f-fbad69d93250", "44022d67-0000-81e2-ae4f-fbad69d93251"
        linked = {"advancedFilter": {"type": "group", "operator": "and", "filters": [{
            "type": "property", "property": "Dossiers", "propertyType": "relation", "operator": "relation_contains",
            "value": {"type": "exact", "value": "https://app.notion.com/p/" + page.replace("-", "")}}]}}
        self.assertEqual(viewdsl.differences('FILTER "Dossiers" = "%s"' % page, linked), [])
        self.assertTrue(viewdsl.differences('FILTER "Dossiers" = "%s"' % other, linked))

    def test_a_select_named_like_a_boolean_is_not_folded(self):
        echo = {"advancedFilter": {"type": "group", "operator": "and", "filters": [
            {"type": "property", "property": "Kind", "propertyType": "select", "operator": "enum_is_not", "value": {"type": "exact", "value": "true"}}]}}
        self.assertTrue(viewdsl.differences('FILTER "Kind" = "false"', echo))

    def test_the_stand_in_echoes_it_as_notion_did(self):
        notion = fake.Notion()
        notion.call("notion-create-database", {"title": "Meetings", "schema": 'CREATE TABLE ("Title" TITLE, "Processed" CHECKBOX)'})
        ds, entry = next(iter(notion.schemas.items()))
        answer = notion.call("notion-create-view", {"database_id": entry["database_id"], "data_source_id": ds, "name": "To process",
                                                     "type": "table", "configure": 'FILTER "Processed" = FALSE'})
        body = notionread.view_bodies(answer)[0]
        self.assertEqual(body["advancedFilter"]["filters"][0]["operator"], "checkbox_is_not")
        self.assertEqual(viewdsl.differences('FILTER "Processed" = FALSE', body), [])


class TestTheDryRunCountsTheRelationCalls(unittest.TestCase):
    """The dry run counts the relation updates of a build, the archive's carried relations among them."""

    def test_counts(self):
        self.assertEqual(len(runs._relation_calls(resolved("personal"))), 13)
        lines = runs._plan_summary(workspace.resolved_pack("personal", workspace.default_modules("personal", PACKS), PACKS))
        # At most 12 statements a call (the most one call carried, 03-12-2026), so the archive's 13 take two calls.
        self.assertIn("Relations: 14 update call(s), 76 statement(s) in all, at most 12 in one call (Timeline / Evidence: 13 in 2 calls)", "\n".join(lines))


class TestTheCompanyGroupsName(unittest.TestCase):
    """The company group: the default name is the workspace's
    name and "Internal"; a group found case aside is recorded under its own name."""

    def state(self, groups, given=None):
        return {"settings": {}, "self": {"workspace_name": "Example"}, "groups": groups, "plan": {"group_name": given}}

    def test_default_name_and_lookup(self):
        group = new_id("b9b9")
        self.assertEqual(runs._group(self.state([])), ("Example Internal", None))
        self.assertEqual(runs._group(self.state([{"id": group, "name": "Example Internal"}])), ("Example Internal", group))
        self.assertEqual(runs._group(self.state([{"id": group, "name": "example internal"}])), ("example internal", group))
        self.assertEqual(runs._group(self.state([{"id": group, "name": "Example Internal"}], given="Other")), ("Other", None))


class TestSetupKeepsItsPage(unittest.TestCase):
    """Setup run again without --entity keeps the entity lines."""

    def test_the_present_page(self):
        page = "https://app.notion.com/p/" + "f" * 32
        entities = [{"database": "Dossiers", "title": "Taxes, 2026", "url": page},
                    {"database": "People", "title": "A person", "url": "https://app.notion.com/p/" + "e" * 32}]
        text, _how = workspace.place_block("", workspace.abrain_block("personal", "abr-0000aaaa", entities))
        self.assertEqual(workspace.entities_in_lines(text), [dict(e, side="personal", wiki=None) for e in entities])  # each with its side
        old = "- This repository belongs to the personal workspace (connection %s) and serves the dossier %s; its tasks are ..." % (PERSONAL, page)
        self.assertEqual(workspace.entities_in_lines(old), [{"database": "Dossiers", "title": None, "url": page, "wiki": None, "side": "personal"}])  # the older line


if __name__ == "__main__":
    unittest.main()
