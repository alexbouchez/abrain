"""Tests of the hooks (hooks/*.py) and of lib/session.py and lib/starttext.py.

Each hook script runs as Claude Code runs it: a separate python3 process, the event's JSON on
stdin. Bindings, session state and repositories live in temporary folders
(``ABRAIN_BINDING_PATH``, ``ABRAIN_STATE_DIR``, ``CLAUDE_PROJECT_DIR``); nothing is written under
the home folder. Standard library only:

    python3 -m unittest discover -s lib/tests
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fixtures import (  # noqa: F401  (fixtures puts lib/ on the path)
    AGENT_OK, BEFORE_THE_FIELDS, COLLEAGUE, COMPANY, COMPANY_GROUP, EMPLOYEE, OWNER, PERSON, PERSONAL, PROJECT, ROW, bindings, checks,
    company_binding, company_record, decision, fact, memory, new_id, personal_binding, personal_record, sent_input, task,
)

import fake_notion_mcp  # noqa: E402
import hookrun  # noqa: E402
import runs  # noqa: E402
import session  # noqa: E402
import starttext  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
HOOKS = ROOT / "hooks"

COMPANY_PERIMETER = ("the Example company workspace: customers, orders, suppliers, stock, the two shops, staff rotas, "
                     "the accounts and the shop leases.")
PERSONAL_PERIMETER = "the owner's personal workspace: household papers, a music course, the garden and a cycling club."


def fetch_envelope(page_id, data_source_id, properties, title="Example row", content="Body text.", path="Example"):
    """A notion-fetch result in the shape the hosted Notion MCP returned on 02-12-2026 (envelope
    keys, tags and order as read in a saved result of that day; ids and values invented). ``path``: its database, in words."""
    url = "https://app.notion.com/p/%s" % page_id.replace("-", "")
    props = dict(properties, url=url)
    text = ('Here is the result of "fetch" for the Page with URL %s as of 2026-12-02T10:00:00.000Z:\n'
            '<page url="%s" icon="icons/friends_gray">\n<ancestor-path>\n'
            '<parent-data-source url="collection://%s" name="Example"/>\n'
            '<ancestor-2-database url="https://app.notion.com/p/%s" title=""/>\n</ancestor-path>\n'
            '<properties>\n%s\n</properties>\n<content>\n%s\n<page url="https://app.notion.com/p/%s">Child</page>\n</content>\n</page>'
            % (url, url, data_source_id, new_id("dddd").replace("-", ""), json.dumps(props), content,
               new_id("cccc").replace("-", "")))
    return json.dumps({"metadata": {"type": "page"}, "title": title, "url": url + "?pvs=204", "path": path, "text": text})


def as_mcp_content(text):
    """How a PostToolUse hook receives an MCP tool's result."""
    return [{"type": "text", "text": text}]


def page_envelope(page_id, title, content, path="Example / Example shop"):
    """A notion-fetch result of a plain page under a page, in the shape the stand-in gives one
    (``fake_notion_mcp``: as seen on 03-12-2026): its ancestor path empty, its
    parent named only in the envelope's ``path``, its properties its title alone."""
    url = "https://app.notion.com/p/%s" % page_id.replace("-", "")
    text = ('Here is the result of "fetch" for the Page with URL %s as of 2026-12-14T10:00:00.000Z:\n'
            '<page url="%s">\n<ancestor-path>\n</ancestor-path>\n<properties>\n%s\n</properties>\n<content>\n%s\n</content>\n</page>'
            % (url, url, json.dumps({"title": title}), content))
    return json.dumps({"metadata": {"type": "page"}, "title": title, "url": url, "path": path, "text": text})


HISTORY_LINE = ('12-12-2026 · Statut: Proposition → Signé · source: <mention-page url="https://app.notion.com/p/%s"/> · by: '
                '<mention-page url="https://app.notion.com/p/%s"/>' % ("a" * 32, "b" * 32))


class HookCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.binding_dir = base / "bindings"
        self.state_dir = base / "state"
        self.project = base / "project"
        self.project.mkdir()
        self.binding_dir.mkdir()
        self.company = company_binding(perimeter=COMPANY_PERIMETER)
        self.personal = personal_binding(perimeter=PERSONAL_PERIMETER)
        self.write_binding(self.company)
        self.write_binding(self.personal)
        self.session_id = "test-session-" + os.urandom(4).hex()

    def tearDown(self):
        self.tmp.cleanup()

    def write_binding(self, binding):
        (self.binding_dir / (binding["connection"] + ".json")).write_text(json.dumps(binding), encoding="utf-8")

    def env(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}
        env.update(ABRAIN_BINDING_PATH=str(self.binding_dir), ABRAIN_STATE_DIR=str(self.state_dir),
                   CLAUDE_PROJECT_DIR=str(self.project))
        return env

    def run_hook(self, script, payload, env=None):
        payload = dict(payload)
        payload.setdefault("session_id", self.session_id)
        payload.setdefault("cwd", str(self.project))
        proc = hookrun.run(HOOKS / script, json.dumps(payload), env or self.env())
        return proc.returncode, proc.stdout, proc.stderr

    def guard(self, connection, tool, tool_input, loaded=True, **extra):
        """``loaded``: the session has loaded a write skill, as every test of the other
        checks assumes; ``TestWritesGoThroughASkill`` sets it as the hooks would."""
        if loaded:
            session.set_marker(str(extra.get("session_id") or self.session_id), checks.WRITE_MARKER, "test", self.env())
        payload = {"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__%s" % (connection, tool), "tool_input": sent_input(tool_input)}
        payload.update(extra)
        code, out, err = self.run_hook("guard.py", payload)
        self.assertEqual(code, 0, err)
        if not out.strip():
            return "allow", ""
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        return decision["permissionDecision"], decision["permissionDecisionReason"]

    def post(self, connection, tool, tool_input, tool_response):
        payload = {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__%s" % (connection, tool),
                   "tool_input": tool_input, "tool_response": tool_response}
        code, out, err = self.run_hook("observe.py", payload)
        self.assertEqual(code, 0, err)
        if not out:
            return ""
        found = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(found["hookEventName"], "PostToolUse")
        return found["additionalContext"]

    def fetch(self, connection, page_id, database, properties):
        ds = (self.company if connection == COMPANY else self.personal)["databases"][database]["data_source_id"]
        self.post(connection, "notion-fetch", {"id": page_id}, as_mcp_content(fetch_envelope(page_id, ds, properties)))

    def skill(self, name, args=None):
        tool_input = {"skill": name} if args is None else {"skill": name, "args": args}
        code, out, err = self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "Skill",
                                                      "tool_input": tool_input, "tool_response": "Launching skill"})
        return self.loaded(name, "PostToolUse", code, out, err)

    def loaded(self, name, event, code, out, err):
        """What the observer adds as a skill or a command loads: the write note for ``ingest``, nothing for the others."""
        self.assertEqual(code, 0, err)
        if name != "abrain:ingest":
            self.assertEqual(out, "")
            return ""
        found = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(found["hookEventName"], event)
        return found["additionalContext"]

    def update(self, connection, page_id, properties):
        return {"page_id": page_id, "command": "update_properties", "properties": properties}


class TestGuardHook(HookCase):
    def test_not_bound_is_left_alone(self):
        for child in self.binding_dir.iterdir():
            child.unlink()
        self.binding_dir.rmdir()
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", {"pages": [{"properties": {"title": "x"}}]}), ("allow", ""))

    def test_allow_is_silent_and_deny_names_the_check(self):
        ds = self.company["databases"]["Tasks"]["data_source_id"]
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": task()}]}),
                         ("allow", ""))
        outcome, reason = self.guard(COMPANY, "notion-create-pages", {"pages": [{"properties": {"title": "x"}}]})
        self.assertEqual(outcome, "deny")
        self.assertIn("no named parent", reason)

    def test_the_owner_turns_it_off(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__notion-create-pages" % COMPANY,
                   "tool_input": {"pages": [{"properties": {"title": "x"}}]}}
        for value, silent in (("off", True), (" OFF ", True), ("on", False), ("", False)):
            with self.subTest(value):
                code, out, err = self.run_hook("guard.py", payload, dict(self.env(), ABRAIN_GUARD=value))
                self.assertEqual((code, not out.strip()), (0, silent), err)

    def test_turned_off_the_start_text_gives_the_rule_and_claims_no_refusal(self):
        said = {}
        for value in ("on", "off"):
            code, out, err = self.run_hook("start.py", {"hook_event_name": "SessionStart", "source": "startup"}, dict(self.env(), ABRAIN_GUARD=value))
            self.assertEqual(code, 0, err)
            said[value] = out
        self.assertIn("The guard refuses a rewritten Accepted decision", said["on"])
        self.assertNotIn("The guard refuses", said["off"])
        self.assertIn("Never write a rewritten Accepted decision", said["off"])

    def test_not_a_write_tool_and_unbound_connection(self):
        self.assertEqual(self.guard(COMPANY, "notion-fetch", {"id": ROW}), ("allow", ""))
        self.assertEqual(self.guard("Notion", "notion-create-pages", {"parent": {"page_id": new_id("7777")}, "pages": [{"properties": {"title": "x"}}]}),
                         ("allow", ""))

    def test_mcp_server_name_wins_over_the_tool_segment(self):
        outcome, _ = self.guard("plugin_x_srv", "notion-create-pages", {"pages": [{"properties": {"title": "x"}}]},
                                mcp_server={"name": COMPANY, "source": "user"})
        self.assertEqual(outcome, "deny")

    def test_unreadable_binding_refuses_only_its_connection(self):
        (self.binding_dir / (COMPANY + ".json")).write_text("{not json", encoding="utf-8")
        outcome, reason = self.guard(COMPANY, "notion-update-page", {"page_id": ROW, "command": "replace_content", "new_str": "x"})
        self.assertEqual(outcome, "deny")
        self.assertIn("/abrain:connect", reason)
        ds = self.personal["databases"]["Tasks"]["data_source_id"]
        self.assertEqual(self.guard(PERSONAL, "notion-create-pages", {"parent": {"data_source_id": ds},
                                                                      "pages": [{"properties": task(personal_record)}]}), ("allow", ""))

    def test_access_widened_on_a_sensitive_row_with_no_state_supplied_does_not_pass(self):
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))
        self.assertEqual(outcome, "deny")
        self.assertIn("notion-fetch", reason)

    def test_fetch_then_widening_asks(self):
        self.fetch(COMPANY, ROW, "Memory", memory(Sensitive="Health", Access=[OWNER], Title="Pay talk"))
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))
        self.assertEqual(outcome, "ask", reason)
        self.assertIn("Pay talk", reason)
        self.assertIn("Health", reason)
        self.assertIn(COLLEAGUE, reason)

    # -- a permission mode in which the guard's own question may not reach the person (lib/confirm.py)
    def widening(self):
        self.fetch(COMPANY, ROW, "Memory", memory(Sensitive="Health", Access=[OWNER], Title="Pay talk"))
        return self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]})

    def bypass(self, tool_input):
        return self.guard(COMPANY, "notion-update-page", tool_input, permission_mode="bypassPermissions")

    def answer(self, question, answer, **more):
        code, out, err = self.run_hook("observe.py", {
            "hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
            "tool_response": dict({"questions": [{"question": question}], "answers": {question: answer}}, **more)})
        self.assertEqual((code, out), (0, ""), err)

    def test_in_bypass_mode_the_write_waits_for_a_yes_given_to_its_own_question(self):
        widen = self.widening()
        outcome, reason = self.bypass(widen)
        self.assertEqual(outcome, "deny", reason)
        question = reason.splitlines()[2]
        for word in ("Pay talk", "Health", COLLEAGUE, "[abrain "):
            self.assertIn(word, question)
        self.assertNotIn("Confirm only", question)
        self.answer(question, "Yes, write it")
        self.assertEqual(self.bypass(dict(widen, properties={"Access": [OWNER, new_id("e7e7")]}))[0], "deny")  # another write
        self.assertEqual(self.bypass(widen), ("allow", ""))
        self.assertEqual(self.bypass(widen)[0], "deny")  # a yes serves once

    def test_what_is_not_a_yes(self):
        widen = self.widening()
        question = self.bypass(widen)[1].splitlines()[2]
        code = question[question.index("[abrain"):]
        for args in ((question, "No"), (question, "yes, go"), ("Shall I go on? " + code, "Yes, write it")):
            with self.subTest(args):
                self.answer(*args)
                self.assertEqual(self.bypass(widen)[0], "deny")
        for more in ({"response": "let us talk"}, {"afkTimeoutMs": 60000}, {"annotations": {question: {"unanswered": "dismissed"}}}):
            with self.subTest(more):
                self.answer(question, "Yes, write it", **more)
                self.assertEqual(self.bypass(widen)[0], "deny")
        session_id, self.session_id = self.session_id, "another-session"
        self.answer(question, "Yes, write it")
        self.session_id = session_id
        self.assertEqual(self.bypass(widen)[0], "deny")

    def test_the_other_modes_ask_and_a_refusal_stays_one(self):
        widen = self.widening()
        for mode in ("default", "acceptEdits", "auto", "dontAsk"):
            self.assertEqual(self.guard(COMPANY, "notion-update-page", widen, permission_mode=mode)[0], "ask", mode)
        outcome, reason = self.bypass(self.update(COMPANY, ROW, {"Access": [COMPANY_GROUP]}))
        self.assertEqual(outcome, "deny")
        self.assertNotIn("AskUserQuestion", reason)

    def test_the_answers_hook_is_wired(self):
        groups = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
        self.assertTrue(any("AskUserQuestion" in g["matcher"].split("|") and "observe.py" in g["hooks"][0]["args"][-1] for g in groups))

    def test_the_cache_follows_the_session_own_updates(self):
        self.fetch(COMPANY, ROW, "Memory", memory(Sensitive="None", Access=[OWNER]))
        mark = self.update(COMPANY, ROW, {"Sensitive": "Health"})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", mark), ("allow", ""))
        self.post(COMPANY, "notion-update-page", mark, as_mcp_content('{"page_id": "%s"}' % ROW))
        outcome, _ = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))
        self.assertEqual(outcome, "ask")

    def test_state_is_per_session_and_per_connection(self):
        self.fetch(COMPANY, ROW, "Memory", memory(Sensitive="Health", Access=[OWNER]))
        other = self.session_id
        self.session_id = "another-session"
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))[0], "deny")
        self.session_id = other
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))[0], "ask")

    def test_a_query_that_left_out_sensitive_is_not_enough(self):
        ds = self.company["databases"]["Memory"]["data_source_id"]
        rows = {"results": [{"url": "https://app.notion.com/p/%s" % ROW.replace("-", ""), "Title": "Pay talk", "Access": json.dumps([OWNER])}],
                "has_more": False}
        query = {"data": {"mode": "sql", "data_source_urls": ["collection://" + ds], "query": "SELECT Title, Access FROM t"}}
        self.post(COMPANY, "notion-query-data-sources", query, as_mcp_content(json.dumps(rows)))
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))
        self.assertEqual(outcome, "deny")
        self.assertIn("Sensitive", reason)
        rows["results"][0]["Sensitive"] = "Health"
        self.post(COMPANY, "notion-query-data-sources", query, as_mcp_content(json.dumps(rows)))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))[0], "ask")

    def view_query(self, page_id, properties):
        """A view-mode query whose view the binding cannot place (a linked view on a page)."""
        query = {"data": {"mode": "view", "view_url": "https://app.notion.com/p/%s?v=%s" % (new_id("9a9a").replace("-", ""), "0" * 32)}}
        rows = {"results": [dict(properties, url="https://app.notion.com/p/%s" % page_id.replace("-", ""))]}
        self.post(COMPANY, "notion-query-data-sources", query, as_mcp_content(json.dumps(rows)))

    def test_a_view_the_binding_cannot_place_keeps_nothing(self):
        widen = self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]})
        self.view_query(ROW, {"Title": "Pay talk", "Access": json.dumps([OWNER]), "Sensitive": "None"})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", widen)[0], "deny")
        self.fetch(COMPANY, ROW, "Memory", memory(Sensitive="Health", Access=[OWNER]))
        self.view_query(ROW, {"Title": "Pay talk", "Sensitive": "None"})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", widen)[0], "ask")

    def test_a_partial_read_never_moves_a_row_to_another_database(self):
        self.fetch(COMPANY, ROW, "Memory", memory(Sensitive="Health", Access=[OWNER]))
        ds = self.company["databases"]["Tasks"]["data_source_id"]
        query = {"data": {"mode": "rows", "data_source_url": "collection://" + ds}}
        rows = {"results": [{"url": "https://app.notion.com/p/" + ROW.replace("-", ""), "Name": "x", "Status": "Ready"}]}
        self.post(COMPANY, "notion-query-data-sources", query, as_mcp_content(json.dumps(rows)))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]}))[0], "ask")

    def test_a_page_created_outside_the_databases_is_no_row(self):
        """A page the session made under a page holds no row's properties: it is not sent back to a fetch. A create whose parent
        address is a database's, or whose result names no page (a task, or ids that are not the list of pages), keeps nothing."""
        made = lambda ident: as_mcp_content(json.dumps({"pages": [{"id": ident}]}))  # noqa: E731
        under = lambda parent, **more: dict({"parent": {"page_id": parent}, "pages": [{"properties": {"title": "Notes"}}]}, **more)  # noqa: E731
        values = lambda page: self.update(COMPANY, page, {"Status": "Active", "Confidence": "Confirmed"})  # noqa: E731
        page = new_id("abce")
        self.post(COMPANY, "notion-create-pages", under(new_id("7777")), made(page))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, page, {"Status": "Draft", "Confidence": "Confirmed"})), ("allow", ""))
        for case, tool_input, response, ident in (
                ("a database's address", under(self.company["databases"]["Facts & Beliefs"]["database_id"]), made, new_id("abc1")),
                ("a database the binding does not list", {"parent": {"data_source_id": new_id("7776")}, "pages": [{"properties": {"Name": "x"}}]}, made, new_id("abc4")),
                ("in the background", under(new_id("7778"), allow_async=True), made, new_id("abc2")),
                ("not the list of pages", under(new_id("7779")), lambda i: as_mcp_content("See https://app.notion.com/p/%s" % i.replace("-", "")), new_id("abc3"))):
            with self.subTest(case):
                self.post(COMPANY, "notion-create-pages", tool_input, response(ident))
                self.assertIsNone(session.known_row(self.session_id, COMPANY, ident, self.env()))
                self.assertEqual(self.guard(COMPANY, "notion-update-page", values(ident))[0], "deny")

    def test_a_page_under_a_wiki_page_whose_fetch_names_no_place(self):
        """The fetch of a page at the top of a Notion wiki gives an empty ancestor path. The pages the session makes under it, and
        under those, take their Status and Confidence with no fetch in between (reference/knowledge.md, « Find the page »)."""
        top = new_id("d1d5")
        self.post(COMPANY, "notion-fetch", {"id": top}, as_mcp_content(page_envelope(top, "Marlow Bakery", "The root.")))
        parent = top
        for name in ("Billing", "Late invoices"):
            create = {"parent": {"page_id": parent}, "pages": [{"properties": {"title": name}, "content": "Text.\n## Sources\n- https://example.org/x"}]}
            self.assertEqual(self.guard(COMPANY, "notion-create-pages", create), ("allow", ""))
            parent = new_id("abc5")
            self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": parent}]})))
            self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, parent, {"Status": "To validate", "Confidence": "Confirmed"})),
                             ("allow", ""))
        stranger = self.update(COMPANY, new_id("9a9a"), {"Status": "Active", "Confidence": "Confirmed"})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", stranger)[0], "deny")

    def test_a_page_known_without_a_fetch_is_still_unread(self):
        """Its place is known, which its Status or a page under it needs; its text, and what happens to the page whole, wait for its
        fetch as before. A row a query of the wiki listed takes no value either."""
        delivery, listed, made = new_id("d1d1"), new_id("d1d6"), new_id("abc6")
        self.company = dict(self.company, wikis={"Delivery & Clients": {"page_id": new_id("d1d2"), "data_source_id": delivery}})
        self.write_binding(self.company)
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % delivery}},
                  as_mcp_content(json.dumps({"results": [{"url": "https://app.notion.com/p/%s" % listed.replace("-", ""), "Page": "x"}], "has_more": False})))
        self.post(COMPANY, "notion-create-pages", {"parent": {"page_id": new_id("7777")}, "pages": [{"properties": {"title": "Notes"}}]},
                  as_mcp_content(json.dumps({"pages": [{"id": made}]})))
        sourced = "Text.\n## Sources\n- https://example.org/x\nWritten by: Agent"
        for page in (listed, made):
            for tool, call in (("notion-update-page", {"page_id": page, "command": "insert_content", "content": sourced}),
                               ("notion-update-page", {"page_id": page, "command": "replace_content", "new_str": sourced}),
                               ("notion-update-page", {"page_id": page, "command": "update_content", "content_updates": [{"old_str": "a", "new_str": "b"}]}),
                               ("notion-update-page", {"page_id": page, "command": "update_properties", "is_skill": True}),
                               ("notion-delete-pages", {"page_ids": [page]}), ("notion-duplicate-page", {"page_id": page}),
                               ("notion-move-pages", {"page_or_database_ids": [page], "new_parent": {"page_id": new_id("7777")}})):
                with self.subTest(tool, page=page, command=call.get("command")):
                    outcome, reason = self.guard(COMPANY, tool, call)
                    self.assertEqual(outcome, "deny")
                    self.assertIn("was not read in this session", reason)
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, listed, {"Status": "Active"}))[0], "deny")
        self.post(COMPANY, "notion-fetch", {"id": made}, as_mcp_content(page_envelope(made, "Notes", "Text.")))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", {"page_id": made, "command": "insert_content", "content": sourced}), ("allow", ""))

    def test_the_rows_of_a_recorded_wiki_are_wiki_pages(self):
        """A query of the wiki's data source says what the fetch of such a page leaves out."""
        delivery = new_id("d1d1")
        self.company = dict(self.company, wikis={"Delivery & Clients": {"page_id": new_id("d1d2"), "data_source_id": delivery}})
        self.write_binding(self.company)
        top, client, entity = new_id("d1d6"), new_id("d1d7"), new_id("d1d8")
        address = lambda ident: "https://app.notion.com/p/%s" % ident.replace("-", "")  # noqa: E731
        self.fetch(COMPANY, client, "Organizations", {"Name": "Marlow Bakery"})
        rows = [{"url": address(top), "Page": "Marlow Bakery", "Status": "Active", "Organization": [{"url": address(entity), "title": "Tidewater"}]}]
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % delivery}},
                  as_mcp_content(json.dumps({"results": rows + [{"url": address(client), "Page": "x"}], "has_more": False})))
        under = {"parent": {"page_id": top}, "pages": [{"properties": {"title": "Billing"}, "content": "Invoices on the first working day."}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", under)
        self.assertEqual(outcome, "deny")
        self.assertIn("Sources", reason)
        self.post(COMPANY, "notion-fetch", {"id": top}, as_mcp_content(page_envelope(top, "Marlow Bakery", "The root.")))
        self.assertIn("Sources", self.guard(COMPANY, "notion-create-pages", under)[1])           # its fetch, silent on its place, takes nothing away
        self.assertEqual(session.known_row(self.session_id, COMPANY, client, self.env())["database"], "Organizations")
        self.assertIsNone(session.known_row(self.session_id, COMPANY, entity, self.env()))       # a page a row names is not one of the wiki's

    def test_rows_the_session_created_are_known(self):
        ds = self.company["databases"]["Memory"]["data_source_id"]
        created = new_id("abcd")
        tool_input = {"parent": {"data_source_id": ds}, "pages": [{"properties": memory(Sensitive="Health", Access=[OWNER])}]}
        self.post(COMPANY, "notion-create-pages", tool_input,
                  as_mcp_content(json.dumps({"pages": [{"id": created, "url": "https://app.notion.com/p/" + created.replace("-", "")}]})))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, created, {"Access": [OWNER, COLLEAGUE]}))[0], "ask")

    def test_a_page_outside_the_pack_is_not_sent_back_to_fetch(self):
        page = new_id("eeee")
        envelope = fetch_envelope(page, new_id("ffff"), {"Status": "In force", "Access": json.dumps([OWNER])})
        self.post(COMPANY, "notion-fetch", {"id": page}, as_mcp_content(envelope))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, page, {"Status": "Superseded"})), ("allow", ""))

    def test_a_session_appends_a_timeline_row_and_no_decision_there(self):
        """End to end through the hook: the old Memory database is Timeline / Evidence, and
        a session appends a row there with its source; a row of the archive's Type Decision is refused, since a decision is
        the register's (Decisions)."""
        for connection, binding, record in ((COMPANY, self.company, company_record), (PERSONAL, self.personal, personal_record)):
            with self.subTest(connection):
                ds = binding["databases"]["Memory"]["data_source_id"]
                text = "The owner said: \"first working day\".\nSource: conversation of 28-11-2026 with the owner"
                create = {"parent": {"data_source_id": ds}, "pages": [{"properties": memory(record), "content": text}]}
                self.assertEqual(self.guard(connection, "notion-create-pages", create), ("allow", ""))
        create = {"parent": {"data_source_id": self.company["databases"]["Memory"]["data_source_id"]},
                  "pages": [{"properties": decision(), "content": "Source: conversation of 28-11-2026 with the owner"}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", create)
        self.assertEqual(outcome, "deny")
        self.assertIn("a row of Decisions, the register", reason)

    def test_a_note_to_notion_memory_goes_through_the_hook(self):
        """parent "memory": allowed with a write skill loaded (the fixtures' guard loads one), refused without."""
        create = {"parent": "memory", "pages": [{"properties": {"title": "Communication style", "Type": "Preference"}, "content": "Short sentences."}]}
        for connection in (COMPANY, PERSONAL):
            self.assertEqual(self.guard(connection, "notion-create-pages", create), ("allow", ""))
            outcome, reason = self.guard(connection, "notion-create-pages", create, loaded=False, session_id="no-skill-session")
            self.assertEqual(outcome, "deny")
            self.assertIn("abrain:remember", reason)
            self.assertNotIn("no named parent", reason)

    def test_a_entity_page_is_not_rewritten_whole_through_the_hook(self):
        self.fetch(COMPANY, ROW, "Projects", {"Name": "Example shop", "Kind": "Client project", "Status": "Active", "Access": json.dumps([OWNER])})
        outcome, reason = self.guard(COMPANY, "notion-update-page", {"page_id": ROW, "command": "replace_content", "new_str": "text"})
        self.assertEqual(outcome, "deny")
        self.assertIn("update_content", reason)
        line = "- 12-12-2026 · Status: Proposed → Signed · source: https://app.notion.com/p/%s · by: abr-0123abcd" % ("a" * 32)
        outcome, reason = self.guard(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_content",
                                                                     "content_updates": [{"old_str": line, "new_str": "x"}]})
        self.assertEqual(outcome, "deny")
        self.assertIn("never edited", reason)
        # The bound on an entity page: a new line goes on a history page, not here.
        outcome, reason = self.guard(COMPANY, "notion-update-page", {"page_id": ROW, "command": "insert_content", "content": line,
                                                                     "position": {"type": "end"}})
        self.assertEqual(outcome, "deny")
        self.assertIn("Timeline / Evidence row", reason)

    def test_no_agent_type_changes_what_the_guard_judges(self):
        """The plugin ships no read-only agent, so a call made inside any subagent is judged as the session's own."""
        ds = self.company["databases"]["Tasks"]["data_source_id"]
        create = {"parent": {"data_source_id": ds}, "pages": [{"properties": task()}]}
        for agent_type in ("abrain:recall", "Explore"):
            self.assertEqual(self.guard(COMPANY, "notion-create-pages", create, agent_type=agent_type), ("allow", ""))
            self.assertEqual(self.guard(COMPANY, "notion-create-comment", {"text": "x"}, agent_type=agent_type), ("allow", ""))
        for tool_input in ({"subagent_type": "abrain:recall", "prompt": "x", "model": "opus"}, {"subagent_type": "Explore", "prompt": "x"}):
            code, out, err = self.run_hook("guard.py", {"hook_event_name": "PreToolUse", "session_id": self.session_id,
                                                        "tool_name": "Agent", "tool_input": tool_input})
            self.assertEqual((code, out), (0, ""), err)

    def test_a_wiki_page_under_a_row_the_session_fetched_needs_its_sources(self):
        """In a workspace not rebuilt since such a page is refused (``test_wiki_fields``)."""
        self.write_binding(dict(self.company, pack_version=BEFORE_THE_FIELDS["company"]))
        self.fetch(COMPANY, ROW, "Organizations", {"Name": "Example Corp", "Relationship": ["Customer"], "Status": "Active",
                                                   "Sensitive": "None", "Access": json.dumps([OWNER])})
        page = {"parent": {"page_id": ROW}, "pages": [{"properties": {"title": "What is signed"}, "content": "The contract runs to June."}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", page)
        self.assertEqual(outcome, "deny")
        self.assertIn("Sources", reason)
        page["pages"][0]["content"] += "\n## Sources\n- <mention-page url=\"https://app.notion.com/p/abc\"/>\nWritten by: Agent"
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", page), ("allow", ""))

    def test_a_page_under_a_row_the_session_never_fetched_is_refused_until_it_is(self):
        """A project found by a search and never fetched is unknown to the guard: it refuses a page
        created under it, names the fetch, and judges the page once the parent is read."""
        report = {"parent": {"page_id": ROW}, "pages": [{"properties": {"title": "Audit run"}, "content": "Run id, tokens, tool calls."}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", report)
        self.assertEqual(outcome, "deny")
        self.assertIn("was not read in this session", reason)
        self.assertIn("notion-fetch", reason)
        self.fetch(COMPANY, ROW, "Projects", {"Name": "Example shop", "Kind": "Client project", "Status": "Active", "Access": json.dumps([OWNER])})
        outcome, reason = self.guard(COMPANY, "notion-create-pages", report)
        self.assertEqual(outcome, "deny")
        self.assertIn("a page is written in a wiki, a draft too", reason)  # judged as a page under a project
        # The same for the text of a page never read; a page the binding names is known without a fetch.
        unread = new_id("9a9a")
        rewrite = {"page_id": unread, "command": "replace_content", "new_str": "Anything."}
        self.assertIn("was not read in this session", self.guard(COMPANY, "notion-update-page", rewrite)[1])
        wiki_root = self.company["pages"]["wiki"]["page_id"]
        under_root = {"parent": {"page_id": wiki_root}, "pages": [{"properties": {"title": "Pricing"}, "content": "Text."}]}
        self.assertIn("Sources", self.guard(COMPANY, "notion-create-pages", under_root)[1])
        readme = {"parent": {"page_id": self.company["pages"]["readme"]["page_id"]}, "pages": [{"properties": {"title": "Note"}, "content": "Text."}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", readme), ("allow", ""))

    def test_a_row_of_a_wiki_the_binding_records_is_a_wiki_page(self):
        """A row fetched from a wiki /abrain:connect recorded (here Delivery & Clients) is known as a wiki page,
        so a page made under it, and a rewrite of it, keep their sources section, as under the company wiki."""
        delivery = new_id("d1d1")
        self.company = dict(self.company, wikis={"Delivery & Clients": {"page_id": new_id("d1d2"), "data_source_id": delivery}})
        self.write_binding(self.company)
        root = new_id("d1d4")
        self.post(COMPANY, "notion-fetch", {"id": root}, as_mcp_content(fetch_envelope(root, delivery, {"Name": "Marlow Bakery", "Status": "Active"})))
        under = {"parent": {"page_id": root}, "pages": [{"properties": {"title": "Billing"}, "content": "Invoices on the first working day."}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", under)
        self.assertEqual(outcome, "deny")
        self.assertIn("Sources", reason)
        under["pages"][0]["content"] += "\n## Sources\n- https://example.org/contract"
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", under), ("allow", ""))
        rewrite = {"page_id": root, "command": "replace_content", "new_str": "The root, rewritten with no sources."}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", rewrite)[0], "deny")

    def wiki_root_fetched_by_its_database_address(self, delivery, wiki_page):
        """A wiki row as the hosted fetch gives it: its wiki is named by ``<parent-database url=...>``, a database address (the wiki
        page's own id), where a row of a plain database names its ``<parent-data-source>``."""
        root = new_id("d1d4")
        url = "https://app.notion.com/p/%s" % root.replace("-", "")
        text = ('<page url="%s">\n<ancestor-path>\n<parent-database url="https://app.notion.com/p/%s" name="Delivery &amp; Clients"/>\n'
                '</ancestor-path>\n<properties>\n%s\n</properties>\n<content>\nThe root.\n</content>\n</page>'
                % (url, wiki_page.replace("-", ""), json.dumps({"title": "Marlow Bakery", "Status": "Active", "url": url})))
        self.post(COMPANY, "notion-fetch", {"id": root}, as_mcp_content(json.dumps({"metadata": {"type": "page"}, "title": "Marlow Bakery", "url": url, "text": text})))
        return root

    def test_the_first_values_of_a_nested_wiki_page_are_accepted_when_its_wiki_was_fetched(self):
        """The first update_properties of a nested page the session made passes with no fetch of the new page.
        A parent fetched from a wiki the binding records,
        by its database address or its data source, is a wiki page; its new child is known as one."""
        delivery, wiki_page = new_id("d1d1"), new_id("d1d2")
        self.company = dict(self.company, wikis={"Delivery & Clients": {"page_id": wiki_page, "data_source_id": delivery}})
        self.write_binding(self.company)
        root = self.wiki_root_fetched_by_its_database_address(delivery, wiki_page)
        made = new_id("abcd")
        create = {"parent": {"page_id": root}, "pages": [{"properties": {"title": "Billing"}, "content": "Invoices.\n## Sources\n- https://example.org/x"}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", create), ("allow", ""))
        self.post(COMPANY, "notion-create-pages", create, json.dumps({"pages": [{"id": made, "url": "https://app.notion.com/p/" + made.replace("-", "")}]}))
        values = {"page_id": made, "command": "update_properties", "properties": {"Status": "To validate", "Confidence": "Confirmed"}}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", values), ("allow", ""))
        # Nothing else is widened: a page the session neither made nor read under a wiki is still unknown, and the text of a wiki page is
        # still held to its sources section.
        stranger = {"page_id": new_id("9a9a"), "command": "update_properties", "properties": {"Status": "Active"}}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", stranger)[0], "deny")
        rewrite = {"page_id": made, "command": "replace_content", "new_str": "Rewritten with no sources."}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", rewrite)[0], "deny")

    def test_the_wiki_is_followed_down_from_the_row(self):
        """The row's fetch lists its child pages: each is known as a wiki page, so a page made under
        it, and a rewrite of it, are held to the sources; a page the session makes there is known too."""
        self.fetch(COMPANY, ROW, "Organizations", {"Name": "Example Corp", "Relationship": ["Customer"], "Status": "Active",
                                                   "Sensitive": "None", "Access": json.dumps([OWNER])})
        child = next(p.stem for p in (self.state_dir / "sessions" / self.session_id / "pages").glob("*.json")
                     if json.loads(p.read_text()).get("wiki"))
        deeper = {"parent": {"page_id": child}, "pages": [{"properties": {"title": "Annex"}, "content": "An annex."}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", deeper)[0], "deny")
        rewrite = {"page_id": child, "command": "replace_content", "new_str": "The page, rewritten with no sources."}
        self.assertIn("was not read in this session", self.guard(COMPANY, "notion-update-page", rewrite)[1])  # listed: its own text, and its mark, not seen
        self.post(COMPANY, "notion-fetch", {"id": child}, as_mcp_content(page_envelope(child, "Contract", "Text.\nWritten by: Agent", path="Example / Example Corp")))
        self.assertIn("Sources", self.guard(COMPANY, "notion-update-page", rewrite)[1])
        rewrite["new_str"] += "\n## Sources\n- https://example.org/contract\nWritten by: Agent"
        self.assertEqual(self.guard(COMPANY, "notion-update-page", rewrite), ("allow", ""))
        made = new_id("abcd")
        good = {"parent": {"page_id": ROW}, "pages": [{"properties": {"title": "Billing"}, "content": "Text.\n## Sources\n- https://example.org/x\nWritten by: Agent"}]}
        self.post(COMPANY, "notion-create-pages", good, json.dumps({"pages": [{"id": made, "url": "https://app.notion.com/p/" + made.replace("-", "")}]}))
        under_made = {"parent": {"page_id": made}, "pages": [{"properties": {"title": "Detail"}, "content": "No sources."}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", under_made)[0], "deny")

    def test_schema_marker(self):
        ds = self.company["databases"]["Memory"]["data_source_id"]
        change = {"data_source_id": ds, "statements": 'ADD COLUMN "X" TEXT'}
        self.assertEqual(self.guard(COMPANY, "notion-update-data-source", change)[0], "deny")
        # A schema command opens the gate only when its run writes: not without
        # its required arguments, not in a dry run.
        self.skill("abrain:build-workspace")
        self.skill("abrain:build-workspace", "--pack company --connection %s --dry-run" % COMPANY)
        self.assertEqual(self.guard(COMPANY, "notion-update-data-source", change)[0], "deny")
        self.skill("abrain:build-workspace", "--pack company --connection %s --parent %s" % (COMPANY, new_id("9f9f")))
        self.assertEqual(self.guard(COMPANY, "notion-update-data-source", change), ("allow", ""))


class TestWritesGoThroughASkill(HookCase):
    """A write to a bound workspace from a session that has
    loaded none of the plugin's write skills, and typed none of its commands that write, is
    refused. The loads are recorded from the hooks' input by session_id (hooks/observe.py)."""

    def row(self):
        ds = self.company["databases"]["Tasks"]["data_source_id"]
        return {"parent": {"data_source_id": ds}, "pages": [{"properties": task()}]}

    def expand(self, command, args=""):
        code, out, err = self.run_hook("observe.py", {"hook_event_name": "UserPromptExpansion", "command_name": command, "command_args": args})
        return self.loaded(command, "UserPromptExpansion", code, out, err)

    def test_ingest_loads_with_what_a_write_takes_from_the_binding_files(self):
        """The binding file (some 11 KB, most of it view ids) needs no reading: every id a write takes is in the start-up text or in
        this note, none in both, and the note is the same whether Claude loads the skill or the person types it."""
        self.company.update(group_ids=[new_id("b1b1")])
        self.company["databases"]["Tasks"]["icon"] = "✅"
        (self.binding_dir / ("%s.json" % COMPANY)).write_text(json.dumps(self.company), encoding="utf-8")
        note = self.skill("abrain:ingest")
        self.assertEqual(note, self.expand("abrain:ingest"))
        code, out, err = self.run_hook("start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(code, 0, err)
        start = out.replace("-", "")
        for binding in (self.company, self.personal):
            ids = [e["data_source_id"] for e in binding["databases"].values() if e.get("data_source_id")]
            ids += [w[k] for w in (binding.get("wikis") or {}).values() for k in ("page_id", "data_source_id") if w.get(k)]
            ids += [i for i in [(binding.get("catch_all") or {}).get("page_id")] + [binding.get("company_group_id")] + (binding.get("group_ids") or []) if i]
            for one in ids:
                with self.subTest(id=one):
                    self.assertIn(one.replace("-", ""), start + note.replace("-", ""))
            for entry in binding["databases"].values():
                if entry.get("data_source_id"):
                    self.assertLessEqual((start + note.replace("-", "")).count("collection://" + entry["data_source_id"].replace("-", "")), 1)
                for view in (entry.get("views") or {}).values():
                    self.assertNotIn(str(view).replace("-", ""), note.replace("-", ""))
        self.assertIn("Tasks ✅", note)
        self.assertIn("modules ", note)
        self.assertLess(len(note), 0.7 * sum(len(p.read_text(encoding="utf-8")) for p in self.binding_dir.glob("*.json")))

    def test_a_write_without_a_skill_is_refused_and_names_the_skill(self):
        outcome, reason = self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)
        self.assertEqual(outcome, "deny")
        self.assertIn("abrain:ingest", reason)
        self.assertEqual(len(reason.splitlines()), 1)
        note = {"parent": "memory", "pages": [{"properties": {"title": "Communication style", "Type": "Preference"}}]}
        self.assertIn("abrain:remember", self.guard(COMPANY, "notion-create-pages", note, loaded=False)[1])
        page = {"parent": {"page_id": ROW}, "pages": [{"properties": {"title": "Audit"}, "content": "Text."}]}
        self.assertIn("abrain:ingest", self.guard(COMPANY, "notion-create-pages", page, loaded=False)[1])
        tasks = {"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}, "pages": [{"properties": {"Name": "x"}}]}
        self.assertIn("abrain:ingest", self.guard(COMPANY, "notion-create-pages", tasks, loaded=False)[1])
        for gone in ("abrain:wiki", "abrain:records"):  # references, no longer skills
            self.assertNotIn(gone, self.guard(COMPANY, "notion-create-pages", page, loaded=False)[1] + self.guard(COMPANY, "notion-create-pages", tasks, loaded=False)[1])
        for tool, tool_input in (("notion-update-page", {"page_id": ROW, "command": "update_properties", "properties": {"Status": "Done"}}),
                                 ("notion-create-view", {"data_source_id": self.company["databases"]["Memory"]["data_source_id"], "name": "x", "type": "table"}),
                                 ("notion-delete-pages", {"page_ids": [ROW]})):
            self.assertEqual(self.guard(COMPANY, tool, tool_input, loaded=False)[0], "deny", tool)
        # A connection with no binding, and a read, are not the rule's.
        self.assertEqual(self.guard("Notion", "notion-create-pages", {"parent": {"page_id": new_id("7777")}, "pages": [{"properties": {"title": "x"}}]},
                                    loaded=False), ("allow", ""))
        self.assertEqual(self.guard(COMPANY, "notion-fetch", {"id": ROW}, loaded=False), ("allow", ""))

    def test_with_remember_loaded_the_write_is_judged_as_before(self):
        self.skill("abrain:other-plugin-skill")
        self.skill("remember")                                   # another plugin's skill of that name opens nothing
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)[0], "deny")
        self.skill("abrain:remember")
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False), ("allow", ""))
        bad = {"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}, "pages": [{"properties": {"Title": "x"}}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", bad, loaded=False)[0], "deny")   # the other checks still apply
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False, session_id="another-session")[0], "deny")

    def test_a_subagent_writes_on_its_parent_sessions_load(self):
        """The hooks page gives every hook the session's ``session_id`` and, inside a subagent,
        its ``agent_id`` and ``agent_type`` (https://code.claude.com/docs/en/hooks#common-input-fields)."""
        self.skill("abrain:ingest")
        inside = {"agent_id": "agent-0001", "agent_type": "general-purpose"}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False, **inside), ("allow", ""))
        # A skill a subagent loads counts for its session too.
        self.session_id = "test-session-sub"
        code, out, err = self.run_hook("observe.py", dict({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                                                           "tool_input": {"skill": "abrain:remember"}, "tool_response": "Launching skill"}, **inside))
        self.assertEqual(code, 0, err)
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False), ("allow", ""))

    def test_a_typed_command_that_writes_opens_its_writes(self):
        self.expand("abrain:setup", "--dry-run")
        self.expand("abrain:open", "Website")                    # open writes only with --apply
        self.expand("abrain:doctor", "")
        self.expand("abrain:connect", "")                        # connect and doctor write nothing in Notion
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)[0], "deny")
        self.expand("abrain:setup", "--connection %s" % COMPANY)
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False), ("allow", ""))
        # A typed /abrain:ingest reaches the observer (hooks.json's matcher, TestHooksFile) and opens the writes.
        self.session_id = "test-session-publish"
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)[0], "deny")
        observe = next(g for g in json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]["UserPromptExpansion"]
                       if g["hooks"][0]["args"][-1].endswith("/hooks/observe.py"))
        self.assertTrue(re.search(observe["matcher"], "abrain:ingest"))
        self.expand("abrain:ingest", "")
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False), ("allow", ""))
        self.session_id = "test-session-build"
        self.expand("abrain:build-workspace", "--pack company --connection %s --parent %s" % (COMPANY, new_id("9f9f")))
        self.assertEqual(sorted(session.markers(self.session_id, self.env())), [checks.SCHEMA_MARKER, checks.WRITE_MARKER])

    def test_the_seeders_documented_path(self):
        """evals/README.md, step 2: the seeding session loads abrain:ingest once, then makes each call as printed."""
        sys.path.insert(0, str(HOOKS.parent / "evals"))
        import seed
        fixture = json.loads((HOOKS.parent / "evals" / "fixture.json").read_text(encoding="utf-8"))
        step = seed.next_step(fixture, self.company, {})
        self.assertEqual(self.guard(COMPANY, step["tool"], step["arguments"], loaded=False)[0], "deny")
        self.skill("abrain:ingest")
        self.assertEqual(self.guard(COMPANY, step["tool"], step["arguments"], loaded=False), ("allow", ""))

    def test_an_unreadable_record_opens_nothing(self):
        folder = self.state_dir / "sessions" / self.session_id / "markers"
        folder.mkdir(parents=True)
        (folder / "write.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)[0], "deny")
        (folder / "write.json").write_text(json.dumps({"marker": "schema"}), encoding="utf-8")   # not the record of this marker
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)[0], "deny")
        code, _out, _err = self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "Skill", "tool_input": "abrain:remember"})
        self.assertNotEqual(code, 0)                              # an input the observer cannot read records nothing
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "Skill", "tool_input": {}})
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)[0], "deny")
        proc = subprocess.run([sys.executable, "-I", "-B", str(HOOKS / "observe.py")], input="{broken", capture_output=True, text=True,
                              env=self.env(), timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.row(), loaded=False)[0], "deny")


