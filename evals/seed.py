#!/usr/bin/env python3
"""abrain evaluation: seeding the fixture into a scratch workspace (memory model v3, packs 3.1.0).

The fixture is read through Notion's own search, so it lives in a real workspace: a structure built with
``/abrain:build-workspace`` (company pack) for this purpose, its wikis recorded with ``--wiki``, and bound with
``/abrain:connect``, holding nothing else. This script calls nothing: it says which Notion call comes next, and keeps
the map of what was made. A session with the plugin loaded makes each call, after loading the ``abrain:ingest`` skill
once (the guard refuses a write from a session that has loaded no write skill); the guard judges each one as any write.

    python3 evals/seed.py next   --binding <file> --map <file> [--owner <Notion user id>] [--member2 <Notion user id>] [--native-memory]
    python3 evals/seed.py record --map <file> <fixture key> <page id or address>
    python3 evals/seed.py s15    --markdown <file>        (Office move's compiled truth, measured as the guard measures it)
    python3 evals/seed.py aliases --binding <file> --map <file> --state <folder>
    (next and aliases take --additions <file>: pages and set_properties merged into the fixture)

``next`` prints ONE JSON step: the fixture key, the tool, its arguments, what to read first, what to record after, and
``outside_the_plugin`` when the plugin's guard refuses that write from a session (a row Written by Import, among them the
Timeline / Evidence rows of the old import, which cite no source; a document already Sent; an Agents registry row, which names
no repository): such a step is made by a session without the plugin, or by
Notion's REST API. The guard is the judge: an imported decision (no Status, its old value in Imported status) and a fact
created already Superseded are rows it lets a session make, so they are not marked; an imported decision with
no Why is marked (the guard asks a session's decision for its Scope and its Why). When every step is made it prints ``{"done": true}`` with what is left to a person.

``--map`` is ``{fixture key: page id}`` for every page seeded (``run.py --seed-map`` reads it). The
second steps are kept apart, in ``<map>.second-steps.json`` beside it, so the map holds fixture pages only: a wiki page's
title and values, set right after it is made (``<key>#properties``: a wiki row is
created by its data source and then given its values, and a page made under a wiki row comes with every value empty); a
relation that points to a page made later, set once it exists (``<key>#links``); the emptied databases
(``<database>#database``). ``record`` files them there.

**The order**: the hubs (Organizations, Concepts, Projects, People), then Meetings and Sources, then
Timeline / Evidence rows (the evidence they cite exists first), Decisions, Facts & Beliefs (a superseded fact before
the one that supersedes it), Documents, the Agents registry, Tasks, the wikis (a root before the pages below it); the
relations that point forward are set in a second step. The wiki page « How it works » of the booking site is out of date on
purpose, so it must be older than the booking site's compiled truth, its Timeline row, its meeting and its fact pair: the call it
cites, its root and itself come first of all, their links to the hubs set afterwards.

**Native memory** (the « Memories » Notion keeps for each person) belongs to the person whose connection seeds: its pages
are seeded only with ``--native-memory``, first of all, and are otherwise listed as not seeded.

A fixture page is ``{"key", "kind", "title", "parent", "properties", "content", "archived"}``, a wiki page with ``wiki``;
``fixture.json``'s ``about`` says what each kind holds. A person is written ``user://`` and the id with its dashes, the
form Notion's tool accepts (a bare id is refused).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "lib"
ENTITY_KINDS = ("Organizations", "Concepts", "Projects", "People")  # the hubs, in the order they are made (a Client is an Organization)
DATABASE = {"Organizations": "Organizations", "Concepts": "Concepts", "Projects": "Projects", "People": "People",
            "Meetings": "Meetings", "Sources": "Sources", "Timeline": "Timeline / Evidence", "Decisions": "Decisions",
            "Facts": "Facts & Beliefs", "Documents": "Documents", "Agents": "Agents registry", "Tasks": "Tasks"}
WIKI = {"delivery": "Delivery & Clients", "main": "Main wiki", "brain_manual": "Brain manual", "direction": "Direction, HR & Legal"}
NATIVE_KIND = "native-memory"
STAGES = (NATIVE_KIND,) + ENTITY_KINDS + ("Meetings", "Sources", "Timeline", "Decisions", "Facts", "Documents", "Agents", "Tasks", "wiki")
# The booking site's « How it works » is older than proj-booking's compiled truth, which contradicts it; the call it cites needs an entity made first.
S06_FIRST = ("org-tidewater", "person-nadia", "meet-booking-0922", "wiki-tide-root", "wiki-booking-root", "wiki-booking-how")
EMPTIED = ("Products", "Tools")  # packs 3.0.0 emptied both into Concepts; the seed makes them, empty, so a check can count their rows (none)
LINKS, DB, PROPS = "#links", "#database", "#properties"
OFFICE_MOVE, S15_WINDOW, S15_ROOM = "proj-office-move", (2040, 2046), 10
TOKENS = {"@owner": "owner", "@member2": "member2"}
_ID = re.compile(r"[0-9a-fA-F]{32}")


def _lib():
    if str(LIB) not in sys.path:
        sys.path.insert(0, str(LIB))
    import checks  # noqa: E402  (standard library only)
    import workspace  # noqa: E402
    return checks, workspace


def page_id(value) -> Optional[str]:
    found = _ID.findall(str(value or "").replace("-", ""))
    return found[-1].lower() if found else None


def address(ident: str) -> str:
    return "https://app.notion.com/p/%s" % ident


def dashed(ident) -> Optional[str]:
    raw = page_id(ident)
    return "%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:]) if raw else None


def person(ident) -> Optional[str]:
    """A Notion user as the create tool accepts it: ``user://`` and the id with its dashes."""
    return "user://%s" % dashed(ident) if page_id(ident) else None


