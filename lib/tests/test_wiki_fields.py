"""Who wrote a page, for whom, when and how finished it is, in the wiki's properties (packs 3.0.12 company, 3.0.13 personal).

From these packs a page is written in a wiki, a draft too: a page under an entity's row holds no property. Every test of the guard
goes through the hooks, and ``test_codex`` runs them again as Codex does; ``test_wiki_mark`` holds a workspace built before.
"""

import json
import unittest

from fixtures import BEFORE_THE_FIELDS, COMPANY, COMPANY_WIKI_DS, OWNER, PACKS, PERSONAL, REGISTRY_ROW, checks, company_binding, new_id, personal_binding
import confirm  # noqa: E402
import notionread  # noqa: E402
import session  # noqa: E402
import test_hooks  # noqa: E402
import workspace  # noqa: E402
from test_wiki_mark import AGENT_LINE, DEEP, DEEPER_ENTITY, ENTITY, NESTED, TEXT, TOP, UNDER_ENTITY, WIKI_PAGE, WikiCase, collection, url

DELIVERY, PRIVATE = new_id("ac01"), new_id("ac02")
AUTHOR = [checks.person_value(OWNER)]
BY = {"Written by": "Agent", "Author": AUTHOR}


class FieldsCase(WikiCase):
    VERSION = PACKS["company"]["version"]

    def setUp(self):
        super().setUp()
        self.company["pages"]["wiki"]["title"] = "Main wiki"
        self.company["wikis"] = {"Delivery & Clients": {"page_id": new_id("ac03"), "data_source_id": DELIVERY, "title_property": "Page"},
                                 "Direction, HR & Legal": {"page_id": new_id("ac04"), "data_source_id": PRIVATE, "title_property": "Page"}}
        self.write_binding(self.company)

    def agent_row(self):
        """This folder is an agent whose registry row the binding names."""
        self.company["agents"] = {"abr-test": {"page_id": REGISTRY_ROW, "state": "Enabled"}}
        self.write_binding(self.company)

    def status(self, page, value, **more):
        """One update of a wiki page, and its record when it goes through."""
        sent = {"page_id": page, "command": "update_properties", "properties": dict({"Status": value}, **more)}
        verdict = self.guard(COMPANY, "notion-update-page", sent)
        if verdict[0] == "allow":
            self.post(COMPANY, "notion-update-page", sent, test_hooks.as_mcp_content(json.dumps({"page_id": page})))
        return verdict

    def listed(self, **row):
        """A rows query of the main wiki that returns one page."""
        page = row.pop("page")
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": collection(COMPANY_WIKI_DS), "limit": 100}},
                  test_hooks.as_mcp_content(json.dumps({"results": [dict(row, url=url(page))], "has_more": False})))