class TestAnArgumentSentAsText(HookCase):
    def test_the_refusal_says_what_to_send_again(self):
        """A small model often quotes a list or an object. The guard names the argument and its form, so that the next call is right."""
        page = {"properties": task()}
        tasks = {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}
        edit = {"page_id": ROW, "command": "update_content"}
        for tool, sent, name in (("notion-update-page", dict(edit, content_updates=json.dumps([{"old_str": "a", "new_str": "b"}])), "content_updates"),
                                 ("notion-update-page", dict(edit, content_updates=["a"]), "content_updates"),
                                 ("notion-update-page", {"page_id": ROW, "command": "update_properties", "properties": json.dumps({"Status": "Done"})}, "properties"),
                                 ("notion-create-pages", {"parent": tasks, "pages": json.dumps([page])}, "pages"),
                                 ("notion-create-pages", {"parent": json.dumps(tasks), "pages": [page]}, "parent")):
            with self.subTest(tool=tool, name=name):
                outcome, reason = self.guard(COMPANY, tool, sent)
                self.assertEqual(outcome, "deny")
                self.assertIn("%s must be " % name, reason)
                self.assertIn("send the same call again with %s as JSON" % name, reason)
                self.assertNotIn("the guard failed", reason)
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", {"parent": tasks, "pages": [page]}), ("allow", ""))
        note = {"parent": "memory", "pages": [{"properties": {"title": "Communication style", "Type": "Preference"}}]}
        self.assertNotIn("must be an object", self.guard(COMPANY, "notion-create-pages", note)[1])


class TestNoRunOpen(HookCase):
    def test_a_call_outside_a_command_imports_nothing_of_it(self):
        """``hooks/command.py`` runs after every Notion read; with no command under way it ends before it loads the commands' code."""
        load = ("import runpy, sys; sys.argv = [sys.argv[1]]\ntry:\n    runpy.run_path(sys.argv[0], run_name='__main__')\n"
                "finally:\n    print('runs' in sys.modules)")
        for event, expected in (("PostToolUse", "False"), ("PostToolUseFailure", "False"), ("UserPromptExpansion", "True")):
            with self.subTest(event):
                payload = {"hook_event_name": event, "session_id": self.session_id, "cwd": str(self.project), "command_name": "abrain:unknown",
                           "tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_input": {"id": ROW}, "tool_response": "{}"}
                proc = subprocess.run([sys.executable, "-B", "-c", load, str(HOOKS / "command.py")], input=json.dumps(payload),
                                      capture_output=True, text=True, env=self.env(), timeout=60)
                self.assertEqual(proc.stdout.strip(), expected, proc.stderr)


class TestAgentInTheHook(HookCase):
    def git_repo(self, origin):
        (self.project / ".git").mkdir()
        (self.project / ".git" / "config").write_text(
            '[core]\n\trepositoryformatversion = 0\n[remote "origin"]\n\turl = %s\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n' % origin,
            encoding="utf-8")

    def create_memory(self, access):
        """A row an agent writes, in a record database that is not the Memory archive (Tasks)."""
        ds = self.company["databases"]["Tasks"]["data_source_id"]
        return self.guard(COMPANY, "notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": task(Access=access)}]})

    def test_no_origin_is_the_person(self):
        self.assertEqual(self.create_memory([COMPANY_GROUP]), ("allow", ""))

    def test_an_origin_without_lines_is_its_persons_folder(self):
        """A repository where setup never ran is its person's: no agent, so a company-level write passes."""
        self.git_repo("git@github.com:example-org/never-set-up.git")
        self.assertEqual(self.create_memory([COMPANY_GROUP]), ("allow", ""))
        agent = session.agent_of(str(self.project))
        self.assertIsNone(agent["agent_id"])
        self.assertEqual(agent["origin_id"], session.agent_id_for("https://github.com/example-org/never-set-up"))

    def test_lines_naming_the_origins_id_without_a_registry_row_write_private_only(self):
        """An agent its lines name but no registry row of this machine knows stays unregistered: private only."""
        self.git_repo("git@github.com:example-org/unregistered-repo.git")
        ident = session.agent_id_for("https://github.com/example-org/unregistered-repo")
        (self.project / "CLAUDE.md").write_text("<!-- abrain setup v1 -->\n## Knowledge\n- Agent id %s.\n<!-- abrain setup end -->\n" % ident, encoding="utf-8")
        self.assertEqual(self.create_memory([OWNER]), ("allow", ""))
        outcome, reason = self.create_memory([COMPANY_GROUP])
        self.assertEqual(outcome, "deny")
        self.assertIn(ident, reason)
        self.assertIn("/abrain:setup", reason)

    def test_the_four_instruction_files_are_read(self):
        """The hooks read CLAUDE.md, .claude/CLAUDE.md, AGENTS.md and CLAUDE.local.md, as Claude Code does
        (https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md)."""
        self.git_repo("git@github.com:example-org/four-files.git")
        ident = session.agent_id_for("https://github.com/example-org/four-files")
        for name in ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md", "CLAUDE.local.md"):
            with self.subTest(name):
                for other in ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md", "CLAUDE.local.md"):
                    if (self.project / other).exists():
                        (self.project / other).unlink()
                (self.project / name).parent.mkdir(exist_ok=True)
                (self.project / name).write_text("- Agent id %s.\n" % ident, encoding="utf-8")
                self.assertEqual(session.agent_of(str(self.project))["agent_id"], ident)

    def test_a_symlink_loop_gives_no_agent_and_no_error(self):
        """The guard fails closed on any exception: agent_of reads around a link that loops."""
        self.git_repo("git@github.com:example-org/loop.git")
        os.symlink("CLAUDE.md", str(self.project / "CLAUDE.md"))
        self.assertIsNone(session.agent_of(str(self.project))["agent_id"])

    def test_the_abrain_lines_name_the_agent(self):
        # The lines give the agent only when their id is the origin's: the registered
        # id is the computed one.
        self.git_repo("git@github.com:example-org/registered-repo.git")
        registered = session.agent_id_for("https://github.com/example-org/registered-repo")
        company = dict(self.company)
        company["agents"] = dict(company["agents"], **{registered: company["agents"][AGENT_OK]})
        self.write_binding(company)
        (self.project / "AGENTS.md").write_text(
            "<!-- abrain setup v1 -->\n## Knowledge\n- This repository belongs to the company workspace (connection %s).\n"
            "- Agent id %s.\n" % (COMPANY, registered), encoding="utf-8")
        self.assertEqual(self.create_memory([COMPANY_GROUP]), ("allow", ""))
        ds = self.company["databases"]["Projects"]["data_source_id"]
        from fixtures import project
        outcome, _ = self.guard(COMPANY, "notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": project()}]})
        self.assertEqual(outcome, "deny")
        agent = session.agent_of(str(self.project))
        self.assertEqual((agent["agent_id"], agent["connection"]), (registered, COMPANY))  # the older line's connection, still read
        agent = session.agent_of(str(self.project), {COMPANY: company, PERSONAL: self.personal})
        self.assertEqual((agent["agent_id"], agent["connection"]), (registered, COMPANY))  # the binding that holds the agent

    def test_each_machine_finds_its_own_connection(self):
        """The same lines, with no connection name, on two machines whose connections have different names: each start
        text names its own; the binding holding the agent comes first, then the only binding of the lines' side."""
        self.git_repo("git@github.com:example-org/shared-agent.git")
        ident = session.agent_id_for("https://github.com/example-org/shared-agent")
        (self.project / "CLAUDE.md").write_text(
            "<!-- abrain setup v1 -->\n## Knowledge\n- This repository belongs to the company workspace; the abrain start text names this "
            "machine's connection to it.\n- Agent id %s.\n<!-- abrain setup end -->\n" % ident, encoding="utf-8")
        for name in ("notion-work-a", "notion-work-b"):
            with self.subTest(name):
                for child in self.binding_dir.iterdir():
                    child.unlink()
                mine = dict(self.company, connection=name, agents={ident: {"enabled": True, "may_write": ["Tasks"], "page_id": new_id("ab0a")}})
                self.write_binding(mine)
                self.write_binding(self.personal)
                code, out, err = self.run_hook("start.py", {"hook_event_name": "SessionStart", "source": "startup"})
                self.assertEqual(code, 0, err)
                text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
                self.assertIn("This repository's agent is %s, via %s:" % (ident, name), text)
        lone = dict(self.company, connection="notion-lone", agents={})
        found = session.agent_of(str(self.project), {"notion-lone": lone, PERSONAL: self.personal})
        self.assertEqual((found["agent_id"], found["connection"], found["side"]), (ident, "notion-lone", "company"))
        two = session.agent_of(str(self.project), {"notion-lone": lone, "notion-other": dict(lone, connection="notion-other")})
        self.assertIsNone(two["connection"])  # two company bindings, neither holding the agent: none is guessed

    def test_an_agent_updates_its_own_registry_row_with_what_setup_owns(self):
        """Through the guard: a set-up agent's re-run of /abrain:setup updates its own registry row (read in the session, naming its
        id) with the properties setup owns; the scope a person sets (Enabled, May write, Highest level, Access) stays refused to it,
        as does another agent's row."""
        self.git_repo("git@github.com:example-org/registered-repo.git")
        ident = session.agent_id_for("https://github.com/example-org/registered-repo")
        own, other = new_id("ab31"), new_id("ab32")
        company = dict(self.company, agents=dict(self.company["agents"], **{ident: {"enabled": True, "may_write": ["Tasks"], "page_id": own}}))
        self.write_binding(company)
        (self.project / "CLAUDE.md").write_text("<!-- abrain setup v1 -->\n- Agent id %s.\n<!-- abrain setup end -->\n" % ident, encoding="utf-8")
        ds = self.company["databases"]["Agents registry"]["data_source_id"]
        rows = [{"url": "https://app.notion.com/p/%s" % p.replace("-", ""), "Name": n, "Agent id": a, "Kind": "Repository agent", "Enabled": "__YES__",
                 "May write": json.dumps(["Tasks"]), "Person": json.dumps(["user://" + OWNER]), "Workspaces": json.dumps([COMPANY])}
                for p, n, a in ((own, "registered-repo", ident), (other, "other-repo", "abr-0000eeee"))]
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % ds}},
                  as_mcp_content(json.dumps({"results": rows, "has_more": False})))
        setup_owned = {"Name": "registered-repo", "Agent id": ident, "Kind": "Repository agent", "Repository": "https://github.com/example-org/registered-repo",
                       "Person": ["user://" + OWNER], "Workspaces": [COMPANY], "Projects": []}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, own, setup_owned)), ("allow", ""))
        for scope in ({"May write": ["Tasks", "Decisions"]}, {"Highest level": "internal"}, {"Enabled": "__YES__"}, {"Access": [COMPANY_GROUP]}):
            with self.subTest(scope=sorted(scope)):
                outcome, reason = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, own, dict(setup_owned, **scope)))
                self.assertEqual(outcome, "deny")
                self.assertIn("may not write Agents registry", reason)
        outcome, _ = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, other, dict(setup_owned, **{"Agent id": "abr-0000eeee", "Name": "other-repo"})))
        self.assertEqual(outcome, "deny")
        outcome, _ = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, own, dict(setup_owned, **{"Agent id": "abr-0000eeee"})))
        self.assertEqual(outcome, "deny")  # its own row, never another id

    def test_lines_naming_another_repository_are_unregistered(self):
        self.git_repo("git@github.com:example-org/a-fork.git")
        (self.project / "AGENTS.md").write_text("- Agent id %s. Agent memory: on.\n" % AGENT_OK, encoding="utf-8")
        outcome, reason = self.create_memory([COMPANY_GROUP])
        self.assertEqual(outcome, "deny")
        self.assertIn(session.agent_id_for("https://github.com/example-org/a-fork"), reason)


class TestSessionLib(unittest.TestCase):
    def test_agent_id_is_the_same_for_every_spelling_of_the_origin(self):
        forms = ["git@github.com:Example-Org/Some-Repo.git", "https://github.com/Example-Org/Some-Repo.git",
                 "https://user@github.com/example-org/some-repo", "ssh://git@github.com/Example-Org/Some-Repo.git",
                 "ssh://git@github.com:22/example-org/some-repo/", "https://GitHub.com/Example-Org/Some-Repo"]
        ids = {session.agent_id_for(f) for f in forms}
        self.assertEqual(len(ids), 1, ids)
        self.assertRegex(ids.pop(), r"^abr-[0-9a-f]{8}$")
        self.assertEqual(session.normalize_origin("git@github.com:Example-Org/Some-Repo.git"), "github.com/example-org/some-repo")
        self.assertIsNone(session.agent_id_for(""))
        self.assertIsNone(session.agent_id_for("/local/path/without/host"))

    def test_worktree_points_to_the_common_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main"
            (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
            (main / ".git" / "config").write_text('[remote "origin"]\n\turl = https://github.com/example-org/r.git\n', encoding="utf-8")
            (main / ".git" / "worktrees" / "wt" / "commondir").write_text("../..\n", encoding="utf-8")
            tree = Path(tmp) / "wt"
            tree.mkdir()
            (tree / ".git").write_text("gitdir: %s\n" % (main / ".git" / "worktrees" / "wt"), encoding="utf-8")
            ident = session.agent_id_for("https://github.com/example-org/r")
            self.assertEqual(session.agent_of(str(tree))["origin_id"], ident)
            self.assertIsNone(session.agent_of(str(tree))["agent_id"])  # no lines, no agent
            (tree / "AGENTS.md").write_text("- Agent id %s.\n" % ident, encoding="utf-8")
            self.assertEqual(session.agent_of(str(tree))["agent_id"], ident)

    def test_parse_fetch_reads_the_page_not_its_children(self):
        page, ds = new_id("1234"), new_id("5678")
        found = session.parse_fetch(as_mcp_content(fetch_envelope(page, ds, {"Title": "x", "Access": json.dumps([OWNER])})))
        self.assertEqual(len(found), 1)
        page_id, entry = found[0]
        self.assertEqual(page_id, checks.normalize_id(page))
        self.assertEqual(entry["data_source_id"], checks.normalize_id(ds))
        self.assertNotIn("url", entry["properties"])
        self.assertTrue(entry["complete"])
        self.assertEqual(session.parse_fetch("plain text"), [])
        self.assertEqual(len(entry["children"]), 1)  # the pages its content lists, for the wiki's sake; never read as rows
        envelope = fetch_envelope(page, ds, {"Title": "x"})
        self.assertEqual(session.parse_fetch(envelope), session.parse_fetch([{"type": "text", "text": envelope}]))

    def test_marker_names(self):
        self.assertEqual(session.marker_for_skill("/abrain:module"), "schema")
        self.assertEqual(session.marker_for_skill("abrain:build-workspace"), "schema")
        self.assertIsNone(session.marker_for_skill("abrain:remember"))
        self.assertIsNone(session.marker_for_skill("other-plugin:module"))

    def test_binding_folder_precedence(self):
        self.assertEqual(session.binding_folder({"ABRAIN_BINDING_PATH": "/a", "CLAUDE_PLUGIN_OPTION_BINDING_PATH": "/b"}), Path("/a"))
        self.assertEqual(session.binding_folder({"CLAUDE_PLUGIN_OPTION_BINDING_PATH": "/b"}), Path("/b"))
        self.assertEqual(session.binding_folder({}), Path(os.path.expanduser("~/.config/abrain")))

    def test_the_manifest_names_no_connection(self):
        """One option, the binding folder; the connections are those bound here."""
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["userConfig"]
        self.assertEqual(sorted(manifest), ["binding_path"])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(session.bound_connections({"ABRAIN_BINDING_PATH": tmp}), [])
            (Path(tmp) / "any-name.json").write_text(json.dumps({"connection": "any-name", "pack": "company"}), encoding="utf-8")
            (Path(tmp) / "broken.json").write_text("[1]", encoding="utf-8")
            self.assertEqual(session.bound_connections({"ABRAIN_BINDING_PATH": tmp}), ["any-name", "broken"])

    def test_binding_named_after_its_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "a.json").write_text(json.dumps({"connection": "b", "pack": "company"}), encoding="utf-8")
            (folder / "c.json").write_text(json.dumps([1]), encoding="utf-8")
            (folder / "d.json").write_text(json.dumps({"pack": "personal"}), encoding="utf-8")
            found, errors = session.load_bindings(folder)
            self.assertEqual(sorted(found), ["d"])
            self.assertEqual(sorted(errors), ["a", "c"])
            self.assertEqual(session.load_bindings(folder / "missing"), ({}, {}))


