"""A whole build, replayed against the stand-in.

A pack is built from an empty workspace exactly as ``/abrain:build-workspace`` runs it: the test
plays the model, reads each note of the plugin's hook, makes the call the note names after
"Next" with the values it gives, and hands the stand-in's result to the hooks as Claude Code
does (the guard before a write, ``hooks/command.py`` after, the result as the JSON string a hook
receives). The stand-in (``fake_notion_mcp.Notion``) keeps the workspace: it parses the DDL with the
grammar of Notion's tool descriptions, makes the two-way relations and Notion's own "Default view",
and answers in the recorded structures (a view's filter as Notion echoes it, a refusal as Notion
words it; a refused call reaches the hooks as a PostToolUseFailure event). Then ``/abrain:connect``
writes the binding from the settings page the build wrote, and ``/abrain:doctor`` compares the live workspace with the
pack: clean, once the admin's hand steps the closing note lists (the formulas and rollups the
pack gives no DDL for) are made. Every view is made with the pack's exact
configure, and the test checks each one holds it.

No call reaches Notion; bindings and session state live in temporary folders.
"""

import contextlib
import copy
import io
import json
import os
import re
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixtures import ARCHIVE, COMPANY, PACKS, PERSONAL, checks, new_id  # noqa: F401  (fixtures puts lib/ on the path)
import fake_notion_mcp as fake  # noqa: E402
import hookrun  # noqa: E402
import notionread  # noqa: E402
import packyaml  # noqa: E402
import session  # noqa: E402
import workspace  # noqa: E402

HOOKS = Path(__file__).resolve().parent.parent.parent / "hooks"
NOTE_LIMIT = 10000  # above it, Claude Code hands a hook's text to the model as a file and a preview
PERIMETER = "the owner's personal workspace: household papers, a music course, the garden and a cycling club."
WRITES = {"notion-create-database", "notion-update-data-source", "notion-create-pages", "notion-update-page", "notion-create-view", "notion-update-view"}
COMMAND_TOOLS = {"notion-get-self", "notion-get-groups", "notion-search", "notion-fetch", "notion-query-data-sources",
                 "notion-create-database", "notion-update-data-source", "notion-create-pages", "notion-update-page",
                 "notion-create-view", "notion-update-view"}
FAILURE_TOOLS = {"notion-create-database", "notion-update-data-source", "notion-create-view", "notion-update-view", "notion-create-pages", "notion-update-page"}
# The tools whose result observe.py receives, read from hooks.json: without the reads, the guard refuses here what it lets pass in a session.
OBSERVED = {"notion-" + tool for hook in json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
            if hook["hooks"][0]["args"][-1].endswith("observe.py") and "notion-" in hook["matcher"]
            for tool in hook["matcher"].split("notion-(", 1)[1].split(")", 1)[0].split("|")}
ICON = re.compile(r'the icon "([^"]+)"')
VIEW_LINE = re.compile(r"^- (.+?): type (\w+); (?:configure `(.*?)`|no configure)")
TEMPLATE_VIEW = re.compile(r"^- view (.+?): data_source_id (collection://[0-9a-f-]{36}), type (\w+), configure `(.*?)`$")
UPDATE_LINE = re.compile(r"^- (.+?) \(view://([0-9a-f-]{36})\): notion-update-view with configure `(.*?)`")


def runs_module():
    import runs
    return runs


def starttext_module():
    import starttext
    return starttext


_load_file_once = hookrun.parsed_once(packyaml.load_file)  # some 190 hook calls per build, each reading both packs
_read_json_once = hookrun.parsed_once(session._read_json)       # and the build's record: thousands of reads of the same small files


class Replay(unittest.TestCase):
    pack = "personal"
    connection = PERSONAL
    modules = ()  # beyond the pack's default ones: "import", for a test that plays a workspace built before that module existed
    real_process = False  # True: every hook runs in a process of its own (hookrun.py), as Claude Code runs it

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.binding_dir, self.state_dir, self.project = base / "bindings", base / "state", base / "project"
        self.project.mkdir()
        self.session_id = "replay-" + os.urandom(4).hex()
        self.owner, self.workspace_id = new_id("a0a0"), new_id("9a9a")
        self.notion = fake.Notion({"self": {"workspace": {"id": self.workspace_id, "name": "Example"},
                                            "user": {"type": "person", "id": self.owner, "name": "Example Owner", "email": "owner@example.org"}}})
        made = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Home"}}]}))
        self.parent = made["pages"][0]["id"]
        self.resolved = workspace.resolved_pack(self.pack, workspace.default_modules(self.pack, PACKS) + list(self.modules), PACKS)
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    # -- the harness: hooks run as Claude Code runs them
    def env(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}
        env.update(ABRAIN_BINDING_PATH=str(self.binding_dir), ABRAIN_STATE_DIR=str(self.state_dir), CLAUDE_PROJECT_DIR=str(self.project),
                   CLAUDE_PLUGIN_OPTION_COMPANY_CONNECTION=COMPANY, CLAUDE_PLUGIN_OPTION_PERSONAL_CONNECTION=PERSONAL)
        return env

    def hook_in_process(self, script, payload):
        """The hook script run as ``__main__`` in this process, with the environment, stdin and stdout a
        Claude Code run gives it, and its exit code: the same code, without the ~0.1 s a new interpreter
        costs per call (about 190 calls per build). The process boundary itself stays covered by
        test_hooks.py and test_commands.py, and by the first-build test, which sets ``real_process``."""
        out, err, path, code = io.StringIO(), io.StringIO(), list(sys.path), 0
        with mock.patch.dict(os.environ, self.env(), clear=True), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                mock.patch.object(packyaml, "load_file", _load_file_once), mock.patch.object(session, "_read_json", _read_json_once), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                runpy.run_path(str(HOOKS / script), run_name="__main__")
            except SystemExit as stop:
                code = stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
            finally:
                sys.path[:] = path
        return code, out.getvalue(), err.getvalue()

    def hook(self, script, payload):
        payload = dict(payload, session_id=self.session_id, cwd=str(self.project))
        if self.real_process:
            proc = hookrun.run(HOOKS / script, json.dumps(payload), self.env())
            returncode, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
        else:
            returncode, stdout, stderr = self.hook_in_process(script, payload)
        self.assertEqual(returncode, 0, stderr)
        if not stdout.strip():
            return ""
        out = json.loads(stdout)["hookSpecificOutput"]
        return out.get("additionalContext") or out.get("permissionDecisionReason") or ""

    def typed(self, command, args=""):
        self.hook("observe.py", {"hook_event_name": "UserPromptExpansion", "command_name": "abrain:" + command, "command_args": args})
        return self.note(self.hook("command.py", {"hook_event_name": "UserPromptExpansion", "command_name": "abrain:" + command,
                                                  "command_args": args, "prompt": "/abrain:%s %s" % (command, args)}))

    def call(self, tool, args):
        """One Notion call: the guard, the stand-in, then the command hook on its result, or on its
        refusal (a PostToolUseFailure event carrying the error, as Claude Code sends it)."""
        name = "mcp__%s__%s" % (self.connection, tool)
        if tool in WRITES:
            verdict = self.hook("guard.py", {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": args})
            self.assertEqual(verdict, "", "the guard objected to %s: %s" % (tool, verdict))
        try:
            result = self.notion.call(tool, args)
        except ValueError as error:
            self.calls.append((tool + " (refused)", args))
            if tool not in FAILURE_TOOLS:
                raise
            return self.note(self.hook("command.py", {"hook_event_name": "PostToolUseFailure", "tool_name": name, "tool_input": args,
                                                      "error": str(error), "mcp_server": {"name": self.connection}}))
        self.calls.append((tool, args))
        if tool in OBSERVED:  # what the session then knows of the page
            self.hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": name, "tool_input": args, "tool_response": result,
                                     "mcp_server": {"name": self.connection}})
        if tool not in COMMAND_TOOLS:
            return ""
        return self.note(self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": name, "tool_input": args,
                                                  "tool_response": result, "mcp_server": {"name": self.connection}}))

    def note(self, text):
        self.assertLess(len(text), NOTE_LIMIT, "a note Claude would get as a file: %s" % text[:300])
        self.assertNotIn("more line(s) not shown", text)
        return text

    # -- the model's part: read the note, make the call it names
    def database_ids(self, note):
        """name -> database id, from the note that lists the databases to fetch for their views."""
        listing = note.split("records its views", 1)[1].split("): ", 1)[1] if "records its views (" in note else note.split("Next, once these views are made", 1)[1]
        return {name: db for db, name in re.findall(r"([0-9a-f]{8}-[0-9a-f-]{27}) \(([^)]+)\)", listing)}

    def make_views(self, note, limit=None):
        """Every view the note lists: made with notion-create-view (name, type and configure as
        given), or reconfigured with notion-update-view; returns how many were made."""
        where = re.search(r"database_id ([0-9a-f-]{36}) and data_source_id (collection://[0-9a-f-]{36})", note)
        made = 0
        for line in note.splitlines():
            update = UPDATE_LINE.match(line)
            if update:
                self.call("notion-update-view", {"view_id": "view://" + update.group(2), "configure": update.group(3)})
                continue
            match = VIEW_LINE.match(line)
            if not match or not where:
                continue
            if limit is not None and made >= limit:
                break
            args = {"database_id": where.group(1), "data_source_id": where.group(2), "name": match.group(1), "type": match.group(2)}
            if match.group(3):
                args["configure"] = match.group(3)
            note_back = self.call("notion-create-view", args)
            made += 1
            layout = re.search(r"Make it now with its layout only: notion-create-view named (.+?), type (\w+), (?:configure `(.*?)`|no configure)\.", note_back)
            if layout:  # the hook's answer to a refused view: made again with its layout only
                args = dict(args, configure=layout.group(3)) if layout.group(3) else {k: v for k, v in args.items() if k != "configure"}
                self.call("notion-create-view", args)
        return made

    def fill_template(self, note, limit=None):
        """The calls a template's note lists, in order; ``limit``: only the first ones, as a stopped session makes them."""
        page = re.search(r"the page ([0-9a-f-]{36}): these calls", note).group(1)
        for line in [l for l in note.splitlines() if l.startswith("- ")][:limit]:
            view = TEMPLATE_VIEW.match(line)
            if view:
                note = self.call("notion-create-view", {"parent_page_id": page, "data_source_id": view.group(2), "name": view.group(1),
                                                        "type": view.group(3), "configure": view.group(4)})
            else:
                note = self.call("notion-update-page", {"page_id": page, "command": "insert_content", "position": {"type": "end"},
                                                        "allow_async": False, "content": line[len("- text: "):]})
        return note

    def fetch_views(self, note):
        for name, db in self.database_ids(note).items():
            note = self.call("notion-fetch", {"id": db})
        return note

    def step(self, note):
        """Make the call the note names after "Next"; returns the next note."""
        if re.search(r"^Views of .+ \(\d+ of \d+ databases with views\)", note, re.MULTILINE) or re.search(r"^These views of .+ are not as the pack gives them", note, re.MULTILINE):
            self.make_views(note)
            return self.fetch_views(note)
        if re.search(r"^This pack adds to .+ the views below", note, re.MULTILINE):
            self.make_views(note)
            return self.call("notion-fetch", {"id": re.search(r"notion-fetch ([0-9a-f-]{36})", note.rsplit("Next, ", 1)[1]).group(1)})
        if "Next, once these views are made" in note or "Next, once the views are made" in note:
            return self.fetch_views(note)
        starts = [m.start() for m in re.finditer(r"(?m)^Next", note)]  # a line that starts with "Next" (a DDL may name "Next step")
        self.assertTrue(starts, "a note with no call to make: %s" % note[:500])
        nxt = note[starts[-1]:]
        if nxt.startswith("Next, the page templates"):
            return self.call("notion-create-pages", {
                "parent": {"type": "data_source_id", "data_source_id": nxt.split("under the data_source_id ", 1)[1].split(",", 1)[0]},
                "allow_async": False, "pages": [{"as_template": True, "icon": ICON.search(nxt).group(1), "content": nxt.split("and the content:\n", 1)[1],
                                                 "properties": json.loads(nxt.split("the properties ", 1)[1].split(" and the content:", 1)[0])}]})
        if nxt.startswith("Next, in the template"):
            return self.fill_template(nxt)
        if "for its live schema: " in nxt:  # a run on a workspace already built reads its databases first
            for ident in re.findall(r"([0-9a-f-]{36}) \(", nxt.split(": beyond the pack", 1)[0]) if ": beyond the pack" in nxt else ():
                self.call("notion-fetch", {"id": ident})
            for ds in re.findall(r"collection://([0-9a-f]{32})", nxt.split("for its live schema: ", 1)[1]):
                note = self.call("notion-fetch", {"id": "collection://" + ds})
            return note
        if nxt.startswith("Next: notion-fetch each of these") and "for its icon" in nxt:
            for ident in re.findall(r"([0-9a-f-]{36}) \(", nxt.split("): ", 1)[1]):
                note = self.call("notion-fetch", {"id": ident})
            return note
        if nxt.startswith("Next: the icons the pack gives"):
            for ident, icon in re.findall(r'^- .+?: page_id ([0-9a-f-]{36}), icon "([^"]+)"$', nxt, re.MULTILINE):
                note = self.call("notion-update-page", {"page_id": ident, "command": "update_properties", "icon": icon, "allow_async": False})
            return note
        if nxt.startswith("Next: notion-update-page through") and "command update_properties, icon" in nxt:
            ident = nxt.split("page_id ", 1)[1].split(",", 1)[0]
            icon = nxt.split('icon "', 1)[1].split('"', 1)[0]
            return self.call("notion-update-page", {"page_id": ident, "command": "update_properties", "icon": icon, "allow_async": False})
        if "notion-get-self" in nxt:
            return self.call("notion-get-self", {})
        if "notion-search" in nxt:
            scope = re.search(r'"page_url" set to ([0-9a-f-]{32,36})', nxt)
            return self.call("notion-search", dict({"query": workspace.SETTINGS_TITLE}, **({"page_url": scope.group(1)} if scope else {})))
        if nxt.startswith("Next: notion-query-data-sources through"):
            return self.call("notion-query-data-sources", {"data": json.JSONDecoder().raw_decode(nxt[nxt.index("{"):])[0]})
        if "notion-get-groups" in nxt:
            return self.call("notion-get-groups", {"query": nxt.split('query "', 1)[1].split('"', 1)[0]})
        if nxt.startswith("Next, the label"):
            for line in [l for l in nxt.splitlines() if l.startswith("- ")]:
                note = self.call("notion-update-data-source", json.loads(line[line.index("{"):]))
            return note
        if "notion-create-database" in nxt:
            title = nxt.split('with title "', 1)[1].split('"', 1)[0]
            parent = nxt.split("parent page_id ", 1)[1].split(",", 1)[0]
            ddl = nxt.split("and schema:\n", 1)[1].split("\n", 1)[0]
            said = re.search(r'the description "([^"]+)"', nxt.split("and schema:\n", 1)[0])
            return self.call("notion-create-database", dict({"title": title, "parent": {"type": "page_id", "page_id": parent}, "schema": ddl},
                                                            **({"description": said.group(1)} if said else {})))
        if "notion-update-data-source" in nxt:
            ds = nxt.split("data_source_id collection://", 1)[1].split(")", 1)[0]
            if 'with the title "' in nxt:  # a database an earlier pack named otherwise: its title, no statements
                return self.call("notion-update-data-source", {"data_source_id": ds, "title": nxt.split('with the title "', 1)[1].split('"', 1)[0]})
            statements = re.split(r"with the statements?:\n", nxt, maxsplit=1)[1].split("\n", 1)[0]
            return self.call("notion-update-data-source", {"data_source_id": ds, "statements": statements})
        if "notion-fetch" in nxt:
            return self.call("notion-fetch", {"id": re.search(r"notion-fetch ((?:collection://)?[0-9a-f-]{32,36})", nxt).group(1)})
        if "notion-create-pages" in nxt:
            self.assertIn('"allow_async": false', nxt)  # the page's id is needed: never in the background
            if "under the data_source_id " in nxt:
                ds = nxt.split("under the data_source_id ", 1)[1].split(",", 1)[0]
                props = json.loads(nxt.split("the properties ", 1)[1].split("\n", 1)[0].rstrip("."))
                row = {"properties": props}
                if ICON.search(nxt):
                    row["icon"] = ICON.search(nxt).group(1)
                return self.call("notion-create-pages", {"parent": {"type": "data_source_id", "data_source_id": ds},
                                                         "pages": [row], "allow_async": False})
            parent = re.split(r"under the (?:parent )?page_id ", nxt, maxsplit=1)[1].split(",", 1)[0]  # 3.0.5: the settings page in « Agents »
            title = nxt.split('with the title "', 1)[1].split('"', 1)[0]
            page = {"properties": {"title": title}}
            if ICON.search(nxt.split("\n", 1)[0]):
                page["icon"] = ICON.search(nxt.split("\n", 1)[0]).group(1)
            if "and the content:\n" in nxt:
                page["content"] = nxt.split("and the content:\n", 1)[1].split("\nThe settings are incomplete", 1)[0]
            elif 'and the content "' in nxt:
                page["content"] = nxt.split('and the content "', 1)[1].rsplit('"', 1)[0]
            return self.call("notion-create-pages", {"parent": {"type": "page_id", "page_id": parent}, "pages": [page], "allow_async": False})
        if "notion-update-page" in nxt and "command insert_content" in nxt:  # 3.0.5: a container's callout, at its start
            page = nxt.split("on the page ", 1)[1].split(",", 1)[0]
            return self.call("notion-update-page", {"page_id": page, "command": "insert_content", "allow_async": False,
                                                    "position": {"type": "start"}, "new_str": nxt.split("and content:\n", 1)[1]})
        if "notion-update-page" in nxt:
            page = nxt.split("on the page ", 1)[1].split(",", 1)[0]
            args = {"page_id": page, "command": "replace_content", "allow_async": False, "new_str": nxt.split("with new_str:\n", 1)[1]}
            if ICON.search(nxt.split("\n", 1)[0]):
                args["icon"] = ICON.search(nxt.split("\n", 1)[0]).group(1)
            return self.call("notion-update-page", args)
        self.fail("a note with no call to make: %s" % note[:500])

    def build(self, note, until=None, steps=600):
        while "The settings page is written" not in note:
            if until and until in note:
                return note
            steps -= 1
            self.assertGreater(steps, 0, "the build does not end: %s" % note[:500])
            note = self.step(note)
        return note

    def build_args(self):
        return '--pack %s --connection %s --parent %s --perimeter "%s"' % (self.pack, self.connection, self.parent, PERIMETER)

    def first_args(self):
        """The first build's line: with --modules when the test plays a workspace that holds more than the defaults."""
        return self.build_args() + (" --modules " + ",".join(self.resolved["modules_on"]) if self.modules else "")

    def settings_row(self):
        return next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)

    def settings(self):
        return notionread.parse_settings(self.settings_row()["content"])

    def built_with(self, version, **changes):
        """The settings page as an earlier pack left it: its version, and no word of the module ``import``, which it did not know."""
        held = dict(self.settings(), pack_version=version, **changes)
        held["modules"] = [m for m in held["modules"] if m != "import"]
        held.pop("first_pack_version", None)
        self.settings_row()["content"] = workspace.settings_markdown(held)
        return held

    def again(self, args=None):
        """The build typed again, in a new session: its last note."""
        self.calls, self.session_id = [], "replay-again-" + os.urandom(4).hex()
        return self.build(self.typed("build-workspace", self.build_args() if args is None else args))

    def written(self):
        return [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]

    # -- after the build
    def hand_steps(self):
        """The admin's acts in the app the closing note lists: the formulas and rollups the pack
        gives no DDL for (Open tasks, Progress), and the Inbox's Dropped by. One the pack gives a DDL for is the build's,
        never added here: a build that did not make it fails the check."""
        for ds_id, entry in self.notion.schemas.items():
            db = self.resolved["databases"].get(entry["name"])
            for spec in (db or {}).get("properties", {}).values():
                if (spec.get("active") and not spec.get("generated") and spec["type"] in ("formula", "rollup", "created_by") and not workspace.computed_ddl(spec)
                        and spec.get("asked") is not False and spec["name"] not in entry["schema"]):
                    entry["schema"][spec["name"]] = {"type": spec["type"]}

    def views_hold_their_configure(self):
        """Every pack view of every database, made once, holding the filter, sorts and grouping of
        its configure as the stand-in echoes them (Notion's forms of 03-12-2026)."""
        import viewdsl
        for name in workspace.build_order(self.resolved):
            _ds, entry = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == name)
            for view in workspace.view_specs(self.resolved["databases"][name], self.resolved):
                held = [v for v in entry["views"] if v["name"] == view["name"]]
                self.assertEqual(len(held), 1, "%s, %s" % (name, view["name"]))
                body = json.loads(fake._view_body(held[0], entry, _ds))
                self.assertEqual(viewdsl.differences(view["dsl"], body), [], "%s, %s" % (name, view["name"]))
                self.assertEqual(held[0]["type"], view["type"], "%s, %s" % (name, view["name"]))

    def icons_hold(self):
        """The parent page, the pages and the catch-all row of the build hold the pack's icon in the
        stand-in; no database does: the hosted tool keeps none, so the build
        never sends one and lists them for the admin."""
        for name in workspace.build_order(self.resolved):
            _ds, entry = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == name)
            self.assertIsNone(entry.get("icon"), name)
        self.no_icon_call_on_a_database()
        self.assertEqual(self.notion.page(self.parent)[1].get("icon"), self.resolved["parent_page"]["icon"])
        titles = {workspace.SETTINGS_TITLE: "settings", workspace.README_TITLE: "readme"}
        for _p, row in self.notion.rows.items():
            name = titles.get(row.get("title"))
            if name is None and not row.get("data_source_id") and row.get("parent_page_id") and checks.normalize_id(row["parent_page_id"]) == checks.normalize_id(self.parent):
                name = "wiki"
            if name:
                self.assertEqual(row.get("icon"), self.resolved["pages"][name]["icon"], name)
        catch = self.resolved["catch_all"]
        row = next(r for r in self.notion.rows.values() if r.get("database") == catch["database"] and r.get("title") == catch["row"])
        self.assertEqual(row.get("icon"), checks.row_icon(self.resolved, catch["database"], catch["row"]))
        access = (row.get("properties") or {}).get("Access") or []
        self.assertEqual(bool(access), bool(self.resolved["levels"].get("access_property")))  # the company build gives the catch-all its Access
        for value in access:  # in the one form Notion takes
            self.assertRegex(value, r"^(user://|space_permission_group-)[0-9a-f]{8}-[0-9a-f]{4}-")

    def no_icon_call_on_a_database(self):
        """No notion-update-page ever named a database's id (its icon is the admin's to set)."""
        ids = {checks.normalize_id(e["database_id"]) for e in self.notion.schemas.values() if e.get("database_id")}
        sent = [a for t, a in self.calls if t.startswith("notion-update-page") and checks.normalize_id(str(a.get("page_id"))) in ids]
        self.assertEqual(sent, [])

    def database_icons_line(self, note):
        """The closing note's one line for the databases' icons: every database and its emoji."""
        lines = [l for l in note.split(". ") + note.splitlines() if "Database icons, set by the admin" in l]
        self.assertTrue(lines, note[-1500:])
        line = lines[0][lines[0].index("Database icons"):]
        for name in workspace.build_order(self.resolved):
            icon = self.resolved["databases"][name]["icon"]
            # 3.0.5: a native icon is named as the app's Icons tab shows it, « timeline gray »
            native = checks.NATIVE_ICON.match(icon)
            self.assertIn("%s %s" % (name, "%s %s" % native.groups() if native else icon), line)
        self.assertNotIn("notion-import", note)  # no tool outside the plugin is named
        return line

    def connect(self):
        note = self.typed("connect", "--connection %s" % self.connection)
        self.assertIn("binds %s" % self.connection, note)
        self.call("notion-get-self", {})
        found = json.loads(self.notion.call("notion-search", {"query": workspace.SETTINGS_TITLE}))
        pages = [r for r in found["results"] if r["title"] == workspace.SETTINGS_TITLE]
        self.assertEqual(len(pages), 1)
        note = self.call("notion-fetch", {"id": pages[0]["id"]})
        registry = note.split("the Agents registry is collection://", 1)[1].split(".", 1)[0]
        return self.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + registry, "limit": 100}})

    def check(self):
        """Every read the check's first note lists, then the rows of each record database: the notes."""
        first = self.typed("doctor", "--connection %s" % self.connection)
        reads = first.split("Reads through %s, each answered by the hook: " % self.connection, 1)[1]
        notes = [self.call("notion-get-self", {})]
        settings_page = re.search(r"notion-fetch ([0-9a-f]{32}) \(the settings page\)", reads).group(1)
        notes.append(self.call("notion-fetch", {"id": settings_page}))
        for db, name in re.findall(r"notion-fetch ([0-9a-f-]{32,36}) \(([^:;]+): schema, views\)", reads):  # a name may hold a bracket ("Memory archive (old OS)")
            notes.append(self.call("notion-fetch", {"id": db}))
        for page in re.findall(r"notion-fetch ([0-9a-f-]{36}) \([^:;]+: its (?:icon|properties)\)", reads.split("Then the rows of each record database", 1)[0]):
            notes.append(self.call("notion-fetch", {"id": page}))
        for page in re.findall(r"notion-fetch ([0-9a-f-]{36}) \(the parent page: its icon\)", "\n".join(notes)):
            notes.append(self.call("notion-fetch", {"id": page}))
        for name, ds in re.findall(r"([A-Z][A-Za-z ]+) \(collection://([0-9a-f]{32})\)", reads.split("Then the rows of each record database", 1)[1]):
            note = self.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + ds, "limit": 100}})
            notes.append(note)
            for page in re.findall(r"[0-9a-f-]{36}", note.split("on a sample: notion-fetch ", 1)[1] if "on a sample: notion-fetch " in note else ""):
                notes.append(self.call("notion-fetch", {"id": page}))
        return first, notes


