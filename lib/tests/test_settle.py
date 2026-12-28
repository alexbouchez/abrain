"""What a session leaves open is settled: an update an earlier session left unfinished, and the pages that restate a value this one
replaced (lib/settle.py). The hooks run as Claude Code runs them; every name, value and id here is invented."""

import json
import unittest
import unittest.mock
from pathlib import Path

from fixtures import COMPANY, PROJECT, PROJECT_2, checks, new_id
from test_hooks import HookCase, as_mcp_content, fake_notion_mcp as fake, session
import settle  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OLD, NEW = "Hosting for Marlow Bakery is billed 5,400 EUR a year", "Hosting for Marlow Bakery is billed 6,100 EUR a year"
SEARCH, AI = "mcp__%s__notion-search" % COMPANY, "mcp__plugin_abrain_notion__notion-ai-search"
WIKI = new_id("3b3b")


def flat(name):
    return " ".join((ROOT / name).read_text(encoding="utf-8").split())


class TestTheOpenRowsAreFound(unittest.TestCase):
    """The query a session makes on each entity it works on (``read-an-entity.md``, run in test_lookup.py) marks the rows no compiled
    truth carries: no call is added."""

    def test_what_is_done_with_an_open_row_is_read_only_when_there_is_one(self):
        self.assertIn("| a row marked `missing` that this session did not write | `unfinished.md` |", flat("skills/ingest/SKILL.md"))
        text = flat("reference/unfinished.md")
        for words in ("without asking", "in one line", "of Action `Decision`, an earlier version's: `older-workspaces.md`", "the ten newest",
                      "send the whole section as `old_str`", "Notion refuses", "fetch the page again", "only ticked",
                      "Tick a row only after", "`Written by: Person`", "`notion-create-suggested-edit`", "stays unticked",
                      "Imported type", "a row with no Action", "`notion-get-comments` first", "one that carries the row already waits"):
            self.assertIn(words, text)
        self.assertLess(len((ROOT / "reference" / "unfinished.md").read_bytes()), 2600)


