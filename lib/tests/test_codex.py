"""Tests of abrain on Codex: hooks/codex.py, hooks/codex.json, .codex-plugin/plugin.json.

- ``TestTheFiles``: the Codex files say what the Claude Code ones say.
- The ``...OnCodex`` classes: the plugin's own hook tests, run again with each input written as Codex
  writes it (``CodexInput``) and sent to ``codex.py``. The forms are those a real session sent on
  24-12-2026 (codex-cli 0.166.0).
- ``TestTheAdapter``: what only Codex has.
- ``TestARealSession``: the real ``codex`` command, with no account (``codex_host.py``); skipped
  where Codex is not installed.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import codex_host
import test_commands
import test_hooks
import test_lessons
import test_reflex
import test_wiki_fields
import test_wiki_mark
from fixtures import COMPANY, checks, company_binding, new_id, sent_input, task

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "hooks"))
import codex  # noqa: E402  (hooks/codex.py)
import runs  # noqa: E402
import session  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
CODEX_PY = ROOT / "hooks" / "codex.py"


def codex_name(name):
    """The name Codex gives a tool Claude Code names ``name``."""
    connection, tool = checks.parse_tool_name(name)
    return "mcp__%s__%s" % (re.sub(r"[^A-Za-z0-9_]", "_", connection), re.sub(r"[^A-Za-z0-9_]", "_", tool)) if connection else name


def codex_input(payload):
    """(the event of codex.json, its input) for a hook input of Claude Code; (None, None) for an event Codex has not."""
    payload = dict(payload, model="gpt-test", turn_id="turn-1")
    event, name = payload.get("hook_event_name"), payload.get("tool_name")
    if event == "UserPromptExpansion":
        prompt = "$%s %s" % (payload.pop("command_name"), payload.pop("command_args", None) or "")
        return "prompt", dict(payload, hook_event_name="UserPromptSubmit", prompt=prompt.strip())
    if event == "PostToolUseFailure":
        return None, None
    if name == "Skill":
        skill = str((payload["tool_input"] if isinstance(payload["tool_input"], dict) else {}).get("skill") or "")
        if not skill.startswith("abrain:"):
            return None, None
        skill = skill[len("abrain:"):]
        if skill in runs.COMMANDS:  # hidden from the model there: a person types it
            prompt = "$abrain:%s %s" % (skill, payload["tool_input"].get("args") or "")
            return "prompt", dict(payload, hook_event_name="UserPromptSubmit", prompt=prompt.strip())
        path = ROOT / "skills" / skill / "SKILL.md"
        return "shell", dict(payload, tool_name="Bash", tool_input={"command": "cat %s" % path},
                             tool_response=path.read_text(encoding="utf-8") if path.is_file() else "cat: %s: No such file" % path)
    if name:
        payload["tool_name"] = codex_name(name)
        if isinstance(payload.get("tool_response"), list):
            payload["tool_response"] = {"content": payload["tool_response"]}
    return {"PreToolUse": "guard", "PostToolUse": "after", "SessionStart": "start", "Stop": "reply",
            "UserPromptSubmit": "prompt"}[event], payload


def run_codex(event, payload, env):
    proc = subprocess.run([sys.executable, "-I", "-B", str(CODEX_PY), event], input=json.dumps(payload), capture_output=True,
                          text=True, env=env, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


class CodexInput:
    """The hooks of a ``HookCase`` or a ``CommandCase``, reached as Codex reaches them, their answers put
    back in Claude Code's words so that the same assertions read them."""

    ASKS = "Codex has no way for the guard to ask"

    def env(self, **extra):
        env = super().env(**extra)
        env.pop("CLAUDE_PROJECT_DIR", None)
        env["CODEX_HOME"] = str(Path(self.tmp.name) / "codex")  # never the person's own settings
        return env

    def run_hook(self, script, payload, env=None):
        payload = dict(payload)
        payload.setdefault("session_id", self.session_id)
        payload.setdefault("cwd", str(self.project))
        event, payload = codex_input(payload)
        code, out, err = run_codex(event, payload, env or self.env()) if event else (0, "", "")
        if self.ASKS in out:  # refused here, asked in Claude Code: the test below checks the refusal itself
            out = out.replace('"deny"', '"ask"')
        if script == "observe.py" and event == "prompt":
            if payload["prompt"].split()[0] == "$abrain:ingest":
                out = out.replace('"UserPromptSubmit"', '"UserPromptExpansion"')
            else:
                out = ""  # one run gives a command's note too, which command.py gives in Claude Code
        return code, out.replace("$abrain:", "/abrain:"), err

    def hook(self, script, payload):
        code, out, err = self.run_hook(script, payload)
        self.assertEqual(code, 0, err)
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out.strip() else ""