class TestFirstBuildReplay(Replay):
    def test_a_pack_built_from_empty_then_connect_then_a_clean_check(self):
        self.real_process = True  # the one build whose every hook is a real process
        note = self.typed("build-workspace", self.build_args())
        self.assertIn("Next: notion-get-self", note)
        note = self.build(note)
        self.assertIn("(1) the containers « Hubs », « Agents »", note)
        self.assertNotIn("the teamspace and its members", note)  # one member: nobody's reading to settle
        order = workspace.build_order(self.resolved)
        # Every database made once, from the pack's DDL, in the build order; its views as the pack names them.
        made = [args["title"] for tool, args in self.calls if tool == "notion-create-database"]
        self.assertEqual(made, order)
        views = [args["name"] for tool, args in self.calls if tool == "notion-create-view" and "database_id" in args]
        self.assertEqual(sorted(views), sorted(v for n in order for v, _ in workspace.views_of(self.resolved["databases"][n], self.resolved)))
        self.views_hold_their_configure()
        self.icons_hold()
        self.assertNotIn("these icons", note)
        self.assertFalse([t for t, _a in self.calls if t.endswith("(refused)")])
        # Every formula and rollup the pack gives a DDL for, made by statement, each alone, after every relation.
        computed = [(n, p) for n in order for p, _s in workspace.computed_statements(self.resolved["databases"][n])]
        self.assertTrue(computed)
        for name, prop in computed:
            _ds, entry = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == name)
            self.assertIn(prop, entry["schema"], "%s.%s" % (name, prop))
        updates = [a["statements"] for t, a in self.calls if t == "notion-update-data-source" and "statements" in a]
        first_computed = next(i for i, text in enumerate(updates) if "FORMULA(" in text or "ROLLUP(" in text)
        self.assertFalse(any("RELATION(" in text for text in updates[first_computed:]))
        self.assertTrue(all(text.count("ADD COLUMN") == 1 for text in updates[first_computed:]))
        self.assertIn("FORMULA(", updates[-1])  # the one never sent before, last (Engagement rate)
        # The closing note lists the views' parts left for the app and the rollups to look at.
        self.assertIn("Tasks, Frontier: filter Free is checked", note)
        self.assertIn("Tasks, Done this week: filter Done on is within this week (this calendar week)", note)
        self.assertIn('Parent dossier: open the rollup and check that its calculation is "show original"', note)
        # Every page create asked for its result in the foreground, and its id was recorded one to one.
        self.assertTrue(all(args.get("allow_async") is False for tool, args in self.calls if tool == "notion-create-pages"))
        settings_rows = [(p, r) for p, r in self.notion.rows.items() if r.get("title") == workspace.SETTINGS_TITLE]
        self.assertEqual(len(settings_rows), 1)
        settings = notionread.parse_settings(settings_rows[0][1]["content"])
        self.assertEqual(workspace.settings_problems(settings, PACKS), [])
        catch = self.resolved["catch_all"]
        catch_rows = [p for p, r in self.notion.rows.items() if r.get("database") == catch["database"] and r.get("title") == catch["row"]]
        self.assertEqual([checks.normalize_id(p) for p in catch_rows], [checks.normalize_id(settings["catch_all"]["page_id"])])
        sent = [p["properties"] for t, a in self.calls if t == "notion-create-pages" for p in a["pages"] if catch["row"] in p["properties"].values()]
        self.assertEqual([p.get("Written by") for p in sent], ["Agent"])
        for name in order:
            ds_id, entry = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == name)
            self.assertEqual(settings["databases"][name]["data_source_id"], checks.normalize_id(ds_id), name)
            self.assertEqual(settings["databases"][name]["database_id"], checks.normalize_id(entry["database_id"]), name)
            # Its own views, Notion's "Default view" among them.
            self.assertEqual(sorted(settings["databases"][name]["view_ids"]), sorted(checks.normalize_id(v["id"]) for v in entry["views"]), name)

        note = self.connect()
        self.assertIn("The binding of %s is written" % self.connection, note)
        binding, errors = session.load_bindings(self.binding_dir)
        self.assertEqual(errors, {})
        self.assertEqual(sorted(binding[self.connection]["databases"]), sorted(order))
        self.assertEqual(workspace.binding_problems(binding[self.connection], PACKS), [])

        # Before the admin's hand steps, the only differences are the properties the pack gives no DDL for.
        _first, notes = self.check()
        text = "\n".join(notes)
        differences = set(re.findall(r"^- (.+?) \((formula|rollup|created_by)\) is missing; added by hand$", text, re.MULTILINE))
        expected = {(s["name"], s["type"]) for n in order for s in self.resolved["databases"][n]["properties"].values()
                    if s.get("active") and not s.get("generated") and s["type"] in ("formula", "rollup", "created_by") and not workspace.computed_ddl(s)}
        self.assertEqual(differences, expected)
        self.assertEqual(len(re.findall(r"^- ", text, re.MULTILINE)), len(expected))

        self.hand_steps()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertIn("the connection reaches the bound workspace as the bound user", text)
        self.assertIn("the binding matches the settings page", text)
        for name in order:
            self.assertIn("abrain doctor, %s, %s: the live database matches the pack." % (self.connection, name), text)
            self.assertRegex(text, r"abrain doctor, %s, %s: its \d+ view\(s\) are the binding's\." % (re.escape(self.connection), re.escape(name)))
        for word in ("difference", "stale", "does not list", "no longer has", "in the trash", "missing a required field", "not in the pack", "one-way"):
            self.assertNotIn(word, text)

    def test_a_search_through_the_plugins_search_server_is_not_read_by_a_command(self):
        """The plugin's search server loads upfront and names its workspace in an argument.
        A search through it while a command runs is the session's own: the command's hook reads only
        its connection's results, so such a search changes nothing of the run."""
        note = self.typed("build-workspace", self.build_args())
        result = self.notion.call("notion-search", {"query": workspace.SETTINGS_TITLE})
        for tool in ("notion-search", "notion-ai-search"):
            seen = self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__plugin_abrain_notion__" + tool,
                                            "tool_input": {"query": workspace.SETTINGS_TITLE, "connection": self.connection},
                                            "tool_response": result, "mcp_server": {"name": "plugin:abrain:notion"}})
            self.assertEqual(seen, "", tool)
        self.build(note)

    def test_a_build_stopped_in_the_views_step_lists_the_views_still_missing(self):
        note = self.build(self.typed("build-workspace", self.build_args()), until="Views of ")
        first = re.search(r"^Views of (.+?) \(", note, re.MULTILINE).group(1)
        note = self.step(note)  # the first database's views, made and fetched
        second = re.search(r"^Views of (.+?) \(", note, re.MULTILINE).group(1)
        self.assertNotEqual(first, second)
        self.assertEqual(self.make_views(note, limit=1), 1)  # one view of the second, then the session ends
        self.session_id = "replay-again-" + os.urandom(4).hex()
        note = self.typed("build-workspace", self.build_args())
        self.assertIn("Next: notion-get-self", note)
        note = self.build(note, until="These views of %s are not as the pack gives them" % second)
        listed = [VIEW_LINE.match(line).group(1) for line in note.splitlines() if VIEW_LINE.match(line)]
        expected = [v for v, _s in workspace.views_of(self.resolved["databases"][second], self.resolved)][1:]
        self.assertEqual(listed, expected)  # the views already made are not asked twice
        note = self.build(note)
        self.assertIn("The settings page is written", note)
        self.assertNotIn("not made", note)
        made = [(a["database_id"], a["name"]) for t, a in self.calls if t == "notion-create-view" and "database_id" in a]
        self.assertEqual(len(made), len(set(made)))  # none twice
        self.assertEqual(len([t for t, _a in self.calls if t == "notion-create-database"]), len(workspace.build_order(self.resolved)))  # none twice
        self.views_hold_their_configure()

    def test_a_build_resumed_on_another_machine_makes_nothing_twice(self):
        """A build stopped after its
        first databases and typed again with --finish on a machine without its journal (another state folder)
        fetches the parent page, adopts the pack databases it finds there (exact name, a schema the
        pack's reader accepts), and makes none twice."""
        note = self.typed("build-workspace", self.build_args())
        while sum(1 for t, _a in self.calls if t == "notion-create-database") < 3:
            note = self.step(note)
        self.state_dir = self.state_dir.parent / "state-another-machine"
        self.session_id = "replay-other-" + os.urandom(4).hex()
        note = self.build(self.typed("build-workspace", self.build_args() + " --finish"))
        titles = [a["title"] for t, a in self.calls if t == "notion-create-database"]
        self.assertEqual(sorted(titles), sorted(set(titles)))
        self.assertEqual(sorted(titles), sorted(workspace.build_order(self.resolved)))
        self.assertIn("The settings page is written", note)
        self.views_hold_their_configure()

    def sent_statements(self):
        """Every statement each accepted update call sent, in order, by database."""
        names = {checks.normalize_id(ds): e["name"] for ds, e in self.notion.schemas.items()}
        out = []
        for tool, args in self.calls:
            if tool == "notion-update-data-source" and args.get("statements"):
                name = names.get(checks.normalize_id(str(args["data_source_id"])))
                out += [(name, " ".join(s.split())) for s in runs_module()._split_statements(args["statements"])]
        return out

    def test_relation_statements_go_in_calls_of_at_most_twelve(self):
        """With the module import, Timeline / Evidence has 13 relation statements (17 in the
        company pack), above the 12 one call carried on 03-12-2026. Each call sends at most 12; a
        build stopped between a database's two calls and typed again (a new session, the journal
        kept) sends the rest, and never a statement made already; every relation is made once."""
        archive = "Timeline / Evidence"
        self.resolved = workspace.resolved_pack("personal", ["content", "import"], PACKS)
        args = self.build_args() + " --modules content,import"
        total = len(workspace.relation_statements(self.resolved["databases"][archive], {n: {"data_source_id": "0" * 32} for n in self.resolved["databases"]},
                                                  {p: {"data_source_id": "0" * 32} for p in self.resolved["pages"]})[0])
        self.assertEqual(total, 13)
        note = self.build(self.typed("build-workspace", args), until="(12 of its 13 statements, at most 12 a call;")
        self.assertIn("on %s (data_source_id collection://" % archive, note)
        note = self.step(note)                                           # the first call: 12 statements, recorded
        self.assertIn("Recorded: the statements on %s, 1 of its statements still to send." % archive, note)
        self.session_id = "replay-resumed-" + os.urandom(4).hex()        # stopped here; typed again in a new session
        note = self.build(self.typed("build-workspace", args))
        self.assertIn("The settings page is written", note)
        sent = self.sent_statements()
        self.assertEqual(len(sent), len(set(sent)))                      # no statement twice
        self.assertEqual(len([s for name, s in sent if name == archive and "RELATION(" in s]), 13)
        calls = [a["statements"] for t, a in self.calls if t == "notion-update-data-source" and a.get("statements")]
        self.assertTrue(all(len(runs_module()._split_statements(s)) <= 12 for s in calls))
        _ds, entry = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == archive)
        self.assertTrue(all(spec["name"] in entry["schema"] for spec in self.resolved["databases"][archive]["properties"].values()
                            if spec["type"] == "relation" and spec.get("active") and not spec.get("generated")))

    def test_a_journal_of_an_earlier_build_reads_altered_as_done(self):
        import runs
        with tempfile.TemporaryDirectory() as folder:
            book = runs.Store(Path(folder))
            book.put("altered-Tasks", True)
            self.assertEqual(runs._altered(book, "Tasks"), (True, set()))
            book.put("altered-Tasks", {"sent": ["column:A"], "done": False})
            self.assertEqual(runs._altered(book, "Tasks"), (False, {"column:A"}))
            self.assertEqual(runs._altered(book, "Meetings"), (False, set()))
        self.assertEqual(runs._split_statements('ADD COLUMN "A;B" SELECT(\'x;y\':default); ADD COLUMN "C"  TEXT;'),
                         ['ADD COLUMN "A;B" SELECT(\'x;y\':default)', 'ADD COLUMN "C" TEXT'])
        # A column sent with other spacing is the same column: it is never sent twice (Notion would refuse it).
        self.assertEqual(runs._statement_key('ADD COLUMN "Projects" RELATION(\'x\', DUAL \'Y\')'),
                         runs._statement_key('  add column  "Projects"  RELATION( \'x\' )'))
        self.assertEqual(runs._statement_key('ALTER COLUMN "A"  SET  TEXT'), 'ALTER COLUMN "A" SET TEXT')

    def test_resumed_on_another_machine_in_the_views_step(self):
        """The same, stopped after some views: the adopted databases' views are read from their
        fetch, and only the views missing are made."""
        note = self.build(self.typed("build-workspace", self.build_args()), until="Views of ")
        note = self.step(note)
        self.make_views(note, limit=2)
        self.state_dir = self.state_dir.parent / "state-another-machine"
        self.session_id = "replay-other-" + os.urandom(4).hex()
        note = self.build(self.typed("build-workspace", self.build_args() + " --finish"))
        self.assertIn("The settings page is written", note)
        self.assertEqual(len([t for t, _a in self.calls if t == "notion-create-database"]), len(workspace.build_order(self.resolved)))
        made = [(a["database_id"], a["name"]) for t, a in self.calls if t == "notion-create-view" and "database_id" in a]
        self.assertEqual(len(made), len(set(made)))
        self.views_hold_their_configure()
        settings_rows = [r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE]
        self.assertEqual(len(settings_rows), 1)

    def test_a_database_of_the_pack_name_that_does_not_fit_stops_the_build(self):
        """Adoption looks under the build's own parent page only, by exact name, and checks the
        schema first: a database named Dossiers there whose schema is someone else's stops the
        build with a finding, and nothing is renamed, deleted or made."""
        self.notion.call("notion-create-database", {"title": "Dossiers", "parent": {"type": "page_id", "page_id": self.parent},
                                                    "schema": 'CREATE TABLE ("Name" TITLE, "Budget" NUMBER, "Kind" RICH_TEXT)'})
        self.notion.call("notion-create-database", {"title": "dossiers", "schema": 'CREATE TABLE ("Name" TITLE)'})  # elsewhere, other case: never looked at
        before = json.dumps(self.notion.state, sort_keys=True)
        note = self.build(self.typed("build-workspace", self.build_args() + " --finish"), until="bears the pack's name but not its schema")
        self.assertIn("Budget (number) is not in the pack", note)
        self.assertIn("Kind is a rich_text, the pack declares a select", note)
        self.assertNotIn("Next", note.split("bears the pack's name", 1)[1])
        self.assertEqual(json.dumps(self.notion.state, sort_keys=True), before)  # nothing written
        self.assertFalse([t for t, _a in self.calls if t.startswith(("notion-create", "notion-update"))])

    def test_a_view_whose_filter_notion_drops_is_not_counted_as_made(self):
        """A filter Notion takes and drops: the hook says so on the
        create, the plan lists the view once more (notion-update-view with its configure), and
        what Notion still does not keep goes to the admin's list, never counted as made."""
        original = fake.apply_view_dsl

        def drop_the_board_filter(view, schema, configure, creating):
            out = original(view, schema, configure, creating)
            if view.get("name") == "Board" and view.get("advanced_filter") is not None:
                view["advanced_filter"] = {"type": "group", "operator": "and", "filters": []}
            return out
        fake.apply_view_dsl = drop_the_board_filter
        answers = []
        original_call = self.call

        def call(tool, args):
            note = original_call(tool, args)
            if tool in ("notion-create-view", "notion-update-view") and args.get("name", "") in ("Board", ""):
                answers.append(note)
            return note
        self.call = call
        try:
            note = self.build(self.typed("build-workspace", self.build_args()))
        finally:
            fake.apply_view_dsl = original
        self.assertTrue(any("the view Board of Tasks came back otherwise than sent: its filter came back empty" in a for a in answers), answers)
        updates = [a for t, a in self.calls if t == "notion-update-view"]
        self.assertEqual([a["configure"] for a in updates], ['CLEAR FILTER; CLEAR SORT; FILTER "Status" != "Complete"; GROUP BY "Status"'])
        self.assertIn('Tasks, Board: set in the app what Notion did not keep: its filter came back empty where "Status" != "Complete" was sent', note)
        self.assertEqual(len([a for t, a in self.calls if t == "notion-create-view" and a["name"] == "Board"]), 1)

    def test_a_call_refused_for_its_own_form_is_made_again_as_given(self):
        """A create-view sent without its database_id is refused for that. The hook does not take it for a refusal of the view's filter: it gives the
        call again as the note gives it, and the view ends with its configure."""
        note = self.build(self.typed("build-workspace", self.build_args()), until="Views of ")
        where = re.search(r"database_id ([0-9a-f-]{36}) and data_source_id (collection://[0-9a-f-]{36})", note)
        first = next(VIEW_LINE.match(l) for l in note.splitlines() if VIEW_LINE.match(l))
        answer = self.call("notion-create-view", {"data_source_id": where.group(2), "name": first.group(1), "type": first.group(2),
                                                  "configure": first.group(3)})
        self.assertIn("It was not the call the note gives: make the view %s again" % first.group(1), answer)
        self.assertIn("configure `%s`" % first.group(3), answer)
        self.assertNotIn("layout only", answer)
        note = self.step(note)  # the views made and fetched
        made = next(v for d, e in self.notion.schemas.items() for v in e["views"] if v["name"] == first.group(1))
        answer = self.call("notion-update-view", {"view_id": "view://" + made["id"], "configure": 'FILTER "Missing" = TRUE'})
        self.assertIn("send the name or the configure exactly as the note gives it", answer)  # not recorded as the view's refusal
        note = self.build(note)
        self.assertIn("The settings page is written", note)
        self.assertNotIn("Notion refused its correction", note)
        self.views_hold_their_configure()

    def test_a_table_grouping_refused_is_retried_without_it(self):
        """A grouping on a table was never tried on Notion: if refused, the view is made again with what
        its type needs (nothing, for a table), not with the same configure, and the grouping is
        listed for the app."""
        original = fake.apply_view_dsl

        def refuse_table_grouping(view, schema, configure, creating):
            if view.get("type") == "table" and "GROUP BY" in configure:
                raise fake._invalid("Refused for the test: no grouping on a table")
            return original(view, schema, configure, creating)
        fake.apply_view_dsl = refuse_table_grouping
        try:
            note = self.build(self.typed("build-workspace", self.build_args()))
        finally:
            fake.apply_view_dsl = original
        waiting = [a for t, a in self.calls if t.startswith("notion-create-view") and a["name"] == "Waiting" and "Waiting on" in str(a.get("configure"))]
        retried = [a for t, a in self.calls if t == "notion-create-view" and a["name"] == "Waiting" and a["database_id"] == waiting[0]["database_id"]]
        self.assertEqual([a.get("configure") for a in retried], [None])
        self.assertIn('Tasks, Waiting: Notion refused its configure (Refused for the test: no grouping on a table), so it was made with its layout only: '
                      'set in the app GROUP BY "Waiting on"', note)
        self.assertNotIn("not made", note)
        self.assertIn("The settings page is written", note)

    def test_a_candidate_whose_fetch_differs_stops_the_build_once(self):
        """A database the parent page lists under a pack name, renamed before its fetch: judged once
        (a finding), never asked for again."""
        self.notion.call("notion-create-database", {"title": "Dossiers", "parent": {"type": "page_id", "page_id": self.parent},
                                                    "schema": 'CREATE TABLE ("Name" TITLE)'})
        note = self.build(self.typed("build-workspace", self.build_args() + " --finish"), until="the database \"Dossiers\" under the parent page")
        for entry in self.notion.schemas.values():
            if entry["name"] == "Dossiers":
                entry["name"] = "Dossiers (old)"
        note = self.build(note, until="bears the pack's name but not its schema", steps=6)
        self.assertIn("its title is not Dossiers", note)
        self.assertEqual(len([t for t, a in self.calls if t == "notion-fetch"]), 2)  # the parent page, then the candidate once

    def test_a_refused_formula_and_a_refused_view_are_listed_not_rewritten(self):
        """A statement or a view Notion refuses fails its step loudly: the hook shows it with Notion's
        reason, it is never sent again in another form, and the closing note lists it."""
        original_add, original_view = fake.Notion._add, fake.apply_view_dsl

        def refuse_free(notion, ds_id, entry, name, spec, pending=None):
            if name == "Free":
                raise fake._invalid("Formula of Free: refused for the test", "invalid_formula")
            return original_add(notion, ds_id, entry, name, spec, pending)

        def refuse_deadlines(view, schema, configure, creating):
            if view.get("name") == "Deadlines" and "FILTER" in configure:
                raise fake._invalid("Refused for the test")
            return original_view(view, schema, configure, creating)
        fake.Notion._add, fake.apply_view_dsl = refuse_free, refuse_deadlines
        try:
            note = self.build(self.typed("build-workspace", self.build_args()))
        finally:
            fake.Notion._add, fake.apply_view_dsl = original_add, original_view
        sent = [a["statements"] for t, a in self.calls if t == "notion-update-data-source (refused)"]
        self.assertEqual(len(sent), 1)  # sent once, never in another form
        self.assertIn('ADD COLUMN "Free" FORMULA(', sent[0])
        self.assertIn("these statements Notion refused, each made in the app: Tasks.Free: `ADD COLUMN \"Free\" FORMULA(", note)
        self.assertIn("Refused for the test", note)
        deadlines = [a for t, a in self.calls if t.startswith("notion-create-view") and a["name"] == "Deadlines"]
        self.assertEqual([a.get("configure") for a in deadlines], ['CALENDAR BY "Due"; FILTER "Kind" = "Deadline"', 'CALENDAR BY "Due"'])
        self.assertIn('Tasks, Deadlines: Notion refused its configure (Refused for the test), so it was made with its layout only: set in the app CALENDAR BY "Due"; FILTER "Kind" = "Deadline"', note)
        self.assertIn("The settings page is written", note)