class TestAPersonsEntityPageIsOnlyProposedTo(HookCase):
    """An update nobody asked for: on an entity page a person marked theirs, the finish of an earlier session's update is a suggested
    edit. What this session itself records there is written as before."""

    TEXT = "The shop opens in March."

    def setUp(self):
        super().setUp()
        self.open = new_id("0e0e")

    def page(self, mark, ident=PROJECT):
        entry = self.company["databases"]["Projects"]
        row = {"data_source_id": entry["data_source_id"], "database": "Projects", "database_id": entry["database_id"], "title": "",
               "properties": {"Name": "Example shop", "Written by": mark}, "content": "## Compiled truth\n%s\n## ③ Related\n" % self.TEXT}
        self.post(COMPANY, "notion-fetch", {"id": ident}, fake.row_text(ident, row))

    def rows(self, **over):
        """What ingest's query of the entity's open rows showed."""
        ds = self.company["databases"]["Memory"]["data_source_id"]
        row = dict({"Title": "The opening moves to April", "Action": "Fact", "Written by": "Agent", "Compiled?": "__NO__"}, **over)
        self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + ds}}, json.dumps(
            {"results": [dict(row, url="https://app.notion.com/p/%s" % self.open.replace("-", ""))], "has_more": False}))

    def rewrite(self, ident=PROJECT):
        return self.guard(COMPANY, "notion-update-page", {"page_id": ident, "command": "update_content", "content_updates": [
            {"old_str": "## Compiled truth\n" + self.TEXT, "new_str": "## Compiled truth\nThe shop opens in April."}]})

    def test_the_finish_is_proposed(self):
        self.page("Person")
        self.rows()
        outcome, reason = self.rewrite()
        self.assertEqual(outcome, "deny")
        for words in ("Example shop", "Written by: Person", "notion-create-suggested-edit", "stays unticked", self.open.replace("-", "")):
            self.assertIn(words, reason)
        edit = {"page_id": PROJECT, "old_text": "opens in March", "new_text": "opens in April"}
        self.assertEqual(self.guard(COMPANY, "notion-create-suggested-edit", edit), ("allow", ""))

    def test_what_is_not_an_unfinished_update_goes_through(self):
        for why, mark, row in (("an agent's page", "Agent", {}), ("carried", "Person", {"Compiled?": "__YES__"}),
                               ("older than the checkbox", "Person", {"Action": ""}), ("imported", "Person", {"Written by": "Import"}),
                               ("imported, by its status", "Person", {"Imported status": "Active"}),
                               ("a decision, which waits for a yes", "Person", {"Action": "Decision"}),
                               ("another entity's", "Person", {"Projects": json.dumps(["https://app.notion.com/p/" + PROJECT_2.replace("-", "")])})):
            with self.subTest(why):
                self.page(mark)
                self.rows(**row)
                self.assertEqual(self.rewrite(), ("allow", ""))
                self.session_id += "x"

    def register(self, database, ident=None, **over):
        """A decision or a fact of an earlier session, as its fetch gives it."""
        title = {"Decisions": "Title", "Facts & Beliefs": "Statement"}[database]
        row = dict({title: "The opening moves to April", "Status": {"Decisions": "Accepted"}.get(database, "Active"), "Written by": "Agent", "Compiled?": "__NO__",
                    "Projects": ["https://app.notion.com/p/" + PROJECT.replace("-", "")]}, **over)
        entry = self.company["databases"][database]
        self.post(COMPANY, "notion-fetch", {"id": ident or self.open}, fake.row_text(ident or self.open, {
            "data_source_id": entry["data_source_id"], "database": database, "database_id": entry["database_id"], "title": "", "properties": row, "content": ""}))

    def test_the_finish_of_a_fact_or_a_decision_is_proposed_too(self):
        """They have no timeline row since 0.7.0: they say themselves that no page carries them."""
        for database in ("Facts & Beliefs", "Decisions"):
            with self.subTest(database):
                self.page("Person")
                self.register(database)
                outcome, reason = self.rewrite()
                self.assertEqual(outcome, "deny")
                self.assertIn(self.open.replace("-", ""), reason)
                self.session_id += "x"
        for why, database, row in (("carried", "Facts & Beliefs", {"Compiled?": "__YES__"}), ("carried", "Decisions", {"Compiled?": "__YES__"}),
                                   ("it waits", "Decisions", {"Status": "Proposed"}), ("replaced", "Facts & Beliefs", {"Status": "Superseded"}),
                                   ("imported", "Decisions", {"Written by": "Import"}), ("followed by its timeline row", "Decisions", {"Evidence": [new_id("ee11")]}),
                                   ("another entity's", "Facts & Beliefs", {"Projects": [PROJECT_2]})):
            with self.subTest(why, database=database):
                self.page("Person")
                self.register(database, **row)
                self.assertEqual(self.rewrite(), ("allow", ""))
                self.session_id += "x"

    def test_a_decision_the_person_accepts_here_is_written(self):
        """Their yes, in this session, is what asks for the change."""
        self.page("Person")
        self.register("Decisions", Status="Proposed")
        self.post(COMPANY, "notion-update-page", {"page_id": self.open, "command": "update_properties", "properties": {"Status": "Accepted"}},
                  as_mcp_content(json.dumps({"page_id": self.open})))
        self.assertEqual(self.rewrite(), ("allow", ""))

    def test_a_change_this_session_records_is_written(self):
        self.page("Person")
        self.rows()
        row = {"Title": "The opening is on 3 April", "Action": "Fact", "Projects": [PROJECT], "Written by": "Agent"}
        create = {"parent": {"data_source_id": self.company["databases"]["Memory"]["data_source_id"]}, "pages": [{"properties": row}]}
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": new_id("0e0f")}]})))
        self.assertEqual(self.rewrite(), ("allow", ""))


class ValueCase(HookCase):
    """A session that replaced a value, its transcript as Claude Code records it."""

    def setUp(self):
        super().setUp()
        self.company["wikis"] = {"Delivery & Clients": {"page_id": new_id("3a3a"), "data_source_id": WIKI}}
        self.write_binding(self.company)
        self.old, self.new = new_id("fac1"), new_id("fac2")
        self.transcript = Path(self.tmp.name) / "transcript.jsonl"
        self.entries = [{"type": "user", "message": {"role": "user", "content": "Hosting goes to 6,100 EUR."}}]
        self.called("Read", {"file_path": "/tmp/x"})
        session.set_marker(self.session_id, checks.WRITE_MARKER, "test", self.env())

    def called(self, name, tool_input, error=False, folder=None):
        ident = "toolu_%d" % len(self.entries)
        made = [{"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": ident, "name": name, "input": tool_input}]}},
                {"type": "user", "message": {"role": "user", "content": [dict({"type": "tool_result", "tool_use_id": ident, "content": "found"},
                                                                             **({"is_error": True} if error else {}))]}}]
        if folder is None:
            self.entries += made
        else:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "agent-1.jsonl").write_text("\n".join(json.dumps(dict(e, isSidechain=True)) for e in made) + "\n", encoding="utf-8")
        self.transcript.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in self.entries) + "\n", encoding="utf-8")

    def replace(self, old=OLD, new=NEW, kind="Fact"):
        """The new row, then the old one to Superseded; what the hook adds to that last call."""
        self.fetch(COMPANY, self.old, "Facts & Beliefs", {"Statement": old, "Kind": kind, "Status": "Active"})
        create = {"parent": {"data_source_id": self.company["databases"]["Facts & Beliefs"]["data_source_id"]},
                  "pages": [{"properties": {"Statement": new, "Kind": kind, "Status": "Active", "Supersedes": [self.old]}}]}
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": self.new}]})))
        return self.retire()

    def retire(self):
        return self.after("notion-update-page", self.update(COMPANY, self.old, {"Status": "Superseded"}), json.dumps({"page_id": self.old}))

    def after(self, tool, tool_input, response):
        code, out, err = self.run_hook("observe.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__%s" % (COMPANY, tool), "tool_input": tool_input,
                                                      "tool_response": response, "transcript_path": str(self.transcript)})
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def stop(self, message="Hosting is now 6,100 EUR a year.", **over):
        code, out, err = self.run_hook("reply.py", dict({"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": message,
                                                         "transcript_path": str(self.transcript)}, **over))
        self.assertEqual((code, err), (0, ""))
        return json.loads(out) if out else None


