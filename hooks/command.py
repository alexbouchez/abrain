#!/usr/bin/env python3
"""abrain commands: the deterministic part of /abrain:<command>, run by hooks.

- UserPromptExpansion on a typed command (build-workspace, connect, setup, doctor,
  add-entity-type, module, open): ``runs.on_expand``.
- PostToolUse on Notion's read and schema tools: ``runs.on_tool``, while a command's run is open
  in the session.
- PostToolUseFailure on Notion's schema and view tools: ``runs.on_tool`` too, so that a call
  Notion refused is answered by the plan, never retried in another form
  (https://code.claude.com/docs/en/hooks#posttoolusefailure: the hook "can provide context to
  Claude after a tool failure" through ``additionalContext``).

Prints ``hookSpecificOutput.additionalContext`` when there is something to say, else nothing.
An error goes to stderr with exit 1, which Claude Code shows as a non-blocking hook error: the
command or the tool call has already run, and no local file is half-written (each write is
atomic).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import runs  # noqa: E402
import session  # noqa: E402


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    event = hook_input.get("hook_event_name")
    session_id = str(hook_input.get("session_id") or "")
    project = session.project_dir(hook_input)
    text = ""
    if event == "UserPromptExpansion":
        name = str(hook_input.get("command_name") or "")
        if name.startswith("abrain:"):
            text = runs.on_expand(name[len("abrain:"):], hook_input.get("command_args"), session_id, project)
    elif event == "PostToolUseFailure":
        text = runs.on_tool(hook_input)
    elif event == "PostToolUse":
        text = runs.on_tool(hook_input)
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        sys.stderr.write("abrain: the command's hook failed (%s: %s); nothing was half-written\n" % (type(error).__name__, error))
        sys.exit(1)
