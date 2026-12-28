"""The plugin on the structures the hosted Notion MCP returns (recorded 03-12-2026), every id and
value invented. The replay of a whole build is ``test_build_replay.py``.

    python3 -m unittest discover -s lib/tests
"""

import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from fixtures import (  # noqa: F401  (fixtures puts lib/ on the path)
    COLLEAGUE, COMPANY, OWNER, PACKS, PERSONAL, PROJECT, PROJECT_2, bindings, call, checks, company_binding, company_record, memory, new_id,
    personal_binding,
)
import fake_notion_mcp as fake  # noqa: E402
import notionread  # noqa: E402
import runs  # noqa: E402
import session  # noqa: E402
import shape_check  # noqa: E402
import starttext  # noqa: E402
import workspace  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent


def option(ds, name):
    return {"color": "default", "description": "", "name": name, "url": "collectionPropertyOption://%s/aBcD/%s" % (ds, "eHl6" + name)}


def recorded_source(ds, schema, name="Example"):
    """A fetched data source in the recorded form: the envelope, the double-braced tag, the state."""
    state = {"name": name, "schema": schema, "url": "collection://%s" % ds}
    text = ('<data-source url="{{collection://%s}}">\nThe title of this Data Source is: %s\n\n<data-source-state>\n%s\n</data-source-state>\n'
            '<sqlite-table>\nCREATE TABLE IF NOT EXISTS "collection://%s" (\n\turl TEXT UNIQUE\n)\n</sqlite-table>\n</data-source>'
            % (ds, name, json.dumps(state, separators=(",", ":")), ds))
    return json.dumps({"metadata": {"type": "data_source"}, "title": name, "url": "https://app.notion.com/p/%s?pvs=204" % ds.replace("-", ""),
                       "text": text})


class TestStatusOptionsSitInGroups(unittest.TestCase):
    """A status's options sit under ``groups``, with no ``options`` key."""

    def setUp(self):
        self.ds = new_id("d1a1")
        self.status = {"defaultOption": "Asked", "description": "", "name": "Status", "type": "status",
                       "groups": {"complete": [option(self.ds, "In force")], "current": [], "future": [],
                                  "in_progress": [option(self.ds, "Answered")], "to_do": [option(self.ds, "Asked")]}}
        self.title = {"description": "", "name": "Statement", "type": "title"}

    def test_the_recorded_state_gives_the_status_its_options(self):
        schema = notionread.parse_schema(recorded_source(self.ds, {"Statement": self.title, "Status": self.status}))
        self.assertEqual(schema["properties"]["Status"]["type"], "status")
        self.assertEqual(schema["properties"]["Status"]["options"], ["Asked", "Answered", "In force"])
        self.assertNotIn("options", self.status)

    def test_check_reports_a_status_value_the_live_database_lacks(self):
        binding = company_binding()
        resolved = workspace.resolved_pack("company", binding["modules"], PACKS)
        tasks = resolved["databases"]["Tasks"]
        groups = {g: list(tasks["properties"]["Status"]["groups"].get(g) or []) for g in ("to_do", "in_progress", "complete")}
        dropped = groups["complete"].pop()
        live = notionread.parse_schema(fake.data_source_text(self.ds, "Tasks", {"Name": {"type": "title"},
                                                                                 "Status": {"type": "status", "groups": groups}}))
        found = {(f["kind"], f["property"]): f for f in workspace.diff_database(tasks, live, binding["databases"])}
        self.assertIn(("options-missing", "Status"), found)
        self.assertIn(dropped, found[("options-missing", "Status")]["detail"])
        self.assertIsNone(found[("options-missing", "Status")]["statement"])  # a status is changed by a person in the app


class TestRelationTargetIsDataSourceUrl(unittest.TestCase):
    """A relation's target is ``dataSourceUrl``. Its direction: a state with ``dataSourceUrl`` and
    no ``propertyUrl`` is one-way."""

    def test_the_target_is_read_and_compared(self):
        binding = company_binding()
        ids = binding["databases"]
        ds, other = new_id("d2a1"), new_id("d2a2")
        relation = {"dataSourceUrl": "collection://%s" % ids["Projects"]["data_source_id"], "description": "", "name": "Projects", "type": "relation"}
        schema = notionread.parse_schema(recorded_source(ds, {"Title": {"description": "", "name": "Title", "type": "title"}, "Projects": relation}))
        self.assertEqual(schema["properties"]["Projects"]["target"], checks.normalize_id(ids["Projects"]["data_source_id"]))
        self.assertIs(schema["properties"]["Projects"]["two_way"], False)
        memories = workspace.resolved_pack("company", binding["modules"], PACKS)["databases"]["Meetings"]
        live = notionread.parse_schema(recorded_source(ds, {"Title": {"description": "", "name": "Title", "type": "title"},
                                                            "Projects": dict(relation, dataSourceUrl="collection://%s" % other)}))
        kinds = {(f["kind"], f["property"]) for f in workspace.diff_database(memories, live, ids)}
        self.assertIn(("relation-target", "Projects"), kinds)
        self.assertIn(("one-way", "Projects"), kinds)  # no propertyUrl: one-way, which the pack makes two-way


