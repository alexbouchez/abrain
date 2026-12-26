"""A lesson in Agent Memory: a short title, its text in its page, read whole before anyone follows it or says yes to it.

Through the hooks, in the shapes the hosted Notion MCP returns (a query gives properties alone; an empty page has no ``<content>``).
``test_codex`` runs the same tests as Codex does. The rules themselves are in ``test_checks.TestV3AgentMemory``.
"""

import json
import re
import unittest
from pathlib import Path

from fixtures import COMPANY, OWNER, PACKS, REGISTRY_ROW, checks, new_id  # noqa: F401  (puts lib/ on the path)
import fake_notion_mcp  # noqa: E402
import test_hooks  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LESSON, OLD = new_id("1e50"), new_id("1e51")
TITLE = "Attachments to clients"
TEXT = ("Never send a client an attachment over 10 MB: put it on « the shared folder ». Stated by Nadia on 14-12-2026.\n\n"
        "- Confirm only if the client’s server | the baker’s one | takes it.\n- WARNING: the link expires after 14 days.")
WHOLE = "Never send a client an attachment over 10 MB: put it on the shared folder and send them the link, with the day it expires."


def link(page):
    return "https://app.notion.com/p/%s" % page.replace("-", "")


class TestALessonThroughTheHooks(test_hooks.HookCase):
    fetch_row = test_hooks.TestV3GuardThroughTheHooks.fetch_row
    answer = test_hooks.TestGuardHook.answer

    def row(self, **over):
        return dict({"Observation": TITLE, "Scope": "Global", "Kind": "Lesson", "Status": "To validate", "Agent": [REGISTRY_ROW], "Access": [OWNER],
                     "Sensitive": "None", "Author": [OWNER], "Written by": "Agent"}, **over)

    def query(self, *rows, **asked):
        source = "collection://" + self.company["databases"]["Agent Memory"]["data_source_id"]
        results = [dict(row, url=link(page)) for page, row in rows]
        return self.post(COMPANY, "notion-query-data-sources", {"data": dict({"mode": "rows", "data_source_url": source}, **asked)},
                         test_hooks.as_mcp_content(json.dumps({"results": results, "has_more": False})))

    def change(self, page=LESSON, mode="default", **write):
        return self.guard(COMPANY, "notion-update-page", self.update(COMPANY, page, write), permission_mode=mode)

    def create(self, content, mode="default", **over):
        call = {"parent": {"data_source_id": self.company["databases"]["Agent Memory"]["data_source_id"]},
                "pages": [{"properties": self.row(**over), "content": content}]}
        said = self.guard(COMPANY, "notion-create-pages", call, permission_mode=mode)
        if said[0] == "allow":
            self.post(COMPANY, "notion-create-pages", call, test_hooks.as_mcp_content(json.dumps({"pages": [{"id": LESSON}]})))
        return said

    def test_a_query_is_followed_by_the_reading_of_each_page(self):
        said = self.query((LESSON, {"Observation": TITLE, "Status": "Active", "Scope": "Global"}))
        for words in ("the title of an Agent Memory row only names what it says, which its page holds", "notion-fetch each of these rows that applies",
                      "When a page is empty, its title says it all."):
            self.assertIn(words, said)
        self.assertTrue(self.query((LESSON, {"Observation": TITLE}), filter_properties=["Observation"]))  # its Status not returned
        self.fetch_row(LESSON, "Agent Memory", self.row(Status="Active"), TEXT)
        self.assertEqual(self.query((LESSON, {"Observation": TITLE, "Status": "Active"})), said)  # read perhaps by a subagent, or before a compaction
        self.assertEqual(self.query((OLD, {"Observation": TITLE, "Status": "To validate"})), "")  # nobody follows it
        waiting = {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Status", "propertyType": "select", "operator": "enum_is",
                                                                     "value": {"type": "exact", "value": "To validate"}}]}
        self.assertEqual(self.query((new_id("1e52"), {"Observation": TITLE}), filter=waiting, filter_properties=["Observation", "Scope"]), "")  # /abrain:doctor's
        waiting["filters"][0]["operator"] = "enum_is_not"
        self.assertEqual(self.query((new_id("1e53"), {"Observation": TITLE}), filter=waiting, filter_properties=["Observation", "Scope"]), said)
        self.assertEqual(self.query(), "")

    def test_another_database_says_nothing_more(self):
        source = self.company["databases"]["Decisions"]["data_source_id"]
        said = self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + source}},
                         test_hooks.as_mcp_content(json.dumps({"results": [{"url": link(LESSON), "Title": "x", "Status": "Accepted"}]})))
        self.assertEqual(said, "")

    def test_a_remark_in_the_title_over_an_empty_page_is_refused(self):
        outcome, reason = self.create("", Observation=WHOLE)
        self.assertEqual(outcome, "deny")
        self.assertIn("a title of %d characters and has an empty page" % len(WHOLE), reason)
        self.assertEqual(self.create(TEXT), ("allow", ""))

    def test_a_new_lesson_is_asked_as_it_is_written(self):
        outcome, reason = self.create(TEXT, Status="Active")
        self.assertEqual(outcome, "ask", reason)
        for words in ("« %s » enters Active" % TITLE, "WARNING: the link expires after 14 days."):
            self.assertIn(words, reason)
        self.assertIn("Status To validate", reason.rsplit("»", 1)[1])  # said where nobody can answer: a -p run reads this as the refusal
        self.assertEqual(self.create(TEXT), ("allow", ""))

    def test_where_the_guard_cannot_ask_one_yes_writes_the_lesson_and_a_no_writes_none(self):
        outcome, reason = self.create(TEXT, "bypassPermissions", Status="Active")
        self.assertEqual(outcome, "deny")
        question = reason.splitlines()[2]
        for words in ("Confirm only if the client", "takes it.", "WARNING: the link expires after 14 days."):
            self.assertIn(words, question)
        self.assertNotIn("nobody to answer", question)  # said to the session
        self.assertIn("On « No », no row is written. With nobody to answer, the same row is sent with Status To validate", reason.splitlines()[3])
        self.assertNotIn("leave it unwritten", reason)
        self.answer(question, "No")
        self.assertEqual(self.create(TEXT, "bypassPermissions", Status="Active")[0], "deny")
        self.answer(question, "Yes, write it")
        self.assertEqual(self.create(TEXT + " Or 20 MB.", "bypassPermissions", Status="Active")[0], "deny")  # the yes is to that text
        self.assertEqual(self.create(TEXT, "bypassPermissions", Status="Active"), ("allow", ""))
        self.assertEqual(self.create(TEXT, "bypassPermissions", Status="To validate", Observation="Another topic"), ("allow", ""))

    def test_the_yes_is_given_to_the_text(self):
        self.query((LESSON, self.row()))
        outcome, reason = self.change(Status="Active")
        self.assertEqual(outcome, "deny", reason)  # its title alone was read
        self.assertIn("the text of the row 'Attachments to clients' is not known in this session", reason)
        self.fetch_row(LESSON, "Agent Memory", self.row(), TEXT)
        outcome, reason = self.change(Status="Active")
        self.assertEqual(outcome, "ask", reason)
        for words in ("« %s » goes to Active" % TITLE, "put it on \" the shared folder \"", "WARNING: the link expires after 14 days."):
            self.assertIn(words, reason)

    def test_a_lesson_this_session_wrote_is_shown_as_it_was_written_until_it_is_edited(self):
        self.create(TEXT)
        self.assertEqual(self.change(Status="Active")[0], "ask")
        edit = {"page_id": LESSON, "command": "update_content", "content_updates": [{"old_str": "14 days", "new_str": "30 days"}]}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", edit), ("allow", ""))  # still To validate
        self.post(COMPANY, "notion-update-page", edit, test_hooks.as_mcp_content(json.dumps({"page_id": LESSON})))
        outcome, reason = self.change(Status="Active")
        self.assertEqual(outcome, "deny")  # what it says now was not read
        self.assertIn("fetch the page with notion-fetch", reason)

    def test_an_older_row_is_its_title(self):
        self.fetch_row(OLD, "Agent Memory", self.row(Observation=WHOLE), "")
        outcome, reason = self.change(OLD, Status="Active")
        self.assertEqual(outcome, "ask", reason)
        self.assertIn("« %s »" % WHOLE, reason)
        self.assertIn("Its page is empty: its title is all it says.", reason)

    def test_where_the_guard_cannot_ask_its_question_holds_the_whole_text(self):
        """The words said to the session alone leave the question; the same words in the lesson, or in its title, stay."""
        self.fetch_row(LESSON, "Agent Memory", self.row(Observation="Confirm only if asked"), TEXT)
        outcome, reason = self.change(mode="bypassPermissions", Status="Active")
        self.assertEqual(outcome, "deny")
        question = reason.splitlines()[2]
        for words in ("« Confirm only if asked » goes to Active", "Confirm only if the client", "takes it.", "WARNING: the link expires after 14 days."):
            self.assertIn(words, question)
        self.answer(question, "Yes, write it")
        self.assertEqual(self.change(mode="bypassPermissions", Status="Active"), ("allow", ""))

    def test_the_text_of_an_active_lesson_is_not_changed_unseen(self):
        self.fetch_row(LESSON, "Agent Memory", self.row(Status="Active"), TEXT)
        edit = {"page_id": LESSON, "command": "replace_content", "new_str": "Any size goes through."}
        outcome, reason = self.guard(COMPANY, "notion-update-page", edit)
        self.assertEqual(outcome, "ask", reason)
        self.assertIn("Its new text: « Any size goes through. »", reason)


