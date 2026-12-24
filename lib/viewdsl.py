"""abrain: a pack view's DSL, and what Notion returns of a view.

A pack view carries ``dsl``: the ``configure`` string the build sends to ``notion-create-view``,
in Notion's view DSL (the tool's description, read on 03-12-2026:
"The optional configure field uses the view DSL for filters, sorts, grouping, and display. Read
notion://docs/view-dsl-spec ... Do not guess the syntax"; no public page found for it). As
observed on 03-12-2026, a view comes back with its body's
``advancedFilter`` (a group of property leaves, each with an ``operator`` and a ``value``),
``sorts`` and, on a board, ``groupBy``; and a filter on a formula is accepted and comes back
as an empty list while the view returns no row. So the plan judges a view by what came back, not
by what was sent: ``differences`` compares the two.

Both sides are reduced to one shape: the filter as a tree of ``("and"|"or", children)`` and
leaves ``("leaf", property, operator class, value)``, where the operator class is ``=``, ``!=``,
``>``, ``>=``, ``<``, ``<=``, ``empty`` or ``not_empty`` (``IN`` is an ``or`` of ``=``; ``CONTAINS``
is ``=``; Notion's ``status_is_not``, ``enum_is_not`` ... are ``!=``); the sorts as (property,
direction); the grouping and the calendar's date property by name. An operator name not observed
is classed by its words (``not``, ``empty``, ``after``, ``on_or`` ...). A timeline's
echo was never observed and is not compared. Standard library only.
"""

from __future__ import annotations

import re
from typing import Any, List, Optional, Tuple

_TOKEN = re.compile(r'\s*(?:("(?:[^"\\]|\\.)*")|(>=|<=|!=|=|>|<)|([(),])|(-?\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*))')
# What each view type cannot be made without (the DSL document: GROUP BY "Required for board
# views", CALENDAR BY "Required for calendar type", TIMELINE BY "Required for timeline type",
# MAP BY "Required for map type").
_REQUIRED = {"board": ("GROUP BY",), "calendar": ("CALENDAR BY",), "timeline": ("TIMELINE BY",), "map": ("MAP BY",)}


class DSLError(ValueError):
    pass


def directives(configure: Optional[str]) -> List[str]:
    """The directives of a configure string: split on semicolons and newlines outside quotes."""
    out, current, quote = [], "", False
    for char in str(configure or ""):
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


def _tokens(text: str) -> List[Tuple[str, Any]]:
    out, pos = [], 0
    while pos < len(text):
        if not text[pos:].strip():
            break
        match = _TOKEN.match(text, pos)
        if not match or match.end() == pos:
            raise DSLError("cannot read %r" % text[pos:pos + 20])
        quoted, op, punct, number, word = match.groups()
        if quoted is not None:
            out.append(("str", quoted[1:-1].replace('\\"', '"')))
        elif op is not None:
            out.append(("op", op))
        elif punct is not None:
            out.append(("p", punct))
        elif number is not None:
            out.append(("num", number))
        else:
            out.append(("word", word.upper()))
        pos = match.end()
    return out


class _Filter:
    def __init__(self, tokens):
        self.t, self.i = tokens, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, kind=None, value=None):
        tok = self.peek()
        if tok is None or (kind and tok[0] != kind) or (value is not None and tok[1] != value):
            raise DSLError("unexpected %r" % (tok,))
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
            return ("leaf", prop, "not_empty" if negated else "empty", None)
        if tok == ("word", "IN"):
            self.take("p", "(")
            values = [self.value()]
            while self.peek() == ("p", ","):
                self.take()
                values.append(self.value())
            self.take("p", ")")
            return ("or", [("leaf", prop, "=", v) for v in values])
        if tok == ("word", "CONTAINS"):
            return ("leaf", prop, "=", self.value())
        if tok[0] == "op":
            boolean = self.peek() in (("word", "TRUE"), ("word", "FALSE"))
            value = self.value()
            if boolean and tok[1] in ("=", "!="):
                return _checkbox_leaf(prop, tok[1], value)
            return ("leaf", prop, tok[1], value)
        raise DSLError("unknown operator %r" % (tok[1],))

    def value(self):
        tok = self.take()
        if tok[0] in ("str", "num"):
            return _page(str(tok[1]))
        if tok in (("word", "TRUE"), ("word", "FALSE")):
            return "true" if tok[1] == "TRUE" else "false"
        raise DSLError("unexpected value %r" % (tok[1],))