class TestIcons(Replay):
    """The build gives every structural page its icon and lists every database's for the admin,
    since the hosted tool keeps no icon on a database; a workspace built without icons gets them by /abrain:doctor (the dry run, which lists them) then the command typed
    again (the apply), which sends nothing else."""

    def database_names(self):
        return {checks.normalize_id(e["database_id"]): e["name"] for e in self.notion.schemas.values() if e.get("database_id")}

    def icon_calls(self, refused=False):
        ids = self.database_names()
        tool = "notion-update-page (refused)" if refused else "notion-update-page"
        return [(ids.get(checks.normalize_id(a["page_id"]), a["page_id"]), a.get("icon")) for t, a in self.calls if t == tool and a.get("icon") and a.get("command") == "update_properties"]

    def pages_hold(self):
        self.assertEqual(self.notion.page(self.parent)[1].get("icon"), self.resolved["parent_page"]["icon"])
        settings = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        self.assertEqual(settings.get("icon"), self.resolved["pages"]["settings"]["icon"])

    def test_a_build_sends_no_database_icon_and_lists_them_for_the_rest_call(self):
        """Whatever the hosted tool would answer (the real one accepted it and kept none), the build
        never probes: no call on a database's id, every database's icon in one line of the closing note."""
        for mode in ("dropped", "kept", "refused"):
            with self.subTest(mode):
                self.tearDown()
                self.setUp()
                self.notion.state["database_icon"] = mode
                note = self.build(self.typed("build-workspace", self.build_args()))
                self.no_icon_call_on_a_database()
                self.assertEqual([i for _n, i in self.icon_calls()], [self.resolved["parent_page"]["icon"]])  # the parent page alone: made before the build
                self.pages_hold()
                self.database_icons_line(note)
                self.assertNotIn("these icons, set in the app", note)  # nothing refused, nothing for the admin's hand
                self.assertNotIn("to see whether its icon held", note)
                self.icons_hold()

    def test_the_dry_run_names_the_rest_call(self):
        note = self.typed("build-workspace", self.build_args() + " --dry-run")
        self.assertIn("the databases' icons are the admin's, in the app or by REST, listed in the closing note", note)
        self.assertNotIn("the first fetched back", note)

    def test_the_check_lists_a_missing_database_icon_with_the_rest_call(self):
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        _first, notes = self.check()
        text = "\n".join(notes)
        for name in workspace.build_order(self.resolved):
            self.assertIn("abrain doctor, %s, %s: its icon is none; the pack gives %s (fix: the admin sets it, in the app or "
                          "through Notion's REST API; /abrain:build-workspace does not)." % (
                              self.connection, name, self.resolved["databases"][name]["icon"]), text)
        for entry in self.notion.schemas.values():  # what the REST call leaves
            entry["icon"] = self.resolved["databases"][entry["name"]]["icon"]
        _first, notes = self.check()
        text = "\n".join(notes)
        for name in workspace.build_order(self.resolved):
            self.assertIn("abrain doctor, %s, %s: its icon is the pack's, %s." % (self.connection, name, self.resolved["databases"][name]["icon"]), text)

    def test_the_update_path_on_a_workspace_built_without_icons(self):
        """A workspace built with pack 1.0.0, before icons: its pages' icons removed and its settings
        page naming that pack. /abrain:doctor lists what
        differs; the build typed again, the guard on (a binding is there), sends only the pages' icons
        and the settings page's rewrite, whose JSON block changes in pack_version alone; the databases'
        icons are listed for the admin, never sent."""
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        for row in self.notion.rows.values():
            row.pop("icon", None)
        settings_row = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        settings_row["content"] = settings_row["content"].replace('"pack_version":"%s"' % self.resolved["version"], '"pack_version":"1.0.0"')
        before = notionread.parse_settings(settings_row["content"])
        self.assertEqual(before["pack_version"], "1.0.0")
        self.connect()
        _first, notes = self.check()
        text = "\n".join(notes)
        order = workspace.build_order(self.resolved)
        for name in order:
            self.assertIn("abrain doctor, %s, %s: its icon is none; the pack gives %s (fix: the admin sets it" % (
                self.connection, name, self.resolved["databases"][name]["icon"]), text)
        for label in ("the settings page", "the parent page", "the catch-all row Administrative"):  # no wiki page on the personal side
            self.assertRegex(text, r"abrain doctor, %s, %s: its icon is none; the pack gives " % (re.escape(self.connection), label))
        self.assertIn("the settings page names the personal pack 1.0.0; this plugin carries %s" % self.resolved["version"], text)
        self.calls = []
        self.session_id = "replay-update-" + os.urandom(4).hex()
        note = self.build(self.typed("build-workspace", self.build_args()))
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        icons = [a for t, a in writes if t == "notion-update-page" and a.get("command") == "update_properties"]
        rewrite = [a for t, a in writes if t == "notion-update-page" and a.get("command") == "replace_content"]
        self.assertEqual(len(icons), 2)  # the parent page, the catch-all row: no database, no wiki page
        self.assertTrue(all(set(a) == {"page_id", "command", "icon", "allow_async"} for a in icons))
        self.assertEqual(len(rewrite), 1)
        self.assertEqual(len(writes), len(icons) + 1)  # nothing else: no database, statement, view or page made
        self.icons_hold()
        self.database_icons_line(note)
        after = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        self.assertEqual(after["pack_version"], self.resolved["version"])
        self.assertEqual(dict(after, pack_version="1.0.0"), before)
        self.connect()
        for entry in self.notion.schemas.values():  # the REST call's work
            entry["icon"] = self.resolved["databases"][entry["name"]]["icon"]
        _first, notes = self.check()
        self.assertNotIn("the pack gives", "\n".join(notes))
        self.assertNotIn("this plugin carries", "\n".join(notes))

    def test_the_update_path_from_1_1_0_adds_only_the_folder_property(self):
        """A workspace built with pack 1.1.0: no Folder (pack 1.2.0 adds it), its databases'
        icons set by REST, its pages' icons set. /abrain:doctor lists each missing Folder and the
        version; the build typed again sends one ADD COLUMN "Folder" per gaining database and the
        settings page's rewrite, whose JSON block changes in pack_version and names the module import; no icon call, no view."""
        self.resolved = workspace.resolved_pack("personal", ["content", "import"], PACKS)
        self.build(self.typed("build-workspace", self.build_args() + " --modules content,import"))
        self.connect()
        gain = [n for n in workspace.build_order(self.resolved) if "Folder" in self.resolved["databases"][n]["properties"]]
        # packs 3.0.0: Timeline / Evidence declares the archive's carried Folder, and Decisions carries it; 3.0.6: both as « Imported
        # folder », the contract applied, so five databases hold a property named Folder.
        self.assertEqual(len(gain), 5)
        for entry in self.notion.schemas.values():
            entry["icon"] = self.resolved["databases"][entry["name"]]["icon"]  # the REST call's work
            if entry["name"] in gain:
                self.assertEqual(entry["schema"]["Folder"]["type"], "rich_text")
                del entry["schema"]["Folder"]
        self.built_with("1.1.0")
        before = self.settings()
        self.assertEqual((before["pack_version"], before["modules"]), ("1.1.0", ["content"]))
        self.connect()
        self.hand_steps()
        # The dry run lists them first.
        _first, notes = self.check()
        text = "\n".join(notes)
        for name in gain:
            self.assertIn("abrain doctor, %s, %s: 1 difference(s) from the pack:\n- Folder (rich_text) is missing (fix: ADD COLUMN \"Folder\" RICH_TEXT)" % (
                self.connection, name), text)
        for name in set(workspace.build_order(self.resolved)) - set(gain):
            self.assertIn("abrain doctor, %s, %s: the live database matches the pack." % (self.connection, name), text)
        self.assertEqual(len(re.findall(r"^- ", text, re.MULTILINE)), len(gain))
        self.assertNotIn("the pack gives", text)  # no icon is missing
        self.assertIn("the settings page names the personal pack 1.1.0; this plugin carries %s" % self.resolved["version"], text)
        # The apply: the command typed again, in a new session, the guard reading the binding.
        self.calls = []
        self.session_id = "replay-update-" + os.urandom(4).hex()
        note = self.build(self.typed("build-workspace", self.build_args()))
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        statements = [a for t, a in writes if t == "notion-update-data-source"]
        rewrite = [a for t, a in writes if t == "notion-update-page" and a.get("command") == "replace_content"]
        self.assertEqual(len(writes), len(gain) + 1, [t for t, _a in writes])  # nothing but the statements and the rewrite
        self.assertEqual(len(statements), len(gain))
        self.assertTrue(all(a["statements"] == 'ADD COLUMN "Folder" RICH_TEXT' for a in statements), [a["statements"] for a in statements])
        self.assertEqual(sorted(checks.normalize_id(a["data_source_id"]) for a in statements),
                         sorted(checks.normalize_id(d) for d, e in self.notion.schemas.items() if e["name"] in gain))
        self.assertEqual(len(rewrite), 1)
        self.assertFalse([a for t, a in writes if t == "notion-update-page" and a.get("icon") and a.get("command") != "replace_content"])
        self.no_icon_call_on_a_database()
        for entry in self.notion.schemas.values():
            self.assertEqual("Folder" in entry["schema"], entry["name"] in gain, entry["name"])
        after = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        self.assertEqual(after["pack_version"], self.resolved["version"])
        self.assertEqual(after["modules"], ["content", "import"])  # its columns were seen on the databases
        self.assertEqual(after.pop("first_pack_version"), "1.1.0")
        self.assertEqual(dict(after, pack_version="1.1.0", modules=["content"]), before)
        self.assertNotIn("Database icons", note)  # each is seen to be set
        # Connect and check again: nothing left.
        self.connect()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertNotIn("difference", text)
        self.assertNotIn("the pack gives", text)
        self.assertNotIn("this plugin carries", text)


    def test_a_newer_packs_view_joins_a_database_that_exists(self):
        """A view with a ``since``: made once on the Inbox an older pack built, and nothing else of its views is sent. Typed again
        at the same version, a view a person deleted is not made again."""
        self.build(self.typed("build-workspace", self.build_args()))
        view = next(v for v in self.resolved["databases"]["Inbox"]["views"] if v.get("since"))
        entry = next(e for e in self.notion.schemas.values() if e["name"] == "Inbox")
        settings_row = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)

        def drop():
            entry["views"] = [v for v in entry["views"] if v["name"] != view["name"]]
        drop()
        settings_row["content"] = settings_row["content"].replace('"pack_version":"%s"' % self.resolved["version"], '"pack_version":"3.0.0"')
        for version, made in (("older", 1), ("same", 0)):
            self.calls, self.session_id = [], "replay-view-%s-" % version + os.urandom(4).hex()
            self.connect()
            self.calls = []
            self.build(self.typed("build-workspace", self.build_args()))
            sent = [a for t, a in self.calls if t in ("notion-create-view", "notion-update-view")]
            self.assertEqual([(a["name"], a["configure"]) for a in sent], [(view["name"], view["dsl"])] * made)
            settings = notionread.parse_settings(settings_row["content"])
            self.assertEqual(len(settings["databases"]["Inbox"]["view_ids"]), len(entry["views"]))
            drop()

    def test_an_older_packs_database_in_the_trash_leaves_the_settings_page_and_the_binding(self):
        """The settings page still lists two databases of an earlier pack, one of them in Notion's trash: its fetch reads
        ``<database url="..." inline="false" deleted icon="📋">`` (24-12-2026). The binding, then the build typed again, drop that one,
        in one line each; the other stays, with the message it always had."""
        self.build(self.typed("build-workspace", self.build_args()))
        gone, kept = new_id("0d01"), new_id("0d02")
        for ident, title, trashed in ((gone, "Old notes", True), (kept, "Old lists", False)):
            self.notion.schemas[new_id("0e" + ident[-2:])] = {"name": title, "database_id": ident, "schema": {"Name": {"type": "title"}}, "deleted": trashed,
                                                              "parent_page_id": self.parent, "parent_title": "Home", "views": [], "icon": "📋"}
        self.assertIn('inline="false" deleted icon="📋">', json.loads(self.notion.call("notion-fetch", {"id": gone}))["text"])
        page = lambda: next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)  # noqa: E731
        settings = notionread.parse_settings(page()["content"])
        for ds, entry in list(self.notion.schemas.items())[-2:]:
            settings["databases"][entry["name"]] = {"database_id": entry["database_id"], "data_source_id": ds, "kind": "record", "module": "core"}
        page()["content"] = workspace.settings_markdown(settings)
        bound = lambda: json.loads((self.binding_dir / (self.connection + ".json")).read_text(encoding="utf-8"))["databases"]  # noqa: E731
        note = self.connect()
        self.assertIn("notion-fetch %s (Old lists), %s (Old notes): beyond the pack" % (kept, gone), note)
        self.assertIn("Old notes", bound())
        self.assertIn("Old notes is in Notion's trash: taken out of the binding.", self.call("notion-fetch", {"id": gone}))
        self.assertEqual(self.call("notion-fetch", {"id": kept}), "")
        self.assertNotIn("Old notes", bound())
        self.assertIn("Old lists", bound())
        text = "\n".join(self.check()[1])
        self.assertIn("The settings page still lists Old notes, beyond the pack and not in the binding", text)
        self.assertNotIn("the binding is stale", text)
        self.session_id = "replay-trash-" + os.urandom(4).hex()
        note = self.build(self.typed("build-workspace", self.build_args()))
        self.assertIn("Taken off the settings page, being in Notion's trash: Old notes.", note)
        self.assertEqual(note.count("Old notes"), 1)
        self.assertIn("Old lists is not a database of the personal pack", note)
        listed = notionread.parse_settings(page()["content"])["databases"]
        self.assertNotIn("Old notes", listed)
        self.assertIn("Old lists", listed)

    def test_the_doctor_says_a_listed_database_is_in_the_trash(self):
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        path, gone, ds = self.binding_dir / (self.connection + ".json"), new_id("0d01"), new_id("0e01")
        binding = json.loads(path.read_text(encoding="utf-8"))
        binding["databases"]["Old notes"] = {"database_id": gone, "data_source_id": ds}
        path.write_text(json.dumps(binding), encoding="utf-8")
        self.notion.schemas[ds] = {"name": "Old notes", "database_id": gone, "schema": {"Name": {"type": "title"}}, "deleted": True, "views": [], "icon": "📋"}
        self.assertIn("notion-fetch %s (Old notes, beyond the pack: whether it is in the trash)" % gone, self.typed("doctor"))
        self.assertEqual(self.call("notion-fetch", {"id": gone}), "abrain doctor, %s: Old notes is in Notion's trash and still listed: the admin's "
                         "/abrain:build-workspace, then /abrain:connect, take it off." % self.connection)

    def test_the_update_path_from_3_0_8_adds_the_mark_and_touches_no_row(self):
        """The entity databases gain Written by (personal pack 3.0.9): one ADD COLUMN each, with its three values, and the settings
        page's version. No row changes; an entity page its person then marks Person passes the check and a build typed again."""
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        gain = [n for n, db in self.resolved["databases"].items() if db["kind"] == "entity"]
        for entry in self.notion.schemas.values():
            entry["icon"] = self.resolved["databases"][entry["name"]]["icon"]  # the REST call's work
            if entry["name"] in gain:
                del entry["schema"]["Written by"]
        settings_row = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        settings_row["content"] = settings_row["content"].replace('"pack_version":"%s"' % self.resolved["version"], '"pack_version":"3.0.8"')
        self.connect()
        rows = lambda: {p: copy.deepcopy(r) for p, r in self.notion.rows.items() if r.get("title") != workspace.SETTINGS_TITLE}  # noqa: E731
        before = rows()
        self.calls = []
        self.session_id = "replay-mark-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        self.assertEqual([a["statements"] for t, a in writes if t == "notion-update-data-source"],
                         ["ADD COLUMN \"Written by\" SELECT('Person':default, 'Agent':default, 'Import':default)"] * len(gain))
        self.assertEqual([(t, a.get("command")) for t, a in writes if t != "notion-update-data-source"], [("notion-update-page", "replace_content")])
        for entry in self.notion.schemas.values():
            self.assertEqual("Written by" in entry["schema"], entry["name"] not in ("Agents registry", "Inbox"), entry["name"])
        self.assertEqual(rows(), before)
        catch = next(r for r in self.notion.rows.values() if r.get("title") == self.resolved["catch_all"]["row"])
        catch["properties"]["Written by"] = "Person"  # by hand, in Notion
        before = rows()
        self.connect()
        self.hand_steps()
        _first, notes = self.check()
        for word in ("difference", "missing a required field"):
            self.assertNotIn(word, "\n".join(notes))
        self.session_id = "replay-mark-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))
        self.assertEqual(rows(), before)


