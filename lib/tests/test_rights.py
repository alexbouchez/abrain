"""Tests of lib/rights.py: what an agent writes alone, chosen by a person, and who may change it.

The matrix is judged by ``rights.findings`` on rows and places given by hand; the wiring (the guard, the observer, the
confirmed row, the stamp) through the hook scripts, as Claude Code runs them. Every name and id is invented. Standard library only:

    python3 -m unittest discover -s lib/tests
"""

import json
import unittest

from fixtures import (  # noqa: F401  (fixtures puts lib/ on the path)
    AGENT_DISABLED, AGENT_OK, COMPANY, COMPANY_GROUP, ORG, OWNER, PACKS, PERSON, PERSONAL, PROJECT, PROJECT_2, REGISTRY_ROW, bindings,
    checks, company_binding, new_id, personal_binding,
)
import rights  # noqa: E402
import session  # noqa: E402
import workspace  # noqa: E402
from test_hooks import HookCase, as_mcp_content, fetch_envelope, page_envelope

NORM = checks.normalize_id
DAY = "2026-12-24T10:40:12Z"
MINE = {"alone": "projects", "pages": {NORM(PROJECT): "Booking", NORM(ORG): "Tidewater"}, "fields": [], "chosen": DAY}
NOTHING = {"alone": "nothing", "pages": {}, "fields": [], "chosen": DAY}
SALES = {"alone": "field", "pages": {}, "fields": ["Sales"], "chosen": DAY}
DEAL, PAGE, UNDER, THING = new_id("d3a1"), new_id("aa10"), new_id("aa11"), new_id("aa12")


def url(ident):
    return "https://app.notion.com/p/%s" % ident.replace("-", "")


def with_rights(held, **more):
    row = {"enabled": True, "may_write": ["Memory", "Tasks"], "highest_level": "internal", "page_id": NORM(REGISTRY_ROW)}
    if held:
        row["rights"] = held
    return company_binding(agents={AGENT_OK: dict(row, **more)})


class RightsCase(unittest.TestCase):
    """One call judged for the agent of a repository of the company workspace."""

    def judge(self, tool, tool_input, held=MINE, rows=None, places=None, agent=None, all_bindings=None, connection=COMPANY, **context):
        rows = {NORM(k): dict({"complete": True}, **v) for k, v in (rows or {}).items()}
        places = {NORM(k) or k: dict({"above": [], "links": None}, **v) for k, v in (places or {}).items()}
        agent = agent or {"agent_id": AGENT_OK, "connection": COMPANY}
        found = rights.findings("notion-" + tool, tool_input, all_bindings or bindings(company=with_rights(held)), connection, PACKS, agent,
                                dict({"agent_id": agent.get("agent_id"), "row": rows.get, "place": places.get, "markers": []}, **context))
        self.last = found[0].reason if found else ""
        return found[0].outcome if found else "allow"

    def new(self, database, properties, connection=COMPANY, **more):
        ds = bindings()[connection]["databases"][database]["data_source_id"]
        return self.judge("create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": properties}]}, connection=connection, **more)

    def change(self, database, state, write, complete=True, extra=None, **more):
        return self.judge("update-page", {"page_id": THING, "command": "update_properties", "properties": write},
                          rows={THING: dict({"database": database, "properties": state, "complete": complete}, **(extra or {}))}, **more)


