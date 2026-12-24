#!/usr/bin/env python3
"""abrain search server: Notion's keyword search and AI search, as the signed-in person.

A stdio MCP server the plugin ships (``.mcp.json``, ``alwaysLoad``). It offers two tools,
``notion-search`` and ``notion-ai-search``, each for one bound workspace, and forwards them to
Notion's hosted MCP server (https://mcp.notion.com/mcp) with the person's own OAuth token, so
Notion applies that person's rights (never a workspace-owned
token). It forwards nothing else: it cannot read a page or write anything.

Why a server of its own: Notion keeps ``notion-ai-search`` callable "by name" but "doesn't
appear in ``tools/list``" (https://developers.notion.com/guides/mcp/tools-search-reference), so a
plain ``http`` entry to Notion would never offer it. The two tool descriptions are the plugin's,
short, because both load into every session (Claude Code, "Exempt a server from deferral",
https://code.claude.com/docs/en/mcp#exempt-a-server-from-deferral).

The agent chooses the tool and the scope: restricted to a database (``data_source_url``), to a page
and the pages under it (``page_url``), or the whole workspace. The server forwards each search as
asked (Claude searches
freely; the plugin gives the map, never a rule that restrains a search). When Notion refuses
``notion-ai-search`` (an older compatibility name, gone from its tool list), the server answers with
``notion-search`` on the same words and says so in the result.

A call names its workspace by ``connection``, the connection name the start-up text lists
(never ``workspace``: Notion's hosted ``notion-fetch`` accepts extra keys and its server reads a
``workspace`` key, answering ``workspace_not_connected`` when a session carries the plugin's argument
over to a fetch).

Sign-in, once per person and workspace, in a terminal:

  python3 servers/notion_search.py login --connection <connection>
  python3 servers/notion_search.py status
  python3 servers/notion_search.py logout --connection <connection>

``login`` registers a client with Notion, opens Notion's consent page, and keeps the refresh
token in the macOS Keychain, item "abrain-notion-search", account the workspace's id; it never
writes a token to a file or prints one. It checks first that the token is a person's (the
binding's own person) who can read the binding's parent page, and stores nothing otherwise; it
reads the stored item back before saying it is signed in. Each session's
server reads the Keychain, refreshes the access token and writes back the refresh token Notion
rotates, together with the access token and its expiry so that other sessions reuse it. Notion
retires a refresh token once it is used, so the read, the refresh and the write-back happen under
one cross-process lock (``flock`` on a file in the user's cache folder), and a write the Keychain
refuses is tried again and, if it still fails, said in the search answer. Outside macOS the sign-in stops before the consent: nothing is stored.

The evidence contract (GBrain's name), information and never a restraint:
each answer adds ``search``, the search that ran (words, meaning, or words after Notion refused the meaning
search), beside Notion's own ``type``, which is kept, and says once what Notion says twice (``said_once``); each hit gains ``kind``, read from its ``parent_data_source_url`` against
the binding (an entity page of a database, a back-office row of one, a row, a wiki page, another page); and both tools say what
a highlight drops. Notion's hits carry no id of the page a page sits under, only its ``path`` of titles, so a page that is not a
database row is "page". ``ABRAIN_EVIDENCE_CONTRACT=off`` in the server's environment (its MCP entry in ``.mcp.json`` passes
``${ABRAIN_EVIDENCE_CONTRACT:-on}``, https://code.claude.com/docs/en/mcp#environment-variable-expansion-in-mcp-json) gives
Notion's own answers and the tools' earlier descriptions: the benchmark's ablation arm and its ai arm.

Test-only environment: ``ABRAIN_SEARCH_UPSTREAM`` (a fake upstream; ``/token`` beside it) and
``ABRAIN_SEARCH_TEST_REFRESH`` (an in-memory store holding that refresh token for every workspace).
"""

import argparse
import base64
import contextlib
import hashlib
import http.server
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import fcntl
except ImportError:  # not a Unix: no cross-process lock, the refresh runs unlocked
    fcntl = None

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import checks  # noqa: E402
import notionread  # noqa: E402
import session  # noqa: E402

UPSTREAM = os.environ.get("ABRAIN_SEARCH_UPSTREAM") or "https://mcp.notion.com/mcp"
ORIGIN = "https://mcp.notion.com"
SERVICE = "abrain-notion-search"
PROTOCOL = "2025-06-18"
USER_AGENT = "abrain-search/0.2"


def login_command():
    """The sign-in line as a ``%`` template for the connection name. A binding folder other than the default goes first as
    ``ABRAIN_BINDING_PATH``, since the terminal it is run in has not the plugin option the session has."""
    folder = os.environ.get("ABRAIN_BINDING_PATH") or os.environ.get("CLAUDE_PLUGIN_OPTION_BINDING_PATH") or ""
    prefix = 'ABRAIN_BINDING_PATH="%s" ' % folder.replace("%", "%%") if folder and folder != "~/.config/abrain" else ""
    return prefix + "python3 \"%s\" login --connection %%s" % Path(__file__).resolve()


