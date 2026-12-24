"""abrain: what an agent writes alone, chosen by a person in ``/abrain:setup``.

An agent is a repository with a row in the Agents registry. Two properties of that row hold the choice, apart from the
relations that say what the agent works on:

- ``Writes alone``: ``Nothing``, ``Its projects`` (the memory of the pages named) or ``A whole field`` (``fields:`` of the pack);
- ``Rights over``: the pages, by title and id, the field, and when it was chosen, in words a person reads in Notion.

``/abrain:connect`` and setup keep them in this machine's binding as the agent's ``rights``. An agent whose row has no
``Writes alone`` has none, and nothing here holds it: it writes as it did before this version. A relation of the row never
gives a right.

``findings`` is the one place where the guard judges them, after ``checks.check_tool_call``. A write outside the rights is put
to the person (ASK, through ``lib/confirm.py`` where a prompt may not reach them); it is never refused for being outside.
It is refused only when the guard cannot tell: the page was not read, or this machine's copy of the rights is older than the
repository's.

What is alone, for « Its projects » and « A whole field »:

- a page named in the rights, and the pages under it; every row of the field's databases;
- a row about one of them. An evidence row (``EVIDENCE``) may also be about something else: an event of two projects is one row.
  Any other row that also names a project, dossier or deal outside the rights is asked;
- a wiki page linked to one of them, or under one of them;
- a new person, and what this session writes on an entity page it created; an Agent Memory row of the agent's own.

Everything else is asked: another project's page, an existing contact, a new project, a catalogue row, the Inbox, a schema.
Whoever writes, a change of an agent's scope or rights in the registry is asked too (``registry_findings``), but the very row
the person has just said yes to in setup.

Standard library only; reads the session's records (``lib/session.py``), never Notion.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from . import checks, notionread, session  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import notionread  # type: ignore
    import session  # type: ignore

ALONE, OVER = "Writes alone", "Rights over"
CHOICES = {"Nothing": "nothing", "Its projects": "projects", "A whole field": "field"}
WORDS = {v: k for k, v in CHOICES.items()}
# What a person sets on a registry row. A session that writes one of them, setup's confirmed row aside, asks.
GOVERNED = (ALONE, OVER, "Enabled", "May write", "Highest level", "Agent id")
REGISTRY = "Agents registry"

EVIDENCE = ("Timeline / Evidence", "Meetings", "Sources")
SCOPED = ("Projects", "Dossiers", "Deals")  # a link to one of these outside the rights makes a row somebody else's too
WIKI_LINKS = {"Organization": "Organizations", "Project": "Projects", "Concept": "Concepts", "Dossier": "Dossiers"}  # the wikis' relations

_ID = re.compile(r"[0-9a-f]{8}-?(?:[0-9a-f]{4}-?){3}[0-9a-f]{12}", re.IGNORECASE)
_CHOSEN = re.compile(r"chosen (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)")
_FIELD = re.compile(r"^\s*Field: ([^;·(]+?)\s*$")
_NAMED = re.compile(r"^\s*(.*?)\s*\(\s*(%s)\s*\)\s*$" % _ID.pattern, re.IGNORECASE)
_PLACED = re.compile(r'<(?:page|database)\s+url="([^"]+)"')  # in a page's text, this tag moves that page there


# ---------------------------------------------------------------------------------------------
# The two properties

def properties(rights: dict) -> Dict[str, str]:
    """The registry row's two properties for these rights."""
    def name(title: Any) -> str:
        return " ".join(re.sub(r"[;·()]", ",", str(title or "untitled")).split())
    parts = ["Field: %s" % f for f in rights.get("fields") or []]
    parts += ["%s (%s)" % (name(title), ident) for ident, title in (rights.get("pages") or {}).items()]
    return {ALONE: WORDS[rights["alone"]], OVER: "%s · chosen %s" % ("; ".join(parts) or "nothing", rights.get("chosen") or "")}