class TestSkillGateOnCodex(CodexInput, test_hooks.TestWritesGoThroughASkill):
    def test_an_unreadable_record_opens_nothing(self):
        """Only a skill's file read by name, its text in the result, counts as the skill loaded."""
        path = str(ROOT / "skills" / "ingest" / "SKILL.md")
        text = Path(path).read_text(encoding="utf-8")
        for tool_input, response in (({"command": "ls " + path}, path), ({"command": "cat " + path}, "No such file"), ("cat " + path, None),
                                     ({"command": "cat notes.md"}, text), ({"command": "cat skills/doctor/SKILL.md"}, "# doctor\n")):
            code, out, err = run_codex("shell", {"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": self.session_id,
                                                 "tool_input": tool_input, "tool_response": response}, self.env())
            self.assertEqual((code, out), (0, ""), err)
        self.assertEqual(session.markers(self.session_id, self.env()), [])


class TestGuardOnCodex(CodexInput, test_hooks.TestGuardHook):
    def test_in_bypass_mode_the_write_waits_for_a_yes_given_to_its_own_question(self):
        """Codex has no AskUserQuestion: in every mode the refusal sends the person to Notion, and never to a question."""
        outcome, reason = self.bypass(self.widening())
        self.assertEqual(outcome, "ask", reason)  # refused by Codex's adapter: ``CodexInput.run_hook``
        self.assertNotIn("AskUserQuestion", reason)
        self.assertIn("who makes it in Notion", reason)

    def test_what_is_not_a_yes(self):
        """The same refusal, whatever is recorded as an answer."""
        widen = self.widening()
        self.answer(self.bypass(widen)[1], "Yes, write it")
        self.assertEqual(self.bypass(widen)[0], "ask")


class TestHistoryOnCodex(CodexInput, test_hooks.TestHistoryPagesInTheSession):
    pass


class TestV3OnCodex(CodexInput, test_hooks.TestV3GuardThroughTheHooks):
    pass


class TestJustWrittenOnCodex(CodexInput, test_hooks.TestADecisionJustWritten):
    pass


class TestOneRowOnCodex(CodexInput, test_hooks.TestOneTimelineRowThroughTheHooks):
    pass


class TestLessonsOnCodex(CodexInput, test_lessons.TestALessonThroughTheHooks):
    def test_where_the_guard_cannot_ask_its_question_holds_the_whole_text(self):
        """Codex has no question: the refusal holds the whole text, and says who makes the row Active."""
        self.fetch_row(test_lessons.LESSON, "Agent Memory", self.row(), test_lessons.TEXT)
        outcome, reason = self.change(mode="bypassPermissions", Status="Active")
        self.assertEqual(outcome, "ask", reason)  # refused by Codex's adapter: ``CodexInput.run_hook``
        self.assertIn("the link expires after 14 days", reason)
        self.assertIn("who makes it in Notion", reason)

    def test_where_the_guard_cannot_ask_one_yes_writes_the_lesson_and_a_no_writes_none(self):
        """No yes can be given in the session: the refusal gives the way that asks nothing, To validate."""
        outcome, reason = self.create(test_lessons.TEXT, "bypassPermissions", Status="Active")
        self.assertEqual(outcome, "ask", reason)
        self.assertIn("this session sends the row with Status To validate, not Active, and tells the person", reason)
        self.assertNotIn("leaves the change unmade", reason)
        self.assertEqual(self.create(test_lessons.TEXT), ("allow", ""))