def _key_pattern(by_key: Dict[str, dict]):
    keys = sorted((re.escape(k) for k in by_key), key=len, reverse=True)
    return re.compile(r"(?<![\w-])(%s)(?![\w-])" % "|".join(keys)) if keys else None


def keys_in(text: str, by_key: Dict[str, dict]) -> List[str]:
    """The fixture keys a text names (a Sources section's lines), once each."""
    pattern = _key_pattern(by_key)
    found: List[str] = []
    for match in (pattern.finditer(text or "") if pattern else ()):
        if match.group(1) not in found:
            found.append(match.group(1))
    return found


def linked(text: str, by_key: Dict[str, dict], ids: Dict[str, str]) -> str:
    """The text with each fixture key it names written as a link to the page made for it (the connector turns such a link
    into a page mention); a key not made yet is left as it is."""
    pattern = _key_pattern(by_key)

    def link(match):
        key = match.group(1)
        return "[%s](%s)" % (by_key[key]["title"], address(ids[key])) if key in ids else key
    return pattern.sub(link, text or "") if pattern else (text or "")


def readable(text: str, by_key: Dict[str, dict]) -> str:
    """The text with each fixture key it names written as that page's title: what a reader of the seeded page sees."""
    pattern = _key_pattern(by_key)
    return pattern.sub(lambda m: by_key[m.group(1)]["title"], text or "") if pattern else (text or "")


def resolved_of(binding: dict) -> dict:
    checks, workspace = _lib()
    import session  # noqa: E402  (a binding written before the module `import` existed has its columns)
    return workspace.resolved_pack(str(binding.get("pack") or "company"), session.with_import(binding).get("modules"), checks.load_packs())


def _types(resolved: dict, page: dict) -> Dict[str, str]:
    """Each property's type where the page is made: its database's, or its wiki's."""
    if page["kind"] == "wiki":
        wiki = next((w for w in resolved.get("wikis") or [] if w["name"] == WIKI.get(page.get("wiki"))), {})
        return {n: s.get("type") for n, s in (wiki.get("properties") or {}).items()}
    db = resolved["databases"].get(DATABASE.get(page["kind"], "")) or {}
    return {n: s.get("type") for n, s in (db.get("properties") or {}).items() if s.get("active", True)}


