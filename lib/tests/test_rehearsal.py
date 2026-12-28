"""What Notion answers to a build's calls, each point tested on the recorded structures
(03-12-2026), every id and value invented. The replays of whole builds are in ``test_build_replay.py``.

    python3 -m unittest discover -s lib/tests
"""

import json
import re
import unittest

from fixtures import checks, new_id  # noqa: F401  (fixtures puts lib/ on the path)
import fake_notion_mcp as fake  # noqa: E402


def view_body(result):
    """The JSON body of a create-view or update-view result."""
    text = json.loads(result)["result"]
    return json.loads(re.search(r"<view url=\"view://[0-9a-f-]+\">\n(\{.*\})\n</view>", text, re.DOTALL).group(1))


def state_of(text):
    if text.lstrip().startswith("{"):
        text = json.loads(text).get("text") or ""
    return json.loads(re.search(r"<data-source-state>\s*(\{.*?\})\s*</data-source-state>", text, re.DOTALL).group(1))


def as_blocks(text):
    """A result as a list of MCP content blocks."""
    return [{"type": "text", "text": text}]


def refusal(call):
    try:
        call()
    except ValueError as error:
        return json.loads(str(error))
    raise AssertionError("the call was not refused")


class Workspace(unittest.TestCase):
    """A small workspace in the stand-in: Folders and Items."""

    def setUp(self):
        self.notion = fake.Notion({})
        self.home = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Home"}}]}))["pages"][0]["id"]
        self.folders, self.folders_db = self.make("Folders", 'CREATE TABLE ("Name" TITLE, "Kind" SELECT(\'One\':default, \'Two\':default))')
        self.items, self.items_db = self.make("Items", 'CREATE TABLE ("Name" TITLE, "ID" UNIQUE_ID PREFIX \'ITM\', '
                                                       '"Stage" STATUS(\'Open\':default:to_do, \'Doing\':default:in_progress, \'Shut\':default:complete), '
                                                       '"Kind" SELECT(\'Work\':default, \'Deadline\':default), "Due" DATE, "Who" PEOPLE, "Done" CHECKBOX)')
        self.update(self.items, 'ADD COLUMN "Folders" RELATION(\'%s\', DUAL \'Items\'); ADD COLUMN "Blocked by" RELATION(\'%s\', DUAL \'Blocking\' \'blocking\'); '
                                'ADD COLUMN "Waiting on" RELATION(\'%s\')' % (self.folders, self.items, self.folders))

    def make(self, title, ddl):
        result = json.loads(self.notion.call("notion-create-database", {"title": title, "parent": {"type": "page_id", "page_id": self.home}, "schema": ddl}))
        ds = re.search(r"collection://([0-9a-f-]{36})", result["result"]).group(1)
        return ds, self.notion.source(ds)[1]["database_id"]

    def update(self, ds, statements):
        return json.loads(self.notion.call("notion-update-data-source", {"data_source_id": ds, "statements": statements}))["result"]

    def view(self, name, kind, configure, ds=None, db=None):
        return view_body(self.notion.call("notion-create-view", {"database_id": db or self.items_db, "data_source_id": "collection://" + (ds or self.items),
                                                                 "name": name, "type": kind, "configure": configure}))


