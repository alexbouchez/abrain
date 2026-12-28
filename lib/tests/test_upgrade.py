"""What the build does in a workspace that already exists, replayed against the stand-in (the harness of ``test_build_replay``): what it
reads before its first write, what it leaves alone, what it keeps of a person's choices, and what a run stopped halfway leaves behind.

An upgrade removes nothing and changes no row. Everything that could stop it is looked at before its first write."""

import copy
import json
import os
import re
import shutil
import unittest
from pathlib import Path

from fixtures import ARCHIVE, COMPANY, PACKS, checks, new_id  # noqa: F401  (fixtures puts lib/ on the path)
import session  # noqa: E402
import starttext  # noqa: E402
import test_build_replay  # noqa: E402  (its classes stay there: a name imported here would run them twice)
import workspace  # noqa: E402

Replay = test_build_replay.Replay


def of_the_import(resolved):
    """{database: the columns the module ``import`` adds}, its relations' back sides among them."""
    return {n: {p for p, s in db["properties"].items() if session.IMPORT in s["requires"]} for n, db in resolved["databases"].items()}


class ImportColumns(Replay):
    """The columns of an old import are a module: a new workspace has none, one built when they were part of the core keeps them."""

    def columns(self):
        every = of_the_import(workspace.resolved_pack(self.pack, [m for m, s in PACKS[self.pack]["modules"].items() if s.get("offered", True)], PACKS))
        return {e["name"]: sorted(every[e["name"]] & set(e["schema"])) for e in self.notion.schemas.values() if every.get(e["name"], set()) & set(e["schema"])}

    def test_a_new_workspace_is_born_without_them(self):
        note = self.build(self.typed("build-workspace", self.build_args()))
        self.assertEqual(self.columns(), {})
        names = [p for e in self.notion.schemas.values() for p in e["schema"]]
        self.assertEqual([p for p in names if p.startswith("Imported") or p in ("Original path", "Folder", "Memories")], [])
        self.assertNotIn("Imported not reviewed", [v["name"] for e in self.notion.schemas.values() for v in e["views"]])
        self.assertNotIn("Memory archive", note)  # nor is its admin told to hide what it never had
        self.assertEqual(self.settings()["modules"], sorted(workspace.default_modules(self.pack, PACKS)))
        self.connect()
        bound = session.load_bindings(self.binding_dir)[0]
        self.assertEqual(bound[self.connection]["first_pack_version"], PACKS[self.pack]["version"])
        self.assertNotIn("before abrain", starttext.session_text(bound, {}, None, starttext.entity_names(bound)))  # it holds nothing older
        self.hand_steps()
        _first, notes = self.check()
        self.assertEqual([l for l in "\n".join(notes).splitlines() if l.startswith("- ") and "Assets used" not in l], [])
        self.again()
        self.assertEqual(self.columns(), {})

    def test_the_module_adds_them_and_off_keeps_them(self):
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        self.calls = []
        self.build(self.typed("module", "import on --connection %s" % self.connection))
        want = of_the_import(workspace.resolved_pack(self.pack, workspace.default_modules(self.pack, PACKS) + ["import"], PACKS))
        waits = {"Confidential meeting", "Confidential report", "Confidential source"}  # their register is not built here
        self.assertEqual(self.columns(), {n: sorted(p - waits) for n, p in want.items() if p - waits and any(e["name"] == n for e in self.notion.schemas.values())})
        self.assertEqual([a["name"] for t, a in self.written() if t == "notion-create-view"], ["Imported not reviewed"])
        self.assertIn("import", self.settings()["modules"])
        held = self.columns()
        self.connect()
        self.session_id = "replay-off"
        self.build(self.typed("module", "import off --connection %s" % self.connection))
        self.assertEqual(self.columns(), held)
        self.assertNotIn("import", self.settings()["modules"])
        self.connect()
        self.again()  # off by a person's choice: their columns on the databases do not turn it on again
        self.assertNotIn("import", self.settings()["modules"])
        self.assertEqual(self.columns(), held)

    def older(self, version="3.0.12"):
        """A workspace built before the module existed."""
        self.build(self.typed("build-workspace", self.build_args() + " --modules " + ",".join(workspace.default_modules(self.pack, PACKS) + ["import"])))
        self.built_with(version)

    def test_a_workspace_that_has_them_keeps_them_and_nobody_is_asked(self):
        self.older()
        self.connect()
        bound = json.loads((self.binding_dir / (self.connection + ".json")).read_text(encoding="utf-8"))
        self.assertNotIn("import", bound["modules"])  # as the three real bindings are, built with packs 3.0.12 and 3.0.13
        self.assertNotIn("first_pack_version", bound)  # the start-up text takes it for an older one, and says where its older marks are explained
        self.assertIn("import", session.load_bindings(self.binding_dir)[0][self.connection]["modules"])
        held, rows = self.columns(), copy.deepcopy({k: r for k, r in self.notion.rows.items() if r.get("title") != workspace.SETTINGS_TITLE})
        self.assertTrue(held["Timeline / Evidence"] and held["Decisions"])
        for args in (self.build_args(), self.build_args() + " --modules " + ",".join(workspace.default_modules(self.pack, PACKS))):
            self.built_with("3.0.12")
            note = self.again(args)
            self.assertEqual(self.columns(), held)
            self.assertEqual([a["statements"] for t, a in self.written() if t == "notion-update-data-source" and a.get("statements")], [])
            self.assertEqual({k: r for k, r in self.notion.rows.items() if r.get("title") != workspace.SETTINGS_TITLE}, rows)
            self.assertIn("import", self.settings()["modules"])
            self.assertNotIn("module import", note)
        self.connect()
        _first, notes = self.check()
        self.assertNotIn("Settings that differ", "\n".join(notes))

    def test_columns_a_person_deleted_do_not_come_back(self):
        self.older()
        every = of_the_import(workspace.resolved_pack(self.pack, workspace.default_modules(self.pack, PACKS) + ["import"], PACKS))
        for entry in self.notion.schemas.values():
            for prop in every.get(entry["name"], ()):
                entry["schema"].pop(prop, None)
        tasks = next(e for e in self.notion.schemas.values() if e["name"] == "Tasks")
        tasks["schema"]["Folder"] = {"type": "rich_text"}  # their own, of a name the module uses too
        self.connect()
        self.again()
        self.assertEqual(self.columns(), {"Tasks": ["Folder"]})
        self.assertNotIn("import", self.settings()["modules"])

    def test_a_first_build_an_earlier_version_began_is_finished_with_them(self):
        """Stopped under an earlier version, its journal here or not: the databases made then hold the columns."""
        args = self.build_args() + " --modules " + ",".join(workspace.default_modules(self.pack, PACKS) + ["import"])
        for here in (True, False):
            with self.subTest(journal=here):
                self.tearDown()
                self.setUp()
                args = re.sub(r"--parent \S+", "--parent %s" % self.parent, args)
                note = self.typed("build-workspace", args)
                while "Decisions" not in [e["name"] for e in self.notion.schemas.values()]:
                    note = self.step(note)
                note = self.step(note)
                book = test_build_replay.runs_module().journal(self.connection, self.env())
                book.put("plan", {k: v for k, v in book.get("plan").items() if k != "version"})  # as an earlier version wrote it
                if not here:
                    book.clear()
                self.again(None if here else self.build_args() + " --finish")
                self.assertIn("import", self.settings()["modules"])
                self.assertIn("Imported supersedes", self.columns()["Timeline / Evidence"])


class TestImportColumnsInAPersonalWorkspace(ImportColumns):
    pass


class TestImportColumnsInACompanyWorkspace(ImportColumns):
    pack = "company"
    connection = COMPANY


del ImportColumns  # the two classes above run it


class TestTheModulesAPersonChose(Replay):
    """« Type the same command again » leaves every module as the person set it: the settings page says it, not the pack's defaults."""

    pack = "company"
    connection = COMPANY

    def modules_after(self, args=None):
        self.again(args)
        return self.settings()["modules"]

    def test_the_usual_arguments_change_no_module(self):
        chosen = ["content", "video"]  # crm and wiki are on by default, video is not
        self.resolved = workspace.resolved_pack("company", chosen, PACKS)
        self.build(self.typed("build-workspace", self.build_args() + " --modules " + ",".join(chosen)))
        for bound in (False, True):  # whether or not this machine is bound: the first note alone differs
            with self.subTest(bound=bound):
                if bound:
                    self.connect()
                self.assertEqual(self.modules_after(), chosen)
                self.assertNotIn("Deals", [e["name"] for e in self.notion.schemas.values()])
                self.assertEqual(self.written(), [w for w in self.written() if w[0] == "notion-update-page"])
        first = self.typed("build-workspace", self.build_args() + " --dry-run")
        self.assertIn("with the modules content, video, through", first)
        self.assertEqual(self.modules_after(self.build_args() + " --modules content"), ["content"])  # said: done

    def test_a_module_switched_from_a_machine_behind_changes_that_module_alone(self):
        self.build(self.typed("build-workspace", self.build_args() + " --modules content"))
        self.connect()  # this machine's binding, before a colleague turned video on
        self.settings_row()["content"] = workspace.settings_markdown(dict(self.settings(), modules=["content", "video"]))
        self.session_id = "replay-switch"
        self.build(self.typed("module", "wiki on --connection %s" % self.connection))
        self.assertEqual(self.settings()["modules"], ["content", "video", "wiki"])
        self.session_id = "replay-switch-off"
        self.build(self.typed("module", "wiki off --connection %s" % self.connection))
        self.assertEqual(self.settings()["modules"], ["content", "video"])

    def test_a_module_turned_off_does_not_pass_for_an_upgrade(self):
        """Turning a module off adds nothing: a workspace built with an earlier pack keeps that pack's version on its page."""
        self.build(self.typed("build-workspace", self.build_args()))
        self.built_with("3.0.12")
        self.connect()
        self.session_id = "replay-older-off"
        self.build(self.typed("module", "content off --connection %s" % self.connection))
        self.assertEqual(self.settings()["pack_version"], "3.0.12")
        self.assertEqual(self.settings()["modules"], ["crm", "wiki"])  # not « import »: a colleague's earlier plugin does not know it


