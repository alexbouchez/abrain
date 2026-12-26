#!/usr/bin/env python3
"""abrain reply check: the Stop hook that holds the end of a turn, on its last message.

Three checks, and a fourth when it is turned on, one block at most per stop:
- a number of rows stated in the last message (« 4 décisions », « two Timeline rows ») comes with those rows listed:
  ``checks.count_mismatches`` counts the links to that database's rows in the lines that follow the number, each linked page's
  database as this session read it (``lib/session.py``), never Notion;
- a value this session replaced comes with a search for the pages that restate it, among the session's own calls
  (``settle.unsearched``): held once per value; and no page this session has in hand still says it (``settle.standing``), once too;
- a page this session made in a wiki says in the wiki's properties how finished it is, who wrote it and for whom
  (``session.unmarked_of``), held once per page: the same line already followed its create (``hooks/observe.py``);
- with ``ABRAIN_VERIFY=on``, in a session nobody attends only (``verify.in_background``; elsewhere ``hooks/look.py`` does it in the
  background): verify before reporting (``lib/verify.py``), a second look by Sonnet, on a turn that wrote to the brain or read it, at
  the turn's writes and last message against what the session fetched or was told. Off, ``lib/verify.py`` is not imported.

- the message is Stop's ``last_assistant_message`` ("the text content of Claude's final response",
  https://code.claude.com/docs/en/hooks#stop-input);
- a mismatch or a flag blocks the stop once, with the reason Claude reads to go on (``{"decision": "block", "reason": ...}``,
  https://code.claude.com/docs/en/hooks#stop-decision-control);
- a stop that a stop hook already continued (``stop_hook_active``) is not blocked again, unless the person asked for something else
  meanwhile (``verify.asked_since_feedback``); nor is a machine with no binding, nor the verifier's own session (``ABRAIN_VERIFYING``);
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
import settle  # noqa: E402

ON = ("on", "1", "true", "yes")  # what turns the second look on (ABRAIN_VERIFY)


def unmarked(session_id, connection, binding, hook_input):
    """The note on the wiki pages this session made there and that do not say all they should, each page once; "" when none is left."""
    if not session.unmarked_pages(session_id, connection, wanted=checks.WIKI_FIELDS):
        return ""
    try:
        packs = checks.load_packs()
    except Exception:  # noqa: BLE001  (without the packs, Written by alone is asked)
        packs = None
    agent = session.agent_of(session.project_dir(hook_input), {connection: binding})
    pages, _values = session.unmarked_of(session_id, connection, binding, packs, agent.get("agent_id"))
    return session.unmarked_note(*session.unmarked_of(session_id, connection, binding, packs, agent.get("agent_id"),
                                                      only=[i for i in pages if session.once(session_id, "unmarked", i)]))


def main() -> int:
    if os.environ.get("ABRAIN_VERIFYING"):
        return 0  # the verifier's own session: nothing to check there
    hook_input = json.loads(sys.stdin.read() or "{}")
    message = hook_input.get("last_assistant_message")
    continued = bool(hook_input.get("stop_hook_active"))
    here = False
    if str(os.environ.get("ABRAIN_VERIFY") or "").strip().lower() in ON:
        import verify
        here = not verify.in_background()  # the second look, when it is not hooks/look.py's
    if not isinstance(message, str) or not message.strip() or (continued and not here):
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

    counted = [] if continued else checks.count_mismatches(message, database_of)[:3]
    reasons = ["abrain: " + " | ".join(counted)] if counted else []
    unsearched = [] if continued else settle.unsearched(session_id, bindings, hook_input.get("transcript_path"), "held")
    if unsearched:
        reasons.append(settle.held(unsearched))
    standing = [] if continued else settle.standing(session_id, bindings, hook_input.get("transcript_path"), "held", message)
    if standing:
        reasons.append(settle.pointed(standing, "held"))
    unsaid = [] if continued else [n for n in (unmarked(session_id, c, b, hook_input) for c, b in bindings.items()) if n]
    if unsaid:
        reasons.append(". ".join(unsaid) + ". Then end the turn with a short message that reads alone")
    blocked, notice = verify.check(hook_input, session.session_dir(session_id)) if here else (None, None)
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