class TestAPlainPageUnderAnEntity(FieldsCase):
    def test_it_is_refused_and_the_wiki_named(self):
        self.show_entity()
        self.show(UNDER_ENTITY, title="Notes", path="Example / Data / Projects / Example shop")
        verdict = self.make({"page_id": ENTITY}, send=False)[0]
        self.refused(verdict, "a page under the Projects row holds no property", "a page is written in a wiki, a draft too", "Delivery & Clients (%s)" % collection(DELIVERY),
                     "under the root whose Project is this row", "Direction, HR & Legal (%s)" % collection(PRIVATE))
        self.refused(self.make({"page_id": ENTITY}, TEXT + "\n" + AGENT_LINE, send=False)[0], "a page is written in a wiki")
        self.refused(self.make({"page_id": UNDER_ENTITY}, send=False)[0], "a page that hangs from an entity's page", "Delivery & Clients", "Main wiki")  # an older page there takes none either

    def test_the_catch_all_row_takes_none_unread(self):
        catch = new_id("ac05")
        self.company["catch_all"] = {"database": "Projects", "page_id": catch, "row": "General"}
        self.write_binding(self.company)
        self.refused(self.make({"page_id": catch}, send=False)[0], "the catch-all row General", "whose Project is this row")

    def test_what_a_sensitive_row_holds_goes_to_the_private_wiki(self):
        self.fetch_entity(Sensitive="Health")
        reason = self.make({"page_id": ENTITY}, send=False)[0][1]
        self.assertIn("Create it in the wiki Direction, HR & Legal", reason)
        self.assertNotIn("Delivery & Clients", reason)

    def fetch_entity(self, **more):
        self.post(COMPANY, "notion-fetch", {"id": ENTITY}, test_hooks.as_mcp_content(test_hooks.fetch_envelope(
            ENTITY, self.company["databases"]["Projects"]["data_source_id"], dict({"Name": "Example shop"}, **more))))

    def test_a_workspace_whose_binding_names_no_such_wiki(self):
        self.company["wikis"] = {}
        self.write_binding(self.company)
        self.fetch_entity()
        self.refused(self.make({"page_id": ENTITY}, send=False)[0], "records no wiki for it (Delivery & Clients)", "/abrain:doctor")

    def test_in_a_personal_workspace_a_dossiers_page_goes_to_the_main_wiki(self):
        source, dossier = new_id("ac06"), new_id("ac07")
        self.write_binding(personal_binding(wikis={"Main wiki": {"page_id": new_id("ac08"), "data_source_id": source}}))
        self.post(PERSONAL, "notion-fetch", {"id": dossier}, test_hooks.as_mcp_content(test_hooks.fetch_envelope(
            dossier, self.personal["databases"]["Dossiers"]["data_source_id"], {"Name": "The garden"})))
        sent = {"parent": {"page_id": dossier}, "pages": [{"properties": {"title": "Beds"}, "content": TEXT}]}
        self.refused(self.guard(PERSONAL, "notion-create-pages", sent), "Main wiki (%s)" % collection(source), "whose Dossier is this row")

    def test_the_pages_already_there_stay_as_they_are(self):
        """An old page under an entity is edited where it is, and keeps the line that says who wrote it."""
        self.show_entity()
        self.show(UNDER_ENTITY, title="Notes", text=TEXT + "\n" + AGENT_LINE, path="Example / Data / Projects / Example shop")
        self.allowed(self.edit(UNDER_ENTITY))
        self.allowed(self.edit(UNDER_ENTITY, "replace_content", new_str=TEXT + "\n" + AGENT_LINE))
        self.refused(self.edit(UNDER_ENTITY, "replace_content", new_str=TEXT), "end it with the line")
        self.refused(self.edit(UNDER_ENTITY, old="contract.pdf\n" + AGENT_LINE, new="contract.pdf"), "Leave it as it is")

    def test_a_script_that_imports_and_a_template_are_not_held(self):
        call = {"parent": {"page_id": ENTITY}, "pages": [{"properties": {"title": "Notes"}, "content": TEXT + "\n" + AGENT_LINE}]}
        known = {"parent_page": {"database": "Projects", "properties": {}}, "parent_seen": True}
        judge = lambda sent, **more: checks.check_tool_call("mcp__%s__notion-create-pages" % COMPANY, sent, {COMPANY: self.company}, PACKS, dict(known, **more))  # noqa: E731
        self.assertEqual(judge(call).checks, {"plain-page"})
        self.assertEqual(judge(call, run="import").outcome, checks.ALLOW)
        self.assertEqual(judge(dict(call, pages=[dict(call["pages"][0], as_template=True)])).outcome, checks.ALLOW)

    def test_a_workspace_not_rebuilt_yet_takes_it_with_its_line(self):
        self.write_binding(dict(self.company, pack_version=BEFORE_THE_FIELDS["company"]))
        self.fetch_entity()
        self.allowed(self.make({"page_id": ENTITY}, TEXT + "\n" + AGENT_LINE, send=False)[0])
        self.refused(self.make({"page_id": ENTITY}, send=False)[0], "end it with the line")