class TestTheSearchForTheOldValue(ValueCase):
    """Ingest's step 4 (« A value that changes »), checked on the session's own calls: once a fact is replaced, a search that could find the pages still
    restating the old value is among them, else the session is told once, at once, then held once at the end of its turn."""

    def test_no_search_is_said_as_the_old_value_is_retired_then_holds_the_turn_once(self):
        note = self.replace()
        for words in (OLD, "replaced by https://app.notion.com/p/%s" % self.new.replace("-", ""), "no search", "notion-ai-search", COMPANY, "links the new row in place of the value"):
            self.assertIn(words, note)
        self.assertNotIn("6,100", note)  # more people may read the page than the row: its address, not its words
        self.assertEqual(self.retire(), "")  # said once
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        for words in (OLD, "notion-ai-search", "`Written by: Person`", "notion-create-suggested-edit", "After reading it whole", "reads alone"):
            self.assertIn(words, out["reason"])
        self.assertIsNone(self.stop())  # held once

    def test_a_search_made_after_the_note_settles_it(self):
        self.replace()
        self.called(AI, {"connection": COMPANY, "query": "Marlow Bakery hosting 5,400 EUR"})
        self.assertIsNone(self.stop())

    def test_a_search_made_before_the_write_settles_it(self):
        """ingest searches in its second round and retires the old value in its last."""
        for name, tool_input in ((SEARCH, {"query": "hosting billed 5400"}), (AI, {"connection": COMPANY, "query": "hébergement 5 400 €"}),
                                 (AI, {"connection": COMPANY, "query": "how hosting is billed", "data_source_url": "collection://" + WIKI})):
            with self.subTest(tool_input["query"]):
                self.entries = self.entries[:3]
                self.called(name, tool_input)
                self.assertEqual(self.replace(), "")
                self.assertIsNone(self.stop())
                self.session_id += "x"
                session.set_marker(self.session_id, checks.WRITE_MARKER, "test", self.env())

    def test_a_subagents_search_counts(self):
        self.called(SEARCH, {"query": "hosting 5,400"}, folder=self.transcript.with_suffix("") / "subagents")
        self.assertEqual(self.replace(), "")
        self.assertIsNone(self.stop())

    def test_a_search_that_could_not_find_them_does_not_count(self):
        projects = "collection://" + self.company["databases"]["Projects"]["data_source_id"]
        self.called(SEARCH, {"query": "Marlow Bakery hosting", "data_source_url": projects})  # one of the brain's databases
        self.called(SEARCH, {"query": "Marlow"})                                              # the entity, not the value
        self.called(SEARCH, {"query": "hosting 5,400"}, error=True)
        self.called(SEARCH.replace(COMPANY, "notion-other"), {"query": "hosting 5,400"})
        self.called(AI, {"connection": "notion-other", "query": "hosting 5,400"})
        self.assertIn("no search", self.replace())
        self.assertEqual(self.stop()["decision"], "block")

    def test_the_entitys_name_alone_does_not_count(self):
        """ingest looks a client up by its name in most sessions, also in the whole workspace or a wiki: that is no search for the value."""
        lower = "marlow bakery hosting is billed 5,400 EUR a year"
        for why, query, old, read, counts in (
                ("its name", "Marlow Bakery", OLD, False, False), ("in a wiki", "the wiki page of Marlow Bakery", OLD, False, False),
                ("a name with no capital, of a page this session read", "marlow bakery", lower, True, False),
                ("its name and what the value is about", "Marlow Bakery hosting", OLD, True, True),
                ("the value alone", "5 400", OLD, True, True)):
            with self.subTest(why):
                self.entries = self.entries[:3]
                self.called(SEARCH, {"query": query})
                if read:
                    self.fetch(COMPANY, PROJECT, "Projects", {"Name": "Marlow Bakery"})
                self.assertEqual(bool(self.replace(old=old)), not counts)
                self.assertEqual(self.stop() is None, counts)
                self.session_id += "x"
                session.set_marker(self.session_id, checks.WRITE_MARKER, "test", self.env())

    def test_silent_when_there_is_nothing_to_search(self):
        for why, over in (("the same words, another weight", {"new": OLD}), ("a belief", {"kind": "Take"})):
            with self.subTest(why):
                self.assertEqual(self.replace(**over), "")
                self.assertIsNone(self.stop())
                self.session_id += "x"
                session.set_marker(self.session_id, checks.WRITE_MARKER, "test", self.env())

    def decide(self, title, database="Decisions", was="The day rate is 640 EUR for every client", retire=True, **over):
        """A decision that replaces another (its Supersedes), or a fact (its Why links it), then the old row to Superseded."""
        said = {"Title": was, "Status": "Accepted"} if database == "Decisions" else {"Statement": was, "Kind": "Fact", "Status": "Active"}
        self.fetch(COMPANY, self.old, database, said)
        link = {"Supersedes": [self.old]} if database == "Decisions" else {"Why": "The rate had not moved since 2024: [640 EUR](https://app.notion.com/p/%s)." % self.old.replace("-", "")}
        row = dict({"Title": title, "Status": "Accepted"}, **dict(link, **over))
        create = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]}, "pages": [{"properties": row}]}
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": self.new}]})))
        return self.retire() if retire else ""

    def again(self):
        self.entries = self.entries[:3]
        self.called("Read", {"file_path": "/tmp/y"})
        self.session_id += "x"
        session.set_marker(self.session_id, checks.WRITE_MARKER, "test", self.env())

    def test_a_decision_counts_as_a_fact_does(self):
        """A price that a decision sets stands in Decisions alone: the day rate that goes up is the README's own example."""
        for database in ("Decisions", "Facts & Beliefs"):
            for title in ("The day rate goes to 680 EUR for every client", "Le tarif journalier passe à 680 EUR"):
                with self.subTest(database, title=title):
                    note = self.decide(title, database)
                    for words in ("no search", "« The day rate is 640 EUR for every client » (replaced by https://app.notion.com/p/%s" % self.new.replace("-", ""), "ingest's step 4"):
                        self.assertIn(words, note)
                    self.assertNotIn("680", note)
                    out = self.stop("Done: the day rate is 680 EUR.")
                    self.assertEqual(out["decision"], "block")
                    self.assertIn("640 EUR", out["reason"])
                    self.assertIsNone(self.stop())  # held once
                    self.again()
                    self.called(AI, {"connection": COMPANY, "query": "day rate 640"})
                    self.assertEqual(self.decide(title, database), "")
                    self.assertIsNone(self.stop())
                    self.again()

    def test_a_decision_that_replaces_nothing_yet_asks_for_no_search(self):
        fact = "https://app.notion.com/p/" + self.old.replace("-", "")
        for why, given in (("it waits", {"Status": "Proposed", "retire": False}), ("the same words", {"title": "The day rate is 640 EUR for every client"}),
                           ("it rests on the fact", {"database": "Facts & Beliefs", "title": "We hire a second baker", "retire": False}),
                           ("a time only", {"database": "Facts & Beliefs", "Valid until": "2099-01-31", "Why": "This month only, beside " + fact, "retire": False})):
            with self.subTest(why):
                self.assertEqual(self.decide(given.pop("title", "The day rate goes to 680 EUR"), **given), "")
                self.assertIsNone(self.stop())
                self.again()

    def test_a_waiting_decision_the_person_accepts_here_counts(self):
        self.fetch(COMPANY, self.old, "Decisions", {"Title": "The day rate is 640 EUR", "Status": "Accepted"})
        self.fetch(COMPANY, self.new, "Decisions", {"Title": "The day rate goes to 680 EUR", "Status": "Proposed", "Supersedes": [self.old]})
        self.assertIsNone(self.stop())
        self.after("notion-update-page", self.update(COMPANY, self.new, {"Status": "Accepted"}), json.dumps({"page_id": self.new}))
        self.assertIn("no search", self.retire())
        self.assertEqual(self.stop()["decision"], "block")

    def test_a_value_that_starts_later_is_looked_for_too_and_said_with_its_day(self):
        """Nothing looks at the pages again on that day: they link the new row now, as ingest's step 4 asks, and no hook asks for its value there."""
        until = {"date:Valid until:start": "2098-12-31"}
        for how in ("fact", "decision"):
            with self.subTest(how):
                database = {"fact": "Facts & Beliefs", "decision": "Decisions"}[how]
                said = {"fact": "Statement", "decision": "Title"}[how]
                self.fetch(COMPANY, self.old, database, {said: OLD, "Kind": "Fact", "Status": {"fact": "Active", "decision": "Accepted"}[how]})
                row = {said: NEW, "Kind": "Fact", "Status": {"fact": "Active", "decision": "Accepted"}[how], "Supersedes": [self.old]}
                row = dict(row, **({"date:Valid from:start": "2099-01-01"} if how == "fact" else {}))
                self.post(COMPANY, "notion-create-pages", {"parent": {"data_source_id": self.company["databases"][database]["data_source_id"]}, "pages": [{"properties": row}]},
                          as_mcp_content(json.dumps({"pages": [{"id": self.new}]})))
                ends = {"date:Valid to:start": "2098-12-31"} if how == "fact" else until
                note = self.after("notion-update-page", self.update(COMPANY, self.old, ends), json.dumps({"page_id": self.old}))
                held = self.stop()["reason"]
                for text in (note, held):
                    for words in ("« %s » (holds until 2098-12-31, then https://app.notion.com/p/%s" % (OLD, self.new.replace("-", "")), "the new row in place of the value"):
                        self.assertIn(words, text)
                    for words in ("6,100", "what follows", "say a value that another row replaces"):  # the old row itself says it, rightly
                        self.assertNotIn(words, text)
                self.assertIsNone(self.stop())
                self.again()

    def test_the_step_they_name_is_the_one_that_says_it(self):
        four = (ROOT / "skills" / "ingest" / "SKILL.md").read_text(encoding="utf-8").split("\n### 4. ", 1)[1].split("\n### 5. ", 1)[0]
        self.assertIn("**A value that changes.**", four)
        for text in (settle.told([{"was": OLD, "now": NEW, "old": self.old, "by": self.new, "connection": COMPANY}]), settle.held([{"was": OLD, "now": NEW, "old": self.old, "by": self.new, "connection": COMPANY}])):
            self.assertIn("step 4", text)

    def test_silent_without_a_wiki(self):
        self.company.pop("wikis")
        self.company["pages"].pop("wiki")
        self.write_binding(self.company)
        self.assertEqual(self.replace(), "")
        self.assertIsNone(self.stop())

    def test_silent_when_the_calls_cannot_be_read(self):
        """No transcript, or one that is not Claude Code's (Codex): what cannot be known is not claimed."""
        self.transcript.write_text(json.dumps({"type": "response_item", "payload": {}}) + "\n", encoding="utf-8")
        self.assertEqual(self.replace(), "")
        self.assertIsNone(self.stop())
        self.assertIsNone(self.stop(transcript_path=str(self.transcript) + ".gone"))

    def test_a_session_that_only_reads_is_not_looked_at(self):
        """An old and a new value read by a session that wrote neither, and a session with no write skill."""
        self.fetch(COMPANY, self.old, "Facts & Beliefs", {"Statement": OLD, "Kind": "Fact", "Status": "Superseded"})
        self.fetch(COMPANY, self.new, "Facts & Beliefs", {"Statement": NEW, "Kind": "Fact", "Status": "Active", "Supersedes": [self.old]})
        self.assertIsNone(self.stop())
        self.assertEqual(settle.unsearched("no-such-session", {COMPANY: self.company}, str(self.transcript), "held", self.env()), [])

    def test_the_skill_says_what_is_done_with_each_page(self):
        text = flat("skills/ingest/SKILL.md")
        rule = text.split("**A value that changes.**", 1)[1].split("**Something else that happened**", 1)[0]
        for words in ("what the wikis' search found", "Read it whole, then correct that sentence and its Sources, nothing else", "marked `Written by: Person`", "suggested edit", "named at the end, with both links",
                      "links its row in place of it, a later start included: look on those in hand", "on the page of each person the source names"):
            self.assertIn(words, rule)
        first = text.split("## True to its source", 1)[1].split("## The six steps", 1)[0]
        for words in ("Before each write and again before the last message", "« may », « only if », « for this client » and who decided stay"):
            self.assertIn(words, first)
        self.assertIn("For a value that changes, or work that ends, also search the wikis for what restates the old one",
                      text.split("### 2. ", 1)[1].split("### 3. ", 1)[0])  # in a message there is anyway