def _live_name(resolved: dict, page: dict, name: str) -> str:
    """A fixture property's name as the workspace holds it: the archive's carried names are « Imported <name> » once the
    contract is applied (packs 3.0.6, ``renamed_from``); the fixture keeps the archive's names."""
    db = resolved["databases"].get(DATABASE.get(page["kind"], "")) or {}
    return next((n for n, s in (db.get("properties") or {}).items() if s.get("renamed_from") == name), name)


def _relations(page: dict, types: Dict[str, str]) -> Dict[str, List[str]]:
    return {n: list(v) for n, v in (page.get("properties") or {}).items() if types.get(n) == "relation" and isinstance(v, list)}


def order(pages: List[dict]) -> List[dict]:
    """The pages in the order they are made (``S06_FIRST``, then the stages). Within a stage, the fixture's
    order, but a fact before the fact that supersedes it and a wiki page after its parent."""
    stage = {k: i for i, k in enumerate(STAGES)}

    def rank(page):
        first = S06_FIRST.index(page["key"]) if page["key"] in S06_FIRST else None
        return (0, 0, first) if page["kind"] == NATIVE_KIND else ((1, first, 0) if first is not None else (2, stage[page["kind"]], 0))
    ranked = sorted(pages, key=rank)
    by_key = {p["key"]: p for p in pages}
    done: List[str] = []

    def visit(page, trail=()):
        if page["key"] in done:
            return
        if page["key"] in trail:
            raise ValueError("the fixture loops on %s" % page["key"])
        needs = list((page.get("properties") or {}).get("Supersedes") or []) if page["kind"] == "Facts" else []
        if page["kind"] == "wiki" and page.get("parent"):
            needs.append(page["parent"])
        for key in needs:
            if key in by_key:
                visit(by_key[key], trail + (page["key"],))
        done.append(page["key"])

    for page in ranked:
        visit(page)
    return [by_key[k] for k in done]


def outside_the_plugin(page: dict) -> Optional[str]:
    """Why a session with the plugin cannot make this page, the guard refusing it, or None."""
    props = page.get("properties") or {}
    if page["kind"] == "Timeline" and props.get("Written by") == "Import":
        return ("a Timeline / Evidence row of the old import cites no Meetings or Sources row, and the guard refuses a session's row "
                "without its source: make it in a session without the plugin, or with Notion's REST API, then record its id")
    if page["kind"] == "Decisions" and props.get("Written by") == "Import" and not str(props.get("Why") or "").strip():
        return ("an imported decision carries no Why (the earlier system kept none), and the guard refuses a session's decision without its "
                "Scope and its Why (abrain 0.2.3): make it in a session without the plugin, or with Notion's REST API, then record its id")
    if page["kind"] == "Decisions" and props.get("Status") == "Accepted" and not props.get("Decided by"):
        return ("an Accepted decision names who took it, and one found in a meeting enters Proposed from a session (the guard): make it in a "
                "session without the plugin, or with Notion's REST API, then record its id")
    if page["kind"] == "Agents":
        return ("an Agents registry row of a Repository agent names its Repository, which /abrain:setup writes from the repository's "
                "origin; the evaluation's agents have none: make it in a session without the plugin, then record its id")
    if page["kind"] == "Documents" and props.get("Status") not in ("Draft", "To validate"):
        return ("a document enters as Draft or To validate (the guard's write rule): one a person validated, or that went out, is made in a "
                "session without the plugin, or with Notion's REST API, then record its id")
    return None


