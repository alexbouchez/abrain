"""What an agent is told at the start, on both hosts, through the hook. Every name and id is invented."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hookrun import HOSTS, ask, repository  # noqa: E402

LIMIT = 10000  # Claude Code: 10,000 characters. Codex: about 2,500 tokens, which it counts as 4 bytes each


def ident(digit):
    """An id as Notion writes it, made up: one digit, 32 times."""
    return re.sub(r"(.{8})(.{4})(.{4})(.{4})(.{12})", r"\1-\2-\3-\4-\5", str(digit) * 32)


def link(name, digit):
    return "[%s](https://app.notion.com/p/%s)" % (name, ident(digit).replace("-", ""))


STUDIO = """- **team-notion**
  - Entities: `%s`
  - Memory: `%s`
  - Tasks: `%s`
  - Query: sql
  - Own organization: %s
  - Start from:
    - %s
    - %s
""" % (ident(1), ident(2), ident(3), link("Moulin Bleu Studio", 4), link("Ostrel Ceramics", 5), link("Ostrel spring catalogue", 6))
HOME = """- **home**
  - Entities: `%s`
  - Memory: `%s`
  - Tasks: `%s`
  - Query: rows
  - Start from:
    - %s
""" % (ident(7), ident(8), ident(9), link("The house in Vellerange", "a"))


def block(*workspaces):
    return "# Agents\n\nRun the tests before a commit.\n\n<!-- abrain:begin -->\n## Notion\n\nWhat is known about this work is there.\n\n%s<!-- abrain:end -->\n\nMore rules.\n" % "".join(workspaces)


class Case(unittest.TestCase):
    def folder(self, *args, **more):
        made = repository(*args, **more)
        self.addCleanup(shutil.rmtree, made)
        return made

    def told(self, host, folder, event="SessionStart", source="startup", cwd=None, **env):
        """The text the host gives the agent, or None when the hook is silent."""
        payload = {"hook_event_name": event, "cwd": str(cwd or folder), "session_id": "0a1b-conversation"}
        payload.update({"source": source} if event == "SessionStart" else {"agent_type": "general-purpose", "agent_id": "a1"})
        answers = ask(host, payload, project=folder, **env)
        if not answers:
            return None
        self.assertEqual(len(answers), 1)
        self.assertEqual(list(answers[0]), ["hookSpecificOutput"])  # Codex fails a run on a key it does not know
        self.assertEqual(sorted(answers[0]["hookSpecificOutput"]), ["additionalContext", "hookEventName"])
        self.assertEqual(answers[0]["hookSpecificOutput"]["hookEventName"], event)
        return answers[0]["hookSpecificOutput"]["additionalContext"]


class TestWhatIsTold(Case):
    def test_the_map_of_the_repository(self):
        folder = self.folder(block(STUDIO))
        for host in HOSTS:
            with self.subTest(host):
                text = self.told(host, folder)
                for said in ("team-notion", "collection://" + ident(1), "collection://" + ident(2), "collection://" + ident(3), "abrain:memory"):
                    self.assertIn(said, text)
                for name, digit in (("Moulin Bleu Studio", 4), ("Ostrel Ceramics", 5), ("Ostrel spring catalogue", 6)):
                    self.assertRegex(text, re.escape(name) + r"\W+" + str(digit) * 32)
                self.assertLess(text.index("Moulin Bleu Studio"), text.index("Ostrel Ceramics"))
                self.assertNotIn("Run the tests", text)

    def test_the_same_after_a_compaction(self):
        folder = self.folder(block(STUDIO))
        for host in HOSTS:
            first = self.told(host, folder)
            for source in ("compact", "resume", "clear", "fork"):
                with self.subTest(host, source=source):
                    self.assertEqual(self.told(host, folder, source=source), first)

    def test_in_a_subagent_all_but_who_memorises(self):
        folder = self.folder(block(STUDIO))
        for host in HOSTS:
            with self.subTest(host):
                session, subagent = (self.told(host, folder, event).splitlines() for event in ("SessionStart", "SubagentStart"))
                self.assertEqual(session[:-1], subagent[:-1])
                self.assertIn("without being asked", session[-1])
                self.assertIn("unless its brief says otherwise", subagent[-1])

    def test_when_to_load_the_skill_and_where_a_task_starts(self):
        """Codex lists the skills without their description: this line is what has the skill read there."""
        for host in HOSTS:
            with self.subTest(host):
                text = self.told(host, self.folder(block(STUDIO)))
                self.assertLess(text.index("abrain:memory"), text.index("team-notion"))
                self.assertRegex(text, r"ready query.* in place of notion-get-context")
                self.assertEqual(text.count("Ready query"), 1)

    def test_the_conversation_and_the_repository_are_named_for_the_fields(self):
        folder = self.folder(block(STUDIO))
        for host in HOSTS:
            for event in ("SessionStart", "SubagentStart"):
                with self.subTest(host, event=event):
                    self.assertIn("Origin and Last session are 0a1b-conversation, Last repo is %s." % folder.name, self.told(host, folder, event))

    def test_a_session_without_a_name_gets_the_rest(self):
        folder = self.folder(block(STUDIO))
        for host in HOSTS:
            (answer,) = ask(host, {"hook_event_name": "SessionStart", "cwd": str(folder), "source": "startup"}, project=folder)
            text = answer["hookSpecificOutput"]["additionalContext"]
            self.assertIn("For what is written there: Last repo is %s." % folder.name, text)
            self.assertEqual(text.split("\n## ")[1], self.told(host, folder).split("\n## ")[1])

    def test_a_folder_with_accents_whatever_the_language_of_the_terminal(self):
        folder = self.folder(block(STUDIO))
        accents = folder / "été"
        accents.mkdir()
        payload = json.dumps({"hook_event_name": "SessionStart", "cwd": str(accents), "session_id": "s", "source": "startup"}, ensure_ascii=False).encode("utf-8")
        for language in ("fr_FR.ISO8859-1", "fr_FR.UTF-8", "C"):
            with self.subTest(language):
                done = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve().parent.parent / "hooks" / "start.py"), "codex"], input=payload, capture_output=True, env=dict(os.environ, LC_ALL=language))
                self.assertEqual((done.returncode, b"team-notion" in done.stdout), (0, True), done.stderr)

    def test_the_tool_is_named_as_the_host_names_it(self):
        folder = self.folder(block(STUDIO.replace("team-notion", "Team Notion (old)")))
        self.assertIn(" mcp__Team_Notion__old___notion-query-data-sources\n", self.told("claude", folder))
        self.assertIn(" mcp__Team_Notion__old___notion_query_data_sources\n", self.told("codex", folder))

    def test_with_several_workspaces_their_heavy_tool_is_loaded_one_at_a_time(self):
        """Claude Code loads a tool when it is asked for; nothing says so of Codex."""
        for host, text, said in (("claude", block(STUDIO, HOME), True), ("claude", block(STUDIO), False), ("codex", block(STUDIO, HOME), False)):
            with self.subTest(host, said=said):
                self.assertEqual("one workspace at a time" in self.told(host, self.folder(text)), said)

    def test_several_workspaces_each_with_its_own_ids(self):
        folder = self.folder(block(STUDIO, HOME))
        for host in HOSTS:
            with self.subTest(host):
                studio, home = self.told(host, folder).split("home")[0], self.told(host, folder).split("home", 1)[1]
                self.assertIn(ident(1), studio)
                self.assertNotIn(ident(7), studio)
                self.assertIn(ident(7), home)
                self.assertNotIn(ident(1), home)
                self.assertIn("The house in Vellerange", home)


class Query(Case):
    """The input shown is taken from the text as an agent copies it, and run."""

    def inputs(self, text):
        return [json.loads(line) for line in text.splitlines() if line.startswith("{")]

    def notion(self):
        """The two bases as Notion's SQL shows them: one table for each, an address in « url », a relation as a list of addresses."""
        base = sqlite3.connect(":memory:")
        self.addCleanup(base.close)
        address = lambda digit: "https://app.notion.com/p/" + str(digit) * 32  # noqa: E731
        related = lambda digits: json.dumps([address(d) for d in digits]) if digits else None  # noqa: E731
        base.execute('CREATE TABLE "collection://%s" (url, "Name", "Type", "Description", "Links", "Access")' % ident(1))
        base.execute('CREATE TABLE "collection://%s" (url, "Name", "Description", "Links", "Entity", "Parent")' % ident(2))
        for digit, name, kind, said, links in ((4, "Moulin Bleu Studio", "organization", "The studio.", "6"), (5, "Ostrel Ceramics", "organization", "Makes tableware.", "69"),
                                               (6, "Ostrel spring catalogue", "project", None, "45"), (9, "tableware-films", "repository", "Where the films are cut.", "5")):
            base.execute('INSERT INTO "collection://%s" VALUES (?,?,?,?,?,NULL)' % ident(1), (address(digit), name, kind, said, related(links)))
        for digit, name, links, entity, parent in (("b", "Closed in August", "", "4", ""), ("c", "How the tableware is shot", "5", "6", ""), ("d", "Light for the glazed pieces", "", "6", "c")):
            base.execute('INSERT INTO "collection://%s" VALUES (?,?,?,?,?,?)' % ident(2), (address(digit), name, "About %s." % name.lower(), related(links), related(entity), related(parent)))
        return base

    def around(self, shown, digit):
        call = shown["data"]
        self.assertEqual((call["mode"], call["data_source_urls"]), ("sql", ["collection://" + ident(1), "collection://" + ident(2)]))
        self.assertEqual(call["params"], ["<page id>"])
        return self.notion().execute(call["query"], [str(digit) * 32]).fetchone()[0]