class TestAPageOutsideEveryWiki(FieldsCase):
    """Under a page that is no wiki, no entity's row and no database, nothing holds a field: the page is made without the line."""

    def setUp(self):
        super().setUp()
        self.company["pages"]["wiki"] = {"page_id": WIKI_PAGE}  # the main wiki, a page a person has not turned into a wiki yet
        self.write_binding(self.company)

    def test_it_is_made_without_the_line(self):
        for parent in (WIKI_PAGE, self.company["pages"]["readme"]["page_id"]):
            self.refused(self.make({"page_id": parent}, TEXT + "\n" + AGENT_LINE)[0], "no page says who wrote it in its text any more")
            self.allowed(self.make({"page_id": parent})[0])
            self.allowed(self.edit(DEEP, "replace_content", new_str=TEXT))  # its own page
        self.allowed(self.make({"page_id": DEEP}, page=new_id("ac09"))[0])

    def test_its_rewrite_takes_no_line_either(self):
        self.make({"page_id": WIKI_PAGE})
        self.refused(self.edit(DEEP, "replace_content", new_str=TEXT + "\n" + AGENT_LINE), "in its text any more")

    def test_a_page_that_does_not_say_who_wrote_it_is_not_replaced_whole(self):
        """Another session's page there, or a person's: nobody can tell, so its sentences are changed one at a time."""
        self.allowed(self.make({"page_id": WIKI_PAGE}, page=TOP, send=True)[0])
        self.session_id += "-later"
        self.show(TOP, path="Main wiki", above=[("parent-page", url(WIKI_PAGE), "Main wiki")])
        self.allowed(self.edit(TOP))
        self.refused(self.edit(TOP, "replace_content", new_str=TEXT), "may be a person's")

    def test_a_persons_line_still_holds(self):
        self.show(TOP, text=TEXT + "\nWritten by: Person", path="Main wiki", above=[("parent-page", url(WIKI_PAGE), "Main wiki")])
        self.refused(self.edit(TOP), "notion-create-suggested-edit")