class StoppedUpgradeBase(Replay):
    """A workspace built before a database joined the packs, and its upgrade."""

    modules = ("import",)
    ADDED = "Documents"

    def before_it(self, containers=False):
        """A workspace built before Documents joined the packs."""
        args = self.first_args()
        if containers:
            self.pages = {n: json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": n}}]}))["pages"][0]["id"] for n in ("Hubs", "Agents")}
            args += "".join(' --container "%s=%s"' % (n, i) for n, i in self.pages.items())
        self.build(self.typed("build-workspace", args))
        gone = next(d for d, e in self.notion.schemas.items() if e["name"] == self.ADDED)
        del self.notion.schemas[gone]
        for entry in self.notion.schemas.values():
            for prop in [n for n, s in entry["schema"].items() if s.get("target") and checks.normalize_id(s["target"]) == checks.normalize_id(gone)]:
                del entry["schema"][prop]
        held = self.settings()
        del held["databases"][self.ADDED]
        self.settings_row()["content"] = workspace.settings_markdown(held)
        self.built_with("3.0.12")
        self.connect()
        self.calls, self.session_id = [], "replay-upgrade-" + os.urandom(4).hex()

    def stopped(self):
        note = self.typed("build-workspace", self.build_args())
        while not self.made():
            note = self.step(note)
        return note

    def made(self):
        return [a["title"] for t, a in self.calls if t == "notion-create-database"]

    def documents(self):
        return [e for e in self.notion.schemas.values() if e["name"] == self.ADDED and not e.get("deleted")]

    def elsewhere(self):
        """Another Mac: neither the journal nor the binding is there."""
        self.state_dir = self.state_dir.parent / ("state-" + os.urandom(3).hex())


class StoppedUpgrade(StoppedUpgradeBase):
    """An upgrade that adds a database, stopped once it is made, then typed again where its journal is not: another Mac, or a temporary
    folder emptied. The database is found under the page it was made under, and made once."""

    def test_typed_again_without_its_journal(self):
        for containers in (False, True):
            with self.subTest(containers=containers):
                self.tearDown()
                self.setUp()
                self.before_it(containers)
                self.stopped()
                self.elsewhere()
                self.session_id = "replay-elsewhere"
                note = self.build(self.typed("build-workspace", self.build_args()))
                self.assertEqual((self.made(), len(self.documents())), ([self.ADDED], 1))
                self.assertIn("Documents added to May write", note)  # still said: it is new to this workspace
                self.assertEqual(checks.normalize_id(self.settings()["databases"][self.ADDED]["database_id"]), checks.normalize_id(self.documents()[0]["database_id"]))
                self.assertEqual(self.settings()["pack_version"], self.resolved["version"])
                self.connect()
                self.hand_steps()
                _first, notes = self.check()
                self.assertEqual([l for l in "\n".join(notes).splitlines() if l.startswith("- ") and "is missing" in l and "Confidential" not in l and "Assets used" not in l], [])

    def test_a_persons_own_base_of_that_name_stops_it_before_any_write(self):
        self.before_it()
        parent, own = checks.normalize_id(self.parent), new_id("d0c5")
        self.notion.schemas[own] = {"name": self.ADDED, "database_id": new_id("d0c6"), "deleted": False, "icon": None, "views": [], "parent_page_id": parent,
                                    "parent_title": "Home", "schema": {"Name": {"type": "title"}, "Client": {"type": "rich_text"}}}
        before = copy.deepcopy(self.notion.schemas)
        note = self.build(self.typed("build-workspace", self.build_args()), until="The build stops here")
        self.assertIn("bears the pack's name but not its schema", note)
        self.assertEqual((self.written(), self.notion.schemas), ([], before))

    def test_a_database_no_page_lists_any_more_stops_it(self):
        """In the trash or moved, it is named and nothing is made in this workspace in use; back where it was, or this machine's notes deleted, the
        same line goes to its end."""
        for back in (True, False):
            with self.subTest(back=back):
                self.tearDown()
                self.setUp()
                self.before_it()
                self.stopped()
                left = next(e for e in self.notion.schemas.values() if e["name"] == self.ADDED)
                home, elsewhere = left["parent_page_id"], checks.normalize_id(new_id("e15e"))
                for change in ({"parent_page_id": elsewhere}, {"parent_page_id": home, "deleted": True}):
                    left.update(change)
                    self.calls, self.session_id, before = [], "replay-left-" + os.urandom(4).hex(), copy.deepcopy(self.notion.state)
                    note = self.build(self.typed("build-workspace", self.build_args()), until="The build stops here")
                    self.assertIn("An earlier run on this machine made %s, and no page this command reads lists it any more" % self.ADDED, note)
                    self.assertNotIn("--parent", note)  # no new workspace beside this one
                    self.assertEqual((self.written(), self.notion.state), ([], before))
                if back:
                    left["deleted"] = False
                else:
                    shutil.rmtree(re.search(r"\(the folder ([^)]+)\)", note).group(1))
                self.calls, self.session_id = [], "replay-after-" + os.urandom(4).hex()
                self.build(self.typed("build-workspace", self.build_args()))
                self.assertEqual((self.made(), len(self.documents())), ([] if back else [self.ADDED], 1))
                self.assertEqual(checks.normalize_id(self.settings()["databases"][self.ADDED]["database_id"]), checks.normalize_id(self.documents()[0]["database_id"]))

    def test_a_journal_older_than_the_settings_page_is_set_aside(self):
        """Stopped here, finished on another Mac: what this Mac wrote down no longer says what is left to do."""
        self.before_it()
        self.stopped()
        here = self.state_dir
        self.elsewhere()
        self.session_id = "replay-finished"
        self.build(self.typed("build-workspace", self.build_args()))
        self.state_dir = here
        self.connect()
        self.again()
        self.assertEqual([t for t, _a in self.written()], ["notion-update-page"])  # the settings page alone
        self.assertEqual(len(self.documents()), 1)


class TestAStoppedUpgradeOfAPersonalWorkspace(StoppedUpgrade):
    pass


class TestAStoppedUpgradeOfACompanyWorkspace(StoppedUpgrade):
    pack = "company"
    connection = COMPANY

    def test_a_module_stopped_and_a_database_placed_elsewhere(self):
        """The same for /abrain:module, and for a database made under the page --place names."""
        self.build(self.typed("build-workspace", self.build_args() + " --modules content,wiki"))
        self.connect()
        self.ADDED, self.calls = "Deals", []
        note = self.typed("module", "crm on --connection %s" % self.connection)
        while not self.made():
            note = self.step(note)
        self.elsewhere()
        self.session_id = "replay-module"
        self.build(self.typed("module", "crm on --connection %s" % self.connection))
        self.assertEqual(self.made(), ["Deals"])
        self.connect()
        place = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Direction"}}]}))["pages"][0]["id"]
        args = self.build_args() + ' --place "Confidential register=%s"' % place
        self.ADDED, self.calls, self.session_id = "Confidential register", [], "replay-place"
        note = self.typed("build-workspace", args)
        while not self.made():
            note = self.step(note)
        self.session_id = "replay-place-again"
        note = self.typed("build-workspace", args)
        while "Next: notion-create-pages" not in note and "Next: notion-update-page" not in note:  # the same machine first, its journal there: it is found where --place says
            note = self.step(note)
        self.assertEqual((self.made(), len(self.documents())), (["Confidential register"], 1))
        self.elsewhere()
        self.session_id = "replay-place-elsewhere"
        self.build(self.typed("build-workspace", args))
        self.assertEqual((self.made(), len(self.documents())), (["Confidential register"], 1))


del StoppedUpgrade  # the two classes above run it


class FirstBuildElsewhere(Replay):
    """A first build stopped near its end and typed again with --finish on another Mac: its pages and its catch-all row are taken, as its
    databases are."""

    def until(self, note, words):
        while words not in note:
            note = self.step(note)
        return note

    def test_nothing_is_made_twice(self):
        # Before the settings page alone, once everything else is there.
        self.until(self.typed("build-workspace", self.build_args()), "Next: the icons the pack gives" if self.pack == "personal" else '"%s"' % workspace.SETTINGS_TITLE + ", the icon")
        shape = lambda: sorted(str(r.get("title") or (r.get("properties") or {}).get("Name")) for r in self.notion.rows.values())  # noqa: E731
        before = shape()
        self.state_dir = self.state_dir.parent / "state-elsewhere"
        self.calls, self.session_id = [], "replay-elsewhere"
        note = self.until(self.typed("build-workspace", self.build_args() + " --finish"), "Next: notion-query-data-sources through")
        other = next(d for d, e in self.notion.schemas.items() if e["name"] == "Tasks")
        self.assertEqual(self.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + workspace.dashed(other), "limit": 1}}), "")  # not the one asked
        note = self.build(note)
        self.assertIn("The settings page is written", note)
        self.assertEqual(sorted(shape()), sorted(before + [workspace.SETTINGS_TITLE]))
        self.assertEqual([a.get("title") for t, a in self.calls if t == "notion-create-database"], [])
        settings = self.settings()
        self.assertTrue(settings["catch_all"]["page_id"])
        for name in ("readme", "wiki") if self.pack == "company" else ():
            page = self.notion.page(settings["pages"][name]["page_id"])[1]
            self.assertEqual(checks.normalize_id(page["parent_page_id"]), checks.normalize_id(self.parent))

    def test_a_persons_page_of_that_name_is_not_taken(self):
        """Under a parent page with no database of the pack, no build stopped: the page is somebody's own."""
        theirs = json.loads(self.notion.call("notion-create-pages", {"parent": {"type": "page_id", "page_id": self.parent}, "pages": [
            {"properties": {"title": workspace.README_TITLE}, "content": "Mine."}]}))["pages"][0]["id"]
        self.build(self.typed("build-workspace", self.build_args()))
        self.assertNotIn(checks.normalize_id(theirs), json.dumps(self.settings()))


class TestAFirstPersonalBuildElsewhere(FirstBuildElsewhere):
    pass


class TestAFirstCompanyBuildElsewhere(FirstBuildElsewhere):
    pack = "company"
    connection = COMPANY


del FirstBuildElsewhere  # the two classes above run it


class TestWhatALaterPackAddsToADatabase(Replay):
    """A view a later pack adds to a database already there (the Timeline's Corrections): made whichever command comes first, and asked for again
    when a run stopped before it was made."""

    def views(self):
        return [v["name"] for v in next(e for e in self.notion.schemas.values() if e["name"] == ARCHIVE)["views"]]

    def setUp(self):
        super().setUp()
        self.build(self.typed("build-workspace", self.build_args() + " --modules content"))
        entry = next(e for e in self.notion.schemas.values() if e["name"] == ARCHIVE)
        entry["views"] = [v for v in entry["views"] if v["name"] != "Corrections"]
        self.built_with("3.0.12")
        self.connect()
        self.calls, self.session_id = [], "replay-later"

    def test_a_module_typed_before_the_build(self):
        self.build(self.typed("module", "wiki on --connection %s" % self.connection))
        self.assertEqual(self.views().count("Corrections"), 1)

    def test_a_run_stopped_before_it_is_made(self):
        note = self.typed("build-workspace", self.build_args())
        while "This pack adds to %s the views below" % ARCHIVE not in note:
            note = self.step(note)
        self.assertNotIn("Corrections", self.views())
        self.session_id = "replay-later-again"
        self.build(self.typed("build-workspace", self.build_args()))
        self.assertEqual(self.views().count("Corrections"), 1)

    def test_a_module_turned_off_says_what_only_the_build_adds(self):
        held = self.settings()
        del held["databases"]["Documents"]
        self.settings_row()["content"] = workspace.settings_markdown(held)
        self.built_with("3.0.12")
        self.connect()
        note = self.build(self.typed("module", "content off --connection %s" % self.connection))
        self.assertIn("Not in this workspace yet: Documents, which the admin's /abrain:build-workspace adds.", note)
        self.assertNotIn("no data source id for Documents", note)