PAGE_SIZE = 10
LOCK_WAIT = 90.0  # seconds a session waits for another's refresh: longer than one refresh can take (60 s timeout)
SAVE_TRIES = 3

ARGUMENT = checks.SEARCH_ARGUMENT  # "connection": the bound workspace a call reads, as the hooks read it too (lib/session.py)
_SCOPE = {
    ARGUMENT: {"type": "string", "description": "The bound workspace, by its connection name as the start-up text lists it "
               "(such as notion-company). Needed when more than one is bound."},
    "data_source_url": {"type": "string", "description": "Restricts it to one database: collection://<id>."},
    "page_url": {"type": "string", "description": "Restricts it to one page and the pages under it: its URL or id."},
}
# What the result holds and what it is not, said as a fact about the result: without it, a session takes values from highlights.
_RESULT = " A highlight is an excerpt; a page's whole text and a row's properties come from a fetch (the connection's notion-fetch)."
# The evidence contract's form of it: a highlight is cut short and drops the page mentions.
_RESULT_CONTRACT = (" A highlight is an excerpt, cut short and without its page mentions; a page's whole text and a row's properties come from "
                    "a fetch (mcp__<connection>__notion-fetch; this server has none).")
# The evidence contract (GBrain's name: https://github.com/garrytan/gbrain/blob/555ccfb/docs/architecture/RETRIEVAL.md?plain=1#L150-L159),
# on unless the server's environment sets it off: the benchmark's ablation arm and its ai arm set it in the server's MCP entry (.mcp.json:
# "${ABRAIN_EVIDENCE_CONTRACT:-on}"). Off, the answers are Notion's own.
CONTRACT_SWITCH = "ABRAIN_EVIDENCE_CONTRACT"
CONTRACT_OFF = ("off", "0", "false", "no")
SEARCH_RAN = {"notion-search": "notion-search: words", "notion-ai-search": "notion-ai-search: meaning"}
SEARCH_FELL_BACK = "notion-search: words, as Notion refused notion-ai-search"
TOOLS = [
    {"name": "notion-search",
     "description": "abrain's keyword search of a bound Notion workspace (this plugin's own server, beside the connection's notion-search): "
                    "as the signed-in person, Notion applying their rights, the pages and rows whose words match, with titles, URLs and "
                    "highlights. With neither data_source_url nor page_url it covers the whole workspace. It matches words: a page that "
                    "says it in other words or another language is found by notion-ai-search." + _RESULT,
     "inputSchema": {"type": "object", "required": ["query"], "properties": dict(
         {"query": {"type": "string", "description": "The words to find."},
          "page_size": {"type": "integer", "description": "How many results, 10 when left out."}}, **_SCOPE)}},
    {"name": "notion-ai-search",
     "description": "abrain's AI search of a bound Notion workspace (this plugin's own server): as the signed-in person, the pages that "
                    "match by meaning, in any language, even in other words. With neither data_source_url nor page_url it covers the whole "
                    "workspace. Notion keeps it for compatibility only; when Notion refuses it, the result comes from keyword search and "
                    "says so." + _RESULT,
     "inputSchema": {"type": "object", "required": ["query"], "properties": dict(
         {"query": {"type": "string", "description": "A question or a few words."}}, **_SCOPE)}},
]
FORWARDED = {"notion-search": ("query", "data_source_url", "page_url", "page_size"),
             "notion-ai-search": ("query", "data_source_url", "page_url")}


# -- the evidence contract: which search ran, and what kind of page each hit is

def contract_on(env=None):
    """Whether the evidence contract is on: anything but an off value is on, an unexpanded ``${...}`` included."""
    env = os.environ if env is None else env
    return str(env.get(CONTRACT_SWITCH) or "").strip().lower() not in CONTRACT_OFF


def tools(on=True):
    """The two tools as listed: with the contract on, the highlight sentence says what a highlight drops."""
    if not on:
        return TOOLS
    return [dict(tool, description=tool["description"][:-len(_RESULT)] + _RESULT_CONTRACT) for tool in TOOLS]


_PACKS = {}


def _resolved(binding):
    """The binding's pack as resolved with its modules, read once per process; None when it cannot be read."""
    key = (str(binding.get("pack")), tuple(binding.get("modules") or ()))
    if key not in _PACKS:
        try:
            import workspace  # noqa: E402  (lib/; read on the first labelled answer, never at tools/list)
            packs = _PACKS.setdefault("_all", checks.load_packs())
            _PACKS[key] = workspace.resolved_pack(key[0], list(key[1]), packs) if key[0] in packs else None  # zone is v3's: kept there
        except Exception:  # noqa: BLE001  (a pack that cannot be read labels nothing; the search still answers)
            _PACKS[key] = None
    return _PACKS[key]


