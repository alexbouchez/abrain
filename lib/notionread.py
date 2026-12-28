"""abrain: reading what Notion's MCP tools returned, for the commands.

Pure functions over a tool's result as a hook receives it (a list of content blocks, a string, or
JSON). Standard library only, Python 3.9 and later. Nothing here calls Notion.

Notion documents the inputs of its MCP tools, not the shape of their results (read on
02-12-2026: https://developers.notion.com/guides/mcp/tools-databases-reference says only that a
query "contains `results` and `has_more`" and that "Each result uses property names as keys").
The real results of the hosted server (fetch, the three query modes and search) were then read on
02-12-2026. The parsers follow their structures; ``lib/tests/fake_notion_mcp.py`` returns them,
and ``lib/tests/shape_check.py`` compares the two by keys. Each parser stays lenient: it looks for
the values it needs wherever they appear, and returns ``None`` or an empty value when it cannot
find them, never a guess.

Observed (02-12-2026): a fetched page or row (``<page url="..." [deleted]>``, ``<ancestor-path>``
with its ``<parent-data-source url="collection://...">``, ``<properties>`` JSON); a fetched data
source (``<data-source url="{{collection://...}}">``, double braces and no name, with a
``<data-source-state>`` JSON holding ``name``, ``schema`` and ``url``); a fetched database
(``<database url="{{...}}" [deleted]>``, its ``<data-sources>`` and ``<views>``, each view
``<view url="{{view://...}}">`` with a JSON body naming its ``dataSourceUrl``); the rows of the
rows, SQL and view modes; get-self.
Observed on 03-12-2026: the result of
``notion-create-database`` (``{"result": "Created database: <database url=\"{{...}}\">..."}``,
``parse_created_database``), of ``notion-create-pages`` (``{"pages": [{"id", "url",
"properties"}]}`` in the order sent, ``created_pages``; or the flat ``async_task`` object,
``is_async_task``), a data source's state (a status's options in ``groups``, a relation's
``dataSourceUrl``), ``notion-get-groups`` with no group, and every typed value in a fetch and in
the three query modes. Observed on 03-12-2026:
a two-way relation's ``propertyUrl``, a unique id's, a formula's and a rollup's states and values,
a view's ``advancedFilter``, ``sorts`` and ``groupBy``, a page's child databases, and the text a
result over 50,000 characters is replaced by (``oversize``). Still UNVERIFIED, read leniently and
failing closed: a group object, several people or a group in one value, a fetch of a wiki.

- ``parse_self``: ``notion-get-self`` (the workspace and the connected user).
- ``parse_groups``: ``notion-get-groups``.
- ``parse_schema``: ``notion-fetch`` of a data source (``collection://...``) or of a database: its properties.
- ``parse_database``: ``notion-fetch`` of a database: its ids, its trash state, its views.
- ``parse_created_database``: ``notion-create-database``: the new database's ids.
- ``parse_settings``: ``notion-fetch`` of a workspace's "abrain settings" page: its JSON block.
- ``page_tag``, ``fetched_row``, ``fetched_page_id``: a fetched page: its id, trash state, row.
- ``parse_rows``: ``notion-query-data-sources``: the rows, by page id.
- ``is_async_task``: whether a create or update ran in the background (no page in its result).
- ``drive_links``: Google Drive and Docs addresses in a text.
- ``oversize``, ``full_result``: a result Claude Code replaced by its "saved to a file" text.
- ``stubbed``: whether the model saw a result as such a stub (either wording, or a whole result
  over 50,000 characters, which a PostToolUse hook gets whole).
- ``parse_child_databases``: the child databases a fetched page lists.
- ``view_shape``, ``view_bodies``: what a view's body says of its filter, sorts and grouping.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from . import checks  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore

SETTINGS_KEY = "abrain_settings"

_DECODER = json.JSONDecoder()


# ---------------------------------------------------------------------------------------------
# A result over Claude Code's output limit

# A successful result over the token limit (``MAX_MCP_OUTPUT_TOKENS``, 25,000 by default), or
# "longer than 50,000 characters, whatever its token count" for a tool that declares no
# ``anthropic/maxResultSizeChars``, is saved "to a file" and replaced "with a message that names the
# file path" (https://code.claude.com/docs/en/mcp#mcp-output-limits-and-warnings, read on 14-12-2026).
# Two wordings of that message were seen, neither saying which limit fired:
# - "token-limit": "Error: result (57,182 characters) exceeds maximum allowed tokens. Output has been
#   saved to <path>." then "Format: JSON with schema: ...". The PostToolUse hook gets this text as
#   the result.
# - "too-large": "<persisted-output>", "Output too large (57.8KB). Full output saved to: <path>",
#   "Preview (first 2KB):", the result's first 2 KB, "...", "</persisted-output>". Only the model
#   gets this text: a PostToolUse hook is passed "the tool's structured Output object", a
#   PostToolBatch hook "the serialized tool_result content the model sees"
#   (https://code.claude.com/docs/en/hooks#posttoolbatch-input), and a query's result the model saw so
#   reached PostToolUse whole (the text's size in KB being its length in characters divided by 1,024).
#   A fetch is held to behave the same, not seen to. ``stubbed`` therefore also takes a whole result over 50,000
#   characters for a stub: if Notion's server ever declared ``anthropic/maxResultSizeChars``
#   higher, a page between 50,000 characters and that bound would be read whole and still be held
#   a stub (the stricter side).
# The saved file's own content was never recorded.
_OVERSIZE = re.compile(r"^Error: result \(([\d,]+) characters\) exceeds maximum allowed tokens\. (?:Output has been|Full output) saved to:? (\S+)")
_TOO_LARGE = re.compile(r"^(?:<persisted-output>\s*)?Output too large \(([\d.,]+\s*[KMG]?B)\)\. (?:Full output|Output has been) saved to:? (\S+)")
OVERSIZE_READ_LIMIT = 20 * 1024 * 1024
SAVED_OVER = 50000  # "longer than 50,000 characters" (the same page): saved to a file whatever its token count


def _whole_text(response: Any) -> Optional[str]:
    """The result's text when the whole result is one text: a string, or one text block."""
    if isinstance(response, str):
        return response
    if isinstance(response, list) and len(response) == 1 and isinstance(response[0], dict) and isinstance(response[0].get("text"), str):
        return response[0]["text"]
    if isinstance(response, dict) and set(response) <= {"type", "text"} and isinstance(response.get("text"), str):
        return response["text"]
    return None


