#!/usr/bin/env python3
"""Compare the stand-in's results with saved results of the hosted Notion MCP, by structure only.

    python3 -I lib/tests/shape_check.py <folder of saved hook copies>

The folder holds PostToolUse hook inputs saved from real calls, each named by its kind of call
(``fetch-database-row*.hook.json``, ``fetch-data-source``, ``fetch-database``, ``fetch-standalone-page``, ``query-rows``, ``query-sql``, ``query-view*``,
``search-*``, ``get-groups-*``, ``get-tool-access-*``, and the writes ``x-create-database``,
``x-update-data-source``, ``x-create-view``, ``x-create-pages-*``, ``x-update-page-*``,
``x-get-async-task-*``, ``x-get-self-*``). Those copies hold a workspace's data and stay outside
the repository.

For each one, the stand-in (``fake_notion_mcp.py``) answers the same kind of call, in the same
situation, with invented values, and both results are reduced to a skeleton: envelope keys, the
tags of a text (a fetch's ``text``, a write's ``result``) with their attribute names, the keys of
the JSON inside them, the keys of a query's rows. What the skeleton keeps of a value is its form
only, and only for addresses, ids, times and enumerations (``https://app.notion.com/p/<hex32>``,
``<iso-ms-Z>``, ``page``); every other value is reduced to its type. Property names are masked as
``<prop>``, and a page's ``<content>`` is not read. So the output names keys, tags and forms,
never a value of the saved data.

The situation is read from the saved result's structure, never from its values: the property
types its data-source state holds, whether a select's options or a status's groups are empty,
whether the database or the page is in the trash, has a parent page, templates or an icon, the
kinds of its views and the keys each one sets, whether a query had more rows, the kinds of
search results, and the value types of the properties a create sent. The stand-in then renders
that situation with its own code: a form it renders wrongly shows as a difference.

It also reads two other kinds of file: a refused call (``refused-*.json``, a PostToolUseFailure
input whose ``error`` is Notion's error object: the stand-in refuses the same kind of call and both errors, their ``body`` decoded, are compared), and
``update-view-*.json`` (a PostToolUse of notion-update-view). A result Claude Code replaced by its
"saved to a file" text (``oversize-*.json``) is no Notion result and is listed, not compared. One
sample's failure in the stand-in is printed as such and the others still run.

Prints one line per sample, ``same``, the paths found on one side only, ``the stand-in failed``
or ``not compared``, then the counts; exit 1 when a sample differs or fails.
"""

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_notion_mcp as fake  # noqa: E402

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HEX = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{32}(?![0-9a-fA-F])")
_FORMS = [(re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z"), "<iso-ms-Z>"),
          (re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}Z"), "<sql-datetime-Z>"),
          (re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[+-]\d{2}:\d{2}|Z)?"), "<iso>")]
_PREFIXES = ("https://app.notion.com/p/", "https://app.notion.com/", "https://www.notion.so/", "collection://", "view://",
             "user://", "?pvs=", "?v=", "{{", "}}")
_ENUMS = {"page", "database", "data_source", "workspace_search", "unverified", "verified", "expired", "table", "calendar",
          "list", "board", "gallery", "timeline", "title", "text", "created_time", "created_by", "last_edited_time",
          "last_edited_by", "number", "select", "multi_select", "status", "date", "person", "people", "relation",
          "checkbox", "url", "email", "phone_number", "files", "file", "formula", "rollup", "ascending", "descending",
          "async_task", "queued", "succeeded", "mcp", "create_pages", "update_page", "TEXT", "INTEGER"}
_FORM_KEYS = {"url", "id", "createdTime", "timestamp", "page_last_edited_at", "type", "state", "dataSourceUrl",
              "default_page_template", "data_source_ids", "defaultPageTemplate", "direction", "parent_data_source_url",
              "page_id", "object", "status", "status_url", "created_time", "request_id", "surface", "sqlType"}
_META_ROW_KEYS = {"url", "id", "createdTime"}
_SEARCH_KEYS = ("title", "type", "highlight", "timestamp", "path", "verification", "parent_data_source_url")
# Keys whose own keys are names (property names, view columns): masked as <prop>.
_STRUCTURAL_JSON_KEYS = {"schema", "columnWidths", "current_tool_access", "restricted_parameters", "properties"}


def form(value):
    """The form of a scalar: ids, times and address prefixes kept, digits and any other text
    reduced. Never a value itself, except an enumeration word."""
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, (int, float)):
        return "<number>"
    text = str(value)
    if text in _ENUMS:
        return text
    text = _UUID.sub("<uuid>", text)
    text = _HEX.sub("<hex32>", text)
    for pattern, name in _FORMS:
        text = pattern.sub(name, text)
    rest = text
    for token in _PREFIXES + ("<uuid>", "<hex32>", "<iso-ms-Z>", "<sql-datetime-Z>", "<iso>"):
        rest = rest.replace(token, "")
    rest = re.sub(r"[\d.]+", "", rest)
    return text if not rest.strip() else "<str>"


def skeleton(value, path, out, key=None, masked=False):
    """Every path of a JSON value, keys masked where they are property names."""
    if isinstance(value, dict):
        out.add(path + "{}")
        for k, v in value.items():
            name = "<prop>" if masked else k
            skeleton(v, "%s.%s" % (path, name), out, None if masked else k, k in _STRUCTURAL_JSON_KEYS and not masked)
    elif isinstance(value, list):
        out.add(path + "[]")
        for item in value:
            skeleton(item, path + "[]", out, key)
    else:
        if key in _FORM_KEYS or path.endswith(".operation.name"):  # a task's operation is an enumeration
            out.add("%s = %s" % (path, form(value)))
        else:
            out.add("%s : %s" % (path, type(value).__name__ if value is not None else "null"))


_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)((?:\s+[^<>]*?)?)\s*(/?)>")
_ATTR = re.compile(r'([A-Za-z_:-]+)(?:="([^"]*)")?')
_URL_ATTRS = {"url", "id", "view-url", "data-source-url"}
_OPAQUE = {"content": "content", "properties": "properties", "sqlite-table": "sqlite-table", "blank-page": "blank-page"}


