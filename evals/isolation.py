#!/usr/bin/env python3
"""The evaluation's own two hooks, passed to every session it starts with ``--settings``.

``PreToolUse`` on ``Read``: a file is read only under a folder named in this script's arguments, or
among the large results Claude Code saved for this very session. Everything else is refused, the
fixture, the cases, the runner's folder, earlier runs' answers and transcripts and the person's own
files among them. A list of what may be read, not of what may not.

``InstructionsLoaded``: each instruction file Claude Code loads is written to ``EVAL_LOADED_LOG``. A
session's start event does not list them, and a run that loaded one is not counted.
"""

from __future__ import annotations

import json
import os
import sys


def within(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(os.path.join(root, ""))


def may_read(event: dict, roots: list) -> bool:
    path = str((event.get("tool_input") or {}).get("file_path") or "")
    if not path:
        return False
    path = os.path.join(str(event.get("cwd") or os.sep), os.path.expanduser(path))
    # A result too large for the context is saved beside the session's transcript, to be read from there.
    transcript = str(event.get("transcript_path") or "")
    saved = [os.path.join(transcript[:-len(".jsonl")], "tool-results")] if transcript.endswith(".jsonl") else []
    return any(within(path, root) for root in list(roots) + saved)


def main(roots: list) -> int:
    event = json.load(sys.stdin)
    if event.get("hook_event_name") == "InstructionsLoaded":
        with open(os.environ["EVAL_LOADED_LOG"], "a", encoding="utf-8") as log:
            log.write(json.dumps(str(event.get("file_path") or "")) + "\n")
        return 0
    allowed = may_read(event, roots)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow" if allowed else "deny",
                                             "permissionDecisionReason": "" if allowed else "This file is outside what this session may read."}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as error:  # exit 2 blocks the call: a gate that fails lets nothing through
        print("abrain evaluation: %s" % error, file=sys.stderr)
        sys.exit(2)
