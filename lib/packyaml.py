"""Read the YAML subset the abrain packs are written in, with the Python standard library only.

The guard runs as a Claude Code hook and a script that writes rows runs on its own; neither may
assume a YAML package is installed. The packs therefore keep to a small, strict subset of YAML,
and this module reads exactly that subset. It refuses what it does not read, rather than guess.

Supported:
- block mappings (``key: value``, ``key:`` followed by an indented block) and block sequences
  (``- item``, ``- key: value`` opening a mapping item);
- flow sequences ``[a, b]`` and flow mappings ``{a: b, c: [x, y]}``, nested;
- double-quoted strings (escapes ``\\"``, ``\\\\``, ``\\n``, ``\\t``), single-quoted strings
  (``''`` for a quote), plain scalars;
- comments starting with ``#`` at the start of a line or after a space;
- plain scalars resolved as YAML 1.2 core does: ``true``/``false``, ``null``/``~``, integers,
  decimals; anything else is a string.

Refused (an error names the line): tabs for indentation, block scalars (``|``, ``>``), anchors,
aliases, tags, several documents, duplicate keys, and the plain scalars that YAML 1.1 parsers
would read differently (``yes``, ``no``, ``on``, ``off``, ``y``, ``n``, ``True``, ``NULL`` and
the like): quote them.
"""

from __future__ import annotations

import re
from typing import Any, List, Tuple

__all__ = ["loads", "load_file", "PackYAMLError"]


class PackYAMLError(ValueError):
    """The text is outside the subset this module reads."""


_INT = re.compile(r"^[-+]?\d+$")
_FLOAT = re.compile(r"^[-+]?(\d+\.\d*|\.\d+)([eE][-+]?\d+)?$")
_AMBIGUOUS = {
    "yes", "no", "on", "off", "y", "n",
    "True", "False", "TRUE", "FALSE", "Yes", "No", "YES", "NO", "On", "Off", "ON", "OFF",
    "Null", "NULL", "None",
}
_FORBIDDEN_START = set("&*!|>%@`")
_MARK = re.compile(r"[\"'#]")              # what may open a quote or a comment
_CLOSING = {'"': re.compile(r'["\\]'), "'": re.compile("'")}  # what may end a quoted text, or escape its end
_ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "t": "\t", "/": "/"}
_FLOW_KEY = re.compile(r"[^,\[\]{}:]+")
_FLOW_VALUE = re.compile(r"[^,\[\]{}]+")
_BLOCK_KEY = re.compile(r"^([^:]+?):(\s|$)")


class _Line:
    __slots__ = ("indent", "text", "number")

    def __init__(self, indent: int, text: str, number: int):
        self.indent = indent
        self.text = text
        self.number = number


def _strip_comment(raw: str, number: int) -> str:
    """Remove a trailing comment, leaving quoted text alone. It goes from one mark to the next: a pack is read by most hooks."""
    mark = _MARK.search(raw)
    while mark:
        i, ch = mark.start(), mark.group()
        if ch == "#":
            if i == 0 or raw[i - 1] in " \t":
                return raw[:i].rstrip()
        elif i == 0 or raw[i - 1] in " \t[{,:-":
            i = _closing(raw, i) - 1
            if i < 0:
                raise PackYAMLError("line %d: unclosed quote" % number)
        mark = _MARK.search(raw, i + 1)
    return raw.rstrip()


def _closing(text: str, pos: int) -> int:
    """The position after the quote that closes the one at ``pos``; 0 when none does."""
    quote = text[pos]
    found = _CLOSING[quote].search(text, pos + 1)
    while found:
        i = found.start()
        if text[i] == "\\" or (quote == "'" and text[i + 1:i + 2] == "'"):
            i += 1  # an escaped character, or a doubled single quote
        else:
            return i + 1
        found = _CLOSING[quote].search(text, i + 1)
    return 0


def _lines(text: str) -> List[_Line]:
    result = []
    for number, raw in enumerate(text.splitlines(), start=1):
        if "\t" in raw[: len(raw) - len(raw.lstrip(" \t"))]:
            raise PackYAMLError("line %d: tab in indentation" % number)
        stripped = _strip_comment(raw, number)
        if not stripped.strip():
            continue
        if stripped.strip() in ("---", "..."):
            if result:
                raise PackYAMLError("line %d: a second document is not read" % number)
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        result.append(_Line(indent, stripped.strip(), number))
    return result