def text_skeleton(text, out, path="text"):
    """The structural tags of a text, with their attribute names (an address's form kept), the
    keys of the JSON between them; ``<content>`` and the like are not entered."""
    pos, stack, skip = 0, [], None
    for match in _TAG.finditer(text):
        closing, tag, attrs, self_closing = match.groups()
        if skip:
            if closing and tag == skip:
                skip = None
                pos = match.end()
            continue
        between = text[pos:match.start()].strip()
        where = path + "/" + "/".join(stack)
        if between:
            parsed = None
            if between[:1] in "{[":
                try:
                    parsed = json.loads(between)
                except ValueError:
                    parsed = None
            if parsed is not None:
                skeleton(parsed, where + "#json", out)
            else:
                out.add(where + "#prose")
        pos = match.end()
        if closing:
            if stack and stack[-1] == tag:
                stack.pop()
            continue
        names = []
        for attr in _ATTR.finditer(attrs or ""):
            if attr.group(2) is None:
                names.append(attr.group(1))
            elif attr.group(1) in _URL_ATTRS:
                names.append("%s=%s" % (attr.group(1), form(attr.group(2))))
            else:
                names.append(attr.group(1) + "=<v>")
        out.add("%s/<%s %s>" % (where, tag, " ".join(sorted(names))))
        if tag in _OPAQUE and not self_closing:
            if tag == "properties":
                block = text[match.end():].split("</properties>", 1)[0]
                try:
                    props = json.loads(block)
                    # The set of key kinds, not their count: how many properties a row has is its
                    # database's matter, not the form of a fetch.
                    out.add("%s/properties#keys %s" % (where, sorted({k if k in _META_ROW_KEYS or k == "title" else "<prop>" for k in props})))
                except ValueError:
                    out.add("%s/properties#unreadable" % where)
            skip = tag
            continue
        if not self_closing:
            stack.append(tag)
    if text[pos:].strip() and not skip:
        out.add(path + "/" + "/".join(stack) + "#prose")


def _decode(response):
    if isinstance(response, list):
        response = "".join(b.get("text", "") for b in response if isinstance(b, dict))
    try:
        return json.loads(response) if isinstance(response, str) else response
    except ValueError:
        return response


def result_skeleton(response):
    """The skeleton of a tool's result, as a hook received it (a JSON string, or a list of
    content blocks holding one)."""
    out = set()
    if isinstance(response, list):
        out.add("<content blocks>")
    data = _decode(response)
    if isinstance(data, str):
        text_skeleton(data, out)
        return out
    if not isinstance(data, dict):
        skeleton(data, "", out)
        return out
    for key, value in data.items():
        if key in ("text", "result") and isinstance(value, str):
            text_skeleton(value, out, key)
        elif key == "results" and isinstance(value, list):
            out.add(".results[]")
            for row in value:
                if not isinstance(row, dict):
                    continue
                for k, v in row.items():
                    if k in _META_ROW_KEYS or "type" in row and k in _SEARCH_KEYS:
                        skeleton(v, ".results[]." + k, out, k)
                    else:
                        out.add(".results[].<prop>")
        else:
            skeleton(value, "." + key, out, key, key in _STRUCTURAL_JSON_KEYS)
    return out


