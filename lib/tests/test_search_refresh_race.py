"""The search server's refresh race.

Several sessions refresh from the one rotating OAuth token. Real processes, a fake token endpoint on
127.0.0.1 that refuses a refresh token once it has been used, and a file standing in for the Keychain
item: no call reaches Notion and the real item (abrain-notion-search) is never touched."""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import fixtures  # noqa: F401  (puts lib/ on the path)

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "servers"))
import notion_search as ns  # noqa: E402

WORKER = Path(__file__).resolve().parent / "refresh_worker.py"


class RotatingEndpoint(http.server.BaseHTTPRequestHandler):
    """A token endpoint that rotates: a refresh token works once, then is refused (invalid_grant)."""
    state = None

    def log_message(self, *args):
        pass

    def do_POST(self):
        form = dict(ns.urllib.parse.parse_qsl(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()))
        state = self.state
        with state["lock"]:
            known = form.get("refresh_token") in state["valid"]
            if known:
                state["valid"].discard(form["refresh_token"])
                state["count"] += 1
                number = state["count"]
                state["valid"].add("r%d" % number)
            else:
                state["refused"] += 1
        time.sleep(0.3)  # a slow network: the window in which a second session leaves
        body = json.dumps({"access_token": "a%d" % number, "expires_in": 3600, "refresh_token": "r%d" % number} if known
                          else {"error": "invalid_grant"}).encode()
        self.send_response(200 if known else 400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class RaceCase(unittest.TestCase):
    def setUp(self):
        RotatingEndpoint.state = {"lock": threading.Lock(), "valid": {"r0"}, "count": 0, "refused": 0}
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RotatingEndpoint)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.endpoint = "http://127.0.0.1:%d/token" % self.httpd.server_address[1]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.item = self.folder / "item.json"
        self.item.write_text(json.dumps({"refresh_token": "r0", "client_id": "c", "token_endpoint": self.endpoint}), encoding="utf-8")

    def workers(self, count, fail_puts=0):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}
        env["ABRAIN_SEARCH_LOCK_DIR"] = str(self.folder / "locks")
        start = time.time() + 1.5
        procs = [subprocess.Popen([sys.executable, "-I", "-B", str(WORKER), str(ROOT), str(self.item), self.endpoint, str(start), str(fail_puts)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) for _ in range(count)]
        outs = []
        for proc in procs:
            out, err = proc.communicate(timeout=120)
            self.assertTrue(out.strip(), err)
            outs.append(json.loads(out.strip().splitlines()[-1]))
        return outs

    def stored(self):
        return json.loads(self.item.read_text("utf-8"))


class TestRealProcessesRefreshingAtOnce(RaceCase):
    def test_four_processes_refreshing_in_the_same_second_all_get_a_token(self):
        outs = self.workers(4)
        self.assertEqual([o["ok"] for o in outs], [True] * 4, outs)
        state = RotatingEndpoint.state
        self.assertEqual(state["refused"], 0, "Notion refused a refresh token that another session had already used")
        self.assertIn(self.stored()["refresh_token"], state["valid"], "the stored refresh token is dead")

    def test_a_session_that_finds_the_token_already_rotated_uses_it_and_does_not_refresh(self):
        self.workers(4)
        self.assertEqual(RotatingEndpoint.state["count"], 1)  # one rotation served all four

    def test_a_write_back_the_keychain_refuses_once_is_retried_and_the_item_stays_alive(self):
        outs = self.workers(1, fail_puts=1)  # security exit 45 on the first write
        self.assertTrue(outs[0]["ok"], outs)
        self.assertIn(self.stored()["refresh_token"], RotatingEndpoint.state["valid"])
        self.assertFalse(outs[0]["warning"])  # the retry worked, nothing to say

    def test_a_write_back_that_keeps_failing_is_said(self):
        outs = self.workers(1, fail_puts=99)
        self.assertTrue(outs[0]["ok"], outs)  # this session has its access token
        self.assertTrue(outs[0]["warning"], "the failed write-back was not reported")


class TestTheAnswerSaysSo(unittest.TestCase):
    def test_a_failed_write_back_is_in_the_search_answer(self):
        class Failing(ns.MemoryStore):
            def put(self, account, value):
                raise ns.NoStore("the Keychain refused the token (security exited 45)")

        binding = fixtures.company_binding(workspace_id=fixtures.new_id("5e5e"), parent_page_id=fixtures.new_id("5f5f"))
        store = Failing()
        store.items[ns.checks.normalize_id(binding["workspace_id"])] = {"refresh_token": "r0", "client_id": "c", "token_endpoint": "https://x/token"}

        def http(method, url, headers=None, data=None, timeout=60):
            if url.endswith("/token"):
                return 200, {}, json.dumps({"access_token": "a1", "expires_in": 3600, "refresh_token": "r1"}).encode()
            message = json.loads(data)
            if message.get("id") is None:
                return 202, {}, b""
            result = {} if message["method"] == "initialize" else {"content": [{"type": "text", "text": "{}"}]}
            return 200, {"mcp-session-id": "s"}, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode()

        server = ns.Server(store, {fixtures.COMPANY: binding}, http)
        with mock.patch.object(ns.time, "sleep"), tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"ABRAIN_SEARCH_LOCK_DIR": folder}):
            result = server.call("notion-search", {"query": "x"})
        text = " ".join(c.get("text", "") for c in result["content"])
        self.assertFalse(result.get("isError"), text)
        self.assertIn("could not save", text)
        self.assertIn("login --connection", text)


if __name__ == "__main__":
    unittest.main()
