"""Unit tests of lib/packyaml.py, the YAML subset reader of the packs."""

import unittest

import fixtures  # noqa: F401  (puts lib/ on the path)
import packyaml


class TestReads(unittest.TestCase):
    def test_block_and_flow(self):
        text = """
# a comment
api_version: abrain-pack-v1
version: 1.0.0
count: 3
ratio: 0.05
flag: true
empty: null
list:
  - one
  - "two words"
  - {name: Kind, values: ["None", "Working note"], limit: 1}
nested:
  inner: {a: [x, z], b: 'it''s'}
seq_at_same_indent:
- a
- b
items:
  - name: Projects
    kind: entity  # trailing comment
    properties:
      - {name: Name, type: title}
"""
        data = packyaml.loads(text)
        self.assertEqual(data["version"], "1.0.0")
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["ratio"], 0.05)
        self.assertIs(data["flag"], True)
        self.assertIsNone(data["empty"])
        self.assertEqual(data["list"][1], "two words")
        self.assertEqual(data["list"][2], {"name": "Kind", "values": ["None", "Working note"], "limit": 1})
        self.assertEqual(data["nested"]["inner"], {"a": ["x", "z"], "b": "it's"})
        self.assertEqual(data["seq_at_same_indent"], ["a", "b"])
        self.assertEqual(data["items"][0]["kind"], "entity")
        self.assertEqual(data["items"][0]["properties"][0]["type"], "title")

    def test_hash_inside_quotes_and_escapes(self):
        self.assertEqual(packyaml.loads('a: "x # not a comment"'), {"a": "x # not a comment"})
        self.assertEqual(packyaml.loads('a: "say \\"hi\\""'), {"a": 'say "hi"'})


class TestRefuses(unittest.TestCase):
    def assertRefused(self, text):
        with self.assertRaises(packyaml.PackYAMLError):
            packyaml.loads(text)

    def test_ambiguous_plain_scalars(self):
        for word in ("yes", "no", "on", "off", "None", "True", "NULL"):
            with self.subTest(word):
                self.assertRefused("a: %s" % word)
                self.assertRefused("a: [%s]" % word)

    def test_unsupported_syntax(self):
        self.assertRefused("a:\n\tb: 1")
        self.assertRefused("a: |\n  text")
        self.assertRefused("a: &anchor 1")
        self.assertRefused("a: 1\na: 2")
        self.assertRefused('a: "unclosed')
        self.assertRefused("a: 1\n---\nb: 2")
        self.assertRefused("a: x: y")
        self.assertRefused("a: [1, 2")


if __name__ == "__main__":
    unittest.main()
