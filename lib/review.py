"""abrain: what waits for a person, and what may have grown old, as /abrain:doctor reads it.

Notion gives two dates of its own: a page's fetch carries its last edit (``page_last_edited_at``), an SQL query each row's
``createdTime``; a rows-mode query returns neither, and SQL refuses the last edit (the query tool's description). What answers
"is this page still true?", from the surest to the least:

1. Notion's verification, where a person turned it on: it expires after the pack's review period
   (https://www.notion.com/help/wikis-and-verified-pages; on a database, Business and Enterprise plans);
2. ``Last reviewed``, where the database has it: the day its status was last rewritten;
3. the last edit: a floor. A page not edited since a date was not updated since; any edit moves it, so a later one proves nothing.
The creation date says how old the page is, not whether it holds. The most telling sign compares two of them: a timeline row
dated after the entity page's last review. Standard library only.
"""

from __future__ import annotations

import datetime
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from . import checks, notionread, workspace  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import notionread  # type: ignore
    import workspace  # type: ignore

TIMELINE, DECISIONS, FACTS, REVIEWED = "Timeline / Evidence", "Decisions", "Facts & Beliefs", "Last reviewed"
IN_FORCE = {DECISIONS: "Accepted", FACTS: "Active"}
VERIFICATION = "Verification"
SHOWN, FETCHED = 8, 5
PLAN = "Notion's Business or Enterprise plan"


def _days(entry: Any) -> Optional[int]:
    period = entry.get("verification") if isinstance(entry, dict) else None
    return period.get("days") if isinstance(period, dict) else None


def _periods(entries: List[Tuple[str, Any]]) -> str:
    by_days: Dict[int, List[str]] = {}
    for name, entry in entries:
        if _days(entry):
            by_days.setdefault(_days(entry), []).append(name)
    return "; ".join("%s %d days" % (", ".join(names), days) for days, names in sorted(by_days.items(), reverse=True))


def closing_act(resolved: dict, names: List[str], there: Optional[Dict[str, List[str]]] = None, aside: Sequence[str] = ()) -> Optional[str]:
    """The line of the build's closing list that turns the pack's review periods on. ``there``: {database: the types of the properties it
    has}: one that has a verification is done. ``aside``: the wikis the admin left aside."""
    databases = _periods([(n, resolved["databases"][n]) for n in names if n in resolved["databases"] and "verification" not in ((there or {}).get(n) or [])])
    wikis = _periods([(w["name"], w) for w in resolved.get("wikis") or [] if w["name"] not in aside])
    if not databases:
        return None
    return ("the review periods, so that Notion says when a page is due: add the Verification property to these databases (%s): %s%s. A page "
            "counts once its owner verifies it for that long. Without it, /abrain:doctor goes by dates" % (
                PLAN, databases, "; verify the pages of the wikis: %s" % wikis if wikis else ""))


# ---------------------------------------------------------------------------------------------
# The reads

def _is(name: str, kind: str, operator: str, value: Any) -> dict:
    return {"type": "property", "property": name, "propertyType": kind, "operator": operator, "value": {"type": "exact", "value": value}}


def _query(source: Any, conditions: List[dict], show: Optional[List[str]] = None, sort: Optional[Tuple[str, str]] = None) -> dict:
    data: Dict[str, Any] = {"mode": "rows", "data_source_url": "collection://%s" % workspace.dashed(str(source)),
                            "filter": {"type": "group", "operator": "and", "filters": conditions}, "limit": 100}
    if show:
        data["filter_properties"] = show
    if sort:
        data["sort"] = [{"property": sort[0], "direction": sort[1]}]
    return data


def _source(binding: dict, name: str) -> Optional[str]:
    entry = (binding.get("databases") or {}).get(name)
    return entry.get("data_source_id") if isinstance(entry, dict) else None


def _reviewed(resolved: dict) -> List[str]:
    return [n for n in workspace.build_order(resolved) if resolved["databases"][n]["kind"] == "entity" and REVIEWED in resolved["databases"][n]["properties"]]