def parse(props: dict) -> Optional[dict]:
    """The rights a registry row holds, as the binding keeps them, or None when nobody chose. A choice this version does not know
    is read as the narrowest one."""
    choice = checks._first(props.get(ALONE))
    if not choice:
        return None
    text = str(checks._first(props.get(OVER)) or "")
    chosen = _CHOSEN.search(text)
    rights: Dict[str, Any] = {"alone": CHOICES.get(choice.strip(), "nothing"), "pages": {}, "fields": [], "chosen": chosen.group(1) if chosen else ""}
    if rights["alone"] == "nothing":
        return rights
    for part in text.split("·", 1)[0].split(";"):
        field, named = _FIELD.match(part), _NAMED.match(part)
        if field and rights["alone"] == "field":
            rights["fields"].append(field.group(1))
        elif named:
            rights["pages"][checks.normalize_id(named.group(2))] = checks.plain_text(named.group(1))
        else:  # a person's own edit in Notion: a link or a mention names the page too
            for ident in _ID.findall(part):
                rights["pages"].setdefault(checks.normalize_id(ident), "")
    return rights


def built(binding: dict, pack: dict) -> bool:
    """Whether the workspace was built with a pack that has the two properties."""
    since = ((pack["databases"].get(REGISTRY) or {}).get("properties") or {}).get(ALONE, {}).get("since")
    version = checks._version(binding.get("pack_version"))
    return bool(since) and (not version or version >= checks._version(since))


def scope(rights: dict, pack: Optional[dict] = None) -> str:
    """What the rights cover, in a person's words: « every project; the memory of Booking and Tidewater »."""
    declared = (pack or {}).get("fields") or {}
    parts = [str((declared.get(f) or {}).get("says") or f) for f in rights.get("fields") or []]
    names = [t or "a page" for t in (rights.get("pages") or {}).values()]
    if names:
        parts.append("the memory of %s" % (", ".join(names[:5]) + (" and %d more" % (len(names) - 5) if len(names) > 5 else "")))
    return "; ".join(parts) or "nothing"


# ---------------------------------------------------------------------------------------------
# Whose rights hold for a write

STALE = ("the rights of agent %s were chosen or changed on %s, and this machine's copy %s: a person types /abrain:connect here, which reads "
         "them, then send the same call again")


def of(bindings: Dict[str, dict], connection: Optional[str], agent: dict) -> Optional[dict]:
    """The rights that hold for this agent's writes through that connection, or None when nobody chose any (it then writes as
    before). ``stale``: why this machine's copy cannot be used. The repository's stamp tells only that; it never gives a right."""
    ident = agent.get("agent_id")
    if not ident:
        return None

    def held(name: Optional[str]) -> Optional[dict]:
        return (((bindings.get(name or "") or {}).get("agents") or {}).get(ident))
    here, home_name, stamp = held(connection), agent.get("connection"), None if agent.get("mismatch") else agent.get("rights")
    home = held(home_name)
    chosen = (home or {}).get("rights")
    if stamp and home_name in bindings:
        if not chosen:
            return {"alone": "nothing", "stale": STALE % (ident, stamp, "has none")}
        if chosen.get("chosen") and chosen["chosen"] < stamp:
            return {"alone": "nothing", "stale": STALE % (ident, stamp, "dates from %s" % chosen["chosen"])}
    if here is not None:
        return here.get("rights")
    # Not registered in this workspace: chosen in its own, its rights stop there.
    return {"alone": "nothing", "elsewhere": True} if chosen or stamp else None


# ---------------------------------------------------------------------------------------------
# The place of a page that is no row: what the session saw above it, and what it is linked to

def _place_file(session_id: str, ident: str, env: Optional[Dict[str, str]] = None):
    return session.session_dir(session_id, env) / "places" / (ident + ".json")


def place(session_id: str, connection: str, ident: str, env: Optional[Dict[str, str]] = None) -> Optional[dict]:
    held = session._read_json(_place_file(session_id, ident, env))
    return held if isinstance(held, dict) and held.get("connection") == connection else None