class TestReplyOnCodex(CodexInput, test_hooks.TestTheReplyHook):
    pass


class TestConnectOnCodex(CodexInput, test_commands.TestConnect):
    pass


class TestWikisOnCodex(CodexInput, test_commands.TestTheWikisInTheBinding):
    pass


class TestDoctorOnCodex(CodexInput, test_commands.TestDoctor):
    def test_no_result_is_counted_as_given_back_short(self):
        """Codex takes a hook's note, not its replacement: the model reads the whole result, and the guard counts it as read."""
        self.typed("doctor")
        entry = self.company["databases"]["Meetings"]
        text = test_commands.fake_notion_mcp.database_text(entry["database_id"], entry["data_source_id"], "Meetings", {"Title": {"type": "title"}}, views=[])
        code, out, err = self.run_hook("command.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__%s__notion-fetch" % COMPANY, "tool_use_id": "call_1",
                                                      "tool_input": {"id": entry["database_id"]}, "tool_response": test_commands.as_mcp(text + " " * 2000)})
        self.assertEqual(code, 0, err)
        self.assertIn("abrain doctor", out)
        self.assertNotIn("updatedToolOutput", out)
        self.assertEqual(list(self.state_dir.glob("sessions/*/shortened/*")), [])

    pass


class TestSetupOnCodex(CodexInput, test_commands.TestSetup):
    """Codex has no AskUserQuestion: the person answers by typing the line again, the choices as flags, the yes as ``--confirm
    <code>``. The same runs, each answer typed that way and the reads made again."""

    # Only about the dialog's own answers, which never come here.
    test_a_title_that_holds_a_comma = test_a_whole_field_is_picked_next = test_anything_but_a_yes_writes_nothing = None

    def expand(self, args=""):
        return self.typed("setup", args)

    def typed(self, command, args=""):
        self.args, self.reads = args, []
        return super().typed(command, args)

    def tool(self, connection, tool, tool_input, text):
        if tool in ("notion-query-data-sources", "notion-fetch"):
            self.reads.append((connection, tool, tool_input, text))
        return super().tool(connection, tool, tool_input, text)

    def again(self, flags):
        reads = self.reads
        out = self.typed("setup", ("%s %s" % (self.args, flags)).strip())
        for read in reads:
            out = self.tool(*read)
        return out

    def yes(self, out):
        return self.again("--confirm " + re.search(r"\[abrain ([0-9a-f]{10})\]", self.summary(out)).group(1))

    def answer(self, *pairs, **more):
        said = dict(pairs)
        flags = ['--entity "%s"' % n.strip() for q, a in pairs if "work on?" in q for n in a.split(",") if not n.startswith("Nothing")]
        choice = next((c for label, c, _says in runs.CHOICES if label == said.get(runs.WRITES)), "keep" if "--writes" not in self.args else None)
        return self.again(" ".join(flags + ["--writes " + choice]))

    def guard(self, tool, call):
        code, out, err = self.run_hook("guard.py", {"hook_event_name": "PreToolUse", "tool_name": "mcp__%s__%s" % (COMPANY, tool), "tool_input": call})
        self.assertEqual(code, 0, err)
        return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out.strip() else "allow"

    def test_the_questions_say_how_to_answer_without_a_dialog(self):
        self.expand()
        self.assertIn("types /abrain:setup again with --entity", self.query())


class TestOpenOnCodex(CodexInput, test_commands.TestOpen):
    pass


class TestModuleOnCodex(CodexInput, test_commands.TestModuleAndEntityType):
    test_a_wiki_whose_property_is_refused_stops_the_run = None  # Codex has no event for a call that failed


class TestPersonsPageOnCodex(CodexInput, test_wiki_mark.TestAPersonsPageByItsProperty):
    pass


class TestWhereAPageIsOnCodex(CodexInput, test_wiki_mark.TestWhereAPageIs):
    pass