class InboxJoins(Replay):
    """A workspace built before the packs had an Inbox gains it when the admin types the build again: one database, its relations
    and views, the registry's « May write » value and the settings page; no row of any other database changes."""

    def test_the_build_adds_the_inbox_and_changes_no_row(self):
        self.build(self.typed("build-workspace", self.build_args()))
        inbox_ds, inbox = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == "Inbox")
        # As the previous pack left it: no Inbox anywhere, and a row in two databases.
        del self.notion.schemas[inbox_ds]
        registry = next(e for e in self.notion.schemas.values() if e["name"] == "Agents registry")
        options = registry["schema"]["May write"]["options"]
        options[:] = [o for o in options if (o.get("name") if isinstance(o, dict) else o) != "Inbox"]
        settings_row = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        kept = notionread.parse_settings(settings_row["content"])
        del kept["databases"]["Inbox"]
        settings_row["content"] = workspace.settings_markdown(dict(kept, pack_version="3.0.7"))
        for name, title in (("Sources", "Message of 02-12-2026"), ("Meetings", "Weekly call")):
            ds = next(d for d, e in self.notion.schemas.items() if e["name"] == name)
            self.notion.call("notion-create-pages", {"parent": {"type": "data_source_id", "data_source_id": ds}, "allow_async": False,
                                                     "pages": [{"properties": {"Title": title}, "content": "Kept as it is."}]})
        self.connect()

        def rows():
            return {p: copy.deepcopy(r) for p, r in self.notion.rows.items() if r.get("title") != workspace.SETTINGS_TITLE}

        def schemas():
            return {e["name"]: copy.deepcopy(e["schema"]) for e in self.notion.schemas.values()}

        before, shape = rows(), schemas()
        self.assertNotIn("Inbox", shape)
        self.calls = []
        self.session_id = "replay-inbox-" + os.urandom(4).hex()
        note = self.build(self.typed("build-workspace", self.build_args()))
        self.assertEqual(rows(), before)
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        self.assertEqual([a["title"] for t, a in writes if t == "notion-create-database"], ["Inbox"])
        self.assertFalse([t for t, a in writes if t == "notion-create-pages"])
        self.assertEqual([a["command"] for t, a in writes if t == "notion-update-page"], ["replace_content"])  # the settings page
        after = schemas()
        self.assertEqual({n for n in shape if after[n] != shape[n]}, {"Agents registry"})  # May write offers one more value: no agent holds it yet
        self.assertEqual({n: s["type"] for n, s in after["Inbox"].items()}, {n: s["type"] for n, s in inbox["schema"].items()})
        self.assertEqual(after["Inbox"]["Dropped on"]["type"], "created_time")
        (self.assertIn if self.pack == "company" else self.assertNotIn)("the Inbox's rights, before the first drop", note)
        self.assertIn("Dropped by: the created_by", note)  # Notion's DDL has no such type: the admin's, in the app
        self.assertIn("Inbox", notionread.parse_settings(settings_row["content"])["databases"])
        # Typed once more, there is nothing left to make.
        self.connect()
        self.calls = []
        self.session_id = "replay-inbox-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))
        self.assertFalse([a for t, a in self.calls if t in ("notion-create-database", "notion-update-data-source", "notion-create-view")])