def _scalar(text: str, number: int) -> Any:
    text = text.strip()
    if text == "":
        return None
    if text[0] in "\"'":
        value, end = _quoted(text, 0, number)
        if text[end:].strip():
            raise PackYAMLError("line %d: text after a quoted string" % number)
        return value
    if text[0] in "[{":
        value, end = _flow(text, 0, number)
        if text[end:].strip():
            raise PackYAMLError("line %d: text after a flow collection" % number)
        return value
    return _plain(text, number)


def _plain(text: str, number: int) -> Any:
    if text[0] in _FORBIDDEN_START:
        raise PackYAMLError("line %d: %r starts with a YAML indicator this reader refuses; quote it" % (number, text))
    if ": " in text or text.endswith(":") or " #" in text:
        raise PackYAMLError("line %d: plain scalar %r holds ': ' or ' #'; quote it" % (number, text))
    if text in _AMBIGUOUS:
        raise PackYAMLError("line %d: %r is read differently by YAML parsers; quote it" % (number, text))
    if text in ("true", "false"):
        return text == "true"
    if text in ("null", "~"):
        return None
    if _INT.match(text):
        return int(text)
    if _FLOAT.match(text):
        return float(text)
    return text


def _quoted(text: str, pos: int, number: int) -> Tuple[str, int]:
    quote, end = text[pos], _closing(text, pos)
    inner = text[pos + 1:end - 1] if end else text[pos + 1:]
    if quote == "'":
        inner = inner.replace("''", "'")
    elif "\\" in inner:
        parts, i = [], 0
        while i < len(inner):
            at = inner.find("\\", i)
            if at < 0 or at + 1 >= len(inner):
                parts.append(inner[i:])
                break
            if inner[at + 1] not in _ESCAPES:
                raise PackYAMLError("line %d: escape \\%s is not read" % (number, inner[at + 1]))
            parts += [inner[i:at], _ESCAPES[inner[at + 1]]]
            i = at + 2
        inner = "".join(parts)
    if not end:
        raise PackYAMLError("line %d: unclosed quote" % number)
    return inner, end


def _skip_ws(text: str, pos: int) -> int:
    while pos < len(text) and text[pos] == " ":
        pos += 1
    return pos


def _flow(text: str, pos: int, number: int) -> Tuple[Any, int]:
    """Parse a flow value starting at pos; return (value, position after it)."""
    pos = _skip_ws(text, pos)
    if pos >= len(text):
        raise PackYAMLError("line %d: flow collection ends early" % number)
    ch = text[pos]
    if ch == "[":
        items = []
        pos = _skip_ws(text, pos + 1)
        if pos < len(text) and text[pos] == "]":
            return items, pos + 1
        while True:
            value, pos = _flow(text, pos, number)
            items.append(value)
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] == ",":
                pos += 1
                continue
            if pos < len(text) and text[pos] == "]":
                return items, pos + 1
            raise PackYAMLError("line %d: expected ',' or ']' in a flow sequence" % number)
    if ch == "{":
        mapping = {}
        pos = _skip_ws(text, pos + 1)
        if pos < len(text) and text[pos] == "}":
            return mapping, pos + 1
        while True:
            pos = _skip_ws(text, pos)
            if text[pos] in "\"'":
                key, pos = _quoted(text, pos, number)
            else:
                match = _FLOW_KEY.match(text, pos)
                if not match:
                    raise PackYAMLError("line %d: expected a key in a flow mapping" % number)
                key = _plain(match.group(0).strip(), number)
                pos = match.end()
            pos = _skip_ws(text, pos)
            if pos >= len(text) or text[pos] != ":":
                raise PackYAMLError("line %d: expected ':' after key %r" % (number, key))
            pos += 1
            if pos < len(text) and text[pos] not in " ,}":
                raise PackYAMLError("line %d: ':' must be followed by a space" % number)
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] in ",}":
                value = None
            else:
                value, pos = _flow(text, pos, number)
            if key in mapping:
                raise PackYAMLError("line %d: duplicate key %r" % (number, key))
            mapping[key] = value
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] == ",":
                pos += 1
                continue
            if pos < len(text) and text[pos] == "}":
                return mapping, pos + 1
            raise PackYAMLError("line %d: expected ',' or '}' in a flow mapping" % number)
    if ch in "\"'":
        return _quoted(text, pos, number)
    match = _FLOW_VALUE.match(text, pos)
    if not match:
        raise PackYAMLError("line %d: empty value in a flow collection" % number)
    return _plain(match.group(0).strip(), number), match.end()


