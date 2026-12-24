"""What the second look (``lib/verify.py``) is shown of a session, and what it does when it cannot run. How the Stop hook uses
its answer is in ``test_hooks.py`` (``TestVerifyBeforeReporting``)."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import verify  # noqa: E402


def call(kind, turn, tool, name, result):
    return {"kind": kind, "turn": turn, "tool": tool, "input": {"page_id": name}, "result": result}


def prompt(turn, text):
    return {"kind": "prompt", "turn": turn, "text": text}


def read(turn, name, size=3000):
    return call("read", turn, "notion-fetch", name, "x" * size)


def write(turn, name, size=5900):
    return {"kind": "write", "turn": turn, "tool": "notion-update-page", "input": {"page_id": name, "new_str": "x" * size}, "result": "ok"}


class TestTheMaterialKeepsToItsLimit(unittest.TestCase):
    """The material never exceeds ``MATERIAL_LIMIT``: what bears on the reply enters first, and what is left out is counted."""

    REPLY = "Marlow Bakery's order page is updated."

    def shown(self, events, reply=REPLY):
        text = verify.material(events, reply)
        self.assertLessEqual(len(text), verify.MATERIAL_LIMIT)
        return text

    def left_out(self, text, heading):
        """The count its heading gives."""
        line = next(l for l in text.splitlines() if l.startswith(heading))
        found = re.search(r"(\d+) left out for length", line)
        return int(found.group(1)) if found else 0

    def test_the_reads_of_this_turn_come_before_the_writes_of_earlier_ones(self):
        events = [prompt(1, "Import the order history.")] + [write(1, "old-write-%02d." % i) for i in range(60)]
        events += [prompt(2, "Is the order page up to date?")] + [read(2, "new-read-%d." % i) for i in range(3)]
        text = self.shown(events)
        for name in ("new-read-0.", "new-read-1.", "new-read-2.", "Is the order page up to date?", self.REPLY, "old-write-59."):
            self.assertIn(name, text)
        kept = len(re.findall(r"old-write-\d\d\.", text))
        self.assertLess(kept, 60)
        self.assertEqual(self.left_out(text, "WHAT IT WROTE"), 60 - kept)
        self.assertEqual(self.left_out(text, "WHAT IT READ IN NOTION"), 0)
        self.assertEqual(self.left_out(text, "THE PERSON'S REQUESTS"), 1)       # the earlier one: the limit was reached before it
        self.assertNotIn("is not an error", text)

    def test_a_read_of_this_turn_left_out_is_said(self):
        events = [prompt(1, "Fetch them all.")] + [read(1, "read-%02d." % i, 6900) for i in range(30)]
        text = self.shown(events)
        kept = re.findall(r"read-\d\d\.", text)
        self.assertEqual(kept[-1], "read-29.")                                   # the newest are kept, shown in order
        self.assertEqual(kept, sorted(kept))
        self.assertEqual(self.left_out(text, "WHAT IT READ IN NOTION"), 30 - len(kept))
        self.assertIn("a value you cannot find in this material is not an error", text)

    def test_nothing_is_left_out_of_a_short_session(self):
        text = self.shown([prompt(1, "First."), read(1, "a."), write(1, "b."), prompt(2, "Second."), call("other", 2, "Read", "c.", "a file")])
        self.assertNotIn("left out", text)
        for words in ("- First.", "- (this turn) Second.", "a.", "b.", "[this turn, Read]"):
            self.assertIn(words, text)

    def test_the_limit_holds_whatever_fills_it(self):
        many = [prompt(1, "p" * 5000) for _ in range(80)]
        for name, events, reply in (("requests", many, self.REPLY), ("a long reply", [prompt(1, "Go."), read(1, "a.")], "r" * 300000),
                                    ("writes", [prompt(1, "Go.")] + [write(1, "w%d." % i) for i in range(60)] + [read(1, "a.")], self.REPLY),
                                    ("others", [prompt(1, "Go.")] + [call("other", 1, "Bash", "o%d." % i, "y" * 9000) for i in range(60)], self.REPLY)):
            with self.subTest(name):
                self.shown(events, reply)
        text = self.shown([prompt(1, "Go.")] + [call("other", 1, "Bash", "o%02d." % i, "y" * 9000) for i in range(60)])
        kept = len(re.findall(r"o\d\d\.", text))
        self.assertLess(kept * verify.OTHER_CAP, verify.OTHER_LIMIT)
        self.assertEqual(self.left_out(text, "WHAT ITS OTHER TOOLS RETURNED"), 60 - kept)


class TestWhatElseItIsShown(unittest.TestCase):
    """The agents the session launched, the messages that reached it during a turn, and what the plugin prescribes: without them
    a right reply was flagged."""

    def entries(self, *more):
        return [{"type": "user", "uuid": "u1", "message": {"role": "user", "content": "Prepare the Tidewater review."}}] + list(more)

    def used(self, name, tool_input, ident="t1"):
        return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": ident, "name": name, "input": tool_input}]}}

    def queued(self, text, sender, **over):
        return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": text, **dict({"origin": {"kind": sender}}, **over)}}

    def section(self, text, heading):
        return text.split(heading, 1)[1].split("\n\nWHAT ", 1)[0].split("\n\nTHE PERSON'S", 1)[0]

    def material(self, *more):
        return verify.material(verify.session_events(self.entries(*more)), "Done.")

    def test_each_agent_launched_is_listed_by_its_description(self):
        for tool in ("Agent", "Task"):
            text = self.material(self.used(tool, {"description": "Read the Tidewater quotes", "prompt": "PRIVATE BRIEF " * 500}))
            self.assertIn("Read the Tidewater quotes", self.section(text, "THE AGENTS IT LAUNCHED"))
            self.assertNotIn("PRIVATE BRIEF", text)
        self.assertIn("(none)", self.section(self.material(), "THE AGENTS IT LAUNCHED"))

    def test_a_message_that_reached_the_session_during_the_turn_is_a_source(self):
        blocks = [{"type": "text", "text": "The Tidewater quote is signed." + " x" * 2000}]
        user = {"type": "user", "isMeta": True, "origin": {"kind": "peer"}, "message": {"role": "user", "content": "The review is on 3 August 2026."}}
        ended = {"type": "user", "origin": {"kind": "task-notification"}, "message": {"role": "user", "content": "<task-notification>Eleven quotes read.</task-notification>"}}
        text = self.material(self.queued(blocks, "peer"), self.queued("<task-notification>The export is ready.</task-notification>", "task-notification"), user, ended)
        shown = self.section(text, "WHAT ITS OTHER TOOLS RETURNED")
        for words in ("The Tidewater quote is signed.", "The export is ready.", "The review is on 3 August 2026.", "Eleven quotes read.",
                      "cut at %d characters" % verify.OTHER_CAP):
            self.assertIn(words, shown)
        self.assertEqual(text.count("(this turn) "), 1)                          # none of them is the person's request, nor a new turn

    def test_what_the_person_adds_during_the_turn_is_their_request_in_the_same_turn(self):
        text = self.material(self.used("mcp__c__notion-fetch", {"id": "a-page"}), self.queued("Add the April figures too.", "human"))
        self.assertIn("(this turn) Add the April figures too.", self.section(text, "THE PERSON'S REQUESTS"))
        self.assertIn("[this turn, notion-fetch]", text)
        self.assertIn("(this turn) Prepare the Tidewater review.", text)

    def test_a_message_that_does_not_say_who_sent_it_is_not_put_in_the_persons_mouth(self):
        text = self.material(self.queued("The export is ready.", "", origin=None, commandMode="task-notification"), self.queued("Signed.", "somewhere-new"))
        shown = self.section(text, "WHAT ITS OTHER TOOLS RETURNED")
        self.assertIn("The export is ready.", shown)
        self.assertIn("Signed.", shown)

    def test_what_an_agent_of_the_session_did_is_left_to_its_report(self):
        aside = dict(self.used("Agent", {"description": "An agent of an agent"}), isSidechain=True)
        self.assertNotIn("An agent of an agent", self.material(aside, dict(self.queued("Aside.", "peer"), isSidechain=True)))

    def test_the_transcript_keeps_the_attachments(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in self.entries(self.queued("Signed.", "peer"), {"type": "attachment", "attachment": {"type": "x"}},
                                                                          {"type": "progress"})), encoding="utf-8")
            events = verify.session_events(verify.read_transcript(path))
        self.assertEqual([e["kind"] for e in events], ["prompt", "other"])

    def test_the_verifier_is_told_what_the_plugin_prescribes(self):
        self.assertIn("(ii) no doubt, hunch or impression, outside a quotation,", verify.CHECKLIST)
        self.assertIn("\"Written by\" is Agent on every page the assistant creates, also for a person's words", verify.INSTRUCTIONS)
        self.assertIn("Person is a mark a person sets, never the assistant", verify.INSTRUCTIONS)
        self.assertIn("A suggested edit leaves the page as it was until a person accepts it", verify.INSTRUCTIONS)


class TestALookThatKeepsFailing(unittest.TestCase):
    """After two failures in a row the look is skipped for 30 minutes in that session, and each failure's log line says enough to
    find its cause."""

    REPLY = "The Tidewater review is on 3 August 2026."

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        self.state, self.now, self.started, self.works = base / "session", 1000000.0, 0, False
        (base / "bin").mkdir()
        (base / "bin" / "claude").write_text("#!/bin/sh\n", encoding="utf-8")
        (base / "bin" / "claude").chmod(0o755)
        self.env = {"PATH": str(base / "bin")}
        self.transcript = base / "transcript.jsonl"
        self.transcript.write_text("\n".join(json.dumps(e) for e in (
            {"type": "user", "uuid": "u1", "message": {"role": "user", "content": "When is the Tidewater review?"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "t1", "name": "mcp__c__notion-fetch", "input": {"id": "a-page"}}]}})), encoding="utf-8")

    def runner(self, command, **kwargs):
        if command[1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "9.9.9 (Claude Code)\n", "")
        self.started += 1
        if self.works:
            return subprocess.CompletedProcess(command, 0, json.dumps({k: {"verdict": "ok"} for k in verify.ITEMS}), "")
        self.now += kwargs["timeout"]
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output=None, stderr=b"overloaded, retrying " + b"." * 500)

    def stop(self):
        self.now += 60
        return verify.check({"last_assistant_message": self.REPLY, "transcript_path": str(self.transcript)}, self.state, self.env,
                            self.runner, lambda: self.now)

    def log(self):
        return [json.loads(line) for line in (self.state / "verify.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_five_stops_start_it_twice_and_the_person_is_told_once_of_the_pause(self):
        notices = [self.stop() for _ in range(5)]
        self.assertEqual(self.started, 2)
        self.assertTrue(all(block is None for block, _ in notices))
        self.assertIn("did not run", notices[0][1])
        self.assertNotIn("30 minutes", notices[0][1])
        self.assertIn("not tried again for 30 minutes in this session", notices[1][1])
        self.assertEqual([n for _, n in notices[2:]], [None, None, None])
        self.assertEqual([(l["outcome"], l["why"]) for l in self.log()[2:]], [("skipped", "failing")] * 3)

    def test_it_is_tried_again_after_30_minutes_and_a_success_resets_the_count(self):
        self.stop(), self.stop()
        self.now += verify.PAUSE
        self.stop()                                                              # a third failure: paused again
        self.stop()
        self.assertEqual(self.started, 3)
        self.now += verify.PAUSE
        self.works = True
        self.assertEqual(self.stop(), (None, None))
        self.works = False
        self.stop(), self.stop(), self.stop()
        self.assertEqual(self.started, 6)                                        # the count started again: two more, then the pause

    def test_the_log_line_of_a_timeout_says_why_and_holds_nothing_of_the_prompt(self):
        self.stop()
        line = self.log()[0]
        self.assertEqual((line["outcome"], line["seconds"], line["claude"]), ("failed", verify.TIMEOUT, "9.9.9 (Claude Code)"))
        self.assertGreater(line["prompt_chars"], len(verify.INSTRUCTIONS))
        self.assertTrue(line["stderr"].startswith("overloaded, retrying"))
        self.assertLessEqual(len(line["stderr"]), 200)
        self.assertNotIn("Tidewater", json.dumps(line))

    def test_a_version_that_cannot_be_read_hides_no_failure(self):
        def runner(command, **kwargs):
            raise OSError("no such file")
        block, notice = verify.check({"last_assistant_message": self.REPLY, "transcript_path": str(self.transcript)}, self.state, self.env, runner)
        self.assertIsNone(block)
        self.assertIn("could not start", notice)
        self.assertEqual((self.log()[0]["claude"], self.log()[0]["stderr"]), ("", ""))


if __name__ == "__main__":
    unittest.main()