class TestTheInboxJoinsAPersonalWorkspace(InboxJoins):
    pass


class TestTheInboxJoinsACompanyWorkspace(InboxJoins):
    pack = "company"
    connection = COMPANY


del InboxJoins  # the two classes above run it


class DocumentsJoins(Replay):
    """A workspace built with 0.6.0 (packs 3.0.12, 3.0.13): the build typed again adds Documents, the fields of the registers and
    the Timeline's Corrections view, renames the relation to Sources Decisions had, and leaves every row, the closed Agent
    Memory and what a person made alone."""

    modules = ("import",)  # its columns were part of every workspace then
    ADDED = {"Decisions": ("Valid until", "Compiled?"), "Facts & Beliefs": ("Evidence sources", "Evidence meeting", "Compiled?")}

    def back_to_0_6_0(self):
        """The built workspace as 0.6.0 left it: its settings page, its schemas, its views, an Agent Memory with one row."""
        documents = next(d for d, e in self.notion.schemas.items() if e["name"] == "Documents")
        del self.notion.schemas[documents]
        held = {e["name"]: e for e in self.notion.schemas.values()}
        for entry in self.notion.schemas.values():
            for name in [n for n, s in entry["schema"].items() if s.get("target") and checks.normalize_id(s["target"]) == checks.normalize_id(documents)]:
                del entry["schema"][name]
        for name, added in self.ADDED.items():
            for prop in added:
                del held[name]["schema"][prop]
        if "Content" in held:
            held["Content"]["schema"]["Channel"]["options"].append("Client delivery")  # a value the pack no longer offers
        held["Decisions"]["schema"]["Imported evidence sources"] = held["Decisions"]["schema"].pop("Evidence sources")
        held[ARCHIVE]["views"] = [v for v in held[ARCHIVE]["views"] if v["name"] not in ("Corrections", "Timeline")] + [
            {"id": new_id("7e7e"), "name": "Facts", "type": "table"}, {"id": new_id("7e7f"), "name": "Timeline", "type": "table", "advanced_filter": {"type": "group", "operator": "and", "filters": [
                {"type": "property", "property": "Imported type", "propertyType": "select", "operator": "enum_is", "value": {"type": "exact", "value": "Event"}}]}}]
        self.view = copy.deepcopy(held[ARCHIVE]["views"][-1])  # its filter, on the earlier system's type, leaves it empty
        memory, database = new_id("a6e7"), new_id("a6e8")
        self.notion.schemas[memory] = {"name": "Agent Memory", "database_id": database, "deleted": False, "icon": "🤖", "views": [],
                                       "parent_page_id": checks.normalize_id(self.parent), "parent_title": "Home",
                                       "schema": {"Observation": {"type": "title"}, "Status": {"type": "select", "options": ["To validate", "Active"]}}}
        self.notion.call("notion-create-pages", {"parent": {"type": "data_source_id", "data_source_id": memory}, "allow_async": False,
                                                 "pages": [{"properties": {"Observation": "Send files under 10 MB"}, "content": "Kept as it is."}]})
        settings_row = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        kept = notionread.parse_settings(settings_row["content"])
        del kept["databases"]["Documents"]
        kept["databases"]["Agent Memory"] = {"data_source_id": memory, "database_id": database, "view_ids": []}
        settings_row["content"] = workspace.settings_markdown(kept)
        self.built_with("3.0.12")
        return memory, settings_row

    def test_the_build_typed_again_adds_what_0_7_0_needs_and_changes_no_row(self):
        self.build(self.typed("build-workspace", self.first_args()))
        memory, settings_row = self.back_to_0_6_0()
        self.connect()
        rows = lambda: {p: copy.deepcopy(r) for p, r in self.notion.rows.items() if r.get("title") != workspace.SETTINGS_TITLE}  # noqa: E731
        before, count = rows(), len(self.notion.schemas)
        self.calls, self.session_id = [], "replay-documents-" + os.urandom(4).hex()
        note = self.build(self.typed("build-workspace", self.build_args()))
        self.assertEqual(rows(), before)
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        self.assertEqual([a["title"] for t, a in writes if t == "notion-create-database"], ["Documents"])
        self.assertEqual(len(self.notion.schemas), count + 1)
        said = "; ".join(str(a.get("statements") or "") for t, a in writes if t == "notion-update-data-source")
        self.assertIn('RENAME COLUMN "Imported evidence sources" TO "Evidence sources"', said)
        self.assertNotIn("DROP", said)
        self.assertNotIn('ADD COLUMN "Imported', said)
        self.assertNotIn('ADD COLUMN "Folder"', said.replace(" ", " "))
        held = {e["name"]: e for e in self.notion.schemas.values()}
        for name, added in dict(self.ADDED, Decisions=self.ADDED["Decisions"] + ("Evidence sources",)).items():
            for prop in added:
                self.assertIn(prop, held[name]["schema"], name)
        self.assertNotIn("Imported evidence sources", held["Decisions"]["schema"])
        if "Content" in held:
            self.assertIn("Client delivery", held["Content"]["schema"]["Channel"]["options"])
        made = [a["name"] for t, a in writes if t == "notion-create-view"]
        self.assertIn("Corrections", made)
        self.assertIn("Facts", [v["name"] for v in held[ARCHIVE]["views"]])  # a view already there is the person's to delete
        self.assertIn(self.view, held[ARCHIVE]["views"])  # and theirs to mend: the note says how
        self.assertNotIn("Timeline", made)
        self.assertIn("in Timeline / Evidence, the filter of the view Timeline removed", note)
        self.assertEqual(self.notion.schemas[memory]["name"], "Agent Memory")
        settings = notionread.parse_settings(settings_row["content"])
        self.assertEqual(settings["pack_version"], self.resolved["version"])
        self.assertIn("Documents", settings["databases"])
        self.assertIn("Agent Memory", settings["databases"])  # its rows stay readable
        self.assertEqual(settings["modules"], sorted(self.resolved["modules_on"]))  # the columns of an old import are there: their module is written down
        self.assertNotIn("import", note.lower().replace("important", ""))  # and nobody is asked about it
        (self.assertIn if self.pack == "company" else self.assertNotIn)("through the company group, added to Documents with", note)
        self.assertIn("Documents added to May write", note)
        self.connect()
        self.hand_steps()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertNotIn("Agent Memory, a database", text)
        self.assertNotIn("RENAME COLUMN", text)
        self.assertEqual([l for l in text.splitlines() if l.startswith("- ") and "is missing" in l and "Confidential" not in l and "Assets used" not in l], [])
        self.calls, self.session_id = [], "replay-documents-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))
        self.assertFalse([a for t, a in self.calls if t in ("notion-create-database", "notion-update-data-source", "notion-create-view")])


class TestDocumentsJoinsAPersonalWorkspace(DocumentsJoins):
    pass


class TestDocumentsJoinsACompanyWorkspace(DocumentsJoins):
    pack = "company"
    connection = COMPANY


del DocumentsJoins  # the two classes above run it