def _put(session_id: str, connection: str, ident: str, above: Iterable[str] = (), links: Optional[dict] = None, unsure: bool = False,
         env: Optional[Dict[str, str]] = None) -> None:
    old = place(session_id, connection, ident, env) or {"connection": connection, "above": [], "links": None}
    old["above"] = sorted(set(old["above"]) | {a for a in above if a and a != ident})
    if links is not None:
        old["links"] = dict(old.get("links") or {}, **links)
        old["unsure"] = unsure
    session._write_json(_place_file(session_id, ident, env), old)


def _links(props: Any) -> Optional[Dict[str, List[str]]]:
    """The entity pages a wiki page's relations name, by database; None when the values hold none of the relations."""
    named = checks._normalize_properties(props if isinstance(props, dict) else {})
    found = {db: [r for r in checks._refs(named[p]) if checks.normalize_id(r)] for p, db in WIKI_LINKS.items() if p in named}
    return found or None


def remember(session_id: str, connection: str, tool: str, tool_input: dict, response: Any, binding: dict,
             env: Optional[Dict[str, str]] = None) -> None:
    """Keep where a page sits, from a call that succeeded. ``hooks/observe.py`` calls it for an agent with rights only."""
    if tool == "notion-fetch":
        for ident, found in session.parse_fetch(response):
            _put(session_id, connection, ident, found["ancestor_ids"], _links(found["properties"]), env=env)
            for child in found["children"]:
                _put(session_id, connection, child, [ident], env=env)
    elif tool == "notion-query-data-sources":
        source, _db, rows = session.parse_query(tool_input, response)
        if source and checks._target_in_binding(binding, source)[1] != "database":
            session._write_json(_place_file(session_id, "queried", env), {"connection": connection})
            for ident, row in rows:
                _put(session_id, connection, ident, links=_links(row["properties"]) or {}, env=env)
    elif tool == "notion-create-pages":
        parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
        above = checks.normalize_id(str(parent.get("page_id") or ""))
        ids, pages = session.created_ids(tool_input, response), tool_input.get("pages") or []
        for ident, page in zip(ids, pages) if len(ids) == len(pages) else ():
            _put(session_id, connection, ident, [above] if above else [], _links((page or {}).get("properties")) or {}, env=env)
    elif tool == "notion-update-page":
        links, ident = _links(tool_input.get("properties")), checks.normalize_id(str(tool_input.get("page_id") or ""))
        if links and ident:  # one that ran in the background may still fail: what it wrote is unknown until the next fetch
            _put(session_id, connection, ident, links=links, unsure=notionread.is_async_task(tool_input, response), env=env)


# ---------------------------------------------------------------------------------------------
# The row a person has just confirmed in setup

def _confirmed_file(session_id: str, env: Optional[Dict[str, str]] = None):
    return session.session_dir(session_id, env) / "rights" / "row.json"


def allow_row(session_id: str, connection: str, tool: str, page_id: Optional[str], props: dict, env: Optional[Dict[str, str]] = None) -> None:
    """After the person's yes: this registry write, and no other, goes through (``confirmed``)."""
    session._write_json(_confirmed_file(session_id, env), {"connection": connection, "tool": tool, "page_id": page_id, "properties": props})


def row_done(session_id: str, env: Optional[Dict[str, str]] = None) -> None:
    try:
        _confirmed_file(session_id, env).unlink()
    except OSError:
        pass


def confirmed(session_id: str, connection: str, tool: str, tool_input: dict, binding: dict, env: Optional[Dict[str, str]] = None) -> bool:
    held = session._read_json(_confirmed_file(session_id, env))
    if not isinstance(held, dict) or (held.get("connection"), held.get("tool")) != (connection, tool):
        return False
    if tool == "notion-create-pages":
        pages, parent = tool_input.get("pages") or [], tool_input.get("parent")
        raw = (parent.get("data_source_id") or parent.get("database_id")) if isinstance(parent, dict) else None
        named = checks._target_in_binding(binding, checks.normalize_id(str(raw or "")) or "?")
        return len(pages) == 1 and named == (REGISTRY, "database") and set(pages[0]) <= {"properties", "icon"} and pages[0].get("properties") == held["properties"]
    return (tool_input.get("command") == "update_properties" and tool_input.get("properties") == held["properties"]
            and checks.normalize_id(str(tool_input.get("page_id") or "")) == checks.normalize_id(str(held.get("page_id") or "")))


