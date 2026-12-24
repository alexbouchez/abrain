"""A Codex session with no account, for the tests of ``test_codex.py``.

The real ``codex`` command runs in a home folder of its own (``HOME`` and ``CODEX_HOME``), so that
nothing of the person's Codex is read or written. Its model is a small server on this machine that
plays a script: each answer of the script is a message, or a call of a tool. What Codex sends to
the model is kept (``requests``), so a test reads there what a session was given: the skills, the
start-up text, the tools, and what became of each call. Notion is ``fake_notion_mcp.py``.
Standard library only.
"""

import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODEX = shutil.which("codex")


def message(text):
    return {"type": "message", "role": "assistant", "id": "msg", "content": [{"type": "output_text", "text": text}]}


def code(javascript):
    """A call of ``exec``: most Codex models call the other tools from JavaScript (« code mode »)."""
    return {"type": "custom_tool_call", "name": "exec", "input": javascript}


def call(name, arguments, namespace=None):
    item = {"type": "function_call", "name": name, "arguments": json.dumps(arguments)}
    if namespace:
        item["namespace"] = namespace
    return item


class Model:
    """The scripted model: one item of the script per request, then a closing message."""

    def __init__(self):
        self.script, self.requests, self._lock = [], [], threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length") or 0))
                with outer._lock:
                    outer.requests.append(json.loads(body))
                    count = len(outer.requests)
                    item = outer.script.pop(0) if outer.script else message("Done.")
                if item["type"].endswith("_call"):
                    item = dict(item, call_id="call-%d" % count)
                events = [{"type": "response.created", "response": {"id": "resp-%d" % count}},
                          {"type": "response.output_item.done", "item": item},
                          {"type": "response.completed", "response": {"id": "resp-%d" % count, "usage": {
                              "input_tokens": 0, "input_tokens_details": None, "output_tokens": 0,
                              "output_tokens_details": None, "total_tokens": 0}}}]
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for event in events:
                    self.wfile.write(("event: %s\ndata: %s\n\n" % (event["type"], json.dumps(event))).encode("utf-8"))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/v1" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class CodexHost:
    def __init__(self, base, connections=()):
        self.base = Path(base).resolve()
        self.home, self.project = self.base / "home", self.base / "project"
        self.codex_home, self.state = self.home / ".codex", self.base / "state"
        self.bindings = self.home / ".config" / "abrain"  # the default folder: Codex asks for no setting
        for folder in (self.codex_home, self.project, self.bindings):
            folder.mkdir(parents=True)
        self.calls = self.base / "notion-calls.jsonl"
        self.model = Model()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN", "CODEX", "OPENAI", "PLUGIN"))}
        self.env.update(HOME=str(self.home), CODEX_HOME=str(self.codex_home), ABRAIN_STATE_DIR=str(self.state))
        config = ['model = "scripted"', 'model_provider = "scripted"', 'approval_policy = "never"', "",
                  "[model_providers.scripted]", 'name = "scripted"', 'base_url = "%s"' % self.model.url, 'wire_api = "responses"',
                  "requires_openai_auth = false", "request_max_retries = 0", "stream_max_retries = 0", ""]
        for name in connections:
            config += ["[mcp_servers.%s]" % name, "command = %s" % json.dumps(sys.executable),
                       "args = %s" % json.dumps([str(HERE / "fake_notion_mcp.py")]),
                       'default_tools_approval_mode = "approve"', "[mcp_servers.%s.env]" % name,
                       "FAKE_NOTION_LOG = %s" % json.dumps(str(self.calls)),
                       "FAKE_NOTION_STATE = %s" % json.dumps(str(self.base / "notion-state.json")), ""]
        (self.codex_home / "config.toml").write_text("\n".join(config), encoding="utf-8")

    def close(self):
        self.model.close()

    def codex(self, *args, timeout=120):
        return subprocess.run([CODEX] + list(args), capture_output=True, text=True, env=self.env, cwd=str(self.project),
                              stdin=subprocess.DEVNULL, timeout=timeout)

    def install(self, source):
        for args in (("plugin", "marketplace", "add", str(source)), ("plugin", "add", "abrain@alexbouchez")):
            done = self.codex(*args)
            if done.returncode:
                raise AssertionError("codex %s: %s%s" % (" ".join(args), done.stdout, done.stderr))

    def session(self, prompt, script=(), resume=None, model=None, trusted=True):
        """One ``codex exec`` turn. Returns the requests it sent to the model. ``trusted``: the
        plugin's hooks run, as they do once a person has trusted them under ``/hooks``."""
        self.model.script, first = list(script), len(self.model.requests)
        args = ["exec"] + (["resume", resume] if resume else []) + [
            "--skip-git-repo-check", "--json"] + (["--dangerously-bypass-hook-trust"] if trusted else []) + (
            ["-m", model] if model else []) + [prompt]
        done = self.codex(*args)
        self.last = done
        return self.model.requests[first:]

    def thread(self):
        for line in self.last.stdout.splitlines():
            if line.startswith("{") and json.loads(line).get("type") == "thread.started":
                return json.loads(line)["thread_id"]
        return None

    def notion_calls(self):
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text(encoding="utf-8").splitlines()]


def texts(request):
    """Every text the model was given in a request, joined."""
    out = [request.get("instructions") or ""]
    for item in request.get("input") or []:
        content = item.get("content")
        if isinstance(content, str):
            out.append(content)
        for block in content if isinstance(content, list) else []:
            out.append(block.get("text") or "")
    return "\n".join(out)


def outputs(request):
    """call id -> what the model was told of that call."""
    found = {}
    for item in request.get("input") or []:
        if item.get("type") in ("function_call_output", "custom_tool_call_output"):
            value = item.get("output")
            found[item["call_id"]] = value if isinstance(value, str) else json.dumps(value)
    return found