class TestPageMadeOnCodex(CodexInput, test_wiki_mark.TestAPageTheSessionMakes):
    pass


class TestOldLineOnCodex(CodexInput, test_wiki_mark.TestTheOldLineLeaves):
    pass


class TestRowLineOnCodex(CodexInput, test_wiki_mark.TestARowNeverTakesTheLine):
    pass


class TestEveryWayOnCodex(CodexInput, test_wiki_mark.TestEveryWayToAPersonsPage):
    pass


class TestPlaceNamedOnCodex(CodexInput, test_wiki_mark.TestTheWikiAPlaceNames):
    pass


class TestQueryAheadOnCodex(CodexInput, test_wiki_mark.TestTheQueryIsGivenAhead):
    pass


class TestRowOfNoPackOnCodex(CodexInput, test_wiki_mark.TestARowOfADatabaseOfNoPack):
    pass


class TestPlainPageOnCodex(CodexInput, test_wiki_fields.TestAPlainPageUnderAnEntity):
    pass


class TestOutsideWikisOnCodex(CodexInput, test_wiki_fields.TestAPageOutsideEveryWiki):
    pass


class TestFieldsOnCodex(CodexInput, test_wiki_fields.TestWhatAPageSaysWhenItIsMade):
    pass


class TestActiveOnCodex(CodexInput, test_wiki_fields.TestAPageBecomesActive):
    test_one_yes_serves_every_page_it_names = None  # Codex has no AskUserQuestion: the person sets it in Notion
    test_where_no_question_shows_the_session_is_given_one = None
    test_the_grouped_yes_serves_where_no_question_shows_too = None


class TestNotRebuiltOnCodex(CodexInput, test_wiki_mark.TestAWorkspaceNotRebuiltYet):
    pass


