"""The script of the skill « init », through its command line: the block it writes is read back, and what stands around it does not move."""

import json
import os
import re
import resource
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "lib"), str(ROOT / "hooks")]
import repo_map  # noqa: E402
import start  # noqa: E402
from test_start import HOME, STUDIO, block, ident  # noqa: E402

RULES = "# Herbarium\n\nRun `make test` before a commit.\n\n\n## Style  \n\n- Two spaces, no tabs.\n"
OLD = """<!-- abrain setup v1 -->
## Knowledge
- Entity page (Clients): Ostrel Ceramics, https://app.notion.com/p/%s
<!-- abrain setup end -->
""" % ("7" * 32)


def prepare(*words, given="", preexec_fn=None, **env):
    return subprocess.run([sys.executable, "-I", "-B", str(ROOT / "skills/init/scripts/prepare.py")] + list(words), input=given, capture_output=True, text=True, timeout=30, env=dict(os.environ, **env), preexec_fn=preexec_fn)


class Repository(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def put(self, name, text):
        (self.root / name).parent.mkdir(exist_ok=True)
        (self.root / name).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def text(self, name):
        return (self.root / name).read_bytes().decode("utf-8", "surrogateescape")

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file() and ".git" not in p.relative_to(self.root).parts}

    def write(self, *workspaces, public=False, **env):
        # a person's own git may ignore CLAUDE.local.md already
        return prepare("write", str(self.root), "--public" if public else "--private", given="".join(workspaces or [STUDIO]), HOME=str(self.root), XDG_CONFIG_HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1", **env)

    def written(self, *workspaces, public=False):
        """Written, read back as the start text reads it, and the same command again changes nothing."""
        done = self.write(*workspaces, public=public)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        found = repo_map.read(str(self.root))
        self.assertEqual((found.file.name, found.workspaces, found.problems), ("CLAUDE.local.md" if public else "AGENTS.md", repo_map.parse(block(*workspaces or [STUDIO])).workspaces, []))
        before = self.files()
        self.assertEqual(self.write(*workspaces, public=public).stdout, "Nothing to change.\n")
        self.assertEqual(self.files(), before)
        return done.stdout


class TestTheBlock(Repository):
    def test_an_empty_repository(self):
        self.assertIn("Written in AGENTS.md, CLAUDE.md:\n<!-- abrain:begin -->", self.written())
        self.assertEqual(self.text("CLAUDE.md"), "@AGENTS.md\n")
        self.assertEqual(set(self.files()), {"AGENTS.md", "CLAUDE.md"})

    def test_a_new_block_says_what_a_codex_without_its_hooks_does(self):
        self.written()
        self.assertIn("its hooks did not run", self.text("AGENTS.md"))

    def test_the_rules_of_the_repository_do_not_move(self):
        for ends in ("\n", "\r\n"):
            with self.subTest(ends):
                self.setUp()
                rules = RULES.replace("\n", ends)
                self.put("CLAUDE.md", rules)
                self.put("AGENTS.md", b"caf\xe9, no end of line")
                self.written()
                self.assertEqual(self.text("CLAUDE.md"), "@AGENTS.md" + ends + ends + rules)
                self.assertTrue((self.root / "AGENTS.md").read_bytes().startswith(b"caf\xe9, no end of line\n\n<!-- abrain:begin -->\n"))

    def test_what_imports_already_is_left(self):
        for text in ("@AGENTS.md\n", "# Rules\n\nSee @./AGENTS.md for the rest.\n"):
            self.put("CLAUDE.md", text)
            self.written()
            self.assertEqual(self.text("CLAUDE.md"), text)
        self.put("CLAUDE.md", "Read `@AGENTS.md`.\n")  # named, not imported
        self.written()
        self.assertEqual(self.text("CLAUDE.md"), "@AGENTS.md\n\nRead `@AGENTS.md`.\n")

    def test_one_file_under_two_names(self):
        for link, target in (("CLAUDE.md", "AGENTS.md"), ("AGENTS.md", "CLAUDE.md")):
            with self.subTest(link):
                self.setUp()
                self.put(target, RULES)
                (self.root / link).symlink_to(target)
                self.assertEqual(self.write().returncode, 0)
                self.assertTrue((self.root / link).is_symlink())
                self.assertEqual(self.text(target).count("abrain:begin"), 1)
                self.assertNotIn("@AGENTS.md", self.text(target))
                self.assertEqual(self.write().stdout, "Nothing to change.\n")

    def test_a_change_keeps_its_place_and_the_persons_words(self):
        self.put("AGENTS.md", RULES)
        self.written(STUDIO, HOME)
        self.put("AGENTS.md", self.text("AGENTS.md").replace("What is known about this work is there.", "Our own words.") + "\n## After\n")
        self.written(HOME)
        self.assertIn("\n## Notion\n\nOur own words. The ids", self.text("AGENTS.md"))
        self.assertTrue(self.text("AGENTS.md").startswith(RULES + "\n<!-- abrain:begin -->"))
        self.assertTrue(self.text("AGENTS.md").endswith("<!-- abrain:end -->\n\n## After\n"))

    def test_it_says_whether_others_write_there_where_its_organization_does_not(self):
        """A person alone with a company, several without one. A block of before 1.2 goes on as it did, word for word."""
        for text, said, others, line in ((STUDIO, "no", False, True), (STUDIO, "yes", True, False), (STUDIO, None, True, False), (HOME, "yes", True, True), (HOME, "no", False, False), (HOME, None, False, False)):
            with self.subTest(text[:10], said=said):
                self.written(text.replace("  - Start from", "  - Others write here: %s\n  - Start from" % said) if said else text)
                self.assertEqual([w.others for w in repo_map.read(str(self.root)).workspaces], [others])
                self.assertEqual("  - Others write here: %s\n" % said in self.text("AGENTS.md"), line)

    def test_the_lines_of_0_7_0_give_their_place_to_the_block(self):
        self.put("AGENTS.md", RULES + "\n" + OLD + "\n## After\n")
        self.put("CLAUDE.md", RULES + "\n" + OLD)
        self.written()
        self.assertEqual(re.sub(r"(?s)<!-- abrain:begin.*abrain:end -->\n", "|", self.text("AGENTS.md")), RULES + "\n|\n## After\n")
        self.assertEqual(self.text("CLAUDE.md"), "@AGENTS.md\n\n" + RULES)

    def test_what_is_wrong_is_said_and_nothing_is_written(self):
        for given, said in ((STUDIO.replace(ident(1), "none"), "no id for Entities"), (STUDIO.replace("sql", "yes"), "Query is sql or rows"), ("nothing\n", "names no workspace"), (STUDIO.replace("5" * 32, "x"), "no id in the address of Ostrel Ceramics")):
            with self.subTest(said):
                done = self.write(given)
                self.assertEqual((done.returncode, done.stdout, self.files()), (1, "", {}))
                self.assertIn(said, done.stderr)

    def test_what_is_left_of_a_block_is_refused_wherever_it_is(self):
        """A session would read it in place of the new one, and in a public repository it stays published."""
        whole = block(STUDIO)
        for name, text in (("no end line", whole.replace("<!-- abrain:end -->\n", "")), ("no begin line", whole.replace("<!-- abrain:begin -->\n", "")),
                           ("one whole, then one that is not", whole + "\n" + block(HOME).replace("<!-- abrain:end -->\n", ""))):
            for file in ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md"):
                for public in (False, True):
                    with self.subTest(name, file=file, public=public):
                        self.setUp()
                        self.put(file, text)
                        before = self.files()
                        done = self.write(public=public)
                        self.assertEqual((done.returncode, done.stdout, self.files()), (1, "", before))
                        self.assertIn("Nothing is written: %s holds" % file.split("/")[-1], done.stderr)

    def test_two_blocks_become_one(self):
        for file in ("AGENTS.md", "CLAUDE.local.md"):
            for public in (False, True):
                with self.subTest(file, public=public):
                    self.setUp()
                    self.put(file, block(STUDIO) + "\n" + block(HOME))
                    self.assertIn("- **home**\n", self.written(public=public).split("Taken away:\n")[1])
                    self.assertEqual("".join(self.text(name) for name in self.files()).count("abrain:begin"), 1)

    def test_a_file_in_another_writing_is_left(self):
        self.put("AGENTS.md", RULES.encode("utf-16"))
        self.assertIn("not in UTF-8", self.write().stderr)
        self.assertEqual(self.files(), {"AGENTS.md": RULES.encode("utf-16")})

    def test_a_block_an_editor_has_moved_is_replaced_whole(self):
        for text in ("  <!-- abrain:begin -->\n- **old**\n  <!-- abrain:end -->\n", "\ufeff<!--abrain:begin-->\n- **old**\n<!--abrain:end-->\n"):
            for public in (False, True):
                with self.subTest(text, public=public):
                    self.setUp()
                    self.put("AGENTS.md", text + "\n## After\n")
                    self.written(public=public)
                    self.assertNotIn("old", self.text("AGENTS.md"))
                    self.assertIn("## After\n", self.text("AGENTS.md"))

    def test_what_leaves_the_block_is_said(self):
        self.written(STUDIO, HOME)
        self.put("AGENTS.md", self.text("AGENTS.md").replace("<!-- abrain:end -->", "\nAsk Nila before you write there.\n<!-- abrain:end -->"))
        said = self.write(STUDIO).stdout
        self.assertIn("Taken away:\n", said)
        gone = said.split("Taken away:\n")[1]
        self.assertIn("- **home**\n", gone)
        self.assertIn("Ask Nila before you write there.\n", gone)
        self.assertNotIn("team-notion", gone)
        self.assertNotIn("Taken away", self.write(STUDIO, HOME).stdout)

    def test_a_disk_that_is_full_takes_nothing_away(self):
        """A file is written beside, then takes its place."""
        self.put("AGENTS.md", RULES * 200)
        self.put("CLAUDE.md", "@AGENTS.md\n")
        os.chmod(str(self.root / "AGENTS.md"), 0o640)
        before = self.files()
        done = self.write(preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (4000, 4000)))
        self.assertEqual((done.returncode, done.stdout, self.files()), (1, "", before))
        self.assertRegex(done.stderr, r"\AAGENTS\.md is as it was: .+\n\Z")
        self.written()
        self.assertEqual((self.root / "AGENTS.md").stat().st_mode & 0o777, 0o640)

    def test_a_file_kept_outside_the_repository_is_not_written(self):
        """Its other readers would get the block, or the import, of this repository."""
        for name in ("AGENTS.md", "CLAUDE.md"):
            with self.subTest(name), tempfile.TemporaryDirectory() as home:
                self.setUp()
                shared = Path(home).resolve() / "shared.md"
                shared.write_text(RULES)
                (self.root / name).symlink_to(shared)
                done = self.write()
                self.assertEqual((done.returncode, done.stdout, shared.read_text(), set(self.files())), (1, "", RULES, {name}))
                self.assertIn("%s is outside the repository" % shared, done.stderr)

    def test_without_git_on_the_machine(self):
        with tempfile.TemporaryDirectory() as nothing:
            done = self.write(PATH=nothing)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("Written in AGENTS.md", done.stdout)