class TestWhatAPageSaysWhenItIsMade(FieldsCase):
    def setUp(self):
        super().setUp()
        self.show(NESTED)

    def test_by_the_wikis_data_source_the_create_says_it_all(self):
        parent = {"data_source_id": COMPANY_WIKI_DS}
        self.refused(self.make(parent)[0], '"Status": "Draft" (being written) or "To validate"', '"Written by": "Agent"', '"Author": ["%s"]' % AUTHOR[0])
        self.refused(self.make(parent, **{"Written by": "Agent", "Status": "Draft"})[0], '"Author"')
        self.refused(self.make(parent, Status="Draft", Author=["Nadia"], **{"Written by": "Agent"})[0], "Author does not take")
        for value in ("Active", "Archived", None):
            reason = self.make(parent, Status=value, **BY)[0][1]
            self.assertIn('"Status"', reason)
            self.assertNotIn('"Author"', reason)  # only what is missing
        self.refused(self.make(parent, Status="Draft", Author=AUTHOR, **{"Written by": "Person"})[0], "Person is a person's own mark")
        for value in ("Draft", "To validate"):
            verdict, note = self.make(parent, Status=value, **BY)
            self.allowed(verdict)
            self.assertEqual(note, "")

    def test_a_repository_with_a_registry_row_names_it(self):
        binding = dict(self.company, agents={"abr-test": {"page_id": REGISTRY_ROW, "state": "Enabled"}})
        def judge(**properties):  # noqa: E306
            sent = {"parent": {"data_source_id": COMPANY_WIKI_DS}, "pages": [{"properties": dict({"title": "Refunds", "Status": "Draft"}, **BY, **properties), "content": TEXT}]}
            return checks.check_tool_call("mcp__%s__notion-create-pages" % COMPANY, sent, {COMPANY: binding}, PACKS, {"agent_id": "abr-test"})
        self.assertIn('"Agent": ["https://app.notion.com/p/%s"]' % checks.normalize_id(REGISTRY_ROW), judge().reason)
        self.assertNotIn("wiki-fields", judge(Agent=[url(REGISTRY_ROW)]).checks)

    def stop(self):
        code, out, err = self.run_hook("reply.py", {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": "Done."})
        self.assertEqual(code, 0, err)
        return json.loads(out)["reason"] if out.strip() else None

    def test_a_page_under_a_page_is_told_what_it_lacks(self):
        verdict, note = self.make({"page_id": NESTED})
        self.allowed(verdict)
        for words in (url(DEEP), "update_properties", '"Status": "Draft"', '"Written by": "Agent"', '"Author": ["%s"]' % AUTHOR[0], "Confidence"):
            self.assertIn(words, note)
        self.assertNotIn('"Agent":', note)  # no registry row: nothing to name
        self.allowed(self.status(DEEP, "Draft", Confidence="Reported", **{"Written by": "Agent"}))
        held = self.stop()
        self.assertIn('"Author"', held)  # what is still missing, and that alone
        self.assertNotIn('"Status"', held)
        self.assertIsNone(self.stop())   # once per page

    def test_a_page_that_says_it_all_holds_nothing(self):
        self.make({"page_id": NESTED})
        self.allowed(self.status(DEEP, "To validate", **BY))
        self.assertIsNone(self.stop())

    def test_a_status_still_being_written_is_not_counted(self):
        self.make({"page_id": NESTED})
        sent = {"page_id": DEEP, "command": "update_properties", "properties": dict({"Status": "Draft"}, **BY), "allow_async": True}
        self.post(COMPANY, "notion-update-page", sent, test_hooks.as_mcp_content(json.dumps({"task_id": "t1", "status": "pending"})))
        self.assertIn('"Status"', self.stop())


class TestAPageBecomesActive(FieldsCase):
    def setUp(self):
        super().setUp()
        self.show(NESTED)

    def answer(self, question, option):
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {},
                                     "tool_response": {"answers": {question: option}}})

    def test_a_page_the_session_made_enters_first(self):
        self.make({"page_id": NESTED})
        self.refused(self.status(DEEP, "Active", **BY), "« Refunds »", url(DEEP), "enters as Draft (being written) or To validate")
        self.allowed(self.status(DEEP, "To validate", **BY))
        outcome, reason = self.status(DEEP, "Active")
        self.assertEqual(outcome, "ask")
        for words in ("« Refunds »", url(DEEP), "a person agreed"):
            self.assertIn(words, reason)

    def test_a_page_already_active_is_asked_nothing(self):
        self.assertEqual(self.status(NESTED, "Active")[0], "ask")  # not known to be
        self.listed(page=NESTED, Page="Invoicing", Status="Active", **{"Written by": "Agent"})
        self.allowed(self.status(NESTED, "Active"))
        self.allowed(self.edit(NESTED))  # a correction needs no yes, and leaves it Active
        self.listed(page=NESTED, Page="Invoicing", Status="To validate", **{"Written by": "Agent"})
        self.assertEqual(self.status(NESTED, "Active")[0], "ask")

    def test_the_other_values_ask_nothing(self):
        for value in ("Draft", "To validate", "Archived"):
            self.allowed(self.status(NESTED, value))

    def test_a_row_of_another_database_is_not_held(self):
        """Its Status is its own database's."""
        for known, outcome in (({"row_of": new_id("ac10")}, checks.ALLOW), ({}, checks.ASK)):
            verdict = checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, {
                "page_id": NESTED, "command": "update_properties", "properties": {"Status": "Active"}}, {COMPANY: self.company}, PACKS, {
                    "pages": {NESTED: dict({"pack_row": False, "properties": {}}, **known)}, "page_seen": True})
            self.assertEqual(verdict.outcome, outcome, verdict.reason)

    def waiting(self):
        for page in (DEEP, DEEPER_ENTITY):
            self.make({"page_id": NESTED}, page=page)
            self.allowed(self.status(page, "To validate", **BY))

    def test_one_yes_serves_every_page_it_names(self):
        self.waiting()
        question = "Ces pages passent-elles à Active ? « Refunds » %s ; « Refunds » %s" % (url(DEEP), url(DEEPER_ENTITY))
        self.answer(question, "No")
        self.assertEqual(self.status(DEEP, "Active")[0], "ask")
        self.answer(question, confirm.ACCEPT[1])
        self.assertEqual(self.status(DEEP, "Active", Confidence="Confirmed")[0], "ask")  # the Status alone was agreed to
        self.assertEqual(self.status(NESTED, "Active")[0], "ask")                        # a page the question did not name
        for page in (DEEP, DEEPER_ENTITY):
            self.allowed(self.status(page, "Active"))
        self.allowed(self.status(DEEP, "To validate"))
        self.assertEqual(self.status(DEEP, "Active")[0], "ask")                          # a yes serves once a page

    def test_a_yes_to_something_else_is_none(self):
        self.waiting()
        for question in ("Are these pages Active now? %s" % url(DEEP), "« Refunds » %s: do you agree?" % url(DEEP), "« Refunds » is Active?"):
            self.answer(question, confirm.ACCEPT[0])  # no title, no word Active, no link
            self.assertEqual(self.status(DEEP, "Active")[0], "ask", question)

    def test_where_no_question_shows_the_session_is_given_one(self):
        self.waiting()
        sent = {"page_id": DEEP, "command": "update_properties", "properties": {"Status": "Active"}}
        send = lambda: self.guard(COMPANY, "notion-update-page", sent, permission_mode="bypassPermissions")  # noqa: E731
        reason = send()[1]
        self.refused(send(), "AskUserQuestion", "« Refunds »", url(DEEP))
        question = next(line for line in reason.splitlines() if "[abrain " in line)
        self.answer(question, confirm.NO)
        self.refused(send())
        self.answer(question, confirm.YES)
        self.allowed(send())
        self.refused(send(), "AskUserQuestion")  # a yes serves once

    def test_the_grouped_yes_serves_where_no_question_shows_too(self):
        self.waiting()
        sent = {"page_id": DEEP, "command": "update_properties", "properties": {"Status": "Active"}}
        self.answer("Does « Refunds » %s become Active?" % url(DEEP), confirm.ACCEPT[0])
        self.allowed(self.guard(COMPANY, "notion-update-page", sent, permission_mode="bypassPermissions"))

    def test_the_query_that_says_who_wrote_it_says_its_status_too(self):
        reason = self.edit(NESTED)[1]
        sent = json.JSONDecoder().raw_decode(reason[reason.index('{"data"'):])[0]["data"]
        self.assertEqual(sent["filter_properties"], ["Written by", "Status"])

    def test_a_workspace_not_rebuilt_yet_asks_nothing(self):
        self.write_binding(dict(self.company, pack_version=BEFORE_THE_FIELDS["company"]))
        self.make({"page_id": NESTED})
        self.allowed(self.status(DEEP, "Active", **{"Written by": "Agent"}))