class MissedSettingsPage(Replay):
    """A search ranks its results and gives ten by default: in a workspace that holds more than ten pages titled « abrain settings », one for
    each structure, it may leave out the very one a command is typed for (seen on 28-12-2026). A workspace in use is never taken for a new
    one for that: the page is found by this machine's binding, or on the page that lists it, and when both fail the command stops, writes
    nothing, and never tells anyone to touch one of their databases. That the page does not exist is the person's to say (--finish)."""

    modules = ("import",)
    TOUCH = re.compile(r"\b(rename|move|remove|set (?:it |that database |one )?aside|delete)\b", re.IGNORECASE)

    def in_use(self, containers=True, worked=True, **settings):
        """A workspace 0.6.0 built and somebody works in, in a Notion whose search lists the settings pages of others only."""
        self.pages = {n: self.page(n) for n in ("Hubs", "Agents")} if containers else {}
        self.build(self.typed("build-workspace", self.first_args() + self.named()))
        self.built_with("3.0.12", **settings)
        if worked:
            people = next(d for d, e in self.notion.schemas.items() if e["name"] == "People")
            self.notion.call("notion-create-pages", {"parent": {"type": "data_source_id", "data_source_id": people}, "pages": [{"properties": {"Name": "Nessa Pryce"}}]})
        others = [self.page(workspace.SETTINGS_TITLE, workspace.settings_markdown(dict(self.settings(), parent_page_id=new_id("e15e")))) for _n in range(2)]
        listed, self.searches, self.missed = self.notion.t_search, 0, True

        def search(args):
            self.searches += 1
            found = json.loads(listed(args))
            return json.dumps(dict(found, results=[r for r in found["results"] if (r["id"] in others) == self.missed or r["title"] != workspace.SETTINGS_TITLE]))
        self.notion.t_search = search
        self.own_id, self.own = next((k, r) for k, r in self.notion.rows.items() if r.get("title") == workspace.SETTINGS_TITLE)

    def page(self, title, content="", under=None):
        parent = {"parent": {"type": "page_id", "page_id": under}} if under else {}
        return json.loads(self.notion.call("notion-create-pages", dict(parent, pages=[{"properties": {"title": title}, "content": content}])))["pages"][0]["id"]

    def named(self):
        return "".join(' --container "%s=%s"' % (n, i) for n, i in self.pages.items())

    def line(self, more="", parent=True):
        line = self.build_args() + self.named() + more
        return line if parent else re.sub(r" --parent \S+", "", line)

    def bind(self):
        """This machine connected, one day its search found the page."""
        self.missed = False
        self.connect()
        self.missed, self.searches = True, 0

    def bound(self, **pages):
        """The binding file, its ``settings`` or « Agents » page changed when they are given."""
        file = self.binding_dir / (self.connection + ".json")
        held = json.loads(file.read_text(encoding="utf-8"))
        for name, page in pages.items():
            held["pages" if name == "settings" else "containers"][name] = {"page_id": checks.normalize_id(page)}
        file.write_text(json.dumps(held), encoding="utf-8")
        return held

    def unbound(self):
        (self.binding_dir / (self.connection + ".json")).unlink()

    def own_pages(self):
        found = [(r, test_build_replay.notionread.parse_settings(r["content"])) for r in self.notion.rows.values() if r.get("title") == workspace.SETTINGS_TITLE and not r.get("deleted")]
        return [r for r, held in found if held and checks.normalize_id(held["parent_page_id"]) == checks.normalize_id(self.parent)]

    def out_of_sight(self):
        """The settings page moved by a person to a page of theirs: no page of the workspace lists it."""
        self.own["parent_page_id"] = checks.normalize_id(self.page("My own notes"))

    def gone(self):
        """The settings page deleted for good: no fetch, no search and no page gives it."""
        del self.notion.rows[self.own_id]

    def follow(self, note):
        """The calls the notes name, made one after the other. One Notion refuses has no note: what the note before it says to do then is done."""
        while re.search(r"(?m)^(?:Next|Views of|These views|This pack adds)\b", note):
            try:
                note = self.step(note)
            except ValueError:  # refused
                other = re.search(r"Should Notion refuse it, go on with a fetch of ([0-9a-f-]{36})", note)
                if other:
                    note = self.call("notion-fetch", {"id": other.group(1)})
                elif "Should Notion refuse it, search %s for" % self.connection in note:
                    note = self.call("notion-search", {"query": workspace.SETTINGS_TITLE, "page_size": 50})
                else:
                    return "REFUSED, with no way out: " + note
        return note

    def run_it(self, args):
        """The build typed, to its end or to the note that stops it."""
        self.calls, self.session_id = [], "replay-missed-" + os.urandom(4).hex()
        return self.follow(self.typed("build-workspace", args))

    def upgraded(self, note):
        self.assertIn("The settings page is written", note)
        self.assertEqual([t for t, _a in self.written() if t in ("notion-create-database", "notion-create-pages")], [])
        self.assertEqual(len(self.own_pages()), 1)
        self.assertEqual(self.settings_now()["pack_version"], self.resolved["version"])
        self.assertIn("import", self.settings_now()["modules"])

    def settings_now(self):
        return test_build_replay.notionread.parse_settings(self.own["content"])

    def stops(self, note, *words):
        self.assertEqual((self.written(), self.notion.state), ([], self.before))
        for said in ("nothing was made",) + words:
            self.assertIn(said, note)
        self.assertIsNone(self.TOUCH.search(note), note)
        self.assertNotIn("Next:", note)
        self.assertEqual([k for k in test_build_replay.runs_module().journal(self.connection, self.env()).keys("") if k.startswith(("created-", "page-"))], [])

    def snapshot(self):
        self.before = copy.deepcopy(self.notion.state)

    def call(self, tool, args):
        self.last = super().call(tool, args)
        return self.last

    NOT_FOUND = 'The page "abrain settings" of this workspace was not found'

    # -- the page is there, and the search missed it
    def test_the_page_this_machines_binding_names_is_read(self):
        """--parent typed or not: the binding says which workspace is meant, and no other one the search lists is taken in its place."""
        for containers, parent in ((True, True), (False, True), (True, False)):
            with self.subTest(containers=containers, parent=parent):
                self.tearDown()
                self.setUp()
                self.in_use(containers)
                self.bind()
                self.out_of_sight()  # the binding is the only way left
                self.upgraded(self.run_it(self.line(parent=parent)))
                self.assertEqual(self.searches, 0)
        self.assertIn("No --parent: the workspace this machine is bound to, under %s." % workspace.dashed(self.parent), self.typed("build-workspace", self.line(" --dry-run", parent=False)))

    def test_that_page_refused_by_notion_the_search_goes_on(self):
        """No hook answers a fetch Notion refuses: the note before it says what comes next, and that search is taken."""
        self.in_use()
        self.bind()
        self.typed("build-workspace", self.line())
        note = self.call("notion-get-self", {})
        self.assertIn('Should Notion refuse it, search %s for "abrain settings" instead, with no page_url and page_size 50' % self.connection, note)
        self.calls = []
        self.upgraded(self.build(self.call("notion-search", {"query": workspace.SETTINGS_TITLE, "page_size": 50})))  # never asked for that page again

    def test_that_page_readable_and_holding_no_settings(self):
        """Emptied by somebody, the page in use being another one; and renamed then, as the message for a page of somebody's own says."""
        for title in (workspace.SETTINGS_TITLE, "Old notes"):
            with self.subTest(title=title):
                self.tearDown()
                self.setUp()
                self.in_use()
                self.bind()
                self.bound(settings=self.page(title, "Nothing left here"))
                self.upgraded(self.run_it(self.line()))  # « Agents » lists the right one

    def test_the_page_it_sits_on_lists_it(self):
        """A machine with no binding: « Agents » lists it, or the parent page in a structure with no container."""
        for containers in (True, False):
            with self.subTest(containers=containers):
                self.tearDown()
                self.setUp()
                self.in_use(containers)
                self.upgraded(self.run_it(self.line()))
                self.assertGreater(self.searches, 0)

    def test_agents_as_the_binding_names_it(self):
        """The binding's settings page was replaced, and the command names no container."""
        self.in_use()
        self.bind()
        self.bound(settings=self.page(workspace.SETTINGS_TITLE, workspace.settings_markdown(dict(self.settings_now(), parent_page_id=new_id("e15f")))))
        self.upgraded(self.run_it(self.build_args()))

    # -- the page is not found
    def test_when_both_fail_it_stops_and_touches_nothing(self):
        self.in_use()
        self.out_of_sight()
        self.snapshot()
        for line in (self.build_args(), self.line()):
            self.stops(self.run_it(line), self.NOT_FOUND, "Timeline / Evidence", "in Notion's trash, where they restore it", "give its address", "--finish")
        self.call("notion-fetch", {"id": self.own_id})  # the address the person gave
        self.assertIn("Recorded: the present settings", self.last)
        self.upgraded(self.build(self.last))

    def test_a_workspace_somebody_works_in_is_no_first_build(self):
        """--finish on a machine that knows nothing of it, and a journal left by a build this machine began and another finished: one row written
        by anybody is enough."""
        self.in_use()
        self.gone()
        self.snapshot()
        self.stops(self.run_it(self.line(" --finish")), "No first build left this workspace so: People holds « Nessa Pryce ».", "in Notion's trash",
                   "with --finish on a machine that /abrain:connect bound to this workspace")
        book = test_build_replay.runs_module().journal(self.connection, self.env())
        book.clear()
        mine = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == ARCHIVE)
        book.put("plan", {"pack": self.pack, "parent": checks.normalize_id(self.parent), "version": self.resolved["version"]})
        book.put("created-" + ARCHIVE, {"name": ARCHIVE, "database_id": mine[1]["database_id"], "data_source_id": mine[0]})
        note = self.run_it(self.line())
        self.assertIn("No first build left this workspace so: People holds « Nessa Pryce ».", note)
        self.assertEqual((self.written(), self.notion.state), ([], self.before))

    def test_a_query_that_cannot_be_read_is_no_empty_database(self):
        self.in_use()
        self.gone()
        self.calls, self.session_id = [], "replay-unread"
        note = self.typed("build-workspace", self.line(" --finish"))
        while "Next: notion-query-data-sources" not in note:
            note = self.step(note)
        asked = json.JSONDecoder().raw_decode(note[note.index("{"):])[0]
        query, self.notion.t_query_data_sources = self.notion.t_query_data_sources, lambda args: json.dumps({"message": "a shape nobody has seen"})
        self.assertIn("the plan could use nothing of the answer", self.call("notion-query-data-sources", {"data": asked}))
        self.notion.t_query_data_sources = query
        self.assertEqual(self.written(), [])

    def test_what_an_earlier_version_wrote_down_when_it_missed_the_page(self):
        """0.7.0 before this, and 0.6.0, took the databases for a stopped build's one by one until one did not fit: that is no sign of a build."""
        self.in_use()
        self.out_of_sight()
        self.snapshot()
        timeline = next((d, e) for d, e in self.notion.schemas.items() if e["name"] == ARCHIVE)
        book = test_build_replay.runs_module().journal(self.connection, self.env())
        book.put("plan", {"pack": self.pack, "parent": checks.normalize_id(self.parent), "version": self.resolved["version"]})
        book.put("created-" + ARCHIVE, {"name": ARCHIVE, "database_id": timeline[1]["database_id"], "data_source_id": timeline[0], "adopted": True})
        self.assertIn(self.NOT_FOUND, self.run_it(self.line()))
        self.assertEqual((self.written(), self.notion.state), ([], self.before))

    def test_an_upgrade_that_stopped_is_no_first_build(self):
        """Its journal says this machine made a database, on a settings page it had read: that page missed since, the workspace is still in use."""
        self.in_use()
        del self.notion.schemas[next(d for d, e in self.notion.schemas.items() if e["name"] == "Documents")]
        held = self.settings_now()
        del held["databases"]["Documents"]
        self.own["content"] = workspace.settings_markdown(held)
        self.calls, self.session_id = [], "replay-stopped"
        note = self.typed("build-workspace", self.line())
        while not [t for t, _a in self.calls if t == "notion-create-database"]:
            note = self.step(note)
        self.out_of_sight()
        self.snapshot()
        for more, said in (("", self.NOT_FOUND), (" --finish", "People holds « Nessa Pryce »")):
            note = self.run_it(self.line(more))
            self.assertEqual((self.written(), self.notion.state), ([], self.before))
            self.assertIn(said, note)
            self.assertIsNone(self.TOUCH.search(note), note)

    # -- the page is gone, and the person says so
    def test_gone_for_good_it_is_written_again_from_the_binding(self):
        """Everything the binding remembers of it comes back, nothing is made or put back in the databases, and what is lost is said."""
        kept = dict(owner_only_projects=["Project X"], wikis={"Brain manual": {"page_id": "d" * 32, "left_aside": True}}, marketplace="somewhere",
                    **({"company_group_id": "11111111-2222-3333-4444-555555555555", "company_group_name": "Everyone here"} if self.pack == "company" else {}))
        self.in_use(**kept)
        self.bind()
        decisions = next(e for e in self.notion.schemas.values() if e["name"] == "Decisions")
        decisions["views"] = [v for v in decisions["views"] if v["name"] != "Proposed"]                       # one a person deleted
        next(v for v in decisions["views"] if v["name"] == "Accepted")["sorts"] = [{"property": "Title", "direction": "ascending"}]  # one they changed
        before = self.settings_now()
        self.gone()
        self.snapshot()
        self.stops(self.run_it(self.line()), self.NOT_FOUND, "Gone for good, or not wanted back: the same command typed again with --finish writes that page again from what "
                                                             "this machine's binding says")
        views = copy.deepcopy(decisions["views"])
        note = self.run_it(self.line(" --finish"))
        for said in ("It was written again from what this machine's binding said.", "what changed on that page since this machine's last /abrain:connect (a module, a wiki)",
                     "what a person had added to it by hand", "the name of the company group"):
            self.assertIn(said, note)
        self.assertEqual([t for t, _a in self.written()], ["notion-create-pages"])
        self.assertEqual(decisions["views"], views)
        (again,) = self.own_pages()
        self.assertEqual(checks.normalize_id(again["parent_page_id"]), checks.normalize_id(self.pages["Agents"]))
        after = test_build_replay.notionread.parse_settings(again["content"])
        lost = {"company_group_name"} if self.pack == "company" else set()
        self.assertEqual({k for k in before if after.get(k) != before[k]} - {"databases"}, {"pack_version", "modules"} | lost)
        self.assertEqual(after["modules"], sorted(before["modules"] + ["import"]))  # as any upgrade writes it down
        self.assertEqual({n: e["data_source_id"] for n, e in after["databases"].items()}, {n: e["data_source_id"] for n, e in before["databases"].items()})
        for name, value in kept.items():
            self.assertEqual(after.get(name), None if name in lost else value, name)
        self.own_id, self.own = next((k, r) for k, r in self.notion.rows.items() if r is again)
        self.connected(True, "settings read from the page %s" % checks.normalize_id(self.own_id))  # and connect finds the new one

    def test_in_the_trash_it_is_said_and_with_finish_nothing_of_it_is_lost(self):
        self.in_use(owner_only_projects=["Project X"], company_group_name="Everyone here", a_key_of_mine="kept")
        self.bind()
        self.own["deleted"] = True
        self.snapshot()
        self.stops(self.run_it(self.line()), "is in Notion's trash (", "once a person has restored it there, the same command is typed again", "from what the one in the trash says")
        before = self.settings_now()
        note = self.run_it(self.line(" --finish"))
        self.assertIn("It was written again from what the one in the trash said.", note)
        self.assertEqual([t for t, _a in self.written()], ["notion-create-pages"])
        after = test_build_replay.notionread.parse_settings(self.own_pages()[0]["content"])
        self.assertEqual({k for k in before if after.get(k) != before[k]} - {"databases"}, {"pack_version", "modules"})

    def test_agents_refused_the_run_goes_on_to_what_it_has_to_say(self):
        self.in_use()
        self.bind()
        self.gone()
        self.bound(settings=new_id("dead"), Agents=new_id("dea1"))
        self.snapshot()
        for line in (self.build_args(), self.line()):
            self.stops(self.run_it(line), self.NOT_FOUND, "with --finish writes that page again")

    # -- another page, another workspace
    def test_the_wrong_page_given_as_the_parent_is_named_with_the_right_one(self):
        """« Hubs », « Agents », or a page above that holds them all, by a machine that is bound and by one that only finds the settings page."""
        self.in_use()
        above = self.page("Company home")
        for page in (self.parent, *self.pages.values()):
            self.notion.page(page)[1]["parent_page_id"] = checks.normalize_id(above)
        right = "that one is %s. The build stops here: nothing was made. Type the same command again with --parent %s." % ((workspace.dashed(self.parent),) * 2)
        self.missed = False  # the search finds the page of this workspace
        for bound in (False, True):
            if bound:
                self.bind()
            self.snapshot()
            for name, page in dict(self.pages, above=above).items():
                for more in ("", " --finish"):
                    with self.subTest(bound=bound, page=name, more=more):
                        note = self.run_it(self.build_args().replace(self.parent, page) + more)
                        self.assertIn("The page --parent names, %s, is not the parent page of the workspace it is part of" % workspace.dashed(page), note)
                        self.assertIn(right, note)
                        self.assertEqual((self.written(), self.notion.state), ([], self.before))
                self.connected(False, "is not the parent page of the workspace it is part of: that one is %s" % workspace.dashed(self.parent), parent=page)

    def test_a_new_workspace_on_a_machine_bound_to_another(self):
        """The guard refuses the first row of a workspace the binding does not know: said before anything is made, not after thirteen databases."""
        self.in_use()
        self.bind()
        mine, self.parent, self.pages = self.parent, self.page("A new home"), {}
        self.snapshot()
        file = self.binding_dir / (self.connection + ".json")
        self.assertIn(str(file), self.run_it(self.build_args()))
        for said in ("is bound to the workspace under %s" % workspace.dashed(mine), "nothing was made", "takes the binding file out of its folder", "To upgrade that one, --parent %s" % workspace.dashed(mine)):
            self.assertIn(said, self.last)
        self.assertEqual((self.written(), self.notion.state), ([], self.before))
        file.unlink()
        self.assertIn("The settings page is written", self.run_it(self.build_args()))  # what the message says to do

    def test_starting_over_where_the_workspace_was(self):
        """Its databases deleted with its settings page, on a machine still bound to it: the same stop, and the same way out."""
        self.in_use(containers=False)
        self.bind()
        self.gone()
        for source in [d for d, e in self.notion.schemas.items() if not e.get("wiki")]:
            del self.notion.schemas[source]
        note = self.run_it(self.build_args())
        self.assertIn("nothing of it is under the page --parent names", note)
        self.assertEqual(self.written(), [])

    def test_the_line_of_another_pack_stops(self):
        """--pack of the other pack: with no --parent it is the workspace this machine is bound to, and its settings page stays that pack's."""
        self.in_use()
        self.bind()
        other = next(n for n in PACKS if n != self.pack)
        plain = "--pack %s --connection %s" % (other, self.connection)
        said = ("workspace is built with the %s pack, and this run is for the %s one" % (self.pack, other), "with --pack %s;" % self.pack, "--parent names an empty page")
        self.snapshot()
        for line in (plain, plain + " --finish", plain + " --parent " + self.parent):
            with self.subTest(line=line):
                self.stops(self.run_it(line), *said)
        self.own["deleted"] = True
        self.snapshot()
        for line in (plain + " --finish", plain + " --finish --parent " + self.parent):
            with self.subTest(line=line, trash=True):
                self.assertNotIn("The settings page is written", self.run_it(line))
                self.assertEqual((self.written(), self.notion.state), ([], self.before))
        self.gone()
        self.snapshot()
        self.stops(self.run_it(plain + " --finish --parent " + self.parent), *said)
        self.unbound()
        self.run_it(plain + " --finish --parent " + self.parent)
        self.assertEqual((self.written(), self.notion.state), ([], self.before))

    def test_a_binding_older_than_the_workspace_touches_nothing(self):
        """--finish on a machine that connected before a database joined the workspace: whether that database would pass for the pack's or not, or
        bears the name of one the binding knows, nobody is told to rename, move or remove it."""
        self.in_use()
        self.bind()
        self.gone()
        file = self.binding_dir / (self.connection + ".json")
        whole, documents = json.loads(file.read_text(encoding="utf-8")), next(e for e in self.notion.schemas.values() if e["name"] == "Documents")
        older = {n: e for n, e in whole["databases"].items() if n != "Documents"}
        file.write_text(json.dumps(dict(whole, databases=older)), encoding="utf-8")
        said = ("What this machine's binding says is older than the workspace, which holds what it does not know: Documents.", "those databases stay as they are",
                "on the machine /abrain:connect served last")
        self.snapshot()
        self.stops(self.run_it(self.line(" --finish")), *said)
        documents["schema"]["Status"] = {"type": "rich_text"}  # a schema that is not the pack's
        self.snapshot()
        self.stops(self.run_it(self.line(" --finish")), *said)
        module = next(m for m in whole["modules"] if any(d["module"] == m for d in self.resolved["databases"].values()))  # a module added since
        theirs = {n for n, d in self.resolved["databases"].items() if d["module"] == module}
        file.write_text(json.dumps(dict(whole, modules=[m for m in whole["modules"] if m != module], databases={n: e for n, e in whole["databases"].items() if n not in theirs})),
                        encoding="utf-8")
        self.stops(self.run_it(self.line(" --finish")), said[0].split(": ")[0], *theirs & set(whole["databases"]))
        file.write_text(json.dumps(whole), encoding="utf-8")
        self.notion.schemas[new_id("d0c5")] = dict(copy.deepcopy(documents), database_id=new_id("d0c6"), parent_page_id=checks.normalize_id(self.parent))  # two of a name
        self.snapshot()
        self.stops(self.run_it(self.line(" --finish")), *said)

    def test_the_databases_of_a_module_turned_off_are_known(self):
        """They stay in the workspace, on its settings page and in the binding: no sign of an older one."""
        self.in_use()
        self.bind()
        self.missed = False
        module = next(m for m in self.settings_now()["modules"] if m != session.IMPORT and any(d["module"] == m for d in self.resolved["databases"].values()))
        self.run_it(self.line())
        self.calls, self.session_id = [], "replay-off-" + os.urandom(4).hex()
        self.follow(self.typed("module", "%s off --connection %s" % (module, self.connection)))
        self.assertNotIn(module, self.settings_now()["modules"])
        self.bind()
        self.gone()
        self.assertIn("The settings page is written", self.run_it(self.line(" --finish")))

    def test_an_answer_that_names_no_page_is_no_settings_page(self):
        """A binding that names no settings page nor « Agents », and a fetch whose answer holds no page id: two absences are not the same page."""
        self.in_use()
        self.bind()
        held = self.bound()
        held["pages"].pop("settings", None)
        held.get("containers", {}).pop("Agents", None)
        (self.binding_dir / (self.connection + ".json")).write_text(json.dumps(held), encoding="utf-8")
        fetch, self.notion.t_fetch = self.notion.t_fetch, lambda args: json.dumps({"title": "A document", "text": "No page tag here."})
        for command, line in (("connect", "--connection %s --parent %s" % (self.connection, self.parent)), ("build-workspace", self.line())):
            self.session_id = "replay-no-id-" + os.urandom(4).hex()
            self.typed(command, line)
            self.call("notion-get-self", {})
            with self.subTest(command):
                self.assertNotIn("holds no settings that can be read", self.call("notion-fetch", {"id": "notion://docs/something"}))
            if command == "connect":
                self.call("notion-search", {"query": workspace.SETTINGS_TITLE})
                with self.subTest("the pages read after the search"):
                    self.assertEqual(self.call("notion-fetch", {"id": "notion://docs/something"}), "")
        self.notion.t_fetch = fetch

    def test_a_parent_page_that_lists_another_workspace_below_it(self):
        """A second structure built on a page under this one's parent page, and this machine bound to that one, or to none: --parent is right."""
        self.in_use()
        self.bind()
        below = self.page("Another home", under=self.parent)
        held = dict(self.bound(), parent_page_id=checks.normalize_id(below), databases={}, containers={}, pages={})
        self.page(workspace.SETTINGS_TITLE, workspace.settings_markdown(dict(self.settings_now(), parent_page_id=below, databases={}, containers={}, pages={})), under=below)
        wrong, listed = "is not the parent page", self.notion.t_search
        for bound in (True, False):
            if bound:
                (self.binding_dir / (self.connection + ".json")).write_text(json.dumps(held), encoding="utf-8")
            else:
                self.unbound()
                others = [k for k, r in self.notion.rows.items() if r.get("title") == workspace.SETTINGS_TITLE and k != self.own_id]
                self.notion.t_search = lambda args: json.dumps({"results": [{"id": k, "title": workspace.SETTINGS_TITLE, "type": "page", "url": "https://www.notion.so/" + k} for k in others],
                                                                "type": "workspace_search"})
            self.snapshot()
            with self.subTest(bound=bound):
                self.out_of_sight()
                self.snapshot()
                self.assertNotIn(wrong, self.run_it(self.line()))
                self.assertIn(self.NOT_FOUND, self.last)
                self.assertEqual((self.written(), self.notion.state), ([], self.before))
                self.assertNotIn(wrong, self.connected(False, "no structure is bound") if not bound else self.last)
        self.notion.t_search = listed

    def test_a_page_that_holds_a_database_moved_out_of_the_workspace(self):
        """A person moved a hub to a page the settings do not name: that page is part of the workspace, by a machine that is bound and by one that
        only finds the settings page."""
        self.in_use()
        moved = self.page("Moved by hand")
        next(e for e in self.notion.schemas.values() if e["name"] == "People")["parent_page_id"] = checks.normalize_id(moved)
        self.missed = False  # the search finds the page of this workspace
        for bound in (False, True):
            if bound:
                self.bind()
            self.snapshot()
            for more in ("", " --finish"):
                with self.subTest(bound=bound, more=more):
                    self.assertIn("that one is %s. The build stops here: nothing was made" % workspace.dashed(self.parent), self.run_it(self.build_args().replace(self.parent, moved) + more))
                    self.assertEqual((self.written(), self.notion.state), ([], self.before))
            self.connected(False, "is not the parent page of the workspace it is part of: that one is %s" % workspace.dashed(self.parent), parent=moved)

    # -- /abrain:connect
    def connected(self, bound, *words, parent=None, typed=True):
        """/abrain:connect, the calls its notes name made one after the other: the last note."""
        self.calls, self.session_id = [], "replay-connect-" + os.urandom(4).hex()
        first = self.typed("connect", "--connection %s" % self.connection + (" --parent %s" % (parent or self.parent) if typed else ""))
        note = self.call("notion-get-self", {})
        named = re.search(r"%s: its present binding names the settings page, ([0-9a-f-]{36}): notion-fetch it first" % self.connection, first)
        self.assertEqual(bool(named), bound)
        note = "Next: notion-fetch %s." % named.group(1) if named else "Next: notion-search"
        while "Next: notion-" in note:
            nxt = note.split("Next: ", 1)[1]
            try:
                note = self.call("notion-search", {"query": workspace.SETTINGS_TITLE}) if nxt.startswith("notion-search") else self.call(
                    "notion-fetch", {"id": re.search(r"[0-9a-f]{8}-?[0-9a-f-]{23,27}", nxt).group(0)})
            except ValueError:  # refused: the first note, or the next page the same note names
                left = re.findall(r"[0-9a-f]{8}-?[0-9a-f-]{23,27}", nxt.split(": the page a settings page sits on", 1)[0])[1:]
                note = "Next: notion-fetch %s." % left[0] if left else note.replace("Next: notion-", "Refused: ") if "Should Notion refuse the last one" in note else "Next: notion-search"
        for said in words:
            self.assertIn(said, note)
        return note

    def test_connect_finds_it_the_same_ways(self):
        mine = lambda: "settings read from the page %s" % checks.normalize_id(self.own_id)  # noqa: E731
        self.in_use(containers=False)
        self.connected(False, mine())  # listed by the parent page, on a machine with no binding
        self.tearDown()
        self.setUp()
        self.in_use()
        self.bind()
        for typed in (True, False):  # the binding says which workspace is meant
            self.connected(True, mine(), typed=typed)
        self.assertEqual(self.searches, 0)
        for page in (self.page(workspace.SETTINGS_TITLE, workspace.settings_markdown(dict(self.settings_now(), parent_page_id=new_id("e15d")))),
                     self.page(workspace.SETTINGS_TITLE, "Emptied"), self.page("Old notes", "Emptied and renamed"), new_id("dead")):
            self.bound(settings=page)
            for typed in (True, False):
                self.connected(True, mine(), typed=typed)  # « Agents », as the binding names it
        self.bound(settings=self.own_id, Agents=new_id("dea1"))
        self.out_of_sight()
        self.connected(True, mine())

    def test_connect_never_swaps_the_workspace_for_another_the_search_lists(self):
        """Typed plain, this machine's page being gone: the only page the search lists is another workspace's."""
        self.in_use()
        self.bind()
        self.gone()
        kept = self.bound()
        note = self.connected(True, "no structure is bound", "To bind this machine to another workspace: --parent e15e0000-", typed=False)
        self.assertIsNone(self.TOUCH.search(note), note)
        self.assertEqual(self.bound(), kept)

    def test_connect_stops_when_both_fail(self):
        self.in_use()
        self.out_of_sight()
        note = self.connected(False, 'The "abrain settings" page of the workspace under', "no structure is bound", "Timeline / Evidence", "gives its address", "in Notion's trash")
        self.assertIsNone(self.TOUCH.search(note), note)
        self.assertEqual(session.load_bindings(self.binding_dir)[0], {})
        self.assertIn("settings read from the page", self.call("notion-fetch", {"id": self.own_id}))
        self.bind()
        kept = self.bound()
        self.own["deleted"] = True
        self.connected(True, "It is in Notion's trash (", "a person restores it there")
        self.assertEqual(self.bound(), kept)

    def test_connect_after_a_first_build_that_stopped(self):
        """No settings page was ever made: the build is what is to finish, and the message says so."""
        self.pages = {}
        note = self.typed("build-workspace", self.build_args())
        while len([t for t, _a in self.calls if t == "notion-create-database"]) < 4:
            note = self.step(note)
        self.connected(False, "A first build that stopped before it wrote that page is finished first: its admin types the /abrain:build-workspace line again, with --finish")
        note = self.connected(False, "the search found no page titled", "Nothing is bound", "--parent <its page « Data foundation »>", "/abrain:build-workspace", typed=False)