def expired_query(source: Any, title: Optional[str] = None) -> str:
    return json.dumps(_query(source, [_is(VERIFICATION, "verification", "verification_is", "expired")], [title] if title else None), ensure_ascii=False)


def not_followed_by_a_row() -> dict:
    """The decisions and facts that no timeline row follows for them. Before packs 3.1.0 each cited its own timeline row and nothing else; since,
    ``Evidence`` names an event of its own beside the source, whose ``Compiled?`` says nothing of the decision."""
    def leaf(name: str, operator: str) -> dict:
        return {"type": "property", "property": name, "propertyType": "relation", "operator": operator}
    return {"type": "group", "operator": "or", "filters": [
        leaf("Evidence", "is_empty"), leaf("Evidence sources", "is_not_empty"), leaf("Evidence meeting", "is_not_empty")]}


def follows_itself(binding: dict, resolved: dict, name: str) -> bool:
    """Whether the rows of a register say themselves that a page carries them (``Compiled?``, since packs 3.1.0)."""
    spec = ((resolved["databases"].get(name) or {}).get("properties") or {}).get("Compiled?") or {}
    built = checks._version(binding.get("pack_version"))
    return bool(spec) and (not built or built >= checks._version(spec.get("since")))


def queries(binding: dict, resolved: dict) -> List[dict]:
    """The ``data`` of each query that finds what waits, in order: the timeline first, whose dates the entity query compares."""
    dbs, out = resolved["databases"], []
    if TIMELINE in dbs and _source(binding, TIMELINE):
        out.append(_query(_source(binding, TIMELINE), [_is("Compiled?", "checkbox", "checkbox_is", False), _is("Written by", "select", "enum_is_not", "Import")],
                          [dbs[TIMELINE]["title"], "Date"] + list(dbs[TIMELINE].get("linked") or []), ("Date", "descending")))
    for name in (DECISIONS, FACTS):
        if name in dbs and _source(binding, name) and follows_itself(binding, resolved, name):
            out.append(_query(_source(binding, name), [_is("Compiled?", "checkbox", "checkbox_is", False), _is("Status", "select", "enum_is", IN_FORCE[name]),
                                                       _is("Written by", "select", "enum_is_not", "Import"), not_followed_by_a_row()],
                              [dbs[name]["title"]] + list(dbs[name].get("linked") or [])))
    if DECISIONS in dbs and _source(binding, DECISIONS):
        out.append(_query(_source(binding, DECISIONS), [_is("Status", "select", "enum_is", "Proposed")], [dbs[DECISIONS]["title"], "Scope", "Date"], ("Date", "ascending")))
    for name in _reviewed(resolved):
        if _source(binding, name):
            status = {"type": "property", "property": "Status", "propertyType": "status", "operator": "status_is", "value": {"type": "is_option", "value": "Active"}}
            out.append(_query(_source(binding, name), [status], [dbs[name]["title"], REVIEWED], (REVIEWED, "ascending")))
    return out


def reads(connection: str, binding: dict, resolved: dict) -> str:
    """The queries of one connection, in the note that answers its ``notion-get-self``."""
    found = [json.dumps(q, ensure_ascii=False) for q in queries(binding, resolved)]
    declared = {w["name"]: w for w in resolved.get("wikis") or []}
    wikis = [(n, e.get("data_source_id")) for n, e in sorted((binding.get("wikis") or {}).items())
             if isinstance(e, dict) and e.get("data_source_id") and _days(declared.get(n))]
    text = "After the other reads of %s, what waits for a person: notion-query-data-sources with each data as given, in this order: %s" % (connection, " ; ".join(found)) if found else ""
    if wikis:
        text += "%sthe wiki pages whose verification has expired, %s: %s" % (" ; " if text else "After the other reads of %s, " % connection, wikis[0][0], expired_query(wikis[0][1]))
        if len(wikis) > 1:
            text += ", then the same on %s" % ", ".join("collection://%s (%s)" % (s, n) for n, s in wikis[1:])
    return text + "." if text else ""