# ---------------------------------------------------------------------------------------------
# The situation a saved result shows, read from its structure only

_STATE = re.compile(r"<data-source-state>\s*(\{.*?\})\s*</data-source-state>", re.DOTALL)
_VIEW_JSON = re.compile(r"<view\b[^>]*>\s*(\{.*?\})\s*</view>", re.DOTALL)
_PACK_TYPE = {v: k for k, v in fake.STATE_TYPE.items()}


def _text_of(data):
    if isinstance(data, dict):
        for key in ("text", "result"):
            if isinstance(data.get(key), str):
                return data[key]
        return ""
    return data if isinstance(data, str) else ""


def situation(response):
    """What the stand-in needs to answer in the same situation: kinds and flags, never values."""
    data = _decode(response)
    text = _text_of(data)
    found = {"types": [], "nonempty": set(), "groups": set(), "deleted": False, "parent_page": False, "templates": False,
             "icon": False, "views": [], "content": False, "has_more": None, "search": [], "rows": 0, "two_way": False,
             "warnings": False, "path": False}
    state = _STATE.search(text or "")
    if state:
        try:
            parsed = json.loads(state.group(1))
        except ValueError:
            parsed = {}
        for spec in (parsed.get("schema") or {}).values():
            kind = _PACK_TYPE.get(spec.get("type"), spec.get("type"))
            if kind not in found["types"]:
                found["types"].append(kind)
            if spec.get("options"):
                found["nonempty"].add(kind)
            for group, items in (spec.get("groups") or {}).items():
                if items:
                    found["groups"].add(group)
            if spec.get("type") == "relation" and spec.get("propertyUrl"):
                found["two_way"] = True
        found["templates"] = "page_templates" in parsed
        found["icon"] = "icon" in parsed
    head = re.match(r"\s*(?:[^<]*?)<(database|page)\b([^>]*)>", text or "")
    if head:
        found["deleted"] = bool(re.search(r"(^|\s)deleted(\s|$)", re.sub(r'"[^"]*"', "", head.group(2))))
        found["icon"] = found["icon"] or " icon=" in head.group(2)
    found["parent_page"] = "<parent-page " in (text or "") or "<ancestor-3-page " in (text or "")
    found["content"] = "<content>" in (text or "")
    for match in _VIEW_JSON.finditer(text or ""):
        try:
            body = json.loads(match.group(1))
        except ValueError:
            continue
        found["views"].append({"type": body.get("type", "table"), "keys": sorted(body), "sorts": bool(body.get("sorts")), "body": body})
    if isinstance(data, dict):
        found["warnings"] = bool(data.get("warnings"))
        found["path"] = "path" in data
        if isinstance(data.get("has_more"), bool):
            found["has_more"] = data["has_more"]
        if isinstance(data.get("results"), list):
            found["rows"] = len(data["results"])
            for item in data["results"]:
                if isinstance(item, dict) and "type" in item:
                    kind = (item.get("type"), "path" in item, "parent_data_source_url" in item)
                    if kind not in found["search"]:
                        found["search"].append(kind)
    return found


