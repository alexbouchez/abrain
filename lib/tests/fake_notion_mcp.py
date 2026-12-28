#!/usr/bin/env python3
"""A stand-in for Notion's MCP server, for tests and headless runs of the plugin: never Notion.

A stdio MCP server (newline-delimited JSON-RPC 2.0), standard library only, that exposes tools
under Notion's names, so that ``mcp__<server>__notion-...`` calls reach the plugin's hooks as
real ones would. Its results follow the structures the hosted Notion MCP returned on 02-12-2026: the same envelope keys, tags, attributes and value forms, with every id and value
invented. ``shape_check.py`` compares them, by structure only, with saved real results.

A workspace is a state (``Notion``): data sources (``schemas``), pages and rows (``rows``),
background tasks and groups. ``_call`` reads it from ``FAKE_NOTION_STATE`` (a JSON file the
writes update), or else, read-only, from ``FAKE_NOTION_ROWS`` and ``FAKE_NOTION_SCHEMAS``.

The state's own forms (written by tests):

- ``schemas``: data source id -> {"name", "database_id", "schema": {property: spec}, "views":
  [{"id", "name", "type", "data_source_id"?, "sorts"?, "keys"?}], "deleted", "parent_page_id",
  "parent_title", "templates", "icon"}. A spec is ``{"type": <pack type>}`` plus ``options``
  (select, multi-select), ``groups`` and ``default`` (status), ``target`` (relation: a data
  source id). Two older spec forms (``options`` on a status, ``relation.data_source_id``)
  are still read.
- ``rows``: page id -> {"data_source_id"?, "database", "database_id", "properties" (as written to
  notion-create-pages), "title", "content", "deleted", "created_time", "parent_page_id"?}.

Observed on 03-12-2026, and returned in that form:

- **A data source's state** (``<data-source-state>`` JSON, ``name``, ``schema``, ``url``): each
  property ``{"description", "name", "type"}``, the type read ``text``, ``person``, ``file`` for
  rich text, people and files; a select's and a multi-select's ``options`` (``color``,
  ``description``, ``name``, ``url`` of the ``collectionPropertyOption://`` form); a status's
  ``defaultOption`` and ``groups`` (``to_do``, ``in_progress``, ``complete``, ``current``,
  ``future``), with no ``options``; a relation's ``dataSourceUrl`` and nothing that says one-way
  or two-way; a date's ``querySqlColumns``. A property named ``URL`` or ``ID`` is keyed
  ``userDefined:<name>``.
- **Values, by read mode.** A fetch's ``<properties>``: lists as lists (people ``user://<uuid>``,
  relations ``https://app.notion.com/p/<hex32>``), a select or status a plain string, a date as
  ``date:<P>:start``, ``:end`` (only when set) and ``:is_datetime``, a checkbox ``__YES__`` or
  ``__NO__`` (unset reads ``__NO__``), a number a JSON number, a text with its markup (bold sent
  ``**x**`` reads ``<b>x</b>``, links kept), empty select, people, multi-select and files absent,
  empty text ``""``. Rows and view modes: the same, every list a JSON-encoded string. SQL: every
  column, ``null`` when empty, lists JSON strings, relation addresses without ``/p/``, date-times
  ``YYYY-MM-DD HH:MM:SSZ``, text without markup, plus ``id``, ``url`` (no ``/p/``) and
  ``createdTime``.
- **Writes.** ``notion-create-pages``: ``{"pages": [{"id", "url" (``?pvs=204``), "properties" (the
  input as sent)}]}``, one entry per page in the order sent; page items with other keys refused
  before any write; a number sent as a string refused. With ``"allow_async": true``, and for
  ``notion-update-page`` too: the flat task ``{"object": "async_task", "id": "task_<hex32>",
  "status": "queued", "status_url", "created_time", "poll_after_seconds", "operation":
  {"surface", "name"}, "request_id"}``; ``notion-get-async-task`` gives it ``succeeded`` with its
  ``result``. ``notion-update-page``: ``{"page_id"}``, plus ``warnings`` for a property written
  under its bare name where its key is ``userDefined:``. ``notion-create-database``: ``{"result":
  "Created database: <database url=\\"{{...}}\\" ...>"}``, the database text with its data source
  and no views (Notion adds a ``Default view``, seen in a later fetch);
  ``notion-update-data-source``: ``{"result": "Updated data source: <database ...>"}``;
  ``notion-create-view``: ``{"result": "Created view ... <view url=\\"view://...\\">{json}</view>"}``
  (no braces there; a fetch shows them). ``notion-update-view`` (renaming a view) was not
  recorded: its result here is the stand-in's guess.
- **Reads.** ``notion-fetch`` of a row, a page, a data source or a database (``<ancestor-path>``
  with the parent page: ``<parent-page>`` for a database, ``<ancestor-3-page>`` for its rows);
  ``notion-search`` (a database row carries ``parent_data_source_url``); ``notion-get-groups``
  ``{"results", "hasMore"}``; ``notion-get-self``; ``notion-get-tool-access``.

The DDL of ``notion-create-database`` and ``notion-update-data-source`` is parsed from the
grammar of the tools' own descriptions (read 03-12-2026), not from the plugin's code: ``CREATE
TABLE``, ``ADD COLUMN``, ``DROP COLUMN``, ``RENAME COLUMN``, ``ALTER COLUMN ... SET``; the types
TITLE, RICH_TEXT, DATE, PEOPLE, CHECKBOX, URL, EMAIL, PHONE_NUMBER, FILES, SELECT, MULTI_SELECT,
STATUS, NUMBER [FORMAT], FORMULA, RELATION('ds'[, DUAL ['Name' ['id']]]), ROLLUP, UNIQUE_ID
[PREFIX], CREATED_TIME, LAST_EDITED_TIME, each with an optional COMMENT. As described there,
an option name holding a comma is refused, and a unique-id prefix is 2 to 10 characters and used
by one data source per workspace.

Observed on 03-12-2026 too, and returned in that form:

- **States.** A unique id is ``{"description", "name", "type": "auto_increment_id"}``, no prefix
  shown; an e-mail ``email``, a phone number ``phone_number``. A two-way relation carries, on both
  sides, ``propertyUrl``: ``collectionProperty://<target data source>/<id of the paired
  property>``; a one-way relation has none. A formula is ``{"codeUrl": "formulaCode://<data
  source>/<id>", ...}``; a rollup ``{"relationPropertyUrl", "targetPropertyType",
  "targetPropertyUrl", ...}``, its function nowhere. A state holding a formula or a rollup lists
  their names under ``notAvailableInQuerySql``.
- **Values.** A unique id reads ``"<PREFIX>-<n>"`` in a fetch, ``"<n>"`` in the rows and view
  modes, the integer ``<n>`` in SQL. A formula reads ``formulaResult://<data source>/<page>/<id>``,
  a rollup ``rollupResult://...``, in a fetch and the rows and view modes; SQL leaves both out and
  refuses a query that names one; a fetch of such an address is refused. A rows-mode filter on a
  formula (``propertyType: formula`` with a ``resultFilter``) returns the rows it holds for.
- **Writes.** An ``ADD COLUMN`` identical to a property already there is a no-op; a taken unique-id
  prefix is refused with 409 ``conflict_error``, ``tool_error_code: unique_id_prefix_in_use``; a
  refused update makes nothing of the call. ``notion-create-pages`` adds ``warnings``
  (``markdown_parser_warning``, ``unsupported_tag``) for a tag it does not know in the content,
  kept as escaped text.
- **Views.** A view's body carries ``advancedFilter`` (a group whose leaves name ``property``,
  ``propertyType``, ``operator`` and a ``value``: ``status_is_not`` ``is_group``, ``status_is``
  ``is_option``, ``enum_is``/``enum_is_not`` ``exact``, ``date_is_on_or_after`` ``relative``,
  ``person_contains`` ``relative me``, ``is_empty`` and ``is_not_empty`` with no value; ``IN``
  gives an ``or`` group), ``sorts``, and on a board ``groupBy`` (``property``,
  ``hideEmptyGroups``, ``propertyType``, ``sort``, and ``groupBy: option`` for a status),
  ``cardLayoutMode`` and ``fullWidthProperties``. A filter on a formula is accepted, shows
  ``filters: []``, and the view returns no row. A relative date other than the seven the DSL
  names is refused (``invalid_date_filter_value``), and so is a property the data source lacks
  (``property_not_found``); a refused view call changes nothing. A page's fetch lists its child
  databases as ``<database url="..." data-source-url="collection://..." inline="false">Title</database>``
  in its content, and an empty row reads ``<blank-page>``.

Icons. Observed on 02-12-2026 and returned in that form: a
database with an icon reads ``<database url=... inline="false" icon="🍋">``, its state ``{"icon":
"🍋", "name": ...}`` (the name without the emoji) and its envelope title ``"🍋 <name>"``; a child
database's tag in a page's content carries the same ``icon`` attribute; a page's fetch has a
top-level ``icon`` (``null`` when it has none; an object ``{"type": "emoji", "emoji": "X"}`` when set, as
observed on 03-12-2026, with ``<page ... icon="X">`` and ``<iconMetadata>{"type":"emoji","emoji":"X"}</iconMetadata>``)
and a page search result an ``icon`` key when set.
Documented, not observed (https://developers.notion.com/guides/mcp/tools-pages-reference): a
page's icon set by ``notion-create-pages``' ``pages[].icon`` and by ``notion-update-page``'s
``icon`` (``update_properties`` with no ``properties``); returned here in the real form above.
NOT documented: ``notion-update-page`` on a database's id with an icon: Notion accepted
it and kept no icon (03-12-2026), which is the default here (``database_icon`` ``dropped``); the
state's ``database_icon`` (``kept``, ``refused``, ``dropped``) can pick another answer. A database's
icon is set by Notion's REST API (https://developers.notion.com/reference/update-a-database),
which the tests do by writing the entry's ``icon``.

A checkbox filter ``= FALSE`` is echoed ``checkbox_is_not`` with the value ``true`` (observed on
03-12-2026); ``= TRUE`` as ``checkbox_is`` ``true`` is the stand-in's guess.

NOT observed, and returned as the stand-in's own guess: the echo of a multi-select,
number, text or exact-date filter, of a calendar, timeline or gallery view, and of a grouping on a
select; a rollup function's token other than ``show_original`` (the REST API's names are taken);
which formula expressions Notion refuses (here: one that names a property the data source lacks);
a group object of ``notion-get-groups`` (``{"id", "name"}``); a files value; several people or a
group in a people value; the result of a DDL statement Notion would refuse for another reason.

The tools' input schemas mark required what Notion's mark required (read 03-12-2026 in the tool
definitions): ``pages`` for ``notion-create-pages``, ``page_id`` and ``command`` for
``notion-update-page``: an update with no command is refused, as Notion refuses it.

Every call is appended to ``FAKE_NOTION_LOG`` when that variable is set. Used with
``claude -p --strict-mcp-config --mcp-config <file naming this script>``.
"""

import base64
import copy
import datetime
import hashlib
import json
import os
import re
import sys
import uuid

NOW = "2026-12-02T10:00:00.000Z"  # an invented instant, in the fetch's form
SCHEMA_PROSE = ("The SQLite table definition of this page's parent data source (stand-in prose).\n"
                "These columns are read-only, so don't set them: \"createdTime\".")

# A pack's type -> the type name the data-source state gives (observed: text, person, file;
# auto_increment_id).
STATE_TYPE = {"rich_text": "text", "people": "person", "files": "file", "unique_id": "auto_increment_id"}
COMPUTED = {"formula", "rollup"}
# The REST API's rollup functions (https://developers.notion.com/reference/property-object#rollup);
# only show_original was sent to the MCP.
ROLLUP_FUNCTIONS = {"count", "count_values", "empty", "not_empty", "unique", "show_unique", "percent_empty",
                    "percent_not_empty", "sum", "average", "median", "min", "max", "range", "earliest_date",
                    "latest_date", "date_range", "checked", "unchecked", "percent_checked", "percent_unchecked",
                    "count_per_group", "percent_per_group", "show_original"}
RELATIVE_DATES = ("today", "tomorrow", "yesterday", "one_week_ago", "one_week_from_now", "one_month_ago", "one_month_from_now")
STATUS_GROUP_NAMES = {"to-do": "To-do", "to do": "To-do", "in progress": "In progress", "complete": "Complete"}


