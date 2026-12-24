"""The plugin's search server (servers/notion_search.py): Notion's keyword search and
AI search as the signed-in person, the token kept in the macOS Keychain.

Everything runs against a fake of Notion's hosted MCP server on 127.0.0.1 and an in-memory or
mocked token store: no call reaches Notion, the real Keychain is never touched, no browser opens.
Every id here is invented."""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from fixtures import COMPANY, PERSONAL, new_id  # noqa: F401  (puts lib/ on the path)
import fixtures  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "servers"))
import notion_search as ns  # noqa: E402

REFRESH, ROTATED, ACCESS = "ref-1111", "ref-2222", "acc-3333"
WORKSPACES = {COMPANY: new_id("3c3c"), PERSONAL: new_id("3d3d")}


def company_binding():
    return fixtures.company_binding(workspace_id=WORKSPACES[COMPANY], parent_page_id=new_id("4c4c"))


def personal_binding():
    return fixtures.personal_binding(workspace_id=WORKSPACES[PERSONAL], parent_page_id=new_id("4d4d"))


class FakeNotion(http.server.BaseHTTPRequestHandler):
    """A fake of Notion's hosted MCP server and its token endpoint."""
    protocol_version = "HTTP/1.1"
    seen = None  # set per test: {"calls": [], "auth": [], "tokens": [], "refuse_ai": False}

    def log_message(self, *args):
        pass

    def _send(self, code, obj, headers=None, sse=False):
        body = (("event: message\ndata: " + json.dumps(obj) + "\n\n") if sse else json.dumps(obj)).encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/event-stream" if sse else "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/token":
            self.seen["tokens"].append(raw.decode())
            return self._send(200, {"access_token": ACCESS, "expires_in": 3600, "refresh_token": ROTATED})
        message = json.loads(raw)
        self.seen["auth"].append(self.headers.get("Authorization"))
        method, ident = message.get("method"), message.get("id")
        if ident is None:
            return self._send(202, {})
        if method == "initialize":
            return self._send(200, {"jsonrpc": "2.0", "id": ident, "result": {"protocolVersion": "2025-06-18", "capabilities": {}}},
                              {"Mcp-Session-Id": "s1"})
        params = message["params"]
        self.seen["calls"].append(params)
        if params["name"] == "notion-ai-search" and self.seen.get("refuse_ai"):
            return self._send(200, {"jsonrpc": "2.0", "id": ident, "result": {"content": [{"type": "text", "text": "tool not available"}], "isError": True}},
                              sse=True)
        kind = "ai_search" if params["name"] == "notion-ai-search" else "workspace_search"
        text = self.seen.get("text") or json.dumps({"type": kind, "results": self.seen.get("results") or [{"title": "Example", "url": "https://app.notion.com/p/" + "a" * 32}]})
        result = {"content": [{"type": "text", "text": text}]}
        if self.seen.get("structured"):  # Notion's hosted search also sends the JSON as structuredContent (observed on 07-12-2026)
            result["structuredContent"] = json.loads(text)
        return self._send(200, {"jsonrpc": "2.0", "id": ident, "result": result}, sse=True)


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeNotion)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.upstream = "http://127.0.0.1:%d/mcp" % cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def setUp(self):
        FakeNotion.seen = {"calls": [], "auth": [], "tokens": [], "refuse_ai": False}
        patcher = mock.patch.object(ns, "UPSTREAM", self.upstream)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.bindings = {COMPANY: company_binding(), PERSONAL: personal_binding()}
        self.store = ns.MemoryStore()
        self.account = ns.checks.normalize_id(self.bindings[COMPANY]["workspace_id"])
        self.store.put(self.account, {"refresh_token": REFRESH, "client_id": "c1", "token_endpoint": self.upstream.rsplit("/", 1)[0] + "/token"})
        self.server = ns.Server(self.store, self.bindings)

    def text(self, result):
        return " ".join(c.get("text", "") for c in result.get("content") or [])