# ---------------------------------------------------------------------------------------------
# The judgement

READ_FIRST = "the guard cannot tell whether %s is among what this agent writes alone: %s, then send the same call again"
_FETCH = "fetch it with notion-fetch"
_QUERY = ("its wiki's properties were not read, and its fetch does not show them: query that wiki (notion-query-data-sources, mode rows, on its "
          "collection:// address)")


class _Judge:
    """One call, against one agent's rights. ``page`` and ``row`` answer True (alone), False (asked) or None (not read: refused)."""

    def __init__(self, rights: dict, binding: dict, pack: dict, context: dict):
        self.pages = set(rights.get("pages") or {}) if rights["alone"] != "nothing" else set()
        self.whole = {db for f in rights.get("fields") or [] for db in ((pack.get("fields") or {}).get(f) or {}).get("databases") or []}
        self.binding, self.pack = binding, pack
        self.entry = context.get("row") or (lambda ident: None)
        self.place = context.get("place") or (lambda ident: None)
        self.own_row = checks.normalize_id(str((((binding.get("agents") or {}).get(context.get("agent_id")) or {}).get("page_id")) or ""))
        self.missing = _FETCH

    def database(self, row: Optional[dict]) -> Optional[dict]:
        return checks._database_by_name(self.pack, (row or {}).get("database"))

    def linked(self, database: Optional[str], ident: str) -> Optional[bool]:
        """A link to an entity page: True when it is within the rights, False when it makes the row another project's too, None
        for the rest (a person, a client, an offer): neither."""
        if ident in self.pages or database in self.whole:
            return True
        return False if database in SCOPED else None

    def row(self, db: dict, props: dict, known: bool, unsure: Iterable[str] = ()) -> Optional[bool]:
        """A row of a back-office database, by what it is about. ``known``: a property absent from ``props`` is empty."""
        if db["name"] in self.whole:
            return True
        specs = db["properties"]
        about = db["linked"] or [p for p, s in specs.items() if s["type"] == "relation" and not s.get("generated")
                                 and (self.pack["databases"].get(s.get("to") or "") or {}).get("kind") == "entity"]
        found, unread = [], False
        for prop in about:
            if not specs[prop]["active"]:
                continue
            if prop in unsure or (prop not in props and not known):
                unread = True
            found += [self.linked(specs[prop].get("to"), i) for i in (checks.normalize_id(r) for r in checks._refs(props.get(prop))) if i]
        if db["name"] in EVIDENCE:
            return True if True in found else (None if unread else False)
        if False in found:
            return False
        if db["name"] == "Agent Memory":  # its own lesson: it enters To validate, and a person makes it Active
            others = [r for r in checks._refs(props.get("Agent")) if checks.normalize_id(r) != self.own_row]
            return False if others else (None if unread or ("Agent" not in props and not known) else True)
        return None if unread else True in found

    def page(self, raw: Any, seen: Tuple[str, ...] = ()) -> Optional[bool]:
        """A page, whatever it is, as the session read it."""
        ident = checks.normalize_id(str(raw or ""))
        if not ident or ident in seen:
            return False
        if ident in self.pages:
            return True
        entry = self.entry(ident)
        db = self.database(entry)
        if db is not None:
            if db["name"] in self.whole or (db["kind"] == "entity" and entry.get("created")):
                return True
            if db["kind"] != "record":
                return False
            return self.row(db, entry["properties"], bool(entry.get("complete") or entry.get("created")), entry.get("unsure") or ())
        if ident == checks.normalize_id(str((self.binding.get("catch_all") or {}).get("page_id") or "")):
            return (self.binding.get("catch_all") or {}).get("database") in self.whole
        where = self.place(ident)
        if where is None or where.get("unsure"):
            return None if where or (entry is None and ident not in checks._binding_ids(self.binding)) else False
        found = [self.linked(name, i) for name, ids in (where.get("links") or {}).items() for i in ids]
        if False in found:
            return False
        if True in found or any(self.page(above, seen + (ident,)) for above in where["above"]):
            return True
        if (entry or {}).get("wiki") and where.get("links") is None and self.place("queried") is None:
            self.missing = _QUERY
            return None
        return False

    def relations(self, db: dict, before: dict, after: dict, known: bool) -> Optional[bool]:
        """What an entity page's write does to other pages: a link made or taken away shows on both."""
        answers = []
        for prop, value in after.items():
            spec = db["properties"].get(prop) or {}
            target = self.pack["databases"].get(spec.get("to") or "")
            if spec.get("type") != "relation" or target is None:
                continue
            if prop not in before and not known:
                return None
            for ident in set(checks._refs(value)) ^ set(checks._refs(before.get(prop))):
                answers.append(self.linked(target["name"], ident) is not False if target["kind"] == "entity" else bool(self.page(ident)))
        return all(answers)