class TestTheUpdateFromAnEarlierPack(Replay):
    """A workspace built with the 1.2.0 pack names its memory database
    Memories, and each entity database carries a back side Memories. /abrain:doctor reads the
    database as the same one under its earlier name and lists each back side as a property the
    pack no longer declares (a new build makes none; what becomes of the existing ones is the
    admin's decision). The build typed again renames the database, builds nothing a second
    time and removes nothing; the settings page then gives it the pack's present name (by its id,
    nothing deleted)."""

    def rename_back(self):
        """Put the built workspace in the state an earlier pack left: the old names everywhere."""
        memory = next(e for e in self.notion.schemas.values() if e["name"] == ARCHIVE)
        memory["name"] = "Memories"
        memory["schema"]["Origin"] = {"type": "select", "options": ["Observed", "Document"]}  # a property no pack declares since 2.0.0 (3.0.0 declares Language again, carried)
        self.assertFalse([e["name"] for e in self.notion.schemas.values() if "Memory" in e["schema"] or ARCHIVE in e["schema"]])  # a new build makes no back side
        by_target = {checks.normalize_id(d): e for d, e in self.notion.schemas.items()}
        own = next(d for d, e in self.notion.schemas.items() if e is memory)
        for name in ("Projects", "People", "Organizations", "Products", "Tools", "Terms", "Deals"):
            link = memory["schema"].get(name)
            if link:  # the back side the 1.2.0 pack made on each entity database
                by_target[checks.normalize_id(link["target"])]["schema"]["Memories"] = {
                    "type": "relation", "target": own, "id": "bk" + link["id"], "pair": link["id"]}
        settings_row = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        settings_row["content"] = settings_row["content"].replace('"%s":{' % ARCHIVE, '"Memories":{').replace(
            '"pack_version":"%s"' % self.resolved["version"], '"pack_version":"1.2.0"')
        return memory

    def test_check_lists_the_renames_and_the_build_makes_them(self):
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        memory = self.rename_back()
        # The back sides the 1.2.0 pack made; Tasks' Memories is packs 3.0.0's own (the archive's carried Task relation).
        entities = sorted(e["name"] for e in self.notion.schemas.values()
                          if "Memories" in e["schema"] and "Memories" not in self.resolved["databases"][e["name"]]["properties"])
        self.assertTrue(entities)
        before = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        self.assertIn("Memories", before["databases"])
        self.assertNotIn(ARCHIVE, before["databases"])
        count = len(self.notion.schemas)
        self.connect()
        # The guard already judges a write to the database under its earlier name by the present rules.
        binding = session.load_bindings(self.binding_dir)[0][self.connection]
        self.assertIn("Memories", binding["databases"])
        row = {"Title": "x", "Imported type": "Note", "date:Date:start": "2026-12-01", "Imported status": "Active",  # 3.0.0 declares Report
               "Imported confidence": "Certain"}  # 3.0.6: the archive's names once the contract is applied
        verdict = checks.check_tool_call("mcp__%s__notion-create-pages" % self.connection, {
            "parent": {"data_source_id": binding["databases"]["Memories"]["data_source_id"]}, "pages": [{"properties": row}]},
            {self.connection: binding}, PACKS, {})
        self.assertEqual(verdict.outcome, checks.DENY)
        self.assertIn("closed-select", verdict.checks)
        # The dry run: the check names the rename of the database, of each back side, and what the pack no longer declares.
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertIn("the database is named Memories, as an earlier pack named it; the pack names it %s" % ARCHIVE, text)
        self.assertIn("Origin (select) is not in the pack", text)
        self.assertNotIn("RENAME COLUMN", text)
        self.assertGreaterEqual(text.count("Memories (relation) is not in the pack"), len(entities))  # listed, for the admin
        # The apply: the command typed again.
        self.calls = []
        self.session_id = "replay-rename-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        titles = [a for t, a in writes if t == "notion-update-data-source" and a.get("title")]
        self.assertEqual([a["title"] for a in titles], [ARCHIVE])
        self.assertEqual(checks.normalize_id(titles[0]["data_source_id"]), checks.normalize_id(binding["databases"]["Memories"]["data_source_id"]))
        renames = [a["statements"] for t, a in writes if t == "notion-update-data-source" and "RENAME COLUMN" in str(a.get("statements"))]
        self.assertEqual(renames, [])  # a back side is neither renamed nor removed
        self.assertFalse([t for t, _a in writes if t == "notion-create-database"])  # nothing is built a second time
        self.assertFalse([a for t, a in writes if "DROP COLUMN" in str(a.get("statements"))])  # and nothing is removed
        self.assertEqual(len(self.notion.schemas), count)
        self.assertEqual(memory["name"], ARCHIVE)
        self.assertIn("Origin", memory["schema"])  # what leaves the pack stays in Notion: the admin's decision
        self.assertEqual(sorted(e["name"] for e in self.notion.schemas.values() if "Memories" in e["schema"]
                                and "Memories" not in self.resolved["databases"][e["name"]]["properties"]), entities)
        after = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        self.assertIn(ARCHIVE, after["databases"])
        self.assertNotIn("Memories", after["databases"])
        self.assertEqual(after["databases"][ARCHIVE]["data_source_id"], before["databases"]["Memories"]["data_source_id"])
        self.assertEqual(after["pack_version"], self.resolved["version"])
        # Connect and check again: only the undeclared property is left, for the admin.
        self.connect()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertNotIn("earlier pack named it", text)
        self.assertIn("Origin (select) is not in the pack", text)
        self.assertIn("Memories (relation) is not in the pack", text)

    def test_a_workspace_built_with_2_0_0_gets_the_archive_name_by_id(self):
        """A workspace built with the 2.0.0 pack names the old database Memory. The check says the
        pack's present name for it; the build typed again renames it by its id, builds nothing a second time and removes nothing."""
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        memory = next(e for e in self.notion.schemas.values() if e["name"] == ARCHIVE)
        memory["name"] = "Memory"
        settings_row = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        settings_row["content"] = settings_row["content"].replace('"%s":{' % ARCHIVE, '"Memory":{').replace(
            '"pack_version":"%s"' % self.resolved["version"], '"pack_version":"2.0.0"')
        before = notionread.parse_settings(settings_row["content"])
        self.assertIn("Memory", before["databases"])
        count = len(self.notion.schemas)
        self.connect()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertIn("the database is named Memory, as an earlier pack named it; the pack names it %s" % ARCHIVE, text)
        self.calls = []
        self.session_id = "replay-archive-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        titles = [a for t, a in writes if t == "notion-update-data-source" and a.get("title")]
        self.assertEqual([a["title"] for a in titles], [ARCHIVE])
        self.assertEqual(checks.normalize_id(titles[0]["data_source_id"]), checks.normalize_id(before["databases"]["Memory"]["data_source_id"]))
        self.assertFalse([t for t, _a in writes if t == "notion-create-database"])
        self.assertFalse([a for t, a in writes if "DROP COLUMN" in str(a.get("statements"))])
        self.assertEqual(len(self.notion.schemas), count)
        self.assertEqual(memory["name"], ARCHIVE)
        after = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        self.assertIn(ARCHIVE, after["databases"])
        self.assertNotIn("Memory", after["databases"])
        self.assertEqual(after["databases"][ARCHIVE]["data_source_id"], before["databases"]["Memory"]["data_source_id"])


class TestTheContractOnAWorkspaceNotContractedYet(Replay):
    """Packs 3.0.6: the packs mark the contract applied, so a workspace (Harbor Studio, say) whose archive still holds the
    names before the contract is brought to the « Imported … » names by the build typed again, which renames each column
    (``formerly``) and adds none, makes no view twice and removes nothing."""

    modules = ("import",)

    def test_the_build_renames_the_carried_columns_and_adds_none(self):
        self.build(self.typed("build-workspace", self.first_args()))
        self.connect()
        renames = workspace.contract_renames(self.resolved)
        self.assertEqual({k: len(v) for k, v in renames.items()}, {ARCHIVE: 28, "Decisions": 11})
        for entry in self.notion.schemas.values():
            for old, new in (renames.get(entry["name"]) or {}).items():
                entry["schema"][old] = entry["schema"].pop(new)  # the workspace before the contract
        self.built_with("3.0.5")
        self.connect()
        _first, notes = self.check()
        self.assertIn('RENAME COLUMN "Type" TO "Imported type"', "\n".join(notes))
        self.calls = []
        self.session_id = "replay-contract-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))
        writes = [(tool, args) for tool, args in self.calls if tool.split(" ")[0] in WRITES]
        statements = [s.strip() for t, a in writes if t == "notion-update-data-source" for s in str(a.get("statements") or "").split(";") if s.strip()]
        self.assertEqual(len(statements), sum(len(v) for v in renames.values()))  # 39: one RENAME COLUMN per carried property
        self.assertTrue(all(st.startswith("RENAME COLUMN") for st in statements), statements)
        self.assertNotIn("notion-create-view", [t for t, _a in writes])
        self.assertNotIn("notion-create-database", [t for t, _a in writes])
        archive = next(e for e in self.notion.schemas.values() if e["name"] == ARCHIVE)
        self.assertIn("Imported type", archive["schema"])
        self.assertNotIn("Type", archive["schema"])


class TestViewNames(Replay):
    def test_a_view_named_otherwise_is_renamed_not_made_twice(self):
        """View names carry the plan's views step: a name differing in case or spacing counts; a
        view made under another name is listed again with the database's present names, and
        renamed with notion-update-view, not made again."""
        note = self.build(self.typed("build-workspace", self.build_args()), until="Views of ")
        self.assertIn("named exactly as listed", note)
        loose = re.search(r"^Views of (.+?) \(", note, re.MULTILINE).group(1)
        where = re.search(r"database_id ([0-9a-f-]{36}) and data_source_id (collection://[0-9a-f-]{36})", note)
        for line in note.splitlines():
            match = VIEW_LINE.match(line)
            if match:
                args = {"database_id": where.group(1), "data_source_id": where.group(2), "type": match.group(2),
                        "name": "  " + match.group(1).upper().replace(" ", "   ") + " "}
                if match.group(3):
                    args["configure"] = match.group(3)
                self.call("notion-create-view", args)
        note = self.fetch_views(note)
        other = re.search(r"^Views of (.+?) \(", note, re.MULTILINE).group(1)
        self.assertNotEqual(loose, other)  # the loose names counted: the next database's views
        where = re.search(r"database_id ([0-9a-f-]{36}) and data_source_id (collection://[0-9a-f-]{36})", note)
        lines = [VIEW_LINE.match(line) for line in note.splitlines() if VIEW_LINE.match(line)]
        for index, match in enumerate(lines):
            args = {"database_id": where.group(1), "data_source_id": where.group(2), "type": match.group(2),
                    "name": "A name of my own" if index == 0 else match.group(1)}
            if match.group(3):
                args["configure"] = match.group(3)
            self.call("notion-create-view", args)
        note = self.fetch_views(note)
        self.assertIn("These views of %s are not as the pack gives them" % other, note)
        first = workspace.view_specs(self.resolved["databases"][other], self.resolved)[0]
        self.assertEqual([VIEW_LINE.match(l).group(1) for l in note.splitlines() if VIEW_LINE.match(l)], [first["name"]])
        self.assertIn("Its views now: Default view, A name of my own", note)
        self.assertIn("renamed with notion-update-view", note)
        _ds, entry = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == other)
        mine = next(v for v in entry["views"] if v["name"] == "A name of my own")
        self.call("notion-update-view", {"view_id": "view://" + mine["id"], "name": first["name"]})
        note = self.fetch_views(note)
        note = self.build(note)
        self.assertNotIn("not made", note)
        made = [a["name"] for t, a in self.calls if t == "notion-create-view" and "database_id" in a]
        self.assertEqual(len(made), sum(len(workspace.view_specs(self.resolved["databases"][n], self.resolved)) for n in workspace.build_order(self.resolved)))