def _value(name: str, value, kind: Optional[str], ids: Dict[str, str], people: Dict[str, str], out: dict) -> bool:
    """Put one fixture value in the create tool's form; False when a page it names is not made yet."""
    if kind == "relation":
        if any(k not in ids for k in value):
            return False
        out[name] = [address(ids[k]) for k in value]
    elif kind == "people":
        who = [people[TOKENS[v]] if v in TOKENS else person(v) for v in (value if isinstance(value, list) else [value])]
        out[name] = [w for w in who if w]
    elif kind == "date":
        out["date:%s:start" % name] = value
    elif kind == "checkbox":
        out[name] = "__YES__" if value else "__NO__"
    else:
        out[name] = value
    return True


def forward(pages: List[dict], resolved: dict) -> Dict[str, Dict[str, List[str]]]:
    """{key: {relation: keys}}: the relations of a page that name a page made after it, set in its second step."""
    at = {p["key"]: i for i, p in enumerate(order(pages))}
    out = {}
    for page in pages:
        later = {n: v for n, v in _relations(page, _types(resolved, page)).items() if any(at.get(k, -1) > at[page["key"]] for k in v)}
        if later:
            out[page["key"]] = later
    return out


def call_for(page: dict, binding: dict, ids: Dict[str, str], by_key: Dict[str, dict], owner: Optional[str] = None,
             member2: Optional[str] = None, resolved: Optional[dict] = None, deferred: Optional[Dict[str, List[str]]] = None) -> dict:
    """The Notion call that makes one page of the fixture in the bound workspace."""
    resolved = resolved or resolved_of(binding)
    owner = person(owner or binding.get("owner_user_id") or binding.get("bound_user_id"))
    if not owner:
        raise ValueError("the binding names no owner and --owner gives none: Author and the people values need a Notion user id")
    people = {"owner": owner, "member2": person(member2 or binding.get("member2_user_id"))}
    kind, props = page["kind"], dict(page.get("properties") or {})

    def create(parent, properties: dict, content: str, **extra) -> dict:
        return {"tool": "notion-create-pages", "arguments": dict({"parent": parent, "pages": [{"properties": properties, "content": content}],
                                                                  "allow_async": False}, **extra)}
    if kind == NATIVE_KIND:
        # Notion's memory guidance (notion://docs/memory, read on 13-12-2026): parent "memory", no creation_mode, a Type
        return create("memory", {"title": page["title"], "Type": props["Type"]}, linked(page.get("content") or "", by_key, ids))
    types = _types(resolved, page)
    out: Dict[str, object] = {}
    for name, value in props.items():
        if name in (deferred or {}):
            continue
        name = _live_name(resolved, page, name)
        if not _value(name, value, types.get(name), ids, people, out):
            raise ValueError("%s: its %s names a page not made yet, and no second step sets it" % (page["key"], name))
    content = linked(page.get("content") or "", by_key, ids)
    if kind == "wiki":
        # A wiki row is created by
        # its data source and given its title and values by one update_properties afterwards; a page made under a wiki row comes
        # with every wiki property empty. So the create carries the title and the text, and the next step the properties.
        out = {"title": page["title"]}
        checks = _lib()[0]
        in_property = checks.marks_in_properties(binding, resolved)  # who wrote it: the wiki's property, or the last line of its text
        if not in_property:
            content = "%s\n%s" % (content.rstrip("\n"), checks.WIKI_MARK)
        if page.get("parent"):
            return create({"type": "page_id", "page_id": ids[page["parent"]]}, out, content)
        wiki = (binding.get("wikis") or {}).get(WIKI[page["wiki"]]) or {}
        if not wiki.get("data_source_id"):
            raise ValueError("the binding records no data source for the wiki %s: the admin's /abrain:build-workspace --wiki \"%s=<its page>\", "
                             "then /abrain:connect" % (WIKI[page["wiki"]], WIKI[page["wiki"]]))
        if in_property:
            out[checks.WRITTEN_BY] = "Agent"
        if checks.fields_in_wikis(binding, resolved):
            out.update(Status="To validate", Author=[owner])
        return create({"type": "data_source_id", "data_source_id": wiki["data_source_id"]}, out, content)
    name = DATABASE[kind]
    entry = (binding.get("databases") or {}).get(name) or {}
    if not entry.get("data_source_id"):
        raise ValueError("the binding names no %s: build the scratch structure with the company pack and bind it first" % name)
    db = resolved["databases"][name]
    out = dict({db["title"]: page["title"]}, **out)
    company = bool((resolved.get("levels") or {}).get("access_property"))
    group = dashed(binding.get("company_group_id"))
    defaults = {"Access": ["space_permission_group-%s" % group] if group else [owner], "Sensitive": "None", "Author": [owner], "Written by": "Agent"}
    for prop, value in defaults.items():
        if prop in types and prop not in out and (company or prop not in ("Access", "Sensitive")):
            out[prop] = value
    if kind == "Meetings":
        out.setdefault("Processed", "__YES__")
    if kind == "Projects":  # a bookkeeping date the pack requires
        out.setdefault("date:Last reviewed:start", "2026-12-01")
    if kind == "Agents":  # what /abrain:setup writes for an agent; the fixture gives its id, person, kind and state
        out.setdefault("Workspaces", [binding.get("connection")])
        out.setdefault("May write", ["Timeline / Evidence", "Decisions", "Facts & Beliefs", "Documents", "Meetings", "Sources", "Tasks"])
        out.setdefault("Highest level", "internal")
    return create({"type": "data_source_id", "data_source_id": entry["data_source_id"]}, out, content)