class TestTheTools(ServerCase):
    def test_two_short_tools_listed_without_reaching_notion(self):
        listed = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        self.assertEqual([t["name"] for t in listed], ["notion-search", "notion-ai-search"])
        for tool in listed:
            # Both load into every session's context; Claude Code cuts an upfront tool's description at 4,096 characters.
            self.assertLess(len(json.dumps(tool)), 1500, tool["name"])
            self.assertEqual(tool["inputSchema"]["required"], ["query"])
            # The bound workspace is named by `connection`, never by `workspace`, a key Notion's hosted notion-fetch accepts and
            # its server reads (workspace_not_connected). A search of the whole workspace needs no declared reason.
            self.assertIn("connection", tool["inputSchema"]["properties"])
            for gone in ("workspace", "whole_workspace"):
                self.assertNotIn(gone, tool["inputSchema"]["properties"])
        self.assertEqual(FakeNotion.seen["calls"], [])
        self.assertEqual(FakeNotion.seen["auth"], [])

    def test_a_keyword_search_in_another_language_points_to_the_ai_search(self):
        """Asked in French about a row with an English title, a session that searches by keyword in
        French finds nothing. A keyword search matches words; the AI search matches meaning, in any
        language: said as what each tool does, not as an order."""
        listed = {t["name"]: t for t in self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
        self.assertIn("It matches words: a page that says it in other words or another language is found by notion-ai-search.",
                      listed["notion-search"]["description"])
        self.assertIn("match by meaning, in any language, even in other words.", listed["notion-ai-search"]["description"])

    def test_each_tool_says_it_is_the_plugins(self):
        """Two tools are named `notion-search`, this server's and the person's connection's. A small
        model often sends a search to the connection's tool with this server's argument (refused:
        "search.workspace should be not present"), or a fetch to this server, which has none ("No such
        tool available"). Each tool says what it is and where a page is read. It does not order which
        of the two tools to use, and names no argument beside notion-fetch, the likeliest way the
        plugin's argument reaches Notion's fetch."""
        listed = {t["name"]: t for t in self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
        search, ai = listed["notion-search"]["description"], listed["notion-ai-search"]["description"]
        self.assertTrue(search.startswith("abrain's keyword search of a bound Notion workspace (this plugin's own server, beside the "
                                          "connection's notion-search):"), search[:200])
        self.assertTrue(ai.startswith("abrain's AI search of a bound Notion workspace (this plugin's own server):"), ai[:200])
        for text in (search, ai):
            self.assertIn("(mcp__<connection>__notion-fetch; this server has none).", text)
            for gone in ("use it, not", "takes no workspace", "workspace set to", "with workspace", "connection set to"):
                self.assertNotIn(gone, text)
        for tool in listed.values():
            self.assertLess(len(json.dumps(tool)), 1500, tool["name"])  # both load into every session's context (see above)
        import starttext
        self.assertNotIn("this plugin's own server", starttext._SESSION_ORDERS)  # costs the start-up text nothing

    def test_each_tool_states_its_scope_and_gives_no_order(self):
        """Each tool says what a restricted and an unrestricted search cover, and nothing about when one
        may be made."""
        listed = {t["name"]: t for t in self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
        for name in ("notion-search", "notion-ai-search"):
            tool = listed[name]
            text = tool["description"]
            with self.subTest(name):
                self.assertIn("With neither data_source_url nor page_url it covers the whole workspace.", text)
                self.assertEqual(tool["inputSchema"]["properties"]["data_source_url"]["description"], "Restricts it to one database: collection://<id>.")
                self.assertEqual(tool["inputSchema"]["properties"]["page_url"]["description"],
                                 "Restricts it to one page and the pages under it: its URL or id.")
                for gone in ("Restricted to a database, it also returns", "only when", "only with", "must", "never", "reason", "use it"):
                    self.assertNotIn(gone, text)

    def test_each_tool_says_what_a_highlight_is(self):
        """Without it, a session takes values from search highlights and never fetches the row. Said as
        a fact about the result (a highlight is an excerpt; the whole page and a row's properties come
        from a fetch), not as an order to fetch. With the evidence contract on, it also says what a
        highlight drops (cut short, without its page mentions); off, the shorter sentence."""
        for env, ending in (({ns.CONTRACT_SWITCH: "off"}, "A highlight is an excerpt; a page's whole text and a row's properties come from a fetch "
                                                          "(the connection's notion-fetch)."),
                            ({}, "A highlight is an excerpt, cut short and without its page mentions; a page's whole text and a row's "
                                 "properties come from a fetch (mcp__<connection>__notion-fetch; this server has none).")):
            with mock.patch.dict(os.environ, env):
                if not env:
                    os.environ.pop(ns.CONTRACT_SWITCH, None)
                listed = {t["name"]: t for t in self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
            for name in ("notion-search", "notion-ai-search"):
                text = listed[name]["description"]
                with self.subTest(name, env=env):
                    self.assertTrue(text.endswith(ending), text[-200:])
                    self.assertNotIn("a current value is read on its subject's row", text)
        for tool in listed.values():
            self.assertLess(len(tool["description"]), 4096)  # Claude Code's cap on an upfront tool's description
            # (https://code.claude.com/docs/en/mcp#for-mcp-server-authors); the server is alwaysLoad

    def test_a_search_runs_as_the_person_and_keeps_the_rotated_token(self):
        result = self.server.call("notion-search", {"query": "day rate", "connection": COMPANY, "data_source_url": "collection://x"})
        self.assertFalse(result.get("isError"), result)
        self.assertIn("workspace_search", self.text(result))
        sent = FakeNotion.seen["calls"][-1]
        self.assertEqual(sent, {"name": "notion-search", "arguments": {"query": "day rate", "data_source_url": "collection://x", "page_size": 10}})
        self.assertIn("Bearer " + ACCESS, FakeNotion.seen["auth"])
        self.assertIn("refresh_token=" + REFRESH, FakeNotion.seen["tokens"][0])
        self.assertEqual(self.store.get(self.account)["refresh_token"], ROTATED)  # Notion rotates it: the next session needs the new one

    def test_ai_search_is_forwarded_as_chosen(self):
        result = self.server.call("notion-ai-search", {"query": "how do we bill a second round", "connection": COMPANY, "page_size": 50})
        self.assertIn("ai_search", self.text(result))
        # neither page_size nor the connection name reaches Notion
        self.assertEqual(FakeNotion.seen["calls"][-1], {"name": "notion-ai-search", "arguments": {"query": "how do we bill a second round"}})

    def test_ai_search_refused_falls_back_to_keyword_search_and_says_so(self):
        FakeNotion.seen["refuse_ai"] = True
        result = self.server.call("notion-ai-search", {"query": "x", "connection": COMPANY, "page_url": "p1"})
        self.assertFalse(result.get("isError"), result)
        self.assertEqual([c["name"] for c in FakeNotion.seen["calls"]], ["notion-ai-search", "notion-search"])
        self.assertEqual(FakeNotion.seen["calls"][-1]["arguments"], {"query": "x", "page_url": "p1", "page_size": 10})
        self.assertTrue(result["content"][0]["text"].startswith("notion-ai-search was refused by Notion (tool not available): these results come "
                                                               "from keyword search"))
        self.assertIn("workspace_search", self.text(result))

    def test_not_signed_in_says_how_and_sends_nothing(self):
        result = self.server.call("notion-search", {"query": "x", "connection": PERSONAL, "data_source_url": "collection://x"})
        self.assertTrue(result["isError"])
        self.assertIn("is not signed in", self.text(result))
        self.assertIn("login --connection %s" % PERSONAL, self.text(result))
        self.assertEqual(FakeNotion.seen["calls"], [])

    def test_the_workspace_is_named_when_two_are_bound(self):
        self.assertIn("name the workspace (connection: %s or %s)." % tuple(sorted((COMPANY, PERSONAL))),
                      self.text(self.server.call("notion-search", {"query": "x"})))
        self.assertIn("no workspace is bound under the connection name 'elsewhere'",
                      self.text(self.server.call("notion-search", {"query": "x", "connection": "elsewhere"})))
        alone = ns.Server(self.store, {COMPANY: self.bindings[COMPANY]})
        self.assertFalse(alone.call("notion-search", {"query": "x", "data_source_url": "collection://x"}).get("isError"))
        self.assertTrue(self.server.call("notion-fetch", {"id": "x"})["isError"])  # nothing else is forwarded


# The descriptions without the evidence contract: switched off, the tools must give exactly these.
BEFORE_CONTRACT = {
    "notion-search": "abrain's keyword search of a bound Notion workspace (this plugin's own server, beside the connection's notion-search): as "
                     "the signed-in person, Notion applying their rights, the pages and rows whose words match, with titles, URLs and highlights. "
                     "With neither data_source_url nor page_url it covers the whole workspace. It matches words: a page that says it in other "
                     "words or another language is found by notion-ai-search. A highlight is an excerpt; a page's whole text and a row's "
                     "properties come from a fetch (the connection's notion-fetch).",
    "notion-ai-search": "abrain's AI search of a bound Notion workspace (this plugin's own server): as the signed-in person, the pages that "
                        "match by meaning, in any language, even in other words. With neither data_source_url nor page_url it covers the whole "
                        "workspace. Notion keeps it for compatibility only; when Notion refuses it, the result comes from keyword search and "
                        "says so. A highlight is an excerpt; a page's whole text and a row's properties come from a fetch (the connection's "
                        "notion-fetch).",
}


def url_of(ident):
    return "https://app.notion.com/p/%s?pvs=204" % ns.checks.normalize_id(ident)


class TestTheEvidenceContract(ServerCase):
    """The evidence contract (GBrain's name, RETRIEVAL L150-L159 at 555ccfb): the answer says which
    search ran and what kind of page each hit is, and the tools say what a highlight drops.
    Notion's hits carry ``path`` (titles) and, on a database row only,
    ``parent_data_source_url``; so a row's kind is read against the binding's ids, and a page
    under a page is only "page". Information, never a restraint: nothing is dropped or
    reordered, Notion's keys and its ``type`` stay."""

    def hits(self):
        dbs = self.bindings[COMPANY]["databases"]
        wiki = self.bindings[COMPANY]["pages"]["wiki"]["data_source_id"]

        def row(title, source, path):
            ident = new_id("6b6b")
            return {"id": ident, "title": title, "url": url_of(ident), "type": "page", "highlight": "x **y**",
                    "timestamp": "2026-12-01T00:00:00.000Z", "path": path, "verification": {"state": "unverified"},
                    "parent_data_source_url": "collection://%s" % source}
        history, block = new_id("6d6d"), new_id("6e6e")
        return [row("Marlow Bakery", dbs["Organizations"]["data_source_id"], "Organizations"),
                row("Day rate 2026", dbs["Decisions"]["data_source_id"], "Data foundation / Decisions"),
                row("Kick-off held", dbs["Memory"]["data_source_id"], "Memory"),               # an older binding's name: the pack's present one
                row("Send the note", dbs["Tasks"]["data_source_id"], "Tasks"),
                row("How we bill", wiki, "Company wiki"),
                row("Elsewhere", new_id("6c6c"), "Another database"),
                {"id": history, "title": "History — Marlow Bakery (1)", "url": url_of(history), "type": "page", "highlight": "",
                 "timestamp": "x", "path": "Organizations / Marlow Bakery", "verification": {"state": "unverified"}},
                {"id": dbs["Projects"]["database_id"], "title": "Projects", "url": url_of(dbs["Projects"]["database_id"]), "type": "database",
                 "highlight": "", "timestamp": "x", "path": "Data foundation", "verification": {"state": "unverified"}},
                {"id": block, "title": "A block", "url": url_of(block), "type": "block", "highlight": "", "timestamp": "x", "path": "x"}]

    def notion_text(self, kind="workspace_search"):
        """Notion's answer as its hosted server writes it: compact JSON, its text unescaped."""
        return json.dumps({"results": self.hits(), "type": kind}, ensure_ascii=False, separators=(",", ":"))

    def answer(self, tool="notion-search", env=None, **arguments):
        with mock.patch.dict(os.environ, env or {}):
            if not env:
                os.environ.pop(ns.CONTRACT_SWITCH, None)
            return self.server.call(tool, dict({"query": "marlow", "connection": COMPANY}, **arguments))

    def test_each_hit_says_what_kind_of_page_it_is_and_the_answer_which_search_ran(self):
        FakeNotion.seen["text"] = notion = self.notion_text()
        result = self.answer()
        self.assertFalse(result.get("isError"), result)
        data = json.loads(result["content"][0]["text"])
        self.assertEqual(data["type"], "workspace_search")                 # Notion's own type, unchanged
        self.assertEqual(data["search"], "notion-search: words")
        self.assertEqual([h.get("kind") for h in data["results"]],
                         ["entity page of Organizations", "back-office row of Decisions", "back-office row of Timeline / Evidence",
                          "row of Tasks", "wiki page", "page of another database", "page", "database Projects", None])
        original = json.loads(notion)
        for before, after in zip(original["results"], data["results"]):
            self.assertEqual({k: v for k, v in after.items() if k != "kind"}, {k: v for k, v in before.items() if k != "id"})   # the id is in the url
        self.assertEqual(list(data)[:2], ["results", "type"])

    def test_an_id_the_address_holds_is_not_said_twice(self):
        """A hit's id is the 32 digits its address ends with. An id the address does not hold stays, and so does everything of a hit
        from a connected source, whose address is that source's own."""
        ident, other = new_id("6b6b"), new_id("6c6c")
        kept = [{"id": other, "title": "Another id", "url": url_of(ident), "type": "page"},
                {"id": ident, "title": "No address", "type": "page"},
                {"id": ident, "title": "A block of a page", "url": url_of(other) + "#" + ident.replace("-", ""), "type": "block"},
                {"id": ident, "title": "Quote.pdf", "url": "https://drive.example.com/file/%s" % ident.replace("-", ""), "type": "google-drive",
                 "highlight": "x", "timestamp": "x", "path": "Shared"},
                {"id": 7, "title": "An odd id", "url": url_of(ident), "type": "page"},
                {"id": ident, "title": "A look-alike host", "url": url_of(ident).replace("app.notion.com", "app.notion.com.example.net"), "type": "page"}]
        FakeNotion.seen["text"] = json.dumps({"results": kept + [{"id": ident, "title": "Plain", "url": url_of(ident), "type": "page"}], "type": "workspace_search"})
        got = json.loads(self.answer()["content"][0]["text"])["results"]
        for before, after in zip(kept, got):
            self.assertEqual({k: v for k, v in after.items() if k != "kind"}, before)
        self.assertEqual(got[-1], {"title": "Plain", "url": url_of(ident), "type": "page", "kind": "page"})

    def test_a_database_shared_by_several_hits_gives_its_address_once(self):
        """Its ``kind`` names the database; ``data_sources`` gives that name's address. A database only one hit has keeps it there, and so
        does one the binding does not name, whose address is nowhere else."""
        dbs = self.bindings[COMPANY]["databases"]
        rows = self.hits()
        meetings = [dict(rows[1], id=new_id("6b6b"), title="Decision %d" % n) for n in range(3)]
        meetings = [dict(m, url=url_of(m["id"])) for m in meetings]
        FakeNotion.seen.update(text=json.dumps({"results": meetings + [rows[0], rows[5], dict(rows[5], title="Again")], "type": "workspace_search"}), structured=True)
        answer = self.answer()
        for data in (json.loads(answer["content"][0]["text"]), answer["structuredContent"]):
            self.assertEqual(data["data_sources"], {"Decisions": "collection://%s" % dbs["Decisions"]["data_source_id"]})
            self.assertEqual([h["title"] for h in data["results"]], ["Decision 0", "Decision 1", "Decision 2", "Marlow Bakery", "Elsewhere", "Again"])
            self.assertEqual([h["kind"] for h in data["results"][:3]], ["back-office row of Decisions"] * 3)
            self.assertEqual([h.get("parent_data_source_url") for h in data["results"]],
                             [None] * 3 + ["collection://%s" % dbs["Organizations"]["data_source_id"]] + [rows[5]["parent_data_source_url"]] * 2)
            for before, after in zip(meetings, data["results"]):
                self.assertEqual({k: after[k] for k in ("title", "url", "type", "highlight", "timestamp", "path", "verification")},
                                 {k: before[k] for k in ("title", "url", "type", "highlight", "timestamp", "path", "verification")})
        off = self.answer(env={ns.CONTRACT_SWITCH: "off"})
        self.assertEqual(off["structuredContent"], json.loads(FakeNotion.seen["text"]))

    def test_the_structured_copy_carries_the_same_labels(self):
        """Notion's hosted search sends its JSON twice: as text and as structuredContent; a client may give the
        model the structured copy in place of the text, so both carry the contract. Off, both are Notion's own."""
        FakeNotion.seen.update(text=self.notion_text(), structured=True)
        result = self.answer()
        self.assertEqual(result["structuredContent"], json.loads(result["content"][0]["text"]))
        self.assertEqual(result["structuredContent"]["search"], "notion-search: words")
        self.assertEqual(result["structuredContent"]["results"][0]["kind"], "entity page of Organizations")
        off = self.answer(env={ns.CONTRACT_SWITCH: "off"})
        self.assertEqual(off["structuredContent"], json.loads(FakeNotion.seen["text"]))

    def test_the_meaning_search_and_its_fallback_are_named(self):
        FakeNotion.seen["text"] = self.notion_text("ai_search")
        data = json.loads(self.answer("notion-ai-search")["content"][0]["text"])
        self.assertEqual((data["type"], data["search"]), ("ai_search", "notion-ai-search: meaning"))
        FakeNotion.seen.update(refuse_ai=True, text=self.notion_text())
        result = self.answer("notion-ai-search")
        self.assertTrue(result["content"][0]["text"].startswith("notion-ai-search was refused by Notion"))
        data = json.loads(result["content"][1]["text"])
        self.assertEqual((data["type"], data["search"]), ("workspace_search", "notion-search: words, as Notion refused notion-ai-search"))

    def test_switched_off_the_tools_and_the_answers_are_notions_own(self):
        """The benchmark's ablation arm and its ai arm: ABRAIN_EVIDENCE_CONTRACT=off in
        the server's environment gives the shorter descriptions and Notion's text byte for byte."""
        FakeNotion.seen["text"] = notion = self.notion_text()
        for value in ("off", "OFF", " false ", "0", "no"):
            with self.subTest(value):
                result = self.answer(env={ns.CONTRACT_SWITCH: value})
                self.assertEqual(result["content"], [{"type": "text", "text": notion}])
                with mock.patch.dict(os.environ, {ns.CONTRACT_SWITCH: value}):
                    listed = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
                self.assertEqual({t["name"]: t["description"] for t in listed}, BEFORE_CONTRACT)
                self.assertEqual(listed, ns.TOOLS)
        for value in ("on", "", "${ABRAIN_EVIDENCE_CONTRACT:-on}", "yes"):
            self.assertTrue(ns.contract_on({ns.CONTRACT_SWITCH: value}), value)  # anything but an off value is on
        self.assertTrue(ns.contract_on({}))

    def test_the_switch_is_in_the_servers_mcp_entry(self):
        """.mcp.json passes the session's ABRAIN_EVIDENCE_CONTRACT to the server, on by default
        (https://code.claude.com/docs/en/mcp#environment-variable-expansion-in-mcp-json: ``${VAR:-default}``)."""
        entry = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["notion"]
        self.assertEqual(entry["env"][ns.CONTRACT_SWITCH], "${ABRAIN_EVIDENCE_CONTRACT:-on}")

    def test_what_is_not_notions_search_json_passes_unchanged(self):
        for text in ("not json", json.dumps(["a"]), json.dumps({"no": "results"})):
            FakeNotion.seen["text"] = text
            with self.subTest(text):
                self.assertEqual(self.answer()["content"], [{"type": "text", "text": text}])
        self.assertEqual(ns.with_contract({"content": [{"type": "text", "text": "x"}], "isError": True}, {}, "s"),
                         {"content": [{"type": "text", "text": "x"}], "isError": True})
        self.assertEqual(ns.with_contract("odd", {}, "s"), "odd")
        broken = {"content": [{"type": "text", "text": json.dumps({"results": [{"parent_data_source_url": "collection://" + new_id("6f6f")}]})}]}
        self.assertEqual(json.loads(ns.with_contract(broken, {"pack": "no-such-pack"}, "s")["content"][0]["text"])["results"][0]["kind"],
                         "page of another database")      # a pack that cannot be read labels what it can

    def test_the_contract_costs_little_and_orders_nothing(self):
        """What it adds, measured: the two descriptions grow by under 140 characters together, and a hit does not grow: its kind takes
        no more than the second copy of its id did; the words added order nothing. 46 of the characters name the connection's fetch and say
        this server has none: without them a light model called a fetch tool that does not exist in about 7 sessions of 10, with them in 4."""
        on, off = ns.tools(True), ns.tools(False)
        added = sum(len(a["description"]) - len(b["description"]) for a, b in zip(on, off))
        self.assertLess(added, 140)
        for tool in on:
            self.assertLess(len(json.dumps(tool)), 1500, tool["name"])
            for gone in ("must", "never", "only when", "use it", "always"):
                self.assertNotIn(gone, tool["description"][-len(ns._RESULT_CONTRACT):])
        FakeNotion.seen["text"] = notion = self.notion_text()
        labelled = self.answer()["content"][0]["text"]
        per_hit = (len(labelled) - len(notion) - len(',"search":"notion-search: words"')) / 8.0
        self.assertLess(per_hit, 1)
        for kind in ("entity page of", "back-office row of", "row of", "wiki page", "page", "database"):
            self.assertNotIn("must", kind)


class TestTheFreeSearch(ServerCase):
    """Claude searches freely, the whole of Notion included, with no reason to give; the plugin gives
    the map, never a constraint that restrains a search: an unrestricted search goes to Notion as a
    restricted one does. The bound workspace is named by `connection`."""

    def setUp(self):
        super().setUp()
        self.personal = ns.checks.normalize_id(self.bindings[PERSONAL]["workspace_id"])

    def search(self, tool, **arguments):
        return self.server.call(tool, dict({"query": "revision rounds billing", "connection": COMPANY}, **arguments))

    def sent(self, tool, **scope):
        out = dict({"query": "revision rounds billing"}, **scope)
        if tool == "notion-search":
            out["page_size"] = 10
        return {"name": tool, "arguments": out}

    def goes_through(self, tool, expected, **arguments):
        """The search is answered without error, and exactly one call, the expected one, reached Notion."""
        before = len(FakeNotion.seen["calls"])
        result = self.search(tool, **arguments)
        self.assertFalse(result.get("isError"), result)
        self.assertNotIn("refused", self.text(result))
        self.assertEqual(FakeNotion.seen["calls"][before:], [expected])

    def test_an_unrestricted_search_with_no_reason_goes_to_notion(self):
        """The first search of a fresh process, with neither data_source_url nor page_url, blank
        ones, and no reason: each reaches Notion with the query alone (a blank scope is not sent)."""
        for tool in ("notion-search", "notion-ai-search"):
            for extra in ({}, {"data_source_url": "", "page_url": None}, {"data_source_url": "  ", "page_url": "\n"}):
                with self.subTest(tool=tool, extra=extra):
                    self.server = ns.Server(self.store, self.bindings)  # a new process: no search made before
                    self.goes_through(tool, self.sent(tool), **extra)

    def test_a_stale_reason_is_ignored_and_never_forwarded(self):
        """A session that sends a `whole_workspace` reason, any value, is answered as without it:
        the key is neither refused nor sent to Notion (only the schema's Notion arguments go on)."""
        for tool in ("notion-search", "notion-ai-search"):
            for value in ("person asked", "scoped search empty", "anything", ""):
                with self.subTest(tool=tool, value=value):
                    self.goes_through(tool, self.sent(tool), whole_workspace=value)

    def test_restricted_searches_are_forwarded_as_sent(self):
        for tool, scope in (("notion-search", {"data_source_url": "collection://x"}), ("notion-ai-search", {"page_url": "p1"}),
                            ("notion-ai-search", {"data_source_url": "collection://x", "page_url": "p1"})):
            with self.subTest(tool=tool, scope=scope):
                self.goes_through(tool, self.sent(tool, **scope), **scope)

    def test_no_path_check_is_left_in_the_server(self):
        for name in ("WHOLE_REASONS", "EMPTY_REASON", "_NEXT", "_scoped", "_no_results"):
            self.assertFalse(hasattr(ns, name), name)
        for name in ("path_refusal", "_seen", "empty", "empty_lock"):
            self.assertFalse(hasattr(self.server, name), name)
        source = (ROOT / "servers" / "notion_search.py").read_text(encoding="utf-8")
        self.assertNotIn("abrain search refused", source)

    def test_the_connection_argument_routes_to_its_binding(self):
        """Two workspaces bound, only the company one signed in: `connection` picks the binding,
        its Keychain item and its sign-in; the key `workspace` names nothing."""
        company = self.search("notion-search")
        self.assertFalse(company.get("isError"), company)
        self.assertEqual(list(self.server.upstreams), [self.account])       # the company workspace's own item
        personal = self.search("notion-search", connection=PERSONAL)
        self.assertTrue(personal["isError"])
        self.assertIn("%s is not signed in" % PERSONAL, self.text(personal))  # the personal binding, not the company one
        self.assertIn("login --connection %s" % PERSONAL, self.text(personal))
        self.assertEqual(sorted(self.server.upstreams), sorted([self.account, self.personal]))
        calls = len(FakeNotion.seen["calls"])
        old = self.server.call("notion-search", {"query": "x", "workspace": COMPANY})
        self.assertTrue(old["isError"])
        self.assertIn("name the workspace (connection:", self.text(old))
        self.assertEqual(len(FakeNotion.seen["calls"]), calls)                # nothing sent
        self.assertEqual(ns.ARGUMENT, "connection")
        self.assertEqual(ns.ARGUMENT, ns.checks.SEARCH_ARGUMENT)              # the hooks read the same key (lib/session.py)
        self.assertNotIn(ns.ARGUMENT, ns.FORWARDED["notion-search"] + ns.FORWARDED["notion-ai-search"])


class TestTheStore(unittest.TestCase):
    def test_the_keychain_gets_the_secret_on_stdin_never_in_argv(self):
        runs = []

        def run(args, **kwargs):
            runs.append((args, kwargs.get("input")))
            return subprocess.CompletedProcess(args, 0, "", "")

        with mock.patch("os.path.exists", return_value=True):
            store = ns.KeychainStore(run=run, platform="darwin")
            store.put("ws1", {"refresh_token": "secret-ref"})
        args, given = runs[0]
        self.assertEqual(args, ["/usr/bin/security", "-i"])
        self.assertNotIn("secret-ref", " ".join(args))
        self.assertIn("add-generic-password -U -s abrain-notion-search -a ws1", given)
        encoded = given.split(" -X ", 1)[1].strip()
        self.assertEqual(json.loads(ns.base64.b64decode(bytes.fromhex(encoded)).decode()), {"refresh_token": "secret-ref"})

    def test_the_keychain_reads_back_what_it_wrote(self):
        value = ns.base64.b64encode(json.dumps({"refresh_token": "r"}).encode()).decode()
        run = lambda args, **kw: subprocess.CompletedProcess(args, 0, value + "\n", "")  # noqa: E731
        with mock.patch("os.path.exists", return_value=True):
            self.assertEqual(ns.KeychainStore(run=run, platform="darwin").get("ws1"), {"refresh_token": "r"})
        missing = lambda args, **kw: subprocess.CompletedProcess(args, 44, "", "not found")  # noqa: E731
        with mock.patch("os.path.exists", return_value=True):
            self.assertIsNone(ns.KeychainStore(run=missing, platform="darwin").get("ws1"))

    def test_a_keychain_that_cannot_be_reached_is_said_before_any_consent(self):
        """The probe is a write through ``security -i`` then a delete, the operation the sign-in ends with; whatever exit the write
        gives, but 0, is told before any consent. (The exit codes here are stand-ins: none was produced on a locked Keychain.)"""
        for code, reachable in ((0, True), (36, False), (128, False)):
            runs = []

            def run(args, c=code, runs=runs, **kw):
                runs.append((args, kw.get("input")))
                return subprocess.CompletedProcess(args, c if args[1] == "-i" else 0, "", "")

            with mock.patch("os.path.exists", return_value=True):
                store = ns.KeychainStore(run=run, platform="darwin")
                with self.subTest(code):
                    if reachable:
                        store.check("ws1")
                    else:
                        with self.assertRaises(ns.NoStore) as stop:
                            store.check("ws1")
                        self.assertIn("macOS Keychain cannot be reached", str(stop.exception))
                        self.assertIn("exited %d" % code, str(stop.exception))
                    self.assertEqual(runs[0][0], ["/usr/bin/security", "-i"])
                    self.assertIn("add-generic-password -U -s abrain-notion-search -a ws1-probe", runs[0][1])
                    self.assertEqual(runs[1][0][:2], ["/usr/bin/security", "delete-generic-password"])
        with self.assertRaises(ns.NoStore):
            ns.KeychainStore(run=lambda *a, **k: self.fail("nothing runs"), platform="linux").check("ws1")

    def test_the_login_command_it_prints_carries_a_custom_binding_folder(self):
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_OPTION_BINDING_PATH": "/Users/x/My Bindings"}, clear=False):
            os.environ.pop("ABRAIN_BINDING_PATH", None)
            self.assertTrue((ns.login_command() % "co").startswith('ABRAIN_BINDING_PATH="/Users/x/My Bindings" python3 '))
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_OPTION_BINDING_PATH": "~/.config/abrain"}, clear=False):
            os.environ.pop("ABRAIN_BINDING_PATH", None)
            self.assertTrue((ns.login_command() % "co").startswith("python3 "))

    def test_no_keychain_no_store_and_never_a_file(self):
        store = ns.KeychainStore(run=lambda *a, **k: self.fail("nothing runs"), platform="linux")
        with self.assertRaises(ns.NoStore):
            store.put("ws1", {"refresh_token": "r"})
        source = (ROOT / "servers" / "notion_search.py").read_text(encoding="utf-8")
        self.assertIsNone(ns.re.search(r"(?<![\w.])open\(|write_text|os\.open", source))  # no file is ever opened: a token never lands in one


class TestTheSignIn(unittest.TestCase):
    def answer(self, user_type="person", user=None, workspace=None):
        binding = company_binding()
        return binding, [{"type": "text", "text": json.dumps({"user": {"type": user_type, "id": user or binding["bound_user_id"], "name": "x"},
                                                               "workspace": {"id": workspace or binding["workspace_id"], "name": "Example"}})}]

    def test_only_the_bound_person_in_the_bound_workspace_is_kept(self):
        binding, ok = self.answer()
        self.assertIsNone(ns.check_identity(binding, ok))
        self.assertIn("not a person's", ns.check_identity(*self.answer(user_type="bot")))
        self.assertIn("another Notion user", ns.check_identity(*self.answer(user="b0b0b0b0-0000-4000-8000-000000000001")))
        self.assertIn("another workspace", ns.check_identity(*self.answer(workspace="c0c0c0c0-0000-4000-8000-000000000001")))

    def test_a_refused_identity_stores_nothing(self):
        binding = company_binding()
        store = ns.MemoryStore()
        bot = {"result": {"content": [{"type": "text", "text": json.dumps({"user": {"type": "bot", "id": binding["bound_user_id"]}})}]}}
        with mock.patch.object(ns.session, "load_bindings", return_value=({COMPANY: binding}, {})), \
                mock.patch.object(ns.Upstream, "call", return_value=bot), mock.patch("builtins.print"):
            with self.assertRaises(SystemExit) as stop:
                ns.login(COMPANY, store, consent=lambda c, f: ({"refresh_token": "r", "client_id": "c", "token_endpoint": "t"}, "a"))
        self.assertIn("nothing is stored", str(stop.exception))
        self.assertEqual(store.items, {})


class FakeHttp:
    """Notion's hosted server and token endpoint as a function: what ``Upstream`` posts, answered in
    memory. Refresh tokens are single-use, as an OAuth server that rotates them may make them."""

    def __init__(self, refresh="r0", get_self=None, parent_ok=True, gate=None):
        self.valid, self.count, self.calls = {refresh}, 0, []
        self.get_self, self.parent_ok, self.gate = get_self, parent_ok, gate
        self.lock = threading.Lock()

    def __call__(self, method, url, headers=None, data=None, timeout=60):
        if url.endswith("/token"):
            form = dict(ns.urllib.parse.parse_qsl(data.decode()))
            with self.lock:
                if form.get("refresh_token") not in self.valid:
                    return 400, {}, b'{"error": "invalid_grant"}'
                self.valid.discard(form["refresh_token"])
                self.count += 1
                new = "r%d" % self.count
                self.valid.add(new)
            return 200, {}, json.dumps({"access_token": "a%d" % self.count, "expires_in": 3600, "refresh_token": new}).encode()
        message = json.loads(data)
        if message.get("id") is None:
            return 202, {}, b""
        if message["method"] == "initialize":
            return 200, {"mcp-session-id": "s"}, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {}}).encode()
        name = message["params"]["name"]
        self.calls.append(name)
        if self.gate is not None and name == "notion-search":
            self.gate.wait(5)
        if name == "notion-get-self":
            result = {"content": [{"type": "text", "text": json.dumps(self.get_self)}]}
        elif name == "notion-fetch" and not self.parent_ok:
            result = {"content": [{"type": "text", "text": "object_not_found"}], "isError": True}
        else:
            result = {"content": [{"type": "text", "text": "{}"}]}
        return 200, {"content-type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode()


class TestTheRefreshAndTheCalls(unittest.TestCase):
    def test_two_sessions_refreshing_from_one_store_both_get_a_token(self):
        """Each session's server refreshes from the same Keychain item. The first one rotates the
        refresh token and stores the new access token with it; the second, reading the item again,
        uses that access token and does not refresh (a second refresh would be a second rotation).
        The same race with real processes: test_search_refresh_race."""
        fake = FakeHttp()
        store = ns.MemoryStore()
        store.put("ws", {"refresh_token": "r0", "client_id": "c", "token_endpoint": "https://x/token"})
        first, second = ns.Upstream(store, "ws", fake), ns.Upstream(store, "ws", fake)
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"ABRAIN_SEARCH_LOCK_DIR": folder}):
            first._refresh()
            second._refresh()
            self.assertEqual((first.access, second.access, fake.count), ("a1", "a1", 1))
            self.assertEqual(store.get("ws")["refresh_token"], "r1")
            second.access, second.rejected = None, "a1"  # Notion refused that access token: the next refresh does not take it again
            second._refresh()
        self.assertEqual((second.access, store.get("ws")["refresh_token"]), ("a2", "r2"))

    def test_two_searches_of_one_workspace_run_at_once(self):
        gate = threading.Barrier(2)
        fake = FakeHttp(gate=gate)
        store = ns.MemoryStore()
        store.put("ws", {"refresh_token": "r0", "client_id": "c", "token_endpoint": "https://x/token"})
        up = ns.Upstream(store, "ws", fake)
        answers = []
        threads = [threading.Thread(target=lambda: answers.append(up.call("notion-search", {"query": "x"}))) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertFalse(gate.broken)  # both calls were inside Notion at the same moment
        self.assertEqual(len(answers), 2)


class TestTheSignInChecks(unittest.TestCase):
    def setUp(self):
        self.binding = company_binding()
        self.me = {"user": {"type": "person", "id": self.binding["bound_user_id"], "name": "x"}}  # get-self names no workspace

    def login(self, fake, binding=None, store=None):
        store = store or ns.MemoryStore()
        consent = lambda c, f: ({"refresh_token": "r0", "client_id": "c", "token_endpoint": "https://x/token"}, "a0")  # noqa: E731
        with mock.patch.object(ns.session, "load_bindings", return_value=({COMPANY: binding or self.binding}, {})), mock.patch("builtins.print"):
            ns.login(COMPANY, store, fetch=fake, consent=consent)
        return store

    def test_the_bound_parent_page_must_answer_before_anything_is_kept(self):
        """The workspace picked at consent is proved by reading the binding's parent page with the
        new token; get-self alone may name no workspace."""
        store = self.login(FakeHttp(get_self=self.me))
        self.assertEqual(store.get(ns.checks.normalize_id(self.binding["workspace_id"]))["refresh_token"], "r0")
        with self.assertRaises(SystemExit) as stop:
            self.login(FakeHttp(get_self=self.me, parent_ok=False))
        self.assertIn("cannot read the workspace's parent page", str(stop.exception))
        without = dict(self.binding)
        without.pop("parent_page_id", None)
        with self.assertRaises(SystemExit):
            self.login(FakeHttp(get_self=self.me), binding=without)

    def test_an_unreachable_keychain_stops_the_sign_in_before_the_consent_opens(self):
        class Locked(ns.MemoryStore):
            def check(self, account):
                raise ns.NoStore("the macOS Keychain cannot be reached (security exited 36): unlock it")

        opened = []
        consent = lambda c, f: opened.append(c)  # noqa: E731
        with mock.patch.object(ns.session, "load_bindings", return_value=({COMPANY: self.binding}, {})), mock.patch("builtins.print"):
            with self.assertRaises(SystemExit) as stop:
                ns.login(COMPANY, Locked(), consent=consent)
        self.assertEqual(opened, [])
        self.assertIn("STOPPED: the macOS Keychain cannot be reached", str(stop.exception))

    def test_a_keychain_that_does_not_give_the_token_back_is_said(self):
        class Forgetful(ns.MemoryStore):
            def get(self, account):
                return None

        with self.assertRaises(SystemExit) as stop:
            self.login(FakeHttp(get_self=self.me), store=Forgetful())
        self.assertIn("does not give it back", str(stop.exception))


class TestTheProcess(ServerCase):
    def test_stdio_answers_initialize_list_and_call(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, COMPANY + ".json").write_text(json.dumps(company_binding()), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}
            env.update(ABRAIN_BINDING_PATH=folder, ABRAIN_SEARCH_UPSTREAM=self.upstream, ABRAIN_SEARCH_TEST_REFRESH=REFRESH)
            lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                     {"jsonrpc": "2.0", "method": "notifications/initialized"},
                     {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                     # an unrestricted search with no reason, through the real process
                     {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "notion-search", "arguments": {"query": "x"}}}]
            done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "servers" / "notion_search.py")], input="".join(json.dumps(l) + "\n" for l in lines),
                                  capture_output=True, text=True, env=env, timeout=60)
        replies = {r["id"]: r for r in map(json.loads, done.stdout.splitlines())}
        self.assertEqual(sorted(replies), [1, 2, 3], done.stderr)
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(replies[2]["result"]["tools"]), 2)
        self.assertIn("workspace_search", replies[3]["result"]["content"][0]["text"])
        self.assertNotIn(ACCESS, done.stdout + done.stderr)

    def test_the_switch_reaches_the_server_process(self):
        """ABRAIN_EVIDENCE_CONTRACT in the server's own environment (its MCP entry's env): on by
        default, the answer names the search; off, it is Notion's text and the shorter descriptions."""
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, COMPANY + ".json").write_text(json.dumps(company_binding()), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ABRAIN"))}
            env.update(ABRAIN_BINDING_PATH=folder, ABRAIN_SEARCH_UPSTREAM=self.upstream, ABRAIN_SEARCH_TEST_REFRESH=REFRESH)
            lines = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                     {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "notion-search", "arguments": {"query": "x"}}}]
            got = {}
            for value in (None, "off"):
                run_env = dict(env, **({ns.CONTRACT_SWITCH: value} if value else {}))
                done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "servers" / "notion_search.py")],
                                      input="".join(json.dumps(l) + "\n" for l in lines), capture_output=True, text=True, env=run_env, timeout=60)
                got[value] = {r["id"]: r["result"] for r in map(json.loads, done.stdout.splitlines())}
        self.assertEqual(json.loads(got[None][2]["content"][0]["text"])["search"], "notion-search: words")
        self.assertNotIn("search", json.loads(got["off"][2]["content"][0]["text"]))
        self.assertEqual(got["off"][1]["tools"], ns.TOOLS)
        self.assertEqual(got[None][1]["tools"], ns.tools(True))


if __name__ == "__main__":
    unittest.main()