class TestAMissedSettingsPageInAPersonalWorkspace(MissedSettingsPage):
    pass


class TestAMissedSettingsPageInACompanyWorkspace(MissedSettingsPage):
    pack = "company"
    connection = COMPANY


del MissedSettingsPage  # the two classes above run it


class TestTheDoctorBeforeAnUpgrade(StoppedUpgradeBase):
    pack = "company"
    connection = COMPANY

    def test_a_database_the_workspace_does_not_have_yet_is_not_asked_for(self):
        """0.7.0 brings Documents: until the build adds it, no binding holds its address, and Notion refuses a query on none."""
        self.before_it()
        first = self.typed("doctor", "--connection %s" % self.connection)
        self.assertNotIn("None", first)
        self.assertIn("Documents: no id in the binding", first)  # said, and not read
        self.assertNotRegex(first.split("Then the rows of each record database", 1)[1], r"\bDocuments\b")
        self.assertIn("Decisions (collection://", first)


class TestWhatTheMainWikiHoldsBack(Replay):
    """Brand Kit's Rule points at a page of the main wiki, which has no data source before a person turns it into a Notion wiki."""

    pack = "company"
    connection = COMPANY

    def rule(self):
        self.connect()
        _first, notes = self.check()
        return [l for l in "\n".join(notes).splitlines() if l.startswith("- Rule ")]

    def test_the_doctor_says_what_rule_waits_for(self):
        page = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Brand Kit"}}]}))["pages"][0]["id"]
        self.build(self.typed("build-workspace", self.build_args() + ' --place "Brand Kit=%s"' % page))
        self.hand_steps()
        kit = next(e for e in self.notion.schemas.values() if e["name"] == "Brand Kit")
        said = ["- Rule (relation) is missing; it waits for the main wiki, which the settings page does not record as a Notion wiki, and no build adds it before. "
                "Once a person has turned that page into a wiki in the app (••• › Turn into wiki), /abrain:module wiki on records it and adds this link"]
        self.assertEqual(self.rule(), said)
        self.again()  # what it says of the build is so
        self.assertNotIn("Rule", kit["schema"])
        self.assertEqual(self.rule(), said)
        self.notion.turn_into_wiki(self.settings()["pages"]["wiki"]["page_id"], above=self.parent)
        self.assertEqual(self.rule(), said)  # a wiki now, and not recorded yet: still so
        self.session_id = "replay-wiki-on"
        self.build(self.typed("module", "wiki on --connection %s" % self.connection))
        self.assertIn("Rule", kit["schema"])
        self.assertEqual(self.rule(), [])