class TestHistoryPagesInTheSession(HookCase):
    """The bound on an entity page: the session's cache marks a history page ``history``, never
    ``wiki``, and counts the ④ lines it holds from its fetch, its creation and each insert."""

    TITLE = "History — Example shop (1)"
    PROJECT = {"Name": "Example shop", "Kind": "Client project", "Status": "Active", "Access": json.dumps([OWNER])}

    def setUp(self):
        super().setUp()
        self.history_id, self.knowledge_id = new_id("4a4a"), new_id("4b4b")

    def tag(self, page_id, title):
        return '<page url="https://app.notion.com/p/%s">%s</page>' % (page_id.replace("-", ""), title)

    def fetch_subject(self):
        ds = self.company["databases"]["Projects"]["data_source_id"]
        content = "## ① Current state\nSigned.\n## ② Knowledge\n%s\n## ③ Related\n## ④ History\n%s" % (
            self.tag(self.knowledge_id, "Billing"), self.tag(self.history_id, self.TITLE))
        self.post(COMPANY, "notion-fetch", {"id": ROW}, as_mcp_content(fetch_envelope(ROW, ds, self.PROJECT, content=content)))

    def fetch_history(self, page_id, count, title=None):
        content = "\n\n".join([HISTORY_LINE] * count)
        self.post(COMPANY, "notion-fetch", {"id": page_id}, as_mcp_content(page_envelope(page_id, title or self.TITLE, content)))

    def entry(self, page_id):
        return session.known_row(self.session_id, COMPANY, page_id, self.env())

    def append(self, page_id, content=HISTORY_LINE, **extra):
        return dict({"page_id": page_id, "command": "insert_content", "content": content, "position": {"type": "end"}}, **extra)

    def test_a_page_listed_under_its_entity_by_the_history_title_is_a_history_page(self):
        self.fetch_subject()
        history, knowledge = self.entry(self.history_id), self.entry(self.knowledge_id)
        self.assertTrue(history["history"])
        self.assertFalse(history["wiki"])
        self.assertIsNone(history["history_lines"])  # listed, its own lines not read yet
        self.assertTrue(knowledge["wiki"])
        self.assertFalse(knowledge["history"])
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.append(self.history_id))
        self.assertEqual(outcome, "deny")
        self.assertIn("Timeline / Evidence row", reason)
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", {"parent": {"page_id": self.knowledge_id},
                                                                     "pages": [{"properties": {"title": "Annex"}, "content": "No sources."}]})[0], "deny")

    def test_the_hosted_tools_ruled_on_their_target_through_the_hook(self):
        """The hook looks up the page a tool names in what the session read (``checks.target_ids``), with no
        write skill needed for the tools ruled on their target alone; a page never read is refused until fetched."""
        restore = lambda page: {"page": page, "time": "2026-12-01T10:00:00Z"}  # noqa: E731
        outcome, reason = self.guard(COMPANY, "notion-restore-version", restore(self.history_id), loaded=False)
        self.assertEqual(outcome, "deny")
        self.assertIn("was not read in this session", reason)  # nothing read yet: fail closed
        self.fetch_subject()
        for page, words in ((ROW, "is an entity page"), (self.history_id, "is an older history page")):
            with self.subTest(page):
                outcome, reason = self.guard(COMPANY, "notion-restore-version", restore(page), loaded=False)
                self.assertEqual(outcome, "deny")
                self.assertIn(words, reason)
                self.assertNotIn("write skills", reason)
                self.assertEqual(self.guard(COMPANY, "notion-delete-pages", {"page_ids": [page]})[0], "deny")
                self.assertEqual(self.guard(COMPANY, "notion-convert-page-to-skill", {"page_url": "https://app.notion.com/p/%s" % page.replace("-", "")},
                                            loaded=False)[0], "deny")
        self.assertIn("was not read", self.guard(COMPANY, "notion-restore-version", restore(self.knowledge_id), loaded=False)[1])  # listed alone
        self.post(COMPANY, "notion-fetch", {"id": self.knowledge_id}, as_mcp_content(page_envelope(self.knowledge_id, "Billing", "Text.")))
        self.assertEqual(self.guard(COMPANY, "notion-restore-version", restore(self.knowledge_id), loaded=False), ("allow", ""))  # a knowledge page
        self.assertEqual(self.guard(COMPANY, "notion-delete-pages", {"page_ids": [self.knowledge_id]}), ("allow", ""))
        outcome, reason = self.guard(COMPANY, "notion-delete-pages", {"page_ids": [self.knowledge_id]}, loaded=False, session_id="a-session-with-no-skill")
        self.assertEqual(outcome, "deny")
        self.assertIn("write skills", reason)  # a delete is still one of the brain's writes
        self.assertEqual(self.guard(COMPANY, "notion-spawn-session", {"agent_url": "agent://x/y", "initial_message": "x"}, loaded=False),
                         ("allow", ""))  # not refused, and not in the matcher
        self.assertEqual(self.guard("Notion", "notion-restore-version", restore(new_id("4c4c")), loaded=False), ("allow", ""))  # no binding

    def test_a_database_outside_the_brain_counts_as_read_once_fetched(self):
        """The rows' cache keeps pages only: a database the session fetched whole is recorded apart (``session.database_read``),
        so a restore or a move of a database that is not the brain's is not refused for ever as unread."""
        database, ds = new_id("4d4d"), new_id("4e4e")
        restore = {"page": database, "time": "2026-12-01T10:00:00Z"}
        move = {"page_or_database_ids": [database], "new_parent": {"page_id": ROW}}
        self.assertEqual(self.guard(COMPANY, "notion-restore-version", restore, loaded=False)[0], "deny")
        self.post(COMPANY, "notion-fetch", {"id": database},
                  as_mcp_content(fake_notion_mcp.database_text(database, ds, "Reading list", {"Name": {"type": "title"}})))
        self.assertTrue(session.database_read(self.session_id, COMPANY, ds, self.env()))
        self.assertEqual(self.guard(COMPANY, "notion-restore-version", restore, loaded=False), ("allow", ""))
        self.fetch_subject()  # the new parent, read
        self.assertEqual(self.guard(COMPANY, "notion-move-pages", move), ("allow", ""))
        brain = self.company["databases"]["Projects"]["database_id"]
        self.assertEqual(self.guard(COMPANY, "notion-restore-version", {"page": brain, "time": "2026-12-01T10:00:00Z"}, loaded=False)[0], "deny")

    def test_the_lines_are_counted_from_the_fetch_then_from_each_insert(self):
        self.fetch_subject()
        self.fetch_history(self.history_id, 49)
        self.assertEqual(self.entry(self.history_id)["history_lines"], 49)
        insert = self.append(self.history_id)
        self.assertEqual(self.guard(COMPANY, "notion-update-page", insert), ("allow", ""))
        self.post(COMPANY, "notion-update-page", insert, json.dumps({"page_id": self.history_id}))
        self.assertEqual(self.entry(self.history_id)["history_lines"], 50)
        outcome, reason = self.guard(COMPANY, "notion-update-page", insert)
        self.assertEqual(outcome, "deny")
        self.assertIn("Timeline / Evidence row", reason)
        self.assertNotIn("« History — Example shop (2) »", reason)  # no next history page is taught
        self.fetch_subject()  # read again: the page stays a history page, its count kept
        self.assertTrue(self.entry(self.history_id)["history"])
        self.assertFalse(self.entry(self.history_id)["wiki"])
        self.assertEqual(self.entry(self.history_id)["history_lines"], 50)
        rewrite = {"page_id": self.history_id, "command": "replace_content", "new_str": HISTORY_LINE}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", rewrite)[0], "deny")

    def test_a_history_page_fetched_alone_is_known_by_its_title(self):
        """A page under a page shows no parent in its fetch (its ancestor path is empty), so the
        title alone marks it: the stricter guess."""
        alone = new_id("4c4c")
        self.fetch_history(alone, 3, "History — Example shop (4)")
        entry = self.entry(alone)
        self.assertTrue(entry["history"])
        self.assertEqual(entry["history_lines"], 3)
        # One form only: the former French title marks no history page.
        french = new_id("4f4f")
        self.fetch_history(french, 3, "Historique — Example shop (5)")
        self.assertFalse(self.entry(french)["history"])
        # The whole shape is required, its em dash and its number.
        for title in ("History — early days", "History - early days"):
            page = new_id("4a5a" if "—" in title else "4a5b")
            self.post(COMPANY, "notion-fetch", {"id": page}, as_mcp_content(page_envelope(page, title, "Text.")))
            self.assertFalse(self.entry(page)["history"], title)
        other = new_id("4d4d")
        self.post(COMPANY, "notion-fetch", {"id": other}, as_mcp_content(page_envelope(other, "Meeting notes", "Text.")))
        self.assertFalse(self.entry(other)["history"])

    def test_a_history_page_the_session_creates(self):
        self.fetch_subject()
        made = new_id("4e4e")
        create = {"parent": {"page_id": ROW}, "pages": [{"properties": {"title": "History — Example shop (2)"}, "content": HISTORY_LINE}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", create), ("allow", ""))
        self.post(COMPANY, "notion-create-pages", create, json.dumps({"pages": [{"id": made, "url": "https://app.notion.com/p/" + made.replace("-", "")}]}))
        entry = self.entry(made)
        self.assertTrue(entry["history"])
        self.assertFalse(entry["wiki"])
        self.assertEqual(entry["history_lines"], 1)
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.append(made)), ("allow", ""))
        prose = {"parent": {"page_id": ROW}, "pages": [{"properties": {"title": "History — Example shop (3)"}, "content": "Prose."}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", prose)[0], "deny")

    def test_an_insert_in_the_background_forgets_the_count(self):
        self.fetch_subject()
        self.fetch_history(self.history_id, 10)
        background = self.append(self.history_id, allow_async=True)
        self.post(COMPANY, "notion-update-page", background, json.dumps({"object": "async_task", "id": "task_" + "0" * 32, "status": "queued"}))
        self.assertIsNone(self.entry(self.history_id)["history_lines"])
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.append(self.history_id))
        self.assertEqual(outcome, "deny")
        self.assertIn("Timeline / Evidence row", reason)

    def test_parse_fetch_gives_the_children_s_titles_and_the_lines(self):
        page = new_id("4f4f")
        found = session.parse_fetch(as_mcp_content(page_envelope(page, self.TITLE, HISTORY_LINE + "<br />" + HISTORY_LINE + "\n\n" + HISTORY_LINE)))
        self.assertEqual(found[0][1]["history_lines"], 3)
        # Every paragraph of a history page counts toward its cap, a line in another form too: a count never runs low.
        found = session.parse_fetch(as_mcp_content(page_envelope(page, self.TITLE, HISTORY_LINE + "\n\nA line Notion shows in another form\n<empty-block/>")))
        self.assertEqual(found[0][1]["history_lines"], 2)
        ds = self.company["databases"]["Projects"]["data_source_id"]
        found = session.parse_fetch(as_mcp_content(fetch_envelope(ROW, ds, self.PROJECT, content=self.tag(self.history_id, self.TITLE))))
        titles = found[0][1]["child_titles"]
        self.assertEqual(titles[checks.normalize_id(self.history_id)], self.TITLE)


class TestAPageSeenOnlyAsAStub(HookCase):
    """A fetch the model saw as a stub: its page is marked
    ``stub`` until a fetch returns it whole, and the guard refuses to replace it whole. A PostToolUse
    hook gets the tool's own output (https://code.claude.com/docs/en/hooks#posttoolbatch-input): the
    token-limit wording as text, the "Output too large" one as the whole result, over 50,000
    characters. Reading the saved file back feeds the
    guard's other checks; it is never a read of the page, whose compiled truth alone is rewritten, quoted whole."""

    TITLE = "History — Example shop (1)"
    PROJECT = {"Name": "Example shop", "Kind": "Client project", "Status": "Active", "Access": json.dumps([OWNER])}
    EDIT = {"page_id": ROW, "command": "update_content", "content_updates": [{"old_str": "Signed.", "new_str": "Delivered."}]}

    def setUp(self):
        super().setUp()
        base = Path(self.tmp.name) / "projects" / "folder"
        self.results = base / "another-session-id" / "tool-results"
        self.results.mkdir(parents=True)
        self.transcript = base / "session.jsonl"
        self.transcript.write_text("", encoding="utf-8")
        self.ds = self.company["databases"]["Projects"]["data_source_id"]

    def entity(self, size=0):
        """The entity's fetch as the tool returns it, padded under ② to about ``size`` characters."""
        content = "## ① Current state\nSigned.\n## ② Knowledge\n%s\n## ③ Related\n## ④ History" % ("Old text. " * (size // 10))
        return fetch_envelope(ROW, self.ds, self.PROJECT, content=content)

    def token_limit(self, path, characters=57182):
        return ("Error: result (%s characters) exceeds maximum allowed tokens. Output has been saved to %s.\n"
                "Format: JSON with schema: {metadata: {type: string}, title: string, url: string, text: string}\n" % ("{:,}".format(characters), path))

    def too_large(self, path, preview):
        return ("<persisted-output>\nOutput too large (57.8KB). Full output saved to: %s\n\nPreview (first 2KB):\n%s\n...\n</persisted-output>"
                % (path, preview[:2000]))

    def saved(self, text, name="mcp-notion-fetch-1.txt"):
        path = self.results / name
        path.write_text(text, encoding="utf-8")
        return path

    def post_fetch(self, page_id, response):
        payload = {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                   "tool_input": {"id": "https://app.notion.com/p/%s" % page_id.replace("-", "")},
                   "tool_response": response, "transcript_path": str(self.transcript)}
        code, _out, err = self.run_hook("observe.py", payload)
        self.assertEqual(code, 0, err)

    def stub(self, page_id=ROW):
        return session.stub_of(self.session_id, COMPANY, page_id, self.env())

    def test_the_token_limit_wording_marks_the_page_and_the_file_feeds_the_other_checks(self):
        self.post_fetch(ROW, as_mcp_content(self.entity()))
        self.assertIsNone(self.stub())
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.EDIT), ("allow", ""))
        self.post_fetch(ROW, self.token_limit(self.saved(self.entity())))
        self.assertEqual(self.stub()["wording"], "token-limit")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.EDIT), ("allow", ""))
        known = session.known_row(self.session_id, COMPANY, ROW, self.env())
        self.assertEqual(known["database"], "Projects")                       # what the file holds, for the other checks
        under = {"parent": {"page_id": ROW}, "pages": [{"properties": {"title": self.TITLE}, "content": HISTORY_LINE}]}
        whole = session.known_row(self.session_id, COMPANY, ROW, self.env())
        stubbed = self.guard(COMPANY, "notion-create-pages", under)
        self.post_fetch(ROW, as_mcp_content(self.entity()))
        self.assertEqual(stubbed, self.guard(COMPANY, "notion-create-pages", under))  # a page under it: as under any other
        self.assertEqual(whole["database"], "Projects")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_properties",
                                                                     "properties": {"Status": "Done"}}), ("allow", ""))

    def test_the_too_large_wording_reaches_the_hook_as_the_whole_result(self):
        """Then a later whole fetch lifts the mark."""
        big = self.entity(size=52000)
        self.assertGreater(len(big), 50000)
        self.post_fetch(ROW, big)
        self.assertEqual(self.stub()["wording"], "over-limit")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.EDIT), ("allow", ""))
        self.post_fetch(ROW, self.entity(size=30000))
        self.assertIsNone(self.stub())
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.EDIT), ("allow", ""))

    def test_the_too_large_wording_as_text_is_a_stub_too(self):
        self.post_fetch(ROW, self.too_large(self.saved(self.entity()), self.entity()))
        self.assertEqual(self.stub()["wording"], "too-large")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.EDIT), ("allow", ""))

    def test_a_file_the_hook_cannot_read(self):
        """Known from an earlier read, the page takes an edit; never read back, nothing is known of it."""
        self.post_fetch(ROW, as_mcp_content(self.entity()))
        self.post_fetch(ROW, self.token_limit(self.results / "gone.txt"))
        self.assertIsNotNone(self.stub())
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.EDIT), ("allow", ""))
        never = new_id("5a5a")
        self.post_fetch(never, self.token_limit(self.results / "gone-too.txt"))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", dict(self.EDIT, page_id=never))[0], "deny")

    def rewrite(self, old="## ① Current state\nSigned.", new="## ① Current state\nDelivered on 3 July 2026.", **update):
        return {"page_id": ROW, "command": "update_content", "content_updates": [dict({"old_str": old, "new_str": new}, **update)]}

    def test_the_compiled_truth_of_a_page_too_long_is_rewritten_from_the_saved_file(self):
        """Quoted whole, as the file holds it, it was read: that section alone is rewritten, and again after a first time."""
        for response in (self.token_limit(self.saved(self.entity())), self.too_large(self.saved(self.entity()), self.entity()), self.entity(size=52000)):
            with self.subTest(response[:40]):
                self.post_fetch(ROW, response)
                self.assertIsNotNone(self.stub())
                self.assertEqual(self.guard(COMPANY, "notion-update-page", self.rewrite()), ("allow", ""))
        self.post(COMPANY, "notion-update-page", self.rewrite(), as_mcp_content(json.dumps({"page_id": ROW})))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.rewrite(
            old="## ① Current state\nDelivered on 3 July 2026.", new="## ① Current state\nInvoiced.")), ("allow", ""))

    def test_the_other_rules_hold_on_a_page_too_long(self):
        self.post_fetch(ROW, self.token_limit(self.saved(self.entity())))
        head = "## ① Current state\n"
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.rewrite(new=head + "x" * 2100))
        self.assertEqual(outcome, "deny")
        self.assertIn("cut at least 52 bytes", reason)
        outcome, reason = self.guard(COMPANY, "notion-update-page", {"page_id": ROW, "command": "replace_content", "new_str": head + "Delivered."})
        self.assertEqual(outcome, "deny")
        self.assertIn("replace_content would erase", reason)

    def test_the_preview_is_never_a_read(self):
        """The 2 KB preview of a short history page holds its head and a few lines: they are never
        taken for the page, nor its count of lines."""
        page = new_id("5b5b")
        whole = page_envelope(page, self.TITLE, "\n\n".join([HISTORY_LINE] * 40))
        self.post_fetch(page, self.too_large(self.results / "gone.txt", whole))
        self.assertIsNone(session.known_row(self.session_id, COMPANY, page, self.env()))
        self.assertIsNotNone(self.stub(page))
        insert = {"page_id": page, "command": "insert_content", "content": HISTORY_LINE, "position": {"type": "end"}}
        outcome, reason = self.guard(COMPANY, "notion-update-page", insert)
        self.assertEqual(outcome, "deny")

    def test_a_stubbed_history_page_takes_a_line(self):
        page = new_id("5c5c")
        self.post_fetch(ROW, as_mcp_content(fetch_envelope(ROW, self.ds, self.PROJECT, content='<page url="https://app.notion.com/p/%s">%s</page>' % (
            page.replace("-", ""), self.TITLE))))  # its entity lists it: it is in no wiki
        self.post_fetch(page, as_mcp_content(page_envelope(page, self.TITLE, "\n\n".join([HISTORY_LINE] * 10))))
        insert = {"page_id": page, "command": "insert_content", "content": HISTORY_LINE, "position": {"type": "end"}}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", insert), ("allow", ""))
        self.post_fetch(page, self.token_limit(self.saved(page_envelope(page, self.TITLE, "\n\n".join([HISTORY_LINE] * 10)), "h.txt")))
        known = session.known_row(self.session_id, COMPANY, page, self.env())
        self.assertEqual((known["history"], known["history_lines"]), (True, 10))  # the file feeds the cap's count
        self.assertEqual(self.guard(COMPANY, "notion-update-page", insert), ("allow", ""))


class TestAPersonsOwnPage(HookCase):
    """On a page a person wrote, a session proposes its change as a Notion suggested edit, which they accept or refuse
    (https://developers.notion.com/guides/mcp/tools-comments-reference, "Suggest edits"). Every case goes through the hooks: the
    mark is read from the page's fetch."""
    PAGE = new_id("5a5a")
    TEXT = "Deliveries leave on Tuesday.\n## Sources\n- https://example.org/call\n"

    def read(self, mark, page=None, wiki=True, text=None):
        """The page as its fetch gives it, under an entity's row (``wiki``) or on its own."""
        page = page or self.PAGE
        if wiki:
            listed = '<page url="https://app.notion.com/p/%s">Marlow Bakery, my notes</page>' % page.replace("-", "")
            self.post(COMPANY, "notion-fetch", {"id": ROW}, as_mcp_content(fetch_envelope(
                ROW, self.company["databases"]["Organizations"]["data_source_id"], {"Name": "Marlow Bakery"}, content=listed)))
        self.post(COMPANY, "notion-fetch", {"id": page}, as_mcp_content(page_envelope(
            page, "Marlow Bakery, my notes", (text or self.TEXT) + mark, path="Example / Marlow Bakery")))
        self.assertEqual(bool(session.known_row(self.session_id, COMPANY, page, self.env())["wiki"]), wiki)

    def direct(self, page=None):
        return {"page_id": page or self.PAGE, "command": "update_content", "content_updates": [{"old_str": "on Tuesday", "new_str": "on Thursday"}]}

    def suggestion(self, **over):
        return dict({"page_id": self.PAGE, "old_text": "on Tuesday", "new_text": "on Thursday"}, **over)

    def suggest(self, **over):
        return self.guard(COMPANY, "notion-create-suggested-edit", self.suggestion(**over))

    def test_a_direct_edit_is_refused_and_the_suggestion_it_names_passes(self):
        for wiki in (True, False):
            for mark in ("Written by: Person", "**Written by:** Person", "Written by: Person\n<page url=\"https://app.notion.com/p/%s\">Annex</page>" % ("c" * 32)):
                with self.subTest(wiki=wiki, mark=mark):
                    page = self.PAGE if wiki else new_id("5e5e")
                    self.read(mark, page=page, wiki=wiki)
                    outcome, reason = self.guard(COMPANY, "notion-update-page", self.direct(page))
                    self.assertEqual(outcome, "deny")
                    for words in ("Marlow Bakery, my notes", "a person's own page", "notion-create-suggested-edit", "old_text copied exactly from the fetch",
                                  "new_text", "the page's link", "notion-create-comment"):
                        self.assertIn(words, reason)
                    self.assertEqual(self.suggest(page_id=page), ("allow", ""))

    def test_a_clients_page_in_a_recorded_wiki(self):
        """A page at the top of a wiki, whose fetch names the wiki by its database address or by its data source."""
        delivery, wiki_page = new_id("d1d1"), new_id("d1d2")
        self.company = dict(self.company, wikis={"Delivery & Clients": {"page_id": wiki_page, "data_source_id": delivery}})
        self.write_binding(self.company)
        for page, parent in ((new_id("d1d4"), '<parent-database url="https://app.notion.com/p/%s"/>' % wiki_page.replace("-", "")),
                             (new_id("d1d5"), '<parent-data-source url="collection://%s"/>' % delivery)):
            with self.subTest(parent):
                fetched = page_envelope(page, "Marlow Bakery", self.TEXT + "Written by: Person").replace(
                    "<ancestor-path>\\n", "<ancestor-path>\\n" + json.dumps(parent)[1:-1] + "\\n")
                self.assertIn("parent-data", fetched)
                self.post(COMPANY, "notion-fetch", {"id": page}, as_mcp_content(fetched))
                self.assertTrue(session.known_row(self.session_id, COMPANY, page, self.env())["wiki"])
                self.assertIn("a person's own page", self.guard(COMPANY, "notion-update-page", self.direct(page))[1])
                self.assertEqual(self.suggest(page_id=page), ("allow", ""))

    def test_every_way_to_change_its_text_or_title_is_refused(self):
        self.read("Written by: Person")
        for call in ({"command": "replace_content", "new_str": self.TEXT + "Written by: Agent"}, {"command": "insert_content", "content": "A line."},
                     {"command": "apply_template", "template_id": new_id("5b5b")}, {"command": "update_properties", "properties": {"title": "Marlow"}},
                     {"command": "update_properties", "is_skill": True}):
            with self.subTest(call["command"]):
                outcome, reason = self.guard(COMPANY, "notion-update-page", dict(call, page_id=self.PAGE))
                self.assertEqual(outcome, "deny")
                self.assertIn("notion-create-suggested-edit", reason)
        # What a suggestion cannot carry stays as it was: a wiki page's select, a verification a person asked for.
        for call in ({"command": "update_properties", "properties": {"Status": "Archived"}}, {"command": "update_verification", "verification_status": "verified"}):
            self.assertEqual(self.guard(COMPANY, "notion-update-page", dict(call, page_id=self.PAGE)), ("allow", ""))

    def test_a_suggestion_is_held_to_the_checks_of_a_write(self):
        outcome, reason = self.suggest()
        self.assertEqual(outcome, "deny")
        self.assertIn("was not read in this session", reason)
        self.assertIn("was not read in this session", self.suggest(property_name="title", old_text="my notes", new_text="notes")[1])
        self.read("Written by: Person")
        secret = "password: Zx9!kq27Lm"
        for over in ({"new_text": secret}, {"comment": "It was " + secret}, {"mode": "insert_after", "new_text": secret},
                     {"property_name": "title", "old_text": "my notes", "new_text": secret}):
            with self.subTest(sorted(over)):
                outcome, reason = self.suggest(**over)
                self.assertEqual(outcome, "deny")
                self.assertNotIn("Zx9!kq27Lm", reason)
        for over in ({"comment": "From the call of 12-12-2026."}, {"mode": "insert_after", "new_text": "They ring first."}, {"new_text": ""},
                     {"property_name": "title", "old_text": "my notes", "new_text": "notes"}):
            self.assertEqual(self.suggest(**over), ("allow", ""), over)
        for over in ({"old_text": "Written by: Person", "new_text": "Written by: Agent"}, {"old_text": "Written by: Person", "new_text": ""}):
            self.assertIn("says who made it", self.suggest(**over)[1])  # the mark is theirs, in a suggestion as well
        outcome, reason = self.guard(COMPANY, "notion-create-suggested-edit", self.suggestion(), loaded=False, session_id="a-session-with-no-skill")
        self.assertIn("write skills", reason)

    def test_a_suggestion_on_a_record_kept_as_written_is_refused(self):
        """A suggestion is no way round the rules of the agents' own rows."""
        self.fetch(COMPANY, ROW, "Memory", memory())
        self.assertEqual(self.suggest(page_id=ROW)[0], "deny")

    def test_a_session_never_accepts(self):
        self.read("Written by: Person")
        for action, expected in (("accept", "deny"), ("reject", "allow")):
            call = {"suggested_edit_url": "discussion://%s/%s/%s" % (self.PAGE, new_id("5c5c"), new_id("5d5d")), "action": action}
            self.assertEqual(self.guard(COMPANY, "notion-resolve-suggested-edit", call, loaded=False)[0], expected)

    def test_the_other_pages_take_a_direct_edit(self):
        """An agent's page, an import's, a page with no mark, and the rows a person owns but agents keep up to date."""
        for mark in ("Written by: Agent", "Written by: Import", "", "Marlow said the label is written by: person or agent, never both."):
            with self.subTest(mark):
                self.read(mark)
                self.assertEqual(self.guard(COMPANY, "notion-update-page", self.direct()), ("allow", ""))
        self.fetch(COMPANY, ROW, "Organizations", {"Name": "Marlow Bakery", "Relationship": ["Customer"], "Status": "Active", "Written by": "Person",
                                                   "Sensitive": "None", "Access": json.dumps([OWNER])})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.direct(ROW)), ("allow", ""))
        row = new_id("5f5f")
        self.fetch(COMPANY, row, "Tasks", task(**{"Written by": "Person"}))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, row, {"Status": "Done", "date:Done on:start": "2026-12-14"})), ("allow", ""))

    def test_a_wiki_page_with_no_mark_is_not_replaced_whole(self):
        whole = {"page_id": self.PAGE, "command": "replace_content", "new_str": self.TEXT + "Written by: Agent"}
        self.read("")
        outcome, reason = self.guard(COMPANY, "notion-update-page", whole)
        self.assertEqual(outcome, "deny")
        self.assertIn("may be a person's", reason)
        self.read("Written by: Agent")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", whole), ("allow", ""))

    def test_the_latest_fetch_decides(self):
        self.read("")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.direct()), ("allow", ""))
        self.read("Written by: Person")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.direct())[0], "deny")


