"""What differs between Claude Code and Codex: one table, from which the manifests and the hook files of both are made.

    python3 -I lib/hosts.py

writes them. Claude Code: https://code.claude.com/docs/en/plugins-reference and /hooks.
Codex: https://learn.chatgpt.com/docs/hooks and https://developers.openai.com/plugins/build/plugins.
Standard library only."""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, NamedTuple, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = {
    "name": "abrain",
    "version": "1.2.0",
    "description": "What you and your agents know, kept in Notion as a graph of short pages: entities, their memories, and the links between them.",
    "homepage": "https://github.com/alexbouchez/abrain",
    "repository": "https://github.com/alexbouchez/abrain",
    "license": "MIT",
}
MARKETPLACE = "alexbouchez"


class Hook(NamedTuple):
    event: str
    script: str  # in hooks/; it is given the host's name
    tools: Tuple[str, ...] = ()  # Notion's tools it is asked about, as regular expressions; none: every time
    blocks: bool = False  # when the hook fails, the call is stopped
    timeout: int = 10
    part: str = ""  # a word given to the script after the host's name
    but: Tuple[str, ...] = ()  # tools left out of ``tools``: Claude Code's matcher says it, Codex's cannot, and the script leaves them


# Notion's tools by the verb of their name: a new one of the same verb is known before it exists.
WRITES = "notion-(?:calendar-)?(?:cancel|complete|convert|create|delete|duplicate|link|move|resolve|restore|send|set|spawn|stop|trash|update|upload)-.+"
READS = "notion-fetch|notion-(?:ai-|connector-|memory-)?search(?:-.+)?|notion-(?:calendar-)?(?:download|get|list|query|read|view|wait)-.+"

HOOKS = (
    Hook("SessionStart", "start.py"),  # also after a compaction, a resumption and a /clear
    Hook("SubagentStart", "start.py"),
    # Two lines before a call: only what is known to write is stopped when the guard fails, so that Notion can still be read without Python.
    Hook("PreToolUse", "guard.py", tools=(WRITES,), blocks=True, timeout=20, part="write"),
    Hook("PreToolUse", "guard.py", tools=("notion-.+",), timeout=20, part="other", but=(WRITES, READS)),
    Hook("PostToolUse", "guard.py", tools=("notion-fetch", "notion-query-data-sources", "notion-create-pages", "notion-get-self", "notion-get-users"), part="read"),
)


def hook_file(host: str, hooks: Iterable[Hook] = HOOKS) -> Dict[str, Any]:
    events: Dict[str, Any] = {}
    for hook in hooks:
        told = [host] + ([hook.part] if hook.part else [])
        if host == "claude":
            entry = {"type": "command", "command": "python3", "args": ["-I", "-B", "${CLAUDE_PLUGIN_ROOT}/hooks/" + hook.script] + told, "timeout": hook.timeout}
            if hook.blocks:
                entry["onFailure"] = "block"
            matcher = "^mcp__.+__%s(%s)$" % ("(?!(%s)$)" % "|".join(hook.but) if hook.but else "", "|".join(hook.tools))
        else:  # no « args », a tool's name with no dash, no « but » in a matcher, and an exit with 2 as the one way to stop a call
            entry = {"type": "command", "command": 'python3 -I -B "${PLUGIN_ROOT}/hooks/%s" %s' % (hook.script, " ".join(told)) + (" || exit 2" if hook.blocks else ""),
                     "timeout": hook.timeout}
            matcher = "^mcp__.+__(%s)(_[0-9a-f]{12})?$" % "|".join(hook.tools).replace("-", "_")
        events.setdefault(hook.event, []).append(dict({"matcher": matcher} if hook.tools else {}, hooks=[entry]))
    return {"hooks": events}


def files() -> Dict[str, str]:
    """{path: text} of every file made from this table."""
    author = {"name": re.search(r"Copyright \(c\) \d+ (.+)", (ROOT / "LICENSE").read_text(encoding="utf-8")).group(1), "url": "https://alexandre-bouchez.fr"}
    made = {
        ".claude-plugin/plugin.json": dict(PLUGIN, author=author),
        ".claude-plugin/marketplace.json": {"name": MARKETPLACE, "description": PLUGIN["description"], "owner": author,
                                            "plugins": [{"name": PLUGIN["name"], "description": PLUGIN["description"], "source": "./"}]},
        ".codex-plugin/plugin.json": dict(PLUGIN, skills="./skills/", hooks="./hooks/codex.json"),
        "hooks/hooks.json": hook_file("claude"),
        "hooks/codex.json": hook_file("codex"),
    }
    return {name: json.dumps(content, indent=2, ensure_ascii=False) + "\n" for name, content in made.items()}


def tool_name(host: str, connection: str, tool: str) -> str:
    """How the host names a tool of a Notion connection: « mcp__team-notion__notion-fetch », and « mcp__team_notion__notion_fetch » on Codex."""
    return re.sub(r"[^A-Za-z0-9_-]" if host == "claude" else r"[^A-Za-z0-9_]", "_", "mcp__%s__%s" % (connection, tool))


def notion_tool(name: str) -> Optional[str]:
    """Notion's own name of a tool, whichever host wrote it: « notion-create-pages ». None for a tool that is not Notion's.
    Codex adds « _ » and 12 hexadecimal digits when two connections come to the same name."""
    found = re.match(r"mcp__.+__(notion[-_].+?)(?:_[0-9a-f]{12})?$", name or "")
    return found.group(1).replace("_", "-") if found else None


def connection(name: str) -> str:
    """What the names of a connection's tools begin with, from the name of one: « mcp__team-notion__ », the same as ``tool_name(host, "team-notion", "")``."""
    return re.match(r"(?:mcp__.+__(?=notion[-_]))?", name or "").group(0)


def session_folder(host: str, payload: Dict[str, Any]) -> str:
    """The folder a session works for, from a hook's input. Claude Code: the one it started in, since « cwd » follows the agent's « cd ».
    Codex: « cwd »; the variable, there, is only that of a Claude Code session it was started from."""
    return (os.environ.get("CLAUDE_PROJECT_DIR") if host == "claude" else None) or str(payload.get("cwd") or ".")


def data_folder(host: str) -> Optional[str]:
    """The folder the host gives this plugin for what it keeps (https://code.claude.com/docs/en/plugins-reference, https://learn.chatgpt.com/docs/hooks)."""
    return os.environ.get("CLAUDE_PLUGIN_DATA" if host == "claude" else "PLUGIN_DATA")


if __name__ == "__main__":
    for name, text in files().items():
        path = ROOT / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(name)