class APIError(ValueError):
    """A refusal in the form Notion's MCP returned it (the error text is a JSON
    object ``{"name": "APIResponseError", "code", "status", "headers", "body", "additional_data",
    "request_id", "message"}``)."""

    def __init__(self, status, code, message, tool_code=None):
        request = str(uuid.uuid4())
        body = {"object": "error", "status": status, "code": code, "message": message}
        out = {"name": "APIResponseError", "code": code, "status": status, "headers": {}}
        if tool_code:
            data = {"tool_error_code": tool_code}
            if tool_code == "invalid_input":  # a query's refusal carries these too
                data.update(tool_error_class="validation", tool_error_retryable="false", tool_error_message_template=message)
            body["additional_data"] = data
        body["request_id"] = request
        out["body"] = json.dumps(body)
        if tool_code:
            out["additional_data"] = body["additional_data"]
        out.update(request_id=request, message=message)
        ValueError.__init__(self, json.dumps(out))
        self.tool_code, self.message = tool_code, message


def _invalid(message, tool_code=None):
    return APIError(400, "validation_error", message, tool_code)


LIST_TYPES = {"multi_select", "people", "relation", "files"}
TEXT_TYPES = {"title", "rich_text"}
PAGE_KEYS = {"as_template", "content", "cover", "full_width", "icon", "is_skill", "preserve_internal_links", "properties", "template_id"}
VIEW_TYPES = {"table", "board", "list", "calendar", "timeline", "gallery", "form", "chart", "map", "dashboard"}


def _log(entry):
    path = os.environ.get("FAKE_NOTION_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")


def _load(variable, default):
    path = os.environ.get(variable)
    if not path or not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------------------------
# Ids and addresses

def _norm(value):
    """The 32 hex digits of the first Notion id in a value (dashed or not), or ''."""
    match = re.search(r"(?<![0-9a-fA-F])([0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12})(?![0-9a-fA-F])",
                      str(value or ""))
    return match.group(1).replace("-", "").lower() if match else ""


def _hex(ident):
    return _norm(ident)


def _dashed(ident):
    raw = _norm(ident)
    return "%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:]) if len(raw) == 32 else str(ident)


def _url(page_id):
    """A page's address in a fetch, the rows and view modes, and search."""
    return "https://app.notion.com/p/%s" % _hex(page_id)


def _sql_url(page_id):
    """A page's address in an SQL row: with ``/p/`` as everywhere else since 28-12-2026 (without it on 02-12-2026)."""
    return _url(page_id)


def _new_id():
    return str(uuid.uuid4())


def _short(text, size):
    return base64.urlsafe_b64encode(hashlib.sha256(str(text).encode("utf-8")).digest()).decode("ascii").rstrip("=")[:size]


def _key(name):
    """A property's key in a state and a row: ``userDefined:`` before ``id`` and ``url`` (observed
    for URL; the tool's description says the same of ``id``)."""
    return "userDefined:%s" % name if str(name).lower() in ("id", "url") else name


# ---------------------------------------------------------------------------------------------
# Values

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?\s*(Z|[+-]\d{2}:?\d{2})?$")


def _moment(value):
    """A date-time in UTC (datetime), or None for a date alone or another value."""
    match = _ISO.match(str(value or "").strip())
    if not match:
        return None
    y, mo, d, h, mi, s, _frac, zone = match.groups()
    moment = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    if zone and zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        digits = zone[1:].replace(":", "")
        moment -= sign * datetime.timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return moment


def _date_value(value, mode):
    moment = _moment(value)
    if moment is None:
        return value
    if mode == "sql":
        return moment.strftime("%Y-%m-%d %H:%M:%SZ")
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _plain(value):
    """A text as SQL gives it: markup left out (tags, bold, a link's address), a date mention as
    its start."""
    if not isinstance(value, str):
        return value
    value = re.sub(r'<date\b[^>]*\bstart="([^"]*)"[^>]*/>', r"\1", value)
    value = re.sub(r"<[^>]+>", "", value)
    value = re.sub(r"\[([^\]]*)\]\([^)\s]*\)", r"\1", value)
    value = re.sub(r"\*\*(.+?)\*\*", r"\1", value)
    return re.sub(r"\s+", " ", value).strip()


def _markup(value):
    """A text as a fetch and the rows mode give it: bold sent ``**x**`` reads ``<b>x</b>``."""
    if not isinstance(value, str):
        return value
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", value)


def _sql_value(value):
    """A value of a property whose type is not known, in SQL's form."""
    if isinstance(value, str) and _moment(value) is not None and "T" in value:
        return _date_value(value, "sql")
    if isinstance(value, list):
        return json.dumps(value, separators=(",", ":"))
    return _plain(value)


def _as_list(value):
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [v for v in value if v not in (None, "")]
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [v for v in parsed if v not in (None, "")]
        except ValueError:
            pass
    return [value]


def _person(item):
    text = str(item)
    if text.startswith(("user://", "space_permission_group")) or not _norm(text):
        return text
    return "user://%s" % _dashed(text)


def _list_items(kind, value, mode):
    items = _as_list(value)
    if kind == "people":
        return [_person(i) for i in items]
    if kind == "relation":
        return [(_sql_url(i) if mode == "sql" else _url(i)) if _norm(i) else str(i) for i in items]
    return items


def _fold(props, title):
    """Properties as written -> {name: value}, and dates -> {name: {"start", "end", "is_datetime"}}."""
    values, dates = {}, {}
    for key, value in (props or {}).items():
        name = str(key)
        if name.lower().startswith("userdefined:"):
            name = name[len("userdefined:"):]
        match = re.match(r"^date:(.+):(start|end|is_datetime)$", name)
        if match:
            dates.setdefault(match.group(1), {})[match.group(2)] = value
            continue
        if name == "title" and title:
            name = title
        values[name] = value
    return values, dates


def _kind(spec):
    return (spec or {}).get("type") or "rich_text"


def row_values(row, schema, mode, page_id=None, ds_id=None):
    """A row's properties as the read ``mode`` (``fetch``, ``rows`` or ``sql``) gives them. With
    no schema, the values are given back as written, lists encoded outside a fetch. A formula or
    a rollup reads as its ``formulaResult://``/``rollupResult://`` address outside SQL, and SQL
    leaves it out; a unique id reads ``"<PREFIX>-<n>"``, ``"<n>"`` or ``<n>``."""
    props = row.get("properties") or {}
    if not schema:
        out = {}
        for key, value in props.items():
            if mode == "sql":
                out[key] = _sql_value(value)
            elif mode == "rows" and isinstance(value, list):
                out[key] = json.dumps(value, separators=(",", ":"))
            else:
                out[key] = value
        return out
    title = next((n for n, s in schema.items() if _kind(s) == "title"), None)
    values, dates = _fold(props, title)
    out = {}
    for name, spec in schema.items():
        kind = _kind(spec)
        key = _key(name)
        value = values.get(name)
        if kind == "date":
            date = dates.get(name) or ({"start": value} if value not in (None, "") else {})
            start = date.get("start")
            if start in (None, ""):
                if mode == "sql":
                    out.update({"date:%s:start" % name: None, "date:%s:end" % name: None, "date:%s:is_datetime" % name: None})
                continue
            timed = 1 if _moment(start) is not None else 0  # the server sets the flag from the value
            out["date:%s:start" % name] = _date_value(start, mode)
            if date.get("end") not in (None, ""):
                out["date:%s:end" % name] = _date_value(date["end"], mode)
            elif mode == "sql":
                out["date:%s:end" % name] = None
            out["date:%s:is_datetime" % name] = timed
        elif kind in TEXT_TYPES:
            text = "" if value is None else str(value)
            out[key] = (_plain(text) or None) if mode == "sql" else _markup(text)
        elif kind in LIST_TYPES:
            items = _list_items(kind, value, mode)
            if items:
                out[key] = items if mode == "fetch" else json.dumps(items, separators=(",", ":"))
            elif mode == "sql":
                out[key] = None
        elif kind == "checkbox":
            out[key] = "__YES__" if value in ("__YES__", True, "true", 1, "1") else "__NO__"
        elif kind == "status":
            chosen = value if value not in (None, "") else _status_default(spec)
            if chosen not in (None, ""):
                out[key] = chosen
            elif mode == "sql":
                out[key] = None
        elif kind in COMPUTED:
            if mode != "sql":
                out[key] = "%sResult://%s/%s/%s" % (kind, _dashed(ds_id or row.get("data_source_id") or "0" * 32),
                                                   _dashed(page_id or "0" * 32), _prop_id(ds_id or row.get("data_source_id"), name, spec))
        elif kind == "unique_id":
            number = row.get("number")
            if number is None:
                if mode == "sql":
                    out[key] = None
                continue
            if mode == "sql":
                out[key] = int(number)
            elif mode == "fetch" and spec.get("prefix"):
                out[key] = "%s-%d" % (spec["prefix"], int(number))
            else:
                out[key] = str(int(number))
        elif kind == "created_time":
            out[key] = _date_value(row.get("created_time") or value or NOW, mode)
        elif value not in (None, ""):
            out[key] = _date_value(value, mode) if isinstance(value, str) and "T" in value and _moment(value) else value
        elif mode == "sql":
            out[key] = None
    return out


# ---------------------------------------------------------------------------------------------
# A data source's state, its SQLite table, a database

def _option(ds_id, prop, name):
    return {"color": "default", "description": "", "name": name,
            "url": "collectionPropertyOption://%s/%s/%s" % (_dashed(ds_id), _short(prop, 6), _short(name + prop, 48))}


def _option_names(spec):
    return [o.get("name") if isinstance(o, dict) else str(o) for o in (spec.get("options") or [])]


def _status_groups(spec):
    groups = spec.get("groups")
    if isinstance(groups, dict):
        return {g: list(groups.get(g) or []) for g in ("to_do", "in_progress", "complete")}
    return {"to_do": _option_names(spec), "in_progress": [], "complete": []}


def _status_default(spec):
    if spec.get("default"):
        return spec["default"]
    groups = _status_groups(spec)
    for group in ("to_do", "in_progress", "complete"):
        if groups[group]:
            return groups[group][0]
    return None


def _relation_target(spec):
    if spec.get("target"):
        return spec["target"]
    relation = spec.get("relation") if isinstance(spec.get("relation"), dict) else {}
    return relation.get("data_source_id")


def _prop_id(ds_id, name, spec=None):
    """A property's id: the one it was given when made, else one computed from its data source
    and name (six characters, as Notion's are)."""
    if spec and spec.get("id"):
        return spec["id"]
    return _short("%s/%s" % (_norm(ds_id), name), 6)


def _property_url(ds_id, prop_id):
    return "collectionProperty://%s/%s" % (_dashed(ds_id), prop_id)


def schema_entry(ds_id, name, spec):
    """One property of a data source's state, in the observed form."""
    kind = _kind(spec)
    entry = {"description": spec.get("description", ""), "name": spec.get("name", name), "type": STATE_TYPE.get(kind, kind)}
    if kind == "relation" and spec.get("pair"):
        entry["propertyUrl"] = _property_url(_relation_target(spec) or ds_id, spec["pair"])  # two-way only
    elif kind == "formula":
        entry["codeUrl"] = "formulaCode://%s/%s" % (_dashed(ds_id), _prop_id(ds_id, name, spec))
    elif kind == "rollup":
        if spec.get("relation_id"):
            entry["relationPropertyUrl"] = _property_url(ds_id, spec["relation_id"])
        if spec.get("target_type"):
            entry["targetPropertyType"] = spec["target_type"]
        if spec.get("target_ds") and spec.get("target_id"):
            entry["targetPropertyUrl"] = _property_url(spec["target_ds"], spec["target_id"])
    if kind in ("select", "multi_select"):
        entry["options"] = [_option(ds_id, name, n) for n in _option_names(spec)]
    elif kind == "status":
        groups = _status_groups(spec)
        entry["defaultOption"] = _status_default(spec) or ""
        entry["groups"] = {"complete": [_option(ds_id, name, n) for n in groups["complete"]], "current": [], "future": [],
                           "in_progress": [_option(ds_id, name, n) for n in groups["in_progress"]],
                           "to_do": [_option(ds_id, name, n) for n in groups["to_do"]]}
    elif kind == "relation":
        entry["dataSourceUrl"] = "collection://%s" % _dashed(_relation_target(spec) or ds_id)
    elif kind == "date":
        entry["querySqlColumns"] = {"columns": [{"name": "date:%s:start" % name, "sqlType": "TEXT"},
                                                {"name": "date:%s:end" % name, "sqlType": "TEXT"},
                                                {"name": "date:%s:is_datetime" % name, "sqlType": "INTEGER"}],
                                    "usage": "Stand-in prose: the SQL columns of this date."}
    return entry


