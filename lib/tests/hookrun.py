"""How the tests run a hook, and how they read a pack: both many times.

A hook of Claude Code is a process: it starts, reads its input, answers and ends. A new interpreter costs some 60 ms before the
hook's first line, and the tests start more than a thousand. ``run`` keeps one interpreter per test process, started as Claude Code
starts a hook (``-I -B``), with the standard library loaded and none of abrain's code but the parsed packs; each hook is then a process
of its own, forked from it: its own memory, environment, stdin, stdout, stderr and exit code, and abrain's code loaded anew from the files.
``ABRAIN_TEST_REAL_HOOKS=1`` starts a new interpreter for each hook instead, and ``TestEachHookStarts`` (test_hooks.py) always does, once for
each hook as hooks/hooks.json declares it.
"""

import atexit
import json
import os
import pickle
import subprocess
import sys
import tempfile
import time

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_server = None
_parsed = {}


def parsed_once(load_file):
    """``packyaml.load_file``, or ``session._read_json``, parsed once per state of the file: a file written again is read again. Each
    call gets its own copy, as a new process would."""
    def load(path):
        try:
            stat = os.stat(path)
        except OSError:
            return load_file(path)
        key = (str(path), stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if key not in _parsed:
            _parsed[key] = pickle.dumps(load_file(path), -1)
        return pickle.loads(_parsed[key])
    return load


def run(script, stdin, env, timeout=60):
    """The hook at ``script`` with this input and environment, as ``subprocess.run`` gives it: returncode, stdout, stderr."""
    if os.environ.get("ABRAIN_TEST_REAL_HOOKS") == "1":
        return subprocess.run([sys.executable, "-I", "-B", str(script)], input=stdin, capture_output=True, text=True, env=env, timeout=timeout)
    global _server
    if _server is None or _server.poll() is not None:
        _server = subprocess.Popen([sys.executable, "-I", "-B", os.path.abspath(__file__)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        atexit.register(_stop, _server)
    _server.stdin.write(json.dumps([str(script), stdin, env, os.getcwd(), timeout]) + "\n")
    _server.stdin.flush()
    code, out, err = json.loads(_server.stdout.readline())
    if code is None:
        raise subprocess.TimeoutExpired(str(script), timeout, out, err)
    return subprocess.CompletedProcess(str(script), code, out, err)


def _stop(server):
    server.stdin.close()
    server.stdout.close()
    server.wait()


def _child(script, files, env, folder):
    """The forked process: the hook, from its first line to its exit code."""
    import runpy
    import traceback
    code = 0
    for number, handle in enumerate(files):
        os.dup2(handle.fileno(), number)
    os.chdir(folder)
    os.environ.clear()
    os.environ.update(env)
    time.tzset()
    sys.argv = [script]
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
        if code == 1 and stop.code != 1:
            print(stop.code, file=sys.stderr)
    except BaseException:  # noqa: BLE001  (what an interpreter does with it: the traceback, exit 1)
        traceback.print_exc()
        code = 1
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)


def _serve():
    import signal
    # What the hooks import of the standard library; a module missing here is only imported later, by each hook.
    import argparse, collections, concurrent.futures, contextlib, copy, datetime, difflib, fcntl, hashlib, random, re, runpy, shlex, shutil, traceback, typing, unicodedata, urllib.parse, uuid  # noqa: E401,F401
    from pathlib import Path
    sys.path.insert(0, LIB)
    import packyaml
    sys.path.pop(0)
    packyaml.load_file = parsed_once(packyaml.load_file)
    for pack in sorted((Path(LIB).parent / "packs").glob("*.yaml")):
        packyaml.load_file(pack)
    code = tempfile.TemporaryDirectory()  # abrain's modules, compiled once here and not by each hook; never in the plugin's folder
    sys.dont_write_bytecode, sys.pycache_prefix = False, code.name
    requests, answers = os.fdopen(os.dup(0), "r", encoding="utf-8"), os.fdopen(os.dup(1), "w", encoding="utf-8")
    for line in requests:
        script, stdin, env, folder, timeout = json.loads(line)
        with tempfile.TemporaryFile() as sent, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            sent.write(stdin.encode("utf-8"))
            sent.seek(0)
            pid = os.fork()
            if pid == 0:
                _child(script, (sent, out, err), env, folder)
            ended, status = _wait(pid, timeout)
            if not ended:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            texts = []
            for handle in (out, err):
                handle.seek(0)
                texts.append(handle.read().decode("utf-8"))
            code = None if not ended else -os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)
        answers.write(json.dumps([code] + texts) + "\n")
        answers.flush()


def _wait(pid, timeout):
    import signal
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError()))
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        return True, os.waitpid(pid, 0)[1]
    except TimeoutError:
        return False, 0
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


if __name__ == "__main__":
    _serve()