def _both(*answers: Optional[bool]) -> Optional[bool]:
    return False if False in answers else (None if None in answers else True)


def _texts(tool_input: dict) -> Tuple[str, str]:
    """(what the call writes in a page's text, what it replaces)."""
    updates = [u for u in tool_input.get("content_updates") or [] if isinstance(u, dict)]
    new = [tool_input.get("new_str"), tool_input.get("content")] + [u.get("new_str") for u in updates]
    return "\n".join(str(n) for n in new if n), "\n".join(str(u.get("old_str") or "") for u in updates)


def _create(judge: _Judge, tool_input: dict) -> Optional[bool]:
    parent = tool_input.get("parent")
    if parent == "memory":
        return True  # the person's own memory
    parent = parent if isinstance(parent, dict) else {}
    raw = checks.normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or ""))
    name, kind = checks._target_in_binding(judge.binding, raw) if raw else (None, None)
    db = checks._database_by_name(judge.pack, name) if kind == "database" else None
    answers: List[Optional[bool]] = []
    for page in tool_input.get("pages") or []:
        page = page if isinstance(page, dict) else {}
        answers += [judge.page(i) is True for i in _PLACED.findall(str(page.get("content") or ""))]
        props = checks._normalize_properties(page.get("properties"), db["title"] if db else None)
        if page.get("as_template"):
            answers.append(False)
        elif db is None:
            found = [judge.linked(n, i) for n, ids in (_links(props) or {}).items() for i in ids]
            answers.append(False if False in found else True if True in found else judge.page(parent.get("page_id")))
        elif db["kind"] == "entity":
            answers.append((db["name"] == "People" or db["name"] in judge.whole) and judge.relations(db, {}, props, True))
        else:
            answers.append(judge.row(db, props, True) if db["kind"] == "record" or db["name"] in judge.whole else False)
    return _both(*answers)


def _update(judge: _Judge, tool_input: dict) -> Optional[bool]:
    ident = checks.normalize_id(str(tool_input.get("page_id") or ""))
    entry = judge.entry(ident) if ident else None
    db = judge.database(entry)
    write = checks._normalize_properties(checks._written_properties(tool_input), db["title"] if db else None)
    new, old = _texts(tool_input)
    answers = [judge.page(ident)] + [judge.page(i) is True for i in set(_PLACED.findall(new)) - set(_PLACED.findall(old))]
    if tool_input.get("command") == "apply_template":
        answers.append(judge.page(tool_input.get("template_id")) is True)
    if db is None:
        answers += [judge.linked(n, i) is not False for n, ids in (_links(write) or {}).items() for i in ids]
    elif write:
        known = bool(entry.get("complete") or entry.get("created"))
        if db["kind"] == "record":
            answers.append(judge.row(db, dict(entry["properties"], **write), known, [n for n in entry.get("unsure") or [] if n not in write]))
        elif db["kind"] == "entity":
            answers.append(judge.relations(db, entry["properties"], write, known))
    return _both(*answers)


