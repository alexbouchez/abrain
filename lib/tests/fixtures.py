"""Invented bindings and rows for the tests of lib/checks.py.

Every id, name and connection here is made up: no workspace id, person or client of a real
workspace is in this repository (a plugin holds processes, never data).
"""

import copy
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import checks  # noqa: E402

COMPANY = "notion-company-test"
PERSONAL = "notion-personal-test"
UNBOUND = "Notion"

BEFORE_THE_FIELDS = {"company": "3.0.11", "personal": "3.0.12"}  # the last packs that take a page under an entity's row, and whose wikis have no Author
BEFORE_THE_MARK = {"company": "3.0.10", "personal": "3.0.11"}  # the last packs whose wiki pages say who wrote them in their text

_counter = [0]


def new_id(prefix: str) -> str:
    """A made-up Notion-shaped id: a hex prefix and a counter, dashed as Notion prints them."""
    _counter[0] += 1
    raw = prefix.ljust(8, "0")[:8] + "%024x" % _counter[0]
    return "%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:])


OWNER = new_id("a0a0")          # the workspace owner's Notion user (invented)
EMPLOYEE = new_id("a1a1")       # an employee's Notion user (invented)
COLLEAGUE = new_id("a2a2")
COMPANY_GROUP = new_id("b0b0")  # the company group
PROJECT_GROUP = new_id("b1b1")  # a restricted project's group

PACKS = checks.load_packs()
ARCHIVE = "Timeline / Evidence"  # the old Memory database, renamed in place by packs 3.0.0 (formerly "Memory archive (old OS)", "Memory", "Memories")


def _databases(pack_name: str, prefix: str) -> dict:
    resolved = checks.resolve_pack(PACKS[pack_name], [m for m, s in PACKS[pack_name]["modules"].items() if s.get("offered", True) is not False])
    out = {name: {"database_id": new_id(prefix + "d"), "data_source_id": new_id(prefix + "5")} for name in resolved["databases"]}
    # A database the pack renamed (``formerly``) stays reachable under its old name too, as a binding
    # written before the rename names it (Memory, now "Memory archive (old OS)"): the tests keep
    # saying "Memory" for the old database, and the binding of an old workspace is read the same.
    for db in resolved["databases"].values():
        for old in db.get("formerly") or []:
            out.setdefault(old, dict(out[db["name"]]))
    # A database the pack empties into another (packs 3.0.0: Products and Tools into Concepts) stays in a workspace's
    # binding, under its own ids, until it is archived once its rows read back.
    for entry in PACKS[pack_name].get("emptied") or []:
        out.setdefault(entry["name"], {"database_id": new_id(prefix + "d"), "data_source_id": new_id(prefix + "5")})
    return out


AGENT_OK = "abr-0000aaaa"
AGENT_DISABLED = "abr-0000bbbb"
AGENT_PRIVATE_ONLY = "abr-0000cccc"
AGENT_UNKNOWN = "abr-0000dddd"


def company_binding(**changes) -> dict:
    binding = {
        "connection": COMPANY,
        "pack": "company",
        "pack_version": PACKS["company"]["version"],  # as /abrain:connect writes it after the last build; a test about an older pack names it
        "modules": ["crm", "content", "wiki", "import"],  # a workspace that holds the columns of an old import, as the three oldest do; TestAWorkspaceWithNoImport has the other kind
        "owner_user_id": OWNER,
        "bound_user_id": OWNER,
        "company_group_id": COMPANY_GROUP,
        "group_ids": [PROJECT_GROUP],
        "databases": copy.deepcopy(_COMPANY_DBS),
        "pages": {
            "settings": {"page_id": COMPANY_SETTINGS},
            "readme": {"page_id": new_id("c0c0")},
            "wiki": {"page_id": new_id("c1c1"), "data_source_id": COMPANY_WIKI_DS, "title": "Main wiki", "title_property": "Page"},
        },
        "page_ids": [COMPANY_PROJECT_ROW],
        "agents": {
            AGENT_OK: {"enabled": True, "may_write": ["Memory", "Tasks"], "highest_level": "internal"},
            AGENT_DISABLED: {"enabled": False, "may_write": ["Memory"], "highest_level": "internal"},
            AGENT_PRIVATE_ONLY: {"enabled": True, "may_write": ["Memory"], "highest_level": "private"},
        },
    }
    binding.update(changes)
    return binding