class TestTheStandInStates(Workspace):
    """The states and values, in their recorded form."""

    def test_a_unique_id_a_two_way_relation_a_formula_and_a_rollup_in_the_state(self):
        text = self.update(self.items, 'ADD COLUMN "Free" FORMULA(\'prop("Stage") == "Open" and prop("Waiting on").empty()\'); '
                                       'ADD COLUMN "Folder kind" ROLLUP(\'Folders\', \'Kind\', \'show_original\')')
        state = state_of(text)
        schema = state["schema"]
        self.assertEqual(schema["userDefined:ID"], {"description": "", "name": "ID", "type": "auto_increment_id"})  # no prefix shown
        # A two-way relation names its pair on both sides; a one-way relation has no propertyUrl.
        folders_state = state_of(self.notion.call("notion-fetch", {"id": "collection://" + self.folders}))["schema"]
        pair = schema["Folders"]["propertyUrl"]
        self.assertTrue(pair.startswith("collectionProperty://%s/" % self.folders))
        self.assertTrue(folders_state["Items"]["propertyUrl"].startswith("collectionProperty://%s/" % self.items))
        self.assertNotIn("propertyUrl", schema["Waiting on"])
        self.assertEqual(pair, "collectionProperty://%s/%s" % (self.folders, self.notion.schemas[self.folders]["schema"]["Items"]["id"]))
        # A self-relation: each side names the other's id.
        self.assertEqual(schema["Blocked by"]["propertyUrl"], "collectionProperty://%s/%s" % (self.items, self.notion.schemas[self.items]["schema"]["Blocking"]["id"]))
        self.assertEqual(schema["Blocking"]["propertyUrl"], "collectionProperty://%s/%s" % (self.items, self.notion.schemas[self.items]["schema"]["Blocked by"]["id"]))
        self.assertEqual(sorted(schema["Free"]), ["codeUrl", "description", "name", "type"])
        self.assertTrue(schema["Free"]["codeUrl"].startswith("formulaCode://%s/" % self.items))
        self.assertEqual(sorted(schema["Folder kind"]), ["description", "name", "relationPropertyUrl", "targetPropertyType", "targetPropertyUrl", "type"])
        self.assertEqual(schema["Folder kind"]["targetPropertyType"], "select")
        self.assertNotIn("function", json.dumps(schema["Folder kind"]))  # the function is not in the state
        self.assertEqual(state["notAvailableInQuerySql"], ["Folder kind", "Free"])
        self.assertNotIn("notAvailableInQuerySql", state_of(self.notion.call("notion-fetch", {"id": "collection://" + self.folders})))

    def test_values_by_read_mode(self):
        self.update(self.items, 'ADD COLUMN "Free" FORMULA(\'prop("Stage") == "Open"\')')
        page = json.loads(self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.items}, "pages": [{"properties": {"Name": "One"}}]}))["pages"][0]["id"]
        fetched = json.loads(re.search(r"<properties>\n(\{.*?\})\n</properties>", json.loads(self.notion.call("notion-fetch", {"id": page}))["text"], re.DOTALL).group(1))
        self.assertEqual(fetched["userDefined:ID"], "ITM-1")
        self.assertTrue(fetched["Free"].startswith("formulaResult://%s/%s/" % (self.items, page)))
        rows = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.items}}))["results"]
        self.assertEqual(rows[0]["userDefined:ID"], "1")
        sql = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + self.items],
                                                                                "query": 'SELECT * FROM "collection://%s"' % self.items}}))["results"]
        self.assertEqual(sql[0]["userDefined:ID"], 1)
        self.assertNotIn("Free", sql[0])
        refused = refusal(lambda: self.notion.call("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + self.items],
                                                                                            "query": 'SELECT "Free" FROM "collection://%s"' % self.items}}))
        self.assertIn("SQL cannot query", refused["message"])
        refused = refusal(lambda: self.notion.call("notion-fetch", {"id": fetched["Free"]}))
        self.assertIn("formulaResult not currently supported", refused["message"])

    def test_a_rows_mode_formula_filter(self):
        made = json.loads(self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.items}, "pages": [
            {"properties": {"Name": "Free one"}}, {"properties": {"Name": "Busy one"}}]}))["pages"]
        self.notion.rows[made[0]["id"]]["formulas"] = {"Free": True}
        self.update(self.items, 'ADD COLUMN "Free" FORMULA(\'prop("Stage") == "Open"\')')
        query = {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Free", "propertyType": "formula", "resultFilter": {
            "type": "property", "property": "Free", "propertyType": "checkbox", "operator": "checkbox_is", "value": {"type": "exact", "value": True}}}]}
        rows = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.items, "filter": query}}))
        self.assertEqual([checks.normalize_id(r["url"]) for r in rows["results"]], [checks.normalize_id(made[0]["id"])])

    def test_writes_resend_prefix_and_warnings(self):
        before = json.dumps(self.notion.schemas[self.items]["schema"], sort_keys=True)
        self.update(self.items, 'ADD COLUMN "Folders" RELATION(\'%s\', DUAL \'Items\')' % self.folders)  # an identical resend is a no-op
        self.assertEqual(json.dumps(self.notion.schemas[self.items]["schema"], sort_keys=True), before)
        refused = refusal(lambda: self.update(self.folders, 'ADD COLUMN "A" SELECT(); ADD COLUMN "Ref" UNIQUE_ID PREFIX \'ITM\'; ADD COLUMN "B" SELECT()'))
        self.assertEqual((refused["status"], refused["code"], refused["additional_data"]["tool_error_code"]), (409, "conflict_error", "unique_id_prefix_in_use"))
        self.assertNotIn("A", self.notion.source(self.folders)[1]["schema"])  # all or nothing
        made = json.loads(self.notion.call("notion-create-pages", {"parent": {"page_id": self.home}, "pages": [{"properties": {"title": "Notes"},
                                                                                                                "content": "- A line with <word> in it\n```json\n{\"k\": \"<kept>\"}\n```"}]}))
        self.assertEqual(sorted(made), ["pages", "warnings"])
        self.assertEqual(sorted(made["warnings"][0]), ["autofix", "category", "code", "index", "message"])
        self.assertEqual((made["warnings"][0]["code"], made["warnings"][0]["category"]), ("markdown_parser_warning", "unsupported_tag"))
        text = json.loads(self.notion.call("notion-fetch", {"id": made["pages"][0]["id"]}))["text"]
        self.assertIn("\\<word>", text)
        self.assertIn('{"k": "<kept>"}', text)

    def test_a_page_lists_its_child_databases(self):
        text = json.loads(self.notion.call("notion-fetch", {"id": self.home}))["text"]
        tags = re.findall(r'<database url="https://app.notion.com/p/([0-9a-f]{32})" data-source-url="collection://([0-9a-f-]{36})" inline="false">([^<]+)</database>', text)
        self.assertEqual(sorted(t[2] for t in tags), ["Folders", "Items"])
        empty = json.loads(self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.folders}, "pages": [{"properties": {"Name": "Bare"}}]}))
        self.assertIn("<blank-page>", json.loads(self.notion.call("notion-fetch", {"id": empty["pages"][0]["id"]}))["text"])