def _discussion(raw: Any) -> Optional[str]:
    """The page a comment's address names (``discussion://<page>/<block>/<discussion>``); None for a bare discussion id."""
    ids = _ID.findall(str(raw or ""))
    return ids[0] if len(ids) == 3 else None


def _alone(judge: _Judge, tool: str, tool_input: dict) -> Optional[bool]:
    if tool == "notion-create-pages":
        return _create(judge, tool_input)
    if tool == "notion-update-page":
        return _update(judge, tool_input)
    if tool == "notion-create-suggested-edit":
        return _update(judge, checks.suggested_update(tool_input))
    parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
    into: List[Any] = []
    if tool == "notion-move-pages":
        to = tool_input.get("new_parent") if isinstance(tool_input.get("new_parent"), dict) else {}
        if not to.get("page_id"):
            return False  # into a database, a teamspace or somebody's private pages
        targets = checks._as_list(tool_input.get("page_or_database_ids"))
        into = [to["page_id"]]
    elif tool == "notion-restore-pages":
        targets = checks._as_list(tool_input.get("page_ids"))
    elif tool in ("notion-create-comment",):
        targets = [tool_input.get("page_id")]
    elif tool in ("notion-set-discussion-resolved", "notion-resolve-suggested-edit"):
        targets = [_discussion(tool_input.get("discussion_id") or tool_input.get("suggested_edit_url"))]
    elif tool == "notion-create-folder":
        targets = [parent.get("page_id")]
    elif tool == "notion-link-meeting-note-to-calendar-event":
        targets = [tool_input.get("meetingNote")]
    else:  # those that name no page have none, and are asked: a view, a schema, a calendar, another agent's session, one's own comment
        targets = checks.target_ids(tool, tool_input)
    return _both(*[judge.page(t) if t else False for t in targets + into]) if targets else False


def _what(judge: _Judge, tool: str, tool_input: dict) -> str:
    """The write in a person's words, for the question."""
    def named(raw: Any) -> str:
        ident = checks.normalize_id(str(raw or ""))
        entry = judge.entry(ident) if ident else None
        db = judge.database(entry)
        props = checks._normalize_properties((entry or {}).get("properties"), db["title"] if db else None)
        title = checks.plain_text(str(checks._first(props.get(db["title"] if db else "title")) or ""))
        return ("« %s »%s" % (title, " (%s)" % db["name"] if db else "")) if title else "the page %s" % (ident or "?")

    def values(props: dict) -> str:
        text = "; ".join("%s: %s" % (k, checks.plain_text(", ".join(str(v) for v in checks._as_list(value))) or "emptied") for k, value in props.items())
        return text if len(text) <= 300 else text[:300] + "…"
    if tool == "notion-create-suggested-edit":
        return "a suggested edit on %s" % named(tool_input.get("page_id"))
    if tool == "notion-create-pages":
        parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
        raw = checks.normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or ""))
        name = checks._target_in_binding(judge.binding, raw)[0] if raw else None
        db = checks._database_by_name(judge.pack, name)
        titles = []
        for page in tool_input.get("pages") or []:
            props = checks._normalize_properties((page or {}).get("properties"), db["title"] if db else None)
            titles.append("« %s »" % (checks.plain_text(str(checks._first(props.get(db["title"] if db else "title")) or "")) or "untitled"))
        more = " and %d more" % (len(titles) - 3) if len(titles) > 3 else ""
        return "create %s%s in %s" % (", ".join(titles[:3]) or "a page", more, name or (named(parent.get("page_id")) if parent.get("page_id") else "your memory"))
    if tool == "notion-update-page":
        write = checks._written_properties(tool_input)
        return "change %s%s" % (named(tool_input.get("page_id")), ", " + values(write) if write else "'s text")
    target = {"notion-create-comment": tool_input.get("page_id")}.get(tool) or next(iter(checks.target_ids(tool, tool_input)), None)
    return "%s%s" % (tool[len("notion-"):].replace("-", " "), " on %s" % named(target) if target else "")