def kinds(binding):
    """({data source id: kind}, {database id: name}, the wiki's data source id) of one binding, as far
    as it tells: an entity database's rows are entity pages, a back-office database's (the pack's
    zone back) back-office rows, the wiki's data source its pages. A database the pack renamed is
    named by its present name (its old names, kept in an older binding, share its ids)."""
    resolved = _resolved(binding) or {"databases": {}}
    by_name = {}
    for name, db in resolved["databases"].items():
        for alias in [name] + list(db.get("formerly") or []):
            by_name.setdefault(alias, (name, db))
    sources, databases = {}, {}
    for key, entry in sorted((binding.get("databases") or {}).items(), key=lambda kv: kv[0] not in resolved["databases"]):
        if not isinstance(entry, dict):
            continue
        name, db = by_name.get(key, (key, {}))
        kind = db.get("kind") or entry.get("kind")
        label = ("entity page of %s" if kind == "entity" else "back-office row of %s" if db.get("zone") == "back" else "row of %s") % name
        source, database = checks.normalize_id(str(entry.get("data_source_id") or "")), checks.normalize_id(str(entry.get("database_id") or ""))
        if source:
            sources.setdefault(source, label)
        if database:
            databases.setdefault(database, name)
    wiki = checks.normalize_id(str(((binding.get("pages") or {}).get("wiki") or {}).get("data_source_id") or ""))
    return sources, databases, wiki


def hit_kind(hit, known):
    """What kind of page one search hit is, read from its ``parent_data_source_url`` (a row's) and its
    type against the binding; None for what the hit's shape cannot tell (a block)."""
    sources, databases, wiki = known
    source = checks.normalize_id(str(hit.get("parent_data_source_url") or ""))
    if source:
        if source == wiki:
            return "wiki page"
        return sources.get(source) or "page of another database"  # a database the binding does not name: a v3 wiki's, another
    if hit.get("type") == "database":
        name = databases.get(checks.normalize_id(str(hit.get("id") or hit.get("url") or "")))
        return "database %s" % name if name else "database"
    if hit.get("type") == "page":
        return "page"  # under a page, not a database row: a knowledge, history or wiki page, or another; its path says where
    return None


# A page's address in Notion, its id its last 32 digits: https://app.notion.com/p/<title>-<id>?pvs=204. With a fragment it is a block's.
_NOTION_ADDRESS = re.compile(r"https://(?:(?:app|www)\.notion\.com|(?:www\.)?notion\.so|[\w-]+\.notion\.site)/[^?#\s]*?([0-9a-f]{32})(?:\?[^#\s]*)?", re.I)


def said_once(data, known):
    """The answer without what it says twice, nothing else touched: a hit's ``id`` when its Notion address ends with it, and the address
    of a database the hits' ``kind`` names, when several share it: ``data_sources`` gives it once, by that name. Every hit
    keeps its place, title, address, path, date and excerpt; a hit from a connected source keeps everything."""
    shared = {}
    for hit in data["results"]:
        source = checks.normalize_id(str(hit.get("parent_data_source_url") or "")) if isinstance(hit, dict) else ""
        if source in known[0] and source != known[2]:  # a wiki's page says only « wiki page »
            shared.setdefault(known[0][source].split(" of ", 1)[1], []).append(hit["parent_data_source_url"])
    once = {name: addresses[0] for name, addresses in shared.items() if len(addresses) > 1 and len(set(addresses)) == 1}

    def trimmed(hit):
        if not isinstance(hit, dict):
            return hit
        address = _NOTION_ADDRESS.fullmatch(str(hit.get("url") or ""))
        drop = {"id"} if address and isinstance(hit.get("id"), str) and checks.normalize_id(hit["id"]) == address.group(1).lower() else set()
        if hit.get("parent_data_source_url") in once.values():
            drop.add("parent_data_source_url")
        return {key: value for key, value in hit.items() if key not in drop}

    data = dict(data, results=[trimmed(hit) for hit in data["results"]])
    return dict(data, data_sources=once) if once else data


def with_contract(result, binding, ran):
    """The search's answer with the contract added: ``search`` (which search ran) beside Notion's own
    ``type``, and ``kind`` on each hit, less what it says twice (``said_once``), in the text and in ``structuredContent``, the copy of it
    Notion's hosted server also sends (observed on 07-12-2026). Claude Code gives the model the structured copy in place of the
    text (seen with 2.1.358 on a server whose two copies differed), another client may give the text: both are written alike.
    A text that is not Notion's search JSON passes unchanged, and nothing here ever fails a search."""
    try:
        if not isinstance(result, dict) or result.get("isError") or not isinstance(result.get("content"), list):
            return result
        known = []

        def labelled(data):
            if not (isinstance(data, dict) and isinstance(data.get("results"), list)):
                return None
            if not known:
                known.append(kinds(binding))
            data = dict(data, results=[dict(hit, kind=hit_kind(hit, known[0])) if isinstance(hit, dict) and hit_kind(hit, known[0]) else hit
                                       for hit in data["results"]])
            data = said_once(data, known[0])
            data["search"] = ran
            return data

        blocks = []
        for block in result["content"]:
            data = None
            if isinstance(block, dict) and block.get("type") == "text":
                try:
                    data = labelled(json.loads(block.get("text") or ""))
                except ValueError:
                    data = None
            blocks.append(dict(block, text=json.dumps(data, ensure_ascii=False, separators=(",", ":"))) if data is not None else block)
        out = dict(result, content=blocks)
        structured = labelled(result.get("structuredContent"))
        if structured is not None:
            out["structuredContent"] = structured
        return out
    except Exception:  # noqa: BLE001
        return result