class TestADatabaseTheJournalNamesThatLeft(Replay):
    """A first build stopped, and one of the databases it made is in the trash, deleted, moved or closed when the line is typed again: the build
    stops, writes nothing, names it and says the two ways on, and each of them goes to its end."""

    def stopped(self, until="notion-create-database", times=5):
        note = self.typed("build-workspace", self.build_args())
        while len([t for t, _a in self.calls if t == until]) < times:
            note = self.step(note)
        return {e["name"]: e for e in self.notion.schemas.values()}

    def page(self, title):
        return json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": title}}]}))["pages"][0]["id"]

    def again(self, args=None):
        """The line typed in a new session: the note that ends the run, its end or its stop. A fetch Notion refuses: what the note says to do then."""
        self.calls, self.session_id = [], "replay-left-" + os.urandom(4).hex()
        note = self.typed("build-workspace", args or self.build_args())
        while re.search(r"(?m)^(?:Next|Views of|These views|This pack adds)\b", note):
            try:
                note = self.step(note)
            except ValueError:
                other = re.search(r"go on with a fetch of ([0-9a-f-]{36})", note)
                self.assertTrue(other, "refused, with no way out: " + note)
                note = self.call("notion-fetch", {"id": other.group(1)})
        return note

    def stops(self, *names):
        before = copy.deepcopy(self.notion.state)
        note = self.again()
        self.assertEqual([t for t, _a in self.written()], [])
        for said in ("An earlier run on this machine made %s, and no page this command reads lists" % ", ".join(names), "nothing was made or changed", "out of the trash or puts",
                     "--container", "--parent and --container naming other pages, empty ones"):
            self.assertIn(said, note)
        self.assertEqual(self.notion.state, before)

    def ends(self, args=None, kept=(), parent=None):
        """Typed to its end: one structure, each database once, and one README and one wiki page made in all."""
        self.assertIn("The settings page is written", self.again(args))
        made = {n: checks.normalize_id(e["database_id"]) for n, e in self.settings()["databases"].items()}
        live = [(e["name"], checks.normalize_id(e["database_id"])) for e in self.notion.schemas.values() if not e.get("deleted") and checks.normalize_id(e["database_id"]) not in kept]
        self.assertEqual(sorted(live), sorted(made.items()))
        self.assertEqual(sorted(made), sorted(workspace.build_order(self.resolved)))
        under = [r.get("title") for r in self.notion.rows.values() if checks.normalize_id(str(r.get("parent_page_id") or "")) == checks.normalize_id(parent or self.parent)]
        self.assertEqual(len(under), len(set(under)), under)

    def refuse(self, entry):
        """Notion refuses the fetch of that database, and of it alone: closed to this account, or the hourly allowance."""
        fetch, idents = self.notion.t_fetch, {checks.normalize_id(entry["database_id"]), checks.normalize_id(next(d for d, e in self.notion.schemas.items() if e is entry))}

        def refused(args):
            if checks.normalize_id(str(args.get("id")).replace("collection://", "")) in idents:
                raise ValueError("rate_limited")
            return fetch(args)
        self.notion.t_fetch = refused
        self.addCleanup(setattr, self.notion, "t_fetch", fetch)
        return fetch

    def test_in_the_trash_then_out_of_it(self):
        held = self.stopped()
        held["People"]["deleted"] = True
        self.stops("People")
        self.stops("People")  # and again, whatever the first stop left
        held["People"]["deleted"] = False
        self.ends()

    def test_moved_where_no_page_is_above_it_with_another_in_the_trash(self):
        held = self.stopped()
        home = held["People"]["parent_page_id"]
        held["People"]["parent_page_id"], held["Organizations"]["deleted"] = None, True
        self.stops("Organizations", "People")
        held["Organizations"]["deleted"] = False
        self.stops("People")
        held["People"]["parent_page_id"] = home
        self.ends()

    def test_a_refused_fetch_is_no_deletion(self):
        held = self.stopped()
        home, held["People"]["parent_page_id"] = held["People"]["parent_page_id"], checks.normalize_id(self.page("Elsewhere"))
        fetch = self.refuse(held["People"])
        self.stops("People")
        self.notion.t_fetch = fetch
        held["People"]["parent_page_id"] = home
        self.ends()

    def test_deleted_for_good(self):
        """One, then all of them, in a page the person has emptied: the page to begin again in is another one."""
        held = self.stopped()
        for names in (["People"], sorted(held)):
            for source in [d for d, e in self.notion.schemas.items() if e["name"] in names]:
                del self.notion.schemas[source]
            self.stops(*names)
        self.parent = self.page("A new home")
        self.ends()

    def test_one_after_the_other(self):
        """The one put back is known still, and so is one in the trash since: neither is made twice, nor used from the trash."""
        held = self.stopped()
        for gone, back in (("People", None), ("Organizations", "People"), ("People", "Organizations")):
            held[gone]["deleted"] = True
            if back:
                held[back]["deleted"] = False
            self.stops(gone)
        held["Organizations"]["deleted"] = True
        self.stops("Organizations", "People")
        for name in ("People", "Organizations"):
            held[name]["deleted"] = False
        self.ends()

    def test_the_page_it_was_moved_to_given_with_container(self):
        held, hubs = self.stopped(), self.page("Hubs")
        held["People"]["parent_page_id"] = checks.normalize_id(hubs)
        self.stops("People")
        self.ends(self.build_args() + ' --container "Hubs=%s"' % hubs)

    def test_the_pages_a_stopped_build_made_are_made_once(self):
        """The README and the wiki page are there already when a database leaves."""
        held = self.stopped("notion-create-pages", 2)
        held["People"]["deleted"] = True
        self.stops("People")
        held["People"]["deleted"] = False
        self.ends()

    def test_beginning_again_in_an_empty_page(self):
        held = self.stopped("notion-create-pages", 2)
        held["People"]["deleted"] = True
        self.stops("People")
        old, before = {checks.normalize_id(e["database_id"]) for e in held.values()}, copy.deepcopy(list(held.values()))
        self.parent = self.page("A new home")
        self.ends(kept=old)
        self.assertEqual(list(held.values()), before)