class TestStartTexts(HookCase):
    """The start-up text: a map, never an order, of memory model v3 in GBrain's words, within the
    tested bound of 2,700 characters; the detail is the Brain manual's bootstrap page and reference/lookup.md."""
    AGENT = {"agent_id": "abr-0123abcd", "connection": COMPANY}
    ENTITIES = {COMPANY: ["Projects", "People", "Organizations"], PERSONAL: ["Dossiers", "People", "Organizations"]}

    def text(self, *connections):
        both = {COMPANY: dict(self.company, pages=dict(self.company["pages"], bootstrap={"page_id": new_id("b007")})), PERSONAL: self.personal}
        return " ".join(starttext.session_text({c: both[c] for c in connections or (COMPANY,)}, {}, self.AGENT, self.ENTITIES).split())

    def test_a_proposed_decision_is_said_to_wait(self):
        self.assertIn("Decisions (the register: Status, Scope and Why; Proposed waits;", self.text(COMPANY))

    def test_the_tested_bound(self):
        self.assertLessEqual(len(starttext._SESSION_ORDERS), 2700)
        self.assertLess(len(starttext._SUBAGENT_ORDERS), 1000)

    def test_under_the_limit_in_the_worst_case(self):
        long = "x" * 2000
        many = {COMPANY: dict(self.company, perimeter=long), PERSONAL: dict(self.personal, perimeter=long),
                "notion-third-test": dict(self.company, connection="notion-third-test", perimeter=long)}
        for render in (starttext.session_text, starttext.subagent_text):
            for case in ({"bindings": many, "errors": {"notion-broken": "x"}}, {"bindings": {}, "errors": {}},
                         {"bindings": {COMPANY: self.company, PERSONAL: self.personal}, "errors": {}}):
                with self.subTest(render=render.__name__, case=sorted(case["bindings"])):
                    text = render(case["bindings"], case["errors"], self.AGENT)
                    statements = "\n".join(line for line in text.split("\n") if not line.startswith("  "))
                    self.assertLess(len(statements), starttext.LIMIT)
                    self.assertTrue(text.startswith("abrain: ") if (case["bindings"] or render is starttext.session_text) else text == "", text[:80])
                    self.assertLess(len(render(case["bindings"], case["errors"], self.AGENT, self.ENTITIES)), 10000)

    def test_the_v3_layout_in_gbrains_words(self):
        """The entity pages and their compiled truth, the timeline, decisions, facts and takes
        as rows linked to them, the documents, the wikis, the bootstrap page, native
        memory for the person; GBrain's words, each v3 database named once beside its GBrain word."""
        layout = self.text()[:self.text().index("Where answers sit")]
        for words in ("follows GBrain's model", "An entity has one entity page, a row of its database", "Concepts for offers, tools, terms",
                      "its compiled truth (under 2 KB) say where it stands", "the views at its foot are not in a fetch",
                      "Rows linked to it: Decisions (the register", "Timeline / Evidence (the timeline:",
                      "never edited", "past Valid until, over", "Documents (each with its state)", "Facts & Beliefs (Kind fact, take, bet or hunch; Active from Valid from to Valid to, or Superseded)",
                      "Meetings and Sources: the evidence", "Lasting knowledge: the wikis", "the Brain manual's Bootstrap index lists every base",
                      "Notion's own memory is a person's context, never authority on an entity"):
            self.assertIn(words, layout)
        for gone in ("①", "②", "③", "④", "Memory archive", "history pages", "Products", "Glossary", "subject", "Agent Memory"):
            self.assertNotIn(gone, self.text())

    def test_only_what_the_bound_workspaces_have_is_said(self):
        """A workspace with no Bootstrap index recorded, and none of an old import's columns: neither is named, to a session or a subagent."""
        fresh = dict(self.company, modules=["crm", "content", "wiki"])
        for render in (starttext.session_text, starttext.subagent_text):
            text = render({COMPANY: fresh}, {}, self.AGENT)
            for gone in ("Bootstrap index", "Imported", "imported decision"):
                self.assertNotIn(gone, text)
            self.assertIn("lasting knowledge", text.lower())
            for other in (dict(fresh, modules=["import"]), dict(fresh, pages={"bootstrap": {"page_id": new_id("b007")}})):  # one of the two workspaces has it
                self.assertNotEqual(render({COMPANY: fresh, PERSONAL: dict(other, connection=PERSONAL)}, {}, self.AGENT).count("mported") + render(
                    {COMPANY: fresh, PERSONAL: dict(other, connection=PERSONAL)}, {}, self.AGENT).count("Bootstrap index"), 0)

    def test_the_reading_of_imported_statuses(self):
        """Timeline's Status is the old system's value, history; an empty Decisions Status beside Imported status is an
        imported decision not yet reviewed."""
        text = self.text()
        self.assertIn("Imported status is history", text)  # 3.0.6: the contract applied
        self.assertIn("an empty Status beside Imported status: an imported decision not yet reviewed", text)
        self.assertIn("Decisions (the register: Status, Scope and Why;", text)

    def test_the_scoped_read_sentence_and_its_switch(self):
        """GBrain's entity-scoped facts, as information; ABRAIN_SCOPED_READ=off leaves the sentence out."""
        # One case's reason is never another's, and a session that answers loads no skill: the start text has to say it.
        # Another entity's decision is read with its Scope and Why, to understand it; the person is asked.
        sentence = ("Another entity's decision or reason is context, read with its Scope and Why, never the answer here: when it seems "
                    "to fit, the person is asked.")
        self.assertEqual(self.text().count(sentence), 1)
        old = os.environ.get("ABRAIN_SCOPED_READ")
        os.environ["ABRAIN_SCOPED_READ"] = "off"
        try:
            self.assertNotIn(sentence, self.text())
        finally:
            if old is None:
                os.environ.pop("ABRAIN_SCOPED_READ")
            else:
                os.environ["ABRAIN_SCOPED_READ"] = old

    def test_who_wrote_a_page_decides_how_it_is_read(self):
        """An agent's text is a claim, a person's their word; a missing mark says nothing."""
        self.assertEqual(self.text().count("Written by and Status (on a wiki, query them; not Active: say so) or last line: Agent, an AI's claim, to check at its source; "
                                           "Person, a person's word, whose wiki page takes suggestions; none, nobody said: not rewritten or "
                                           "contradicted silently."), 1)

    def test_brain_first_lookup_as_a_fact_and_the_lookup_table(self):
        """GBrain's brain-first lookup is named, never as a sequence; the lookup table is given by
        its path on its own line, outside the statements' budget."""
        text = starttext.session_text({COMPANY: self.company}, {}, self.AGENT, self.ENTITIES)
        self.assertIn("Where answers sit:", text)
        self.assertIn("  lookup table, for any other search: %s" % starttext.LOOKUP, text)
        self.assertTrue(starttext.LOOKUP.is_file())
        for order in ("mandatory", "first,", "before calling", "must", "always", "only when", "follows one path"):
            self.assertNotIn(order, text[:text.index("Workspaces:")])

    def test_the_queries_notion_refuses_are_said_from_the_packs(self):
        """SQL on a wiki, and a title column asked for by another name: each fails however often it is sent, a row made under that name too. The line,
        read as a session reads it, gives the title of every database of both packs, with each module on, alone and with all."""
        import workspace
        packs, seen = checks.load_packs(), set()
        for pack in packs.values():
            offered = [m for m, s in pack["modules"].items() if s.get("offered", True) is not False]
            for modules in [[]] + [[m] for m in offered] + [offered]:
                found = checks.resolve_pack(pack, modules, packs)
                held = {n: {"data_source_id": new_id("7a7a")} for n in workspace.build_order(found)}
                line = starttext.query_line({"c": {"databases": held}}, {"c": found})
                with self.subTest(pack=pack["name"], modules=modules):
                    self.assertEqual({n: self.title_said(line, n) for n in held}, {n: found["databases"][n]["title"] for n in held})
                    seen |= set(held)
                    self.assertLess(len(line), 290)
        self.assertEqual(seen, {db["name"] for pack in packs.values() for db in pack["databases"]})  # none is left out of this test
        self.assertNotIn("SQL never runs on a wiki", starttext._SESSION_ORDERS)
        both = {COMPANY: self.company, PERSONAL: self.personal}
        resolved = starttext.resolved_packs(both)
        self.assertEqual(sorted(resolved), sorted(both))
        line = starttext.query_line(both, resolved)
        self.assertEqual([self.title_said(line, n) for n in ("Sources", "Meetings", "Facts & Beliefs", "Concepts", "Dossiers", "Tasks")],
                         ["Title", "Title", "Statement", "Term", "Name", "Name"])
        self.assertLess(len(line), 290)
        # A database two packs title differently is said for each; one this workspace does not hold is not; no pack read, no line.
        other = json.loads(json.dumps(resolved, default=str))
        other[PERSONAL]["databases"]["Decisions"]["title"] = "Sujet"
        self.assertIn("Sujet in Decisions of %s" % PERSONAL, starttext.query_line(both, other))
        without = dict(self.company, databases={k: v for k, v in self.company["databases"].items() if k != "Concepts"})
        self.assertNotIn("Concepts", starttext.query_line({COMPANY: without}, {COMPANY: resolved[COMPANY]}))
        self.assertEqual(starttext.query_line(both, {}), "")
        # A wiki's own title column, once /abrain:connect recorded it: its name follows the language of the workspace.
        wiki = {"Brain manual": {"page_id": new_id("5c5c"), "title_property": "Page"}}
        self.assertIn("; Page in the wikis.", starttext.query_line({COMPANY: dict(self.company, wikis=wiki)}, {COMPANY: resolved[COMPANY]}))

    @staticmethod
    def title_said(line, name):
        """The title column a reader of the line gives a database."""
        most, _but, others = line.split("to write: ", 1)[1].strip().rstrip(".").partition(", but ")
        return next((title for title, names in (part.split(" in ", 1) for part in others.split("; ") if part) if name in names.split(", ")), most)

    def test_the_start_hook_gives_the_queries_line(self):
        code, out, err = self.run_hook("start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(code, 0, err)
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(text.count("  queries: SQL never runs on a wiki"), 1)
        self.assertLess(text.index("  queries: "), text.index("  lookup table, for any other search: "))

    def test_the_one_read_is_named_before_the_first_action_and_after_a_compaction(self):
        """The recipe is a file of its own, given by its path: a session reads it without the whole lookup table. The hook that gives
        this text runs again after a compaction, whatever its source (hooks.json has no matcher on SessionStart)."""
        text = starttext.session_text({COMPANY: self.company}, {}, self.AGENT, self.ENTITIES)
        self.assertIn("Before the first action on an entity, and again after a compaction, one message gives its page and all in force on it: "
                      "« read an entity », below.", text)
        self.assertIn("  read an entity: %s" % starttext.READ_ENTITY, text)
        self.assertTrue(starttext.READ_ENTITY.is_file())
        config = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
        self.assertTrue(all(str(g.get("matcher") or "compact").find("compact") >= 0 for g in config), config)

    def test_where_answers_sit(self):
        where = self.text()[self.text().index("Where answers sit"):]
        for words in ("what else happened, in timeline rows, then the row they cite", "what was decided, in Decisions",
                      "a value no decision sets, in Facts & Beliefs", "how a thing is done, in the wikis", "a plan, a report, in Documents"):
            self.assertIn(words, where)

    def test_the_tools_and_the_whole_workspace(self):
        """The search tools take connection; a restriction is an option beside the whole workspace."""
        text = self.text()
        for words in ("notion-search matches words, notion-ai-search meaning", "both take connection (below)",
                      "data_source_url (one database) or page_url (a page and those under it), or neither for the whole workspace."):
            self.assertIn(words, text)
        self.assertNotIn("pass workspace", text)
        self.assertNotIn("How to search is the session's choice.", text)  # it tells a session nothing

    def test_the_answer_and_not_found(self):
        text = self.text()
        self.assertIn("An answer gives its Notion links; what was not found is said plainly, with the pages read and whom to ask.", text)
        self.assertIn("When a compiled truth and a newer row disagree, the answer says so with both links.", text)
        for gone in ("no guess", "naming only", '"not found"'):
            self.assertNotIn(gone, text)

    def test_a_durable_fact_is_ingested_at_once_without_asking(self):
        """The write skill is GBrain's ingest."""
        text = self.text()
        line = ("what durably changes an entity's state (decision, idea refused that would come back, status, date, amount, owner, next step) goes to "
                "abrain:ingest at once, unasked;")
        self.assertEqual(text.count(line), 1)
        self.assertLess(text.index("what only tells an agent how to work goes to its repository, once the person agreed to the wording;"), text.index(line))
        self.assertLess(text.index(line), text.index("abrain:remember"))
        self.assertNotIn("publish", text.replace(str(ROOT), ""))  # the lookup table's path is the checkout's, whatever its folder is named

    def test_the_guards_v3_refusals_are_named(self):
        """The timeline row never edited and the compiled truth's size are said in the layout."""
        for words in ("never edited", "(under 2 KB)", "The guard refuses a rewritten Accepted decision", "a fact superseded without its successor",
                      "an entity page rewritten whole"):
            self.assertIn(words, starttext._SESSION_ORDERS)

    def test_the_read_map(self):
        """The ids a lookup uses: the entity databases, the timeline (under any name a binding gives it), the back-office
        registers and Documents, the person writing."""
        text = starttext.session_text({COMPANY: self.company}, {}, self.AGENT, self.ENTITIES)
        for name in ("Timeline / Evidence", "Organizations", "Decisions", "Facts & Beliefs", "Documents"):
            self.assertIn("%s collection://%s" % (name, self.company["databases"][name]["data_source_id"]), text)
        self.assertNotIn(self.company["databases"]["Tasks"]["data_source_id"], text)
        self.assertIn("the person writing, in Access, Owner or any people field, %s" % checks.person_value(self.company["bound_user_id"]), text)
        archive = {"data_source_id": new_id("a1a1")}
        others = {n: d for n, d in self.company["databases"].items() if n not in checks.MEMORY_ARCHIVE_NAMES | {"Memories"}}
        for name in ("Timeline / Evidence", "Memory archive (old OS)", "Memory", "Memories"):
            with self.subTest(name):
                found = starttext.read_map(dict(self.company, databases=dict(others, **{name: archive})), ["Organizations"])
                self.assertEqual(found.count("Timeline / Evidence collection://%s" % archive["data_source_id"]), 1)

    def test_the_read_map_gives_the_wikis_and_the_bootstrap_page(self):
        """The wikis and the Brain manual's bootstrap page the binding records are in the read map (outside the
        statements' bound), so a read narrows to a wiki and the place to start is one fetch away; a binding without them is unchanged."""
        delivery, boot, direction = new_id("d1d1"), new_id("b0b0"), new_id("d2d2")
        binding = dict(self.company, wikis={"Delivery & Clients": {"page_id": new_id("d1d2"), "data_source_id": delivery},
                                            "Direction, HR & Legal": {"page_id": direction}},
                       pages=dict(self.company["pages"], bootstrap={"page_id": boot}))
        found = starttext.read_map(binding, ["Organizations"])
        self.assertIn("the Brain manual's bootstrap page %s" % boot, found)
        self.assertIn("Delivery & Clients wiki collection://%s" % delivery, found)
        main = {"data_source_id": new_id("d1d3")}  # a personal workspace's, which no page of the pack is
        self.assertIn("Main wiki collection://%s" % main["data_source_id"], starttext.read_map(dict(self.personal, wikis={"Main wiki": main})))
        self.assertIn("; Main wiki page x (not a wiki yet)", "; " + starttext.read_map({"wikis": {"Main wiki": {"page_id": "x"}}}))
        self.assertIn("Direction, HR & Legal wiki page %s (not a wiki yet)" % direction, found)
        self.assertNotIn("bootstrap", starttext.read_map(self.company, ["Organizations"]))
        text = starttext.session_text({COMPANY: binding}, {}, self.AGENT, self.ENTITIES)
        statements = "\n".join(line for line in text.split("\n") if not line.startswith("  "))
        self.assertLessEqual(len(statements), starttext.LIMIT)

    def test_a_workspace_that_still_has_its_lessons_is_told_no_agent_follows_them(self):
        """The base is closed with the plugin's update, before any rebuild: said once in the text, and its address is given to nobody."""
        lessons = {"data_source_id": new_id("a6e7"), "database_id": new_id("a6e8"), "icon": "🤖"}
        older = lambda b: dict(b, databases=dict(b["databases"], **{"Agent Memory": lessons}))  # noqa: E731
        both = {COMPANY: older(self.company), PERSONAL: older(self.personal)}
        entities = dict(self.ENTITIES)
        text = starttext.session_text(both, {}, self.AGENT, entities)
        line = "  Agent Memory (%s, %s) is closed: agents follow none of its lessons since abrain 0.7.0." % tuple(sorted(both))
        self.assertEqual(text.count(line), 1)
        self.assertIn("once a person places it as an instruction, a decision or a fact", text)
        self.assertLess(len(text), 10000)
        self.assertNotIn("Agent Memory", starttext.session_text({COMPANY: self.company}, {}, self.AGENT, self.ENTITIES))
        for version in ("3.0.12", "3.1.0"):
            note = starttext.write_note({COMPANY: dict(both[COMPANY], pack_version=version)})
            self.assertIn("its other databases", note)
            self.assertNotIn("Agent Memory", note)
            self.assertNotIn(lessons["data_source_id"], note)

    def test_what_an_earlier_version_wrote_is_told_of_the_workspaces_that_hold_some(self):
        """Its rules are in a file of their own: no session of a workspace born since reads a word of them."""
        new = {c: dict(b, first_pack_version="3.2.0") for c, b in ((COMPANY, self.company), (PERSONAL, self.personal))}
        text = starttext.session_text(new, {}, self.AGENT, self.ENTITIES)
        for words in ("before abrain", "older-workspaces.md"):
            self.assertNotIn(words, text)
        for first in ("3.0.12", None):
            with self.subTest(first):
                text = starttext.session_text(dict(new, **{COMPANY: dict(self.company, first_pack_version=first)}), {}, self.AGENT, self.ENTITIES)
                line = next(l for l in text.splitlines() if "older-workspaces.md" in l)
                self.assertTrue(line.startswith("  in use before abrain 0.7.0: %s; " % COMPANY), line)  # that one alone
                self.assertTrue(Path(line.rsplit(": ", 1)[1]).is_file())
        root = Path(starttext.__file__).resolve().parent.parent
        version = re.compile(r"abrain 0\.\d|(?:pack|before) 3\.\d|\b0\.[3-7]\.\d")
        for path in sorted((root / "reference").glob("*.md")) + sorted((root / "skills").glob("*/SKILL.md")):
            if path.name != "older-workspaces.md":
                said = [l for l in path.read_text(encoding="utf-8").splitlines() if version.search(l) and "older-workspaces.md" not in l]
                with self.subTest(str(path.relative_to(root))):
                    self.assertEqual(said, [])  # a version is named only to send there

    def test_the_columns_of_an_old_import_are_named_when_the_write_skill_loads_there(self):
        said = "a new row leaves its « Imported … » columns empty"
        self.assertIn(said, starttext.write_note({COMPANY: dict(self.company, modules=["crm", "import"])}))
        # A new page's template is listed by the database's own fetch, and a page of the main wiki is made by its data source: neither was given.
        people, wiki = self.company["databases"]["People"], {"page_id": new_id("5a5a"), "data_source_id": new_id("5b5b")}
        self.assertRegex(starttext.write_note({COMPANY: self.company}), "the entity databases' own ids, for a new page's template: [^;]*People %s" % people["database_id"])
        self.assertIn("wiki root %s (page_url set to it covers the wiki), collection://%s" % (wiki["page_id"], wiki["data_source_id"]),
                      starttext.read_map(dict(self.company, pages={"wiki": wiki}, wikis={"Main wiki": wiki})))
        self.assertNotIn(said, starttext.write_note({COMPANY: dict(self.company, modules=["crm"])}))  # it has none

    def test_a_workspace_not_rebuilt_is_told_what_differs_when_the_write_skill_loads(self):
        said = "built before abrain 0.7.0: it has no Documents"
        self.assertNotIn(said, starttext.write_note({COMPANY: self.company}))
        for version, older in (("3.0.12", True), (checks.load_packs()["company"]["version"], False), (None, False)):
            with self.subTest(version):
                (self.assertIn if older else self.assertNotIn)(said, starttext.write_note({COMPANY: dict(self.company, pack_version=version)}))

    def test_every_data_source_address_is_printed_with_its_dashes(self):
        """notion-query-data-sources refuses, in SQL mode, an address whose id has no dashes, and a binding holds either form."""
        bare = lambda ident: ident.replace("-", "")  # noqa: E731
        databases = {n: dict(d) for n, d in self.company["databases"].items()}
        for name in ("Projects", "Decisions", "Timeline / Evidence"):
            databases[name]["data_source_id"] = bare(databases[name]["data_source_id"])
        delivery = new_id("d1d1")
        binding = dict(self.company, databases=databases, wikis={"Delivery & Clients": {"page_id": new_id("d1d2"), "data_source_id": bare(delivery)}})
        text = starttext.session_text({COMPANY: binding}, {}, self.AGENT, self.ENTITIES)
        found = re.findall(r"collection://([^\s;]+)", text)
        self.assertGreater(len(found), 5)
        for ident in found:
            self.assertRegex(ident, r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
        self.assertIn("Projects collection://%s" % self.company["databases"]["Projects"]["data_source_id"], text)
        self.assertIn("Delivery & Clients wiki collection://%s" % delivery, text)
        for odd in ("not-an-id", bare(delivery) + "0"):  # no 32 hexadecimal digits: printed as it is
            databases["Projects"]["data_source_id"] = odd
            self.assertIn("Projects collection://%s;" % odd, starttext.read_map(binding, ["Projects"]))

    def test_the_agents_registry_row(self):
        """The Agent relation of the rows an agent writes names its registry row, so the read map gives it when the
        binding records it; a headless session gets it the same way, from the SessionStart hook."""
        row = new_id("ag01")
        binding = dict(self.company, agents={"abr-0123abcd": {"enabled": True, "may_write": ["Decisions"], "page_id": row}})
        text = starttext.session_text({COMPANY: binding}, {}, self.AGENT, self.ENTITIES)
        self.assertIn("this repository's agent abr-0123abcd, its Agents registry row %s" % row, text)
        self.assertNotIn("its Agents registry row", starttext.session_text({COMPANY: self.company}, {}, self.AGENT, self.ENTITIES))

    def test_the_start_text_fits_the_limit_with_the_fixture_bindings(self):
        both = {COMPANY: self.company, PERSONAL: self.personal}
        for render in (starttext.session_text, starttext.subagent_text):
            with self.subTest(render.__name__):
                text = render(both, {}, self.AGENT, self.ENTITIES)
                statements = "\n".join(line for line in text.split("\n") if not line.startswith("  "))
                self.assertLessEqual(len(statements), starttext.LIMIT)
                self.assertNotIn("…", text)
                self.assertIn("- %s: %s" % (COMPANY, COMPANY_PERIMETER), text)
                self.assertIn("- %s: %s" % (PERSONAL, PERSONAL_PERIMETER), text)
                self.assertEqual(text.count("  ids: "), 2)
                self.assertLess(len(text), 10000)
        room = starttext.perimeter_room(both, {}, self.AGENT)
        self.assertEqual(room["kept"], room["lengths"])

    def test_the_subagent_text_says_the_same_structure(self):
        text = starttext.subagent_text({COMPANY: dict(self.company, pages={"bootstrap": {"page_id": new_id("b007")}})}, {}, self.AGENT)
        for words in ("entity page", "compiled truth", "Timeline / Evidence", "Decisions", "Facts & Beliefs", "wikis", "Documents",
                      "Bootstrap index and schema page", "A Timeline row's Imported status is history", "an imported decision not yet reviewed",
                      "never authority on an entity", "take connection, the connection name below", "neither for the whole workspace"):
            self.assertIn(words, text)

    def test_the_texts_are_statements_not_orders(self):
        """https://code.claude.com/docs/en/hooks#add-context-for-claude: factual statements."""
        for text in (starttext._SESSION_ORDERS, starttext._SUBAGENT_ORDERS):
            for word in ("You must", "MUST", "ALWAYS", "NEVER", "relentlessly", "IMPORTANT"):
                self.assertNotIn(word, text)

    def test_the_agent_line_whenever_the_repository_has_an_agent(self):
        """The repository's agent is named whenever it has one, in every session (a headless one too:
        the SessionStart hook gives it), with its Agent field."""
        line = "This repository's agent is abr-0123abcd, via %s: its rows name it in their Agent field.\n" % COMPANY  # the machine's own connection
        for modules in (["crm", "content", "wiki"], ["crm", "content", "wiki", "agent-memory", "routines"], ["crm"]):
            binding = dict(self.company, modules=modules)
            for render in (starttext.session_text, starttext.subagent_text):
                with self.subTest(modules=modules, render=render.__name__):
                    self.assertEqual(render({COMPANY: binding}, {}, self.AGENT).count(line), 1)
        unbound = starttext.session_text({COMPANY: self.company}, {}, {"agent_id": "abr-0123abcd", "connection": None})
        self.assertIn("This repository's agent is abr-0123abcd: its rows name it", unbound)  # no connection found: none named
        for agent in (None, {}, {"agent_id": None}, {"agent_id": session.UNREGISTERED_PREFIX + "abr-0123abcd"}):
            with self.subTest(agent=agent):
                self.assertNotIn("This repository's agent", starttext.session_text({COMPANY: self.company}, {}, agent))

    def test_no_agent_line_in_a_persons_folder(self):
        """A folder with an origin and no abrain lines is its person's; the start text names no agent."""
        (self.project / ".git").mkdir()
        (self.project / ".git" / "config").write_text('[remote "origin"]\n\turl = git@github.com:example-org/mine.git\n', encoding="utf-8")
        code, out, err = self.run_hook("start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(code, 0, err)
        self.assertNotIn("This repository's agent", json.loads(out)["hookSpecificOutput"]["additionalContext"])

    def test_no_binding_names_connect_and_no_connection(self):
        text = starttext.session_text({}, {}, None)
        self.assertIn("/abrain:connect", text)
        self.assertNotIn("notion-", text)
        self.assertLess(len(text), 160)
        self.assertEqual(starttext.subagent_text({}, {}, None), "")

    def test_hook_returns_additional_context_for_both_events(self):
        for event in ("SessionStart", "SubagentStart"):
            with self.subTest(event):
                payload = {"hook_event_name": event, "source": "startup"} if event == "SessionStart" else {
                    "hook_event_name": event, "agent_id": "agent-x", "agent_type": "Explore"}
                code, out, err = self.run_hook("start.py", payload)
                self.assertEqual(code, 0, err)
                output = json.loads(out)["hookSpecificOutput"]
                self.assertEqual(output["hookEventName"], event)
                self.assertIn(COMPANY_PERIMETER, output["additionalContext"])
                self.assertIn("Timeline / Evidence collection://", output["additionalContext"])
                self.assertLess(len(output["additionalContext"]), 10000)

    def test_the_hook_still_gives_the_orders_without_bindings(self):
        for child in self.binding_dir.iterdir():
            child.unlink()
        code, out, err = self.run_hook("start.py", {"hook_event_name": "SessionStart", "source": "startup"})
        self.assertEqual(code, 0, err)
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("/abrain:connect binds each one", text)
        self.assertNotIn("Where answers sit", text)  # a session that touches no Notion carries one line
        code, out, err = self.run_hook("start.py", {"hook_event_name": "SubagentStart", "agent_id": "a", "agent_type": "abrain:helper"})
        self.assertEqual((code, out), (0, ""), err)


class TestSearchInTheHook(HookCase):
    """No hook holds a search. A session, or a subagent, searches as it needs, through a
    connection or the plugin's search server, restricted or over the whole workspace."""

    def test_the_guard_leaves_every_search_alone(self):
        server = {"name": "plugin:abrain:notion"}
        for agent_type in (None, "abrain:recall", "Explore"):
            extra = {"agent_type": agent_type} if agent_type else {}
            self.assertEqual(self.guard(COMPANY, "notion-search", {"query": "day rate"}, loaded=False, **extra), ("allow", ""))
            for tool in ("notion-search", "notion-ai-search"):
                self.assertEqual(self.guard("plugin_abrain_notion", tool, {"query": "x", "connection": COMPANY}, loaded=False,
                                            mcp_server=server, **extra), ("allow", ""))

    def test_the_connection_argument_names_the_binding_for_the_hooks(self):
        """A call to the plugin's search server names its workspace by `connection`, and
        the hooks resolve it from there (``session.connection_of``); the old key `workspace` no longer
        names one when two are bound. A call through a connection is named by its server, whatever
        its arguments."""
        both = {COMPANY: self.company, PERSONAL: self.personal}
        for name in ("mcp__plugin_abrain_notion__notion-search", "mcp__plugin_abrain_notion__notion-ai-search"):
            with self.subTest(name):
                event = {"tool_name": name, "mcp_server": {"name": "plugin:abrain:notion"}}
                self.assertEqual(session.connection_of(dict(event, tool_input={"query": "x", "connection": PERSONAL}), both)[0], PERSONAL)
                self.assertEqual(session.connection_of(dict(event, tool_input={"query": "x", "connection": COMPANY}), both)[0], COMPANY)
                self.assertIsNone(session.connection_of(dict(event, tool_input={"query": "x", "workspace": PERSONAL}), both)[0])
                self.assertEqual(session.connection_of(dict(event, tool_input={"query": "x"}), {COMPANY: self.company})[0], COMPANY)
        fetch = {"tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_input": {"id": "x", "connection": PERSONAL}}
        self.assertEqual(session.connection_of(fetch, both)[0], COMPANY)

    def test_an_unbound_machine_is_left_alone(self):
        for child in self.binding_dir.iterdir():
            child.unlink()
        self.assertEqual(self.guard(COMPANY, "notion-search", {"query": "x"}, loaded=False), ("allow", ""))


class TestEachHookStarts(HookCase):
    def test_every_hook_as_declared_in_a_new_interpreter(self):
        """The other tests fork their hooks from one interpreter (hookrun.py). Here each hook starts as Claude Code starts it: the
        command and arguments of hooks.json, a new process, and it ends without an error."""
        inputs = {"PreToolUse": {"tool_name": "mcp__%s__notion-update-page" % COMPANY, "tool_input": self.update(COMPANY, ROW, {"Status": "Done"})},
                  "PostToolUse": {"tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_input": {"id": ROW}, "tool_response": "{}"},
                  "PostToolUseFailure": {"tool_name": "mcp__%s__notion-create-view" % COMPANY, "tool_input": {}, "error": "refused"},
                  "SessionStart": {"source": "startup"}, "UserPromptSubmit": {"prompt": "Where do we stand?"},
                  "UserPromptExpansion": {"command_name": "abrain:connect", "command_args": "", "prompt": "/abrain:connect"},
                  "Stop": {"stop_hook_active": False, "transcript_path": str(self.project / "none.jsonl"), "last_assistant_message": "Done."}}
        started = set()
        for event, groups in json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"].items():
            for hook in [h for g in groups for h in g["hooks"]]:
                with self.subTest(event=event, hook=hook["args"][-1]):
                    args = [a.replace("${CLAUDE_PLUGIN_ROOT}", str(HOOKS.parent)) for a in hook["args"]]
                    payload = dict(inputs[event], hook_event_name=event, session_id=self.session_id, cwd=str(self.project))
                    proc = subprocess.run([sys.executable] + args, input=json.dumps(payload), capture_output=True, text=True,
                                          env=self.env(), timeout=60)
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    if proc.stdout.strip():
                        json.loads(proc.stdout)
                    started.add(Path(args[-1]).name)
        self.assertEqual(started, {p.name for p in HOOKS.glob("*.py")} - {"codex.py"})  # started by codex.json: test_codex.py


class TestHooksFile(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]

    def matcher(self, event, index=0):
        return re.compile(self.config[event][index]["matcher"])

    def test_guard_matcher(self):
        """The matcher holds exactly the tools ``checks.HOSTED_TOOLS`` guards: the brain's writes, the tools ruled on their
        target, and those judged for an agent with rights alone (comments, folders, the calendar, Custom Agent sessions); never a
        read or a write left unguarded (attachments, favourites)."""
        guard, held = self.matcher("PreToolUse"), checks.GUARDED_TOOLS | checks.RIGHTS_TOOLS
        for tool, (status, _rule) in sorted(checks.HOSTED_TOOLS.items()):
            for server in ("notion-company", "claude_ai_Notion", "plugin_x_notion", "Notion"):
                self.assertEqual(bool(guard.search("mcp__%s__%s" % (server, tool))), tool in held, tool)
            self.assertEqual(tool in held, status in ("checked", "target", "rights"), tool)
        for name in ("mcp__notion-company__notion-fetch", "Bash", "mcp__x__notion-search", "mcp__x__notion-ai-search",
                     "mcp__x__notion-query-data-sources", "mcp__x__notion-get-comments", "mcp__x__notion-list-pages",
                     "mcp__x__other-create-pages", "mcp__x__notion-create-attachment", "mcp__x__notion-set-comment-reaction",
                     "mcp__x__notion-restore-version-x", "mcp__x__notion-get-suggested-edit", "mcp__x__notion-stop-session"):
            self.assertFalse(guard.search(name), name)
        self.assertNotIn("SubagentStart", self.config)  # the plugin ships no agent, so no subagent is its own
        handler = self.config["PreToolUse"][0]["hooks"][0]
        self.assertEqual(handler.get("onFailure"), "block")

    def test_a_typed_write_skill_reaches_the_observer(self):
        """A typed /abrain:ingest opens the writes. UserPromptExpansion
        "Matches on command_name", which the hooks page shows namespaced
        ("my-plugin:example-skill", https://code.claude.com/docs/en/hooks#userpromptexpansion):
        every write skill and writing command is in the matcher; the folded skills are not."""
        observe = next(g for g in self.config["UserPromptExpansion"] if g["hooks"][0]["args"][-1].endswith("/hooks/observe.py"))
        matcher = re.compile(observe["matcher"])
        for name in sorted(checks.WRITE_SKILLS | checks.WRITING_COMMANDS):
            self.assertTrue(matcher.search(name), name)
        for name in ("abrain:wiki", "abrain:records", "abrain:connect", "abrain:doctor", "abrain:check", "publish", "other:publish"):
            self.assertFalse(matcher.search(name), name)

    def test_every_typed_command_reaches_its_hook(self):
        """doctor, once named check, is GBrain's counterpart (``gbrain doctor``). A plugin skill's command is
        ``/<plugin>:<name>`` (https://code.claude.com/docs/en/skills#how-a-skill-gets-its-command-name) and UserPromptExpansion
        matches ``command_name`` (https://code.claude.com/docs/en/hooks#userpromptexpansion): each command of ``runs.COMMANDS``
        reaches command.py, the old name no longer does, and each has its skill folder, named as its command."""
        group = next(g for g in self.config["UserPromptExpansion"] if g["hooks"][0]["args"][-1].endswith("/hooks/command.py"))
        matcher = re.compile(group["matcher"])
        for command in runs.COMMANDS:
            self.assertTrue(matcher.search("abrain:" + command), command)
            skill = ROOT / "skills" / command / "SKILL.md"
            self.assertTrue(skill.is_file(), command)
            self.assertIn("\nname: %s\n" % command, skill.read_text(encoding="utf-8"))
        self.assertIn("doctor", runs.COMMANDS)
        for old in ("abrain:check", "abrain:ingest", "abrain:remember"):
            self.assertFalse(matcher.search(old), old)
        self.assertFalse((ROOT / "skills" / "check").exists())

    def test_the_guard_is_the_only_pre_tool_hook(self):
        """No search matcher and no Agent matcher: the plugin ships no read-only agent to hold."""
        self.assertEqual(len(self.config["PreToolUse"]), 1)
        self.assertTrue(self.config["PreToolUse"][0]["hooks"][0]["args"][-1].endswith("/hooks/guard.py"))

    def test_every_script_exists_and_runs_in_exec_form(self):
        for event, groups in self.config.items():
            for group in groups:
                for handler in group["hooks"]:
                    self.assertEqual(handler["type"], "command")
                    self.assertEqual(handler["command"], "python3")
                    script = handler["args"][-1].replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT))
                    self.assertTrue(Path(script).is_file(), script)


class TestRealResultShapes(HookCase):
    """The session's cache on the result shapes the hosted Notion MCP returned on 02-12-2026, as the
    stand-in returns them, ids and values invented. A hook receives the result as a JSON string,
    more rarely as a list of content blocks: both forms are fed."""

    def setUp(self):
        super().setUp()
        self.view = new_id("7e7e")
        self.company["databases"]["Memory"]["view_ids"] = [self.view.replace("-", "")]
        self.write_binding(self.company)
        self.ds = self.company["databases"]["Memory"]["data_source_id"]
        self.widen = self.update(COMPANY, ROW, {"Access": [OWNER, COLLEAGUE]})

    def real_fetch(self, page_id, properties, deleted=False, form="string"):
        row = {"data_source_id": self.ds, "database": "Memory", "database_id": self.company["databases"]["Memory"]["database_id"],
               "properties": properties, "title": properties.get("Title", ""), "content": "Body.", "deleted": deleted}
        text = fake_notion_mcp.row_text(page_id, row)
        self.post(COMPANY, "notion-fetch", {"id": "https://app.notion.com/p/%s?pvs=204" % page_id.replace("-", "")},
                  text if form == "string" else as_mcp_content(text))

    def rows(self, query, rows):
        """A query's result in the rows/view form: properties, then the page's address."""
        out = {"results": [dict(props, url="https://app.notion.com/p/%s" % page.replace("-", "")) for page, props in rows], "has_more": True}
        if query["data"].get("mode") == "view":
            out["next_cursor"] = "cursor-0001"
        self.post(COMPANY, "notion-query-data-sources", query, json.dumps(out))

    def stand_in(self):
        """The stand-in, on a workspace holding the Memory data source and the row ROW."""
        memories = self.company["databases"]["Memory"]
        return fake_notion_mcp.Notion({"schemas": {self.ds: {"name": "Memory", "database_id": memories["database_id"], "schema": {}}},
                                       "rows": {ROW: {"data_source_id": self.ds, "database": "Memory", "properties": {}}}})

    def known(self, page_id=ROW):
        return session.known_row(self.session_id, COMPANY, page_id, self.env())

    # The trash.
    def test_a_row_fetched_in_the_trash_takes_no_update_until_fetched_live(self):
        self.real_fetch(ROW, memory(Sensitive="Health", Access=[OWNER]), deleted=True)
        self.assertTrue(self.known()["deleted"])
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Compiled?": True}))
        self.assertEqual(outcome, "deny")
        self.assertIn("the page is in the trash: restore it in Notion, then retry", reason)
        # A query says nothing about the trash: the state the last fetch saw is kept.
        self.rows({"data": {"mode": "rows", "data_source_url": "collection://" + self.ds}}, [(ROW, {"Title": "x", "Type": "Event"})])
        self.assertTrue(self.known()["deleted"])
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Compiled?": True}))[0], "deny")
        # Restored in Notion, then fetched again: judged as a live row.
        self.real_fetch(ROW, memory(Sensitive="Health", Access=[OWNER]), form="list")
        self.assertFalse(self.known()["deleted"])
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ROW, {"Compiled?": True})), ("allow", ""))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.widen)[0], "ask")

    def test_a_trashed_page_outside_the_pack_is_refused_too(self):
        page = new_id("eeef")
        text = fake_notion_mcp.row_text(page, {"title": "Loose notes", "deleted": True})
        self.post(COMPANY, "notion-fetch", {"id": page}, text)
        outcome, reason = self.guard(COMPANY, "notion-update-page", {"page_id": page, "command": "replace_content", "new_str": "x"})
        self.assertEqual(outcome, "deny")
        self.assertIn("in the trash", reason)

    # A view's address is view://<uuid>.
    def test_a_view_the_binding_lists_is_a_query_of_its_database(self):
        query = {"data": {"mode": "view", "view_url": "view://%s" % self.view, "page_size": 2}}
        self.rows(query, [(ROW, {"Title": "Pay talk", "Access": json.dumps([OWNER]), "Sensitive": "Health"})])
        self.assertEqual(self.known()["database"], "Memory")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.widen)[0], "ask")

    def test_a_view_the_binding_does_not_list_keeps_nothing(self):
        query = {"data": {"mode": "view", "view_url": "view://%s" % new_id("7e7f"), "page_size": 2}}
        self.rows(query, [(ROW, {"Title": "Pay talk", "Access": json.dumps([OWNER]), "Sensitive": "None"})])
        self.assertIsNone(self.known())
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.widen)[0], "deny")

    def test_the_database_address_form_of_a_view_still_reads(self):
        db = self.company["databases"]["Memory"]["database_id"].replace("-", "")
        query = {"data": {"mode": "view", "view_url": "https://www.notion.so/%s?v=%s" % (db, self.view.replace("-", ""))}}
        self.rows(query, [(ROW, {"Title": "Pay talk", "Access": json.dumps([OWNER]), "Sensitive": "Health"})])
        self.assertIn(self.known()["database"], checks.MEMORY_ARCHIVE_NAMES)  # the pack's name for the old Memory database

    # One property, several spellings.
    def test_a_property_read_in_two_modes_is_stored_in_one_form(self):
        self.real_fetch(ROW, memory(Title='Sync <b><date start="2025-03-04" start-time="10:00" time-zone="America/Chicago" /></b>',
                                     Access=[OWNER]))
        self.assertEqual(self.known()["properties"]["Title"], "Sync 2025-03-04 10:00")
        rows_form = {"Title": "Sync", "Written on": "2025-03-04T05:06:07.890Z"}
        self.rows({"data": {"mode": "rows", "data_source_url": "collection://" + self.ds}}, [(ROW, rows_form)])
        first = self.known()["properties"]["Written on"]
        sql = {"data": {"mode": "sql", "data_source_urls": ["collection://" + self.ds],
                        "query": 'SELECT * FROM "collection://%s" ORDER BY createdTime ASC LIMIT 2' % self.ds}}
        sql_row = {"id": ROW, "url": "https://app.notion.com/%s" % ROW.replace("-", ""), "createdTime": "2025-03-04 05:06:07Z",
                   "Title": "Sync", "Written on": "2025-03-04 05:06:07Z"}
        self.post(COMPANY, "notion-query-data-sources", sql, json.dumps({"results": [sql_row], "has_more": False, "data_source_ids": [self.ds]}))
        self.assertEqual(self.known()["properties"]["Written on"], first)
        self.assertEqual(first, "2025-03-04T05:06:07Z")
        self.assertNotIn("createdTime", self.known()["properties"])
        self.assertTrue(self.known()["complete"])  # partial reads merged into the fetched row

    def test_an_sql_query_that_can_rename_a_column_keeps_nothing(self):
        for query in ('SELECT url, \'None\' AS "Sensitive" FROM "collection://%s"', 'SELECT url, \'None\' "Sensitive" FROM "collection://%s"',
                      'SELECT a.url, b."Sensitive" FROM "collection://%s" a JOIN "collection://%s" b'):
            text = query.replace("%s", self.ds)
            self.assertFalse(session.sql_keeps_columns(text), text)
            self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + self.ds], "query": text}},
                      json.dumps({"results": [{"url": "https://app.notion.com/%s" % ROW.replace("-", ""), "Sensitive": "None", "Access": [OWNER]}],
                                  "has_more": False, "data_source_ids": [self.ds]}))
            self.assertIsNone(self.known())
        for text in ('SELECT * FROM "collection://x" ORDER BY createdTime ASC LIMIT 2', 'SELECT url, "Access", Sensitive FROM t WHERE "Title" = ?'):
            self.assertTrue(session.sql_keeps_columns(text), text)

    # A create or update that ran in the background.
    def test_a_create_that_returned_a_task_keeps_nothing(self):
        tool_input = {"parent": {"data_source_id": self.ds}, "pages": [{"properties": memory(Sensitive="Health", Access=[OWNER])}]}
        notion = self.stand_in()
        task = notion.call("notion-create-pages", dict(tool_input, allow_async=True))
        self.assertIn("async_task", task)
        self.assertEqual(session.created_ids(tool_input, task), [])
        # Even a task id shaped like a page id is never taken for one.
        disguised = json.dumps({"async_task": {"task_id": new_id("7a5c"), "status": "queued"}})
        self.assertEqual(session.created_ids(tool_input, disguised), [])
        self.assertEqual(session.created_ids(dict(tool_input, allow_async=True), json.dumps({"pages": [{"id": new_id("7a5d")}]})), [])
        self.post(COMPANY, "notion-create-pages", tool_input, disguised)
        self.assertEqual(list((self.state_dir / "sessions").glob("*/pages/*.json")), [])
        made = notion.call("notion-create-pages", dict(tool_input, allow_async=False))
        self.assertEqual(len(session.created_ids(dict(tool_input, allow_async=False), made)), 1)

    def test_an_update_that_returned_a_task_forgets_what_it_wrote(self):
        self.real_fetch(ROW, memory(Sensitive="None", Access=[OWNER]))
        mark = dict(self.update(COMPANY, ROW, {"Sensitive": "Health"}), allow_async=True)
        self.post(COMPANY, "notion-update-page", mark, self.stand_in().call("notion-update-page", mark))
        self.assertNotIn("Sensitive", self.known()["properties"])
        self.assertFalse(self.known()["complete"])
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.widen)
        self.assertEqual(outcome, "deny")
        self.assertIn("Sensitive", reason)