def _invented(value):
    """A value of the same type and shape, its content invented."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return 1
    if isinstance(value, float):
        return 0.5
    if isinstance(value, list):
        return [_invented(v) for v in value[:1]]
    if isinstance(value, dict):
        return {k: _invented(v) for k, v in value.items()}
    return "x"


def _invented_properties(props):
    """Properties of the same key kinds and value types, names and values invented."""
    out = {}
    for index, (key, value) in enumerate(sorted((props or {}).items())):
        match = re.match(r"^date:(.+):(start|end|is_datetime)$", key)
        if match:
            out["date:Day:%s" % match.group(2)] = "2001-02-03" if match.group(2) != "is_datetime" else _invented(value)
        elif key.lower().startswith("userdefined:"):
            out["userDefined:URL"] = "https://example.org/x"
        elif key == "title":
            out["title"] = "x"
        else:
            out["P%d" % index] = _invented(value)
    return out


def _sent_pages(hook):
    """The pages a saved create sent, else those its result echoed, as invented properties."""
    pages = ((hook.get("tool_input") or {}).get("pages")) or []
    if not pages:
        data = _decode(hook.get("tool_response"))
        holder = data.get("result") if isinstance(data, dict) and isinstance(data.get("result"), dict) else data
        pages = holder.get("pages") if isinstance(holder, dict) else []
    return [{"properties": _invented_properties((p or {}).get("properties"))} for p in pages or []]


# ---------------------------------------------------------------------------------------------
# The stand-in's answer to each kind of saved call, in the same situation

def _ids(n):
    return [fake._dashed("%032x" % (0xabc000 + i)) for i in range(n)]


def _schema_for(found, ds):
    """One property of each type the saved state holds (a title at least), in the stand-in's own
    stored form: a two-way relation names its pair, a rollup its relation and target."""
    schema = {}
    for index, kind in enumerate(found["types"] or ["title", "created_time"]):
        name = "P%d" % index if kind != "title" else "Name"
        spec = {"type": kind}
        if kind in ("select", "multi_select"):
            spec["options"] = ["a", "b"] if kind in found["nonempty"] else []
        elif kind == "status":
            spec["groups"] = {g: (["s-%s" % g] if g in found["groups"] else []) for g in ("to_do", "in_progress", "complete")}
        elif kind == "relation":
            spec["target"] = ds
            if found.get("two_way"):
                spec["pair"] = "pAiRiD"
        elif kind == "unique_id":
            spec["prefix"] = "EXA"
        elif kind == "rollup":
            spec.update(relation_id="rElAtN", target_ds=ds, target_id="tArGeT", target_type="relation")
        schema[name] = spec
    if not any(s["type"] == "title" for s in schema.values()):
        schema["Name"] = {"type": "title"}
    return schema


def _ddl_type(name, spec):
    kind = spec["type"]
    if kind in ("select", "multi_select"):
        return "%s(%s)" % (kind.upper(), ", ".join("'%s':default" % o for o in spec.get("options") or []))
    if kind == "status":
        return "STATUS(%s)" % ", ".join("'%s':default:%s" % (n, g) for g, names in spec["groups"].items() for n in names)
    if kind == "unique_id":
        return "UNIQUE_ID PREFIX 'EXA'"
    return {"title": "TITLE", "rich_text": "RICH_TEXT", "people": "PEOPLE", "files": "FILES"}.get(kind, kind.upper())


def _made_database(notion, found, title="Example"):
    """A database made through the stand-in's own create-database, in the saved situation; its
    relations (two-way when the saved state shows one), formulas and rollups are the statements
    of a later update (``_later_statements``)."""
    parent = None
    if found["parent_page"]:
        made = json.loads(notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Parent"}}]}))
        parent = made["pages"][0]["id"]
    schema = _schema_for(found, "self")
    plain = [(n, s) for n, s in schema.items() if s["type"] not in ("relation", "formula", "rollup")]
    ddl = "CREATE TABLE (%s)" % ", ".join('"%s" %s' % (n, _ddl_type(n, s)) for n, s in plain)
    args = {"title": title, "schema": ddl}
    if parent:
        args["parent"] = {"type": "page_id", "page_id": parent}
    result = notion.call("notion-create-database", args)
    ds = re.search(r"collection://([0-9a-f-]{36})", result).group(1)
    later = [(n, s["type"]) for n, s in schema.items() if s["type"] in ("relation", "formula", "rollup")]
    return ds, result, later


def _later_statements(ds, later, two_way):
    statements, relations = [], [n for n, kind in later if kind == "relation"]
    if any(kind == "rollup" for _n, kind in later) and not relations:
        relations = ["Link"]
    for index, name in enumerate(relations):
        dual = ", DUAL 'Back %d' 'back_%d'" % (index, index) if two_way else ""
        statements.append("ADD COLUMN \"%s\" RELATION('%s'%s)" % (name, ds, dual))
    for name, kind in later:
        if kind == "formula":
            statements.append("ADD COLUMN \"%s\" FORMULA('1')" % name)
        elif kind == "rollup":
            statements.append("ADD COLUMN \"%s\" ROLLUP('%s', 'Name', 'show_original')" % (name, relations[0]))
    return statements


def _filter_leaves(node):
    if not isinstance(node, dict):
        return []
    if node.get("type") == "group":
        return [leaf for child in node.get("filters") or [] for leaf in _filter_leaves(child)]
    return [node]


def _configure_for(body, schema):
    """A configure string the stand-in reads, written for the kinds a saved view body shows (its
    filter leaves, grouping and sorts), naming properties of ``schema`` of those types; a
    property a leaf needs and the schema lacks is added. A filter list left empty is a filter on
    a formula. Never a name or a value of the saved body."""
    def prop_of(kind, *others):
        for wanted in (kind,) + others:
            for name, spec in schema.items():
                if spec.get("type") == wanted:
                    return name
        name = "V%d" % len(schema)
        schema[name] = {"type": kind}
        if kind == "status":
            schema[name]["groups"] = {"to_do": ["s-to_do"], "in_progress": [], "complete": []}
        elif kind == "relation":
            schema[name]["target"] = "self"
        return name

    clauses = []
    for leaf in _filter_leaves(body.get("advancedFilter")):
        kind = _PACK_TYPE.get(leaf.get("propertyType"), leaf.get("propertyType"))
        operator, value = leaf.get("operator"), leaf.get("value") or {}
        name = prop_of(kind)
        if operator in ("is_empty", "is_not_empty"):
            clauses.append('"%s" %s' % (name, "IS EMPTY" if operator == "is_empty" else "IS NOT EMPTY"))
        elif kind == "status":
            target = "Complete" if value.get("type") == "is_group" else next(
                (n for names in schema[name]["groups"].values() for n in names), "s-to_do")
            clauses.append('"%s" %s "%s"' % (name, "!=" if operator.endswith("_not") else "=", target))
        elif kind == "date":
            symbol = {"date_is_on_or_after": ">=", "date_is_on_or_before": "<=", "date_is_after": ">", "date_is_before": "<"}.get(operator, "=")
            clauses.append('"%s" %s "%s"' % (name, symbol, "today" if value.get("type") == "relative" else "2001-02-03"))
        elif kind == "people":
            clauses.append('"%s" = "me"' % name)
        else:
            clauses.append('"%s" %s "a"' % (name, "!=" if str(operator).endswith("_not") else "="))
    directives = []
    if "advancedFilter" in body:
        top = (body.get("advancedFilter") or {}).get("operator", "and").upper()
        if clauses:
            directives.append("FILTER " + ("(%s)" % " OR ".join(clauses) if top == "OR" and len(clauses) > 1 else " AND ".join(clauses)))
        else:
            directives.append('FILTER "%s" = TRUE' % prop_of("formula"))
    grouped = body.get("groupBy")
    if isinstance(grouped, dict):
        directives.append('GROUP BY "%s"' % prop_of(_PACK_TYPE.get(grouped.get("propertyType"), grouped.get("propertyType"))))
    if "calendarBy" in body or body.get("type") == "calendar":
        directives.append('CALENDAR BY "%s"' % prop_of("date", "created_time", "last_edited_time"))
    if "timelineBy" in body or body.get("type") == "timeline":
        directives.append('TIMELINE BY "%s"' % prop_of("date", "created_time", "last_edited_time"))
    if body.get("sorts"):
        directives.append('SORT BY "Name" ASC')
    return "; ".join(directives)


def _views_for(found, schema):
    views = []
    for index, v in enumerate(found["views"] or [{"type": "table", "keys": [], "sorts": True, "body": {"sorts": [1]}}]):
        view = {"id": _ids(20 + index)[-1], "name": "View %d" % index, "type": v["type"], "keys": v["keys"]}
        configure = _configure_for(v.get("body") or {}, schema)
        fake.apply_view_dsl(view, schema, configure, creating=True)
        if v["sorts"] and not view.get("sorts"):
            view["sorts"] = [{"direction": "ascending", "property": "Name"}]
        views.append(view)
    return views


def _types_from_echo(saved):
    """Property name -> pack type, for the properties a saved create or update of a view names:
    a filter leaf's or a grouping's ``propertyType`` from its echo; a property its configure
    filters on that the echo leaves out is a formula; one only sorted on, a
    select. The names stay inside this run: the output masks them."""
    echo = {}
    data = _decode(saved.get("tool_response"))
    text = _text_of(data)
    match = _VIEW_JSON.search(text or "")
    if match:
        echo = json.loads(match.group(1))
    types = {}
    for leaf in _filter_leaves(echo.get("advancedFilter")):
        types[leaf["property"]] = _PACK_TYPE.get(leaf.get("propertyType"), leaf.get("propertyType"))
    grouped = echo.get("groupBy")
    if isinstance(grouped, dict):
        types[grouped["property"]] = _PACK_TYPE.get(grouped.get("propertyType"), grouped.get("propertyType"))
    configure = str((saved.get("tool_input") or {}).get("configure") or "")
    values = {}
    for directive in fake._directives(configure):
        if directive.upper().startswith("FILTER "):
            for leaf in _filter_leaves_of(fake._FilterParser(fake._dsl_tokens(directive[len("FILTER "):])).expression()):
                types.setdefault(leaf[1], "formula")
                values.setdefault(leaf[1], []).append(leaf[3])
        elif directive.upper().startswith("SORT BY "):
            for name in re.findall(r'"([^"]+)"', directive):
                types.setdefault(name, "select")
    return types, values, configure


def _filter_leaves_of(node):
    if node[0] == "leaf":
        return [node]
    return [leaf for child in node[1] for leaf in _filter_leaves_of(child)]


def _database_with(notion, types, values):
    """A database whose properties are ``types`` (name -> pack type), made with the stand-in's
    own DDL; a select takes the values a filter names, a status a group of each."""
    columns = ['"%s" TITLE' % ("Title of the example" if "Name" in types else "Name")]
    later = []
    for name, kind in types.items():
        if kind == "select":
            options = [str(v) for v in values.get(name) or []] or ["a"]
            columns.append('"%s" SELECT(%s)' % (name, ", ".join("'%s':default" % o for o in options)))
        elif kind == "status":
            columns.append('"%s" STATUS(\'s-to_do\':default:to_do, \'s-doing\':default:in_progress, \'s-done\':default:complete)' % name)
        elif kind in ("relation", "formula"):
            later.append((name, kind))
        elif kind in ("date", "people", "checkbox", "number"):
            columns.append('"%s" %s' % (name, kind.upper()))
        else:
            columns.append('"%s" RICH_TEXT' % name)
    result = notion.call("notion-create-database", {"title": "Example", "schema": "CREATE TABLE (%s)" % ", ".join(columns)})
    ds = re.search(r"collection://([0-9a-f-]{36})", result).group(1)
    statements = [("ADD COLUMN \"%s\" RELATION('%s')" % (n, ds)) if k == "relation" else ("ADD COLUMN \"%s\" FORMULA('1')" % n) for n, k in later]
    if statements:
        notion.call("notion-update-data-source", {"data_source_id": ds, "statements": "; ".join(statements)})
    return ds, notion.source(ds)[1]["database_id"]


def stand_in(name, saved=None):
    """The stand-in's result for a saved call of this kind, in the situation the saved result
    shows (``saved``: the hook copy; with none, a default situation)."""
    saved = saved or {}
    found = situation(saved.get("tool_response")) if saved else situation(None)
    notion = fake.Notion({})
    db, ds, page, page2, page3, view, view2 = _ids(7)
    if name.startswith(("fetch-data-source", "fetch-database")) and not name.startswith("fetch-database-row"):
        schema = _schema_for(found, ds)
        flags = dict(templates=found["templates"], icon=found["icon"],
                     parent_page_id=_ids(9)[8] if found["parent_page"] else None, parent_title="Parent")
        if name.startswith("fetch-data-source"):
            return fake.data_source_text(ds, "Example", schema, db, templates=found["templates"], icon=found["icon"])
        views = _views_for(found, schema)
        return fake.database_text(db, ds, "Example", schema, views, deleted=found["deleted"] if saved else True, **flags)
    if name.startswith("fetch-database-row"):
        schema = {"Name": {"type": "title"}, "Created": {"type": "created_time"}}
        database = {"parent_page_id": _ids(9)[8], "parent_title": "Parent"} if found["parent_page"] else None
        row = {"data_source_id": ds, "database": "Example", "database_id": db, "deleted": found["deleted"] if saved else True,
               "properties": {"Name": "Example row"}, "title": "Example row", "created_time": "2025-01-02T03:04:05.678Z",
               "content": "Body." if found["content"] or not saved else ""}
        return fake.row_text(page, row, schema, database)
    if name.startswith("fetch-standalone-page"):
        row = {"title": "", "content": "Body." if found["content"] else ""}
        if found["path"]:
            row.update(parent_page_id=_ids(9)[8], parent_title="Parent")
        return fake.row_text(page, row)
    if name.startswith("get-tool-access"):
        return notion.call("notion-get-tool-access", {})
    if name.startswith("get-groups"):
        return notion.call("notion-get-groups", {})
    if name.startswith("x-get-self"):
        return notion.call("notion-get-self", {})
    if name.startswith(("x-create-database", "x-update-data-source")):
        ds_made, result, later = _made_database(notion, found)
        if name.startswith("x-create-database"):
            return result
        statements = _later_statements(ds_made, later, found["two_way"]) or ['ADD COLUMN "Extra" RICH_TEXT']
        return notion.call("notion-update-data-source", {"data_source_id": ds_made, "statements": "; ".join(statements)})
    if name.startswith(("x-create-view", "update-view")):
        types, values, configure = _types_from_echo(saved) if saved else ({}, {}, 'SORT BY "Name" ASC')
        ds_made, database_id = _database_with(notion, types, values)
        kind = (found["views"] or [{"type": "table"}])[0]["type"]
        if name.startswith("update-view"):
            made = notion.call("notion-create-view", {"database_id": database_id, "data_source_id": "collection://" + ds_made,
                                                      "name": "A view", "type": kind, "configure": 'SORT BY "Name" ASC'})
            target = re.search(r"view://([0-9a-f-]{36})", made).group(1)
            return notion.call("notion-update-view", {"view_id": "view://" + target, "configure": configure})
        return notion.call("notion-create-view", {"database_id": database_id, "data_source_id": "collection://" + ds_made,
                                                  "name": "A view", "type": kind, "configure": configure})
    if name.startswith(("x-create-pages", "x-get-async-task-create")):
        pages = _sent_pages(saved) if saved else [{"properties": {"title": "x"}}]
        if found.get("warnings"):
            pages[0]["content"] = "A line with a <word> tag."
        background = name.startswith("x-get-async-task") or bool((saved.get("tool_input") or {}).get("allow_async"))
        result = notion.call("notion-create-pages", {"pages": pages, "allow_async": background})
        if name.startswith("x-get-async-task"):
            return notion.call("notion-get-async-task", {"task_id": json.loads(result)["id"]})
        return result
    if name.startswith(("x-update-page", "x-get-async-task-update")):
        made = json.loads(notion.call("notion-create-pages", {"pages": [{"properties": {"title": "x"}}]}))
        target = made["pages"][0]["id"]
        background = name.startswith("x-get-async-task") or bool((saved.get("tool_input") or {}).get("allow_async"))
        result = notion.call("notion-update-page", {"page_id": target, "command": "update_properties",
                                                    "properties": {"title": "y"}, "allow_async": background})
        if name.startswith("x-get-async-task"):
            return notion.call("notion-get-async-task", {"task_id": json.loads(result)["id"]})
        return result
    schema = {"Name": {"type": "title"}, "Created": {"type": "created_time"}}
    rows = {}
    count = 3 if found["has_more"] is not False else max(found["rows"], 1)
    if name.startswith("query-view-empty"):
        count = 0
    for index, ident in enumerate((page, page2, page3)[:count]):
        rows[ident] = {"data_source_id": ds, "database": "Example", "database_id": db, "properties": {"Name": "Row %d" % index},
                       "title": "Row %d" % index, "created_time": "2025-01-0%dT03:04:05.678Z" % (index + 2)}
    notion = fake.Notion({"schemas": {ds: {"name": "Example", "schema": schema, "database_id": db, "views": [{"id": view}]}}, "rows": rows})
    size = 2 if found["has_more"] is not False else max(count, 1)
    if name.startswith("query-rows"):
        return notion.call("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + ds, "limit": size}})
    if name.startswith("query-sql"):
        return notion.call("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + ds],
                                                                  "query": 'SELECT * FROM "collection://%s" LIMIT 2' % ds}})
    if name.startswith("query-view"):
        return notion.call("notion-query-data-sources", {"data": {"mode": "view", "view_url": "view://" + view, "page_size": size}})
    if name.startswith("search-"):
        return _search(found)
    return None


def _search(found):
    """A search whose results are of the kinds the saved one returned: a database, a row of one
    (with its data source), a page under a page, a page at the top."""
    kinds = found["search"] or [("database", True, False)]
    notion = fake.Notion({})
    for kind, has_path, has_source in kinds:
        if kind == "database":
            notion.call("notion-create-database", {"title": "Found database", "schema": 'CREATE TABLE ("Name" TITLE)'})
        elif has_source:
            ds = next((d for d, e in notion.schemas.items() if e["name"] == "Holder"), None)
            if ds is None:
                made = notion.call("notion-create-database", {"title": "Holder", "schema": 'CREATE TABLE ("Name" TITLE)'})
                ds = re.search(r"collection://([0-9a-f-]{36})", made).group(1)
            notion.call("notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": {"Name": "Found row"}}]})
        elif has_path:
            top = json.loads(notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Holder page"}}]}))["pages"][0]["id"]
            notion.call("notion-create-pages", {"parent": {"page_id": top}, "pages": [{"properties": {"title": "Found page"}}]})
        else:
            notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Found page"}}]})
    return notion.call("notion-search", {"query": "Found"})


# ---------------------------------------------------------------------------------------------
# Refused calls: the stand-in refuses the same kind of call

def _refused(name, saved):
    """The stand-in's error for a saved refusal of this kind, as the JSON text Notion gives."""
    notion = fake.Notion({})
    home = json.loads(notion.call("notion-create-pages", {"pages": [{"properties": {"title": "Home"}}]}))["pages"][0]["id"]
    made = notion.call("notion-create-database", {"title": "Example", "parent": {"type": "page_id", "page_id": home}, "schema":
                                                 'CREATE TABLE ("Name" TITLE, "Day" DATE, "ID" UNIQUE_ID PREFIX \'EXA\')'})
    ds = re.search(r"collection://([0-9a-f-]{36})", made).group(1)
    database = notion.source(ds)[1]["database_id"]
    notion.call("notion-update-data-source", {"data_source_id": ds, "statements": "ADD COLUMN \"Link\" RELATION('%s'); ADD COLUMN \"F\" FORMULA('1'); "
                                                                                  "ADD COLUMN \"R\" ROLLUP('Link', 'Name', 'show_original')" % ds})
    other = re.search(r"collection://([0-9a-f-]{36})", notion.call("notion-create-database", {"title": "Other", "schema": 'CREATE TABLE ("Name" TITLE)'})).group(1)
    page = json.loads(notion.call("notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [{"properties": {"Name": "x"}}]}))["pages"][0]["id"]
    calls = {
        "refused-create-view": ("notion-create-view", {"database_id": database, "data_source_id": ds, "name": "v", "type": "table",
                                                       "configure": 'FILTER "Day" = "this_week"'}),
        "refused-fetch-result-url": ("notion-fetch", {"id": "formulaResult://%s/%s/abc" % (ds, page)}),
        "refused-query-rows-rollup-filter": ("notion-query-data-sources", {"data": {"mode": "rows", "data_source_url": "collection://" + ds, "filter": {
            "type": "group", "operator": "and", "filters": [{"type": "property", "property": "R", "propertyType": "rollup", "operator": "any"}]}}}),
        "refused-query-sql-formula": ("notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + ds],
                                                                             "query": 'SELECT "F" FROM "collection://%s"' % ds}}),
        "refused-update-data-source-prefix": ("notion-update-data-source", {"data_source_id": other, "statements": "ADD COLUMN \"ID\" UNIQUE_ID PREFIX 'EXA'"}),
        "refused-update-data-source-relation": ("notion-update-data-source", {"data_source_id": other, "statements": "ADD COLUMN \"L\" RELATION('%s')" % _ids(30)[-1]}),
        "refused-update-view-missing-property": ("notion-update-view", {"view_id": notion.source(ds)[1]["views"][0]["id"], "configure": 'FILTER "Missing" = TRUE'}),
    }
    for prefix, (tool, args) in calls.items():
        if name.startswith(prefix):
            try:
                notion.call(tool, args)
            except ValueError as error:
                return str(error)
            raise RuntimeError("the stand-in took a call Notion refused")
    return None


