"""abrain: the label of what agents alone keep, said once per database by Notion's own means.

The pack's ``kept_by_agents`` names the databases, the words and the property. The build then makes two settings of each data source,
which hold for every row at once: no row is written, and nothing is added to what a session reads of a row.

- its **description**, which a person reads on the database's page: who keeps the rows, not that they are true;
- its **page layout**, with ``Written by`` pinned under every row's title, since a person mostly reaches a row from a hub's view or a link.

``notion-update-data-source`` sets both (https://developers.notion.com/guides/mcp/tools-databases-reference#update-a-data-source; the
layout's format: ``notion://docs/database-page-layouts``). A layout is replaced whole, so only Notion's default one is: a fetch shows no
``<page-layout>`` for it. A description or a layout a person made stays, and what Notion refuses (it changes no layout of a locked
database) goes to the admin's list. Standard library only.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

try:
    from . import checks, workspace  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import workspace  # type: ignore

LOOK = "look-"  # the journal: {"description", "page_layout"} of a database, as its last fetch showed them
KEY = "label-"  # the journal: {"description" or "page_layout": "" once made, else Notion's reason}


def _spec(resolved: dict) -> dict:
    return resolved.get("kept_by_agents") or {}


def kept(resolved: dict) -> List[str]:
    return [n for n in _spec(resolved).get("databases") or [] if (resolved["databases"].get(n) or {}).get("active", True) and n in resolved["databases"]]


def description(resolved: dict, name: str) -> str:
    return str(_spec(resolved).get("description") or "") if name in kept(resolved) else ""


def layout(resolved: dict) -> dict:
    """Notion's default page, with the property under the title: the properties, the text, the discussions."""
    return {"main": [{"type": "title", "pinnedProperties": [_spec(resolved)["pinned"]]}, {"type": "properties"}, {"type": "editor"}, {"type": "discussions"}]}


def pins(shown: str, prop: str) -> bool:
    """Whether a fetched layout shows the property under the title."""
    try:
        modules = json.loads(shown or "{}").get("main") or []
    except (ValueError, AttributeError):
        return False
    return any(isinstance(m, dict) and m.get("type") == "title" and prop in (m.get("pinnedProperties") or []) for m in modules)


def seen(state: dict, name: str, found: dict) -> None:
    """What a fetch of the database or of its data source showed."""
    if name in kept(state["resolved"]):
        state["journal"].put(LOOK + name, {k: found.get(k) or "" for k in ("description", "page_layout")})


def _calls(state: dict) -> List[Tuple[str, str, dict]]:
    """(database, what, the call's arguments) still to send."""
    resolved, book, out = state["resolved"], state["journal"], []
    for name in kept(resolved):
        entry, look, held = state["ids"].get(name) or {}, book.get(LOOK + name), book.get(KEY + name) or {}
        if not entry.get("data_source_id") or not (entry.get("new") or (state["plan"]["kind"] == "build" and look is not None)):
            continue  # a database this run neither makes nor read: what it shows is not known
        source = {"data_source_id": "collection://%s" % workspace.dashed(entry["data_source_id"])}
        look = look or {}
        for what, value in (("description", description(resolved, name)), ("page_layout", layout(resolved))):
            if what not in held and not look.get(what):
                out.append((name, what, dict(source, **{what: value})))
    return out


def step(state: dict) -> Optional[str]:
    """The calls of the label, all in one note; None once each was sent."""
    calls = _calls(state)
    if not calls:
        return None
    return "\n".join(["Next, the label of what agents alone keep: notion-update-data-source through %s, once per line, exactly as written, all in "
                      "one message. The hook answers the last one with the next step." % state["connection"]]
                     + ["- %s" % json.dumps(args, ensure_ascii=False) for _n, _w, args in calls])


def answered(state: dict, tool_input: dict, refusal: str = "") -> Optional[tuple]:
    """(note, whether the list goes on) for a call of the label, made or refused; None for any other call."""
    what = [w for w in ("description", "page_layout") if tool_input.get(w) is not None]
    target = checks.normalize_id(str(tool_input.get("data_source_id") or ""))
    name = next((n for n in kept(state["resolved"]) if target and target in (
        checks.normalize_id(str((state["ids"].get(n) or {}).get(k) or "")) for k in ("data_source_id", "database_id"))), None)
    if not what or not name or tool_input.get("statements") or tool_input.get("title"):
        return None
    book = state["journal"]
    book.put(KEY + name, dict(book.get(KEY + name) or {}, **{w: refusal for w in what}))
    said = "Notion refused the %s of %s. Reason: %s. It is not sent again: the closing note lists it for the admin." if refusal else "Recorded: the %s of %s.%s"
    return said % (" and ".join(what).replace("_", " "), name, refusal), bool(_calls(state))


# ---------------------------------------------------------------------------------------------
# What is left to the admin, and what the check says

def left(state: dict) -> List[str]:
    """The admin's acts: the databases whose rows do not show the property under their title."""
    resolved, book = state["resolved"], state["journal"]
    prop, own, refused = _spec(resolved).get("pinned"), [], []
    for name in kept(resolved):
        look, held = book.get(LOOK + name) or {}, book.get(KEY + name) or {}
        if held.get("page_layout"):
            refused.append(name)
        elif look.get("page_layout") and not pins(look["page_layout"], prop):
            own.append(name)
    acts = []
    if refused:
        acts.append("%s, pinned under the title of the rows of %s: Notion refused it, as it does on a locked database; unlock each, type "
                    "/abrain:build-workspace again, then lock it again" % (prop, ", ".join(refused)))
    if own:
        acts.append("%s, pinned under the title of the rows of %s: each has a page layout of its own, which the build leaves as it is (on a "
                    "row, ••• › Customize layout)" % (prop, ", ".join(own)))
    return acts


def missing_line(resolved: dict, name: Optional[str], shown: Optional[dict]) -> Optional[str]:
    """The check's line for a database whose rows do not show who keeps them."""
    prop = _spec(resolved).get("pinned")
    if name not in kept(resolved) or not shown or pins(str(shown.get("page_layout") or ""), prop):
        return None
    return ("its rows do not show %s under their title, the label of what agents keep. The admin's /abrain:build-workspace, typed again, "
            "sets it (unlock the database first)." % prop)