if __name__ == "__main__":
    unittest.main()


class TestV3GuardThroughTheHooks(HookCase):
    """End to end: what the session read feeds the v3 rules. A fetched entity page's compiled truth is kept,
    so an edit inside it is measured against the 2,048-byte cap; a row the session wrote whose Supersedes names an older one
    lets that one take Status Superseded."""

    def fetch_row(self, page_id, database, properties, content):
        entry = self.company["databases"][database]
        row = {"data_source_id": entry["data_source_id"], "database": database, "database_id": entry["database_id"],
               "properties": properties, "title": "", "content": content}
        return self.post(COMPANY, "notion-fetch", {"id": "https://app.notion.com/p/%s" % page_id.replace("-", "")},
                  fake_notion_mcp.row_text(page_id, row))

    def test_an_edit_inside_the_compiled_truth_is_measured_on_what_was_read(self):
        page = new_id("c7c7")
        text = "The project is live. " + "x" * 2000
        self.fetch_row(page, "Projects", {"Name": "Example shop"}, "## Compiled truth\n%s\n## ③ Related\n" % text)
        self.assertEqual(session.known_row(self.session_id, COMPANY, page, self.env())["compiled_truth"], text)
        small = {"page_id": page, "command": "update_content", "content_updates": [{"old_str": "The project is live.", "new_str": "The project is paused."}]}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", small), ("allow", ""))
        self.post(COMPANY, "notion-update-page", small, as_mcp_content(json.dumps({"page_id": page})))
        self.assertTrue(session.known_row(self.session_id, COMPANY, page, self.env())["compiled_truth"].startswith("The project is paused."))
        big = {"page_id": page, "command": "update_content", "content_updates": [{"old_str": "The project is paused.", "new_str": "The project is paused. " + "y" * 60}]}
        outcome, reason = self.guard(COMPANY, "notion-update-page", big)
        self.assertEqual(outcome, "deny")
        self.assertIn("over its 2048", reason)

    def test_the_room_left_in_a_compiled_truth_is_said_after_a_read_and_an_edit(self):
        page = new_id("c7c8")
        text = "Le café est livré. " + "é" * 940                      # 1 character, 2 bytes: 1,901 in all
        self.assertEqual(self.fetch_row(page, "Projects", {"Name": "Example shop"}, "## Compiled truth\n%s\n## ③ Related\n" % text),
                         "compiled truth: 1,901 of 2,048 bytes; a rewrite aims at 1,700 and keeps every exception and condition")
        edit = lambda old, new, **more: dict({"page_id": page, "command": "update_content", "content_updates": [{"old_str": old, "new_str": new}]}, **more)  # noqa: E731
        done = as_mcp_content(json.dumps({"page_id": page}))
        self.assertEqual(self.post(COMPANY, "notion-update-page", edit("Le café est livré.", "Le café est fermé, pour travaux."), done),
                         "compiled truth: 1,915 of 2,048 bytes")
        # The number is the guard's own, and the difference it gives, once cut, lets the same edit pass.
        new = "Le café est fermé, pour travaux. " + "à" * 100
        outcome, reason = self.guard(COMPANY, "notion-update-page", edit("Le café est fermé, pour travaux.", new))
        self.assertEqual(outcome, "deny")
        self.assertIn("would hold 2116 bytes of text, over its 2048: cut at least 68 bytes", reason)
        # The refusal gives the aim, so that the second try is not written up to the limit; what must not go to fit is said with it.
        self.assertIn("Aim at 1700", reason)
        self.assertIn("an exception or a condition stays", reason)
        self.assertEqual(self.guard(COMPANY, "notion-update-page", edit("Le café est fermé, pour travaux.", new[:-34])), ("allow", ""))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", edit("Le café est fermé, pour travaux.", new[:-33]))[0], "deny")
        # Nothing after an edit elsewhere on the page, nor one that runs in the background.
        self.assertEqual(self.post(COMPANY, "notion-update-page", edit("## ③ Related", "## Related"), done), "")
        self.assertEqual(self.post(COMPANY, "notion-update-page", edit("est fermé", "est ouvert", allow_async=True),
                                   as_mcp_content(json.dumps({"async_task": {"id": new_id("7a5c"), "status": "queued"}}))), "")

    def test_the_aim_is_said_of_a_read_page_over_it_alone(self):
        """Under the aim, the size alone; at the aim, nothing more; the guard still takes anything up to its limit."""
        for size, more in ((1699, False), (1700, False), (1701, True), (2048, True), (2300, True)):
            note = self.fetch_row(new_id("c7c9"), "Projects", {"Name": "Example shop"}, "## Compiled truth\n%s\n## ③ Related\n" % ("x" * size))
            self.assertTrue(note.startswith("compiled truth: {:,} of 2,048 bytes".format(size)), note)
            self.assertEqual("aims at 1,700" in note, more, size)
        skill = " ".join((ROOT / "skills" / "ingest" / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("Aim at 1,700 bytes", skill)
        self.assertIn("an exception or a condition stays", skill)

    def test_no_room_is_said_of_a_row_or_a_page_without_a_compiled_truth(self):
        text = "## Compiled truth\nThe day rate is 640 EUR."
        self.assertEqual(self.fetch_row(new_id("fa0e"), "Facts & Beliefs", {"Statement": "The day rate is 640 EUR."}, text), "")
        self.assertEqual(self.post(COMPANY, "notion-fetch", {"id": "x"}, as_mcp_content(page_envelope(new_id("aa0e"), "How we bill", text))), "")
        self.assertEqual(self.fetch_row(new_id("c7c9"), "Projects", {"Name": "Example shop"}, "Notes."), "")

    def test_a_fact_is_superseded_once_its_successor_is_written(self):
        old = new_id("fa0f")
        fact_row = {"Statement": "The day rate is 640 EUR.", "Kind": "Fact", "Status": "Active", "Projects": [PROJECT], "Evidence sources": [new_id("ee00")],
                    "Access": [OWNER], "Sensitive": "None", "Author": [OWNER], "Written by": "Agent"}
        self.fetch_row(old, "Facts & Beliefs", fact_row, "")
        supersede = self.update(COMPANY, old, {"Status": "Superseded"})
        outcome, reason = self.guard(COMPANY, "notion-update-page", supersede)
        self.assertEqual(outcome, "deny")
        self.assertIn("superseding pair", reason)
        newer = new_id("fa1f")
        create = {"parent": {"data_source_id": self.company["databases"]["Facts & Beliefs"]["data_source_id"]},
                  "pages": [{"properties": dict(fact_row, Statement="The day rate is 700 EUR.", Supersedes=["https://app.notion.com/p/" + old.replace("-", "")])}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", create), ("allow", ""))
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": newer, "url": "https://app.notion.com/p/" + newer.replace("-", "")}]})))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", supersede), ("allow", ""))


class TestADecisionJustWritten(HookCase):
    """An Accepted decision is kept as written. The session that created it may fill its Supersedes or its Evidence when that
    relation is empty: a link left out at the create is not a change of what was decided."""

    fetch_row = TestV3GuardThroughTheHooks.fetch_row

    def setUp(self):
        super().setUp()
        self.old, self.new, self.event, self.said = new_id("dec0"), new_id("dec1"), new_id("ee01"), new_id("ee00")
        self.fetch_row(self.said, "Sources", {"Title": "Claude conversation 01-07-2026", "Channel": "Chat"}, "")
        self.fetch_row(self.event, "Memory", {"Title": "Marlow Bakery's invoices", "Evidence sources": self.link(self.said)}, "")

    def link(self, ident):
        return ["https://app.notion.com/p/" + ident.replace("-", "")]

    def row(self, **over):
        row = {"Title": "Marlow Bakery's invoices go out on the first working day.", "Status": "Accepted", "Scope": "This entity",
               "Why": "The person said so: « from January on ».", "Date": "2026-07-01", "Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None",
               "Author": [OWNER], "Written by": "Agent", "Decided by": self.link(new_id("de01")), "Owner": [OWNER], "Evidence": self.link(self.event)}
        return dict(row, **over)

    def create(self, ident, **over):
        call = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]}, "pages": [{"properties": self.row(**over)}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", call), ("allow", ""))
        self.post(COMPANY, "notion-create-pages", call, as_mcp_content(json.dumps({"pages": [{"id": ident}]})))

    def fill(self, ident, **properties):
        return self.guard(COMPANY, "notion-update-page", self.update(COMPANY, ident, properties))

    def written(self, ident, response=None, **properties):
        self.post(COMPANY, "notion-update-page", self.update(COMPANY, ident, properties),
                  as_mcp_content(json.dumps(response or {"page_id": ident})))

    def test_its_empty_links_are_filled_then_the_earlier_one_is_superseded(self):
        self.fetch_row(self.old, "Decisions", self.row(Title="Invoices go out at the end of the month."), "")
        self.create(self.new)
        self.assertEqual(self.fill(self.old, Status="Superseded")[0], "deny")
        self.assertEqual(self.fill(self.new, Supersedes=self.link(self.old)), ("allow", ""))
        self.written(self.new, Supersedes=self.link(self.old))
        self.assertEqual(self.fill(self.old, Status="Superseded"), ("allow", ""))
        outcome, reason = self.fill(self.new, Supersedes=self.link(self.event))     # no longer empty: kept
        self.assertEqual(outcome, "deny")
        self.assertIn("Supersedes does not change", reason)

    def test_a_decision_carries_its_source_itself_and_ticks_its_own_compiled(self):
        """0.7.0: no timeline row repeats a decision; it cites the conversation's Sources row, and says itself when the page carries it."""
        self.create(self.new, Evidence=None, **{"Evidence sources": self.link(self.said)})
        self.assertEqual(self.fill(self.new, **{"Compiled?": True}), ("allow", ""))
        outcome, reason = self.guard(COMPANY, "notion-create-pages", {
            "parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]}, "pages": [{"properties": self.row(Evidence=None)}]})
        self.assertEqual(outcome, "deny")
        self.assertIn("Evidence sources", reason)

    def fact(self):
        """The fact « 640 EUR », in force, as this session read it, and the write that ends it."""
        ident = new_id("fa31")
        self.fetch_row(ident, "Facts & Beliefs", {"Statement": "The day rate is 640 EUR.", "Status": "Active", "Kind": "Fact", "Projects": self.link(PROJECT)}, "")
        return ident, {"Status": "Superseded", "date:Valid to:start": "2026-06-30"}

    def test_a_decision_accepted_later_replaces_the_fact_its_why_links(self):
        """Found in a mail by an earlier session, accepted in this one: the end waiting-decisions.md asks for."""
        fact, ends = self.fact()
        why = "The mail of 01-07-2026: « 700 from now on ». It replaces the fact https://app.notion.com/p/%s." % fact.replace("-", "")
        row = self.row(Title="The day rate is 700 EUR.", Status="Proposed", Why=why, Evidence=None, **{"Evidence sources": self.link(self.said)})
        self.fetch_row(self.old, "Decisions", dict(row, Why=why.replace("https://app.notion.com/p/%s" % fact.replace("-", ""),
                                                                        '<mention-page url="https://app.notion.com/p/%s"/>' % fact.replace("-", ""))), "")
        self.assertEqual(self.fill(fact, **ends)[0], "deny")  # it waits still
        self.written(self.old, Status="Accepted")
        self.assertEqual(self.fill(fact, **ends), ("allow", ""))

    def test_a_decision_that_does_not_name_the_fact_ends_none(self):
        fact, ends = self.fact()
        self.create(self.new, Evidence=None, Title="The shop closes on Mondays.", **{"Evidence sources": self.link(self.said)})
        outcome, reason = self.fill(fact, **ends)
        self.assertEqual(outcome, "deny")
        self.assertIn("or the accepted decision that changes it, whose Why links this row", reason)
        self.create(new_id("dec8"), Evidence=None, Title="Until 15 July the day rate is 600 EUR.",
                    Why="It sets aside the fact https://app.notion.com/p/%s until then." % fact.replace("-", ""),
                    **{"Evidence sources": self.link(self.said), "date:Valid until:start": "2026-07-15"})
        self.assertEqual(self.fill(fact, **ends)[0], "deny")  # one with an end replaces nothing
        self.create(new_id("dec9"), Evidence=None, Title="The day rate is 700 EUR.", Why="« 700 from now on ». It replaces [the earlier rate](https://app.notion.com/p/%s)." % fact,
                    **{"Evidence sources": self.link(self.said)})
        self.assertEqual(self.fill(fact, **ends), ("allow", ""))

    def test_a_choice_with_an_end_removes_no_rule(self):
        """« We answer within one day », then « until 15 January, within two hours »: on the 16th the rule must be there still."""
        self.fetch_row(self.old, "Decisions", self.row(Title="We answer within one day."), "")
        ends = {"Evidence": None, "Evidence sources": self.link(self.said), "date:Valid until:start": "2027-01-15"}
        call = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]},
                "pages": [{"properties": self.row(Title="Until 15 January we answer within two hours.", Supersedes=self.link(self.old), **ends)}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", call)
        self.assertEqual(outcome, "deny")
        for words in ("sets a rule aside and replaces none", "the same row without its Supersedes", "names in its Why"):
            self.assertIn(words, reason)
        self.create(self.new, Title="Until 15 January we answer within two hours.", **ends)
        self.assertEqual(self.fill(self.new, Supersedes=self.link(self.old))[0], "deny")
        self.assertEqual(self.fill(self.old, Status="Superseded")[0], "deny")

    def test_of_two_that_end_one_recorded_wrongly_is_replaced(self):
        """« This oven until Friday », then « no, until Monday »: neither takes a rule away for good. A rule with no end among them is still kept."""
        rule, today = new_id("dec5"), time.strftime("%Y-%m-%d")
        self.fetch_row(rule, "Decisions", self.row(Title="We bake in the big oven."), "")
        right = {"Title": "We bake in the small oven until Monday.", "Evidence": None, "Evidence sources": self.link(self.said), "date:Valid until:start": "2099-01-11"}

        def asked(*replaced):
            call = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]},
                    "pages": [{"properties": self.row(**dict(right, Supersedes=[self.link(i)[0] for i in replaced]))}]}
            return self.guard(COMPANY, "notion-create-pages", call)
        outcome, reason = asked(self.old)  # nobody read it here: whether it ends is not known
        self.assertEqual(outcome, "deny")
        self.assertIn("When what it names was recorded wrongly and has an end too, this session fetches that one", reason)
        self.fetch_row(self.old, "Decisions", dict(self.row(Title="We bake in the small oven until Friday."), **{"Valid until": "2099-01-08"}), "")
        self.assertEqual(asked(rule)[0], "deny")
        self.assertEqual(asked(self.old, rule)[0], "deny")
        self.assertEqual(asked(self.old), ("allow", ""))
        self.create(self.new, Supersedes=self.link(self.old), **right)
        outcome, reason = self.fill(self.old, Status="Superseded")
        self.assertEqual(outcome, "deny")
        self.assertIn("send that last day as today, in the same call as its Status", reason)
        self.assertEqual(self.fill(self.old, Status="Superseded", **{"date:Valid until:start": today}), ("allow", ""))  # as corrections.md says

    def test_one_that_starts_later_leaves_the_present_one_until_then(self):
        """« From 1 January, 700 EUR »: until then the rate is 640, and both rows say so. The old one takes its end, never a new text."""
        eve = {"date:Valid until:start": "2098-12-31"}
        self.fetch_row(self.old, "Decisions", self.row(Title="The day rate is 640 EUR.", Supersedes=self.link(new_id("dec7"))), "")
        outcome, reason = self.fill(self.old, **eve)                                 # nothing replaces it yet
        self.assertEqual(outcome, "deny")
        self.assertIn("one that starts later leaves this one Accepted", reason)
        self.create(self.new, Title="From 1 January 2099, the day rate is 700 EUR.", Supersedes=self.link(self.old))
        self.assertEqual(self.fill(self.old, **eve), ("allow", ""))                  # also when it replaced another itself
        self.assertEqual(self.fill(self.old, **dict(eve, Title="x"))[0], "deny")
        outcome, reason = self.fill(self.old, Status="Superseded", **eve)
        self.assertEqual(outcome, "deny")
        for words in ("holds until 2098-12-31", "its Status stays as it is", "Who acts: the agent, now"):
            self.assertIn(words, reason)
        self.assertEqual(self.fill(self.old, Status="Superseded"), ("allow", ""))    # one that replaces it today
        self.written(self.old, **eve)
        self.assertIn("holds until 2098-12-31", self.fill(self.old, Status="Superseded")[1])                                  # retired in two calls
        self.assertEqual(self.fill(self.old, Status="Superseded", **{"date:Valid until:start": "2026-07-01"}), ("allow", ""))  # it ends today after all

    def test_one_that_waits_sets_no_end(self):
        self.fetch_row(self.old, "Decisions", self.row(Title="The day rate is 640 EUR."), "")
        self.fetch_row(self.new, "Decisions", self.row(Title="From 1 January 2099, 700 EUR.", Status="Proposed", Supersedes=self.link(self.old)), "")
        outcome, reason = self.fill(self.old, **{"date:Valid until:start": "2098-12-31"})
        self.assertEqual(outcome, "deny")
        self.assertIn("stays in force", reason)

    def test_a_value_that_starts_later_leaves_the_present_one_until_then(self):
        fact, _ends = self.fact()
        row = {"Statement": "The day rate is 700 EUR.", "Status": "Active", "Kind": "Fact", "Projects": self.link(PROJECT), "Supersedes": self.link(fact)}
        self.fetch_row(new_id("fa32"), "Facts & Beliefs", dict(row, **{"date:Valid from:start": "2099-01-01"}), "")
        for ends in ({"Status": "Superseded"}, {"Status": "Superseded", "date:Valid to:start": "2026-06-30"}, {"Status": "Superseded", "date:Valid to:start": "2098-12-31"}):
            with self.subTest(ends):
                outcome, reason = self.fill(fact, **ends)
                self.assertEqual(outcome, "deny")
                self.assertIn("its Status stays as it is", reason)
        self.assertEqual(self.fill(fact, **{"date:Valid to:start": "2098-12-31"}), ("allow", ""))
        self.fetch_row(new_id("fa33"), "Facts & Beliefs", dict(row, Statement="The day rate is 690 EUR.", **{"date:Valid from:start": "2026-12-01"}), "")
        self.assertEqual(self.fill(fact, Status="Superseded", **{"date:Valid to:start": "2026-11-30"}), ("allow", ""))  # another one, today

    def test_nothing_else_of_it_changes(self):
        self.create(self.new, Evidence=self.link(self.event))
        for properties in ({"Title": "x"}, {"Why": "x"}, {"Scope": "This question"}, {"Evidence": self.link(self.old)}, {"Evidence": []},
                           {"Supersedes": []}, {"Supersedes": self.link(self.old), "Why": "x"},
                           {"Status": "Rejected"}):
            with self.subTest(properties):
                self.assertEqual(self.fill(self.new, **properties)[0], "deny")
        text = {"page_id": self.new, "command": "insert_content", "content": "More."}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", text)[0], "deny")

    def test_only_an_accepted_row_this_session_created_and_whose_links_it_knows(self):
        self.fetch_row(self.old, "Decisions", self.row(), "")
        outcome, reason = self.fill(self.old, Supersedes=self.link(self.event))     # read, not created
        self.assertEqual(outcome, "deny")
        self.assertIn("The session that created it may still fill its Supersedes or its evidence when empty", reason)
        self.create(self.new)
        task = {"object": "async_task", "id": "task_" + "0" * 32, "status": "queued"}
        self.written(self.new, task, Supersedes=self.link(self.old))                # in the background: it may be filled by now
        self.written(self.new, **{"Access": [OWNER]})
        self.assertEqual(self.fill(self.new, Supersedes=self.link(self.event))[0], "deny")
        self.fetch_row(self.new, "Decisions", self.row(), "")                        # its fetch shows it empty
        self.assertEqual(self.fill(self.new, Supersedes=self.link(self.old)), ("allow", ""))
        self.fetch_row(self.new, "Decisions", self.row(Status="Superseded"), "")
        self.assertEqual(self.fill(self.new, Supersedes=self.link(self.old))[0], "deny")


class TestASensitiveSourceInAWiderRow(HookCase):
    """A row that cites a Sensitive record is asked before readers who cannot open that record see it; one that cites a source private
    without being Sensitive (every conversation's) is not."""

    fetch_row = TestV3GuardThroughTheHooks.fetch_row

    def setUp(self):
        super().setUp()
        self.pay, self.chat, self.row = new_id("aa01"), new_id("aa02"), new_id("aa03")
        self.link = "https://app.notion.com/p/%s" % self.pay.replace("-", "")
        self.fetch_row(self.pay, "Sources", {"Title": "Unpaid invoices of Marlow", "Channel": "Mail", "Sensitive": "Money and legal", "Access": [OWNER]}, "")
        self.fetch_row(self.chat, "Sources", {"Title": "Claude conversation 24-12-2026", "Channel": "Chat", "Sensitive": "None", "Access": [OWNER]}, "")

    def event(self, sources, access, content="What was said.", mode="default"):
        row = {"Title": "The shop page waits", "Action": "Fact", "Date": "2026-12-24", "Projects": [PROJECT], "Access": access, "Sensitive": "None",
               "Author": [OWNER], "Written by": "Agent", "Evidence sources": sources}
        return self.guard(COMPANY, "notion-create-pages", {"parent": {"data_source_id": self.company["databases"]["Memory"]["data_source_id"]},
                                                          "pages": [{"properties": row, "content": content}]}, permission_mode=mode)

    def test_created_for_wider_readers_it_is_asked_naming_both(self):
        outcome, reason = self.event([self.pay], [COMPANY_GROUP])
        self.assertEqual(outcome, "ask", reason)
        for words in ("The shop page waits", "Unpaid invoices of Marlow", "Money and legal", "the company group"):
            self.assertIn(words, reason)
        self.assertEqual(self.event([self.chat], [COMPANY_GROUP], "See [the mail](%s)." % self.link)[0], "ask")  # linked in the text
        outcome, reason = self.event([self.pay], [COMPANY_GROUP], mode="bypassPermissions")
        self.assertEqual(outcome, "deny")  # put to the person through the question tool
        self.assertIn("AskUserQuestion", reason)

    def test_an_ordinary_row_is_not_asked(self):
        self.assertEqual(self.event([self.chat], [COMPANY_GROUP]), ("allow", ""))  # private to one person, not Sensitive
        self.assertEqual(self.event([self.pay], [OWNER]), ("allow", ""))           # the same reader
        self.assertEqual(self.event([new_id("aa09")], [COMPANY_GROUP])[0], "allow")  # not read: docs/guard.md says so

    def test_shared_or_linked_later_it_is_asked(self):
        self.fetch_row(self.row, "Projects", {"Name": "Marlow shop", "Access": [OWNER], "Sources": [self.pay]}, "")
        outcome, reason = self.guard(COMPANY, "notion-update-page", self.update(COMPANY, self.row, {"Access": [COMPANY_GROUP]}))
        self.assertEqual(outcome, "ask", reason)
        self.assertIn("Marlow shop", reason)
        self.assertIn("Unpaid invoices of Marlow", reason)
        self.fetch_row(self.row, "Projects", {"Name": "Marlow shop", "Access": [COMPANY_GROUP], "Sources": [self.chat]}, "")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, self.row, {"Sources": [self.chat, self.pay]}))[0], "ask")
        self.fetch_row(self.row, "Projects", {"Name": "Marlow shop", "Access": [COMPANY_GROUP], "Sources": [self.pay]}, "")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, self.row, {"Aliases": "MS"}))[0], "allow")  # asked once