def _sqlite_table(ds_id, schema):
    columns = ["\turl TEXT UNIQUE", "\tcreatedTime TEXT, -- stand-in prose: the creation time"]
    for name, spec in (schema or {}).items():
        kind = _kind(spec)
        if kind in COMPUTED:
            continue  # notAvailableInQuerySql
        if kind == "unique_id":
            columns.append('\t"%s" INTEGER, -- stand-in prose: read-only' % _key(name))
        elif kind == "date":
            columns += ['\t"date:%s:start" TEXT, -- stand-in prose' % name, '\t"date:%s:end" TEXT, -- stand-in prose' % name,
                        '\t"date:%s:is_datetime" INTEGER, -- stand-in prose' % name]
        elif kind in LIST_TYPES:
            columns.append('\t"%s" TEXT, -- JSON array (stand-in prose)' % _key(name))
        else:
            columns.append('\t"%s" %s,' % (_key(name), "FLOAT" if kind == "number" else "TEXT"))
    return 'CREATE TABLE IF NOT EXISTS "collection://%s" (\n%s\n)' % (_dashed(ds_id), "\n".join(columns).rstrip(","))


def _source_block(ds_id, entry, in_database=False):
    schema = entry.get("schema") or {}
    template = "0" * 31 + "7"
    state = {"name": entry.get("name", ""), "schema": {_key(n): schema_entry(ds_id, n, s) for n, s in schema.items()},
             "url": "collection://%s" % _dashed(ds_id)}
    computed = sorted(n for n, s in schema.items() if _kind(s) in COMPUTED)
    if computed:
        state["notAvailableInQuerySql"] = computed
    if entry.get("icon"):
        state["icon"] = _icon_text(entry["icon"])
    if entry.get("templates"):
        state.update(default_page_template=_url(template), page_templates=[{"name": "Example template", "url": _url(template)}])
    # The description's line as a fetch gave it on 24-12-2026; the layout's tag as notion://docs/database-page-layouts words it: "A customized
    # layout appears in a <page-layout> tag as JSON. No tag means the data source uses Notion's default layout" (not seen live).
    said = "The description of this Data Source is: %s\n" % entry["description"] if entry.get("description") else ""
    layout = "<page-layout>\n%s\n</page-layout>\n" % json.dumps(entry["page_layout"]) if entry.get("page_layout") else ""
    # A wiki's own form, read on 28-12-2026: marked, with its page's address.
    opening = ('collection://%s" wiki="true" page-url="%s' % (_dashed(ds_id), _url(entry.get("database_id") or ds_id)) if entry.get("wiki")
               else "{{collection://%s}}" % _dashed(ds_id))
    text = ('<data-source url="%s">\nThe title of this data source (stand-in prose).\n%s\n'
            '<data-source-state>\n%s\n</data-source-state>\n\nIts SQLite table (stand-in prose).\n<sqlite-table>\n%s\n</sqlite-table>\n%s'
            % (opening, said, json.dumps(state, sort_keys=True, separators=(",", ":")), _sqlite_table(ds_id, schema), layout))
    if entry.get("templates") and in_database:  # a data source's own fetch lists no <templates> (02-12-2026)
        text += ('<templates>\n<template id="%s" name="Example template" default="true"/>\n<template id="%s" name="Other template"/>\n</templates>\n'
                 % (_dashed("0" * 31 + "7"), _dashed("0" * 31 + "8")))
    elif entry.get("made_templates") and in_database:  # made with as_template in this stand-in, none the default
        text += "<templates>\n%s\n</templates>\n" % "\n".join(
            '<template id="%s" name="%s"/>' % (_dashed(i), n) for i, n in entry["made_templates"])
    return text + "</data-source>"


def _display(schema):
    names = list(schema or {})
    title = [n for n in names if _kind(schema[n]) == "title"]
    rest = sorted((n for n in names if n not in title), key=lambda n: _key(n).lower())
    return [_key(n) for n in title + rest]


def _view_body(view, entry, ds_id, compact_order=False):
    schema = entry.get("schema") or {}
    names = list(schema)
    body = {"dataSourceUrl": "{{collection://%s}}" % _dashed(view.get("data_source_id") or ds_id),
            "displayProperties": view.get("show") or _display(schema), "name": view.get("name", "Table"), "type": view.get("type", "table")}
    keys = set(view.get("keys") or [])
    if view.get("sorts"):
        body["sorts"] = view["sorts"]
    if "columnWidths" in keys:
        body["columnWidths"] = {n: 200 for n in names[:2]}
    if "defaultPageTemplate" in keys:
        body["defaultPageTemplate"] = _url("0" * 31 + "7")
    if view.get("calendar_by") or "calendarBy" in keys:
        body["calendarBy"] = view.get("calendar_by") or (names[-1] if names else "")
    if view.get("timeline_by"):
        body["timelineBy"] = view["timeline_by"]  # the stand-in's guess: a timeline's echo was never recorded
    if isinstance(view.get("group_by"), dict):
        body["groupBy"] = view["group_by"]
    if view.get("type") == "board":  # observed on a board's create and fetch
        body["cardLayoutMode"] = view.get("card_layout", "default")
        body["fullWidthProperties"] = []
    if view.get("advanced_filter") is not None:
        body["advancedFilter"] = view["advanced_filter"]
    if compact_order:  # create-view's result keeps the order type, name, dataSourceUrl, ...
        ordered = {k: body[k] for k in ("type", "name", "dataSourceUrl", "displayProperties") if k in body}
        ordered.update({k: v for k, v in body.items() if k not in ordered})
        return json.dumps(ordered, separators=(",", ":"))
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


def _database_tag(database_id, entry, with_views):
    ds_id = entry["_ds"]
    attrs = ' inline="false"%s%s' % (" deleted" if entry.get("deleted") else "", ' icon="%s"' % _icon_text(entry["icon"]) if entry.get("icon") else "")
    ancestors = ""
    if entry.get("parent_page_id"):
        ancestors = '<parent-page url="%s" title="%s"/>\n' % (_url(entry["parent_page_id"]), entry.get("parent_title", ""))
    home = ("This Database is a wiki home page. Its body content is below.\n<wiki-home-content>\n</wiki-home-content>\n") if entry.get("wiki") else ""
    text = ('<database url="{{%s}}"%s>\nThe title of this database (stand-in prose).\n%s<ancestor-path>\n%s</ancestor-path>\n'
            'Its data sources (stand-in prose).\n<data-sources>\n%s\n</data-sources>\n' % (_url(database_id), attrs, home, ancestors, _source_block(ds_id, entry, True)))
    if with_views:
        tags = ['<view url="{{view://%s}}">\n%s\n</view>' % (_dashed(v["id"]), _view_body(v, entry, ds_id)) for v in entry.get("views") or []]
        text += "Its views (stand-in prose).\n<views>\n%s\n</views>\n" % "\n".join(tags)
    return text + "</database>"


def _icon_text(icon):
    """An entry's icon as Notion prints it: the emoji given, or a Notion icon for ``True`` (the
    shape check's flag)."""
    return icon if isinstance(icon, str) else "icons/database_gray"


def _titled(name, icon):
    """A fetched database's envelope title: its name, after its emoji when it has one (observed on
    02-12-2026: ``"title":"🍋 <name>"``, the data source state's ``name`` without it)."""
    return "%s %s" % (icon, name) if isinstance(icon, str) and icon and not icon.startswith(("/", "icons/", "http")) else name


def _envelope(kind, title, address, text, extra=None):
    out = {"metadata": {"type": kind}, "title": title, "url": address + "?pvs=204", "text": text}
    out.update(extra or {})
    return json.dumps(out)


def data_source_text(ds_id, name, schema, database_id=None, **flags):
    """A fetched data source: the envelope, then its tag."""
    entry = dict(flags, name=name, schema=schema or {}, database_id=database_id)
    return _envelope("data_source", name, _url(database_id or ds_id), _source_block(ds_id, entry))


def database_text(database_id, ds_id, name, schema, views=(), deleted=False, **flags):
    """A fetched database: its tag (``deleted`` when in the trash), its one data source and its
    views, each a ``view://`` address and a JSON body naming its data source. ``flags``:
    ``parent_page_id``/``parent_title`` (its ``<parent-page>``), ``templates``, ``icon``."""
    entry = dict(flags, name=name, schema=schema or {}, views=list(views or []), deleted=deleted, _ds=ds_id, database_id=database_id)
    return _envelope("database", _titled(name, flags.get("icon")), _url(database_id), _database_tag(database_id, entry, True))


_BLANK = "<blank-page>\nAn empty page (stand-in prose).\n</blank-page>"


def child_databases(page_id, schemas):
    """The child database tags a page's content lists
    (``<database url="https://app.notion.com/p/<hex32>" data-source-url="collection://<uuid>"
    inline="false">Title</database>``), for the live databases whose parent is the page."""
    tags = []
    for ds_id, entry in (schemas or {}).items():
        if entry.get("database_id") and not entry.get("deleted") and entry.get("parent_page_id") and _norm(entry["parent_page_id"]) == _norm(page_id):
            tags.append('<database url="%s" data-source-url="collection://%s" inline="false"%s>%s</database>' % (
                _url(entry["database_id"]), _dashed(ds_id), ' icon="%s"' % _icon_text(entry["icon"]) if entry.get("icon") else "", entry.get("name", "")))
    return tags


def child_pages(page_id, rows):
    """The child page tags a page's content lists (``<page url="https://app.notion.com/p/<hex32>">Title</page>``)."""
    return ['<page url="%s">%s</page>' % (_url(ident), row.get("title", "")) for ident, row in (rows or {}).items()
            if not row.get("deleted") and not row.get("data_source_id") and row.get("parent_page_id") and _norm(row["parent_page_id"]) == _norm(page_id)]


def row_text(page_id, row, schema=None, database=None, children=()):
    """A fetched page: a row of a data source, or a page outside any database when the row names
    no data source. ``database``: the row's data source entry (for its parent page);
    ``children``: the child database tags of a page (``child_databases``)."""
    ds = row.get("data_source_id")
    head = 'Here is the result of "fetch" for the Page with URL %s as of %s:\n' % (_url(page_id), NOW)
    icon = row.get("icon") or None
    icon_object = {"type": "emoji", "emoji": icon} if icon else None  # the real form (03-12-2026): an object, not a string
    tag = '<page url="%s"%s%s>' % (_url(page_id), ' icon="%s"' % icon if icon else "", " deleted" if row.get("deleted") else "")
    extra = {"cover": None, "icon": icon_object, "full_width": False, "small_text": False}
    title = row.get("title", "")
    if ds:
        props = dict(row_values(row, schema, "fetch", page_id, ds), url=_url(page_id))
        lines = ['<parent-data-source url="collection://%s" name="%s"/>' % (_dashed(ds), row.get("database", "")),
                 '<ancestor-2-database url="%s" title="%s"/>' % (_url(row.get("database_id") or "0" * 31 + "d"), row.get("database", ""))]
        if (database or {}).get("parent_page_id"):
            lines.append('<ancestor-3-page url="%s" title="%s"/>' % (_url(database["parent_page_id"]), database.get("parent_title", "")))
        ancestors = "<ancestor-path>\n%s\n</ancestor-path>" % "\n".join(lines)
        body = ("<content>\n%s\n</content>" % row["content"]) if row.get("content") else _BLANK  # an empty row
        tail = ('\n<parent-data-source-schema url="collection://%s">\n%s\n<sqlite-table>\n%s\n</sqlite-table>\n</parent-data-source-schema>'
                % (_dashed(ds), SCHEMA_PROSE, _sqlite_table(ds, schema or {n: {} for n in row.get("properties") or {}})))
        extra["path"] = row.get("path") or " / ".join(p for p in ((database or {}).get("parent_title"), row.get("database")) if p)
        if not title and schema:
            title = str(next((v for k, v in props.items() if schema.get(k, {}).get("type") == "title"), ""))
    else:
        parent = row.get("parent_page_id")
        # A page under a page: its ancestor path empty and the envelope's "path" set.
        ancestors = "<ancestor-path>\n</ancestor-path>"
        props = {"title": title}
        content = "\n\n".join(part for part in (row.get("content") or "", "\n".join(children or ())) if part)
        body = ("<content>\n%s\n</content>" % content) if content else _BLANK
        if parent:
            extra["path"] = row.get("path") or row.get("parent_title", "")  # observed on a page under a page: every title above it
        tail = ""
    text = "%s%s\n%s\n<properties>\n%s\n</properties>\n<iconMetadata>%s</iconMetadata>\n%s\n</page>%s" % (
        head, tag, ancestors, json.dumps(props, sort_keys=True),  # the real forms: "\nnull\n", or the object on one line (03-12-2026)
        json.dumps(icon_object, ensure_ascii=False, separators=(",", ":")) if icon_object else "\nnull\n", body, tail)
    extra.update(verification={"state": "unverified"}, page_last_edited_at=NOW)
    return _envelope("page", _plain(title), _url(page_id), text, extra)


