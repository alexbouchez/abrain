"""The two packs: their zones, bases, carry sets, wikis, teamspaces, hub template and cockpits, and GBrain's edges and fields."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from fixtures import PACKS, checks
import viewdsl  # noqa: E402
import workspace  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = "Timeline / Evidence"  # the old Memory database, renamed in place by packs 3.0.0
OLD_ARCHIVE_NAMES = ["Memory archive (old OS)", "Memories", "Memory"]

COMPANY_DATABASES = {"Projects", "People", "Organizations", "Deals", "Concepts", "Tasks", ARCHIVE, "Decisions", "Facts & Beliefs",
                     "Documents", "Confidential register", "Meetings", "Sources", "Content", "Brand Kit", "Agents registry",
                     "Générations", "Inbox"}  # the video module's base; the drops /abrain:digest reads
PERSONAL_DATABASES = {"Dossiers", "People", "Organizations", "Tasks", ARCHIVE, "Decisions", "Facts & Beliefs", "Documents",
                      "Meetings", "Sources", "Content", "Agents registry", "Inbox"}
RECORDS = {"Tasks", ARCHIVE, "Meetings", "Sources", "Content"}  # the record databases that existed before v3
NEW = {"company": {"Decisions", "Facts & Beliefs", "Documents", "Confidential register", "Générations", "Inbox"},
       "personal": {"Decisions", "Facts & Beliefs", "Documents", "Inbox"}}
HUBS = {"company": {"Projects", "People", "Organizations", "Deals", "Concepts"}, "personal": {"Dossiers", "People", "Organizations"}}
COMPANY_COUNTS = {"databases": 18, "fields": 435, "relations": 138, "two_way_relations": 57, "inverse_properties": 55,
                  "closed_selects": 89, "required_fields": 92, "rules": 15, "views": 81}
PERSONAL_COUNTS = {"databases": 13, "fields": 282, "relations": 78, "two_way_relations": 27, "inverse_properties": 27,
                   "closed_selects": 56, "required_fields": 53, "rules": 14, "views": 47}
SENSITIVE_VALUES = ["None", "HR and pay", "Health", "Personal data", "Money and legal", "Client confidence"]
# GBrain's base pack link types at 555ccfb (src/core/schema-pack/base/gbrain-base-v2.yaml L425-L467) and its takes kinds (L50-L54).
GBRAIN_LINK_TYPES = ["partner_of", "relates_to", "mentions", "discusses", "owes_to", "awaiting_reply_from", "founded", "works_at",
                     "invested_in", "advises", "sourced_from", "derived_from", "supersedes", "redirects_to", "attended", "authored",
                     "attributed_to"]
GBRAIN_TAKES_KINDS = ["Fact", "Take", "Bet", "Hunch"]


def resolved(name, modules=None):
    pack = PACKS[name]
    if modules is None:
        modules = [m for m, s in pack["modules"].items() if s.get("offered", True) is not False]
    return checks.resolve_pack(pack, modules, PACKS, as_declared=True)


def resolved_with_structure(name, modules=None, as_declared=True):
    """The pack as its file declares it (packs 3.0.6: before the contract's renames, which ``TestTheContractApplied`` reads)."""
    if modules is None:
        modules = [m for m, s in PACKS[name]["modules"].items() if s.get("offered", True) is not False]
    return workspace.resolved_pack(name, modules, PACKS, as_declared=as_declared)


VERSIONS = {"company": "3.2.0", "personal": "3.2.0"}
MARKED_SINCE = {"company": "3.0.8", "personal": "3.0.9"}  # the packs that gave « Written by » to the entity databases


class TestBothPacks(unittest.TestCase):
    def test_validate(self):
        for name, pack in PACKS.items():
            with self.subTest(name):
                self.assertEqual(checks.validate_pack(pack, PACKS), [])
                self.assertEqual(workspace.v3_problems(resolved_with_structure(name)), [])

    def test_database_sets(self):
        self.assertEqual(set(resolved("company")["databases"]), COMPANY_DATABASES)
        self.assertEqual(set(resolved("personal")["databases"]), PERSONAL_DATABASES)

    def test_counts_are_pinned(self):
        """A change to a pack changes these numbers on purpose."""
        self.assertEqual(checks.pack_counts(PACKS["company"]), COMPANY_COUNTS)
        self.assertEqual(checks.pack_counts(PACKS["personal"]), PERSONAL_COUNTS)

    def test_every_page_a_session_creates_says_who_wrote_it(self):
        """Written by on every database but the agents' registry; never required, an empty one saying nothing. The same three
        values everywhere, so that a person can mark any page theirs. The ones that gain it say since which pack, so the guard waits for the workspace to be built again."""
        for name in PACKS:
            for db in resolved(name)["databases"].values():
                with self.subTest("%s, %s" % (name, db["name"])):
                    spec = db["properties"].get("Written by")
                    if db["kind"] == "registry" or db["name"] == "Inbox":  # a session writes no drop: Dropped by says who did
                        self.assertIsNone(spec)
                        continue
                    self.assertFalse(spec.get("required"))
                    self.assertEqual(spec["values"], ["Person", "Agent", "Import"])
                    gained = db["kind"] != "record" or db["name"] == "Confidential register"
                    self.assertEqual(spec.get("since"), MARKED_SINCE[name] if gained else None)

    def test_no_review_anywhere(self):
        """No record waits for a person's review: the only Review is the
        archive's imported value, carried and hidden on Timeline / Evidence and Decisions."""
        for name in PACKS:
            pack = resolved(name)
            with self.subTest(name):
                self.assertNotIn("review", PACKS[name])
                carriers = {n for n, d in pack["databases"].items() if "Review" in d["properties"]}
                self.assertEqual(carriers, {ARCHIVE, "Decisions"})
                for db in carriers:
                    self.assertTrue(pack["databases"][db]["properties"]["Review"]["carried"])
                    self.assertEqual(pack["databases"][db]["properties"]["Review"]["filled_by"], ["import"])

    def test_tasks_carry_an_opened_on_date(self):
        """Tasks carry an "Opened on" date in both packs."""
        for name in PACKS:
            self.assertEqual(resolved(name)["databases"]["Tasks"]["properties"]["Opened on"]["type"], "date")

    def test_the_other_records_keep_their_author(self):
        """Every record database says who wrote a row and on whose behalf."""
        for name in PACKS:
            pack = resolved(name)
            for record in RECORDS - {ARCHIVE}:
                with self.subTest(name + "." + record):
                    for prop in ("Author", "Written by", "Agent", "Original path"):
                        self.assertIn(prop, pack["databases"][record]["properties"])

    def test_a_pack_names_no_row_but_its_catch_all(self):
        """A pack is a structure; the only row it names is the catch-all."""
        for name in PACKS:
            rows = [(r["database"], r["row"]) for r in PACKS[name].get("starting_rows") or []]
            catch = PACKS[name]["catch_all"]
            with self.subTest(name):
                self.assertEqual(rows, [(catch["database"], catch["row"])])

    def test_no_data_in_the_packs(self):
        """A plugin holds processes, never data: no id, address, e-mail, workspace or client name in a pack file."""
        for path in sorted((Path(checks.__file__).resolve().parent.parent / "packs").glob("*.yaml")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertIsNone(re.search(r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}", text))
                self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text))
                self.assertNotIn("notion.so/", text)
                self.assertIsNone(re.search(r"\b[Rr]uling \d|\b[Tt]icket \d|DECIDED|PROPOSED", text))  # a pack explains itself, it cites no private record

    @unittest.skipUnless(shutil.which("ruby"), "ruby is not installed: no second YAML parser to compare with")
    def test_a_full_yaml_parser_reads_the_same(self):
        for path in sorted((Path(checks.__file__).resolve().parent.parent / "packs").glob("*.yaml")):
            out = subprocess.run(["ruby", "-ryaml", "-rjson", "-e", "puts JSON.generate(YAML.load_file(ARGV[0]))", str(path)],
                                 check=True, capture_output=True, text=True).stdout
            with self.subTest(path.name):
                self.assertEqual(json.loads(out), checks.packyaml.load_file(path))

    def test_the_version(self):
        for name in PACKS:
            self.assertEqual(PACKS[name]["version"], VERSIONS[name])

    def test_the_widest_scope_of_a_decision_waits_for_the_person(self):
        """Decisions carries the archive's rule that a decision of the widest Scope waits for the person's
        confirmation, in the archive's own words, so the guard asks as it asks for an archive row."""
        for name, widest in (("company", "The whole company"), ("personal", "The whole workspace")):
            with self.subTest(name):
                dbs = {d["name"]: d for d in PACKS[name]["databases"]}
                scope = next(p for p in dbs["Decisions"]["properties"] if p["name"] == "Scope")
                self.assertEqual(scope["values"][-1], widest)
                archive_rule = next(r for r in dbs[ARCHIVE]["rules"] if r.get("confirm"))
                rules = [r for r in dbs["Decisions"].get("rules") or [] if r.get("confirm")]
                self.assertEqual([{k: r[k] for k in ("when", "confirm")} for r in rules], [archive_rule])
                self.assertEqual(rules[0]["when"], {"Scope": [widest]})


class TestCompanyPack(unittest.TestCase):
    def setUp(self):
        self.pack = resolved("company")
        self.db = self.pack["databases"]

    def test_records_carry_the_common_properties(self):
        """Every record links its entities; v3 points Products and Tools at Concepts, one-way, beside Terms."""
        for name in RECORDS:
            props = self.db[name]["properties"]
            with self.subTest(name):
                for rel, target in (("Projects", "Projects"), ("People", "People"), ("Organizations", "Organizations"),
                                    ("Deals", "Deals"), ("Products", "Concepts"), ("Tools", "Concepts"), ("Terms", "Concepts")):
                    self.assertEqual(props[rel]["to"], target)
                    self.assertTrue(props[rel]["linked"])
                for rel in ("Products", "Tools"):
                    self.assertTrue(props[rel]["one_way"], rel)
                self.assertTrue(props["Access"]["required"])
                self.assertEqual(props["Level"]["type"], "formula")
                self.assertEqual(props["Sensitive"]["values"], SENSITIVE_VALUES)
                self.assertIn("Agent", props)
        self.assertEqual({p for p, s in self.db["Concepts"]["properties"].items() if s.get("inverse_of", "").endswith(".Terms")},
                         {"Tasks", "Meetings", "Sources", "Content"})  # one back side per record, the Glossary's

    def test_a_property_nobody_is_asked_for_is_known_where_it_is_and_missed_nowhere(self):
        """Level: a workspace that has it keeps it and is told nothing; one that has not is not asked to make it."""
        db = self.db["Decisions"]
        live = {"properties": {n: {"type": s["type"]} for n, s in db["properties"].items() if s["active"]}}
        self.assertIn("Level", live["properties"])
        without = {"properties": {n: s for n, s in live["properties"].items() if n != "Level"}}
        for held in (live, without):
            self.assertEqual([f for f in workspace.diff_database(db, held, {}) if f["property"] == "Level"], [])
        self.assertEqual([s for s in workspace.hand_steps(db) if "Level" in s], [])
        self.assertTrue([s for s in workspace.hand_steps(self.db["Projects"]) if "Open tasks" in s])  # the others still are

    def test_tasks_exactly_one_project(self):
        projects = self.db["Tasks"]["properties"]["Projects"]
        self.assertEqual((projects["limit"], projects["required"]), (1, True))

    def test_levels(self):
        levels = self.pack["levels"]
        self.assertEqual(levels["order"], ["private", "shared", "internal", "public"])
        self.assertNotIn("public", levels["agent_may_set"])
        self.assertEqual(levels["sensitive"]["widening"], "ask")
        self.assertEqual(levels["sensitive"]["owner_session_only"], ["HR and pay"])

    def test_modules(self):
        self.assertEqual({n: d["module"] for n, d in self.db.items() if d["module"] != "core"},
                         {"Deals": "crm", "Content": "content", "Brand Kit": "content", "Générations": "video"})
        self.assertEqual({m for m, s in PACKS["company"]["modules"].items() if s.get("default_on")},
                         {"crm", "content", "wiki"})
        off = resolved("company", ["content", "wiki"])
        self.assertFalse(off["databases"]["Deals"]["active"])
        self.assertFalse(off["databases"][ARCHIVE]["properties"]["Deals"]["active"])
        self.assertFalse(off["databases"]["Projects"]["properties"]["Deals"]["active"])

    def test_people_and_organizations_carry_a_phone_and_a_sensitive_mark(self):
        people, orgs = self.db["People"]["properties"], self.db["Organizations"]["properties"]
        self.assertEqual(people["Phone"]["type"], "phone_number")
        self.assertTrue(people["Phone"]["contact"])
        self.assertEqual(people["Sensitive"]["values"], SENSITIVE_VALUES)
        self.assertEqual(orgs["Sensitive"]["values"], SENSITIVE_VALUES)

    def test_a_deal_or_a_project_with_no_owner_is_shown_not_refused(self):
        self.assertFalse(self.db["Deals"]["properties"]["Owner"].get("required"))
        self.assertFalse(self.db["Projects"]["properties"]["Lead"].get("required"))
        self.assertIn("Deals with no owner", [v["name"] for v in self.db["Deals"]["views"]])
        self.assertIn("Projects with no lead", [v["name"] for v in self.db["Projects"]["views"]])
        stale = next(v for v in self.db["Deals"]["views"] if v["name"] == "Stale")
        self.assertIn("14 days", stale["shows"])

    def test_inverse_names(self):
        people = self.db["People"]["properties"]
        self.assertEqual(people["Meetings"]["inverse_of"], "Meetings.Attendees")
        self.assertEqual(people["Meetings about"]["inverse_of"], "Meetings.People")
        self.assertEqual(self.db["Projects"]["properties"]["Child projects"]["inverse_of"], "Projects.Parent")
        self.assertEqual(self.db["Projects"]["properties"]["Tasks"]["inverse_of"], "Tasks.Projects")
        self.assertNotIn("Run reports", self.db["Tasks"]["properties"])
        self.assertEqual(self.db["Tasks"]["properties"]["Memories"]["inverse_of"], "%s.Task" % ARCHIVE)  # the archive ↔ Tasks relation
        self.assertEqual(self.db["Brand Kit"]["properties"]["Used in"]["inverse_of"], "Content.Assets used")

    def test_the_brand_kit_values(self):
        props = self.db["Brand Kit"]["properties"]
        self.assertEqual(props["Formats"]["values"], ["SVG", "PNG", "WebP", "JPG", "WOFF2", "TTF", "PDF"])
        self.assertEqual(props["Rights"]["values"], ["Ours", "Client permission", "Partner permission", "Third party", "Unknown"])
        self.assertTrue(props["Rights"]["open"])  # a workspace's own values pass

    def test_catch_all(self):
        self.assertEqual(self.pack["catch_all"], {"database": "Projects", "row": "General", "kind": "Standing"})


class TestPersonalPack(unittest.TestCase):
    def setUp(self):
        self.pack = resolved("personal")
        self.db = self.pack["databases"]

    def test_no_levels(self):
        self.assertNotIn("access_property", self.pack["levels"])
        for name, db in self.db.items():
            with self.subTest(name):
                for prop in ("Access", "Level", "Sensitive"):
                    self.assertNotIn(prop, db["properties"])

    def test_absent_compared_with_the_company_pack(self):
        """No Concepts, no Deals, no register on the personal side."""
        for name in ("Projects", "Deals", "Products", "Tools", "Glossary", "Concepts", "Brand Kit", "Confidential register"):
            self.assertNotIn(name, self.db)
        self.assertNotIn("Assets used", self.db["Content"]["properties"])
        self.assertFalse(PACKS["personal"]["modules"]["crm"].get("offered", True))
        self.assertEqual(PACKS["personal"]["teamspaces"], [])

    def test_dossiers(self):
        parent = self.db["Dossiers"]["properties"]["Parent dossier"]
        self.assertEqual((parent["to"], parent["limit"], parent["inverse"]), ("Dossiers", 1, "Sub-dossiers"))
        self.assertEqual(self.pack["catch_all"], {"database": "Dossiers", "row": "Administrative", "kind": "Standing"})
        for name in RECORDS | {"Decisions", "Facts & Beliefs"}:
            props = self.db[name]["properties"]
            with self.subTest(name):
                self.assertEqual([p for p in props if props[p].get("linked")], ["Dossiers", "People", "Organizations"])
                self.assertEqual(props["Parent dossier"]["type"], "rollup")
        tasks = self.db["Tasks"]["properties"]["Dossiers"]
        self.assertEqual((tasks["limit"], tasks["required"]), (1, True))

    def test_a_dossier_carries_no_list_of_its_tasks_meetings_or_sources(self):
        """Those three back sides make a large dossier's fetch too long to rewrite. The link stays on the
        row; People and Organizations, and Content's back side on Dossiers, are two-way."""
        ids = {n: {"data_source_id": "%032x" % i} for i, n in enumerate(self.db, 1)}
        for name in ("Tasks", "Meetings", "Sources"):
            with self.subTest(name):
                props = self.db[name]["properties"]
                self.assertTrue(props["Dossiers"]["one_way"])
                self.assertNotIn(name, self.db["Dossiers"]["properties"])
                self.assertIn(name, self.db["People"]["properties"].keys() | self.db["Organizations"]["properties"].keys())
                self.assertNotIn("DUAL", workspace.relation_ddl(props["Dossiers"], name, ids, {}))
                self.assertIn("DUAL", workspace.relation_ddl(props["People"], name, ids, {}))
        self.assertIn("Content", self.db["Dossiers"]["properties"])
        self.assertEqual(self.db["Organizations"]["properties"]["Tasks"]["inverse_of"], "Tasks.Organizations")

    def test_a_dossier_lists_its_contacts(self):
        contacts = self.db["Dossiers"]["properties"]["Contacts"]
        self.assertEqual((contacts["to"], contacts["inverse"]), ("People", "Dossiers"))
        self.assertTrue(self.db["People"]["properties"]["Dossiers"]["generated"])
        self.assertTrue(self.db["People"]["properties"]["Phone"]["contact"])

    def test_modules(self):
        self.assertEqual({m for m, s in PACKS["personal"]["modules"].items() if s.get("default_on")}, {"content"})


class TestTheRegistryRecordsTheEntities(unittest.TestCase):
    """The Agents registry row records the entities an agent is tied to, any hub: one relation per hub database,
    named after it, one-way (no hub page carries an agents column), written by /abrain:setup --entity."""

    def test_one_one_way_relation_per_entity_database(self):
        for name in PACKS:
            with self.subTest(name):
                pack = resolved(name)
                registry = pack["databases"]["Agents registry"]["properties"]
                entities = {n for n, d in pack["databases"].items() if d["kind"] == "entity"}
                self.assertEqual(entities, HUBS[name])
                relations = {n: s for n, s in registry.items() if s["type"] == "relation"}
                self.assertEqual({s["to"] for s in relations.values()}, entities)
                for prop, spec in relations.items():
                    self.assertEqual(prop, spec["to"])
                    self.assertFalse(spec.get("inverse"))
        self.assertEqual(resolved("company")["databases"]["Agents registry"]["properties"]["Concepts"]["formerly"], ["Glossary"])


class TestRetiredModules(unittest.TestCase):
    """Packs 2.4.0 retired agent-memory and routines: a settings page or a binding that
    still names one resolves without it, so the guard still judges its writes, and the resolved pack says which it named."""

    def test_a_retired_name_drops_out(self):
        for name, base in (("company", ["crm", "content", "wiki"]), ("personal", ["content"])):
            with self.subTest(name):
                self.assertEqual(set(PACKS[name]["retired_modules"]), {"agent-memory", "routines"})
                old = resolved(name, base + ["agent-memory", "routines"])
                self.assertEqual(old["modules_on"], sorted(base))
                self.assertEqual(old["modules_retired"], ["agent-memory", "routines"])
                self.assertEqual(resolved(name, base)["modules_retired"], [])
        with self.assertRaises(checks.PackError):
            resolved("company", ["crm", "nonsense"])  # a name never declared is still refused
        clash = dict(PACKS["company"], retired_modules={"crm": "x"})
        with self.assertRaises(checks.PackError):
            checks.resolve_pack(clash, ["content"], PACKS)

    def test_the_guard_judges_a_binding_that_still_names_them(self):
        from fixtures import COMPANY, ROW, bindings, call, company_binding, project
        old = bindings(company=company_binding(modules=["crm", "content", "wiki", "agent-memory", "routines"]))
        verdict = call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "replace_content", "new_str": "x"},
                       context={"markers": [checks.WRITE_MARKER], "pages": {ROW: {"database": "Projects", "properties": project(), "complete": True}}},
                       all_bindings=old)
        self.assertEqual(verdict.outcome, "deny")
        self.assertIn("subject-page-rewrite", verdict.checks)  # judged, not refused for the binding