def registry_findings(tool: str, tool_input: dict, binding: dict, pack: dict, context: dict) -> List[checks.Finding]:
    """Whoever writes, a change of what an agent may do is a person's: a new registry row, one of ``GOVERNED`` on a row, a row
    moved, copied, deleted or put back. A suggested edit asks for itself, in Notion."""
    judge = _Judge({"alone": "nothing"}, binding, pack, context)

    def is_row(raw: Any) -> bool:
        ident = checks.normalize_id(str(raw or ""))
        return bool(ident) and (judge.database(judge.entry(ident)) or {}).get("kind") == "registry"

    def is_base(raw: Any) -> bool:
        ident = checks.normalize_id(str(raw or ""))
        return bool(ident) and checks._target_in_binding(binding, ident) == (REGISTRY, "database")
    touched = False
    if tool == "notion-create-pages":
        parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
        touched = is_base(parent.get("data_source_id") or parent.get("database_id"))
    elif tool == "notion-update-page":
        entry = judge.entry(checks.normalize_id(str(tool_input.get("page_id") or "")) or "")
        write = checks._normalize_properties(checks._written_properties(tool_input))
        governed = [k for k in GOVERNED if k in write]
        if entry is None:
            touched = bool(governed)  # not read: no other database of the packs has these names
        elif is_row(tool_input.get("page_id")):
            same = checks._first(write.get("Agent id")) == checks._first(entry["properties"].get("Agent id"))
            touched = bool([k for k in governed if k != "Agent id" or not same])
    elif tool in ("notion-move-pages", "notion-duplicate-page", "notion-delete-pages", "notion-restore-pages", "notion-restore-version"):
        to = tool_input.get("new_parent") if isinstance(tool_input.get("new_parent"), dict) else {}
        ids = checks._as_list(tool_input.get("page_ids")) if tool == "notion-restore-pages" else checks.target_ids(tool, tool_input)
        touched = any(is_row(i) for i in ids) or is_base(to.get("data_source_id") or to.get("database_id"))
    return [checks.Finding(checks.ASK, "agent-rights", "this changes what an agent may write, which only a person decides (/abrain:setup in its "
                           "repository is the usual way): %s" % _what(judge, tool, tool_input))] if touched else []


def findings(tool: str, tool_input: dict, bindings: Dict[str, dict], connection: str, packs: Dict[str, dict], agent: dict,
             context: dict) -> List[checks.Finding]:
    """What the guard adds to ``checks.check_tool_call``: the registry's rule for everyone, then the agent's rights when a person
    chose some. ``context``: ``row``, ``place`` (``place`` above), ``markers``, ``confirmed``, ``agent_id``."""
    binding = bindings[connection]
    if context.get("confirmed"):
        return []
    try:
        pack = checks._resolved_for(binding, packs)
    except checks.PackError:
        return []  # the checks refuse the write for it
    held = registry_findings(tool, tool_input, binding, pack, context)
    rights = of(bindings, connection, agent)
    if held or rights is None or checks.SCHEMA_MARKER in set(context.get("markers") or []):
        return held  # a session in which the admin typed a command that builds the workspace is theirs
    if rights.get("stale"):
        return [checks.Finding(checks.DENY, "agent-rights", rights["stale"])]
    row = (binding.get("agents") or {}).get(agent.get("agent_id")) or {}
    if tool in checks.RIGHTS_TOOLS and row and not row.get("enabled"):
        return [checks.Finding(checks.DENY, "agent-scope", "agent %s is not Enabled in the Agents registry of %s" % (agent.get("agent_id"), connection))]
    judge = _Judge(rights, binding, pack, context)
    alone = _alone(judge, tool, tool_input) if rights["alone"] != "nothing" else False
    if alone:
        return []
    what = _what(judge, tool, tool_input)
    if alone is None:
        return [checks.Finding(checks.DENY, "agent-rights", READ_FIRST % (what, judge.missing))]
    why = ("this agent writes nothing alone%s" % (" in this workspace, which is not its own" if rights.get("elsewhere") else "") if rights["alone"] == "nothing" else
           "this is outside what this agent writes alone (%s)" % scope(rights, pack))
    return [checks.Finding(checks.ASK, "agent-rights", "%s: %s" % (why, what))]