class TestOneStoredForm(unittest.TestCase):
    """One row read by a fetch, the rows mode, a view and SQL is cached in one form: lists
    decoded, texts plain (tags and links reduced), relations in the fetch's address form."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {"ABRAIN_STATE_DIR": self.tmp.name}
        self.binding = company_binding()
        self.memories = self.binding["databases"]["Meetings"]  # a record database with a rich text and a date-time
        self.view = new_id("d3a0")
        self.binding["databases"]["Meetings"]["view_ids"] = [checks.normalize_id(self.view)]
        resolved = workspace.resolved_pack("company", self.binding["modules"], PACKS)
        schema = {n: s for n, s in _live(resolved["databases"]["Meetings"], self.binding).items()}
        self.page = new_id("d3a1")
        written = company_record(Title="Kick-off **notes**", Access=[OWNER, COLLEAGUE], Projects=[PROJECT, PROJECT_2],
                                 Kind="Call", Source="Notes", Processed="__NO__",
                                 **{"Speakers (raw)": "after the **review**, see [the brief](https://example.org/brief)",
                                    "date:Date:start": "2026-11-30T09:30:00+01:00", "date:Date:is_datetime": 1})
        self.written = written
        self.notion = fake.Notion({"schemas": {self.memories["data_source_id"]: {"name": "Meetings", "database_id": self.memories["database_id"],
                                                                                "schema": schema, "views": [{"id": self.view}]}},
                                   "rows": {self.page: {"data_source_id": self.memories["data_source_id"], "database": "Meetings",
                                                        "database_id": self.memories["database_id"], "properties": written}}})

    def tearDown(self):
        self.tmp.cleanup()

    def cached(self, tool, tool_input):
        sid = "s-" + os.urandom(3).hex()
        session.remember_read(sid, COMPANY, tool, tool_input, self.notion.call(tool, tool_input), bindings(self.binding), PACKS, self.env)
        return (session.known_row(sid, COMPANY, self.page, self.env) or {}).get("properties")

    def test_the_four_read_modes_store_one_form(self):
        ds = "collection://" + self.memories["data_source_id"]
        fetched = self.cached("notion-fetch", {"id": self.page})
        rows = self.cached("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": ds}})
        viewed = self.cached("notion-query-data-sources", {"data": {"mode": "view", "view_url": "view://" + self.view}})
        sql = self.cached("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": [ds], "query": 'SELECT * FROM "%s"' % ds}})
        # The raw forms differ (the recorded ones), the stored form does not.
        raw_rows = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": ds}}))["results"][0]
        self.assertIsInstance(raw_rows["Access"], str)
        self.assertIn("<b>", raw_rows["Title"])
        for other in (rows, viewed, sql):
            for key in set(fetched) | set(other):
                a, b = fetched.get(key), other.get(key)
                if a in (None, "", []) and b in (None, "", []):
                    continue
                self.assertEqual(a, b, key)
        self.assertEqual(fetched["Title"], "Kick-off notes")
        self.assertEqual(fetched["Speakers (raw)"], "after the review, see the brief")
        self.assertEqual(fetched["Access"], ["user://%s" % OWNER, "user://%s" % COLLEAGUE])
        self.assertEqual(fetched["Projects"], ["https://app.notion.com/p/%s" % PROJECT.replace("-", ""),
                                               "https://app.notion.com/p/%s" % PROJECT_2.replace("-", "")])
        self.assertEqual(fetched["Date"], "2026-11-30T08:30:00Z")
        self.assertEqual(checks.level_of(sql["Access"], self.binding), "shared")  # two people, from the decoded list

    def test_a_merged_write_takes_the_stored_form_too(self):
        sid = "s-merge"
        self.cached("notion-fetch", {"id": self.page})  # another session id: read again in this one
        session.remember_read(sid, COMPANY, "notion-fetch", {"id": self.page}, self.notion.call("notion-fetch", {"id": self.page}),
                              bindings(self.binding), PACKS, self.env)
        session.remember_write(sid, COMPANY, {"page_id": self.page, "command": "update_properties",
                                              "properties": {"Speakers (raw)": "at the **next** call", "Access": json.dumps([OWNER])}},
                               PACKS, bindings(self.binding), self.env)
        stored = session.known_row(sid, COMPANY, self.page, self.env)["properties"]
        self.assertEqual(stored["Speakers (raw)"], "at the next call")
        self.assertEqual(stored["Access"], [OWNER])
        self.assertEqual(checks.level_of(stored["Access"], self.binding), "private")

    def test_plain_text(self):
        self.assertEqual(checks.plain_text("a <b>strong</b> word and a [site](https://example.org/a_(b))"), "a strong word and a site")
        self.assertEqual(checks.plain_text("no markup [here]"), "no markup [here]")
        self.assertEqual(checks.stored_properties({"Note": None, "Tags": None, "Who": '["a"]'}, None,
                                                  {"Note": "rich_text", "Tags": "multi_select", "Who": "people"}),
                         {"Note": "", "Tags": [], "Who": ["a"]})
        self.assertEqual(checks.stored_properties({"Unknown": '["x"]'}), {"Unknown": '["x"]'})  # an unknown type is kept as read


def _live(db, binding):
    schema = {}
    for spec in db["properties"].values():
        if not spec.get("active") or spec["type"] in ("formula", "rollup"):
            continue
        entry = {"type": spec["type"]}
        if spec["type"] in ("select", "multi_select"):
            entry["options"] = list(spec.get("active_values") or [])
        if spec["type"] == "relation":
            entry["target"] = ((binding["databases"].get(spec["to"]) or {}).get("data_source_id"))
        schema[spec["name"]] = entry
    return schema


class TestNotionMemoryParent(unittest.TestCase):
    """A create into Notion's own memory passes: parent "memory" is where abrain:remember writes. A
    create with no parent is refused."""

    def test_memory_parent(self):
        verdict = call(COMPANY, "notion-create-pages", {"parent": "memory", "pages": [{"properties": {"title": "A note"}}]})
        self.assertEqual(verdict.outcome, "allow", verdict.reason)
        bare = call(COMPANY, "notion-create-pages", {"pages": [{"properties": {"title": "A note"}}]})
        self.assertEqual(bare.outcome, "deny")
        self.assertIn("no named parent", bare.reason)
        self.assertNotIn("memory", bare.reason)
        self.assertTrue((ROOT / "skills" / "remember" / "SKILL.md").exists())


class TestTheStandIn(unittest.TestCase):
    """The stand-in answers in the recorded structures."""

    def setUp(self):
        self.notion = fake.Notion({})
        made = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Home"}}]}))
        self.home = made["pages"][0]["id"]
        result = self.notion.call("notion-create-database", {"title": "Things", "parent": {"type": "page_id", "page_id": self.home}, "schema":
                                  'CREATE TABLE ("Name" TITLE, "Note" RICH_TEXT, "Kind" SELECT(\'One\':default, \'Two\':default), '
                                  '"Stage" STATUS(\'Open\':default:to_do, \'Doing\':default:in_progress, \'Shut\':default:complete), '
                                  '"Due" DATE, "Closed" CHECKBOX, "Weight" NUMBER, "Who" PEOPLE, "URL" URL, "ID" UNIQUE_ID PREFIX \'THG\')'})
        self.result = json.loads(result)
        self.ds = re.search(r"collection://([0-9a-f-]{36})", self.result["result"]).group(1)

    def test_a_view_keeps_its_filter_and_the_dsl_note_says_what_is_read(self):
        """A model that reads a placeholder DSL document and sees its filters dropped stops the
        build, so the note says what the stand-in reads. The filter is echoed as Notion echoed it
        on 03-12-2026 (``advancedFilter``)."""
        note = json.loads(self.notion.call("notion-fetch", {"id": "notion://docs/view-dsl-spec"}))["text"]
        self.assertIn("not reproduced here", note)
        self.assertIn("advancedFilter", note)
        db = re.search(r"https://app.notion.com/p/([0-9a-f]{32})", self.result["result"]).group(1)
        made = json.loads(self.notion.call("notion-create-view", {"database_id": db, "data_source_id": "collection://" + self.ds, "name": "Open",
                                                                   "type": "table", "configure": 'FILTER "Stage" = "Open"; SORT BY "Due" ASC'}))
        body = json.loads(made["result"].split("\n", 2)[2].split("\n</view>")[0].split("\n", 1)[1])
        self.assertEqual(body["advancedFilter"], {"type": "group", "operator": "and", "filters": [
            {"type": "property", "property": "Stage", "propertyType": "status", "operator": "status_is", "value": {"type": "is_option", "value": "Open"}}]})
        self.assertEqual(body["sorts"], [{"property": "Due", "direction": "ascending"}])

    def test_an_update_needs_its_command(self):
        """Notion's notion-update-page requires page_id and command (its schema,
        read 03-12-2026); the stand-in's schema says so, and an update with no command is refused."""
        schemas = {t["name"]: t["inputSchema"] for t in fake.TOOLS}
        self.assertEqual(schemas["notion-update-page"]["required"], ["page_id", "command"])
        self.assertEqual(schemas["notion-create-pages"]["required"], ["pages"])
        with self.assertRaises(ValueError):
            self.notion.call("notion-update-page", {"page_id": self.home, "properties": {"title": "Elsewhere"}})
        self.notion.call("notion-update-page", {"page_id": self.home, "command": "update_properties", "properties": {"title": "Elsewhere"}})

    def test_create_database_and_update_data_source(self):
        self.assertEqual(list(self.result), ["result"])
        text = self.result["result"]
        self.assertTrue(text.startswith('Created database: <database url="{{https://app.notion.com/p/'))
        self.assertIn('<data-source url="{{collection://%s}}">' % self.ds, text)
        self.assertNotIn("<views>", text)  # Notion's "Default view" shows in a later fetch
        state = json.loads(re.search(r"<data-source-state>\s*(\{.*?\})\s*</data-source-state>", text, re.DOTALL).group(1))
        self.assertEqual(state["schema"]["Stage"]["defaultOption"], "Open")
        self.assertNotIn("options", state["schema"]["Stage"])
        self.assertEqual(sorted(state["schema"]["Stage"]["groups"]), ["complete", "current", "future", "in_progress", "to_do"])
        self.assertEqual([c["name"] for c in state["schema"]["Due"]["querySqlColumns"]["columns"]], ["date:Due:start", "date:Due:end", "date:Due:is_datetime"])
        self.assertEqual(state["schema"]["userDefined:URL"]["name"], "URL")
        self.assertEqual((state["schema"]["Note"]["type"], state["schema"]["Who"]["type"]), ("text", "person"))
        updated = json.loads(self.notion.call("notion-update-data-source", {"data_source_id": self.ds, "statements":
                                                                              'ADD COLUMN "Related" RELATION(\'%s\'); ADD COLUMN "Open" SELECT()' % self.ds}))
        self.assertTrue(updated["result"].startswith("Updated data source: <database "))
        state = json.loads(re.search(r"<data-source-state>\s*(\{.*?\})\s*</data-source-state>", updated["result"], re.DOTALL).group(1))
        self.assertEqual(state["schema"]["Related"]["dataSourceUrl"], "collection://%s" % self.ds)
        self.assertEqual(state["schema"]["Open"]["options"], [])
        db = notionread.parse_database(self.notion.call("notion-fetch", {"id": checks.normalize_id(self.result["result"])}))
        self.assertEqual([v["name"] for v in db["views"]], ["Default view"])
        self.assertEqual(db["parent_page_id"], checks.normalize_id(self.home))
        self.assertEqual(db["title"], "Things")

    def test_the_ddl_is_refused_as_the_tool_describes(self):
        for bad, why in (('CREATE TABLE ("Name" TITLE, "K" SELECT(\'a, b\':default))', "commas"),
                         ('CREATE TABLE ("Name" TITLE, "ID" UNIQUE_ID PREFIX \'T\')', "2-10 characters"),
                         ('CREATE TABLE ("Name" TITLE, "ID" UNIQUE_ID PREFIX \'THG\')', "unique_id_prefix_in_use")):
            with self.assertRaises(ValueError) as caught:
                self.notion.call("notion-create-database", {"title": "Bad", "schema": bad})
            self.assertIn(why, str(caught.exception))
        self.assertEqual(sum(1 for e in self.notion.schemas.values() if e["name"] == "Bad"), 0)

    def test_create_pages_update_page_and_tasks(self):
        pages = [{"properties": {"Name": "First", "Weight": 3}}, {"properties": {"Name": "Second", "Who": [OWNER]}}]
        made = json.loads(self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.ds}, "pages": pages, "allow_async": False}))
        self.assertEqual(sorted(made), ["pages"])
        self.assertEqual([p["properties"] for p in made["pages"]], [p["properties"] for p in pages])  # the input, as sent
        self.assertTrue(all(p["url"].endswith("?pvs=204") for p in made["pages"]))
        self.assertEqual(session.created_ids({"pages": pages}, json.dumps(made)), [checks.normalize_id(p["id"]) for p in made["pages"]])
        task = json.loads(self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.ds}, "pages": pages[:1], "allow_async": True}))
        self.assertEqual((task["object"], task["status"], task["operation"]), ("async_task", "queued", {"surface": "mcp", "name": "create_pages"}))
        self.assertRegex(task["id"], r"^task_[0-9a-f]{32}$")
        self.assertTrue(notionread.is_async_task({}, json.dumps(task)))
        done = json.loads(self.notion.call("notion-get-async-task", {"task_id": task["id"]}))
        self.assertEqual(done["status"], "succeeded")
        self.assertNotIn("poll_after_seconds", done)
        self.assertEqual(len(done["result"]["pages"]), 1)
        page = made["pages"][0]["id"]
        self.assertEqual(json.loads(self.notion.call("notion-update-page", {"page_id": page, "command": "update_properties", "properties": {"Weight": 4}})),
                         {"page_id": page})
        warned = json.loads(self.notion.call("notion-update-page", {"page_id": page, "command": "update_properties", "properties": {"URL": "https://example.org"}}))
        self.assertEqual(warned["warnings"][0]["code"], "update_warning")
        with self.assertRaises(ValueError) as caught:
            self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.ds}, "pages": [{"properties": {"Name": "x"}, "key": "k"}]})
        self.assertIn('Unrecognized keys: "key"', str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.ds}, "pages": [{"properties": {"Name": "x", "Weight": "7.5"}}]})
        self.assertIn("Number values must be JavaScript numbers", str(caught.exception))

    def test_views_groups_and_search(self):
        database = checks.normalize_id(self.result["result"])
        view = json.loads(self.notion.call("notion-create-view", {"database_id": database, "data_source_id": "collection://" + self.ds,
                                                                  "name": "By name", "type": "table", "configure": 'SORT BY "Name" ASC'}))
        self.assertRegex(view["result"], r'^Created view "By name" \(table\) — view://[0-9a-f-]{36}\n\n<view url="view://[0-9a-f-]{36}">\n\{"type":"table","name":"By name","dataSourceUrl":"\{\{collection://')
        self.assertEqual(json.loads(self.notion.call("notion-get-groups", {})), {"results": [], "hasMore": False})
        self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.ds}, "pages": [{"properties": {"Name": "Findable row"}}]})
        found = json.loads(self.notion.call("notion-search", {"query": "Findable"}))
        self.assertEqual(found["results"][0]["parent_data_source_url"], "collection://%s" % self.ds)

    def test_the_shape_check_enters_results_masks_names_and_sees_a_wrong_form(self):
        """A situation is read from a saved result's structure; the stand-in renders it with its
        own code, so a form it renders wrongly shows as a difference."""
        with tempfile.TemporaryDirectory() as tmp:
            saved = {"x-create-database": self.result, "fetch-data-source": json.loads(self.notion.call("notion-fetch", {"id": "collection://" + self.ds}))}
            for name, response in saved.items():
                Path(tmp, name + ".hook.json").write_text(json.dumps({"tool_input": {}, "tool_response": json.dumps(response)}), encoding="utf-8")
            lines, differs = shape_check.compare(tmp)
            self.assertFalse(differs, lines)
            skeleton = shape_check.result_skeleton(json.dumps(self.result))
            self.assertTrue(any(p.startswith("result/database/data-sources/data-source/data-source-state#json.schema.<prop>.groups") for p in skeleton))
            echo = shape_check.result_skeleton(json.dumps({"pages": [{"id": new_id("d5a1"), "url": "https://app.notion.com/p/x", "properties": {"Secret name": "v"}}]}))
            self.assertIn(".pages[].properties.<prop> : str", echo)
            self.assertFalse(any("Secret name" in p for p in echo))
            original = fake.schema_entry

            def without_groups(ds, name, spec):
                entry = original(ds, name, spec)
                entry.pop("groups", None)
                return entry
            fake.schema_entry = without_groups
            try:
                lines, differs = shape_check.compare(tmp)
            finally:
                fake.schema_entry = original
        self.assertTrue(differs)
        self.assertTrue(any("only in the saved result" in line and ".groups" in line for line in lines), lines)