def oversize(response: Any) -> Optional[dict]:
    """{"characters", "path", "size", "wording"} when the whole result is Claude Code's replacement
    text for a result over its limit, in either wording, else None. ``characters`` is given by the
    token-limit wording only; ``size`` is the size as the text gives it. Matched only at the start
    of the whole result, so that a fetched page whose content quotes the sentence is never taken
    for it."""
    text = _whole_text(response)
    text = text.lstrip() if text else ""
    match = _OVERSIZE.match(text)
    if match:
        return {"characters": int(match.group(1).replace(",", "")), "path": match.group(2).rstrip("."),
                "size": "%s characters" % match.group(1), "wording": "token-limit"}
    match = _TOO_LARGE.match(text)
    if match:
        return {"characters": None, "path": match.group(2).rstrip("."), "size": " ".join(match.group(1).split()), "wording": "too-large"}
    return None


def result_characters(response: Any) -> int:
    """How long a result's text is: a string's length, or the sum of its text blocks' (a result
    object's ``content``, its ``structuredContent`` being a copy of the same)."""
    if response is None:
        return 0
    if isinstance(response, str):
        return len(response)
    if isinstance(response, dict) and isinstance(response.get("content"), list):
        response = response["content"]
    if isinstance(response, list):
        return sum(len(b["text"]) if isinstance(b, dict) and isinstance(b.get("text"), str) else len(json.dumps(b, ensure_ascii=False))
                   for b in response)
    return len(json.dumps(response, ensure_ascii=False))


def stubbed(response: Any) -> Optional[dict]:
    """What the model was shown in place of a result, when it was a stub: Claude Code's replacement
    text in either wording (``oversize``), or a whole result longer than ``SAVED_OVER`` characters
    (``wording`` "over-limit"), which reached the hook whole while the model got the stub. None when
    the model was shown the result itself."""
    found = oversize(response)
    if found:
        return found
    characters = result_characters(response)
    if characters > SAVED_OVER:
        return {"characters": characters, "path": None, "size": "{:,} characters".format(characters), "wording": "over-limit"}
    return None


def full_result(response: Any, transcript_path: Optional[str] = None) -> Tuple[Any, Optional[str]]:
    """(the result to read, a problem). A result Claude Code replaced by its "saved to a file"
    text is read back from that file, which exists during the session, when it lies in a
    ``tool-results`` folder of the session's project folder (the transcript's folder, when the
    hook was given its path: the file sits in ``<project folder>/<a session folder>/tool-results/``,
    a session folder that may be named otherwise than the transcript) and holds a readable text
    under 20 MiB; otherwise the result is None and the problem says why, never an empty result. Any other result is returned as it is."""
    found = oversize(response)
    if not found:
        return response, None
    path = Path(found["path"]).expanduser()
    where = "the file %s" % path
    try:
        folder = path.resolve().parent
        if folder.name != "tool-results":
            return None, "%s is not in a tool-results folder" % where
        if transcript_path and folder.parent.parent != Path(transcript_path).expanduser().resolve().parent:
            return None, "%s is not in a tool-results folder of this session's project folder" % where
        if path.stat().st_size > OVERSIZE_READ_LIMIT:
            return None, "%s is over %d bytes" % (where, OVERSIZE_READ_LIMIT)
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        return None, "%s cannot be read (%s)" % (where, type(error).__name__)
    return text, None


def decoded(value: Any, depth: int = 0) -> Iterable[Any]:
    """Every object and string in value, JSON-looking strings decoded once more."""
    if depth > 8:
        return
    yield value
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "{[" and text[-1:] in "}]":
            try:
                parsed = json.loads(text)
            except ValueError:
                return
            for item in decoded(parsed, depth + 1):
                yield item
    elif isinstance(value, dict):
        for item in value.values():
            for sub in decoded(item, depth + 1):
                yield sub
    elif isinstance(value, (list, tuple)):
        for item in value:
            for sub in decoded(item, depth + 1):
                yield sub


def texts(value: Any) -> List[str]:
    return [item for item in decoded(value) if isinstance(item, str)]


