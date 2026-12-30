"""The files each host reads are what the one table gives, and a tool's name is read the same on both."""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import hosts  # noqa: E402


class TestTheFiles(unittest.TestCase):
    def test_each_is_what_the_table_gives(self):
        for name, text in hosts.files().items():
            with self.subTest(name):
                self.assertEqual((ROOT / name).read_text(encoding="utf-8"), text, "run: python3 -I lib/hosts.py")

    def test_there_is_no_other(self):
        here = {p.relative_to(ROOT).as_posix() for folder in (".claude-plugin", ".codex-plugin", "hooks") for p in (ROOT / folder).glob("*.json")}
        self.assertEqual(here, set(hosts.files()))

    def test_every_script_exists(self):
        for name in ("hooks/hooks.json", "hooks/codex.json"):
            scripts = re.findall(r"PLUGIN_ROOT\}/([\w/.]+)", hosts.files()[name])
            self.assertTrue(scripts)
            for script in scripts:
                with self.subTest(name, script=script):
                    self.assertTrue((ROOT / script).is_file())

    def test_codex_is_sent_to_its_own_hooks(self):
        """Without it, Codex takes hooks/hooks.json, whose « args » it does not read."""
        self.assertEqual(json.loads(hosts.files()[".codex-plugin/plugin.json"])["hooks"], "./hooks/codex.json")

    def test_both_start_at_the_same_events(self):
        claude, codex = (json.loads(hosts.files()[name])["hooks"] for name in ("hooks/hooks.json", "hooks/codex.json"))
        self.assertEqual(sorted(claude), sorted(codex))
        for event in ("SessionStart", "SubagentStart"):
            self.assertIn(event, claude)


class TestAHookOnNotionsTools(unittest.TestCase):
    """What a line of the table gives when it names tools, and must stop the call when it fails."""

    ROW = hosts.Hook("PreToolUse", "guard.py", tools=("notion-create-pages", "notion-update-page"), blocks=True)

    def test_it_is_asked_for_these_tools_alone(self):
        for host, asked, not_asked in (
                ("claude", ("mcp__team-notion__notion-create-pages", "mcp__a__b__notion-update-page"), ("mcp__team-notion__notion-fetch", "mcp__team-notion__notion-create-pages-x", "Bash")),
                ("codex", ("mcp__team_notion__notion_create_pages", "mcp__team_notion__notion_update_page_0123456789ab"), ("mcp__team_notion__notion_fetch", "Bash"))):
            matcher = hosts.hook_file(host, [self.ROW])["hooks"]["PreToolUse"][0]["matcher"]
            for name in asked:
                self.assertTrue(re.search(matcher, name), (host, name))
            for name in not_asked:
                self.assertFalse(re.search(matcher, name), (host, name))

    def test_its_failure_stops_the_call(self):
        self.assertEqual(hosts.hook_file("claude", [self.ROW])["hooks"]["PreToolUse"][0]["hooks"][0]["onFailure"], "block")
        self.assertTrue(hosts.hook_file("codex", [self.ROW])["hooks"]["PreToolUse"][0]["hooks"][0]["command"].endswith(" || exit 2"))


class TestNames(unittest.TestCase):
    def test_a_tool_is_the_same_on_both_hosts(self):
        for name, tool in (("mcp__team-notion__notion-create-pages", "notion-create-pages"), ("mcp__team_notion__notion_create_pages", "notion-create-pages"),
                           ("mcp__claude_ai_Notion__notion-fetch", "notion-fetch"), ("mcp__team_notion__notion_update_page_0123456789ab", "notion-update-page"),
                           ("mcp__odd__name__notion_fetch", "notion-fetch"), ("mcp__calendar__create_event", None), ("Bash", None), ("notion-fetch", None), ("", None)):
            with self.subTest(name):
                self.assertEqual(hosts.notion_tool(name), tool)

    def test_what_is_written_is_read_back(self):
        for host in ("claude", "codex"):
            for connection in ("team-notion", "claude.ai Notion", "home"):
                with self.subTest(host, connection=connection):
                    self.assertEqual(hosts.notion_tool(hosts.tool_name(host, connection, "notion-query-data-sources")), "notion-query-data-sources")


if __name__ == "__main__":
    unittest.main()