class TestTheStandInViews(Workspace):
    """The view DSL, as Notion's answers showed it."""

    def test_a_board_grouped_by_a_status(self):
        body = self.view("Board", "board", 'FILTER "Stage" != "Complete"; GROUP BY "Stage"')
        self.assertEqual(body["advancedFilter"], {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Stage", "propertyType": "status",
                                                                                                    "operator": "status_is_not", "value": {"type": "is_group", "value": "Complete"}}]})
        self.assertEqual(body["groupBy"], {"property": "Stage", "hideEmptyGroups": False, "propertyType": "status", "groupBy": "option", "sort": {"type": "ascending"}})
        self.assertEqual((body["cardLayoutMode"], body["fullWidthProperties"]), ("default", []))

    def test_a_formula_filter_is_taken_and_matches_nothing(self):
        self.update(self.items, 'ADD COLUMN "Free" FORMULA(\'prop("Stage") == "Open"\')')
        self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.items}, "pages": [{"properties": {"Name": "One"}}]})
        body = self.view("Frontier", "table", 'FILTER "Free" = TRUE; SORT BY "Kind" ASC, "Due" ASC')
        self.assertEqual(body["advancedFilter"]["filters"], [])
        self.assertEqual(body["sorts"], [{"property": "Kind", "direction": "ascending"}, {"property": "Due", "direction": "ascending"}])
        view = next(v for v in self.notion.schemas[self.items]["views"] if v["name"] == "Frontier")
        rows = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "view", "view_url": "view://" + view["id"]}}))
        self.assertEqual(rows["results"], [])
        cleared = view_body(self.notion.call("notion-update-view", {"view_id": "view://" + view["id"], "configure": "CLEAR FILTER"}))
        self.assertNotIn("advancedFilter", cleared)
        rows = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "view", "view_url": "view://" + view["id"]}}))
        self.assertEqual(len(rows["results"]), 1)

    def test_refusals_change_nothing(self):
        refused = refusal(lambda: self.view("Done this week", "table", 'FILTER "Due" = "this_week"'))
        self.assertEqual(refused["additional_data"]["tool_error_code"], "invalid_date_filter_value")
        self.assertIn("one_week_ago", refused["message"])
        self.assertNotIn("Done this week", [v["name"] for v in self.notion.schemas[self.items]["views"]])
        body = self.view("Recent", "table", 'FILTER "Due" >= "one_week_ago"')
        self.assertEqual(body["advancedFilter"]["filters"][0]["value"], {"type": "relative", "value": "one_week_ago"})
        view = next(v for v in self.notion.schemas[self.items]["views"] if v["name"] == "Recent")
        refused = refusal(lambda: self.notion.call("notion-update-view", {"view_id": view["id"], "configure": 'CLEAR FILTER; FILTER "Missing" = TRUE'}))
        self.assertEqual(refused["additional_data"]["tool_error_code"], "property_not_found")
        self.assertEqual(next(v for v in self.notion.schemas[self.items]["views"] if v["name"] == "Recent")["advanced_filter"], body["advancedFilter"])

    def test_the_other_forms_recorded(self):
        self.assertEqual(self.view("a", "table", 'FILTER "Kind" IN ("Work", "Deadline")')["advancedFilter"],
                         {"type": "group", "operator": "or", "filters": [
                             {"type": "property", "property": "Kind", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "Work"}},
                             {"type": "property", "property": "Kind", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "Deadline"}}]})
        self.assertEqual(self.view("b", "table", 'FILTER "Stage" IN ("Open", "Shut")')["advancedFilter"]["filters"][1]["value"], {"type": "is_option", "value": "Shut"})
        self.assertEqual(self.view("c", "table", 'FILTER "Waiting on" IS EMPTY')["advancedFilter"]["filters"],
                         [{"type": "property", "property": "Waiting on", "propertyType": "relation", "operator": "is_empty"}])
        self.assertEqual(self.view("d", "table", 'FILTER "Who" = "me"')["advancedFilter"]["filters"][0]["value"], {"type": "relative", "value": "me"})
        either = self.view("e", "table", 'FILTER ("Due" >= "today" OR "Due" IS EMPTY)')["advancedFilter"]
        self.assertEqual((either["operator"], [f["operator"] for f in either["filters"]]), ("or", ["date_is_on_or_after", "is_empty"]))
        both = self.view("f", "table", 'FILTER "Kind" != "Work" AND "Due" IS NOT EMPTY')["advancedFilter"]
        self.assertEqual((both["operator"], [f["operator"] for f in both["filters"]]), ("and", ["enum_is_not", "is_not_empty"]))
        relation = self.view("g", "board", 'GROUP BY "Waiting on"')["groupBy"]
        self.assertEqual(relation, {"property": "Waiting on", "hideEmptyGroups": False, "propertyType": "relation", "sort": {"type": "ascending"}})
        person = self.view("h", "board", 'GROUP BY "Who"')["groupBy"]
        self.assertEqual(person["sort"], {"type": "manual"})
        view = next(v for v in self.notion.schemas[self.items]["views"] if v["name"] == "h")
        regrouped = view_body(self.notion.call("notion-update-view", {"view_id": view["id"], "configure": 'GROUP BY "Stage"'}))
        self.assertTrue(regrouped["groupBy"]["hideEmptyGroups"])  # an update's GROUP BY hides empty groups
        refused = refusal(lambda: self.view("i", "board", 'FILTER "Kind" = "Work"'))
        self.assertIn("GROUP BY", refused["message"])