class TestTheBuildReadsTheRecordedResults(unittest.TestCase):
    """The results a build depends on, in their recorded form."""

    def test_create_database_result(self):
        db, ds, parent = new_id("d6a1"), new_id("d6a2"), new_id("d6a3")
        other = new_id("d6a4")
        text = ('Created database: <database url="{{https://app.notion.com/p/%s}}" inline="false">\nThe title of this Database is: X\n'
                '<ancestor-path>\n<parent-page url="https://app.notion.com/p/%s" title="Home"/>\n</ancestor-path>\n<data-sources>\n'
                '<data-source url="{{collection://%s}}">\n<data-source-state>\n{"name":"X","schema":{"Link":{"dataSourceUrl":"collection://%s","description":"",'
                '"name":"Link","type":"relation"}},"url":"collection://%s"}\n</data-source-state>\n</data-source>\n</data-sources>\n</database>'
                % (db.replace("-", ""), parent.replace("-", ""), ds, other, ds))
        for form in (json.dumps({"result": text}), [{"type": "text", "text": json.dumps({"result": text})}]):
            self.assertEqual(notionread.parse_created_database(form), {"database_id": checks.normalize_id(db), "data_source_id": checks.normalize_id(ds)})
        # An address elsewhere (a relation's target, a child database in a page) is never the new data source.
        self.assertIsNone(notionread.parse_created_database(json.dumps({"result": "Created: collection://%s" % ds})))
        page = '<page url="https://app.notion.com/p/%s">\n<content>\n<database url="https://app.notion.com/p/%s" data-source-url="collection://%s" inline="false">T</database>\n</content>\n</page>' % (
            parent.replace("-", ""), db.replace("-", ""), ds)
        self.assertIsNone(notionread.parse_created_database(json.dumps({"text": page})))

    def test_create_pages_results_are_matched_by_position(self):
        first, second, extra = new_id("d6b1"), new_id("d6b2"), new_id("d6b3")
        sent = {"pages": [{"properties": {"title": "A"}}, {"properties": {"title": "B"}}], "allow_async": False}
        result = json.dumps({"pages": [{"id": first, "url": "https://app.notion.com/p/%s?pvs=204" % first.replace("-", ""),
                                        "properties": {"title": "A", "Related": [extra]}},
                                       {"id": second, "url": "https://app.notion.com/p/%s?pvs=204" % second.replace("-", ""), "properties": {"title": "B"}}]})
        self.assertEqual(session.created_ids(sent, result), [checks.normalize_id(first), checks.normalize_id(second)])  # the extra id is no page
        self.assertEqual(session.created_ids(sent, json.dumps({"pages": [{"id": first}, {"url": "no id"}]})), [])  # cannot be matched one to one
        self.assertFalse(notionread.is_async_task(sent, json.dumps({"pages": [{"id": first, "properties": {"title": "about async_task"}}]})))
        self.assertTrue(notionread.is_async_task({}, json.dumps({"object": "async_task", "id": "task_" + "0" * 32, "status": "queued"})))
        self.assertFalse(notionread.is_async_task({}, json.dumps({"page_id": first})))

    def test_a_search_naming_the_words_is_no_settings_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"ABRAIN_STATE_DIR": tmp, "ABRAIN_BINDING_PATH": str(Path(tmp, "b")), "CLAUDE_PLUGIN_OPTION_PERSONAL_CONNECTION": PERSONAL,
                   "CLAUDE_PLUGIN_OPTION_COMPANY_CONNECTION": COMPANY}
            sid = "s-search"
            runs.on_expand("build-workspace", "--pack personal --connection %s --parent %s" % (PERSONAL, "d6c10000-0000-0000-0000-00000000ffff"), sid, None, env)
            hook = {"session_id": sid, "tool_name": "mcp__%s__notion-get-self" % PERSONAL, "tool_input": {},
                    "tool_response": json.dumps({"workspace": {"id": new_id("d6c2"), "name": "W"}, "user": {"id": OWNER, "type": "person"}})}
            runs.on_tool(hook, env)
            results = {"results": [{"id": new_id("d6c3"), "title": "Notes on abrain settings", "type": "page", "highlight": "how the abrain settings page works",
                                    "url": "https://app.notion.com/p/x", "timestamp": "2026-12-03T00:00:00.000Z", "verification": {"state": "unverified"}}],
                       "type": "workspace_search"}
            scoped = {"query": "abrain settings"}  # the whole workspace, even with --parent
            note = runs.on_tool(dict(hook, tool_name="mcp__%s__notion-search" % PERSONAL, tool_input=scoped, tool_response=json.dumps(results)), env)
            self.assertIn('no "abrain settings" page among the results', note)
            self.assertIn("the parent page", note)  # it says whether the structure is new
            parent = "d6c10000-0000-0000-0000-00000000ffff"
            note = runs.on_tool(dict(hook, tool_name="mcp__%s__notion-fetch" % PERSONAL, tool_input={"id": parent},
                                     tool_response=fake.row_text(parent, {"title": "Home", "content": ""})), env)
            self.assertIn("notion-create-database", note)
            note = runs.on_tool(dict(hook, tool_name="mcp__%s__notion-search" % PERSONAL, tool_input=scoped, tool_response="a listing that names abrain settings"), env)
            self.assertIn("could not read its id", note)  # any other shape fails closed

    def test_an_unreadable_create_result_is_recorded_from_the_database_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"ABRAIN_STATE_DIR": tmp, "ABRAIN_BINDING_PATH": str(Path(tmp, "b")), "CLAUDE_PLUGIN_OPTION_PERSONAL_CONNECTION": PERSONAL,
                   "CLAUDE_PLUGIN_OPTION_COMPANY_CONNECTION": COMPANY}
            notion = fake.Notion({})
            parent = json.loads(notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Home"}}]}))["pages"][0]["id"]
            sid = "s-adopt"
            runs.on_expand("build-workspace", "--pack personal --connection %s --parent %s --perimeter \"p\"" % (PERSONAL, parent), sid, None, env)
            base = {"session_id": sid, "tool_input": {}}
            runs.on_tool(dict(base, tool_name="mcp__%s__notion-get-self" % PERSONAL,
                              tool_response=json.dumps({"workspace": {"id": new_id("d6d2"), "name": "W"}, "user": {"id": OWNER, "type": "person"}})), env)
            runs.on_tool(dict(base, tool_name="mcp__%s__notion-search" % PERSONAL, tool_input={"query": "abrain settings"},
                              tool_response=json.dumps({"results": [], "type": "workspace_search"})), env)
            note = runs.on_tool(dict(base, tool_name="mcp__%s__notion-fetch" % PERSONAL, tool_input={"id": parent},
                                     tool_response=notion.call("notion-fetch", {"id": parent})), env)
            args = {"title": "Dossiers", "parent": {"type": "page_id", "page_id": parent}, "schema": note.split("and schema:\n", 1)[1].split("\n", 1)[0]}
            made = notion.call("notion-create-database", args)
            note = runs.on_tool(dict(base, tool_name="mcp__%s__notion-create-database" % PERSONAL, tool_input=args,
                                     tool_response=json.dumps({"result": "Created database: a form never seen"})), env)
            self.assertIn("Do not create it again", note)
            self.assertNotIn("Next", note)
            database = checks.normalize_id(made)
            note = runs.on_tool(dict(base, tool_name="mcp__%s__notion-fetch" % PERSONAL, tool_input={"id": database},
                                     tool_response=notion.call("notion-fetch", {"id": database})), env)
            self.assertIn("Recorded: Dossiers, made by the earlier call", note)
            self.assertIn('with title "People"', note)  # the plan goes on with the next database


class TestTheStartUpTextCutsFairly(unittest.TestCase):
    """Two long perimeters are both shortened, none dropped; connect says the room."""

    def test_two_long_perimeters_are_both_shortened(self):
        long_a = ("a company workspace: " + "customers, orders, suppliers, stock and the shops; " * 12)[:579] + "MARKA"
        long_b = ("a personal workspace: " + "household papers, a music course, the garden and a club; " * 10)[:520] + "MARKB"
        both = {COMPANY: company_binding(perimeter=long_a), PERSONAL: personal_binding(perimeter=long_b)}
        text = starttext.session_text(both, {})
        self.assertLessEqual(len(text), starttext.LIMIT)
        lines = {line.split(": ", 1)[0][2:]: line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("- ")}
        self.assertTrue(lines[COMPANY].endswith("…") and lines[PERSONAL].endswith("…"))  # each shortened, not one
        cut_a, cut_b = 1 - len(lines[COMPANY]) / len(long_a), 1 - len(lines[PERSONAL]) / len(long_b)
        self.assertLess(abs(cut_a - cut_b), 0.05)  # by the same share
        room = starttext.perimeter_room(both, {})
        self.assertLessEqual(sum(room["kept"].values()), room["room"])
        self.assertGreater(sum(room["kept"].values()), room["room"] - 2)  # the room is used, but for rounding

    def test_none_is_dropped_and_short_ones_keep_their_floor(self):
        self.assertEqual(starttext.fair_lengths([50, 60], 200), [50, 60])
        kept = starttext.fair_lengths([40, 2000, 2000], 300)
        self.assertEqual(kept[0], 40)
        self.assertTrue(all(k >= 40 for k in kept))
        self.assertLessEqual(sum(kept), 300)
        many = {("notion-%d" % i): company_binding(connection="notion-%d" % i, perimeter="p" * 900) for i in range(6)}
        text = starttext.session_text(many, {})
        self.assertLessEqual(len(text), starttext.LIMIT)
        self.assertEqual(len([line for line in text.splitlines() if line.startswith("- notion-")]), 6)
        self.assertTrue(all(len(line) > 30 for line in text.splitlines() if line.startswith("- notion-")))

    def test_connect_says_the_room(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "bindings")
            folder.mkdir()
            other = personal_binding(perimeter="q" * 400)
            (folder / (PERSONAL + ".json")).write_text(json.dumps(other), encoding="utf-8")
            env = {"ABRAIN_STATE_DIR": tmp, "ABRAIN_BINDING_PATH": str(folder), "CLAUDE_PLUGIN_OPTION_PERSONAL_CONNECTION": PERSONAL,
                   "CLAUDE_PLUGIN_OPTION_COMPANY_CONNECTION": COMPANY}
            sid = "s-connect"
            runs.on_expand("connect", "--connection %s" % COMPANY, sid, None, env)
            binding = company_binding(perimeter="r" * 300)
            workspace_id = new_id("d7a1")
            settings = workspace.merge_settings(None, pack="company", pack_version="1.0.0", modules=binding["modules"], perimeter=binding["perimeter"],
                                                workspace_id=workspace_id, owner_user_id=OWNER, company_group_id=binding["company_group_id"],
                                                databases={n: dict(e, kind="?") for n, e in binding["databases"].items()})
            page = new_id("d7a2")
            base = {"session_id": sid, "tool_input": {}}
            runs.on_tool(dict(base, tool_name="mcp__%s__notion-get-self" % COMPANY,
                              tool_response=json.dumps({"workspace": {"id": workspace_id}, "user": {"id": OWNER, "type": "person"}})), env)
            runs.on_tool(dict(base, tool_name="mcp__%s__notion-fetch" % COMPANY, tool_response=json.dumps({"text": '<page url="https://app.notion.com/p/%s">\n<content>\n%s\n</content>\n</page>' % (
                page.replace("-", ""), workspace.settings_markdown(settings))})), env)
            registry = binding["databases"]["Agents registry"]["data_source_id"]
            note = runs.on_tool(dict(base, tool_name="mcp__%s__notion-query-data-sources" % COMPANY,
                                     tool_input={"data": {"mode": "rows", "data_source_url": "collection://" + registry}},
                                     tool_response=json.dumps({"results": [], "has_more": False})), env)
        room = starttext.perimeter_room({COMPANY: binding, PERSONAL: other}, {})
        self.assertIn("the perimeter lines of this machine's bindings have %d characters in the session text (its limit is %d" % (room["room"], starttext.LIMIT), note)
        self.assertIn("so each is shortened at its end: this binding's perimeter to %d of its 300 characters" % room["kept"][COMPANY], note)


class TestAccessReferenceOnClientConfidence(unittest.TestCase):
    """A matter the client restricts goes to the project's people, with the mark Client confidence;
    the author alone stays for the other marks. One text says it: the access reference the writing
    skills point at."""

    def test_the_text(self):
        access = (ROOT / "reference" / "access.md").read_text(encoding="utf-8")
        self.assertIn("HR and pay, Health, Personal data, Money and legal: the author alone", access)
        self.assertIn("Client confidence, only when the client restricts the matter: the project's people, never wider", access)


if __name__ == "__main__":
    unittest.main()