class TestAFirstBuildAnEarlierVersionOnlyOpened(Replay):
    def test_it_is_born_without_the_columns_of_an_old_import(self):
        """0.6.0 wrote the head of its journal, with no version, and stopped before any database: nothing it made is there."""
        book = test_build_replay.runs_module().journal(self.connection, self.env())
        book.put("plan", {"pack": self.pack, "parent": checks.normalize_id(self.parent)})
        self.build(self.typed("build-workspace", self.build_args()))
        self.assertNotIn("import", self.settings()["modules"])
        self.assertEqual([(e["name"], p) for e in self.notion.schemas.values() for p in e["schema"] if p.startswith("Imported") or p in ("Original path", "Folder")], [])


class AClosedBaseInTheTrash(StoppedUpgradeBase):
    """Agent Memory, closed since packs 3.1.0: once its admin has put it in Notion's trash, it leaves the settings page, then each binding, and
    no session opens on it any more."""

    def test_it_leaves(self):
        self.build(self.typed("build-workspace", self.first_args()))
        source, base = new_id("a6e7"), new_id("a6e8")
        self.notion.schemas[source] = {"name": "Agent Memory", "database_id": base, "deleted": False, "icon": "🤖", "views": [], "parent_page_id": checks.normalize_id(self.parent),
                                       "parent_title": "Home", "schema": {"Observation": {"type": "title"}}}
        held = self.settings()
        held["databases"]["Agent Memory"] = {"data_source_id": source, "database_id": base}
        self.settings_row()["content"] = workspace.settings_markdown(held)
        self.built_with("3.0.12")

        def named():
            bound = session.load_bindings(self.binding_dir)[0]
            return "Agent Memory" in starttext.session_text(bound, {}, None, starttext.entity_names(bound))
        self.again()
        self.last_connect()
        self.assertTrue("Agent Memory" in self.settings()["databases"] and named())  # there, it stays, and its rows can be read
        self.notion.schemas[source]["deleted"] = True
        first = self.typed("doctor", "--connection %s" % self.connection)
        self.assertIn("(Agent Memory, beyond the pack: whether it is in the trash)", first)
        self.assertIn("Agent Memory is in Notion's trash and still listed", self.call("notion-fetch", {"id": base}))
        self.assertIn("Taken off the settings page, being in Notion's trash: Agent Memory.", self.again())
        self.assertNotIn("Agent Memory", self.settings()["databases"])
        self.last_connect()
        self.assertNotIn("Agent Memory", session.load_bindings(self.binding_dir)[0][self.connection]["databases"])
        self.assertFalse(named())

    def last_connect(self):
        note = self.connect()
        for page in re.findall(r"([0-9a-f-]{36}) \(Agent Memory\)", note):
            self.call("notion-fetch", {"id": page})


class TestAClosedBaseInTheTrashOfAPersonalWorkspace(AClosedBaseInTheTrash):
    pass


class TestAClosedBaseInTheTrashOfACompanyWorkspace(AClosedBaseInTheTrash):
    pack = "company"
    connection = COMPANY


del AClosedBaseInTheTrash  # the two classes above run it


class TestWhatTheReadOfAnEntityIsSaidToGive(unittest.TestCase):
    def test_no_page_promises_the_decisions_of_the_whole_company(self):
        """The query keeps the rows linked to the entity (reference/read-an-entity.md); a decision for every client is linked to the catch-all row."""
        root = Path(__file__).resolve().parents[2]
        self.assertIn('WHERE "RELATION" LIKE \'%ID%\'', (root / "reference" / "read-an-entity.md").read_text(encoding="utf-8"))
        for file in ("CHANGELOG.md", "docs/how-it-works.md"):
            text = (root / file).read_text(encoding="utf-8")
            self.assertNotIn("everything in force on it", text)
            self.assertIn("A decision for the whole company is linked to", text)


class TestWhatTheSkillsSayOfAMissedPage(unittest.TestCase):
    """The instructions the model follows beside the notes: they send nobody to a new build because a search gave nothing."""

    def body(self, name):
        text = (Path(__file__).resolve().parents[2] / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        return text.split("---", 2)[2]

    def test_connect(self):
        text = self.body("connect")
        self.assertNotIn("the workspace does not carry abrain", text)
        for said in ("`page_size` 50", "the settings page the first note gives", "A search may miss a page"):
            self.assertIn(said, text)

    def test_build(self):
        text = self.body("build-workspace")
        for said in ("- `--finish`:", "never typed for the person", "the workspace this machine is bound to"):
            self.assertIn(said, text)


class TestTheDoctorTellsClosedFromMissing(Replay):
    def test_each_database_has_a_query(self):
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        first = self.typed("doctor", "--connection %s" % self.connection)
        asked = dict(re.findall(r"([A-Z][A-Za-z ]+) \(collection://([0-9a-f]{32}), limit 1\)", first))
        self.assertEqual(sorted(asked), sorted(n for n, d in self.resolved["databases"].items() if d["active"] and d["kind"] in ("registry", "catalogue")))
        self.assertLessEqual({"Agents registry", "Inbox"}, set(asked))
        for name, source in asked.items():
            note = self.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + source, "limit": 1}})
            self.assertIn("%s: its rows answer, so the database is there; one whose fetch was refused is closed to this person" % name, note)


class TestTheJournalsPlace(Replay):
    """The journal waits beside the bindings, out of the temporary folder the system empties while a person settles what stopped the build."""

    def env(self):
        env = super().env()
        del env["ABRAIN_STATE_DIR"]
        env["TMPDIR"] = str(self.temporary)
        return env

    def setUp(self):
        super().setUp()
        self.temporary = self.state_dir.parent / "tmp"
        self.temporary.mkdir()
        self.root = lambda: next(p for p in [self.temporary / ("abrain-%d" % os.getuid())])

    def run_with(self, action):
        import tempfile
        from unittest import mock
        with mock.patch.object(tempfile, "tempdir", str(self.temporary)):
            return action()

    def until_two(self):
        note = self.typed("build-workspace", self.build_args())
        while sum(1 for t, _a in self.calls if t == "notion-create-database") < 2:
            note = self.step(note)
        self.step(note)

    def test_a_build_goes_on_once_the_temporary_folder_is_emptied(self):
        import shutil
        self.run_with(self.until_two)
        held = self.binding_dir / "builds" / self.connection
        self.assertTrue((held / "plan.json").exists())
        self.assertFalse((self.root() / "builds").exists())
        self.assertEqual(session.load_bindings(self.binding_dir), ({}, {}))  # and it is no binding
        shutil.rmtree(self.root())
        self.session_id = "replay-emptied"
        note = self.run_with(lambda: self.typed("build-workspace", self.build_args()))
        self.run_with(lambda: self.build(note))
        titles = [a["title"] for t, a in self.calls if t == "notion-create-database"]
        self.assertEqual(sorted(titles), sorted(workspace.build_order(self.resolved)))
        self.assertEqual(list(held.glob("*.json")), [])  # emptied once the settings page is written

    def test_one_an_earlier_version_left_there_is_brought_along(self):
        import shutil
        self.run_with(self.until_two)
        (self.root() / "builds").mkdir(parents=True)
        shutil.move(str(self.binding_dir / "builds" / self.connection), str(self.root() / "builds" / self.connection))
        self.session_id = "replay-older-place"
        note = self.run_with(lambda: self.typed("build-workspace", self.build_args()))
        self.assertTrue((self.binding_dir / "builds" / self.connection / "plan.json").exists())
        self.run_with(lambda: self.build(note))
        titles = [a["title"] for t, a in self.calls if t == "notion-create-database"]
        self.assertEqual(len(titles), len(set(titles)))