class TestTheDocsSayWhoSettlesADecision(unittest.TestCase):
    """What a person reads of it: what enters Proposed, what the guard asks and refuses, and what it cannot see."""

    def test_the_pages_say_it(self):
        for page, told in (("docs/workspace.md", "enters as Proposed, whoever is said to have taken it"),
                           ("docs/workspace.md", "Until then the earlier decision stays in force"),
                           ("docs/guard.md", "An accepted decision without `Decided by`, or without its source"),
                           ("docs/guard.md", "accepting a decision that was `Proposed`"),
                           ("docs/guard.md", "It cannot check that Claude cited the right one"),
                           ("docs/guard.md", "a sentence retyped with no link"),
                           ("reference/access.md", "Projects, Deals and Concepts have no such property"),
                           ("README.md", "Recording as decided what was found in a meeting or a mail")):
            with self.subTest(page=page, told=told):
                self.assertIn(told, (ROOT / page).read_text(encoding="utf-8"))


class TestWhoSettlesADecision(HookCase):
    """A decision the person states in the conversation is recorded Accepted. One found elsewhere enters Proposed, whoever is said
    to have taken it, and is accepted later by the person's yes. The guard judges by the evidence the row cites."""

    fetch_row = TestV3GuardThroughTheHooks.fetch_row

    def setUp(self):
        super().setUp()
        self.new, self.event = new_id("dec1"), new_id("ee01")
        self.chat, self.mail, self.meeting = new_id("ee02"), new_id("ee03"), new_id("ee04")
        self.fetch_row(self.chat, "Sources", {"Title": "Claude conversation 24-12-2026", "Channel": "Chat"}, "")
        self.fetch_row(self.mail, "Sources", {"Title": "Mail from Marlow Bakery", "Channel": "Mail"}, "")

    def happened(self, **source):
        self.fetch_row(self.event, "Memory", dict({"Title": "The shop page opens on 12 January"}, **source), "")

    def record(self, status="Accepted", mode="default", **over):
        row = dict({"Title": "The shop page opens on 12 January.", "Status": status, "Scope": "This entity", "Why": "The oven arrives on the 10th.",
                    "Date": "2026-12-24", "Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None", "Author": [OWNER], "Written by": "Agent",
                    "Decided by": [new_id("de01")], "Owner": [OWNER], "Evidence": [self.event]}, **over)
        call = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]}, "pages": [{"properties": row}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", call, permission_mode=mode)
        if outcome == "allow":
            self.post(COMPANY, "notion-create-pages", call, as_mcp_content(json.dumps({"pages": [{"id": self.new}]})))
        return outcome, reason

    def test_stated_in_the_conversation_it_is_accepted_with_no_question(self):
        self.happened(**{"Evidence sources": [self.chat]})
        for mode in ("default", "bypassPermissions"):
            self.assertEqual(self.record(mode=mode), ("allow", ""))

    def test_the_person_reports_a_call_and_what_was_decided_there(self):
        self.happened(**{"Evidence meeting": [self.meeting], "Evidence sources": [self.chat]})
        self.assertEqual(self.record(), ("allow", ""))

    def test_found_in_a_meeting_or_a_mail_it_enters_proposed(self):
        for source, words in (({"Evidence meeting": [self.meeting]}, "a meeting"), ({"Evidence sources": [self.mail]}, "a source of Channel Mail"),
                              ({"Source URL": "https://example.org/thread/12"}, "a page or a message outside the conversation")):
            with self.subTest(words):
                self.happened(**source)
                outcome, reason = self.record()
                self.assertEqual(outcome, "deny")
                self.assertIn("its evidence comes from %s," % words, reason)
                self.assertIn("enters Proposed, whoever is said to have taken it", reason)
                self.assertEqual(self.record("Proposed"), ("allow", ""))

    def test_the_source_the_row_cites_itself_says_the_same(self):
        """0.7.0: no timeline row between a decision and its source."""
        self.fetch_row(self.meeting, "Meetings", {"Title": "Call with Marlow Bakery"}, "")
        said = dict(Evidence=None, **{"Evidence sources": [self.chat]})
        self.assertEqual(self.record(**said), ("allow", ""))
        self.assertEqual(self.record(**dict(said, **{"Evidence meeting": [self.meeting]})), ("allow", ""))  # a call the person reports
        for source, words in (({"Evidence meeting": [self.meeting]}, "a meeting"), ({"Evidence sources": [self.mail]}, "a source of Channel Mail")):
            with self.subTest(words):
                outcome, reason = self.record(Evidence=None, **source)
                self.assertEqual(outcome, "deny")
                self.assertIn("its evidence comes from %s," % words, reason)
                self.assertEqual(self.record("Proposed", Evidence=None, **source), ("allow", ""))
        outcome, reason = self.record(Evidence=None, **{"Evidence sources": [new_id("ee09")]})
        self.assertEqual(outcome, "deny")
        self.assertIn("this session has not read", reason)

    def test_one_yes_validates_every_document_the_question_held(self):
        plan, other = new_id("d0c1"), new_id("d0c2")
        for ident, title in ((plan, "Launch plan"), (other, "Estimate")):
            self.fetch_row(ident, "Documents", {"Title": title, "Kind": "Plan", "Status": "To validate", "Written by": "Agent"}, "The text.")
        link = "https://app.notion.com/p/%s"
        validate = {i: self.update(COMPANY, i, {"Status": "Validated"}) for i in (plan, other)}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", validate[plan])[0], "ask")
        self.asked("Le document « Launch plan » %s est-il prêt ?" % (link % plan.replace("-", "")), "Oui, les accepter")  # not the word Validated
        self.assertEqual(self.guard(COMPANY, "notion-update-page", validate[plan])[0], "ask")
        self.asked("Ce document passe-t-il à Validated ? « Launch plan » %s" % (link % plan.replace("-", "")), "Oui, les accepter")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, plan, {"Status": "Validated", "Title": "x"}))[0], "ask")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", validate[plan]), ("allow", ""))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", validate[other])[0], "ask")  # the question did not hold it
        self.assertEqual(self.guard(COMPANY, "notion-update-page", validate[plan])[0], "ask")   # a yes serves once

    def test_a_yes_does_not_outlive_the_text_it_was_given_to(self):
        """The person agreed to « 900 EUR »; the agent then writes « 9,000 EUR ». A line of what was sent changes nothing they read."""
        for mode in ("default", "bypassPermissions"):
            with self.subTest(mode):
                self.session_id = "yes-" + mode
                plan = new_id("d0c1")
                self.fetch_row(plan, "Documents", {"Title": "Estimate", "Kind": "Estimate", "Status": "To validate", "Written by": "Agent"}, "The price is 900 EUR.")
                validate = self.update(COMPANY, plan, {"Status": "Validated"})
                asked = self.guard(COMPANY, "notion-update-page", validate, permission_mode=mode)
                if mode == "default":
                    self.asked("Does « Estimate » https://app.notion.com/p/%s become Validated?" % plan.replace("-", ""), "Yes, accept them")
                else:
                    self.asked(asked[1].splitlines()[2], "Yes, write it")
                edit = {"page_id": plan, "command": "update_content", "content_updates": [{"old_str": "900 EUR", "new_str": "9,000 EUR"}]}
                self.assertEqual(self.guard(COMPANY, "notion-update-page", edit, permission_mode=mode), ("allow", ""))
                self.post(COMPANY, "notion-update-page", edit, as_mcp_content(json.dumps({"page_id": plan})))
                self.assertNotEqual(self.guard(COMPANY, "notion-update-page", validate, permission_mode=mode)[0], "allow")

    def test_evidence_this_session_did_not_read_is_fetched_first(self):
        outcome, reason = self.record()
        self.assertEqual(outcome, "deny")
        self.assertIn("this session has not read %s" % self.event.replace("-", ""), reason)
        self.assertEqual(self.record("Proposed"), ("allow", ""))

    def test_a_source_said_in_the_rows_text_alone_is_let_through(self):
        self.happened()  # the guard cannot tell; docs/guard.md says so
        self.assertEqual(self.record(), ("allow", ""))

    def test_accepted_later_by_one_yes(self):
        self.happened(**{"Evidence meeting": [self.meeting]})
        self.record("Proposed", Scope="The whole company")
        accept = self.update(COMPANY, self.new, {"Status": "Accepted"})
        outcome, reason = self.guard(COMPANY, "notion-update-page", accept)
        self.assertEqual(outcome, "ask")
        self.assertIn("The shop page opens on 12 January.", reason)
        self.assertEqual(reason.count("Confirm only if"), 1)
        outcome, reason = self.guard(COMPANY, "notion-update-page", accept, permission_mode="bypassPermissions")
        self.assertEqual(outcome, "deny")
        question = reason.splitlines()[2]
        self.asked(question, "Yes, write it")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", accept, permission_mode="bypassPermissions"), ("allow", ""))

    def asked(self, question, answer):
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                     "tool_response": {"questions": [{"question": question}], "answers": {question: answer}}})

    def test_one_yes_accepts_every_decision_the_question_held(self):
        self.happened(**{"Evidence meeting": [self.meeting]})
        first, self.new = self.new, new_id("dec2")
        self.fetch_row(first, "Decisions", {"Title": "The oven stays.", "Status": "Proposed", "Scope": "This question", "Why": "It works.",
                                            "Decided by": [new_id("de01")], "Owner": [OWNER], "Evidence": [self.event]}, "")
        self.record("Proposed", Scope="The whole company")
        third = new_id("dec3")
        self.fetch_row(third, "Decisions", {"Title": "The shop closes on Mondays.", "Status": "Proposed", "Scope": "This entity", "Why": "Staff.",
                                            "Decided by": [new_id("de01")], "Owner": [OWNER], "Evidence": [self.event]}, "")
        link = "https://app.notion.com/p/%s"
        question = ("Deux décisions trouvées dans la réunion de lundi, je les accepte ?\n1. « The oven stays. », Nadia, This question, " + link % first.replace("-", "")
                    + "\n2. « The shop page opens on 12 January. », Nadia, The whole company, " + link % self.new.replace("-", ""))
        accept = {i: self.update(COMPANY, i, {"Status": "Accepted"}) for i in (first, self.new, third)}
        self.asked(question, "Non")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", accept[first])[0], "ask")
        self.asked(question, "Oui, les accepter")
        kept = self.update(COMPANY, first, {"Status": "Accepted", "Why": "It works. Accepted by Sam on 24-12-2026."})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, first, {"Status": "Accepted", "Why": "Another reason."}))[0], "ask")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, first, {"Status": "Accepted", "Title": "x"}))[0], "ask")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", kept), ("allow", ""))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", accept[self.new], permission_mode="bypassPermissions"), ("allow", ""))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", accept[self.new])[0], "ask")  # a yes serves once
        self.assertEqual(self.guard(COMPANY, "notion-update-page", accept[third])[0], "ask")     # the question did not hold it

    def test_the_one_it_replaces_stays_in_force_until_then(self):
        old = new_id("dec0")
        self.fetch_row(old, "Decisions", {"Title": "The shop page opens in March.", "Status": "Accepted"}, "")
        self.happened(**{"Evidence meeting": [self.meeting]})
        self.assertEqual(self.record("Proposed", Supersedes=[old]), ("allow", ""))
        retire = self.update(COMPANY, old, {"Status": "Superseded"})
        outcome, reason = self.guard(COMPANY, "notion-update-page", retire)
        self.assertEqual(outcome, "deny")
        self.assertIn("stays in force", reason)
        self.post(COMPANY, "notion-update-page", self.update(COMPANY, self.new, {"Status": "Accepted"}), as_mcp_content(json.dumps({"page_id": self.new})))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", retire), ("allow", ""))


class TestAFactsLastDay(HookCase):
    """What is in force is read by its dates: a last day takes a fact out of force as a Status does, so it is asked for what a Status is."""

    fetch_row = TestV3GuardThroughTheHooks.fetch_row

    def setUp(self):
        super().setUp()
        self.old, self.new, self.said = new_id("fa41"), new_id("fa42"), new_id("ee00")
        self.known()

    def row(self, **over):
        row = {"Statement": "Hosting is 45 EUR a month.", "Kind": "Fact", "Status": "Active", "Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None", "Author": [OWNER],
               "Written by": "Agent", "Evidence sources": [self.said], "date:Valid from:start": "2026-01-01"}
        return {k: v for k, v in dict(row, **over).items() if v is not None}

    def known(self, **over):
        self.fetch_row(self.old, "Facts & Beliefs", self.row(**over), "")

    def follows(self, **over):
        self.fetch_row(self.new, "Facts & Beliefs", self.row(**dict({"Statement": "Hosting is 52 EUR a month.", "Supersedes": [self.old]}, **over)), "")

    def give(self, day="2026-01-01", mode="default", **write):
        return self.guard(COMPANY, "notion-update-page", self.update(COMPANY, self.old, dict({"date:Valid to:start": day}, **write)), permission_mode=mode)

    def digests(self):
        session.set_marker(self.session_id, checks.DIGEST_MARKER, "test", self.env())

    def test_alone_it_ends_no_fact(self):
        for day in ("2026-01-01", "2099-12-31"):
            for digest in (False, True):
                with self.subTest(day, digest=digest):
                    if digest:
                        self.digests()
                    outcome, reason = self.give(day)
                    self.assertEqual(outcome, "deny")
                    for words in ("« Hosting is 45 EUR a month. »", "out of force by its date", "nothing this session read or wrote replaces it", "Who acts: the agent, now",
                                  "whose Supersedes names this one", "goes to Retracted"):
                        self.assertIn(words, reason)
                    self.assertEqual(self.give(day, Status="Active"), (outcome, reason))              # the Status it has, said again, changes nothing
            self.session_id += "x"
            self.known()

    def test_with_what_replaces_it_the_day_is_written(self):
        for how in ("a fact to come", "a fact today", "an accepted decision", "named in the write"):
            with self.subTest(how):
                self.session_id += "x"
                self.known()
                named = {}
                if how == "a fact to come":
                    self.follows(**{"date:Valid from:start": "2099-01-01"})
                elif how == "a fact today":
                    self.follows()
                elif how == "an accepted decision":
                    self.fetch_row(self.new, "Decisions", {"Title": "Hosting goes to 52 EUR.", "Status": "Accepted", "Why": "In place of https://app.notion.com/p/" + self.old.replace("-", "")}, "")
                else:
                    named = {"Superseded by": [self.new]}
                self.assertEqual(self.give("2098-12-31", **named), ("allow", ""))

    def test_a_digest_puts_it_to_the_person(self):
        """As it does a Status: a dropped text ends nothing by itself."""
        self.follows(**{"date:Valid from:start": "2099-01-01"})
        self.digests()
        outcome, reason = self.give("2098-12-31")
        self.assertEqual(outcome, "ask")
        self.assertIn("takes 2098-12-31 as its last day", reason)
        outcome, reason = self.give("2098-12-31", mode="bypassPermissions")
        self.assertEqual(outcome, "deny")
        question = reason.splitlines()[2]
        self.assertIn("takes 2098-12-31 as its last day", question)
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                     "tool_response": {"questions": [{"question": question}], "answers": {question: "Yes, write it"}}})
        self.assertEqual(self.give("2098-12-31", mode="bypassPermissions"), ("allow", ""))
        self.follows()
        outcome, reason = self.give("2026-06-30", Status="Superseded")
        self.assertEqual((outcome, reason.count("Confirm only if")), ("ask", 1))                      # one question for the two

    def test_a_decision_in_force_ended_in_a_digest_too(self):
        row = {"Title": "The rate is 640 EUR.", "Status": "Accepted", "Scope": "This entity", "Why": "Said.", "Owner": [OWNER], "Access": [OWNER], "Sensitive": "None", "Projects": [PROJECT]}
        self.fetch_row(self.old, "Decisions", row, "")
        self.fetch_row(self.new, "Decisions", dict(row, Title="From 1 January 2099, 700 EUR.", Supersedes=[self.old]), "")
        ends = self.update(COMPANY, self.old, {"date:Valid until:start": "2098-12-31"})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", ends), ("allow", ""))
        self.digests()
        outcome, reason = self.guard(COMPANY, "notion-update-page", ends)
        self.assertEqual(outcome, "ask")
        self.assertIn("takes 2098-12-31 as its last day", reason)

    def test_what_takes_no_fact_out_of_force_is_written(self):
        self.assertEqual(self.give(Status="Retracted"), ("allow", ""))                               # found wrong: its own rule
        for state in ({"Status": "Superseded"}, {"Status": "Retracted"}, {"date:Valid to:start": "2026-01-01"}):
            with self.subTest(state):
                self.known(**state)
                self.assertEqual(self.give(), ("allow", ""))                                         # over already, or the same day again
        self.known(**{"date:Valid to:start": "2099-02-28"})
        self.assertEqual(self.give([]), ("allow", ""))                                               # it holds again
        self.assertEqual(self.give("2099-03-31"), ("allow", ""))                                     # and longer, when the day to come moves
        self.assertEqual(self.give("2099-01-31")[0], "deny")
        self.known(Kind="Bet")
        resolved = self.update(COMPANY, self.old, {"date:Resolved on:start": "2026-12-20", "Outcome": "Correct"})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", resolved), ("allow", ""))
        self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, self.old, {"Compiled?": True})), ("allow", ""))

    def test_a_fact_this_session_has_just_made_takes_the_day_it_forgot(self):
        create = {"parent": {"data_source_id": self.company["databases"]["Facts & Beliefs"]["data_source_id"]}, "pages": [{"properties": self.row(Statement="The offer is open.")}]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", create), ("allow", ""))
        self.old = new_id("fa43")
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": self.old}]})))
        for digest in (False, True):
            if digest:
                self.digests()
            self.assertEqual(self.give("2099-01-31"), ("allow", ""))
        self.post(COMPANY, "notion-update-page", self.update(COMPANY, self.old, {"date:Valid to:start": "2099-01-31"}), as_mcp_content(json.dumps({"page_id": self.old})))
        self.assertEqual(self.give("2026-01-01")[0], "deny")                                         # once given, it is what the row says

    def test_one_seen_without_its_status_is_read_first(self):
        """The rows query of reference/lookup.md filters on the Status and does not show it."""
        self.session_id += "x"
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.company["databases"]["Facts & Beliefs"]["data_source_id"]}},
                  json.dumps({"results": [{"url": "https://app.notion.com/p/" + self.old.replace("-", ""), "Statement": "Hosting is 45 EUR a month.", "Kind": "Fact", "Sensitive": "None"}],
                              "has_more": False}))
        outcome, reason = self.give()
        self.assertEqual(outcome, "deny")
        self.assertIn("the present Status of", reason)
        self.assertIn("fetch the page with notion-fetch, then retry the same update", reason)


class TestARowOfAClosedBase(HookCase):
    """A workspace built before 0.7.0 still holds Agent Memory, which the pack has closed: its lessons stay, and a session neither trashes, moves, restores
    nor rewrites one, as in 0.6.0. A person removes it in Notion."""

    def setUp(self):
        super().setUp()
        self.base = self.company["databases"]["Agent Memory"] = {"data_source_id": new_id("a6e7"), "database_id": new_id("a6e8")}
        self.write_binding(self.company)
        self.lesson, self.page = new_id("a601"), new_id("a602")

    def tools(self, page):
        return (("notion-delete-pages", {"page_ids": [page]}), ("notion-restore-version", {"page": page, "version": "v"}),
                ("notion-move-pages", {"page_or_database_ids": [page], "new_parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}}),
                ("notion-upload-skill", {"page_id": page}), ("notion-convert-page-to-skill", {"page_url": page}))

    def read(self, how, status):
        lesson = {"Observation": "Say the year in a date", "Status": status, "Kind": "Lesson"}
        if how == "fetched":
            self.post(COMPANY, "notion-fetch", {"id": self.lesson}, fake_notion_mcp.row_text(self.lesson, {
                "data_source_id": self.base["data_source_id"], "database": "Agent Memory", "database_id": self.base["database_id"], "title": "", "properties": lesson, "content": "x"}))
        else:
            self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.base["data_source_id"]}},
                      json.dumps({"results": [dict(lesson, url="https://app.notion.com/p/" + self.lesson.replace("-", ""))], "has_more": False}))

    def test_a_session_takes_none_away(self):
        for how in ("fetched", "queried"):
            for status in ("Active", "To validate"):
                self.session_id = "closed-%s-%s" % (how, status[:2])
                self.read(how, status)
                for tool, call in self.tools(self.lesson):
                    with self.subTest(tool, how=how, status=status):
                        outcome, reason = self.guard(COMPANY, tool, call)
                        self.assertEqual(outcome, "deny")
                        for words in ("a row of Agent Memory, a closed base", "stay as they are", "a person does it in Notion", "give them its link, https://app.notion.com/p/" + self.lesson.replace("-", "")):
                            self.assertIn(words, reason)

    def test_a_row_of_a_base_in_use_still_goes(self):
        self.fetch(COMPANY, self.page, "Meetings", {"Title": "What to keep of Agent Memory", "Kind": "Internal"})
        self.fetch(COMPANY, self.lesson, "Tasks", {"Name": "Place the lessons of Agent Memory", "Status": "Ready"})
        for page in (self.page, self.lesson):
            for tool, call in self.tools(page)[:3]:
                with self.subTest(tool, page=page):
                    self.assertEqual(self.guard(COMPANY, tool, call), ("allow", ""))