class TestReaders(Workspace):
    """A two-way relation's direction, and a unique id stored in one form."""

    def test_the_one_way_finding_fires_on_the_recorded_state(self):
        import notionread
        import workspace
        from fixtures import PACKS
        resolved = workspace.resolved_pack("personal", workspace.default_modules("personal", PACKS), PACKS)
        dossiers, people = new_id("f1a1"), new_id("f1a2")
        ids = {"Dossiers": {"data_source_id": dossiers}, "People": {"data_source_id": people}}
        recorded = {"Name": {"description": "", "name": "Name", "type": "title"},
                    "Contacts": {"dataSourceUrl": "collection://%s" % people, "description": "", "name": "Contacts", "type": "relation",
                                 "propertyUrl": "collectionProperty://%s/aBcDeF" % people}}
        text = '<data-source url="{{collection://%s}}">\n<data-source-state>\n%s\n</data-source-state>\n</data-source>' % (
            dossiers, json.dumps({"name": "Dossiers", "schema": recorded, "url": "collection://%s" % dossiers}))
        schema = notionread.parse_schema(json.dumps({"text": text}))
        self.assertIs(schema["properties"]["Contacts"]["two_way"], True)
        findings = workspace.diff_database(resolved["databases"]["Dossiers"], schema, ids)
        self.assertNotIn("one-way", [f["kind"] for f in findings])
        del recorded["Contacts"]["propertyUrl"]
        text = text.replace(',"propertyUrl": "collectionProperty://%s/aBcDeF"' % people, "")
        schema = notionread.parse_schema(json.dumps({"text": '<data-source url="{{collection://%s}}">\n<data-source-state>\n%s\n</data-source-state>\n</data-source>' % (
            dossiers, json.dumps({"name": "Dossiers", "schema": recorded, "url": "collection://%s" % dossiers}))}))
        self.assertIs(schema["properties"]["Contacts"]["two_way"], False)
        one_way = [f for f in workspace.diff_database(resolved["databases"]["Dossiers"], schema, ids) if f["kind"] == "one-way"]
        self.assertEqual([f["property"] for f in one_way], ["Contacts"])

    def test_a_unique_id_is_stored_as_its_number(self):
        self.assertEqual(checks.stored_properties({"ID": "ITM-12"}, None, {"ID": "unique_id"}), {"ID": 12})
        self.assertEqual(checks.stored_properties({"ID": "12"}, None, {"ID": "unique_id"}), {"ID": 12})
        self.assertEqual(checks.stored_properties({"ID": 12}, None, {"ID": "unique_id"}), {"ID": 12})
        self.assertEqual(checks.stored_properties({"ID": None}, None, {"ID": "unique_id"}), {"ID": None})
        # Read three ways through the stand-in, then normalised as the session cache does.
        page = json.loads(self.notion.call("notion-create-pages", {"parent": {"data_source_id": self.items}, "pages": [{"properties": {"Name": "One"}}]}))["pages"][0]["id"]
        fetched = json.loads(re.search(r"<properties>\n(\{.*?\})\n</properties>", json.loads(self.notion.call("notion-fetch", {"id": page}))["text"], re.DOTALL).group(1))
        rows = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.items}}))["results"][0]
        sql = json.loads(self.notion.call("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + self.items],
                                                                                "query": 'SELECT * FROM "collection://%s"' % self.items}}))["results"][0]
        stored = [checks.stored_properties(checks._normalize_properties({"userDefined:ID": read["userDefined:ID"]}), None, {"ID": "unique_id"})
                  for read in (fetched, rows, sql)]
        self.assertEqual(stored, [{"ID": 1}] * 3)


class TestFormulasAndRollupsByStatement(unittest.TestCase):
    """The packs give each formula its expression and each rollup its DDL function; the statements
    are in the forms Notion accepted, rollups before formulas, the one never sent to Notion last."""

    def test_the_statements(self):
        import workspace
        from fixtures import PACKS
        resolved = workspace.resolved_pack("personal", workspace.default_modules("personal", PACKS), PACKS)
        tasks = dict(workspace.computed_statements(resolved["databases"]["Tasks"]))
        # Two statements Notion accepted on 03-12-2026.
        self.assertEqual(tasks["Parent dossier"], "ADD COLUMN \"Parent dossier\" ROLLUP('Dossiers', 'Parent dossier', 'show_original')")
        self.assertTrue(tasks["Free"].startswith("ADD COLUMN \"Free\" FORMULA('prop(\"Status\") == \"Ready\" and prop(\"Blocked by\").filter("))
        order = [(n, p) for n in workspace.build_order(resolved) for p, _s in workspace.computed_statements(resolved["databases"][n])]
        self.assertEqual(order[-1], ("Content", "Engagement rate"))
        self.assertEqual(workspace.computed_ddl({"type": "formula", "expression": "if(true, 'a', 'b')"}), "FORMULA('if(true, ''a'', ''b'')')")
        self.assertIsNone(workspace.computed_ddl({"type": "rollup", "relation": "Tasks", "function": "count not Complete"}))
        # A missing formula is a statement in /abrain:doctor's diff now, never "added by hand".
        live = {"properties": {"Name": {"type": "title"}}}
        found = {f["property"]: f for f in workspace.diff_database(resolved["databases"]["Tasks"], live, {})}
        self.assertEqual(found["Free"]["statement"], tasks["Free"])
        self.assertIn("made by a statement", found["Free"]["detail"])
        company = workspace.resolved_pack("company", workspace.default_modules("company", PACKS), PACKS)
        steps = workspace.hand_steps(company["databases"]["Projects"])
        self.assertTrue(any(s.startswith("Projects.Open tasks: the rollup") and "in the app" in s for s in steps))