class TestTheRowsItWritesAlone(RightsCase):
    def test_the_memory_of_its_pages(self):
        self.assertEqual(self.new("Decisions", {"Title": "x", "Projects": [url(PROJECT)]}), "allow")
        self.assertEqual(self.new("Facts & Beliefs", {"Statement": "x", "Organizations": [ORG], "People": [PERSON]}), "allow")
        self.assertEqual(self.new("Tasks", {"Name": "Send the quote", "Projects": [PROJECT_2]}), "ask")
        self.assertIn("outside what this agent writes alone (the memory of Booking, Tidewater)", self.last)
        self.assertIn("create « Send the quote » in Tasks", self.last)
        self.assertEqual(self.new("Facts & Beliefs", {"Statement": "x", "People": [PERSON]}), "ask")  # about nothing of its own

    def test_an_event_of_two_projects_gives_its_row_and_nothing_of_the_others_page(self):
        both = [PROJECT, PROJECT_2]
        for evidence in ("Timeline / Evidence", "Meetings", "Sources"):
            self.assertEqual(self.new(evidence, {"Title": "x", "Projects": both}), "allow", evidence)
            self.assertEqual(self.new(evidence, {"Title": "x", "Projects": [PROJECT_2]}), "ask", evidence)
        for other in ("Decisions", "Facts & Beliefs", "Tasks", "Content"):
            self.assertEqual(self.new(other, {"Projects": both}), "ask", other)
            self.assertEqual(self.new(other, {"Projects": [PROJECT], "Deals": [DEAL]}), "ask", other)
        theirs = {PROJECT_2: {"database": "Projects", "properties": {"Name": "Marlow shop"}}}
        self.assertEqual(self.judge("update-page", {"page_id": PROJECT_2, "command": "update_content", "content_updates": [
            {"old_str": "a", "new_str": "b"}]}, rows=theirs), "ask")
        self.assertIn("« Marlow shop » (Projects)", self.last)

    def test_a_row_is_judged_as_it_was_and_as_it_becomes(self):
        self.assertEqual(self.change("Tasks", {"Projects": [PROJECT]}, {"Status": "Done"}), "allow")
        self.assertEqual(self.change("Tasks", {"Projects": [PROJECT_2]}, {"Projects": [PROJECT]}), "ask")   # never taken over
        self.assertEqual(self.change("Tasks", {"Projects": [PROJECT]}, {"Projects": [PROJECT_2]}), "ask")   # nor given away
        self.assertEqual(self.change("Tasks", {"Name": "x"}, {"Status": "Done"}, complete=False), "deny")   # read in part: not guessed
        self.assertIn("fetch it with notion-fetch", self.last)
        self.assertEqual(self.change("Tasks", {"Projects": [PROJECT]}, {"Status": "Done"}, complete=False, extra={"created": True}), "allow")

    def test_a_page_never_read_is_refused_not_asked(self):
        self.assertEqual(self.judge("update-page", {"page_id": THING, "command": "update_content", "content_updates": []}), "deny")
        self.assertEqual(self.judge("create-comment", {"page_id": THING, "markdown": "x"}), "deny")

    def test_people_a_new_one_alone_an_existing_one_asked(self):
        self.assertEqual(self.new("People", {"Name": "Ana Reyes", "Works at": [ORG]}), "allow")
        self.assertEqual(self.new("People", {"Name": "Ana Reyes", "Projects": [PROJECT_2]}), "ask")
        self.assertEqual(self.change("People", {"Name": "Ana Reyes"}, {"Status": "Active"}), "ask")
        self.assertEqual(self.change("People", {"Name": "Ana Reyes"}, {"Status": "Active"}, complete=False, extra={"created": True}), "allow")

    def test_entity_pages(self):
        for database in ("Projects", "Organizations", "Deals", "Concepts"):
            self.assertEqual(self.new(database, {"Name": "x"}), "ask", database)
        own = {PROJECT: {"database": "Projects", "properties": {"Name": "Booking", "Parent": []}}}

        def write(**properties):
            return self.judge("update-page", {"page_id": PROJECT, "command": "update_properties", "properties": properties}, rows=own)
        self.assertEqual(write(Status="Active"), "allow")
        self.assertEqual(write(Client=[ORG]), "allow")
        self.assertEqual(write(Parent=[PROJECT_2]), "ask")  # the link shows on the other project's page
        self.assertEqual(write(Tasks=[THING]), "ask")       # and would make another's task its own

    def test_agent_memory(self):
        lesson = {"Observation": "x", "Agent": [url(REGISTRY_ROW)]}
        self.assertEqual(self.new("Agent Memory", lesson), "allow")
        self.assertEqual(self.new("Agent Memory", dict(lesson, Project=[PROJECT_2])), "ask")
        self.assertEqual(self.new("Agent Memory", dict(lesson, Agent=[new_id("ab99")])), "ask")

    def test_what_is_nobodys_is_asked(self):
        self.assertEqual(self.new("Brand Kit", {"Name": "Logo"}), "ask")
        self.assertEqual(self.change("Inbox", {"Title": "x"}, {"State": "Digested"}), "ask")

    def test_the_persons_own_memory(self):
        note = {"parent": "memory", "pages": [{"properties": {"title": "x"}}]}
        self.assertEqual(self.judge("create-pages", note), "allow")
        self.assertEqual(self.judge("create-pages", note, held=NOTHING), "ask")


