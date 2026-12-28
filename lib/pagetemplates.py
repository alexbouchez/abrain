"""abrain: the page template of each entity database, made by the build and looked for by /abrain:doctor.

What a tool can make of ``workspace.template_steps``: the template's page (``notion-create-pages``, ``pages[].as_template``
on the data source: "does not change the default template or configure repetition"), its texts (``notion-update-page``
``insert_content``) and its linked views (``notion-create-view`` with ``parent_page_id``, which appends at the end of the
page). What it cannot: the « + Log evidence » button and the choice of the default template, both left to the admin.

A template exists when the fetch of its database lists one by the pack's title (``<templates>``, in the database's fetch and
not in the data source's own): it is never made twice, nor changed. The plan's journal holds, per database, the template this
run made and what of it is done, so that a stopped build goes on with the rest. Standard library only.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

try:
    from . import checks, notionread, viewdsl, workspace  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import notionread  # type: ignore
    import viewdsl  # type: ignore
    import workspace  # type: ignore

KEY = "template-"  # the journal: {"page_id", "made", "done": [keys], "left": {key: words}, "given": [keys]}
SEEN = "templates-"  # the journal: the templates a database's fetch listed


def title(resolved: dict, name: str) -> str:
    return str(((resolved["databases"].get(name) or {}).get("template") or {}).get("title") or "")


def _named(listed: Any, wanted: str) -> Optional[dict]:
    return next((t for t in listed or [] if str(t.get("name") or "").strip().lower() == wanted.strip().lower()), None)


def _source(state: dict, step: dict) -> Optional[str]:
    """The data source a view reads: a database's, or a wiki's once it is one."""
    if "wiki" in step:
        entry = (state.get("wikis") or {}).get(step["wiki"]) or (state["pages"].get("wiki") if step["wiki"] == "Main wiki" and state["plan"]["pack"] == "company" else None)
        entry = None if (entry or {}).get(workspace.ASIDE) else entry
    else:
        entry = state["ids"].get(step["database"])
    return checks.normalize_id(str((entry or {}).get("data_source_id") or ""))


def parts(state: dict, name: str) -> dict:
    """``{"content", "calls", "without"}``: the text the template is made with, the calls that complete it in order, and the
    views left out, heading included, because their source is not in the workspace yet."""
    steps = [s for s in workspace.template_steps(state["resolved"], name) if s["kind"] != "app"]
    without = [s for s in steps if s["kind"] == "view" and not _source(state, s)]
    kept = [s for s in steps if s["kind"] == "view" and s not in without]
    count: Dict[str, int] = {}
    for step in steps:
        if step["kind"] == "view":
            count[step["heading"]] = count.get(step["heading"], 0) + 1
    content, calls = [], []
    for step in steps:
        if step["kind"] == "content":
            heading = step["markdown"][4:] if step["markdown"].startswith("### ") else None
            if heading and not any(v["heading"] == heading for v in kept):
                continue
            if calls:
                calls.append({"key": "text:" + step["markdown"], "kind": "text", "markdown": step["markdown"]})
            else:
                content.append(step["markdown"])
        elif step in kept:
            of = step.get("wiki") or step["database"]
            calls.append({"key": "view:%s:%s" % (step["heading"], of), "kind": "view", "heading": step["heading"], "of": of,
                          "name": step["heading"] if count[step["heading"]] == 1 else of, "source": _source(state, step),
                          "configure": step["configure"]})
    return {"content": "\n".join(content), "calls": calls, "without": without}


def _targets(state: dict) -> List[str]:
    """The databases whose template this run makes or checks: every one in a build, those it made in another run, less those
    waiting for the binding."""
    waiting = _unbound(state)
    return [n for n in _all_targets(state) if n not in waiting]


def _unbound(state: dict) -> List[str]:
    """The databases a run just added to a workspace this machine is bound to: the guard writes in none the binding does not
    name, so their template waits for /abrain:connect and the next build. A first build has no binding yet."""
    bound = state.get("bound")
    return [] if bound is None else [n for n in _all_targets(state) if checks.normalize_id(str(state["ids"][n]["data_source_id"])) not in bound]


def _all_targets(state: dict) -> List[str]:
    return [n for n in workspace.templated_databases(state["resolved"])
            if checks.normalize_id(str((state["ids"].get(n) or {}).get("data_source_id") or ""))
            and checks.normalize_id(str((state["ids"].get(n) or {}).get("database_id") or ""))
            and (state["plan"]["kind"] == "build" or state["ids"][n].get("new"))]


def seen(state: dict, name: str, database: dict) -> str:
    """A database's fetch: the templates it lists. One this run made and whose id it could not read is found here."""
    if not title(state["resolved"], name):
        return ""
    book, listed = state["journal"], database.get("templates") or []
    book.put(SEEN + name, listed)
    held, found = book.get(KEY + name), _named(listed, title(state["resolved"], name))
    if held and not held.get("page_id") and not held.get("refused"):
        book.put(KEY + name, dict(held, page_id=found["id"]) if found and found.get("id") else dict(
            held, refused="Notion lists no template of that name after the call that made it"))
        return " Its template: %s." % (found["id"] if found and found.get("id") else "not found")
    return ""