# ---------------------------------------------------------------------------------------------
# The DDL of notion-create-database and notion-update-data-source (the tools' own grammar)

_TOKEN = re.compile(r'\s*(?:("(?:[^"]|"")*")|(\'(?:[^\']|\'\')*\')|([A-Za-z_][A-Za-z0-9_]*)|(-?\d+(?:\.\d+)?)|([(),:;]))')
_SIMPLE = {"TITLE": "title", "RICH_TEXT": "rich_text", "DATE": "date", "PEOPLE": "people", "CHECKBOX": "checkbox", "URL": "url",
           "EMAIL": "email", "PHONE_NUMBER": "phone_number", "FILES": "files", "CREATED_TIME": "created_time",
           "LAST_EDITED_TIME": "last_edited_time"}
_PREFIX = re.compile(r"^[A-Za-z][A-Za-z0-9-]{1,9}$")


class DDLError(ValueError):
    pass


def _tokens(text):
    out, pos, text = [], 0, str(text or "")
    while pos < len(text):
        if not text[pos:].strip():
            break
        match = _TOKEN.match(text, pos)
        if not match or match.end() == pos:
            raise DDLError("cannot read the statement near %r" % text[pos:pos + 20])
        ident, string, word, number, punct = match.groups()
        if ident is not None:
            out.append(("ident", ident[1:-1].replace('""', '"')))
        elif string is not None:
            out.append(("str", string[1:-1].replace("''", "'")))
        elif word is not None:
            out.append(("word", word.upper()))
        elif number is not None:
            out.append(("num", number))
        else:
            out.append(("p", punct))
        pos = match.end()
    return out


class _Parser:
    def __init__(self, tokens):
        self.t, self.i = tokens, 0

    def peek(self, kind=None, value=None):
        if self.i >= len(self.t):
            return None
        tok = self.t[self.i]
        if (kind and tok[0] != kind) or (value is not None and tok[1] != value):
            return None
        return tok

    def take(self, kind=None, value=None):
        tok = self.peek(kind, value)
        if tok is None:
            raise DDLError("expected %s near token %d" % (value or kind, self.i))
        self.i += 1
        return tok[1]

    def accept(self, kind, value=None):
        if self.peek(kind, value):
            self.i += 1
            return True
        return False

    def options(self, status=False):
        self.take("p", "(")
        out = []
        while not self.accept("p", ")"):
            name = self.take("str")
            if "," in name:
                raise DDLError("Option names can't contain commas: %r" % name)
            parts = []
            while self.accept("p", ":"):
                parts.append(self.take("word").lower())
            out.append((name, parts))
            if not self.accept("p", ","):
                self.take("p", ")")
                break
        return out

    def column_type(self):
        word = self.take("word")
        spec = {}
        if word in _SIMPLE:
            spec["type"] = _SIMPLE[word]
        elif word == "NUMBER":
            spec["type"] = "number"
            if self.accept("word", "FORMAT"):
                spec["format"] = self.take("str")
        elif word in ("SELECT", "MULTI_SELECT"):
            spec = {"type": word.lower(), "options": [n for n, _ in self.options()]}
        elif word == "STATUS":
            # 'name':color:group; an option whose group is omitted keeps its old group (ALTER),
            # or goes to to_do (a new one): kept apart in "ungrouped" until then.
            groups = {"to_do": [], "in_progress": [], "complete": []}
            ungrouped = []
            for name, parts in self.options(status=True):
                if len(parts) < 2:
                    ungrouped.append(name)
                    continue
                if parts[1] not in groups:
                    raise DDLError("status groups are to_do, in_progress, complete, not %r" % parts[1])
                groups[parts[1]].append(name)
            spec = {"type": "status", "groups": groups, "ungrouped": ungrouped}
        elif word == "FORMULA":
            self.take("p", "(")
            spec = {"type": "formula", "expression": self.take("str")}
            self.take("p", ")")
        elif word == "ROLLUP":
            self.take("p", "(")
            rel = self.take("str")
            self.take("p", ",")
            target = self.take("str")
            self.take("p", ",")
            fn = self.take("str")
            self.take("p", ")")
            spec = {"type": "rollup", "relation": rel, "rollup_property": target, "function": fn}
        elif word == "RELATION":
            self.take("p", "(")
            spec = {"type": "relation", "target": self.take("str")}
            if self.accept("p", ","):
                self.take("word", "DUAL")
                spec["dual"] = True
                if self.peek("str"):
                    spec["dual_name"] = self.take("str")
                    if self.peek("str"):
                        spec["dual_id"] = self.take("str")
            self.take("p", ")")
        elif word == "UNIQUE_ID":
            spec = {"type": "unique_id"}
            if self.accept("word", "PREFIX"):
                prefix = self.take("str")
                if not _PREFIX.match(prefix):
                    raise DDLError("UNIQUE_ID PREFIX %r: 2-10 characters, a letter then letters, digits, or hyphens" % prefix)
                spec["prefix"] = prefix
        else:
            raise DDLError("unknown property type %s" % word)
        if self.accept("word", "COMMENT"):
            spec["description"] = self.take("str")
        return spec


def parse_create_table(text):
    """``CREATE TABLE ("Name" TYPE, ...)`` -> [(name, spec)] in order."""
    p = _Parser(_tokens(text))
    p.take("word", "CREATE")
    p.take("word", "TABLE")
    if p.peek("ident"):
        p.take("ident")
    p.take("p", "(")
    columns = []
    while not p.accept("p", ")"):
        name = p.take("ident")
        columns.append((name, p.column_type()))
        if not p.accept("p", ","):
            p.take("p", ")")
            break
    if p.peek():
        raise DDLError("text after the CREATE TABLE statement")
    return columns


def parse_statements(text):
    """``ADD COLUMN``, ``DROP COLUMN``, ``RENAME COLUMN``, ``ALTER COLUMN ... SET`` separated by
    semicolons -> [(verb, name, spec or new name)]."""
    p = _Parser(_tokens(text))
    out = []
    while p.peek():
        if p.accept("p", ";"):
            continue
        verb = p.take("word")
        p.take("word", "COLUMN")
        name = p.take("ident")
        if verb == "ADD":
            out.append(("add", name, p.column_type()))
        elif verb == "DROP":
            out.append(("drop", name, None))
        elif verb == "RENAME":
            p.take("word", "TO")
            out.append(("rename", name, p.take("ident")))
        elif verb == "ALTER":
            p.take("word", "SET")
            out.append(("alter", name, p.column_type()))
        else:
            raise DDLError("unknown statement %s" % verb)
        if p.peek() and not p.accept("p", ";"):
            raise DDLError("statements are separated by semicolons")
    return out


# ---------------------------------------------------------------------------------------------
# The workspace

