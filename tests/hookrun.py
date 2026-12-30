"""A hook asked as its host asks it: the command its own hook file holds, the event on standard input. The first call of each command, and any with
an environment of its own, starts it as the host does; the others run the same script in a copy of this process, which saves the start of Python.

``ask(host, payload)`` gives the answers of the hooks this event starts, silence left out; ``verdict(host, payload)`` what becomes of a call."""

import json
import os
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = {"claude": "hooks/hooks.json", "codex": "hooks/codex.json"}
HOSTS = tuple(FILES)
_started = set()  # the commands started once as the host does


def environment(host, project=None, **more):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "PLUGIN", "ABRAIN"))}
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    env["PLUGIN_ROOT" if host == "codex" else "CLAUDE_PLUGIN_ROOT"] = str(ROOT)
    if host == "claude" and project:
        env["CLAUDE_PROJECT_DIR"] = str(project)
    return dict(env, **more)


def copied(command, text, env):
    """The script of a command, run in a copy of this process: the same input, arguments, environment and exit."""
    line = command if isinstance(command, str) else shlex.join(command)
    words = shlex.split(line.replace("${PLUGIN_ROOT}", str(ROOT)).split(" || ")[0])[3:]  # after « python3 -I -B »
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        given.write(text.encode("utf-8"))
        given.seek(0)
        child = os.fork()
        if not child:
            code = 1
            try:
                for n, file in enumerate((given, out, err)):
                    os.dup2(file.fileno(), n)
                sys.stdin, sys.stdout, sys.stderr = open(0, encoding="utf-8"), open(1, "w", encoding="utf-8"), open(2, "w", encoding="utf-8")
                os.environ.clear()
                os.environ.update(env)
                sys.argv = words
                runpy.run_path(words[0], run_name="__main__")
                code = 0
            except BaseException:  # noqa: BLE001  (as an interpreter does: the error is told, and the exit is 1)
                traceback.print_exc()
            finally:
                sys.stdout.flush()
                sys.stderr.flush()
                os._exit(code)
        code = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
        said = [file.seek(0) or file.read().decode("utf-8") for file in (out, err)]
    return subprocess.CompletedProcess(command, 2 if code and " || exit 2" in line else code, *said)


def run(host, payload, project=None, **env):
    """[(the hook, its process once done)] for each hook this event starts. A payload given as text is sent as it is, for the event and tool of ``env["_as"]``."""
    ended, seen = [], env.pop("_as", payload)
    for group in json.loads((ROOT / FILES[host]).read_text(encoding="utf-8"))["hooks"].get(seen["hook_event_name"], []):
        if not re.search(group.get("matcher") or "", seen.get("tool_name") or seen.get("source") or ""):
            continue
        for hook in group["hooks"]:
            if host == "claude":  # started directly, with no shell
                command, shell = [part.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)) for part in [hook["command"]] + hook["args"]], False
            else:  # Codex reads no « args »
                command, shell = hook["command"], True
            text = payload if isinstance(payload, str) else json.dumps(payload)
            if str(command) in _started and "PATH" not in env and hasattr(os, "fork"):
                ended.append((hook, copied(command, text, environment(host, project, **env))))
                continue
            _started.add(str(command))
            try:
                ended.append((hook, subprocess.run(command, shell=shell, input=text, capture_output=True, text=True, cwd=seen.get("cwd"),
                                                   env=environment(host, project, **env), timeout=hook["timeout"])))
            except FileNotFoundError as error:  # Claude Code finds no such program
                ended.append((hook, subprocess.CompletedProcess(command, 127, "", str(error))))
    return ended


def ask(host, payload, project=None, **env):
    """[what each hook of the event answers, read as the host reads it]; fails on an error or on any text that is not one JSON object."""
    answers = []
    for _hook, done in run(host, payload, project, **env):
        if done.returncode or done.stderr:
            raise AssertionError("exit %d: %s" % (done.returncode, done.stderr))
        if done.stdout:
            answers.append(json.loads(done.stdout))
    return answers


def verdict(host, payload, project=None, **env):
    """(« passes », « asks » or « refused », the reason) for a call about to be made, as both hosts were seen to take it: Claude Code goes on after
    a failure unless the hook has ``onFailure``, Codex unless the exit is 2; on Codex a question, or a key it does not know, lets the call through."""
    found = ("passes", "")
    for hook, done in run(host, payload, project, **env):
        if done.returncode:
            if done.returncode == 2 or host == "claude" and hook.get("onFailure") == "block":
                return "refused", done.stderr
        elif done.stdout:
            answer = json.loads(done.stdout)
            said = answer["hookSpecificOutput"]
            if set(answer) != {"hookSpecificOutput"} or set(said) != {"hookEventName", "permissionDecision", "permissionDecisionReason"} or said["hookEventName"] != "PreToolUse":
                raise AssertionError("an answer a host does not take: %s" % done.stdout)
            if said["permissionDecision"] == "deny":
                return "refused", said["permissionDecisionReason"]
            if said["permissionDecision"] != "ask" or host == "codex":
                raise AssertionError("not for %s: %s" % (host, done.stdout))
            found = ("asks", said["permissionDecisionReason"])
    return found


def repository(text=None, file="AGENTS.md", git=True):
    """A folder of its own, a repository unless told otherwise, with this text in this file."""
    folder = Path(tempfile.mkdtemp(prefix="repo-")).resolve()
    if git:
        (folder / ".git").mkdir()
    if text is not None:
        (folder / file).write_text(text, encoding="utf-8")
    return folder