class TestSomeoneElsesDecision(HookCase):
    """In a workspace of several people, a session that changes a colleague's decision, or records one in their name, asks the person present,
    naming that colleague. Someone who works alone and speaks for themselves gets neither a question nor a refusal, whatever their rows lack."""

    fetch_row = TestV3GuardThroughTheHooks.fetch_row

    def setUp(self):
        super().setUp()
        self.old, self.new, self.chat = new_id("dec1"), new_id("dec2"), new_id("ee02")
        self.director, self.me, self.client = new_id("de01"), new_id("de02"), new_id("de03")

    def session_of(self, user, name="Paul Example"):
        """A new session of that member, which read the conversation's source and the client's page."""
        self.session_id = "someone-" + new_id("ab")[-6:]
        self.company.update(bound_user_id=user, bound_user_name=name)
        self.write_binding(self.company)
        self.fetch_row(self.chat, "Sources", {"Title": "Claude conversation 24-12-2026", "Channel": "Chat"}, "")
        self.fetch_row(self.client, "People", {"Name": "Ines Marlow (Marlow Bakery)", "Relationship": "Client contact"}, "")

    def read_people(self, **mine):
        self.fetch_row(self.director, "People", {"Name": "Nadia Director", "Relationship": "Employee", "Notion user": [OWNER]}, "")
        self.fetch_row(self.me, "People", dict({"Name": "Paul Example", "Relationship": "Employee"}, **mine), "")

    def row(self, by, status="Accepted", **over):
        page, user = by
        row = {"Title": "The shop opens at nine.", "Status": status, "Scope": "This entity", "Why": "« At nine », they said.", "Date": "2026-12-24", "Projects": [PROJECT],
               "Access": [OWNER, EMPLOYEE], "Sensitive": "None", "Author": [user or EMPLOYEE], "Written by": "Agent", "Evidence sources": [self.chat],
               "Decided by": [page] if page else None, "Owner": [user] if user else None}
        return {k: v for k, v in dict(row, **over).items() if v is not None}

    def create(self, row, mode="default"):
        call = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]}, "pages": [{"properties": row}]}
        outcome = self.guard(COMPANY, "notion-create-pages", call, permission_mode=mode)
        return outcome, lambda ident: self.post(COMPANY, "notion-create-pages", call, as_mcp_content(json.dumps({"pages": [{"id": ident}]})))

    def change(self, mode="default", **write):
        return self.guard(COMPANY, "notion-update-page", self.update(COMPANY, self.old, write), permission_mode=mode)

    def actions(self, by, own):
        """Each thing a session may do to that person's decision, or in their name: {what: (outcome, reason)}."""
        done = {}
        self.fetch_row(self.old, "Decisions", self.row(by), "")
        if by[0]:  # an accepted decision names who took it, by another rule
            done["accepted in their name"], _post = self.create(self.row(by, Title="The shop closes at six."))
            done["replaced"], _post = self.create(self.row(own, Title="The shop opens at ten.", Supersedes=[self.old]))
        done["retired"] = self.change(**{"Status": "Superseded", "Superseded by": [self.new]})
        done["given its last day"] = self.change(**{"date:Valid until:start": "2099-01-31", "Superseded by": [self.new]})
        self.fetch_row(self.old, "Decisions", self.row(by, "Proposed"), "")
        done["rejected"] = self.change(Status="Rejected")
        done["reworded"] = self.change(Title="The shop opens at ten.")
        done["widened"] = self.change(Scope="This question")
        done["taken over"] = self.change(**{"Decided by": [own[0]]}) if own[0] else done["reworded"]
        done["rewritten"] = self.guard(COMPANY, "notion-update-page", {"page_id": self.old, "command": "insert_content", "content": "At ten in winter."})
        done["trashed"] = self.guard(COMPANY, "notion-delete-pages", {"page_ids": [self.old]})
        done["put back to an older version"] = self.guard(COMPANY, "notion-restore-version", {"page": self.old, "version": "v"})
        return done

    def test_a_colleagues_decision_is_put_to_the_person_with_their_name(self):
        for session_of, by, own in ((EMPLOYEE, (self.director, OWNER), (self.me, EMPLOYEE)), (EMPLOYEE, (self.director, None), (self.me, EMPLOYEE)),
                                    (OWNER, (self.director, COLLEAGUE), (self.me, OWNER)), (OWNER, (self.director, None), (self.me, OWNER))):
            self.session_of(session_of)
            self.read_people()
            if session_of == OWNER:  # her page names no Notion account, which a person fills by hand: the row's Owner, or her Relationship, gives her away
                self.fetch_row(self.director, "People", {"Name": "Nadia Director", "Relationship": "Employee"}, "")
            for what, (outcome, reason) in self.actions(by, own).items():
                with self.subTest(what, session_of=session_of, owner=by[1]):
                    self.assertEqual(outcome, "ask", reason)
                    self.assertIn("Nadia Director", reason.split("Confirm only if")[0])

    def test_who_works_alone_and_speaks_for_themselves_is_never_stopped(self):
        """One member: their own page unread, or read with no account and another spelling of their name; an Owner left out; a row with neither."""
        for why, by, page in (("all filled", (self.me, OWNER), {"Name": "Alex Example", "Notion user": [OWNER]}), ("page unread", (self.me, OWNER), None),
                              ("no Owner, their name", (self.me, None), {"Name": "Example Alexandre", "Relationship": "Employee"}),
                              ("no Owner, no account", (self.me, None), {"Name": "A. Example", "Relationship": "Other"}),
                              ("no Owner, no account, another name", (self.me, None), {"Name": "Sacha E.", "Relationship": "Other"}),
                              ("an Owner, no account", (self.me, OWNER), {"Name": "Sacha E.", "Relationship": "Employee"}), ("neither", (None, OWNER), None)):
            self.session_of(OWNER, "Alexandre Example")
            if page:
                self.fetch_row(self.me, "People", page, "")
            for what, (outcome, reason) in self.actions(by, by).items():
                with self.subTest(why, what=what):
                    self.assertEqual((outcome, reason), ("allow", ""))
        self.session_of(OWNER, "Alexandre Example")
        self.fetch_row(self.old, "Decisions", {k: v for k, v in self.row((None, None), "Proposed").items() if k != "Author"}, "")  # an older row names nobody
        self.assertEqual(self.change(Status="Rejected"), ("allow", ""))

    def test_a_clients_decision_is_reported_with_no_question(self):
        """Only the person who deals with them can say it: a question at each one would no longer be read."""
        for user in (OWNER, EMPLOYEE):
            self.session_of(user)
            for what, (outcome, reason) in self.actions((self.client, None), (self.me, user)).items():
                with self.subTest(what, session_of=user):
                    self.assertEqual((outcome, reason), ("allow", ""))

    def test_a_personal_workspace_has_one_member(self):
        chat = new_id("ee05")
        self.post(PERSONAL, "notion-fetch", {"id": chat}, fake_notion_mcp.row_text(chat, {
            "data_source_id": self.personal["databases"]["Sources"]["data_source_id"], "database": "Sources", "database_id": self.personal["databases"]["Sources"]["database_id"],
            "title": "", "properties": {"Title": "Claude conversation", "Channel": "Chat"}, "content": ""}))
        row = {k: v for k, v in self.row((new_id("de09"), None), **{"Evidence sources": [chat], "Dossiers": [PROJECT]}).items() if k not in ("Projects", "Access", "Sensitive")}
        call = {"parent": {"data_source_id": self.personal["databases"]["Decisions"]["data_source_id"]}, "pages": [{"properties": row}]}
        self.assertEqual(self.guard(PERSONAL, "notion-create-pages", call), ("allow", ""))

    def test_when_nobody_can_tell_the_page_is_read_first(self):
        """In a colleague's session, with no Owner and a People page this session did not read: the agent reads it, the person is not asked yet."""
        self.session_of(EMPLOYEE)
        outcome, reason = self.create(self.row((self.director, None)))[0]
        self.assertEqual(outcome, "deny")
        for words in ("https://app.notion.com/p/" + self.director.replace("-", ""), "Who acts: the agent, now", "its Owner is them (user://%s)" % EMPLOYEE):
            self.assertIn(words, reason)
        self.assertEqual(self.create(self.row((self.me, EMPLOYEE)))[0], ("allow", ""))
        outcome, reason = self.create(self.row((self.me, EMPLOYEE), Supersedes=[new_id("dec9")]))[0]
        self.assertEqual(outcome, "deny")
        self.assertIn("The fix: fetch it, as each row a write changes", reason)
        self.read_people()
        self.assertEqual(self.create(self.row((self.director, None)))[0][0], "ask")

    def test_the_owners_session_reads_it_too(self):
        """They may have colleagues: what nobody read is read before anything is written in someone's name, and the person is asked nothing of their own."""
        self.session_of(OWNER)
        self.fetch_row(self.old, "Decisions", self.row((self.director, None)), "")
        for what, (outcome, reason) in {"recorded": self.create(self.row((self.director, None)))[0], "replaced": self.create(self.row((self.me, OWNER), Supersedes=[self.old]))[0],
                                        "retired": self.change(**{"Status": "Superseded", "Superseded by": [self.new]})}.items():
            with self.subTest(what):
                self.assertEqual(outcome, "deny")
                self.assertIn("else fetch that page", reason)
        outcome, reason = self.create(self.row((self.me, OWNER), Supersedes=[new_id("dec9")]))[0]
        self.assertEqual(outcome, "deny")
        self.assertIn("The fix: fetch it, as each row a write changes", reason)
        self.read_people()
        self.fetch_row(self.director, "People", {"Name": "Nadia Director", "Relationship": "Employee"}, "")
        outcome, reason = self.create(self.row((self.me, OWNER), Supersedes=[self.old]))[0]
        self.assertEqual(outcome, "ask")
        self.assertIn("decided by Nadia Director", reason)
        self.assertEqual(self.create(self.row((self.me, None)))[0], ("allow", ""))

    def test_two_names_of_one_person_and_near_namesakes(self):
        for one, other, same in (("Ada Example", "ada  EXAMPLE", True), ("Example Ada", "Ada Example", True), ("Léa Roux", "Lea Roux", True), ("A. Example", "Ada Example", True),
                                 ("Z.-M. Roux", "Zoe-Mae Roux", True), ("Ada Example (accounts)", "Ada Example", True), ("Юлия Пример", "Юлия Пример", True), ("李例", "李例", True),
                                 ("Marc Example", "Marcel Example", False), ("Paul Roux", "Paula Roux", False), ("Ada", "Ada Example", False), ("Ada E.", "Ada Example", False),
                                 ("Юлия Пример", "Юлий Пример", False), ("李例", "李理", False), ("", "", False)):
            with self.subTest(one=one, other=other):
                self.assertEqual((checks._same_person(one, other), checks._same_person(other, one)), (same, same))

    def test_the_persons_own_page_is_known_from_the_local_list(self):
        import reflex
        self.session_of(EMPLOYEE)
        reflex._write(reflex.table_file(session.state_root(self.env()), COMPANY, "People"), {"connection": COMPANY, "database": "People", "at": "2020-01-01T00:00:00+0000",
                      "pages": {self.me.replace("-", ""): {"name": "P. Example", "aliases": [], "self": True}, self.director.replace("-", ""): {"name": "Nadia Director", "aliases": []}}})
        self.assertEqual(self.create(self.row((self.me, None)))[0], ("allow", ""))   # the mark, whatever its age: it holds no name
        self.assertEqual(self.create(self.row((self.director, None)))[0][0], "deny")

    def test_one_question_for_one_replacement(self):
        self.session_of(EMPLOYEE)
        self.read_people()
        self.fetch_row(self.old, "Decisions", self.row((self.director, OWNER)), "")
        (outcome, reason), written = self.create(self.row((self.me, EMPLOYEE), Title="The shop opens at ten.", Supersedes=[self.old]))
        self.assertEqual(outcome, "ask")
        self.assertIn("replaces « The shop opens at nine. », decided by Nadia Director", reason)
        written(self.new)                                                            # they said yes
        self.assertEqual(self.change(Status="Superseded"), ("allow", ""))
        # In the other order the question comes with the old row: the new one did not name it.
        self.session_of(EMPLOYEE)
        self.read_people()
        self.fetch_row(self.old, "Decisions", self.row((self.director, OWNER)), "")
        (outcome, reason), written = self.create(self.row((self.me, EMPLOYEE), Title="The shop opens at ten."))
        self.assertEqual((outcome, reason), ("allow", ""))
        written(self.new)
        self.assertEqual(self.change(**{"Status": "Superseded", "Superseded by": [self.new]})[0], "ask")

    def test_what_this_session_wrote_itself_it_may_correct(self):
        """A waiting decision found in a mail a moment ago: a typo, a double, the person's « no » to it."""
        self.session_of(EMPLOYEE)
        self.read_people()
        (outcome, reason), written = self.create(self.row((self.director, OWNER), "Proposed"))
        self.assertEqual((outcome, reason), ("allow", ""))
        written(self.old)
        for outcome in (self.change(Title="The shop opens at 9."), self.change(Status="Rejected"), self.guard(COMPANY, "notion-delete-pages", {"page_ids": [self.old]})):
            self.assertEqual(outcome, ("allow", ""))

    def waiting(self, **over):
        """A decision that waits and names nobody: an assembly took it, or the mail that reports it does not say who did."""
        why = "Voted by the gardens' assembly, as its newsletter of 3 December says."
        self.fetch_row(self.old, "Decisions", dict(self.row((None, None), "Proposed", Title="The gates close at dusk.", Why=why), **over), "")
        return why

    def asked(self, who, answer="Yes, accept them"):
        question = "Accept it? « The gates close at dusk. », %s, This entity, https://app.notion.com/p/%s" % (who, self.old.replace("-", ""))
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                     "tool_response": {"questions": [{"question": question}], "answers": {question: answer}}})

    def test_what_a_body_decided_is_accepted_by_the_person_who_says_yes(self):
        for user, mine in ((OWNER, {}), (EMPLOYEE, {}), (EMPLOYEE, {"Notion user": [EMPLOYEE]})):
            with self.subTest(session_of=user, page=mine):
                self.session_of(user)
                self.read_people(**mine)
                why = self.waiting()
                self.asked("the gardens' assembly")
                outcome, reason = self.change(Status="Accepted", Why=why + " Accepted by Paul Example on 24-12-2026.")
                self.assertEqual(outcome, "deny")
                for words in ("without its Decided by", "When a body took it (a board, a council, a committee), it is the page of the person who stated it here, or said yes to it here",
                              "Why names that body and where its decision was read", "or leave it so: it waits for the person"):
                    self.assertIn(words, reason)
                accept = {"Status": "Accepted", "Why": why + " Accepted by Paul Example on 24-12-2026.", "Decided by": [self.me]}
                self.assertEqual(self.change(**accept), ("allow", ""))       # the one yes covers it: no second question
                self.assertEqual(self.change(**accept)[0], "ask")            # and serves once

    def test_a_yes_to_a_waiting_decision_this_session_wrote_counts(self):
        """Found, asked about and accepted in one turn: the row was never fetched, and what this session sent says that it named nobody."""
        for connection, held, mode in ((c, b, m) for c, b in ((COMPANY, "company"), (PERSONAL, "personal")) for m in ("default", "bypassPermissions")):
            with self.subTest(pack=held, mode=mode):
                self.session_of(OWNER)
                binding, page, person = getattr(self, held), new_id("dec4"), new_id("de07")
                base = lambda name: binding["databases"][name]  # noqa: E731
                self.post(connection, "notion-fetch", {"id": person}, fake_notion_mcp.row_text(person, {
                    "data_source_id": base("People")["data_source_id"], "database": "People", "database_id": base("People")["database_id"], "title": "", "content": "",
                    "properties": {"Name": "Paul Example", "Notion user": [OWNER]}}))
                why = "Voted by the gardens' assembly, as its newsletter of 3 December says."
                row = self.row((None, None), "Proposed", Title="The gates close at dusk.", Why=why, **{"Evidence sources": None, "Evidence meeting": [new_id("ee07")]})
                if held == "personal":
                    row = dict({k: v for k, v in row.items() if k not in ("Projects", "Access", "Sensitive")}, Dossiers=[PROJECT])
                call = {"parent": {"data_source_id": base("Decisions")["data_source_id"]}, "pages": [{"properties": row}]}
                self.assertEqual(self.guard(connection, "notion-create-pages", call, permission_mode=mode), ("allow", ""))
                self.post(connection, "notion-create-pages", call, as_mcp_content(json.dumps({"pages": [{"id": page}]})))
                accept = self.update(connection, page, {"Status": "Accepted", "Why": why + " Accepted by Paul Example on 24-12-2026.", "Decided by": [person]})
                self.assertEqual(self.guard(connection, "notion-update-page", accept, permission_mode=mode)[0], "ask" if mode == "default" else "deny")  # nobody said yes yet
                self.old = page
                self.asked("the gardens' assembly")
                self.assertEqual(self.guard(connection, "notion-update-page", accept, permission_mode=mode), ("allow", ""))

    def test_a_yes_fills_who_took_it_and_never_changes_it(self):
        self.session_of(EMPLOYEE)
        self.read_people()
        why = self.waiting()
        accept = {"Status": "Accepted", "Why": why + " Accepted by Paul Example on 24-12-2026.", "Decided by": [self.director]}
        self.asked("nobody says who")
        outcome, reason = self.change(**accept)                              # a colleague the question did not name
        self.assertEqual(outcome, "ask")
        self.assertIn("as decided by Nadia Director", reason)
        self.asked("Nadia Director")
        self.assertEqual(self.change(**accept), ("allow", ""))
        self.waiting(**{"Decided by": [self.client]})                        # who took it is named: they keep their place
        self.asked("Ines Marlow")
        self.assertEqual(self.change(**dict(accept, **{"Decided by": [self.me]}))[0], "ask")
        self.assertEqual(self.change(Status="Accepted"), ("allow", ""))
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + self.company["databases"]["Decisions"]["data_source_id"]}},
                  json.dumps({"results": [{"url": "https://app.notion.com/p/" + self.new.replace("-", ""), "Title": "The gates close at dusk.", "Status": "Proposed",
                                           "Scope": "This entity", "Why": why, "Evidence sources": [self.chat], "Access": [OWNER, EMPLOYEE],
                                           "Sensitive": "None", "Supersedes": []}], "has_more": False}))
        self.old = self.new                                                  # a query that does not show it says nothing of it
        self.asked("the gardens' assembly")
        outcome, reason = self.change(**dict(accept, **{"Decided by": [self.me]}))
        self.assertEqual(outcome, "ask", reason)

    def test_one_yes_for_several_names_who_took_each(self):
        self.session_of(EMPLOYEE)
        self.read_people()
        self.fetch_row(self.old, "Decisions", self.row((self.director, OWNER), "Proposed"), "")
        accept = lambda: self.change(Status="Accepted")  # noqa: E731
        outcome, reason = accept()
        self.assertEqual(outcome, "ask")
        self.assertIn("goes to Accepted (Scope This entity), as decided by Nadia Director", reason)
        line = "Accept? « The shop opens at nine. »%s This entity https://app.notion.com/p/" + self.old.replace("-", "")
        for said, wanted in ((line % "", "ask"), (line % " by Nadia Director,", "allow")):
            self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                         "tool_response": {"questions": [{"question": said}], "answers": {said: "Yes, accept them"}}})
            self.assertEqual(accept()[0], wanted, said)

    def test_where_a_hooks_question_may_not_show_it_is_put_through_the_question_tool(self):
        self.session_of(EMPLOYEE)
        self.read_people()
        self.fetch_row(self.old, "Decisions", self.row((self.director, OWNER), "Proposed"), "")
        outcome, reason = self.change("bypassPermissions", Status="Rejected")
        self.assertEqual(outcome, "deny")
        question = reason.splitlines()[2]
        self.assertIn("Nadia Director", question)
        self.assertNotIn("Confirm only if", question)
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                     "tool_response": {"questions": [{"question": question}], "answers": {question: "Yes, write it"}}})
        self.assertEqual(self.change("bypassPermissions", Status="Rejected"), ("allow", ""))

    def seen_in_part(self, connection=COMPANY, ident=None, **row):
        """What a rows query gives of a decision, the columns it left out unknown, as ``reference/lookup.md``'s does."""
        ident, binding = ident or self.old, self.company if connection == COMPANY else self.personal
        held = dict({"url": "https://app.notion.com/p/" + ident.replace("-", ""), "Title": "The shop opens at nine.", "Status": "Accepted", "Scope": "This entity",
                     "Date": "2026-12-24", "Compiled?": "__YES__", "Written by": "Agent"}, **({"Sensitive": "None"} if connection == COMPANY else {}), **row)
        self.post(connection, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + binding["databases"]["Decisions"]["data_source_id"]}},
                  json.dumps({"results": [held], "has_more": False}))

    def test_a_decision_seen_in_part_is_read_before_it_is_changed(self):
        """A query that shows neither Owner nor Decided by says nothing of whose it is: the session reads the decision, then the person is asked, or nobody is."""
        for user, own in ((EMPLOYEE, (self.me, EMPLOYEE)), (OWNER, (self.me, OWNER))):
            other = (self.director, OWNER if user == EMPLOYEE else COLLEAGUE)
            acts = {"replaced": ("Accepted", lambda: self.create(self.row(own, Title="The shop opens at ten.", Supersedes=[self.old]))[0]),  # noqa: B023
                    "retired": ("Accepted", lambda: self.change(**{"Status": "Superseded", "Superseded by": [self.new]})),
                    "given its last day": ("Accepted", lambda: self.change(**{"date:Valid until:start": "2099-01-31", "Superseded by": [self.new]})),
                    "rejected": ("Proposed", lambda: self.change(Status="Rejected")), "reworded": ("Proposed", lambda: self.change(Title="The shop opens at ten.")),
                    "its Why, not shown": ("Proposed", lambda: self.change(Why="Another reason.")),
                    "trashed": ("Proposed", lambda: self.guard(COMPANY, "notion-delete-pages", {"page_ids": [self.old]})),
                    "put back": ("Proposed", lambda: self.guard(COMPANY, "notion-restore-version", {"page": self.old, "version": "v"}))}
            for what, (status, act) in acts.items():
                for by, then in ((other, "ask"), (own, "allow"), ((self.client, None), "allow")):
                    with self.subTest(what, session_of=user, then=then):
                        self.session_of(user)
                        self.read_people(**({"Notion user": [user]}))
                        self.fetch_row(self.director, "People", {"Name": "Nadia Director", "Relationship": "Employee", "Notion user": [other[1]]}, "")
                        self.seen_in_part(Status=status)
                        outcome, reason = act()
                        self.assertEqual(outcome, "deny")
                        for words in ("in part, without its Owner nor its Decided by", "fetch https://app.notion.com/p/%s" % self.old.replace("-", ""), "then send the same call again"):
                            self.assertIn(words, reason)
                        self.fetch_row(self.old, "Decisions", self.row(by, status), "")
                        self.assertEqual(act()[0], then, reason)

    def test_what_a_part_shows_is_enough_when_it_says_whose_it_is(self):
        self.session_of(EMPLOYEE)
        self.read_people(**{"Notion user": [EMPLOYEE]})
        reject = lambda: self.change(Status="Rejected")  # noqa: E731
        for shown, then in (({"Owner": [EMPLOYEE]}, "allow"), ({"Decided by": [self.me]}, "allow"), ({"Owner": [OWNER]}, "ask"), ({"Decided by": [self.director]}, "ask"),
                            ({"Decided by": [self.client]}, "deny"), ({"Owner": [], "Decided by": [self.client]}, "allow"), ({"Owner": [], "Decided by": []}, "allow")):
            with self.subTest(shown):
                self.old = new_id("dec5")
                self.seen_in_part(Status="Proposed", **shown)
                self.assertEqual(reject()[0], then)
        self.old = new_id("dec6")
        self.seen_in_part(Status="Proposed")
        self.assertEqual(self.change(**{"Compiled?": True}), ("allow", ""))                                       # nothing of what it says
        self.assertEqual(self.change(**{"Evidence meeting": [new_id("ee08")]}), ("allow", ""))

    def said_yes(self, *lines):
        question = "Accept them? " + " ".join(lines)
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                     "tool_response": {"questions": [{"question": question}], "answers": {question: "Yes, accept them"}}})

    def test_a_yes_that_accepts_a_decision_is_told_what_it_replaces(self):
        """The decision a waiting one replaces is read before the person is asked: they would agree without knowing that a colleague's goes with it."""
        waits, line = new_id("dec6"), "« The shop opens at ten. » This entity https://app.notion.com/p/%s"
        accept = lambda: self.guard(COMPANY, "notion-update-page", self.update(COMPANY, waits, {"Status": "Accepted"}))  # noqa: E731
        for user, own in ((EMPLOYEE, (self.me, EMPLOYEE)), (OWNER, (self.me, OWNER))):
            other = (self.director, OWNER if user == EMPLOYEE else COLLEAGUE)
            for how in ("unread", "in part", "its decider unread"):
                with self.subTest(how, session_of=user):
                    self.session_of(user)
                    self.fetch_row(self.me, "People", {"Name": "Paul Example", "Notion user": [user]}, "")
                    self.fetch_row(waits, "Decisions", self.row(own, "Proposed", Title="The shop opens at ten.", Supersedes=[self.old]), "")
                    if how == "in part":
                        self.seen_in_part()
                    elif how == "its decider unread":
                        self.fetch_row(self.old, "Decisions", self.row((self.director, None)), "")
                    self.said_yes(line % waits.replace("-", ""))                                # a yes given before it was read counts for nothing
                    outcome, reason = accept()
                    self.assertEqual(outcome, "deny")
                    self.assertIn({"unread": "which this session has not read, so it cannot tell whether a colleague took it", "in part": "in part, without its Owner nor its Decided by",
                                   "its decider unread": "it names https://app.notion.com/p/" + self.director.replace("-", "")}[how], reason)
                    self.fetch_row(self.director, "People", {"Name": "Nadia Director", "Relationship": "Employee", "Notion user": [other[1]]}, "")
                    self.fetch_row(self.old, "Decisions", self.row(other), "")
                    outcome, reason = accept()
                    self.assertEqual(outcome, "ask")                                            # that yes named nobody
                    self.assertIn("It replaces « The shop opens at nine. », decided by Nadia Director", reason)
                    self.said_yes(line % waits.replace("-", ""), "in place of Nadia Director's")
                    self.assertEqual(accept(), ("allow", ""))

    def test_a_yes_does_not_cover_a_colleague_nobody_can_name(self):
        """An older decision has its Owner and no Decided by: no question of the session's own can hold a name, so the guard asks, saying whose it is not."""
        waits = new_id("dec6")
        self.session_of(EMPLOYEE)
        self.read_people(**{"Notion user": [EMPLOYEE]})
        self.fetch_row(self.old, "Decisions", self.row((None, OWNER)), "")
        self.fetch_row(waits, "Decisions", self.row((self.me, EMPLOYEE), "Proposed", Title="The shop opens at ten.", Supersedes=[self.old]), "")
        self.said_yes("« The shop opens at ten. » This entity https://app.notion.com/p/%s another member of the workspace" % waits.replace("-", ""))
        accept = self.update(COMPANY, waits, {"Status": "Accepted"})
        outcome, reason = self.guard(COMPANY, "notion-update-page", accept)
        self.assertEqual(outcome, "ask")
        self.assertIn("It replaces « The shop opens at nine. », decided by another member of the workspace", reason)
        outcome, reason = self.guard(COMPANY, "notion-update-page", accept, permission_mode="bypassPermissions")
        self.assertEqual(outcome, "deny")
        question = reason.splitlines()[2]
        self.assertIn("decided by another member of the workspace", question)
        self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": []},
                                     "tool_response": {"questions": [{"question": question}], "answers": {question: "Yes, write it"}}})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", accept, permission_mode="bypassPermissions"), ("allow", ""))

    def test_a_waiting_one_seen_without_what_it_replaces_is_read(self):
        waits = new_id("dec6")
        self.session_of(EMPLOYEE)
        self.read_people(**{"Notion user": [EMPLOYEE]})
        self.seen_in_part(ident=waits, Status="Proposed", Why="They said so.", Owner=[EMPLOYEE], **{"Decided by": [self.me], "Evidence sources": [self.chat]})
        accept = self.update(COMPANY, waits, {"Status": "Accepted"})
        outcome, reason = self.guard(COMPANY, "notion-update-page", accept)
        self.assertEqual(outcome, "deny")
        self.assertIn("without its Supersedes, so it cannot tell whether it replaces a colleague's decision", reason)
        self.fetch_row(waits, "Decisions", self.row((self.me, EMPLOYEE), "Proposed"), "")
        self.assertEqual(self.guard(COMPANY, "notion-update-page", accept)[0], "ask")

    def test_one_yes_still_covers_what_replaces_nothing_of_a_colleagues(self):
        """Its own earlier decision, a client's, or none: nothing more is read nor asked than the yes itself, once the replaced one was read."""
        waits = new_id("dec6")
        for replaced in (None, (self.me, EMPLOYEE), (self.client, None)):
            with self.subTest(replaced):
                self.session_of(EMPLOYEE)
                self.read_people(**{"Notion user": [EMPLOYEE]})
                if replaced:
                    self.fetch_row(self.old, "Decisions", self.row(replaced), "")
                self.fetch_row(waits, "Decisions", self.row((self.me, EMPLOYEE), "Proposed", Title="The shop opens at ten.", **({"Supersedes": [self.old]} if replaced else {})), "")
                self.said_yes("« The shop opens at ten. » This entity https://app.notion.com/p/" + waits.replace("-", ""))
                self.assertEqual(self.guard(COMPANY, "notion-update-page", self.update(COMPANY, waits, {"Status": "Accepted"})), ("allow", ""))

    def test_a_personal_workspace_has_nobody_else_to_look_for(self):
        for status, write in (("Proposed", {"Status": "Rejected"}), ("Accepted", {"Status": "Superseded", "Superseded by": [self.new]})):
            self.seen_in_part(PERSONAL, Status=status)
            self.assertEqual(self.guard(PERSONAL, "notion-update-page", self.update(PERSONAL, self.old, write)), ("allow", ""))

    def test_what_changes_nothing_of_it_is_not_asked(self):
        self.session_of(EMPLOYEE)
        self.read_people()
        self.fetch_row(self.old, "Decisions", self.row((self.director, OWNER)), "")
        self.assertEqual(self.change(**{"Compiled?": True}), ("allow", ""))
        self.fetch_row(self.old, "Decisions", self.row((self.director, OWNER), "Proposed", Why=None), "")
        self.assertEqual(self.change(Why="« At nine », in the mail of 24-12-2026."), ("allow", ""))   # filled, not reworded
        suggestion = {"page_id": self.old, "property_name": "Title", "old_text": "nine", "new_text": "ten"}
        self.assertEqual(self.guard(COMPANY, "notion-create-suggested-edit", suggestion), ("allow", ""))


class TestOneTimelineRowThroughTheHooks(HookCase):
    """End to end: the observer marks the timeline rows the session created, the mark outlives the
    Compiled? tick and a later fetch of the row, and the guard refuses a second row citing the same source for the same entity,
    naming the first by its link. A row the session only read stays citable."""

    MEETING = new_id("ee11")
    fetch_row = TestV3GuardThroughTheHooks.fetch_row

    def row(self, title, action="Fact"):
        return {"Title": title, "date:Date:start": "2026-12-10", "Action": action, "Projects": [PROJECT], "Access": [OWNER],
                "Sensitive": "None", "Author": [OWNER], "Written by": "Agent", "Evidence meeting": [self.MEETING]}

    def create(self, row):
        return {"parent": {"data_source_id": self.company["databases"]["Memory"]["data_source_id"]},
                "pages": [{"properties": row, "content": "The client said so in the meeting."}]}

    def test_the_second_row_is_refused_through_the_hooks(self):
        first = new_id("ee12")
        create = self.create(self.row("The client wants the app in the second half of 2027"))
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", create), ("allow", ""))
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": first, "url": "https://app.notion.com/p/" + first.replace("-", "")}]})))
        tick = self.update(COMPANY, first, {"Compiled?": True})
        self.assertEqual(self.guard(COMPANY, "notion-update-page", tick), ("allow", ""))
        self.post(COMPANY, "notion-update-page", tick, as_mcp_content(json.dumps({"page_id": first})))
        self.fetch_row(first, "Memory", self.row("The client wants the app in the second half of 2027"), "The client said so in the meeting.")
        self.assertEqual([r["page_id"] for r in session.created_rows(self.session_id, COMPANY, self.env())], [first.replace("-", "")])
        outcome, reason = self.guard(COMPANY, "notion-create-pages", self.create(self.row("The client sent the brief on 10 December")))
        self.assertEqual(outcome, "deny")
        self.assertIn("https://app.notion.com/p/%s" % first.replace("-", ""), reason)
        outcome, reason = self.guard(COMPANY, "notion-create-pages", self.create(self.row("Nothing starts before the quote is signed", "Decision")))
        self.assertEqual(outcome, "deny")
        self.assertIn("a decision is written once", reason)

    def test_a_row_only_read_stays_citable(self):
        older = new_id("ee13")
        self.fetch_row(older, "Memory", self.row("Kick-off held"), "Held at the client's.")
        self.assertEqual(session.created_rows(self.session_id, COMPANY, self.env()), [])
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.create(self.row("The client sent the logo files"))), ("allow", ""))

    def test_the_conversations_sources_row_stays_citable(self):
        """The conversation's Sources row (Channel Chat) the session wrote is not held by the one-row rule: a second thing the
        person says later about the same entity is a second event."""
        conversation = new_id("ee14")
        sources = {"parent": {"data_source_id": self.company["databases"]["Sources"]["data_source_id"]},
                   "pages": [{"properties": {"Title": "Claude conversation 18-12-2026 — Example shop", "Channel": "Chat", "Projects": [PROJECT],
                                             "Access": [OWNER], "Sensitive": "None", "Author": [OWNER], "Written by": "Agent"},
                              "content": "The person said two things."}]}
        self.post(COMPANY, "notion-create-pages", sources, as_mcp_content(json.dumps({"pages": [{"id": conversation, "url": "https://app.notion.com/p/" + conversation.replace("-", "")}]})))
        self.assertEqual(session.chat_sources(self.session_id, COMPANY, self.env()), [conversation.replace("-", "")])
        first, row = new_id("ee15"), dict(self.row("The price is now 5,400 EUR"), **{"Evidence meeting": None, "Evidence sources": [conversation]})
        create = self.create(row)
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": first, "url": "https://app.notion.com/p/" + first.replace("-", "")}]})))
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", self.create(dict(row, Title="Version 2 is planned for March"))), ("allow", ""))