# ---------------------------------------------------------------------------------------------
# What they say

def _link(page_id: str) -> str:
    return "https://app.notion.com/p/%s" % (checks.normalize_id(page_id) or page_id)


def _name(props: dict, title: Optional[str]) -> str:
    for key in [title] if title else ["Page", "Name", "title", "Title"]:
        if checks._first(props.get(key)):
            text = " ".join(checks.plain_text(str(checks._first(props.get(key)))).split())
            return "« %s »" % (text if len(text) <= 80 else text[:79] + "…")
    return "a page"


def _date(props: dict, name: str) -> str:
    return str(checks._first(workspace._row_value(props, name)) or "")[:10]


def _some(items: List[str]) -> str:
    return "; ".join(items[:SHOWN]) + ("; and %d more" % (len(items) - SHOWN) if len(items) > SHOWN else "")


def _older_than(day: str, days: int) -> bool:
    try:
        return (datetime.date.today() - datetime.date(*map(int, day.split("-")))).days > days
    except (TypeError, ValueError):
        return False


def keep_dates(store: Any, connection: str, resolved: dict, rows: List[Tuple[str, dict]]) -> None:
    """The newest timeline row of each entity, among the rows read; the import's are history and are left out."""
    newest = store.get("newest-" + connection) or {}
    for page_id, props in rows:
        day = _date(props, "Date")
        if not day or checks._first(props.get("Written by")) == "Import":
            continue
        for relation in resolved["databases"][TIMELINE].get("linked") or []:
            for entity in checks._refs(props.get(relation)):
                if day > (newest.get(entity) or ["", ""])[0]:
                    newest[entity] = [day, page_id]
    store.put("newest-" + connection, newest)


def answer(store: Any, connection: str, resolved: dict, name: str, kind: str, rows: List[Tuple[str, dict]], more: Any, conditions: List[str],
           names: Optional[Dict[str, dict]] = None) -> Optional[str]:
    """The note of one of these queries (``conditions``: the properties its filter names), or None when it is another query."""
    head = "abrain doctor, %s, %s: " % (connection, name)
    first = " (the first 100 only)" if more else ""
    title = resolved["databases"][name]["title"] if kind == "database" else None
    if VERIFICATION in conditions:
        listed = ["%s %s" % (_name(p, title), _link(i)) for i, p in rows]
        return head + ("%d page(s) whose verification has expired%s, to be read again by their owner: %s." % (len(rows), first, _some(listed)) if rows
                       else "no page's verification has expired. A page never verified is not counted.")
    if kind != "database":
        return None
    if name == DECISIONS and conditions == ["Status"]:
        listed = ["%s %s" % (_name(p, title), _link(i)) for i, p in rows]
        return head + ("%d decision(s) wait for a person's yes%s, and what they would replace stays in force until then: %s." % (len(rows), first, _some(listed)) if rows
                       else "no decision waits for a person's yes.")
    if name in (TIMELINE, DECISIONS, FACTS) and "Compiled?" in conditions:
        return head + _uncompiled(store, connection, resolved, rows, first, names or {}, name)
    if name in _reviewed(resolved) and conditions == ["Status"]:
        return head + _late(store, connection, resolved, name, rows, first)
    return None