class TestTheOldValueOnThePagesInHand(ValueCase):
    """The pages this session read or wrote, once it has replaced a value: the exact old value still standing there is pointed at, with
    its page, as the old row is retired and once at the end of the turn. Nothing is changed for the session, no search is asked for."""

    def setUp(self):
        super().setUp()
        self.called(SEARCH, {"query": "hosting 5,400"})  # step 4's search is made: what is said here is about the pages in hand alone

    def again(self):
        """Another session."""
        self.tearDown()
        self.setUp()

    def read(self, page, content, title="How hosting works", **row):
        """A fetch the session made: in its transcript, and through the hook that keeps what it showed."""
        entry = dict({"title": title, "content": content, "properties": {}}, **row)
        if row.get("database"):
            entry.update({k: self.company["databases"][row["database"]][k] for k in ("data_source_id", "database_id")})
        answer = fake.row_text(page, entry)
        self.called("mcp__%s__notion-fetch" % COMPANY, {"id": page})
        self.entries[-1]["message"]["content"][0]["content"] = answer
        self.save()
        self.after("notion-fetch", {"id": page}, answer)

    def edit(self, page, old, new, tool="notion-update-page", error=False):
        given = {"page_id": page, "command": "update_content", "content_updates": [{"old_str": old, "new_str": new}]}
        self.called("mcp__%s__%s" % (COMPANY, tool), given, error=error)
        if not error:
            self.after(tool, given, json.dumps({"page_id": page})) if tool == "notion-update-page" else None

    def save(self):
        self.transcript.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in self.entries) + "\n", encoding="utf-8")

    def test_a_parent_page_and_a_wiki_page_read_are_pointed_at(self):
        wiki = new_id("3c3c")
        self.read(PROJECT, "## Compiled truth\nThe shop is live. Hosting is billed 5 400 EUR a year, paid in January.\n## Related\n", database="Projects")
        self.read(wiki, "Two backups a day.\nHosting: **5,400 EUR** a year.")
        note = self.replace()
        for words in (PROJECT.replace("-", ""), "« Hosting is billed 5 400 EUR a year, paid in January. »", wiki.replace("-", ""), "« Hosting: 5,400 EUR a year. »", OLD, self.new.replace("-", ""),
                      "put a link to the new row in place of the value, in that sentence alone", "This asks for no search"):
            self.assertIn(words, note)
        self.assertNotIn("6,100", note)
        self.assertNotIn("no search of this session", note)
        self.assertEqual(self.retire(), "")                                                    # said once
        self.edit(PROJECT, "Hosting is billed 5 400 EUR a year", "Hosting is billed 6,100 EUR a year")
        out = self.stop()                                                                      # the one left is held, once
        self.assertEqual(out["decision"], "block")
        self.assertIn(wiki.replace("-", ""), out["reason"])
        self.assertNotIn(PROJECT.replace("-", ""), out["reason"])
        self.assertIsNone(self.stop())

    def test_a_value_to_come_that_was_withdrawn_is_not_what_follows(self):
        """« From January », then « no, from April »: the first row is Retracted, and only the second is said to follow. With none left, nothing was replaced."""
        page, right = new_id("3c4b"), new_id("fac3")
        self.read(page, "Hosting: 5,400 EUR a year.")
        self.fetch(COMPANY, self.old, "Facts & Beliefs", {"Statement": OLD, "Kind": "Fact", "Status": "Active"})
        facts = {"data_source_id": self.company["databases"]["Facts & Beliefs"]["data_source_id"]}

        def follows(ident, start, eve):
            row = {"Statement": NEW, "Kind": "Fact", "Status": "Active", "Supersedes": [self.old], "date:Valid from:start": start}
            self.post(COMPANY, "notion-create-pages", {"parent": facts, "pages": [{"properties": row}]}, as_mcp_content(json.dumps({"pages": [{"id": ident}]})))
            return self.post(COMPANY, "notion-update-page", self.update(COMPANY, self.old, {"date:Valid to:start": eve}), as_mcp_content(json.dumps({"page_id": self.old})))
        follows(self.new, "2099-01-01", "2098-12-31")
        self.post(COMPANY, "notion-update-page", self.update(COMPANY, self.new, {"Status": "Retracted"}), as_mcp_content(json.dumps({"page_id": self.new})))
        self.assertEqual(settle._replaced(settle._rows(self.session_id, COMPANY, self.env()), COMPANY), [])
        follows(right, "2099-04-01", "2099-03-31")
        reason = self.stop()["reason"]
        self.assertIn("(holds until 2099-03-31, then https://app.notion.com/p/%s" % right.replace("-", ""), reason)
        self.assertNotIn(self.new.replace("-", ""), reason)

    def test_a_page_that_says_a_value_still_true_links_what_follows(self):
        page = new_id("3c4a")
        self.read(page, "Hosting: 5,400 EUR a year.")
        self.fetch(COMPANY, self.old, "Facts & Beliefs", {"Statement": OLD, "Kind": "Fact", "Status": "Active"})
        row = {"Statement": NEW, "Kind": "Fact", "Status": "Active", "Supersedes": [self.old], "date:Valid from:start": "2099-01-01"}
        self.post(COMPANY, "notion-create-pages", {"parent": {"data_source_id": self.company["databases"]["Facts & Beliefs"]["data_source_id"]}, "pages": [{"properties": row}]},
                  as_mcp_content(json.dumps({"pages": [{"id": self.new}]})))
        note = self.after("notion-update-page", self.update(COMPANY, self.old, {"date:Valid to:start": "2098-12-31"}), json.dumps({"page_id": self.old}))
        for words in ("say a value that another row replaces", "holds until 2098-12-31, then https://app.notion.com/p/%s" % self.new.replace("-", ""), "« Hosting: 5,400 EUR a year. »",
                      "put a link to the new row in place of the value, in that sentence alone, also when it starts later"):
            self.assertIn(words, note)
        for words in ("6,100", "until when", "what follows"):
            self.assertNotIn(words, note)
        self.edit(page, "Hosting: 5,400 EUR a year.", "Hosting: [the fee](https://app.notion.com/p/%s)." % self.new.replace("-", ""))
        self.assertIsNone(self.stop())

    def test_a_page_corrected_proposed_or_named_after_the_note_ends_it(self):
        for how in ("corrected", "proposed", "named"):
            with self.subTest(how):
                self.again()
                wiki = new_id("3c3d")
                self.read(wiki, "Hosting: 5,400 EUR a year.\nWritten by: Person")
                self.assertIn("(Written by: Person)", self.replace())
                if how == "corrected":
                    self.edit(wiki, "5,400 EUR", "6,100 EUR")
                elif how == "proposed":
                    self.edit(wiki, "", "", tool="notion-create-suggested-edit")
                message = "Hosting is now 6,100 EUR." + (" Left as it is: https://app.notion.com/p/" + wiki.replace("-", "") if how == "named" else "")
                self.assertIsNone(self.stop(message))

    def test_an_edit_that_failed_corrected_nothing(self):
        wiki = new_id("3c3e")
        self.read(wiki, "Hosting: 5,400 EUR a year.")
        self.edit(wiki, "5,400 EUR", "6,100 EUR", error=True)
        self.assertIn(wiki.replace("-", ""), self.replace())

    def test_the_page_as_the_last_fetch_and_the_edits_since_leave_it(self):
        wiki = new_id("3c3f")
        self.read(wiki, "Hosting: 5,400 EUR a year.")
        self.edit(wiki, "5,400 EUR", "6,100 EUR")
        self.assertEqual(self.replace(), "")
        self.again()
        self.read(wiki, "Hosting: 5,400 EUR a year.")
        self.edit(wiki, "words this fetch did not show", "x")                                  # what the page says now is not known
        self.assertEqual(self.replace(), "")

    def test_history_is_left_out(self):
        for at, (database, props) in enumerate((("Timeline / Evidence", {"Title": "Hosting billed 5,400 EUR a year"}), ("Meetings", {"Title": "Hosting billed 5,400 EUR a year"}),
                                                ("Sources", {"Title": "Hosting billed 5,400 EUR a year"}), ("Tasks", {"Name": "Hosting billed 5,400 EUR a year", "Status": "Done"}),
                                                ("Decisions", {"Title": "Hosting billed 5,400 EUR a year", "Status": "Accepted"}),
                                                ("Decisions", {"Title": "Hosting billed 5,400 EUR a year", "Status": "Superseded"}),
                                                ("Facts & Beliefs", {"Statement": "Hosting billed 5,400 EUR a year", "Status": "Superseded"}))):
            self.read(new_id("9%03d" % at), "Hosting: 5,400 EUR a year.", database=database, properties=props)
        self.read(new_id("9a9a"), "\n".join((
            "On 03-02-2025, hosting was set at 5,400 EUR a year.", "Hosting, in 2025: <mention-date start=\"2025-02-03\"/>, 5,400 EUR a year.",
            "Hosting: 6,100 EUR a year instead of 5,400.", "Until this year, hosting stood at 5,400 EUR.", "L'hébergement était de 5 400 EUR par an (hosting).",
            "3 février 2025, hosting billed 5,400 EUR a year")))
        self.assertEqual(self.replace(), "")
        self.assertIsNone(self.stop())

    def test_what_is_not_about_the_value_is_left(self):
        self.read(new_id("9b9b"), "The 5,400 visitors of the spring sale.\nMarlow Bakery opened 5,400 parcels.\nhttps://example.com/hosting/5400 is the invoice\n"
                                  "Hosting is billed 540 EUR a month, or 15,400 EUR over three years.")
        self.assertEqual(self.replace(), "")

    def test_a_decision_still_open_a_task_and_a_property_are_pages_too(self):
        cases = (("Decisions", {"Title": "Keep the host", "Status": "Proposed", "Why": "Hosting costs 5,400 EUR a year, less than the others."}),
                 ("Tasks", {"Name": "Send the hosting invoice, 5,400 EUR", "Status": "Ready"}))
        for at, (database, props) in enumerate(cases):
            with self.subTest(database):
                self.again()
                page = new_id("9c%02d" % at)
                self.fetch(COMPANY, page, database, props)
                self.assertIn(page.replace("-", ""), self.replace())

    def test_a_replaced_decision_counts(self):
        page, old, new = new_id("9d9d"), new_id("dec1"), new_id("dec2")
        self.read(page, "The day rate is 640 EUR for every client.")
        self.fetch(COMPANY, old, "Decisions", {"Title": "The day rate goes to 640 EUR", "Status": "Accepted"})
        create = {"parent": {"data_source_id": self.company["databases"]["Decisions"]["data_source_id"]},
                  "pages": [{"properties": {"Title": "The day rate goes to 680 EUR", "Status": "Accepted", "Supersedes": [old]}}]}
        self.post(COMPANY, "notion-create-pages", create, as_mcp_content(json.dumps({"pages": [{"id": new}]})))
        note = self.after("notion-update-page", self.update(COMPANY, old, {"Status": "Superseded"}), json.dumps({"page_id": old}))
        self.assertIn("« The day rate is 640 EUR for every client. »", note)

    def test_a_date_moved_is_one_value_however_it_is_written(self):
        was, now = "The kick-off of the shop is on 12-12-2099", "The kick-off of the shop is on 19-12-2099"
        for said in ("Kick-off: 12 December 2099.", "Kick-off (shop): <mention-date start=\"2099-12-12\"/>", "Kick-off, le 12 décembre 2099.", "Kick-off: December 12, 2099"):
            exact = settle._exact({"was": was, "now": now}, set())
            self.assertTrue(settle._still_says(said, exact, "2026-12-24"), said)
        for said in ("Kick-off: 19-12-2099.", "Kick-off of 12-11-2099", "Kick-off moved from 12-12-2099 to 19-12-2099", "Invoice of 12-12-2099"):
            self.assertEqual(settle._still_says(said, exact, "2026-12-24"), "", said)

    def test_a_short_number_needs_more_of_the_sentence(self):
        exact = settle._exact({"was": "Marlow Bakery pays its invoices within 30 days", "now": "Marlow Bakery pays its invoices within 45 days"}, {"marlow", "bakery"})
        self.assertTrue(settle._still_says("Invoices: paid at 30 days", exact, "2026-12-24"))
        self.assertEqual(settle._still_says("A pause of 30 days", exact, "2026-12-24"), "")
        exact = settle._exact({"was": "The price list of 2026 is in force", "now": "The price list of 2027 is in force"}, set())
        self.assertEqual(settle._still_says("The list of guests, spring 2026", exact, "2026-12-24"), "")
        self.assertTrue(settle._still_says("Price list in force: 2026", exact, "2026-12-24"))

    def test_a_value_of_words_is_found_by_all_of_them(self):
        exact = settle._exact({"was": "The owner of the site is Ines Brambleton", "now": "The owner of the site is Paul Quillfeather"}, set())
        self.assertTrue(settle._still_says("Site owner: Ines Brambleton", exact, "2026-12-24"))
        self.assertEqual(settle._still_says("Ines Brambleton wrote the brief", exact, "2026-12-24"), "")
        # A long statement of which one word moved: that word beside another by chance is no restatement.
        exact = settle._exact({"was": "The backup runs each night through a scheduled task on the old server and mails a report", "now": "The backup runs each "
                               "night through a script on the old server and mails a report"}, set())
        self.assertEqual(settle._still_says("A scheduled task sends the weekly report", exact, "2026-12-24"), "")
        self.assertTrue(settle._still_says("The backup runs each night, a scheduled task on the old server", exact, "2026-12-24"))
        self.assertIsNone(settle._exact({"was": "The shop is live", "now": "The shop is live."}, set()))

    def test_without_a_transcript_the_kept_texts_alone_are_read(self):
        self.read(PROJECT, "## Compiled truth\nHosting is billed 5,400 EUR a year.\n", database="Projects")
        self.transcript.unlink()
        self.assertIn(PROJECT.replace("-", ""), self.replace())

    def test_a_session_that_replaced_nothing_reads_no_transcript(self):
        self.read(new_id("9e9e"), "Hosting: 5,400 EUR a year.")
        with unittest.mock.patch.object(settle.transcript, "entries_from_the_end", side_effect=AssertionError("read")):
            self.assertEqual(settle.standing(self.session_id, {COMPANY: self.company}, str(self.transcript), "held", env=self.env()), [])


class TestWords(unittest.TestCase):
    def test_a_number_is_one_word_however_it_is_written(self):
        for text in ("5,400 EUR", "5 400 €", "5.400 euros", "5400", "5\u202f400", "5'400"):
            self.assertIn("5400", settle.words(text), text)
        self.assertEqual(settle.words("Le 12, 14 et 16 mars"), {"12", "14", "16", "mars"})
        self.assertIn("hebergement", settle.words("Hébergement"))


if __name__ == "__main__":
    unittest.main()