class TestSkillsReadFreeAndKeepWindows(unittest.TestCase):
    """The skills read Free by a rows-mode formula filter, never build a view on it
    as if it worked, and the build never replaces a refused date window by another."""

    def test_the_wording(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent.parent
        tasks = (root / "reference" / "tasks.md").read_text(encoding="utf-8")
        self.assertIn('"propertyType": "formula", "resultFilter": {"type": "property", "property": "Free", "propertyType": "checkbox", '
                      '"operator": "checkbox_is", "value": {"type": "exact", "value": true}}', tasks)
        self.assertIn("rows mode", tasks)
        self.assertIn('the filter "Free is checked" is added in the app', tasks)
        build = (root / "skills" / "build-workspace" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("a refused relative date is reported, never replaced by another window", build)
        self.assertIn("never change a statement, a formula, a view's configure or a date window", build)  # no pack gives a unique-id prefix


class TestViewsAndWindows(unittest.TestCase):
    """Every pack view has its exact configure; a date window is said in words and written only in
    a form the DSL takes; the comparison sees what Notion did not keep."""

    def test_every_view_of_both_packs(self):
        import viewdsl
        import workspace
        from fixtures import PACKS
        seven = set(fake.RELATIVE_DATES)
        for pack in ("personal", "company"):
            resolved = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)
            for name in workspace.build_order(resolved):
                db = resolved["databases"][name]
                for view in workspace.view_specs(db, resolved):
                    where = "%s: %s, %s" % (pack, name, view["name"])
                    parsed = viewdsl.parse(view["dsl"])  # it reads
                    for prop in viewdsl.properties_named(view["dsl"]):
                        self.assertTrue(db["properties"].get(prop, {}).get("active"), where)
                        self.assertNotIn(db["properties"][prop]["type"], ("formula", "rollup"), where)  # silently empty: left for the app
                    leaves = []

                    def walk(node):
                        if node is None:
                            return
                        if node[0] == "leaf":
                            leaves.append(node)
                            return
                        for child in node[1]:
                            walk(child)
                    walk(parsed["filter"])
                    for _kind, prop, _op, value in leaves:
                        if db["properties"][prop]["type"] == "date" and value is not None:
                            self.assertIn(value, seven, where)  # never this_week (refused) nor a fixed date
                    shows = view["shows"].lower()
                    if any(word in shows for word in ("this week", "this month", "this year", " days")):
                        self.assertTrue(view.get("window"), where)  # the window it means, in words
                    if any(word in shows for word in ("this week", "this month", "this year")):
                        self.assertTrue(view.get("in_app"), where)  # the DSL cannot say a calendar window
                    if view["type"] == "board":
                        self.assertTrue(parsed["group"], where)
                    if view["type"] == "calendar":
                        self.assertTrue(parsed["calendar"], where)

    def test_the_comparison_sees_what_notion_did_not_keep(self):
        import viewdsl
        board = {"type": "board", "advancedFilter": {"type": "group", "operator": "and", "filters": [
            {"type": "property", "property": "Status", "propertyType": "status", "operator": "status_is_not", "value": {"type": "is_group", "value": "Complete"}}]},
            "groupBy": {"property": "Status", "hideEmptyGroups": False, "propertyType": "status", "groupBy": "option", "sort": {"type": "ascending"}}}
        self.assertEqual(viewdsl.differences('FILTER "Status" != "Complete"; GROUP BY "Status"', board), [])
        frontier = {"advancedFilter": {"type": "group", "operator": "and", "filters": []},
                    "sorts": [{"property": "Priority", "direction": "ascending"}, {"property": "Due", "direction": "ascending"}]}
        self.assertEqual(viewdsl.differences('SORT BY "Priority" ASC, "Due" ASC', frontier), [])
        self.assertEqual(viewdsl.differences('FILTER "Free" = TRUE; SORT BY "Priority" ASC, "Due" ASC', frontier),
                         ['its filter came back empty where "Free" = "true" was sent'])
        either = {"advancedFilter": {"type": "group", "operator": "or", "filters": [
            {"type": "property", "property": "Kind", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "A"}},
            {"type": "property", "property": "Kind", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "B"}}]}}
        self.assertEqual(viewdsl.differences('FILTER "Kind" IN ("B", "A")', either), [])
        self.assertEqual(viewdsl.differences('FILTER "Kind" IN ("A", "C")', either), ['its filter came back as ("Kind" = "A" OR "Kind" = "B") where ("Kind" = "A" OR "Kind" = "C") was sent'])
        week = {"advancedFilter": {"type": "group", "operator": "and", "filters": [
            {"type": "property", "property": "Done on", "propertyType": "date", "operator": "date_is_on_or_after", "value": {"type": "relative", "value": "one_week_ago"}}]}}
        self.assertEqual(viewdsl.differences('FILTER "Done on" >= "one_week_ago"', week), [])
        self.assertEqual(viewdsl.layout_only('CALENDAR BY "Due"; FILTER "Kind" = "Deadline"; SORT BY "Due" ASC', "calendar"), 'CALENDAR BY "Due"')
        self.assertEqual(viewdsl.layout_only('GROUP BY "Waiting on"', "table"), "")  # a table's grouping may be what was refused
        self.assertEqual(viewdsl.layout_only('COVER "Cover"', "gallery"), "")
        self.assertEqual(viewdsl.layout_only('FILTER "Status" != "Complete"; GROUP BY "Status"', "board"), 'GROUP BY "Status"')