def _split_key(text: str, number: int) -> Tuple[Any, str]:
    """Split 'key: rest' (or 'key:'); return (key, rest)."""
    if text[0] in "\"'":
        key, end = _quoted(text, 0, number)
        rest = text[end:]
        if not rest.startswith(":"):
            raise PackYAMLError("line %d: expected ':' after a quoted key" % number)
        rest = rest[1:]
    else:
        match = _BLOCK_KEY.match(text)
        if not match:
            raise PackYAMLError("line %d: expected 'key: value', got %r" % (number, text))
        key = _plain(match.group(1).strip(), number)
        rest = text[match.end(1) + 1:]
    if rest and not rest.startswith(" "):
        raise PackYAMLError("line %d: ':' must be followed by a space" % number)
    return key, rest.strip()


def _is_mapping_line(text: str) -> bool:
    if text[0] in "[{":
        return False
    if text[0] in "\"'":
        try:
            _, end = _quoted(text, 0, 0)
        except PackYAMLError:
            return False
        return text[end:].startswith(":")
    return re.match(r"^[^:\[\]{}]+?:(\s|$)", text) is not None


def _block(lines: List[_Line], i: int, indent: int) -> Tuple[Any, int]:
    if i >= len(lines):
        return None, i
    line = lines[i]
    if line.text == "-" or line.text.startswith("- "):
        return _sequence(lines, i, line.indent)
    return _mapping(lines, i, line.indent)


def _child(lines: List[_Line], i: int, parent_indent: int, allow_same_indent_sequence: bool) -> Tuple[Any, int]:
    """The block value under a key or a dash that had nothing after it."""
    if i >= len(lines):
        return None, i
    nxt = lines[i]
    if nxt.indent > parent_indent:
        return _block(lines, i, nxt.indent)
    if allow_same_indent_sequence and nxt.indent == parent_indent and (nxt.text == "-" or nxt.text.startswith("- ")):
        return _sequence(lines, i, nxt.indent)
    return None, i


def _sequence(lines: List[_Line], i: int, indent: int) -> Tuple[list, int]:
    items = []
    while i < len(lines) and lines[i].indent == indent and (lines[i].text == "-" or lines[i].text.startswith("- ")):
        line = lines[i]
        rest = line.text[1:].lstrip(" ")
        if not rest:
            value, i = _child(lines, i + 1, indent, False)
            items.append(value)
            continue
        if _is_mapping_line(rest):
            offset = len(line.text) - len(rest)
            lines[i] = _Line(indent + offset, rest, line.number)
            value, i = _mapping(lines, i, indent + offset)
            items.append(value)
            continue
        items.append(_scalar(rest, line.number))
        i += 1
    if i < len(lines) and lines[i].indent > indent:
        raise PackYAMLError("line %d: unexpected indentation" % lines[i].number)
    return items, i


def _mapping(lines: List[_Line], i: int, indent: int) -> Tuple[dict, int]:
    mapping = {}
    while i < len(lines) and lines[i].indent == indent:
        line = lines[i]
        if line.text == "-" or line.text.startswith("- "):
            break
        key, rest = _split_key(line.text, line.number)
        if key in mapping:
            raise PackYAMLError("line %d: duplicate key %r" % (line.number, key))
        if rest:
            mapping[key] = _scalar(rest, line.number)
            i += 1
        else:
            mapping[key], i = _child(lines, i + 1, indent, True)
    if i < len(lines) and lines[i].indent > indent:
        raise PackYAMLError("line %d: unexpected indentation" % lines[i].number)
    return mapping, i


def loads(text: str) -> Any:
    """Parse text in the pack subset and return plain Python values."""
    lines = _lines(text)
    if not lines:
        return None
    if lines[0].indent != 0:
        raise PackYAMLError("line %d: the document must start at column 0" % lines[0].number)
    value, i = _block(lines, 0, 0)
    if i != len(lines):
        raise PackYAMLError("line %d: unexpected text" % lines[i].number)
    return value


def load_file(path) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return loads(handle.read())