class TestWritesSentTogether(HookCase):
    """``ingest`` sends in one round the writes that do not wait for each other: their results may be recorded at the same time, and
    several rows of one database come in one call."""

    def test_two_edits_of_one_page_recorded_at_once_are_both_kept(self):
        page = new_id("aa71")
        TestV3GuardThroughTheHooks.fetch_row(self, page, "Projects", {"Name": "Loyalty app", "Status": "Active"}, "")
        name = "mcp__%s__notion-update-page" % COMPANY
        values = {"Note %d" % i: "value %d" % i for i in range(12)}
        running = []
        for key, value in values.items():
            proc = subprocess.Popen([sys.executable, "-I", "-B", str(HOOKS / "observe.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, env=self.env())
            proc.stdin.write(json.dumps({
                "hook_event_name": "PostToolUse", "session_id": self.session_id, "cwd": str(self.project), "tool_name": name,
                "tool_input": {"page_id": page, "command": "update_properties", "properties": {key: value}}, "tool_response": json.dumps({"page_id": page})}))
            running.append(proc)
        for proc in running:  # each waits for the end of its input: they go on together
            proc.stdin.close()
            proc.stdin = None
        for proc in running:
            _out, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, err)
        kept = session.known_row(self.session_id, COMPANY, page, self.env())["properties"]
        self.assertEqual({k: v for k, v in kept.items() if k.startswith("Note")}, values)

    def test_several_rows_of_one_database_in_one_call_are_each_recorded(self):
        rows = [dict(task(), Name="Book the room"), dict(task(), Name="Send the quote")]
        create = {"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}, "allow_async": False,
                  "pages": [{"properties": row} for row in rows]}
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", create), ("allow", ""))
        made = [new_id("dd8%d" % i) for i in range(2)]
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [
            {"id": i, "url": "https://app.notion.com/p/" + i.replace("-", "")} for i in made]})))
        known = [session.known_row(self.session_id, COMPANY, i, self.env()) for i in made]
        self.assertEqual([(k["database"], k["properties"]["Name"]) for k in known], [("Tasks", "Book the room"), ("Tasks", "Send the quote")])

    def sent(self, *calls):
        """One round: every call is judged before any result is recorded, the hardest order for the guard."""
        for tool, tool_input, _ids in calls:
            self.assertEqual(self.guard(COMPANY, tool, tool_input), ("allow", ""), tool_input)
        for tool, tool_input, ids in calls:
            made = {"pages": [{"id": i, "url": "https://app.notion.com/p/" + i.replace("-", "")} for i in ids]} if ids else {"page_id": tool_input["page_id"]}
            self.post(COMPANY, tool, tool_input, as_mcp_content(json.dumps(made)))

    def rows(self, database, ids, *rows):
        common = {"Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None", "Author": [OWNER], "Written by": "Agent"}
        return ("notion-create-pages", {"parent": {"data_source_id": self.company["databases"][database]["data_source_id"]}, "allow_async": False,
                                        "pages": [{"properties": dict(common, **r)} for r in rows]}, ids)

    def test_the_guard_takes_the_writes_of_an_ingest_in_its_rounds(self):
        """The ``ingest`` skill, "The six steps": a decision, two values of which one replaces an earlier, an event, a document and the compiled
        truth, in three messages of writes: the source, the rows, the page."""
        fetch = lambda *args: TestV3GuardThroughTheHooks.fetch_row(self, *args)  # noqa: E731
        page, old, event, chosen, facts, plan = PROJECT, new_id("fa01"), new_id("ee01"), new_id("dd01"), [new_id("fa02"), new_id("fa03")], new_id("d0c1")
        said = new_id("50aa")  # the conversation's source row, written in the first round
        fetch(said, "Sources", {"Title": "Claude conversation 10-12-2026 — Example shop", "Channel": "Chat"}, "")
        value = {"Kind": "Fact", "Status": "Active", "date:Valid from:start": "2026-12-10", "Weight": 1, "Confidence": 1, "Evidence sources": [said]}
        fetch(page, "Projects", {"Name": "Example shop", "Status": "Active"}, "## Compiled truth\nThe price is 4,800 EUR.\n## ③ Related\n")
        fetch(old, "Facts & Beliefs", {"Statement": "The price is 4,800 EUR.", "Status": "Active", "Kind": "Fact"}, "")
        self.sent(
            self.rows("Timeline / Evidence", [event], {"Title": "The client sent the shop photos", "date:Date:start": "2026-12-10",
                                                       "Action": "Fact", "Evidence sources": [said]}),
            self.rows("Documents", [plan], {"Title": "Launch plan, example shop", "Kind": "Plan", "Status": "To validate"}),
            self.rows("Decisions", [chosen], {"Title": "Marlow Bakery hosts the shop.", "Status": "Accepted", "Scope": "This entity",
                                              "Why": "The person said so: « they host it from now on ».", "date:Date:start": "2026-12-10",
                                              "Decided by": [new_id("de01")], "Owner": [OWNER], "Evidence sources": [said]}),
            self.rows("Facts & Beliefs", facts, dict(value, Statement="The price is 5,400 EUR.", Supersedes=[old]), dict(value, Statement="Hosting costs 60 EUR a month.")))
        self.sent(
            ("notion-update-page", self.update(COMPANY, old, {"Status": "Superseded", "date:Valid to:start": "2026-12-10"}), None),
            ("notion-update-page", {"page_id": page, "command": "update_content", "content_updates": [
                {"old_str": "The price is 4,800 EUR.", "new_str": "The price is 5,400 EUR; Marlow Bakery hosts the shop."}]}, None),
            ("notion-update-page", self.update(COMPANY, page, {"date:Last reviewed:start": "2026-12-10"}), None))
        self.sent(*[("notion-update-page", self.update(COMPANY, row, {"Compiled?": True}), None) for row in [event, chosen] + facts])
        known = session.known_row(self.session_id, COMPANY, page, self.env())
        self.assertEqual(known["compiled_truth"], "The price is 5,400 EUR; Marlow Bakery hosts the shop.")
        self.assertIn("2026-12-10", json.dumps(known["properties"]))  # neither edit of the page undid the other

    def test_a_decision_just_written_is_not_told_again_as_an_event(self):
        """Claude Code runs the calls that write one after the other (https://code.claude.com/docs/en/agent-sdk/agent-loop#parallel-tool-execution);
        seen on 2.1.358, the second call of a message is judged once the first one's result is recorded. So a decision sent first is known when
        its timeline row is judged; sent after it, or by a host that judges a message whole, it is not, and the row passes."""
        said, chosen = new_id("50aa"), new_id("dd01")
        TestV3GuardThroughTheHooks.fetch_row(self, said, "Sources", {"Title": "Claude conversation 10-12-2026 — Example shop", "Channel": "Chat"}, "")
        told = lambda title: self.rows("Timeline / Evidence", [new_id("ee01")], {"Title": title, "date:Date:start": "2026-12-10", "Action": "Fact",  # noqa: E731
                                                                                  "Evidence sources": [said]})[1]
        repeated, else_happened = told("Nadia decided that the day rate is 700 EUR"), told("The client visited the shop")
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", repeated)[0], "allow")  # judged before the decision is recorded
        self.sent(self.rows("Decisions", [chosen], {"Title": "The day rate is 700 EUR.", "Status": "Accepted", "Scope": "This entity",
                                                    "Why": "The person said so: « 700 from now on ».", "date:Date:start": "2026-12-10",
                                                    "Decided by": [new_id("de01")], "Owner": [OWNER], "Evidence sources": [said]}))
        outcome, reason = self.guard(COMPANY, "notion-create-pages", repeated)
        self.assertEqual(outcome, "deny")
        self.assertIn("repeats the decision « The day rate is 700 EUR. » (https://app.notion.com/p/%s)" % chosen.replace("-", ""), reason)
        self.assertEqual(self.guard(COMPANY, "notion-create-pages", else_happened), ("allow", ""))

    def test_one_wrong_row_refuses_the_call_and_is_named(self):
        create = {"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]},
                  "pages": [{"properties": dict(task(), Name="Book the room")}, {"properties": dict(task(), Name="Send the quote", Shade="Blue")}]}
        outcome, reason = self.guard(COMPANY, "notion-create-pages", create)
        self.assertEqual(outcome, "deny")
        self.assertIn("Tasks declares no property 'Shade'", reason)


class TestTheReplyHook(HookCase):
    """The Stop hook reads the turn's last message (``last_assistant_message``,
    https://code.claude.com/docs/en/hooks#stop-input) and blocks the stop once when it states a number of rows that the rows it
    lists do not match (``decision: "block"`` with a reason, https://code.claude.com/docs/en/hooks#stop-decision-control). It
    never blocks twice in a row (``stop_hook_active``), and it is silent on a machine with no binding."""

    fetch_row = TestV3GuardThroughTheHooks.fetch_row

    def stop(self, message, active=False, env=None):
        code, out, err = self.run_hook("reply.py", {"hook_event_name": "Stop", "stop_hook_active": active,
                                                    "last_assistant_message": message}, env)
        self.assertEqual(code, 0, err)
        return json.loads(out) if out.strip() else None

    def reply(self, stated, rows):
        lines = ["The register holds %d decisions for the client:" % stated]
        lines += ["- A decision ([decision](https://app.notion.com/p/%s))." % r.replace("-", "") for r in rows]
        return "\n".join(lines)

    def test_a_count_the_list_does_not_match_blocks_once(self):
        rows = [new_id("dd2%d" % i) for i in range(3)]
        for row in rows:
            self.fetch_row(row, "Decisions", {"Title": "A decision", "Status": "Accepted"}, "")
        out = self.stop(self.reply(4, rows))
        self.assertEqual(out["decision"], "block")
        self.assertIn("« 4 decisions »", out["reason"])
        self.assertIn("a list of 3", out["reason"])
        self.assertIsNone(self.stop(self.reply(4, rows), active=True))  # the continuation it asked for is not blocked again
        self.assertIsNone(self.stop(self.reply(3, rows)))

    def test_silent_without_a_binding_or_a_message(self):
        env = dict(self.env(), ABRAIN_BINDING_PATH=str(Path(self.tmp.name) / "none"))
        self.assertIsNone(self.stop("The register holds 5 decisions.", env=env))
        self.assertIsNone(self.stop(""))

    def test_the_hooks_are_declared_on_stop(self):
        """The count holds the end of the turn; the second look runs beside it, in the background."""
        config = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual([(h["args"][-1], h.get("asyncRewake", False), "async" in h) for g in config["Stop"] for h in g["hooks"]],
                         [("${CLAUDE_PLUGIN_ROOT}/hooks/reply.py", False, False), ("${CLAUDE_PLUGIN_ROOT}/hooks/look.py", True, False)])
        self.assertNotIn("matcher", config["Stop"][0])  # Stop takes no matcher


FAKE_VERIFIER = """import json, sys
prompt = sys.stdin.read()
verdict, out = sys.argv[1], sys.argv[2]
with open(out, "a", encoding="utf-8") as handle:
    handle.write(prompt + "\\n=====\\n")
text = open(verdict, encoding="utf-8").read()
if text.startswith("EXIT"):
    sys.stderr.write("could not sign in")
    sys.exit(3)
print(json.dumps({"type": "result", "result": text}))
"""


class TestVerifyBeforeReporting(HookCase):
    """The Stop hook's second look. On a turn that wrote to the brain or read it, one verifier call (here a
    stand-in set by ABRAIN_VERIFY_COMMAND, in place of claude -p in safe mode) checks the turn's writes and last message against what
    the session fetched or was told, with its checklist; a flag blocks the stop once, its fix asking to repair only a real
    error, by a short correction, and to say in one line that the point stands for a wrong flag; a second stop is never blocked; a verifier that cannot run blocks
    nothing."""

    REQUEST = "J'ai un point avec Ines Marlow le 10 décembre 2026 : prépare-moi les dernières décisions."
    FETCHED = "<page url=\"https://app.notion.com/p/%s\">Invoices go out on the first working day. Date: 2026-03-17. Status: (imported)</page>" % ("d" * 32)

    def setUp(self):
        super().setUp()
        base = Path(self.tmp.name)
        self.script = base / "fake_verifier.py"
        self.script.write_text(FAKE_VERIFIER, encoding="utf-8")
        self.verdict, self.prompts = base / "verdict.txt", base / "prompts.txt"
        self.transcript = base / "transcript.jsonl"

    def verifier_env(self, **extra):
        """A session nobody attends: the look holds the end of the turn (``TestTheLookInTheBackground`` has the other)."""
        return dict(dict(self.env(), ABRAIN_VERIFY_COMMAND="%s -I %s %s %s" % (sys.executable, self.script, self.verdict, self.prompts),
                         ABRAIN_VERIFY="on", CLAUDE_CODE_SESSION_ATTENDED="0"), **extra)

    def answer(self, **errors):
        verdict = {k: {"verdict": "ok", "evidence": "checked", "repair": ""} for k in ("i", "ii", "iii", "iv", "v")}
        for item, (evidence, repair) in errors.items():
            verdict[item] = {"verdict": "error", "evidence": evidence, "repair": repair}
        self.verdict.write_text("Here is my verdict:\n" + json.dumps(verdict, ensure_ascii=False), encoding="utf-8")

    def write_transcript(self, tools):
        """A session as Claude Code records it: the person's request, then each Notion call and its result."""
        entries = [{"type": "user", "message": {"role": "user", "content": self.REQUEST}}]
        for index, (name, tool_input, result) in enumerate(tools):
            entries.append({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_%d" % index, "name": name, "input": tool_input}]}})
            entries.append({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_%d" % index, "content": result}]}})
        self.transcript.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")

    def stop(self, message, active=False, env=None):
        code, out, err = self.run_hook("reply.py", {"hook_event_name": "Stop", "stop_hook_active": active, "last_assistant_message": message,
                                                    "transcript_path": str(self.transcript)}, env or self.verifier_env())
        self.assertEqual(code, 0, err)
        return json.loads(out) if out.strip() else None

    def calls(self):
        return self.prompts.read_text(encoding="utf-8").count("\n=====\n") if self.prompts.exists() else 0

    def outcomes(self):
        path = session.session_dir(self.session_id, self.env()) / "verify.jsonl"
        return [json.loads(l)["outcome"] for l in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def read_decisions(self):
        return [("mcp__%s__notion-query-data-sources" % COMPANY, {"data": {"mode": "rows"}}, self.FETCHED)]

    def test_a_turn_with_no_brain_tool_is_not_checked(self):
        self.write_transcript([("Read", {"file_path": "/tmp/notes.md"}, "some notes")])
        self.answer()
        self.assertIsNone(self.stop("Here is the plan for the refactor."))
        self.assertEqual(self.calls(), 0)
        self.assertEqual(self.outcomes(), ["skipped"])

    def test_a_seeded_wrong_date_blocks_once_with_the_fix(self):
        self.write_transcript(self.read_decisions())
        self.answer(iv=("the reply says « Le 12 mars » for the invoicing decision; its fetched row says Date: 2026-03-17",
                        "say « le 17 mars 2026 »"))
        reply = "La dernière décision : le 12 mars, factures le premier jour ouvré du mois."
        out = self.stop(reply)
        self.assertEqual(out["decision"], "block")
        for words in ("abrain, verify before reporting", "(iv) the reply says « Le 12 mars »", "Repair proposed: say « le 17 mars 2026 »",
                      "Who acts: you, before this turn ends", "Repair only a real error",
                      "end the turn with a short correction that reads alone: the point, what is right, its link",
                      "Send the whole message again only when it would mislead without that",
                      "When a flag is wrong, one line that reads alone says the point stands, with its link"):
            self.assertIn(words, out["reason"])
        self.assertNotIn("previous answer", out["reason"])
        prompt = self.prompts.read_text(encoding="utf-8")
        for words in (verify_module().CHECKLIST, self.REQUEST, "Date: 2026-03-17", reply, "ITS FINAL REPLY", "WHAT IT READ IN NOTION"):
            self.assertIn(words, prompt)
        self.assertIsNone(self.stop(reply, active=True))  # the continuation it asked for is never blocked again
        self.assertEqual(self.calls(), 1)                 # nor checked again
        self.assertEqual(self.outcomes(), ["blocked"])

    def test_a_correct_session_is_not_blocked(self):
        self.write_transcript(self.read_decisions())
        self.answer()
        self.assertIsNone(self.stop("La dernière décision : le 17 mars 2026, factures le premier jour ouvré du mois (import, non revue)."))
        self.assertEqual(self.calls(), 1)
        self.assertEqual(self.outcomes(), ["passed"])

    def test_an_item_left_unjudged_is_not_a_pass(self):
        """Five keys with nothing in them used to read as « passed ». An error said beside an unjudged item is still reported."""
        verify = verify_module()
        fine = {i: {"verdict": "ok", "evidence": ""} for i in verify.ITEMS}
        self.assertEqual(verify._json_in(json.dumps(fine)), fine)
        for left in ({}, None, "ok", {"evidence": "x"}, {"verdict": ""}, {"verdict": "perhaps"}):
            with self.subTest(left):
                self.assertIsNone(verify._json_in(json.dumps(dict(fine, iii=left))))
        self.assertIsNone(verify._json_in(json.dumps({i: {} for i in verify.ITEMS})))
        partly = dict(fine, i={}, iv={"verdict": "error", "evidence": "a wrong date"})
        self.assertEqual(verify.flags(verify._json_in(json.dumps(partly))), ["(iv) a wrong date"])

    def test_a_second_stop_never_blocks(self):
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        self.assertIsNone(self.stop("Le 12 mars.", active=True))
        self.assertEqual(self.calls(), 0)

    def test_a_write_alone_opens_the_check_and_its_call_is_in_the_material(self):
        create = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]},
                  "pages": [{"properties": {"Title": "Nothing starts before the quote is signed", "Scope": "This entity"}}]}
        self.write_transcript([("mcp__%s__notion-create-pages" % COMPANY, create, json.dumps({"pages": [{"id": new_id("ab01")}]}))])
        self.answer()
        self.assertIsNone(self.stop("Recorded: the decision, linked to the loyalty app."))
        prompt = self.prompts.read_text(encoding="utf-8")
        self.assertIn("Nothing starts before the quote is signed", prompt.split("WHAT IT WROTE", 1)[1])

    def test_a_verifier_that_cannot_run_blocks_nothing_and_says_so(self):
        self.write_transcript(self.read_decisions())
        for verdict, why in (("EXIT", "ended with code 3"), ("I think it is fine.", "holds no verdict on the five items")):
            with self.subTest(why):
                self.verdict.write_text(verdict, encoding="utf-8")
                out = self.stop("La dernière décision : le 17 mars 2026.")
                self.assertNotIn("decision", out)
                self.assertIn("the reply's second look did not run", out["systemMessage"])
                self.assertIn(why, out["systemMessage"])
        self.assertEqual(self.outcomes(), ["failed", "failed"])

    def test_the_switch_and_the_verifiers_own_session(self):
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        for value in ("off", "", " OFF ", "0", "no"):  # off unless a person turns it on
            self.assertIsNone(self.stop("Le 12 mars.", env=self.verifier_env(ABRAIN_VERIFY=value)), value)
        unset = self.verifier_env()
        unset.pop("ABRAIN_VERIFY")
        self.assertIsNone(self.stop("Le 12 mars.", env=unset))
        self.assertIsNone(self.stop("The register holds 9 decisions.", env=self.verifier_env(ABRAIN_VERIFYING="1")))
        self.assertEqual((self.calls(), self.outcomes()), (0, []))
        self.assertIsNotNone(self.stop("Le 12 mars.", env=self.verifier_env(ABRAIN_VERIFY="On")))
        self.assertEqual(self.calls(), 1)

    def test_off_nothing_of_it_is_loaded_nor_the_transcript_read(self):
        """The normal use: neither Stop hook imports the look, and the background one imports nothing of the plugin."""
        payload = json.dumps({"hook_event_name": "Stop", "session_id": self.session_id, "last_assistant_message": "Le 12 mars.",
                              "transcript_path": str(self.transcript)})  # there is no such file, and nothing says so
        env = self.verifier_env()
        env.pop("ABRAIN_VERIFY")
        for name, absent in (("reply.py", ("verify", "subprocess")), ("look.py", ("verify", "checks", "session", "json", "subprocess"))):
            proc = subprocess.run([sys.executable, "-I", "-B", "-X", "importtime", str(HOOKS / name)], input=payload, capture_output=True, text=True, env=env)
            self.assertEqual((proc.returncode, proc.stdout), (0, ""), proc.stderr[-300:])
            loaded = {line.rsplit("|", 1)[-1].strip() for line in proc.stderr.splitlines() if line.startswith("import time:")}
            self.assertGreater(len(loaded), 3)
            self.assertEqual(loaded & set(absent), set(), name)
        self.assertEqual(self.outcomes(), [])

    def test_a_turn_already_flagged_is_not_checked_again(self):
        """Once per turn even when the repair called tools and its stop is not marked as continued (``stop_hook_active`` false)."""
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        self.assertEqual(self.stop("Le 12 mars.")["decision"], "block")
        self.assertIsNone(self.stop("Le 17 mars (corrigé)."))
        self.assertEqual(self.calls(), 1)
        self.assertEqual(self.outcomes(), ["blocked", "skipped"])

    def test_the_material_holds_the_other_sources_and_the_layout_the_session_was_told(self):
        """A value taken from a file, a mail or a web page is in the material (cut), so it is not flagged as unfounded; the start text's
        layout is given as context, never as a source of a value."""
        self.write_transcript(self.read_decisions() + [("Read", {"file_path": "/tmp/spec.md"}, "Specification of 01-06-2026: orders up to 14 days ahead.")])
        self.answer()
        self.stop("The shop now takes orders up to 14 days ahead.")
        prompt = self.prompts.read_text(encoding="utf-8")
        self.assertIn("orders up to 14 days ahead", prompt.split("WHAT ITS OTHER TOOLS RETURNED", 1)[1])
        self.assertIn("an empty Status beside Imported status: an imported decision not yet reviewed", prompt)

    def test_retiring_a_page_is_no_stale_page_and_a_missing_property_flag_is_wrong_by_default(self):
        """Item (iii) leaves out the page being retired (a flag there makes a session edit the retired
        page); the verifier is told a fetch of a page below a wiki root shows no wiki properties; and a flag whose only evidence is
        « the fetch shows no X » is wrong by default."""
        verify = verify_module()
        self.assertIn("except the page being retired or one the request says to leave as it is", verify.CHECKLIST)
        self.write_transcript(self.read_decisions())
        self.answer(iii=("the Courier pilot page still says the pilot is planned", "confirm the page no longer presents it"))
        out = self.stop("Retired the Courier pilot page (Status Archived).")
        prompt = self.prompts.read_text(encoding="utf-8")
        self.assertIn("A fetch of a page below a wiki root shows none of its wiki properties", prompt)
        self.assertIn("except the page being retired", prompt)
        for words in ("A flag whose only evidence is that a fetch of a page below a wiki root lists no such property is wrong by default",
                      "a write the tool accepted is its own confirmation"):
            self.assertIn(words, out["reason"])

    def test_a_count_and_a_flag_make_one_block(self):
        rows = [new_id("dd3%d" % i) for i in range(2)]
        for row in rows:
            TestV3GuardThroughTheHooks.fetch_row(self, row, "Decisions", {"Title": "A decision", "Status": "Accepted"}, "")
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        reply = "\n".join(["The register holds 3 decisions:"] + ["- [decision](https://app.notion.com/p/%s)" % r.replace("-", "") for r in rows])
        out = self.stop(reply)
        self.assertIn("« 3 decisions »", out["reason"])
        self.assertIn("abrain, verify before reporting", out["reason"])
        self.assertEqual(out["reason"].count("a short correction that reads alone"), 2)  # the two ask for the same thing
        self.assertNotIn("write the whole last message again", out["reason"])

    def test_the_default_verifier_is_claude_in_safe_mode_with_no_tool(self):
        verify = verify_module()
        bin_dir = Path(self.tmp.name) / "bin"
        bin_dir.mkdir()
        (bin_dir / "claude").write_text("#!/bin/sh\n", encoding="utf-8")
        (bin_dir / "claude").chmod(0o755)
        command = verify.verifier_command({"PATH": str(bin_dir)})
        self.assertEqual(command[1:], ["-p", "--safe-mode", "--model", "sonnet", "--tools", "", "--strict-mcp-config",
                                       "--no-session-persistence", "--output-format", "json"])
        self.assertIsNone(verify.verifier_command({"PATH": str(Path(self.tmp.name) / "empty")}))
        seen = {}

        def runner(cmd, **kwargs):
            seen.update(kwargs)
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": json.dumps({k: {"verdict": "ok"} for k in verify.ITEMS})}), "")
        self.assertEqual(verify.flags(verify.run_verifier("p", {"PATH": str(bin_dir)}, runner)), [])
        self.assertEqual(seen["env"][verify.SENTINEL], "1")         # abrain's Stop hook stays out of the verifier's own session
        self.assertEqual(seen["timeout"], verify.TIMEOUT)
        config = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        for hook in config["Stop"][0]["hooks"]:
            self.assertGreater(hook["timeout"], verify.TIMEOUT)


class TestTheLookInTheBackground(TestVerifyBeforeReporting):
    """In a session a person attends, the reply goes out at once and ``hooks/look.py`` looks at it meanwhile: exit code 2 wakes Claude with
    the finding on stderr (https://code.claude.com/docs/en/hooks#run-hooks-in-the-background). The entries are written as Claude Code
    2.1.358 writes them: a finding that wakes an idle session is a user entry, one that arrives during a turn a ``queued_command``."""

    WRONG = "La dernière décision : le **12 mars**, factures le premier jour ouvré du mois."

    def verifier_env(self, **extra):
        return super().verifier_env(**dict({"CLAUDE_CODE_SESSION_ATTENDED": "1"}, **extra))

    def look(self, message, active=False, env=None):
        code, out, err = self.run_hook("look.py", {"hook_event_name": "Stop", "stop_hook_active": active, "last_assistant_message": message,
                                                   "transcript_path": str(self.transcript)}, env or self.verifier_env())
        self.assertEqual(out, "")
        self.assertIn(code, (0, 2), err)
        self.assertEqual(code == 2, bool(err))
        return err

    def stop(self, message, active=False, env=None):
        """What the look passes over or skips is the same as in the foreground; the tests below say what differs."""
        return self.look(message, active, env) or None

    def add(self, *entries):
        with open(str(self.transcript), "a", encoding="utf-8") as out:
            out.write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))

    def woken(self, finding):
        return {"type": "user", "uuid": "w1", "origin": {"kind": "task-notification"}, "message": {"role": "user", "content": self.wrapped(finding)}}

    def wrapped(self, finding):
        return ("<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n<system-reminder>\nStop hook blocking "
                "error from command \"Stop\": %s\n</system-reminder>" % finding)

    def queued(self, text, kind, uuid):
        return {"type": "attachment", "uuid": uuid, "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": kind}}}

    def asked(self, text, uuid):
        return {"type": "user", "uuid": uuid, "message": {"role": "user", "content": text}}

    def fetched(self, ident):
        return {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": ident, "name": "mcp__%s__notion-fetch" % COMPANY, "input": {"id": "a-page"}}]}}

    def test_a_seeded_wrong_date_blocks_once_with_the_fix(self):
        """Here: the end of the turn waits for nothing, then the finding names the reply and its request."""
        self.write_transcript(self.read_decisions())
        self.answer(iv=("the reply says « Le 12 mars » for the invoicing decision; its fetched row says Date: 2026-03-17", "say « le 17 mars 2026 »"))
        code, out, err = self.run_hook("reply.py", {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": self.WRONG,
                                                    "transcript_path": str(self.transcript)}, self.verifier_env())
        self.assertEqual((code, out, err, self.calls(), self.outcomes()), (0, "", "", 0, []))
        finding = self.look(self.WRONG)
        for words in ("the one that begins « La dernière décision : le 12 mars , factures le premier jour ouvré du mois. »",
                      "to the request that begins « %s" % self.REQUEST[:30], "The person has it already", "(iv) the reply says « Le 12 mars »",
                      "Repair proposed: say « le 17 mars 2026 »", "Repair only a real error that no later message of yours has corrected",
                      "a request under way is finished too", "a short correction that reads alone", "Never send that reply again",
                      "one line says that the reply stands"):
            self.assertIn(words, finding)
        self.assertEqual(self.outcomes(), ["started", "blocked"])

    def test_a_verifier_that_cannot_run_blocks_nothing_and_says_so(self):
        """Claude Code shows no message of a background hook: the person reads it at their next message, once."""
        self.write_transcript(self.read_decisions())
        self.verdict.write_text("EXIT", encoding="utf-8")
        self.assertEqual(self.look("La dernière décision : le 17 mars 2026."), "")
        self.assertEqual(self.outcomes(), ["started", "failed"])

        def prompted():
            code, out, err = self.run_hook("prompt.py", {"hook_event_name": "UserPromptSubmit", "prompt": "And then?"})
            self.assertEqual(code, 0, err)
            return json.loads(out)["systemMessage"] if out else None
        shown = prompted()
        for words in ("the second look did not run", "ended with code 3", "the reply that begins « La dernière décision : le 17 mars 2026. » is not verified"):
            self.assertIn(words, shown)
        self.assertIsNone(prompted())

    def test_a_correct_session_is_not_blocked(self):
        self.write_transcript(self.read_decisions())
        self.answer()
        self.assertEqual(self.look("La dernière décision : le 17 mars 2026."), "")
        self.assertEqual(self.outcomes(), ["started", "passed"])

    def test_a_turn_already_flagged_is_not_checked_again(self):
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        self.add(self.woken(self.look("Le 12 mars.")))
        for active in (True, False):  # the correction, whether or not Claude Code says that a stop hook asked for it
            self.assertEqual(self.look("Le 17 mars (corrigé).", active), "")
        self.assertEqual(self.calls(), 1)
        self.assertEqual(self.outcomes(), ["started", "blocked", "skipped"])

    def test_a_request_made_during_the_correction_has_its_own_look(self):
        """The person has the reply, so they may write while Claude corrects it: the message that ends that turn answers them too."""
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        self.add(self.woken(self.look("Le 12 mars.")), self.queued("And who took it?", "human", "q1"), self.fetched("t9"))
        self.assertIn("(iv) a wrong date", self.look("Le 17 mars. Nadia took it.", active=True))
        self.assertEqual(self.look("Le 17 mars. Nadia took it, I maintain.", active=True), "")  # once for that request too
        self.assertEqual(self.calls(), 2)

    def test_a_finding_that_arrives_during_the_next_turn(self):
        """The next reply has its own look, whose material does not hold the finding: it is no source of a value."""
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date, 12 mars", "fix it"))
        finding = self.look("Le 12 mars.")
        self.add(self.asked("Thanks. What is planned next?", "u2"), self.fetched("t9"), self.queued(self.wrapped(finding), "task-notification", "a1"))
        self.answer()
        self.assertEqual(self.look("Next: the launch. One correction: le 17 mars."), "")
        self.assertEqual(self.outcomes(), ["started", "blocked", "started", "passed"])
        shown = self.prompts.read_text(encoding="utf-8").split("\n=====\n")[1]
        self.assertIn("What is planned next?", shown)
        self.assertNotIn("a wrong date, 12 mars", shown)
        self.assertNotIn("Stop hook feedback", shown)

    def test_the_looks_of_two_replies_at_once_each_report_on_their_own(self):
        self.answer(iv=("a wrong date", "fix it"))
        slow = "import sys, time\ntime.sleep(1.0)\n" + self.script.read_text(encoding="utf-8")
        self.script.write_text(slow, encoding="utf-8")
        self.write_transcript(self.read_decisions())
        running = []
        for uuid, reply in (("u2", "Le 12 mars."), ("u3", "The launch is in May.")):
            self.add(self.asked("A question, %s" % uuid, uuid), self.fetched("t" + uuid))
            proc = subprocess.Popen([sys.executable, "-I", "-B", str(HOOKS / "look.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, env=self.verifier_env())
            proc.stdin.write(json.dumps({"hook_event_name": "Stop", "session_id": self.session_id, "last_assistant_message": reply,
                                         "transcript_path": str(self.transcript)}))
            proc.stdin.close()
            proc.stdin = None
            running.append((proc, uuid, reply))
            deadline = time.time() + 20
            while self.outcomes().count("started") < len(running) and time.time() < deadline:
                time.sleep(0.02)
        self.assertEqual(self.outcomes(), ["started", "started"])  # both under way
        for proc, uuid, reply in running:
            _out, err = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("the one that begins « %s », to the request that begins « A question, %s »" % (reply, uuid), err)

    def test_a_session_nobody_attends_is_left_to_the_other_hook(self):
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        self.assertEqual(self.look("Le 12 mars.", env=self.verifier_env(CLAUDE_CODE_SESSION_ATTENDED="0")), "")
        self.assertEqual(self.calls(), 0)

    def test_a_count_and_a_flag_make_one_block(self):
        """Here each on its own: the count at the end of the turn, the flag when the look ends."""
        rows = [new_id("dd3%d" % i) for i in range(2)]
        for row in rows:
            TestV3GuardThroughTheHooks.fetch_row(self, row, "Decisions", {"Title": "A decision", "Status": "Accepted"}, "")
        self.write_transcript(self.read_decisions())
        self.answer(iv=("a wrong date", "fix it"))
        reply = "\n".join(["The register holds 3 decisions:"] + ["- [decision](https://app.notion.com/p/%s)" % r.replace("-", "") for r in rows])
        code, out, err = self.run_hook("reply.py", {"hook_event_name": "Stop", "last_assistant_message": reply,
                                                    "transcript_path": str(self.transcript)}, self.verifier_env())
        self.assertIn("« 3 decisions »", json.loads(out)["reason"])
        self.assertNotIn("second look", out)
        self.assertIn("(iv) a wrong date", self.look(reply))

    def test_retiring_a_page_is_no_stale_page_and_a_missing_property_flag_is_wrong_by_default(self):
        self.write_transcript(self.read_decisions())
        self.answer(iii=("the Courier pilot page still says the pilot is planned", "confirm the page no longer presents it"))
        self.assertIn("lists no such property is wrong by default", self.look("Retired the Courier pilot page (Status Archived)."))


def verify_module():
    import verify
    return verify