def _http(method, url, headers=None, data=None, timeout=60):
    request = urllib.request.Request(url, data=data, method=method, headers=dict({"User-Agent": USER_AGENT}, **(headers or {})))
    try:
        answer = urllib.request.urlopen(request, timeout=timeout)
        return answer.status, {k.lower(): v for k, v in answer.headers.items()}, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()


class NoStore(Exception):
    """No place to keep a token on this machine: nothing is stored, never a plain file."""


class KeychainStore:
    """The person's tokens in the macOS login Keychain, through Apple's ``security`` tool: one
    generic password per workspace (service ``SERVICE``, account the workspace id), its value a
    base64 JSON object. The secret goes to ``security`` on its standard input (``security -i``),
    never on a command line that ``ps`` would show."""

    tool = "/usr/bin/security"

    def __init__(self, run=subprocess.run, platform=sys.platform):
        self.run, self.platform = run, platform

    def _ready(self):
        if self.platform != "darwin" or not os.path.exists(self.tool):
            raise NoStore("the token is kept in the macOS Keychain only, and this machine has none: nothing is stored")

    def check(self, account):
        """The Keychain can keep a token: an item is written through the same ``security -i`` path ``put`` uses, then deleted, so the
        probe is the very operation the sign-in needs at its end. Any failing exit is told in one sentence before Notion's consent
        opens, rather than after the person has approved it."""
        self._ready()
        probe = "%s-probe" % account
        secret = base64.b64encode(b"{}").decode("ascii").encode("ascii").hex()
        line = "add-generic-password -U -s %s -a %s -l \"abrain Notion search probe\" -X %s\n" % (SERVICE, probe, secret)
        done = self.run([self.tool, "-i"], input=line, capture_output=True, text=True)
        self.run([self.tool, "delete-generic-password", "-s", SERVICE, "-a", probe], capture_output=True, text=True)
        if done.returncode != 0:
            raise NoStore("the macOS Keychain cannot be reached from this terminal (security exited %d): unlock the login Keychain, "
                          "or run the sign-in from Terminal on the Mac itself, not over ssh or in a sandboxed shell" % done.returncode)

    def get(self, account):
        self._ready()
        done = self.run([self.tool, "find-generic-password", "-s", SERVICE, "-a", account, "-w"], capture_output=True, text=True)
        if done.returncode != 0:
            return None
        try:
            return json.loads(base64.b64decode(done.stdout.strip()).decode("utf-8"))
        except ValueError:
            return None

    def put(self, account, value):
        self._ready()
        secret = base64.b64encode(json.dumps(value).encode("utf-8")).decode("ascii")
        line = "add-generic-password -U -s %s -a %s -l \"abrain Notion search\" -X %s\n" % (SERVICE, account, secret.encode("ascii").hex())
        done = self.run([self.tool, "-i"], input=line, capture_output=True, text=True)
        if done.returncode != 0:
            raise NoStore("the Keychain refused the token (security exited %d)" % done.returncode)

    def delete(self, account):
        self._ready()
        return self.run([self.tool, "delete-generic-password", "-s", SERVICE, "-a", account], capture_output=True, text=True).returncode == 0


class MemoryStore:
    """Tests only (``ABRAIN_SEARCH_TEST_REFRESH``): every workspace holds the same refresh token."""

    def __init__(self, refresh=None):
        self.items, self.refresh = {}, refresh

    def get(self, account):
        if account not in self.items and self.refresh:
            self.items[account] = {"refresh_token": self.refresh, "client_id": "test", "token_endpoint": UPSTREAM.rsplit("/", 1)[0] + "/token"}
        return self.items.get(account)

    def check(self, account):
        return None

    def put(self, account, value):
        self.items[account] = dict(value)

    def delete(self, account):
        return self.items.pop(account, None) is not None


def _lock_dir():
    """Where the refresh lock files live: the person's own cache folder (``ABRAIN_SEARCH_LOCK_DIR`` in tests)."""
    named = os.environ.get("ABRAIN_SEARCH_LOCK_DIR")
    if named:
        return Path(named)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "abrain"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "abrain"