class TestTheOtherTwoChoices(RightsCase):
    def test_nothing_alone_asks_for_every_write(self):
        self.assertEqual(self.new("Decisions", {"Title": "Invoices go out on the 1st", "Projects": [PROJECT]}, held=NOTHING), "ask")
        self.assertIn("this agent writes nothing alone: create « Invoices go out on the 1st » in Decisions", self.last)
        for tool in sorted(checks.GUARDED_TOOLS | checks.RIGHTS_TOOLS):
            self.assertEqual(self.judge(tool[len("notion-"):], {}, held=NOTHING), "ask", tool)
        for tool in ("notion-create-attachment", "notion-create-file-upload", "notion-update-page-favorites", "notion-stop-session"):
            self.assertNotIn(tool, checks.GUARDED_TOOLS | checks.RIGHTS_TOOLS)

    def test_a_whole_field(self):
        self.assertEqual(self.new("Deals", {"Name": "Audit", "Organization": [ORG]}, held=SALES), "allow")
        self.assertEqual(self.change("Organizations", {"Name": "Tidewater"}, {"Status": "Active"}, held=SALES), "allow")
        self.assertEqual(self.new("Facts & Beliefs", {"Deals": [DEAL], "Organizations": [ORG]}, held=SALES), "allow")
        self.assertEqual(self.new("Facts & Beliefs", {"Deals": [DEAL], "Projects": [PROJECT]}, held=SALES), "ask")
        self.assertIn("every deal and every organization", self.last)
        content = dict(SALES, fields=["Content"])
        self.assertEqual(self.new("Brand Kit", {"Name": "Logo"}, held=content), "allow")
        self.assertEqual(self.new("Content", {"Title": "x", "Projects": [PROJECT_2]}, held=content), "allow")

    def test_the_fields_name_databases_of_their_pack(self):
        for name, pack in PACKS.items():
            full = checks.resolve_pack(pack, [m for m, s in pack["modules"].items() if s.get("offered", True) is not False], PACKS)
            self.assertEqual({f["name"]: f["databases"] for f in pack["fields"]}, {n: f["databases"] for n, f in full["fields"].items()}, name)
        core = checks.resolve_pack(PACKS["company"], ["wiki"], PACKS)
        self.assertEqual(sorted(core["fields"]), ["Projects"])  # a field of a module that is off is not offered

    def test_the_wikis_relations_are_the_packs(self):
        named = {}
        for name, pack in PACKS.items():
            full = workspace.resolved_pack(name, workspace.default_modules(name, PACKS), PACKS)
            for wiki in full["wikis"]:
                named.update({p: s["to"] for p, s in wiki["properties"].items() if s.get("type") == "relation"
                              and full["databases"][s["to"]]["kind"] == "entity"})
        self.assertEqual(named, rights.WIKI_LINKS)