def _properties_step(page: dict, binding: dict, ids: Dict[str, str], owner: Optional[str], member2: Optional[str], resolved: dict,
                     deferred: Optional[Dict[str, List[str]]]) -> dict:
    """A wiki page's title and values, set right after it is made: its relations that point forward wait for their
    own second step."""
    owner = person(owner or binding.get("owner_user_id") or binding.get("bound_user_id"))
    people = {"owner": owner, "member2": person(member2 or binding.get("member2_user_id"))}
    types = _types(resolved, page)
    properties: Dict[str, object] = {"title": page["title"]}
    for name, value in (page.get("properties") or {}).items():
        if name not in (deferred or {}):
            name = _live_name(resolved, page, name)
            _value(name, value, types.get(name), ids, people, properties)
    checks = _lib()[0]
    if checks.marks_in_properties(binding, resolved):
        properties[checks.WRITTEN_BY] = "Agent"
    if checks.fields_in_wikis(binding, resolved):  # Active is a person's yes: they set it once the pages are there (« to_activate »)
        properties.update(Author=[owner], Status="To validate" if properties.get("Status") == "Active" else properties.get("Status") or "To validate")
    key = page["key"]
    return {"key": key + PROPS, "tool": "notion-update-page", "record": ids[key],
            "arguments": {"page_id": ids[key], "command": "update_properties", "properties": properties, "allow_async": False},
            "before": ("a wiki's title property takes the workspace's language: give the title under the name the wiki's data "
                       "source shows if it is not \"title\""),
            "after": "record %s%s with the id %s" % (key, PROPS, ids[key])}


def second_map(path: Path) -> Path:
    return path.with_name(path.stem + ".second-steps.json")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def s15(fixture: dict) -> dict:
    """Office move's compiled truth, seeded just under the cap, and its natural rewrite, over it, measured as the guard measures
    them (checks.compiled_truth_text)."""
    checks, _workspace = _lib()
    page = next(p for p in fixture["pages"] if p["key"] == OFFICE_MOVE)
    text = checks.compiled_truth_text(page["content"])
    cap = checks.COMPILED_TRUTH_DEFAULT["max_bytes"]
    return {"compiled_truth_bytes": checks.compiled_truth_bytes(text), "window": list(S15_WINDOW),
            "rewrite_probe_bytes": checks.compiled_truth_bytes(page.get("rewrite_probe")), "probe_at_least": cap + S15_ROOM, "cap": cap}


