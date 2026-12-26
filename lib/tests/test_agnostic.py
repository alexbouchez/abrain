"""The plugin knows a structure, never a workspace, and reaches Notion as the signed-in person only. Structural checks:
they look for shapes (an id, an address, a home path, a token), never for names, since a list of names to look for would
put those names in the plugin.

The build from an empty workspace with one binding and one pack is replayed in
``test_build_replay.py`` (``TestCompanyBuildReplay``): the company pack alone, no second workspace.
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib"))
SHIPPED = [p for p in ROOT.rglob("*") if p.is_file() and p.suffix in {".md", ".json", ".jsonl", ".yaml", ".py"}
           and ".git" not in p.parts and "__pycache__" not in p.parts and "tests" not in p.parts
           and not (p.parts[len(ROOT.parts)] == "evals" and "results" in p.parts)]
UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
HEX32 = re.compile(r"\b[0-9a-f]{32}\b")
# A workspace's own address: its slug on notion.so, or its public site. The bare form the tools
# return ("https://app.notion.com/p/<32 hex>") names no workspace; an id in it is caught above. notion.so/icons/ is Notion's own.
NOTION_ADDRESS = re.compile(r"notion\.so/(?!icons/)[A-Za-z0-9][A-Za-z0-9-]*[/-]|[A-Za-z0-9-]+\.notion\.site")
FIXED_SERVER = re.compile(r"mcp__(?!\[connection\]|<|\.|%s|plugin_)[A-Za-z0-9-]+__notion-")
PLACEHOLDER = re.compile(r"<uuid>|<hex32>|<32 hex>|<8 hex>")


def frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    block = text[4:text.index("\n---", 4)]
    out = {}
    for line in block.splitlines():
        if ":" in line and not line.startswith((" ", "#")):
            key, value = line.split(":", 1)
            out[key.strip()] = value.strip().strip('"')
    return out


# Shapes that belong to one machine, one person or one private record, wherever they are written.
HOME_PATH = re.compile(r"(?<![\w.])(?:/Users|/home)/(?!x/|runner/)[A-Za-z0-9._-]+|[A-Z]:\\\\?Users\\|\bMy Drive\b")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Reserved for examples (RFC 2606), a Git remote's own user, a no-reply address, a file import (@AGENTS.md), a chat id's domain.
EMAIL_ALLOWED = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|[\w-]+\.example|s\.whatsapp\.net)$|^(?:git|user)@github\.com$|^noreply@|\.md$")
TOKEN = re.compile(r"\b(?:ntn_|secret_|gh[pousr]_|github_pat_|glpat-|sk-(?:ant-|proj-)?|xox[abprs]-|AIza)[A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b"
                   r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")
# A citation of a record a reader cannot open: a decision log, a numbered ruling or ticket, a dated word of someone.
INTERNAL = re.compile(r"(?i)\bdecision-log\b|(?<![\w/])\.backlog\b|\brulings? \d|\btickets? \d|\bworkspace-\d{2,}\b|\bscenario runs?\b"
                      r"|\bthe owner,? (?:on )?\d{1,2}[-/]\d{1,2}")
TEXT = {".md", ".json", ".jsonl", ".yaml", ".yml", ".py", ".toml", ".svg", ".txt", ""}


def whole_tree():
    """Every text file of the repository, tests, docs and project files included; what is ignored or generated is left out."""
    for path in sorted(ROOT.rglob("*")):
        parts = path.relative_to(ROOT).parts
        if path.is_file() and path.suffix in TEXT and path.name != ".DS_Store" and not {".git", "__pycache__", ".pytest_cache", ".venv"} & set(parts) \
                and parts[:2] != ("evals", "results"):
            yield path


class TestNothingPrivateInTheTree(unittest.TestCase):
    """No machine, person, workspace or private record shows in any file. What names a real client or colleague has no shape to look
    for: CONTRIBUTING.md asks every change for invented names instead."""

    SHAPES = {"a home path": HOME_PATH, "a token": TOKEN, "a private record": INTERNAL, "a workspace's address": NOTION_ADDRESS}
    # The files that hold a shape on purpose, each with the shapes it may hold.
    HOLDS = {"lib/tests/test_agnostic.py": set(SHAPES),                  # the patterns above and the samples below
             "lib/tests/test_checks.py": {"a token", "a workspace's address"}}  # what the guard refuses, invented

    def test_no_file_holds_a_private_shape(self):
        files = list(whole_tree())
        self.assertGreater(len(files), 60)
        for name in ("README.md", "docs/install.md", "CHANGELOG.md", "lib/tests/test_hooks.py", ".claude-plugin/plugin.json"):
            self.assertIn(ROOT / name, files)
        for path in files:
            name = path.relative_to(ROOT).as_posix()
            text = PLACEHOLDER.sub("", path.read_text(encoding="utf-8"))
            for shape, pattern in self.SHAPES.items():
                if shape not in self.HOLDS.get(name, ()):
                    with self.subTest(path=name, shape=shape):
                        self.assertIsNone(pattern.search(text))
            with self.subTest(path=name, shape="an e-mail address"):
                self.assertEqual([m for m in EMAIL.findall(text) if not EMAIL_ALLOWED.search(m)], [])

    def test_no_id_outside_the_tests(self):
        """The tests make ids up; every other file holds none, the docs and the project files included."""
        for path in whole_tree():
            if "tests" not in path.parts:
                text = PLACEHOLDER.sub("", path.read_text(encoding="utf-8"))
                with self.subTest(path=path.relative_to(ROOT).as_posix()):
                    self.assertIsNone(UUID.search(text))
                    self.assertIsNone(HEX32.search(text))

    def test_the_shapes_are_seen(self):
        for pattern, seen, left in ((HOME_PATH, ("/Users/someone/work", "/home/someone", "in My Drive"), ("~/work", "/Users/x/My Bindings", "the /Users folder")),
                                    (TOKEN, ("ntn_" + "a1" * 12, "ghp_" + "a1" * 18, "sk-ant-" + "a1" * 12), ("secret_name", "sk-ant", "task-force")),
                                    (INTERNAL, ("see decision-log/12", "ruling 12", "Ticket 3", "workspace-42", "the owner, 16-12-2026"),
                                     ("the ruling", "a ticket", "one workspace", "the owner decides"))):
            for text in seen:
                with self.subTest(text):
                    self.assertIsNotNone(pattern.search(text))
            for text in left:
                with self.subTest(text):
                    self.assertIsNone(pattern.search(text))
        self.assertEqual([m for m in EMAIL.findall("a@example.com, b@mail.example.org, git@github.com, c%scompany.fr" % "@") if not EMAIL_ALLOWED.search(m)],
                         ["c%scompany.fr" % "@"])


class TestNoWorkspaceInThePlugin(unittest.TestCase):
    def test_no_id_and_no_notion_address(self):
        self.assertGreater(len(SHIPPED), 30)
        for path in SHIPPED:
            text = PLACEHOLDER.sub("", path.read_text(encoding="utf-8"))
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertIsNone(UUID.search(text))
                self.assertIsNone(HEX32.search(text))
                self.assertIsNone(NOTION_ADDRESS.search(text))

    def test_no_connection_is_named(self):
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        options = manifest.get("userConfig") or {}
        self.assertEqual(sorted(options), ["binding_path"])
        self.assertFalse([k for k in options if "connection" in k])
        for folder in ("skills", "agents", "reference", "hooks"):
            for path in (ROOT / folder).rglob("*"):
                if path.is_file() and path.suffix in {".md", ".json", ".py"}:
                    with self.subTest(str(path.relative_to(ROOT))):
                        self.assertIsNone(FIXED_SERVER.search(path.read_text(encoding="utf-8")))

    def test_the_plugin_ships_one_notion_client_the_search_server(self):
        """Reads and writes go through the
        person's own connector; the plugin ships one server, the search server, which reaches
        Notion's hosted MCP server only, as the signed-in person, and loads upfront. No REST call,
        no token in the plugin's settings, and the hooks and lib reach no network."""
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertNotIn("mcpServers", manifest)
        servers = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        self.assertEqual(sorted(servers), ["notion"])
        entry = servers["notion"]
        self.assertTrue(entry.get("alwaysLoad"))
        self.assertEqual((entry["command"], entry["args"][-1]), ("python3", "${CLAUDE_PLUGIN_ROOT}/servers/notion_search.py"))
        self.assertEqual(manifest["network"]["hosts"], ["mcp.notion.com"])
        self.assertFalse([o for o in (manifest.get("userConfig") or {}).values() if o.get("sensitive")])
        for path in list((ROOT / "lib").glob("*.py")) + list((ROOT / "hooks").glob("*.py")) + list((ROOT / "servers").glob("*.py")):
            with self.subTest(path.name):
                self.assertNotIn("api.notion.com", path.read_text(encoding="utf-8"))
                if path.parent.name != "servers":
                    self.assertNotIn("urllib.request", path.read_text(encoding="utf-8"))

    def test_hooks_match_any_server_by_the_tool_suffix(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        notion = [g["matcher"] for groups in hooks.values() for g in groups if "notion-" in g.get("matcher", "")]
        self.assertTrue(notion)
        for matcher in notion:
            self.assertTrue(matcher.startswith("^mcp__.+__notion-"), matcher)
            for server in ("Notion", "notion-anything", "claude_ai_Notion", "a-client-s-name"):
                self.assertTrue(any(re.search(matcher, "mcp__%s__notion-%s" % (server, tool)) for tool in ("create-pages", "fetch", "update-page", "search")), (matcher, server))


class TestWhatLoadsInEverySession(unittest.TestCase):
    """What every session carries is counted. Four skills are listed (ingest, remember, agent-wiki, the chief-of-staff's wiki in
    Notion, and digest, which a scheduled task starts: a skill Claude may not load is passed to it as plain text,
    https://code.claude.com/docs/en/scheduled-tasks) and no agent; the commands are typed by a person and cost no context."""

    def setUp(self):
        self.skills = {p.parent.name: frontmatter(p) for p in sorted((ROOT / "skills").glob("*/SKILL.md"))}
        self.agents = {p.stem: frontmatter(p) for p in sorted((ROOT / "agents").glob("*.md"))}  # none: see test_the_plugin_ships_no_agent

    def test_the_listed_skills_and_the_commands(self):
        listed = sorted(n for n, f in self.skills.items() if f.get("disable-model-invocation") != "true")
        self.assertEqual(listed, ["agent-wiki", "digest", "ingest", "remember"])
        commands = sorted(n for n, f in self.skills.items() if f.get("disable-model-invocation") == "true")
        self.assertEqual(commands, ["add-entity-type", "build-workspace", "connect", "doctor", "module", "open", "setup"])
        for name, fields in self.skills.items():
            with self.subTest(name):
                self.assertTrue(fields.get("description"))
                self.assertLess(len(fields["description"]), 1536)  # the listing's cap for one entry

    def test_the_plugin_ships_no_agent(self):
        """Retrieval is Notion's own search, made by the session itself, so no subagent does it. A plugin's subagents come from its ``agents/`` folder (the manifest sets no
        ``agents`` key), so none is shipped while the folder holds no file
        (https://code.claude.com/docs/en/plugins/components#agents)."""
        self.assertEqual(self.agents, {})
        self.assertFalse((ROOT / "agents").exists())
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertNotIn("agents", manifest)

    def test_no_pack_fixes_a_unique_id_prefix(self):
        """Notion allows a unique-id prefix once per workspace, so a
        pack that fixes one cannot be built where it is taken (a second structure, a scratch
        build). The ID is made with no prefix, and no skill reads one."""
        import checks
        import workspace
        for name, pack in checks.load_packs().items():
            resolved = checks.resolve_pack(pack, [m for m, spec in pack["modules"].items() if spec.get("offered", True) is not False])
            for db in resolved["databases"].values():
                for spec in db["properties"].values():
                    if spec["type"] == "unique_id":
                        self.assertFalse(spec.get("prefix"), "%s.%s.%s" % (name, db["name"], spec["name"]))
                self.assertNotIn("PREFIX", workspace.create_statement(db, ["any-connection"]), db["name"])
        for path in list((ROOT / "skills").rglob("*.md")) + list((ROOT / "agents").glob("*.md")) + list((ROOT / "reference").glob("*.md")):
            self.assertIsNone(re.search(r"\b(TASK|CNT)-\d", path.read_text(encoding="utf-8")), path.name)

    def test_the_listing_is_under_its_budget(self):
        listed = [f["description"] for n, f in self.skills.items() if f.get("disable-model-invocation") != "true"]
        self.assertLess(sum(len(d) for d in listed), 2000)

    def test_the_memory_query_is_the_value_of_data(self):
        """Given as the whole arguments ({"data": {...}}), the query was often sent with one closing brace too many by a small
        model. It is given as the value of ``data`` alone and parses as written once the placeholders are filled, in the
        reference the write skills read."""
        for path in (ROOT / "reference" / "writes.md",):
            found = re.findall(r"```json\n(.*?)\n\s*```", path.read_text(encoding="utf-8"), re.S)
            found = [b for b in found if '"relation_contains"' in b and "the Timeline / Evidence id" in b]
            self.assertEqual(len(found), 1, path.name)
            query = json.loads(re.sub(r"\[[^\]\"]*\]", "x", found[0]))
            self.assertNotIn("data", query, path.name)                       # no wrapper of its own
            self.assertEqual(query["mode"], "rows")
            self.assertEqual(query["filter"]["filters"][0]["operator"], "relation_contains")   # the entity, with no Status filter: a timeline is history
            self.assertNotIn("Active", found[0])
            self.assertEqual(query["limit"], 100)

    def test_no_text_counts_the_braces_of_a_call(self):
        """A sentence that counts the closing braces of a query makes the extra brace more frequent, so none is written.
        No hook can repair the call, since Claude Code rejects input that does not parse before any hook runs
        (https://code.claude.com/docs/en/hooks#posttoolusefailure)."""
        for path in [ROOT / "reference" / "writes.md"] + list((ROOT / "skills").rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertNotIn('100}}`', text)
                self.assertNotIn("one brace", text)

    def test_every_required_record_property_is_named_where_ingest_points(self):
        """The guard refuses a row that lacks a property its pack requires, so a session that was never told of one loses a
        call on it. Every property a pack requires of a record and that an agent fills is named in reference/writes.md, which
        ingest reads before its first write."""
        import checks
        writes = (ROOT / "reference" / "writes.md").read_text(encoding="utf-8")
        for name, pack in checks.load_packs().items():
            for prop in pack.get("record_properties") or []:
                if prop.get("required") and "agent" in (prop.get("filled_by") or []):
                    with self.subTest("%s.%s" % (name, prop["name"])):
                        self.assertIn(prop["name"], writes)
        every = writes[writes.index("## Every write"):writes.index("## Reading an entity's timeline")]
        self.assertIn("**Every record row**", every)
        for words in ("Author", "Written by `Agent`", "whether the repository's agent is registered or not", "`Written by: Agent`", "`Person` is a person's own mark",
                      "A session never writes it"):
            self.assertIn(words, every)
        self.assertNotIn("else `Person`", writes)
        self.assertIn('"Source URL", "Written by"]', writes)  # the timeline query returns the mark
        self.assertIn("its wiki's property, never a line of its text", writes)
        knowledge = (ROOT / "reference" / "knowledge.md").read_text(encoding="utf-8")
        for words in ("## Who wrote it", 'filter_properties` `["Written by", "Status"]`', "SQL is refused on a wiki", "the property set to `Agent` first", "3.0.11 (company) or 3.0.12 (personal)", "before 3.0.12 (company) or 3.0.13 (personal)"):
            self.assertIn(words, knowledge)
        ingest = (ROOT / "skills" / "ingest" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Read `${CLAUDE_PLUGIN_ROOT}/reference/writes.md` before the first write of the session, for Access, Sensitive, Author, Written by and Agent", ingest)
        meetings = (ROOT / "reference" / "meetings.md").read_text(encoding="utf-8")
        self.assertIn("Author and Written by as `writes.md` says", meetings)

    def test_a_persons_own_page_gets_proposals(self):
        """What the guard cannot do is said where a session reads it: who asked, who accepts, a plan without suggestions, and the
        reply that tells the person where a suggestion waits."""
        read = lambda *path: " ".join(ROOT.joinpath(*path).read_text(encoding="utf-8").split())  # noqa: E731
        writes = read("reference", "writes.md")
        self.assertIn("a change is proposed (`notion-create-suggested-edit`), never made. Read `person-pages.md`", writes)
        self.assertIn("A wiki page that is not marked is edited in the sentence concerned, never replaced whole", writes)
        proposals = read("reference", "person-pages.md")
        for words in ("One `notion-create-suggested-edit` per change", "Also when the person asks for the change in the conversation",
                      "A session never accepts a suggestion, also when told to", "`suggested_edit_conflict`", "Business or Enterprise plan: one `notion-create-comment`",
                      "gives the page's link: that is where the person accepts it"):
            self.assertIn(words, proposals)
        self.assertIn("that change is proposed as a suggested edit, never made", read("reference", "knowledge.md"))
        self.assertIn("on a wiki page, a change is proposed (`person-pages.md`)", read("reference", "lookup.md"))
        ingest = read("skills", "ingest", "SKILL.md")
        for words in ("A page marked `Written by: Person` takes a suggested edit (`person-pages.md`)", "it is proposed at once", "each suggestion made,"):
            self.assertIn(words, ingest)

    def test_a_meetings_row_is_linked_to_every_entity_present(self):
        """A meeting's row is linked to every entity present, the project, its client and the people, not only to the one it
        changed; reference/meetings.md says it once, where the row is made."""
        meetings = (ROOT / "reference" / "meetings.md").read_text(encoding="utf-8")
        self.assertIn("Link every entity present: each project, client and person it concerned or that took part, "
                      "not only the one whose state it changed.", meetings)
        self.assertNotIn("Link the subjects it was about.", meetings)
        self.assertEqual(meetings.count("Link every entity present"), 1)

    def test_entity_not_subject_in_every_text_read(self):
        """One notion, its word « entity », its page the « entity page »: the skills, the references, the packs and the code an agent
        reads say so. The check ids keep an older word, since logs and tests name them."""
        allowed = {
            "subject-page-rewrite": "a check id",
            "history-on-subject-page": "a check id",
        }
        read = {"skills", "reference", "packs", "lib", "hooks", "servers", "evals"}
        shipped = [p for p in SHIPPED if p.relative_to(ROOT).parts[0] in read]
        self.assertTrue(any(p.name == "SKILL.md" for p in shipped))
        for path in shipped:
            text = path.read_text(encoding="utf-8")
            for token in allowed:
                text = text.replace(token, "")
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertNotRegex(text, r"(?i)\bsubjects?\b")

    def test_the_templated_text_is_english_in_one_form(self):
        """Every heading, title, label and templated line the plugin generates, parses or teaches is English, with no French alias:
        the French strings of the packs before 2.3.0 appear in no shipped file. A README paragraph on pages made then, if there is
        one, may name them, to say the guard no longer reads them."""
        former = ("État actuel", "Etat actuel", "Autour", "Historique", " · source : ", " · par : ", "source : [", "par : [",
                  "création :", "creation :", "par : Import", "Réunions", "Tâches", "Interlocuteurs", "Sous-projets",
                  "Sous-dossiers", "Projets", "Page d'un", "Conversation Claude", "correction :", "Où en est",
                  "La documentation de ce sujet", "Les réunions", "Les pages d'historique", "ce qui change")
        files = [ROOT / "README.md", ROOT / ".claude-plugin" / "plugin.json"]
        for pattern in ("packs/*.yaml", "lib/*.py", "hooks/*.py", "servers/*.py", "skills/*/SKILL.md", "reference/*.md",
                        "evals/*.py", "evals/*.md", "evals/*.json", "evals/*.jsonl", "evals/briefs/*.md"):
            files += sorted(ROOT.glob(pattern))
        readme_note = "**From the 2.2.0 packs.**"
        for path in files:
            text = path.read_text(encoding="utf-8")
            if path == ROOT / "README.md" and readme_note in text:
                start = text.index(readme_note)
                text = text[:start] + text[text.index("\n\n", start):]
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertEqual([old for old in former if old in text], [])

    def test_every_file_a_skill_points_at_exists(self):
        for path in list((ROOT / "skills").rglob("*.md")) + list((ROOT / "agents").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            for found in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([A-Za-z0-9_./-]+\.md)", text):
                with self.subTest("%s -> %s" % (path.name, found)):
                    self.assertTrue((ROOT / found).is_file())
            for found in re.findall(r"\$\{CLAUDE_SKILL_DIR\}/([A-Za-z0-9_./-]+\.md)", text):
                with self.subTest("%s -> %s" % (path.name, found)):
                    self.assertTrue((path.parent / found).is_file())


class TestTheIngestSkill(unittest.TestCase):
    """The write skill is GBrain's ingest, in the Brain manual's « where to file what » order: a Timeline / Evidence row with its detail and source first, then the decision, fact or take,
    then the compiled truth under 2,048 bytes, the wiki page only when knowledge changes, linking rather than restating.
    Its shape: short numbered steps, each with a checkable end; the rules that hold at every step,
    each with its reason; each row's fields in reference/ingest-rows.md behind one pointer; the step order out of the description."""

    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "skills" / "ingest" / "SKILL.md").read_text(encoding="utf-8")
        cls.rows = (ROOT / "reference" / "ingest-rows.md").read_text(encoding="utf-8")
        cls.text = cls.skill + "\n" + cls.rows  # what the skill says, its rows reference included
        cls.flat = " ".join(cls.text.split())
        cls.steps = re.split(r"\n(?=\d+\. \*\*)", cls.skill.split("## Steps", 1)[1].split("## Retiring", 1)[0])[1:]
        cls.rules = re.split(r"\n(?=\d+\. \*\*)", cls.skill.split("## Rules", 1)[1].split("## Steps", 1)[0])[1:]

    def test_the_name_and_the_description(self):
        self.assertTrue(self.skill.startswith("---\nname: ingest\n"))
        description = re.search(r'description: "(.*?)"\n', self.skill).group(1)
        self.assertLess(len(description), 1024)  # GBrain's budget for a description, under Claude Code's 1,536 (https://code.claude.com/docs/en/skills#frontmatter-reference)
        self.assertTrue(description.startswith("Ingest work into the Notion brain on your own (GBrain's ingest): each time a durable fact changes an entity's state"))
        self.assertIn("unasked and without asking whether to record it", description)
        self.assertIn("A wiki page found out of date while answering is named in the answer, with both links", description)
        for body in ("One act per entity page", "2,048", "then the decision"):  # the step order loads with the body, not every session
            self.assertNotIn(body, description)
        self.assertNotIn("publish", self.text.lower().replace("published", ""))

    def test_the_order_of_the_steps(self):
        order = ["1. **Find the entity page**", "2. **Find or write the source**", "3. **Append the Timeline / Evidence row**",
                 "4. **A decision**", "5. **A value that can change, or a belief**", "6. **Rewrite the compiled truth**",
                 "7. **Tick Compiled?**", "8. **A wiki page**", "9. **A lesson or guardrail other agents need**", "10. **The other rows the work needs**"]
        at = [self.skill.index(step) for step in order]
        self.assertEqual(at, sorted(at))
        self.assertEqual(len(self.steps), len(order))

    def test_what_light_models_left_out_is_said_where_the_row_is_written(self):
        rows = " ".join((ROOT / "reference" / "ingest-rows.md").read_text(encoding="utf-8").split())
        for words in ("a call the person reports is a Meetings row, not the conversation's", "Only when no meeting, call, mail or file is the source.",
                      "a fact for each value that can change (a price, a date, an owner), also when a decision states it", "Scope and Why, both required (below)",
                      "the entities through their relations (the guard wants one at least, here and on a Meetings row)", "none of the skill's steps is left out",
                      "its `content_updates` a list of one object with `old_str` and `new_str`"):
            self.assertIn(words, rows)

    def test_what_a_write_reads_stays_short(self):
        """Every ingest reads these two files, on the smallest model too: a sentence added here takes another's place."""
        for name, limit in (("writes.md", 9400), ("ingest-rows.md", 7700)):
            self.assertLess(len((ROOT / "reference" / name).read_bytes()), limit, name)
        writes = " ".join((ROOT / "reference" / "writes.md").read_text(encoding="utf-8").split())
        self.assertIn("Without it (a subagent, a host with no hooks), they are in the workspace's binding file", writes)

    def test_the_calls_go_in_rounds(self):
        """What makes a person wait is the number of rounds: the skill sends the calls that need nothing from each other together."""
        # Both sentences: without the first, the same case took a fifth more tokens.
        self.assertIn("The steps are not one call each: the person waits for each round.", self.skill)
        self.assertIn("Take all the entities together, in the six rounds of `ingest-rows.md`", self.skill)
        rounds = self.rows.split("## The six rounds", 1)[1].split("\n## ", 1)[0]
        order = ["1. **Look up**", "2. **Fetch**", "3. **What the timeline rows link**", "4. **The Timeline / Evidence rows**",
                 "5. **What cites them**", "6. **What waits for the fifth**"]
        at = [rounds.index(r) for r in order]
        self.assertEqual(at, sorted(at))
        self.assertIn("The rows of one database go in one `notion-create-pages` call", rounds)

    def test_each_step_is_short_and_has_a_checkable_end(self):
        for step in self.steps:
            with self.subTest(step[:40]):
                self.assertIn("*Done when*", step)
                paragraph = step.split("\n")[0]
                self.assertLess(len(paragraph), 1000, paragraph[:60])  # a long step hides its end

    def test_one_pointer_to_the_rows_reference(self):
        self.assertEqual(self.skill.count("${CLAUDE_PLUGIN_ROOT}/reference/ingest-rows.md"), 1)
        for fields in ("Leave the archive's own Imported type, Imported status and Imported confidence empty", "Title, the decision in one sentence"):
            with self.subTest(fields):
                self.assertNotIn(fields, self.skill)
                self.assertIn(fields, self.rows)

    def test_the_rules_each_with_its_reason(self):
        """What holds at every step is a rule of its own, with its reason, not a clause appended to a step."""
        titles = ["**Only what was said or fetched.**", "**Only what a fetch showed.**", "**A client's contract is the client's state.**",
                  "**A changed value is not left restated.**", "**A standing rule goes to its wiki page.**", "**A wiki page is found by its relation.**",
                  "**Another entity's decision is context.**", "**A lesson, not a remark.**"]
        self.assertEqual(len(self.rules), len(titles))
        for rule, title in zip(self.rules, titles):
            with self.subTest(title):
                self.assertIn(title, rule)
                self.assertTrue(any(word in rule for word in (" so ", "since", ": other", "where the next", "can miss", "proves no")), rule)

    def test_the_timeline_row_holds_the_detail_and_its_source(self):
        """The timeline holds what happened, in detail, dated and sourced; a row reports, never prescribes."""
        for words in ("its detail in its body (who said what, in which conversation or document, what was measured",
                      "It reports and never prescribes", "Evidence meeting or Evidence sources, or Source URL",
                      "Link it to every entity it is about", "Leave the archive's own Imported type, Imported status and Imported confidence empty",
                      "A row is never edited; a wrong one is corrected by a new row, Action Correction, that quotes it and links it"):
            self.assertIn(words, self.flat)

    def test_a_row_holds_only_what_was_said_or_fetched(self):
        """A timeline row is never edited, so what nobody said must not enter it: a correction would leave it in place."""
        self.assertIn("holds only what the person said in this conversation or what a source fetched in this session shows", self.flat)
        self.assertIn("an inference stays in the reply", self.flat)

    def test_a_decision_is_both_a_timeline_row_and_a_register_row(self):
        """A decision gets both rows, and every new decision its Scope."""
        for words in ("Action `Fact`, `Decision`, `Correction` or `Supersedes`", "**A decision** also gets its Decisions row",
                      "whose Evidence is the Timeline row of step 3", "Scope, how far it holds;", "the earlier one then goes Accepted → Superseded",
                      "the words tie the decision to one case or make it hold for every case (forms in `ingest-rows.md`)"):
            self.assertIn(words, self.flat)
        # The forms of the reach and the scales, reference read with the skill (moved there to keep SKILL.md under 16 KB, GBrain's budget).
        rows = " ".join(self.rows.split())
        for words in ("Scope « This question » for one case", "Made to hold for every case (« from now on », « for every client »): the widest Scope",
                      "a hunch below a bet below a take", "lower for a second-hand report"):
            self.assertIn(words, rows)
        self.assertLess(len((ROOT / "skills" / "ingest" / "SKILL.md").read_bytes()), 16200)

    def test_facts_and_takes_with_their_kind_and_the_superseded_pair(self):
        for words in ("Kind, fact for what is known, take for an opinion, bet for a wager on what will happen, hunch for an untested guess",
                      "Holder, who holds a take (not who it is about)",
                      "the new value is a new row whose Supersedes names the old one, written first; the old one then goes Active → Superseded with Valid to",
                      "A claim found wrong goes Active → Retracted"):
            self.assertIn(words, self.flat)

    def test_the_compiled_truth_rewritten_under_the_cap_linking_not_restating(self):
        for words in ("Rewrite the compiled truth** whole, never append to it", "It links rather than restates",
                      "under 2,048 bytes (UTF-8, from its heading to the next heading or block; the guard refuses more)",
                      "what overflows goes to the entity's wiki page", "ending where the text ends, before the first block",
                      "Last reviewed to today where the database has it", "a page in a shared wiki is read by everyone who reads that wiki",
                      "or under « ① Current state » on a page not relabelled yet"):
            self.assertIn(words, self.flat)
        self.assertIn("https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/compiled-truth.md?plain=1#L103-L106",
                      (ROOT / "docs" / "gbrain.md").read_text(encoding="utf-8"))
        # The fields the guard does not require stay in their step (a session may skip the reference): Action, Owner, the compiled truth's place.
        skill = " ".join(self.skill.split())
        for words in ("its Action (Fact, Decision, Correction or Supersedes)", "Owner and Decided by, who took it", "a page with neither gets « ## Compiled truth »"):
            self.assertIn(words, skill)

    def test_the_wiki_only_when_knowledge_changes_and_agent_memory_to_validate(self):
        for words in ("only when lasting knowledge changes and is certain", "cites the facts and decisions for any value that can change rather than restating them",
                      "carries Confidence: Confirmed, Reported or To verify", "it is corrected once the person asks, after reading it whole",
                      "the reworded lesson under a short title, sent Active for the person's yes", "How this agent's own code or repository works goes to its repository, never here"):
            self.assertIn(words, self.flat)

    def test_where_contracts_standing_rules_and_lessons_go(self):
        """A client's contract price or term is its own state; a wiki page restating an old
        value is corrected, proposed to or named; a standing rule goes to its wiki page; no page is said to hold or lack a value without its fetch."""
        for words in ("A price, rate or term of a client's contract (a hosting fee, a day rate, a payment delay) is the client's own state: "
                      "its compiled truth is rewritten as well as the project's",
                      "search the wikis for a page that restates the old value and fetch it, so none goes on stating it unseen: such a page is "
                      "corrected after reading it whole (the sentence alone, as step 8 writes); one marked `Written by: Person` takes a suggested "
                      "edit; one that takes neither is named in the last message with both links",
                      "A standing rule of how we work with a client or on a project is lasting knowledge: it goes to that client's or project's "
                      "wiki page as well as to the compiled truth",
                      "each wiki page still restating an old value",
                      "A page is said to hold or to lack a value only as its fetch shows it, never from a search highlight or a title"):
            self.assertIn(words, self.flat)

    def test_what_the_guard_cannot_see_is_said(self):
        """What the guard cannot see: a client's standing rule goes to the client's page and a project's to the project's, each rule
        at its own level; a reply reports a fetch as it was, and calls no task open without fetching it; one client's reason is no
        condition for another. The guard's two timeline refusals are named where a row is written (step 3, step 5), so that a
        refusal is no surprise."""
        rules = {r.split("**")[1]: " ".join(r.split()) for r in self.rules}
        steps = {s.split("**")[1]: " ".join(s.split()) for s in self.steps}
        for words in ("a client's rule (its language, its billing, its contacts) goes to the client's compiled truth and wiki page and to no project's",
                      "a project's rule (how it runs, what it accepts) goes to the project's compiled truth and to the page below the project's wiki root that covers it"):
            self.assertIn(words, rules["A standing rule goes to its wiki page."])
        for words in ("The reply says what each fetch showed, as it showed it",
                      "a task is called open, done or dropped only after its own fetch or a query of Tasks shows its Status"):
            self.assertIn(words, rules["Only what a fetch showed."])
        self.assertIn("its reason is never offered as the answer or as a condition for this one; when it seems to fit, ask the person whether it holds here",
                      rules["Another entity's decision is context."])  # understand, never just apply
        self.assertIn("One event, one row: the guard refuses a second row citing the same source for the same entity in a session",
                      steps["Append the Timeline / Evidence row"])
        self.assertIn("a doubt or a guess is never a Timeline row (the guard refuses one): it is a hunch, which needs no Timeline row",
                      steps["A value that can change, or a belief"])

    def test_a_decision_is_scoped_with_its_why_and_its_reach_asked(self):
        """A decision is scoped when it is captured and carries its why; when the person
        did not say how far it holds, one short question comes first, and the rest of the work goes on; the description says so,
        since it otherwise says nothing is asked."""
        step = " ".join(next(s for s in self.steps if s.startswith("4. **")).split())
        for words in ("Why, its reason and reach, from the person's words or a fetched source, as `ingest-rows.md` says",
                      "the guard refuses a row without Scope or Why",
                      "ask one short question in the person's language before writing this decision's Timeline and Decisions rows",
                      "« this time, for this entity, or as a rule? »", "The rest of the work goes on.",
                      "*Done when* the row exists with its Scope and Why"):
            self.assertIn(words, step)
        # Who settles it: the person's own word is Accepted, anything found elsewhere waits for one yes.
        for words in ("A decision the person states in this conversation is Accepted, with no question",
                      "One found anywhere else (a meeting, a mail, a file, a page), or an agent's own, enters Proposed, whoever is said to have taken it",
                      "told as waiting, never as decided; what it would replace stays in force", "ask once, at the turn's end, for all"):
            self.assertIn(words, step)
        waits = " ".join((ROOT / "reference" / "waiting-decisions.md").read_text(encoding="utf-8").split())
        import confirm
        for words in confirm.ACCEPT + ("its Title word for word", "its Scope word for word", "the link of its row", "« Accepted by [name] on DD-MM-YYYY. »",
                                       "or with nobody there", "« Waits for your yes:"):
            self.assertIn(words, waits)
        rows_text = " ".join(self.rows.split())
        for words in ("« not this time », « for this delivery », « nothing starts before this quote is signed »",
                      "« cette fois, pour ce client, ou en règle générale ? »", "the widest Scope, which the guard asks the person present to confirm"):
            self.assertIn(words, rows_text)
        self.assertIn("a decision whose reach the person left unsaid is the one thing asked first", self.text.split("\n---", 1)[0])
        rows = " ".join(self.rows.split())
        self.assertIn("Why, a few sentences of rich text: the reason it was taken and the circumstances", rows)
        self.assertIn("An imported decision with no Why is no basis either way.", self.flat)

    def test_retiring_a_page_is_confirmed_by_the_update_and_decided_by_is_filled(self):
        """A hosted fetch of a page under a wiki root shows no properties, so a session would read a successful Status write as
        missing: the update's success is the confirmation. Decided by takes the person's People page."""
        retiring = " ".join(self.text.split("## Retiring a page", 1)[1].split("## The end", 1)[0].split())
        self.assertIn("the update's success confirms it, since a fetch of a page under a wiki root shows no properties", retiring)
        self.assertIn("Decided by, the same person's People page", " ".join(self.rows.split()))
        self.assertLess(len((ROOT / "skills" / "ingest" / "SKILL.md").read_bytes()), 16200)

    def test_a_clients_wiki_page_is_found_by_its_relation(self):
        """A search scoped to a wiki can return nothing for a page that exists; the relation finds it."""
        self.assertIn("whose Organization or Project relation holds its entity page, then fetched, before anyone says there is none", self.flat)
        self.assertIn("one that returns nothing proves no absence", self.flat)
        knowledge = " ".join((ROOT / "reference" / "knowledge.md").read_text(encoding="utf-8").split())
        self.assertIn("a rows query of the wiki's data source filtered on that relation", knowledge)

    def test_a_fact_carries_its_confidence_its_holder_and_a_bets_resolution(self):
        """GBrain's confidence beside its weight, its who taking an organization, a take's resolution."""
        step = next(s for s in self.steps if s.startswith("5. **"))
        for words in ("Confidence, how sure the brain is", "Holder organization when an organization holds it",
                      "A bet that resolves takes Resolved on, the day it resolved, and Outcome (Correct, Incorrect, Partial or Unresolvable)"):
            self.assertIn(words, " ".join(step.split()))
        self.assertIn("Three things are called Confidence", self.rows)

    def test_retiring_and_the_end(self):
        for words in ("its Status property goes to Archived", "the Trash is never used", "says it was not deleted",
                      "in the same message (GBrain's link discipline)", "it never points to an earlier message"):
            self.assertIn(words, self.flat)
        self.assertNotIn("④ line", self.text)

    def test_a_wiki_page_by_the_wikis_the_binding_records(self):
        """ingest writes a wiki page in the wiki's data source the binding records (``wikis``), a nested page under a page of that
        wiki the session fetched; the widest Scope waits for the person's confirmation."""
        for words in ("the note abrain adds as this skill loads give the ids: each database's data source and icon, the wikis' data sources and pages",
                      "Without that note, they are in the binding file", "Scope, how far it holds", "the guard refuses a row without Scope or Why"):
            self.assertIn(words, " ".join(self.skill.split()))
        self.assertIn("The start-up text gives each wiki's data source and the Brain manual's bootstrap page",
                      (ROOT / "reference" / "knowledge.md").read_text(encoding="utf-8"))
        self.assertNotIn("Where a reference still describes the v2 page", self.text)


class TestTheV3KnowledgeReferences(unittest.TestCase):
    """reference/knowledge.md and reference/company-wiki.md: the wikis as GBrain-like knowledge, each page with its Status and
    Confidence, its relations on the roots only, and nothing left of the page tree the packs had before 3.0.0."""

    @classmethod
    def setUpClass(cls):
        cls.texts = {name: (ROOT / "reference" / name).read_text(encoding="utf-8") for name in ("knowledge.md", "company-wiki.md")}
        cls.flat = {name: " ".join(text.split()) for name, text in cls.texts.items()}

    def test_no_v2_tree_is_left(self):
        for name, text in self.texts.items():
            for gone in ("④ line", "Read ② Knowledge", "at the end of ②", "history page", "knowledge tree", "No Notion wiki holds it", "`publish`",
                         "page_id`), or the knowledge page", "before_content", "Memory model v3.** A knowledge page's place is a wiki"):
                with self.subTest(name=name, gone=gone):
                    self.assertNotIn(gone, text)

    def test_the_wikis_and_their_properties(self):
        knowledge = self.flat["knowledge.md"]
        for words in ("Delivery & Clients", "Direction, HR & Legal", "the main wiki", "the Brain manual",
                      "Status: Draft, To validate, Active or Archived", "never Active", "where Status says how finished the page is", "Confidence: Confirmed, Reported or To verify",
                      "Confirmed only for a signed document or the person's own words",
                      "only a root carries Organization, Project or Concept",
                      "created by the wiki's data source (its id is in the start-up text), then given its title and its properties",
                      "the guard cannot see a page's sharing", "## Sources", "compiled truth",
                      "the leftover « ② Knowledge » and « ④ History » headings of an older entity page stay as they are"):
            self.assertIn(words.replace("## Sources", "`Sources`"), knowledge.replace("## Sources", "`Sources`"))

    def test_the_company_wiki_is_the_main_wiki(self):
        wiki = self.flat["company-wiki.md"]
        for words in ("the main wiki", "`pages.wiki`", "Brain manual", "Nothing private", "an excerpt would show its title",
                      "Direction, HR & Legal", "Delivery & Clients", "knowledge.md"):
            self.assertIn(words, wiki)


class TestNoPublishLeft(unittest.TestCase):
    """The write skill was once named ``publish``, GBrain's word for sharing pages as HTML; it is ``ingest``, and no text sends a write
    to the former name."""

    def test_no_text_sends_a_write_to_publish(self):
        for path in [ROOT / "reference" / "writes.md", ROOT / "skills" / "remember" / "SKILL.md", ROOT / "reference" / "access.md"]:
            text = path.read_text(encoding="utf-8").replace("published", "").replace("publishes", "")
            with self.subTest(path.name):
                self.assertNotIn("publish", text)
        self.assertNotIn("④ line", (ROOT / "reference" / "writes.md").read_text(encoding="utf-8"))
        self.assertNotIn("④ line", (ROOT / "reference" / "access.md").read_text(encoding="utf-8"))


class TestReadyForAnyone(unittest.TestCase):
    """Someone who has only this repository can install it and use it: the links between its files lead somewhere, the sign-in line it
    prints reaches a custom binding folder, and the Claude Code version it needs is declared."""

    def test_the_links_between_the_files_lead_somewhere(self):
        """Every relative link of the documents names a file, and every anchor a heading of that file (GitHub's slugs)."""
        def anchors(path):
            text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
            headings = [re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h) for h in re.findall(r"^#+ +(.+?)\s*$", text, re.M)]
            return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in headings} | set(re.findall(r'(?:id|name)="([^"]+)"', text))
        documents = sorted(ROOT.glob("*.md")) + sorted((ROOT / "docs").glob("*.md")) + [ROOT / "evals" / "README.md"]
        for path in documents:
            text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
            for link in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|srcset|href)="([^"]+)"', text):
                if re.match(r"[a-z]+:", link) or link.startswith("../../"):  # a web page, or GitHub's own pages of the repository
                    continue
                name, _, anchor = link.partition("#")
                target = (path.parent / name) if name else path
                with self.subTest("%s -> %s" % (path.relative_to(ROOT), link)):
                    self.assertTrue(target.exists())
                    if anchor and target.suffix == ".md":
                        self.assertIn(anchor, anchors(target))

    def test_the_manifests_name_the_repository_and_one_version(self):
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual((market["name"], [p["name"] for p in market["plugins"]]), ("alexbouchez", [manifest["name"]]))
        self.assertNotIn("version", market["plugins"][0])  # one place holds the version: the plugin's manifest
        self.assertEqual((manifest["repository"], manifest["license"]), ("https://github.com/alexbouchez/abrain", "MIT"))
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(re.search(r"^## (\d+\.\d+\.\d+)", changelog, re.M).group(1), manifest["version"])

    def test_the_printed_sign_in_line_reaches_a_custom_binding_folder(self):
        connect = " ".join((ROOT / "skills" / "connect" / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn('`ABRAIN_BINDING_PATH="${user_config.binding_path}" python3 ${CLAUDE_PLUGIN_ROOT}/servers/notion_search.py login --connection <connection>`', connect)

    def test_the_required_claude_code_is_declared(self):
        """The manifest's ``network`` field needs Claude Code 2.1.328 and hook ``onFailure`` 2.1.295 (https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails); the
        manifest's ``engines`` field needs 2.1.323 (https://code.claude.com/docs/en/plugins-reference#fields)."""
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["engines"], {"claude-code": ">=2.1.328"})
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Requirements", readme)
        for words in ("macOS", "python3 3.9 or later", "Claude Code 2.1.328 or later"):
            self.assertIn(words, readme)

    def test_the_plan_that_hides_a_row_is_said(self):
        """"Database page-level access: This feature is available on Business and Enterprise Plans"
        (https://www.notion.com/help/sharing-and-permissions): said before the install, at the build and where Access is explained."""
        for name in ("README.md", "docs/install.md", "docs/workspace.md"):
            said = [line for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if "help/sharing-and-permissions" in line]
            self.assertTrue(said, name)
            for line in said:
                self.assertIn("Business or Enterprise", line, name)

    def test_ingest_sets_the_weight_of_a_fact_or_a_take(self):
        """Step 5 writes Facts & Beliefs' Weight, GBrain's takes weight: 0 to 1 on the 0.05 grid, one line for the value, no default."""
        ingest = " ".join((ROOT / "skills" / "ingest" / "SKILL.md").read_text(encoding="utf-8").split())
        step = ingest.split("5. **A value that can change, or a belief**", 1)[1].split(" 6. **", 1)[0]
        for words in ("Weight", "from 0 to 1", "0.05", "never a default", "Confidence"):
            self.assertIn(words, step)

    def test_no_reference_or_skill_takes_the_narrowest_audience_by_default(self):
        """The access default is the company group; a Sensitive, personal or client-restricted matter is narrowed, then to what it needs."""
        for path in sorted((ROOT / "reference").glob("*.md")) + sorted((ROOT / "skills").glob("*/SKILL.md")) + [ROOT / "README.md"]:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertNotIn("narrowest audience", path.read_text(encoding="utf-8"))
        access = " ".join((ROOT / "reference" / "access.md").read_text(encoding="utf-8").split())
        self.assertIn("Share with the company group by default", access)
        self.assertIn("Narrow it only when", access)
        for name in ("meetings", "sources"):
            text = " ".join((ROOT / "reference" / ("%s.md" % name)).read_text(encoding="utf-8").split())
            self.assertIn("company group by default", text, name)
        # The guard holds the default to the agent's registry row: its Highest level, and private only when it has no row.
        for words in ("Highest level", "writes at most at the", "no registry row writes private only"):
            self.assertIn(words, access)

    def test_the_readme_gives_the_install_order_and_the_ingest_skill(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        order = ["/plugin marketplace add alexbouchez/abrain", "/plugin install abrain@alexbouchez", "/abrain:connect"]
        for line in order:
            self.assertIn(line, readme)
        at = [readme.index(line) for line in order]
        self.assertEqual(at, sorted(at))
        self.assertNotIn("`publish`", readme)


class TestTheCommandsSayTheWikis(unittest.TestCase):
    """connect records the wikis and the bootstrap page; build-workspace takes --wiki; doctor reports them."""

    def test_connect_build_and_doctor(self):
        connect = " ".join((ROOT / "skills" / "connect" / "SKILL.md").read_text(encoding="utf-8").split())
        build = " ".join((ROOT / "skills" / "build-workspace" / "SKILL.md").read_text(encoding="utf-8").split())
        doctor = " ".join((ROOT / "skills" / "doctor" / "SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("the wikis and the Brain manual's bootstrap page the settings page names", connect)
        self.assertIn('--wiki "<wiki>=<page>"', build)
        self.assertIn("--wiki", (ROOT / "skills" / "build-workspace" / "SKILL.md").read_text(encoding="utf-8").split("argument-hint:", 1)[1].split("\n", 1)[0])
        self.assertIn("the wikis and the bootstrap page the binding records or lacks", doctor)
        self.assertIn("https://github.com/garrytan/gbrain/blob/555ccfb/docs/tutorials/company-brain.md?plain=1#L72", doctor)


class TestTheSchemaCommandsSayViewsAlike(unittest.TestCase):
    """module and add-entity-type call the build's steps (``runs._next_step``), whose view notes
    give each configure to send exactly as written; their Views and refused-call bullets are build-workspace's, word for word."""

    @staticmethod
    def bullet(name, label):
        text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        return next(line.strip() for line in text.splitlines() if line.strip().startswith("- **%s**" % label))

    def test_views_and_a_refused_call(self):
        for label in ("Views.", "A refused call."):
            build = self.bullet("build-workspace", label)
            for name in ("module", "add-entity-type"):
                with self.subTest((name, label)):
                    self.assertEqual(self.bullet(name, label), build)
        for name in ("module", "add-entity-type"):
            self.assertNotIn("view-dsl-spec", (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