def json_objects(text: str) -> Iterable[dict]:
    """Every JSON object embedded in a text (a tag's content, a code block), outermost first."""
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return
        try:
            obj, end = _DECODER.raw_decode(text, start)
        except ValueError:
            index = start + 1
            continue
        if isinstance(obj, dict):
            yield obj
        index = end


def _all_dicts(value: Any) -> Iterable[dict]:
    seen = set()
    for item in decoded(value):
        if isinstance(item, dict):
            if id(item) not in seen:
                seen.add(id(item))
                yield item
        elif isinstance(item, str) and "{" in item:
            for obj in json_objects(item):
                for sub in decoded(obj):
                    if isinstance(sub, dict) and id(sub) not in seen:
                        seen.add(id(sub))
                        yield sub


# ---------------------------------------------------------------------------------------------
# notion-get-self, notion-get-groups

def parse_self(response: Any) -> Optional[dict]:
    """{"user_id", "user_name", "user_type", "workspace_id", "workspace_name"} or None."""
    found: Dict[str, Optional[str]] = {"user_id": None, "user_name": None, "user_type": None,
                                       "workspace_id": None, "workspace_name": None}
    for obj in _all_dicts(response):
        user = obj.get("user") if isinstance(obj.get("user"), dict) else None
        workspace = obj.get("workspace") if isinstance(obj.get("workspace"), dict) else None
        if user:
            found["user_id"] = found["user_id"] or checks.normalize_id(str(user.get("id") or ""))
            found["user_name"] = found["user_name"] or user.get("name")
            found["user_type"] = found["user_type"] or user.get("type")
        if workspace:
            found["workspace_id"] = found["workspace_id"] or checks.normalize_id(str(workspace.get("id") or ""))
            found["workspace_name"] = found["workspace_name"] or workspace.get("name")
        for key, target in (("user_id", "user_id"), ("workspace_id", "workspace_id")):
            if not found[target] and isinstance(obj.get(key), str):
                found[target] = checks.normalize_id(obj[key])
    if not found["user_id"]:
        return None
    return found


def parse_groups(response: Any) -> List[dict]:
    """[{"id", "name"}] for every group object in the result."""
    groups: List[dict] = []
    seen = set()
    for obj in _all_dicts(response):
        ident = checks.normalize_id(str(obj.get("id") or ""))
        name = obj.get("name")
        if not ident or not isinstance(name, str) or ident in seen:
            continue
        kind = str(obj.get("type") or obj.get("object") or "group").lower()
        if "user" in kind or "person" in kind or "bot" in kind:
            continue
        seen.add(ident)
        groups.append({"id": ident, "name": name})
    return groups


# ---------------------------------------------------------------------------------------------
# A data source's schema

_TYPE_ALIASES = {
    "text": "rich_text", "richtext": "rich_text", "rich_text": "rich_text", "title": "title",
    "number": "number", "select": "select", "multi_select": "multi_select", "multiselect": "multi_select",
    "status": "status", "date": "date", "person": "people", "people": "people", "user": "people",
    "file": "files", "files": "files", "checkbox": "checkbox", "url": "url", "email": "email",
    "phone_number": "phone_number", "phone": "phone_number", "relation": "relation", "rollup": "rollup",
    "formula": "formula", "unique_id": "unique_id", "auto_increment_id": "unique_id",
    "created_time": "created_time", "created_by": "created_by", "last_edited_time": "last_edited_time",
    "last_edited_by": "last_edited_by", "verification": "verification", "button": "button", "place": "place",
    "location": "place",
}