class TestPagesThatAreNoRow(RightsCase):
    WIKI = {"pack_row": False, "wiki": True, "properties": {"title": "How to deploy"}}

    def edit(self, places, row=None, text="b", old="a"):
        return self.judge("update-page", {"page_id": PAGE, "command": "update_content", "content_updates": [{"old_str": old, "new_str": text}]},
                          rows={PAGE: row or self.WIKI}, places=places)

    def test_a_wiki_page_by_its_links_or_by_what_is_above_it(self):
        self.assertEqual(self.edit({PAGE: {"links": {"Projects": [NORM(PROJECT)]}}}), "allow")
        self.assertEqual(self.edit({PAGE: {"links": {"Projects": [NORM(PROJECT_2)]}}}), "ask")
        self.assertEqual(self.edit({PAGE: {"links": {"Projects": [NORM(PROJECT), NORM(PROJECT_2)]}}}), "ask")
        self.assertEqual(self.edit({PAGE: {"above": [NORM(UNDER)], "links": {}}, UNDER: {"above": [NORM(PROJECT)]}}), "allow")
        self.assertEqual(self.edit({PAGE: {"above": [NORM(UNDER)], "links": {}}, UNDER: {"above": [NORM(PAGE)]}}), "ask")  # no loop

    def test_properties_a_fetch_does_not_show_are_read_once_by_a_query(self):
        self.assertEqual(self.edit({PAGE: {}}), "deny")
        self.assertIn("mode rows", self.last)
        self.assertEqual(self.edit({PAGE: {}, "queried": {}}), "ask")

    def test_a_new_page(self):
        def under(parent, places=None, **properties):
            return self.judge("create-pages", {"parent": {"page_id": parent}, "pages": [{"properties": dict({"title": "x"}, **properties)}]}, places=places)
        self.assertEqual(under(PROJECT), "allow")
        self.assertEqual(under(UNDER, {UNDER: {"links": {}}}), "ask")
        self.assertEqual(under(UNDER, {UNDER: {"links": {}}}, Project=[url(PROJECT)]), "allow")
        self.assertEqual(under(PROJECT, Project=[url(PROJECT_2)]), "ask")

    def test_a_page_tag_in_the_text_moves_that_page(self):
        mine = {PAGE: {"links": {"Projects": [NORM(PROJECT)]}}, THING: {"links": {}}}
        self.assertEqual(self.edit(mine, text='<page url="%s">Theirs</page>' % url(THING)), "ask")
        kept = '<page url="%s">Theirs</page>' % url(THING)
        self.assertEqual(self.edit(mine, old=kept, text=kept + " more"), "allow")


