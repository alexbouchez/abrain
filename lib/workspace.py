"""abrain: the deterministic part of the commands, as pure functions.

The commands' skills orchestrate; the hooks (``hooks/command.py`` through ``lib/runs.py``) call
these functions on what the session's Notion tools returned, and give the result back to the
session. Standard library only, Python 3.9 and later. Nothing here calls Notion; the only file
writes are ``write_binding`` and ``write_text``, which the hooks call outside a dry run.

What it holds
-------------
- **The settings page** of a workspace (``settings_markdown``, ``merge_settings``): a short list
  for people and one JSON block, ``{"abrain_settings": 1, ...}``, which ``/abrain:connect`` reads
  (``notionread.parse_settings``). Its keys: ``pack``, ``pack_version``, ``modules``,
  ``perimeter``, ``workspace_id``, ``workspace_name``, ``owner_user_id``, ``company_group_id``,
  ``company_group_name``, ``group_ids``, ``catch_all`` (``database``, ``row``, ``page_id``),
  ``sensitive_values``, ``databases`` (name -> ``database_id``, ``data_source_id``,
  ``view_ids``, ``kind``, ``module``), ``pages`` (``readme``, ``wiki`` -> ``page_id``,
  ``data_source_id``), ``parent_page_id`` (the page the databases were built under), and, when it holds
  one, ``marketplace`` (the name of the plugin catalogue abrain is installed from, which ``/abrain:setup``
  writes into a repository's ``enabledPlugins``). Every id is
  read from what Notion returned; no address is kept, since none names its
  workspace. ``view_ids`` are the database's own views, read from a fetch of the database
  (``notionread.own_view_ids``): a query of one of them is a query of that database's rows.
- **The binding** of a connection (``compose_binding``, ``binding_problems``, ``write_binding``):
  the settings, plus the connection's own Notion user (``notion-get-self``) and the Agents
  registry's rows, in the shape ``lib/checks.py`` documents. One file per connection,
  ``<connection>.json``, whose ``connection`` is the file's name.
- **The page structure and the templates** (``attach_page_structure``, ``page_headings``,
  ``template_steps``, ``template_problems``): since packs 3.0.0 (memory model v3) a hub's template as the
  ordered steps that make it (« Compiled truth », the « + Log evidence » button, the ③ views, then
  three views at the bottom), the v2 headings existing hubs keep (① to ④, ``page_headings``), and the properties a person
  hides on the page layout (``hand_steps``).
- **Memory model v3** (packs 3.0.0, the single source of the v3 schema): the zones, bases, wikis, teamspaces,
  container, hub template, cockpits, GBrain's edges and fields, the carry sets (``carry_sets``), the contract's
  renames (``contract_renames``), their validation (``v3_problems``) and the dry render of a workspace's build
  (``structure_plan``, ``structure_render``; ``python3 lib/workspace.py render company``).
- **The diff** of a pack database against a live data source (``diff_database``), which
  ``/abrain:doctor`` prints and which build-workspace, module and add-entity-type turn into the
  statements that add what is missing (``create_statement``, ``relation_statements``).
- **The rows' audit** (``audit_rows``): required fields missing, Sensitive rows open to a group,
  rows filed under the catch-all.
- **The abrain lines** of a repository (``instruction_file``, ``abrain_block``, ``place_block``), its
  committed settings (``repository_settings``: automatic memory off, abrain enabled) and its Agents
  registry row (``registry_row``).
- **What ``/abrain:open`` widens** (``open_selection``).
"""

from __future__ import annotations

import copy
import datetime
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from . import checks, rights  # type: ignore
    from . import session  # type: ignore
    from . import viewdsl  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import rights  # type: ignore
    import session  # type: ignore
    import viewdsl  # type: ignore

SETTINGS_KEY = "abrain_settings"
SETTINGS_VERSION = 1
SETTINGS_TITLE = "abrain settings"
README_TITLE = "How we use Notion (abrain)"


def owner_only_projects(binding: Optional[dict]) -> List[str]:
    """The projects of one workspace whose rows stay with its owner, which ``/abrain:open`` leaves
    private: the list its settings page gives under ``owner_only_projects``. The plugin names none."""
    return [str(n).strip() for n in (binding or {}).get("owner_only_projects") or [] if str(n).strip()]

_AUTO_TYPES = {"formula", "rollup", "created_time", "created_by", "last_edited_time", "last_edited_by"}
_SIMPLE_DDL = {"title": "TITLE", "rich_text": "RICH_TEXT", "date": "DATE", "people": "PEOPLE", "checkbox": "CHECKBOX",
               "url": "URL", "email": "EMAIL", "phone_number": "PHONE_NUMBER", "files": "FILES", "number": "NUMBER",
               "created_time": "CREATED_TIME"}  # Created by has no DDL: made in the app
_PREFIX = re.compile(r"^[A-Za-z][A-Za-z0-9-]{1,9}$")


def today() -> str:
    return datetime.date.today().isoformat()


def _q(name: str) -> str:
    return '"%s"' % str(name).replace('"', '""')


def _o(value: str) -> str:
    return "'%s'" % str(value).replace("'", "''")


def dashed(ident: Any) -> Optional[str]:
    """An id in Notion's printed form, 8-4-4-4-12, whatever form it was read in; None if no id."""
    raw = checks.normalize_id(str(ident or ""))
    if not raw:
        return None
    return "%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:])


