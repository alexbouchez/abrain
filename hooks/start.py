#!/usr/bin/env python3
"""abrain start-up text: the SessionStart hook (the plugin ships no agent, so no SubagentStart hook is wired).

Renders ``lib/starttext.py`` from this machine's bindings, the packs and the repository's abrain
lines, and returns it as ``hookSpecificOutput.additionalContext``. Reads no Notion. If the
bindings cannot be read, the text still goes out, with a line saying so.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import reflex  # noqa: E402
import session  # noqa: E402
import starttext  # noqa: E402


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    event = hook_input.get("hook_event_name") or "SessionStart"
    try:
        bindings, errors = session.load_bindings()
        agent = session.agent_of(session.project_dir(hook_input), bindings)
        if event == "SubagentStart":
            text = starttext.subagent_text(bindings, errors, agent, starttext.entity_names(bindings))
        else:
            old = [] if reflex.is_off() else reflex.old(session.state_root(), sorted(bindings))
            resolved = starttext.resolved_packs(bindings)
            text = starttext.session_text(bindings, errors, agent, starttext.entity_names(bindings, resolved), old,
                                          starttext.query_line(bindings, resolved))
    except Exception as error:  # noqa: BLE001  (the text goes out even when the bindings fail)
        text = (starttext.subagent_text if event == "SubagentStart" else starttext.session_text)({}, {"bindings": "%s: %s" % (type(error).__name__, error)}, None, None)
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