class TestTheFiles(unittest.TestCase):
    def setUp(self):
        read = lambda *parts: json.loads(ROOT.joinpath(*parts).read_text(encoding="utf-8"))  # noqa: E731
        self.codex, self.claude = read("hooks", "codex.json")["hooks"], read("hooks", "hooks.json")["hooks"]
        self.manifest, self.claude_manifest = read(".codex-plugin", "plugin.json"), read(".claude-plugin", "plugin.json")

    def test_the_two_manifests_say_the_same(self):
        self.assertNotIn("author", self.manifest)  # said once, in Claude Code's
        for key in ("name", "version", "description", "homepage", "repository", "license", "keywords"):
            self.assertEqual(self.manifest[key], self.claude_manifest[key], key)

    def test_the_manifest_points_at_files_that_exist(self):
        self.assertEqual(self.manifest["hooks"], "./hooks/codex.json")  # an explicit file: hooks.json is then left to Claude Code
        self.assertTrue((ROOT / self.manifest["skills"]).is_dir())
        (name, server), = self.manifest["mcpServers"].items()
        self.assertTrue((ROOT / server["cwd"] / server["args"][-1]).is_file())
        self.assertEqual(codex.sanitized(name), codex.SEARCH_SERVER)
        self.assertFalse((ROOT / "plugin.json").exists(), "Codex before 0.175 runs no hook of a plugin with a root plugin.json: no guard")

    def test_the_matchers_hold_the_same_tools(self):
        """Every Notion tool, under each form of name Codex gives it, reaches the same hook as in Claude Code."""
        def reaches(config, event, name):
            return any(re.search(g["matcher"], name) for g in config[event])
        for tool in checks.HOSTED_TOOLS:
            for event in ("PreToolUse", "PostToolUse"):
                there = reaches(self.claude, event, "mcp__notion-company__" + tool)
                for server in ("notion_company", "Notion", "notion_company_0123456789ab"):
                    for given in (codex.sanitized(tool), codex.sanitized(tool) + "_0123456789ab"):
                        self.assertEqual(reaches(self.codex, event, "mcp__%s__%s" % (server, given)), there, (event, given))

    def test_the_handlers_are_of_the_form_codex_runs(self):
        """Codex reads ``command`` as a shell line, and no ``args`` nor ``onFailure``
        (codex-rs/protocol/src/hooks.rs at rust-v0.166.0): a guard that cannot start must exit with 2 itself."""
        events = set()
        for groups in self.codex.values():
            for group in groups:
                for handler in group["hooks"]:
                    self.assertEqual(set(handler) - {"type", "command", "timeout", "additionalContextLimit"}, set())
                    self.assertIn('"${PLUGIN_ROOT}/hooks/codex.py"', handler["command"])
                    events |= set(re.findall(r"\b(%s)\b" % "|".join(codex.EVENTS), handler["command"].split(";")[0]))
        self.assertEqual(events, set(codex.EVENTS))
        guard = self.codex["PreToolUse"][0]["hooks"][0]
        self.assertGreater(guard["timeout"], codex.GUARD_SECONDS)
        with tempfile.TemporaryDirectory() as empty:
            line = guard["command"].replace("${PLUGIN_ROOT}", str(ROOT))
            proc = subprocess.run(["/bin/sh", "-c", line], input="{}", capture_output=True, text=True, env={"PATH": empty})
            self.assertEqual(proc.returncode, 2)
            self.assertIn("the guard did not run", proc.stderr)
            env = dict({k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}, ABRAIN_BINDING_PATH=empty)
            for given, code in (("{broken", 2), ("{}", 0)):  # its own refusal keeps its own reason; nothing bound, nothing said
                proc = subprocess.run(["/bin/sh", "-c", line], input=given, capture_output=True, text=True, env=env)
                self.assertEqual(proc.returncode, code, proc.stderr)
                self.assertNotIn("did not run", proc.stderr)

    def test_the_typed_commands_are_the_persons_to_type(self):
        """``disable-model-invocation`` is Claude Code's; on Codex the same is ``agents/openai.yaml``'s policy
        (https://learn.chatgpt.com/docs/build-skills)."""
        for skill in sorted((ROOT / "skills").glob("*/SKILL.md")):
            typed = "\ndisable-model-invocation: true\n" in skill.read_text(encoding="utf-8")
            policy = skill.parent / "agents" / "openai.yaml"
            self.assertEqual(policy.is_file(), typed, skill.parent.name)
            if typed:
                self.assertEqual(policy.read_text(encoding="utf-8"), "policy:\n  allow_implicit_invocation: false\n")