class TestRunsWhere(unittest.TestCase):
    """2.4.0 retired the routines module, and its Runs where, Schedule and Agent memory with it."""

    def test_gone_from_both_packs(self):
        for name in PACKS:
            with self.subTest(name):
                props = resolved(name)["databases"]["Agents registry"]["properties"]
                self.assertEqual({"Runs where", "Schedule", "Agent memory"} & set(props), set())
                self.assertEqual(props["Kind"]["values"], ["Repository agent"])


class TestExtends(unittest.TestCase):
    """A workspace that needs its own database gets a small pack that extends its base."""

    def test_child_pack(self):
        child = {
            "api_version": "abrain-pack-v1", "name": "personal-plus", "version": "0.1.0", "extends": "personal",
            "modules": {"content": {"default_on": True, "adds": "as the base"}},
            "databases": [
                {"name": "Properties", "kind": "entity", "title": "Name", "icon": "🏡",
                 "properties": [{"name": "Name", "type": "title", "required": True},
                                {"name": "Kind", "type": "select", "values": ["Flat", "House"]}]},
                {"name": "People", "kind": "entity", "title": "Name",
                 "properties": [{"name": "Relationship", "type": "select", "required": True, "values": ["Family", "Neighbour"]}]},
            ],
            "linked_entities": {"relations": [{"name": "Properties", "to": "Properties"}]},
        }
        catalog = dict(PACKS, **{"personal-plus": child})
        self.assertEqual(checks.validate_pack(child, catalog), [])
        pack = checks.resolve_pack(child, None, catalog)
        self.assertIn("Properties", pack["databases"])
        self.assertEqual(pack["databases"][ARCHIVE]["properties"]["Properties"]["to"], "Properties")
        self.assertNotIn("Properties", pack["databases"]["Inbox"]["properties"])  # a catalogue is linked to nothing
        self.assertEqual(pack["databases"]["People"]["properties"]["Relationship"]["values"], ["Family", "Neighbour"])
        self.assertIn("Phone", pack["databases"]["People"]["properties"])
        # default_on is child-only, as GBrain's phases are: only what the child switches on is on.
        self.assertEqual(pack["modules_on"], ["content"])

    def test_a_child_pack_inherits_the_v3_parts(self):
        child = {"api_version": "abrain-pack-v1", "name": "personal-plus", "version": "0.1.0", "extends": "personal",
                 "modules": {"content": {"default_on": True, "adds": "as the base"}}, "databases": []}
        catalog = dict(PACKS, **{"personal-plus": child})
        pack = workspace.resolved_pack("personal-plus", None, catalog)
        self.assertEqual(set(workspace.templated_databases(pack)), HUBS["personal"])
        self.assertEqual([w["name"] for w in pack["wikis"]], ["Brain manual", "Main wiki"])
        self.assertEqual(workspace.v3_problems(pack), [])