def _normal(node):
    """A filter tree in one form: a group of one is its child, a group inside a group of the
    same operator is merged, children in a fixed order."""
    if node is None or node[0] == "leaf":
        return node
    children = []
    for child in (_normal(c) for c in node[1]):
        if child is None:
            continue
        if child[0] == node[0]:
            children.extend(child[1])
        else:
            children.append(child)
    if not children:
        return None
    if len(children) == 1:
        return children[0]
    return (node[0], tuple(sorted(children, key=repr)))


def parse(configure: Optional[str]) -> dict:
    """{"filter", "sorts", "group", "calendar", "timeline", "directives"} of a configure string.
    Several FILTER directives are ANDed, as the DSL says."""
    filters, sorts, group, calendar, timeline = [], [], None, None, None
    found = directives(configure)
    for directive in found:
        upper = directive.upper()
        if upper.startswith("FILTER "):
            parser = _Filter(_tokens(directive[len("FILTER "):]))
            filters.append(parser.expression())
            if parser.peek() is not None:
                raise DSLError("text after the filter: %s" % directive)
        elif upper.startswith("SORT BY "):
            sorts = [(m.group(1), "desc" if (m.group(2) or "").upper() == "DESC" else "asc")
                     for m in re.finditer(r'"([^"]+)"(?:\s+(ASC|DESC))?', directive[len("SORT BY "):], re.IGNORECASE)]
        else:
            match = re.match(r'^(GROUP BY|CALENDAR BY|TIMELINE BY)\s+"([^"]+)"', directive, re.IGNORECASE)
            if match:
                what = match.group(1).upper()
                if what == "GROUP BY":
                    group = match.group(2)
                elif what == "CALENDAR BY":
                    calendar = match.group(2)
                else:
                    timeline = match.group(2)
    tree = _normal(("and", filters)) if filters else None
    return {"filter": tree, "sorts": sorts, "group": group, "calendar": calendar, "timeline": timeline, "directives": found}


def _checkbox_leaf(prop: str, op: str, value: str) -> tuple:
    """A checkbox filter in one form, "= true" or "= false": Notion stores ``"Processed" = FALSE``
    as ``checkbox_is_not`` true (observed on 03-12-2026: ``{"operator": "checkbox_is_not", "value":
    {"type": "exact", "value": true}}``), and "is not checked" is "is unchecked"."""
    if op == "!=":
        value = "false" if value == "true" else "true"
    return ("leaf", prop, "=", value)


def _operator_class(name: str) -> str:
    name = str(name or "").lower()
    if name == "is_empty":
        return "empty"
    if name == "is_not_empty":
        return "not_empty"
    if "not" in name:
        return "!="
    if "on_or_after" in name or "greater_than_or_equal" in name:
        return ">="
    if "on_or_before" in name or "less_than_or_equal" in name:
        return "<="
    if "after" in name or "greater" in name:
        return ">"
    if "before" in name or "less" in name:
        return "<"
    return "="


def _echo_value(value: Any) -> Optional[str]:
    if not isinstance(value, dict):
        return None
    inner = value.get("value")
    if isinstance(inner, dict):
        inner = inner.get("start_date") or inner.get("start")
    if isinstance(inner, bool):
        return "true" if inner else "false"
    return None if inner is None else _page(str(inner))


_PAGE = re.compile(r"^(?:https://(?:app|www)\.notion\.(?:com|so)/\S*?)?([0-9a-f]{8}-?(?:[0-9a-f]{4}-?){3}[0-9a-f]{12})(?:\?\S*)?$")


def _page(value: str) -> str:
    """A relation's page in one form, its bare id: the DSL is sent the id, and Notion returns the page's address (seen on 24-12-2026)."""
    found = _PAGE.match(value)
    return found.group(1).replace("-", "") if found else value


def _echo_tree(node: Any):
    if not isinstance(node, dict):
        return None
    if node.get("type") == "group" or "filters" in node:
        return ("and" if str(node.get("operator", "and")).lower() == "and" else "or",
                [c for c in (_echo_tree(child) for child in node.get("filters") or []) if c is not None])
    operator = _operator_class(node.get("operator"))
    value = None if operator in ("empty", "not_empty") else _echo_value(node.get("value"))
    if str(node.get("propertyType") or "").lower() == "checkbox" and operator in ("=", "!=") and value in ("true", "false"):
        return _checkbox_leaf(node.get("property"), operator, value)
    return ("leaf", node.get("property"), operator, value)