class TestAPublicRepository(Repository):
    def test_the_block_stays_out_of_git(self):
        self.put("AGENTS.md", RULES)
        self.put("CLAUDE.md", "@AGENTS.md\n")
        self.put(".gitignore", "*.log")
        self.written(public=True)
        self.assertEqual((self.text("AGENTS.md"), self.text("CLAUDE.md"), self.text(".gitignore")), (RULES, "@AGENTS.md\n", "*.log\nCLAUDE.local.md\n"))
        self.assertNotIn("CLAUDE.local.md", subprocess.run(["git", "-C", str(self.root), "status", "--porcelain", "-uall"], capture_output=True, text=True, check=True).stdout)

    def test_a_line_that_shows_it_to_git_again_is_answered(self):
        """« ! » after the line that leaves it out: git followed the last one, and the file could be committed."""
        for ignored in ("CLAUDE.local.md\n!CLAUDE.local.md\n", "*.md\n!CLAUDE*.md\n"):
            with self.subTest(ignored):
                self.setUp()
                self.put(".gitignore", ignored)
                self.written(public=True)
                self.assertEqual(self.text(".gitignore"), ignored + "CLAUDE.local.md\n")
                self.assertNotIn("CLAUDE.local.md", subprocess.run(["git", "-C", str(self.root), "status", "--porcelain", "-uall"], capture_output=True, text=True, check=True).stdout)

    def test_from_a_folder_of_the_repository(self):
        self.put("sub/notes.txt", "x\n")
        self.put("sub/.gitignore", "CLAUDE.local.md\n")
        self.assertEqual(prepare("write", str(self.root / "sub"), "--public", given=STUDIO, HOME=str(self.root), XDG_CONFIG_HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1").returncode, 0)
        self.assertEqual(self.text(".gitignore"), "CLAUDE.local.md\n")

    def test_stopped_half_way_it_leaves_no_file_that_git_shows(self):
        order = []
        sys.path.insert(0, str(ROOT / "skills" / "init" / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        import prepare as script
        alone = dict(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1")  # a person's own git may ignore it already
        with mock.patch.object(script, "save", lambda path, text: order.append(path.name)), mock.patch.dict(os.environ, alone):
            script.write(str(self.root), STUDIO, True)
        self.assertEqual(order, [".gitignore", "CLAUDE.local.md"])

    def test_an_agents_md_alone_is_still_read_by_claude_code(self):
        self.put("AGENTS.md", RULES)
        self.put(".gitignore", "*.local.md\n")
        self.written(public=True)
        self.assertTrue(self.text("CLAUDE.local.md").startswith("@AGENTS.md\n\n<!-- abrain:begin -->"))
        self.assertEqual((self.text("AGENTS.md"), self.text(".gitignore")), (RULES, "*.local.md\n"))

    def test_a_block_published_before_leaves_and_comes_back(self):
        self.put("CLAUDE.md", RULES + "\n" + OLD)
        self.written()
        self.written(public=True)
        self.assertNotIn("abrain", self.text("AGENTS.md") + self.text("CLAUDE.md"))
        self.written()

    def test_the_block_is_not_written_where_anyone_reads_it(self):
        """Said to be private by mistake. A stand-in for git answers for the network: the address without its account, and the one public host."""
        for remote, asked in (("git@git.example.com:studio/herbarium.git", "https://git.example.com/studio/herbarium.git"), ("https://someone:key@git.example.com:8443/a/b", "https://git.example.com/a/b"),
                              ("ssh://git@git.example.com:22/a/b.git", "https://git.example.com/a/b.git")):
            for host, refused in (("git.example.com", True), ("elsewhere.example", False)):
                with self.subTest(remote, answers=host), tempfile.TemporaryDirectory() as tools:
                    self.setUp()
                    subprocess.run(["git", "-C", str(self.root), "remote", "add", "origin", remote], check=True)
                    (Path(tools) / "git").write_text("#!/bin/sh\ncase \"$*\" in *ls-remote*) echo \"$*\" > '%s/asked'; case \"$*\" in *//%s/*) exit 0;; esac; exit 1;; esac\nexec '%s' \"$@\"\n" % (tools, host, shutil.which("git")))
                    (Path(tools) / "git").chmod(0o755)
                    done = self.write(PATH=tools + os.pathsep + os.environ["PATH"])
                    self.assertIn(asked + " HEAD", (Path(tools) / "asked").read_text())
                    self.assertEqual(("Give --public" in done.stderr, bool(self.files())), (refused, not refused))

    def test_which_remote_is_looked_at(self):
        """The one it is kept at, « origin » where there is one: a private copy of a public project is private. git says more of a partial clone."""
        for remotes, refused in ({"origin": "private", "upstream": "public"}, None), ({"upstream": "public"}, "upstream"), ({"origin": "public"}, "origin"):
            for partial in (False, True):
                with self.subTest(remotes, partial=partial), tempfile.TemporaryDirectory() as tools:
                    self.setUp()
                    for name, kind in remotes.items():
                        subprocess.run(["git", "-C", str(self.root), "remote", "add", name, "https://%s.example/a/b.git" % kind], check=True)
                        if partial:
                            subprocess.run(["git", "-C", str(self.root), "config", "remote.%s.promisor" % name, "true"], check=True)
                            subprocess.run(["git", "-C", str(self.root), "config", "remote.%s.partialclonefilter" % name, "blob:none"], check=True)
                    (Path(tools) / "git").write_text("#!/bin/sh\ncase \"$*\" in *ls-remote*//public*) exit 0;; *ls-remote*) exit 1;; esac\nexec '%s' \"$@\"\n" % shutil.which("git"))
                    (Path(tools) / "git").chmod(0o755)
                    done = self.write(PATH=tools + os.pathsep + os.environ["PATH"])
                    self.assertEqual(done.returncode, 1 if refused else 0, done.stderr)
                    self.assertIn("anyone can read this repository at its remote « %s »" % refused if refused else "", done.stderr)

    def test_a_folder_as_a_remote_is_read_by_nobody_else(self):
        with tempfile.TemporaryDirectory() as disk:
            bare = Path(disk) / "herbarium.git"
            subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
            for remote in (str(bare), "file://" + str(bare), os.path.relpath(bare, self.root)):
                with self.subTest(remote):
                    self.setUp()
                    subprocess.run(["git", "-C", str(self.root), "remote", "add", "origin", remote], check=True)
                    self.written()

    def test_the_question_asked_of_a_remote_takes_nothing_from_the_repository(self):
        """Its own settings may hold a token, or another address: with them, a private repository would answer as a public one."""
        with tempfile.TemporaryDirectory() as folder:
            there = Path(folder) / "there.git"
            subprocess.run(["git", "init", "-q", "--bare", str(there)], check=True)
            for name, value in (("remote.origin.url", "git@git.example:ostrel/films.git"), ("url.%s.insteadOf" % there.as_uri(), "https://git.example/ostrel/films.git")):
                subprocess.run(["git", "-C", str(self.root), "config", name, value], check=True)
            self.assertEqual(subprocess.run(["git", "-C", str(self.root), "ls-remote", "https://git.example/ostrel/films.git"], capture_output=True).returncode, 0)
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(str(self.root))  # where an agent types it
            self.written()

    def test_a_local_file_that_is_in_git_is_refused(self):
        self.put("CLAUDE.local.md", "mine\n")
        subprocess.run(["git", "-C", str(self.root), "add", "-f", "CLAUDE.local.md"], check=True)
        self.assertIn("is in git", self.write(public=True).stderr)
        self.assertEqual(self.files(), {"CLAUDE.local.md": b"mine\n"})


class TestTheReadyQuery(unittest.TestCase):
    """One copy, in the start text; the others are made from it."""

    CALLS, SHARED = ([json.loads(json.dumps(start.query(repo_map.Workspace("", ident(1), ident(2), "", sql, None, [], others)))) for sql in (True, False)] for others in (False, True))
    IDS = ["--entities", ident(1), "https://app.notion.com/p/" + "7" * 32, "--memory", ident(2), "https://app.notion.com/p/%s?v=%s" % ("8" * 32, "0" * 32), "--tasks", "https://app.notion.com/p/" + "9" * 32]

    @unittest.skipUnless((ROOT / ".git").exists(), "git says which files are of the repository")
    def test_it_stands_in_one_file(self):
        listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=str(ROOT), capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual([name for name in listed if (ROOT / name).is_file() and "[sub-memories: " + "'||" in (ROOT / name).read_text(encoding="utf-8")], ["hooks/start.py"])

    def test_the_one_that_tries_sql(self):
        """The one that the sessions of this workspace send: a longer one where others write too."""
        for others, sent in (((), self.CALLS), (("--others",), self.SHARED)):
            with self.subTest(others):
                self.assertEqual([json.loads(prepare("query", ident(1), "collection://" + ident(2), *others).stdout)["data"]], sent[0])

    def test_the_page_for_agents_without_abrain(self):
        ids = self.IDS + ["--types", "organization, person", "--sentence", "Read this first."]
        calls = lambda page: [json.loads(call)["data"] for call in re.findall(r"```json\n(\{\"data\".*?)\n```", page, re.DOTALL)]  # noqa: E731
        as_told = lambda given: json.loads(json.dumps(given[0] + given[1]).replace(start.PAGE, "PAGE_ID"))  # noqa: E731
        own = ["--own", "Moulin Bleu Studio", ident(4)]
        page, alone = prepare("guide", *ids, "--others", *own).stdout, prepare("guide", *ids, *own).stdout  # a person may run a company alone
        self.assertNotIn("{{", page + alone)
        self.assertEqual((calls(page), calls(alone)), (as_told(self.SHARED), as_told(self.CALLS)))
        self.assertEqual([text.count("Our own organization") for text in (page, alone, prepare("guide", *ids).stdout)], [1, 1, 0])
        self.assertEqual([re.search(r"Others write here: (\w+)\.", text).group(1) for text in (page, alone)], ["yes", "no"])
        self.assertNotRegex(alone, "Created by|nother person|notion-get-self")
        for mark, said in (("' by user '", "« by user"), ("'Access' k", "« Access »"), ("(closed: ", "(closed: ")):  # what the query of each prints is explained there, and nowhere else
            for name, text in (("others write", page), ("alone", alone)):
                with self.subTest(said, workspace=name):
                    self.assertEqual(said in re.sub(r"(?s)```.*?```", "", text), mark in calls(text)[0]["query"])
        self.assertIn("not a Notion id", prepare("guide", *(["--entities", "none", "8" * 32] + ids[3:])).stderr)

    def test_the_guide_page_names_what_it_speaks_of_with_links(self):
        """For a person to click and an agent to follow; an id stands in the calls alone."""
        page = prepare("guide", *self.IDS, "--types", "person", "--sentence", "Read.", "--own", "Moulin Bleu Studio", "https://app.notion.com/p/" + "4" * 32).stdout
        for name, digit in (("Entities", 7), ("Memory", 8), ("Tasks", 9), ("Moulin Bleu Studio", 4)):
            self.assertIn("[%s](https://app.notion.com/p/%s)" % (name, str(digit) * 32), page)
        prose = re.sub(r"(?s)```.*?```|`\"data_source_id\": \"[^\"]*\"`|\]\(.*?\)", "", page)
        self.assertEqual(repo_map.notion_ids(prose), [])
        for wrong in ("no address", "collection://" + ident(1)):
            done = prepare("guide", "--entities", ident(1), wrong, *(self.IDS[3:] + ["--types", "person", "--sentence", "Read."]))
            self.assertEqual((done.returncode, done.stdout), (1, ""))
            self.assertIn("is not the address", done.stderr)

    def test_the_version_is_that_of_the_page(self):
        """What init compares with the page there is, before it makes one."""
        said = prepare("version").stdout.strip()
        self.assertIn("Guide version %s. Others" % said, prepare("guide", *self.IDS, "--types", "person", "--sentence", "Read.").stdout)

    def test_the_guide_page_lists_the_repositories_whatever_the_types_given(self):
        """A workspace prepared before that type had it added later: the page went on without it."""
        ids = self.IDS + ["--sentence", "Read this first."]
        for given, listed in (("organization, person, mission", "(organization, person, mission, repository)"), ("organization, repository, deal", "(organization, repository, deal)")):
            self.assertIn(listed, prepare("guide", *ids, "--types", given).stdout)

    def test_the_guide_page_says_where_it_begins_and_ends(self):
        """An update writes again what is between the two lines, and leaves what people wrote around them."""
        lines = prepare("guide", *self.IDS, "--types", "organization", "--sentence", "Read this first.").stdout.strip().split("\n")
        self.assertRegex(lines[0], r"^\*Read this first\. .*Guide version \d+\.\d+\.\d+-[0-9a-f]{6}.*\*$")
        self.assertRegex(lines[-1], r"^\*End of abrain's guide.*\*$")
        self.assertEqual(sum("Guide version" in line for line in lines), 1)
        told = (ROOT / "pages/README.md").read_text(encoding="utf-8")
        self.assertIn(lines[-1].strip("*").split(":")[0], told)
        self.assertNotIn("A person's own edits to it are replaced", told)

    def test_the_guide_page_says_when_its_text_has_changed(self):
        """The same words filled otherwise are the same guide; other words are another, though the plugin keeps its number."""
        def version(*more, of=ROOT):
            words = self.IDS + [part for pair in dict({"--types": "person", "--sentence": "Read this."}, **dict(more)).items() for part in pair]
            done = subprocess.run([sys.executable, "-I", "-B", str(of / "skills/init/scripts/prepare.py"), "guide"] + words, capture_output=True, text=True)
            return re.search(r"Guide version (\S+)\.", done.stdout).group(1)
        self.assertEqual(version(), version(("--types", "organization, person"), ("--sentence", "À lire d'abord.")))
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "plugin"
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", "tests", "docs"))
            self.assertEqual(version(of=copy), version())
            for name, old, new in (("pages/index.md", "Stop when", "End when"), ("hooks/start.py", "'parent memory'", "'above'"), ("skills/init/scripts/prepare.py", "ways of working", "habits")):
                with self.subTest(name):
                    text = (copy / name).read_text(encoding="utf-8")
                    (copy / name).write_text(text.replace(old, new), encoding="utf-8")
                    self.assertNotEqual(text, text.replace(old, new))
                    self.assertNotEqual(version(of=copy), version())
                    (copy / name).write_text(text, encoding="utf-8")


class TestTheTexts(unittest.TestCase):
    def test_the_fields_looked_for_are_those_the_calls_make(self):
        made, looked = {}, {}
        for call in re.findall(r"(?s)```json\n(.*?)```", (ROOT / "skills/init/references/notion-calls.md").read_text(encoding="utf-8")):
            call = json.loads(call)
            ddl = call.get("schema") or call.get("statements") or ""
            base = made.setdefault(re.sub(r"collection|\W", "", call.get("title") or call.get("data_source_id") or "").upper(), set())
            base.update(name for names in re.findall(r"(?:CREATE TABLE \(|ADD COLUMN |, )\"([^\"]+)\" [A-Z]|DUAL '([^']+)'", ddl) for name in names if name)
        for line in re.findall(r"(?m)^\{\"data\".*$", (ROOT / "skills/init/references/workspace.md").read_text(encoding="utf-8")):
            asked = json.loads(line)["data"]
            looked[re.search(r"<(\w+)>", asked["data_source_url"]).group(1)] = set(asked["filter_properties"])
        self.assertEqual({base: len(names) for base, names in looked.items()}, {"ENTITIES": 24, "MEMORY": 12, "TASKS": 4})
        self.assertEqual({base: names - looked[base] for base, names in made.items() if names}, {"ENTITIES": {"Access"}, "MEMORY": set(), "TASKS": set()})
        self.assertEqual({base: asked - made[base] for base, asked in looked.items()}, {"ENTITIES": set(), "MEMORY": set(), "TASKS": set()})
        others = (ROOT / "skills/init/references/notion-calls.md").read_text(encoding="utf-8").split("## 2. Where others write too")[1].split("\n## ")[0]
        for said in ("on Entities, Memory and Tasks", "Created by", "Access"):  # one call, sent on each
            self.assertIn(said, others)

    def test_the_query_of_the_dreaming_asks_for_fields_that_exist(self):
        checked, asked = ({call["data_source_url"]: call for call in (json.loads(line)["data"] for line in re.findall(r"(?m)^\{\"data\".*$", (ROOT / "skills" / name).read_text(encoding="utf-8")))}
                          for name in ("init/references/workspace.md", "dreaming/references/tidy.md"))
        self.assertEqual(list(asked), ["collection://<ENTITIES>", "collection://<MEMORY>"])
        for base, call in asked.items():
            filtered = [one["property"] for one in call["filter"]["filters"]]
            self.assertEqual(filtered, ["Modified by", "Modified"])  # this person's pages alone, since the last run
            self.assertLessEqual(set(call["filter_properties"] + filtered), set(checked[base]["filter_properties"]))

    def test_the_queries_of_the_skills_run(self):
        """Those an agent copies, on a base with the fields that the calls of « init » make: a card said in other words, a card's memories, all that names a person, what a person wrote."""
        base, seen = sqlite3.connect(":memory:"), []
        self.addCleanup(base.close)
        rows = {"Entities": ("Dorvane", "Le comptable en ligne, à Évry.", "organization", None), "Memory": ("Terms", None, None, '["user://%s"]' % ident("b")), "Tasks": ("Film the pour", None, None, None)}
        for path in sorted((ROOT / "skills").rglob("*.md")):
            for line in re.findall(r"(?m)^\{\"data\": \{\"mode\": \"sql\".*$", path.read_text(encoding="utf-8")):
                call = json.loads(line)["data"]
                named, = re.findall(r"FROM \[collection://<(\w+)>\]", call["query"])
                self.assertEqual(call["data_source_urls"], ["collection://<%s>" % named])
                name = "Memory" if named == "base" else named
                base.execute('DROP TABLE IF EXISTS "collection://<%s>"' % named)
                base.execute('CREATE TABLE "collection://<%s>" (url, Name, Description, Type, Access, Entity, "Created by", Status, "date:Due:start")' % named)
                base.execute('INSERT INTO "collection://<%s>" VALUES (?,?,?,?,?,?,?,?,?)' % named, ("https://app.notion.com/p/" + "7" * 32,) + rows[name] + ('["https://app.notion.com/p/%s"]' % ("5" * 32), "notion_user-" + ident("b"), "to do", "2027-01-18"))
                for param in call.get("params") and ("5" * 32, ident("b")) or ("",):
                    seen.append((path.parent.parent.name if path.parent.name == "references" else path.parent.name, base.execute(call["query"], (param,) if call.get("params") else ()).fetchone()))
        found = [(skill, count, pages) for skill, (count, pages) in seen if count]
        self.assertEqual([(skill, count) for skill, count, _pages in found], [("access", 1), ("access", 1), ("access", 1), ("memory", 1), ("memory", 1)])
        self.assertEqual([pages for _skill, _count, pages in found[-2:]], ["organization | Dorvane | Le comptable en ligne, à Évry. | " + "7" * 32, "2027-01-18 | Film the pour | to do | " + "5" * 32])
        self.assertTrue(all("7" * 32 in pages for _skill, _count, pages in found[:-1]))

    def test_every_type_is_offered_and_has_its_view(self):
        calls, offered, entity = ((ROOT / "skills" / name).read_text(encoding="utf-8") for name in ("init/references/notion-calls.md", "init/references/workspace.md", "memory/references/entity.md"))
        kinds = [set(re.findall(r"'(\w+)':", options)) for options in re.findall(r'\\?"Type\\?" SELECT\(([^)…]*)\)', calls)]
        self.assertEqual([len(types) for types in kinds], [5, 9])  # a company's, a person's
        self.assertEqual([set(re.findall(r"\w+", said)) for said in re.search(r"a company's \((.+?)\) or a person's \((.+?)\)", offered).groups()], kinds)
        views = re.search(r"(?s)### 1\.6.*?(?=\n## )", calls).group(0).replace("\\", "")
        shown = [re.findall(r"`(\w+)`", row.split("|")[2]) for row in views.splitlines() if row.startswith("| ")]
        self.assertEqual({one for types in shown for one in types}, kinds[0] | kinds[1])
        for field in re.findall(r'\\"(\w+\.\w+)\\" [A-Z]', calls.split("### 1.2")[0]):
            with self.subTest(field):
                self.assertIn('"%s"' % field, views)
                self.assertRegex(entity, r"[\":]%s[\":]" % re.escape(field))

    def test_every_file_and_heading_named_exists_and_every_call_is_json(self):
        texts = [path for folder in ("skills", "docs") for path in (ROOT / folder).rglob("*.md")] + [ROOT / "pages/README.md"] + list(ROOT.glob("*.md"))
        self.assertGreater(len(texts), 12)
        prose = lambda path: re.sub(r"(?s)```.*?```", "", path.read_text(encoding="utf-8"))  # noqa: E731
        for path in texts:
            text = path.read_text(encoding="utf-8")
            for link, title in re.findall(r"\]\((?!https?:)([^)#]*)#?([^)]*)\)", prose(path)):
                with self.subTest(path.name, link=link, title=title):
                    self.assertTrue((path.parent / link).exists() or link == "address")
                    if title:  # a heading, as GitHub makes its address
                        titles = re.findall(r"(?m)^#+ (.+)$", prose(path.parent / link if link else path))
                        self.assertIn(title, [re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-") for heading in titles])
            for calls in re.findall(r"(?s)```json\n(.*?)```", text):
                with self.subTest(path.name, call=calls[:60]):
                    try:
                        json.loads(calls)
                    except ValueError:  # one call on each line
                        [json.loads(call) for call in calls.splitlines()]


if __name__ == "__main__":
    unittest.main()