class TestTheFolderProperty(unittest.TestCase):
    """The Folder property: plain text, the sub-path of the old folder a record came from, on
    every record database the import writes and on the entity database that carries a perimeter (Projects, Dossiers); filled
    by the import, never required, never guarded. Timeline / Evidence and Decisions carry it hidden; Facts & Beliefs, Documents and the register, which the import never writes, have none."""
    ENTITY = {"company": "Projects", "personal": "Dossiers"}

    def test_the_databases_that_gain_it(self):
        for name in ("company", "personal"):
            pack = resolved(name)
            gain = {d for d, db in pack["databases"].items() if "Folder" in db["properties"]}
            with self.subTest(name):
                self.assertEqual(gain, RECORDS | {"Decisions", self.ENTITY[name]})
                self.assertTrue(all("Original path" in pack["databases"][d]["properties"] for d in gain))
                self.assertFalse(gain & {"People", "Organizations", "Agents registry", "Brand Kit", "Facts & Beliefs", "Documents",
                                         "Confidential register"})

    def test_plain_text_filled_by_the_import_never_required(self):
        for name in ("company", "personal"):
            for db_name, db in resolved(name)["databases"].items():
                spec = db["properties"].get("Folder")
                if spec is None:
                    continue
                with self.subTest(name + "." + db_name):
                    self.assertEqual(spec["type"], "rich_text")
                    self.assertEqual(spec["filled_by"], ["import"])
                    self.assertFalse(spec.get("required"))
                    self.assertFalse(spec.get("auto"))
                    self.assertTrue(spec["active"])

    def test_no_view_is_added(self):
        for name in ("company", "personal"):
            for db in resolved(name)["databases"].values():
                self.assertFalse([v for v in db["views"] if "Folder" in json.dumps(v)])

    def test_nothing_guards_it(self):
        for name in ("company", "personal"):
            for db_name, db in resolved(name)["databases"].items():
                if "Folder" in db["properties"]:
                    self.assertFalse([r for r in db["rules"] if "Folder" in json.dumps(r)], db_name)
                    self.assertIn('ADD COLUMN "Folder" RICH_TEXT', "; ".join(
                        f["statement"] for f in workspace.diff_database(
                            db, {"properties": {k: {"type": s["type"]} for k, s in db["properties"].items() if k != "Folder"}}, {}) if f.get("statement")))


# ---------------------------------------------------------------------------------------------
# Memory model v3 (packs 3.0.0)