@contextlib.contextmanager
def _refresh_lock(account):
    """One refresh at a time across every session of this person: an exclusive ``flock`` on a lock file
    beside the cache, one per workspace. The refresh token rotates, so two sessions that refresh from the
    same stored token at once leave one of them with a token Notion has already retired. The lock is
    released when the process ends, so a killed session never blocks the others. Where the file cannot
    be made, the refresh runs unlocked."""
    handle = None
    if fcntl is not None:
        try:
            folder = _lock_dir()
            folder.mkdir(parents=True, exist_ok=True)
            # an empty file, only there to be locked: no token is ever written to it
            handle = (folder / ("search-%s.lock" % (re.sub(r"[^A-Za-z0-9._-]", "_", account) or "x"))).open("a")
        except OSError:
            handle = None
    if handle is not None:
        deadline = time.time() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    handle.close()
                    raise RuntimeError("another session has been refreshing the sign-in for %d seconds" % LOCK_WAIT)
                time.sleep(0.05)
    try:
        yield
    finally:
        if handle is not None:
            handle.close()  # closing releases the lock


class Upstream:
    """One workspace's connection to Notion's hosted server: the access token in memory, refreshed
    from the stored refresh token, and the rotated refresh token written back.

    The stored item also holds the current access token and its expiry, so that sessions share one
    refresh instead of each making its own (Notion rotates the refresh token: an old one is refused)."""

    def __init__(self, store, account, http=_http):
        self.store, self.account, self.http = store, account, http
        self.access, self.expires, self.sid, self.count = None, 0.0, None, 0
        self.lock = threading.Lock()
        self.rejected = None   # the access token Notion refused, never taken from the store again
        self.unsaved = None    # (token this session retired, the item that could not be written): kept in memory
        self.warning = None    # said in the search answer while the item could not be written

    def _save(self, item):
        """Write the item back, trying again when the Keychain refuses (``security`` exit 45 under load).
        Returns True when it is stored; otherwise the new item stays in memory and ``warning`` says so."""
        error = None
        for attempt in range(SAVE_TRIES):
            try:
                self.store.put(self.account, item)
                self.unsaved = self.warning = None
                return True
            except NoStore as failed:
                error = failed
                if attempt + 1 < SAVE_TRIES:
                    time.sleep(0.2 * (attempt + 1))
        self.warning = "%s, %d tries" % (error, SAVE_TRIES)
        return False

    def _refresh(self):
        """A usable access token, under the cross-process lock held across read, refresh and write-back.
        After taking the lock the stored item is read again: when another session already renewed it and
        its access token is still valid, that token is used and nothing is refreshed."""
        with _refresh_lock(self.account):
            held = self.store.get(self.account)
            if not held or not held.get("refresh_token"):
                raise PermissionError("not signed in")
            if self.unsaved and held["refresh_token"] == self.unsaved[0]:
                held = self.unsaved[1]  # nobody renewed it since: the item still holds the token this session retired
            stored = held.get("access_token")
            if stored and stored != self.rejected and float(held.get("expires_at") or 0) > time.time() + 30:
                self.access, self.expires = stored, float(held["expires_at"])
                if self.unsaved and held is self.unsaved[1]:
                    self._save(held)
                return
            used = None
            for _attempt in range(2):
                if not held.get("refresh_token") or held["refresh_token"] == used:
                    break
                used = held["refresh_token"]
                form = {"grant_type": "refresh_token", "refresh_token": used, "client_id": held.get("client_id") or "", "resource": UPSTREAM}
                status, _h, body = self.http("POST", held["token_endpoint"], {"Content-Type": "application/x-www-form-urlencoded",
                                                                              "Accept": "application/json"}, urllib.parse.urlencode(form).encode())
                if status < 300:
                    break
                held = self.store.get(self.account) or held  # a session of an older build may have renewed it meanwhile
            if status >= 300:
                raise PermissionError("Notion refused the stored sign-in (http %d)" % status)
            token = json.loads(body)
            self.access = token["access_token"]
            self.expires = time.time() + float(token.get("expires_in") or 3600) - 60
            item = dict(held, access_token=self.access, expires_at=self.expires)
            if token.get("refresh_token"):
                item["refresh_token"] = token["refresh_token"]
            self.unsaved = (used, item)
            self._save(item)

    def _post(self, message, name=None):
        headers = {"Authorization": "Bearer " + self.access, "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": PROTOCOL, "Mcp-Method": message["method"]}
        if name:
            headers["Mcp-Name"] = name
        if self.sid:
            headers["Mcp-Session-Id"] = self.sid
        return self.http("POST", UPSTREAM, headers, json.dumps(message).encode(), 120)

    def _next(self):
        self.count += 1
        return self.count

    def _handshake(self):
        self.sid = None
        status, headers, _b = self._post({"jsonrpc": "2.0", "id": self._next(), "method": "initialize", "params": {
            "protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "abrain search", "version": "0.2"}}})
        if status >= 300:
            raise RuntimeError("Notion's server answered http %d to initialize" % status)
        self.sid = headers.get("mcp-session-id")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, name, arguments):
        """The tools/call answer of Notion's server: {"result": ...} or {"error": ...}. The lock
        covers the token and the session only, so two calls of one workspace run at once."""
        for attempt in range(3):
            with self.lock:
                if self.access is None or time.time() > self.expires:
                    self._refresh()
                    self.sid = None
                if self.sid is None:
                    self._handshake()
                ident = self._next()
            status, headers, body = self._post({"jsonrpc": "2.0", "id": ident, "method": "tools/call",
                                                "params": {"name": name, "arguments": arguments}}, name)
            if status in (401, 403) and attempt < 2:
                with self.lock:
                    self.rejected, self.access = self.access or self.rejected, None
                continue
            if status in (400, 404) and attempt < 2:
                with self.lock:
                    self.sid = None
                continue
            if status >= 300:
                raise RuntimeError("Notion's server answered http %d" % status)
            message = _message(headers, body, ident)
            if message is None:
                raise RuntimeError("Notion's server answered no JSON-RPC message")
            return message
        raise RuntimeError("Notion's server refused the call three times")


def _message(headers, body, ident):
    text = body.decode("utf-8", "replace")
    if "text/event-stream" in headers.get("content-type", ""):
        for block in text.replace("\r\n", "\n").split("\n\n"):
            data = "\n".join(line[5:].strip() for line in block.split("\n") if line.startswith("data:"))
            try:
                found = json.loads(data)
            except ValueError:
                continue
            if found.get("id") == ident:
                return found
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _refused(answer):
    if "error" in answer:
        return json.dumps(answer["error"], ensure_ascii=False)[:300]
    result = answer.get("result") or {}
    if result.get("isError"):
        return " ".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict))[:300]
    return None