class Notion:
    """One workspace's state and the tools that read and write it."""

    def __init__(self, state=None):
        state = state if state is not None else {}
        self.state = state
        for key, default in (("schemas", {}), ("rows", {}), ("templates", {}), ("tasks", {}), ("groups", [])):
            state.setdefault(key, default)

    # -- lookups
    @property
    def schemas(self):
        return self.state["schemas"]

    @property
    def rows(self):
        return self.state["rows"]

    def source(self, ident):
        wanted = _norm(ident)
        for ds_id, entry in self.schemas.items():
            if _norm(ds_id) == wanted:
                return ds_id, entry
        return None, None

    def database(self, ident):
        wanted = _norm(ident)
        for ds_id, entry in self.schemas.items():
            if entry.get("database_id") and _norm(entry["database_id"]) == wanted:
                return ds_id, entry
        return None, None

    def page(self, ident):
        wanted = _norm(ident)
        for page_id, row in list(self.rows.items()) + list(self.state["templates"].items()):
            if _norm(page_id) == wanted:
                return page_id, row
        return None, None

    def schema_of(self, row):
        _ds, entry = self.source(row.get("data_source_id")) if row.get("data_source_id") else (None, None)
        return (entry or {}).get("schema"), entry

    def call(self, name, args):
        handler = getattr(self, "t_" + name.replace("notion-", "").replace("-", "_"), None)
        if handler is None:
            raise KeyError(name)
        return handler(args or {})

    # -- reads
    def t_fetch(self, args):
        ident = str(args.get("id", ""))
        if ident.startswith("notion://docs/view-dsl-spec"):
            return json.dumps({"metadata": {"type": "resource"}, "title": ident, "text": VIEW_DSL_NOTE})
        if ident.startswith("notion://docs/"):
            return json.dumps({"metadata": {"type": "resource"}, "title": ident, "text": "The %s document (stand-in prose)." % ident})
        scheme = re.match(r"^(formulaResult|rollupResult)://", ident)
        if scheme:  # observed refusal
            raise _invalid("URL type %s not currently supported for fetch tool." % scheme.group(1))
        ds_id, entry = self.source(ident)
        if entry is not None:
            return data_source_text(ds_id, entry.get("name", ""), entry.get("schema") or {}, entry.get("database_id"),
                                    templates=entry.get("templates"), icon=entry.get("icon"), description=entry.get("description"), page_layout=entry.get("page_layout"),
                                    wiki=entry.get("wiki"))
        ds_id, entry = self.database(ident)
        if entry is not None:
            return database_text(entry["database_id"], ds_id, entry.get("name", ""), entry.get("schema") or {}, entry.get("views") or [],
                                 bool(entry.get("deleted")), parent_page_id=entry.get("parent_page_id"),
                                 parent_title=entry.get("parent_title", ""), templates=entry.get("templates"), icon=entry.get("icon"),
                                 made_templates=entry.get("made_templates"), description=entry.get("description"), page_layout=entry.get("page_layout"),
                                 wiki=entry.get("wiki"))
        page_id, row = self.page(ident)
        if row is not None:
            schema, database = self.schema_of(row)
            children = child_databases(page_id, self.schemas) + child_pages(page_id, self.rows) if not row.get("data_source_id") else ()
            return row_text(page_id, row, schema, database, children)
        raise ValueError("object_not_found: %s" % ident)

    def turn_into_wiki(self, page_id, title=None, above=None, icon=None, **properties):
        """The person's « Turn into wiki » on a page, in the app: the page becomes a database, its data source marked as a wiki's.
        ``above``: the page it sits under (none: at its teamspace's top). (its page's id, its data source's), 32 hexadecimal digits each."""
        source = _new_id()
        self.schemas[source] = {"name": title or (self.page(page_id)[1] or {}).get("title") or "Wiki", "database_id": _dashed(page_id), "deleted": False,
                                "wiki": True, "icon": icon, "parent_page_id": _norm(above) if above else None, "parent_title": "Home" if above else "",
                                "schema": dict({"Page": {"name": "Page", "type": "title"}}, **properties), "views": [{"id": _new_id(), "name": "All pages", "type": "table"}]}
        return _norm(page_id), _norm(source)

    def _rows_of(self, ds_norm):
        return [(p, r) for p, r in self.rows.items() if r.get("data_source_id") and (not ds_norm or _norm(r["data_source_id"]) == ds_norm)]

    def _view_source(self, view_url):
        text = str(view_url)
        view = _norm(text) if text.lower().startswith("view://") else _norm(text.split("v=", 1)[1]) if "v=" in text else ""
        database = "" if text.lower().startswith("view://") else _norm(text.split("?", 1)[0])
        for ds_id, entry in self.schemas.items():
            if any(_norm(v.get("id", "")) == view for v in entry.get("views") or []):
                return _norm(ds_id)
            if database and _norm(entry.get("database_id", "")) == database:
                return _norm(ds_id)
        return None

    def t_query_data_sources(self, args):
        data = args.get("data") or {}
        if not (data.get("data_source_url") or data.get("data_source_urls") or data.get("view_url")):
            # Notion's own schema requires one of them in each mode (its tool description, 02-12-2026).
            raise ValueError("data.data_source_url (rows mode), data.data_source_urls (sql mode) or data.view_url (view mode) is required")
        if data.get("view_url"):
            source = self._view_source(data["view_url"])
            if source is None:
                raise ValueError("view not found: %s" % data["view_url"])
            size = int(data.get("page_size") or 100)
            rows = self._rows_of(source)
            view = self._view(data["view_url"])
            if view is not None and view.get("hidden_filter"):
                rows = []  # a view filtered on a formula returns no row
            start = self._cursor_start(data, rows)
            out = {"results": [self._row_result(p, r, "rows") for p, r in rows[start:start + size]], "has_more": start + size < len(rows)}
            if out["has_more"]:  # an opaque value, which names the first row of the next page (followed to its end on 28-12-2026)
                out["next_cursor"] = "s:mcp_non_archived_%s:%s" % (_dashed(source), _dashed(rows[start + size][0]))
            return json.dumps(out)
        if data.get("data_source_urls") is not None or data.get("mode") == "sql":
            sources = [_norm(u) for u in data.get("data_source_urls") or []]
            rows = [(p, r) for p, r in self._rows_of("") if _norm(r["data_source_id"]) in sources]
            query = str(data.get("query") or "")
            for ds_norm in sources:
                _ds, holder = self.source(ds_norm)
                if (holder or {}).get("wiki"):  # observed refusal
                    raise _invalid("SQL queries are not supported for wiki databases.", "invalid_input")
                for name, spec in ((holder or {}).get("schema") or {}).items():
                    if _kind(spec) in COMPUTED and re.search(r'"%s"' % re.escape(name), query):
                        raise _invalid("Failed to execute query: no such column: \"%s\". \"%s\" is a %s property, which SQL cannot query." % (
                            name, name, _kind(spec)), "invalid_input")
            envelope = {"has_more": False, "data_source_ids": [_dashed(s) for s in sources]}
            count = re.search(r"COUNT\(\*\)\s+AS\s+\"?(\w+)\"?", query, re.IGNORECASE)
            if count:
                return json.dumps(dict({"results": [{count.group(1): len(rows)}]}, **envelope))
            # 100 rows at most: has_more says so of a query without a LIMIT; under a LIMIT it is false, rows left or not (28-12-2026).
            limit, offset = re.search(r"\bLIMIT\s+(\d+)", query, re.IGNORECASE), re.search(r"\bOFFSET\s+(\d+)", query, re.IGNORECASE)
            envelope["has_more"] = not limit and len(rows) > 100
            begin = int(offset.group(1)) if offset else 0
            rows = rows[begin:begin + min(int(limit.group(1)) if limit else 100, 100)]
            results = []
            for p, r in rows:
                item = {"id": _dashed(p), "url": _sql_url(p), "createdTime": _date_value(r.get("created_time") or NOW, "sql")}
                item.update(row_values(r, self.schema_of(r)[0], "sql", p, r.get("data_source_id")))
                results.append(item)
            return json.dumps(dict({"results": results}, **envelope))
        rows = self._rows_of(_norm(data.get("data_source_url")))
        if data.get("filter"):
            if data["filter"].get("type") != "group":  # as the tool's input schema has it: a condition alone is refused
                raise _invalid("Invalid input: data.filter must be a group of filters.", "invalid_input")
            rows = [(p, r) for p, r in rows if self._holds(data["filter"], r)]
        if data.get("start_cursor"):
            self._cursor_start(data, [])  # rows mode gives no cursor, so any it is sent is refused
        limit = int(data.get("limit") or 50)
        if limit > 100:
            raise _invalid("Invalid input: data.limit must be at most 100.", "invalid_input")
        return json.dumps({"results": [self._row_result(p, r, "rows") for p, r in rows[:limit]], "has_more": len(rows) > limit})

    @staticmethod
    def _cursor_start(data, rows):
        """Where a page of a view starts: at the row its cursor names. One Notion did not give is refused, in its words (28-12-2026)."""
        cursor = data.get("start_cursor")
        if not cursor:
            return 0
        first = _norm(str(cursor).rsplit(":", 1)[-1])
        at = next((i for i, (p, _r) in enumerate(rows) if _norm(p) == first), None)
        if at is None:
            raise _invalid("Invalid or expired pagination cursor. Re-run the query without start_cursor to begin a new pagination session.", "invalid_cursor")
        return at

    def _holds(self, node, row):
        """Whether a row meets a rows-mode filter. Read: groups, a formula's ``resultFilter`` on a
        checkbox result (the value the test set in ``row["formulas"]``), and
        ``checkbox_is``, ``enum_is``, ``enum_is_not``, ``relation_contains``, ``status_is`` (an option), ``date_is_on_or_after`` (a day), ``is_empty``, ``is_not_empty`` on a
        stored value. A rollup filter is refused, as observed; any other is refused too, so that a
        test never passes on a filter the stand-in does not read."""
        if node.get("type") == "group":
            results = [self._holds(child, row) for child in node.get("filters") or []]
            return all(results) if node.get("operator", "and") == "and" else any(results)
        name, kind = node.get("property"), node.get("propertyType")
        if kind == "rollup":
            raise _invalid("Failed to execute query: Cannot apply the filter on %s. Use property names and types from the data source schema." % name,
                           "invalid_input")
        if kind == "formula":
            inner = node.get("resultFilter") or {}
            value = (row.get("formulas") or {}).get(name)
            if inner.get("operator") == "checkbox_is":
                return bool(value) == bool((inner.get("value") or {}).get("value"))
            raise ValueError("the stand-in reads a formula filter on a checkbox result only")
        value = (row.get("properties") or {}).get(name)
        operator = node.get("operator")
        asked = node.get("value") or {}
        wanted = [v.get("value") for v in asked] if isinstance(asked, list) else asked.get("value")
        if kind == "date" and value is None:
            value = (row.get("properties") or {}).get("date:%s:start" % name)
        if operator == "is_empty":
            return value in (None, "", [], "__NO__")
        if operator == "is_not_empty":
            return value not in (None, "", [], "__NO__")
        if operator == "checkbox_is":
            return (value in ("__YES__", True, "true", 1)) == bool(wanted)
        if operator in ("enum_is", "status_is"):
            return value in wanted if isinstance(wanted, list) else value == wanted
        if operator == "enum_is_not":
            return value != wanted
        if operator == "string_contains":
            return str(wanted).lower() in str(value or row.get("title") or "").lower()
        if operator == "relation_contains":
            return _norm(wanted) in [_norm(v) for v in _as_list(value)]
        if operator == "date_is_on_or_after":
            return bool(value) and str(value)[:10] >= str(wanted)
        raise ValueError("the stand-in does not read the rows-mode filter operator %s" % operator)

    def _row_result(self, page_id, row, mode):
        return dict(row_values(row, self.schema_of(row)[0], mode, page_id, row.get("data_source_id")), url=_url(page_id))

    def _view(self, view_url):
        wanted = _norm(view_url) if str(view_url).lower().startswith("view://") else (
            _norm(str(view_url).split("v=", 1)[1]) if "v=" in str(view_url) else "")
        for entry in self.schemas.values():
            for view in entry.get("views") or []:
                if wanted and _norm(view.get("id", "")) == wanted:
                    return view
        return None

    def t_search(self, args):
        query = str(args.get("query") or "").lower()
        found = []
        for page_id, row in self.rows.items():
            schema, _entry = self.schema_of(row)
            title = _plain(str(row.get("title") or ""))
            if not title and schema:
                title = _plain(str(row_values(row, schema, "fetch").get(next((n for n, s in schema.items() if _kind(s) == "title"), ""), "")))
            if query and query in title.lower():
                item = {"id": _dashed(page_id), "title": title, "url": _url(page_id) + "?pvs=204", "type": "page",
                        "highlight": title.replace(args.get("query"), "**%s**" % args.get("query")), "timestamp": NOW,
                        "verification": {"state": "unverified"}}
                if row.get("icon"):
                    item["icon"] = row["icon"]
                if row.get("data_source_id"):
                    item.update(path=row.get("database", ""), parent_data_source_url="collection://%s" % _dashed(row["data_source_id"]))
                elif row.get("parent_page_id"):
                    item["path"] = row.get("parent_title", "")
                found.append(item)
        for _ds, entry in self.schemas.items():
            if query and entry.get("database_id") and query in str(entry.get("name", "")).lower():
                found.append({"id": _dashed(entry["database_id"]), "title": entry.get("name", ""), "url": _url(entry["database_id"]) + "?pvs=204",
                              "type": "database", "highlight": entry.get("name", ""), "timestamp": NOW, "path": entry.get("parent_title", ""),
                              "verification": {"state": "unverified"}})
        return json.dumps({"results": found, "type": "workspace_search"})

    def t_get_self(self, args):
        return json.dumps(self.state.get("self") or _load("FAKE_NOTION_SELF", {
            "workspace": {"id": _dashed("0" * 31 + "1"), "name": "Example"},
            "user": {"type": "person", "id": _dashed("0" * 31 + "2"), "name": "Example Person", "email": "person@example.com"}}))

    def t_get_groups(self, args):
        # Observed: {"results": [], "hasMore": false}; a group object was never seen.
        return json.dumps({"results": list(self.state.get("groups") or _load("FAKE_NOTION_GROUPS", [])), "hasMore": False})

    def t_get_tool_access(self, args):
        return json.dumps({"current_tool_access": {"fetch": {"status": "available"},
                                                   "example_tool": {"status": "available_with_limit",
                                                                    "restricted_parameters": {"example": "an invented limit"}}}})

    def t_get_async_task(self, args):
        task = self.state["tasks"].get(str(args.get("task_id") or ""))
        if task is None:
            raise ValueError("object_not_found: %s" % args.get("task_id"))
        return json.dumps({"object": "async_task", "id": task["id"], "status": "succeeded",
                           "status_url": "https://api.notion.com/v1/async_tasks/%s" % task["id"], "created_time": task["created_time"],
                           "operation": {"surface": "mcp", "name": task["operation"]}, "result": task["result"], "request_id": _new_id()})

    # -- writes
    def _task(self, operation, result):
        ident = "task_%s" % uuid.uuid4().hex
        self.state["tasks"][ident] = {"id": ident, "operation": operation, "result": result, "created_time": NOW}
        return json.dumps({"object": "async_task", "id": ident, "status": "queued",
                           "status_url": "https://api.notion.com/v1/async_tasks/%s" % ident, "created_time": NOW,
                           "poll_after_seconds": 2, "operation": {"surface": "mcp", "name": operation}, "request_id": _new_id()})

    def t_create_pages(self, args):
        pages = args.get("pages") or []
        for index, page in enumerate(pages):
            extra = [k for k in (page or {}) if k not in PAGE_KEYS]
            if extra:
                raise ValueError("Input validation error: Invalid arguments for tool notion-create-pages: pages.%d: Unrecognized keys: %s"
                                 % (index, ", ".join('"%s"' % k for k in extra)))
        parent = args.get("parent")
        if parent not in (None, "memory") and not (isinstance(parent, dict) and any(
                parent.get(k) for k in ("data_source_id", "database_id", "page_id", "teamspace_id"))):
            raise ValueError("Input validation error: Invalid arguments for tool notion-create-pages: parent: Invalid input")
        ds_id, entry, parent_page = None, None, None
        if isinstance(parent, dict) and (parent.get("data_source_id") or parent.get("database_id")):
            ds_id, entry = self.source(parent.get("data_source_id")) if parent.get("data_source_id") else self.database(parent.get("database_id"))
            if entry is None:
                raise ValueError("object_not_found: the parent data source or database")
        elif isinstance(parent, dict) and parent.get("page_id"):
            parent_page = parent["page_id"]
        for page in pages:
            for name, value in ((page or {}).get("properties") or {}).items():
                spec = ((entry or {}).get("schema") or {}).get(re.sub(r"^userDefined:", "", name, flags=re.I))
                if spec and _kind(spec) == "number" and isinstance(value, str):
                    raise ValueError("validation_error: Invalid number value for property %s: %s. Number values must be JavaScript numbers." % (name, value))
        made, warnings = [], []
        for index, page in enumerate(pages):
            page = page or {}
            ident = _new_id()
            props = page.get("properties") or {}
            content, unknown = _parse_markdown(page.get("content", ""))
            warnings += [{"index": index, "code": "markdown_parser_warning",
                          "message": "<%s> is not a supported tag and was applied as raw text. Escape it as \\<%s> if literal text was intended." % (t, t),
                          "category": "unsupported_tag", "autofix": False} for t in unknown]
            row = {"properties": dict(props), "content": content, "created_time": NOW, "deleted": False}
            if page.get("icon") not in (None, "", "none"):
                row["icon"] = page["icon"]
            if entry is not None:
                title = next((n for n, s in (entry.get("schema") or {}).items() if _kind(s) == "title"), None)
                row.update(data_source_id=ds_id, database=entry.get("name", ""), database_id=entry.get("database_id"),
                           title=str(props.get(title) or props.get("title") or ""))
                if any(_kind(s) == "unique_id" for s in (entry.get("schema") or {}).values()):
                    entry["next_number"] = int(entry.get("next_number") or 1)
                    row["number"] = entry["next_number"]
                    entry["next_number"] += 1
            else:
                row.update(title=str(props.get("title") or ""), parent_page_id=parent_page,
                           parent_title=(self.page(parent_page)[1] or {}).get("title", "") if parent_page else "")
            if page.get("as_template"):  # "Create this page as a template in the parent data source": listed there, no row
                if entry is None:
                    raise _invalid("as_template requires a data source parent")
                if page.get("template_id"):
                    raise _invalid("as_template cannot be combined with template_id")
                entry.setdefault("made_templates", []).append((ident, row["title"]))
                row = dict(row, template=True)
                self.state["templates"][ident] = row
                made.append({"id": ident, "url": _url(ident) + "?pvs=204", "properties": props})
                continue
            self.rows[ident] = row
            made.append({"id": ident, "url": _url(ident) + "?pvs=204", "properties": props})
        result = {"pages": made}
        if warnings:
            result["warnings"] = warnings
        if args.get("allow_async") is True:
            return self._task("create_pages", result)
        return json.dumps(result)

    def t_update_page(self, args):
        page_id, row = self.page(args.get("page_id"))
        if row is None:
            ds_id, entry = self.database(args.get("page_id"))
            if entry is not None and args.get("icon") is not None:
                return self._database_icon(entry, args)
            raise ValueError("object_not_found: %s" % args.get("page_id"))
        warnings = []
        command = args.get("command")
        if command not in UPDATE_COMMANDS:
            raise ValueError("Input validation error: Invalid arguments for tool notion-update-page: command: expected one of %s"
                             % ", ".join('"%s"' % c for c in UPDATE_COMMANDS))
        if command == "update_properties":
            schema, _entry = self.schema_of(row)
            for name, value in (args.get("properties") or {}).items():
                if schema and name in schema and _key(name) != name:
                    warnings.append({"code": "update_warning", "message": "Wrote property \"%s\" using its data-source key \"%s\". Use \"%s\" in future calls."
                                     % (name, _key(name), _key(name))})
                row["properties"][name] = value
        elif command == "replace_content":
            row["content"] = args.get("new_str", "")
        elif command in ("insert_content", "insert_content_after", "update_content"):
            row["content"] = (row.get("content") or "") + "\n" + str(args.get("content") or args.get("new_str") or "")
        if args.get("icon") is not None:
            if args["icon"] == "none":
                row.pop("icon", None)
            else:
                row["icon"] = args["icon"]
        result = {"page_id": _dashed(page_id)}
        if warnings:
            result["warnings"] = warnings
        if args.get("allow_async") is True:
            return self._task("update_page", result)
        return json.dumps(result)

    def _database_icon(self, entry, args):
        """``notion-update-page`` on a database's id with an icon: what Notion does is NOT documented
        (neither notion-update-page's description nor the MCP's database page says a database takes
        an icon this way; 03-12-2026). The stand-in's guess, set by the state's ``database_icon``:
        ``dropped`` (the default, as Notion did on 03-12-2026: accepted, ``{"page_id"}``
        returned, the icon not set), ``kept`` (the database takes the icon) or ``refused`` (a validation error)."""
        mode = self.state.get("database_icon", "dropped")
        if mode == "refused":
            raise _invalid("%s is a database, not a page: its icon cannot be set with this tool (stand-in's guess)." % _dashed(entry["database_id"]))
        if mode == "kept":
            if args["icon"] == "none":
                entry.pop("icon", None)
            else:
                entry["icon"] = args["icon"]
        return json.dumps({"page_id": _dashed(entry["database_id"])})

    def _prefix_taken(self, prefix, except_ds=None):
        for ds_id, entry in self.schemas.items():
            if ds_id == except_ds:
                continue
            if any(s.get("type") == "unique_id" and s.get("prefix") == prefix for s in (entry.get("schema") or {}).values()):
                return True
        return False

    def _same(self, ds_id, have, spec):
        """Whether an ADD COLUMN repeats the property already there (Notion accepts an applied
        batch sent again, with no change): same type, and for a relation the same
        target and direction, for a unique id the same prefix, for a formula or a rollup the
        same expression or function."""
        if _kind(have) != spec["type"]:
            return False
        if spec["type"] == "relation":
            target_ds, _target = self.source(spec["target"])
            return _norm(_relation_target(have)) == _norm(target_ds) and bool(have.get("pair")) == bool(spec.get("dual"))
        if spec["type"] == "unique_id":
            return have.get("prefix") == spec.get("prefix")
        if spec["type"] == "formula":
            return have.get("expression") == spec.get("expression")
        if spec["type"] == "rollup":
            return all(have.get(k) == spec.get(k) for k in ("relation", "rollup_property", "function"))
        return True

    def _add(self, ds_id, entry, name, spec, pending=None):
        schema = entry.setdefault("schema", {})
        if name in schema:
            if self._same(ds_id, schema[name], spec):
                return  # an identical resend is a no-op
            raise _invalid("A property named %s already exists" % name)
        if spec["type"] == "title" and any(_kind(s) == "title" for s in schema.values()):
            raise _invalid("A data source has one title property")
        if spec["type"] == "unique_id":
            if any(_kind(s) == "unique_id" for s in schema.values()):
                raise _invalid("Max one unique_id property")
            if spec.get("prefix") and self._prefix_taken(spec["prefix"], ds_id):
                raise APIError(409, "conflict_error", 'Unique ID prefix "%s" is already in use. Each prefix can be used by only one data source per '
                               "workspace." % spec["prefix"], "unique_id_prefix_in_use")
        own_id = _prop_id(ds_id, name)
        if spec["type"] == "relation":
            target_ds, target = self.source(spec["target"])
            if target is None:
                raise _invalid("Cannot create relation on %s for property %s" % (_dashed(ds_id), name), "cannot_create_relation")
            stored = {"type": "relation", "target": _dashed(target_ds), "id": own_id}
            if spec.get("dual"):
                back = spec.get("dual_name") or "Related to %s (%s)" % (entry.get("name", ""), name)
                target_schema = target.setdefault("schema", {})
                if back in target_schema and not (_norm(target_ds) == _norm(ds_id) and back == name):
                    raise _invalid("A property named %s already exists on the related data source" % back)
                back_id = _prop_id(target_ds, back)
                stored["pair"] = back_id
                schema[name] = stored
                target_schema[back] = {"type": "relation", "target": _dashed(ds_id), "id": back_id, "pair": own_id}
            else:
                schema[name] = stored
            return
        if spec["type"] == "formula":
            missing = [p for p in re.findall(r'(?<![.\w])prop\("([^"]+)"\)', spec.get("expression") or "") if p not in schema and p != name]
            if missing:  # the stand-in's guess at what Notion refuses in an expression
                raise _invalid('Formula of %s: no property named "%s"' % (name, missing[0]))
        if spec["type"] == "rollup":
            relation = schema.get(spec.get("relation"))
            if relation is None or _kind(relation) != "relation":
                raise _invalid("Rollup %s: no relation property named %s" % (name, spec.get("relation")))
            target_ds, target = self.source(_relation_target(relation))
            target_spec = ((target or {}).get("schema") or {}).get(spec.get("rollup_property"))
            if target_spec is None:
                raise _invalid("Rollup %s: the related data source has no property named %s" % (name, spec.get("rollup_property")))
            if spec.get("function") not in ROLLUP_FUNCTIONS:
                raise _invalid("Rollup %s: unknown function %s" % (name, spec.get("function")))
            spec = dict(spec, relation_id=_prop_id(ds_id, spec["relation"], relation), target_ds=_dashed(target_ds),
                        target_id=_prop_id(target_ds, spec["rollup_property"], target_spec),
                        target_type=STATE_TYPE.get(_kind(target_spec), _kind(target_spec)))
        spec = {k: v for k, v in spec.items() if k not in ("dual",)}
        spec["id"] = own_id
        if spec["type"] == "status":
            spec["groups"]["to_do"].extend(spec.pop("ungrouped", []))
        schema[name] = spec

    def _result_text(self, verb, ds_id, entry):
        entry = dict(entry, _ds=ds_id)
        return json.dumps({"result": "%s: %s" % (verb, _database_tag(entry["database_id"], entry, False))})

    def t_create_database(self, args):
        if not args.get("schema"):
            raise ValueError("validation_error: schema (a CREATE TABLE statement) is required")
        try:
            columns = parse_create_table(args["schema"])
        except DDLError as error:
            raise ValueError("validation_error: %s" % error)
        parent = args.get("parent") if isinstance(args.get("parent"), dict) else {}
        ds_id, database_id = _new_id(), _new_id()
        parent_page = parent.get("page_id")
        entry = {"name": str(args.get("title") or "Untitled"), "database_id": database_id, "schema": {}, "deleted": False,
                 "parent_page_id": _hex(parent_page) if parent_page else None,
                 "parent_title": (self.page(parent_page)[1] or {}).get("title", "") if parent_page else "", "views": []}
        if args.get("description"):
            entry["description"] = str(args["description"])
        before = copy.deepcopy(self.schemas)
        self.schemas[ds_id] = entry
        try:
            if not any(spec["type"] == "title" for _n, spec in columns):
                columns.insert(0, ("Name", {"type": "title"}))  # "If no title property is provided, "Name" is auto-added."
            for name, spec in columns:
                self._add(ds_id, entry, name, spec)
        except ValueError:
            self.state["schemas"] = before  # nothing is made when one column is refused
            raise
        # Notion makes a "Default view" of its own at creation (seen in a later fetch, 02-12-2026).
        entry["views"].append({"id": _new_id(), "name": "Default view", "type": "table"})
        return self._result_text("Created database", ds_id, entry)

    def t_update_data_source(self, args):
        ds_id, entry = self.source(args.get("data_source_id"))
        if entry is None:
            ds_id, entry = self.database(args.get("data_source_id"))
        if entry is None:
            raise ValueError("object_not_found: %s" % args.get("data_source_id"))
        try:
            statements = parse_statements(args.get("statements") or "")
        except DDLError as error:
            raise ValueError("validation_error: %s" % error)
        if args.get("page_layout") is not None:
            # "Change properties and the page layout in separate calls. A call that does both returns a validation_error"
            # (https://developers.notion.com/guides/mcp/tools-databases-reference); "locked databases can't change their layout" and what a
            # layout must hold: notion://docs/database-page-layouts.
            modules = [m.get("type") for m in args["page_layout"].get("main") or []]
            pinned = [p for m in args["page_layout"].get("main") or [] for p in m.get("pinnedProperties") or []]
            if statements or entry.get("locked") or not {"title", "editor", "discussions"} <= set(modules) or set(pinned) - set(entry["schema"]):
                raise _invalid("the page layout cannot be changed", "validation_error")
            entry["page_layout"] = args["page_layout"]
        if args.get("description") is not None:
            entry["description"] = str(args["description"])
        before = copy.deepcopy(self.schemas)
        if args.get("title"):  # the tool's schema of 09-12-2026: "title: The new title of the data source" (not recorded: the stand-in's guess)
            entry["name"] = str(args["title"])
        try:
            for verb, name, spec in statements:
                schema = entry.setdefault("schema", {})
                if verb == "add":
                    self._add(ds_id, entry, name, spec)
                elif name not in schema:
                    raise ValueError("validation_error: no property named %s" % name)
                elif verb == "drop":
                    if _kind(schema[name]) == "title":
                        raise ValueError("validation_error: the title property cannot be deleted")
                    del schema[name]
                elif verb == "rename":
                    schema[spec] = schema.pop(name)
                elif verb == "alter":
                    if spec["type"] == "status":
                        old = _status_groups(schema[name]) if _kind(schema[name]) == "status" else {}
                        for option in spec.pop("ungrouped", []):  # "STATUS options keep their group when the group is omitted"
                            group = next((g for g, names in old.items() if option in names), "to_do")
                            spec["groups"][group].append(option)
                    schema[name] = spec
        except ValueError:
            self.state["schemas"] = before
            raise
        return self._result_text("Updated data source", ds_id, entry)

    def t_create_view(self, args):
        if bool(args.get("database_id")) == bool(args.get("parent_page_id")):
            raise _invalid("Provide exactly one of database_id and parent_page_id")
        if args.get("type") not in VIEW_TYPES:
            raise _invalid("type is one of %s" % ", ".join(sorted(VIEW_TYPES)))
        ds_id, entry = self.source(args.get("data_source_id"))
        if entry is None:
            raise ValueError("object_not_found: data source %s" % args.get("data_source_id"))
        if args.get("database_id"):
            _db_ds, holder = self.database(args["database_id"])
            if holder is None:
                raise ValueError("object_not_found: database %s" % args["database_id"])
        else:
            page_id, holder = self.page(args["parent_page_id"])
            if holder is None:
                raise ValueError("object_not_found: page %s" % args["parent_page_id"])
        view = {"id": _new_id(), "name": str(args.get("name") or "View"), "type": args["type"], "data_source_id": _dashed(ds_id)}
        apply_view_dsl(view, entry.get("schema") or {}, str(args.get("configure") or ""), creating=True)
        holder.setdefault("views", []).append(view)
        if args.get("parent_page_id"):  # "appends an inline linked database view ... at the end of the page"
            holder["content"] = (holder.get("content") or "") + "\n[view %s of %s]" % (view["name"], entry.get("name"))
        body = _view_body(view, entry, ds_id, compact_order=True)
        return json.dumps({"result": 'Created view "%s" (%s) \u2014 view://%s\n\n<view url="view://%s">\n%s\n</view>' % (
            view["name"], view["type"], _dashed(view["id"]), _dashed(view["id"]), body)})

    def t_update_view(self, args):
        """A view renamed or reconfigured (``{"view_id", "name"?, "configure"?}``): its result is
        the view's new body (``Updated view "<name>" — view://<id>``). A refused
        configure changes nothing of the view (observed: its earlier filter stayed)."""
        wanted = _norm(args.get("view_id"))
        for ds_id, entry in self.schemas.items():
            for index, view in enumerate(entry.get("views") or []):
                if _norm(view.get("id")) == wanted:
                    _source_id, source = self.source(view.get("data_source_id") or ds_id)
                    changed = copy.deepcopy(view)
                    if args.get("name"):
                        changed["name"] = str(args["name"])
                    apply_view_dsl(changed, (source or entry).get("schema") or {}, str(args.get("configure") or ""), creating=False)
                    entry["views"][index] = changed
                    return json.dumps({"result": 'Updated view "%s" \u2014 view://%s\n\n<view url="view://%s">\n%s\n</view>' % (
                        changed["name"], _dashed(changed["id"]), _dashed(changed["id"]), _view_body(changed, source or entry, ds_id, compact_order=True))})
        raise ValueError("object_not_found: view %s" % args.get("view_id"))


