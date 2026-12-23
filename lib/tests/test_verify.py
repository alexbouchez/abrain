"""What the second look (``lib/verify.py``) is shown of a session, and what it does when it cannot run. How the Stop hook uses
its answer is in ``test_hooks.py`` (``TestVerifyBeforeReporting``)."""

import json
import re
import sys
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


if __name__ == "__main__":
    unittest.main()