class TestCompanyBuildReplay(Replay):
    pack = "company"
    connection = COMPANY

    PLACED = ("Confidential register", "Brand Kit")  # packs 3.0.0: in Direction, HR & Legal; under the main wiki's « Brand Kit » page

    def place_pages(self):
        """The admin's act in the app: a page of the teamspace Direction, HR & Legal and the main
        wiki's « Brand Kit » page (invented, in the stand-in): what --place names."""
        pages = {}
        for name, title in zip(self.PLACED, ("Direction, HR & Legal", "Brand Kit")):
            pages[name] = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": title}}]}))["pages"][0]["id"]
        return pages

    @staticmethod
    def place_args(pages):
        return "".join(' --place "%s=%s"' % (name, page) for name, page in pages.items())

    def made_under(self):
        """database name -> the page it was made under, in the stand-in."""
        return {e["name"]: checks.normalize_id(str(e.get("parent_page_id") or "")) for e in self.notion.schemas.values()}

    def test_the_company_pack_built_from_empty(self):
        """The company build adds the group lookup, the README page and the databases placed outside
        the parent page: built from empty with no --place, the Confidential register and the Brand
        Kit are not made (never under --parent), the relation to Brand Kit waits, and the closing note says why and how;
        connect and check agree with the settings page."""
        self.assertEqual([n for n in workspace.build_order(self.resolved) if workspace.placed_elsewhere(self.resolved, n)], list(self.PLACED))
        first = self.typed("build-workspace", self.build_args())
        self.assertIn("Confidential register, in the teamspace Direction, HR & Legal, zone confidential: not built in this run", first)
        self.assertIn("Brand Kit, under the Main wiki's page « Brand Kit »: not built in this run", first)
        note = closing = self.build(first)
        self.assertIn("Still incomplete: no company group id", note)  # no group exists in the stand-in
        self.assertNotIn("no data source id for", note)               # said below, with the page to make
        acts = {int(n): words for n, words in re.findall(r"^\((\d+)\) (.+)$", note, re.MULTILINE)}
        order = ["the containers", "the main wiki's page moved", "the teamspace and its members, then who reads a row", "the Inbox's rights", '"Turn into wiki"', "these wikis, which no tool makes",
                 "these databases, which the pack places outside", "these properties", "in these views", "the page templates", "the review periods", "Database icons", "Lock page on each container"]
        self.assertEqual([next((n for n, w in acts.items() if w.startswith(words)), None) for words in order], list(range(1, len(order) + 1)))
        self.assertIn("add the Verification property to these databases (Notion's Business or Enterprise plan): Projects, People, Organizations, Deals, "
                      "Concepts 180 days", note)
        self.assertIn("(7) these databases, which the pack places outside the parent page, were not built: the build never makes them under "
                      "--parent", note)
        self.assertIn('type /abrain:build-workspace again with --place "<database>=<that page\'s URL or id>"', note)
        made = [args["title"] for tool, args in self.calls if tool == "notion-create-database"]
        self.assertEqual(made, [n for n in workspace.build_order(self.resolved) if n not in self.PLACED])
        batches = [len(runs_module()._split_statements(a["statements"])) for t, a in self.calls if t == "notion-update-data-source" and a.get("statements")]
        self.assertEqual(max(batches), 12)                               # Decisions' 13 relations: two calls
        self.assertTrue(all(under == checks.normalize_id(self.parent) for under in self.made_under().values()))
        self.assertEqual(len([r for r in self.notion.rows.values() if r.get("title") == workspace.README_TITLE]), 1)
        note = self.connect()
        self.assertIn("The binding of %s is written" % self.connection, note)
        self.hand_steps()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertIn("the binding matches the settings page", text)
        differences = re.findall(r"^- (.+)$", text, re.MULTILINE)
        # Content's relation to the Brand Kit waits for it, as a relation to a database not made yet.
        self.assertEqual(differences, ["Assets used (relation) is missing"])
        self.resolved = workspace.resolved_pack("company", workspace.default_modules("company", PACKS), PACKS)
        self.resolved["databases"] = {n: d for n, d in self.resolved["databases"].items() if n not in self.PLACED}  # the databases made
        self.views_hold_their_configure()
        self.icons_hold()
        # What the pack gives no DDL for stays the admin's, said with its reason.
        self.assertIn("Open tasks: the rollup (no DDL function says count not Complete", closing)
        # Level is computed from Access by a formula no text gives and nothing reads: nobody is asked for it, and the doctor above does not miss it.
        self.assertNotIn("Level", closing)
        self.assertFalse([e["name"] for e in self.notion.schemas.values() if "Level" in e["schema"]])
        self.assertIn("Deals, Pipeline: each column's calculation: sum of Weighted", closing)

    def container_pages(self):
        """The admin's act in the app (packs 3.0.5): « Hubs » and « Agents », two empty pages beside the parent page."""
        return {name: json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": name}}]}))["pages"][0]["id"]
                for name in ("Hubs", "Agents")}

    def test_the_containers_named_with_container_hold_their_databases(self):
        """Packs 3.0.5: each database is made under its container, the settings page under « Agents »;
        an empty container gets its icon and its gray callout; the settings page records the three containers, connect copies them
        into the binding, the start text names them, and the doctor finds each database in its container."""
        pages = self.container_pages()
        args = self.build_args() + "".join(' --container "%s=%s"' % (n, p) for n, p in pages.items())
        first = self.typed("build-workspace", args)
        self.assertIn("Containers: Hubs 10 (%s), Data foundation 4, Agents 1 (%s)." % (pages["Hubs"], pages["Agents"]), first)
        closing = self.build(first)
        held = {n: checks.normalize_id(i) for n, i in pages.items()}
        expected = {n: held.get(workspace.container_of(self.resolved, n)) or checks.normalize_id(self.parent)
                    for n in workspace.build_order(self.resolved) if n not in self.PLACED}
        self.assertEqual(self.made_under(), expected)
        settings_page = next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)
        self.assertEqual(checks.normalize_id(str(settings_page.get("parent_page_id"))), held["Agents"])
        for name, page in held.items():
            container = next(c for c in workspace.containers(self.resolved) if c["name"] == name)
            row = self.notion.rows[pages[name]]
            self.assertIn('<callout icon="%s" color="gray_bg">%s</callout>' % (container["icon"], container["callout"]), row.get("content") or "")
            self.assertTrue(checks.same_icon(row.get("icon"), container["icon"]), (name, row.get("icon")))
        self.assertNotIn("the containers « Hubs »", closing)  # none missing
        self.assertIn("Lock page on each container", closing)
        self.assertIn("the main wiki's page moved beside the containers", closing)
        note = self.connect()
        self.assertIn("The binding of %s is written" % self.connection, note)
        binding = json.loads((self.binding_dir / ("%s.json" % self.connection)).read_text(encoding="utf-8"))
        self.assertEqual({n: checks.normalize_id(e["page_id"]) for n, e in binding["containers"].items()},
                         dict(held, **{"Data foundation": checks.normalize_id(self.parent)}))
        read_map = starttext_module().read_map(binding)
        self.assertIn("containers ", read_map)
        self.assertIn("Hubs %s" % binding["containers"]["Hubs"]["page_id"], read_map)
        self.assertNotIn("parent page %s" % binding.get("parent_page_id"), read_map)
        self.hand_steps()
        _first, notes = self.check()
        text = "\n".join(notes)
        self.assertIn("it sits in its container « Hubs »", text)
        self.assertIn("it sits in its container « Agents »", text)
        self.assertNotIn("not its container", text)
        self.assertIn("is not read: no hosted tool exposes it", text)

    def test_without_container_pages_the_databases_stay_under_the_parent_and_the_note_says_how(self):
        """A build with no --container (or a structure built before 3.0.5): every database under the parent page, as before; the
        closing note and the doctor name the containers that lack a page, with the fix."""
        closing = self.build(self.typed("build-workspace", self.build_args()))
        self.assertTrue(all(under == checks.normalize_id(self.parent) for under in self.made_under().values()))
        self.assertIn("the containers « Hubs », « Agents »: no page was given for them (--container)", closing)
        self.connect()
        self.hand_steps()
        _first, notes = self.check()
        self.assertIn("No page is recorded for « Hubs », « Agents »", "\n".join(notes))

    def test_container_names_a_container_beside_the_parent_only(self):
        for value, words in (("Data foundation=%s" % new_id("c1c1"), "which is the page --parent names"),
                             ("Wardrobe=%s" % new_id("c1c2"), "which is no container of the company pack"),
                             ("Hubs=", "needs the page's URL or id")):
            with self.subTest(value):
                note = self.typed("build-workspace", self.build_args() + ' --container "%s" --dry-run' % value)
                self.assertIn(words, note)
                self.assertIn("Nothing was read or written", note)

    def test_a_stopped_build_whose_hubs_were_moved_out_is_not_built_twice(self):
        """The parent page holds the back office and no hub, and no settings page is found: finished as the person asks (--finish), the hubs
        may still sit in « Hubs » beside it, so the build stops before making anything; with --container naming « Hubs », its databases are
        read and adopted."""
        pages = self.container_pages()
        self.build(self.typed("build-workspace", self.build_args() + "".join(' --container "%s=%s"' % (n, p) for n, p in pages.items())))
        settings = next(k for k, r in self.notion.rows.items() if r.get("title") == workspace.SETTINGS_TITLE)
        self.notion.rows[settings]["title"] = "abrain settings (renamed away)"  # the search no longer finds it
        runs_module().journal(self.connection, self.env()).clear()               # another machine: no journal
        self.session_id = "replay-again"
        self.calls.clear()
        note = self.build(self.typed("build-workspace", self.build_args() + " --finish"), until="The build stops here")
        self.assertIn("holds databases of the pack's back office", note)
        self.assertIn("no hub", note)
        self.assertFalse([t for t, _a in self.calls if t == "notion-create-database"])
        self.session_id = "replay-third"
        runs_module().journal(self.connection, self.env()).clear()
        note = self.typed("build-workspace", self.build_args() + " --finish" + "".join(' --container "%s=%s"' % (n, p) for n, p in pages.items()))
        note = self.build(note, until="notion-create-database")
        self.assertFalse([t for t, _a in self.calls if t == "notion-create-database" and _a.get("title") in workspace.build_order(self.resolved)])

    def test_a_database_placed_elsewhere_is_built_under_the_page_place_names(self):
        """Typed again with --place once the admin made the pages, the build makes
        the Confidential register in its teamspace's page and the Brand Kit under the wiki's « Brand
        Kit » page, never under --parent; Content's relation to the Brand Kit, which waited, is added, and with the module import
        the six relations to the register; the settings page then lists both, and the closing note no longer names them."""
        self.build(self.typed("build-workspace", self.build_args() + " --modules content,crm,wiki,import"))
        self.connect()
        self.calls = []
        self.session_id = "replay-again-" + os.urandom(4).hex()         # typed again on the built workspace, still with no --place
        again = self.build(self.typed("build-workspace", self.build_args()))
        self.assertEqual([a for t, a in self.calls if t == "notion-create-database"], [])
        self.assertIn("were not built: the build never makes them under --parent", again)
        pages = self.place_pages()
        self.calls = []
        self.session_id = "replay-place-" + os.urandom(4).hex()
        first = self.typed("build-workspace", self.build_args() + self.place_args(pages))
        for name in self.PLACED:
            self.assertIn("%s, %s: built under %s (--place)" % (name, workspace.placed_elsewhere(self.resolved, name), workspace.dashed(pages[name])), first)
        closing = self.build(first)
        made = [a for t, a in self.calls if t == "notion-create-database"]
        self.assertEqual([a["title"] for a in made], list(self.PLACED))      # nothing else made twice
        under = self.made_under()
        for name in self.PLACED:
            self.assertEqual(under[name], checks.normalize_id(pages[name]), name)
        statements = [a.get("statements") or "" for t, a in self.calls if t == "notion-update-data-source"]
        self.assertTrue(any('ADD COLUMN "Assets used"' in s for s in statements), statements)
        for prop in ("Confidential meeting", "Confidential report", "Confidential source"):  # packs 3.0.3: on Timeline / Evidence and Decisions
            self.assertEqual(sum('ADD COLUMN "%s"' % prop in s for s in statements), 2, prop)
        self.assertNotIn("were not built", closing)
        settings = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        for name in self.PLACED:
            self.assertTrue(checks.normalize_id(str(settings["databases"][name]["data_source_id"])), name)

    def test_the_wikis_wiki_names_reach_the_settings_page_then_the_binding(self):
        """Typed again with --wiki once the admin made the wikis in the app, the build fetches each one, records its
        data source (or its page, when it is not a wiki yet) and the bootstrap page on the settings page, and makes nothing else;
        /abrain:connect then records them in the binding, the company's main wiki being its wiki page."""
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        delivery = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Delivery & Clients"}}]}))["pages"][0]["id"]
        direction = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Direction, HR & Legal"}}]}))["pages"][0]["id"]
        boot = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Bootstrap index and schema"}}]}))["pages"][0]["id"]
        wid, ds = self.notion.turn_into_wiki(delivery)
        self.calls = []
        self.session_id = "replay-wikis-" + os.urandom(4).hex()
        args = self.build_args() + ' --wiki "Delivery & Clients=%s" --wiki "Direction, HR & Legal=%s" --wiki "bootstrap=%s"' % (delivery, direction, boot)
        first = self.typed("build-workspace", args)
        self.assertIn("Recorded on the settings page", first)
        closing = self.build(first)
        self.assertEqual([a for t, a in self.calls if t == "notion-create-database"], [])
        fetched = {checks.normalize_id(str(a.get("id"))) for t, a in self.calls if t == "notion-fetch"}
        self.assertTrue({checks.normalize_id(delivery), checks.normalize_id(direction)} <= fetched)
        self.assertNotIn(checks.normalize_id(boot), fetched)  # a page id is all the binding needs of it
        settings = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        self.assertEqual(settings["wikis"]["Delivery & Clients"], {"page_id": wid, "data_source_id": checks.normalize_id(ds), "title": "Delivery & Clients", "title_property": "Page"})
        added = [a for t, a in self.calls if t == "notion-update-data-source" and checks.normalize_id(str(a["data_source_id"])) == checks.normalize_id(ds)]
        self.assertEqual([[s.split('"')[1] for s in a["statements"].split("; ")] for a in added], [["Status", "Written by", "Created", "Author", "Agent"]])
        self.assertIn("Written by", self.notion.schemas[workspace.dashed(ds)]["schema"])
        order = [t for t, a in self.calls if a in added or (t in ("notion-update-page", "notion-create-pages") and "abrain_settings" in json.dumps(a))]
        self.assertEqual(order, ["notion-update-data-source", "notion-update-page"])  # the settings page names the pack once the property is there
        self.calls = []
        self.session_id = "replay-wikis-again-" + os.urandom(4).hex()
        self.build(self.typed("build-workspace", self.build_args()))  # typed once more, with no --wiki: the recorded ones are read, nothing is added
        self.assertIn(wid, [checks.normalize_id(str(a.get("id"))) for t, a in self.calls if t == "notion-fetch"])
        self.assertEqual([a for t, a in self.calls if t == "notion-update-data-source" and a.get("statements")], [])
        self.assertEqual(settings["wikis"]["Direction, HR & Legal"], {"page_id": checks.normalize_id(direction)})
        self.assertEqual(settings["pages"]["bootstrap"], {"page_id": checks.normalize_id(boot)})
        self.assertIn("The settings page is written", closing)
        note = self.connect()
        self.assertIn("Wikis recorded: Main wiki (a page, not a wiki yet), Delivery & Clients (collection://%s), Direction, HR & Legal (a page, "
                      "not a wiki yet); not recorded: Brain manual; the Brain manual's bootstrap page %s" % (checks.normalize_id(ds), checks.normalize_id(boot)), note)
        binding = session.load_bindings(self.binding_dir)[0][self.connection]
        self.assertEqual(binding["wikis"]["Delivery & Clients"], {"page_id": wid, "data_source_id": checks.normalize_id(ds), "title": "Delivery & Clients", "title_property": "Page"})
        self.assertEqual(binding["pages"]["bootstrap"]["page_id"], checks.normalize_id(boot))
        first, _notes = self.check()
        self.assertIn("the binding records the wikis Main wiki, Delivery & Clients, Direction, HR & Legal; not Brain manual", first)

    def test_place_names_only_a_database_the_pack_places_elsewhere(self):
        for args, reason in (('--place "Tasks=%s"' % ("ab" * 16), "--place names Tasks, which the pack places under the parent page"),
                             ('--place "Nowhere=%s"' % ("ab" * 16), "--place names 'Nowhere', which is no database of the company pack"),
                             ('--place "Brand Kit="', "--place Brand Kit needs the page's URL or id")):
            with self.subTest(args):
                note = self.typed("build-workspace", "%s %s" % (self.build_args(), args))
                self.assertIn(reason, note)
                self.assertIn("Nothing was read or written.", note)
        self.assertEqual(self.calls, [])

    def turn_the_wiki_into_a_notion_wiki(self, icon):
        """The person's "Turn into wiki" in the app, on the wiki page the build made: a fetch of it then returns a wiki's database."""
        wiki_id = next(p for p, r in self.notion.rows.items() if not r.get("data_source_id") and r.get("parent_page_id")
                       and checks.normalize_id(r["parent_page_id"]) == checks.normalize_id(self.parent)
                       and r.get("title") not in (workspace.SETTINGS_TITLE, workspace.README_TITLE))
        return self.notion.turn_into_wiki(wiki_id, above=self.parent, icon=icon)

    def test_a_wiki_turned_into_a_notion_wiki_is_read_as_a_database(self):
        """A Notion wiki is a database: its icon read as a page's, the hook would give no next step
        after its fetch and the build would stop. The build reads the database's icon, records the
        wiki's data source, adds Brand Kit's Rule and writes the settings page; it never sends an
        icon call on the wiki database, whether its icon is the pack's or not."""
        for icon in (self.resolved["pages"]["wiki"]["icon"], "🍋"):
            with self.subTest(icon=icon):
                self.tearDown()
                self.setUp()
                placed = self.place_args(self.place_pages())  # the Brand Kit, whose Rule waits for the wiki, is made under its own page
                self.build(self.typed("build-workspace", self.build_args() + placed))
                self.connect()
                wiki_id, ds = self.turn_the_wiki_into_a_notion_wiki(icon)
                self.calls = []
                self.session_id = "replay-wiki-" + os.urandom(4).hex()
                closing = self.build(self.typed("build-workspace", self.build_args() + placed))
                differs = icon != self.resolved["pages"]["wiki"]["icon"]
                self.assertEqual("a Notion wiki is a database: its icon is set in the app" in closing, differs, closing[-800:])
                statements = [a.get("statements") or "" for t, a in self.calls if t == "notion-update-data-source"]
                self.assertTrue(any('ADD COLUMN "Rule"' in s and workspace.dashed(ds) in s for s in statements), statements)
                sent = [a for t, a in self.calls if t.startswith("notion-update-page") and checks.normalize_id(str(a.get("page_id"))) == wiki_id]
                self.assertEqual(sent, [])  # a database's icon is the admin's
                settings = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
                self.assertEqual(checks.normalize_id(str(settings["pages"]["wiki"].get("data_source_id"))), checks.normalize_id(ds))

    def test_module_on_adds_its_views_to_the_databases_already_there(self):
        """/abrain:module crm on makes Deals and its views, and the crm view of a database already there (Tasks' "Sales
        follow-ups"), whose part for the app the closing note gives; its other views are not touched, and a second « on » makes nothing."""
        modules = [m for m in workspace.default_modules("company", PACKS) if m != "crm"]
        self.resolved = workspace.resolved_pack("company", modules, PACKS)
        self.build(self.typed("build-workspace", self.build_args() + " --modules " + ",".join(modules)))
        self.connect()
        self.resolved = workspace.resolved_pack("company", sorted(set(modules) | {"crm"}), PACKS)
        note = self.typed("module", "crm on --connection %s" % self.connection)
        for _turn in range(300):
            if "The settings page is written" in note:
                break
            if "for its live schema: " in note:  # a module run reads the databases already there first
                for ds in re.findall(r"collection://([0-9a-f]{32})", note.split("for its live schema: ", 1)[1]):
                    note = self.call("notion-fetch", {"id": "collection://" + ds})
                continue
            note = self.step(note)
        self.assertIn("The settings page is written", note)
        self.assertEqual([a["title"] for t, a in self.calls if t == "notion-create-database"][-1], "Deals")
        tasks = next(e for e in self.notion.schemas.values() if e["name"] == "Tasks")
        self.assertEqual([v["name"] for v in tasks["views"]].count("Sales follow-ups"), 1)
        made = [a["name"] for t, a in self.calls if t == "notion-create-view" and checks.normalize_id(str(a.get("database_id"))) == checks.normalize_id(tasks["database_id"])]
        self.assertEqual(made[-1:], ["Sales follow-ups"])
        self.assertEqual(len(made), len(set(made)))
        self.assertIn("Tasks, Sales follow-ups: filter Projects contains the project that carries sales", note)
        settings = notionread.parse_settings(next(r for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE)["content"])
        self.assertEqual(settings["databases"]["Tasks"]["view_ids"], sorted(checks.normalize_id(v["id"]) for v in tasks["views"]))
        for state in ("on", "off", "on"):  # typed again, then off and on: the view is there
            self.connect()
            self.calls, self.session_id = [], "replay-crm-" + os.urandom(4).hex()
            self.build(self.typed("module", "crm %s --connection %s" % (state, self.connection)))
            self.assertEqual([a for t, a in self.calls if t in ("notion-create-view", "notion-create-database")], [], state)


    def test_module_on_places_a_new_hub_under_hubs(self):
        """Packs 3.0.5: a module run on a workspace whose settings page records the containers makes its new hub
        (crm's Deals) under « Hubs », as the build does."""
        pages = self.container_pages()
        modules = [m for m in workspace.default_modules("company", PACKS) if m != "crm"]
        self.resolved = workspace.resolved_pack("company", modules, PACKS)
        self.build(self.typed("build-workspace", self.build_args() + " --modules " + ",".join(modules)
                              + "".join(' --container "%s=%s"' % (n, p) for n, p in pages.items())))
        self.connect()
        self.resolved = workspace.resolved_pack("company", sorted(set(modules) | {"crm"}), PACKS)
        note = self.typed("module", "crm on --connection %s" % self.connection)
        for _turn in range(300):
            if "The settings page is written" in note:
                break
            if "for its live schema: " in note:
                for ds in re.findall(r"collection://([0-9a-f]{32})", note.split("for its live schema: ", 1)[1]):
                    note = self.call("notion-fetch", {"id": "collection://" + ds})
                continue
            note = self.step(note)
        self.assertIn("The settings page is written", note)
        self.assertEqual(self.made_under()["Deals"], checks.normalize_id(pages["Hubs"]))
        # The guard writes in no database the binding lacks: the template waits for the next connect, and the note says so.
        deals = next(e for e in self.notion.schemas.values() if e["name"] == "Deals")
        self.assertNotIn("made_templates", deals)
        self.assertIn("Deal page: once /abrain:connect knows its database, /abrain:build-workspace typed again makes it", note)
        self.connect()
        self.build(self.typed("build-workspace", self.build_args() + " --modules " + ",".join(modules + ["crm"])))
        self.assertEqual([n for _i, n in deals["made_templates"]], ["Deal page"])


