"""abrain: what the hooks know about a session, without calling Notion.

The plugin's hooks (``hooks/``) import this module; ``/abrain:setup`` uses
``agent_id_for`` so that the id it writes and the id the guard reads are computed the same way.
Standard library only, Python 3.9 and later. No function here reads the network or Notion.

What it holds
-------------
- **Where things are.** The binding folder (``binding_folder``): ``ABRAIN_BINDING_PATH`` if set,
  else the plugin option ``binding_path`` that Claude Code exports to hooks as
  ``CLAUDE_PLUGIN_OPTION_BINDING_PATH``, else ``~/.config/abrain``. The session state
  (``state_root``): ``ABRAIN_STATE_DIR`` if set, else ``<temp>/abrain-<uid>``, one folder per
  session id. Not ``${CLAUDE_PLUGIN_DATA}``, which Claude Code creates under ``~/.claude``.
- **The bindings** (``load_bindings``): every ``<connection>.json`` file of the binding folder,
  in the shape ``lib/checks.py`` documents, plus ``perimeter`` (the settings page's sentence for
  the start-up text). An unreadable file is reported by connection name, never skipped.
- **The agent** (``agent_of``): the repository's abrain lines (``Agent id abr-<8 hex>``, the
  workspace's side) in any of the four instruction files Claude Code reads, when their id is the
  one computed from the repository's origin address. A folder whose lines name
  no agent, or that holds none (setup never ran there), has no agent: what it writes is its
  person's. Lines naming another id give no scope. This machine's connection to the
  lines' workspace is found from the bindings, never read from a committed name.
- **The session's markers** (``set_marker``, ``markers``): ``schema`` while the session runs
  ``abrain:build-workspace``, ``abrain:add-entity-type`` or ``abrain:module``. Set by a hook on the Skill tool and on a typed
  command, never by a skill's own text; they last until the session ends.
- **The rows the session has read** (``remember_read``, ``remember_write``, ``known_row``): one
  file per page id, from ``notion-fetch`` and ``notion-query-data-sources`` results, from the
  rows the session created, and merged with each successful update. A row the session created
  keeps that mark through its later reads and updates (``created_rows``: the guard's one timeline
  row per source and entity). The guard passes the entry
  of the page an update targets to ``checks.check_tool_call`` as ``context["pages"]``. Every
  guess makes the guard stricter, never looser: only a fetch, or a create under a page, may mark a
  page as no pack row, and only a fetch say whether it is in the trash; a query or a create whose source the binding does not
  list keeps nothing (a query of a wiki the binding records marks its rows ``wiki``); a partial read never replaces the row of another pack database.
  The shapes read are those the hosted server returned on 02-12-2026:
  a query names its source by ``data_source_url`` (rows), ``data_source_urls`` (SQL) or
  ``view_url`` (view, ``view://<uuid>`` or ``...?v=<id>``); a view is placed by the view ids the
  binding records. Values are stored in one form by their pack type (``checks.stored_properties``:
  lists decoded, texts plain, date-times in UTC), whatever mode read them. An SQL query
  whose columns may be renamed keeps nothing; a create or update that ran in the background
  (``allow_async``) records no row and forgets what it wrote.
- **The history pages** (``mark_history``): a page titled by the pack's history title (« History
  — {entity} ({n}) »), met listed under an entity or a knowledge page, fetched, or created, is
  kept as ``history``, never ``wiki``, with the ④ lines the session saw on it (``history_lines``):
  counted in its fetch, in its creation and in each insert since; unknown (None) when it was only
  listed, or after an insert that ran in the background. A child page's fetch names no parent (its
  ancestor path is empty), so the title alone marks it: the stricter guess (the bound on an entity page).
- **The pages seen only as a stub** (``remember_fetch_seen``, ``stub_of``): a page whose latest
  notion-fetch the model saw as Claude Code's "saved to a file" stub, in either wording, or whose
  whole result was longer than 50,000 characters (``notionread.stubbed``). Kept apart from the rows,
  one file per page, and lifted by a later fetch the model saw whole. What the hook reads back from
  the saved file still feeds the rows' cache; it never counts as the page read. A result /abrain:doctor gave back short
  (``mark_shortened``) counts the same way, until another fetch of the page.

One file per page and per marker, each replaced atomically: hooks of one event run in parallel,
and a shared file rewritten by two of them loses entries.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from . import checks, notionread  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import notionread  # type: ignore

SCHEMA_SKILLS = {"abrain:build-workspace", "abrain:add-entity-type", "abrain:module"}
MANIFEST = Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json"

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


# ---------------------------------------------------------------------------------------------
# Where things are

def option_defaults(manifest: Path = MANIFEST) -> Dict[str, str]:
    """The ``default`` of each plugin option, read from the manifest. A hook gets an option's
    value as ``CLAUDE_PLUGIN_OPTION_<KEY>`` only once the person has set it: under
    ``--plugin-dir``, with the options never set, no such variable reached the hooks
    (observed on 02-12-2026)."""
    try:
        with open(str(manifest), "r", encoding="utf-8") as handle:
            options = json.load(handle).get("userConfig") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    return {key: str(spec.get("default")) for key, spec in options.items()
            if isinstance(spec, dict) and spec.get("default") not in (None, "")}


def _option(key: str, env: Dict[str, str]) -> Optional[str]:
    return env.get("CLAUDE_PLUGIN_OPTION_" + key.upper()) or option_defaults().get(key)


def binding_folder(env: Optional[Dict[str, str]] = None) -> Path:
    env = os.environ if env is None else env
    raw = env.get("ABRAIN_BINDING_PATH") or _option("binding_path", env) or "~/.config/abrain"
    return Path(os.path.expanduser(raw))


def bound_connections(env: Optional[Dict[str, str]] = None) -> List[str]:
    """The connections this machine knows: one per binding file of the binding folder, readable or
    not, in name order. The plugin names no connection of its own: a
    connection is whatever name the person gave their Notion server, and ``/abrain:connect``
    binds each one the session holds."""
    try:
        bindings, errors = load_bindings(binding_folder(env))
    except Exception:  # noqa: BLE001  (an unreadable folder knows no connection)
        return []
    return sorted(set(bindings) | set(errors))


def state_root(env: Optional[Dict[str, str]] = None) -> Path:
    env = os.environ if env is None else env
    if env.get("ABRAIN_STATE_DIR"):
        return Path(os.path.expanduser(env["ABRAIN_STATE_DIR"]))
    try:
        user = str(os.getuid())
    except AttributeError:  # Windows
        user = _SAFE.sub("_", os.environ.get("USERNAME", "user"))
    return Path(tempfile.gettempdir()) / ("abrain-" + user)


def journal_root(env: Optional[Dict[str, str]] = None) -> Path:
    """Where a build's journal is kept: beside the bindings, since the system empties its temporary folder while a person settles what stopped
    the build. ``ABRAIN_STATE_DIR`` still holds everything, when it is set."""
    held = os.environ if env is None else env
    return state_root(env) if held.get("ABRAIN_STATE_DIR") else binding_folder(env)


def session_dir(session_id: str, env: Optional[Dict[str, str]] = None) -> Path:
    safe = _SAFE.sub("_", str(session_id or "no-session"))[:128] or "no-session"
    return state_root(env) / "sessions" / safe


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def hold_records(session_id: str, env: Optional[Dict[str, str]] = None) -> Any:
    """The session's records, held until the value returned is dropped. A record is read, changed and written back, so of two
    results that arrive together (writes sent in one round) the second would undo the first."""
    folder = session_dir(session_id, env)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle = open(str(folder / "records.lock"), "a", encoding="utf-8")
    try:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX)
    except (ImportError, OSError):  # Windows, or a file system with no locks
        pass
    return handle


def _read_json(path: Path) -> Optional[Any]:
    try:
        with open(str(path), "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------
# Bindings

def guard_off(env: Optional[Dict[str, str]] = None) -> bool:
    """Whether this machine's owner turned the guard off with ``ABRAIN_GUARD=off``: no Notion write is refused or put to the
    person, and the start-up text gives the rules as rules. Anything else leaves it on."""
    return str((os.environ if env is None else env).get("ABRAIN_GUARD") or "").strip().lower() in ("off", "0", "false", "no")


IMPORT, IMPORT_SINCE = "import", "3.2.0"  # the module of an old import's columns, and the packs that made it one


def with_import(held: dict) -> dict:
    """A binding or a settings page with the module ``import`` on, when it was written before that module existed: every workspace was built
    with its columns then, and nothing names it. The build looks at the live databases before it writes the module down (``lib/runs.py``)."""
    built, modules = checks._version(held.get("pack_version")), held.get("modules")
    if not isinstance(modules, list) or IMPORT in modules or (built and built >= checks._version(IMPORT_SINCE)):
        return held
    return dict(held, modules=modules + [IMPORT])


def load_bindings(folder: Optional[Path] = None) -> Tuple[Dict[str, dict], Dict[str, str]]:
    """(bindings by connection name, unreadable binding files by connection name), each with the modules its workspace has
    (``with_import``). A folder that does not exist gives two empty maps: this machine is not bound."""
    folder = Path(folder) if folder is not None else binding_folder()
    bindings: Dict[str, dict] = {}
    errors: Dict[str, str] = {}
    if not folder.is_dir():
        return bindings, errors
    for path in sorted(folder.glob("*.json")):
        name = path.stem
        try:
            data = checks.load_binding(path)
        except (OSError, ValueError) as error:
            errors[name] = "%s: %s" % (path.name, error)
            continue
        if not isinstance(data, dict):
            errors[name] = "%s is not a JSON object" % path.name
            continue
        connection = str(data.get("connection") or name)
        if connection != name:
            errors[name] = "%s names the connection %r; the file of a connection is <connection>.json" % (path.name, connection)
            continue
        bindings[connection] = with_import(data)
    return bindings, errors


# ---------------------------------------------------------------------------------------------
# The agent: the repository's abrain lines, else its origin address

_AGENT_LINE = re.compile(r"Agent id (abr-[0-9a-f]{8})\b")
_CONNECTION_LINE = re.compile(r"\(connection ([^)\s]+)\)")  # the lines' older form: read, never written again
_SIDE_LINE = re.compile(r"belongs to the (company|personal) workspace")
_RIGHTS_LINE = re.compile(r"^<!-- abrain rights (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) -->\s*$", re.MULTILINE)  # when a person last chose them (``lib/rights.py``)
BLOCK_START = "<!-- abrain setup v1 -->"  # the abrain lines' start marker (``workspace.MARK_START``), unchanged since format 1
# The instruction files Claude Code reads at a repository's root (https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md),
# in the order the hooks read them; ``workspace.instruction_file`` chooses among the same four.
INSTRUCTION_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md", "CLAUDE.local.md")


def normalize_origin(url: str) -> Optional[str]:
    """``host/organisation/name``, lower case, without ``.git``, from an origin address in any
    of git's forms (``git@host:org/name.git``, ``ssh://git@host:22/org/name``,
    ``https://user@host/org/name.git``)."""
    text = (url or "").strip()
    if not text:
        return None
    match = re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://(?:[^@/]*@)?([^/:]+)(?::\d+)?/(.+)$", text)
    if not match:
        match = re.match(r"^(?:[^@/]+@)?([^/:]+):(?!//)(.+)$", text)  # scp-like: git@host:org/name
    if not match:
        return None
    host, path = match.group(1), match.group(2)
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    path = path.strip("/")
    if not host or not path:
        return None
    return ("%s/%s" % (host, path)).lower()