class TestEveryOtherWayOfWriting(RightsCase):
    PLACES = {PAGE: {"links": {"Projects": [NORM(PROJECT)]}}, THING: {"links": {}}}

    def test_each_is_judged_on_the_page_it_names(self):
        bare = "ddddeeee-0000-4000-8000-000000000001"
        calls = {
            "create-comment": lambda p: {"page_id": p, "markdown": "x"},
            "set-discussion-resolved": lambda p: {"discussion_id": "discussion://%s/%s/%s" % (p, bare, bare), "resolved": True},
            "resolve-suggested-edit": lambda p: {"suggested_edit_url": "discussion://%s/%s/%s" % (p, bare, bare), "action": "reject"},
            "create-suggested-edit": lambda p: {"page_id": p, "old_text": "a", "new_text": "b"},
            "create-folder": lambda p: {"parent": {"page_id": p}, "title": "Files"},
            "create-meeting-note": lambda p: {"parent": {"type": "page", "url": url(p)}},
            "link-meeting-note-to-calendar-event": lambda p: {"meetingNote": url(p)},
            "move-pages": lambda p: {"page_or_database_ids": [p], "new_parent": {"page_id": PAGE}},
            "duplicate-page": lambda p: {"page_id": p},
            "delete-pages": lambda p: {"page_ids": [PAGE, p]},
            "restore-pages": lambda p: {"page_ids": [p]},
            "restore-version": lambda p: {"page": p},
            "upload-skill": lambda p: {"page_id": p},
            "convert-page-to-skill": lambda p: {"page_url": url(p)},
        }
        for tool, made in calls.items():
            with self.subTest(tool):
                self.assertEqual(self.judge(tool, made(PAGE), places=self.PLACES), "allow")
                self.assertEqual(self.judge(tool, made(THING), places=self.PLACES), "ask")
        self.assertEqual(self.judge("move-pages", {"page_or_database_ids": [PAGE], "new_parent": {"page_id": THING}}, places=self.PLACES), "ask")

    def test_those_that_name_no_page_are_asked(self):
        for tool, tool_input in (("update-comment", {"comment_id": "x"}), ("delete-comment", {"comment_id": "x"}), ("update-folder", {"folder_id": PAGE}),
                                 ("create-folder", {"parent": {"folder_id": PAGE}}), ("spawn-session", {"agent_url": "agent://x/y"}),
                                 ("calendar-create-events", {}), ("create-view", {}), ("create-database", {"parent": {"page_id": PROJECT}}),
                                 ("update-data-source", {}), ("delete-databases", {}), ("set-discussion-resolved", {"discussion_id": PAGE}),
                                 ("move-pages", {"page_or_database_ids": [PAGE], "new_parent": {"type": "workspace"}})):
            with self.subTest(tool):
                self.assertEqual(self.judge(tool, tool_input, places=self.PLACES), "ask")


class TestAnAgentNobodyChoseFor(RightsCase):
    def test_it_writes_as_before(self):
        self.assertEqual(self.new("Decisions", {"Projects": [PROJECT_2]}, held=None), "allow")
        self.assertEqual(self.judge("create-comment", {"page_id": THING}, held=None), "allow")
        self.assertEqual(self.new("Decisions", {"Projects": [PROJECT_2]}, agent={"agent_id": None}), "allow")  # no agent: its person's

    def test_its_links_give_no_right(self):
        """The entities the row links stay context: the binding keeps them beside the rights, which alone are read."""
        tied = bindings(company=with_rights(MINE, entities={"Projects": [NORM(PROJECT_2)]}))
        self.assertEqual(self.new("Decisions", {"Projects": [PROJECT_2]}, all_bindings=tied), "ask")
        row = {"Agent id": AGENT_OK, "Enabled": "__YES__", "Projects": json.dumps([url(PROJECT)])}
        self.assertNotIn("rights", workspace.agents_from_rows([(REGISTRY_ROW, row)], ["Projects"])[AGENT_OK])

    def test_a_disabled_agent_with_rights_comments_nowhere(self):
        self.assertEqual(self.judge("create-comment", {"page_id": PROJECT}, all_bindings=bindings(company=with_rights(MINE, enabled=False))), "deny")


class TestTheTwoProperties(unittest.TestCase):
    def test_written_and_read_back(self):
        for held in (MINE, NOTHING, dict(SALES, pages={NORM(PROJECT): "Booking"})):
            props = rights.properties(held)
            self.assertEqual(rights.parse(props), held)
        self.assertEqual(rights.properties(MINE)["Rights over"], "Booking (%s); Tidewater (%s) · chosen %s" % (NORM(PROJECT), NORM(ORG), DAY))
        odd = dict(MINE, pages={NORM(PROJECT): "Shop; phase 2 (north) · new"})
        self.assertEqual(list(rights.parse(rights.properties(odd))["pages"]), [NORM(PROJECT)])

    def test_edited_by_hand_in_notion(self):
        self.assertIsNone(rights.parse({"Rights over": "Field: Sales"}))  # nobody chose
        self.assertEqual(rights.parse({"Writes alone": "Everything", "Rights over": "x"})["alone"], "nothing")
        linked = rights.parse({"Writes alone": "Its projects", "Rights over": "[Booking](%s); Field: Sales" % url(PROJECT)})
        self.assertEqual((list(linked["pages"]), linked["fields"], linked["chosen"]), ([NORM(PROJECT)], [], ""))

    def test_connect_keeps_them(self):
        row = dict(rights.properties(MINE), **{"Agent id": AGENT_OK, "Enabled": "__YES__"})
        self.assertEqual(workspace.agents_from_rows([(REGISTRY_ROW, row)])[AGENT_OK]["rights"], MINE)
        unknown = with_rights(dict(SALES, fields=["Gardens"]))
        self.assertTrue(any("the field Gardens" in p for p in workspace.binding_problems(unknown, PACKS)))