def step(state: dict) -> Optional[str]:
    """The next call, or calls, of the templates' step; None once every template is made or already there."""
    book, conn, resolved, targets = state["journal"], state["connection"], state["resolved"], _targets(state)
    for index, name in enumerate(targets):
        held, wanted = book.get(KEY + name), title(resolved, name)
        source = "collection://%s" % workspace.dashed(state["ids"][name]["data_source_id"])
        if held is None:
            if _named(book.get(SEEN + name), wanted):
                continue
            row = {resolved["databases"][name]["title"]: wanted}
            return ("Next, the page templates (%d of %d): notion-create-pages through %s, with \"allow_async\": false, under the "
                    "data_source_id %s, one page with \"as_template\": true, the icon \"%s\", the properties %s and the content:\n%s" % (
                        index + 1, len(targets), conn, source, checks.row_icon(resolved, name, wanted), json.dumps(row, ensure_ascii=False),
                        parts(state, name)["content"]))
        if held.get("refused"):
            continue
        if not held.get("page_id"):
            return "Next: notion-fetch %s (%s), to find the template \"%s\" just made: its id was not in the result." % (
                workspace.dashed(state["ids"][name]["database_id"]), name, wanted)
        rest = _rest(state, name, held)
        if rest:
            book.put(KEY + name, dict(held, given=[c["key"] for c in rest]))
            page = workspace.dashed(held["page_id"])
            lines = ["Next, in the template \"%s\" of %s, the page %s: these calls through %s, one after the other in this order, never "
                     "together (each adds at the end of the page), exactly as written. A view: notion-create-view with parent_page_id %s. A "
                     "text: notion-update-page on that page, command insert_content, position {\"type\": \"end\"}, \"allow_async\": false." % (
                         wanted, name, page, conn, page)]
            for call in rest:
                lines.append("- text: %s" % call["markdown"] if call["kind"] == "text" else
                             "- view %s: data_source_id collection://%s, type table, configure `%s`" % (
                                 call["name"], workspace.dashed(call["source"]), viewdsl.bind_this_page(call["configure"], page)))
            return "\n".join(lines)
    return None


def _rest(state: dict, name: str, held: dict) -> List[dict]:
    over = set(held.get("done") or []) | set(held.get("left") or {})
    return [c for c in parts(state, name)["calls"] if c["key"] not in over]


def created(state: dict, tool_input: dict, ids: List[str]) -> Optional[str]:
    """The answer to the ``notion-create-pages`` that made a template, or None when the call was not one of the plan's."""
    name = _made_by(state, tool_input)
    if not name:
        return None
    state["journal"].put(KEY + name, {"page_id": ids[0] if len(ids) == 1 else None, "made": True})
    return "Recorded: the template \"%s\" of %s%s." % (title(state["resolved"], name), name, ", %s" % ids[0] if len(ids) == 1 else "")