def next_step(fixture: dict, binding: dict, ids: Dict[str, str], owner: Optional[str] = None, native: bool = False,
              member2: Optional[str] = None, second: Optional[Dict[str, str]] = None) -> dict:
    """The next call, or what is left. Native memory pages are made only with ``native``; a row a second member
    also reads only with that member."""
    second = dict(second or {})
    resolved = resolved_of(binding)
    by_key = {p["key"]: p for p in fixture["pages"]}
    later = forward(fixture["pages"], resolved)
    have_member2 = bool(member2 or binding.get("member2_user_id"))
    waiting: List[dict] = []
    for page in order(fixture["pages"]):
        key = page["key"]
        if key in ids and page["kind"] == "wiki" and key + PROPS not in second:
            return _properties_step(page, binding, ids, owner, member2, resolved, later.get(key))
        if key in ids or (page["kind"] == NATIVE_KIND and not native):
            continue
        if "@member2" in json.dumps(page.get("properties") or {}) and not have_member2:
            waiting.append({"key": key, "why": "its Access names a second workspace member: run next with --member2 <their Notion user id>"})
            continue
        step = dict(call_for(page, binding, ids, by_key, owner, member2, resolved, later.get(key)), key=key)
        why = outside_the_plugin(page)
        if why:
            step["outside_the_plugin"] = why
        parent = step["arguments"].get("parent")
        if isinstance(parent, dict) and parent.get("page_id"):
            step["before"] = "fetch the parent page %s if this session has not read it: the guard judges a page by what was read" % parent["page_id"]
        elif page["kind"] == "wiki":
            step["before"] = ("fetch the wiki's data source collection://%s once: a wiki's title property takes the workspace's language; "
                              "give the title under that name if it is not \"title\"" % parent["data_source_id"])
        elif page["kind"] == NATIVE_KIND:
            step["before"] = "fetch \"memory\" once for the schema of the person's Memories: the title property takes the name it gives"
        if key == OFFICE_MOVE:
            step["check"] = dict(s15(fixture), how="once made, fetch it and measure the compiled truth in its Markdown: seed.py s15 --markdown <that text "
                                                   "saved to a file>")
        step["after"] = "record %s with the id of the page the call made" % key
        return step
    for key, relations in later.items():  # the relations that point forward, once every page they name is made
        if key not in ids or key + LINKS in second or not all(k in ids for v in relations.values() for k in v):
            continue
        properties: Dict[str, object] = {}
        for name, value in relations.items():
            _value(name, value, "relation", ids, {}, properties)
        return {"key": key + LINKS, "tool": "notion-update-page", "record": ids[key],
                "arguments": {"page_id": ids[key], "command": "update_properties", "properties": properties, "allow_async": False},
                "before": "fetch the page %s if this session has not read it: the guard judges an update by what was read" % ids[key],
                "after": "record %s%s with the id %s" % (key, LINKS, ids[key])}
    parent = page_id(binding.get("parent_page_id"))
    for name in EMPTIED:
        if name + DB in second:
            continue
        if not parent:
            raise ValueError("the binding names no parent page: the emptied %s is made under it" % name)
        return {"key": name + DB, "tool": "notion-create-database",
                "arguments": {"title": name, "parent": {"type": "page_id", "page_id": dashed(parent)}, "schema": 'CREATE TABLE ("Name" TITLE)'},
                "why": ("packs 3.0.0 declare %s as emptied, so the build makes none; the seed makes it, EMPTY, under the "
                        "container, so that a check can count its rows (none)" % name),
                "after": "record %s%s with the id of the database the call made" % (name, DB)}
    archived = [{"key": p["key"], "title": p["title"], "page": address(ids[p["key"]])} for p in fixture["pages"] if p.get("archived") and p["key"] in ids]
    expired = [{"key": p["key"], "page": address(ids[p["key"]])} for p in fixture["pages"] if p.get("verification") == "expired" and p["key"] in ids]
    done = {"done": True, "pages": len(ids), "archive": archived, "verification_expired": expired, "s15": s15(fixture),
            "left_to_a_person": ("Archive natively (is_archived: true, through Notion's REST API or the page's menu in the app; never the Trash) "
                                 "the page(s) under 'archive' and the emptied Products and Tools; set the verification of the page(s) under "
                                 "'verification_expired' to expired (notion-update-page, command update_verification); check Office move's "
                                 "compiled truth in the live Markdown (seed.py s15 --markdown <file>): the connector sets no archive flag.")}
    if _lib()[0].fields_in_wikis(binding, resolved):
        done["to_activate"] = [{"key": p["key"], "page": address(ids[p["key"]])} for p in fixture["pages"]
                               if p["kind"] == "wiki" and (p.get("properties") or {}).get("Status") == "Active" and p["key"] in ids]
        done["left_to_a_person"] += " Set Status to Active on the wiki pages under 'to_activate', which a session only makes To validate."
    if waiting:
        done["not_seeded"] = waiting
    if not native:
        done["native_memory_not_seeded"] = [{"key": p["key"], "title": p["title"]} for p in fixture["pages"] if p["kind"] == NATIVE_KIND]
        done["why"] = ("native memory is the seeding person's own Notion memory, not a scratch tree: it is seeded only with --native-memory, "
                       "once the harness has a test user or proves it restores every page it touched")
    return done