class TestWhoseRightsHold(RightsCase):
    def of(self, company=None, personal=None, connection=COMPANY, **agent):
        held = {COMPANY: {"agents": {AGENT_OK: company} if company is not None else {}}, PERSONAL: {"agents": {AGENT_OK: personal} if personal is not None else {}}}
        return rights.of(held, connection, dict({"agent_id": AGENT_OK, "connection": COMPANY}, **agent))

    def test_the_repositorys_stamp_tells_an_older_copy(self):
        self.assertEqual(self.of({"rights": MINE}, rights=DAY), MINE)
        for company in ({}, None, {"rights": dict(MINE, chosen="2026-12-01T00:00:00Z")}):
            self.assertIn("/abrain:connect", self.of(company, rights=DAY)["stale"])
        self.assertEqual(self.of({"rights": MINE}, rights="2026-12-01T00:00:00Z"), MINE)  # this machine knows better
        self.assertIsNone(self.of({}, rights=DAY, mismatch="abr-0000ffff"))               # a fork's copied lines say nothing of it
        self.assertEqual(self.new("Decisions", {"Projects": [PROJECT]}, held=None, agent={"agent_id": AGENT_OK, "connection": COMPANY, "rights": DAY}), "deny")

    def test_in_the_other_workspace_nothing_is_alone(self):
        self.assertEqual(self.of({"rights": MINE}, connection=PERSONAL)["alone"], "nothing")
        self.assertIsNone(self.of({}, connection=PERSONAL))
        self.assertIsNone(self.of({"rights": MINE}, {}, connection=PERSONAL))  # registered there, where nobody chose
        self.assertEqual(self.new("Dossiers", {"Name": "x"}, connection=PERSONAL, all_bindings=bindings(with_rights(MINE), personal_binding(agents={}))), "ask")
        self.assertIn("which is not its own", self.last)