def agent_id_for(origin_url: str) -> Optional[str]:
    """``abr-`` and the first 8 hex digits of the SHA-256 of the normalised origin."""
    normal = normalize_origin(origin_url)
    if not normal:
        return None
    return "abr-" + hashlib.sha256(normal.encode("utf-8")).hexdigest()[:8]


def _git_dir(start: Path) -> Tuple[Optional[Path], Optional[Path]]:
    """(work tree root, git directory holding config) for the repository containing start."""
    current = start.resolve()
    for folder in [current] + list(current.parents):
        dot_git = folder / ".git"
        if dot_git.is_dir():
            return folder, dot_git
        if dot_git.is_file():
            try:
                text = dot_git.read_text(encoding="utf-8").strip()
            except OSError:
                return folder, None
            if text.startswith("gitdir:"):
                git_dir = Path(text[len("gitdir:"):].strip())
                if not git_dir.is_absolute():
                    git_dir = (folder / git_dir).resolve()
                common = git_dir / "commondir"
                if common.is_file():
                    try:
                        rel = common.read_text(encoding="utf-8").strip()
                        git_dir = (git_dir / rel).resolve()
                    except OSError:
                        pass
                return folder, git_dir
            return folder, None
    return None, None


def origin_url(git_dir: Optional[Path]) -> Optional[str]:
    if git_dir is None:
        return None
    try:
        text = (git_dir / "config").read_text(encoding="utf-8")
    except OSError:
        return None
    section = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped[0] in "#;":
            continue
        if stripped.startswith("["):
            match = re.match(r'^\[\s*remote\s+"([^"]*)"\s*\]', stripped)
            section = match.group(1) if match else None
            continue
        if section == "origin":
            key, _, value = stripped.partition("=")
            if key.strip().lower() == "url":
                return value.strip().strip('"')
    return None


UNREGISTERED_PREFIX = "copied-"


def _instruction_texts(folders: List[Path]) -> List[Tuple[str, str]]:
    """(file name, text) of each instruction file of these folders that holds abrain lines (its start marker, an agent id or the
    side line), each file once even when a link makes two names of it. A file that cannot be read, a link that loops or points
    nowhere, is passed over: the guard fails closed on any exception, so nothing here raises."""
    found: List[Tuple[str, str]] = []
    seen = set()
    for folder in folders:
        for name in INSTRUCTION_FILES:
            path = folder / name
            try:
                real = os.path.realpath(str(path))
                if real in seen or not os.path.isfile(real):
                    continue
                seen.add(real)
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError, RuntimeError, ValueError):
                continue
            if BLOCK_START in text or _AGENT_LINE.search(text) or _SIDE_LINE.search(text):
                found.append((name, text))
    return found


def _connection_for(agent_id: Optional[str], side: Optional[str], older: Optional[str],
                    bindings: Optional[Dict[str, dict]]) -> Optional[str]:
    """This machine's connection to the workspace the lines name, first match wins: the binding whose agents hold the agent
    id; the older lines' « (connection X) » when X is bound here; the only binding of the lines' side. With no bindings given, the
    older lines' connection as they name it (what the hooks read before format 2)."""
    if bindings is None:
        return older
    if agent_id:
        holding = sorted(n for n, b in bindings.items() if agent_id in ((b or {}).get("agents") or {}))
        if len(holding) == 1:
            return holding[0]
    if older and older in bindings:
        return older
    if side:
        same = sorted(n for n, b in bindings.items() if str((b or {}).get("pack") or "") == side)
        if len(same) == 1:
            return same[0]
    return None


def agent_of(project_dir: Optional[str], bindings: Optional[Dict[str, dict]] = None) -> Dict[str, Any]:
    """{"agent_id", "connection", "source", "mismatch", "origin_id", "side", "lines", "rights"} for the repository of project_dir.

    A folder is an agent only when its abrain lines name the id computed from its origin address: a folder
    whose lines name no agent id, or that has no lines (setup never ran there), has no agent, and what it writes is its person's.
    When the lines name another id (a fork, a copied instruction file), they give no scope: the agent is the origin's own id,
    and ``mismatch`` names the lines' id; with no origin, the id is the lines' one prefixed ``copied-``, which no registry row
    holds, so the agent is unregistered and writes at the private level only. ``origin_id`` is the id the origin gives, set up or not. ``side`` is the workspace the lines name (company or
    personal), ``lines`` the file that holds them. ``connection`` is this machine's connection to that workspace, found from
    ``bindings`` (``_connection_for``), never committed. ``rights`` is when a person last chose its rights, as the lines are stamped:
    it tells a machine that its copy is old, and gives no right. The four instruction files Claude Code reads are read."""
    result: Dict[str, Any] = {"agent_id": None, "connection": None, "source": None, "mismatch": None,
                              "origin_id": None, "side": None, "lines": None, "rights": None}
    if not project_dir:
        return result
    try:
        start = Path(project_dir)
        if not start.exists():
            return result
        root, git_dir = _git_dir(start)
    except (OSError, RuntimeError, ValueError):
        return result
    computed = agent_id_for(origin_url(git_dir) or "")
    result["origin_id"] = computed
    folders: List[Path] = []
    for folder in (start, root):
        if folder is not None and folder not in folders:
            folders.append(folder)
    texts = _instruction_texts(folders)
    named = [(name, text, _AGENT_LINE.search(text).group(1)) for name, text in texts if _AGENT_LINE.search(text)]
    own = next(((n, t) for n, t, ident in named if computed and ident == computed), None)
    chosen = own or (named[0][:2] if named else (texts[0] if texts else None))
    if chosen is None:
        return result
    name, text = chosen
    side = _SIDE_LINE.search(text)
    older = _CONNECTION_LINE.search(text)
    stamp = _RIGHTS_LINE.search(text)
    result.update(side=side.group(1) if side else None, lines=name, rights=stamp.group(1) if stamp else None)
    if own:
        result.update(agent_id=computed, source="abrain lines in %s" % name)
    elif named:
        ident = named[0][2]
        result.update(mismatch=ident)
        if computed:
            result.update(agent_id=computed, source="origin address (the abrain lines in %s name another id)" % name)
        else:
            result.update(agent_id=UNREGISTERED_PREFIX + ident, source="abrain lines in %s, in a folder with no origin address" % name)
    else:
        result.update(source="abrain lines in %s, which name no agent id" % name)
    result["connection"] = _connection_for(result["agent_id"], result["side"], older.group(1) if older else None, bindings)
    return result


# ---------------------------------------------------------------------------------------------
# Markers

def set_marker(session_id: str, marker: str, how: str, env: Optional[Dict[str, str]] = None) -> None:
    _write_json(session_dir(session_id, env) / "markers" / (marker + ".json"),
                {"marker": marker, "set_by": how, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})


def markers(session_id: str, env: Optional[Dict[str, str]] = None) -> List[str]:
    """The markers set in this session. A file that does not read back as the record
    ``set_marker`` writes counts for nothing, so the guard refuses what it would have opened."""
    folder = session_dir(session_id, env) / "markers"
    if not folder.is_dir():
        return []
    found = []
    for path in folder.glob("*.json"):
        record = _read_json(path)
        if isinstance(record, dict) and record.get("marker") == path.stem:
            found.append(path.stem)
    return sorted(found)


