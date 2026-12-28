"""The queries a session copies from the texts, held to the packs and to what Notion answers.

A recipe is written once and read in the workspaces of both packs, whose bases do not have the same relations: `Projects` in a
company, `Dossiers` in a personal workspace. A column a pack lacks makes Notion refuse the whole query. Each recipe is therefore
rebuilt here from each pack's own relations, whatever the recipe and whatever the relation: a name written in a query is a column of
that base in every pack, and what differs from one pack to the other is left to fill, the text naming what each pack fills it with.
"""

import json
import re
import unittest
from pathlib import Path

from fixtures import PACKS, checks  # noqa: F401  (puts lib/ on the path)
import inbox  # noqa: E402
import workspace  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TEXTS = sorted((ROOT / "reference").glob("*.md")) + sorted((ROOT / "skills").glob("*/SKILL.md"))
BASES = {"DECISIONS": "Decisions", "FACTS": "Facts & Beliefs", "TIMELINE": "Timeline / Evidence"}  # as an SQL recipe writes them
FILE_BASE = {"tasks.md": "Tasks"}  # an example that shows a filter alone: the base its file is about
RELATION = "RELATION"  # what an SQL recipe writes where the packs differ
SYSTEM = {"url", "createdTime"}


def resolved(pack):
    return workspace.resolved_pack(pack, workspace.default_modules(pack, PACKS), PACKS)


def columns(db):
    """The names an SQL query may give a base's properties: a date in three."""
    out = set()
    for name, spec in db["properties"].items():
        if spec["active"]:
            out |= {"date:%s:%s" % (name, part) for part in ("start", "end", "is_datetime")} if spec["type"] == "date" else {name}
    return out


def links(pack, base):
    """{entity database: the relations of ``base`` that reach it}, of one pack."""
    dbs = pack["databases"]
    out = {}
    for name in dbs[base]["linked"]:
        spec = dbs[base]["properties"][name]
        if spec["active"]:
            out.setdefault(spec["to"], []).append(name)
    return out


def sql_reads(query):
    """[(the base, the quoted names)] of each SELECT of a recipe, each on one base."""
    out = []
    for part in re.split(r"\bUNION ALL\b", query):
        base = re.search(r'"collection://([A-Z]+)"', part)
        out.append((BASES[base.group(1)], {n for n in re.findall(r'"([^"]+)"', part) if not n.startswith("collection://")}))
    return out


def json_reads(example, name):
    """[(the base, the property names)] of a JSON recipe: whole calls, a filter, or one condition of it."""
    found = []
    for one in example if isinstance(example, list) else [example]:
        base = re.search(r"\[(.+)\]", str(one.get("data_source_url") or ""))
        names = set(one.get("filter_properties") or [])

        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "property":
                    names.add(node["property"])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(one)
        names |= {s["property"] for s in one.get("sort") or []}
        found.append((base.group(1) if base else FILE_BASE[name], names))
    return found


def recipes():
    """(file, its text, the reads) of every query and filter the texts give."""
    for path in TEXTS:
        text = path.read_text(encoding="utf-8")
        for block in re.findall(r"```sql\n(.*?)```", text, re.DOTALL):
            yield path, text, sql_reads(block)
        for block in re.findall(r"```json\n(.*?)```", text, re.DOTALL) + re.findall(r"`(\{\".*?\})`", re.sub(r"```.*?```", "", text, flags=re.DOTALL)):
            yield path, text, json_reads(json.loads(block), path.name)


class TestEachRecipeFitsEachPack(unittest.TestCase):
    def test_a_name_a_query_writes_is_a_column_in_every_pack(self):
        found = 0
        for path, _text, reads in recipes():
            for base, names in reads:
                for pack in PACKS:
                    found += 1
                    db = resolved(pack)["databases"][base]  # of a new workspace: a column of a module that is off is none of its own
                    have = columns(db) | {n for n, s in db["properties"].items() if s["active"]} | SYSTEM
                    with self.subTest(file=path.name, base=base, pack=pack):
                        self.assertEqual({n for n in names if n not in have and n != RELATION and not n.startswith("[")}, set())
        self.assertGreaterEqual(found, 18)

    def test_what_is_left_to_fill_is_named_for_every_pack(self):
        """Where a query leaves the relation to fill, its text names the one that reaches each entity database of each pack; and no name
        it gives for it is one no pack has."""
        filled = 0
        for path, text, reads in recipes():
            for base, names in reads:
                for left in [n for n in names if n == RELATION or n.startswith("[")]:
                    choices = re.findall(r"[A-Z][\w &/]*?(?= or |\]|, )", left[1:]) if " or " in left else re.findall(r"`([^`]+)`", text)
                    every = {n for pack in PACKS for found in links(resolved(pack), base).values() for n in found}
                    for pack in PACKS:
                        for target, reach in links(resolved(pack), base).items():
                            if " or " in left and not set(choices) & {n for n in reach}:
                                continue  # « [Projects or Dossiers] »: the entity databases it is about, each pack holding one of them
                            filled += 1
                            with self.subTest(file=path.name, base=base, pack=pack, target=target):
                                self.assertEqual(set(reach) - set(choices), set())
                    if " or " in left:
                        self.assertEqual(set(choices) - every, set(), path.name)
                        for pack in PACKS:
                            self.assertTrue(set(choices) & {n for found in links(resolved(pack), base).values() for n in found}, (path.name, pack))
        self.assertGreaterEqual(filled, 20)

    def test_the_queries_a_hook_gives_fit_each_pack(self):
        for pack in PACKS:
            dbs = resolved(pack)["databases"]
            for base, query in (("Inbox", inbox.waiting_query("0" * 32)), ("Meetings", inbox.evidence_query("0" * 32, "2026-12-01")),
                                ("Sources", inbox.evidence_query("0" * 32, "2026-12-01")), ("Timeline / Evidence", inbox.open_decisions_query("0" * 32)),
                                ("Decisions", inbox.accepted_query("0" * 32))):
                names = json_reads(dict(query, data_source_url="collection://[%s]" % base), "")[0][1]
                with self.subTest(pack=pack, base=base):
                    self.assertEqual(names - {n for n, s in dbs[base]["properties"].items() if s["active"]}, set())


class TestNoTextWaitsForACursorRowsModeDoesNotGive(unittest.TestCase):
    """Rows mode answers ``has_more`` with no cursor (28-12-2026): a text that names ``start_cursor`` speaks of a view, in the same sentence."""

    def test_each_text_that_names_a_cursor_names_a_view(self):
        paths = TEXTS + sorted((ROOT / "docs").glob("*.md")) + sorted((ROOT / "lib").glob("*.py")) + sorted((ROOT / "hooks").glob("*.py"))
        found = 0
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"start_cursor", text):
                if path.suffix == ".py" and re.search(r'["\']start_cursor["\']', text[match.start() - 1:match.end() + 1]):
                    continue  # the argument's own name, which the code reads
                found += 1
                with self.subTest(file=path.name, at=text[max(0, match.start() - 60):match.end() + 40]):
                    self.assertRegex(text[max(0, match.start() - 250):match.end()], r"\bview\b")
        self.assertGreaterEqual(found, 2)


if __name__ == "__main__":
    unittest.main()