class TestTheRegistryIsAPersons(RightsCase):
    """Whoever writes: a folder with no agent, an agent of before this version, one with rights."""

    ROW = {"Name": "booking-site", "Agent id": AGENT_OK, "Enabled": "__YES__", "Writes alone": "Nothing"}

    def every(self, tool, tool_input, rows=None):
        found = {self.judge(tool, tool_input, rows=rows, held=held, agent=agent)
                 for held, agent in ((None, {"agent_id": None}), (None, None), (MINE, None))}
        self.assertEqual(len(found), 1, found)
        return found.pop()

    def test_no_session_widens_an_agent_by_itself(self):
        rows = {REGISTRY_ROW: {"database": "Agents registry", "properties": self.ROW}}
        for write in ({"Writes alone": "A whole field"}, {"Rights over": "Field: Sales"}, {"Enabled": "__YES__"}, {"May write": ["Projects"]},
                      {"Highest level": "internal"}, {"Agent id": "abr-0000eeee"}):
            with self.subTest(write):
                call = {"page_id": REGISTRY_ROW, "command": "update_properties", "properties": write}
                self.assertEqual(self.every("update-page", call, rows), "ask")
                self.assertIn("only a person decides", self.last)
                self.assertEqual(self.every("update-page", call), "ask")  # a row not read is no way round
        ds = bindings()[COMPANY]["databases"]["Agents registry"]["data_source_id"]
        self.assertEqual(self.every("create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": self.ROW}]}), "ask")
        for tool, call in (("delete-pages", {"page_ids": [REGISTRY_ROW]}), ("duplicate-page", {"page_id": REGISTRY_ROW}),
                           ("restore-version", {"page": REGISTRY_ROW}), ("restore-pages", {"page_ids": [REGISTRY_ROW]}),
                           ("move-pages", {"page_or_database_ids": [THING], "new_parent": {"data_source_id": ds}})):
            with self.subTest(tool):
                self.assertEqual(self.every(tool, call, rows), "ask")

    def test_its_links_stay_free_for_an_agent_without_rights(self):
        call = {"page_id": REGISTRY_ROW, "command": "update_properties", "properties": {"Projects": [PROJECT], "Agent id": AGENT_OK}}
        rows = {REGISTRY_ROW: {"database": "Agents registry", "properties": self.ROW}}
        self.assertEqual(self.judge("update-page", call, rows=rows, held=None), "allow")
        self.assertEqual(self.judge("update-page", call, rows=rows), "ask")

    def test_the_names_are_the_registrys_alone(self):
        for name, pack in PACKS.items():
            full = checks.resolve_pack(pack, None, PACKS)
            for prop in rights.GOVERNED:
                holding = [n for n, db in full["databases"].items() if prop in db["properties"]]
                self.assertIn(holding, ([rights.REGISTRY], []), (name, prop))


