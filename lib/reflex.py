"""abrain: push-based context, GBrain's retrieval reflex, from a local alias table.

Information, never a restraint: a pointer line says that the
brain holds an entity page and where; it orders nothing, and a session may ignore it.

- **The table.** One folder per connection, ``<state folder>/reflex/<connection>/``, beside the
  builds' journal (``lib/runs.py``, ``journal``), never in a repository and never in Git: one JSON
  file per entity database, holding each entity page's name and its Aliases (split on commas and
  line breaks), by page id. One file per database, not one per connection, because the hooks of one
  event run in parallel and the queries of several databases may be answered at once (the same
  reason ``lib/session.py`` keeps one file per page). ``/abrain:connect`` builds it and
  ``/abrain:doctor`` refreshes it, as the person, through ``notion-query-data-sources`` in SQL mode,
  one query per entity database of the binding's pack (``table_query``), paged with ``LIMIT`` and
  ``OFFSET``: rows mode returns at most 100 rows with no cursor, and People may hold more. A page
  is followed by the next while it comes back full or says ``has_more`` (false proves nothing: a
  real SQL page as long as its LIMIT said false); a page that repeats the rows of the page before
  (a server that ignores ``OFFSET``) stops the paging. A filtered query (a filter, a ``WHERE``, a
  view) never replaces a database's table.
- **Left out.** A row of a database that declares the pack's Sensitive property is kept only when
  the result carries that property and its value is the pack's ``none``: an empty value, a result
  without the column, or an SQL query that may rename its columns keeps nothing (GBrain's push path
  is world-only). The catch-all row is left out too: its one-word name fires at sentence starts.
- **The person writing** has their page marked in the table (``self``: their Notion account on it, or their name on a page that
  names no account): a prompt that names it speaks of them, not of an entity to look up. It gets no pointer.
- **A Concepts name that is one plain word** (``_common_word``: no digit, no capital after its first letter) matches only where its
  capital is its own: « open it in Figma », not « Hosting is down », where the word opens the sentence, a line, a list item or a
  quotation (``_opens``). In lower case it never matches. No list of words, and each other alias of the row follows its own form.
- **A name is not kept past the access to it.** Notion's refusal « not found » of an entity database's query deletes its file (``lost``),
  and a file whose reading began more than ``MAX_DAYS`` ago gives no pointer (``load``): the start-up text then names the command that
  reads it again (``old``). A row whose access is taken away alone goes at the next refresh, or with the file's age.
- **The pointer** (``pointers``, called by ``hooks/prompt.py`` on ``UserPromptSubmit``). The prompt
  is matched against the table with GBrain's rules: a multi-word name or alias whatever its case, a
  single word only as written; whole words; the longest name first where two overlap. One line of
  fact per match, at most three per prompt, each entity once per session (one empty file per page
  id under ``<session>/pointed``). A name held by several entity pages is one line naming them all.
  Nothing is printed when nothing matches; no Notion call is made. ``ABRAIN_REFLEX=off`` turns it
  off (the ablation arm). A prompt that is a typed command (``/...``) gets no pointer.
- **The canary** (``canary_file``): ``<state folder>/sessions/<session>/reflex.jsonl``, one JSON line
  per pointer line added (time, the prompt's words, the line's characters, and each page it names:
  connection, entity, database, page id). ``additionalContext`` leaves no transcript entry, so this
  file is what shows a pointer was injected (the benchmark's canary).

Standard library only, and no import of the plugin's other modules: the prompt hook runs on every
prompt and stays one small process.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

PAGE = 100
MAX_LINES = 3
SWITCH = "ABRAIN_REFLEX"
OFF = ("off", "0", "false", "no")
NAME_ROOM = 60       # characters of a name shown in a line
ALIAS_ROOM = 30      # characters of an alias shown
ALIASES_SHOWN = 4
CONNECTION_ROOM = 30  # characters of a connection's name, named when two connections have a table
PAGES_SHOWN = 3      # pages named in the line of a name several pages hold
CONCEPTS = "Concepts"  # offers, tools, terms: the database whose names may be common words
MAX_DAYS = 7         # a table older than this names nothing until it is read again
MIN_TERM = 2         # a one-character alias names nothing
MAX_WORDS = 8        # the longest name matched, in words
PROMPT_ROOM = 100000  # characters of a prompt read
CANARY = "reflex.jsonl"  # in the session's state folder: one JSON line per pointer line added (canary_file)

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")
_HEX = re.compile(r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}")
_PAGE_ID = re.compile(r"^[0-9a-f]{32}$")
_TOKEN = re.compile(r"\w+")
_TAG = re.compile(r"<[^>]+>")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_SPACE = re.compile(r"\s+")
_OFFSET = re.compile(r"\bOFFSET\s+(\d+)", re.IGNORECASE)
_LIMIT = re.compile(r"\bLIMIT\s+(\d+)", re.IGNORECASE)


# ---------------------------------------------------------------------------------------------
# Where things are

def _hex(ident: Any) -> Optional[str]:
    match = _HEX.search(str(ident or ""))
    return match.group(0).replace("-", "").lower() if match else None


def _dashed(ident: Any) -> str:
    raw = _hex(ident) or str(ident)
    return "%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:]) if len(raw) == 32 else raw


def url(page_id: str) -> str:
    """A page's address as Notion's fetch and rows results give it."""
    return "https://app.notion.com/p/%s" % (_hex(page_id) or page_id)


def table_folder(root: Path, connection: Optional[str] = None) -> Path:
    folder = Path(root) / "reflex"
    return folder / (_SAFE.sub("_", connection) or "none") if connection is not None else folder


def table_file(root: Path, connection: str, database: str) -> Path:
    return table_folder(root, connection) / ((_SAFE.sub("_", database) or "database") + ".json")


def _write(path: Path, data: Any) -> None:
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


def _read(path: Path) -> Optional[dict]:
    try:
        with open(str(path), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ---------------------------------------------------------------------------------------------
# The table: built and refreshed by the commands' hook (lib/runs.py)

def table_query(data_source_id: str, title: str, aliases: Optional[str] = None, sensitive: Optional[str] = None,
                offset: int = 0, limit: int = PAGE, account: Optional[str] = None) -> dict:
    """The ``data`` of the notion-query-data-sources that reads one page of an entity database for
    the table: its address and the columns the table needs, in creation order (``url`` breaks ties),
    so that ``OFFSET`` pages through a stable list."""
    source = "collection://%s" % _dashed(data_source_id)
    columns = ", ".join(["url"] + ['"%s"' % c for c in (title, aliases, sensitive, account) if c])
    return {"mode": "sql", "data_source_urls": [source],
            "query": 'SELECT %s FROM "%s" ORDER BY createdTime ASC, url ASC LIMIT %d OFFSET %d' % (columns, source, limit, offset)}


def spec_query(spec: dict, offset: int = 0) -> dict:
    return table_query(spec["data_source_id"], spec["title"], spec.get("aliases"), spec.get("sensitive"), offset,
                       account=spec.get("account"))


def query_window(tool_input: Any) -> Tuple[int, int, str]:
    """(offset, limit, mode) of a notion-query-data-sources call as it was made."""
    data = tool_input.get("data") if isinstance(tool_input, dict) and isinstance(tool_input.get("data"), dict) else tool_input
    data = data if isinstance(data, dict) else {}
    query = data.get("query")
    if query is not None or data.get("mode") == "sql" or data.get("data_source_urls") is not None:
        text = str(query or "")
        offset, limit = _OFFSET.search(text), _LIMIT.search(text)
        return (int(offset.group(1)) if offset else 0), (int(limit.group(1)) if limit else 0), "sql"
    try:
        limit = int(data.get("limit") or data.get("page_size") or PAGE)
    except (TypeError, ValueError):
        limit = PAGE
    return 0, limit, "rows"


def filtered(tool_input: Any) -> bool:
    """Whether a query reads only some rows (a rows-mode filter, an SQL WHERE, a view): its page
    is not the database's, so it never replaces the table's."""
    data = tool_input.get("data") if isinstance(tool_input, dict) and isinstance(tool_input.get("data"), dict) else tool_input
    data = data if isinstance(data, dict) else {}
    return bool(data.get("filter") or data.get("view_url") or re.search(r"\b(?:WHERE|HAVING|GROUP\s+BY)\b", str(data.get("query") or ""), re.IGNORECASE))


def _text(value: Any) -> str:
    """A value as plain text: a list's items joined, markup and a link's address dropped."""
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] == "[":
        try:
            value = json.loads(value)
        except ValueError:
            pass
    if isinstance(value, (list, tuple)):
        value = ", ".join(_text(v) for v in value)
    text = _LINK.sub(r"\1", _TAG.sub("", str(value)))
    return text.replace("**", "").strip()


def split_aliases(value: Any, name: str = "") -> List[str]:
    out: List[str] = []
    for part in re.split(r"[,\n\r]+", _text(value)):
        alias = _SPACE.sub(" ", part).strip()
        if alias and alias != name and alias not in out:
            out.append(alias)
    return out


def _is_me(me: dict, page: dict, account: Any) -> bool:
    accounts = [_hex(i) for i in _HEX.findall(json.dumps(account))] if account else []
    if accounts:
        return _hex(me.get("id")) in accounts
    name = str(me.get("name") or "").strip().casefold()
    return bool(name) and name in [n.casefold() for n in [page["name"]] + page["aliases"]]


def record(root: Path, connection: str, spec: dict, rows: Sequence[Tuple[str, dict]], tool_input: Any,
           skip_ids: Iterable[str] = (), columns_kept: bool = True, has_more: Optional[bool] = None,
           me: Optional[dict] = None) -> dict:
    """Record one page of an entity database's rows (``(page id, properties)``, as
    ``notionread.parse_rows`` reads them) into the table, and say what it held and what comes next.
    ``spec``: database, data_source_id, title, aliases, sensitive (None when the database declares
    none), none, account (the property holding a person's Notion account, People only). ``columns_kept``: False for an SQL query
    that may rename its columns. ``me``: the person writing, {"id", "name"}, whose page is marked."""
    offset, limit, mode = query_window(tool_input)
    path = table_file(root, connection, spec["database"])
    source = _hex(spec["data_source_id"])
    held = _read(path) if offset > 0 else None
    pages: Dict[str, dict] = dict(held.get("pages") or {}) if held and held.get("data_source_id") == source else {}
    skip = {_hex(i) for i in skip_ids if _hex(i)}
    sensitive = spec.get("sensitive")
    found = {"read": len(rows), "kept": 0, "left_out": 0, "no_column": False, "renamed": False, "repeated": False,
             "offset": offset, "complete": False, "next": None}
    carried = False
    read_ids = sorted({_hex(p) for p, _props in rows if _hex(p)})
    for page_id, props in rows:
        page_id = _hex(page_id)
        if not page_id or page_id in skip or not isinstance(props, dict):
            continue
        name = _SPACE.sub(" ", _text(props.get(spec["title"]))).strip()
        if not name:
            continue
        if sensitive:
            if mode == "sql" and not columns_kept:
                found["renamed"] = True
                found["left_out"] += 1
                continue
            if sensitive not in props:
                found["left_out"] += 1
                continue
            carried = True
            if _text(props.get(sensitive)) != spec.get("none", "None"):
                found["left_out"] += 1
                continue
        pages[page_id] = {"name": name, "aliases": split_aliases(props.get(spec["aliases"]), name) if spec.get("aliases") else []}
        if spec.get("account") and me and _is_me(me, pages[page_id], props.get(spec["account"])):
            pages[page_id]["self"] = True
        found["kept"] += 1
    found["no_column"] = bool(sensitive) and not carried and found["left_out"] > 0 and not found["renamed"]
    previous = held if held and held.get("data_source_id") == source else {}
    # More rows: a page as long as its LIMIT, or has_more true (false proves nothing in SQL mode); an empty page ends it.
    unpaged = mode == "rows" or not limit  # rows mode, or an SQL query with no LIMIT: no offset to follow
    full = bool(rows) and (len(rows) >= limit > 0 or has_more is True or (not limit and len(rows) >= PAGE))
    if unpaged and full:
        found["next"] = spec_query(spec, 0)  # the table pages in SQL mode, from the start
    elif full and offset > 0 and read_ids and set(read_ids) <= set(previous.get("last_page") or []):
        found["repeated"] = True  # the rows of the page before, again: the server did not page
    elif full:
        found["next"] = spec_query(spec, offset + len(rows))
    else:
        found["complete"] = True
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _write(path, {"connection": connection, "database": spec["database"], "data_source_id": source, "at": now,
                  "started": previous.get("started") if offset > 0 and previous.get("started") else now,
                  "complete": found["complete"], "stopped": found["repeated"], "last_page": read_ids, "pages": pages})
    found["held"] = len(pages)
    return found


def note(spec: dict, found: dict) -> str:
    """What one page of the table's build held, and the next call when there is one."""
    database = spec["database"]
    text = "%s: %d row(s) read from offset %d; %d kept" % (database, found["read"], found["offset"], found["kept"])
    if found["left_out"]:
        why = ("the query may rename its columns (an alias, a join or a sub-query), so its %s values are not trusted" % spec["sensitive"]
               if found["renamed"] else "the result holds no %s value for them" % spec["sensitive"] if found["no_column"]
               else "%s is not %s or not set" % (spec["sensitive"], spec.get("none", "None")))
        text += ", %d left out (%s)" % (found["left_out"], why)
    text += "."
    if found["next"]:
        return text + " Next: notion-query-data-sources with data %s." % json.dumps(found["next"], ensure_ascii=False)
    if found["repeated"]:
        return text + (" This page holds the same rows as the one before: the server did not page by OFFSET, so the table keeps "
                       "the %d entity page(s) of %s it has, and paging stops here." % (found["held"], database))
    return text + " %s is complete: %d entity page(s) in the table." % (database, found["held"])


def status(root: Path, connection: str, specs: Sequence[dict]) -> Tuple[List[str], List[str], int]:
    """(the databases whose table is complete, those whose paging stopped early, the entity pages
    the table holds) of one connection."""
    done, stopped, total = [], [], 0
    for spec in specs:
        data = _read(table_file(root, connection, spec["database"]))
        if data and data.get("data_source_id") == _hex(spec["data_source_id"]):
            total += len(data.get("pages") or {})
            if data.get("complete"):
                done.append(spec["database"])
            elif data.get("stopped"):
                stopped.append(spec["database"])
    return done, stopped, total


def first_calls(specs: Sequence[dict]) -> str:
    """The queries that build or refresh a connection's table, one per entity database."""
    return "; ".join("data %s (%s)" % (json.dumps(spec_query(s), ensure_ascii=False), s["database"]) for s in specs)


# ---------------------------------------------------------------------------------------------
# A table that no longer says what the person may read

_LOST = re.compile(r"(?:data[_ ]source|database|object)[_ ]not[_ ]found|could not find (?:data[_ ]source|database)", re.IGNORECASE)


def _stale(data: dict, now: Optional[float] = None) -> bool:
    """Whether a table's reading began more than ``MAX_DAYS`` ago, or does not say when."""
    try:
        began = datetime.strptime(str(data.get("started") or data.get("at")), "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except ValueError:
        return True
    return (time.time() if now is None else now) - began > MAX_DAYS * 86400


def old(root: Path, connections: Iterable[str]) -> List[str]:
    """Those of these connections that hold a table too old to be used."""
    out = []
    for connection in connections:
        folder = table_folder(root, connection)
        tables = [_read(p) for p in sorted(folder.glob("*.json"))] if folder.is_dir() else []
        if any(t and t.get("pages") and _stale(t) for t in tables):
            out.append(connection)
    return out


def lost(root: Path, connection: str, tool_input: Any, error: str) -> List[str]:
    """Delete the table of each database that a refused query names and Notion no longer finds; their names. The refusal's own text
    says which one when the query reads several."""
    if not _LOST.search(str(error or "")):
        return []
    asked = {i.replace("-", "").lower() for i in _HEX.findall(json.dumps(tool_input))}
    named = {i.replace("-", "").lower() for i in _HEX.findall(str(error))} & asked
    gone = named or (asked if len(asked) == 1 else set())
    folder, out = table_folder(root, connection), []
    for path in sorted(folder.glob("*.json")) if gone and folder.is_dir() else ():
        data = _read(path) or {}
        if data.get("data_source_id") in gone:
            path.unlink()
            out.append(str(data.get("database") or path.stem))
    return out


# ---------------------------------------------------------------------------------------------
# The pointer: read by the prompt hook, from the table only

def load(root: Path) -> List[dict]:
    """Every entity page of every connection's table that is not too old: id, name, aliases, database, connection."""
    entries: List[dict] = []
    folder = table_folder(root)
    if not folder.is_dir():
        return entries
    for path in sorted(folder.glob("*/*.json")):
        data = _read(path)
        if not data or not isinstance(data.get("pages"), dict) or _stale(data):
            continue
        for page_id, page in data["pages"].items():
            if not isinstance(page, dict) or not _PAGE_ID.match(str(page_id)) or not page.get("name"):
                continue
            aliases = page.get("aliases") if isinstance(page.get("aliases"), list) else []
            entries.append({"id": page_id, "name": str(page["name"]), "aliases": [str(a) for a in aliases],
                            "self": page.get("self") is True, "database": str(data.get("database") or path.stem), "connection": str(data.get("connection") or path.parent.name)})
    return entries


def own_pages(root: Path, connection: str) -> List[str]:
    """The People page of the person writing, as the table marks it (``self``), whatever the table's age: the mark says nothing of anyone else."""
    pages = (_read(table_file(root, connection, "People")) or {}).get("pages")
    return [i for i, page in pages.items() if isinstance(page, dict) and page.get("self") is True] if isinstance(pages, dict) else []


def table_pages(root: Path, connection: str) -> Optional[Dict[str, dict]]:
    """One connection's table by page id: page id -> {"name", "database"}; None when no table of that connection was built, or one is too old. Read by
    /abrain:setup for an entity's title and by /abrain:doctor to compare the abrain lines' entity lines."""
    folder = table_folder(root, connection)
    if not folder.is_dir() or not any(folder.glob("*.json")) or old(root, [connection]):
        return None
    return {e["id"]: {"name": e["name"], "database": e["database"]} for e in load(root) if e["connection"] == connection}


def _normal(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'")
    return _SPACE.sub(" ", text)


def _term(text: str) -> Tuple[str, int]:
    """A name or alias as matched: whitespace folded, cut to its first and last word; its words."""
    text = _normal(text)
    tokens = list(_TOKEN.finditer(text))
    if not tokens:
        return "", 0
    return text[tokens[0].start():tokens[-1].end()], len(tokens)


def _common_word(term: str) -> bool:
    """One word, no digit, no capital after its first letter (« Hosting »; not « SEO », « WhatsApp » or « Managed hosting »). A
    script without capitals does not tell, so its words are kept."""
    return " " not in term and not re.search(r"\d", term) and term[1:] == term[1:].lower() and term.lower() != term.upper()


_BEFORE = 40  # characters read before a word to tell whether it opens a sentence
_OPENING = re.compile(
    r"(?:^(?:[\s>#*+•◦▪‣·|–—-]|\(?\w{1,3}[.)]|\[[ xX]?\])*"      # a line, a list item, a heading, a quoted line
    r"|(?:[.!?][\"'»”)\]*_]*(?:\s*[»”])?\s|[…:]\s*)"              # after a sentence's end or a colon
    r"|[«“„‹]\s*|(?<!\w)[\"'])"                                  # in an opening quote
    r"[\s(\[*_~`]*$")


def _opens(text: str, start: int) -> bool:
    """Whether the word at ``start`` opens a sentence, a line, a list item or a quotation: its capital may be the place's."""
    before = text[max(0, start - _BEFORE):start]
    if "\n" in before:
        before = before[before.rindex("\n") + 1:]
    elif start > _BEFORE:
        before = "x" + before  # cut inside a line
    return bool(_OPENING.search(before))


def match(prompt: str, entries: Sequence[dict]) -> List[Tuple[str, List[dict]]]:
    """[(the words of the prompt, the entity pages they name)], in the prompt's order, each set of
    pages once. A multi-word name or alias matches whatever its case, a single word only as written
    (GBrain, ALIAS_CONVENTIONS L52-L53); whole words only; the longest name first. The page of the person writing is named by
    nothing; a Concepts row's plain word (``_common_word``) counts only where it does not open a sentence."""
    exact: Dict[str, Dict[str, dict]] = {}
    folded: Dict[str, Dict[str, dict]] = {}
    inside = set()  # (term, page id) that match only where the word does not open a sentence
    longest = 0
    for item in entries:
        if item.get("self"):
            continue
        for raw in [item["name"]] + list(item.get("aliases") or []):
            term, words = _term(raw)
            if len(term) < MIN_TERM or words > MAX_WORDS:
                continue
            if item.get("database") == CONCEPTS and _common_word(term):
                if term == term.lower():
                    continue
                inside.add((term, item["id"]))
            book, key = (folded, term.casefold()) if " " in term else (exact, term)
            book.setdefault(key, {})[item["id"]] = item
            longest = max(longest, words)
    if not longest:
        return []
    text = "\n".join(_normal(l) for l in str(prompt or "")[:PROMPT_ROOM].splitlines())  # the lines kept: a word may open one
    tokens = list(_TOKEN.finditer(text))
    found: List[Tuple[str, List[dict]]] = []
    seen = set()
    i = 0
    while i < len(tokens):
        hit = None
        for n in range(min(longest, len(tokens) - i), 0, -1):
            span = _SPACE.sub(" ", text[tokens[i].start():tokens[i + n - 1].end()])
            pages = list(((folded.get(span.casefold()) if " " in span else exact.get(span)) or {}).values())
            if any((span, p["id"]) in inside for p in pages) and _opens(text, tokens[i].start()):
                pages = [p for p in pages if (span, p["id"]) not in inside]
            if pages:
                hit = (span, pages, n)
                break
        if not hit:
            i += 1
            continue
        key = frozenset(p["id"] for p in hit[1])
        if key not in seen:
            seen.add(key)
            found.append((hit[0], hit[1]))
        i += hit[2]
    return found


def _cut(text: str, room: int) -> str:
    text = _SPACE.sub(" ", str(text)).strip()
    return text if len(text) <= room else text[:room - 1].rstrip() + "…"


def line(span: str, pages: Sequence[dict], with_connection: bool = False) -> str:
    """One line of fact for one match."""
    def where(page: dict) -> str:
        return page["database"] + (" (connection %s)" % _cut(page["connection"], CONNECTION_ROOM) if with_connection else "")

    if len(pages) == 1:
        page = pages[0]
        text = "%s is an entity page in %s: %s" % (_cut(page["name"], NAME_ROOM), where(page), url(page["id"]))
        aliases = [_cut(a, ALIAS_ROOM) for a in page.get("aliases") or []]
        if aliases:
            shown = ", ".join(aliases[:ALIASES_SHOWN]) + (", and %d more" % (len(aliases) - ALIASES_SHOWN) if len(aliases) > ALIASES_SHOWN else "")
            text += " (aliases: %s)" % shown
        return text + "."
    named = ["%s in %s: %s" % (_cut(p["name"], NAME_ROOM), where(p), url(p["id"])) for p in pages[:PAGES_SHOWN]]
    more = "; and %d more" % (len(pages) - PAGES_SHOWN) if len(pages) > PAGES_SHOWN else ""
    return '"%s" names %d entity pages: %s%s.' % (_cut(span, NAME_ROOM), len(pages), "; ".join(named), more)


def shown(prompt: str, entries: Sequence[dict], seen: Iterable[str] = ()) -> List[Tuple[str, List[dict], str]]:
    """[(the words of the prompt, the entity pages they name, the pointer line)] for a prompt. A
    match whose pages were all pointed at before is skipped; at most MAX_LINES lines."""
    seen = set(seen)
    several = len({e.get("connection") for e in entries}) > 1
    out: List[Tuple[str, List[dict], str]] = []
    for span, pages in match(prompt, entries):
        ids = [p["id"] for p in pages]
        if all(i in seen for i in ids):
            continue
        if len(out) >= MAX_LINES:
            break
        out.append((span, list(pages), line(span, pages, several)))
        seen.update(ids)
    return out


def lines_for(prompt: str, entries: Sequence[dict], seen: Iterable[str] = ()) -> Tuple[List[str], List[str]]:
    """(the pointer lines for a prompt, the page ids they name that were not pointed at before)."""
    seen = set(seen)
    lines: List[str] = []
    pointed: List[str] = []
    for _span, pages, text in shown(prompt, entries, seen):
        lines.append(text)
        for page in pages:
            if page["id"] not in seen:
                seen.add(page["id"])
                pointed.append(page["id"])
    return lines, pointed


def canary_file(session_folder: Path) -> Path:
    """The reflex's canary in a session's state folder: one JSON line per pointer line the prompt
    hook added. Claude Code adds a hook's additionalContext as a system reminder with no transcript
    entry, so this file is what shows that a pointer was injected (the benchmark's canary)."""
    return Path(session_folder) / CANARY


def canary_files(root: Path) -> List[Path]:
    """Every session's canary under a state folder (``<root>/sessions/<session id>/reflex.jsonl``): one per
    session, as the guard's other session files are, for a benchmark that gives each run its own state folder."""
    folder = Path(root) / "sessions"
    return sorted(folder.glob("*/" + CANARY)) if folder.is_dir() else []


def canary_count(root: Path) -> int:
    """The pointer lines injected in every session of a state folder: one line of a canary each."""
    count = 0
    for path in canary_files(root):
        try:
            count += sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
        except OSError:
            continue
    return count


def _log(session_folder: Path, found: Sequence[Tuple[str, List[dict], str]]) -> None:
    """Append one JSON line per pointer line: when, the prompt's words, the line's length in
    characters, and each entity page it names (connection, entity, database, page id). A canary
    that cannot be written is left out: the pointer is still given."""
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    records = [json.dumps({"time": now, "words": span, "chars": len(text),
                           "pages": [{"connection": p.get("connection"), "entity": p.get("name"), "database": p.get("database"), "page": p.get("id")}
                                     for p in pages]}, ensure_ascii=False) for span, pages, text in found]
    try:
        Path(session_folder).mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(str(canary_file(session_folder)), "a", encoding="utf-8") as out:
            out.write("".join(r + "\n" for r in records))
    except OSError:
        pass


def is_off(env: Optional[Dict[str, str]] = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(SWITCH) or "").strip().lower() in OFF


def pointers(prompt: str, root: Path, session_folder: Path, env: Optional[Dict[str, str]] = None) -> str:
    """The prompt hook's text: the pointer lines, or "" (the switch is off, the prompt is a typed
    command, or it names no entity page not pointed at before in the session)."""
    if is_off(env) or str(prompt or "").lstrip().startswith("/"):
        return ""
    entries = load(Path(root))
    if not entries:
        return ""
    folder = Path(session_folder) / "pointed"
    seen = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
    found = shown(prompt, entries, seen)
    pointed = [p["id"] for _span, pages, _text in found for p in pages if p["id"] not in seen]
    if pointed:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        for ident in pointed:
            (folder / ident).touch()
    if found:
        _log(session_folder, found)
    return "\n".join(text for _span, _pages, text in found)