class TestAResultOverTheLimit(unittest.TestCase):
    """A result over 50,000 characters reaches the hooks as Claude Code's "saved to a
    file" text (https://code.claude.com/docs/en/mcp#mcp-output-limits-and-warnings): read from
    that file, or else a call made smaller, never "no rows"."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.transcript = base / "projects" / "folder" / "session-1.jsonl"
        self.results = base / "projects" / "folder" / "another-session-id" / "tool-results"  # the folder may be another session's
        self.results.mkdir(parents=True)
        self.transcript.write_text("", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def replaced(self, path, characters=57182):
        return ("Error: result (%s characters) exceeds maximum allowed tokens. Output has been saved to %s. JSON with schema: "
                "{results: [{...}], has_more: boolean}\n- For targeted queries ...\n" % ("{:,}".format(characters), path))

    def test_read_from_the_file_or_refused(self):
        import notionread
        rows = {"results": [{"url": "https://app.notion.com/p/%s" % ("ab" * 16), "Name": "One"}], "has_more": False}
        saved = self.results / "mcp-notion-query-data-sources-1.txt"
        saved.write_text(json.dumps(rows), encoding="utf-8")
        text = self.replaced(saved)
        self.assertEqual(notionread.oversize(text), {"characters": 57182, "path": str(saved), "size": "57,182 characters", "wording": "token-limit"})
        self.assertEqual(notionread.oversize([{"type": "text", "text": text}])["characters"], 57182)
        self.assertIsNone(notionread.oversize(json.dumps({"text": "a page that quotes it: " + text})))  # only the whole result
        response, problem = notionread.full_result(text, str(self.transcript))
        self.assertIsNone(problem)
        self.assertEqual(notionread.parse_rows(response)[0][0][1]["Name"], "One")
        elsewhere = self.results.parent.parent.parent / "another-project" / "a-session" / "tool-results"
        elsewhere.mkdir(parents=True)
        (elsewhere / "x.txt").write_text(json.dumps(rows), encoding="utf-8")
        response, problem = notionread.full_result(self.replaced(elsewhere / "x.txt"), str(self.transcript))
        self.assertIsNone(response)
        self.assertIn("not in a tool-results folder of this session's project folder", problem)
        response, problem = notionread.full_result(self.replaced(self.results / "gone.txt"), str(self.transcript))
        self.assertIsNone(response)
        self.assertIn("cannot be read", problem)

    def persisted(self, path, size="57.8KB", preview="<page url=\"https://app.notion.com/p/%s\">" % ("ef" * 16)):
        """The other wording, as the model's tool result holds it (fixed words only; the preview is
        invented)."""
        return ("<persisted-output>\nOutput too large (%s). Full output saved to: %s\n\nPreview (first 2KB):\n%s\n...\n</persisted-output>"
                % (size, path, preview))

    def test_the_two_wordings_of_a_result_saved_to_a_file(self):
        """Claude Code words its replacement in two ways: "Error: result (N characters) exceeds maximum
        allowed tokens. Output has been saved to <path>" and "Output too large (NKB). Full output saved
        to: <path>" inside <persisted-output>. Both are a stub; both files are read back alike."""
        import notionread
        saved = self.results / "mcp-notion-notion-fetch-1.txt"
        saved.write_text("the whole page", encoding="utf-8")
        for text in (self.persisted(saved), self.persisted(saved).replace("<persisted-output>\n", "")):
            with self.subTest(text[:20]):
                self.assertEqual(notionread.oversize(text), {"characters": None, "path": str(saved), "size": "57.8KB", "wording": "too-large"})
                self.assertEqual(notionread.oversize(as_blocks(text))["wording"], "too-large")
                self.assertEqual(notionread.full_result(text, str(self.transcript)), ("the whole page", None))
        self.assertIsNone(notionread.oversize(json.dumps({"text": "a page that quotes it: " + self.persisted(saved)})))
        self.assertIsNone(notionread.oversize("Notes.\n" + self.persisted(saved)))  # only at the start of the whole result

    def test_what_the_model_saw_of_a_result(self):
        """``stubbed``: a result the model saw as a stub. Either wording; or, since a PostToolUse hook
        gets the tool's own output (https://code.claude.com/docs/en/hooks#posttoolbatch-input: "PostToolUse
        passes the tool's structured Output object"), a whole result longer than 50,000 characters,
        which Claude Code saves to a file whatever its token count
        (https://code.claude.com/docs/en/mcp#mcp-output-limits-and-warnings). As measured, a result
        the model sees as "Output too large" reaches PostToolUse whole."""
        import notionread
        saved = self.results / "x.txt"
        self.assertEqual(notionread.stubbed(self.replaced(saved))["wording"], "token-limit")
        self.assertEqual(notionread.stubbed(self.persisted(saved))["wording"], "too-large")
        whole = json.dumps({"metadata": {"type": "page"}, "text": "x" * 50001})
        seen = notionread.stubbed(whole)
        self.assertEqual((seen["wording"], seen["characters"], seen["size"]), ("over-limit", len(whole), "{:,} characters".format(len(whole))))
        self.assertEqual(notionread.stubbed(as_blocks("y" * 50001))["characters"], 50001)
        self.assertEqual(notionread.stubbed({"content": as_blocks("y" * 50001), "structuredContent": {"text": "y" * 50001}})["characters"], 50001)
        self.assertIsNone(notionread.stubbed("z" * 50000))                     # "longer than 50,000 characters"
        self.assertIsNone(notionread.stubbed(as_blocks("z" * 40476)))           # under the limit, read whole
        self.assertIsNone(notionread.stubbed(None))

    def test_the_commands_and_the_observer(self):
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        import runs
        import session
        from fixtures import PERSONAL, personal_binding
        state, bindings = Path(self.tmp.name) / "state", Path(self.tmp.name) / "bindings"
        binding = personal_binding(perimeter="An invented perimeter.")
        bindings.mkdir()
        (bindings / ("%s.json" % PERSONAL)).write_text(json.dumps(binding), encoding="utf-8")
        env = {"ABRAIN_STATE_DIR": str(state), "ABRAIN_BINDING_PATH": str(bindings), "CLAUDE_PLUGIN_OPTION_PERSONAL_CONNECTION": PERSONAL}
        runs.on_expand("doctor", "--connection %s" % PERSONAL, "s-big", None, env)
        tasks = binding["databases"]["Tasks"]["data_source_id"]
        hook = {"session_id": "s-big", "hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-query-data-sources" % PERSONAL,
                "tool_input": {"data": {"mode": "rows", "data_source_url": "collection://%s" % tasks, "limit": 100}},
                "tool_response": self.replaced(self.results / "gone.txt"), "transcript_path": str(self.transcript)}
        note = runs.on_tool(hook, env)
        self.assertIn("it is not an empty result", note)
        self.assertIn("data.limit 25", note)
        self.assertNotIn("0 row(s) read", note)
        note = runs.on_tool(hook, env)  # the same call, sent again as it was
        self.assertIn("do not make it again", note)
        self.assertNotIn("data.limit 25", note)
        fetched = dict(hook, tool_name="mcp__%s__notion-fetch" % PERSONAL, tool_input={"id": tasks})
        self.assertIn("a fetch gives one page whole, so the same call would say the same: do not make it again", runs.on_tool(fetched, env))
        row = "%s" % ("cd" * 16)
        saved = self.results / "mcp-big.txt"
        saved.write_text(json.dumps({"results": [{"url": "https://app.notion.com/p/%s" % row, "Name": "A task"}], "has_more": False}), encoding="utf-8")
        note = runs.on_tool(dict(hook, tool_response=self.replaced(saved)), env)
        self.assertIn("Read from the file Claude Code saved: 57,182 characters", note)
        self.assertIn("1 row(s) read", note)
        # The observer keeps the rows read from the file, and nothing from an unreadable one.
        hooks = Path(__file__).resolve().parent.parent.parent / "hooks"
        run_env = dict({k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}, **env)
        for response, kept in ((self.replaced(self.results / "gone.txt"), False), (self.replaced(saved), True)):
            proc = subprocess.run([sys.executable, "-I", "-B", str(hooks / "observe.py")], input=json.dumps(dict(hook, session_id="s-obs", tool_response=response)),
                                  capture_output=True, text=True, env=run_env, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(session.known_row("s-obs", PERSONAL, row, env) is not None, kept)


class TestTheSettingsBullets(unittest.TestCase):
    """A ``<word>`` in a bullet line is escaped; the JSON block is kept as written."""

    def test_round_trip(self):
        import notionread
        import workspace
        settings = workspace.merge_settings({}, pack="personal", perimeter="Private life, <perso> & brand", owner_user_id="ab" * 16)
        content = workspace.settings_markdown(settings)
        self.assertIn("- Perimeter: Private life, \\<perso> & brand", content)
        self.assertIn('"perimeter":"Private life, <perso> & brand"', content)
        notion = fake.Notion({})
        made = json.loads(notion.call("notion-create-pages", {"pages": [{"properties": {"title": "abrain settings"}, "content": content}]}))
        self.assertNotIn("warnings", made)  # no tag the parser does not know
        self.assertEqual(notionread.parse_settings(notion.call("notion-fetch", {"id": made["pages"][0]["id"]})), settings)


class TestTheDryRunNote(unittest.TestCase):
    """The build's dry run (and its first note) lists every view with its configure, what is made
    by statement, and the acts left in the app, whole: under the note limit, the next call never cut."""

    def test_both_packs(self):
        import tempfile
        import runs
        import workspace
        from fixtures import PACKS
        with tempfile.TemporaryDirectory() as tmp:
            env = {"ABRAIN_STATE_DIR": tmp, "ABRAIN_BINDING_PATH": tmp + "/b"}
            for pack in ("personal", "company"):  # with every column a workspace may have, the longest note
                modules = workspace.default_modules(pack, PACKS) + ["import"]
                resolved = workspace.resolved_pack(pack, modules, PACKS)
                dry = runs.on_expand("build-workspace", "--pack %s --connection x --modules %s --dry-run" % (pack, ",".join(modules)), "s-dry-" + pack, None, env)
                real = runs.on_expand("build-workspace", '--pack %s --connection x --parent %s --perimeter "p"' % (pack, "ab" * 16), "s-" + pack, None, env)
                for note in (dry, real):
                    self.assertLess(len(note), runs.LIMIT)
                    self.assertNotIn("not shown", note)
                self.assertTrue(real.endswith("Next: notion-get-self through x."))
                for name in workspace.build_order(resolved):
                    for view in workspace.view_specs(resolved["databases"][name], resolved):
                        self.assertIn("%s [%s%s]" % (view["name"], view["type"], (": " + view["dsl"]) if view["dsl"] else ""), dry)
                        if view.get("in_app"):
                            self.assertIn("%s, %s: %s" % (name, view["name"], view["in_app"]), dry)
                self.assertIn("Made by statement after every relation, one call each:", dry)
                self.assertIn("Left to the admin in the app, after the build: (1) %s" % ("the teamspace" if pack == "company" else "the wikis Brain manual, Main wiki"), dry)
                # Packs 3.0.0 declare the archive's carried relations (13 personal, 20 company with the confidential relations of 3.0.3): sent in calls of at most 12.
                self.assertIn("The most statements one call sends: 12 (12 measured on 03-12-2026", dry)
                self.assertIn("(Timeline / Evidence: %d in 2 calls" % (13 if pack == "personal" else 20), dry)


class TestTheShapeCheck(Workspace):
    """The shape check reads a unique id, a formula, a rollup, a board and a refusal,
    and one sample's failure does not stop the others."""

    def test_new_kinds_refusals_and_a_failing_sample(self):
        import shape_check
        import tempfile
        from pathlib import Path
        self.update(self.items, 'ADD COLUMN "Free" FORMULA(\'prop("Stage") == "Open"\'); ADD COLUMN "Folder kind" ROLLUP(\'Folders\', \'Kind\', \'show_original\')')
        configure = 'FILTER "Stage" != "Complete"; GROUP BY "Stage"'
        board = self.notion.call("notion-create-view", {"database_id": self.items_db, "data_source_id": "collection://" + self.items, "name": "Board",
                                                        "type": "board", "configure": configure})
        try:
            self.notion.call("notion-create-view", {"database_id": self.items_db, "data_source_id": "collection://" + self.items, "name": "Week",
                                                    "type": "table", "configure": 'FILTER "Due" = "this_week"'})
        except ValueError as error:
            refused = str(error)
        with tempfile.TemporaryDirectory() as tmp:
            saved = {
                "fetch-data-source-items.hook.json": {"tool_input": {}, "tool_response": self.notion.call("notion-fetch", {"id": "collection://" + self.items})},
                "fetch-database-items.hook.json": {"tool_input": {}, "tool_response": self.notion.call("notion-fetch", {"id": self.items_db})},
                "x-create-view-board.hook.json": {"tool_input": {"configure": configure, "type": "board"}, "tool_response": board},
                "refused-create-view-week.json": {"tool_input": {}, "error": refused},
                "fetch-database-broken.hook.json": {"tool_input": {}, "tool_response": json.dumps({"text": '<database url="{{x}}"><views><view url="{{view://%s}}">\n'
                                                                                                         '{"type":"board","name":"B"}\n</view></views></database>' % new_id("e1e1")})},
                "oversize-query.json": {"tool_input": {}, "tool_response": "Error: result (60,000 characters) exceeds maximum allowed tokens."},
            }
            for name, data in saved.items():
                Path(tmp, name).write_text(json.dumps(data), encoding="utf-8")
            lines, differs = shape_check.compare(tmp)
        by_name = {line.split(":", 1)[0]: line for line in lines if not line.startswith("  ")}
        self.assertTrue(by_name["fetch-data-source-items"].endswith("same"), lines)
        self.assertTrue(by_name["fetch-database-items"].endswith("same"), lines)
        self.assertTrue(by_name["x-create-view-board"].endswith("same"), lines)
        self.assertTrue(by_name["refused-create-view-week"].endswith("same"), lines)
        self.assertIn("not compared", by_name["oversize-query"])
        self.assertIn("the stand-in failed", by_name["fetch-database-broken"])  # a board with no grouping, and the others still ran
        self.assertTrue(differs)
        self.assertEqual(lines[-1], "Counts: same 4, differs 0, failed 1, not compared 1.")


if __name__ == "__main__":
    unittest.main()