# ---------------------------------------------------------------------------------------------
# The view DSL (notion-create-view's and notion-update-view's configure), read as the tools'
# descriptions give it (03-12-2026), rendered in the recorded forms

_DSL_TOKEN = re.compile(r'\s*(?:("(?:[^"\\]|\\.)*")|(>=|<=|!=|=|>|<)|([(),])|(-?\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*))')
_FILTER_WORDS = {"AND", "OR", "IN", "IS", "NOT", "EMPTY", "TRUE", "FALSE", "CONTAINS", "STARTS", "ENDS", "WITH"}
_KNOWN_DIRECTIVES = ("QUICK FILTER", "SUB GROUP BY", "CARD LAYOUT", "CARD SIZE", "SHOW", "HIDE", "WRAP CELLS", "WRAP PROPERTIES",
                     "FREEZE COLUMNS", "ICON", "WIDTH", "MAP BY", "CHART", "FORM", "SUBSET", "COVER")


def _directives(configure):
    """The directives of a configure string: split on semicolons and newlines outside quotes."""
    out, current, quote = [], "", False
    for char in configure:
        if char == '"':
            quote = not quote
        if char in ";\n" and not quote:
            if current.strip():
                out.append(current.strip())
            current = ""
            continue
        current += char
    if current.strip():
        out.append(current.strip())
    return out