def personal_binding(**changes) -> dict:
    binding = {
        "connection": PERSONAL,
        "pack": "personal",
        "pack_version": PACKS["personal"]["version"],
        "modules": ["content", "wiki", "import"],
        "owner_user_id": OWNER,
        "bound_user_id": OWNER,
        "databases": copy.deepcopy(_PERSONAL_DBS),
        "pages": {"settings": {"page_id": PERSONAL_SETTINGS}, "wiki": {"page_id": new_id("e1e1"), "data_source_id": new_id("e2e2"), "title": "Main wiki", "title_property": "Page"}},
        "page_ids": [PERSONAL_DOSSIER_ROW],
        "agents": {AGENT_OK: {"enabled": True, "may_write": ["Memory", "Tasks"]}},
    }
    binding.update(changes)
    return binding


_COMPANY_DBS = _databases("company", "c")
_PERSONAL_DBS = _databases("personal", "e")
COMPANY_SETTINGS = new_id("c2c2")
COMPANY_WIKI_DS = new_id("c3c3")
COMPANY_PROJECT_ROW = new_id("c4c4")
PERSONAL_SETTINGS = new_id("e3e3")
PERSONAL_DOSSIER_ROW = new_id("e4e4")

# Rows the tests link to (invented page ids of each workspace).
PROJECT = new_id("f0f0")
PROJECT_2 = new_id("f0f1")
PERSON = new_id("f1f0")
ORG = new_id("f2f0")
MEMORY = new_id("f3f0")
DECISION = new_id("f4f0")
TASK = new_id("f5f0")
REGISTRY_ROW = new_id("f6f0")
DOSSIER = new_id("f7f0")
DOSSIER_2 = new_id("f7f1")
ROW = new_id("f8f0")  # the page an update targets
SOURCE = new_id("f9f0")  # a Sources row a memory cites


def current_names_only(binding: dict) -> dict:
    """``binding`` without the old names a renamed database also answers to (``_databases``): the
    binding ``/abrain:connect`` writes today, for the tests of the commands that read it whole."""
    current = checks.resolve_pack(PACKS[binding["pack"]], binding["modules"], PACKS)["databases"]
    out = dict(binding)
    out["databases"] = {n: e for n, e in binding["databases"].items() if n in current}
    return out


def bindings(company: dict = None, personal: dict = None) -> dict:
    return {COMPANY: company or company_binding(), PERSONAL: personal or personal_binding()}


def ds(connection: str, database: str, binding: dict = None) -> str:
    binding = binding or (company_binding() if connection == COMPANY else personal_binding())
    return binding["databases"][database]["data_source_id"]


def _people_names() -> set:
    names = set()
    for pack in PACKS.values():
        for prop in (pack.get("record_properties") or []) + (pack.get("entity_properties") or []):
            if prop.get("type") == "people":
                names.add(prop["name"])
        for db in pack.get("databases") or []:
            for prop in db.get("properties") or []:
                if prop.get("type") == "people":
                    names.add(prop["name"])
                    if prop.get("carried"):  # packs 3.0.6: its name once the contract is applied
                        names.add("Imported " + checks.lower_first(prop["name"]))
    return names


PEOPLE = _people_names()
GROUPS = {checks.normalize_id(g) for g in (COMPANY_GROUP, PROJECT_GROUP)}


def as_sent(properties):
    """The rows below name people and groups by their bare ids, for reading; a write sends them in
    the one form Notion takes (``checks.person_value``, ``checks.group_value``). Only a bare id is
    turned: any other value is sent as the test wrote it, so a test of a wrong form stays one."""
    if not isinstance(properties, dict):
        return properties
    out = dict(properties)
    for name, value in properties.items():
        if name in PEOPLE and isinstance(value, list):
            out[name] = [(checks.group_value(v) if checks.normalize_id(v) in GROUPS else checks.person_value(v))
                         if isinstance(v, str) and checks._UUID.fullmatch(v) else v for v in value]
    return out


def create(connection: str, database: str, properties: dict, content: str = "", context: dict = None,
           all_bindings: dict = None, **page_extra):
    all_bindings = all_bindings or bindings()
    if database in ARCHIVES:
        properties = contracted_row(properties)
    page = {"properties": as_sent(properties), "content": content}
    page.update(page_extra)
    tool_input = {"parent": {"type": "data_source_id", "data_source_id": all_bindings[connection]["databases"][database]["data_source_id"]},
                  "pages": [page]}
    return checks.check_tool_call("mcp__%s__notion-create-pages" % connection, tool_input, all_bindings, PACKS, context or {})


def update(connection: str, properties: dict = None, content: str = None, database: str = None, state: dict = None,
           context: dict = None, all_bindings: dict = None, page_id: str = ROW):
    all_bindings = all_bindings or bindings()
    context = dict(context or {})
    if database in ARCHIVES:
        properties = contracted_row(properties or {})
        state = contracted_row(state) if state is not None else None
    if database is not None or state is not None:
        known = {"database": database}
        if state is not None:
            known["properties"] = state
        context["pages"] = {page_id: known}
    if content is not None:
        tool_input = {"page_id": page_id, "command": "replace_content", "new_str": content}
    else:
        tool_input = {"page_id": page_id, "command": "update_properties", "properties": as_sent(properties or {})}
    return checks.check_tool_call("mcp__%s__notion-update-page" % connection, tool_input, all_bindings, PACKS, context)