def marker_for_skill(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    name = str(name).strip().lstrip("/")
    if name in SCHEMA_SKILLS:
        return checks.SCHEMA_MARKER
    return None


# ---------------------------------------------------------------------------------------------
# Rows read: parsing what the Notion tools returned

def _decoded(value: Any, depth: int = 0) -> Iterable[Any]:
    """Every object and string in value, JSON-looking strings decoded once more."""
    if depth > 6:
        return
    yield value
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "{[" and text[-1:] in "}]":
            try:
                parsed = json.loads(text)
            except ValueError:
                return
            for item in _decoded(parsed, depth + 1):
                yield item
    elif isinstance(value, dict):
        for item in value.values():
            for sub in _decoded(item, depth + 1):
                yield sub
    elif isinstance(value, (list, tuple)):
        for item in value:
            for sub in _decoded(item, depth + 1):
                yield sub


_PAGE_TAG = re.compile(r'<page\s+url="([^"]+)"')
_PARENT_DS = re.compile(r'<parent-data-source\s+url="([^"]+)"')
# Every address of the ancestor path (a row's database or data source, a page above it): a row of a Notion wiki names its wiki as
# ``<parent-database url=...>``, the wiki page's own id, where a row of a plain database names a ``<parent-data-source>``.
_ANCESTOR = re.compile(r'<(?:parent|ancestor-\d+)-(?:database|data-source|page)\s+url="([^"]+)"')
_ANCESTOR_TAG = re.compile(r'<(?:parent|ancestor-(\d+))-(database|data-source|page)\b([^>]*)>')
_PROPERTIES = re.compile(r"<properties>\s*(\{.*?\})\s*</properties>", re.DOTALL)


def _whole_chain(ancestors: str, path: str) -> bool:
    """Whether a fetch names every page and database above its page: numbered without a gap, their titles being its place in words
    (``path``), all of it: the top title alone may be that of two pages. A row's place gives the name of its data source or of its
    database, and a fetch lists both (observed). Below another page a fetch names none of them."""
    tags, places = _ANCESTOR_TAG.findall(ancestors), [""]
    for at, (_number, kind, attributes) in enumerate(tags):
        valued = notionread.tag_attributes(attributes.rstrip("/"))[0]
        title = html.unescape(str(valued.get("title") or valued.get("name") or "")).strip()
        if at and tags[at - 1][1] == "data-source" and kind == "database":
            places = places + [" / " + title + place for place in above]
        else:
            above, places = places, [" / " + title + place for place in places]
        if not title:
            return False
    return bool(tags) and [int(n or 1) for n, _, _ in tags] == list(range(1, len(tags) + 1)) and " / " + path.strip() in places


def _fetched_path(value: Any, depth: int = 0) -> str:
    """The place a fetch gives a page in words (« Wiki / Parent », its ``path`` key), all it says of a page below another one."""
    if depth > 6:
        return ""
    if isinstance(value, str) and value.lstrip()[:1] in ("{", "["):
        try:
            value = json.loads(value)
        except ValueError:
            return ""
    if isinstance(value, dict) and isinstance(value.get("path"), str) and "url" in value:
        return value["path"]
    inner = value.values() if isinstance(value, dict) else value if isinstance(value, (list, tuple)) else ()
    return next((found for found in (_fetched_path(v, depth + 1) for v in inner) if found), "")


def parse_fetch(tool_response: Any) -> List[Tuple[str, dict]]:
    """[(page id, {"data_source_id", "properties", "complete": True, "deleted", "children",
    "child_titles", "history_lines"})] for a fetched page: the ``<page url>`` tag, the parent data
    source of its ``<ancestor-path>`` and its ``<properties>`` JSON, all read before its
    ``<content>``. ``deleted`` is the tag's own ``deleted`` attribute: ``<page url="..." deleted>``
    is a page in the trash (02-12-2026). ``children`` are the pages its content lists, with their
    titles in ``child_titles`` (``<page url="...">title</page>``); ``history_lines`` the lines its
    content holds toward a history page's cap (``checks.history_page_lines``: every paragraph that is
    not blank, so that the count never runs low)."""
    for item in _decoded(tool_response):
        if not isinstance(item, str) or "<properties>" not in item:
            continue
        head = item.split("<content>", 1)[0]
        page = _PAGE_TAG.search(head)
        props = _PROPERTIES.search(head)
        if not page or not props:
            continue
        page_id = checks.normalize_id(page.group(1))
        try:
            properties = json.loads(props.group(1))
        except ValueError:
            continue
        if not page_id or not isinstance(properties, dict):
            continue
        ancestors = head.split("<ancestor-path>", 1)[1].split("</ancestor-path>", 1)[0] if "<ancestor-path>" in head else ""
        parent = _PARENT_DS.search(ancestors)
        properties.pop("url", None)
        tag = notionread.page_tag(head) or {}
        body = item.split("<content>", 1)[1] if "<content>" in item else ""
        children = [c for c in (checks.normalize_id(m) for m in _CHILD_PAGE.findall(body)) if c and c != page_id]
        titles = {}
        for url, title in _CHILD_TITLED.findall(body):
            child = checks.normalize_id(url)
            if child and child != page_id:
                titles.setdefault(child, checks.plain_text(title.strip()))
        return [(page_id, {"data_source_id": checks.normalize_id(parent.group(1)) if parent else None, "path": _fetched_path(tool_response),
                           "chain": _whole_chain(ancestors, _fetched_path(tool_response)),
                           "ancestor_ids": [i for i in (checks.normalize_id(u) for u in _ANCESTOR.findall(ancestors)) if i and i != page_id],
                           "properties": properties, "complete": True, "deleted": bool(tag.get("deleted")),
                           "children": children, "child_titles": titles,
                           "history_lines": checks.history_page_lines(body.split("</content>", 1)[0]),
                           "body": body.split("</content>", 1)[0],
                           "shown": "<content>" in item or "<blank-page" in item})]
    return []


def _query_data(tool_input: dict) -> dict:
    data = tool_input.get("data") if isinstance(tool_input.get("data"), dict) else tool_input
    return data if isinstance(data, dict) else {}


def _query_source(tool_input: dict) -> Tuple[Optional[str], Optional[str]]:
    """(data source id, database or view id) a query reads, when it reads one. A view mode query
    names its view by ``view://<uuid>`` (the only address a fetch gives a view, 02-12-2026),
    which gives the view's id; or by ``https://www.notion.so/<database>?v=<view>`` (accepted
    too, same rows), which gives the database's id."""
    data = _query_data(tool_input or {})
    if data.get("data_source_url"):
        return checks.normalize_id(str(data["data_source_url"])), None
    urls = data.get("data_source_urls") or []
    if isinstance(urls, list) and len(urls) == 1:
        return checks.normalize_id(str(urls[0])), None
    if data.get("view_url"):
        view = str(data["view_url"]).strip()
        if view.lower().startswith("view://"):
            return None, checks.normalize_id(view)
        return None, checks.normalize_id(view.split("?", 1)[0])
    return None, None


_SQL_COLUMN = re.compile(r'^\s*(?:\*|"[^"]+"|\[[^\]]+\]|`[^`]+`|[A-Za-z_][A-Za-z0-9_]*)\s*$')


def sql_keeps_columns(query: Any) -> bool:
    """Whether an SQL query's rows show each column under its own name: one ``SELECT`` whose
    columns are ``*`` or bare column names, with no alias, join, union, sub-query or ``WITH``.
    An alias can put any value under a property's name (``SELECT 'None' AS "Sensitive"``), so
    the rows of any other query are not kept: the guard then asks for a fetch."""
    text = str(query or "")
    if not text.strip() or re.search(r"\b(?:AS|JOIN|UNION|WITH|INTERSECT|EXCEPT)\b", text, re.IGNORECASE):
        return False
    if len(re.findall(r"\bSELECT\b", text, re.IGNORECASE)) != 1:
        return False
    match = re.match(r"^\s*SELECT\s+(?:DISTINCT\s+)?(.*?)\s+FROM\s", text, re.IGNORECASE | re.DOTALL)
    if not match:
        return False
    columns, depth, current, quote = [], 0, "", None
    for char in match.group(1):
        if quote:
            current += char
            if char == quote:
                quote = None
            continue
        if char in "\"'`[":
            quote = "]" if char == "[" else char
            current += char
        elif char == "(":
            return False
        elif char == "," and depth == 0:
            columns.append(current)
            current = ""
        else:
            current += char
    columns.append(current)
    return all(_SQL_COLUMN.match(c) for c in columns)


_ROW_ID_KEYS = ("url", "page_url", "id", "page_id")
_ROW_META_KEYS = set(_ROW_ID_KEYS) | {"createdTime", "lastEditedTime", "object", "parent"}


def parse_query(tool_input: dict, tool_response: Any) -> Tuple[Optional[str], Optional[str], List[Tuple[str, dict]]]:
    """(data source id, database or view id, [(page id, {"properties", "complete": False})]) for
    the rows of a one-source query: each object holding a page address and at least one other
    column. An SQL query whose columns may be renamed (``sql_keeps_columns``) gives no row."""
    ds, db_id = _query_source(tool_input or {})
    data = _query_data(tool_input or {})
    if data.get("query") is not None and not sql_keeps_columns(data.get("query")):
        return ds, db_id, []
    rows: List[Tuple[str, dict]] = []
    seen = set()
    for item in _decoded(tool_response):
        if not isinstance(item, dict):
            continue
        page_id = None
        for key in _ROW_ID_KEYS:
            if isinstance(item.get(key), str):
                page_id = checks.normalize_id(item[key])
                if page_id:
                    break
        if not page_id or page_id in seen:
            continue
        props = item.get("properties") if isinstance(item.get("properties"), dict) else {
            k: v for k, v in item.items() if k not in _ROW_META_KEYS}
        if not props:
            continue
        seen.add(page_id)
        rows.append((page_id, {"properties": props, "complete": False}))
    return ds, db_id, rows


def _result_rows(tool_response: Any) -> Tuple[List[Tuple[str, dict]], dict]:
    """([(page id, row)] of a query's own rows, the items of its ``results``, and the result itself): never a page that a row's
    value names. A row that holds its address alone counts: Notion leaves an empty property out."""
    for item in _decoded(tool_response):
        if isinstance(item, dict) and isinstance(item.get("results"), list):
            found = ((checks.normalize_id(str(row.get("url") or row.get("id") or "")), row) for row in item["results"] if isinstance(row, dict))
            return [(ident, row) for ident, row in found if ident], item
    return [], {}


def created_ids(tool_input: dict, tool_response: Any) -> List[str]:
    """The ids of the pages a create returned, one per page sent, in the order sent; none when
    the create ran in the background (``notionread.is_async_task``), whose result names a task,
    never a page. Observed (03-12-2026): ``{"pages": [{"id", "url", "properties"}]}``, one entry
    per page in the order sent, read by position (``notionread.created_pages``); an entry with no
    readable id gives none at all, since the pages could no longer be matched one to one. A
    result of another shape is read leniently: every id it holds that the input did not, in
    order, which the caller keeps only when there are exactly as many as pages sent."""
    if notionread.is_async_task(tool_input, tool_response):
        return []
    listed = notionread.created_pages(tool_response)
    if listed is not None:
        return [] if any(i is None for i in listed) else [i for i in listed if i]
    given = checks._ids_in(tool_input)
    found: List[str] = []
    for item in _decoded(tool_response):
        if isinstance(item, str):
            for match in checks._UUID.finditer(item):
                ident = match.group(1).replace("-", "").lower()
                if ident not in given and ident not in found:
                    found.append(ident)
    return found


# ---------------------------------------------------------------------------------------------
# Rows read: the per-session cache

def _classify(binding: Optional[dict], data_source_id: Optional[str], database_id: Optional[str] = None) -> Tuple[Optional[str], bool]:
    """(database name, pack row?) for a data source, database or view id of a connection's
    binding. A view counts only when the binding lists it among a pack database's own views."""
    if binding is None:
        return None, False
    for ident in (data_source_id, database_id):
        if not ident:
            continue
        name, kind = checks._target_in_binding(binding, ident)
        if kind == "database":
            return name, True
    view_of = checks._view_in_binding(binding, database_id)
    if view_of:
        return view_of, True
    return None, False


def _page_file(session_id: str, page_id: str, env: Optional[Dict[str, str]] = None) -> Path:
    return session_dir(session_id, env) / "pages" / (page_id + ".json")


def _pack_database(packs: Optional[Dict[str, dict]], binding: Optional[dict], database: Optional[str]) -> Optional[dict]:
    if not packs or not binding or not database:
        return None
    try:
        resolved = checks.resolve_pack(packs[binding.get("pack")], binding.get("modules"), packs)
    except (KeyError, checks.PackError):
        return None
    return resolved["databases"].get(database)


def _title_of(packs: Optional[Dict[str, dict]], binding: Optional[dict], database: Optional[str]) -> Optional[str]:
    db = _pack_database(packs, binding, database)
    return db["title"] if db else None


def _kinds_of(packs: Optional[Dict[str, dict]], binding: Optional[dict], database: Optional[str]) -> Dict[str, str]:
    """Each property's type in the pack database, for ``checks.stored_properties``."""
    db = _pack_database(packs, binding, database)
    return {name: spec.get("type") for name, spec in (db or {}).get("properties", {}).items()}


# What the session knows of the place of a page that is no row, kept through its later fetches: ``wiki``, it is part of a wiki or of
# a knowledge tree. The others serve a workspace whose wikis say who wrote a page in their property Written by
# (``checks.marked_wikis``): ``wiki_source``, the wiki it is in; ``outside``, the wikis it is in none of, a list, since a wiki may be
# recorded later; ``under``, the place in words that the page listing it gives it, when that page alone says so (``_placed``);
# ``alone``, that what is known of its place says nothing of the pages below it; ``path``, its place in words as its own fetch gives it; ``author``,
# that property ("" when it was read empty); ``fields``, the wiki's Status, Author and Agent as a query showed them or this session set
# them (``checks.fields_in_wikis``); ``seen``, when the page was first read there.
PLACE_KEYS = ("wiki", "wiki_source", "outside", "under", "alone", "path", "author", "fields", "seen")
UNPLACED = "?"  # a knowledge or wiki page, of which the session does not know in which wiki it is, if any


def _store(session_id: str, connection: str, page_id: str, database: Optional[str], pack_row: bool,
           properties: dict, complete: bool, source: str, env: Optional[Dict[str, str]] = None,
           title: Optional[str] = None, deleted: Optional[bool] = None,
           kinds: Optional[Dict[str, str]] = None, compiled_truth: Optional[str] = None,
           marks: Optional[Iterable[str]] = None) -> Optional[dict]:
    """Keep what a call showed of a row. Only a full read (a fetch) may say a row is no pack
    row, or whether it is in the trash (``deleted``); a partial read keeps the trash state the
    last fetch saw, and never replaces the row of another pack database: a guess about the row
    must make the guard stricter, never looser. Values are stored in one form
    (``checks.stored_properties``), so a read in another mode does not seem to change them."""
    if not pack_row and not complete:
        return None
    whole = complete  # this very read is a fetch; ``complete`` becomes what the row is known to be
    props = checks.stored_properties(checks._normalize_properties(properties, title), title, kinds)
    path = _page_file(session_id, page_id, env)
    old = _read_json(path) or {}
    same_row = old.get("connection") == connection
    trashed = bool(deleted) if complete else bool(same_row and old.get("deleted"))
    if not complete and same_row and old.get("pack_row") and old.get("database") != database:
        return None
    if not complete and same_row and old.get("pack_row") and old.get("database") == database:
        merged = dict(old.get("properties") or {})
        merged.update(props)
        props = merged
        complete = bool(old.get("complete"))
    entry = {"connection": connection, "database": database, "pack_row": pack_row,
             "properties": props, "complete": complete, "source": source, "deleted": trashed,
             "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if same_row and not pack_row:
        entry.update({k: old[k] for k in PLACE_KEYS if k in old})
    elif same_row and old.get("wiki"):
        entry["wiki"] = True
    if source == "create" or (same_row and old.get("created")):
        entry["created"] = True  # written by this session: kept through its later reads and updates
    entry.update({k: True for k in ("accepted", "ended") if same_row and old.get(k)})
    if same_row and not complete and old.get("unsure"):
        entry["unsure"] = old["unsure"]
    if same_row and old.get("history"):
        entry.update(history=True, history_lines=old.get("history_lines"))
    if marks is not None:  # who made a page that is no row, as its fetch showed it: the values of its « Written by » lines
        entry["marks"] = sorted(marks)
    # An entity page's compiled truth as its fetch read it, so that an edit inside the section is
    # measured against the cap; a partial read keeps what the last fetch saw.
    if compiled_truth is not None:
        entry["compiled_truth"] = compiled_truth
    elif same_row and not complete and isinstance(old.get("compiled_truth"), str):
        entry["compiled_truth"] = old["compiled_truth"]
    _write_json(path, entry)
    return entry


_CHILD_PAGE = re.compile(r'<page\s+url="([^"]+)"')
_CHILD_TITLED = re.compile(r'<page\s+url="([^"]+)"[^>]*>([^<]*)</page>')


def _resolved_of(packs: Optional[Dict[str, dict]], binding: Optional[dict]) -> Optional[dict]:
    if not packs or not binding:
        return None
    try:
        return checks.resolve_pack(packs[binding.get("pack")], binding.get("modules"), packs)
    except (KeyError, checks.PackError):
        return None


def _history_title(resolved: Optional[dict], title: Any) -> bool:
    return bool(resolved) and checks.is_history_title(title, resolved)


def mark_history(session_id: str, connection: str, page_id: Any, lines: Optional[int] = None,
                 env: Optional[Dict[str, str]] = None, unread: str = "") -> None:
    """Remember a page as an entity's history page (never ``wiki``), with the ④ lines it holds when
    they were read (``lines``); ``None`` keeps the count already known, if any."""
    def change(old):
        old.pop("wiki", None)
        old["history"] = True
        old["history_lines"] = lines if lines is not None else old.get("history_lines")
    _on_page(session_id, connection, page_id, env, change, unread, "listed under an entity")


def _on_page(session_id: str, connection: str, page_id: Any, env: Optional[Dict[str, str]], change: Any, unread: str = "",
             source: str = "listed under a wiki page") -> None:
    """``change`` what is known of a page that is no row of a pack database; one not known yet is known by its place alone (``unread``)."""
    ident = checks.normalize_id(str(page_id or ""))
    if not ident:
        return
    path = _page_file(session_id, ident, env)
    old = _read_json(path)
    if not isinstance(old, dict) or old.get("connection") != connection:
        old = {"connection": connection, "database": None, "pack_row": False, "properties": {}, "complete": False, "source": source,
               "deleted": False, "unread": unread, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if old.get("pack_row"):
        return
    change(old)
    _write_json(path, old)


def mark_wiki(session_id: str, connection: str, page_id: Any, env: Optional[Dict[str, str]] = None, unread: str = "") -> None:
    """Remember a page as part of a knowledge tree or of the company wiki (the cache key keeps
    the name ``wiki``): one the session saw listed under the wiki root, an entity's row or another
    such page, or made there itself. The guard then holds a page created under it, and an edit of
    it, to the sources section. In which wiki it is, if any, is ``place_page``'s."""
    _on_page(session_id, connection, page_id, env, lambda old: old if old.get("history") else old.update(wiki=True), unread)


def place_page(session_id: str, connection: str, page_id: Any, marked: Iterable[str], env: Optional[Dict[str, str]] = None, source: str = "",
               under: Optional[str] = None, unread: str = "", **known: Any) -> None:
    """Remember in which of the ``marked`` wikis (``checks.marked_wikis``) a page is: ``source``, its data source, or none of them.
    ``under``: the place in words that the page listing it gives it; None when the wiki, the page's own fetch or its creation says it, which holds
    over a list. ``known``: what else the call showed (``author``, ``created``, ``alone``)."""
    marked = sorted(marked)

    def change(old):
        held = (old.get("wiki_source") in marked or (isinstance(old.get("outside"), list) and set(marked) <= set(old["outside"]))) and _placed(old) is old
        if under is None or not held or ("under" in old and not _was_read(old)):
            for key in ("wiki_source", "outside", "under", "alone"):
                old.pop(key, None)
            old.update({"wiki_source": source} if source else {"outside": marked}, **({"under": under} if under is not None else {}))
            if not source and under is None:
                old.pop("author", None)
                old.pop("fields", None)
        shown = known.pop("fields", None) or {}
        old.update(known, **({"fields": dict(old.get("fields") or {}, **shown)} if shown else {}))
    if marked:
        _on_page(session_id, connection, page_id, env, change, unread, "listed under a page")


def _reread(session_id: str, connection: str, page_id: str, env: Optional[Dict[str, str]], path: str, chain: bool, **shown: Any) -> None:
    """After a fetch of a page that is no row: its place in words, and what goes with it. A page found in another place than before
    was moved, so where it was is known no more, nor who wrote it by the property of the wiki it was in; and a place that only the
    list of the pages above it proved is known no more when a fetch does not show that list."""
    def change(old):
        if "path" in old and old["path"] != path:
            for key in ("outside", "under", "alone", "seen") + (() if old.get("created") else ("wiki_source", "author", "fields")):
                old.pop(key, None)
        elif not chain and "under" not in old:
            old.pop("outside", None)
        old.update(shown, path=path)
        old["fetched"] = time.time()
        old.setdefault("seen", old["fetched"])
    _on_page(session_id, connection, page_id, env, change)


def _wiki_file(session_id: str, source: str, env: Optional[Dict[str, str]] = None) -> Path:
    return session_dir(session_id, env) / "wikis" / (source + ".json")


def _follow_reading(session_id: str, connection: str, source: str, data: dict, result: dict, every: bool, env: Optional[Dict[str, str]] = None) -> None:
    """Follow a reading of a wiki: with no filter, from its first page of rows to its last; or filtered on a title alone, when one page of
    rows holds every answer. A page that was there when the reading began, and that it should have returned and did not, is not in that
    wiki. Rows mode stops at 100 rows and gives no cursor (28-12-2026), so a larger wiki is read in view mode, on a view that a fetch of
    the wiki showed to give every row (``_wiki_views``). ``every``: each row returned gave its address; one that did not could be any page."""
    path, cursor, whole = _wiki_file(session_id, source, env), data.get("start_cursor"), result.get("has_more") is False and every
    before = _read_json(path) or {}
    if before.get("connection") != connection:
        before = {"connection": connection}
    if data.get("mode") == "view":
        if set(data) - {"mode", "view_url", "filter_properties", "page_size", "start_cursor"} or (before.get("views") or {}).get(_view_id(data)) is not True:
            return
    elif data.get("mode") != "rows" or set(data) - {"mode", "data_source_url", "filter", "filter_properties", "limit", "sort", "start_cursor"}:
        return
    if data.get("filter"):
        title = _asked_title(data["filter"])
        if title and whole and not cursor:
            _write_json(path, dict(before, titles=dict(before.get("titles") or {}, **{title: time.time()})))
        return
    if cursor and cursor != before.get("next"):
        return
    began = before.get("began") if cursor else time.time()
    _write_json(path, dict(before, began=began, next=result.get("next_cursor") if every else None, **({"whole": began} if whole else {})))


def _view_id(data: dict) -> str:
    """The view a view mode query reads, in either form of its address."""
    text = str(data.get("view_url") or "")
    return checks.normalize_id(text if text.lower().startswith("view://") else text.partition("v=")[2]) or ""


def _wiki_views(session_id: str, connection: str, database: Optional[dict], marked: Iterable[str], env: Optional[Dict[str, str]] = None) -> None:
    """Keep the views a fetch of a wiki lists, each with whether it gives every row (``notionread.parse_database``)."""
    for source in [s for s in (database or {}).get("data_source_ids") or [] if s in marked]:
        path = _wiki_file(session_id, source, env)
        before = _read_json(path) or {}
        if before.get("connection") != connection:
            before = {"connection": connection}
        _write_json(path, dict(before, views={v["view_id"]: bool(v.get("every_row")) for v in database.get("views") or []
                                              if v.get("view_id") and v.get("data_source_id") == source}))


def _wiki_of_view(session_id: str, connection: str, data: dict, marked: Iterable[str], env: Optional[Dict[str, str]] = None) -> str:
    """The wiki a view belongs to, among the views a fetch of one showed; "" when none did."""
    view = _view_id(data) if data.get("mode") == "view" else ""
    held = {i: _read_json(_wiki_file(session_id, i, env)) or {} for i in marked} if view else {}
    return next((i for i, e in held.items() if e.get("connection") == connection and view in (e.get("views") or {})), "")


def _asked_title(asked: Any) -> str:
    """The title a filter asks for, when it asks for nothing else (``checks._author_query``)."""
    one = asked.get("filters") if isinstance(asked, dict) and set(asked) == {"type", "operator", "filters"} else None
    one = one[0] if isinstance(one, list) and len(one) == 1 and isinstance(one[0], dict) else {}
    value = one.get("value") if isinstance(one.get("value"), dict) else {}
    return str(value.get("value") or "") if one.get("propertyType") == "title" and one.get("operator") == "string_contains" and value.get("type") == "exact" else ""


def wikis_read(session_id: str, connection: str, env: Optional[Dict[str, str]] = None) -> Dict[str, dict]:
    """{data source: {"whole": when the last whole reading of that wiki began, "titles": {title: when it was asked for}}} (``_follow_reading``)."""
    folder = session_dir(session_id, env) / "wikis"
    entries = {path.stem: _read_json(path) for path in folder.glob("*.json")} if folder.is_dir() else {}
    return {i: {"whole": e.get("whole") or 0, "titles": e.get("titles") or {}} for i, e in entries.items() if isinstance(e, dict) and e.get("connection") == connection}


def _marking_file(session_id: str, env: Optional[Dict[str, str]] = None) -> Path:
    return session_dir(session_id, env) / "marking.json"


def _says_who_wrote(session_id: str, connection: str, source: Optional[str], names: Iterable[str], env: Optional[Dict[str, str]] = None) -> None:
    """Remember a database the binding does not name whose rows have the property Written by, as its schema or one of its rows showed it."""
    path = _marking_file(session_id, env)
    held = _read_json(path) or {}
    if source and checks.WRITTEN_BY in names and source not in (held.get(connection) or []):
        _write_json(path, dict(held, **{connection: list(held.get(connection) or []) + [source]}))


def wiki_fields(write: dict) -> Dict[str, str]:
    """The Status, Author and Agent a write or a row of a wiki gives, as ``fields`` keeps them."""
    return {n: str(checks._first(write[n]) or "") for n in checks.WIKI_FIELDS if n != checks.WRITTEN_BY and n in write}


def unmarked_pages(session_id: str, connection: str, env: Optional[Dict[str, str]] = None, only: Optional[Iterable[str]] = None,
                   wanted: Iterable[str] = ()) -> Dict[str, List[str]]:
    """The pages this session made in a wiki, each with the properties it does not say yet: Written by, and the others of ``wanted``
    (``checks.wiki_field_values``)."""
    folder = session_dir(session_id, env) / "pages"
    found: Dict[str, List[str]] = {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        entry = _read_json(path)
        if (isinstance(entry, dict) and entry.get("connection") == connection and entry.get("created") and entry.get("wiki_source")
                and not entry.get("deleted") and (only is None or path.stem in only)):
            said = dict(entry.get("fields") or {}, **{checks.WRITTEN_BY: entry.get("author")})
            missing = [n for n in list(wanted) or [checks.WRITTEN_BY] if not said.get(n)]
            if missing:
                found[path.stem] = missing
    return found


def unmarked_of(session_id: str, connection: str, binding: dict, packs: Optional[Dict[str, dict]], agent_id: Any = None,
                only: Optional[Iterable[str]] = None, env: Optional[Dict[str, str]] = None) -> Tuple[List[str], Dict[str, str]]:
    """(the pages ``unmarked_pages`` names in this workspace, {property: its value in words} of what they lack; empty when the
    workspace was built before ``checks.fields_in_wikis``: Written by alone is asked there)."""
    resolved = _resolved_of(packs, binding)
    values = checks.wiki_field_values(binding, agent_id) if resolved and checks.fields_in_wikis(binding, resolved) else {}
    found = unmarked_pages(session_id, connection, env, only, values)
    return list(found), {n: v for n, v in values.items() if any(n in missing for missing in found.values())}


def author_note(session_id: str, connection: str, binding: dict, packs: Optional[Dict[str, dict]], page_id: Any = None, env: Optional[Dict[str, str]] = None) -> str:
    """The query that says who wrote a page this session read and may now edit, given before the guard has to refuse for it
    (``checks.author_unknown``), once a page: ``page_id``, the page a fetch just showed, else the last three it showed, as a skill
    that writes loads."""
    resolved = _resolved_of(packs, binding)
    if not resolved or not checks.marked_wikis(binding, resolved):
        return ""
    entries = {page_id: None} if page_id else {p.stem: _read_json(p) or {} for p in (session_dir(session_id, env) / "pages").glob("*.json")}
    if not page_id:
        read = [i for i, e in entries.items() if e.get("connection") == connection and e.get("fetched")]
        entries = {i: None for i in sorted(read, key=lambda i: entries[i]["fetched"])[-3:]}
    said = []
    for ident in entries:
        known = known_row(session_id, connection, ident, env)
        asked = checks.author_unknown(known, binding, resolved, {"wikis_read": wikis_read(session_id, connection, env)}, ident, ahead=True) if known else None
        if asked and not known.get("deleted") and not checks.persons_page(known) and once(session_id, "author", ident, env):
            said.append("abrain: %s, %s" % (checks._page_named(known, resolved, {"page_id": ident}), asked))
    return "\n".join(said)


def said(session_id: str, what: str, env: Optional[Dict[str, str]] = None) -> List[str]:
    """The pages a session said ``what`` of (``once``)."""
    held = (_read_json(session_dir(session_id, env) / "said.json") or {}).get(what)
    return held if isinstance(held, list) else []


def deciding(session_id: str, connection: str, env: Optional[Dict[str, str]] = None) -> dict:
    """What ``checks.decider`` tells whose a decision is with: the rows this session read or wrote, and the person's own People page."""
    def own() -> List[str]:
        import reflex  # its table is read for a decision alone
        return reflex.own_pages(state_root(env), connection)
    return {"row": lambda ident: read_row(session_id, connection, ident, env=env), "own_pages": own}


def replacement_asked(session_id: str, connection: str, binding: dict, idents: Iterable[Any], env: Optional[Dict[str, str]] = None) -> None:
    """Remember the colleagues' decisions that a row this session just accepted replaces: the person was asked with it (``checks._someone_elses``),
    so that taking the old row out of force asks nothing more."""
    context = deciding(session_id, connection, env)
    for ident in idents:
        row = context["row"](ident) or {}
        props = row.get("properties") or {}
        if row.get("database") == "Decisions" and checks._first(props.get("Status")) == "Accepted":
            for old in checks._refs(props.get("Supersedes")):
                if checks.decider((context["row"](old) or {}).get("properties"), binding, context)[0] == "member":
                    once(session_id, "put", old, env)


def once(session_id: str, what: str, ident: str, env: Optional[Dict[str, str]] = None) -> bool:
    """True the first time a session says ``what`` of a page, False afterwards."""
    path = session_dir(session_id, env) / "said.json"
    said = _read_json(path) or {}
    if ident in (said.get(what) or []):
        return False
    said[what] = list(said.get(what) or []) + [ident]
    _write_json(path, said)
    return True


UNMARKED = ("abrain: %s, made in a wiki by this session, %s not say who wrote %s yet: send notion-update-page on %s, command update_properties, with "
            "\"Written by\": \"Agent\" among its properties (its Status goes in the same call)")


UNSAID = ("abrain: %s, made in a wiki by this session, %s not say all its wiki asks yet: send notion-update-page on %s, command update_properties, with, "
          "among its properties, %s (its Confidence goes in the same call)")


def unmarked_note(pages: List[str], values: Optional[Dict[str, str]] = None) -> str:
    many = len(pages) > 1
    if pages and values:
        return UNSAID % (", ".join("https://app.notion.com/p/" + i for i in pages), "do" if many else "does", "each" if many else "it", "; ".join(values.values()))
    return UNMARKED % (", ".join("https://app.notion.com/p/" + i for i in pages), "do" if many else "does", "them" if many else "it",
                       "each" if many else "it") if pages else ""


def is_wiki_parent(session_id: str, connection: str, binding: dict, packs: Optional[Dict[str, dict]], page_id: Any = None,
                   data_source_id: Any = None, env: Optional[Dict[str, str]] = None) -> bool:
    """Whether pages nested under this parent are knowledge or company wiki pages: the wiki root
    (its page, or its data source when it is a Notion wiki), the row of an entity database (a
    entity, whose knowledge tree hangs there), or a page already known as one of them."""
    return wiki_place(session_id, connection, binding, packs, page_id, data_source_id, env=env) is not None


def wiki_place(session_id: str, connection: str, binding: dict, packs: Optional[Dict[str, dict]], page_id: Any = None,
               data_source_id: Any = None, marked: Iterable[str] = (), env: Optional[Dict[str, str]] = None) -> Optional[str]:
    """None when the pages under this parent are no knowledge or wiki pages (``is_wiki_parent``), else their wiki's data source when
    it is one of ``marked`` (``checks.marked_wikis``), "" when they are in none of those: under an entity's row, or where a line of
    the text says who wrote; ``UNPLACED`` when the session cannot tell, for a page it knew before it recorded that."""
    wiki = (binding.get("pages") or {}).get("wiki") or {}
    marked = set(marked)
    held = lambda *ids: next((i for i in (checks.normalize_id(str(v or "")) for v in ids) if i in marked), "")  # noqa: E731
    source = checks.normalize_id(str(data_source_id or ""))
    if source:  # the company wiki's data source, or a v3 wiki the binding records
        if source == checks.normalize_id(str(wiki.get("page_id") or "")) and held(wiki.get("data_source_id")):
            return held(wiki.get("data_source_id"))  # named by its page, as a view's address does
        known = source == checks.normalize_id(str(wiki.get("data_source_id") or "")) or checks.recorded_wiki(binding, source)
        return held(source, *[e.get("data_source_id") for e in checks.wiki_entries(binding).values()
                              if source in {checks.normalize_id(str(e.get(k) or "")) for k in ("page_id", "database_id")}]) if known else None
    ident = checks.normalize_id(str(page_id or ""))
    if not ident:
        return None
    name = checks.recorded_wiki(binding, ident)
    if ident == checks.normalize_id(str(wiki.get("page_id") or "")) or name:
        return held((checks.wiki_entries(binding).get(name) or {}).get("data_source_id") if name else None,
                    wiki.get("data_source_id") if ident == checks.normalize_id(str(wiki.get("page_id") or "")) else None)
    entry = _placed(_read_json(_page_file(session_id, ident, env)))
    if not isinstance(entry, dict) or entry.get("connection") != connection:
        return None
    if entry.get("wiki_source") in marked:
        return entry["wiki_source"]
    if entry.get("wiki"):
        return "" if _outside(entry, marked) else UNPLACED
    db = _pack_database(packs, binding, entry.get("database")) if entry.get("pack_row") else None
    return (UNPLACED if entry.get("alone") else "") if db and db["kind"] == "entity" else None


def _outside(entry: Optional[dict], marked: Iterable[str]) -> bool:
    """Whether the pages below a page or a row are in none of the ``marked`` wikis, as far as its own place says it."""
    entry = _placed(entry) or {}
    return not entry.get("alone") and (bool(entry.get("pack_row")) or (isinstance(entry.get("outside"), list) and set(marked) <= set(entry["outside"])))


def _was_read(entry: dict) -> bool:
    """Whether a fetch showed the page itself, now or before this version, not only a page that lists it."""
    return bool(entry.get("complete") or entry.get("fetched"))


def _placed(entry: Optional[dict]) -> Optional[dict]:
    """A page's entry without the place a page that lists it gave, once its own fetch does not give the same (``path``): a list may
    show a page that sits elsewhere, and a fetch that gives no place confirms nothing. Until that fetch, the list is all there is."""
    if not isinstance(entry, dict) or "under" not in entry or not _was_read(entry) or (entry.get("path") and entry["path"].strip() == entry["under"]):
        return entry
    return {k: v for k, v in entry.items() if k not in ("wiki_source", "outside", "under", "alone")}


def remember_read(session_id: str, connection: str, tool: str, tool_input: dict, tool_response: Any,
                  bindings: Dict[str, dict], packs: Optional[Dict[str, dict]] = None,
                  env: Optional[Dict[str, str]] = None) -> List[str]:
    """Cache what a successful read or create of a bound connection showed; the page ids kept."""
    binding = bindings.get(connection)
    if binding is None:
        return []
    kept: List[str] = []
    resolved = _resolved_of(packs, binding)
    marked, says = (checks.marked_wikis(binding, resolved), checks.marks_in_properties(binding, resolved)) if resolved else ({}, False)
    place = lambda **parent: wiki_place(session_id, connection, binding, packs, marked=marked, env=env, **parent)  # noqa: E731
    if tool == "notion-fetch":
        for page_id, found in parse_fetch(tool_response):
            database, pack_row = _classify(binding, found["data_source_id"])
            db = _pack_database(packs, binding, database) if pack_row else None
            compiled = checks.compiled_truth_text(found.get("body"), resolved) if db and db["kind"] == "entity" else None
            if _store(session_id, connection, page_id, database, pack_row, found["properties"], True, "fetch", env,
                      _title_of(packs, binding, database), deleted=found.get("deleted"), kinds=_kinds_of(packs, binding, database),
                      compiled_truth=compiled, marks=None if pack_row else checks._wiki_marks(found.get("body"))):
                kept.append(page_id)
            history = not pack_row and _history_title(resolved, (found.get("properties") or {}).get("title"))
            if history:
                mark_history(session_id, connection, page_id, found.get("history_lines"), env)  # its lines, as this fetch showed them
            above = [place(data_source_id=found["data_source_id"])] + [
                p for i in found.get("ancestor_ids") or [] for p in (place(data_source_id=i), place(page_id=i))]
            source, words = next((p for p in above if p and p != UNPLACED), ""), (found.get("path") or "").strip()
            row_of_another = bool(found["data_source_id"]) and above[0] is None  # a database of its own, though it may sit in a wiki
            if not pack_row:
                if not history and any(p is not None for p in above):  # a page of a root that is a Notion wiki, or under a page of one
                    mark_wiki(session_id, connection, page_id, env)
                if says:
                    names = found["properties"]
                    _reread(session_id, connection, page_id, env, words, bool(found.get("chain")), exact=checks.exact_title(names.get("title")),
                            row_of=found["data_source_id"] if row_of_another else None,
                            **({"author": str(checks._first(names[checks.WRITTEN_BY]) or "")} if checks.WRITTEN_BY in names and not row_of_another else {}))
                    if row_of_another:  # its rows are not the wiki's; what is below them may be
                        place_page(session_id, connection, page_id, marked, env, **({} if found.get("chain") and not source else {"alone": True}))
                        _says_who_wrote(session_id, connection, found["data_source_id"], names, env)
                    elif source or found.get("chain"):
                        place_page(session_id, connection, page_id, marked, env, source)
            elif marked and source:  # a database of the brain that sits in a wiki
                path = _page_file(session_id, page_id, env)
                _write_json(path, dict(_read_json(path) or {}, alone=True))
            where, entry = place(page_id=page_id), _read_json(_page_file(session_id, page_id, env))
            title = str(checks.plain_text(checks._first(checks._normalize_properties(found["properties"], _title_of(packs, binding, database)).get(
                _title_of(packs, binding, database) or "title"))) or "").strip()
            titles, sits = found.get("child_titles") or {}, " / ".join(part for part in (words, title) if part)
            for child in found.get("children") or []:  # the pages its index lists: history pages by their title, else wiki pages
                if where is not None:
                    if _history_title(resolved, titles.get(child)):
                        mark_history(session_id, connection, child, None, env)
                    else:
                        mark_wiki(session_id, connection, child, env, unread="listed")  # whose text, and its mark, no fetch showed
                if marked and title and ((where and where != UNPLACED) or where == "" or _outside(entry, marked)):  # they are where it is
                    place_page(session_id, connection, child, marked, env, source=where or "", under=sits, unread="listed")
        if marked and not kept:
            _wiki_views(session_id, connection, notionread.parse_database(tool_response), marked, env)
        schema = notionread.parse_schema(tool_response) if says and checks.WRITTEN_BY in str(tool_response) and not kept else None
        if schema and schema.get("data_source_id") and place(data_source_id=schema["data_source_id"]) is None and not _classify(binding, schema["data_source_id"])[1]:
            _says_who_wrote(session_id, connection, schema["data_source_id"], schema["properties"], env)
    elif tool == "notion-query-data-sources":
        # Only a query of one pack database's data source, or of a view the binding lists among
        # that database's own views, is kept: another view or source says nothing certain about
        # the rows it returns.
        ds, db_id, rows = parse_query(tool_input, tool_response)
        data = _query_data(tool_input)
        by_view = _wiki_of_view(session_id, connection, data, marked, env)
        wiki = by_view or (place(data_source_id=ds or db_id) if ds or db_id else None)
        if wiki is not None and (ds or wiki):
            listed, result = _result_rows(tool_response)
            asked = data.get("filter_properties", "all")
            # A column missing from a row means an empty one when the query names it (in both modes, 28-12-2026), or in rows mode when it
            # names none: a view may hide the column.
            shows = wiki and ((isinstance(asked, list) and checks.WRITTEN_BY in asked) or (asked == "all" and data.get("mode") == "rows"))
            for page_id, row in listed:  # the place of a wiki's page, which its own fetch may not name; and who wrote it, when asked
                mark_wiki(session_id, connection, page_id, env, unread="listed")
                if wiki:
                    said = {"author": str(checks._first(row.get(checks.WRITTEN_BY)) or "")} if shows or checks.WRITTEN_BY in row else {}
                    said["fields"] = wiki_fields(row)
                    place_page(session_id, connection, page_id, marked, env, source=wiki, unread="listed", **said)
            if wiki and (ds or by_view):
                _follow_reading(session_id, connection, wiki, data, result, len(listed) == len(result.get("results") or []), env)
            return []
        database, pack_row = _classify(binding, ds, db_id)
        if not pack_row:
            if says and ds:
                _says_who_wrote(session_id, connection, ds, {name for _id, row in _result_rows(tool_response)[0] for name in row}, env)
            return []
        title, kinds = _title_of(packs, binding, database), _kinds_of(packs, binding, database)
        for page_id, found in rows:
            if _store(session_id, connection, page_id, database, True, found["properties"], False, "query", env, title, kinds=kinds):
                kept.append(page_id)
    elif tool == "notion-create-pages":
        pages = [p for p in (tool_input.get("pages") or []) if isinstance(p, dict)]
        ids = created_ids(tool_input, tool_response)
        if not pages or len(ids) != len(pages):
            return []
        parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
        raw = parent.get("data_source_id") or parent.get("database_id")
        where = place(page_id=parent.get("page_id"), data_source_id=raw)
        if marked and where in (None, UNPLACED) and not raw:
            where = checks.placed_in(known_row(session_id, connection, parent.get("page_id"), env), binding, resolved) or where  # as the guard judged it (``checks._marked_parent``)
        source = where if where and where != UNPLACED else ""
        above = _read_json(_page_file(session_id, checks.normalize_id(str(parent.get("page_id") or "")) or "?", env))
        outside = where == "" or (not raw and _outside(above, marked))
        database, pack_row = _classify(binding, checks.normalize_id(str(raw)) if raw else None)
        if where is None and not pack_row and (
                raw or notionread.created_pages(tool_response) is None or _classify(binding, checks.normalize_id(str(parent.get("page_id") or "")))[1]):
            return []  # a database the binding does not list, or no list of the pages made: what they are is not certain
        if where is not None or not pack_row:  # a page the session made in a wiki, its own children and edits held to the sources; or under another page
            for page_id, page in zip(ids, pages):
                title = checks._page_title(checks._normalize_properties(page.get("properties")))
                unread = "" if where is not None else "created"
                if _history_title(resolved, title):  # a history page it opened: the lines it was made with
                    mark_history(session_id, connection, page_id, checks.history_line_count(page.get("content")), env, unread=unread)
                elif where is not None:
                    mark_wiki(session_id, connection, page_id, env)
                _on_page(session_id, connection, page_id, env, lambda old: old.update(created=True, **({"properties": {"title": title}} if title and (where is None or source) else {})), unread, "create")
                if source or outside:
                    said = str(checks._first((page.get("properties") or {}).get(checks.WRITTEN_BY)) or "")
                    place_page(session_id, connection, page_id, marked, env, source, **(
                        dict({"author": said} if said else {}, fields=wiki_fields(page.get("properties") or {})) if source else {}))
            return ids
        title, kinds = _title_of(packs, binding, database), _kinds_of(packs, binding, database)
        for page_id, page in zip(ids, pages):
            if _store(session_id, connection, page_id, database, True, page.get("properties") or {}, False,
                      "create", env, title, kinds=kinds):
                kept.append(page_id)
    return kept


def remember_write(session_id: str, connection: str, tool_input: dict, packs: Optional[Dict[str, dict]] = None,
                   bindings: Optional[Dict[str, dict]] = None, env: Optional[Dict[str, str]] = None,
                   tool_response: Any = None) -> bool:
    """Merge a successful property update into the cached row, so the next update is judged on
    the row as it now is. A row not cached stays unknown. An update that ran in the background
    (``notionread.is_async_task``: it may still fail) is not merged: the properties it wrote
    become unknown, and the row partial, so the next update that depends on them asks for a
    fetch."""
    if tool_input.get("command") == "insert_content":
        return _count_insert(session_id, connection, tool_input, env, tool_response)
    if tool_input.get("command") == "update_content":
        return _compiled_after_edit(session_id, connection, tool_input, packs, bindings, env, tool_response)
    if tool_input.get("command") != "update_properties" or not isinstance(tool_input.get("properties"), dict):
        return False
    page_id = checks.normalize_id(str(tool_input.get("page_id") or ""))
    if not page_id:
        return False
    path = _page_file(session_id, page_id, env)
    old = _read_json(path)
    if not old or old.get("connection") != connection:
        return False
    title = _title_of(packs, (bindings or {}).get(connection), old.get("database"))
    kinds = _kinds_of(packs, (bindings or {}).get(connection), old.get("database"))
    written = checks._normalize_properties(tool_input["properties"], title)
    props = dict(old.get("properties") or {})
    waits = notionread.is_async_task(tool_input, tool_response)
    if old.get("wiki_source") and checks.WRITTEN_BY in written:  # the mark this session set; unknown again when the write may still fail
        old.pop("author", None)
        if not waits:
            old["author"] = str(checks._first(written[checks.WRITTEN_BY]) or "")
    if not old.get("pack_row"):  # what a page of a wiki says of itself, set by this session; unknown again when the write may still fail
        fields = {n: v for n, v in (old.get("fields") or {}).items() if n not in written}
        old["fields"] = fields if waits else dict(fields, **wiki_fields(written))
    if waits:
        for name in written:
            props.pop(name, None)
        old.update(properties=props, complete=False, source="update in the background", unsure=sorted(set(old.get("unsure") or []) | set(written)), at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        _write_json(path, old)
        return False
    props.update(checks.stored_properties(written, title, kinds))
    if checks._first(written.get("Status")) == "Accepted":
        old["accepted"] = True  # by this session, on the person's yes
    if checks._first(written.get("Status")) == "Superseded" or any(not checks._is_empty(written.get(p)) for p in ("Valid to", "Valid until")):
        old["ended"] = True  # by this session, today or on a later day
    old.update(properties=props, source="update", unsure=[n for n in old.get("unsure") or [] if n not in written], at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    _write_json(path, old)
    return True


def _compiled_after_edit(session_id: str, connection: str, tool_input: dict, packs: Optional[Dict[str, dict]],
                         bindings: Optional[Dict[str, dict]], env: Optional[Dict[str, str]], tool_response: Any) -> bool:
    """A successful update_content on an entity page carries its edit into the cached compiled truth, so the next edit is
    measured on the section as it now is; one that ran in the background drops it until the page is fetched again."""
    page_id = checks.normalize_id(str(tool_input.get("page_id") or ""))
    path = _page_file(session_id, page_id, env) if page_id else None
    old = _read_json(path) if path else None
    if not isinstance(old, dict) or old.get("connection") != connection or not isinstance(old.get("compiled_truth"), str):
        return False
    if notionread.is_async_task(tool_input, tool_response):
        old.pop("compiled_truth", None)
    else:
        after = checks.apply_to_compiled_truth(old["compiled_truth"], tool_input, _resolved_of(packs, (bindings or {}).get(connection)))
        if after is None:
            return False
        old["compiled_truth"] = after
    old.update(source="update", at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    _write_json(path, old)
    return True


def compiled_truth_room(session_id: str, connection: str, page_id: Any, bindings: Dict[str, dict], packs: Optional[Dict[str, dict]],
                        env: Optional[Dict[str, str]] = None, aim: bool = False) -> str:
    """« compiled truth: 1,900 of 2,048 bytes » for an entity page whose section the cache holds, measured as the guard measures
    it; "" for any other page. A session cannot count it: the cap is in UTF-8 bytes, and a partial edit does not show the rest.
    ``aim``, after a read: a text over ``checks.compiled_truth_aim`` also has what a rewrite aims at."""
    text = (known_row(session_id, connection, page_id, env) or {}).get("compiled_truth")
    spec = (_resolved_of(packs, bindings.get(connection)) or {}).get("compiled_truth")
    if not isinstance(text, str) or not spec:
        return ""
    size, cap = checks.compiled_truth_bytes(text), int(spec["max_bytes"])
    target = checks.compiled_truth_aim(cap)
    return "compiled truth: {:,} of {:,} bytes".format(size, cap) + (
        "; a rewrite aims at {:,} and keeps every exception and condition".format(target) if aim and size > target else "")


def created_rows(session_id: str, connection: str, env: Optional[Dict[str, str]] = None) -> List[dict]:
    """The pack rows this session created through that connection, as the guard reads them (``context["created_rows"]``):
    {"page_id", "database", "properties"}. A create that ran in the background recorded none (``created_ids``)."""
    folder = session_dir(session_id, env) / "pages"
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        entry = _read_json(path)
        if isinstance(entry, dict) and entry.get("connection") == connection and entry.get("created") and entry.get("pack_row"):
            found.append({"page_id": path.stem, "database": entry.get("database"), "properties": entry.get("properties") or {}})
    return found


def known_decisions(session_id: str, connection: str, env: Optional[Dict[str, str]] = None) -> List[dict]:
    """The rows of Decisions this session wrote or read through that connection: {"page_id", "properties"}. The one read of an entity
    (``reference/read-an-entity.md``) covers several bases at once, so its rows are not kept (``remember_read``) and are not among them."""
    folder = session_dir(session_id, env) / "pages"
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        entry = _read_json(path)
        if isinstance(entry, dict) and entry.get("connection") == connection and entry.get("database") == "Decisions" and entry.get("pack_row"):
            found.append({"page_id": path.stem, "properties": entry.get("properties") or {}})
    return found


def chat_sources(session_id: str, connection: str, env: Optional[Dict[str, str]] = None) -> List[str]:
    """The Sources rows this session read or wrote whose Channel is Chat (``checks.CHAT_SOURCE``): the conversation's own rows,
    which the guard's one timeline row per source does not hold."""
    spec = checks.CHAT_SOURCE
    folder = session_dir(session_id, env) / "pages"
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        entry = _read_json(path)
        if (isinstance(entry, dict) and entry.get("connection") == connection and entry.get("database") == spec["database"]
                and checks._first((entry.get("properties") or {}).get(spec["property"])) == spec["value"]):
            found.append(path.stem)
    return found


def read_a_drop(session_id: str, connection: str, env: Optional[Dict[str, str]] = None) -> bool:
    """Whether this session read a row of the Inbox through that connection: the text of an unknown hand is then in its context,
    whichever skill read it (``checks._digest_findings``)."""
    folder = session_dir(session_id, env) / "pages"
    for path in folder.glob("*.json") if folder.is_dir() else []:
        entry = _read_json(path)
        if isinstance(entry, dict) and entry.get("connection") == connection and entry.get("database") == checks.INBOX:
            return True
    return False


def _replaces(decision: dict, fact: str) -> bool:
    """Whether a decision, as this session knows it, ends a fact: Accepted, with no end of its own (one that has only sets the fact
    aside for a time), and its Why links the fact, which no relation between the two registers does."""
    return (checks._first(decision.get("Status")) == "Accepted" and fact in str(decision.get("Why") or "").replace("-", "").lower()
            and not decision.get("Valid until"))


def superseding_rows(session_id: str, connection: str, page_id: Any, database: Optional[str],
                     env: Optional[Dict[str, str]] = None) -> List[str]:
    """The rows of that database this session read or wrote whose pair relation (``checks.pair_relation``: Supersedes) names
    the page: its successors, which let the guard take Status Superseded. A fact's may be a decision, which holds the
    value itself, no fact repeating it (packs 3.1.0): ``_replaces``."""
    relation = checks.pair_relation(database)
    target = checks.normalize_id(str(page_id or ""))
    folder = session_dir(session_id, env) / "pages"
    if not relation or not target or not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob("*.json")):
        entry = _read_json(path)
        if not isinstance(entry, dict) or entry.get("connection") != connection:
            continue
        props = entry.get("properties") or {}
        if entry.get("database") == database and target in checks._refs(props.get(relation)):
            found.append(path.stem)
        elif database == "Facts & Beliefs" and entry.get("database") == "Decisions" and _replaces(props, target):
            found.append(path.stem)
    return found


def _count_insert(session_id: str, connection: str, tool_input: dict, env: Optional[Dict[str, str]],
                  tool_response: Any) -> bool:
    """A successful insert on a history page adds its ④ lines to the count; one that ran in the
    background (it may still fail) makes the count unknown until the page is fetched again."""
    page_id = checks.normalize_id(str(tool_input.get("page_id") or ""))
    path = _page_file(session_id, page_id, env) if page_id else None
    old = _read_json(path) if path else None
    if not isinstance(old, dict) or old.get("connection") != connection or not old.get("history"):
        return False
    count = old.get("history_lines")
    if notionread.is_async_task(tool_input, tool_response):
        count = None
    elif isinstance(count, int) and not isinstance(count, bool):
        count += checks.history_line_count(tool_input.get("content"))
    old.update(history_lines=count, source="insert", at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    _write_json(path, old)
    return count is not None


# ---------------------------------------------------------------------------------------------
# Pages seen only as a stub

def _stub_file(session_id: str, page_id: str, env: Optional[Dict[str, str]] = None) -> Path:
    return session_dir(session_id, env) / "stubs" / (page_id + ".json")


def _fetched_ids(tool_input: Any, read: Any) -> List[str]:
    """The page a fetch named (its ``id``, an id or an address) and the page its result holds, when
    it could be read."""
    ids = []
    named = checks.normalize_id(str((tool_input or {}).get("id") or "")) if isinstance(tool_input, dict) else None
    if named:
        ids.append(named)
    if read is not None:
        for page_id, _found in parse_fetch(read):
            if page_id not in ids:
                ids.append(page_id)
    return ids


def _short_file(session_id: str, ident: str, env: Optional[Dict[str, str]] = None) -> Path:
    return session_dir(session_id, env) / "shortened" / (ident + ".json")


def mark_shortened(session_id: str, connection: str, tool_input: dict, tool_response: Any, size: int, call: str,
                   env: Optional[Dict[str, str]] = None) -> None:
    """A fetch whose result the model is given short (``runs.shortened``): its page is a stub for the guard and its database is not
    read whole, as with a result saved to a file. ``hooks/observe.py`` records the same call at the same time, from the whole
    result: the mark carries the call's id, and another fetch alone lifts it (``remember_fetch_seen``)."""
    database = notionread.parse_database(tool_response) or {}
    for ident in _fetched_ids(tool_input, tool_response) + [database.get("database_id")] + list(database.get("data_source_ids") or []):
        if ident:
            _write_json(_short_file(session_id, ident, env), {"connection": connection, "size": "{:,} characters".format(size), "call": call})


def _shown_short(session_id: str, connection: str, ident: str, env: Optional[Dict[str, str]] = None) -> Optional[dict]:
    record = _read_json(_short_file(session_id, ident, env))
    return record if isinstance(record, dict) and record.get("connection") == connection else None


def remember_fetch_seen(session_id: str, connection: str, tool_input: dict, tool_response: Any, read: Any = None,
                        env: Optional[Dict[str, str]] = None, call: str = "") -> Optional[dict]:
    """After a notion-fetch: mark its page ``stub`` when the model saw the result as a stub
    (``notionread.stubbed``), else lift the mark: the latest fetch decides. ``read`` is what the hook
    could read of the result (the saved file, read back), which names the page too. A stub's file
    may feed the cache of rows (``remember_read``), never this mark. Returns the stub, or None."""
    seen = notionread.stubbed(tool_response)
    record = {"connection": connection, "stub": bool(seen), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if seen:
        record.update(wording=seen["wording"], size=seen["size"])
    held = {page_id for page_id, _found in parse_fetch(read)} if seen and read is not None else set()

    def lift(ident):
        short = _short_file(session_id, ident, env)
        if short.is_file() and (_read_json(short) or {}).get("call") != call:  # given short by another call: this one shows it
            short.unlink(missing_ok=True)

    for page_id in _fetched_ids(tool_input, read):  # ``read``: the hook read that page's whole text, though the model did not
        lift(page_id)
        _write_json(_stub_file(session_id, page_id, env), dict(record, read=page_id in held))
    # A database fetched whole: the rows' cache keeps pages only, so the
    # guard learns here that the session read it, by its id, its data sources' and the id the fetch named.
    database = None if seen else notionread.parse_database(read if read is not None else tool_response)
    if database:
        named = _fetched_ids(tool_input, None)
        for ident in [database["database_id"]] + list(database.get("data_source_ids") or []) + named:
            lift(ident)
            _write_json(_database_file(session_id, ident, env), {"connection": connection, "at": record["at"]})
    return seen


def _database_file(session_id: str, ident: str, env: Optional[Dict[str, str]] = None) -> Path:
    return session_dir(session_id, env) / "databases" / (ident + ".json")


def database_read(session_id: str, connection: str, ident: Any, env: Optional[Dict[str, str]] = None) -> bool:
    """Whether this session fetched that database whole, through that connection."""
    ident = checks.normalize_id(str(ident or ""))
    record = _read_json(_database_file(session_id, ident, env)) if ident else None
    return isinstance(record, dict) and record.get("connection") == connection and not _shown_short(session_id, connection, ident, env)


def stub_of(session_id: str, connection: str, page_id: Any, env: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """{"wording", "size", "read"} when this session's latest fetch of the page came back as a stub, else None."""
    ident = checks.normalize_id(str(page_id or ""))
    if not ident:
        return None
    short = _shown_short(session_id, connection, ident, env)
    if short:
        return {"wording": "shortened", "size": short.get("size"), "read": True}
    record = _read_json(_stub_file(session_id, ident, env))
    if not isinstance(record, dict) or record.get("connection") != connection or record.get("stub") is not True:
        return None
    return {"wording": record.get("wording"), "size": record.get("size"), "read": record.get("read") is True}


def _moment(at: Any) -> float:
    """The end of the second an entry was written, for one kept before ``seen`` was."""
    try:
        return time.mktime(time.strptime(str(at)[:19], "%Y-%m-%dT%H:%M:%S")) + 1
    except ValueError:
        return 0


def known_row(session_id: str, connection: str, page_id: Any, env: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """The cached entry of a page for ``context["pages"]``, or None."""
    ident = checks.normalize_id(str(page_id or ""))
    if not ident:
        return None
    entry = _read_json(_page_file(session_id, ident, env))
    if not isinstance(entry, dict) or entry.get("connection") != connection:
        return None
    if not entry.get("pack_row"):
        entry = _placed(entry)
        return {"pack_row": False, "properties": entry.get("properties") or {}, "deleted": bool(entry.get("deleted")),
                "wiki": bool(entry.get("wiki")), "history": bool(entry.get("history")), "history_lines": entry.get("history_lines"),
                "marks": entry.get("marks"), "unread": str(entry.get("unread") or ""), "wiki_source": str(entry.get("wiki_source") or ""),
                "outside": entry.get("outside") if isinstance(entry.get("outside"), list) else None, "path": str(entry.get("path") or ""),
                "author": entry.get("author"), "fields": entry.get("fields") or {}, "alone": bool(entry.get("alone")), "row_of": entry.get("row_of"),
                "created": bool(entry.get("created")), "exact": str(entry.get("exact") or ""),
                "seen": entry.get("seen") or _moment(entry.get("at")), "fetched": entry.get("fetched"),
                "row_says": bool(entry.get("row_of")) and entry["row_of"] in ((_read_json(_marking_file(session_id, env)) or {}).get(connection) or [])}
    known = {"database": entry.get("database"), "properties": entry.get("properties") or {},
             "complete": bool(entry.get("complete")), "deleted": bool(entry.get("deleted")),
             "created": bool(entry.get("created")), "unsure": entry.get("unsure") or []}
    if isinstance(entry.get("compiled_truth"), str):
        known["compiled_truth"] = entry["compiled_truth"]
    return known


def read_row(session_id: str, connection: str, page_id: Any, tool_input: Optional[dict] = None,
             env: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """``known_row`` for a write to the page itself. A page known by its place alone (``unread``: "created" under a page, or
    "listed" by a query of its wiki or by the page above it) is None until a fetch: its place serves the pages made under it. The properties of one the
    session created are the exception, its Status and Confidence being set after the create."""
    entry = known_row(session_id, connection, page_id, env)
    if entry and entry.get("unread"):
        values = isinstance(tool_input, dict) and tool_input.get("command") == "update_properties" and tool_input.get("is_skill") is not True
        if entry["unread"] != "created" or not values:
            return None
    return entry


# ---------------------------------------------------------------------------------------------
# Hook input helpers

def connection_of(hook_input: dict, bindings: Dict[str, dict]) -> Tuple[Optional[str], str]:
    """(connection, tool) of a tool event: the MCP server's own name when the event carries it
    and a binding knows it, else the server segment of the tool name."""
    connection, tool = checks.parse_tool_name(str(hook_input.get("tool_name") or ""))
    server = hook_input.get("mcp_server")
    if isinstance(server, dict) and server.get("name") in bindings:
        connection = server["name"]
    elif connection in checks.SEARCH_SERVER_NAMES or (isinstance(server, dict) and server.get("name") in checks.SEARCH_SERVER_NAMES):
        # The plugin's search server names the workspace in its ``connection`` argument; with one binding, that one.
        named = (hook_input.get("tool_input") or {}).get(checks.SEARCH_ARGUMENT) if isinstance(hook_input.get("tool_input"), dict) else None
        connection = str(named) if named else (next(iter(bindings)) if len(bindings) == 1 else None)
    return connection, tool


def project_dir(hook_input: dict, env: Optional[Dict[str, str]] = None) -> Optional[str]:
    env = os.environ if env is None else env
    return env.get("CLAUDE_PROJECT_DIR") or hook_input.get("cwd")
