#!/usr/bin/env python3
"""abrain commands: the deterministic part of /abrain:<command>, run by hooks.

- UserPromptExpansion on a typed command (build-workspace, connect, setup, doctor,
  add-entity-type, module, open, digest): ``runs.on_expand``.
- PostToolUse on Notion's read and schema tools: ``runs.on_tool``, while a command's run is open
  in the session.
- PostToolUseFailure on a query: a database Notion no longer finds loses its local list of names (``lib/reflex.py``, ``lost``).
- PostToolUseFailure on Notion's schema and view tools: ``runs.on_tool`` too, so that a call
  Notion refused is answered by the plan, never retried in another form
  (https://code.claude.com/docs/en/hooks#posttoolusefailure: the hook "can provide context to
  Claude after a tool failure" through ``additionalContext``).

Prints ``hookSpecificOutput.additionalContext`` when there is something to say, else nothing. During /abrain:doctor a result its note
covers whole is given back short (``runs.shortened``) through ``updatedToolOutput``, which "replaces the tool's output"
(https://code.claude.com/docs/en/hooks#posttooluse-decision-control); the other hooks of the call still receive the whole result.
An error goes to stderr with exit 1, which Claude Code shows as a non-blocking hook error: the
command or the tool call has already run, and no local file is half-written (each write is
atomic).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import session  # noqa: E402


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    event = hook_input.get("hook_event_name")
    session_id = str(hook_input.get("session_id") or "")
    project = session.project_dir(hook_input)
    refused_query = event == "PostToolUseFailure" and str(hook_input.get("tool_name") or "").endswith("notion-query-data-sources")
    if event != "UserPromptExpansion" and not refused_query and not (session.session_dir(session_id) / "run" / "run.json").is_file():
        return 0  # no command's run is open (``runs.on_tool`` says nothing then): most calls, answered before the rest is imported
    import runs
    text, short = "", []
    if event == "UserPromptExpansion":
        name = str(hook_input.get("command_name") or "")
        if name.startswith("abrain:"):
            text = runs.on_expand(name[len("abrain:"):], hook_input.get("command_args"), session_id, project)
    elif event == "PostToolUseFailure":
        text = runs.on_tool(hook_input)
    elif event == "PostToolUse":
        text = runs.on_tool(hook_input, short=short)
    if text:
        said = {"hookEventName": event, "additionalContext": text}
        if short:  # in the shape the result came in: a text, or an MCP result's list of blocks
            said["updatedToolOutput"] = [{"type": "text", "text": short[0]}] if isinstance(hook_input.get("tool_response"), list) else short[0]
        sys.stdout.write(json.dumps({"hookSpecificOutput": said}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        sys.stderr.write("abrain: the command's hook failed (%s: %s); nothing was half-written\n" % (type(error).__name__, error))
        sys.exit(1)