def _error(text):
    return {"content": [{"type": "text", "text": text}], "isError": True}


def _account(binding, connection):
    return checks.normalize_id(str(binding.get("workspace_id") or "")) or connection


class Server:
    def __init__(self, store, bindings=None, http=_http):
        self.store, self.http, self.upstreams = store, http, {}
        self._bindings = bindings

    def bindings(self):
        if self._bindings is not None:
            return self._bindings
        return session.load_bindings()[0]

    def workspace(self, named):
        """(connection, binding) of the workspace a call names by its ``connection`` argument, or a reason."""
        bound = self.bindings()
        if named:
            if named not in bound:
                return None, "abrain search: no workspace is bound under the connection name %r on this machine; the bound ones are: %s." % (
                    named, ", ".join(sorted(bound)) or "none")
            return named, bound[named]
        if len(bound) == 1:
            return next(iter(bound.items()))
        return None, "abrain search: name the workspace (%s: %s)." % (ARGUMENT, " or ".join(sorted(bound))) if bound else \
            "abrain search: no Notion workspace is bound on this machine; /abrain:connect binds one."

    def upstream(self, binding, connection):
        account = _account(binding, connection)
        if account not in self.upstreams:
            self.upstreams[account] = Upstream(self.store, account, self.http)
        return self.upstreams[account]

    def call(self, name, arguments):
        """The answer to a search, with a line first when the renewed sign-in could not be saved."""
        result = self._answer(name, arguments)
        warned = [up.warning for up in self.upstreams.values() if up.warning]
        named = self.workspace((arguments or {}).get(ARGUMENT) if isinstance(arguments, dict) else None)[0] or "<connection>"
        if warned and isinstance(result, dict) and isinstance(result.get("content"), list):
            note = ("abrain search: the Keychain could not save the renewed sign-in (%s). This session keeps it in memory; another session, or "
                    "this one after it ends, may find the stored sign-in dead and need the person to sign in again, in a terminal: %s."
                    % (warned[0], login_command() % named))
            result = dict(result, content=[{"type": "text", "text": note}] + list(result["content"]))
        return result

    def _answer(self, name, arguments):
        if name not in FORWARDED:
            return _error("abrain search offers notion-search and notion-ai-search only.")
        arguments = arguments if isinstance(arguments, dict) else {}
        connection, binding = self.workspace(arguments.get(ARGUMENT))
        if connection is None:
            return _error(binding)
        # Only Notion's own arguments go on, blank ones left out: the connection name, and any key the schema does not give, stay here.
        sent = {k: arguments[k] for k in FORWARDED[name] if arguments.get(k) is not None and str(arguments[k]).strip()}
        if name == "notion-search":
            sent.setdefault("page_size", PAGE_SIZE)
        up = self.upstream(binding, connection)
        on = contract_on()
        try:
            answer = up.call(name, sent)
            refused = _refused(answer) if name == "notion-ai-search" else None
            if refused is None:
                if "result" not in answer:
                    return _error("Notion refused the search: %s" % _refused(answer))
                return with_contract(answer["result"], binding, SEARCH_RAN[name]) if on else answer["result"]
            keyword = dict({k: v for k, v in sent.items()}, page_size=PAGE_SIZE)
            fallback = up.call("notion-search", keyword)
        except PermissionError as error:
            return _error("abrain search: %s is not signed in to this search server (%s). The person signs in once, in a terminal: %s. Until "
                          "then, search through the connection's own notion-search." % (connection, error, login_command() % connection))
        except (NoStore, RuntimeError, OSError, ValueError) as error:
            return _error("abrain search: %s: %s" % (type(error).__name__, error))
        if "result" not in fallback:
            return _error("Notion refused notion-ai-search (%s) and notion-search (%s)." % (refused, _refused(fallback)))
        result = with_contract(dict(fallback["result"]), binding, SEARCH_FELL_BACK) if on else dict(fallback["result"])
        note = {"type": "text", "text": "notion-ai-search was refused by Notion (%s): these results come from keyword search (notion-search)." % refused}
        result["content"] = [note] + list(result.get("content") or [])
        return result

    def handle(self, message):
        method, ident, params = message.get("method"), message.get("id"), message.get("params") or {}
        if ident is None:
            return None
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {"protocolVersion": asked if isinstance(asked, str) else PROTOCOL, "capabilities": {"tools": {}},
                      "serverInfo": {"name": "abrain-notion-search", "version": "0.2.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tools(contract_on())}
        elif method == "tools/call":
            result = self.call(params.get("name"), params.get("arguments"))
        else:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "abrain search answers tools/list and tools/call only"}}
        return {"jsonrpc": "2.0", "id": ident, "result": result}