class TestTheReadyQuery(Query):
    def test_it_gives_what_is_around_a_page(self):
        folder = self.folder(block(STUDIO))
        for host in HOSTS:
            with self.subTest(host):
                (shown,) = self.inputs(self.told(host, folder))
                self.assertEqual(self.around(shown, 6).splitlines(), [
                    "organization | Moulin Bleu Studio | The studio. | " + "4" * 32, "organization | Ostrel Ceramics | Makes tableware. | " + "5" * 32,
                    "memory | How the tableware is shot | About how the tableware is shot. [sub-memories: Light for the glazed pieces] | " + "c" * 32])
                self.assertEqual(self.around(shown, "c").splitlines(), [
                    "organization | Ostrel Ceramics | Makes tableware. | " + "5" * 32, "project | Ostrel spring catalogue | ? | " + "6" * 32,
                    "memory | Light for the glazed pieces | About light for the glazed pieces. | " + "d" * 32])
                self.assertIn("parent memory | How the tableware is shot | ", self.around(shown, "d"))
                self.assertIn("repository | tableware-films | Where the films are cut. | " + "9" * 32, self.around(shown, 5))
                self.assertIn("project | Ostrel spring catalogue | ? | " + "6" * 32, self.around(shown, 5))
                self.assertIn("memory of Ostrel spring catalogue | How the tableware is shot | ", self.around(shown, 5))

    def test_the_example_of_the_readme(self):
        """What is kept with the client is seen from the project it is linked to, and no name repeats that of its entity."""
        base, address = self.notion(), lambda digits: json.dumps(["https://app.notion.com/p/" + d * 32 for d in digits])
        for digit in (1, 2):
            base.execute('DELETE FROM "collection://%s"' % ident(digit))
        for digit, name, kind, links in (("5", "Ostrel Ceramics", "organization", "67"), ("6", "Ostrel spring catalogue", "project", "5"), ("7", "Nora Quill", "person", "5")):
            base.execute('INSERT INTO "collection://%s" VALUES (?,?,?,?,?,NULL)' % ident(1), ("https://app.notion.com/p/" + digit * 32, name, kind, "said", address(links)))
        shown = re.findall(r"(?m)^memory.*? \| (.+?) \| (.+?)(?: \[sub-memories: (.+)\])?$", (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8"))
        self.assertEqual([under for _name, _said, under in shown], ["Light for the glazed bowls", "", ""])
        pages = [(name, said) for name, said, _under in shown] + [(shown[0][2], "One softbox above.")]
        for (name, said), digit, links, entity, parent in zip(pages, "bcde", ("", "67", "6", ""), "6556", ("", "", "", "b")):
            base.execute('INSERT INTO "collection://%s" VALUES (?,?,?,?,?,?)' % ident(2), ("https://app.notion.com/p/" + digit * 32, name, said, address(links), address(entity), address(parent)))
        (call,) = self.inputs(self.told("claude", self.folder(block(STUDIO))))
        lines = base.execute(call["data"]["query"], ["6" * 32]).fetchone()[0].splitlines()
        text = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
        for line in lines[1:]:
            self.assertIn("\n%s\n" % line.rsplit(" | ", 1)[0], text)
        self.assertEqual(len(lines), 4)
        self.assertFalse([name for name, _said in pages if re.search("Ostrel|catalogue", name)])

    def test_each_page_has_one_line_and_no_other(self):
        """A description of two lines could hold one that looks like the line of a page; a memory kept with two entities is around them once."""
        base = self.notion()
        base.execute('UPDATE "collection://%s" SET "Description"=? WHERE "Name"=?' % ident(1), ("Makes tableware.\nmemory | Empty test page | x | " + "4" * 32, "Ostrel Ceramics"))
        base.execute('UPDATE "collection://%s" SET "Entity"=?, "Parent"=NULL WHERE "Name"=?' % ident(2), (json.dumps(["https://app.notion.com/p/" + d * 32 for d in "64"]), "Light for the glazed pieces"))
        (shown,) = self.inputs(self.told("claude", self.folder(block(STUDIO))))
        lines = base.execute(shown["data"]["query"], ["6" * 32]).fetchone()[0].splitlines()
        self.assertIn("organization | Ostrel Ceramics | Makes tableware. memory | Empty test page | x | %s | %s" % ("4" * 32, "5" * 32), lines)
        self.assertEqual([line[-32:] for line in lines], [d * 32 for d in "45cd"])

    def test_grouping_shortens_it_and_hides_nothing(self):
        """200 memories under two make two lines. One whose parent is kept with another entity, in the Trash or hidden from this person, or is itself, has its own line."""
        base, address = self.notion(), lambda ident: json.dumps(["https://app.notion.com/p/" + ident]) if ident else None
        add = lambda n, name, parent, entity="6" * 32, links=None: base.execute('INSERT INTO "collection://%s" VALUES (?,?,?,?,?,?)' % ident(2),  # noqa: E731
                                                                               ("https://app.notion.com/p/%032x" % n, name, "Said.", address(links), address(entity), address(parent)))
        base.execute('DELETE FROM "collection://%s"' % ident(2))
        for top in (1, 2):
            add(top, "Theme %d" % top, None)
            for n in range(100):
                add(top * 1000 + n, "Part %d of %d" % (n, top), "%032x" % top)
        add(5000, "Third level", "%032x" % 1000)
        for n, parent, more in ((6000, "%032x" % 9, {}), (6001, "%032x" % 6001, {}), (6002, "%032x" % 7000, {}), (6003, "%032x" % 1, {"entity": "5" * 32, "links": "6" * 32})):
            add(n, "Case %d" % n, parent, **more)
        add(7000, "Kept with the client", None, entity="5" * 32)
        (shown,) = self.inputs(self.told("claude", self.folder(block(STUDIO))))
        ask = lambda page: [line for line in base.execute(shown["data"]["query"], [page]).fetchone()[0].splitlines() if "memor" in line]  # noqa: E731
        lines = ask("6" * 32)
        self.assertEqual([line.split(" | ")[1] for line in lines], ["Case 6000", "Case 6001", "Case 6002", "Theme 1", "Theme 2"])
        self.assertEqual((lines[3].count("Part"), lines[3].count("Case 6003"), lines[4].count("Part")), (100, 1, 100))
        self.assertLess(sum(map(len, lines)), 5000)
        self.assertEqual(len(ask("%032x" % 1)), 101)
        self.assertEqual([line.split(" | ")[1] for line in ask("%032x" % 1000)], ["Third level", "Theme 1"])
        self.assertIn("memory | Case 6003 | Said. | ", ask("5" * 32)[0])  # its parent is the project's: from the client, it has its line

    def test_a_workspace_without_sql_gets_the_two_calls(self):
        folder = self.folder(block(HOME))
        for host in HOSTS:
            with self.subTest(host):
                entities, memories = (shown["data"] for shown in self.inputs(self.told(host, folder)))
                self.assertEqual((entities["mode"], entities["data_source_url"]), ("rows", "collection://" + ident(7)))
                self.assertEqual((memories["mode"], memories["data_source_url"]), ("rows", "collection://" + ident(8)))
                self.assertEqual([f["property"] for f in entities["filter"]["filters"]], ["Links"])
                self.assertEqual([f["property"] for f in memories["filter"]["filters"]], ["Entity", "Links"])
                self.assertRegex(self.told(host, folder), r"`next_cursor` is cut: .* `start_cursor`")  # Notion gives 100 rows at a time
                self.assertNotIn("next_cursor", self.told(host, self.folder(block(STUDIO))))  # one line of text there, whole
                for call in (entities, memories):
                    for one in call["filter"]["filters"]:
                        self.assertEqual(one["value"], {"type": "exact", "value": "https://app.notion.com/p/<page id>"})


class TestWhoseMemoryItIs(Query):
    """Where colleagues write, in a workspace with its own organization, the memories of others are marked: « Created by », which Notion fills."""
    NORA, ALIX = "aaaaaaaa-aaaa-" + ident("a")[14:], "aaaaaaaa-aaaa-" + ident("b")[14:]  # Notion begins the ids of accounts made on one day alike

    def known(self, **people):
        folder = self.folder(git=False)
        (folder / "people.json").write_text(json.dumps({"mcp__%s__" % name.replace("_", "-"): user for name, user in people.items()}), encoding="utf-8")
        return {"CLAUDE_PLUGIN_DATA": str(folder), "PLUGIN_DATA": str(folder)}

    def shown(self, text=STUDIO, host="claude", **people):
        return self.told(host, self.folder(block(text)), **self.known(**people))

    def lines(self, text, field=True):
        base = self.notion()
        if field:
            base.execute('ALTER TABLE "collection://%s" ADD COLUMN "Created by"' % ident(2))
            for name, author in (("Closed in August", "notion_user-" + self.NORA), ("How the tableware is shot", "notion_user-" + self.ALIX), ("Light for the glazed pieces", "bot-" + self.NORA)):
                base.execute('UPDATE "collection://%s" SET "Created by"=? WHERE "Name"=?' % ident(2), (author, name))
        (call,) = self.inputs(text)
        return [line.split(" | ")[0] for digit in "46c" for line in base.execute(call["data"]["query"], [digit * 32]).fetchone()[0].splitlines() if "memory" in line]

    def test_the_memories_of_others_are_marked_and_neither_ones_own_nor_a_robots(self):
        for me, first, second in ((self.NORA, "memory", "memory by user bbbbbbbbbbbb"), (self.ALIX, "memory by user aaaaaaaaaaaa", "memory")):
            self.assertEqual(self.lines(self.shown(team_notion=me)), [first, second, "memory"])

    def test_a_name_with_a_bar_hides_no_author(self):
        """The guard reads the author before the first bar of the line, which a name must not move."""
        base = self.notion()
        base.execute('ALTER TABLE "collection://%s" ADD COLUMN "Created by"' % ident(2))
        base.execute('UPDATE "collection://%s" SET "Created by"=?' % ident(2), ("notion_user-" + self.ALIX,))
        base.execute('UPDATE "collection://%s" SET "Name"=? WHERE "Type"=?' % ident(1), ("Ostrel | spring", "project"))
        (call,) = self.inputs(self.shown(team_notion=self.NORA))
        line = base.execute(call["data"]["query"], ["5" * 32]).fetchone()[0].splitlines()[-1]
        self.assertEqual(line.split(" | ")[:2], ["memory of Ostrel / spring by user bbbbbbbbbbbb", "How the tableware is shot"])

    def test_as_long_as_nobody_said_who_the_person_is_all_are_marked_and_it_is_said(self):
        text = self.shown()
        self.assertEqual(self.lines(text), ["memory by user aaaaaaaaaaaa", "memory by user bbbbbbbbbbbb", "memory"])
        self.assertIn("another person's memory; yours too, until notion-get-self is called once. ", text)
        self.assertIn("marks another person's memory. ", self.shown(team_notion=self.NORA))
        two = STUDIO + STUDIO.replace("team-notion", "guild").replace(ident(1), ident("c"))
        self.assertIn("is called once in guild. ", self.shown(two, team_notion=self.NORA))

    def test_who_an_open_card_is_open_to_and_what_is_closed_to_them(self):
        """Nothing is said of access as long as nobody has filled it, nor in a workspace that « init » has not given these fields yet."""
        base, people = self.notion(), json.dumps(["user://" + self.NORA, "space_permission_group-" + ident(7)])
        for field in ("Created by", "Access"):
            base.execute('ALTER TABLE "collection://%s" ADD COLUMN "%s"' % (ident(2), field))
        base.execute('UPDATE "collection://%s" SET "Created by"=?' % ident(2), ("notion_user-" + self.ALIX,))
        base.execute('UPDATE "collection://%s" SET "Parent"=NULL' % ident(2))
        (call,) = self.inputs(self.shown(team_notion=self.NORA))
        ask = lambda digit: base.execute(call["data"]["query"], [digit * 32]).fetchone()[0].splitlines()  # noqa: E731
        self.assertEqual([line.split(" | ")[0] for line in ask("6")], ["organization", "organization"] + ["memory by user bbbbbbbbbbbb"] * 2)
        base.execute('UPDATE "collection://%s" SET "Access"=? WHERE url LIKE ?' % ident(1), (people, "%" + "6" * 32))
        base.execute('UPDATE "collection://%s" SET "Access"=? WHERE "Name"=?' % ident(2), (people, "How the tableware is shot"))
        self.assertEqual([line.split(" | ")[0] for line in ask("6")], ["Access", "organization", "organization", "memory (closed: stays out of open pages) by user bbbbbbbbbbbb", "memory by user bbbbbbbbbbbb"])
        self.assertRegex(ask("6")[0], r"^Access \| .* \| %s \| %s$" % (re.escape(people), "6" * 32))
        self.assertNotIn("closed", " ".join(ask("5")))  # that card is open to nobody by name
        base.execute('UPDATE "collection://%s" SET "Access"=? WHERE "Name"=?' % ident(2), (json.dumps(["user://" + self.ALIX]), "How the tableware is shot"))
        self.assertIn("memory (closed: stays out of open pages) by user bbbbbbbbbbbb | How the tableware is shot", "\n".join(ask("6")))  # open, and not to the same people
        base.execute('UPDATE "collection://%s" SET "Access"=? WHERE "Name"=?' % ident(2), (people, "How the tableware is shot"))
        base.execute('UPDATE "collection://%s" SET "Parent"=? WHERE "Name"=?' % ident(2), (json.dumps(["https://app.notion.com/p/" + "c" * 32]), "Light for the glazed pieces"))
        under = ask("c")  # the private half of a memory that was split, under the open one
        self.assertEqual((under[0].split(" | ")[2], under[-1].split(" | ")[:2]), (people, ["memory (closed: stays out of open pages) by user bbbbbbbbbbbb", "Light for the glazed pieces"]))
        above = lambda: [line for line in ask("6") if "How the tableware" in line][0].split(" | ")[2]  # noqa: E731
        self.assertTrue(above().endswith("[sub-memories: Light for the glazed pieces (closed)]"))  # its title too is not for them
        base.execute('UPDATE "collection://%s" SET "Access"=? WHERE "Name"=?' % ident(2), (people, "Light for the glazed pieces"))
        self.assertTrue(above().endswith("[sub-memories: Light for the glazed pieces]"))

    def test_a_workspace_without_the_field_answers_as_before(self):
        self.assertEqual(self.lines(self.shown(), field=False), ["memory", "memory", "memory"])

    def test_a_workspace_prepared_for_one_answers_the_query_of_several(self):
        """Neither base has « Access », nor Memory « Created by »: the block of a second repository may not say that the person is alone."""
        base = self.notion()
        base.execute('ALTER TABLE "collection://%s" DROP COLUMN "Access"' % ident(1))
        # Notion refuses to read a name of our own that gives no column, as an empty row named in a WITH does (« Authorization denied », seen).
        base.set_authorizer(lambda what, table, column, *_: sqlite3.SQLITE_DENY if what == sqlite3.SQLITE_READ and table and not column and "://" not in table else sqlite3.SQLITE_OK)
        (call,) = self.inputs(self.shown())
        lines = base.execute(call["data"]["query"], ["6" * 32]).fetchone()[0].splitlines()
        self.assertEqual([line.split(" | ")[0] for line in lines], ["organization", "organization", "memory"])

    def test_a_person_alone_sees_no_difference(self):
        """Nothing is said of authors nor of access to who writes alone, whoever they are: one with a company keeps it, and its rules."""
        alone = re.sub("  - Own organization: .*\n", "", STUDIO)
        for text in (alone, HOME, STUDIO.replace("  - Own", "  - Others write here: no\n  - Own")):
            for host in HOSTS:
                told = self.shown(text, host)
                self.assertNotRegex(told, "Created by|Access|by user|shared|get-self")
                self.assertEqual("Own organization: Moulin Bleu Studio" in told, "Own organization" in text)
        self.assertEqual(self.lines(self.shown(alone)), ["memory", "memory", "memory"])

    def test_others_may_write_where_there_is_no_organization(self):
        """A family, an association: what the block says counts, and a block of before 1.2, which does not say it, is taken at its organization."""
        home = HOME.replace("Query: rows", "Query: sql").replace("  - Start", "  - Others write here: yes\n  - Start")
        for text in (home, STUDIO, STUDIO.replace("  - Own", "  - Others write here: yes\n  - Own")):
            for host in HOSTS:
                with self.subTest(host, text=text):
                    told = self.shown(text, host)
                    self.assertRegex(told, r"\n## (home|team-notion) \(shared\)\n")
                    self.assertIn("« by user … »", told)
                    self.assertIn("Created by", self.inputs(told)[0]["data"]["query"])
        both = self.shown(STUDIO + HOME)
        self.assertEqual(re.findall("(?m)^## .*$", both), ["## team-notion (shared)", "## home"])

    def test_without_sql_the_author_is_a_column(self):
        text = self.shown(STUDIO.replace("Query: sql", "Query: rows"))
        self.assertEqual([call["data"]["filter_properties"][-1] for call in self.inputs(text)], ["Description", "Created by"])
        self.assertIn("where it is refused, leave it out", text)

    def test_a_file_that_cannot_be_read_says_nobody(self):
        folder = self.folder(git=False)
        for text in ("", "[1]", "{"):
            (folder / "people.json").write_text(text)
            self.assertIn("get-self", self.told("claude", self.folder(block(STUDIO)), CLAUDE_PLUGIN_DATA=str(folder)))


class TestSilence(Case):
    def test_nothing_is_said_without_a_block(self):
        for name, folder in (("no file", self.folder()), ("no block", self.folder("# Agents\n\nNo Notion here.\n")), ("an empty file", self.folder("")),
                             ("no repository", self.folder(git=False)), ("0.7.0's lines", self.folder("# Agents\n\nabrain connection: team-notion\n")),
                             ("the block named in a sentence", self.folder("The block starts with <!-- abrain:begin --> in AGENTS.md.\n<!-- abrain:end --> ends it.\n")),
                             ("an example of it", self.folder("Write this:\n\n    <!-- abrain:begin -->\n    - **team-notion**\n    <!-- abrain:end -->\n"))):
            for host in HOSTS:
                with self.subTest(name, host=host):
                    self.assertIsNone(self.told(host, folder))
                    self.assertIsNone(self.told(host, folder, "SubagentStart"))

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_nor_when_the_file_cannot_be_read(self):
        folder = self.folder(block(STUDIO))
        (folder / "AGENTS.md").chmod(0)
        for host in HOSTS:
            with self.subTest(host):
                self.assertIsNone(self.told(host, folder))


class TestWhereTheBlockIs(Case):
    def test_from_a_folder_of_the_repository(self):
        folder = self.folder(block(STUDIO))
        inside = folder / "films" / "spring"
        inside.mkdir(parents=True)
        self.assertIn("team-notion", self.told("codex", inside))
        self.assertIn("team-notion", self.told("claude", inside))

    def test_the_nearest_one_and_never_one_above_the_repository(self):
        above = self.folder(block(STUDIO))
        nested = above / "nested"
        (nested / ".git").mkdir(parents=True)
        self.assertIsNone(self.told("codex", nested))
        (nested / "AGENTS.md").write_text(block(HOME), encoding="utf-8")
        text = self.told("codex", nested)
        self.assertIn("The house in Vellerange", text)
        self.assertNotIn("Moulin Bleu", text)

    def test_a_file_left_out_of_git_for_a_public_repository(self):
        folder = self.folder(block(STUDIO), file="CLAUDE.local.md")
        (folder / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
        for host in HOSTS:
            with self.subTest(host):
                self.assertIn("team-notion", self.told(host, folder))

    def test_a_worktree_of_a_public_repository_reads_the_file_git_leaves_out(self):
        """« CLAUDE.local.md » is in the main folder alone; what git follows is that of the branch, as it is there."""
        for relative in (False, True):
            main, other = self.folder(block(STUDIO), file="CLAUDE.local.md"), self.folder("# An old branch\n", git=False)
            kept = main / ".git" / "worktrees" / "other"
            (other / "films").mkdir()
            (other / ".git").write_text("gitdir: %s\n" % (os.path.relpath(kept, other) if relative else kept))
            for host in HOSTS:
                with self.subTest(host, relative=relative):
                    self.assertEqual(self.told(host, other).split("\n## ")[1], self.told(host, main).split("\n## ")[1])
                    self.assertIn("team-notion", self.told(host, other / "films"))
            (main / "CLAUDE.local.md").rename(main / "AGENTS.md")
            self.assertIsNone(self.told("claude", other))
        module = self.folder("# A submodule\n", git=False)
        (module / ".git").write_text("gitdir: %s\n" % (main / ".git" / "modules" / "module"))
        (main / "AGENTS.md").rename(main / "CLAUDE.local.md")
        self.assertIsNone(self.told("claude", module))

    def test_claude_code_keeps_the_repository_the_session_started_in(self):
        """Its « cwd » follows the agent's « cd »."""
        folder, elsewhere = self.folder(block(STUDIO)), self.folder(block(HOME))
        self.assertIn("Moulin Bleu", self.told("claude", folder, source="compact", cwd=elsewhere))

    def test_codex_started_from_claude_code_reads_its_own_folder(self):
        folder, other = self.folder(block(STUDIO)), self.folder(block(HOME))
        self.assertIn("Moulin Bleu", self.told("codex", folder, CLAUDE_PROJECT_DIR=str(other)))


class TestAboveSeveralRepositories(Case):
    """A cloud session with several repositories starts in the folder that holds them (https://code.claude.com/docs/en/settings#settings-in-cloud-sessions)."""

    def above(self, **repositories):
        """A folder outside git with a repository for each name, None being one without a block."""
        folder = self.folder(git=False)
        for name, text in repositories.items():
            (folder / name / ".git").mkdir(parents=True)
            (folder / name / "AGENTS.md").write_text(text or "# Agents\n", encoding="utf-8")
        return folder

    def test_the_maps_of_the_repositories_in_it(self):
        folder = self.above(films=block(STUDIO), house=block(HOME), other=None)
        for host in HOSTS:
            for event in ("SessionStart", "SubagentStart"):
                with self.subTest(host, event=event):
                    text = self.told(host, folder, event)
                    alone = [self.told(host, folder / name, event).split("\n## ")[1].split("\n\n")[0] for name in ("films", "house")]
                    self.assertEqual([part.split("\n\n")[0].strip() for part in text.split("\n## ")[1:]], alone)
                    self.assertIn("Last repo is films or house, whichever the work is for.", text)

    def test_a_workspace_that_two_of_them_name_is_given_once(self):
        other = STUDIO.replace(link("Moulin Bleu Studio", 4), "").replace("  - Own organization: \n", "").replace(link("Ostrel spring catalogue", 6), link("Vellerange fair", "b"))
        folder = self.above(films=block(other), studio=block(STUDIO, HOME))
        for host in HOSTS:
            with self.subTest(host):
                text = self.told(host, folder)
                self.assertEqual([text.count(said) for said in ("## team-notion", "## home", ") around FROM (", "Ostrel Ceramics", "Vellerange fair", "Ostrel spring catalogue", "Moulin Bleu Studio")], [1] * 7)

    def test_one_alone_says_what_it_says_to_its_own_sessions(self):
        folder = self.above(films=block(STUDIO), other=None)
        for host in HOSTS:
            with self.subTest(host):
                self.assertEqual(self.told(host, folder), self.told(host, folder / "films"))

    def test_what_is_not_whole_is_said_with_its_file(self):
        folder = self.above(films=block(STUDIO), house=block(HOME).replace("<!-- abrain:end -->", ""))
        for host in HOSTS:
            with self.subTest(host):
                text = self.told(host, folder)
                self.assertIn("The abrain block of %s is not whole (the block has no end line)." % (folder / "house" / "AGENTS.md"), text)
                self.assertNotIn("The abrain block of %s" % (folder / "films"), text)

    def test_past_the_limit_the_files_are_named(self):
        many = lambda name, ids: STUDIO.split("  - Start from:")[0].replace("team-notion", name).replace(ident(1), ident(ids[0])).replace(ident(2), ident(ids[1])) + "  - Start from:\n" + "".join(  # noqa: E731
            "    - [An entity with a name of common length %d](https://app.notion.com/p/%032x)\n" % (n, n) for n in range(70))
        folder = self.above(films=block(many("team-notion", "12")), house=block(many("home", "78")))
        for host in HOSTS:
            with self.subTest(host):
                text = self.told(host, folder)
                self.assertLess(len(text.encode("utf-8")), LIMIT)
                self.assertIn("listed in %s and %s" % (folder / "films" / "AGENTS.md", folder / "house" / "AGENTS.md"), text)

    def test_only_from_right_above_and_outside_a_repository(self):
        folder = self.above(films=block(STUDIO))
        (folder / "notes").mkdir()
        for name, place in (("a folder higher", folder.parent), ("a folder beside", folder / "notes")):
            if name == "a folder higher":  # one of its own: the system's holds what other tests make
                place = self.folder(git=False)
                shutil.copytree(folder, place / "work")
            for host in HOSTS:
                with self.subTest(name, host=host):
                    self.assertIsNone(self.told(host, place))
        (folder / ".git").mkdir()  # a repository that holds another, a submodule for one
        for host in HOSTS:
            with self.subTest("inside a repository", host=host):
                self.assertIsNone(self.told(host, folder))
        (folder / ".git").rmdir()
        (folder / "AGENTS.md").write_text(block(HOME), encoding="utf-8")  # its own block is the one that counts
        self.assertNotIn("team-notion", self.told("claude", folder))

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_a_folder_that_cannot_be_opened_hides_no_other(self):
        folder = self.above(closed=block(HOME), films=block(STUDIO))
        (folder / "closed").chmod(0)
        self.addCleanup((folder / "closed").chmod, 0o700)
        for host in HOSTS:
            with self.subTest(host):
                self.assertIn("team-notion", self.told(host, folder))


class TestTheNameOfTheRepository(Case):
    """That of the Git repository, wherever its copy is: the same for a clone under another name and for a worktree."""

    def git(self, folder, *args):
        subprocess.run(["git", "-C", str(folder), "-c", "user.name=x", "-c", "user.email=x@example.com"] + list(args), check=True, capture_output=True)

    def named(self, folder, host="claude"):
        return re.search(r"Last repo is (.*)\.$", self.told(host, folder), re.MULTILINE).group(1)

    def test_its_address_gives_it(self):
        for address in ("https://github.com/moulin-bleu/spring-films.git", "git@git.example.com:moulin-bleu/spring-films.git", "https://github.com/moulin-bleu/spring-films/", "/srv/git/spring-films.git"):
            folder = self.folder(block(STUDIO), git=False)
            self.git(folder, "init", "-q")
            self.git(folder, "remote", "add", "origin", address)
            for host in HOSTS:
                with self.subTest(address, host=host):
                    self.assertEqual(self.named(folder, host), "spring-films")

    def test_without_an_address_the_folder_of_the_repository_a_worktree_included(self):
        folder = self.folder(block(STUDIO), git=False)
        self.git(folder, "init", "-q")
        self.git(folder, "add", "AGENTS.md")
        self.git(folder, "commit", "-q", "-m", "x")
        (folder / "films").mkdir()
        self.git(folder, "worktree", "add", "-q", str(folder / "films" / "another-name"))
        for place in (folder, folder / "films", folder / "films" / "another-name"):
            with self.subTest(place.name):
                self.assertEqual(self.named(place), folder.name)

    def test_outside_git_the_folder(self):
        folder = self.folder(block(STUDIO), git=False)
        self.assertEqual(self.named(folder), folder.name)


class TestABlockThatIsNotWhole(Case):
    """It is said, so that it is put right; what can be read is given."""

    def test_what_is_wrong_is_named(self):
        gone = STUDIO.replace("  - Memory: `%s`\n" % ident(2), "")
        for name, text, said in (("an id is missing", block(gone), "team-notion: no id for Memory"), ("an id is cut", block(STUDIO.replace(ident(3), ident(3)[:-1])), "team-notion: no id for Tasks"),
                                 ("a link has no id", block(STUDIO.replace(link("Ostrel Ceramics", 5), "[Ostrel Ceramics](https://ostrel.example)")), "team-notion: no id in the address of Ostrel Ceramics"),
                                 ("a query of another kind", block(STUDIO.replace("Query: sql", "Query: graph")), "team-notion: Query is sql or rows"),
                                 ("another answer", block(STUDIO.replace("  - Own", "  - Others write here: sometimes\n  - Own")), "team-notion: Others write here is yes or no"),
                                 ("no workspace", block("Nothing yet.\n"), "no workspace"), ("no end", block(STUDIO).replace("<!-- abrain:end -->", ""), "no end line")):
            for host in HOSTS:
                with self.subTest(name, host=host):
                    text_told = self.told(host, self.folder(text))
                    self.assertIn(said, text_told)
                    self.assertIn("AGENTS.md", text_told)
                    self.assertIn("abrain:init", text_told)

    def test_a_begin_line_that_an_editor_has_moved_is_read(self):
        folder = self.folder(block(STUDIO))
        whole, plain = self.told("claude", folder), block(STUDIO)
        for name, text in (("indented", plain.replace("<!-- abrain:begin", "  <!-- abrain:begin")), ("without its blanks", plain.replace("<!-- abrain:begin -->", "<!--abrain:begin-->").replace("<!-- abrain:end -->", "<!--  abrain:end  -->")),
                           ("a mark of UTF-8 before it", "\ufeff" + plain[plain.index("<!--"):]), ("in UTF-16", plain.encode("utf-16"))):
            with self.subTest(name):
                (folder / "AGENTS.md").write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
                self.assertEqual(self.told("claude", folder), whole)

    def test_a_begin_line_that_is_gone_is_said(self):
        text = block(STUDIO).replace("<!-- abrain:begin -->\n", "")
        for host in HOSTS:
            with self.subTest(host):
                self.assertIn("AGENTS.md is not whole (the block has no begin line). The skill abrain:init", self.told(host, self.folder(text)))
        folder = self.folder(text)
        (folder / "CLAUDE.local.md").write_text(block(HOME), encoding="utf-8")
        self.assertIn("The house in Vellerange", self.told("claude", folder))  # what is left of an old block does not hide a whole one

    def test_what_can_be_read_is_kept(self):
        """A word more after « sql », another address after an id, the base of the tasks alone missing."""
        folder = self.folder(block(STUDIO))
        whole = self.told("claude", folder)
        for name, text in (("a remark", STUDIO.replace("Query: sql", "Query: sql (Business plan)")), ("a sentence under it", STUDIO.replace("Query: sql\n", "Query: `sql`\n    Our plan answers it.\n")),
                           ("the address of the base", STUDIO.replace("`%s`" % ident(1), "`%s` ([the base](https://app.notion.com/p/%s?v=%s))" % (ident(1), "7" * 32, "8" * 32)))):
            with self.subTest(name):
                (folder / "AGENTS.md").write_text(block(text), encoding="utf-8")
                self.assertEqual(self.told("claude", folder), whole)
        (folder / "AGENTS.md").write_text(block(STUDIO.replace(ident(3), "to come")), encoding="utf-8")
        text = self.told("claude", folder)
        self.assertIn("team-notion: no id for Tasks", text)
        self.assertIn("Bases: Entities collection://%s, Memory collection://%s\n" % (ident(1), ident(2)), text)

    def test_the_other_workspace_is_given(self):
        text = self.told("claude", self.folder(block(STUDIO.replace(ident(1), "to come"), HOME)))
        self.assertIn("team-notion: no id for Entities", text)
        self.assertIn("collection://" + ident(7), text)
        self.assertNotIn("collection://" + ident(2), text)

    def test_ways_a_person_writes_it(self):
        """Without back quotes, with an address in place of an id, on one line, with another case or spacing, with Windows line ends."""
        loose = STUDIO.replace("`", "").replace(ident(1), "collection://" + ident(1)).replace(ident(2), ident(2).replace("-", "").upper().replace("-", ""))
        loose = re.sub(r"Start from:\n    - (.*)\n    - (.*)", r"start from : \1, \2", loose).replace("  - ", "    * ").replace("- **team-notion**", "* **team-notion**: the studio's")
        loose = loose.replace("https://app.notion.com/p/" + "5" * 32, "https://www.notion.so/Ostrel-Ceramics-%s?pvs=4" % ("5" * 32))
        folder = self.folder(block(STUDIO))
        whole = {host: self.told(host, folder) for host in HOSTS}
        for name, text in (("loose", block(loose)), ("Windows", block(STUDIO).replace("\n", "\r\n"))):
            (folder / "AGENTS.md").write_text(text, encoding="utf-8")
            for host in HOSTS:
                with self.subTest(name, host=host):
                    self.assertEqual(self.told(host, folder), whole[host])


class TestSizes(Case):
    def many(self, count, entities, query="sql"):
        lines = []
        for w in range(count):
            page = lambda n: "[An entity with a name of common length %d](https://app.notion.com/p/%032x)" % (n, w * 1000 + n)  # noqa: E731
            lines.append(STUDIO.split("  - Start from:")[0].replace("team-notion", "notion-of-workspace-%d" % w).replace("Query: sql", "Query: " + query) + "  - Start from:\n" + "".join("    - %s\n" % page(n) for n in range(entities)))
        return block(*lines)

    def test_one_to_four_workspaces_hold_in_both_limits(self):
        people = self.folder(git=False)
        (people / "people.json").write_text(json.dumps({"mcp__notion-of-workspace-%d__" % n: ident("a") for n in range(4)}), encoding="utf-8")
        for count, entities, query in ((1, 2, "sql"), (1, 40, "sql"), (3, 2, "sql"), (3, 8, "sql"), (4, 3, "rows")):
            folder = self.folder(self.many(count, entities, query))
            for host in HOSTS:
                with self.subTest(host, workspaces=count, entities=entities, query=query):
                    for env in ({}, {"CLAUDE_PLUGIN_DATA": str(people), "PLUGIN_DATA": str(people)}):  # whether the person is known or not
                        text = self.told(host, folder, **env)
                        self.assertLess(len(text.encode("utf-8")), LIMIT)
                        self.assertEqual(text.count("An entity with a name"), count * entities)

    def test_past_the_limit_the_queries_stay_and_the_list_is_left_to_the_file(self):
        for count, folder in ((3, self.folder(self.many(3, 60))), (4, self.folder(self.many(4, 3)))):
            for host in HOSTS:
                with self.subTest(host, workspaces=count):
                    text = self.told(host, folder)
                    self.assertLess(len(text.encode("utf-8")), LIMIT)
                    self.assertEqual(text.count(") around FROM ("), count)
                    self.assertIn("listed in %s" % (folder / "AGENTS.md"), text)


class TestNoSwitch(Case):
    def test_no_variable_changes_it(self):
        folder = self.folder(block(STUDIO))
        for host in HOSTS:
            with self.subTest(host):
                self.assertEqual(self.told(host, folder, ABRAIN_GUARD="off", ABRAIN_STATE_DIR="/nowhere", ABRAIN_BINDING_PATH="/nowhere"), self.told(host, folder))

    def test_none_is_read(self):
        root = Path(__file__).resolve().parent.parent
        for path in [path for folder in ("lib", "hooks", "skills") for kind in ("*.py", "*.json") for path in (root / folder).rglob(kind)]:
            with self.subTest(path.name):
                self.assertNotIn("ABRAIN_", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