def sent_input(tool_input):
    """A create's or an update's input with its people values ``as_sent``."""
    if isinstance(tool_input, dict) and isinstance(tool_input.get("pages"), list):
        tool_input = dict(tool_input, pages=[dict(p, properties=as_sent(p.get("properties"))) if isinstance(p, dict) else p
                                             for p in tool_input["pages"]])
    if isinstance(tool_input, dict) and isinstance(tool_input.get("properties"), dict):
        tool_input = dict(tool_input, properties=as_sent(tool_input["properties"]))
    return tool_input


def call(connection: str, tool: str, tool_input: dict, context: dict = None, all_bindings: dict = None):
    tool_input = sent_input(tool_input)
    return checks.check_tool_call("mcp__%s__%s" % (connection, tool), tool_input, all_bindings or bindings(), PACKS, context or {})


# Valid rows, one per database the tests write; each test changes one thing.

def company_record(**over) -> dict:
    row = {"Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None", "Author": [OWNER], "Written by": "Agent",
           "Agent": [REGISTRY_ROW]}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


def personal_record(**over) -> dict:
    row = {"Dossiers": [DOSSIER], "Author": [OWNER], "Written by": "Agent", "Agent": [REGISTRY_ROW]}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


# Packs 3.0.6: the contract is applied, so the archive's carried properties are read as « Imported <name> »; the rows
# below keep the archive's names for the tests' readability and are sent under the names the workspaces now hold.
_ARCHIVE = next(d for d in PACKS["company"]["databases"] if d["name"] == "Timeline / Evidence")
CONTRACT = ({p["name"]: "Imported " + checks.lower_first(p["name"]) for p in _ARCHIVE["properties"] if p.get("carried")}
            if (PACKS["company"].get("contract") or {}).get("applied") else {})


ARCHIVES = ("Memory", "Timeline / Evidence")


def contracted_row(row: dict) -> dict:
    """A Timeline / Evidence row under the names a contracted workspace holds."""
    return {CONTRACT.get(k, k): v for k, v in row.items()}


def _memory_row(record, fields: dict, over: dict) -> dict:
    """A Memory row: the record's links and plumbing without Author, which the Memory database
    does not ask for, a source, then the fields of its Type."""
    row = {k: v for k, v in record().items() if k != "Author"}
    row["Evidence sources"] = [SOURCE]
    row.update(fields)
    row.update(over)
    return contracted_row({k: v for k, v in row.items() if v is not None})


def memory(record=company_record, **over) -> dict:
    return _memory_row(record, {"Title": "Kick-off held with the client team", "Type": "Event", "date:Date:start": "2026-11-30",
                                "Status": "Active", "Confidence": "Certain"}, over)


def task(record=company_record, **over) -> dict:
    row = record(**{"Name": "Send the scoping note", "Status": "Ready", "Priority": "P1", "Kind": "Work"})
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


def fact(record=company_record, **over) -> dict:
    return _memory_row(record, {"Title": "The client renews its contract each January.", "Type": "Fact", "date:Date:start": "2026-11-30",
                                "Status": "Active", "Confidence": "Probable"}, over)


def decision(record=company_record, **over) -> dict:
    return _memory_row(record, {"Title": "The owner decided that this client's invoices go out on the first working day of the month.",
                                "Type": "Decision", "date:Date:start": "2026-11-28", "Status": "Active", "Confidence": "Certain",
                                "Owner": [OWNER], "Scope": "This question"}, over)


def project(**over) -> dict:
    row = {"Name": "Website redesign", "Kind": "Internal project", "Status": "Active", "Lead": [OWNER],
           "date:Last reviewed:start": "2026-12-01", "Access": [COMPANY_GROUP], "Written by": "Agent"}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


def person(**over) -> dict:
    row = {"Name": "Jane Example (Example Corp)", "Relationship": "Client contact", "Status": "Active",
           "Access": [COMPANY_GROUP], "Sensitive": "None", "Written by": "Agent"}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


def deal(**over) -> dict:
    row = {"Name": "Example Corp, audit", "Stage": "Qualified", "Organization": [ORG], "Written by": "Agent"}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


def dossier(**over) -> dict:
    row = {"Name": "Tax return 2027 (income 2026)", "Kind": "Tax year", "Status": "Active", "Parent dossier": [DOSSIER], "Written by": "Agent"}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}