def _uncompiled(store: Any, connection: str, resolved: dict, rows: List[Tuple[str, dict]], first: str, names: Dict[str, dict], register: str = TIMELINE) -> str:
    if not rows:
        return "every row is carried into its entity's compiled truth."
    if register == TIMELINE:
        keep_dates(store, connection, resolved, rows)
    counts: Dict[str, int] = {}
    dated = set(e for n in _reviewed(resolved) for e in _entities(resolved, rows, n))
    for _page, props in rows:
        for entity in dict.fromkeys(e for r in resolved["databases"][TIMELINE].get("linked") or [] for e in checks._refs(props.get(r))):
            counts[entity] = counts.get(entity, 0) + 1
    ordered = sorted(counts, key=lambda e: -counts[e])
    listed = ["%s %s (%d)" % ("« %s »" % names[e]["name"] if e in names else "an entity", _link(e), counts[e]) for e in ordered]
    oldest = "" if first or register != TIMELINE else ", the oldest of %s" % min(_date(p, "Date") or "?" for _i, p in rows)
    text = "%d row(s) not yet carried into a compiled truth%s%s, by entity: %s. abrain:ingest rewrites the compiled truth, then ticks Compiled?." % (
        len(rows), first, oldest, _some(listed) or "none linked")
    ask = [e for e in ordered if e not in dated][:FETCHED] if register == TIMELINE else []
    if ask:
        store.put("aged-" + connection, ask)
        text += " Their last edit is only in a fetch: notion-fetch %s." % ", ".join(workspace.dashed(e) or e for e in ask)
    return text


def _entities(resolved: dict, rows: List[Tuple[str, dict]], database: str) -> List[str]:
    """The pages of ``database`` that these timeline rows are linked to."""
    props = resolved["databases"][TIMELINE]["properties"]
    return [e for r in resolved["databases"][TIMELINE].get("linked") or [] if (props.get(r) or {}).get("to") == database
            for _i, p in rows for e in checks._refs(p.get(r))]


def _late(store: Any, connection: str, resolved: dict, name: str, rows: List[Tuple[str, dict]], first: str) -> str:
    title, days = resolved["databases"][name]["title"], _days(resolved["databases"][name])
    newest = store.get("newest-" + connection) or {}
    late, overdue = [], []
    for page_id, props in rows:
        day, row = _date(props, REVIEWED), newest.get(page_id)
        if row and row[0] > day:
            late.append("%s %s (reviewed %s; row of %s %s)" % (_name(props, title), _link(page_id), day or "never", row[0], _link(row[1])))
        elif days and (not day or _older_than(day, days)):
            overdue.append("%s %s (%s)" % (_name(props, title), _link(page_id), day or "never"))
    parts = []
    if late:
        parts.append("%d active page(s) with a timeline row later than their Last reviewed, so their compiled truth may miss it: %s." % (len(late), _some(late)))
    if overdue:
        parts.append("%d active page(s) not reviewed for %d days: %s." % (len(overdue), days, _some(overdue)))
    return " ".join(parts) or "%d active page(s) read%s; none is behind the timeline rows read, nor past its review period." % (len(rows), first)


def fetched(store: Any, connection: str, response: Any) -> str:
    """An entity page fetched for its last edit, against its newest timeline row."""
    page = notionread.fetched_page_id(response)
    if not page or page not in (store.get("aged-" + connection) or []):
        return ""
    edited = str((notionread._top_result(response) or {}).get("page_last_edited_at") or "")[:10]
    row = (store.get("newest-" + connection) or {}).get(page)
    if not edited or not row:
        return ""
    if edited < row[0]:
        return "abrain doctor, %s, %s: last edited on %s, before its timeline row of %s (%s): its compiled truth lacks it." % (
            connection, _link(page), edited, row[0], _link(row[1]))
    return "abrain doctor, %s, %s: last edited on %s. Any edit moves that date: it does not show that the row of %s was carried in." % (
        connection, _link(page), edited, row[0])


def schema_line(connection: str, name: str, db: dict, schema: dict) -> str:
    """After a database's schema: the query for its expired pages, or that its review period is not on."""
    if not _days(db):
        return ""
    if any(s.get("type") == "verification" for s in (schema.get("properties") or {}).values()):
        prop = next(n for n, s in schema["properties"].items() if s.get("type") == "verification")
        return "abrain doctor, %s, %s: its pages past their review: notion-query-data-sources with data %s." % (
            connection, name, expired_query(schema.get("data_source_id"), db["title"]).replace('"%s"' % VERIFICATION, json.dumps(prop, ensure_ascii=False)))
    return "abrain doctor, %s, %s: its review period (%d days) is not on: the database has no Verification property." % (connection, name, _days(db))