class AdapterCase(CodexInput, test_hooks.HookCase):
    def sent(self, event, **payload):
        payload.setdefault("session_id", self.session_id)
        payload.setdefault("cwd", str(self.project))
        return run_codex(event, payload, self.env())

    def prompted(self, text):
        code, out, err = self.sent("prompt", hook_event_name="UserPromptSubmit", prompt=text)
        self.assertEqual(code, 0, err)
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def judged(self, server="notion_company_test", tool="notion_create_pages", tool_input=None):
        code, out, err = self.sent("guard", hook_event_name="PreToolUse", tool_name="mcp__%s__%s" % (server, tool),
                                    tool_input=self.row() if tool_input is None else tool_input)
        self.assertEqual(code, 0, err)
        if not out:
            return "allow", ""
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")  # the only one Codex obeys
        return "deny", decision["permissionDecisionReason"]

    def test_the_owner_turns_the_guard_off(self):
        call = {"hook_event_name": "PreToolUse", "tool_name": "mcp__notion_company_test__notion_create_pages",
                "tool_input": {"pages": [{"properties": {"title": "x"}}]}, "session_id": self.session_id, "cwd": str(self.project)}
        for value, silent in (("off", True), ("on", False)):
            with self.subTest(value):
                code, out, err = run_codex("guard", call, dict(self.env(), ABRAIN_GUARD=value))
                self.assertEqual((code, not out.strip()), (0, silent), err)

    def row(self):
        return sent_input({"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}, "pages": [{"properties": task()}]})

    def markers(self):
        return session.markers(self.session_id, self.env())


class TestTheAdapter(AdapterCase):
    def test_a_write_skill_named_anywhere_opens_the_writes(self):
        """Codex gives the model each skill the prompt names (``$name``, or the link its picker writes)."""
        for text, opened in (("Look at $abrain:ingesting and at x$abrain:ingest", False), ("Record this with $abrain:ingest please", True),
                             ("[$abrain:remember](/x/skills/remember/SKILL.md) I like tea", True), ("$abrain:ingest the call", True)):
            self.session_id = "test-session-" + os.urandom(4).hex()
            self.assertEqual("abrain, to write:" in self.prompted(text), opened and "remember" not in text, text)  # the ids a write takes
            self.assertEqual(self.markers(), ["write"] if opened else [], text)
            self.assertEqual(self.judged()[0], "allow" if opened else "deny", text)

    def test_a_command_is_typed_first(self):
        self.assertIn("abrain connect: binds %s" % COMPANY, self.prompted("$abrain:connect --connection %s" % COMPANY))
        self.assertIn("abrain connect: binds %s" % COMPANY, self.prompted("[$abrain:connect](/x/SKILL.md) --connection %s" % COMPANY))
        self.assertIn("did nothing: a command is typed first", self.prompted("Then run $abrain:setup"))
        self.assertEqual(self.markers(), [])

    def test_the_messages_name_what_a_person_types_on_codex(self):
        outcome, reason = self.judged()
        self.assertEqual(outcome, "deny")
        self.assertIn("by reading its SKILL.md in the shell", reason)
        self.assertNotIn("Skill tool", reason)
        self.assertNotIn("/abrain:", self.prompted("$abrain:connect --nonsense"))

    def test_two_connections_codex_writes_alike_are_refused(self):
        self.prompted("$abrain:ingest")
        self.write_binding(dict(self.personal, connection="notion_company_test"))
        outcome, reason = self.judged()
        self.assertEqual(outcome, "deny")
        self.assertIn("renames one of the MCP servers", reason)
        self.assertEqual(self.judged(tool="notion_fetch", tool_input={"id": "x"})[0], "allow")

    def get_self(self, server, workspace):
        answer = json.dumps({"workspace": {"id": workspace, "name": "Example"}, "user": {"id": test_hooks.OWNER, "name": "Owner", "type": "person"}})
        code, out, err = self.sent("after", hook_event_name="PostToolUse", tool_name="mcp__%s__notion_get_self" % server, tool_input={},
                                   tool_response={"content": [{"type": "text", "text": answer}]})
        self.assertEqual(code, 0, err)
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_a_new_connection_keeps_the_name_the_person_gave_it(self):
        """Codex's settings hold the server's own name, so that Claude Code finds the binding under it."""
        folder = Path(self.env()["CODEX_HOME"])
        folder.mkdir()
        (folder / "config.toml").write_text('[mcp_servers.notion-shop]\nurl = "x"\n[mcp_servers.notion-shop.env]\nA = "b"\n'
                                            '[mcp_servers."notion two"]\nurl = "x"\n', encoding="utf-8")
        for server, name in (("notion_shop", "notion-shop"), ("notion_two", "notion two"), ("notion_other", "notion_other")):
            self.prompted("$abrain:connect")
            self.assertIn("abrain connect, %s:" % name, self.get_self(server, new_id("7b7b")))

    def test_connect_stops_on_a_workspace_bound_under_another_name(self):
        """Two bindings of one workspace make the guard refuse its writes, in Claude Code too."""
        workspace = new_id("7c7c")
        self.write_binding(dict(self.company, workspace_id=workspace))
        self.prompted("$abrain:connect")
        self.assertIn("already binds as %s: nothing is written" % COMPANY, self.get_self("Notion", workspace))
        run = runs.Store(runs.run_dir(self.session_id, self.env()))
        self.assertIsNone(run.get("self-Notion"))                              # without it, no binding is ever composed
        self.assertNotIn("already binds", self.get_self("notion_company_test", workspace))
        self.prompted("$abrain:connect --parent %s" % new_id("9f9f"))          # one structure of several
        self.assertNotIn("already binds", self.get_self("Notion", workspace))

    def test_a_name_with_a_hash_is_never_guessed(self):
        self.prompted("$abrain:ingest")
        self.assertEqual(self.judged(server="notion_company_test_0123456789ab")[0], "deny")   # which server it is, is not known
        self.assertEqual(self.judged(tool="notion_create_pages_0123456789ab")[0], "allow")    # the tool is, and is judged
        self.assertEqual(self.judged(tool="notion_create_pages_0123456789ab", tool_input={"pages": []})[0], "deny")

    def test_the_guard_exits_with_2_when_it_fails(self):
        code, out, err = run_codex("guard", ["not an object"], self.env())
        self.assertEqual((code, out), (2, ""))
        self.assertIn("abrain guard refused this write", err)
        proc = subprocess.run([sys.executable, "-I", "-B", str(CODEX_PY), "guard"], input="{broken", capture_output=True, text=True, env=self.env())
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(run_codex("prompt", ["not an object"], self.env())[0], 1)  # the others never stop a turn

    def test_what_the_guard_would_ask_is_refused_with_who_can_do_it(self):
        self.fetch(COMPANY, test_hooks.ROW, "Memory", test_hooks.memory(Sensitive="Health", Access=[test_hooks.OWNER], Title="Pay talk"))
        self.prompted("$abrain:ingest")
        outcome, reason = self.judged(tool="notion_update_page", tool_input=sent_input(self.update(
            COMPANY, test_hooks.ROW, {"Access": [test_hooks.OWNER, test_hooks.COLLEAGUE]})))
        self.assertEqual(outcome, "deny")
        self.assertIn("a person must confirm", reason)
        self.assertIn("who makes it in Notion", reason)

    def test_a_page_codex_shortened_is_marked(self):
        """Codex shows its model 10,000 tokens of a result: a longer page is marked, and not replaced whole."""
        ds = self.company["databases"]["Projects"]["data_source_id"]
        self.prompted("$abrain:ingest")
        for index, (letter, size, stub) in enumerate((("a", 1000, False), ("a", 38000, False), ("a", 45000, True), ("\u00e9", 25000, True))):
            page = new_id("e%03x" % index)
            text = test_hooks.fetch_envelope(page, ds, {"Name": "x"}, content=letter * size)
            code, _out, err = self.sent("after", hook_event_name="PostToolUse", tool_name="mcp__notion_company_test__notion_fetch",
                                         tool_input={"id": page}, tool_response={"content": [{"type": "text", "text": text}]})
            self.assertEqual(code, 0, err)
            self.assertEqual(session.stub_of(self.session_id, COMPANY, page, self.env()) is not None, stub)

    def test_the_start_text_says_how_codex_names_things(self):
        code, out, err = self.sent("start", hook_event_name="SessionStart", source="startup")
        self.assertEqual(code, 0, err)
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("- %s: " % COMPANY, text)
        self.assertIn("${CLAUDE_PLUGIN_ROOT} is %s and ${user_config.binding_path} is %s" % (ROOT, self.binding_dir), text)
        self.assertIn("/abrain:<name> is typed $abrain:<name>", text)

    def test_the_folder_is_the_sessions_own(self):
        """Codex started from a Claude Code session inherits its variables."""
        env = dict(self.env(), CLAUDE_PROJECT_DIR=str(self.binding_dir))
        (self.project / ".git").mkdir()
        (self.project / "AGENTS.md").write_text("x", encoding="utf-8")
        code, out, _err = run_codex("prompt", {"session_id": self.session_id, "cwd": str(self.project), "hook_event_name": "UserPromptSubmit",
                                               "prompt": "$abrain:setup --dry-run"}, env)
        self.assertEqual(code, 0)
        self.assertEqual(runs.Store(runs.run_dir(self.session_id, env)).get("run")["project_dir"], str(self.project))


@unittest.skipUnless(codex_host.CODEX, "Codex is not installed")
class TestARealSession(unittest.TestCase):
    """The codex command itself, its model played by a script on this machine: no account. (Codex itself asks chatgpt.com for its list of plugins;
    nothing depends on the answer.)"""

    NAMESPACE = "mcp__notion_company_test"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.binding = company_binding(perimeter="the Example company workspace")
        self.host = codex_host.CodexHost(Path(self.tmp.name) / "host", [COMPANY])
        self.addCleanup(self.host.close)
        (self.host.bindings / (COMPANY + ".json")).write_text(json.dumps(self.binding), encoding="utf-8")
        self.host.install(ROOT)
        self.skill = next((self.host.codex_home / "plugins" / "cache").glob("*/abrain/*/skills/ingest/SKILL.md"))
        self.good = sent_input({"parent": {"data_source_id": self.binding["databases"]["Tasks"]["data_source_id"]},
                                "pages": [{"properties": task()}]})
        self.bad = dict(self.good, pages=[{"properties": {"Name": "x"}}])

    def write(self, arguments):
        return codex_host.call("notion_create_pages", arguments, self.NAMESPACE)

    def test_skills_start_text_guard_and_search(self):
        requests = self.host.session("hello", [self.write(self.good), codex_host.call("exec_command", {"cmd": "cat %s" % self.skill}),
                                               self.write(self.bad), self.write(self.good)])
        given = codex_host.texts(requests[0])
        self.assertRegex(given, r"(?m)^- abrain:ingest\b")  # its description is left out from Codex 0.176.0 on
        self.assertNotRegex(given, r"(?m)^- abrain:connect\b")          # typed by a person, not offered to the model
        self.assertIn("- %s: the Example company workspace" % COMPANY, given)
        self.assertIn("On Codex: ", given)
        tools = {t["name"]: [x["name"] for x in t.get("tools", [])] for t in requests[0]["tools"] if t.get("name")}
        self.assertEqual(tools["mcp__abrain_search"], ["notion_ai_search", "notion_search"])
        told = codex_host.outputs(requests[-1])
        self.assertIn("loaded none of the plugin's write skills", told["call-1"])
        self.assertIn("name: ingest", told["call-2"])
        self.assertIn("abrain guard refused this write", told["call-3"])
        self.assertNotIn("abrain guard", told["call-4"])
        self.assertEqual([c["arguments"] for c in self.host.notion_calls()], [self.good])  # one write reached Notion: the right one

    def test_code_mode_is_guarded_too(self):
        """Most Codex models call the tools from JavaScript: the same hooks judge those calls."""
        script = "try { text(JSON.stringify(await tools.%s__notion_create_pages(%s))) } catch (e) { text(String(e)) }"
        requests = self.host.session("$abrain:ingest this", [codex_host.code(script % (self.NAMESPACE, json.dumps(self.bad))),
                                                             codex_host.code(script % (self.NAMESPACE, json.dumps(self.good)))], model="gpt-6-sol")
        told = codex_host.outputs(requests[-1])
        self.assertIn("abrain guard refused this write", told["call-1"])
        self.assertEqual([c["arguments"] for c in self.host.notion_calls()], [self.good])
        self.assertIn("# ingest", codex_host.texts(requests[0]))  # $abrain:ingest gave the model the skill's text

    def test_connect_answers_the_reads_and_the_reply_is_checked(self):
        requests = self.host.session("$abrain:connect --connection %s --dry-run" % COMPANY,
                                     [codex_host.call("notion_get_self", {}, self.NAMESPACE), codex_host.message("Bound.")])
        self.assertIn("abrain connect: binds %s" % COMPANY, codex_host.texts(requests[0]))
        self.assertIn("abrain connect, %s" % COMPANY, codex_host.texts(requests[1]))

    def test_hooks_nobody_trusted_do_not_run(self):
        """Why the install page has a person open /hooks: until then nothing is guarded."""
        requests = self.host.session("hello", [self.write(self.bad)], trusted=False)
        self.assertNotIn("the Example company workspace", codex_host.texts(requests[0]))
        self.assertEqual(len(self.host.notion_calls()), 1)


if __name__ == "__main__":
    unittest.main()