def _dsl_tokens(text):
    out, pos = [], 0
    while pos < len(text):
        if not text[pos:].strip():
            break
        match = _DSL_TOKEN.match(text, pos)
        if not match or match.end() == pos:
            raise _invalid("Cannot read the view configuration near %r" % text[pos:pos + 20])
        quoted, op, punct, number, word = match.groups()
        if quoted is not None:
            out.append(("str", quoted[1:-1].replace('\\"', '"')))
        elif op is not None:
            out.append(("op", op))
        elif punct is not None:
            out.append(("p", punct))
        elif number is not None:
            out.append(("num", float(number) if "." in number else int(number)))
        else:
            out.append(("word", word.upper()))
        pos = match.end()
    return out


class _FilterParser:
    """``FILTER`` expressions: comparisons, ``IS [NOT] EMPTY``, ``IN (...)``, ``CONTAINS``,
    ``AND``/``OR`` (AND binds first) and parentheses. A node is ``("and"|"or", [nodes])`` or
    ``("leaf", property, operator, value)``."""

    def __init__(self, tokens):
        self.t, self.i = tokens, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, kind=None, value=None):
        tok = self.peek()
        if tok is None or (kind and tok[0] != kind) or (value is not None and tok[1] != value):
            raise _invalid("Cannot read the filter near token %d" % self.i)
        self.i += 1
        return tok

    def expression(self):
        parts = [self.conjunction()]
        while self.peek() == ("word", "OR"):
            self.take()
            parts.append(self.conjunction())
        return parts[0] if len(parts) == 1 else ("or", parts)

    def conjunction(self):
        parts = [self.term()]
        while self.peek() == ("word", "AND"):
            self.take()
            parts.append(self.term())
        return parts[0] if len(parts) == 1 else ("and", parts)

    def term(self):
        if self.peek() == ("p", "("):
            self.take()
            node = self.expression()
            self.take("p", ")")
            return node
        prop = self.take("str")[1]
        tok = self.take()
        if tok == ("word", "IS"):
            negated = self.peek() == ("word", "NOT")
            if negated:
                self.take()
            self.take("word", "EMPTY")
            return ("leaf", prop, "IS NOT EMPTY" if negated else "IS EMPTY", None)
        if tok == ("word", "IN"):
            self.take("p", "(")
            values = []
            while True:
                values.append(self.value())
                if self.peek() == ("p", ","):
                    self.take()
                    continue
                self.take("p", ")")
                break
            return ("or", [("leaf", prop, "=", v) for v in values])
        if tok == ("word", "CONTAINS"):
            return ("leaf", prop, "CONTAINS", self.value())
        if tok[0] == "op":
            return ("leaf", prop, tok[1], self.value())
        raise _invalid("Unknown filter operator near %r" % (tok[1],))

    def value(self):
        tok = self.take()
        if tok[0] in ("str", "num"):
            return tok[1]
        if tok in (("word", "TRUE"), ("word", "FALSE")):
            return tok[1] == "TRUE"
        raise _invalid("Cannot read a filter value near %r" % (tok[1],))


_DATE_OPS = {"=": "date_is", ">": "date_is_after", "<": "date_is_before", ">=": "date_is_on_or_after", "<=": "date_is_on_or_before",
             "!=": "date_is_not"}
_NUMBER_OPS = {"=": "number_equals", "!=": "number_does_not_equal", ">": "number_greater_than", "<": "number_less_than",
               ">=": "number_greater_than_or_equal_to", "<=": "number_less_than_or_equal_to"}


def _leaf(schema, prop, op, value, hidden):
    """One property filter in the recorded form; a filter on a formula marks the view hidden."""
    spec = schema.get(prop)
    if spec is None:
        raise _invalid('Could not find property with name or id: "%s"' % prop, "property_not_found")
    kind = _kind(spec)
    state_type = STATE_TYPE.get(kind, kind)
    if kind in COMPUTED:
        hidden.append(prop)  # accepted, kept out of the echo, and the view returns no row
        return None
    leaf = {"type": "property", "property": prop, "propertyType": state_type}
    if op in ("IS EMPTY", "IS NOT EMPTY"):
        leaf["operator"] = "is_empty" if op == "IS EMPTY" else "is_not_empty"
        return leaf
    if kind == "status":
        groups = _status_groups(spec)
        options = [n for names in groups.values() for n in names]
        group = STATUS_GROUP_NAMES.get(str(value).lower())
        if value in options:
            kind_of_value = {"type": "is_option", "value": value}
        elif group:
            kind_of_value = {"type": "is_group", "value": group}
        else:
            raise _invalid('Status filter value "%s" is neither an option nor a group of %s' % (value, prop))
        leaf.update(operator="status_is_not" if op == "!=" else "status_is", value=kind_of_value)
    elif kind == "select":
        leaf.update(operator="enum_is_not" if op == "!=" else "enum_is", value={"type": "exact", "value": value})
    elif kind == "multi_select":
        leaf.update(operator="enum_does_not_contain" if op == "!=" else "enum_contains", value={"type": "exact", "value": value})
    elif kind == "date":
        if value in RELATIVE_DATES:
            stated = {"type": "relative", "value": value}
        elif re.match(r"^\d{4}-\d{2}-\d{2}$", str(value)):
            stated = {"type": "exact", "value": {"type": "date", "start_date": value}}
        else:
            raise _invalid('Date filter values must be an ISO 8601 date such as "2026-01-31" or one of %s, but got "%s".' % (
                ", ".join(RELATIVE_DATES), value), "invalid_date_filter_value")
        leaf.update(operator=_DATE_OPS.get(op, "date_is"), value=stated)
    elif kind == "people":
        stated = {"type": "relative", "value": "me"} if value == "me" else {"type": "exact", "value": str(value)}
        leaf.update(operator="person_does_not_contain" if op == "!=" else "person_contains", value=stated)
    elif kind == "relation":
        leaf.update(operator="relation_does_not_contain" if op == "!=" else "relation_contains", value={"type": "exact", "value": str(value)})
    elif kind == "checkbox":
        # Observed (03-12-2026): "= FALSE" stored as checkbox_is_not true.
        # The stand-in writes every checkbox filter that way: "is checked" or "is not checked".
        checked = (value in (True, "true", "TRUE")) != (op == "!=")
        leaf.update(operator="checkbox_is" if checked else "checkbox_is_not", value={"type": "exact", "value": True})
    elif kind == "number":
        leaf.update(operator=_NUMBER_OPS.get(op, "number_equals"), value={"type": "exact", "value": value})
    else:
        text_ops = {"=": "string_is", "!=": "string_is_not", "CONTAINS": "string_contains"}
        leaf.update(operator=text_ops.get(op, "string_is"), value={"type": "exact", "value": str(value)})
    return leaf