class TestTheZonesAndTheBases(unittest.TestCase):
    """Every base is in its zone and says whether it is new, renamed in place or kept."""

    def test_every_base_names_its_zone_and_fate(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            for db_name, db in pack["databases"].items():
                with self.subTest("%s.%s" % (name, db_name)):
                    self.assertIn(db["zone"], pack["zones"])
                    self.assertIn(db["fate"], workspace.FATES)

    def test_the_zones(self):
        expected = {"company": {"front", "back", "agents", "confidential", "person"}, "personal": {"front", "back", "agents", "person"}}
        zone_of = {"Projects": "front", "Dossiers": "front", "People": "front", "Organizations": "front", "Deals": "front",
                   "Concepts": "front", "Tasks": "front", "Content": "front", "Brand Kit": "front", ARCHIVE: "back", "Decisions": "back",
                   "Facts & Beliefs": "back", "Meetings": "front", "Sources": "back", "Documents": "front", "Agents registry": "agents",
                   "Confidential register": "confidential", "Générations": "back", "Inbox": "front"}
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                self.assertEqual(set(pack["zones"]), expected[name])
                self.assertEqual({n: d["zone"] for n, d in pack["databases"].items()}, {n: zone_of[n] for n in pack["databases"]})
                self.assertIn("not restricted", pack["zones"]["back"]["hidden"])  # hidden is not locked

    def test_the_fates(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                self.assertEqual({n for n, d in pack["databases"].items() if d["fate"] == "new"}, NEW[name])
                renamed = {n: d["formerly"] for n, d in pack["databases"].items() if d["fate"] == "renamed"}
                self.assertEqual(renamed, {ARCHIVE: OLD_ARCHIVE_NAMES, **({"Concepts": ["Glossary"]} if name == "company" else {})})

    def test_the_archive_renamed_in_place_with_its_four_new_properties_and_its_carried_ones(self):
        """The Timeline columns are the archive's (Title, Date, Evidence meeting, the entity relations); four are
        added (Action, Source URL, Compiled?, the relation to Decisions); the archive's other properties are carried, hidden."""
        for name in PACKS:
            pack = resolved_with_structure(name)
            timeline = pack["databases"][ARCHIVE]
            props = timeline["properties"]
            with self.subTest(name):
                self.assertEqual(timeline["formerly"], OLD_ARCHIVE_NAMES)
                linked = [p for p, s in props.items() if s.get("linked")]
                self.assertTrue(linked and all(props[p]["one_way"] for p in linked))  # no back side on a hub
                self.assertEqual(props["Action"]["values"], ["Fact", "Decision", "Correction", "Supersedes"])
                self.assertEqual(props["Source URL"]["type"], "url")
                self.assertEqual(props["Compiled?"]["type"], "checkbox")
                self.assertEqual((props["Decisions"]["to"], props["Decisions"]["inverse_of"]), ("Decisions", "Decisions.Evidence"))
                self.assertEqual(workspace.structure_plan(pack)["added"][ARCHIVE], ["Action", "Source URL", "Compiled?", "Decisions"])
                self.assertEqual(props["Type"]["values"], ["Decision", "Event", "Fact", "Report"])  # Report rows stay
                self.assertEqual(props["Status"]["values"], ["Draft", "Active", "Superseded", "Archived"])
                for prop in ("Title", "Date", "Evidence meeting", "Action", "Source URL", "Compiled?"):
                    self.assertFalse(props[prop].get("hidden"), prop)
                carried = {p for p, s in props.items() if s.get("carried")}
                for prop in ("Author", "Decided by"):  # provenance, read by the governance cockpit; Decided by, read by the People hubs
                    self.assertTrue(props[prop]["hidden"] and not props[prop].get("carried"), prop)
                self.assertFalse(props["Written by"].get("hidden") or props["Written by"].get("carried"))  # under every row's title (kept_by_agents)
                for prop in ("Type", "Status", "Confidence", "Owner", "Scope", "Old status", "Old ID",
                             "Asked of", "Channel", "Review", "Related decisions", "Based on", "Kind", "Tags", "State",
                             "Date of fact", "When to open", "Language", "Follows or corrects", "Task", "Report kind", "Outcome",
                             "Reason", "Escalated", "Run id", "Original path", "Folder", "Supersedes"):
                    self.assertIn(prop, carried)
                    self.assertTrue(props[prop]["hidden"])
                # No back side on any hub: a page made for people shows no memory.
                for db_name, db in pack["databases"].items():
                    if db["kind"] == "entity":
                        self.assertFalse([p for p, sp in db["properties"].items() if sp.get("to") == ARCHIVE], db_name)

    def test_decisions(self):
        """Title, Status, Date, verification 90 days, the linked relations,
        Evidence and Supersedes ↔ Superseded by; Imported status for the archive's Status; one-way to the hubs."""
        for name in PACKS:
            pack = resolved_with_structure(name)
            db = pack["databases"]["Decisions"]
            props = db["properties"]
            with self.subTest(name):
                self.assertEqual((db["kind"], db["zone"], db["fate"]), ("record", "back", "new"))
                self.assertEqual(props["Status"]["values"], ["Proposed", "Accepted", "Superseded", "Rejected"])
                self.assertFalse(props["Status"].get("required"))  # empty on an imported decision
                self.assertEqual(props["Imported status"]["values"], ["Draft", "Active", "Superseded", "Archived"])
                self.assertEqual(props["Date"]["type"], "date")
                # Verification only on the databases a cockpit view filters; the personal cockpit filters no Decisions.
                self.assertEqual(db.get("verification"), {"days": 90} if name == "company" else None)
                self.assertEqual((props["Supersedes"]["to"], props["Supersedes"]["inverse"]), ("Decisions", "Superseded by"))
                self.assertEqual(props["Evidence"]["to"], ARCHIVE)
                linked = [p for p, s in props.items() if s.get("linked")]
                self.assertTrue(linked and all(props[p]["one_way"] for p in linked))
                self.assertIn("Imported not reviewed", [v["name"] for v in db["views"]])

    def test_facts_and_beliefs(self):
        """Statement, Kind (GBrain's takes kinds), Status, Valid from and to, Holder, the hubs it is about,
        Evidence and Supersedes; empty at the start."""
        for name in PACKS:
            db = resolved_with_structure(name)["databases"]["Facts & Beliefs"]
            props = db["properties"]
            with self.subTest(name):
                self.assertEqual(db["title"], "Statement")
                self.assertEqual(props["Kind"]["values"], GBRAIN_TAKES_KINDS)
                self.assertEqual(props["Status"]["values"], ["Active", "Superseded", "Retracted"])
                for prop in ("Valid from", "Valid to"):
                    self.assertEqual(props[prop]["type"], "date")
                self.assertEqual((props["Holder"]["to"], props["Holder"]["meaning"]), ("People", "attributed_to"))
                self.assertEqual(props["Evidence"]["to"], ARCHIVE)
                self.assertEqual((props["Supersedes"]["to"], props["Supersedes"]["inverse"]), ("Facts & Beliefs", "Superseded by"))
                self.assertTrue([p for p, s in props.items() if s.get("linked")])

    def test_documents(self):
        """What the work makes to be read or used: its kind, its state, who it is for, its parts as sub-items, the decisions it applies
        and the heavy file; one-way to the hubs, whose fetch would otherwise list them all."""
        for name in PACKS:
            db = resolved_with_structure(name)["databases"]["Documents"]
            props = db["properties"]
            with self.subTest(name):
                self.assertEqual((db["kind"], db["zone"], db["fate"], db["title"]), ("record", "front", "new", "Title"))
                self.assertEqual(props["Kind"]["values"], ["Plan", "Brief", "Estimate", "Study", "Report", "Guide", "Presentation", "Media", "Other"])
                self.assertEqual(props["Status"]["values"], ["Draft", "To validate", "Validated", "Sent", "Archived"])
                self.assertTrue(props["Kind"]["required"] and props["Status"]["required"])
                self.assertEqual((props["Parent document"]["to"], props["Parent document"]["inverse"], props["Parent document"]["notion_feature"]),
                                 ("Documents", "Sub-documents", "sub-items"))
                self.assertEqual((props["Rests on"]["to"], props["Rests on"].get("inverse")), ("Decisions", None))
                self.assertEqual((props["File"]["type"], props["Recipient"]["type"]), ("url", "rich_text"))
                linked = [p for p, s in props.items() if s.get("linked")]
                self.assertTrue(linked and all(props[p]["one_way"] for p in linked))
                self.assertEqual({"Access", "Sensitive"} <= set(props), name == "company")
                self.assertTrue({"Author", "Written by", "Agent"} <= set(props))

    def test_agent_memory_is_closed(self):
        """No new workspace has it; one that holds it keeps its rows, says nothing of it as a problem, and takes no write there."""
        from fixtures import COMPANY, bindings, call, company_binding
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                self.assertNotIn("Agent Memory", pack["databases"])
                self.assertEqual(list(workspace.closed_databases(pack)), ["Agent Memory"])
                self.assertEqual(checks.resolve_pack(PACKS[name], None, PACKS)["emptied"]["Agent Memory"]["closed"], workspace.closed_databases(pack)["Agent Memory"])
        held = company_binding()
        held["databases"]["Agent Memory"] = {"data_source_id": "d0" * 16}
        verdict = call(COMPANY, "notion-create-pages", {"parent": {"data_source_id": "d0" * 16}, "pages": [{"properties": {"Observation": "x"}}]},
                       context={"markers": [checks.WRITE_MARKER]}, all_bindings=bindings(company=held))
        self.assertEqual((verdict.outcome, "emptied-database" in verdict.checks), ("deny", True), verdict.reason)
        for words in ("Agent Memory is closed", "its rows stay readable", "goes to its repository", "Valid until"):
            self.assertIn(words, verdict.reason)
        said = workspace.binding_problems(held, PACKS) if hasattr(workspace, "binding_problems") else []
        self.assertFalse([p for p in said if "Agent Memory" in p])

    def test_a_decision_and_a_claim_carry_their_own_source(self):
        """Since 3.1.0: no timeline row stands between a decision, or a claim, and where it comes from."""
        for name in PACKS:
            live = resolved_with_structure(name, as_declared=False)["databases"]
            for db in ("Decisions", "Facts & Beliefs"):
                props = live[db]["properties"]
                with self.subTest("%s.%s" % (name, db)):
                    self.assertEqual((props["Evidence sources"]["to"], props["Evidence meeting"]["to"], props["Evidence"]["to"]), ("Sources", "Meetings", ARCHIVE))
                    self.assertFalse(any(props[p].get("hidden") for p in ("Evidence sources", "Evidence meeting", "Compiled?")))
                    self.assertEqual((props["Evidence sources"]["since"], props["Compiled?"]["since"]), ("3.1.0", "3.1.0"))
            self.assertEqual(live["Decisions"]["properties"]["Evidence sources"]["formerly"], ["Imported evidence sources"])
            self.assertEqual((live["Decisions"]["properties"]["Valid until"]["type"], live["Decisions"]["properties"]["Valid until"]["since"]), ("date", "3.1.0"))

    def test_concepts_is_the_glossary_renamed(self):
        """Kind Offer, Tool or Term; the sources' Kind carried as Offer kind and Tool kind; Products and Tools emptied
        into it, then archived natively, never deleted."""
        pack = resolved_with_structure("company")
        concepts = pack["databases"]["Concepts"]
        self.assertEqual((concepts["kind"], concepts["formerly"], concepts["title"]), ("entity", ["Glossary"], "Term"))
        self.assertEqual(concepts["properties"]["Kind"]["values"], ["Offer", "Tool", "Term"])
        self.assertEqual(concepts["properties"]["Offer kind"]["values"], ["Product", "Client plugin", "Offer"])
        self.assertEqual(concepts["properties"]["Tool kind"]["values"], ["SaaS", "MCP server", "Repository", "Internal system", "Device"])
        self.assertEqual(checks.current_name(pack, "Glossary"), "Concepts")
        emptied = workspace.emptied_databases(pack)
        self.assertEqual({n: e["into"] for n, e in emptied.items()}, {"Products": "Concepts", "Tools": "Concepts"})
        for entry in emptied.values():
            self.assertIn("never deleted", entry["archived"])
            self.assertNotIn(entry["name"], pack["databases"])
        self.assertEqual(pack["databases"]["Projects"]["properties"]["Products"]["to"], "Concepts")

    def test_the_confidential_register(self):
        """One isolated base in Direction, HR & Legal, created empty: Title, Kind, Date, Access, Sensitive, Written by (3.0.8)."""
        db = resolved_with_structure("company")["databases"]["Confidential register"]
        self.assertEqual((db["zone"], db["fate"], db["teamspace"]), ("confidential", "new", "Direction, HR & Legal"))
        self.assertEqual(set(db["properties"]), {"Title", "Kind", "Date", "Access", "Sensitive", "Written by"})
        self.assertEqual(db["properties"]["Kind"]["values"], ["Meeting", "Fact", "Decision"])

    def test_the_kept_bases(self):
        """Tasks, Content and the Agents registry kept as they are; the Brand Kit moved under the main
        wiki's « Brand Kit » page; Meetings and Sources kept."""
        pack = resolved_with_structure("company")
        for name in ("Tasks", "Content", "Agents registry", "Brand Kit", "Meetings", "Sources", "Projects", "People", "Organizations", "Deals"):
            self.assertEqual(pack["databases"][name]["fate"], "kept", name)
        self.assertEqual(pack["databases"]["Brand Kit"]["placed"], {"wiki": "Main wiki", "page": "Brand Kit"})

    def test_the_hubs_carry_verification_and_an_ai_summary(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            for hub in HUBS[name]:
                db = pack["databases"][hub]
                with self.subTest("%s.%s" % (name, hub)):
                    self.assertEqual(db["verification"], {"days": 180})
                    self.assertEqual(db["properties"]["AI summary"]["ai_autofill"], "summary")
                    for prop in pack["hub_template"]["properties_first"]:
                        self.assertTrue(prop in db["properties"] or (prop == "Status" and "Stage" in db["properties"]), prop)

    def test_the_container(self):
        """The parent page « Brain » becomes « Data foundation », in place, one of three containers, with a native icon."""
        for name in PACKS:
            parent = resolved_with_structure(name)["parent_page"]
            with self.subTest(name):
                self.assertEqual((parent["title"], parent["formerly"], parent["fate"], parent["icon"]),
                                 ("Data foundation", ["Brain"], "renamed", "icons/database_gray"))

    def test_the_three_containers(self):
        """« Hubs », « Data foundation » (the parent page) and « Agents », in
        that order, each with its icon, its gray callout and Lock page; each database names its container, the Brand Kit and the
        Confidential register excepted (placed elsewhere); a hidden container and its bases take native icons."""
        holds = {"company": {"Hubs": {"Projects", "People", "Organizations", "Deals", "Concepts", "Tasks", "Documents", "Meetings", "Content", "Inbox"},
                             "Data foundation": {ARCHIVE, "Decisions", "Facts & Beliefs", "Sources", "Générations"},
                             "Agents": {"Agents registry"}},
                 "personal": {"Hubs": {"Dossiers", "People", "Organizations", "Tasks", "Documents", "Meetings", "Content", "Inbox"},
                              "Data foundation": {ARCHIVE, "Decisions", "Facts & Beliefs", "Sources"},
                              "Agents": {"Agents registry"}}}
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                found = workspace.containers(pack)
                self.assertEqual([c["name"] for c in found], ["Hubs", "Data foundation", "Agents"])
                self.assertEqual([c["icon"] for c in found], ["🏛", "icons/database_gray", "icons/robot_gray"])
                self.assertEqual([c.get("role") for c in found], [None, "parent", None])
                for c in found:
                    self.assertEqual(c["lock"], "page")
                    self.assertTrue(c["callout"].endswith("."))
                    self.assertEqual({n for n in pack["databases"] if workspace.container_of(pack, n) == c["name"]}, holds[name][c["name"]])
                self.assertEqual({n for n in pack["databases"] if not workspace.container_of(pack, n)},
                                 {"Brand Kit", "Confidential register"} if name == "company" else set())
                self.assertEqual(workspace.container_problems(pack), [])
                for base in holds[name]["Data foundation"] | holds[name]["Agents"]:
                    self.assertTrue(checks.native_icon(pack["databases"][base]["icon"]), base)
                    if base != "Générations":  # its rows never had an emoji
                        self.assertTrue(checks._one_emoji(checks.row_icon(pack, base)), base)  # its rows keep an emoji
                for base in holds[name]["Hubs"]:
                    self.assertTrue(checks._one_emoji(pack["databases"][base]["icon"]), base)
                self.assertEqual(pack["pages"]["settings"]["icon"], "icons/gear_gray")
                self.assertIn("Agents container", pack["pages"]["settings"]["note"])


class TestTheContractApplied(unittest.TestCase):
    """Since packs 3.0.6 the contract is applied: the packs mark it (``contract.applied``) and the resolver reads each carried property as « Imported <name> »
    (``checks.contracted``), its views and rules following; the pack file keeps the names before the contract, which the import
    tool and the mover read, and ``contract_renames`` gives the same map either way. « Decided by » is not carried."""

    def test_the_carried_properties_are_read_under_their_imported_names(self):
        for name in PACKS:
            with self.subTest(name):
                self.assertIs(PACKS[name]["contract"]["applied"], True)
                live, declared = resolved_with_structure(name, as_declared=False), resolved_with_structure(name)
                props = live["databases"][ARCHIVE]["properties"]
                for old in ("Type", "Status", "Confidence", "Owner", "Scope", "Supersedes", "Asked of", "Folder"):
                    new = "Imported " + checks.lower_first(old)
                    self.assertNotIn(old, props)
                    self.assertEqual((props[new]["renamed_from"], props[new]["formerly"][0], props[new]["carried"]), (old, old, True))
                    self.assertIn(old, declared["databases"][ARCHIVE]["properties"])
                self.assertEqual(workspace.contract_renames(live), workspace.contract_renames(declared))
                for db in ("Timeline / Evidence", "Decisions"):
                    for state in (live, declared):
                        self.assertFalse(state["databases"][db]["properties"]["Decided by"].get("carried"))
                self.assertEqual(live["databases"]["Decisions"]["properties"]["Decided by"]["filled_by"], ["import", "agent"])
                self.assertEqual(workspace.v3_problems(live), [])
                self.assertEqual(checks.icon_problems(live), [])

    def test_the_map_is_the_tools_twenty_eight_eleven_and_eight(self):
        self.assertEqual({k: len(v) for k, v in workspace.contract_renames(resolved_with_structure("company", as_declared=False)).items()},
                         {ARCHIVE: 28, "Decisions": 11, "Concepts": 8})
        self.assertEqual({k: len(v) for k, v in workspace.contract_renames(resolved_with_structure("personal", as_declared=False)).items()},
                         {ARCHIVE: 28, "Decisions": 11})
        self.assertEqual(workspace.contract_renames(resolved_with_structure("company"))["Concepts"]["URL"], "Imported URL")

    def test_no_view_of_the_timeline_waits_for_an_import(self):
        """Five of them filtered on what only an import fills, so a workspace that imported nothing opened « Timeline » on no row (issue 14)."""
        for name in PACKS:
            live = resolved_with_structure(name, as_declared=False)["databases"][ARCHIVE]
            views = {v["name"]: v["dsl"] for v in live["views"]}
            with self.subTest(name):
                self.assertEqual([v for v, dsl in views.items() if '"Imported ' in dsl], [])
                self.assertEqual(list(views), ["Timeline", "Corrections", "To compile"])
                self.assertEqual(views["Timeline"], 'SORT BY "Date" DESC')  # every row, an imported one too

    def test_the_rules_that_follow_the_rename_name_the_new_names(self):
        live = resolved_with_structure("company", as_declared=False)["databases"][ARCHIVE]
        rules = live["rules"]
        decision = next(r for r in rules if r.get("when") == {"Imported type": ["Decision"]} and r.get("require"))
        self.assertEqual(decision["require"], ["Imported owner", "Imported scope"])
        self.assertTrue(any(r.get("when") == {"Imported scope": ["The whole company"]} and r.get("confirm") for r in rules))
        supersedes = next(l for l in resolved_with_structure("company", as_declared=False)["link_types"] if l["name"] == "supersedes")
        self.assertIn("Timeline / Evidence.Imported supersedes", supersedes["placed"])

    def test_the_people_hubs_filter_on_decided_by_and_the_renamed_asked_of(self):
        views = {g["heading"]: g["views"] for g in workspace.hub_views(resolved_with_structure("company", as_declared=False), "People")}
        decisions = next(v for v in views["Decisions and active facts"] if v["database"] == "Decisions")
        self.assertEqual(decisions["relations"], ["Decided by", "Imported asked of", "People"])

    def test_a_session_writes_none_of_the_archives_old_names(self):
        from fixtures import COMPANY, bindings, call
        row = {"Title": "x", "date:Date:start": "2026-12-01", "Type": "Event"}
        verdict = call(COMPANY, "notion-create-pages", {"parent": {"data_source_id": bindings()[COMPANY]["databases"][ARCHIVE]["data_source_id"]},
                                                        "pages": [{"properties": row}]})
        self.assertIn("undeclared-property", verdict.checks)
        self.assertIn("declares no property 'Type'", verdict.reason)


class TestTheVideoModule(unittest.TestCase):
    """Video projects: the Générations base
    in Data foundation with a gray native icon, Projects' Kind Vidéo, Étape and Format, the Project ↔ Générations relation; an
    optional module of the company pack, off unless a workspace switches it on."""

    def test_the_base_and_the_projects_fields(self):
        pack = resolved_with_structure("company", ["crm", "content", "wiki", "video"], as_declared=False)
        db = pack["databases"]["Générations"]
        self.assertEqual((db["kind"], db["module"], db["zone"], db["container"], db["icon"], db["title"]),
                         ("record", "video", "back", "Data foundation", "icons/camera_gray", "Title"))
        props = db["properties"]
        self.assertEqual({p for p in props if not props[p].get("generated")},
                         {"Title", "Project", "Shot", "Tool", "Model", "Prompt", "Settings", "Source image", "Cost credits", "Verdict", "Why",
                          "Link", "Date", "Written by", "Access", "Sensitive"})
        self.assertEqual(props["Verdict"]["values"], ["Retenue", "À revoir", "Rejetée"])
        self.assertEqual(props["Verdict"]["colors"], {"Retenue": "blue", "À revoir": "yellow", "Rejetée": "gray"})
        self.assertEqual(props["Tool"]["values"], ["Seedance", "Seedream", "Kling", "Happy Wan", "Cinema Studio", "Genjutsu", "Other"])
        self.assertEqual((props["Project"]["to"], props["Project"]["inverse"]), ("Projects", "Générations"))
        self.assertIn("Générations", pack["databases"]["Projects"]["properties"])
        self.assertEqual([v["name"] for v in db["views"]], ["Toutes", "Retenues", "À revoir"])
        self.assertIn('COVER "Source image"', next(v for v in db["views"] if v["name"] == "Retenues")["dsl"])
        projects = pack["databases"]["Projects"]["properties"]
        self.assertIn("Vidéo", projects["Kind"]["active_values"])
        self.assertEqual(projects["Étape"]["values"], ["Brief", "Prévisualisation", "Génération", "Montage", "Livré"])
        self.assertEqual(projects["Format"]["values"], ["Court", "Publicité", "Tutoriel", "Film", "Autre"])
        self.assertEqual(workspace.container_problems(pack), [])

    def test_off_by_default(self):
        self.assertFalse(PACKS["company"]["modules"]["video"]["default_on"])
        pack = resolved_with_structure("company", workspace.default_modules("company", PACKS), as_declared=False)
        self.assertFalse(pack["databases"]["Générations"]["active"])
        self.assertFalse(pack["databases"]["Projects"]["properties"]["Étape"]["active"])
        self.assertNotIn("Vidéo", pack["databases"]["Projects"]["properties"]["Kind"]["active_values"])
        self.assertNotIn("video", PACKS["personal"]["modules"])


class TestTheCarrySets(unittest.TestCase):
    """Each destination of the mover carries every property the import sends its source, same name and same type,
    hidden; the exceptions are Decisions' Imported status and Concepts' Offer kind, Tool kind and Term."""

    def test_decisions_carry_what_the_import_sends_the_archive(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            (entry,) = workspace.carry_sets(pack)["Decisions"]
            props = pack["databases"]["Decisions"]["properties"]
            with self.subTest(name):
                self.assertEqual((entry["from"], entry["rule"]), (ARCHIVE, "decision"))
                self.assertEqual(entry["renames"], {"Status": "Imported status"})
                common = ["Title", "Type", "Status", "Old status", "Date", "Decided by", "Asked of", "Owner", "Channel", "Review",
                          "Supersedes", "Related decisions", "Evidence meeting", "Based on", "Evidence sources"]
                linked = (["Projects", "People", "Organizations", "Deals", "Products", "Tools", "Terms"] if name == "company"
                          else ["Dossiers", "People", "Organizations"])
                record = (["Agent", "Access", "Sensitive"] if name == "company" else ["Agent"]) + ["Author", "Written by", "Original path", "Folder"]
                self.assertEqual(entry["sent"], common + linked + record)
                self.assertEqual(entry["also"], ["Old ID", "Confidence", "Scope"])
                source = pack["databases"][ARCHIVE]["properties"]
                for sent, kind in entry["names"].items():
                    there = entry["renames"].get(sent, sent)
                    self.assertEqual(kind, source[sent]["type"], sent)
                    self.assertEqual(props[there]["type"], kind, sent)
                self.assertTrue(props["Imported status"]["carried"] and props["Imported status"]["hidden"])
                self.assertEqual(props["Imported status"]["values"], source["Status"]["values"])

    def test_concepts_carry_what_the_import_sends_products_and_tools(self):
        pack = resolved_with_structure("company")
        entries = {e["from"]: e for e in workspace.carry_sets(pack)["Concepts"]}
        props = pack["databases"]["Concepts"]["properties"]
        self.assertEqual(set(entries), {"Products", "Tools"})
        self.assertEqual(entries["Products"]["renames"], {"Name": "Term", "Kind": "Offer kind"})
        self.assertEqual(entries["Tools"]["renames"], {"Name": "Term", "Kind": "Tool kind"})
        for entry in entries.values():
            for sent, kind in entry["names"].items():
                self.assertEqual(props[entry["renames"].get(sent, sent)]["type"], kind, sent)
        self.assertEqual(set(props["Status"]["values"]), {"Idea", "Building", "Live", "Retired", "In use", "Trial"})  # one select, both sources

    def test_a_wrong_carry_set_is_reported(self):
        pack = resolved_with_structure("company")
        pack["databases"]["Decisions"]["properties"]["Channel"] = dict(pack["databases"]["Decisions"]["properties"]["Channel"], type="rich_text")
        del pack["databases"]["Decisions"]["properties"]["Old ID"]
        pack["databases"]["Decisions"]["properties"]["Review"]["hidden"] = False
        problems = workspace.v3_problems(pack)
        self.assertTrue(any("Channel is a select at the source and a rich_text here" in p for p in problems), problems)
        self.assertTrue(any("Old ID, which the import sends, is not carried as Old ID" in p for p in problems), problems)
        self.assertTrue(any("Decisions.Review is carried but not hidden" in p for p in problems), problems)

    def test_the_mover_restates_nothing(self):
        """What the mover writes at the move is in the packs: Decisions' Status from its Imported status,
        Concepts' Kind per rule, and Kind Term on the Glossary's own rows."""
        for name in PACKS:
            (entry,) = workspace.carry_sets(resolved_with_structure(name))["Decisions"]
            with self.subTest(name):
                self.assertEqual(entry["sets"]["Status"]["from"], "Imported status")
                self.assertEqual(entry["sets"]["Status"]["map"], {"Active": "", "Superseded": "Superseded", "Draft": "Proposed"})
        company = resolved_with_structure("company")
        self.assertEqual({e["rule"]: e["sets"] for e in workspace.carry_sets(company)["Concepts"]},
                         {"concept-offer": {"Kind": "Offer"}, "concept-tool": {"Kind": "Tool"}})
        self.assertEqual(company["databases"]["Concepts"]["in_place"]["Kind"], "Term")

    def test_the_contract_renames_nothing_v3_reads(self):
        """A property a cockpit, the hub template, a new database's views or rules or a GBrain field names keeps its name at the
        contract; only the archive's 2.x rules and views, rewritten with it, name carried properties."""
        for name in PACKS:
            pack = resolved_with_structure(name)
            renames = workspace.contract_renames(pack)
            readers = workspace.v3_readers(pack)
            with self.subTest(name):
                conflicts = {db: sorted(readers[db] & set(renames.get(db) or {})) for db in readers if readers[db] & set(renames.get(db) or {})}
                self.assertEqual(conflicts, {ARCHIVE: ["Owner", "Scope", "Type"]})
                self.assertEqual(sorted(pack["contract"]["follows_the_rename"][ARCHIVE]), conflicts[ARCHIVE])
                for db in (ARCHIVE, "Decisions"):
                    self.assertNotIn("Written by", renames[db])
                for prop in ("Owner", "Scope", "Evidence meeting", "Author"):
                    self.assertNotIn(prop, renames["Decisions"])
        pack = resolved_with_structure("company")
        pack["databases"]["Decisions"]["properties"]["Written by"]["carried"] = True
        self.assertTrue(any("Decisions.Written by is read by v3 and renamed by the contract" in p for p in workspace.v3_problems(pack)))

    def test_the_contract_s_rename_map(self):
        """Every carried property is renamed « Imported <name> », Timeline / Evidence's own Status among them."""
        for name in PACKS:
            pack = resolved_with_structure(name)
            renames = workspace.contract_renames(pack)
            with self.subTest(name):
                self.assertEqual(renames[ARCHIVE]["Status"], "Imported status")
                self.assertEqual(renames[ARCHIVE]["Old ID"], "Imported old ID")
                self.assertNotIn("Imported status", renames["Decisions"])  # already its contract name
                self.assertNotIn("Title", renames[ARCHIVE])
                self.assertIn("Imported ", json.dumps(renames))
        self.assertEqual(workspace.contract_renames(resolved_with_structure("company"))["Concepts"]["URL"], "Imported URL")


class TestTheWikis(unittest.TestCase):
    """The Brain manual (four pages), the main wiki (with « Brand Kit » and « To move to a repository »),
    Delivery & Clients, Direction, HR & Legal; the personal main wiki with its « Delivery & Clients » root."""

    def wikis(self, name):
        return {w["name"]: w for w in resolved_with_structure(name)["wikis"]}

    def test_every_wiki_names_its_teamspace_and_verification(self):
        for name in PACKS:
            for wiki in self.wikis(name).values():
                with self.subTest("%s.%s" % (name, wiki["name"])):
                    if wiki["fate"] in workspace.FATES:
                        self.assertTrue(wiki["teamspace"])
                        self.assertIn("verification", wiki)
                        self.assertEqual(wiki["properties"]["Status"]["values"], ["Draft", "To validate", "Active", "Archived"])
                        self.assertEqual(wiki["properties"]["AI summary"]["ai_autofill"], "summary")

    def test_the_company_wikis(self):
        wikis = self.wikis("company")
        self.assertEqual({n: w["fate"] for n, w in wikis.items()},
                         {"Brain manual": "new", "Main wiki": "kept", "Delivery & Clients": "new", "Direction, HR & Legal": "new", "Tech & AI": "not created"})
        self.assertEqual([p["title"] for p in wikis["Brain manual"]["pages"]],
                         ["Where to file what", "Bootstrap index and schema", "Verification charter, the 2 KB cap and rituals", "Access rules and memory sealing"])
        self.assertEqual(wikis["Brain manual"]["pages"][1]["generated_from"], "settings")
        self.assertEqual((wikis["Brain manual"]["writing"], wikis["Brain manual"]["verification"]), ("admins", "none"))
        self.assertEqual(wikis["Main wiki"]["page"], "wiki")
        self.assertEqual([p["title"] for p in wikis["Main wiki"]["pages"]], ["Brand Kit", "To move to a repository"])
        self.assertEqual(wikis["Main wiki"]["verification"], {"days": 180})
        delivery = wikis["Delivery & Clients"]
        self.assertEqual({p: s.get("to") for p, s in delivery["properties"].items() if s["type"] == "relation"},
                         {"Organization": "Organizations", "Project": "Projects", "Concept": "Concepts", "Decisions": "Decisions", "Agent": "Agents registry"})
        self.assertEqual(delivery["properties"]["Reach"]["values"], ["Durable client", "Project execution", "Standardisable"])
        self.assertEqual(delivery["verification"]["days"], 120)
        self.assertEqual((wikis["Direction, HR & Legal"]["teamspace"], wikis["Direction, HR & Legal"]["verification"]["days"]),
                         ("Direction, HR & Legal", 90))
        for wiki in ("Brain manual", "Main wiki"):
            self.assertEqual((wikis[wiki]["teamspace"], wikis[wiki]["teamspace_after_opening"]), ("Operations & Brain", "General"))

    def test_the_personal_wikis(self):
        wikis = self.wikis("personal")
        self.assertEqual({n: w["fate"] for n, w in wikis.items()}, {"Brain manual": "new", "Main wiki": "kept"})
        self.assertEqual([p["title"] for p in wikis["Main wiki"]["pages"]], ["Delivery & Clients"])
        self.assertEqual(wikis["Main wiki"]["properties"]["Dossier"]["to"], "Dossiers")
        self.assertEqual(len(wikis["Brain manual"]["pages"]), 4)

    def test_the_wikis_carry_confidence(self):
        """Every wiki a
        knowledge page is placed in carries Confidence (Confirmed, Reported, To verify) beside Notion's verification; the Brain
        manual, written by admins and never verified, does not."""
        carriers = {"company": {"Main wiki", "Delivery & Clients", "Direction, HR & Legal"}, "personal": {"Main wiki"}}
        for name in PACKS:
            for wiki in self.wikis(name).values():
                with self.subTest("%s.%s" % (name, wiki["name"])):
                    confidence = (wiki.get("properties") or {}).get("Confidence")
                    if wiki["name"] in carriers[name]:
                        self.assertEqual((confidence["type"], confidence["values"]), ("select", ["Confirmed", "Reported", "To verify"]))
                    else:
                        self.assertIsNone(confidence)

    def test_verification_only_where_a_cockpit_view_filters_it(self):
        """Adding Notion's Verification fills an Owner on every existing row with the person at the screen, so it
        is declared only on the databases and wikis a cockpit view filters, and every one such a view names declares it."""
        for name in PACKS:
            pack = resolved_with_structure(name)
            filtered_dbs, filtered_wikis = set(), set()
            for cockpit in pack["cockpits"]:
                for view in cockpit["views"]:
                    filtered_dbs |= set(view.get("databases") or [])
                    filtered_wikis |= set(view.get("wikis") or [])
            with self.subTest(name):
                verified = {n for n, db in pack["databases"].items() if (db.get("verification") or {}).get("days")}
                self.assertEqual(verified, filtered_dbs)
                wikis = {w["name"] for w in self.wikis(name).values() if isinstance(w.get("verification"), dict)}
                self.assertEqual(wikis, filtered_wikis)


class TestTheTeamspaces(unittest.TestCase):
    """Company: General (kept), Operations & Brain (renamed), Direction,
    HR & Legal (new, private, the owner alone); Tech & Product not created. The personal teamspace stays as it is."""

    def test_the_company_teamspaces(self):
        teams = {t["name"]: t for t in resolved_with_structure("company")["teamspaces"]}
        self.assertEqual({n: t["fate"] for n, t in teams.items()},
                         {"General": "kept", "Operations & Brain": "renamed", "Direction, HR & Legal": "new", "Tech & Product": "not created"})
        self.assertIn("nothing until the workspace opens to the team", teams["General"]["holds"])
        self.assertIn("the owner alone", teams["Direction, HR & Legal"]["access"])
        self.assertIn("private", teams["Direction, HR & Legal"]["access"])
        # A closed teamspace's name is listed to every member, a private one's is not.
        self.assertEqual({n: t.get("kind") for n, t in teams.items() if t["fate"] != "not created"},
                         {"General": "Open", "Operations & Brain": "Closed", "Direction, HR & Legal": "Private"})
        self.assertNotIn("closed", teams["Direction, HR & Legal"]["access"].lower())

    def test_no_personal_teamspace_is_made(self):
        self.assertEqual(resolved_with_structure("personal")["teamspaces"], [])


class TestTheHubTemplate(unittest.TestCase):
    """« Compiled truth » under 2,048 bytes, the « + Log evidence » button made in the app, the existing ③
    views kept, then four views at the bottom, each filtered on the page itself; no rollup; three helper lines
    in place of the 2.x templates'."""

    def test_the_hubs(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                self.assertEqual(set(workspace.templated_databases(pack)), HUBS[name])
                self.assertEqual(workspace.template_problems(pack), [])

    def test_the_template_declared_once(self):
        for name in PACKS:
            hub = resolved_with_structure(name)["hub_template"]
            with self.subTest(name):
                self.assertEqual(hub["compiled_truth"]["heading"], "Compiled truth")
                self.assertEqual(hub["compiled_truth"]["max_bytes"], 2048)
                self.assertEqual(hub["button"]["label"], "+ Log evidence")
                self.assertEqual(hub["button"]["database"], ARCHIVE)
                self.assertIn("in the app", hub["button"]["in_app"])
                self.assertFalse(hub["rollup"]["built"])
                self.assertEqual([v["heading"] for v in hub["views"]], ["Documents", "Wiki pages", "Decisions and active facts", "Timeline"])
                self.assertEqual({k: v for k, v in hub["replaces"].items() if k != "note"},
                                 {"current": "compiled_truth", "knowledge": "evidence_line", "around": "related"})
                self.assertIn("on the templates only", hub["replaces"]["note"])
                lines = [hub["compiled_truth"]["line"], hub["evidence_line"], hub["related"]["line"]]
                # A line that begins with « + » (or any list or heading mark) reads back as a bullet.
                self.assertRegex(hub["evidence_line"], r"^[A-Za-z]")
                for line in lines:
                    self.assertNotRegex(line, r"(?i)\bsubjects?\b")
                    self.assertIn("entity", line)

    def test_the_steps_of_each_hub(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            for hub in sorted(HUBS[name]):
                steps = workspace.template_steps(pack, hub)
                with self.subTest("%s.%s" % (name, hub)):
                    self.assertTrue(steps[0]["markdown"].startswith("## Compiled truth\n"))
                    self.assertEqual(steps[1]["kind"], "app")
                    self.assertIn("+ Log evidence", steps[1]["what"])
                    self.assertTrue(steps[3]["markdown"].startswith("## ③ Related\n"))
                    text = "\n".join(s["markdown"] for s in steps if s["kind"] == "content")
                    self.assertEqual([l[3:] for l in text.splitlines() if l.startswith("## ")], ["Compiled truth", "③ Related"])
                    for gone in ("① Current state", "② Knowledge", "④ History"):
                        self.assertNotIn(gone, text)  # the template drops them; existing hubs keep them until a person migrates them
                    views = [s for s in steps if s["kind"] == "view"]
                    around = [a["heading"] for a in pack["databases"][hub]["template"]["around"]]
                    self.assertEqual([v["heading"] for v in views[:len(around)]], around)  # the existing ③ views first, kept
                    bottom = [v for v in views[len(around):]]
                    self.assertEqual(bottom[-1]["heading"], "Timeline")
                    self.assertTrue(bottom[-1]["configure"].endswith('SORT BY "Date" DESC'))
                    for index, step in enumerate(steps):
                        if step["kind"] == "view":
                            self.assertIn(viewdsl.THIS_PAGE, step["configure"])
                            self.assertEqual(viewdsl.parse(step["configure"])["filter"][0] in ("leaf", "or", "and"), True)
                    facts = [v for v in bottom if v.get("database") == "Facts & Beliefs"]
                    self.assertEqual(len(facts), 1)
                    self.assertIn('"Status" = "Active"', facts[0]["configure"])
                    self.assertTrue([v for v in bottom if v.get("database") == "Decisions"])

    def test_the_wiki_pages_view_reads_each_wiki_that_relates_to_the_hub(self):
        company = resolved_with_structure("company")
        expected = {"Organizations": ["Organization"], "Projects": ["Project"], "Concepts": ["Concept"], "People": [], "Deals": []}
        for hub, relations in expected.items():
            wiki_views = next(p for p in workspace.hub_views(company, hub) if p["heading"] == "Wiki pages")["views"]
            self.assertEqual([r for v in wiki_views for r in v["relations"]], relations, hub)
        personal = resolved_with_structure("personal")
        wiki_views = next(p for p in workspace.hub_views(personal, "Dossiers") if p["heading"] == "Wiki pages")["views"]
        self.assertEqual([(v["wiki"], v["relations"]) for v in wiki_views], [("Main wiki", ["Dossier"])])

    def test_concepts_filter_on_its_three_relations(self):
        steps = workspace.template_steps(resolved_with_structure("company"), "Concepts")
        timeline = next(s for s in steps if s["kind"] == "view" and s.get("database") == ARCHIVE)
        self.assertEqual(timeline["relations"], ["Products", "Tools", "Terms"])
        self.assertEqual(viewdsl.properties_named(timeline["configure"]), ["Products", "Tools", "Terms", "Date"])

    def test_a_template_with_a_wrong_view_is_reported(self):
        pack = resolved_with_structure("company")
        pack["databases"]["Projects"]["template"]["around"][0]["relation"] = "Name"
        pack["databases"]["People"]["template"]["around"][0]["database"] = "Nowhere"
        pack["hub_template"]["compiled_truth"]["max_bytes"] = 4096
        pack["hub_template"]["views"][2]["sources"] = ["Nowhere else"]
        problems = workspace.template_problems(pack)
        self.assertTrue(any("not a relation to Projects" in p for p in problems), problems)
        self.assertTrue(any("Nowhere" in p for p in problems), problems)
        self.assertTrue(any("not 2048" in p for p in problems), problems)
        self.assertTrue(any("Nowhere else" in p for p in problems), problems)

    def test_the_legacy_page_structure_is_kept_for_existing_hubs(self):
        """The v2 headings and history pages existing hubs keep stay declared, so the guard still knows them."""
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                self.assertEqual(workspace.page_headings(pack), ["① Current state", "② Knowledge", "③ Related", "④ History"])
                self.assertEqual(pack["page_structure"]["history_page"], {"title": "History — {entity} ({n})", "max_lines": 50})
                for db_name in HUBS[name]:
                    self.assertEqual(pack["databases"][db_name]["hidden_on_pages"], ["Memories"], db_name)

    def test_a_workspace_built_with_an_earlier_pack_is_named_by_check(self):
        """3.0.0 changes the schema: /abrain:doctor compares the settings page's pack_version with the pack's
        (``runs._check_version``), and a workspace built with 2.x is named until it is rebuilt from the packs."""
        import runs
        for name in PACKS:
            pack = resolved_with_structure(name)
            for old in ("2.2.0", "2.3.0", "2.4.0", "3.0.0", "3.0.1", "3.0.2", "3.0.3", "3.0.4", "3.0.5", "3.0.6"):
                with self.subTest("%s %s" % (name, old)):
                    text = runs._check_version("conn", pack, {"pack": name, "pack_version": old})
                    for words in ("the %s pack %s" % (name, old), "this plugin carries " + VERSIONS[name], "/abrain:build-workspace typed again"):
                        self.assertIn(words, text)
            self.assertEqual(runs._check_version("conn", pack, {"pack": name, "pack_version": VERSIONS[name]}), "")


class TestTheCockpits(unittest.TestCase):
    """The operational cockpit and the brain governance cockpit, linked views through the connection, a relative date
    past the DSL's week and month set in the app; the personal « Home » completed as the operational cockpit."""

    def test_the_cockpits(self):
        company = {c["name"]: c for c in resolved_with_structure("company")["cockpits"]}
        personal = {c["name"]: c for c in resolved_with_structure("personal")["cockpits"]}
        self.assertEqual({n: c["fate"] for n, c in company.items()}, {"Operational cockpit": "written", "Brain governance cockpit": "written"})
        self.assertEqual({n: c["fate"] for n, c in personal.items()}, {"Home": "kept", "Brain governance cockpit": "written"})
        self.assertEqual([v["name"] for v in company["Operational cockpit"]["views"]], ["My projects", "Active clients", "Latest decisions"])
        governance = {v["name"]: v for v in company["Brain governance cockpit"]["views"]}
        self.assertEqual(governance["To compile"]["dsl"], 'FILTER "Compiled?" = FALSE AND "Written by" != "Import"; SORT BY "Date" DESC')
        self.assertIn("in_app", governance["Verification expired"])
        self.assertEqual(governance["Documents to validate"]["dsl"], 'FILTER "Status" = "To validate"')
        self.assertIn('("Evidence" IS EMPTY OR "Evidence sources" IS NOT EMPTY OR "Evidence meeting" IS NOT EMPTY)', governance["Decisions to compile"]["dsl"])
        self.assertIn('"Written by" = "Agent"', governance["Decisions an agent proposed"]["dsl"])
        self.assertIn("in_app", next(v for v in company["Operational cockpit"]["views"] if v["name"] == "Active clients"))

    def test_every_view_names_properties_its_database_declares(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            for cockpit in pack["cockpits"]:
                for view in cockpit["views"]:
                    for target in [view.get("database")] if view.get("database") else view.get("databases") or []:
                        with self.subTest("%s %s %s" % (name, cockpit["name"], view["name"])):
                            self.assertFalse(set(viewdsl.properties_named(view["dsl"])) - set(pack["databases"][target]["properties"]))


class TestGBrainsEdgesAndFields(unittest.TestCase):
    """The typed edges follow GBrain's base pack link types, each a named Notion relation where it joins two of
    our databases or said otherwise; Facts & Beliefs' Kind is GBrain's takes kinds; each hub, Decisions, Facts & Beliefs and
    Timeline map GBrain's frontmatter keys or say why one is left out."""

    def test_every_link_type_is_placed_or_said_otherwise(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                self.assertEqual([l["name"] for l in pack["link_types"]], GBRAIN_LINK_TYPES)
                for link in pack["link_types"]:
                    self.assertTrue(link.get("placed") or link.get("how"), link["name"])
                    self.assertTrue(426 <= link["line"] <= 467)
                mentions = next(l for l in pack["link_types"] if l["name"] == "mentions")
                self.assertIn("@-mentions", mentions["how"])
                for verb in ("owes_to", "awaiting_reply_from"):
                    link = next(l for l in pack["link_types"] if l["name"] == verb)
                    self.assertTrue(all(p.startswith("Tasks.") for p in link["placed"]))
        company = {l["name"]: l for l in resolved_with_structure("company")["link_types"]}
        for verb in ("partner_of", "relates_to", "founded", "works_at", "invested_in", "advises", "discusses", "attended", "supersedes"):
            self.assertTrue(company[verb].get("placed"), verb)

    def test_every_meaning_is_gbrains_or_an_own_verb_with_its_reason(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            verbs = workspace.link_verbs(pack)
            with self.subTest(name):
                for verb, reason in pack["own_verbs"].items():
                    self.assertTrue(reason.strip(), verb)
                    self.assertNotIn(verb, GBRAIN_LINK_TYPES)
                for db_name, db in pack["databases"].items():
                    for prop, spec in db["properties"].items():
                        if spec["type"] == "relation" and not spec.get("generated") and spec.get("meaning"):
                            self.assertIn(spec["meaning"], verbs, "%s.%s" % (db_name, prop))
        self.assertEqual(resolved_with_structure("company")["databases"]["Meetings"]["properties"]["Projects"]["meaning"], "discusses")

    def test_the_fields_map_gbrains_frontmatter(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            for db_name in HUBS[name] | {"Decisions", "Facts & Beliefs", ARCHIVE}:
                mapping = pack["databases"][db_name]["gbrain"]
                with self.subTest("%s.%s" % (name, db_name)):
                    self.assertTrue(mapping["type"])
                    self.assertEqual(mapping["fields"]["title"], pack["databases"][db_name]["title"])
                    for field, prop in mapping["fields"].items():
                        self.assertIn(prop, pack["databases"][db_name]["properties"], field)
                    for key in pack["gbrain"]["frontmatter"]:
                        self.assertTrue(key in mapping["fields"] or key in (mapping.get("left_out") or {}) or key in pack["gbrain"]["left_out"], key)
        facts = resolved_with_structure("company")["databases"]["Facts & Beliefs"]["gbrain"]
        self.assertEqual((facts["fields"]["kind"], facts["fields"]["who"]), ("Kind", "Holder"))
        self.assertEqual(facts["fields"]["weight"], "Weight")
        self.assertNotIn("weight", facts["left_out"])
        decisions = resolved_with_structure("company")["databases"]["Decisions"]["gbrain"]
        self.assertEqual((decisions["fields"]["owner"], decisions["fields"]["supersedes"], decisions["fields"]["decided_in"]),
                         ("Owner", "Supersedes", "Evidence meeting"))
        self.assertIn("company-brain.yaml?plain=1#L74-L79", decisions["reference"])


class TestTheDryRender(unittest.TestCase):
    """A dry render of each workspace's build from the packs lists the new databases, wikis and teamspaces and nothing else; renames, added properties, pages written, moves,
    emptied databases and what is kept are listed apart, so that « nothing else » can be checked."""
    EXPECTED_NEW = {
        "company": [("database", "Decisions"), ("database", "Facts & Beliefs"), ("database", "Documents"), ("database", "Générations"),
                    ("database", "Confidential register"), ("database", "Inbox"),
                    ("wiki", "Brain manual"), ("wiki", "Delivery & Clients"), ("wiki", "Direction, HR & Legal"), ("teamspace", "Direction, HR & Legal")],
        "personal": [("database", "Decisions"), ("database", "Facts & Beliefs"), ("database", "Documents"), ("database", "Inbox"), ("wiki", "Brain manual")],
    }

    def test_the_new_objects_and_nothing_else(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            plan = workspace.structure_plan(pack)
            with self.subTest(name):
                self.assertEqual(plan["new"], self.EXPECTED_NEW[name])
                self.assertEqual(len([e for e in plan["new"] if e[0] == "database"]), 6 if name == "company" else 4)
                self.assertEqual(len([e for e in plan["new"] if e[0] == "wiki"]), 3 if name == "company" else 1)
                self.assertEqual(len([e for e in plan["new"] if e[0] == "teamspace"]), 1 if name == "company" else 0)
                # Every other object the packs declare has another fate: nothing else is created.
                declared = set(pack["databases"]) | {w["name"] for w in pack["wikis"]} | {t["name"] for t in pack["teamspaces"]}
                others = {e[1] for key in ("renamed", "kept", "not_created") for e in plan[key] if e[0] in ("database", "wiki", "teamspace")}
                self.assertEqual({e[1] for e in plan["new"]} | others, declared)
                self.assertFalse({e[1] for e in plan["new"]} & (others - {"Direction, HR & Legal"}))  # a wiki and a teamspace share that name

    def test_the_render(self):
        for name in PACKS:
            lines = workspace.structure_render(resolved_with_structure(name))
            text = "\n".join(lines)
            with self.subTest(name):
                self.assertIn("nothing is sent to Notion", lines[0])
                self.assertIn("New: %s." % "; ".join(
                    "%s %s" % e for e in self.EXPECTED_NEW[name]), text)
                self.assertIn("database Timeline / Evidence (was Memory archive (old OS))", text)
                self.assertIn("container Data foundation (was Brain)", text)
                self.assertIn("Timeline / Evidence: Action, Source URL, Compiled?, Decisions", text)
        company = "\n".join(workspace.structure_render(resolved_with_structure("company")))
        self.assertIn("Products into Concepts; Tools into Concepts", company)
        self.assertIn("database Concepts (was Glossary)", company)
        self.assertIn("database Brand Kit under Main wiki / Brand Kit", company)
        self.assertIn("root page Main wiki / Brand Kit", company)  # the page is written; only the database moves
        self.assertNotIn("page Main wiki / Brand Kit;", company.split("Moved, never re-created:")[1].split("\n")[0])
        self.assertIn("Organizations: AI summary, Partners, Founded by, Investors, Advised by, Products, Tools", company)  # back sides too
        self.assertIn("Used in products", company.split("Concepts: Kind")[1].split(";")[0])
        self.assertIn("cockpit Operational cockpit; cockpit Brain governance cockpit", company)


class TestTheMemoryArchive(unittest.TestCase):
    """The old Memory database is renamed by id, never deleted, and its relation is hidden."""

    def test_renamed_in_both_packs_and_the_old_names_still_resolve(self):
        for name in PACKS:
            with self.subTest(name):
                pack = resolved(name)
                self.assertIn(ARCHIVE, pack["databases"])
                self.assertNotIn("Memory", pack["databases"])
                for old in OLD_ARCHIVE_NAMES:
                    self.assertEqual(checks.current_name(pack, old), ARCHIVE)
                self.assertTrue(checks.is_memory_archive(pack["databases"][ARCHIVE]))  # the guard still knows it as the archive

    def test_a_settings_page_that_names_memory_is_told_to_rename_it(self):
        pack = resolved_with_structure("personal")
        databases, renamed = workspace.current_names({"Memory": {"data_source_id": "x"}, "Tasks": {}}, pack)
        self.assertEqual(renamed, [("Memory", ARCHIVE)])
        self.assertIn(ARCHIVE, databases)

    def test_a_binding_that_names_an_emptied_database_is_told_so(self):
        problems = workspace.binding_problems({"pack": "company", "modules": ["crm", "content", "wiki"], "databases": {"Products": {}}}, PACKS)
        self.assertTrue(any(p.startswith("Products is emptied into Concepts by the company pack %s" % PACKS["company"]["version"]) for p in problems), problems)
        self.assertFalse([p for p in problems if p.startswith("Products is in the binding but not in")])

    def test_the_memories_relation_is_hidden_on_every_entity_database(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            for db_name, db in pack["databases"].items():
                if db["kind"] != "entity":
                    self.assertEqual(db["hidden_on_pages"], [], db_name)
                    continue
                with self.subTest(name + "." + db_name):
                    self.assertEqual(db["hidden_on_pages"], ["Memories"])
                    steps = workspace.hand_steps(db)
                    self.assertTrue([s for s in steps if s.startswith("%s.Memories: hidden on the page layout" % db_name)], steps)


class TestTheKnowledgeTreesAndTheWiki(unittest.TestCase):
    def test_the_personal_workspace_has_no_wiki_page_in_pages(self):
        """The personal wikis are v3's ``wikis`` (core); the 2.x wiki module stays declared, off, so an older binding resolves."""
        pack = resolved("personal")
        self.assertEqual(set(pack["pages"]), {"settings"})
        self.assertFalse(PACKS["personal"]["modules"]["wiki"]["default_on"])
        self.assertIn("knowledge", PACKS["personal"]["description"])

    def test_the_personal_module_stays_declared_for_a_binding_built_before(self):
        pack = checks.resolve_pack(PACKS["personal"], ["content", "wiki"], PACKS)
        self.assertEqual(pack["modules_on"], ["content", "wiki"])

    def test_the_company_wiki_is_the_main_wiki(self):
        pack = resolved("company")
        wiki = pack["pages"]["wiki"]
        self.assertEqual(wiki["scope"], "internal-public")
        self.assertEqual(wiki["brain_section"]["reference"], "readme")
        self.assertIn("moves to the Brain manual", wiki["brain_section"]["note"])
        self.assertIn("main wiki", wiki["note"])
        self.assertIn("nothing private enters it", wiki["note"])
        self.assertIn("readme", pack["pages"])

    def test_the_knowledge_line_differs_by_pack(self):
        company = resolved_with_structure("company")["page_structure"]["sections"][1]["line"]
        personal = resolved_with_structure("personal")["page_structure"]["sections"][1]["line"]
        self.assertIn("What is strictly internal and public for every member goes in the company wiki.", company)
        self.assertNotIn("wiki", personal)
        self.assertIn("as a tree", personal)


if __name__ == "__main__":
    unittest.main()


class TestPacks303(unittest.TestCase):
    """Packs 3.0.3: Facts & Beliefs' Weight (GBrain's takes weight), the three confidential relations of the company's Timeline /
    Evidence and Decisions, and the visual grammar (colors and icons; the plugin's build does not write them yet)."""

    CONFIDENTIAL = ["Confidential meeting", "Confidential report", "Confidential source"]
    MANUAL_ICONS = {"Where to file what": "🗺", "Bootstrap index and schema": "🔌", "Verification charter, the 2 KB cap and rituals": "📏",
                    "Access rules and memory sealing": "🛡"}

    def test_weight_is_a_number_from_0_to_1_on_the_0_05_grid(self):
        """https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/fence-format.md?plain=1#L90-L92: ``weight``, a number from 0 to 1,
        how strongly a take is held, stored on the 0.05 grid, with no default."""
        for name in PACKS:
            db = resolved_with_structure(name)["databases"]["Facts & Beliefs"]
            with self.subTest(name):
                weight = db["properties"]["Weight"]
                self.assertEqual((weight["type"], weight["number"], weight["filled_by"]), ("number", {"min": 0, "max": 1, "step": 0.05}, ["agent"]))
                self.assertNotIn("required", weight)
                self.assertNotIn("default", weight)
                self.assertEqual(db["gbrain"]["fields"]["weight"], "Weight")
                self.assertNotIn("weight", db["gbrain"]["left_out"])
                self.assertEqual(db["gbrain"]["fields"]["confidence"], "Confidence")  # GBrain keeps both numbers
                self.assertNotIn("confidence", db["gbrain"]["left_out"])

    def test_the_guard_holds_weight_to_the_grid(self):
        for name in PACKS:
            db = resolved(name)["databases"]["Facts & Beliefs"]
            with self.subTest(name):
                rule = db["properties"]["Weight"]["number"]
                self.assertEqual(rule["step"], 0.05)
                self.assertEqual(checks.Decimal("0.35") % checks.Decimal(str(rule["step"])), 0)
                self.assertNotEqual(checks.Decimal("0.37") % checks.Decimal(str(rule["step"])), 0)

    def test_the_company_confidential_relations(self):
        """Timeline / Evidence and Decisions each take three one-way relations to the confidential register, one per kind of record it
        holds; a relation targets one data source, so a workspace holding the register as three data sources points each at its own."""
        company = resolved("company")["databases"]
        for database in (ARCHIVE, "Decisions"):
            with self.subTest(database):
                for prop in self.CONFIDENTIAL:
                    spec = company[database]["properties"][prop]
                    self.assertEqual((spec["type"], spec["to"], spec["meaning"], spec.get("since")),
                                     ("relation", "Confidential register", "sourced_from", "3.0.3"))
                    self.assertNotIn("inverse", spec)
                    self.assertFalse(spec.get("linked"))  # a citation, not a linked entity: the "at least one entity" rule does not count it
        for database, spec in resolved("personal")["databases"].items():
            for prop in self.CONFIDENTIAL:
                self.assertNotIn(prop, spec["properties"], database)
        self.assertNotIn("Confidential register", resolved("personal")["databases"])

    def test_the_colors_follow_the_palette(self):
        """Blue holds today, yellow waits for a person, red is Sensitive, gray is background or no longer current; the rest is default."""
        wiki_status = {"Draft": "purple", "To validate": "yellow", "Active": "blue", "Archived": "gray"}
        confidence = {"Confirmed": "blue", "Reported": "default", "To verify": "yellow"}
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                status = next(p for p in PACKS[name]["wiki_properties"] if p["name"] == "Status")
                self.assertEqual(status["colors"], wiki_status)
                for wiki in pack["wikis"]:
                    if "Confidence" in (wiki.get("properties") or {}):
                        self.assertEqual(wiki["properties"]["Confidence"]["colors"], confidence, wiki["name"])
                props = lambda db: pack["databases"][db]["properties"]  # noqa: E731
                self.assertEqual(props("Decisions")["Status"]["colors"], {"Proposed": "yellow", "Accepted": "blue", "Superseded": "gray", "Rejected": "gray"})
                self.assertEqual(props("Facts & Beliefs")["Status"]["colors"], {"Active": "blue", "Superseded": "gray", "Retracted": "gray"})
                self.assertEqual(props("Documents")["Status"]["colors"], {"Draft": "purple", "To validate": "yellow", "Validated": "blue", "Sent": "blue", "Archived": "gray"})
        for database in ("Projects", "People", "Organizations", "Tasks", ARCHIVE, "Decisions", "Facts & Beliefs", "Meetings", "Sources"):
            sensitive = resolved("company")["databases"][database]["properties"].get("Sensitive")
            if sensitive:
                self.assertEqual(sensitive["colors"], dict({v: "red" for v in SENSITIVE_VALUES if v != "None"}, **{"None": "default"}), database)

    def test_the_headings_the_template_and_the_cockpits_carry_their_color(self):
        for name in PACKS:
            template = resolved_with_structure(name)["hub_template"]
            with self.subTest(name):
                self.assertEqual(template["compiled_truth"]["heading"], "Compiled truth")  # matching stays on the plain words
                self.assertEqual(template["compiled_truth"]["color"], "blue_bg")
                self.assertEqual(template["related"]["color"], "gray_bg")
                self.assertEqual([v["color"] for v in template["views"]], ["gray_bg"] * 4)
                self.assertTrue(template["divider_before_views"])
                cockpits = {c["name"]: c for c in resolved_with_structure(name)["cockpits"]}
                governance = cockpits["Brain governance cockpit"]["views"]
                self.assertEqual({v["name"]: v["color"] for v in governance}, {v["name"]: "gray_bg" if v["name"] == "Superseded facts" else "yellow_bg" for v in governance})
                operational = cockpits["Operational cockpit"]["views"] if name == "company" else cockpits["Home"]["views"]
                self.assertEqual({v["color"] for v in operational}, {"gray_bg"})

    def test_the_manual_pages_and_the_move_page_carry_an_icon(self):
        for name in PACKS:
            wikis = {w["name"]: w for w in resolved_with_structure(name)["wikis"]}
            with self.subTest(name):
                self.assertEqual({p["title"]: p.get("icon") for p in wikis["Brain manual"]["pages"]}, self.MANUAL_ICONS)
        move = next(p for p in {w["name"]: w for w in resolved_with_structure("company")["wikis"]}["Main wiki"]["pages"] if p["title"] == "To move to a repository")
        self.assertEqual(move["icon"], "📤")

    def test_the_new_icons_are_one_code_point_and_taken_by_nothing_else(self):
        """The packs write an icon as one code point so that what Notion echoes compares equal (``checks._one_emoji``); 🗺 and 🛡 are
        written without their variation selector, which Notion may add back."""
        taken = {}
        for name in PACKS:
            pack = resolved_with_structure(name)
            for target in checks.icon_targets(pack):
                taken.setdefault(name, set()).add(checks.icon_key(target["icon"]))
            for wiki in pack["wikis"]:
                if wiki.get("icon"):
                    taken[name].add(checks.icon_key(wiki["icon"]))
            for icon in list(self.MANUAL_ICONS.values()) + ["📤"]:
                with self.subTest("%s %s" % (name, icon)):
                    self.assertTrue(checks._one_emoji(icon))
                    self.assertNotIn(checks.icon_key(icon), taken[name])
            cockpit_icons = [c["icon"] for c in pack["cockpits"] if c.get("icon")]
            self.assertEqual(len(set(cockpit_icons + list(self.MANUAL_ICONS.values()))), len(cockpit_icons) + 4)


class TestPacks304(unittest.TestCase):
    """Packs 3.0.4, aligned with GBrain base by base. Facts & Beliefs gains Holder organization, Confidence, Resolved on
    and Outcome; Sources gains Processed and a « To process » view that leaves the import's rows out; every base and wiki carries a
    GBrain mapping block; Access is GBrain's readable_by and Level its visibility; subtype is marked ours where GBrain declares none;
    the engine's frontmatter edge map and the company-brain link types are cited; an open row never points to the register."""

    def test_the_new_facts_properties(self):
        for name in PACKS:
            props = resolved(name)["databases"]["Facts & Beliefs"]["properties"]
            with self.subTest(name):
                holder = props["Holder organization"]
                self.assertEqual((holder["type"], holder["to"], holder["meaning"], holder.get("inverse")), ("relation", "Organizations", "attributed_to", None))
                confidence = props["Confidence"]
                self.assertEqual((confidence["type"], confidence["number"]), ("number", {"min": 0, "max": 1}))  # GBrain's confidence: no grid
                self.assertEqual(props["Resolved on"]["type"], "date")
                self.assertEqual(props["Outcome"]["values"], ["Correct", "Incorrect", "Partial", "Unresolvable"])
                for prop in ("Holder organization", "Confidence", "Resolved on", "Outcome"):
                    self.assertEqual(props[prop].get("since"), "3.0.4")
                    self.assertFalse(props[prop].get("required"), prop)
                mapping = resolved_with_structure(name)["databases"]["Facts & Beliefs"]["gbrain"]
                self.assertEqual((mapping["also"]["who"], mapping["fields"]["resolved"], mapping["fields"]["quality"]),
                                 ("Holder organization", "Resolved on", "Outcome"))
                for gone in ("confidence", "resolved", "quality"):
                    self.assertNotIn(gone, mapping["left_out"])
                self.assertIn("brain's own position", mapping["facts_kinds"]["brain"])

    def test_sources_processed_and_its_view(self):
        for name in PACKS:
            db = resolved(name)["databases"]["Sources"]
            with self.subTest(name):
                self.assertEqual(db["properties"]["Processed"]["type"], "checkbox")
                view = next(v for v in db["views"] if v["name"] == "To process")
                self.assertEqual(view["dsl"], 'FILTER "Processed" = FALSE AND "Written by" != "Import"')  # no date literal: the import's rows are the old ones

    def test_every_base_and_wiki_has_its_gbrain_block(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                for db_name, db in pack["databases"].items():
                    if db_name in ("Content", "Brand Kit"):
                        continue  # the content module's bases: outside the audit
                    self.assertTrue(db.get("gbrain"), db_name)
                for wiki in pack["wikis"]:
                    if wiki.get("fate") != "not created":
                        self.assertTrue(wiki.get("gbrain"), wiki["name"])
        self.assertIn("page-privacy.md?plain=1#L3-L12", resolved_with_structure("company")["databases"]["Confidential register"]["gbrain"]["reference"])

    def test_access_is_readable_by_and_level_is_visibility(self):
        pack = resolved_with_structure("company")
        for db_name, db in pack["databases"].items():
            mapping = db.get("gbrain") or {}
            fields = mapping.get("fields") or {}
            with self.subTest(db_name):
                self.assertNotEqual(fields.get("visibility"), "Access")
                if "Access" in db["properties"] and fields:
                    self.assertEqual(fields.get("readable_by"), "Access")
                if fields.get("visibility"):
                    self.assertEqual(fields["visibility"], "Level")
        for hub in HUBS["company"]:
            self.assertIn("readable_by", pack["databases"][hub]["gbrain"]["left_out"]["visibility"])

    def test_subtype_is_marked_ours_where_gbrain_declares_none(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            for hub in HUBS[name]:
                with self.subTest("%s.%s" % (name, hub)):
                    self.assertNotIn("subtype", pack["databases"][hub]["gbrain"]["fields"])
        self.assertEqual(resolved_with_structure("company")["databases"]["People"]["gbrain"]["fields"]["relationship"], "Relationship")
        self.assertEqual(resolved_with_structure("company")["databases"]["Organizations"]["gbrain"]["fields"]["owner"], "Account owner")

    def test_the_edge_map_and_the_company_brain_link_types(self):
        for name in PACKS:
            pack = resolved_with_structure(name)
            with self.subTest(name):
                edges = pack["gbrain"]["edge_map"]
                self.assertIn("src/core/link-extraction.ts?plain=1#L1645-L1665", edges["reference"])
                for key in ("company", "companies", "founded", "key_people", "investors", "lead", "partner", "attendees", "sources", "source", "related", "see_also"):
                    self.assertTrue(edges.get(key), key)
                self.assertIn("memory-trust.md?plain=1#L14-L21", pack["gbrain"]["left_out"]["trust_tier"])
        company = resolved_with_structure("company")
        links = {l["name"]: l for l in company["gbrain"]["company_brain"]["link_types"]}
        self.assertEqual(sorted(links), ["champion", "competes_with", "decided_in", "owned_by"])
        self.assertEqual(links["decided_in"]["placed"], ["Decisions.Evidence meeting"])
        self.assertEqual(company["databases"]["Decisions"]["properties"]["Evidence meeting"]["meaning"], "decided_in")
        self.assertEqual(company["databases"]["Timeline / Evidence"]["properties"]["Evidence meeting"]["meaning"], "sourced_from")
        self.assertTrue(links["owned_by"]["how"] and links["competes_with"]["how"])
        self.assertIn("decided_in", workspace.link_verbs(company))
        self.assertEqual(workspace.v3_problems(company), [])

    def test_no_open_row_is_given_a_link_to_the_register(self):
        """The confidential relations hold what the import restored; a session never writes them (the guard refuses it)."""
        company = resolved("company")["databases"]
        for database in (ARCHIVE, "Decisions"):
            for prop in TestPacks303.CONFIDENTIAL:
                with self.subTest((database, prop)):
                    spec = company[database]["properties"][prop]
                    self.assertEqual(spec["filled_by"], ["import"])
                    self.assertIn("register's side", spec["note"])
        self.assertEqual(company["Confidential register"]["zone"], "confidential")

    def test_a_mapping_s_fields_are_gbrain_s_keys(self):
        """What a ``gbrain`` block lists under ``fields`` is a key GBrain declares (page-anatomy's frontmatter, page-privacy's readable_by,
        enrich's relationship, the fence columns, company-brain's owner, supersedes and decided_in, meeting-ingestion's facts_backstop and
        the engine's attendees); a property that is ours goes under another key, so no mapping labels ours as GBrain's."""
        gbrain = set(PACKS["company"]["gbrain"]["frontmatter"]) | {
            "readable_by", "relationship", "owner", "supersedes", "decided_in", "attendees", "facts_backstop",
            "claim", "kind", "weight", "who", "confidence", "since", "valid_from", "valid_until", "source", "context", "attributed_to",
            "resolved", "quality"}
        for name in PACKS:
            for db_name, db in resolved_with_structure(name)["databases"].items():
                with self.subTest("%s.%s" % (name, db_name)):
                    self.assertEqual(set(((db.get("gbrain") or {}).get("fields") or {})) - gbrain, set())

    def test_the_edge_map_has_every_key_of_the_engine(self):
        """FRONTMATTER_LINK_MAP at 555ccfb (src/core/link-extraction.ts L1645-L1665), read raw on 17-12-2026: twelve keys."""
        engine = {"company", "companies", "founded", "key_people", "partner", "investors", "lead", "attendees", "sources", "source", "related", "see_also"}
        for name in PACKS:
            with self.subTest(name):
                self.assertEqual(set(resolved_with_structure(name)["gbrain"]["edge_map"]) - {"reference"}, engine)
        self.assertEqual(resolved_with_structure("personal")["databases"]["Decisions"]["properties"]["Evidence meeting"]["meaning"], "decided_in")

    def test_no_internal_label_in_a_rule_the_guard_quotes(self):
        for name in PACKS:
            for db in resolved(name)["databases"].values():
                for rule in db["rules"]:
                    for key in ("why", "confirm"):
                        with self.subTest((name, db["name"], key)):
                            self.assertNotIn("(2.0)", rule.get(key) or "")
