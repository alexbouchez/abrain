"""abrain: the columns of each pack's databases, one line a database (``reference/columns-<pack>.md``), so that a session finds the one it
lacks with one search. The packs say much more of each (why it exists, since when, what it was called): searching them for a value cost up to
87 KB in one recording. Made from the packs, never by hand: ``python3 lib/columns.py`` writes the files, and a test compares them.
Left out: the « Imported … » columns, which a session leaves empty. Standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List

try:
    from . import checks, session, workspace  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import session  # type: ignore
    import workspace  # type: ignore

FOLDER = Path(__file__).resolve().parent.parent / "reference"
HEAD = ("# The columns of the %s pack's databases\n\n"
        "One line a database, which begins with its name and a colon: search that. A module after a name in brackets: only where that module is on. "
        "« → »: the database a relation points at. « Notion's »: nobody writes them.\n\n")
KINDS = (("text", ("rich_text", "email", "phone_number")), ("date", ("date",)), ("number", ("number",)), ("link", ("url", "files")), ("checkbox", ("checkbox",)), ("people", ("people",)))
NOTIONS = ("formula", "rollup", "unique_id", "created_time", "last_edited_time", "created_by", "last_edited_by", "button", "verification")


def _of(module: str, home: str) -> str:
    return " [%s]" % module if module not in ("core", home) else ""


def line(name: str, db: dict) -> str:
    """One database: its title column, its choices with their values, then the others by what they take."""
    home, specs = str(db.get("module") or "core"), [(p, s) for p, s in db["properties"].items() if s.get("active") and not s.get("carried") and s.get("asked") is not False]
    parts: List[str] = ["title: %s" % db["title"]]
    for prop, spec in specs:
        if spec["type"] in ("select", "status", "multi_select"):
            values = [str(v) + _of(m, home) for m, held in [(home, spec.get("values") or [])] + sorted((spec.get("module_values") or {}).items()) for v in held]
            parts.append("%s%s%s: %s" % (prop, _of(str(spec.get("module") or home), home), " (several)" if spec["type"] == "multi_select" else "",
                                         " | ".join(values) or "the values already there"))
    for label, types in KINDS:
        held = [p + _of(str(s.get("module") or home), home) for p, s in specs if s["type"] in types]
        if held:
            parts.append("%s: %s" % (label, ", ".join(held)))
    targets: Dict[str, List[str]] = {}
    for prop, spec in specs:
        if spec["type"] == "relation":
            targets.setdefault(str(spec.get("to") or "a page"), []).append(prop + _of(str(spec.get("module") or home), home))
    if targets:
        parts.append("relation: %s" % "; ".join(t if props == [t] else "%s → %s" % (", ".join(props), t) for t, props in targets.items()))
    own = [p for p, s in specs if s["type"] in NOTIONS]
    if own:
        parts.append("Notion's: %s" % ", ".join(own))
    return "%s:%s %s." % (name, _of(home, "core"), " · ".join(parts))


def text(pack: dict, packs: Dict[str, dict]) -> str:
    modules = [m for m, spec in pack["modules"].items() if spec.get("offered", True) is not False and m != session.IMPORT]
    resolved = checks.resolve_pack(pack, modules, packs)
    return HEAD % pack["name"] + "\n\n".join(line(n, resolved["databases"][n]) for n in workspace.build_order(resolved)) + "\n"


def files() -> Dict[Path, str]:
    packs = checks.load_packs()
    return {FOLDER / ("columns-%s.md" % name): text(pack, packs) for name, pack in packs.items()}


if __name__ == "__main__":
    for path, wanted in files().items():
        path.write_text(wanted, encoding="utf-8")
        sys.stdout.write("%s: %d bytes\n" % (path.name, len(wanted.encode("utf-8"))))