def _render_filter(node, schema, hidden):
    if node[0] == "leaf":
        return _leaf(schema, node[1], node[2], node[3], hidden)
    children = [c for c in (_render_filter(child, schema, hidden) for child in node[1]) if c is not None]
    return {"type": "group", "operator": node[0], "filters": children}


def _top_group(nodes, schema, hidden):
    """Every FILTER directive ANDed into the recorded top group: a lone OR expression is the top
    group itself (IN and a parenthesised OR give an ``or`` top group)."""
    if len(nodes) == 1 and nodes[0][0] in ("and", "or"):
        return _render_filter(nodes[0], schema, hidden)
    rendered = [r for r in (_render_filter(n, schema, hidden) for n in nodes) if r is not None]
    return {"type": "group", "operator": "and", "filters": rendered}


def apply_view_dsl(view, schema, configure, creating):
    """Apply a configure string to a view (in place). Read: FILTER, SORT BY, GROUP BY, CALENDAR
    BY, TIMELINE BY, the CLEAR directives (an update), and the other directives the description
    names, taken without effect. Refused: an unknown directive, a property the data source lacks,
    a date value the DSL does not list, a board with no GROUP BY, a calendar with no CALENDAR BY,
    a timeline with no TIMELINE BY. Nothing changes when one directive is refused."""
    before = copy.deepcopy(view)
    filters, hidden = [], []
    try:
        for directive in _directives(configure):
            upper = directive.upper()
            if upper.startswith("CLEAR "):
                what = upper[len("CLEAR "):].strip()
                if what == "FILTER":
                    view.pop("advanced_filter", None)
                    view.pop("hidden_filter", None)
                elif what == "SORT":
                    view.pop("sorts", None)
                elif what == "GROUP BY":
                    if view.get("type") == "board":
                        raise _invalid("Boards reject CLEAR GROUP BY; use GROUP BY with another property")
                    view.pop("group_by", None)
                continue
            if upper.startswith("FILTER "):
                parser = _FilterParser(_dsl_tokens(directive[len("FILTER "):]))
                filters.append(parser.expression())
                if parser.peek() is not None:
                    raise _invalid("Text after the filter expression: %s" % directive)
                continue
            if upper.startswith("SORT BY "):
                sorts = []
                for match in re.finditer(r'"([^"]+)"(?:\s+(ASC|DESC))?', directive[len("SORT BY "):], re.IGNORECASE):
                    if match.group(1) not in schema:
                        raise _invalid('Could not find property with name or id: "%s"' % match.group(1), "property_not_found")
                    sorts.append({"property": match.group(1), "direction": "descending" if (match.group(2) or "").upper() == "DESC" else "ascending"})
                view["sorts"] = sorts
                continue
            match = re.match(r'^(GROUP BY|CALENDAR BY|TIMELINE BY)\s+"([^"]+)"(.*)$', directive, re.IGNORECASE)
            if match:
                what, prop, rest = match.group(1).upper(), match.group(2), match.group(3).upper()
                if prop not in schema:
                    raise _invalid('Could not find property with name or id: "%s"' % prop, "property_not_found")
                kind = _kind(schema[prop])
                if what == "GROUP BY":
                    grouped = {"property": prop, "hideEmptyGroups": not creating, "propertyType": STATE_TYPE.get(kind, kind)}
                    if "HIDE EMPTY" in rest or "SHOW EMPTY" in rest:
                        grouped["hideEmptyGroups"] = "HIDE EMPTY" in rest
                    if kind == "status":
                        grouped["groupBy"] = "group" if "BY GROUP" in rest else "option"
                    grouped["sort"] = {"type": "ascending" if kind in ("status", "relation") else "manual"}
                    view["group_by"] = grouped
                elif what == "CALENDAR BY":
                    view["calendar_by"] = prop
                else:
                    view["timeline_by"] = prop
                continue
            if any(upper.startswith(word) for word in _KNOWN_DIRECTIVES):
                continue
            raise _invalid("Unknown view directive: %s" % directive)
        if filters:
            view["advanced_filter"] = _top_group(filters, schema, hidden)
            view["hidden_filter"] = bool(hidden)
        kind = view.get("type")
        if kind == "board" and not view.get("group_by"):
            raise _invalid("A board view needs GROUP BY")
        if kind == "calendar" and not view.get("calendar_by"):
            raise _invalid("A calendar view needs CALENDAR BY")
        if kind == "timeline" and not view.get("timeline_by"):
            raise _invalid("A timeline view needs TIMELINE BY")
    except ValueError:
        view.clear()
        view.update(before)
        raise
    return view


# ---------------------------------------------------------------------------------------------
# The server

VIEW_DSL_NOTE = ("(Test stand-in, not Notion's text: Notion's view DSL document is not reproduced here.) The stand-in reads "
                 "notion-create-view's and notion-update-view's configure: directives separated by semicolons or newlines; "
                 "FILTER \"<property>\" = | != | > | < | >= | <= <value>, IS EMPTY, IS NOT EMPTY, IN (\"a\", \"b\"), CONTAINS, joined "
                 "by AND or OR with parentheses (several FILTER directives are ANDed); a date's value is an ISO date or one of today, "
                 "tomorrow, yesterday, one_week_ago, one_week_from_now, one_month_ago, one_month_from_now; a person's \"me\"; "
                 "a checkbox's TRUE or FALSE; SORT BY \"<property>\" [ASC|DESC], ...; GROUP BY \"<property>\" [BY OPTION|BY GROUP] "
                 "[SHOW EMPTY|HIDE EMPTY] (a board needs it); CALENDAR BY \"<property>\" (a calendar needs it); TIMELINE BY "
                 "\"<start>\" [TO \"<end>\"] (a timeline needs it); CLEAR FILTER, CLEAR SORT on an update. The view it returns "
                 "carries the filter under advancedFilter, the sorts and the grouping.")

_KNOWN_TAGS = {"callout", "details", "summary", "table", "tr", "td", "th", "colgroup", "col", "columns", "column", "page", "database",
               "data-source", "audio", "video", "image", "file", "pdf", "embed", "br", "span", "u", "b", "i", "s", "code", "a",
               "empty-block", "table_of_contents", "synced_block", "synced_block_reference", "equation", "unknown", "meeting-notes",
               "mention-page", "mention-user", "mention-date", "mention-database", "mention-data-source", "mention-link-preview",
               "mention-agent", "mention-custom-emoji",
               "mention", "date", "link-preview"}  # the present forms; the ones above are converted (``deprecated_tag``)


def _parse_markdown(content):
    """(content as stored, unknown tags) of a page's content: a tag the parser does not know is
    kept as escaped text (``\\<word>``) and reported once per occurrence; fenced code blocks
    are kept as sent (observed: a JSON block reads back byte for byte, a ``<word>`` in a bullet
    reads back ``\\<word>``, with a warning)."""
    if not content:
        return content or "", []
    out, unknown, fenced = [], [], False
    for line in str(content).split("\n"):
        if line.strip().startswith("```"):
            fenced = not fenced
            out.append(line)
            continue
        if fenced:
            out.append(line)
            continue

        def escape(match):
            if match.group(2).lower() in _KNOWN_TAGS:
                return match.group(0)
            unknown.append(match.group(2))
            return "\\" + match.group(0)
        out.append(re.sub(r"(?<!\\)<(/?)([A-Za-z][\w-]*)\b[^<>]*>", escape, line))
    return "\n".join(out), unknown


UPDATE_COMMANDS = ("update_properties", "update_content", "replace_content", "insert_content", "apply_template", "update_verification")


def _schema(properties, required=()):
    out = {"type": "object", "properties": properties}
    if required:
        out["required"] = list(required)
    return out


TOOLS = [
    {"name": "notion-fetch", "description": "Fetch a Notion page, database or data source by id or URL (test stand-in).",
     "inputSchema": _schema({"id": {"type": "string"}})},
    {"name": "notion-query-data-sources",
     "description": "Query a data source (test stand-in). Rows mode: {\"data\": {\"mode\": \"rows\", \"data_source_url\": \"collection://<id>\", \"limit\": 100}}.",
     "inputSchema": _schema({"data": {"type": "object", "properties": {"mode": {"type": "string"}, "data_source_url": {"type": "string"},
                                                                         "data_source_urls": {"type": "array"}, "query": {"type": "string"},
                                                                         "view_url": {"type": "string"}, "page_size": {"type": "integer"},
                                                                         "start_cursor": {"type": "string"}, "limit": {"type": "integer"}}}})},
    {"name": "notion-create-pages", "description": "Create pages under a parent (test stand-in).",
     "inputSchema": _schema({"parent": {"type": ["object", "string"]}, "pages": {"type": "array", "items": {"type": "object"}}, "allow_async": {"type": "boolean"}}, ["pages"])},
    {"name": "notion-update-page", "description": "Update a page's properties or content (test stand-in).",
     "inputSchema": _schema({"page_id": {"type": "string"}, "command": {"type": "string"}, "properties": {"type": "object"},
                             "content_updates": {"type": "array", "items": {"type": "object", "properties": {"old_str": {"type": "string"}, "new_str": {"type": "string"}}}},
                            
                             "new_str": {"type": "string"}, "allow_async": {"type": "boolean"}}, ["page_id", "command"])},
    {"name": "notion-get-self", "description": "The connection's workspace and user (test stand-in).", "inputSchema": _schema({})},
    {"name": "notion-get-groups", "description": "Permission groups (test stand-in).", "inputSchema": _schema({"query": {"type": "string"}})},
    {"name": "notion-get-tool-access", "description": "Tool access by plan (test stand-in).", "inputSchema": _schema({})},
    {"name": "notion-get-async-task", "description": "A background task's status and result (test stand-in).",
     "inputSchema": _schema({"task_id": {"type": "string"}})},
    {"name": "notion-search", "description": "Search pages by title (test stand-in).", "inputSchema": _schema({"query": {"type": "string"}})},
    {"name": "notion-create-database", "description": "Create a database from a CREATE TABLE statement (test stand-in).",
     "inputSchema": _schema({"title": {"type": "string"}, "parent": {"type": "object"}, "schema": {"type": "string"}})},
    {"name": "notion-update-data-source", "description": "Change a data source's schema with DDL statements (test stand-in).",
     "inputSchema": _schema({"data_source_id": {"type": "string"}, "statements": {"type": "string"}})},
    {"name": "notion-update-view", "description": "Rename or reconfigure a view (test stand-in).",
     "inputSchema": _schema({"view_id": {"type": "string"}, "name": {"type": "string"}, "configure": {"type": "string"}})},
    {"name": "notion-create-view", "description": "Create a view of a database (test stand-in).",
     "inputSchema": _schema({"database_id": {"type": "string"}, "parent_page_id": {"type": "string"}, "data_source_id": {"type": "string"},
                             "name": {"type": "string"}, "type": {"type": "string"}, "configure": {"type": "string"}})},
]


def _load_state():
    path = os.environ.get("FAKE_NOTION_STATE")
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    return {"schemas": _load("FAKE_NOTION_SCHEMAS", {}), "rows": _load("FAKE_NOTION_ROWS", {}),
            "groups": _load("FAKE_NOTION_GROUPS", [])}


def _call(name, args):
    """One tool call on the state of ``FAKE_NOTION_STATE`` (saved after a write), or else on the
    read-only ``FAKE_NOTION_ROWS`` and ``FAKE_NOTION_SCHEMAS``."""
    state = _load_state()
    out = Notion(state).call(name, args)
    path = os.environ.get("FAKE_NOTION_STATE")
    if path:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
    return out


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        method, ident = message.get("method"), message.get("id")
        if ident is None:
            continue
        if method == "initialize":
            result = {"protocolVersion": (message.get("params") or {}).get("protocolVersion", "2025-06-18"),
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-notion", "version": "0"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = message.get("params") or {}
            _log({"tool": params.get("name"), "arguments": params.get("arguments")})
            try:
                result = {"content": [{"type": "text", "text": _call(params.get("name"), params.get("arguments") or {})}]}
            except KeyError:
                result = {"content": [{"type": "text", "text": "unknown tool"}], "isError": True}
            except ValueError as error:
                result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        elif method == "ping":
            result = {}
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "not found"}}) + "\n")
            sys.stdout.flush()
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": ident, "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
