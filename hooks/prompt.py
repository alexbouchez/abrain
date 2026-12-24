#!/usr/bin/env python3
"""abrain prompt hook (UserPromptSubmit): closes a command's run, then points at the entity pages
the prompt names.

UserPromptSubmit fires on every prompt, and on the turns Claude Code starts on its own
(https://code.claude.com/docs/en/hooks#hook-lifecycle), so this script stays small and imports
nothing of the plugin but ``lib/reflex.py``, which imports nothing of it either:

- A command's run (``lib/runs.py``) lasts the turn that typed it: the next prompt closes it, so
  that a later read in the session is not answered as part of an old run (an old /abrain:open's
  list, an old build's next call). The run's file is renamed, never deleted. This comes first,
  whatever follows.
- What a second look that could not run has to say (``lib/verify.py``, ``keep_notice``): it ran in the background, whose messages
  Claude Code does not show, so the person reads it here, once, as ``systemMessage``.
- Push-based context, GBrain's retrieval reflex (``lib/reflex.py``): when the prompt names an
  entity page of this machine's alias table, one line of fact per page, at most three, each page
  once per session, as ``additionalContext`` "alongside the submitted prompt"
  (https://code.claude.com/docs/en/hooks#add-context-for-claude). Nothing is printed otherwise, nor
  for a typed command, nor with ``ABRAIN_REFLEX=off``. No Notion call: the table is local. Each line
  given is logged as one JSON line in the session's ``reflex.jsonl`` (the canary, ``reflex.canary_file``):
  additionalContext leaves no transcript entry.

The state folder is computed as ``lib/session.py`` computes it (``state_root``, ``session_dir``),
without importing it, so that a prompt costs one small process only; a test checks that the two
agree.
"""

import json
import os
import re
import sys
import tempfile


def state_root(env=None):
    env = os.environ if env is None else env
    root = env.get("ABRAIN_STATE_DIR")
    if root:
        return os.path.expanduser(root)
    try:
        user = str(os.getuid())
    except AttributeError:  # Windows
        user = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("USERNAME", "user"))
    return os.path.join(tempfile.gettempdir(), "abrain-" + user)


def session_folder(session_id, env=None):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(session_id or "no-session"))[:128] or "no-session"
    return os.path.join(state_root(env), "sessions", safe)


def run_file(session_id, env=None):
    return os.path.join(session_folder(session_id, env), "run", "run.json")


def look_notice(session_id, env=None):
    """What a background look left for the person, taken out of its file so that it is said once."""
    path = os.path.join(session_folder(session_id, env), "verify-notice.txt")
    if not os.path.exists(path):
        return ""
    taken = "%s.%d" % (path, os.getpid())
    os.replace(path, taken)
    with open(taken, "r", encoding="utf-8") as handle:
        text = handle.read().strip()
    os.unlink(taken)
    return text


def pointer_text(hook_input, env=None):
    env = os.environ if env is None else env
    if str(env.get("ABRAIN_REFLEX") or "").strip().lower() in ("off", "0", "false", "no"):
        return ""  # switched off: not even the table is read
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
    import reflex  # noqa: E402  (standard library only)
    from pathlib import Path
    return reflex.pointers(str(hook_input.get("prompt") or ""), Path(state_root(env)),
                           Path(session_folder(str(hook_input.get("session_id") or ""), env)), env)


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    path = run_file(str(hook_input.get("session_id") or ""))
    if os.path.exists(path):
        os.replace(path, path[:-len("run.json")] + "closed-run.json")
    out = {}
    notice = look_notice(str(hook_input.get("session_id") or ""))
    if notice:
        out["systemMessage"] = notice
    text = pointer_text(hook_input)
    if text:
        out["hookSpecificOutput"] = {"hookEventName": "UserPromptSubmit", "additionalContext": text}
    if out:
        sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        sys.stderr.write("abrain: the prompt hook failed (%s: %s)\n" % (type(error).__name__, error))
        sys.exit(1)