class TestTheWikisBeforeTheFirstWrite(Replay):
    """Each recorded wiki is read and judged before anything is written: one that cannot take a property of the pack stops the run there,
    and one that sits outside the page --parent names is completed when a person says so."""

    COLUMNS = ("Status", "Written by", "Created", "Author", "Agent")

    def setUp(self):
        super().setUp()
        self.build(self.typed("build-workspace", self.build_args()))
        held = {e["name"]: e for e in self.notion.schemas.values()}
        for prop in ("Compiled?", "Valid until"):  # something every one of these runs would write
            del held["Decisions"]["schema"][prop]
        self.wikis = {}

    def wiki(self, name, above=None, **properties):
        """A wiki of this workspace, made in the app and recorded by an earlier build, before the packs gave wikis these properties."""
        page = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": name}}]}))["pages"][0]["id"]
        page, source = self.notion.turn_into_wiki(page, title="The " + name.lower(), above=above, **properties)
        self.wikis[name] = {"page_id": page, "data_source_id": source, "title": "The " + name.lower(), "title_property": "Page"}
        return page, next(e for d, e in self.notion.schemas.items() if checks.normalize_id(d) == source)

    def recorded(self, version="3.0.8"):
        self.built_with(version, wikis=self.wikis)
        self.connect()
        self.calls, self.session_id = [], "replay-wikis-" + os.urandom(4).hex()

    def run_it(self, more=""):
        """The build typed, to its end or to where it stops."""
        self.calls, self.session_id = [], "replay-wikis-" + os.urandom(4).hex()
        note = self.typed("build-workspace", self.build_args() + more)
        while "Next" in note and "The settings page is written" not in note:
            note = self.step(note)
        return note

    ELSEWHERE = {"name": "Agent", "type": "relation", "target": new_id("0e0e")}

    def test_one_that_cannot_take_a_property_stops_the_run_before_it(self):
        page, manual = self.wiki("Brain manual", Agent=dict(self.ELSEWHERE))
        self.wiki("Main wiki", above=self.parent, Status={"name": "Status", "type": "rich_text"})
        self.recorded()
        before, rows = copy.deepcopy(self.notion.schemas), copy.deepcopy(self.notion.rows)
        _first, notes = self.check()
        told = [n for n in notes if "cannot take a property of the pack" in n]
        self.assertEqual(len(told), 2)  # the doctor says it first
        self.assertIn("/abrain:build-workspace stops on it before its first write", told[0])
        note = self.run_it()
        self.assertEqual((self.written(), self.notion.schemas, self.notion.rows), ([], before, rows))
        for words in ("The wiki Brain manual (%s) cannot take a property of the pack: Agent points at another data source than this workspace's Agents registry: a person "
                      "renames that property in the app, or leaves the wiki as it is with --wiki \"Brain manual=none\"" % workspace.dashed(page),
                      "The wiki Main wiki", "Status is a rich_text, the pack declares a select", "before its first write: nothing was changed", "Then the same command is typed again"):
            self.assertIn(words, note)
        for entry in self.notion.schemas.values():  # the person's act
            if entry.get("wiki"):
                for name in ("Agent", "Status"):
                    if name in entry["schema"]:
                        entry["schema"]["My " + name] = dict(entry["schema"].pop(name), name="My " + name)
        note = self.run_it(' --wiki "Brain manual=%s"' % page)
        self.assertIn("The settings page is written", note)
        self.assertTrue(set(self.COLUMNS) | {"My Agent"} <= set(manual["schema"]))
        self.assertEqual(self.settings()["pack_version"], self.resolved["version"])

    def test_one_outside_the_page_parent_names_is_asked_about(self):
        page, manual = self.wiki("Brain manual", Tags={"name": "Tags", "type": "multi_select", "options": ["a"]})
        inside, main = self.wiki("Main wiki", above=self.parent)
        self.recorded()
        before = copy.deepcopy(self.notion.schemas)
        note = self.run_it()
        self.assertEqual((self.written(), self.notion.schemas), ([], before))
        for words in ("The wiki Brain manual (%s) sits outside the page --parent names, and lacks Status, Written by, Created, Author, Agent" % workspace.dashed(page),
                      "nothing was changed", "completed (these properties are added, no page of it changes), with --wiki \"Brain manual=%s\"" % workspace.dashed(page),
                      "or left as it is, with --wiki \"Brain manual=none\""):
            self.assertIn(words, note)
        self.assertNotIn("Main wiki (", note)  # under the parent page: this structure's own
        note = self.run_it(' --wiki "Brain manual=%s"' % page)
        self.assertIn("The settings page is written", note)
        self.assertTrue(set(self.COLUMNS) | {"Tags"} <= set(manual["schema"]) and set(self.COLUMNS) <= set(main["schema"]))
        self.assertEqual(set(self.settings()["wikis"]), {"Brain manual", "Main wiki"})
        note = self.run_it()  # they lack nothing now: nothing to ask
        self.assertIn("The settings page is written", note)

    def test_one_stop_says_all_there_is_to_settle(self):
        """Seen on Notion on 28-12-2026: the second wiki was named only once the first was settled."""
        self.wiki("Brain manual", Agent=dict(self.ELSEWHERE))
        self.wiki("Main wiki", Status={"name": "Status", "type": "select", "options": ["Active", "Mine"]})
        self.recorded()
        note = self.run_it()
        self.assertIn("The wiki Brain manual (", note)
        self.assertRegex(note, r"The wiki Main wiki \([0-9a-f-]+\) sits outside the page --parent names, and lacks values of Status, Written by, Created, Author, Agent,")
        self.assertEqual(self.written(), [])
        note = self.run_it(' --wiki "Brain manual=none" --wiki "Main wiki=%s"' % self.wikis["Main wiki"]["page_id"])
        self.assertIn("The settings page is written", note)

    def edit_of(self, page):
        """What the guard answers to an edit of a page this session read, as « ingest » sends it."""
        self.session_id = "replay-edit-" + os.urandom(4).hex()
        self.typed("ingest")
        self.call("notion-fetch", {"id": page})
        return self.hook("guard.py", {"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__notion-update-page" % self.connection, "tool_input": {
            "page_id": page, "command": "update_content", "content_updates": [{"old_str": "The rate is 10.", "new_str": "The rate is 12."}]}})

    def test_one_left_aside_stays_known_as_such(self):
        """It is not completed, no list asks for it again, and a page somebody marked as theirs there is no more edited than before."""
        page, manual = self.wiki("Brain manual", Agent=dict(self.ELSEWHERE), **{"Written by": {"name": "Written by", "type": "select", "options": ["Agent", "Person"]}})
        source = {"parent": {"type": "data_source_id", "data_source_id": self.wikis["Brain manual"]["data_source_id"]}, "allow_async": False}
        theirs = json.loads(self.notion.call("notion-create-pages", dict(source, pages=[{"properties": {"Page": "Rates", "Written by": "Person"}, "content": "The rate is 10."}])))["pages"][0]["id"]
        self.recorded()
        before = copy.deepcopy(manual)
        note = self.run_it(' --wiki "Brain manual=none"')
        self.assertIn("The settings page is written", note)
        self.assertEqual(manual, before)
        kept = dict(self.wikis["Brain manual"], left_aside=True)
        self.assertEqual(self.settings()["wikis"], {"Brain manual": kept})
        self.assertIn("left aside: Brain manual", self.connect())
        self.assertEqual(session.load_bindings(self.binding_dir)[0][self.connection]["wikis"], {"Brain manual": kept})
        self.assertRegex(self.edit_of(theirs), "abrain guard refused this write: .*(who wrote it|Written by)")
        note = self.run_it()  # typed again: the whole list
        self.assertEqual(manual, before)
        for asked in ("which no tool makes: Brain manual", "Brain manual 1", "Brain manual=", "of Brain manual"):
            self.assertNotIn(asked, note)
        self.assertIn("which no tool makes: Main wiki.", note)
        first, _notes = self.check()
        self.assertIn("not Main wiki, nor the Brain manual's bootstrap page", first)
        self.assertNotIn(workspace.dashed(page), first)
        import starttext
        text = starttext.session_text(session.load_bindings(self.binding_dir)[0], {}, None, {})
        self.assertIn("Brain manual wiki collection://%s (left aside: read, no page added)" % workspace.dashed(kept["data_source_id"]), text)
        note = self.run_it(' --wiki "Main wiki=none"')  # one never made: nobody wants it
        self.assertEqual(self.settings()["wikis"]["Main wiki"], {"left_aside": True})
        self.connect()
        self.assertNotIn("which no tool makes: Main wiki", self.run_it())
        manual["schema"]["My Agent"] = dict(manual["schema"].pop("Agent"), name="My Agent")
        self.run_it(' --wiki "Brain manual=%s"' % page)  # named again: it is one of the workspace's
        self.assertNotIn("left_aside", self.settings()["wikis"]["Brain manual"])
        self.assertTrue(set(self.COLUMNS) <= set(manual["schema"]))

    def test_another_page_named_in_its_place_brings_nothing_of_it_along(self):
        self.wiki("Brain manual", Agent=dict(self.ELSEWHERE))
        self.recorded()
        plain = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "New manual"}}]}))["pages"][0]["id"]
        note = self.run_it(' --wiki "Brain manual=%s"' % plain)
        self.assertIn("The settings page is written", note)
        self.assertEqual(self.settings()["wikis"], {"Brain manual": {"page_id": checks.normalize_id(plain)}})
        self.notion.turn_into_wiki(plain)  # « Turn into wiki », in the app: the same line then records it
        note = self.run_it(' --wiki "Brain manual=%s"' % plain)
        self.assertTrue(self.settings()["wikis"]["Brain manual"]["data_source_id"])

    def test_a_statement_notion_refuses_on_a_wiki_keeps_the_earlier_pack(self):
        page, _entry = self.wiki("Brain manual")
        self.recorded()
        call, source = self.notion.call, self.wikis["Brain manual"]["data_source_id"]

        def refuse(tool, args):
            if tool == "notion-update-data-source" and checks.normalize_id(str(args.get("data_source_id"))) == source:
                raise ValueError("Validation error")
            return call(tool, args)
        self.notion.call = refuse
        note = self.run_it(' --wiki "Brain manual=%s"' % page)
        self.assertIn("Notion refused the statements on the wiki Brain manual", note)
        self.assertEqual(self.settings()["pack_version"], "3.0.8")
        _first, notes = self.check()
        self.assertIn("a build stopped halfway", "\n".join(notes))

    def test_a_first_build_stops_before_its_first_database(self):
        self.tearDown()
        Replay.setUp(self)
        self.wikis = {}
        page, _entry = self.wiki("Brain manual", Agent=dict(self.ELSEWHERE))
        note = self.run_it(' --wiki "Brain manual=%s"' % page)
        self.assertIn("cannot take a property of the pack: Agent points at another data source", note)
        self.assertEqual(self.written(), [])


class TestTheCompanysMainWiki(Replay):
    """The page the build itself makes, which its admin then moves to the top of the teamspace: outside --parent, and nobody is asked."""

    pack = "company"
    connection = COMPANY

    def test_the_module_typed_once_it_is_a_wiki_completes_it(self):
        """« Turn into wiki », then /abrain:module wiki on: its properties come before the settings page that names the pack."""
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        self.notion.turn_into_wiki(self.settings()["pages"]["wiki"]["page_id"], above=self.parent)
        self.calls, self.session_id = [], "replay-module-wiki"
        self.build(self.typed("module", "wiki on --connection %s" % self.connection))
        self.assertEqual([t for t, _a in self.written()], ["notion-update-data-source", "notion-update-page"])
        self.assertEqual(self.settings()["pages"]["wiki"]["title_property"], "Page")
        self.connect()
        self.calls, self.session_id = [], "replay-module-again"
        self.build(self.typed("module", "wiki on --connection %s" % self.connection))
        self.assertEqual([t for t, _a in self.written()], ["notion-update-page"])

    def test_it_is_completed_wherever_it_sits(self):
        self.build(self.typed("build-workspace", self.build_args()))
        page = self.settings()["pages"]["wiki"]["page_id"]
        _page, source = self.notion.turn_into_wiki(page)
        self.connect()
        note = self.again()
        self.assertIn("The settings page is written", note)
        entry = next(e for d, e in self.notion.schemas.items() if checks.normalize_id(d) == source)
        self.assertTrue({"Status", "Written by", "Created", "Author", "Agent"} <= set(entry["schema"]))
        entry["schema"]["Author"] = {"name": "Author", "type": "rich_text"}
        self.built_with("3.0.8")
        self.calls, self.session_id = [], "replay-main"
        note = self.typed("build-workspace", self.build_args())
        while "Next" in note:
            note = self.step(note)
        self.assertIn("The wiki Main wiki", note)
        self.assertIn("a person renames that property in the app. Then the same command is typed again", note)
        self.assertNotIn("=none", note)  # it is the build's own page: not one to leave out
        self.assertEqual(self.written(), [])