class TestThroughTheHooks(HookCase):
    """The guard, with what the observer recorded; the agent's lines stamped as setup writes them."""

    def setUp(self):
        super().setUp()
        (self.project / ".git").mkdir()
        (self.project / ".git" / "config").write_text('[remote "origin"]\n\turl = https://github.com/example-org/booking-site.git\n', encoding="utf-8")
        self.ident = session.agent_id_for("https://github.com/example-org/booking-site")
        self.own = new_id("ab50")
        self.lines(DAY)
        self.bind(MINE)

    def lines(self, chosen):
        text, _how = workspace.place_block("# Notes\n", workspace.abrain_block("company", self.ident, []), chosen)
        (self.project / "CLAUDE.md").write_text(text, encoding="utf-8")

    def bind(self, held):
        names = list(checks.resolve_pack(PACKS["company"], self.company["modules"], PACKS)["databases"])
        row = {"enabled": True, "may_write": names, "highest_level": "internal", "page_id": NORM(self.own)}
        self.write_binding(dict(self.company, agents={self.ident: dict(row, **({"rights": held} if held else {}))}))

    def row(self, project):
        return {"Title": "The client signed", "Action": "Fact", "Date": "2026-12-24", "Projects": [project], "Access": [OWNER], "Sensitive": "None",
                "Author": [OWNER], "Written by": "Agent", "Agent": [url(self.own)], "Source URL": "https://example.org/mail/1"}

    def create(self, project, **extra):
        ds = self.company["databases"]["Timeline / Evidence"]["data_source_id"]
        return self.guard(COMPANY, "notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": self.row(project)}]}, **extra)

    def test_alone_asked_and_asked_in_bypass_mode(self):
        self.assertEqual(self.create(PROJECT), ("allow", ""))
        outcome, reason = self.create(PROJECT_2)
        self.assertEqual(outcome, "ask")
        self.assertIn("outside what this agent writes alone", reason)
        outcome, reason = self.create(PROJECT_2, permission_mode="bypassPermissions")
        self.assertEqual(outcome, "deny")
        self.answer(reason.splitlines()[2], "Yes, write it")
        self.assertEqual(self.create(PROJECT_2, permission_mode="bypassPermissions"), ("allow", ""))

    def answer(self, question, answer):
        code, _out, err = self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {},
                                                       "tool_response": {"questions": [], "answers": {question: answer}}})
        self.assertEqual(code, 0, err)

    def test_a_mac_whose_copy_is_older_than_the_lines_writes_nothing(self):
        self.lines("2026-12-25T08:00:00Z")
        outcome, reason = self.create(PROJECT)
        self.assertEqual(outcome, "deny")
        self.assertIn("/abrain:connect", reason)
        self.bind(None)
        self.assertEqual(self.create(PROJECT)[0], "deny")
        self.lines(None)
        self.assertEqual(self.create(PROJECT_2), ("allow", ""))  # nobody chose: as before

    def test_the_place_of_a_page_is_kept_from_what_was_read(self):
        comment = lambda page: self.guard(COMPANY, "notion-create-comment", {"page_id": page, "markdown": "x"}, loaded=False)[0]  # noqa: E731
        child, plain = new_id("aa21"), new_id("aa22")
        self.assertEqual(comment(child), "deny")
        ds = self.company["databases"]["Projects"]["data_source_id"]
        text = fetch_envelope(PROJECT, ds, {"Name": "Booking"}, content='<page url="%s">Notes</page>' % url(child))
        self.post(COMPANY, "notion-fetch", {"id": PROJECT}, as_mcp_content(text))
        self.assertEqual(comment(child), "allow")
        self.post(COMPANY, "notion-fetch", {"id": plain}, as_mcp_content(page_envelope(plain, "Loose notes", "x")))
        self.assertEqual(comment(plain), "ask")
        made = new_id("aa23")
        self.post(COMPANY, "notion-create-pages", {"parent": {"page_id": child}, "pages": [{"properties": {"title": "Deeper"}}]},
                  as_mcp_content(json.dumps({"pages": [{"id": made}]})))
        self.assertEqual(comment(made), "allow")
        self.bind(None)
        self.lines(None)
        self.assertEqual(comment(new_id("aa24")), "allow")  # an agent nobody chose for comments as before

    def test_a_wikis_query_places_its_pages(self):
        page, theirs = new_id("aa31"), new_id("aa32")
        ds = self.company["pages"]["wiki"]["data_source_id"]
        rows = [{"url": url(p), "Page": "How to deploy", "Project": json.dumps([url(to)])} for p, to in ((page, PROJECT), (theirs, PROJECT_2))]
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + ds}},
                  as_mcp_content(json.dumps({"results": rows, "has_more": False})))
        for ident, outcome in ((page, "allow"), (theirs, "ask")):
            self.assertEqual(self.guard(COMPANY, "notion-create-comment", {"page_id": ident, "markdown": "x"})[0], outcome)

    def test_the_confirmed_row_alone_goes_through(self):
        props = dict({"Name": "booking-site", "Agent id": self.ident, "Kind": "Repository agent", "Person": ["user://" + OWNER],
                      "Workspaces": [COMPANY]}, **rights.properties(MINE))
        ds = self.company["databases"]["Agents registry"]["data_source_id"]
        row = {"url": url(self.own), "Agent id": self.ident, "Name": "booking-site", "Enabled": "__YES__"}
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + ds}},
                  as_mcp_content(json.dumps({"results": [row], "has_more": False})))
        call = self.update(COMPANY, self.own, props)
        self.assertNotEqual(self.guard(COMPANY, "notion-update-page", call)[0], "allow")
        rights.allow_row(self.session_id, COMPANY, "notion-update-page", self.own, props, self.env())
        self.assertEqual(self.guard(COMPANY, "notion-update-page", call), ("allow", ""))
        wider = self.update(COMPANY, self.own, dict(props, **{"Writes alone": "A whole field"}))
        self.assertNotEqual(self.guard(COMPANY, "notion-update-page", wider)[0], "allow")
        rights.row_done(self.session_id, self.env())
        self.assertNotEqual(self.guard(COMPANY, "notion-update-page", call)[0], "allow")


if __name__ == "__main__":
    unittest.main()
