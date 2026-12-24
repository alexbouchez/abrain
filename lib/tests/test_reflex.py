"""Tests of push-based context, GBrain's retrieval reflex: lib/reflex.py, the prompt hook's pointer lines (hooks/prompt.py) and the alias table that
/abrain:connect builds and /abrain:doctor refreshes (lib/runs.py).

The prompt hook runs as hooks.json launches it (``python3 -I -B -S``), the event's JSON on stdin.
The commands are replayed as in test_commands.py, against the stand-in's result shapes. Standard
library only:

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

from fixtures import COMPANY, PACKS, PERSONAL, checks, new_id  # noqa: F401  (fixtures puts lib/ on the path)
import fake_notion_mcp  # noqa: E402
import reflex  # noqa: E402
import runs  # noqa: E402
import session  # noqa: E402
import workspace  # noqa: E402
from fixtures import OWNER  # noqa: E402
from test_commands import WORKSPACE_ID, CommandCase, settings_for, settings_page, seeded  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
PROMPT_HOOK = ROOT / "hooks" / "prompt.py"


def hook_args():
    """The prompt hook's command line, read from hooks.json, the plugin root put in."""
    hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    entry = next(h for g in hooks["UserPromptSubmit"] for h in g["hooks"] if h["args"][-1].endswith("/prompt.py"))
    return [sys.executable] + [a.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)) for a in entry["args"]]


def hexid(ident):
    return checks.normalize_id(ident)


def spec(database="Organizations", sensitive="Sensitive", aliases="Aliases", title="Name", ds=None):
    return {"database": database, "data_source_id": hexid(ds or new_id("d5d5")), "title": title, "aliases": aliases,
            "sensitive": sensitive, "none": "None"}


def sql_input(data_source_id, offset=0, limit=100, columns='url, "Name", "Aliases", "Sensitive"'):
    ds = workspace.dashed(data_source_id)
    return {"data": {"mode": "sql", "data_source_urls": ["collection://%s" % ds],
                     "query": 'SELECT %s FROM "collection://%s" ORDER BY createdTime ASC, url ASC LIMIT %d OFFSET %d' % (columns, ds, limit, offset)}}


def sql_row(page_id, name, aliases=None, sensitive="None", **extra):
    row = {"id": workspace.dashed(page_id), "url": "https://app.notion.com/%s" % hexid(page_id), "Name": name, "Aliases": aliases}
    if sensitive is not ...:
        row["Sensitive"] = sensitive
    row.update(extra)
    return row


def rows_of(results):
    """What lib/runs.py hands reflex.record: notionread's (page id, properties)."""
    import notionread
    return notionread.parse_rows(json.dumps({"results": results, "has_more": False}))[0]


def table_queries(note):
    """The data of each notion-query-data-sources a note names for the table, by database."""
    return {name: json.loads(data) for data, name in re.findall(r"data (\{.*?\}) \(([A-Za-z &/]+)\)", note)}


def next_query(note):
    """The data of the call a note names after "Next:"."""
    return json.JSONDecoder().raw_decode(note.split("Next: notion-query-data-sources with data ", 1)[1])[0]


def entry(name, aliases=(), database="Organizations", connection=COMPANY, ident=None):
    return {"id": hexid(ident or new_id("e6e6")), "name": name, "aliases": list(aliases), "database": database, "connection": connection}


class ReflexCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "state"

    def tearDown(self):
        self.tmp.cleanup()


# ---------------------------------------------------------------------------------------------
# The table