def acts(note):
    """The numbered steps of a last note."""
    return [words for _n, words in re.findall(r"^\((\d+)\) (.+?)[;.]?$", note, re.MULTILINE)]


class TestWhatIsLeftToAPerson(StoppedUpgradeBase):
    """The last note: what a run added, first and alone, on an upgrade; the whole list when nothing was left to add, so that a note that
    was lost can be asked for again; and only pages, bases and wikis that exist, or that the note says to make."""

    pack = "company"
    connection = COMPANY

    def test_an_upgrade_says_what_it_added_and_the_next_run_the_whole(self):
        self.before_it(containers=True)
        archive = next(e for e in self.notion.schemas.values() if e["name"] == "Timeline / Evidence")
        view = next(v for v in archive["views"] if v["name"] == "Timeline")
        view["advanced_filter"] = {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Imported type", "propertyType": "select",
                                                                                    "operator": "enum_is", "value": {"type": "exact", "value": "Event"}}]}
        note = self.build(self.typed("build-workspace", self.build_args()))
        self.assertIn("Left to the admin in the app by what this run added, in this order:", note)
        self.assertIn("the same line typed again gives it whole", note)
        told = acts(note)
        mine = [w for w in told if "Documents" in w.split("Bootstrap")[0]]
        self.assertEqual([w.split(",")[0].split(":")[0] for w in mine], ["who reads a row", "Documents added to May write", "a linked view of Documents filtered on this page",
                                                                         "in these views", "Database icons"], told)
        self.assertIn("through the company group, added to Documents with", mine[0])
        for words in ("Lock page", "the teamspace and its members", "the review periods, so that Notion says when a page is due: add the Verification property to these databases (Notion's "
                      "Business or Enterprise plan): Projects", "the Inbox's rights", "Projects, Stale heads"):
            self.assertNotIn(words, note)  # a first build's own
        self.assertIn("in Timeline / Evidence, the filter of the view Timeline removed", note)
        clear = {"view_id": "view://" + view["id"], "configure": "CLEAR FILTER"}  # « asked now, in this session, Claude can remove it »: true of this one alone
        ask = lambda: self.hook("guard.py", {"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__notion-update-view" % self.connection, "tool_input": clear})  # noqa: E731
        self.assertIn("asked now, in this session, Claude can remove it", note)
        self.connect()
        self.assertEqual(ask(), "")
        self.session_id = "replay-another"
        self.assertIn("has loaded none of the plugin's write skills", ask())
        self.connect()
        view["advanced_filter"] = None  # done since
        again = self.again()
        self.assertEqual([t for t, _a in self.written()], ["notion-update-page"])
        self.assertIn("Nothing was left to add. What a person sets in this workspace, whole", again)
        for words in ("Documents added to May write", "a linked view of Documents", "Documents, All: turn on sub-items", "Lock page on each container", "Open tasks: the rollup", "the Inbox's rights", "Projects, People, Organizations, Deals, Concepts 180 days"):
            self.assertIn(words, again)
        self.assertNotIn("the filter of the view Timeline removed", again)  # seen to be done
        self.assertNotIn("the containers « Hubs »", again)
        for entry in self.notion.schemas.values():  # what can be seen to be done leaves the list
            spec = self.resolved["databases"].get(entry["name"]) or {}
            entry["icon"] = spec.get("icon")
            if (spec.get("verification") or {}).get("days"):
                entry["schema"]["Verification"] = {"type": "verification"}
        self.hand_steps()
        self.calls, self.session_id = [], "replay-third"
        third = self.build(self.typed("build-workspace", self.build_args()))
        for words in ("Database icons", "add the Verification property", "Open tasks: the rollup", "Dropped by: the created_by"):
            self.assertNotIn(words, third)
        self.assertIn("limited to 1 page", third)  # nothing shows it

    def test_the_rights_say_the_step_that_hides_a_row(self):
        """A page-level rule only gives access: the access everyone has through the database goes first, inherited ones included."""
        note = self.build(self.typed("build-workspace", self.build_args()))
        told = next(w for w in acts(note) if "who reads a row" in w)
        at = [told.index(words) for words in ("before anything private is written", "On a Business or Enterprise plan", "colleagues out of the teamspace that holds the databases, whose "
                                              "members open every one", "through the company group", "« Can only create »", "the rule on Access", "a way in", "« abrain settings »",
                                              "a page of linked views", "a look with a second account", "On a smaller plan", "shared whole with the group", "nothing private is kept there",
                                              "/docs/workspace.md#hide-the-private-rows")]
        self.assertEqual(at, sorted(at))
        for name in ("Projects", "People", "Decisions", "Documents", "Sources"):
            self.assertIn(name, told)
        self.assertNotIn("Inbox", told)  # it has a step of its own
        self.assertNotRegex(told, r"teamspace[^.;]* (?:set to|at) No access")  # Notion lets nobody lower the members of a database's own teamspace
        inbox = next(w for w in acts(note) if "the Inbox's rights" in w)
        larger, smaller = inbox.split("on a smaller plan", 1)
        self.assertIn("On a Business or Enterprise plan, « Can only create » for the company group", larger)  # Notion gives it on these two alone
        self.assertNotIn("Can only create", larger.split("On a Business or Enterprise plan", 1)[0] + smaller)
        for words in ("has neither", "nobody else is given access", "drop through a form"):
            self.assertIn(words, smaller)
        self.assertNotIn("Dropped by", inbox)  # Notion adds a rule on who created a page by itself
        self.assertLess(note.index("who reads a row"), note.index("these properties"))

    def test_the_wikis_to_make_are_a_step_until_they_are_recorded(self):
        note = self.build(self.typed("build-workspace", self.build_args()))
        told = next(w for w in acts(note) if w.startswith("these wikis"))
        for words in ("Brain manual, Delivery & Clients, Direction, HR & Legal", "Turn into wiki (Direction, HR & Legal in a private teamspace)", "« Bootstrap index and schema »",
                      '--wiki "Brain manual=<its page>" --wiki "Delivery & Clients=<its page>" --wiki "Direction, HR & Legal=<its page>" --wiki "bootstrap=<its page>"',
                      "until then no session knows them", "Delivery & Clients: AI summary, Organization, Project, Concept, Decisions, Reach, Confidence"):
            self.assertIn(words, told)
        self.connect()
        pages = {}
        for name in ("Brain manual", "Delivery & Clients", "bootstrap"):
            pages[name] = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": name}}]}))["pages"][0]["id"]
            if name != "bootstrap":
                self.notion.turn_into_wiki(pages[name])
        note = self.again(self.build_args() + "".join(' --wiki "%s=%s"' % (n, i) for n, i in pages.items()))
        told = next(w for w in acts(note) if w.startswith("these wikis"))
        self.assertIn("no tool makes: Direction, HR & Legal.", told)
        self.assertNotIn("bootstrap", told)

    def test_no_text_names_a_page_the_build_does_not_make(self):
        """The cockpits and the Bootstrap index were named by the callouts and by the start text of every session."""
        import starttext
        for name in PACKS:
            resolved = workspace.resolved_pack(name, workspace.default_modules(name, PACKS), PACKS)
            for container in workspace.containers(resolved):
                self.assertNotIn("cockpit", container["callout"].lower())
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        said = lambda: starttext.session_text(session.load_bindings(self.binding_dir)[0], {}, None, {self.connection: ["Projects"]})  # noqa: E731
        self.assertNotIn("Bootstrap index", said())
        page = json.loads(self.notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Bootstrap index and schema"}}]}))["pages"][0]["id"]
        self.again(self.build_args() + ' --wiki "bootstrap=%s"' % page)
        self.connect()
        self.assertIn("the Brain manual's bootstrap page %s" % checks.normalize_id(page), said())
        self.assertIn("lists every base", said())

    def test_an_icon_already_there_stays(self):
        """The catch-all row kept its person's icon, and so do the pages; a missing one is still filled."""
        self.build(self.typed("build-workspace", self.build_args()))
        self.connect()
        catch = next(r for r in self.notion.rows.values() if r.get("title") == self.resolved["catch_all"]["row"] and r.get("data_source_id"))
        parent, readme = self.notion.page(self.parent)[1], next(r for r in self.notion.rows.values() if r.get("title") == workspace.README_TITLE)
        catch["icon"], parent["icon"], readme["icon"] = "🎬", "🏡", None
        self.built_with("3.0.12")
        _first, notes = self.check()
        self.assertIn("its icon is 🎬, the pack's is 📥: no command changes an icon already there", "\n".join(notes))
        self.again()
        self.assertEqual((catch["icon"], parent["icon"], readme["icon"]), ("🎬", "🏡", self.resolved["pages"]["readme"]["icon"]))

    def test_a_property_of_another_type_is_said_and_left(self):
        self.build(self.typed("build-workspace", self.build_args()))
        decisions = next(e for e in self.notion.schemas.values() if e["name"] == "Decisions")
        decisions["schema"]["Valid until"] = {"type": "rich_text"}
        self.built_with("3.0.12")
        self.connect()
        note = self.again()
        self.assertIn("were left as they are: Valid until is a rich_text, the pack declares a date, on Decisions", note)
        self.assertEqual(decisions["schema"]["Valid until"], {"type": "rich_text"})


class TestTheModuleBeforeItsVersion(unittest.TestCase):
    """What a binding or a settings page says of the columns of an old import, by the pack that wrote it."""

    def test_with_import(self):
        for held, on in (({"pack_version": "3.0.12", "modules": ["content"]}, True), ({"pack_version": "3.1.0", "modules": []}, True), ({"modules": ["crm"]}, True),
                         ({"pack_version": "3.2.0", "modules": ["content"]}, False), ({"pack_version": "3.10.0", "modules": ["content"]}, False),
                         ({"pack_version": "3.2.0", "modules": ["import"]}, True), ({"pack_version": "3.0.12", "modules": ["import"]}, True)):
            found = session.with_import(held)
            self.assertEqual("import" in found["modules"], on, held)
            self.assertLessEqual(found["modules"].count("import"), 1)
        self.assertEqual(session.with_import({"pack": "company"}), {"pack": "company"})  # no list of modules: nothing is guessed

    def test_the_packs_that_have_the_module_are_not_older_than_it(self):
        for name, pack in PACKS.items():
            self.assertGreaterEqual(checks._version(pack["version"]), checks._version(session.IMPORT_SINCE), name)
            self.assertFalse(pack["modules"][session.IMPORT]["default_on"], name)

    def test_nothing_left_on_reads_a_column_of_the_module_off(self):
        """A view, a rule's demand or a GBrain field of a new workspace names no column it does not have."""
        import viewdsl
        for name in PACKS:
            resolved = workspace.resolved_pack(name, workspace.default_modules(name, PACKS), PACKS)
            for db_name, db in resolved["databases"].items():
                off = {p for p, s in db["properties"].items() if not s["active"]}
                for view in workspace.view_specs(db, resolved) if db["active"] else []:
                    self.assertEqual(set(viewdsl.properties_named(view["dsl"])) & off, set(), (name, db_name, view["name"]))
                self.assertEqual({p for p, s in db["properties"].items() if s["active"] and (s.get("carried") or p in ("Original path", "Folder"))}, set(), (name, db_name))


if __name__ == "__main__":
    unittest.main()
