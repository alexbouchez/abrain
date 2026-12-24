#!/usr/bin/env python3
"""abrain evaluation: stands in for the verifier's command (``ABRAIN_VERIFY_COMMAND``).

Runs the plugin's own command unchanged on the same prompt and appends its JSON result (tokens,
cost, seconds) to ``EVAL_VERIFY_LOG``: the check's model is another session, so the measured
session's usage does not count it. Its output, its errors and its exit code pass through."""

import json
import os
import shutil
import subprocess
import sys
import time

COMMAND = [shutil.which("claude") or "claude", "-p", "--safe-mode", "--model", "sonnet", "--tools", "", "--strict-mcp-config",
           "--no-session-persistence", "--output-format", "json"]

if __name__ == "__main__":
    prompt = sys.stdin.read()
    began = time.time()
    done = subprocess.run(COMMAND, input=prompt, capture_output=True, text=True)
    try:
        out = json.loads(done.stdout)
    except ValueError:
        out = {"raw": done.stdout[:500]}
    with open(os.environ["EVAL_VERIFY_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps({"seconds": round(time.time() - began, 1), "prompt_chars": len(prompt), "code": done.returncode, "out": out}) + "\n")
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    sys.exit(done.returncode)