def error_skeleton(text):
    """The skeleton of a refusal's error object, its ``body`` (a JSON text) decoded too."""
    out = set()
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        out.add("<not JSON>")
        return out
    for key, value in data.items():
        if key == "body" and isinstance(value, str):
            try:
                skeleton(json.loads(value), ".body#json", out)
                continue
            except ValueError:
                pass
        skeleton(value, "." + key, out, key)
    return out


def compare(folder):
    """(lines, differs) over every saved file of the folder, one sample at a time."""
    lines, differs = [], False
    counts = {"same": 0, "differs": 0, "failed": 0, "not compared": 0}
    for path in sorted(Path(folder).glob("*.json")):
        name = path.name[:-len(".hook.json")] if path.name.endswith(".hook.json") else path.name[:-len(".json")]
        try:
            with open(str(path), "r", encoding="utf-8") as handle:
                saved = json.load(handle)
            if name.startswith("oversize-"):
                lines.append("%s: not compared (Claude Code's own text for a result over its limit, not a Notion result)" % name)
                counts["not compared"] += 1
                continue
            if name.startswith("refused-"):
                ours = _refused(name, saved)
                real_shape, our_shape = error_skeleton(saved.get("error")), (error_skeleton(ours) if ours is not None else None)
            elif path.name.endswith(".hook.json") or name.startswith("update-view"):
                ours = stand_in(name, saved)
                real_shape = result_skeleton(saved.get("tool_response")) - {"<content blocks>"}
                our_shape = result_skeleton(ours) if ours is not None else None
            else:
                ours, our_shape, real_shape = None, None, set()
        except Exception as error:  # noqa: BLE001  one sample's failure does not stop the others
            differs = True
            counts["failed"] += 1
            lines.append("%s: the stand-in failed (%s: %s)" % (name, type(error).__name__, str(error).splitlines()[0][:160] if str(error) else ""))
            continue
        if our_shape is None:
            lines.append("%s: no stand-in call of this kind (not compared)" % name)
            counts["not compared"] += 1
            continue
        only_real, only_ours = sorted(real_shape - our_shape), sorted(our_shape - real_shape)
        if not only_real and not only_ours:
            lines.append("%s: same" % name)
            counts["same"] += 1
            continue
        differs = True
        counts["differs"] += 1
        lines.append("%s: differs" % name)
        lines.extend("  only in the saved result: %s" % p for p in only_real)
        lines.extend("  only in the stand-in's:   %s" % p for p in only_ours)
    lines.append("Counts: %s." % ", ".join("%s %d" % (k, v) for k, v in counts.items()))
    return lines, differs


def main(argv):
    if len(argv) != 2 or not Path(argv[1]).is_dir():
        sys.stderr.write(__doc__)
        return 2
    lines, differs = compare(argv[1])
    sys.stdout.write("\n".join(lines) + "\n")
    return 1 if differs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