class ARequestThatWouldComeBack(Replay):
    """No note asks twice for a call whose answer it could not use: seen on a --place page that is a wiki, whose fetch the plan asked for
    without end. Each page a run reads is given here in the shape its step does not expect."""

    REQUEST = re.compile(r"(?m)^Next\b[^\n]*notion-")

    def page(self, title):
        return json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": title}}]}))["pages"][0]["id"]

    def run_it(self, more="", args=None):
        """The build typed, to its end or to the note that stops it: no request comes back, and each call has its note."""
        self.calls, self.session_id = [], "replay-repeat-" + os.urandom(4).hex()
        note, asked = self.typed("build-workspace", (args or self.build_args()) + more), []
        while self.REQUEST.search(note):
            request = note[self.REQUEST.search(note).start():]
            self.assertNotIn(request, asked)
            asked.append(request)
            note = self.step(note)
            self.assertTrue(note, "no note answers: %s" % request[:300])
        return note

    def built(self, more=""):
        self.build(self.typed("build-workspace", self.build_args() + more))
        self.connect()

    def stops(self, note, *words):
        for said in ("nothing was made",) + words:
            self.assertIn(said, note)
        self.assertEqual(self.written(), [])


class TestAPageOfTheBuildThatIsAWiki(ARequestThatWouldComeBack):
    def test_the_parent_page(self):
        self.notion.turn_into_wiki(self.parent)
        self.stops(self.run_it(), "The parent page (%s) is a wiki, and a database is made under a plain page. In the app, make a page beside it, then type "
                                  "the command again with --parent <that page>" % self.parent)

    def test_a_container(self):
        hubs, agents = self.page("Hubs"), self.page("Agents")
        self.notion.turn_into_wiki(hubs)
        more = ' --container "Hubs=%s" --container "Agents=%s"' % (hubs, agents)
        self.stops(self.run_it(more), "The container « Hubs » (%s) is a wiki" % hubs, 'make a page beside the parent page, then type the command again with '
                                                                                     '--container "Hubs=<that page>"')

    def test_once_the_workspace_is_built(self):
        """Its containers and its parent page turned into wikis since: a run with no database to make reads their icons, which are the admin's,
        and goes on; one that has a database to make stops, and says to undo the wiki, since another page would be another structure."""
        hubs, agents = self.page("Hubs"), self.page("Agents")
        self.built(' --container "Hubs=%s" --container "Agents=%s"' % (hubs, agents))
        for page in (hubs, self.parent):
            self.notion.turn_into_wiki(page)
        self.assertIn("The settings page is written", self.run_it())
        self.no_icon_call_on_a_database()
        held = self.settings()
        gone = held["databases"].pop("Documents")
        self.settings_row()["content"] = workspace.settings_markdown(held)
        del self.notion.schemas[workspace.dashed(gone["data_source_id"])]
        self.stops(self.run_it(), "The parent page (%s) is a wiki" % self.parent, "undo the wiki (••• › More › Undo wiki), then type the command again.")

    def test_a_page_named_for_two_things_answers_for_both(self):
        manual = self.page("Manual")
        note = self.run_it(' --container "Hubs=%s" --wiki "Brain manual=%s"' % (manual, manual))
        self.assertIn("The settings page is written", note)
        settings = self.settings()
        self.assertEqual((settings["containers"]["Hubs"]["page_id"], settings["wikis"]["Brain manual"]["page_id"]), (checks.normalize_id(manual),) * 2)

    def test_two_containers_or_two_wikis_on_one_page_are_refused_as_typed(self):
        one = self.page("One")
        for more, said in ((' --container "Hubs=%s" --container "Agents=%s"' % (one, one), "--container names the page %s for Hubs and Agents" % one),
                           (' --container "Hubs=%s"' % self.parent, "--container names for Hubs the page --parent names"),
                           (' --wiki "Main wiki=%s" --wiki "Brain manual=%s"' % (one, one), "--wiki names the page %s for Main wiki and Brain manual" % one)):
            with self.subTest(more):
                note = self.run_it(more)
                self.assertIn(said, note)
                self.assertIn("is a page of its own", note)
                self.assertEqual(self.calls, [])


class TestTheRegistersPageIsAWiki(ARequestThatWouldComeBack):
    """The company's Confidential register goes in the teamspace that also holds a wiki of the same name: its admin gives the wiki's page."""

    pack = "company"
    connection = COMPANY
    SAID = ("The page --place names for Confidential register (%s) is a wiki, and a database is made under a plain page. In the app, make a page in that wiki or "
            "beside it, then type the command again with --place \"Confidential register=<that page>\".")

    def test_the_run_stops_and_says_which_page_to_make(self):
        page = self.page("Direction, HR & Legal")
        place, wiki = ' --place "Confidential register=%s"' % page, ' --wiki "Direction, HR & Legal=%s"' % page
        self.notion.turn_into_wiki(page)
        for more in (place, place + wiki):  # a first build
            self.stops(self.run_it(more), self.SAID % page)
        self.built()
        for more in (place, place + wiki):  # and one typed again
            self.stops(self.run_it(more), self.SAID % page)
        inside = self.page("Register")      # what the note said to do
        self.assertIn("The settings page is written", self.run_it(wiki + ' --place "Confidential register=%s"' % inside))
        entry = next(e for e in self.notion.schemas.values() if e["name"] == "Confidential register")
        self.assertEqual(checks.normalize_id(entry["parent_page_id"]), checks.normalize_id(inside))

    def test_a_page_not_a_wiki_yet_takes_both(self):
        page = self.page("Direction, HR & Legal")
        note = self.run_it(' --place "Confidential register=%s" --wiki "Direction, HR & Legal=%s"' % (page, page))
        self.assertIn("The settings page is written", note)
        self.assertIn("Confidential register", self.settings()["databases"])
        self.assertEqual(self.settings()["wikis"]["Direction, HR & Legal"], {"page_id": checks.normalize_id(page)})

    def test_a_database_given_as_the_page(self):
        self.built()
        tasks = next(e["database_id"] for e in self.notion.schemas.values() if e["name"] == "Tasks")
        self.stops(self.run_it(' --place "Confidential register=%s"' % tasks), "is a database, and a database is made under a plain page", "make a page where Confidential register goes")

    def test_a_wiki_named_at_the_main_wikis_page(self):
        self.built()
        main = self.settings()["pages"]["wiki"]["page_id"]
        for _turn in range(2):  # a page, then a wiki
            note = self.run_it(' --wiki "Delivery & Clients=%s"' % main)
            self.assertIn("--wiki names for Delivery & Clients the page of the main wiki", note)
            self.assertEqual(self.written(), [])
            self.notion.turn_into_wiki(main, above=self.parent)

    def test_a_recorded_wiki_turned_back_into_a_page(self):
        """The settings page then records it as the page it is, and the last note says to turn it into a wiki; one turned into a wiki anew has
        another data source, which is recorded."""
        self.built()
        delivery, main = self.page("Delivery & Clients"), self.settings()["pages"]["wiki"]["page_id"]
        sources = [self.notion.turn_into_wiki(p, above=self.parent)[1] for p in (delivery, main)]
        self.run_it(' --wiki "Delivery & Clients=%s"' % delivery)
        self.assertEqual([self.settings()["wikis"]["Delivery & Clients"]["data_source_id"], self.settings()["pages"]["wiki"]["data_source_id"]], sources)
        for key in [k for k in self.notion.schemas if checks.normalize_id(k) in sources]:
            del self.notion.schemas[key]
        note = self.run_it()
        self.assertIn("The settings page is written", note)
        self.assertIn("these wikis, which no tool makes: Brain manual, Delivery & Clients", note)
        self.assertEqual(self.settings()["wikis"]["Delivery & Clients"], {"page_id": checks.normalize_id(delivery)})
        self.assertNotIn("data_source_id", self.settings()["pages"]["wiki"])
        anew = self.notion.turn_into_wiki(delivery, above=self.parent)[1]
        self.run_it(' --wiki "Delivery & Clients=%s"' % delivery)
        self.assertEqual(self.settings()["wikis"]["Delivery & Clients"]["data_source_id"], anew)


class TestASettingsPageThatCannotBeRead(ARequestThatWouldComeBack):
    def test_the_build_stops_and_makes_nothing_twice(self):
        self.built()
        row, whole = self.settings_row(), self.settings_row()["content"]
        for content in ("", "Notes of mine", whole[:len(whole) // 2]):
            for args in (self.build_args(), self.build_args().replace("--parent %s " % self.parent, "")):
                with self.subTest(content=content[:20], args=args[:60]):
                    row["content"] = content
                    self.stops(self.run_it(args=args), 'the page "abrain settings"', "holds no settings that can be read", "Version history", "a person renames it")
                    row["content"] = whole
        other = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": workspace.SETTINGS_TITLE}, "content": "Notes of mine"}]}))["pages"][0]["id"]
        self.assertIn("The settings page is written", self.run_it())  # with --parent, the one that names it is found beside another's page
        self.assertIsNone(notionread.parse_settings(self.notion.page(other)[1]["content"]))


class TestAnAnswerThePlanCannotUse(ARequestThatWouldComeBack):
    """The last defence, for a shape nobody has seen yet."""

    def answered(self, tool, args, result):
        call, self.notion.call = self.notion.call, lambda name, given: result
        try:
            return self.call(tool, args)
        finally:
            self.notion.call = call

    def test_the_call_that_was_asked_for_is_not_asked_again(self):
        self.typed("build-workspace", self.build_args())
        note = self.answered("notion-get-self", {}, "{}")
        self.assertIn("this notion-get-self was answered, and the plan could use nothing of the answer", note)
        self.assertIsNone(self.REQUEST.search(note))
        self.build(self.call("notion-get-self", {}))  # one that can be read goes on
        self.connect()
        self.session_id = "replay-unread"
        note = self.typed("build-workspace", self.build_args())
        while "for its live schema: " not in note:
            note = self.step(note)
        source = re.search(r"collection://[0-9a-f]{32}", note).group(0)
        said = self.answered("notion-fetch", {"id": source}, json.dumps({"title": "A shape nobody has seen"}))
        for words in ("do not make it again", "Report what was asked (notion-fetch of each database already in the workspace", "then the same command is typed again"):
            self.assertIn(words, said)
        self.assertEqual(self.answered("notion-fetch", {"id": self.parent}, json.dumps({"title": "Another page"})), "")  # not the call asked for: nothing to say
        self.assertIn("Recorded: the live schema of", self.call("notion-fetch", {"id": source}))


del ARequestThatWouldComeBack  # the classes above run it


if __name__ == "__main__":
    unittest.main()