def _made_by(state: dict, tool_input: dict) -> Optional[str]:
    pages = [p for p in tool_input.get("pages") or [] if isinstance(p, dict)]
    parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
    under = checks.normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or ""))
    if len(pages) != 1 or not pages[0].get("as_template") or not under:
        return None
    given = pages[0].get("properties") or {}
    for name in _targets(state):
        entry, wanted = state["ids"][name], title(state["resolved"], name)
        if under in (checks.normalize_id(str(entry.get(k) or "")) for k in ("data_source_id", "database_id")) and wanted in (
                given.get(state["resolved"]["databases"][name]["title"]), given.get("title")):
            return name
    return None


def _match(state: dict, tool: str, tool_input: dict) -> Optional[tuple]:
    """(database, call) of a call that completes a template of this run, the first one still to do that it can be."""
    page = checks.normalize_id(str(tool_input.get("parent_page_id" if tool == "notion-create-view" else "page_id") or ""))
    for name in _targets(state) if page else ():
        held = state["journal"].get(KEY + name) or {}
        if checks.normalize_id(str(held.get("page_id") or "")) != page:
            continue
        for call in _rest(state, name, held):
            if tool == "notion-create-view" and call["kind"] == "view" and tool_input.get("name") == call["name"] and checks.normalize_id(
                    str(tool_input.get("data_source_id") or "")) == call["source"]:
                return name, call
            if tool == "notion-update-page" and call["kind"] == "text" and tool_input.get("command") == "insert_content" and str(
                    tool_input.get("content") or tool_input.get("new_str") or "").strip() == call["markdown"]:
                return name, call
        return name, None
    return None


def _over(state: dict, name: str, call: dict, left: Optional[str] = None) -> bool:
    """Records a call as done, or left to the admin; whether the note's list still holds others."""
    held = dict(state["journal"].get(KEY + name) or {})
    held["done"] = (held.get("done") or []) + [call["key"]]
    if left:
        held["left"] = dict(held.get("left") or {}, **{call["key"]: left})
    state["journal"].put(KEY + name, held)
    return any(c["key"] in (held.get("given") or []) for c in _rest(state, name, held))


def _what(call: dict) -> str:
    return "the text « %s »" % call["markdown"].lstrip("# ") if call["kind"] == "text" else "the view %s" % call["name"]


def answered(state: dict, tool: str, tool_input: dict, response: Any) -> Optional[tuple]:
    """(note, whether the note's list goes on) for a call on a template's page; None for any other call."""
    found = _match(state, tool, tool_input)
    if not found:
        return None
    name, call = found
    if call is None:
        return "this call is none the template's note still lists: nothing is recorded. Go on with the note's calls, as written.", True
    left = None
    if call["kind"] == "view":
        bodies = notionread.view_bodies(response)
        configure = viewdsl.bind_this_page(call["configure"], workspace.dashed((state["journal"].get(KEY + name) or {}).get("page_id")))
        wrong = viewdsl.differences(configure, bodies[0]) if bodies else []
        if wrong:
            left = "its filter or sort, which Notion did not keep (%s)" % "; ".join(wrong)
    more = _over(state, name, call, left)
    return "Recorded: %s of the template \"%s\"%s." % (_what(call), title(state["resolved"], name), "; left to the admin: " + left if left else ""), more