class TestTheTable(ReflexCase):
    def test_table_pages_by_id_for_setup_and_doctor(self):
        """One connection's table by page id, for an entity line's title; None, not empty, when
        that connection has no table yet (the doctor then says it is not built, never that an entity is absent)."""
        self.assertIsNone(reflex.table_pages(self.root, COMPANY))
        s = spec()
        page = new_id("0a11")
        reflex.record(self.root, COMPANY, s, rows_of([sql_row(page, "Marlow Bakery", None)]), sql_input(s["data_source_id"]))
        self.assertEqual(reflex.table_pages(self.root, COMPANY), {hexid(page): {"name": "Marlow Bakery", "database": "Organizations"}})
        self.assertIsNone(reflex.table_pages(self.root, PERSONAL))

    def test_the_query_names_its_columns_and_pages_in_a_stable_order(self):
        ds = new_id("d1d1")
        data = reflex.table_query(hexid(ds), "Name", "Aliases", "Sensitive", offset=200)
        self.assertEqual(data["mode"], "sql")
        self.assertEqual(data["data_source_urls"], ["collection://%s" % ds])
        self.assertEqual(data["query"], 'SELECT url, "Name", "Aliases", "Sensitive" FROM "collection://%s" '
                                        'ORDER BY createdTime ASC, url ASC LIMIT 100 OFFSET 200' % ds)
        self.assertTrue(session.sql_keeps_columns(data["query"]))  # the observer keeps its rows, as any query's
        concepts = reflex.table_query(hexid(ds), "Term", "Aliases", None)
        self.assertIn('SELECT url, "Term", "Aliases" FROM', concepts["query"])
        self.assertIn("OFFSET 0", concepts["query"])

    def test_aliases_are_split_on_commas_and_sensitive_rows_are_left_out(self):
        s = spec()
        catch_all = new_id("cacc")
        results = [sql_row(new_id("0a01"), "Marlow Bakery", "Marlow's, MB ,, Marlow Bakery"),
                   sql_row(new_id("0a02"), "Clinic of a patient", "The clinic", sensitive="Health"),
                   sql_row(new_id("0a03"), "No level set", None, sensitive=None),
                   sql_row(new_id("0a04"), "<b>Harbor</b> Studio", "HS\nHarbor"),
                   sql_row(new_id("0a05"), "", "untitled"),
                   sql_row(catch_all, "General", None)]
        found = reflex.record(self.root, COMPANY, s, rows_of(results), sql_input(s["data_source_id"]), skip_ids=[hexid(catch_all)])
        self.assertEqual((found["read"], found["kept"], found["left_out"]), (6, 2, 2))
        self.assertTrue(found["complete"])
        table = {e["name"]: e for e in reflex.load(self.root)}
        self.assertEqual(sorted(table), ["Harbor Studio", "Marlow Bakery"])
        self.assertEqual(table["Marlow Bakery"]["aliases"], ["Marlow's", "MB"])  # the name itself is not its alias
        self.assertEqual(table["Harbor Studio"]["aliases"], ["HS", "Harbor"])  # markup dropped, a line break splits too
        self.assertEqual(table["Marlow Bakery"]["database"], "Organizations")
        self.assertEqual(table["Marlow Bakery"]["connection"], COMPANY)
        self.assertEqual(reflex.url(table["Marlow Bakery"]["id"]), "https://app.notion.com/p/%s" % table["Marlow Bakery"]["id"])

    def test_a_row_without_its_sensitive_value_is_left_out(self):
        """Rows mode leaves an empty select out of the row; a query that does not select Sensitive
        returns none: neither row is known to be None, so neither is kept (fail-closed)."""
        s = spec()
        rows = rows_of([sql_row(new_id("0b01"), "Acme", "ACME", sensitive=...)])
        found = reflex.record(self.root, COMPANY, s, rows, sql_input(s["data_source_id"], columns='url, "Name", "Aliases"'))
        self.assertEqual((found["kept"], found["left_out"]), (0, 1))
        self.assertTrue(found["no_column"])
        self.assertEqual(reflex.load(self.root), [])

    def test_a_query_that_may_rename_its_columns_keeps_nothing_where_sensitive_is_declared(self):
        s = spec()
        rows = rows_of([sql_row(new_id("0c01"), "Acme", None)])
        found = reflex.record(self.root, COMPANY, s, rows, sql_input(s["data_source_id"]), columns_kept=False)
        self.assertEqual((found["kept"], found["left_out"]), (0, 1))
        self.assertTrue(found["renamed"])
        # A database that declares no Sensitive (the company pack's Projects, Deals and Concepts; every personal one) keeps its rows.
        plain = spec(database="Projects", sensitive=None)
        found = reflex.record(self.root, COMPANY, plain, rows_of([sql_row(new_id("0c02"), "Website", None, sensitive=...)]),
                              sql_input(plain["data_source_id"], columns='url, "Name", "Aliases"'))
        self.assertEqual(found["kept"], 1)

    def test_the_page_of_the_person_writing_is_marked(self):
        """By their Notion account; by their name only on a page that names no account."""
        s = dict(spec("People"), account="Notion user")
        self.assertIn('"Notion user"', reflex.spec_query(s)["query"])
        me, theirs = {"id": OWNER, "name": "Nadia Okoye"}, '["user://%s"]' % new_id("b1b1")
        rows = [(new_id("0d01"), "Nadia", '["user://%s"]' % OWNER), (new_id("0d02"), "Nadia Okoye", None), (new_id("0d03"), "N. Okoye", None),
                (new_id("0d04"), "Nadia Okoye (Tidewater)", theirs), (new_id("0d05"), "Nadia Okoye", theirs)]
        reflex.record(self.root, COMPANY, s, rows_of([sql_row(i, name, "Nadia Okoye" if name == "N. Okoye" else None, **{"Notion user": user})
                                                      for i, name, user in rows]), sql_input(s["data_source_id"]), me=me)
        self.assertEqual({e["id"] for e in reflex.load(self.root) if e["self"]}, {hexid(i) for i, _, _ in rows[:3]})
        self.assertEqual(len(reflex.table_pages(self.root, COMPANY)), 5)         # still a page setup and doctor know
        reflex.record(self.root, COMPANY, s, rows_of([sql_row(rows[1][0], "Nadia Okoye")]), sql_input(s["data_source_id"]))
        self.assertFalse(any(e["self"] for e in reflex.load(self.root)))         # nobody named: nobody marked

    def test_paging_by_offset_until_a_short_page(self):
        """People may hold more than 100 rows, and rows mode returns at most 100 with no cursor: the table
        pages in SQL mode with LIMIT and OFFSET, and stops on a short page, never on has_more."""
        s = spec(database="People")
        first = [sql_row(new_id("1a%02x" % (i % 256)), "Person %03d" % i) for i in range(100)]
        found = reflex.record(self.root, COMPANY, s, rows_of(first), sql_input(s["data_source_id"], offset=0))
        self.assertFalse(found["complete"])
        self.assertEqual(found["next"], reflex.table_query(s["data_source_id"], "Name", "Aliases", "Sensitive", offset=100))
        second = [sql_row(new_id("1b%02x" % i), "Person %03d" % (100 + i)) for i in range(11)]
        found = reflex.record(self.root, COMPANY, s, rows_of(second), sql_input(s["data_source_id"], offset=100))
        self.assertTrue(found["complete"])
        self.assertIsNone(found["next"])
        self.assertEqual(found["held"], 111)
        self.assertEqual(len(reflex.load(self.root)), 111)
        # A refresh starts again at offset 0 and replaces the database's pages: a row gone from Notion leaves the table.
        found = reflex.record(self.root, COMPANY, s, rows_of(second[:3]), sql_input(s["data_source_id"], offset=0))
        self.assertEqual(found["held"], 3)
        self.assertEqual(len(reflex.load(self.root)), 3)

    def test_a_server_that_ignores_offset_stops_the_paging(self):
        s = spec(database="People")
        page = [sql_row(new_id("1c%02x" % i), "Person %03d" % i) for i in range(100)]
        reflex.record(self.root, COMPANY, s, rows_of(page), sql_input(s["data_source_id"], offset=0))
        found = reflex.record(self.root, COMPANY, s, rows_of(page), sql_input(s["data_source_id"], offset=100))
        self.assertTrue(found["repeated"])
        self.assertIsNone(found["next"])
        self.assertFalse(found["complete"])
        self.assertIn("same rows", reflex.note(s, found))
        self.assertEqual(reflex.status(self.root, COMPANY, [s]), ([], ["People"], 100))

    def test_has_more_true_on_a_short_page_means_more_rows(self):
        """has_more false proves nothing in SQL mode (a real LIMIT 2 page said false); true on a short page
        means the server cut it: the next page starts after the rows read."""
        s = spec(database="People")
        rows = rows_of([sql_row(new_id("1f%02x" % i), "Person %03d" % i) for i in range(60)])
        found = reflex.record(self.root, COMPANY, s, rows, sql_input(s["data_source_id"], offset=100), has_more=True)
        self.assertEqual(found["next"], reflex.table_query(s["data_source_id"], "Name", "Aliases", "Sensitive", offset=160))
        found = reflex.record(self.root, COMPANY, s, [], sql_input(s["data_source_id"], offset=160), has_more=True)
        self.assertTrue(found["complete"])  # an empty page ends it, whatever has_more says

    def test_a_filtered_query_is_not_the_databases_page(self):
        ds = new_id("1f99")
        self.assertTrue(reflex.filtered({"data": {"mode": "rows", "data_source_url": "collection://%s" % ds,
                                                  "filter": {"property": "Status", "operator": "status_is", "value": {"value": "Active"}}}}))
        where = sql_input(hexid(ds))
        where["data"]["query"] = where["data"]["query"].replace(" ORDER BY", ' WHERE "Name" = \'Acme\' ORDER BY')
        self.assertTrue(reflex.filtered(where))
        self.assertTrue(reflex.filtered({"data": {"view_url": "view://%s" % ds}}))
        self.assertFalse(reflex.filtered(sql_input(hexid(ds))))

    def test_a_rows_mode_page_of_100_asks_for_sql_paging(self):
        s = spec(database="People")
        rows = rows_of([sql_row(new_id("1d%02x" % i), "Person %03d" % i) for i in range(100)])
        found = reflex.record(self.root, COMPANY, s, rows, {"data": {"mode": "rows", "data_source_url": "collection://%s" % s["data_source_id"], "limit": 100}})
        self.assertFalse(found["complete"])
        self.assertEqual(found["next"], reflex.table_query(s["data_source_id"], "Name", "Aliases", "Sensitive", offset=0))
        # An SQL query with no LIMIT that returns 100 rows may have been cut too: the paged query follows, from the start.
        unpaged = sql_input(s["data_source_id"])
        unpaged["data"]["query"] = unpaged["data"]["query"].split(" LIMIT", 1)[0]
        found = reflex.record(self.root, COMPANY, s, rows, unpaged)
        self.assertEqual(found["next"], reflex.table_query(s["data_source_id"], "Name", "Aliases", "Sensitive", offset=0))
        self.assertTrue(reflex.record(self.root, COMPANY, s, rows[:7], unpaged)["complete"])

    def test_one_file_per_database_so_parallel_queries_lose_nothing(self):
        """Hooks of one event run in parallel: two queries answered at once each write their own file."""
        people, orgs = spec(database="People"), spec(database="Organizations")
        reflex.record(self.root, COMPANY, people, rows_of([sql_row(new_id("1e01"), "Ada Example")]), sql_input(people["data_source_id"]))
        reflex.record(self.root, COMPANY, orgs, rows_of([sql_row(new_id("1e02"), "Acme Example")]), sql_input(orgs["data_source_id"]))
        self.assertEqual(sorted(p.name for p in (self.root / "reflex").iterdir()), [COMPANY])
        self.assertEqual(sorted(e["name"] for e in reflex.load(self.root)), ["Acme Example", "Ada Example"])

    def test_an_unreadable_table_file_is_skipped(self):
        folder = self.root / "reflex" / COMPANY
        folder.mkdir(parents=True)
        (folder / "People.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(reflex.load(self.root), [])


# ---------------------------------------------------------------------------------------------
# The matching rules (GBrain: push-context L22-L41, ALIAS_CONVENTIONS L52-L53)

class TestMatching(unittest.TestCase):
    def names(self, prompt, entries):
        return [(span, sorted(p["name"] for p in pages)) for span, pages in reflex.match(prompt, entries)]

    def test_a_multi_word_name_or_alias_matches_whatever_its_case(self):
        clinic = entry("Tidewater Clinic", ["Tidewater Health Group"])
        self.assertEqual(self.names("what did tidewater clinic decide?", [clinic]), [("tidewater clinic", ["Tidewater Clinic"])])
        self.assertEqual(self.names("TIDEWATER HEALTH  GROUP", [clinic]), [("TIDEWATER HEALTH GROUP", ["Tidewater Clinic"])])
        self.assertEqual(self.names("Tidewater, Clinic", [clinic]), [])  # the words as one name, not a list

    def test_a_single_token_matches_only_as_written(self):
        marlow = entry("Marlow Bakery", ["Marlow's", "MB"])
        self.assertEqual(self.names("Ask MB about it", [marlow]), [("MB", ["Marlow Bakery"])])
        self.assertEqual(self.names("ask mb about it", [marlow]), [])
        self.assertEqual(self.names("an MBA and a CLIMB", [marlow]), [])  # whole words only
        self.assertEqual(self.names("lunch at Marlow’s today", [marlow]), [("Marlow's", ["Marlow Bakery"])])  # either apostrophe
        self.assertEqual(self.names("lunch at marlow's", [marlow]), [])

    def test_accents_and_possessives(self):
        dairy = entry("Crémerie Étoilée")
        self.assertEqual(self.names("le dossier de la crémerie étoilée", [dairy]), [("crémerie étoilée", ["Crémerie Étoilée"])])
        clinic = entry("Tidewater Clinic")
        self.assertEqual(self.names("Tidewater Clinic's budget", [clinic]), [("Tidewater Clinic", ["Tidewater Clinic"])])

    def test_the_longest_name_wins_where_two_overlap(self):
        clinic = entry("Tidewater Clinic")
        holdings = entry("Tidewater Holdings", ["Tidewater"])
        self.assertEqual(self.names("Tidewater Clinic called", [clinic, holdings]), [("Tidewater Clinic", ["Tidewater Clinic"])])
        self.assertEqual(self.names("Tidewater called", [clinic, holdings]), [("Tidewater", ["Tidewater Holdings"])])

    def test_a_name_held_by_two_pages_is_one_match_naming_both(self):
        a, b = entry("Tidewater", database="Organizations"), entry("Tidewater", database="Projects")
        self.assertEqual(self.names("Tidewater and Tidewater again", [a, b]), [("Tidewater", ["Tidewater", "Tidewater"])])

    def test_a_one_character_alias_names_nothing(self):
        self.assertEqual(self.names("A question", [entry("Alpha Example", ["A"])]), [])

    def test_a_concept_named_by_one_plain_word_matches_only_inside_a_sentence(self):
        """« Hosting » opens a sentence with a capital that says nothing; inside one, its capital is the name's own."""
        concepts = [entry(n, database="Concepts") for n in ("Figma", "Hosting", "Hébergement")]
        for prompt, name in (("Open it in Figma", "Figma"), ("Ouvre-la dans Figma, puis exporte", "Figma"), ("What does our Hosting offer cost?", "Hosting"),
                             ("Combien coûte l'Hébergement ?", "Hébergement"), ("le prix de l’Hébergement", "Hébergement"),
                             ("the tool (Figma) is down", "Figma"), ("the file is in **Figma**", "Figma"), ("Signed on 3 July, Figma included", "Figma"),
                             ("the « draft » Figma file", "Figma"), ('the "draft" Figma file', "Figma"), ("our plan - Hosting included", "Hosting"),
                             ("Figma is down: open Figma again", "Figma"), ("Hébergement signé.\nRelis l'offre Hébergement", "Hébergement")):
            with self.subTest(prompt):
                self.assertEqual(self.names(prompt, concepts), [(name, [name])])
        for prompt in ("Hosting is down", "  Hébergement à renouveler", "It is signed. Hosting is next", "C'est signé ! Hébergement ensuite",
                       "Signed? Hosting too", "Bon… Hébergement ensuite", "He said « stop. » Hosting is next", "Objet : Hébergement du site", "Subject: Hosting",
                       "« Hébergement compris », dit le devis", "le devis dit « Hébergement compris »", 'the quote says "Hosting included"',
                       "the quote says “Hosting included”", "the quote says 'Hosting included'", "To do\n- Hosting", "À faire :\n  • Hébergement", "To do\n* Hosting\n1. Hosting\n2) Hosting",
                       "To do\n- [ ] Hosting", "# Hosting", "> Hosting", "**Hosting** is down", "(Hosting is down)", "Signed\nHosting next", "Signed\r\nHosting next",
                       "the hosting is down", "ouvre figma"):
            with self.subTest(prompt):
                self.assertEqual(self.names(prompt, concepts), [])

    def test_the_rule_is_for_plain_words_of_concepts_alone(self):
        for name in ("SEO", "WhatsApp", "GA4", "Managed hosting"):
            with self.subTest(name):
                self.assertEqual(self.names("%s is due" % name, [entry(name, database="Concepts")]), [(name, [name])])
        self.assertEqual(self.names("the hosting, and Hosting", [entry("hosting", database="Concepts")]), [])     # all lower case: never
        self.assertEqual(self.names("Hosting is due", [entry("Hosting", database="Projects")]), [("Hosting", ["Hosting"])])
        both = [entry("Hosting", database="Concepts"), entry("Hosting", database="Projects")]
        self.assertEqual([len(pages) for _, pages in reflex.match("Hosting is due", both)], [1])
        self.assertEqual([len(pages) for _, pages in reflex.match("the Hosting is due", both)], [2])

    def test_each_name_of_a_concept_follows_the_rule_on_its_own(self):
        plan = entry("Hosting", ["Care plan", "CP", "Upkeep", "upkeep"], database="Concepts")
        for prompt, span in (("care plan signed", "care plan"), ("CP signed", "CP"), ("the Upkeep of the site", "Upkeep"), ("the Hosting of the site", "Hosting")):
            with self.subTest(prompt):
                self.assertEqual(self.names(prompt, [plan]), [(span, ["Hosting"])])
        for prompt in ("Upkeep of the site", "the upkeep of the site"):
            with self.subTest(prompt):
                self.assertEqual(self.names(prompt, [plan]), [])

    def test_a_long_prompt_on_one_line_is_not_cut_into_an_opening(self):
        prompt = "word " * 200 + "Figma"
        self.assertEqual(self.names(prompt, [entry("Figma", database="Concepts")]), [("Figma", ["Figma"])])
        for room in range(30, 60):  # wherever the text before the word is cut
            self.assertEqual(len(self.names("a" * room + " - Figma", [entry("Figma", database="Concepts")])), 1)

    def test_the_person_writing_gets_no_pointer(self):
        me, other = dict(entry("Ada Example", ["Ada"], database="People"), self=True), entry("Ada Lovelock", ["Ada"], database="People")
        self.assertEqual(self.names("Ada Example signs", [me]), [])
        self.assertEqual(self.names("Ada signs", [me, other]), [("Ada", ["Ada Lovelock"])])


# ---------------------------------------------------------------------------------------------
# The pointer lines

class TestPointerLines(ReflexCase):
    def test_one_line_of_fact_per_entity_named(self):
        clinic = entry("Tidewater Clinic", ["TC", "Tidewater Health"])
        lines, pointed = reflex.lines_for("What does Tidewater Clinic owe?", [clinic])
        self.assertEqual(lines, ["Tidewater Clinic is an entity page in Organizations: %s (aliases: TC, Tidewater Health)." % reflex.url(clinic["id"])])
        self.assertEqual(pointed, [clinic["id"]])
        bare = entry("Harbor Studio")
        self.assertEqual(reflex.lines_for("Harbor Studio?", [bare])[0], ["Harbor Studio is an entity page in Organizations: %s." % reflex.url(bare["id"])])

    def test_two_pages_one_name_one_line_naming_both(self):
        a, b = entry("Tidewater Clinic", ["Tidewater"]), entry("Tidewater Holdings", ["Tidewater"], database="Projects")
        lines, pointed = reflex.lines_for("Tidewater sent the invoice", [a, b])
        self.assertEqual(lines, ['"Tidewater" names 2 entity pages: Tidewater Clinic in Organizations: %s; Tidewater Holdings in Projects: %s.'
                                 % (reflex.url(a["id"]), reflex.url(b["id"]))])
        self.assertEqual(sorted(pointed), sorted([a["id"], b["id"]]))

    def test_at_most_three_lines_and_only_those_shown_count_as_pointed(self):
        entries = [entry("Example Org %s" % c) for c in "ABCDE"]
        lines, pointed = reflex.lines_for("Example Org A, Example Org B, Example Org C, Example Org D and Example Org E", entries)
        self.assertEqual(len(lines), 3)
        self.assertEqual(pointed, [e["id"] for e in entries[:3]])
        lines, pointed = reflex.lines_for("Example Org A, Example Org B, Example Org C, Example Org D and Example Org E", entries, seen=pointed)
        self.assertEqual(pointed, [e["id"] for e in entries[3:]])

    def test_the_connection_is_named_when_two_are_bound(self):
        a, b = entry("Harbor Studio", connection=COMPANY), entry("Ada Example", database="People", connection=PERSONAL)
        lines, _ = reflex.lines_for("Harbor Studio", [a, b])
        self.assertEqual(lines, ["Harbor Studio is an entity page in Organizations (connection %s): %s." % (COMPANY, reflex.url(a["id"]))])

    def test_the_token_cost(self):
        """About 30 tokens per entity named (tokens taken as characters / 4), and a
        bound on the worst case: a name and its aliases are cut, so three lines stay small."""
        typical = entry("Tidewater Clinic", ["TC", "Tidewater Health"])
        line = reflex.lines_for("Tidewater Clinic", [typical])[0][0]
        self.assertLessEqual(len(line), 150)  # 143 characters, about 36 tokens, with a 32-hex page id
        long_one = [entry(("Example %s " % c) + "x" * 200, ["%s%d " % (c, i) + "y" * 100 for i in range(12)]) for c in "ABC"]
        lines, _ = reflex.lines_for(" ".join(e["name"] for e in long_one), long_one)
        self.assertEqual(len(lines), 3)
        self.assertLessEqual(len("\n".join(lines)), 950)
        # The worst case: three names, each held by five entity pages of long names.
        several = [entry("%s %d " % (c, i) + "z" * 100, ["Shared%s" % c]) for c in "ABC" for i in range(5)]
        lines, _ = reflex.lines_for("SharedA SharedB SharedC", several)
        self.assertEqual(len(lines), 3)
        self.assertLessEqual(len("\n".join(lines)), 1400)  # 1,373 characters, about 340 tokens
        self.assertTrue(all("\n" not in l for l in lines))
        # Two connections bound (the company and the personal workspace): each page names its connection, cut too.
        other = [entry("Ada Example", database="People", connection=PERSONAL)]
        line = reflex.lines_for("Tidewater Clinic", [typical] + other)[0][0]
        self.assertLessEqual(len(line), 180)  # 176 characters, about 44 tokens
        long_name = "a-connection-name-" + "q" * 80
        several = [dict(e, connection=long_name) for e in several] + other
        lines, _ = reflex.lines_for("SharedA SharedB SharedC", several)
        self.assertLessEqual(len("\n".join(lines)), 1800)  # 1,769 characters, about 440 tokens


# ---------------------------------------------------------------------------------------------
# The prompt hook

class TestPromptHook(ReflexCase):
    def setUp(self):
        super().setUp()
        self.session_id = "reflex-session-" + os.urandom(4).hex()
        orgs = spec(database="Organizations")
        self.marlow, self.tide = new_id("2a01"), new_id("2a02")
        reflex.record(self.root, COMPANY, orgs, rows_of([sql_row(self.marlow, "Marlow Bakery", "Marlow's, MB"),
                                                         sql_row(self.tide, "Tidewater Clinic", None)]), sql_input(orgs["data_source_id"]))

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}
        env.update(ABRAIN_STATE_DIR=str(self.root), ABRAIN_BINDING_PATH=str(Path(self.tmp.name) / "bindings"))
        env.update(extra)
        return env

    def prompt(self, text, session_id=None, **env):
        payload = {"hook_event_name": "UserPromptSubmit", "session_id": session_id or self.session_id, "prompt": text,
                   "cwd": self.tmp.name, "transcript_path": str(Path(self.tmp.name) / "t.jsonl")}
        proc = subprocess.run(hook_args(), input=json.dumps(payload), capture_output=True, text=True, env=self.env(**env), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_the_output_is_additional_context_for_user_prompt_submit(self):
        out = json.loads(self.prompt("Did MB pay the invoice?"))
        self.assertEqual(list(out), ["hookSpecificOutput"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"],
                         "Marlow Bakery is an entity page in Organizations: %s (aliases: Marlow's, MB)." % reflex.url(hexid(self.marlow)))

    def test_nothing_at_all_when_no_entity_is_named(self):
        self.assertEqual(self.prompt("What is on my plate today?"), "")
        self.assertEqual(self.prompt("ask mb"), "")  # a single token, not as written

    def test_once_per_entity_per_session(self):
        self.assertIn("Marlow Bakery", self.prompt("Marlow's again"))
        self.assertEqual(self.prompt("And MB, what about Marlow Bakery?"), "")
        both = json.loads(self.prompt("MB and tidewater clinic"))["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("Marlow", both)
        self.assertIn("Tidewater Clinic is an entity page", both)
        self.assertIn("Marlow Bakery", self.prompt("MB", session_id="another-session"))

    def test_the_switch_turns_it_off_and_the_run_is_still_closed(self):
        run = runs.run_dir(self.session_id, self.env()) / "run.json"
        run.parent.mkdir(parents=True)
        run.write_text("{}", encoding="utf-8")
        self.assertEqual(self.prompt("MB", ABRAIN_REFLEX="off"), "")
        self.assertFalse(run.exists())
        self.assertTrue((run.parent / "closed-run.json").exists())
        self.assertIn("Marlow Bakery", self.prompt("MB"))  # not marked as pointed while off

    def test_a_typed_command_is_closed_as_before_and_gets_no_pointer(self):
        run = runs.run_dir(self.session_id, self.env()) / "run.json"
        run.parent.mkdir(parents=True)
        run.write_text("{}", encoding="utf-8")
        self.assertEqual(self.prompt("/abrain:setup --entity \"Tidewater Clinic\""), "")
        self.assertTrue((run.parent / "closed-run.json").exists())

    def test_a_broken_table_says_nothing_and_closes_the_run(self):
        for path in (self.root / "reflex").rglob("*.json"):
            path.write_text("[", encoding="utf-8")
        run = runs.run_dir(self.session_id, self.env()) / "run.json"
        run.parent.mkdir(parents=True)
        run.write_text("{}", encoding="utf-8")
        self.assertEqual(self.prompt("MB"), "")
        self.assertTrue((run.parent / "closed-run.json").exists())

    def canary(self, session_id=None):
        path = Path(session.session_dir(session_id or self.session_id, self.env())) / reflex.CANARY
        return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.exists() else None

    def test_the_canary_logs_one_line_per_pointer_line(self):
        """The benchmark's canary: additionalContext leaves no transcript
        entry, so each pointer line injected is one JSON line in <state>/sessions/<id>/reflex.jsonl."""
        self.assertIsNone(self.canary())
        self.assertEqual(self.prompt("What is on my plate today?"), "")
        self.assertIsNone(self.canary())                                   # no pointer, no canary
        text = json.loads(self.prompt("Did MB pay? And Tidewater Clinic?"))["hookSpecificOutput"]["additionalContext"]
        logged = self.canary()
        self.assertEqual(len(logged), len(text.splitlines()), logged)      # one per line injected
        self.assertEqual([r["words"] for r in logged], ["MB", "Tidewater Clinic"])
        self.assertEqual(logged[0]["pages"], [{"connection": COMPANY, "entity": "Marlow Bakery", "database": "Organizations", "page": hexid(self.marlow)}])
        self.assertEqual(logged[0]["chars"], len(text.splitlines()[0]))
        self.assertRegex(logged[0]["time"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
        self.assertEqual(self.prompt("MB and Tidewater Clinic again"), "")
        self.assertEqual(len(self.canary()), 2)                             # once per entity per session: nothing more
        self.assertEqual(self.prompt("MB", ABRAIN_REFLEX="off", session_id="off-session"), "")
        self.assertIsNone(self.canary("off-session"))                      # the switch off: no pointer, no canary
        self.assertEqual(len(self.canary()), 2)

    def test_a_line_naming_two_pages_is_one_canary_line_listing_both(self):
        people = spec(database="People")
        twin = new_id("2a03")
        reflex.record(self.root, COMPANY, people, rows_of([sql_row(twin, "Ines Marlow", "MB")]), sql_input(people["data_source_id"]))
        self.prompt("MB")
        logged = self.canary()
        self.assertEqual(len(logged), 1)
        self.assertEqual(sorted(p["entity"] for p in logged[0]["pages"]), ["Ines Marlow", "Marlow Bakery"])

    def test_a_canary_that_cannot_be_written_leaves_the_pointer(self):
        blocker = Path(session.session_dir(self.session_id, self.env())) / reflex.CANARY
        blocker.mkdir(parents=True)                                        # a folder where the file would go
        self.assertIn("Marlow Bakery", self.prompt("MB"))

    def test_no_notion_call_and_no_network_module_at_prompt_time(self):
        """The pointer is read from the local table only: the hook's process loads no network module
        (``urllib.parse`` reads an address and opens none; pathlib loads it before Python 3.10)."""
        probe = ("import io, json, sys\n"
                 "sys.argv = [%r]\n"
                 "sys.stdin = io.StringIO(%r)\n"
                 "out = io.StringIO(); real = sys.stdout; sys.stdout = out\n"
                 "import runpy\n"
                 "try:\n    runpy.run_path(%r, run_name='__main__')\nexcept SystemExit:\n    pass\n"
                 "sys.stdout = real\n"
                 "print(json.dumps({'out': out.getvalue(), 'net': sorted(m for m in set(sys.modules) - {'urllib', 'urllib.parse'} if m.split('.')[0] in "
                 "('socket', 'ssl', 'http', 'urllib', 'asyncio', 'selectors'))}))\n") % (
            str(PROMPT_HOOK), json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": self.session_id, "prompt": "MB"}), str(PROMPT_HOOK))
        proc = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", probe], capture_output=True, text=True, env=self.env(), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        found = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertIn("Marlow Bakery", found["out"])
        self.assertEqual(found["net"], [])


# ---------------------------------------------------------------------------------------------
# /abrain:connect builds the table; /abrain:doctor refreshes it

class TestConnectBuildsTheTable(CommandCase):
    def connect(self, args=""):
        settings = self.settings = settings_for(self.company)
        page = new_id("5e5e")
        self.typed("connect", args or "--connection %s" % COMPANY)
        self.tool(COMPANY, "notion-get-self", {}, json.dumps(
            {"workspace": {"id": WORKSPACE_ID, "name": "Example"}, "user": {"id": OWNER, "name": "Owner", "type": "person"}}))
        self.hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY,
                                 "tool_input": {"id": page}, "tool_response": settings_page(settings, page)})
        registry = self.company["databases"]["Agents registry"]["data_source_id"]
        return self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % registry}},
                         json.dumps({"results": [], "has_more": False}))

    def seed_rows(self):
        state = seeded(self.company)
        orgs = self.company["databases"]["Organizations"]["data_source_id"]
        people = self.company["databases"]["People"]["data_source_id"]
        projects = self.company["databases"]["Projects"]["data_source_id"]
        self.marlow, self.patient, self.ada, self.site = new_id("3a01"), new_id("3a02"), new_id("3a03"), new_id("3a04")
        state["rows"] = {
            self.marlow: {"data_source_id": orgs, "properties": {"Name": "Marlow Bakery", "Aliases": "Marlow's, MB", "Sensitive": "None"}},
            self.patient: {"data_source_id": orgs, "properties": {"Name": "A patient's clinic", "Aliases": "", "Sensitive": "Health"}},
            self.ada: {"data_source_id": people, "properties": {"Name": "Ada Example", "Aliases": "Ada", "Sensitive": "None", "Notion user": ["user://%s" % OWNER]}},
            self.site: {"data_source_id": projects, "properties": {"Name": "Website", "Aliases": "Site"}},
        }
        self.notion = fake_notion_mcp.Notion(state)

    def test_connect_names_one_query_per_entity_database_and_the_hook_builds_the_table(self):
        out = self.connect()
        self.assertIn("written to", out)
        queries = table_queries(out)
        self.assertEqual(sorted(queries), ["Concepts", "Deals", "Organizations", "People", "Projects"])  # the crm module is on: Deals
        for name in ("People", "Organizations"):
            self.assertIn('"Sensitive"', queries[name]["query"])
        for name in ("Projects", "Deals", "Concepts"):  # no Sensitive property in the company pack
            self.assertNotIn('"Sensitive"', queries[name]["query"])
        self.assertIn('"Term"', queries["Concepts"]["query"])
        self.seed_rows()
        for name, data in queries.items():
            note = self.tool(COMPANY, "notion-query-data-sources", {"data": data}, self.stub("notion-query-data-sources", {"data": data}))
            self.assertIn("alias table", note)
        self.assertIn("complete", note)
        table = {e["name"]: e for e in reflex.load(self.state_dir)}
        self.assertEqual(sorted(table), ["Ada Example", "Marlow Bakery", "Website"])
        self.assertEqual(table["Marlow Bakery"]["aliases"], ["Marlow's", "MB"])
        self.assertEqual([n for n, e in table.items() if e["self"]], ["Ada Example"])  # the page of the person this binding signs in as
        self.assertEqual([n for n, q in queries.items() if '"Notion user"' in q["query"]], ["People"])
        self.assertEqual(sorted(p.name for p in self.binding_dir.iterdir()), [COMPANY + ".json"])  # the table is not beside the binding files

    def test_paging_through_the_hook(self):
        out = self.connect()
        data = table_queries(out)["People"]
        ds = self.company["databases"]["People"]["data_source_id"]
        first = [sql_row(new_id("3b%02x" % i), "Person %03d" % i) for i in range(100)]
        note = self.tool(COMPANY, "notion-query-data-sources", {"data": data}, json.dumps({"results": first, "has_more": False}))
        self.assertIn("Next: notion-query-data-sources with data", note)
        self.assertIn("OFFSET 100", note)
        nxt = next_query(note)
        self.assertEqual(nxt, reflex.table_query(hexid(ds), "Name", "Aliases", "Sensitive", offset=100, account="Notion user"))
        second = [sql_row(new_id("3c%02x" % i), "Person %03d" % (100 + i)) for i in range(11)]
        note = self.tool(COMPANY, "notion-query-data-sources", {"data": nxt}, json.dumps({"results": second, "has_more": False}))
        self.assertIn("People is complete: 111 entity page(s)", note)

    def test_a_dry_run_names_no_query_and_writes_no_table(self):
        out = self.connect("--connection %s --dry-run" % COMPANY)
        self.assertEqual(table_queries(out), {})
        self.assertFalse((self.state_dir / "reflex").exists())

    def test_the_catch_all_row_is_not_in_the_table(self):
        out = self.connect()
        data = table_queries(out)["Projects"]
        general = self.settings["catch_all"]["page_id"]
        self.assertEqual(hexid(session.load_bindings(self.binding_dir)[0][COMPANY]["catch_all"]["page_id"]), hexid(general))
        rows = [{"url": "https://app.notion.com/p/%s" % hexid(general), "Name": "General", "Aliases": None},
                {"url": "https://app.notion.com/p/%s" % hexid(new_id("3d01")), "Name": "Website", "Aliases": None}]
        self.tool(COMPANY, "notion-query-data-sources", {"data": data}, json.dumps({"results": rows, "has_more": False}))
        self.assertEqual([e["name"] for e in reflex.load(self.state_dir)], ["Website"])

    def test_a_filtered_query_leaves_the_table_as_it_is(self):
        out = self.connect()
        data = table_queries(out)["Organizations"]
        self.tool(COMPANY, "notion-query-data-sources", {"data": data},
                  json.dumps({"results": [sql_row(new_id("3e%02x" % i), "Org %d" % i) for i in range(5)], "has_more": False}))
        where = dict(data, query=data["query"].replace(" ORDER BY", ' WHERE "Name" = \'Org 1\' ORDER BY'))
        note = self.tool(COMPANY, "notion-query-data-sources", {"data": where},
                         json.dumps({"results": [sql_row(new_id("3f01"), "Org 1")], "has_more": False}))
        self.assertIn("left as it is", note)
        ds = self.company["databases"]["Organizations"]["data_source_id"]
        note = self.tool(COMPANY, "notion-query-data-sources",
                         {"data": {"mode": "rows", "data_source_url": "collection://%s" % ds,
                                   "filter": {"property": "Sensitive", "operator": "enum_is", "value": {"value": "None"}}}},
                         json.dumps({"results": [], "has_more": False}))
        self.assertIn("left as it is", note)
        self.assertEqual(len(reflex.load(self.state_dir)), 5)

    def test_a_server_that_does_not_page_still_ends_the_build(self):
        out = self.connect()
        queries = table_queries(out)
        for name, data in queries.items():
            if name != "People":
                self.tool(COMPANY, "notion-query-data-sources", {"data": data}, json.dumps({"results": [], "has_more": False}))
        page = [sql_row(new_id("3f%02x" % i), "Person %03d" % i) for i in range(100)]
        note = self.tool(COMPANY, "notion-query-data-sources", {"data": queries["People"]}, json.dumps({"results": page, "has_more": False}))
        note = self.tool(COMPANY, "notion-query-data-sources", {"data": next_query(note)}, json.dumps({"results": page, "has_more": False}))
        self.assertIn("paging stops here", note)
        self.assertIn("is complete: 100 entity page(s) from 5 database(s) (People: only the first rows, the server did not page)", note)


class TestANameDoesNotOutliveItsAccess(CommandCase):
    """A database Notion no longer finds, and a list nobody refreshed, name nothing."""
    REFUSAL = ('{"code":"validation_error","message":"Data source not found: collection://%s. Fetch the database or verify the URL and access '
               'before retrying.","additional_data":{"tool_error_code":"data_source_not_found","tool_error_class":"not_found"}}')

    def setUp(self):
        super().setUp()
        self.write_binding(self.company)
        self.queries = table_queries(self.typed("doctor"))
        for name, title in (("Organizations", "Marlow Bakery"), ("People", "Ada Example")):
            self.tool(COMPANY, "notion-query-data-sources", {"data": self.queries[name]},
                      json.dumps({"results": [sql_row(new_id("5a01" if name == "People" else "5a02"), title, None)], "has_more": False}))

    def names(self):
        return sorted(e["name"] for e in reflex.load(self.state_dir))

    def refused(self, error, session_id):
        return self.hook("command.py", {"hook_event_name": "PostToolUseFailure", "session_id": session_id, "error": error, "cwd": self.tmp.name,
                          "tool_name": "mcp__%s__notion-query-data-sources" % COMPANY, "tool_input": {"data": self.queries["Organizations"]}})

    def test_a_database_not_found_loses_its_list_alone(self):
        self.assertEqual(self.names(), ["Ada Example", "Marlow Bakery"])
        self.refused("rate limited, try again", "a-session-with-no-command")
        self.assertEqual(self.names(), ["Ada Example", "Marlow Bakery"])
        note = self.refused(self.REFUSAL % self.company["databases"]["Organizations"]["data_source_id"], "a-session-with-no-command")
        self.assertEqual(self.names(), ["Ada Example"])
        self.assertIn("Notion no longer finds Organizations for this account", note)

    def test_the_hook_runs_on_a_refused_query(self):
        hooks = json.loads((Path(runs.__file__).resolve().parent.parent / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertTrue(any(re.search(h["matcher"], "mcp__notion__notion-query-data-sources") for h in hooks["PostToolUseFailure"]))

    def test_an_old_list_names_nothing_and_the_start_says_so(self):
        import starttext
        self.assertEqual(reflex.old(self.state_dir, [COMPANY]), [])
        path = reflex.table_file(self.state_dir, COMPANY, "Organizations")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["started"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - 8 * 86400))
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.names(), ["Ada Example"])
        self.assertEqual(reflex.old(self.state_dir, [COMPANY]), [COMPANY])
        plain = starttext.session_text({COMPANY: self.company}, {})
        said = starttext.session_text({COMPANY: self.company}, {}, None, None, [COMPANY])
        self.assertTrue(said.startswith(plain))
        self.assertIn("/abrain:doctor", said[len(plain):])
        self.assertLess(len(said) - len(plain), 100)
        started = self.hook("start.py", {"hook_event_name": "SessionStart"})
        self.assertIn("Entity names of %s: over a week old, unused; /abrain:doctor refreshes them." % COMPANY, started)


class TestCheckRefreshesTheTable(CommandCase):
    def setUp(self):
        super().setUp()
        self.write_binding(self.company)

    def test_check_names_the_queries_and_refreshes_without_auditing_them(self):
        out = self.typed("doctor")
        self.assertIn("Doctor writes nothing in Notion", out)
        self.assertIn("alias table", out)
        data = table_queries(out)["Organizations"]
        rows = [sql_row(new_id("4a01"), "Marlow Bakery", "MB")]
        note = self.tool(COMPANY, "notion-query-data-sources", {"data": data}, json.dumps({"results": rows, "has_more": False}))
        self.assertIn("alias table", note)
        self.assertNotIn("missing a required field", note)  # three columns read, not a row audit
        self.assertEqual([e["name"] for e in reflex.load(self.state_dir)], ["Marlow Bakery"])

    def test_a_rows_mode_query_of_an_entity_database_is_still_audited(self):
        self.typed("doctor")
        ds = self.company["databases"]["People"]["data_source_id"]
        rows = [{"url": "https://app.notion.com/p/%s" % hexid(new_id("4c01")), "Name": "Ada Example"}]
        note = self.tool(COMPANY, "notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://%s" % ds, "limit": 100}},
                         json.dumps({"results": rows, "has_more": False}))
        self.assertIn("abrain doctor, %s, People: 1 row(s) read" % COMPANY, note)
        self.assertNotIn("alias table", note)
        self.assertFalse((self.state_dir / "reflex").exists())

    def test_the_note_of_two_bindings_is_not_cut(self):
        """The table's queries come last in the note: with the company and the personal binding, they still fit."""
        from fixtures import current_names_only, personal_binding
        self.write_binding(current_names_only(personal_binding()))
        out = self.typed("doctor")
        self.assertNotIn("more line(s) not shown", out)
        self.assertLessEqual(len(out), runs.LIMIT)
        self.assertIn("(Dossiers)", out)

    def test_check_dry_run_leaves_the_table_as_it_is(self):
        out = self.typed("doctor", "--dry-run")
        self.assertEqual(table_queries(out), {})
        data = reflex.table_query(hexid(self.company["databases"]["Organizations"]["data_source_id"]), "Name", "Aliases", "Sensitive")
        self.tool(COMPANY, "notion-query-data-sources", {"data": data}, json.dumps({"results": [sql_row(new_id("4b01"), "Acme", None)], "has_more": False}))
        self.assertFalse((self.state_dir / "reflex").exists())


if __name__ == "__main__":
    unittest.main()