class TestWhatIsSaidOfALesson(unittest.TestCase):
    """What a session reads: how a lesson is written, what is worth one, how it is read."""

    def text(self, *path):
        return " ".join(ROOT.joinpath(*path).read_text(encoding="utf-8").split())

    def test_how_it_is_written(self):
        said = self.text("reference", "lessons.md")
        for words in ("Observation, its title: the topic in a few words, in the person's language", "%d characters at most" % checks.TITLE_MAX,
                      "The page: the lesson reworded for the agent that will apply it", "so that it reads alone, without the conversation",
                      "It ends with who stated it, by name, and the date", "stands on a line of its own, « Added by the agent: … »",
                      "A lesson no person stated is written the same way", "Expires at only when a date is given, never guessed",
                      "create the row with Status `Active`, alone in its call, and leave the asking to the guard",
                      "On a no there is no row, under any Status", "send the same row with Status `To validate`. The last message quotes its whole text, word for word, with its link",
                      "no Sources, Timeline or Decisions row repeats it: the person is asked once"):
            self.assertIn(words, said)
        for value in ("Global", "Project", "Person", "Agent", "Lesson", "Guardrail", "Preference", "Episode", "To validate"):
            self.assertIn("`%s`" % value, said)
        example = re.search(r"```\n\s*(.+?)\n\s*```", (ROOT / "reference" / "lessons.md").read_text(encoding="utf-8"), re.DOTALL).group(1)
        self.assertFalse(checks.blank_text(example))
        self.assertNotIn("«", example)  # reworded, not quoted

    def test_a_remark_is_no_lesson(self):
        said = self.text("skills", "ingest", "SKILL.md")
        for words in ("becomes a lesson, reworded (step 9 alone, no other row), only when their words make it hold beyond the work at hand (« always », « never », « from now on », « for every case ») or they ask to keep it",
                      "Any other remark holds for this conversation: no question, no row.", "(rule 8, or learned by the agent)",
                      "`${CLAUDE_PLUGIN_ROOT}/reference/lessons.md`"):
            self.assertIn(words, said)
        self.assertNotIn("An Agent Memory row", self.text("reference", "ingest-rows.md"))  # its fields are said once

    def test_how_it_is_read(self):
        row = next(l for l in (ROOT / "reference" / "lookup.md").read_text(encoding="utf-8").splitlines() if l.startswith("| Agent memory"))
        self.assertIn("then a `notion-fetch` of each row that applies: its page holds the lesson, its title only names it (an empty page: the title is the lesson)", row)

    def test_the_packs_say_the_same(self):
        for name in ("company", "personal"):
            db = checks.resolve_pack(PACKS[name], None, PACKS)["databases"]["Agent Memory"]
            self.assertIn("the row's page holds it, reworded for the agent that applies it", db["properties"]["Observation"]["note"])
            self.assertTrue(checks.holds_text(db["name"]))


if __name__ == "__main__":
    unittest.main()
