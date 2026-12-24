#!/usr/bin/env python3
"""abrain second look, off unless ``ABRAIN_VERIFY=on``: the Stop hook that runs in the background (``asyncRewake``, https://code.claude.com/docs/en/hooks#run-hooks-in-the-background).

On a turn that wrote to the brain or read it, ``lib/verify.py`` compares the reply with what the session fetched or was told while
the person already reads it. Exit code 2 wakes Claude with the finding, read from stderr; the finding names the reply it is about.

- Off, it ends before it imports or reads anything: no transcript, no call.
- A session nobody attends is left to ``hooks/reply.py``, which holds the end of the turn (``verify.in_background``).
- A Claude Code that runs this hook in the foreground, as it does for ``claude -p "..."``, reads the same exit code 2 as a block of the
  stop, and the same text as its reason (https://code.claude.com/docs/en/hooks#exit-code-2-behavior-per-event).
- A look that cannot run wakes nobody: what the person is told waits for their next message (``hooks/prompt.py``), since Claude Code
  shows no message of a background hook.
"""

import os
import sys

if __name__ == "__main__" and str(os.environ.get("ABRAIN_VERIFY") or "").strip().lower() not in ("on", "1", "true", "yes"):
    sys.stdin.buffer.read()  # taken, so that Claude Code never writes to a closed pipe
    sys.exit(0)

import json  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import session  # noqa: E402
import verify  # noqa: E402


def main() -> int:
    if os.environ.get(verify.SENTINEL) or not verify.in_background():
        return 0
    hook_input = json.loads(sys.stdin.read() or "{}")
    if not session.load_bindings()[0]:
        return 0
    folder = session.session_dir(str(hook_input.get("session_id") or ""))
    finding, notice = verify.check(hook_input, folder, background=True)
    if notice:
        verify.keep_notice(folder, notice)
    if finding:
        sys.stderr.write(finding)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        sys.stderr.write("abrain: the second look failed (%s: %s)\n" % (type(error).__name__, error))
        sys.exit(1)