def snake(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_") or "property"


# ---------------------------------------------------------------------------------------------
# Packs

def resolved_pack(pack_name: str, modules: Optional[Iterable[str]], packs: Dict[str, dict], as_declared: bool = False) -> dict:
    """The pack resolved with its page structure and v3 parts; its contract applied when it says so (``checks.contracted``),
    unless ``as_declared`` asks for the pack file's own names."""
    if pack_name not in packs:
        raise checks.PackError("no pack named %r (packs: %s)" % (pack_name, ", ".join(sorted(packs))))
    resolved = checks.resolve_pack(packs[pack_name], list(modules) if modules is not None else None, packs, as_declared=as_declared)
    return attach_page_structure(resolved, packs[pack_name], packs, as_declared=as_declared)


# ---------------------------------------------------------------------------------------------
# The pack's parts ``checks.resolve_pack`` does not keep: the v2 page structure and, since packs 3.0.0, memory model v3
#
# ``checks.resolve_pack`` keeps a fixed list of a database's keys, so the rest is read from the pack itself and set on
# the resolved pack here. Every caller of the commands takes its resolved pack from ``resolved_pack``; a caller of
# ``checks.resolve_pack`` directly does not see them.
#
# Memory model v3 (packs 3.0.0): the packs are the single
# source of the v3 schema, and scripts read it from here, restating nothing:
# - on each database: ``zone``, ``fate`` (new, renamed, kept), ``verification`` (days, set in the app), ``carry``
#   (what the rows moved into it bring from their source), ``gbrain`` (GBrain's type and field mapping), ``placed``,
#   ``teamspace``, ``note``; a property may be ``hidden`` (on the page layout), ``carried`` (kept for the import's
#   rows, renamed by the contract), ``since`` ("3.0.0": added to a database that exists) and ``ai_autofill``;
# - on the pack: ``zones``, ``teamspaces``, ``wikis`` (with ``wiki_properties``), ``hub_template``, ``cockpits``,
#   ``link_types`` and ``own_verbs`` (GBrain's edges), ``gbrain`` (its frontmatter keys left out),
#   ``kept_by_agents`` (the label of what agents alone keep, ``lib/labels.py``), ``emptied`` (Products and Tools, emptied into Concepts), ``contract`` (the « Imported <name> » renames),
#   and the container's ``title``, ``formerly`` and ``fate`` on ``parent_page``.
# ``v3_problems`` validates them; ``template_steps`` makes a hub's template; ``carry_sets`` and ``contract_renames``
# give the mover's and the contract's maps; ``structure_plan`` and ``structure_render`` give the dry render of a
# workspace's build from the packs.

V3_DATABASE_KEYS = ("zone", "fate", "verification", "carry", "in_place", "gbrain", "placed", "teamspace", "note", "unlinked",
                    "container")
V3_PACK_KEYS = ("zones", "teamspaces", "wikis", "wiki_properties", "hub_template", "cockpits", "link_types", "own_verbs", "gbrain",
                "emptied", "closed", "contract", "containers", "kept_by_agents")
FATES = ("new", "renamed", "kept")
COMPILED_TRUTH_BYTES = 2048  # of the compiled-truth section's text


def attach_page_structure(resolved: dict, pack: dict, packs: Optional[Dict[str, dict]] = None, as_declared: bool = False) -> dict:
    """``resolved`` with the pack's page structure, each database's template and hidden properties, and the v3 parts
    set (the pack's ``extends`` merged first, as ``checks.resolve_pack`` does)."""
    merged = checks._merge_extends(pack, packs)
    if not as_declared:
        merged = checks.contracted(merged)  # the names the live workspaces read once the contract is applied
    raw = {d.get("name"): d for d in merged.get("databases") or [] if isinstance(d, dict)}
    for name, db in resolved["databases"].items():
        entry = raw.get(name) or {}
        template = entry.get("template")
        db["template"] = copy.deepcopy(template) if isinstance(template, dict) else None
        # The relations earlier packs left on the hubs' pages: only a workspace that ran an import, or is older than its module, may have them.
        db["hidden_on_pages"] = [str(p) for p in entry.get("hidden_on_pages") or []] if session.IMPORT in resolved["modules_on"] or as_declared else []
        for key in V3_DATABASE_KEYS:
            db[key] = copy.deepcopy(entry.get(key))
    structure = merged.get("page_structure")
    resolved["page_structure"] = {
        "sections": [dict(s) for s in (structure or {}).get("sections") or [] if isinstance(s, dict)],
        "history_line": str((structure or {}).get("history_line") or ""),
        # The history pages that hold an entity's ④ lines (2.2.0), as the guard reads them.
        "history_page": checks.history_page(resolved),
    }
    for key in V3_PACK_KEYS:
        resolved[key] = copy.deepcopy(merged.get(key))
    resolved["wikis"] = _resolve_wikis(merged)
    return resolved


def _resolve_wikis(pack: dict) -> List[dict]:
    """The pack's wikis, each with its properties: the pack's ``wiki_properties`` then its own, by name."""
    common = [dict(p) for p in pack.get("wiki_properties") or [] if isinstance(p, dict)]
    out = []
    for raw in pack.get("wikis") or []:
        if not isinstance(raw, dict):
            continue
        wiki = copy.deepcopy(raw)
        props: Dict[str, dict] = {}
        if wiki.get("fate") in FATES:
            for spec in common + [dict(p) for p in raw.get("properties") or [] if isinstance(p, dict)]:
                props[spec["name"]] = spec
        wiki["properties"] = props
        out.append(wiki)
    return out


def wiki_columns(resolved: dict, name: str, live: dict, ids: Dict[str, dict]) -> Tuple[List[str], List[str]]:
    """(the statements that add to a wiki the properties and the options a pack added since it was made, their ``since``; what a
    person has to settle first: a property of that name and another type, or one no statement can add) for the wiki ``name``, whose
    live schema is ``live``. The wiki's other properties are added by hand, as before."""
    wiki = next((w for w in resolved.get("wikis") or [] if w["name"] == name), None) or {}
    props = {p: dict(s, active=True, active_values=list(s.get("values") or [])) for p, s in (wiki.get("properties") or {}).items() if s.get("since")}
    found = [f for f in diff_database({"name": name, "title": None, "properties": props}, live, ids) if f["property"] in props]
    blocked = [f["detail"] for f in found if f["kind"] == "type"]
    blocked += ["%s, and the data source it points at is not recorded" % f["detail"] for f in found if f["kind"] == "missing" and not f.get("statement")]
    blocked += ["%s points at another data source than this workspace's %s" % (f["property"], props[f["property"]]["to"])
                for f in found if f["kind"] == "relation-target"]
    unread = [p for p, s in props.items() if s["type"] == "select" and s["active_values"]
              and (live.get("properties") or {}).get(p, {}).get("type") == "select" and live["properties"][p].get("options") is None]
    blocked += ["the options of %s were not read, and a statement would remove the ones it does not name" % p for p in unread]
    return [f["statement"] for f in found if f.get("statement")], blocked


# The colours Notion's DDL takes for an option (the notion-update-data-source tool description).
_OPTION_COLORS = ("default", "gray", "brown", "orange", "yellow", "green", "blue", "purple", "pink", "red")

SECTION_KEYS = ("current", "knowledge", "around", "history")


def page_headings(resolved: dict) -> List[str]:
    """The four headings of an entity's page in memory model v2, in order: ① Current state, ② Knowledge, ③ Related,
    ④ History (empty when the pack gives no page structure). Packs 3.0.0 keep them as the v2 blocks existing hubs hold
    until a person migrates them; a new hub's template is ``hub_template`` (``template_steps``)."""
    sections = (resolved.get("page_structure") or {}).get("sections") or []
    by_key = {s.get("key"): s.get("heading") for s in sections}
    return [by_key[k] for k in SECTION_KEYS if by_key.get(k)] if all(by_key.get(k) for k in SECTION_KEYS) else []


def templated_databases(resolved: dict) -> List[str]:
    """The active databases that carry a page template (the hubs), in build order."""
    return [n for n in build_order(resolved) if resolved["databases"][n].get("template")]


def _this_page_any(relations: List[str], extra: Optional[str] = None, sort: Optional[str] = None) -> str:
    """A view's configure filtered on the page itself through any of ``relations`` (an OR when there are several), with an
    ``extra`` condition and a ``sort`` directive."""
    leaves = ['"%s" = "%s"' % (r, viewdsl.THIS_PAGE) for r in relations]
    condition = leaves[0] if len(leaves) == 1 else "(%s)" % " OR ".join(leaves)
    if extra:
        condition = "%s AND %s" % (condition, extra)
    return "FILTER %s%s" % (condition, ("; " + sort) if sort else "")


def relations_to(db: dict, target: str) -> List[str]:
    """The active relations of ``db`` (a resolved database or a wiki) that point at ``target``, declared ones only."""
    return [n for n, s in (db.get("properties") or {}).items()
            if s.get("type") == "relation" and s.get("to") == target and not s.get("generated") and s.get("active", True)]


def hub_views(resolved: dict, db_name: str) -> List[dict]:
    """The three views at the bottom of a hub, each ``{"heading", "views": [{"database" or
    "wiki", "relations", "configure"}], "note"}``: a view of each source with a relation to the hub, filtered on the page
    itself. A heading none of whose sources relates to the hub keeps an empty list and its note."""
    template = resolved.get("hub_template") or {}
    out = []
    for spec in template.get("views") or []:
        views = []
        for source in spec.get("sources") or []:
            if source == "wikis":
                for wiki in resolved.get("wikis") or []:
                    if wiki.get("fate") not in FATES:
                        continue
                    relations = relations_to(wiki, db_name)
                    if relations:
                        views.append({"wiki": wiki["name"], "relations": relations, "configure": _this_page_any(relations, sort=spec.get("sort"))})
                continue
            target = resolved["databases"].get(source)
            if target is None or not target.get("active"):
                continue
            relations = relations_to(target, db_name)
            if relations:
                extra = (spec.get("filters") or {}).get(source)
                views.append({"database": source, "relations": relations, "configure": _this_page_any(relations, extra, spec.get("sort"))})
        out.append({"heading": spec.get("heading"), "views": views, "note": spec.get("note")})
    return out


def template_steps(resolved: dict, db_name: str) -> List[dict]:
    """The ordered steps that make a hub's page template (memory model v3:
    ``notion-create-pages`` with ``as_template`` on the data source, each text with ``notion-update-page``
    ``insert_content`` at the end, each linked view with ``notion-create-view`` whose ``parent_page_id`` is the template).
    Each step is ``{"kind": "content", "markdown"}``, ``{"kind": "app", "what", "in_app"}`` (the « + Log evidence »
    button, made in the app) or ``{"kind": "view", "heading", "database" (or "wiki"), "relation" or "relations",
    "configure"}``; a view's ``configure`` holds ``viewdsl.THIS_PAGE`` for the template's own id. In order: « Compiled
    truth » and its line, the button and its line, the ③ heading and its line, the existing ③ views each under its
    sub-heading, then the three views at the bottom. No relation property of a template is filled. An
    empty list: no template, or a pack without ``hub_template``."""
    db = resolved["databases"].get(db_name) or {}
    template = db.get("template")
    hub = resolved.get("hub_template") or {}
    if not template or not db.get("active") or not hub:
        return []
    truth, related, button = hub.get("compiled_truth") or {}, hub.get("related") or {}, hub.get("button") or {}
    steps = [{"kind": "content", "markdown": "## %s\n%s" % (truth.get("heading"), truth.get("line") or "")},
             {"kind": "app", "what": "button %s" % button.get("label"), "in_app": button.get("in_app")},
             {"kind": "content", "markdown": hub.get("evidence_line") or ""},
             {"kind": "content", "markdown": "## %s\n%s" % (related.get("heading"), related.get("line") or "")}]
    for view in template.get("around") or []:
        relations = list(view.get("relations") or [view.get("relation")])
        steps.append({"kind": "content", "markdown": "### %s" % view["heading"]})
        step = {"kind": "view", "heading": view["heading"], "database": view["database"], "configure": _this_page_any(relations)}
        step.update({"relation": relations[0]} if len(relations) == 1 else {"relations": relations})
        steps.append(step)
    for part in hub_views(resolved, db_name):
        if not part["views"]:
            continue
        steps.append({"kind": "content", "markdown": "### %s" % part["heading"]})
        for view in part["views"]:
            step = {"kind": "view", "heading": part["heading"], "configure": view["configure"]}
            step.update({"wiki": view["wiki"]} if "wiki" in view else {"database": view["database"]})
            step.update({"relation": view["relations"][0]} if len(view["relations"]) == 1 else {"relations": view["relations"]})
            steps.append(step)
    return steps


def template_problems(resolved: dict) -> List[str]:
    """What is wrong with the hub templates of a resolved pack (every offered module on): no ``hub_template`` or one
    missing its compiled truth (heading, line, the 2,048-byte bound), its button or its ③ part; a template on a
    database that is not a hub, with no title or no ③ view; a ③ view whose database is not in the pack or whose
    relation is not a property of that database pointing back at the hub; a view at the bottom whose source the pack does
    not declare. A relation of a database the module switched off is not judged."""
    problems = []
    name_ = resolved["name"]
    templated = [n for n, d in resolved["databases"].items() if d.get("template")]
    hub = resolved.get("hub_template") or {}
    if templated:
        truth = hub.get("compiled_truth") or {}
        if not str(truth.get("heading") or "").strip() or not str(truth.get("line") or "").strip():
            problems.append("pack %s: the hub template's compiled truth has no heading or no line" % name_)
        if truth.get("max_bytes") != COMPILED_TRUTH_BYTES:
            problems.append("pack %s: the compiled truth's bound is %r bytes, not %d" % (name_, truth.get("max_bytes"), COMPILED_TRUTH_BYTES))
        if not (hub.get("button") or {}).get("label") or not (hub.get("button") or {}).get("in_app"):
            problems.append("pack %s: the hub template's « Log evidence » button has no label or no app step" % name_)
        if (hub.get("button") or {}).get("database") not in resolved["databases"]:
            problems.append("pack %s: the hub template's button adds to %r, which the pack does not declare" % (name_, (hub.get("button") or {}).get("database")))
        if not str((hub.get("related") or {}).get("heading") or "").strip() or not str((hub.get("related") or {}).get("line") or "").strip():
            problems.append("pack %s: the hub template's ③ part has no heading or no line" % name_)
        if not str(hub.get("evidence_line") or "").strip():
            problems.append("pack %s: the hub template has no line under its button" % name_)
        replaces = hub.get("replaces") or {}
        if {k: v for k, v in replaces.items() if k != "note"} != {"current": "compiled_truth", "knowledge": "evidence_line", "around": "related"}:
            problems.append("pack %s: the hub template does not say which 2.x helper line each new line replaces" % name_)
        if (hub.get("rollup") or {}).get("built") is not False:
            problems.append("pack %s: the hub template must say that no rollup is built" % name_)
        for spec in hub.get("views") or []:
            for source in spec.get("sources") or []:
                if source != "wikis" and source not in resolved["databases"]:
                    problems.append("pack %s: the hub template's view %s reads %r, which the pack does not declare" % (name_, spec.get("heading"), source))
        if [s.get("heading") for s in hub.get("views") or []] != ["Documents", "Wiki pages", "Decisions and active facts", "Timeline"]:
            problems.append("pack %s: the hub template's views are not the expected four (Documents, Wiki pages, Decisions and active facts, Timeline)" % name_)
    for name, db in resolved["databases"].items():
        template = db.get("template")
        if not template:
            continue
        where = "pack %s: the template of %s" % (name_, name)
        if db.get("kind") != "entity":
            problems.append("%s is on a %s database: only a hub (an entity database) has one" % (where, db.get("kind")))
        if not str(template.get("title") or "").strip():
            problems.append("%s has no title" % where)
        views = template.get("around") or []
        if not views:
            problems.append("%s has no linked view under the heading ③ Related" % where)
        seen = set()
        for view in views:
            heading, target = view.get("heading"), view.get("database")
            if not heading or heading in seen:
                problems.append("%s has a view with no heading, or two with the heading %r" % (where, heading))
            seen.add(heading)
            other = resolved["databases"].get(target)
            if other is None:
                problems.append("%s: the view %s is on %s, which the pack does not declare" % (where, heading, target))
                continue
            for relation in view.get("relations") or [view.get("relation")]:
                spec = other["properties"].get(relation)
                if not spec or spec.get("type") != "relation" or spec.get("to") != name:
                    problems.append("%s: the view %s filters %s.%s, which is not a relation to %s" % (where, heading, target, relation, name))
    return problems


# ---------------------------------------------------------------------------------------------
# Memory model v3: the carry sets, the contract, GBrain's edges, the validation and the dry render

def closed_databases(resolved: dict) -> Dict[str, str]:
    """The databases this pack closes (``closed``), by name, with where what they held goes: their rows stay readable, no session writes or
    reads them, and a new workspace has none. One a workspace still holds is no problem to report."""
    return {str(e["name"]): str(e.get("why") or "") for e in resolved.get("closed") or [] if isinstance(e, dict) and e.get("name")}


def emptied_databases(resolved: dict) -> Dict[str, dict]:
    """The databases the pack empties into another (``emptied``), by name."""
    return {e["name"]: e for e in resolved.get("emptied") or [] if isinstance(e, dict) and e.get("name")}


def _source_schema(resolved: dict, name: str) -> Dict[str, dict]:
    """A carry source's properties by name: a database of the pack, or an emptied one's ``properties``."""
    if name in resolved["databases"]:
        props = resolved["databases"][name]["properties"]
        # What the import sends is named as before the contract (packs 3.0.6): a renamed property answers to that name.
        return dict(props, **{s["renamed_from"]: s for s in props.values() if s.get("renamed_from") and s["renamed_from"] not in props})
    emptied = emptied_databases(resolved).get(name)
    return {p["name"]: p for p in (emptied or {}).get("properties") or []}


def carry_sets(resolved: dict) -> Dict[str, List[dict]]:
    """The carry sets: destination -> one entry per source, ``{"from", "rule", "names": {sent name: type},
    "renames": {sent name: name in the destination}, "sets": {property: value, or {"from", "map"}}, "sent", "also"}``:
    ``sets`` is what the mover writes at the move (the Status map for a decision, Kind Offer or Tool for a concept). ``sent`` is what the import sends the
    source (an emptied database's whole schema when the pack lists none), ``also`` what the source's rows hold besides;
    ``names`` covers both, typed as the source declares them."""
    out: Dict[str, List[dict]] = {}
    for name, db in resolved["databases"].items():
        for entry in db.get("carry") or []:
            source = entry.get("from")
            schema = _source_schema(resolved, source)
            sent = list(entry.get("sent") or [p for p in schema if not schema[p].get("generated")])
            also = list(entry.get("also") or [])
            out.setdefault(name, []).append({
                "from": source, "rule": entry.get("rule"), "sent": sent, "also": also,
                "renames": dict(entry.get("renames") or {}), "sets": copy.deepcopy(entry.get("sets") or {}),
                "names": {n: (schema.get(n) or {}).get("type") for n in sent + also},
            })
    return out


def _lower_first(name: str) -> str:
    """« Status » -> « status », « Old ID » -> « old ID »; an acronym (« URL ») is kept."""
    return checks.lower_first(name)


def property_named(props: Dict[str, dict], name: str) -> Optional[dict]:
    """A property by its name, or by the name it had before the contract (``renamed_from``, packs 3.0.6)."""
    if name in props:
        return props[name]
    return next((s for s in props.values() if s.get("renamed_from") == name), None)


def contract_renames(resolved: dict) -> Dict[str, Dict[str, str]]:
    """The contract's rename map: database -> {carried property: « Imported <name> »}, for the databases
    ``contract`` names."""
    contract = resolved.get("contract") or {}
    prefix = str(contract.get("prefix") or "Imported ")
    out: Dict[str, Dict[str, str]] = {}
    for name in contract.get("databases") or []:
        db = resolved["databases"].get(name)
        if db is None:
            continue
        # The map before the contract, whether or not the pack marks it applied: the import tool and the mover read it (3.0.6).
        olds = [s.get("renamed_from") or p for p, s in db["properties"].items() if s.get("carried")]
        out[name] = {o: prefix + _lower_first(o) for o in olds if not o.startswith(prefix)}
    return out


def v3_readers(resolved: dict) -> Dict[str, set]:
    """Database -> the properties something in the packs names: its own views and rules, the cockpits' views, the hub
    template's filters and sorts, and its GBrain fields. The contract must not rename them, unless ``contract.
    follows_the_rename`` lists them (the archive's 2.x rules and views, rewritten with the rename map when the contract is applied)."""
    out: Dict[str, set] = {n: set() for n in resolved["databases"]}
    for name, db in resolved["databases"].items():
        for view in db.get("views") or []:
            out[name] |= set(viewdsl.properties_named(view.get("dsl")))
        for rule in db.get("rules") or []:
            for key in ("when", "require_values"):
                out[name] |= set((rule.get(key) or {}).keys())
            for key in ("require", "forbid", "when_set"):
                out[name] |= set(rule.get(key) or [])
        out[name] |= {p for p in ((db.get("gbrain") or {}).get("fields") or {}).values() if p in db["properties"]}
    for cockpit in resolved.get("cockpits") or []:
        for view in cockpit.get("views") or []:
            for target in [view.get("database")] if view.get("database") else list(view.get("databases") or []):
                if target in out:
                    out[target] |= set(viewdsl.properties_named(view.get("dsl")))
    for spec in (resolved.get("hub_template") or {}).get("views") or []:
        for source, extra in (spec.get("filters") or {}).items():
            if source in out:
                out[source] |= set(viewdsl.properties_named("FILTER " + extra))
        for source in spec.get("sources") or []:
            if source in out and spec.get("sort"):
                out[source] |= set(viewdsl.properties_named(spec["sort"]))
    return out


def gbrain_link_types(resolved: dict) -> List[dict]:
    """GBrain's link types a pack places or says how it holds: the base pack's (``link_types``), then those of GBrain's
    company-brain pack the pack cites (``gbrain.company_brain.link_types``, 3.0.4)."""
    company_brain = ((resolved.get("gbrain") or {}).get("company_brain") or {}).get("link_types") or []
    return [link for link in list(resolved.get("link_types") or []) + list(company_brain) if isinstance(link, dict)]


def link_verbs(resolved: dict) -> Dict[str, str]:
    """Every verb a relation's meaning may name: GBrain's link types and their inverses (``gbrain_link_types``), then the
    pack's ``own_verbs``, each with where it comes from."""
    verbs: Dict[str, str] = {}
    for link in gbrain_link_types(resolved):
        verbs[link["name"]] = "gbrain"
        if link.get("inverse"):
            verbs.setdefault(link["inverse"], "gbrain")
    for verb in (resolved.get("own_verbs") or {}):
        verbs.setdefault(verb, "own")
    return verbs


def _named_property(resolved: dict, dotted: str) -> Optional[dict]:
    """``Database.Property`` (or ``Wiki.Property``) -> its spec, or None."""
    for db_name, db in resolved["databases"].items():
        if dotted.startswith(db_name + "."):
            return property_named(db["properties"], dotted[len(db_name) + 1:])
    for wiki in resolved.get("wikis") or []:
        if dotted.startswith(wiki["name"] + "."):
            return (wiki.get("properties") or {}).get(dotted[len(wiki["name"]) + 1:])
    return None


def _v3_icons(resolved: dict) -> List[Tuple[str, Any]]:
    # A wiki that is one of the pack's pages (``page``: the company wiki, kept as the main wiki) is that page and its icon.
    out = [("wiki %s" % w["name"], w.get("icon")) for w in resolved.get("wikis") or []
           if w.get("fate") in ("new", "kept") and "icon" in w and not w.get("page")]
    out += [("cockpit %s" % c["name"], c.get("icon")) for c in resolved.get("cockpits") or [] if c.get("fate") == "written"]
    # Packs 3.0.5: the containers beside the parent page (the parent page's own icon is among checks.icon_targets).
    out += [("container %s" % c["name"], c.get("icon")) for c in containers(resolved) if c.get("role") != "parent"]
    return out


# ---------------------------------------------------------------------------------------------
# Packs 3.0.5: the containers. Three pages hold the bases: « Hubs », « Data
# foundation » (``role: parent``, the page --parent names, the binding's parent_page_id) and « Agents ». A database names its
# container; the settings page records each container's page (``containers: {name: {page_id}}``), the parent's included.

CONTAINERS_KEY = "containers"


def containers(resolved: dict) -> List[dict]:
    """The pack's containers, in their order (empty for a pack before 3.0.5)."""
    return [dict(c) for c in resolved.get("containers") or [] if isinstance(c, dict) and c.get("name")]


def parent_container(resolved: dict) -> Optional[str]:
    """The container that is the parent page (``role: parent``), or None."""
    return next((c["name"] for c in containers(resolved) if c.get("role") == "parent"), None)


def container_of(resolved: dict, name: str) -> Optional[str]:
    """The container a database names, or None (a database placed elsewhere, or a pack before 3.0.5)."""
    return (resolved["databases"].get(name) or {}).get("container") or None


def recorded_containers(settings: Optional[dict], parent: Any = None, resolved: Optional[dict] = None) -> Dict[str, str]:
    """{container: page id} as the settings page records them; the parent container is the parent page when not recorded."""
    out: Dict[str, str] = {}
    for name, entry in ((settings or {}).get(CONTAINERS_KEY) or {}).items():
        ident = checks.normalize_id(str((entry or {}).get("page_id") or "")) if isinstance(entry, dict) else None
        if ident:
            out[str(name)] = ident
    home = parent_container(resolved) if resolved else None
    ident = checks.normalize_id(str(parent or ""))
    if home and ident and home not in out:
        out[home] = ident
    return out


def home_page(resolved: dict, name: str, recorded: Dict[str, str], parent: Any) -> Optional[str]:
    """Where a database is built: under its container's recorded page, else under the parent page (a structure built before
    3.0.5 keeps working; the doctor names the container it lacks)."""
    container = container_of(resolved, name)
    return recorded.get(container) if container and recorded.get(container) else (checks.normalize_id(str(parent or "")) or None)


def container_problems(resolved: dict) -> List[str]:
    """What is wrong with a pack's containers: none is fine (a pack before 3.0.5)."""
    found = containers(resolved)
    if not found:
        return []
    name_ = resolved["name"]
    problems: List[str] = []
    names = [c["name"] for c in found]
    if len(set(names)) != len(names):
        problems.append("pack %s: a container name appears twice" % name_)
    parents = [c["name"] for c in found if c.get("role") == "parent"]
    if len(parents) != 1:
        problems.append("pack %s: exactly one container is the parent page (role: parent), not %d" % (name_, len(parents)))
    elif (resolved.get("parent_page") or {}).get("title") not in (None, next(c.get("title") for c in found if c.get("role") == "parent")):
        problems.append("pack %s: the parent container's title is not the parent page's" % name_)
    for c in found:
        if not str(c.get("title") or "").strip() or not str(c.get("callout") or "").strip():
            problems.append("pack %s: the container %s has no title or no callout" % (name_, c["name"]))
    for db_name, db in resolved["databases"].items():
        container = db.get("container")
        if container and container not in names:
            problems.append("pack %s: %s names the container %r, which the pack does not declare" % (name_, db_name, container))
        elif not container and not placed_elsewhere(resolved, db_name):
            problems.append("pack %s: %s names no container and is placed nowhere else" % (name_, db_name))
        elif container and placed_elsewhere(resolved, db_name):
            problems.append("pack %s: %s names a container and is placed elsewhere too" % (name_, db_name))
    return problems


def v3_problems(resolved: dict) -> List[str]:
    """What is wrong with a resolved pack's v3 parts (every offered module on); empty for a pack that declares none."""
    if not resolved.get("zones"):
        return []
    name_ = resolved["name"]
    problems: List[str] = []
    zones = set(resolved.get("zones") or {})
    teamspaces = {t.get("name") for t in resolved.get("teamspaces") or []}
    for db_name, db in resolved["databases"].items():
        where = "pack %s: %s" % (name_, db_name)
        if db.get("zone") not in zones:
            problems.append("%s has the zone %r, which the pack does not declare" % (where, db.get("zone")))
        if db.get("fate") not in FATES:
            problems.append("%s has the fate %r, not one of %s" % (where, db.get("fate"), ", ".join(FATES)))
        if db.get("fate") == "renamed" and not db.get("formerly"):
            problems.append("%s is renamed but names no former name" % where)
        if db.get("teamspace") and db["teamspace"] not in teamspaces:
            problems.append("%s sits in the teamspace %r, which the pack does not declare" % (where, db["teamspace"]))
        for prop, spec in db["properties"].items():
            if spec.get("carried") and not spec.get("hidden"):
                problems.append("%s.%s is carried but not hidden from the layout" % (where, prop))
    kept = resolved.get("kept_by_agents") or {}
    for db_name in kept.get("databases") or []:
        prop = ((resolved["databases"].get(db_name) or {}).get("properties") or {}).get(kept.get("pinned"))
        if prop is None or prop.get("hidden"):
            problems.append("pack %s: kept_by_agents pins %s on %s, which has no such property, or hides it" % (name_, kept.get("pinned"), db_name))
    parent = resolved.get("parent_page") or {}
    for key in ("fate",) + (("title", "formerly") if parent.get("fate") == "renamed" else ()):
        if not parent.get(key):
            problems.append("pack %s: the container (parent_page) has no %s" % (name_, key))
    for team in resolved.get("teamspaces") or []:
        if team.get("fate") not in FATES + ("not created",):
            problems.append("pack %s: the teamspace %s has no valid fate" % (name_, team.get("name")))
        if team.get("fate") == "new" and ("the owner alone" not in str(team.get("access") or "") or team.get("kind") not in ("Private", "Closed")):
            problems.append("pack %s: the new teamspace %s is not made Private or Closed, the owner alone" % (name_, team.get("name")))
    wiki_names = set()
    for wiki in resolved.get("wikis") or []:
        where = "pack %s: the wiki %s" % (name_, wiki.get("name"))
        wiki_names.add(wiki.get("name"))
        if wiki.get("fate") not in FATES + ("not created",):
            problems.append("%s has no valid fate" % where)
            continue
        if wiki.get("fate") == "not created":
            if not wiki.get("why"):
                problems.append("%s is not created and says not why" % where)
            continue
        if not wiki.get("teamspace") or "verification" not in wiki:
            problems.append("%s names no teamspace or no verification" % where)
        if wiki.get("page") and wiki["page"] not in resolved["pages"]:
            problems.append("%s is the page %r, which the pack does not declare" % (where, wiki["page"]))
        for prop, spec in (wiki.get("properties") or {}).items():
            if spec.get("type") not in checks._TYPES:
                problems.append("%s: %s has the type %r" % (where, prop, spec.get("type")))
            if spec.get("type") == "relation" and spec.get("to") not in resolved["databases"]:
                problems.append("%s: %s relates to %r, which the pack does not declare" % (where, prop, spec.get("to")))
        for page in wiki.get("pages") or []:
            if page.get("holds_database") and page["holds_database"] not in resolved["databases"]:
                problems.append("%s: the page %s holds %r, which the pack does not declare" % (where, page.get("title"), page["holds_database"]))
    for db_name, db in resolved["databases"].items():
        placed = db.get("placed") or {}
        if placed and placed.get("wiki") not in wiki_names:
            problems.append("pack %s: %s is placed under the wiki %r, which the pack does not declare" % (name_, db_name, placed.get("wiki")))
    problems += template_problems(resolved)
    for cockpit in resolved.get("cockpits") or []:
        where = "pack %s: the cockpit %s" % (name_, cockpit.get("name"))
        if cockpit.get("fate") not in ("written", "kept"):
            problems.append("%s has no valid fate" % where)
        for view in cockpit.get("views") or []:
            targets = [view["database"]] if view.get("database") else list(view.get("databases") or [])
            for target in targets:
                db = resolved["databases"].get(target)
                if db is None:
                    problems.append("%s: the view %s reads %r, which the pack does not declare" % (where, view.get("name"), target))
                    continue
                for prop in viewdsl.properties_named(view.get("dsl")):
                    if prop not in db["properties"]:
                        problems.append("%s: the view %s names %s.%s, which the pack does not declare" % (where, view.get("name"), target, prop))
            for wiki in view.get("wikis") or []:
                if wiki not in wiki_names:
                    problems.append("%s: the view %s reads the wiki %r, which the pack does not declare" % (where, view.get("name"), wiki))
            if not view.get("dsl") and not view.get("in_app"):
                problems.append("%s: the view %s has neither a configure nor an app step" % (where, view.get("name")))
    emptied = emptied_databases(resolved)
    for name, entry in emptied.items():
        if entry.get("into") not in resolved["databases"] or name in resolved["databases"]:
            problems.append("pack %s: the emptied database %s goes into %r, or is still declared" % (name_, name, entry.get("into")))
    for dest, entries in carry_sets(resolved).items():
        props = resolved["databases"][dest]["properties"]
        for entry in entries:
            where = "pack %s: the carry set of %s from %s" % (name_, dest, entry["from"])
            if entry["from"] not in resolved["databases"] and entry["from"] not in emptied:
                problems.append("%s: the pack does not declare the source" % where)
                continue
            for sent, kind in entry["names"].items():
                there = entry["renames"].get(sent, sent)
                spec = property_named(props, there)  # under its pre-contract name, as the import sends it
                if kind is None:
                    problems.append("%s: the source does not declare %s" % (where, sent))
                elif spec is None:
                    problems.append("%s: %s, which the import sends, is not carried as %s" % (where, sent, there))
                elif spec["type"] != kind:
                    problems.append("%s: %s is a %s at the source and a %s here" % (where, there, kind, spec["type"]))
            for sent, there in entry["renames"].items():
                spec = property_named(props, there)
                if spec is not None and not spec.get("carried") and spec["type"] != "title":
                    problems.append("%s: the rename %s -> %s lands on a property that is not carried" % (where, sent, there))
        carried = {s.get("renamed_from") or p for p, s in props.items() if s.get("carried")}
        covered = {e["renames"].get(n, n) for e in entries for n in e["names"]}
        for prop in sorted(carried - covered):
            problems.append("pack %s: %s.%s is carried but no carry set names it" % (name_, dest, prop))
    for name in (resolved.get("contract") or {}).get("databases") or []:
        if name not in resolved["databases"]:
            problems.append("pack %s: the contract names %s, which the pack does not declare" % (name_, name))
    for db_name, names in v3_readers(resolved).items():
        renamed = set((contract_renames(resolved).get(db_name) or {}))
        declared = set(((resolved.get("contract") or {}).get("follows_the_rename") or {}).get(db_name) or [])
        for prop in sorted((names & renamed) - declared):
            problems.append("pack %s: %s.%s is read by v3 and renamed by the contract" % (name_, db_name, prop))
    verbs = link_verbs(resolved)
    for link in gbrain_link_types(resolved):
        if not link.get("placed") and not link.get("how"):
            problems.append("pack %s: GBrain's link type %s is neither placed nor said how it is held" % (name_, link["name"]))
        for dotted in link.get("placed") or []:
            spec = _named_property(resolved, dotted)
            if spec is None or spec.get("type") != "relation" or link["name"] not in (spec.get("meaning"), spec.get("inverse_meaning")):
                problems.append("pack %s: %s is not a relation whose meaning is %s" % (name_, dotted, link["name"]))
    holders = [(n, d["properties"]) for n, d in resolved["databases"].items()] + [(w["name"], w.get("properties") or {}) for w in resolved.get("wikis") or []]
    for holder, props in holders:
        for prop, spec in props.items():
            if spec.get("type") != "relation" or spec.get("generated"):
                continue
            for key in ("meaning", "inverse_meaning"):
                if spec.get(key) and spec[key] not in verbs:
                    problems.append("pack %s: %s.%s's %s %r is neither GBrain's link type nor one of own_verbs" % (name_, holder, prop, key, spec[key]))
    frontmatter = list((resolved.get("gbrain") or {}).get("frontmatter") or [])
    left_out = (resolved.get("gbrain") or {}).get("left_out") or {}
    for db_name, db in resolved["databases"].items():
        mapping = db.get("gbrain")
        if not mapping:
            continue
        for field, prop in (mapping.get("fields") or {}).items():
            if prop not in db["properties"]:
                problems.append("pack %s: %s maps GBrain's %s to %s, which it does not declare" % (name_, db_name, field, prop))
        missing = [k for k in frontmatter if k not in (mapping.get("fields") or {}) and k not in (mapping.get("left_out") or {}) and k not in left_out]
        if missing:
            problems.append("pack %s: %s neither maps nor leaves out GBrain's %s" % (name_, db_name, ", ".join(missing)))
    problems.extend(container_problems(resolved))
    seen: Dict[str, str] = {}
    for target in checks.icon_targets(resolved):
        seen.setdefault(checks.icon_key(target.get("icon")) or "", "%s %s" % (target["kind"], target["name"]))
    for label, icon in _v3_icons(resolved):
        if not checks.valid_icon(icon):
            problems.append("pack %s: the %s has %r, not one emoji or one Notion icon (icons/<name>_<color>)" % (name_, label, icon))
        elif checks.icon_key(icon) in seen:
            problems.append("pack %s: the %s and the %s share the icon %s" % (name_, seen[checks.icon_key(icon)], label, icon))
        else:
            seen[checks.icon_key(icon)] = label
    return problems


def _hand_v3(resolved: dict) -> List[str]:
    """The v3 steps made in the app, from the packs: teamspaces, wikis, verification, hidden properties, the button."""
    out = ["teamspace %s: %s%s (%s)" % (t["name"], "created" if t["fate"] == "new" else "renamed", " " + t["kind"] if t.get("kind") else "", t.get("access"))
           for t in resolved.get("teamspaces") or [] if t.get("fate") in ("new", "renamed")]
    out += ["wiki %s: \"Turn into wiki\" on its page, in %s" % (w["name"], w.get("teamspace")) for w in resolved.get("wikis") or [] if w.get("fate") == "new"]
    for name in build_order(resolved):
        db = resolved["databases"][name]
        days = (db.get("verification") or {}).get("days") if isinstance(db.get("verification"), dict) else None
        if days:
            out.append("%s: Verification on, %d days" % (name, days))
        hidden = [p for p, s in db["properties"].items() if s.get("hidden") and s.get("active")]
        if hidden:
            out.append("%s: %d properties hidden on the page layout (%s)" % (name, len(hidden), ", ".join(hidden)))
    button = (resolved.get("hub_template") or {}).get("button") or {}
    if button:
        out.append("each hub template: %s" % button.get("in_app"))
    return out


def structure_plan(resolved: dict) -> Dict[str, Any]:
    """What a workspace's build from the packs makes, by fate (memory model v3): ``new`` (the
    databases, wikis and teamspaces created, as ``(kind, name)``), ``renamed`` (``(kind, name,
    former name)``), ``added`` (database -> the properties added to a database that exists), ``written`` (pages written:
    the Brain manual's, the cockpits), ``moved`` (pages moved into a wiki, the Brand Kit database under its page),
    ``emptied``, ``kept`` and ``not_created``, and ``in_app`` (the steps made in the app). Nothing is sent."""
    plan: Dict[str, Any] = {"new": [], "renamed": [], "added": {}, "repointed": [], "written": [], "moved": [], "emptied": [], "kept": [],
                            "not_created": [], "in_app": []}
    order = build_order(resolved)
    new_databases = {n for n in order if resolved["databases"][n].get("fate") == "new"}
    for name in order:
        db = resolved["databases"][name]
        if db.get("fate") == "new":
            plan["new"].append(("database", name))
            continue
        if db.get("fate") == "renamed":
            plan["renamed"].append(("database", name, (db.get("formerly") or [None])[0]))
        else:
            plan["kept"].append(("database", name))
        added = [p for p, s in db["properties"].items() if s.get("active") and s.get("since") == "3.0.0"]
        for p, s in db["properties"].items():  # the back sides of the relations a new database, a 3.0.0 property or a re-pointing makes
            source_db, _, source_prop = str(s.get("inverse_of") or "").partition(".")
            source = (resolved["databases"].get(source_db) or {}).get("properties", {}).get(source_prop) or {}
            if s.get("active") and s.get("generated") and (source_db in new_databases or source.get("since") == "3.0.0" or source.get("repointed_from")):
                added.append(p)
        for p, s in db["properties"].items():
            if s.get("formerly") and not s.get("generated"):
                plan["renamed"].append(("property", "%s.%s" % (name, p), s["formerly"][0]))
            if s.get("repointed_from") and s.get("active"):
                plan["repointed"].append(("%s.%s" % (name, p), s["repointed_from"], s["to"]))
        if added:
            plan["added"][name] = added
    for wiki in resolved.get("wikis") or []:
        fate = wiki.get("fate")
        if fate == "new":
            plan["new"].append(("wiki", wiki["name"]))
        elif fate == "kept":
            plan["kept"].append(("wiki", wiki["name"]))
        elif fate == "not created":
            plan["not_created"].append(("wiki", wiki["name"]))
        if fate == "kept" and wiki.get("properties"):
            plan["added"]["wiki " + wiki["name"]] = list(wiki["properties"])
        if fate in ("new", "kept"):
            for page in wiki.get("pages") or []:
                kind = "Brain manual page" if wiki["name"] == "Brain manual" else "root page"
                plan["written"].append((kind, "%s / %s" % (wiki["name"], page.get("title"))))
                if page.get("holds_database"):
                    plan["moved"].append(("database", "%s under %s / %s" % (page["holds_database"], wiki["name"], page.get("title"))))
            for moved in wiki.get("moved_in") or []:
                plan["moved"].append(("page", "%s%s into %s" % (moved.get("page"), (", section " + moved["section"]) if moved.get("section") else "", wiki["name"])))
    for team in resolved.get("teamspaces") or []:
        fate = team.get("fate")
        if fate == "new":
            plan["new"].append(("teamspace", team["name"]))
        elif fate == "renamed":
            plan["renamed"].append(("teamspace", team["name"], team.get("formerly_note")))
        elif fate == "kept":
            plan["kept"].append(("teamspace", team["name"]))
        elif fate == "not created":
            plan["not_created"].append(("teamspace", team["name"]))
    parent = resolved.get("parent_page") or {}
    if parent.get("fate") == "renamed":
        plan["renamed"].append(("container", parent.get("title"), (parent.get("formerly") or [None])[0]))
    for cockpit in resolved.get("cockpits") or []:
        if cockpit.get("fate") == "written":
            plan["written"].append(("cockpit", cockpit["name"]))
        else:
            plan["kept"].append(("cockpit", cockpit["name"]))
    plan["emptied"] = [("database", n, e.get("into")) for n, e in emptied_databases(resolved).items()]
    plan["in_app"] = _hand_v3(resolved)
    return plan


def structure_render(resolved: dict) -> List[str]:
    """The dry render of a workspace's build from the packs, in words (``structure_plan``): what is new, renamed,
    added, written, moved, emptied, kept and not created, and what the app does. Nothing is sent to Notion."""
    plan = structure_plan(resolved)

    def items(entries: List[tuple]) -> str:
        return "; ".join(("%s %s (was %s)" % e) if len(e) == 3 and e[2] else "%s %s" % e[:2] for e in entries) or "none"

    lines = ["Build of the %s workspace from packs/%s.yaml %s: a dry render, nothing is sent to Notion." % (resolved["name"], resolved["name"], resolved.get("version")),
             "New: %s." % ("; ".join("%s %s" % e for e in plan["new"]) or "none"),
             "Renamed in place, no move: %s." % items(plan["renamed"]),
             "Properties added to databases and wikis that exist (none removed): %s." % ("; ".join("%s: %s" % (n, ", ".join(p)) for n, p in plan["added"].items()) or "none"),
             "Relations re-pointed at their new target, keeping their names: %s." % ("; ".join("%s (%s to %s)" % e for e in plan["repointed"]) or "none"),
             "Pages written: %s." % (
                 "; ".join("%s %s" % e for e in plan["written"]) or "none"),
             "Moved, never re-created: %s." % ("; ".join("%s %s" % e for e in plan["moved"]) or "none"),
             "Emptied by the mover, then archived natively after read-back, never deleted: %s." % ("; ".join("%s into %s" % (e[1], e[2]) for e in plan["emptied"]) or "none"),
             "Kept as they are: %s." % ("; ".join("%s %s" % e for e in plan["kept"]) or "none"),
             "Not created: %s." % ("; ".join("%s %s" % e for e in plan["not_created"]) or "none"),
             "In the app: %s." % ("; ".join(plan["in_app"]) or "nothing")]
    return lines


def default_modules(pack_name: str, packs: Dict[str, dict]) -> List[str]:
    declared = (packs.get(pack_name) or {}).get("modules") or {}
    return sorted(m for m, spec in declared.items()
                  if isinstance(spec, dict) and spec.get("offered", True) is not False and spec.get("default_on"))


def build_order(resolved: dict) -> List[str]:
    """The active databases, entities first, then records, the registry, the catalogues, each in
    the pack's order."""
    rank = {"entity": 0, "record": 1, "registry": 2, "catalogue": 3}
    names = [n for n, db in resolved["databases"].items() if db["active"]]
    return sorted(names, key=lambda n: (rank.get(resolved["databases"][n]["kind"], 9), names.index(n)))


def placed_elsewhere(resolved: dict, name: str) -> Optional[str]:
    """Where the pack places a database outside the parent page (the container), in words, or
    None when it sits under the parent page: under a wiki's page (``placed``), or in another
    teamspace than the container's (``teamspace``). A build never makes such a database under the
    parent page (``lib/runs.py``, ``--place``)."""
    db = resolved["databases"].get(name) or {}
    placed = db.get("placed")
    if isinstance(placed, dict) and placed:
        return "under the %s's page « %s »" % (placed.get("wiki") or "wiki", placed.get("page") or name)
    home = (resolved.get("parent_page") or {}).get("teamspace")
    if db.get("teamspace") and db["teamspace"] != home:
        return "in the teamspace %s%s" % (db["teamspace"], (", zone %s" % db["zone"]) if db.get("zone") else "")
    return None


def option_problems(resolved: dict) -> List[str]:
    """Option names Notion's DDL cannot take ("Option names can't contain commas", the
    notion-create-database tool description of 02-12-2026) and unique-id prefixes it refuses."""
    problems = []
    for db in resolved["databases"].values():
        for spec in db["properties"].values():
            for value in (spec.get("values") or []) + [v for vs in (spec.get("module_values") or {}).values() for v in vs]:
                if "," in str(value):
                    problems.append("%s.%s: the option %r holds a comma, which Notion's DDL refuses" % (db["name"], spec["name"], value))
            if spec["type"] == "unique_id" and spec.get("prefix") and not _PREFIX.match(str(spec["prefix"])):
                problems.append("%s.%s: the unique-id prefix %r is not 2 to 10 letters, digits or hyphens starting with a letter" % (
                    db["name"], spec["name"], spec["prefix"]))
    return problems


# ---------------------------------------------------------------------------------------------
# DDL: the statements that build what a pack declares

def _choice_ddl(spec: dict, connections: Iterable[str] = ()) -> Optional[str]:
    kind = spec["type"]
    if kind == "status":
        groups = spec.get("groups") or {}
        items = ["%s:default:%s" % (_o(v), group) for group in ("to_do", "in_progress", "complete") for v in groups.get(group, [])]
        return "STATUS(%s)" % ", ".join(items)
    values = list(spec.get("active_values") or [])
    if spec.get("values_from") == "connections":
        values = [c for c in connections if c]
    if not values:
        return None
    return "%s(%s)" % ("SELECT" if kind == "select" else "MULTI_SELECT", ", ".join("%s:default" % _o(v) for v in values))


def column_ddl(spec: dict, connections: Iterable[str] = ()) -> Optional[str]:
    """The DDL type of a property that needs no other database's id, or None (a relation, an
    automatic property, or a select with no values yet)."""
    kind = spec["type"]
    if kind in _SIMPLE_DDL:
        return _SIMPLE_DDL[kind]
    if kind in ("select", "multi_select", "status"):
        return _choice_ddl(spec, connections)
    if kind == "unique_id":
        return "UNIQUE_ID PREFIX %s" % _o(spec["prefix"]) if spec.get("prefix") else "UNIQUE_ID"
    return None


def create_statement(db: dict, connections: Iterable[str] = ()) -> str:
    """``CREATE TABLE`` for the database's own columns: every active property that is not a
    relation, not automatic and not a select still without values, title first."""
    columns = []
    title = db.get("title")
    for spec in sorted(db["properties"].values(), key=lambda s: 0 if s["name"] == title else 1):
        if not spec.get("active") or spec.get("generated") or spec["type"] == "relation":
            continue
        ddl = column_ddl(spec, connections)
        if ddl:
            columns.append("%s %s" % (_q(spec["name"]), ddl))
    return "CREATE TABLE (%s)" % ", ".join(columns)


def relation_ddl(spec: dict, db_name: str, ids: Dict[str, dict], pages: Dict[str, dict]) -> Optional[str]:
    """The DDL of a relation property, or None while its target's data source is not known."""
    if spec.get("to_page"):
        target = dashed((pages.get(spec["to"]) or {}).get("data_source_id"))
        return "RELATION(%s)" % _o(target) if target else None
    target = dashed((ids.get(spec["to"]) or {}).get("data_source_id"))
    if not target:
        return None
    inverse = spec.get("inverse")
    if not inverse or spec.get("symmetric"):
        # A self-relation that is its own inverse is one property (pack, Related decisions).
        return "RELATION(%s)" % _o(target)
    if spec["to"] == db_name:
        return "RELATION(%s, DUAL %s %s)" % (_o(target), _o(inverse), _o(snake(inverse)))
    return "RELATION(%s, DUAL %s)" % (_o(target), _o(inverse))


def relation_statements(db: dict, ids: Dict[str, dict], pages: Dict[str, dict], only: Optional[Iterable[str]] = None) -> Tuple[List[str], List[str]]:
    """(``ADD COLUMN`` statements, properties waiting for a target) for the database's relations
    and its selects still without values. ``only`` limits them to the named properties."""
    statements, waiting = [], []
    wanted = set(only) if only is not None else None
    for spec in db["properties"].values():
        if not spec.get("active") or spec.get("generated"):
            continue
        if wanted is not None and spec["name"] not in wanted:
            continue
        if spec["type"] == "relation":
            ddl = relation_ddl(spec, db["name"], ids, pages)
            if ddl is None:
                waiting.append(spec["name"])
                continue
            statements.append("ADD COLUMN %s %s" % (_q(spec["name"]), ddl))
        elif spec["type"] in ("select", "multi_select") and not (spec.get("active_values") or []) and spec.get("values_from") != "connections":
            statements.append("ADD COLUMN %s %s()" % (_q(spec["name"]), "SELECT" if spec["type"] == "select" else "MULTI_SELECT"))
    return statements, waiting


def computed_ddl(spec: dict) -> Optional[str]:
    """The DDL of a created time, or of a formula or a rollup the pack gives in full, or None. Notion's DDL takes
    ``FORMULA('<expression>')`` and ``ROLLUP('<relation>', '<target>', '<function>')``
    (notion-update-data-source's description, read 03-12-2026; both forms accepted on 03-12-2026). A formula needs its ``expression``, a rollup its ``relation``,
    ``target`` and ``rollup_function`` token."""
    if spec.get("type") == "formula" and spec.get("expression"):
        return "FORMULA(%s)" % _o(spec["expression"])
    if spec.get("type") == "rollup" and spec.get("rollup_function") and spec.get("relation") and spec.get("target"):
        return "ROLLUP(%s, %s, %s)" % (_o(spec["relation"]), _o(spec["target"]), _o(spec["rollup_function"]))
    if spec.get("type") == "created_time":
        return _SIMPLE_DDL["created_time"]
    return None


def computed_statements(db: dict, live: Optional[dict] = None) -> List[Tuple[str, str]]:
    """(property, ``ADD COLUMN`` statement) for each formula and rollup the pack gives in full
    and the live schema lacks (every one when ``live`` is None), rollups before formulas. They
    read relations and properties the other statements make: the plan sends them after every
    database's relations, one statement per call, so that one Notion refuses leaves the others."""
    have = set((live or {}).get("properties") or {}) if live is not None else set()
    out = []
    for kind in ("rollup", "formula"):
        for spec in db["properties"].values():
            if spec.get("active") and not spec.get("generated") and spec["type"] == kind and spec["name"] not in have:
                ddl = computed_ddl(spec)
                if ddl:
                    out.append((spec["name"], "ADD COLUMN %s %s" % (_q(spec["name"]), ddl)))
    return out


def hand_steps(db: dict, only: Optional[Iterable[str]] = None, there: Iterable[str] = ()) -> List[str]:
    """What the admin does in the app for this database's properties: a formula or rollup the
    pack gives no DDL for, a rollup made by statement whose function Notion does not show back
    (the state names no function), and a relation limited to one page. ``only``: these properties alone, the ones a run added.
    ``there``: the properties the live database has, one of which made in the app is done."""
    steps, only, there = [], None if only is None else set(only), set(there)
    for spec in db["properties"].values():
        if not spec.get("active") or spec.get("generated") or (only is not None and spec["name"] not in only):
            continue
        if spec["type"] in _AUTO_TYPES:
            if spec.get("asked") is False:
                continue  # declared for the workspaces that have it
            if computed_ddl(spec):
                if spec["type"] == "rollup":
                    steps.append("%s.%s: open the rollup and check that its calculation is \"%s\" (made by statement; Notion does not "
                                 "show a rollup's function back)" % (db["name"], spec["name"], spec.get("function") or spec["rollup_function"]))
                continue
            if spec["name"] in there:
                continue
            what = spec.get("note") or spec.get("function") or ""
            steps.append("%s.%s: the %s%s%s" % (db["name"], spec["name"], spec["type"], (" (%s)" % what) if what else "",
                                                 "" if what.endswith("in the app") else ", made in the app"))
        elif spec["type"] == "relation" and spec.get("limit") == 1:
            steps.append("%s.%s: limited to 1 page" % (db["name"], spec["name"]))
    for hidden in (db.get("hidden_on_pages") or []) if only is None else []:
        steps.append("%s.%s: hidden on the page layout and in every view, if the workspace has it (the old relation to the Memory archive); "
                     "no tool reaches a page layout" % (db["name"], hidden))
    return steps


def hand_summary(resolved: dict, names: Iterable[str], gained: Optional[Dict[str, List[str]]] = None,
                 there: Optional[Dict[str, List[str]]] = None) -> List[str]:
    """``hand_steps`` of the named databases, and of the properties ``gained`` names on the others, {database: properties}, one line per
    property and kind of step, naming every database it appears on. ``there``: {database: the properties it has}."""
    grouped: Dict[str, List[str]] = {}
    order: List[str] = []
    names, gained, there = list(names), gained or {}, there or {}
    for name in names + [n for n in gained if n not in names]:
        for step in hand_steps(resolved["databases"][name], None if name in names else gained[name], there.get(name) or ()):
            db_name, _, rest = step.partition(".")
            if rest not in grouped:
                grouped[rest] = []
                order.append(rest)
            grouped[rest].append(db_name)
    return ["%s, on %s" % (rest, ", ".join(grouped[rest])) for rest in order]


def views_of(db: dict, resolved: dict) -> List[Tuple[str, str]]:
    on = {"core"} | set(resolved.get("modules_on") or [])
    return [(v.get("name"), v.get("shows") or "") for v in db.get("views") or []
            if isinstance(v, dict) and (v.get("module") or "core") in on]


def view_specs(db: dict, resolved: dict) -> List[dict]:
    """The database's views for the modules on, each ``{"name", "shows", "type", "dsl",
    "window", "in_app", "note", "since", "module"}``: ``dsl`` is the exact configure the build sends, ``in_app``
    the part a person sets in the app, ``since`` the pack that added it to a database that exists, ``module`` the one it belongs to."""
    on = {"core"} | set(resolved.get("modules_on") or [])
    return [{"name": v.get("name"), "shows": v.get("shows") or "", "type": v.get("type") or "table", "dsl": v.get("dsl") or "",
             "window": v.get("window"), "in_app": v.get("in_app"), "note": v.get("note"), "since": v.get("since"),
             "module": v.get("module") or "core"}
            for v in db.get("views") or [] if isinstance(v, dict) and (v.get("module") or "core") in on]


def view_line(db_name: str, view: dict, configure: Optional[str] = None) -> str:
    """One view as a note gives it: its name, type and exact configure, its window, what is left
    for the app."""
    configure = view.get("dsl") if configure is None else configure
    text = "- %s: type %s; %s" % (view["name"], view["type"], ("configure `%s`" % configure) if configure else "no configure")
    if view.get("window"):
        text += "; it means %s" % view["window"]
    if view.get("in_app"):
        text += "; left for the app: %s" % view["in_app"]
    return text + "."


def view_hand_steps(resolved: dict, names: Iterable[str], added: Optional[Dict[str, List[str]]] = None) -> List[str]:
    """The views' parts a person sets in the app, one line per view of the named databases, and of the views ``added`` names,
    {database: view names}, on the others."""
    out, added = [], added or {}
    for name in list(names) + [n for n in added if n not in names]:
        for view in view_specs(resolved["databases"][name], resolved):
            if view.get("in_app") and (name in names or view["name"] in added[name]):
                out.append("%s, %s: %s%s" % (name, view["name"], view["in_app"], (" (%s)" % view["window"]) if view.get("window") else ""))
    return out


# ---------------------------------------------------------------------------------------------
# The diff of a pack database against a live data source

def _expected_target(spec: dict, ids: Dict[str, dict], pages: Dict[str, dict]) -> Optional[str]:
    if spec.get("to_page"):
        return checks.normalize_id((pages.get(spec["to"]) or {}).get("data_source_id") or "")
    return checks.normalize_id((ids.get(spec["to"]) or {}).get("data_source_id") or "")


# A relation to a page's data source (Brand Kit's Rule, to the main wiki): no build adds it before the settings page records that data source.
WAITS_FOR_THE_WIKI = ("it waits for the main wiki, which the settings page does not record as a Notion wiki, and no build adds it before. Once a person has turned "
                      "that page into a wiki in the app (••• › Turn into wiki), /abrain:module wiki on records it and adds this link")


def diff_database(db: dict, live: dict, ids: Dict[str, dict], pages: Optional[Dict[str, dict]] = None,
                  connections: Iterable[str] = ()) -> List[dict]:
    """Findings, each ``{"kind", "property", "detail", "statement"}``, of the live data source
    ``live`` (``notionread.parse_schema``) against the pack database ``db`` (resolved). Kinds:
    ``missing``, ``type``, ``options-missing``, ``options-extra``, ``relation-target``, ``one-way``,
    ``undeclared``, ``title``. ``statement`` is the DDL that adds what is missing, when there is
    one; a type change or an undeclared property is a person's decision, and has none."""
    pages = pages or {}
    found: List[dict] = []
    live_props = dict(live.get("properties") or {})
    title = db.get("title")
    live_title = next((n for n, s in live_props.items() if s.get("type") == "title"), None)
    if title and live_title and live_title != title:
        found.append({"kind": "title", "property": title, "statement": None,
                      "detail": "the title property is named %s, the pack names it %s" % (live_title, title)})
        live_props[title] = live_props.pop(live_title)
    for spec in db["properties"].values():
        if not spec.get("active"):
            continue
        name = spec["name"]
        have = live_props.get(name)
        if have is None:
            old = next((o for o in spec.get("formerly") or [] if o in live_props), None)
            if old:  # the back side of a database an earlier pack named otherwise: renamed, not made twice
                found.append({"kind": "rename", "property": name, "statement": "RENAME COLUMN %s TO %s" % (_q(old), _q(name)),
                              "detail": "%s is named %s, as an earlier pack named it" % (name, old)})
                live_props[name] = have = live_props.pop(old)
        if have is None and spec.get("asked") is False:
            continue
        if have is None:
            statement = None
            if spec["type"] == "relation" and not spec.get("generated"):
                ddl = relation_ddl(spec, db["name"], ids, pages)
                statement = "ADD COLUMN %s %s" % (_q(name), ddl) if ddl else None
            elif spec["type"] in _AUTO_TYPES and not spec.get("generated"):
                ddl = computed_ddl(spec)
                statement = "ADD COLUMN %s %s" % (_q(name), ddl) if ddl else None
            elif not spec.get("generated"):
                ddl = column_ddl(spec, connections)
                if ddl is None and spec["type"] in ("select", "multi_select"):
                    ddl = "SELECT()" if spec["type"] == "select" else "MULTI_SELECT()"
                statement = "ADD COLUMN %s %s" % (_q(name), ddl) if ddl else None
            how = "made by the two-way relation %s" % spec.get("inverse_of") if spec.get("generated") else (
                ("made by a statement" if computed_ddl(spec) else "added by hand") if spec["type"] in _AUTO_TYPES else
                WAITS_FOR_THE_WIKI if spec.get("to_page") and not statement else "")
            found.append({"kind": "missing", "property": name, "statement": statement,
                          "detail": "%s (%s) is missing%s" % (name, spec["type"], ("; " + how) if how else "")})
            continue
        live_type = have.get("type")
        if live_type and live_type != spec["type"] and not (spec["type"] in _AUTO_TYPES and live_type in _AUTO_TYPES):
            found.append({"kind": "type", "property": name, "statement": None,
                          "detail": "%s is a %s, the pack declares a %s" % (name, live_type, spec["type"])})
            continue
        if spec["type"] in ("select", "multi_select", "status") and not spec.get("open") and have.get("options") is not None:
            expected = list(spec.get("active_values") or [])
            if spec.get("values_from") == "connections":
                expected = []
            live_options = [o.get("name") if isinstance(o, dict) else o for o in have.get("options") or []]
            missing = [v for v in expected if v not in live_options]
            extra = [v for v in live_options if v not in expected and v not in (spec.get("off_values") or {})]
            if missing:
                statement = None
                if spec["type"] != "status":
                    keep = expected + [v for v in live_options if v not in expected]
                    # The list replaces the live one: every live option stays in it, with the colour it has.
                    colors = dict(spec.get("colors") or {}, **{v: "default" for v in live_options})
                    colors.update({v: c for v, c in (have.get("colors") or {}).items() if c in _OPTION_COLORS})
                    statement = "ALTER COLUMN %s SET %s(%s)" % (_q(name), "SELECT" if spec["type"] == "select" else "MULTI_SELECT",
                                                                 ", ".join("%s:%s" % (_o(v), colors.get(v, "default")) for v in keep))
                found.append({"kind": "options-missing", "property": name, "statement": statement,
                              "detail": "%s lacks the value(s) %s" % (name, ", ".join(missing))})
            if extra and spec.get("values_from") != "databases":
                found.append({"kind": "options-extra", "property": name, "statement": None,
                              "detail": "%s holds value(s) the pack does not declare: %s (the guard refuses them)" % (name, ", ".join(extra))})
        if spec["type"] == "relation":
            expected = _expected_target(spec, ids, pages)
            target = checks.normalize_id(have.get("target") or "")
            if expected and target and expected != target:
                found.append({"kind": "relation-target", "property": name, "statement": None,
                              "detail": "%s points to another data source than the binding's %s" % (name, spec["to"])})
            if spec.get("inverse") and not spec.get("symmetric") and have.get("two_way") is False and not spec.get("generated"):
                found.append({"kind": "one-way", "property": name, "statement": None,
                              "detail": "%s is one-way; the pack makes it two-way (%s on %s)" % (name, spec["inverse"], spec["to"])})
    for name, have in live_props.items():
        if name not in db["properties"] and not (have.get("type") == "verification" and db.get("verification")):  # Notion's own, asked by the pack
            found.append({"kind": "undeclared", "property": name, "statement": None,
                          "detail": "%s (%s) is not in the pack: the guard refuses a write that names it" % (name, have.get("type"))})
    return found


# ---------------------------------------------------------------------------------------------
# The rows' audit

def _row_value(props: dict, name: str) -> Any:
    if name in props:
        return props[name]
    for key, value in props.items():
        if str(key).lower().startswith("date:%s:" % name.lower()) and str(key).endswith(":start"):
            return value
    return None


def audit_rows(resolved: dict, db_name: str, rows: List[Tuple[str, dict]], binding: dict) -> Dict[str, List[str]]:
    """{"required": [...], "sensitive_open": [...], "catch_all": [...], "no_original": [...]} for rows of one database,
    each line naming the row. Required means the pack's required fields and, on a record, at
    least one linked entity; open means a Sensitive row whose Access holds a group, except a mark
    the pack's ``levels.sensitive.project_people`` lists (Client confidence: its Access is
    the project's people, a project's group among them), open only when its Access holds the
    company group."""
    db = resolved["databases"][db_name]
    out: Dict[str, List[str]] = {"required": [], "sensitive_open": [], "catch_all": [], "no_original": []}
    title = db.get("title")
    levels = resolved.get("levels") or {}
    access = levels.get("access_property")
    sensitive = (levels.get("sensitive") or {}).get("property")
    none_value = (levels.get("sensitive") or {}).get("none", "None")
    project_people = set((levels.get("sensitive") or {}).get("project_people") or [])
    catch = resolved.get("catch_all") or {}
    catch_id = checks.normalize_id(str((binding.get("catch_all") or {}).get("page_id") or ""))
    catch_relation = catch.get("database") if catch.get("database") in db["properties"] else None
    for page_id, props in rows:
        props = checks._normalize_properties(props, title)
        label = "%s (%s)" % (checks._first(props.get(title)) or "untitled", page_id)
        missing = [s["name"] for s in db["properties"].values()
                   if s.get("active") and s.get("required") and not s.get("auto") and s["type"] not in _AUTO_TYPES
                   and not s.get("carried")  # as the guard: only the import sends these
                   and checks._is_empty(_row_value(props, s["name"]))]
        if db["kind"] == "record" and db.get("linked"):
            if all(checks._is_empty(props.get(n)) for n in db["linked"]):
                missing.append("a linked entity")
        if missing:
            out["required"].append("%s misses %s" % (label, ", ".join(missing)))
        if checks._first(props.get("Written by")) != "Import" and not checks.has_original(db, props):
            out["no_original"].append(label)
        if access and sensitive and sensitive in db["properties"]:
            mark = checks._first(props.get(sensitive))
            if mark and mark != none_value:
                values = [str(v) for v in checks._as_list(props.get(access))]
                company = checks.normalize_id(binding.get("company_group_id") or "")
                groups = {checks.normalize_id(g) for g in binding.get("group_ids") or []} | ({company} if company else set())
                if mark in project_people:
                    if company and company in checks._refs(values):
                        out["sensitive_open"].append("%s is Sensitive %s and its Access holds the company group" % (label, mark))
                elif any(checks._is_group_reference(v) for v in values) or any(r in groups for r in checks._refs(values)):
                    out["sensitive_open"].append("%s is Sensitive %s and its Access holds a group" % (label, mark))
        if catch_relation and catch_id:
            linked = set(checks._refs(props.get(catch_relation)))
            if catch_id in linked:
                out["catch_all"].append(label)
    return out


# ---------------------------------------------------------------------------------------------
# The settings page

def merge_settings(old: Optional[dict], **changes: Any) -> dict:
    settings = dict(old or {})
    settings[SETTINGS_KEY] = SETTINGS_VERSION
    for key, value in changes.items():
        if value is None:
            continue
        if key in ("databases", "pages", "wikis", CONTAINERS_KEY) and isinstance(value, dict):
            merged = dict(settings.get(key) or {})
            for name, entry in value.items():
                merged[name] = dict(merged.get(name) or {}, **{k: v for k, v in entry.items() if v})
            settings[key] = merged
        else:
            settings[key] = value
    return settings


def _md_text(value: Any) -> str:
    """A value put in a Markdown line of a page: ``<`` escaped, so that Notion's parser does not
    read ``<word>`` as an unknown tag (a perimeter's ``<perso>`` came back
    ``\\<perso>`` with a ``markdown_parser_warning``). The JSON block is a code block, kept as sent."""
    return str(value).replace("\\<", "<").replace("<", "\\<")


def settings_markdown(settings: dict) -> str:
    """The content of the "abrain settings" page: a list for people, then the JSON block that
    ``/abrain:connect`` reads."""
    dbs = settings.get("databases") or {}
    bullets = [
        "Pack: %s %s" % (settings.get("pack"), settings.get("pack_version") or ""),
        "Modules on: %s" % (", ".join(settings.get("modules") or []) or "none"),
        "Perimeter: %s" % (settings.get("perimeter") or "not set"),
        "Workspace owner: %s" % (settings.get("owner_user_id") or "not set"),
    ]
    if settings.get("pack") == "company":
        bullets.append("Company group: %s (%s)" % (settings.get("company_group_name") or "not set", settings.get("company_group_id") or "no id yet"))
    catch = settings.get("catch_all") or {}
    if catch:
        bullets.append("Catch-all: %s in %s (%s)" % (catch.get("row"), catch.get("database"), catch.get("page_id") or "not created"))
    if settings.get("sensitive_values"):
        bullets.append("Sensitive values: %s" % ", ".join(settings["sensitive_values"]))
    bullets.append("Databases: %s" % (", ".join("%s (%s)" % (n, (e or {}).get("kind", "?")) for n, e in dbs.items()) or "none"))
    wikis = settings.get("wikis") or {}
    if wikis:
        bullets.append("Wikis: %s" % ", ".join("%s (left aside)" % n if (e or {}).get(ASIDE) else n if (e or {}).get("data_source_id") else "%s (not a wiki yet)" % n
                                               for n, e in sorted(wikis.items())))
    held = settings.get(CONTAINERS_KEY) or {}
    if held:
        bullets.append("Containers: %s" % ", ".join("%s (%s)" % (n, (e or {}).get("page_id") or "no page") for n, e in held.items()))
    lines = [
        "abrain keeps this workspace's settings on this page. /abrain:build-workspace, /abrain:module and "
        "/abrain:add-entity-type write it; each person's /abrain:connect reads it into the binding of their machine. "
        "Change it through those commands only.",
        "",
    ] + ["- " + _md_text(b) for b in bullets]
    lines += ["", "```json", settings_json(settings), "```"]
    return "\n".join(lines)


def settings_json(settings: dict) -> str:
    """The settings block: one key per line, and one database or page per line, each compact.
    A hook's text above 10,000 characters reaches Claude as a file and a preview, and the build's
    note carries this block whole: the company pack's, with its 100 view ids, took 10,490
    characters in the indented form; this one is about a quarter shorter."""
    def compact(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    lines = ["{"]
    keys = sorted(settings)
    for index, key in enumerate(keys):
        tail = "," if index < len(keys) - 1 else ""
        value = settings[key]
        if key in ("databases", "pages", "wikis") and isinstance(value, dict) and value:
            names = sorted(value)
            lines.append("%s:{" % compact(key))
            lines += ["%s:%s%s" % (compact(n), compact(value[n]), "," if i < len(names) - 1 else "") for i, n in enumerate(names)]
            lines.append("}" + tail)
        else:
            lines.append("%s:%s%s" % (compact(key), compact(value), tail))
    lines.append("}")
    return "\n".join(lines)


def current_names(databases: Optional[dict], resolved: dict) -> Tuple[dict, List[Tuple[str, str]]]:
    """``databases`` (a settings page's or a binding's, by name) with each name an earlier pack
    gave replaced by the pack's present one, and the (old, new) pairs replaced. A database already
    present under its new name is left alone: the old one then stays listed as it is."""
    out, renamed = {}, []
    names = set(databases or {})
    for name, entry in (databases or {}).items():
        new = checks.current_name(resolved, name)
        if new != name and new not in names:
            out[new] = dict(entry, formerly=name) if isinstance(entry, dict) else entry
            renamed.append((name, new))
        else:
            out[name] = entry
    return out, renamed


def beyond_pack(databases: Optional[dict], resolved: dict) -> Dict[str, str]:
    """name -> database id of what a settings page or a binding lists and the pack no longer declares: an earlier pack's databases, those it
    closes among them, or a workspace's own. Notion says whether one is in the trash only in its fetch, so each is fetched to be told apart."""
    named = current_names(databases, resolved)[0]
    return {n: checks.normalize_id(str(e.get("database_id") or "")) for n, e in named.items()
            if n not in resolved["databases"] and isinstance(e, dict) and checks.normalize_id(str(e.get("database_id") or ""))}


def _emptied_note(name: str, entry: dict, resolved: dict) -> str:
    """What a settings page or a binding that still names an emptied database is told (packs 3.0.0)."""
    return ("%s is emptied into %s by the %s pack %s: its rows are moved there, then it is archived natively once they read back, "
            "never deleted; it takes no new row" % (name, entry.get("into"), resolved["name"], resolved.get("version")))


def settings_problems(settings: dict, packs: Dict[str, dict]) -> List[str]:
    problems = []
    if settings.get(SETTINGS_KEY) != SETTINGS_VERSION:
        problems.append("the settings block is not abrain_settings version %d" % SETTINGS_VERSION)
    if checks.newer_note("", settings, packs):
        return problems  # judged against an earlier pack, what the later one brought would read as a fault: ``checks.newer_note`` says it instead
    try:
        resolved = resolved_pack(str(settings.get("pack")), settings.get("modules"), packs)
    except checks.PackError as error:
        return problems + [str(error)]
    dbs, renamed = current_names(settings.get("databases"), resolved)
    for old, new in renamed:
        problems.append("%s is named %s in this pack: /abrain:build-workspace typed again renames it" % (old, new))
    for name in build_order(resolved):
        entry = dbs.get(name) or {}
        if not checks.normalize_id(str(entry.get("data_source_id") or "")):
            problems.append("no data source id for %s" % name)
    emptied = emptied_databases(resolved)
    for name in dbs:
        if name in emptied:
            problems.append(_emptied_note(name, emptied[name], resolved))
        elif name not in resolved["databases"] and name not in closed_databases(resolved):
            problems.append("%s is not a database of the %s pack (an earlier pack's, or a workspace's own: the admin decides what becomes of it)" % (name, resolved["name"]))
    for key in ("perimeter", "owner_user_id"):
        if not settings.get(key):
            problems.append("no %s" % key)
    if resolved["levels"].get("access_property") and not settings.get("company_group_id"):
        problems.append("no company group id")
    return problems


# ---------------------------------------------------------------------------------------------
# The binding

def registry_relations(resolved: dict) -> List[str]:
    """The Agents registry's one-way relations to the entity databases: one per entity database, named after it."""
    db = resolved["databases"].get("Agents registry") or {"properties": {}}
    found = []
    for prop_name, spec in db["properties"].items():
        target = resolved["databases"].get(spec.get("to") or "") if spec["type"] == "relation" else None
        if spec["active"] and target is not None and target["kind"] == "entity" and not spec.get("generated"):
            found.append(prop_name)
    return found


def agents_from_rows(rows: List[Tuple[str, dict]], relations: Iterable[str] = ()) -> Dict[str, dict]:
    """The Agents registry's rows as the binding keeps them: agent id -> ``enabled``, ``may_write``, ``highest_level``, ``kind``,
    ``page_id``, ``rights`` when a person chose what it writes alone (``lib/rights.py``), and the scope a re-run of setup keeps: ``person`` (``user://`` forms), ``workspaces`` and ``entities``, the
    page ids each of the given ``relations`` holds."""
    agents: Dict[str, dict] = {}
    for page_id, props in rows:
        ident = checks._first(props.get("Agent id"))
        if not ident:
            continue
        ident = ident.strip()
        enabled = checks._checkbox(props.get("Enabled"))
        people = [checks.person_value(r) or r for r in checks._refs(props.get("Person"))]
        entities = {}
        for name in relations:
            ids = [i for i in (checks.normalize_id(r) for r in checks._refs(props.get(name))) if i]
            if ids:
                entities[name] = ids
        chosen = rights.parse(props)
        agents[ident] = {"enabled": bool(enabled), "may_write": [str(v) for v in checks._as_list(props.get("May write"))],
                         "highest_level": checks._first(props.get("Highest level")),
                         "kind": checks._first(props.get("Kind")), "page_id": page_id,
                         "person": people, "workspaces": [str(v) for v in checks._as_list(props.get("Workspaces"))],
                         "entities": entities, **({"rights": chosen} if chosen else {})}
    return agents


def view_list(values: Any) -> List[str]:
    """View ids as the settings page and the binding keep them: 32 hex digits, once each, sorted."""
    if isinstance(values, str):
        values = [values]
    return sorted({i for i in (checks.normalize_id(str(v)) for v in (values or []) if v) if i})


def database_entry(entry: Any) -> dict:
    """A database's entry in the binding: ``database_id``, ``data_source_id`` and, when the
    settings page lists them, ``view_ids`` (``binding_icons`` adds the pack's ``icon``)."""
    entry = entry if isinstance(entry, dict) else {}
    out = {"database_id": entry.get("database_id"), "data_source_id": entry.get("data_source_id")}
    views = view_list(entry.get("view_ids"))
    if views:
        out["view_ids"] = views
    return out


# A wiki's or a pack page's entry in the binding; ``title`` is a wiki's own title, which the place of its pages
# names, and ``title_property`` the name of its title property, which takes the workspace's language and which a filter on a page's
# title needs.
# ``left_aside``: the admin gave ``--wiki "<wiki>=none"``. No list asks for it, no step completes it and no new page is said to go there, while
# the guard goes on reading in it whose page is whose.
ASIDE = "left_aside"
WIKI_KEYS = ("page_id", "data_source_id", "title", "title_property", ASIDE)


def compose_binding(connection: str, settings: dict, me: dict, agents: Dict[str, dict],
                    settings_page_id: Optional[str]) -> dict:
    pages = {"settings": {"page_id": settings_page_id}} if settings_page_id else {}
    for name, entry in (settings.get("pages") or {}).items():
        pages[name] = {k: v for k, v in (entry or {}).items() if k in WIKI_KEYS and v}
    catch = settings.get("catch_all") or {}
    binding = {
        "connection": connection,
        "pack": settings.get("pack"),
        "pack_version": settings.get("pack_version"),
        "modules": list(settings.get("modules") or []),
        "perimeter": settings.get("perimeter"),
        "workspace_id": settings.get("workspace_id"),
        "workspace_name": settings.get("workspace_name"),
        "owner_user_id": settings.get("owner_user_id"),
        "bound_user_id": me.get("user_id"),
        "bound_user_name": me.get("user_name"),
        "bound_person": checks.person_value(me.get("user_id")),  # the form a people property takes
        "owner_person": checks.person_value(settings.get("owner_user_id")),
        "databases": {n: database_entry(e) for n, e in (settings.get("databases") or {}).items()},
        "pages": pages,
        "page_ids": [catch["page_id"]] if catch.get("page_id") else [],
        "catch_all": catch,
        "agents": agents,
    }
    if settings.get("first_pack_version"):
        binding["first_pack_version"] = settings["first_pack_version"]  # whether an earlier version wrote there (``starttext.OLDER_PAGES``)
    if settings.get("parent_page_id"):
        binding["parent_page_id"] = settings["parent_page_id"]
    if settings.get("company_group_id"):
        binding["company_group_id"] = settings["company_group_id"]
    if settings.get("group_ids"):
        binding["group_ids"] = list(settings["group_ids"])
    if settings.get("owner_only_projects"):
        binding["owner_only_projects"] = list(settings["owner_only_projects"])
    if marketplace(settings):
        binding["marketplace"] = marketplace(settings)
    wikis = {n: {k: v for k, v in (e or {}).items() if k in WIKI_KEYS and v}
             for n, e in (settings.get("wikis") or {}).items() if isinstance(e, dict)}
    if any(wikis.values()):
        binding["wikis"] = {n: e for n, e in wikis.items() if e}
    held = {n: {"page_id": e["page_id"]} for n, e in (settings.get(CONTAINERS_KEY) or {}).items() if isinstance(e, dict) and e.get("page_id")}
    if held:
        binding[CONTAINERS_KEY] = held  # packs 3.0.5: the start text names them; the doctor checks them
    return binding


_MARKETPLACE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


def marketplace(held: Optional[dict]) -> Optional[str]:
    """The marketplace a settings page or a binding names, or None: it goes into a repository's settings and a command a person pastes, so
    anything but letters, digits, « . », « _ » and « - » is no name."""
    name = str((held or {}).get("marketplace") or "").strip()
    return name if _MARKETPLACE.fullmatch(name) else None


def marketplace_source(name: str) -> str:
    """What ``claude plugin marketplace add`` takes for that marketplace: this plugin's own repository, when it is its own marketplace that is named
    (https://code.claude.com/docs/en/plugins/install#add-a-marketplace). A plugin is not installed from a marketplace nobody added."""
    try:
        own = json.loads(session.MANIFEST.with_name("marketplace.json").read_text(encoding="utf-8")).get("name")
        address = str(json.loads(session.MANIFEST.read_text(encoding="utf-8")).get("repository") or "")
    except (OSError, ValueError):
        own, address = None, ""
    return address.split("github.com/", 1)[1] if name == own and "github.com/" in address else "<the address of the marketplace %s>" % name


def settings_of(binding: dict, resolved: dict) -> dict:
    """The settings page's block as a binding remembers it (``compose_binding`` the other way), for a page that is gone. It does not hold the
    company group's name, nor a key a person added to the page by hand."""
    pages = {n: dict(e) for n, e in (binding.get("pages") or {}).items() if n != "settings" and isinstance(e, dict)}
    kinds = {n: {"kind": db["kind"], "module": db["module"]} for n, db in resolved["databases"].items()}
    keys = ("pack", "pack_version", "first_pack_version", "modules", "perimeter", "workspace_id", "workspace_name", "owner_user_id", "catch_all", "parent_page_id",
            "company_group_id", "group_ids", "owner_only_projects", "marketplace", "wikis", CONTAINERS_KEY)
    tied = {w["name"] for w in pack_wikis(resolved) if w.get("page")}  # a pack page's, which ``binding_wikis`` adds
    known = dict({k: binding[k] for k in keys if binding.get(k)}, wikis={n: e for n, e in (binding.get("wikis") or {}).items() if n not in tied})
    return dict({k: v for k, v in known.items() if v}, **{SETTINGS_KEY: SETTINGS_VERSION, "pages": pages, "databases": {
        n: dict(kinds.get(n) or {}, **{k: v for k, v in e.items() if k in ("database_id", "data_source_id", "view_ids") and v})
        for n, e in (binding.get("databases") or {}).items() if isinstance(e, dict)}})


# The v3 wikis in the binding: /abrain:connect records each wiki the settings page
# names (``wikis``: written by the admin's /abrain:build-workspace --wiki, each wiki's data source read from its fetch) and the
# Brain manual's bootstrap page (``pages.bootstrap``), so that ingest writes a wiki page by the wiki's data source
# and the guard knows a page there as a wiki page. A wiki the pack ties to one of its pages (``page``: the company's main wiki is
# the wiki page) is that page. Never found by its title: a workspace may hold a real and a scratch structure.
BOOTSTRAP = "bootstrap"


def pack_wikis(resolved: dict) -> List[dict]:
    """The pack's wikis a workspace holds (fate new or kept), in the pack's order."""
    return [w for w in resolved.get("wikis") or [] if w.get("fate") in ("new", "kept")]


def binding_wikis(binding: dict, packs: Dict[str, dict]) -> dict:
    """The binding with ``wikis`` completed by each pack wiki that is one of the pack's pages (the company's main wiki: its
    wiki page), from ``pages``. A pack that cannot be resolved leaves the binding as it is."""
    try:
        resolved = resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
    except checks.PackError:
        return binding
    for wiki in pack_wikis(resolved):
        entry = {k: v for k, v in (((binding.get("pages") or {}).get(wiki.get("page") or "") or {}).items()) if k in WIKI_KEYS and v}
        if wiki.get("page") and entry and wiki["name"] not in (binding.get("wikis") or {}):
            binding.setdefault("wikis", {})[wiki["name"]] = entry
    return binding


def wiki_report(binding: dict, resolved: dict) -> Tuple[List[Tuple[str, dict]], List[str], Optional[str]]:
    """(the pack's wikis the binding records, with their entry; those it does not; the bootstrap page's id or None). One left aside is in neither."""
    recorded, missing = [], []
    wikis = binding.get("wikis") or {}
    for wiki in pack_wikis(resolved):
        entry = wikis.get(wiki["name"]) or ((binding.get("pages") or {}).get(wiki["page"]) if wiki.get("page") else None) or {}
        if entry.get(ASIDE):
            continue
        if entry.get("page_id") or entry.get("data_source_id"):
            recorded.append((wiki["name"], entry))
        else:
            missing.append(wiki["name"])
    boot = ((binding.get("pages") or {}).get(BOOTSTRAP) or {}).get("page_id")
    return recorded, missing, boot


WIKI_FIX = ('the admin\'s /abrain:build-workspace --wiki "<wiki>=<its page>" (repeated per wiki; "bootstrap=<page>" for the Brain '
            'manual\'s bootstrap page) records them on the settings page, then /abrain:connect on each machine')


def wiki_summary(binding: dict, resolved: dict) -> str:
    """One sentence for /abrain:connect: the wikis recorded (each with its data source, or a page not turned into a wiki yet),
    those not recorded, and the bootstrap page, with how to record what is missing."""
    recorded, missing, boot = wiki_report(binding, resolved)
    parts = ["%s (%s)" % (n, "collection://%s" % e["data_source_id"] if e.get("data_source_id") else "a page, not a wiki yet") for n, e in recorded]
    text = "Wikis recorded: %s" % (", ".join(parts) or "none")
    if missing:
        text += "; not recorded: %s" % ", ".join(missing)
    aside = [n for n, e in sorted((binding.get("wikis") or {}).items()) if isinstance(e, dict) and e.get(ASIDE)]
    if aside:
        text += "; left aside: %s" % ", ".join(aside)
    text += "; %s" % ("the Brain manual's bootstrap page %s" % boot if boot else "no bootstrap page")
    if missing or not boot:
        text += ": " + WIKI_FIX
    return text + "."


def binding_icons(binding: dict, packs: Dict[str, dict]) -> dict:
    """The binding with each database's icon from the installed pack: the
    skills that create a row read it there, with the ids. A pack that cannot
    be resolved leaves the binding as it is."""
    try:
        resolved = resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
    except checks.PackError:
        return binding
    for name, entry in (binding.get("databases") or {}).items():
        icon = (resolved["databases"].get(name) or {}).get("icon")
        if icon and isinstance(entry, dict):
            entry["icon"] = icon
    return binding


def binding_problems(binding: dict, packs: Dict[str, dict], me: Optional[dict] = None) -> List[str]:
    """What makes the guard refuse, or misjudge, the writes of this binding."""
    problems = []
    for key in ("pack", "perimeter", "bound_user_id", "owner_user_id"):
        if not binding.get(key):
            problems.append("no %s" % key)
    newer = checks.newer_note(binding.get("connection"), binding, packs)
    if newer:
        return problems + [newer]
    try:
        resolved = resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
    except checks.PackError as error:
        return problems + [str(error)]
    dbs, renamed = current_names(binding.get("databases"), resolved)
    for old, new in renamed:
        problems.append("%s is named %s in this pack: the admin types /abrain:build-workspace again, then /abrain:connect" % (old, new))
    for name in build_order(resolved):
        entry = dbs.get(name) if isinstance(dbs.get(name), dict) else {}
        if not checks.normalize_id(str(entry.get("data_source_id") or "")):
            problems.append("no data source id for %s" % name)
    emptied = emptied_databases(resolved)
    for name in dbs:
        if name in emptied:
            problems.append(_emptied_note(name, emptied[name], resolved))
        elif name not in resolved["databases"] and name not in closed_databases(resolved):
            problems.append("%s is in the binding but not in the %s pack" % (name, resolved["name"]))
    if resolved["levels"].get("access_property") and not binding.get("company_group_id"):
        problems.append("no company group id: the internal level has no group to name, and the guard lets a Sensitive row through only with "
                        "the person writing alone in its Access")
    for name in resolved.get("modules_retired") or []:
        problems.append("the settings page names the module %s, which the %s pack %s has retired (%s): nothing is refused for it, and "
                        "/abrain:build-workspace typed again rewrites the settings page without it" % (
                            name, resolved["name"], resolved.get("version"), resolved["retired_modules"].get(name)))
    for ident, row in (binding.get("agents") or {}).items():
        unknown = [d for d in (row or {}).get("may_write") or [] if checks._database_by_name(resolved, d) is None and d not in closed_databases(resolved)]
        if unknown:
            problems.append("agent %s may write %s, which the pack does not declare" % (ident, ", ".join(unknown)))
        fields = [f for f in ((row or {}).get("rights") or {}).get("fields") or [] if f not in resolved["fields"]]
        if fields:
            problems.append("agent %s writes alone the field %s, which the pack does not have here: it is asked for each write there" % (ident, ", ".join(fields)))
        level = (row or {}).get("highest_level")
        if level and level not in (resolved["levels"].get("order") or []):
            problems.append("agent %s has the Highest level %r" % (ident, level))
    if me:
        workspace = checks.normalize_id(str(binding.get("workspace_id") or ""))
        if workspace and me.get("workspace_id") and workspace != me["workspace_id"]:
            problems.append("the connection reaches workspace %s, the settings page names %s" % (me["workspace_id"], workspace))
        if me.get("user_id") and checks.normalize_id(str(binding.get("bound_user_id") or "")) not in (None, me["user_id"]):
            problems.append("the binding's Notion user is not the user this connection signs in as")
    return problems


def binding_changes(old: Optional[dict], new: dict) -> List[str]:
    if not old:
        return ["new binding"]
    changes = []
    for key in sorted(set(old) | set(new)):
        if key in ("databases", "agents", "pages", "wikis"):
            before, after = old.get(key) or {}, new.get(key) or {}
            added = sorted(set(after) - set(before))
            removed = sorted(set(before) - set(after))
            changed = sorted(k for k in set(after) & set(before) if after[k] != before[k])
            for label, names in (("added", added), ("removed", removed), ("changed", changed)):
                if names:
                    changes.append("%s %s: %s" % (key, label, ", ".join(names)))
        elif old.get(key) != new.get(key):
            changes.append("%s changed" % key)
    return changes


def write_text(path: Path, text: str, mode: int = 0o644) -> None:
    """Write through a temporary file and ``os.replace``. A path that is a symbolic link is written at its target, so the link
    stays (a ``CLAUDE.md`` linked to ``AGENTS.md`` is never split in two); whether that target may be written is the caller's
    check (``outside``)."""
    path = Path(path)
    if path.is_symlink():
        path = Path(os.path.realpath(str(path)))
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_binding(folder: Path, binding: dict) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / ("%s.json" % binding["connection"])
    write_text(path, json.dumps(binding, indent=2, ensure_ascii=False, sort_keys=True) + "\n", 0o600)
    return path


# ---------------------------------------------------------------------------------------------
# A repository's abrain lines and its registry row

MARK_START = session.BLOCK_START  # the strings stay: the template slot and every repository set up hold them
MARK_END = "<!-- abrain setup end -->"
# The format's version, inside the markers, as GBrain's block carries its own ("gbrain brain-first v2: managed by gbrain and replaced
# on upgrade; edit outside these markers", https://github.com/garrytan/gbrain/blob/555ccfb/src/core/setup/brain-first.ts#L65).
# Claude Code strips a block-level HTML comment from a CLAUDE.md before Claude reads it, so it costs no token there
# (https://code.claude.com/docs/en/memory#how-claude-md-files-load); for an AGENTS.md this is not verified.
FORMAT_COMMENT = ("<!-- abrain lines, format 2: written by /abrain:setup from the entities this agent is assigned; a re-run rewrites "
                  "everything between these two markers. The repository's own rules go outside them. -->")
DAMAGED = "left as it is: damaged markers"
_CONTEXT = ("- %s context starts at the entity pages below: each holds its entity's compiled truth, and its timeline, decisions and "
            "facts are rows that link to it.")
_SIDE_TEXT = "- This repository belongs to the %s workspace; the abrain start text names this machine's connection to it."


def _text_of(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else None
    except (OSError, UnicodeDecodeError, RuntimeError, ValueError):
        return None


def _real(path: Path) -> str:
    return os.path.realpath(str(path))


def _inside(root: Path, path: Path) -> bool:
    base, real = _real(root), _real(path)
    return real == base or real.startswith(base.rstrip(os.sep) + os.sep)


def _through_link(root: Path, path: Path) -> Path:
    """A link's target when it is inside the repository (written there, the link kept); the link itself otherwise, which
    ``outside`` then names, so that nothing writes out of the repository."""
    if path.is_symlink() and _inside(root, path):
        return Path(_real(path))
    return path


def shown(root: Path, path: Path) -> str:
    """A file's path as a note names it: relative to the repository's root when inside it, else whole."""
    return os.path.relpath(_real(path), _real(root)) if _inside(root, path) and not Path(path).is_symlink() else str(path)


def outside(root: Path, path: Path) -> Optional[str]:
    """Why setup leaves this instruction file as it is, or None: a link whose target is outside the repository (a write never
    breaks a link, and never goes out of the repository)."""
    if Path(path).is_symlink() and not _inside(root, path):
        return ("%s is a link to %s, outside the repository: setup leaves it as it is, and writes no lines; a link inside the "
                "repository, or a plain file, takes them" % (Path(path).name, _real(path)))
    return None


_IMPORT = re.compile(r"^@(?:\./)?AGENTS\.md\s*$")


def _imports_agents(text: Optional[str], prefix: str = "") -> bool:
    return any(re.match(r"^@(?:\./)?%sAGENTS\.md\s*$" % re.escape(prefix), line.strip()) for line in (text or "").splitlines())


def _only_imports_agents(text: str) -> bool:
    """A CLAUDE.md whose own lines, blank lines and HTML comments aside, are the one import of AGENTS.md (the project template's)."""
    own = [line.strip() for line in re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL).splitlines() if line.strip()]
    return bool(own) and all(_IMPORT.match(line) for line in own)


def _holds_markers(text: Optional[str]) -> bool:
    lines = (text or "").splitlines()
    return MARK_START in lines or MARK_END in lines


def instruction_file(root: Path) -> Path:
    """Where the abrain lines go, first match wins, on Claude Code's loading rules
    (https://code.claude.com/docs/en/memory#agents-md): (1) the file whose markers already hold them, so a re-run never moves
    them; (2) a ``CLAUDE.md`` that is a link: its target, inside the repository; (3) a ``CLAUDE.md`` that imports ``AGENTS.md`` and
    holds nothing else of its own: ``AGENTS.md``; (4) no ``CLAUDE.md`` nor ``.claude/CLAUDE.md`` and an ``AGENTS.md``:
    ``AGENTS.md``; (5) only ``.claude/CLAUDE.md``: that file; (6) else ``CLAUDE.md``, created if absent."""
    root = Path(root)
    for name in session.INSTRUCTION_FILES:
        path = root / name
        if _holds_markers(_text_of(path)):
            return _through_link(root, path)
    claude, dot, agents = root / "CLAUDE.md", root / ".claude" / "CLAUDE.md", root / "AGENTS.md"
    if claude.is_symlink():
        return _through_link(root, claude)
    text = _text_of(claude)
    if text is not None and _only_imports_agents(text):
        return agents
    if not claude.exists() and not dot.exists() and agents.exists():
        return _through_link(root, agents)
    if not claude.exists() and dot.exists():
        return _through_link(root, dot)
    return claude


def unread_reason(root: Path, path: Path, home: Optional[Path] = None) -> Optional[str]:
    """Why Claude does not read the file that holds the lines, with Claude Code's default Project instructions
    (``claude-md-or-agents-md``), or None when it does. Only an ``AGENTS.md`` can be passed over: a ``CLAUDE.md``,
    ``.claude/CLAUDE.md`` or ``CLAUDE.local.md`` in the working directory or a directory above it counts in its place, the person's
    own ``~/.claude/CLAUDE.md`` and the filesystem root aside (https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md);
    an import of it from one of them, or a ``CLAUDE.md`` linked to it, reads it."""
    root, path = Path(root), Path(path)
    if Path(_real(path)).name != "AGENTS.md" or _real(path.parent) != _real(root):
        return None
    claude, dot, local = root / "CLAUDE.md", root / ".claude" / "CLAUDE.md", root / "CLAUDE.local.md"
    if claude.is_symlink() and _real(claude) == _real(path):
        return None
    if _imports_agents(_text_of(claude)) or _imports_agents(_text_of(local)) or _imports_agents(_text_of(dot), "../"):
        return None
    mine = _real(Path(home if home is not None else Path.home()) / ".claude" / "CLAUDE.md")
    found = [p for p in (claude, dot, local) if p.exists()]
    folder = Path(_real(root)).parent
    while folder.parent != folder:  # Claude Code skips the filesystem root when it checks parent directories
        found += [p for p in (folder / "CLAUDE.md", folder / ".claude" / "CLAUDE.md", folder / "CLAUDE.local.md")
                  if p.exists() and _real(p) != mine]
        folder = folder.parent
    if not found:
        return None
    return ("Claude does not read AGENTS.md, which holds the abrain lines: %s counts as the project's instructions in its place "
            "(https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md). The documented fixes: a CLAUDE.md beside "
            "AGENTS.md holding the line @AGENTS.md, or Project instructions set to claude-md-and-agents-md in user settings "
            "(https://code.claude.com/docs/en/memory#choose-which-instruction-files-load); setup makes neither, since either changes "
            "what every session in this repository reads" % ", ".join(str(p) for p in found))


# An entity line: its database, ", <side> workspace" when the entity is of the other workspace, its name,
# its page link, and ` · wiki <link>` when it has a wiki page. Format 1's lines (no side, no wiki) read the same.
ENTITY_LINE = re.compile(r"^- Entity page \(([^),]+)(?:, (company|personal) workspace)?\): (.*), (https://app\.notion\.com/p/[0-9a-f]{32})"
                         r"(?: · wiki (https://app\.notion\.com/p/[0-9a-f]{32}))?\s*$", re.MULTILINE)
_OLD_PAGE_LINE = re.compile(r"\(connection ([^)\s]+)\) and serves the (project|dossier) (https://app\.notion\.com/p/[0-9a-f]{32})")


def _side(pack: Optional[str]) -> str:
    return "company" if pack == "company" else "personal"


def abrain_block(pack: str, agent_id: Optional[str] = None, entities: Optional[List[dict]] = None) -> List[str]:
    """The bullet lines of format 2, for a company or a personal workspace. No connection
    name: each machine finds its own. ``agent_id``: none in a folder with no origin address, whose writes stay its
    person's. ``entities``: the entity pages the agent is tied to, each ``{"database", "title", "url"}`` with an optional ``wiki``
    link and ``side``, any entity type and either workspace; with none, no link and no context sentence."""
    side = _side(pack)
    entities = list(entities or [])
    lines = ["- Knowledge and memory live in Notion; the abrain plugin carries the map, the skills and the write guard.",
             _SIDE_TEXT % side]
    if agent_id:
        lines.append("- Agent id %s." % agent_id)
    if entities:
        lines.append(_CONTEXT % ("This agent's" if agent_id else "This repository's"))
    for entity in entities:
        title = " ".join(str(entity.get("title") or "untitled").split())
        other = entity.get("side") and entity["side"] != side
        line = "- Entity page (%s%s): %s, %s" % (entity["database"], ", %s workspace" % entity["side"] if other else "", title, entity["url"])
        if entity.get("wiki"):
            line += " · wiki %s" % entity["wiki"]
        lines.append(line)
    own = [e for e in entities if (e.get("side") or side) == side and e["database"] == ("Projects" if side == "company" else "Dossiers")]
    if len(own) == 1:
        thing = "project" if side == "company" else "dossier"
        lines.append("- Its tasks are that %s's %s, each linking its GitHub issue." % (thing, "backlog" if side == "company" else "tasks"))
    lines.append("- Code, skills and scripts live here; knowledge goes to Notion, not to files in this repository.")
    return lines


def lines_side(text: Optional[str]) -> Optional[str]:
    """The workspace the lines name, company or personal, in either format."""
    found = session._SIDE_LINE.search(text or "")
    return found.group(1) if found else None


def entities_in_lines(text: Optional[str]) -> List[dict]:
    """The entity pages the abrain lines already name, each ``{"database", "title", "url", "wiki", "side"}``, kept by a setup run
    again, in either format: format 1's ``(connection X)`` lines are read, and the older single line
    « and serves the project <url> » too. Each keeps its side: the lines' own, or the one its line names."""
    text = text or ""
    old = _OLD_PAGE_LINE.search(text)
    if old:
        return [{"database": "Projects" if old.group(2) == "project" else "Dossiers", "title": None, "url": old.group(3), "wiki": None,
                 "side": "company" if old.group(2) == "project" else "personal"}]
    side = lines_side(text)
    if not side and MARK_START not in text.splitlines():
        return []
    return [{"database": m.group(1), "title": m.group(3), "url": m.group(4), "wiki": m.group(5), "side": m.group(2) or side or "company"}
            for m in ENTITY_LINE.finditer(text)]


def block_state(text: str) -> Tuple[str, str]:
    """("none" | "whole" | "older" | "damaged", what): the abrain markers of an instruction file. ``older``: a start marker
    without its end above abrain's own lines (an ``Agent id abr-`` line), which a re-run rewrites; anything else that is not one
    start and one end, in that order, is damaged, and left as it is (GBrain: "a hand-edited block with damaged markers is left
    alone and reported", https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/setup.md?plain=1#L337-L338)."""
    lines = (text or "").splitlines()
    starts = [i for i, l in enumerate(lines) if l == MARK_START]
    ends = [i for i, l in enumerate(lines) if l == MARK_END]
    if not starts and not ends:
        return "none", "no abrain lines"
    if len(starts) == 1 and len(ends) == 1 and ends[0] > starts[0]:
        return "whole", "both markers"
    if len(starts) == 1 and not ends:
        end = starts[0] + 1
        while end < len(lines) and (lines[end].startswith("- ") or lines[end].strip() == "## Knowledge" or _head_line(lines[end])):
            end += 1
        if any(session._AGENT_LINE.search(l) for l in lines[starts[0] + 1:end]):
            return "older", "a start marker without its end, above abrain's lines"
        return "damaged", "a start marker without its end, above lines that are not abrain's"
    if not starts:
        return "damaged", "an end marker without its start"
    if len(starts) > 1 or len(ends) > 1:
        return "damaged", "%d start and %d end markers" % (len(starts), len(ends))
    return "damaged", "the end marker above the start marker"


def _head_line(line: str) -> bool:
    return line == FORMAT_COMMENT or bool(session._RIGHTS_LINE.match(line))


def place_block(text: str, bullets: List[str], chosen: Optional[str] = None) -> Tuple[str, str]:
    """(new text, how): the abrain lines placed in an instruction file, the format comment inside the markers. Lines between the
    two markers are replaced; an older block with the start marker only is replaced up to its last bullet when its lines are
    abrain's; else the lines go under an existing ``## Knowledge`` heading, or in a new one at the end. Every other line of the
    file is kept. ``chosen``, when a person last chose the agent's rights, is stamped under the format comment, so that another
    machine knows its copy is old. Damaged markers (``block_state``) leave the file as it is, ``how`` starting with ``DAMAGED``."""
    state, what = block_state(text)
    if state == "damaged":
        return text, "%s (%s): the abrain lines are not written; mend or remove the markers, then run /abrain:setup again" % (DAMAGED, what)
    lines = text.splitlines()
    head = [MARK_START, FORMAT_COMMENT] + (["<!-- abrain rights %s -->" % chosen] if chosen else [])
    if state == "whole":
        start = lines.index(MARK_START)
        end = lines.index(MARK_END, start)
        heading = [l for l in lines[start + 1:end] if l.strip() == "## Knowledge"][:1]
        new = lines[:start] + head + heading + bullets + [MARK_END] + lines[end + 1:]
        how = "replaced the abrain lines"
    elif state == "older":
        start = lines.index(MARK_START)
        end = start + 1
        heading = []
        while end < len(lines) and _head_line(lines[end]):
            end += 1
        if end < len(lines) and lines[end].strip() == "## Knowledge":
            heading = [lines[end]]
            end += 1
        while end < len(lines) and lines[end].startswith("- "):
            end += 1
        new = lines[:start] + head + heading + bullets + [MARK_END] + lines[end:]
        how = "replaced the abrain lines (older block without its end marker)"
    elif any(l.strip() == "## Knowledge" for l in lines):
        at = next(i for i, l in enumerate(lines) if l.strip() == "## Knowledge")
        new = lines[:at + 1] + head + bullets + [MARK_END] + lines[at + 1:]
        how = "added the abrain lines under the existing Knowledge heading; its other lines are kept"
    else:
        new = lines + ([""] if lines and lines[-1].strip() else []) + head + ["## Knowledge"] + bullets + [MARK_END]
        how = "added a Knowledge section with the abrain lines"
    return "\n".join(new) + "\n", how


def plugin_name(manifest: Path = session.MANIFEST) -> str:
    """The plugin's name, from its manifest (``.claude-plugin/plugin.json``)."""
    try:
        return str(json.loads(Path(manifest).read_text(encoding="utf-8")).get("name") or "abrain")
    except (OSError, ValueError):
        return "abrain"


def repository_settings(settings_text: Optional[str], plugin_key: Optional[str] = None) -> Tuple[str, List[str]]:
    """(new text of a repository's ``.claude/settings.json``, the keys changed), in one write, every other
    key kept: ``autoMemoryEnabled: false`` in every repository (knowledge goes to Notion, not to Claude Code's
    automatic memory), and, when ``plugin_key``
    (``<plugin>@<marketplace>``) is given, ``enabledPlugins[plugin_key]: true``, which turns the plugin on
    for everyone in the repository without installing it (https://code.claude.com/docs/en/settings-reference#automemoryenabled,
    https://code.claude.com/docs/en/settings-reference#enabledplugins, https://code.claude.com/docs/en/plugins/org#require-plugins-per-repository).
    A file that is not a JSON object, or whose ``enabledPlugins`` is not one, raises ValueError: it is
    never overwritten."""
    data: Dict[str, Any] = {}
    if settings_text and settings_text.strip():
        data = json.loads(settings_text)
        if not isinstance(data, dict):
            raise ValueError("the project settings file is not a JSON object")
    changed: List[str] = []
    if data.get("autoMemoryEnabled") is not False:
        data["autoMemoryEnabled"] = False
        changed.append("autoMemoryEnabled")
    if plugin_key:
        plugins = data.get("enabledPlugins")
        if plugins is not None and not isinstance(plugins, dict):
            raise ValueError("enabledPlugins in the project settings file is not a JSON object")
        if (plugins or {}).get(plugin_key) is not True:
            data["enabledPlugins"] = dict(plugins or {}, **{plugin_key: True})
            changed.append("enabledPlugins")
    if not changed:
        return settings_text or "", []
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n", changed


def repository_url(origin: str) -> Optional[str]:
    normal = session.normalize_origin(origin)
    return "https://%s" % normal if normal else None


def registry_row(*, name: str, agent_id: str, kind: str, person_id: str, connection: str, resolved: dict,
                 may_write: Optional[List[str]] = None, highest_level: Optional[str] = None,
                 repository: Optional[str] = None, company_group_id: Optional[str] = None,
                 entities: Optional[List[dict]] = None, existing: Optional[dict] = None, relations: bool = True) -> dict:
    """The properties of an Agents registry row, in the form ``notion-create-pages`` and ``notion-update-page`` take
    (checkbox ``__YES__``/``__NO__``, people and multi-selects as lists; a person as ``user://`` and the id with its dashes, a
    group as ``space_permission_group-`` and its id).

    With no ``existing`` row, the create: every property, Enabled ticked. With the ``existing`` row (``agents_from_rows``' entry),
    the update keeps the scope a person set (GBrain: "a re-run keeps the recorded answers; a flag changes one",
    https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/setup.md?plain=1#L40-L43): it sends Name, Agent id, Kind,
    Repository and the entity relations, Person and Workspaces merged with the row's, and Highest level only when the flag names
    it; never Enabled, May write or Access, so a disabled agent is never ticked again.

    ``entities``: the entity pages the agent is tied to, each in the registry's one-way relation named after its
    database; an entity of the other workspace stays out, since a Notion relation stays within its workspace. Every
    such relation is written, empty when the agent is tied to none of its rows, so that an update unties what is no longer named;
    ``relations=False`` sends none (a run that found the entities in the row itself never sends them back)."""
    db = resolved["databases"]["Agents registry"]
    me = checks.person_value(person_id) or person_id
    props: Dict[str, Any] = {"Name": name, "Agent id": agent_id, "Kind": kind}
    if repository:
        props["Repository"] = repository
    if existing is None:
        props.update({"Person": [me], "Workspaces": [connection], "Enabled": "__YES__"})
        if may_write is None:
            may_write = [n for n in build_order(resolved) if resolved["databases"][n]["kind"] in ("record", "entity")]
        props["May write"] = list(may_write)
        if "Highest level" in db["properties"]:
            props["Highest level"] = highest_level or "internal"
        if "Access" in db["properties"]:
            props["Access"] = ([checks.group_value(company_group_id)] if (company_group_id and kind == "Repository agent") else [me])
    else:
        people = list(existing.get("person") or [])
        props["Person"] = people + ([me] if me not in people else [])
        spaces = list(existing.get("workspaces") or [])
        props["Workspaces"] = spaces + ([connection] if connection not in spaces else [])
        if highest_level and "Highest level" in db["properties"]:
            props["Highest level"] = highest_level
    if relations:
        side = resolved.get("name")
        own = [e for e in entities or [] if (e.get("side") or side) == side]
        for prop_name in registry_relations(resolved):
            props[prop_name] = [e["url"] for e in own if e["database"] == db["properties"][prop_name]["to"]]
    return props


# ---------------------------------------------------------------------------------------------
# /abrain:open: which rows are widened

def _level_rank(level: Optional[str], resolved: dict) -> int:
    order = list((resolved.get("levels") or {}).get("order") or ["private", "shared", "internal", "public"])
    return order.index(level) if level in order else -1


def sensitive_records(resolved: dict, rows: Dict[str, List[Tuple[str, dict]]]) -> Dict[str, str]:
    """page id -> title of the record rows marked Sensitive among ``rows``."""
    levels = (resolved.get("levels") or {}).get("sensitive") or {}
    out: Dict[str, str] = {}
    for name, found in rows.items():
        db = resolved["databases"].get(name) or {}
        if db.get("kind") != "record" or levels.get("property") not in db["properties"]:
            continue
        for page_id, raw in found:
            props = checks._normalize_properties(raw, db.get("title"))
            if checks._first(props.get(levels["property"])) not in (None, "", levels.get("none", "None")):
                out[checks.normalize_id(str(page_id)) or str(page_id)] = str(checks._first(props.get(db.get("title"))) or "untitled")
    return out


def open_selection(resolved: dict, binding: dict, rows: Dict[str, List[Tuple[str, dict]]], target: List[str],
                   project_id: Optional[str] = None, estimates: Optional[Dict[str, dict]] = None,
                   excepted: Iterable[str] = (), sensitive: Optional[Dict[str, str]] = None) -> Tuple[List[dict], List[dict]]:
    """(rows to widen, rows kept with their reason) for ``/abrain:open``. ``rows`` maps a
    database name to the rows the session read of it; ``target`` is the Access they take.

    A row is widened when it is private to the workspace owner (Access holds the owner alone),
    its Sensitive mark is None, it is linked to the project being opened (records), the import's
    estimate is not narrower than the target, the person did not except it, and none of its relations names a record marked
    Sensitive (``sensitive``, page id -> title, those the command read, with those of ``rows``). A Sources row is
    never widened here: the records that cite it are not on its row (a derived
    record is never wider than its sources)."""
    estimates = {checks.normalize_id(k) or k: v for k, v in (estimates or {}).items()}
    excepted_ids = [str(e).replace("-", "").lower() for e in excepted if str(e).strip()]
    owner = checks.normalize_id(str(binding.get("owner_user_id") or ""))
    levels = resolved.get("levels") or {}
    access_prop = levels.get("access_property") or "Access"
    sensitive_prop = (levels.get("sensitive") or {}).get("property")
    none_value = (levels.get("sensitive") or {}).get("none", "None")
    target_level = checks.level_of(target, binding)
    project = checks.normalize_id(str(project_id or "")) if project_id else None
    widen: List[dict] = []
    keep: List[dict] = []
    private_ids, open_ids = set(), set()
    candidates = []
    for db_name, db_rows in rows.items():
        db = resolved["databases"].get(db_name)
        if db is None:
            continue
        for raw_id, raw in db_rows:
            page_id = checks.normalize_id(str(raw_id)) or str(raw_id)
            props = checks._normalize_properties(raw, db.get("title"))
            access = checks._refs(props.get(access_prop))  # every id a value names: never private by a misreading
            entry = {"page_id": page_id, "database": db_name, "title": checks._first(props.get(db.get("title"))) or "untitled",
                     "estimate": (estimates.get(page_id) or {}).get("level")}
            private = bool(owner) and access == [owner]
            (private_ids if private else open_ids).add(page_id)
            candidates.append((db, props, entry, private))
    marked = dict(sensitive or {}, **sensitive_records(resolved, rows))
    for db, props, entry, private in candidates:
        page_id = entry["page_id"]

        def kept(reason: str) -> None:
            keep.append(dict(entry, reason=reason))

        if not private:
            kept("not private to the owner: left as it is")
            continue
        mark = checks._first(props.get(sensitive_prop)) if sensitive_prop and sensitive_prop in db["properties"] else None
        if mark and mark != none_value:
            kept("Sensitive %s: widened only one row at a time, with the guard's warning" % mark)
            continue
        if any(page_id.startswith(e) for e in excepted_ids):
            kept("excepted by the person")
            continue
        if project and db["kind"] == "record" and "Projects" in db["properties"]:
            linked = set(checks._refs(props.get("Projects")))
            if project not in linked:
                kept("not linked to this project")
                continue
        estimate = entry.get("estimate")
        if estimate and target_level and _level_rank(estimate, resolved) < _level_rank(target_level, resolved):
            kept("the import estimated it %s" % estimate)
            continue
        if db["name"] == "Sources":
            kept("a source takes the narrowest Access of the records that cite it, which its row does not name")
            continue
        closed = [marked[i] for i in dict.fromkeys(checks.cited_ids(db, props)) if i in marked]
        if closed:
            kept("it cites « %s », marked Sensitive" % " », « ".join(closed))
            continue
        widen.append(entry)
    final = list(widen)
    return final, keep


# ---------------------------------------------------------------------------------------------
# /abrain:add-entity-type: the pack change

def entity_type_patch(pack_name: str, name: str) -> str:
    """The lines to add to ``packs/<pack>.yaml`` for a new entity database and its relation on
    every record database (pull request on the plugin's repository)."""
    return "\n".join([
        "# packs/%s.yaml, under linked_entities.relations:" % pack_name,
        "    - {name: %s, to: %s, meaning: about}" % (name, name),
        "# packs/%s.yaml, under databases (entities):" % pack_name,
        "  - name: %s" % name,
        "    kind: entity",
        "    zone: front",
        "    container: Hubs  # a new hub is built under « Hubs »",
        '    icon: "<one emoji no other database, page or row of the pack uses>"',
        "    title: Name",
        "    properties:",
        "      - {name: Name, type: title, required: true}",
        "    views:",
        '      - {name: All, shows: "every row"}',
    ])


if __name__ == "__main__":  # the dry render of a workspace's build from the packs (memory model v3): nothing is sent
    import sys
    if len(sys.argv) != 3 or sys.argv[1] != "render":
        sys.exit("usage: python3 lib/workspace.py render <company|personal>")
    _packs = checks.load_packs()
    _name = sys.argv[2]
    _modules = [m for m, s in (_packs[_name].get("modules") or {}).items() if s.get("offered", True) is not False]
    print("\n".join(structure_render(resolved_pack(_name, _modules, _packs))))