def normalize_type(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    key = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _TYPE_ALIASES.get(key, key or None)


_STATUS_GROUPS = ("to_do", "in_progress", "complete", "current", "future")


def _names(options: Any) -> List[str]:
    names = []
    for option in options if isinstance(options, list) else []:
        if isinstance(option, dict) and isinstance(option.get("name"), str):
            names.append(option["name"])
        elif isinstance(option, str):
            names.append(option)
    return names


def _option_colors(spec: dict) -> Dict[str, str]:
    """The colour of each option of a select, by name: a statement that rewrites the list gives each option its colour again."""
    return {o["name"]: o["color"] for o in spec.get("options") or [] if isinstance(o, dict) and isinstance(o.get("name"), str) and isinstance(o.get("color"), str)} \
        if isinstance(spec.get("options"), list) else {}


def _option_names(spec: dict) -> Optional[List[str]]:
    """A select's, a multi-select's or a status's option names. A status's state has no
    ``options``: its options sit in ``groups`` (``to_do``, ``in_progress``, ``complete``,
    ``current``, ``future``), each a list of options (observed on 03-12-2026)."""
    for holder in (spec, spec.get(spec.get("type") or "") if isinstance(spec.get(spec.get("type") or ""), dict) else None):
        if not isinstance(holder, dict):
            continue
        if isinstance(holder.get("options"), list):
            return _names(holder["options"])
        groups = holder.get("groups")
        if isinstance(groups, dict):
            names: List[str] = []
            for group in list(_STATUS_GROUPS) + sorted(g for g in groups if g not in _STATUS_GROUPS):
                for name in _names(groups.get(group)):
                    if name not in names:
                        names.append(name)
            return names
    return None


def _relation_info(spec: dict) -> Tuple[Optional[str], Optional[bool]]:
    """(target data source id, two-way or not) when the schema says them. The state names the
    target ``dataSourceUrl`` (``collection://<uuid>``, 03-12-2026), and a two-way relation, on both
    of its sides, ``propertyUrl`` (``collectionProperty://<target data source>/<id of the paired
    property>``), which a one-way relation never carries. So a state that names the
    target says the direction too: ``propertyUrl`` present is two-way, absent is one-way. The other keys are read leniently."""
    holder = spec.get("relation") if isinstance(spec.get("relation"), dict) else spec
    target = None
    for key in ("dataSourceUrl", "data_source_id", "dataSourceId", "data_source_url", "collection", "collection_url", "target"):
        if isinstance(holder.get(key), str):
            target = checks.normalize_id(holder[key])
            if target:
                break
    two_way: Optional[bool] = None
    if isinstance(holder.get("dataSourceUrl"), str):
        two_way = bool(holder.get("propertyUrl"))
    kind = str(holder.get("type") or "").lower()
    if kind in ("dual_property", "dual", "two_way"):
        two_way = True
    elif kind in ("single_property", "single", "one_way"):
        two_way = False
    for key in ("dual_property", "synced_property_name", "synced_property_id", "dual"):
        if holder.get(key):
            two_way = True
    return target, two_way


def _looks_like_schema(obj: dict) -> bool:
    if not obj:
        return False
    specs = [v for v in obj.values() if isinstance(v, dict)]
    if len(specs) < max(1, len(obj) // 2):
        return False
    typed = [v for v in specs if normalize_type(v.get("type"))]
    return len(typed) >= max(1, len(specs) // 2) and any(normalize_type(v.get("type")) == "title" for v in typed)


# A fetched data source's tag reads ``<data-source url="{{collection://<uuid>}}">``: double braces,
# no name attribute (02-12-2026). The braces are optional here, for a create's result, unseen.
_DS_TAG = re.compile(r'<data-source\b[^>]*\burl="(?:\{\{)?collection://([0-9a-fA-F-]{32,36})(?:\}\})?"')


_DESCRIPTION = re.compile(r"^The description of this Data Source is: (.+)$", re.MULTILINE)
_LAYOUT = re.compile(r"<page-layout\b[^>]*>(.*?)</page-layout>", re.DOTALL)


def _presentation(found: List[str]) -> Dict[str, str]:
    """{"description", "page_layout"} a fetch of a database or a data source shows, each "" when it shows none. The description's line
    was observed on 24-12-2026; the layout's tag, there for a customized layout only, is as ``notion://docs/database-page-layouts`` words it."""
    out = {"description": "", "page_layout": ""}
    for text in found:
        if text.lstrip().startswith(("{", "[")):
            continue  # the result's envelope, whose text comes decoded after it
        for key, pattern in (("description", _DESCRIPTION), ("page_layout", _LAYOUT)):
            match = pattern.search(text.split("<views>", 1)[0] if key == "description" else text)
            out[key] = out[key] or (match.group(1).strip() if match else "")
    return out


def parse_schema(response: Any) -> Optional[dict]:
    """{"data_source_id", "title", "properties": {name: {"type", "options"?, "colors"?, "target"?, "two_way"?}}, "description", "page_layout"}
    for a fetched data source, or None when no schema with a title property is found. The id
    and the title come from the ``<data-source-state>`` JSON (``url``, ``name``), else from the
    ``<data-source>`` tag's address. A property's type reads ``text``, ``person``, ``file`` where
    the pack says ``rich_text``, ``people``, ``files``; a select's options sit in ``options``, a
    status's in ``groups``, a relation's target in ``dataSourceUrl`` (all observed, 03-12-2026),
    and its direction in ``propertyUrl``, present on a two-way relation only."""
    best: Optional[dict] = None
    best_holder: Optional[dict] = None
    for obj in _all_dicts(response):
        for key in ("schema", "properties"):
            candidate = obj.get(key)
            if isinstance(candidate, dict) and _looks_like_schema(candidate):
                if best is None or len(candidate) > len(best):
                    best, best_holder = candidate, obj
        if best is None and _looks_like_schema(obj):
            best, best_holder = obj, None
    if best is None:
        return None
    properties: Dict[str, dict] = {}
    for name, spec in best.items():
        if not isinstance(spec, dict):
            continue
        kind = normalize_type(spec.get("type"))
        entry: Dict[str, Any] = {"type": kind}
        options = _option_names(spec)
        if options is not None:
            entry["options"] = options
            colors = _option_colors(spec)
            if colors:
                entry["colors"] = colors
        if kind == "relation":
            target, two_way = _relation_info(spec)
            entry["target"] = target
            entry["two_way"] = two_way
        properties[str(spec.get("name") or name)] = entry
    data_source_id = None
    title = None
    if best_holder is not None:
        for key in ("data_source_id", "id", "url"):
            if isinstance(best_holder.get(key), str) and checks.normalize_id(best_holder[key]):
                data_source_id = checks.normalize_id(best_holder[key])
                break
        title = best_holder.get("name") or best_holder.get("title")
    if not data_source_id:
        for text in texts(response):
            match = _DS_TAG.search(text)
            if match:
                data_source_id = checks.normalize_id(match.group(1))
                break
    return dict({"data_source_id": data_source_id, "title": title if isinstance(title, str) else None,
                 "properties": properties}, **_presentation(texts(response)))


_DB_TAG = re.compile(r'<database\b[^>]*\burl="([^"]+)"')
_TAG_OPEN = re.compile(r"<(database|page)\b([^>]*)>")
_TEMPLATE = re.compile(r"<template\b([^>]*)>")
_VIEW = re.compile(r'<view\b[^>]*\burl="(?:\{\{)?view://([0-9a-fA-F-]{32,36})(?:\}\})?"[^>]*>(.*?)</view>', re.DOTALL)


def tag_attributes(attrs: str) -> Tuple[Dict[str, str], List[str]]:
    """(valued attributes, bare attributes) of a tag's attribute text: ``url="x" deleted`` gives
    ({"url": "x"}, ["deleted"]). A word inside a quoted value is never taken for a bare one."""
    valued = dict(re.findall(r'([A-Za-z_:-]+)="([^"]*)"', attrs or ""))
    rest = re.sub(r'([A-Za-z_:-]+)="[^"]*"', " ", attrs or "")
    bare = [w for w in re.findall(r"[A-Za-z_:-]+", rest) if w != "/"]
    return valued, bare


def _trashed(valued: Dict[str, str], bare: List[str]) -> bool:
    """``deleted`` as a bare attribute (observed), or ``deleted="true"`` (read leniently)."""
    return "deleted" in bare or str(valued.get("deleted", "")).lower() in ("true", "1", "deleted")


def page_tag(response: Any) -> Optional[dict]:
    """{"page_id", "deleted"} of the first ``<page ...>`` tag of a fetched page, or None. A page
    in the trash reads ``<page url="https://app.notion.com/p/<32 hex>" deleted>`` (02-12-2026)."""
    for text in texts(response):
        for match in _TAG_OPEN.finditer(text):
            if match.group(1) != "page":
                continue
            valued, bare = tag_attributes(match.group(2))
            ident = checks.normalize_id(valued.get("url") or "")
            if ident:
                return {"page_id": ident, "deleted": _trashed(valued, bare)}
            break
    return None


_PARENT_PAGE = re.compile(r'<parent-page\b[^>]*\burl="([^"]+)"')
_ABOVE_PAGE = re.compile(r'<(?:parent|ancestor-\d+)-page\b[^>]*\burl="([^"]+)"')


_WIKI_SOURCE = re.compile(r'<data-source\b[^>]*\bwiki="true"')


def parse_database(response: Any) -> Optional[dict]:
    """{"database_id", "deleted", "data_source_ids", "title", "parent_page_id", "above" (the pages it sits under, nearest first), "icon", "views":
    [{"view_id", "data_source_id", "name", "type", "every_row"}], "templates": [{"id", "name", "default"}], "description", "page_layout", "wiki" (whether it is a page turned into a wiki)} of a fetched database, or None when the
    result is not a database (its text starts with ``<database``; a page's content may hold a
    ``<database>`` tag of a child, which is not read here). Every id is 32 hex digits. A view
    whose ``dataSourceUrl`` is empty has no data source. The title is
    its data source's state ``name``; the parent page, its ``<ancestor-path>``'s ``<parent-page>``.
    Its icon, the tag's ``icon`` attribute, else its data source state's ``icon`` (both observed on
    02-12-2026: ``<database url=... inline="false" icon="🍋">`` and ``{"icon":"🍋","name":...}``; the
    envelope's title and prose then start with the emoji, the state's ``name`` does not); None
    when neither names one (a database with no icon has no attribute)."""
    for text in texts(response):
        body = text.lstrip()
        if not body.startswith("<database"):
            continue
        head = _TAG_OPEN.match(body)
        if not head or head.group(1) != "database":
            continue
        valued, bare = tag_attributes(head.group(2))
        database_id = checks.normalize_id(valued.get("url") or "")
        if not database_id:
            continue
        ancestors = body.split("<ancestor-path>", 1)[1].split("</ancestor-path>", 1)[0] if "<ancestor-path>" in body else ""
        parent = _PARENT_PAGE.search(ancestors)
        schema = parse_schema(body.split("<views>", 1)[0])
        sources = body.split("<data-sources>", 1)[1].split("</data-sources>", 1)[0] if "<data-sources>" in body else ""
        data_source_ids: List[str] = []
        for match in _DS_TAG.finditer(sources):
            ident = checks.normalize_id(match.group(1))
            if ident and ident not in data_source_ids:
                data_source_ids.append(ident)
        views: List[dict] = []
        for match in _VIEW.finditer(body.split("<views>", 1)[1] if "<views>" in body else ""):
            spec: Dict[str, Any] = {}
            for obj in json_objects(match.group(2)):
                spec = obj
                break
            views.append({"view_id": checks.normalize_id(match.group(1)),
                          "data_source_id": checks.normalize_id(str(spec.get("dataSourceUrl") or "")),
                          "name": spec.get("name") if isinstance(spec.get("name"), str) else None,
                          "type": spec.get("type") if isinstance(spec.get("type"), str) else None,
                          "body": {k: spec[k] for k in _VIEW_BODY_KEYS if k in spec},
                          "every_row": _every_row(spec)})
        templates = []
        for match in _TEMPLATE.finditer(sources):  # listed in the database's fetch, not in its data source's own
            attrs, _bare = tag_attributes(match.group(1))
            templates.append({"id": checks.normalize_id(attrs.get("id") or attrs.get("url") or ""), "name": html.unescape(attrs.get("name") or ""),
                              "default": attrs.get("default") == "true"})
        return {"database_id": database_id, "deleted": _trashed(valued, bare), "templates": templates, **_presentation([body]),
                "data_source_ids": data_source_ids, "views": views, "title": (schema or {}).get("title"), "wiki": bool(_WIKI_SOURCE.search(sources)),
                "parent_page_id": checks.normalize_id(parent.group(1)) if parent else None,
                "above": [i for i in (checks.normalize_id(m.group(1)) for m in _ABOVE_PAGE.finditer(ancestors)) if i],
                "icon": valued.get("icon") or _state_icon(sources) or None}
    return None


def _every_row(spec: dict) -> bool:
    """Whether a view gives every row of its base: a table or a list with no filter of either kind (``simpleFilters``, ``advancedFilter``;
    read on a wiki on 28-12-2026) and no groups, one of which may be hidden. What cannot be read is no proof."""
    return (spec.get("type") in ("table", "list") and not spec.get("groupBy")
            and not any(value for key, value in spec.items() if "filter" in key.lower() and not isinstance(value, str)))


def _state_icon(text: str) -> Optional[str]:
    """The ``icon`` of the first ``<data-source-state>`` JSON in a text, or None."""
    for obj in json_objects(text.split("<data-source-state>", 1)[1] if "<data-source-state>" in text else ""):
        return _icon_value(obj.get("icon"))
    return None


def _icon_value(icon: Any) -> Optional[str]:
    """An icon as the plugin compares it: the emoji itself. Notion's hosted fetch gives a page's
    icon as an object, ``{"type": "emoji", "emoji": "..."}`` (observed on
    03-12-2026; the REST page object has the same shape: https://developers.notion.com/reference/page,
    "icon"); a string is read as is. An icon of another type (external, file, custom emoji, a
    Notion icon) is returned as its url or name, so that it differs from the pack's emoji instead
    of reading as no icon."""
    if isinstance(icon, str):
        return (checks.icon_key(icon) or icon) if icon.strip() else None
    if isinstance(icon, dict):
        kind = icon.get("type")
        if isinstance(icon.get("emoji"), str) and icon["emoji"].strip():
            return icon["emoji"]
        inner = icon.get(kind) if isinstance(kind, str) else None
        if kind == "icon" and isinstance(inner, dict) and isinstance(inner.get("name"), str) and inner["name"].strip():
            # Packs 3.0.5: a native icon, read back as the packs write it (its colour gray when Notion omits it).
            return "icons/%s_%s" % (inner["name"].strip(), str(inner.get("color") or "gray").strip())
        if kind == "external" and isinstance(inner, dict) and checks.native_icon(checks.icon_key(str(inner.get("url") or ""))):
            return checks.icon_key(str(inner["url"]))
        if isinstance(inner, dict):
            for key in ("url", "name", "id"):
                if isinstance(inner.get(key), str) and inner[key].strip():
                    return inner[key]
        if isinstance(kind, str) and kind != "emoji":
            return kind
    return None


_ICON_METADATA = re.compile(r"<iconMetadata>\s*(.*?)\s*</iconMetadata>", re.S)


def page_icon(response: Any) -> Tuple[bool, Optional[str]]:
    """(known, icon) of a fetched page or row. Notion's fetch gives a page's icon in three places,
    all read: a top-level ``icon`` (null when it has none, "A null cover or icon means none; an
    omitted one means unavailable, not absent": notion-fetch's description, read 03-12-2026; an
    object ``{"type": "emoji", "emoji": "..."}`` when set, as observed on
    03-12-2026: a string is read too), the ``<page ... icon="...">`` attribute, and the
    ``<iconMetadata>`` JSON of the page's text. The first that names an icon wins; a top-level
    null with no other place naming one is "none". A result naming none of the three is not
    known: (False, None). A fetched database's icon is ``parse_database``'s."""
    top = _top_result(response)
    known = False
    if isinstance(top, dict) and "icon" in top:
        known = True
        found = _icon_value(top.get("icon"))
        if found:
            return True, found
    for text in texts(response):
        for match in _TAG_OPEN.finditer(text):
            if match.group(1) != "page":
                continue
            valued, _bare = tag_attributes(match.group(2))
            if "icon" in valued:
                known = True
                if valued["icon"]:
                    return True, valued["icon"]
            break
        meta = _ICON_METADATA.search(text)
        if meta:
            for obj in json_objects(meta.group(1)):
                known = True
                found = _icon_value(obj)
                if found:
                    return True, found
    return known, None


# What a view's body says of its rows: read by lib/viewdsl.py.
_VIEW_BODY_KEYS = ("type", "name", "advancedFilter", "simpleFilters", "sorts", "groupBy", "calendarBy", "timelineBy")


def view_bodies(response: Any) -> List[dict]:
    """The JSON bodies of the views in a result: a create-view's or update-view's ``{"result":
    "Created view ... <view url=\"view://...\">{json}</view>"}`` (03-12-2026), or a database's
    ``<views>``; each with its ``view_id``."""
    out: List[dict] = []
    for text in texts(response):
        for match in _VIEW.finditer(text):
            for obj in json_objects(match.group(2)):
                out.append(dict({k: obj[k] for k in _VIEW_BODY_KEYS if k in obj}, view_id=checks.normalize_id(match.group(1)),
                                dataSourceUrl=obj.get("dataSourceUrl")))
                break
        if out:
            break
    return out


_CHILD_DATABASE = re.compile(r'<database\b([^>]*)>([^<]*)</database>')


def parse_child_databases(response: Any) -> List[dict]:
    """[{"name", "database_id", "data_source_id"}] of the databases a fetched page lists in its
    content: ``<database url="https://app.notion.com/p/<hex32>" data-source-url="collection://<uuid>"
    inline="false">Title</database>``. The page's own text only: a fetched
    database (whose text starts ``<database``) gives none."""
    found: List[dict] = []
    for text in texts(response):
        if text.lstrip().startswith("<database") or "<page" not in text:
            continue
        content = text.split("<content>", 1)[1].split("</content>", 1)[0] if "<content>" in text else ""
        for match in _CHILD_DATABASE.finditer(content):
            valued, _bare = tag_attributes(match.group(1))
            database_id = checks.normalize_id(valued.get("url") or "")
            if not database_id:
                continue
            found.append({"name": match.group(2).strip(), "database_id": database_id,
                          "data_source_id": checks.normalize_id(valued.get("data-source-url") or ""),
                          "icon": valued.get("icon") or None})
        if found:
            break
    return found


_CHILD_PAGE = re.compile(r'<page\s+url="([^"]+)"[^>]*>([^<]*)</page>')


def parse_child_pages(response: Any) -> List[Tuple[str, str]]:
    """[(title, page id)] of the pages a fetched page lists in its content: ``<page url="https://app.notion.com/p/<hex32>">Title</page>``."""
    for text in texts(response):  # the result's envelope first, whose text is still encoded, then that text
        if text.lstrip().startswith("<database") or "<content>" not in text:
            continue
        content = text.split("<content>", 1)[1].split("</content>", 1)[0]
        found = [(html.unescape(title).strip(), ident) for url, title in _CHILD_PAGE.findall(content) for ident in [checks.normalize_id(url)] if ident]
        if found:
            return found
    return []


def page_content(response: Any) -> Optional[str]:
    """The text inside a fetched page's ``<content>`` (« » for a page the fetch shows blank, ``<blank-page>``), or None when the
    response is no page. Packs 3.0.5: the build reads a container's first block (its callout) from it."""
    for text in texts(response):
        if text.lstrip().startswith("<database") or "<page" not in text:
            continue
        if "<content>" in text:
            return text.split("<content>", 1)[1].split("</content>", 1)[0]
        return ""
    return None


def own_view_ids(database: Optional[dict], data_source_id: Any) -> List[str]:
    """The ids of the views of a fetched database (``parse_database``) that show its own data
    source ``data_source_id``: the views whose rows are that database's rows. A view of another
    data source, or of none, is left out, so that the rows it returns are never filed here."""
    ds = checks.normalize_id(str(data_source_id or ""))
    if not database or not ds:
        return []
    return [v["view_id"] for v in database.get("views") or [] if v.get("view_id") and v.get("data_source_id") == ds]


def _top_result(response: Any) -> Optional[dict]:
    """The result's own JSON object (not a content block wrapping it), or None."""
    for item in decoded(response):
        if isinstance(item, dict) and not (set(item) <= {"type", "text"}):
            return item
    return None


def is_async_task(tool_input: Any, response: Any) -> bool:
    """Whether a ``notion-create-pages`` or ``notion-update-page`` call ran in the background, so
    that its result holds a task and no page: ``allow_async: true`` in its input, or a task as
    the result. Observed (03-12-2026): ``{"object": "async_task", "id": "task_<hex32>", "status":
    "queued", ...}``, against ``{"pages": [...]}`` or ``{"page_id"}`` when synchronous. A result of
    another shape counts as a task when it names one anywhere (fail closed)."""
    if isinstance(tool_input, dict) and tool_input.get("allow_async") is True:
        return True
    top = _top_result(response)
    if top is not None:
        if top.get("object") == "async_task" or "async_task" in top or "task_id" in top or str(top.get("id") or "").startswith("task_"):
            return True
        if isinstance(top.get("pages"), list) or "page_id" in top:
            return False
    for item in decoded(response):
        if isinstance(item, dict) and ("async_task" in item or "task_id" in item or item.get("object") == "async_task"):
            return True
        if isinstance(item, str) and ("async_task" in item or '"task_id"' in item):
            return True
    return False


def created_pages(response: Any) -> Optional[List[Optional[str]]]:
    """The page ids of a synchronous ``notion-create-pages`` result, in the order sent:
    ``{"pages": [{"id", "url", "properties"}]}``, one entry per page sent, in that order
    (03-12-2026). None when the result holds no such list; an entry with no readable id gives
    None at its place."""
    top = _top_result(response)
    pages = top.get("pages") if isinstance(top, dict) else None
    if not isinstance(pages, list):
        return None
    out: List[Optional[str]] = []
    for entry in pages:
        ident = None
        if isinstance(entry, dict):
            ident = checks.normalize_id(str(entry.get("id") or "")) or checks.normalize_id(str(entry.get("url") or ""))
        out.append(ident)
    return out


def parse_created_database(response: Any) -> Optional[dict]:
    """{"database_id", "data_source_id"} of a database ``notion-create-database`` made, or None.
    Observed (03-12-2026): ``{"result": "Created database: <database url=\\"{{https://app.notion.com/p/
    <hex32>}}\\" inline=\\"false\\">...<data-sources><data-source url=\\"{{collection://<uuid>}}\\">..."}``:
    the database id in the leading ``<database url>`` tag, the data source id in the first
    ``<data-source url>`` tag after it. A text with no ``<data-source>`` tag gives None: an
    address found elsewhere (a relation's target, a child database in a page) is never taken
    for the new data source."""
    for text in texts(response):
        start = text.find("<database")
        if start < 0:
            continue
        body = text[start:]
        head = _TAG_OPEN.match(body)
        source = _DS_TAG.search(body)
        if not head or head.group(1) != "database" or not source:
            continue
        valued, _bare = tag_attributes(head.group(2))
        return {"database_id": checks.normalize_id(valued.get("url") or ""), "data_source_id": checks.normalize_id(source.group(1))}
    return None


# ---------------------------------------------------------------------------------------------
# The settings page, the rows of a query, a page's id

def parse_settings(response: Any) -> Optional[dict]:
    """The ``abrain_settings`` object of a fetched settings page, or None."""
    for text in texts(response):
        if SETTINGS_KEY not in text:
            continue
        for obj in json_objects(text):
            if SETTINGS_KEY in obj:
                return obj
    for obj in _all_dicts(response):
        if SETTINGS_KEY in obj:
            return obj
    return None


_PAGE_TAG = re.compile(r'<page\b[^>]*\burl="([^"]+)"')


def fetched_page_id(response: Any) -> Optional[str]:
    """The id of the page a fetch returned (its first ``<page url>`` tag, else its ``url``)."""
    for text in texts(response):
        match = _PAGE_TAG.search(text)
        if match:
            return checks.normalize_id(match.group(1))
    for obj in _all_dicts(response):
        if isinstance(obj.get("url"), str) and checks.normalize_id(obj["url"]):
            return checks.normalize_id(obj["url"])
    return None


_PARENT_DS = re.compile(r'<parent-data-source\b[^>]*\burl="collection://([0-9a-fA-F-]{32,36})"')
_PROPERTIES = re.compile(r"<properties>\s*(\{.*?\})\s*</properties>", re.DOTALL)


def fetched_row(response: Any) -> Optional[dict]:
    """{"page_id", "data_source_id", "properties", "content", "deleted"} of a fetched database
    row: the first ``<page>`` tag, the parent data source of its ``<ancestor-path>`` and its
    ``<properties>`` JSON, read before its ``<content>``; ``deleted`` when the tag says the page
    is in the trash."""
    for text in texts(response):
        if "<properties>" not in text:
            continue
        head, _, body = text.partition("<content>")
        page = _PAGE_TAG.search(head)
        props = _PROPERTIES.search(head)
        if not page or not props:
            continue
        try:
            properties = json.loads(props.group(1))
        except ValueError:
            continue
        ancestors = head.split("<ancestor-path>", 1)[1].split("</ancestor-path>", 1)[0] if "<ancestor-path>" in head else ""
        parent = _PARENT_DS.search(ancestors)
        tag = page_tag(head) or {}
        return {"page_id": checks.normalize_id(page.group(1)),
                "data_source_id": checks.normalize_id(parent.group(1)) if parent else None,
                "properties": properties if isinstance(properties, dict) else {},
                "content": body.split("</content>", 1)[0],
                "deleted": bool(tag.get("deleted"))}
    return None


def parse_rows(response: Any) -> Tuple[List[Tuple[str, dict]], Optional[bool]]:
    """([(page id, properties)], has_more) of a ``notion-query-data-sources`` result. Observed
    (02-12-2026): ``{"results": [...], "has_more"}``, plus ``next_cursor`` in view mode and
    ``data_source_ids`` in SQL mode. A row of the rows and view modes holds its properties and
    ``url`` (``https://app.notion.com/p/<32 hex>``); an SQL row also holds ``id`` (the dashed
    page id), ``createdTime``, and a ``url`` without ``/p/``. Those keys are never properties."""
    rows: List[Tuple[str, dict]] = []
    seen = set()
    has_more: Optional[bool] = None
    for obj in _all_dicts(response):
        if isinstance(obj.get("has_more"), bool):
            has_more = bool(has_more) or obj["has_more"]
            continue
        page_id = None
        for key in ("url", "page_url", "id", "page_id"):
            if isinstance(obj.get(key), str):
                page_id = checks.normalize_id(obj[key])
                if page_id:
                    break
        if not page_id or page_id in seen:
            continue
        props = obj.get("properties") if isinstance(obj.get("properties"), dict) else {
            k: v for k, v in obj.items() if k not in ("url", "page_url", "id", "page_id", "createdTime", "lastEditedTime", "object", "parent")}
        if not props:
            continue
        seen.add(page_id)
        rows.append((page_id, props))
    return rows, has_more


_DRIVE = re.compile(r"https://(?:drive|docs)\.google\.com/[^\s)\]\"'<>]+")


def drive_links(value: Any) -> List[str]:
    """Google Drive and Google Docs addresses in a value (text, list or dict), in order, once."""
    found: List[str] = []
    for text in texts(value):
        for match in _DRIVE.finditer(text):
            link = match.group(0).rstrip(".,;")
            if link not in found:
                found.append(link)
    return found