def serve(server, reader=sys.stdin, writer=sys.stdout):
    """MCP's stdio transport: one JSON-RPC message per line. A call runs in its own thread, so two
    searches sent at once do not wait for each other."""
    out_lock = threading.Lock()

    def answer(message):
        try:
            reply = server.handle(message)
        except Exception as error:  # noqa: BLE001  (a reply always goes back)
            reply = {"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32603, "message": "%s: %s" % (type(error).__name__, error)}}
        if reply is not None:
            with out_lock:
                writer.write(json.dumps(reply) + "\n")
                writer.flush()

    threads = []
    for line in reader:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict):
            continue
        if message.get("method") == "tools/call":
            thread = threading.Thread(target=answer, args=(message,), daemon=True)
            thread.start()
            threads.append(thread)
        else:
            answer(message)
    for thread in threads:
        thread.join(130)


# -- sign-in, in a terminal

def check_identity(binding, get_self_answer):
    """The reason to refuse a fresh token, or None: the token must be a person's, the binding's own
    person, in the binding's workspace."""
    me = notionread.parse_self(get_self_answer)
    if not me:
        return "notion-get-self named no user"
    if me.get("user_type") != "person":
        return "the token is not a person's (%s): a workspace-owned token is never used" % me.get("user_type")
    bound_user = checks.normalize_id(str(binding.get("bound_user_id") or ""))
    if bound_user and me["user_id"] != bound_user:
        return "the consent was given by another Notion user than the one this binding names"
    bound_workspace = checks.normalize_id(str(binding.get("workspace_id") or ""))
    if bound_workspace and me.get("workspace_id") and me["workspace_id"] != bound_workspace:
        return "the consent was given for another workspace (check the selector at the top of Notion's consent page)"
    return None


