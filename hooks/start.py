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

import checks  # noqa: E402
import session  # noqa: E402
import starttext  # noqa: E402


def entity_names(bindings: dict) -> dict:
    """connection -> the pack names of its entity databases, for the read map. A pack that cannot
    be read gives none: the map then lists the Memory archive and the pages, and the binding file the rest."""
    try:
        packs = checks.load_packs()
    except Exception:  # noqa: BLE001
        return {}
    names = {}
    for connection, binding in bindings.items():
        try:
            resolved = checks.resolve_pack(packs[str(binding.get("pack"))], binding.get("modules"), packs)
        except Exception:  # noqa: BLE001
            continue
        names[connection] = [n for n, db in resolved["databases"].items() if db["kind"] == "entity" and db["active"]]
    return names


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    event = hook_input.get("hook_event_name") or "SessionStart"
    render = starttext.subagent_text if event == "SubagentStart" else starttext.session_text
    try:
        bindings, errors = session.load_bindings()
        agent = session.agent_of(session.project_dir(hook_input), bindings)
        text = render(bindings, errors, agent, entity_names(bindings))
    except Exception as error:  # noqa: BLE001  (the text goes out even when the bindings fail)
        text = render({}, {"bindings": "%s: %s" % (type(error).__name__, error)}, None, None)
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