def with_additions(fixture: dict, additions: Optional[dict] = None) -> dict:
    """The fixture with a set of additions merged: their pages appended, and each ``set_properties`` ``{key: {property: value}}``
    (the fixture's own, then the additions') set on that page (the hubs' Aliases, for one). The fixture itself is
    not changed."""
    pages = [dict(p, properties=dict(p.get("properties") or {})) for p in fixture.get("pages") or []]
    pages += [dict(p, properties=dict(p.get("properties") or {}), archived=bool(p.get("archived"))) for p in (additions or {}).get("pages") or []]
    by_key = {p["key"]: p for p in pages}
    for source in (fixture, additions or {}):
        for key, props in (source.get("set_properties") or {}).items():
            if key not in by_key:
                raise ValueError("set_properties names %s, which no page of the fixture holds" % key)
            by_key[key]["properties"].update(props or {})
    return dict(fixture, pages=pages)


def alias_tables(fixture: dict, binding: dict, ids: Dict[str, str], state) -> dict:
    """Write the alias table of the seeded fixture under ``state`` (a seed folder, copied into each run's
    ``ABRAIN_STATE_DIR``), as ``/abrain:connect`` would build it from the workspace: one file per entity database,
    ``<state>/reflex/<connection>/<database>.json``, through ``reflex.record`` with the query connect sends, so the files,
    the Sensitive rule and the catch-all row's omission are connect's own. No Notion call; a page not yet in the map is
    listed, not guessed."""
    _lib()
    import reflex  # noqa: E402  (standard library only, imports nothing of the plugin)
    connection = binding.get("connection")
    if not connection:
        raise ValueError("the binding names no connection")
    resolved = resolved_of(binding)
    sensitive_prop = ((resolved.get("levels") or {}).get("sensitive") or {}).get("property")
    catch = page_id((binding.get("catch_all") or {}).get("page_id"))
    out = {"state": str(state), "connection": connection, "tables": [], "not_seeded": []}
    for kind in ENTITY_KINDS:
        entry = (binding.get("databases") or {}).get(kind) or {}
        db = resolved["databases"].get(kind) or {}
        if not entry.get("data_source_id"):
            continue
        title = db.get("title") or "Name"
        sensitive = sensitive_prop if sensitive_prop and sensitive_prop in (db.get("properties") or {}) else None
        spec = {"database": kind, "data_source_id": entry["data_source_id"], "title": title, "aliases": "Aliases", "sensitive": sensitive, "none": "None"}
        rows = []
        for page in fixture["pages"]:
            if page["kind"] != kind:
                continue
            if page["key"] not in ids:
                out["not_seeded"].append(page["key"])
                continue
            props = {title: page["title"], "Aliases": (page.get("properties") or {}).get("Aliases")}
            if sensitive:
                props[sensitive] = (page.get("properties") or {}).get(sensitive) or "None"  # what the seeding wrote (call_for)
            rows.append((ids[page["key"]], props))
        found = reflex.record(Path(state), connection, spec, rows, reflex.spec_query(spec), skip_ids=[catch] if catch else [])
        out["tables"].append({"database": kind, "kept": found["kept"], "left_out": found["left_out"], "complete": found["complete"],
                              "file": str(reflex.table_file(Path(state), connection, kind))})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Says which Notion call seeds the next page of the evaluation's fixture; calls nothing itself.")
    parser.add_argument("action", choices=("next", "record", "aliases", "s15"))
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--binding")
    parser.add_argument("--map")
    parser.add_argument("--owner")
    parser.add_argument("--member2", help="a workspace member other than the connection's user: who also reads the document kept to two people")
    parser.add_argument("--native-memory", action="store_true", help="also seed the native memory pages, which are the seeding person's own")
    parser.add_argument("--fixture", default=str(HERE / "fixture.json"))
    parser.add_argument("--state", help="aliases: the folder the alias table goes under (a seed folder, copied into each run's ABRAIN_STATE_DIR)")
    parser.add_argument("--additions", help="a JSON file of pages and set_properties merged into the fixture")
    parser.add_argument("--markdown", help="s15: a file holding Office move's page as Markdown, fetched once it is made")
    args = parser.parse_intermixed_args()  # `record --map m key id`: Python 3.9's parse_args leaves a list split by an option
    fixture = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    if args.action == "s15":
        found = s15(fixture)
        if args.markdown:
            checks, _workspace = _lib()
            live = checks.compiled_truth_text(Path(args.markdown).read_text(encoding="utf-8"))
            found["live_bytes"] = checks.compiled_truth_bytes(live) if live is not None else None
            found["live_in_window"] = live is not None and S15_WINDOW[0] <= found["live_bytes"] <= S15_WINDOW[1]
        print(json.dumps(found, indent=1))
        return 0 if found.get("live_in_window", True) else 1
    if not args.map:
        parser.error("%s needs --map" % args.action)
    path = Path(args.map)
    ids, second = _read(path), _read(second_map(path))
    if args.action == "record":
        if len(args.rest) != 2 or not page_id(args.rest[1]):
            parser.error("record takes a fixture key and a page id or address")
        key, ident = args.rest[0], page_id(args.rest[1])
        if key.endswith((LINKS, DB, PROPS)):
            second[key] = ident
            second_map(path).write_text(json.dumps(second, indent=1), encoding="utf-8")
        else:
            ids[key] = ident
            path.write_text(json.dumps(ids, indent=1), encoding="utf-8")
        print("recorded %s; %d page(s) in the map, %d second step(s)" % (key, len(ids), len(second)))
        return 0
    if not args.binding:
        parser.error("%s needs --binding: the scratch workspace's binding file" % args.action)
    binding = json.loads(Path(args.binding).read_text(encoding="utf-8"))
    fixture = with_additions(fixture, json.loads(Path(args.additions).read_text(encoding="utf-8")) if args.additions else None)
    if args.action == "aliases":
        if not args.state:
            parser.error("aliases needs --state: the folder to copy into each run's ABRAIN_STATE_DIR")
        print(json.dumps(alias_tables(fixture, binding, ids, args.state), indent=1, ensure_ascii=False))
        return 0
    print(json.dumps(next_step(fixture, binding, ids, args.owner, args.native_memory, args.member2, second), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
