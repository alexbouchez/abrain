"""Nothing private in any file of the repository: shapes are looked for, never names, since a list of names to look for would put them here."""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ID = re.compile(r"(?<![0-9a-fA-F-])(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})(?![0-9a-fA-F-])")
SHAPES = {
    "a home path": re.compile(r"(?<![\w.])(?:/Users|/home)/[A-Za-z0-9._-]+|[A-Z]:\\\\?Users\\|\bMy[ ]Drive\b"),
    "a workspace's address": re.compile(r"notion\.so/(?!Example-|Ostrel-Ceramics-)[A-Za-z0-9][A-Za-z0-9-]*[/-]|[A-Za-z0-9-]+\.notion\.site"),
    "a private record": re.compile(r"(?i)\bdecision[-]log\b|\b(?:tickets?|issues?) #?\d|\bworkspace-\d{2,}\b"),
    "a token": re.compile(r"\b(?:ntn_|secret_|gh[pousr]_|github_pat_|glpat-|sk-(?:ant-|proj-)?|xox[abprs]-|AIza)[A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b"),
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
INVENTED = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|[\w-]+\.example)$")
SAMPLES = {"tests/test_tree.py", "tests/test_secret_shapes.py", "tests/secrets_060.py"}  # they hold shapes on purpose


def private_ids(text):
    """The ids but those seen at once to be made up: one digit repeated, or the digits in order."""
    return [found for found in ID.findall(text) if len(set(found.replace("-", "").lower())) > 1 and found != "0123456789abcdef" * 2]


class TestNothingPrivate(unittest.TestCase):
    def texts(self):
        listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        names = [name for name in listed.stdout.splitlines() if (ROOT / name).is_file()]
        self.assertIn("lib/hosts.py", names)
        return [(name, (ROOT / name).read_text(encoding="utf-8")) for name in names]

    @unittest.skipUnless((ROOT / ".git").exists(), "git says which files are of the repository")
    def test_no_file_holds_a_private_shape(self):
        for name, text in self.texts():
            with self.subTest(name):
                self.assertEqual(private_ids(text), [])
                if name not in SAMPLES:
                    self.assertEqual({shape: found.group(0) for shape, found in ((s, p.search(text)) for s, p in SHAPES.items()) if found}, {})
                    self.assertEqual([m for m in EMAIL.findall(text) if not INVENTED.search(m)], [])

    def test_the_shapes_are_seen(self):
        real = "0a1b2c3d" * 4
        self.assertEqual(private_ids("see " + real), [real])
        self.assertEqual(private_ids("collection://%s-%s-%s-%s-%s." % (real[:8], real[8:12], real[12:16], real[16:20], real[20:]))[0].replace("-", ""), real)
        self.assertEqual(private_ids("11111111-1111-1111-1111-111111111111 and " + "a" * 32), [])
        for shape, text in (("a home path", "in /Users" + "/someone/work"), ("a workspace's address", "https://www.notion.so/acme/Page"), ("a private record", "see ticket" + " 12"), ("a token", "ntn_" + "a1" * 12)):
            self.assertTrue(SHAPES[shape].search(text), shape)


if __name__ == "__main__":
    unittest.main()