class TestThePacksAndTheBuild(unittest.TestCase):
    REGISTRY = "f" * 32
    IDS = {"Agents registry": {"data_source_id": REGISTRY}}

    def wiki(self, name, **schema):
        """The live schema of a wiki, as a fetch gives it."""
        there = {"Page": {"name": "Page", "type": "title"}, "Written by": self.select("Written by", Person="default", Agent="default", Import="default")}
        state = {"name": name, "schema": dict(there, **schema), "url": "collection://" + new_id("ac11")}
        text = "<data-source url=\"%s\">\n<data-source-state>\n%s\n</data-source-state>\n</data-source>" % (state["url"], json.dumps(state))
        return notionread.parse_schema(json.dumps({"metadata": {"type": "data_source"}, "title": name, "text": text}))

    @staticmethod
    def select(name, **options):
        return {"name": name, "type": "select", "options": [{"name": v.replace("_", " "), "color": c, "url": "collectionPropertyOption://x/%s" % v} for v, c in options.items()]}

    def columns(self, pack, name, live, ids=None):
        return workspace.wiki_columns(workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS), name, live, self.IDS if ids is None else ids)

    def test_both_packs_give_them_to_every_wiki(self):
        for pack, version in (("company", "3.0.12"), ("personal", "3.0.13")):
            for wiki in workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)["wikis"]:
                props = wiki["properties"]
                if not props:
                    continue  # a wiki the pack names and does not make
                with self.subTest("%s, %s" % (pack, wiki["name"])):
                    self.assertEqual({n: (props[n]["type"], props[n]["since"]) for n in ("Status", "Created", "Author", "Agent")},
                                     {"Status": ("select", version), "Created": ("created_time", version), "Author": ("people", version), "Agent": ("relation", version)})
                    self.assertEqual(props["Status"]["values"], ["Draft", "To validate", "Active", "Archived"])
                    self.assertEqual(props["Agent"]["to"], "Agents registry")

    def test_the_statements_keep_every_option_and_its_colour(self):
        """Notion removes an option its statement does not name, and gives each the colour it says."""
        for pack, name in (("company", "Delivery & Clients"), ("personal", "Main wiki")):
            with self.subTest(pack):
                live = self.wiki(name, Status=self.select("Status", Active="green", Draft="yellow", Archived="gray", On_hold="red"))
                self.assertEqual(self.columns(pack, name, live), ([
                    "ALTER COLUMN \"Status\" SET SELECT('Draft':yellow, 'To validate':yellow, 'Active':green, 'Archived':gray, 'On hold':red)",
                    'ADD COLUMN "Created" CREATED_TIME', 'ADD COLUMN "Author" PEOPLE',
                    "ADD COLUMN \"Agent\" RELATION('ffffffff-ffff-ffff-ffff-ffffffffffff')"], []))

    def test_a_wiki_that_has_them_takes_nothing(self):
        live = self.wiki("Main wiki", Status=self.select("Status", Active="blue", Draft="yellow", To_validate="yellow", Archived="gray"),
                         Created={"name": "Created", "type": "created_time"}, Author={"name": "Author", "type": "person"},
                         Agent={"name": "Agent", "type": "relation", "dataSourceUrl": "collection://" + workspace.dashed(self.REGISTRY)})
        self.assertEqual(self.columns("company", "Main wiki", live), ([], []))

    def test_what_no_statement_can_add_stops_the_build(self):
        status = self.select("Status", Active="blue", Draft="yellow", Archived="gray")
        for live, ids, words in ((self.wiki("Main wiki", Status=status), {}, "Agent (relation) is missing, and the data source it points at is not recorded"),
                                 (self.wiki("Main wiki", Status={"name": "Status", "type": "status"}), None, "Status is a status, the pack declares a select"),
                                 (self.wiki("Main wiki", Status={"name": "Status", "type": "select"}), None, "the options of Status were not read"),
                                 (self.wiki("Main wiki", Status=status, Agent={"name": "Agent", "type": "relation", "dataSourceUrl": "collection://" + new_id("ac12")}), None,
                                  "Agent points at another data source")):
            with self.subTest(words):
                self.assertIn(words, " | ".join(self.columns("company", "Main wiki", live, ids)[1]))

    def test_each_pack_is_judged_by_its_own_version(self):
        for name, binding in (("company", company_binding), ("personal", personal_binding)):
            pack = checks.resolve_pack(PACKS[name], None, PACKS)
            self.assertFalse(checks.fields_in_wikis(binding(pack_version=BEFORE_THE_FIELDS[name]), pack))
            self.assertFalse(checks.fields_in_wikis(binding(pack_version=None), pack))
            self.assertTrue(checks.fields_in_wikis(binding(), pack))


if __name__ == "__main__":
    unittest.main()