def _consent(connection, fetch=_http, timeout=300):
    meta = json.loads(fetch("GET", ORIGIN + "/.well-known/oauth-authorization-server", {"Accept": "application/json"})[2])
    if meta.get("issuer") != ORIGIN or "S256" not in meta.get("code_challenge_methods_supported", []):
        raise SystemExit("STOPPED: Notion's authorization server metadata is not as expected")
    caught = {}

    class Callback(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urllib.parse.urlparse(self.path)
            if path.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            caught.update({k: v[0] for k, v in urllib.parse.parse_qs(path.query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"abrain search: the answer is received. You can close this tab.")

    listener = http.server.HTTPServer(("127.0.0.1", 0), Callback)
    redirect = "http://127.0.0.1:%d/callback" % listener.server_address[1]
    threading.Thread(target=listener.serve_forever, daemon=True).start()
    registration = {"client_name": "abrain search (read-only) - %s" % connection, "redirect_uris": [redirect],
                    "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "token_endpoint_auth_method": "none"}
    status, _h, body = fetch("POST", meta["registration_endpoint"], {"Content-Type": "application/json", "Accept": "application/json"},
                            json.dumps(registration).encode())
    if status >= 300:
        raise SystemExit("STOPPED: Notion refused the client registration (http %d)" % status)
    client_id = json.loads(body)["client_id"]
    b64 = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b"=").decode()  # noqa: E731
    verifier, state = b64(secrets.token_bytes(32)), secrets.token_hex(16)
    url = meta["authorization_endpoint"] + "?" + urllib.parse.urlencode({
        "response_type": "code", "resource": UPSTREAM, "client_id": client_id, "redirect_uri": redirect, "state": state,
        "code_challenge": b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256", "prompt": "consent"})
    print("Notion's consent page opens in your browser. Choose the workspace bound as %s (selector at the top), then approve." % connection)
    print("If no page opens, open this address yourself:\n%s" % url, flush=True)
    subprocess.run(["open", url], check=False)
    start = time.time()
    while "code" not in caught and "error" not in caught and time.time() - start < timeout:
        time.sleep(0.5)
    listener.shutdown()
    if "code" not in caught:
        raise SystemExit("STOPPED: %s" % ("the consent was not given in time" if "error" not in caught else "Notion answered %s" % caught["error"]))
    if caught.get("state") != state or ("iss" in caught and caught["iss"] != ORIGIN):
        raise SystemExit("STOPPED: the answer's state or issuer does not match")
    form = {"grant_type": "authorization_code", "resource": UPSTREAM, "code": caught["code"], "client_id": client_id,
            "redirect_uri": redirect, "code_verifier": verifier}
    status, _h, body = fetch("POST", meta["token_endpoint"], {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
                            urllib.parse.urlencode(form).encode())
    if status >= 300:
        raise SystemExit("STOPPED: Notion refused the code (http %d)" % status)
    token = json.loads(body)
    return {"client_id": client_id, "token_endpoint": meta["token_endpoint"], "refresh_token": token.get("refresh_token")}, token["access_token"]


def login(connection, store, fetch=_http, consent=_consent):
    bound = session.load_bindings()[0]
    if connection not in bound:
        raise SystemExit("STOPPED: no binding named %s on this machine; /abrain:connect binds it first" % connection)
    binding = bound[connection]
    account = checks.normalize_id(str(binding.get("workspace_id") or "")) or connection
    try:
        store.check(account)  # a token that cannot be kept is no reason to ask Notion for one
    except NoStore as error:
        raise SystemExit("STOPPED: %s; nothing was started" % error)
    held, access = consent(connection, fetch)
    if not held.get("refresh_token"):
        raise SystemExit("STOPPED: Notion gave no refresh token, so the sign-in could not last beyond this session; nothing is stored")
    probe = Upstream(MemoryStore(), account, fetch)
    probe.access, probe.expires = access, time.time() + 300
    answer = probe.call("notion-get-self", {})
    reason = check_identity(binding, (answer.get("result") or {}).get("content"))
    parent = checks.normalize_id(str(binding.get("parent_page_id") or ""))
    if not reason and not parent:
        reason = "the binding names no parent page to prove the workspace with (/abrain:connect writes it)"
    if not reason and _refused(probe.call("notion-fetch", {"id": "https://app.notion.com/p/" + parent})) is not None:
        # The workspace picked at consent is proved by reading the binding's own parent page.
        reason = "this sign-in cannot read the workspace's parent page: the consent was likely given for another workspace"
    if reason:
        raise SystemExit("STOPPED: %s; nothing is stored" % reason)
    kept = dict(held, connection=connection)
    store.put(account, kept)
    if store.get(account) != kept:
        raise SystemExit("STOPPED: the Keychain took the token but does not give it back; run login again")
    print("Signed in: %s's searches now run as you. The token is in the macOS Keychain (item %s); nothing is written to a file." % (connection, SERVICE))


def _store():
    refresh = os.environ.get("ABRAIN_SEARCH_TEST_REFRESH")
    if os.environ.get("ABRAIN_SEARCH_UPSTREAM") and refresh:
        return MemoryStore(refresh)
    return KeychainStore()


def main(argv=None):
    parser = argparse.ArgumentParser(description="abrain search server: Notion search and AI search as the signed-in person.")
    parser.add_argument("action", nargs="?", default="serve", choices=("serve", "login", "logout", "status"))
    parser.add_argument("--connection")
    args = parser.parse_args(argv)
    store = _store()
    if args.action == "serve":
        serve(Server(store))
        return 0
    bound = session.load_bindings()[0]
    if args.action == "status":
        for connection, binding in sorted(bound.items()):
            account = checks.normalize_id(str(binding.get("workspace_id") or "")) or connection
            try:
                held = store.get(account)
            except NoStore as error:
                print("%s: %s" % (connection, error))
                continue
            print("%s: %s" % (connection, "signed in" if held else "not signed in (%s)" % (login_command() % connection)))
        return 0
    if not args.connection:
        parser.error("--connection is required")
    if args.action == "logout":
        binding = bound.get(args.connection) or {}
        account = checks.normalize_id(str(binding.get("workspace_id") or "")) or args.connection
        print("%s: %s" % (args.connection, "signed out" if store.delete(account) else "was not signed in"))
        return 0
    login(args.connection, store)
    return 0


if __name__ == "__main__":
    sys.exit(main())