def returned(body: Optional[dict]) -> dict:
    """The same shape read from a view's body as Notion returns it (a create-view or
    update-view result, or a view in a database fetch)."""
    body = body if isinstance(body, dict) else {}
    tree = _echo_tree(body.get("advancedFilter"))
    sorts = [(s.get("property"), "desc" if str(s.get("direction", "")).lower().startswith("desc") else "asc")
             for s in body.get("sorts") or [] if isinstance(s, dict)]
    grouped = body.get("groupBy")
    calendar = body.get("calendarBy")
    if isinstance(calendar, dict):
        calendar = calendar.get("property")
    return {"filter": _normal(tree) if tree else None, "sorts": sorts,
            "group": grouped.get("property") if isinstance(grouped, dict) else None,
            "calendar": calendar if isinstance(calendar, str) else None, "has_calendar": "calendarBy" in body}


def say(tree) -> str:
    """A filter tree in the DSL's words."""
    if tree is None:
        return "no filter"
    if tree[0] == "leaf":
        _kind, prop, op, value = tree
        if op in ("empty", "not_empty"):
            return '"%s" IS %sEMPTY' % (prop, "NOT " if op == "not_empty" else "")
        return '"%s" %s "%s"' % (prop, op, value)
    return "(%s)" % (" %s " % tree[0].upper()).join(say(c) for c in tree[1])


def differences(configure: Optional[str], body: Optional[dict]) -> List[str]:
    """What a view's body says otherwise than the configure sent: its filter, its sorts, its
    grouping, its calendar's date. Empty when it holds what was sent."""
    sent, got = parse(configure), returned(body)
    out = []
    if sent["filter"] != got["filter"]:
        if sent["filter"] and not got["filter"]:
            out.append("its filter came back empty where %s was sent" % say(sent["filter"]))
        else:
            out.append("its filter came back as %s where %s was sent" % (say(got["filter"]), say(sent["filter"])))
    if sent["sorts"] != got["sorts"]:
        out.append("its sorts came back as %s where %s was sent" % (
            ", ".join("%s %s" % s for s in got["sorts"]) or "none", ", ".join("%s %s" % s for s in sent["sorts"]) or "none"))
    if sent["group"] != got["group"]:
        out.append("its grouping came back as %s where %s was sent" % (got["group"] or "none", sent["group"] or "none"))
    if sent["calendar"] and got["has_calendar"] and sent["calendar"] != got["calendar"]:
        out.append("its calendar came back on %s where %s was sent" % (got["calendar"], sent["calendar"]))
    return out


def layout_only(configure: Optional[str], view_type: str = "table") -> str:
    """The directives a view of this type cannot be made without (a board's grouping, a
    calendar's or a timeline's date), nothing else: a table's grouping or a gallery's cover may
    be what Notion refused, so it is left out too."""
    needed = _REQUIRED.get(view_type, ())
    return "; ".join(d for d in directives(configure) if any(d.upper().startswith(word) and not d.upper().startswith("SUB " + word)
                                                             for word in needed))


def properties_named(configure: Optional[str]) -> List[str]:
    """Every property a configure names, once each, in order."""
    names: List[str] = []
    for directive in directives(configure):
        upper = directive.upper()
        if upper.startswith("FILTER "):
            def walk(node):
                if node is None:
                    return
                if node[0] == "leaf":
                    if node[1] not in names:
                        names.append(node[1])
                    return
                for child in node[1]:
                    walk(child)
            walk(_Filter(_tokens(directive[len("FILTER "):])).expression())
        else:
            for name in re.findall(r'"([^"]+)"', directive):
                if name not in names:
                    names.append(name)
    return names


# ---------------------------------------------------------------------------------------------
# A linked view on "this page" (a database template's view of what surrounds the page)

THIS_PAGE = "{this page}"


def this_page_filter(relation: str) -> str:
    """The configure of a linked view whose rows are those whose ``relation`` holds the page the view
    sits on: ``FILTER "<relation>" = "{this page}"``, the form tested on 09-12-2026
    (``FILTER "Project" = "<template page id>"``, echoed as a relation
    ``contains`` on that page; Notion puts the new page's own id in place of the template's when a
    page is made from the template). ``bind_this_page`` writes the page's id in place of the
    placeholder, which a template's view takes as its own page's id."""
    if '"' in relation:
        raise DSLError("a property name with a quote cannot be filtered on: %r" % relation)
    return 'FILTER "%s" = "%s"' % (relation, THIS_PAGE)


def bind_this_page(configure: str, page_id: str) -> str:
    """``configure`` with ``{this page}`` replaced by ``page_id``, the page that holds the view."""
    return str(configure).replace(THIS_PAGE, page_id)