def refused(state: dict, tool: str, tool_input: dict, reason: str) -> Optional[tuple]:
    """(note, whether the note's list goes on) for a refused call of a template: never sent in another form, and the build goes on."""
    if tool == "notion-create-pages":
        name = _made_by(state, tool_input)
        if not name:
            return None
        state["journal"].put(KEY + name, {"refused": reason})
        return "Notion refused the template \"%s\" of %s. Reason: %s. It is not sent again: the closing note lists it for the admin." % (
            title(state["resolved"], name), name, reason), False
    found = _match(state, tool, tool_input)
    if not found:
        return None
    name, call = found
    if call is None:
        return "Notion refused this call. Reason: %s. It is none the template's note still lists: send those exactly as written." % reason, True
    if call["kind"] == "view":
        page = workspace.dashed((state["journal"].get(KEY + name) or {}).get("page_id"))
        wanted = viewdsl.bind_this_page(call["configure"], page)
        if tool_input.get("type") != "table" or " ".join(str(tool_input.get("configure") or "").split()) != " ".join(wanted.split()):
            return ("Notion refused this call. Reason: %s. It was not the call the note gives: make the view %s again with type table and "
                    "configure `%s`, exactly as written." % (reason, call["name"], wanted)), True
    more = _over(state, name, call, "not made, Notion refused it (%s)" % reason)
    return "Notion refused %s of the template \"%s\". Reason: %s. It is not sent again: the closing note lists it for the admin." % (
        _what(call), title(state["resolved"], name), reason), more


# ---------------------------------------------------------------------------------------------
# What is left to the admin, and what the check says

def left(state: dict, whole: bool = False) -> List[str]:
    """What this run leaves of the templates it made, or found with no record of who made them. ``whole``: of every one that is not its
    database's default yet, for the list of a workspace already built."""
    book, resolved, made, out = state["journal"], state["resolved"], [], []
    for name in _targets(state):
        held, wanted = book.get(KEY + name), title(resolved, name)
        if held is None:
            found = _named(book.get(SEEN + name), wanted)
            if whole and found and not found.get("default"):
                made.append(wanted)
            if (state["ids"][name] or {}).get("adopted") and found and wanted not in made:
                made.append(wanted)
                out.append("%s: a stopped build made it; check that it ends with the views of docs/workspace.md" % wanted)
            continue
        if held.get("refused"):
            out.append("%s: not made, Notion refused it (%s)" % (wanted, held["refused"]))
            continue
        made.append(wanted)
        calls = {c["key"]: c for c in parts(state, name)["calls"]}
        views = ["%s, %s" % (_what(calls[k]), words) for k, words in (held.get("left") or {}).items() if k in calls]
        views += ["a linked view « %s » of %s, filtered on this page by %s, once %s" % (
            s["heading"], s.get("wiki") or s["database"], " or ".join(s.get("relations") or [s.get("relation")]),
            "the page is a wiki" if "wiki" in s else "the database exists") for s in parts(state, name)["without"]
                  if not ((state.get("wikis") or {}).get(s.get("wiki")) or {}).get(workspace.ASIDE)]
        if views:
            out.append("%s: %s" % (wanted, "; ".join(views)))
    for name in _unbound(state):
        out.append("%s: once /abrain:connect knows its database, /abrain:build-workspace typed again makes it" % title(resolved, name))
    if not made:
        return out
    button = (resolved.get("hub_template") or {}).get("button") or {}
    return ["in %s, under « Compiled truth », the button « %s »: %s; then set each as its database's default template (the "
            "database's list of templates): no tool does either. Pages made before keep their content" % (
                ", ".join(made), button.get("label"), button.get("in_app"))] + out


def closing_act(items: List[str]) -> Optional[str]:
    return "the page templates: %s" % "; ".join(items) if items else None


def missing_line(resolved: dict, name: Optional[str], database: dict) -> Optional[str]:
    """The check's line for a database whose fetch lists no template by the pack's title."""
    wanted = title(resolved, name) if name in workspace.templated_databases(resolved) else ""
    if not wanted or database.get("deleted") or _named(database.get("templates"), wanted):
        return None
    others = [str(t.get("name")) for t in database.get("templates") or [] if t.get("name")]
    return "no page template \"%s\": a page made by hand starts empty. The admin's /abrain:build-workspace, typed again, makes it%s." % (
        wanted, " (it holds %s: if one is it, rename it instead)" % ", ".join("\"%s\"" % o for o in others) if others else "")
