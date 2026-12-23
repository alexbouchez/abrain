#!/usr/bin/env python3
"""abrain reply check: the Stop hook on the turn's last message.

Two checks, one block at most per stop:
- a number of rows stated in the last message (« 4 décisions », « two Timeline rows ») comes with those rows listed:
  ``checks.count_mismatches`` counts the links to that database's rows in the lines that follow the number, each linked page's
  database as this session read it (``lib/session.py``), never Notion;
- verify before reporting (``lib/verify.py``): on a turn that wrote to the brain or read it, a second look by Sonnet at the
  turn's writes and last message against what the session fetched or was told.

- the message is Stop's ``last_assistant_message`` ("the text content of Claude's final response",
  https://code.claude.com/docs/en/hooks#stop-input);
- a mismatch or a flag blocks the stop once, with the reason Claude reads to go on (``{"decision": "block", "reason": ...}``,
  https://code.claude.com/docs/en/hooks#stop-decision-control);
- a stop that a stop hook already continued (``stop_hook_active``) is never blocked again, nor a machine with no binding, nor the
  verifier's own session (``ABRAIN_VERIFYING``);
- a verifier that cannot run blocks nothing: the person reads one line (``systemMessage``), the session's state folder keeps it;
- an error is reported on stderr with a non-zero exit, which Claude Code shows as a non-blocking hook error: the turn ends.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import checks  # noqa: E402
import session  # noqa: E402
import verify  # noqa: E402


def main() -> int:
    if os.environ.get(verify.SENTINEL):
        return 0  # the verifier's own session: nothing to check there
    hook_input = json.loads(sys.stdin.read() or "{}")
    message = hook_input.get("last_assistant_message")
    if hook_input.get("stop_hook_active") or not isinstance(message, str) or not message.strip():
        return 0
    bindings, _errors = session.load_bindings()
    if not bindings:
        return 0
    session_id = str(hook_input.get("session_id") or "")

    def database_of(ident):
        for connection in bindings:
            entry = session.known_row(session_id, connection, ident)
            if entry and entry.get("database"):
                return entry["database"]
        return None

    counted = checks.count_mismatches(message, database_of)[:3]
    reasons = ["abrain: " + " | ".join(counted)] if counted else []
    blocked, notice = verify.check(hook_input, session.session_dir(session_id))
    if blocked:
        reasons.append(blocked)
    out = {}
    if reasons:
        out.update(decision="block", reason=" | ".join(reasons))
    if notice:
        out["systemMessage"] = notice
    if out:
        sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        sys.stderr.write("abrain: the reply check failed (%s: %s)\n" % (type(error).__name__, error))
        sys.exit(1)
