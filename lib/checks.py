"""abrain: the guard's checks, as pure functions.

One library, two callers: the plugin's PreToolUse hook and any script that writes rows (an
import, through ``check_page_write``), so that a write is judged the same way whichever path it
takes. Standard library only. No function here calls the network or reads Notion; ``load_pack`` and ``load_binding`` read local files and are kept apart
from the checks, which only take values.

Entry points
------------
``check_tool_call(tool_name, tool_input, bindings, packs, context=None) -> Verdict``
    Judge one Notion MCP call (``mcp__<connection>__notion-<tool>``) with its input as the MCP
    receives it.
``check_page_write(connection, database, properties, content, bindings, packs, op="create",
page_id=None, context=None) -> Verdict``
    The same judgement for a script that writes one row (the import), named by database.
``resolve_pack(pack, modules_on=None, catalog=None)``, ``validate_pack(pack, catalog=None)``,
``pack_counts(pack, catalog=None)``
    The pack as the checks read it, its lint, and its counts.
``find_secret_shapes(text)``, ``find_phone_shapes(text)``
    The shape detectors, for the import's privacy sweep too.

A ``Verdict`` has ``outcome`` (``"allow"``, ``"deny"`` or ``"ask"``), ``reason`` and the
``findings`` behind it. Deny wins over ask, ask over allow. ``"allow"`` means "no objection":
the hook should then stay silent, so that Claude Code's own permission settings still apply.
``"ask"`` is never returned on a guess: an update that adds people or a group to the Access of a
Sensitive record, or that clears or lowers its mark, a decision written with the widest Scope
its pack declares, and a document that becomes Validated.

Inputs
------
``bindings``: one dict per connection name on this machine (the binding files that
``/abrain:connect`` rebuilds from each workspace's settings page and Agents registry)::

    {
      "connection": "notion-company",             # the MCP entry's name
      "pack": "company",                          # which pack, and its modules on
      "modules": ["crm", "content", "wiki"],    # a retired module still named here is left out (``retired_modules``)
      "owner_user_id": "<uuid>",                  # the workspace owner (settings page)
      "bound_user_id": "<uuid>",                  # this machine's Notion user (notion-get-self)
      "company_group_id": "<uuid>",               # company pack only
      "group_ids": ["<uuid>"],                    # other groups that may stand in Access
      "databases": {"Memory": {"database_id": "<uuid>", "data_source_id": "<uuid>",
                                 "view_ids": ["<uuid>"]}},  # the database's own views
      "pages": {"settings": {"page_id": "<uuid>"}, "wiki": {"page_id": "<uuid>",
                "data_source_id": "<uuid>"}},
      "page_ids": ["<uuid>"],                     # other pages recorded for this connection
      "agents": {"abr-0123abcd": {"enabled": true, "may_write": ["Memory"],
                 "highest_level": "internal"}}
    }

A connection is told apart from the other by these ids only. No address the hosted Notion MCP
returns carries a workspace name: on 02-12-2026 every one read was ``https://app.notion.com/p/<32
hex>``, ``https://app.notion.com/<32 hex>`` (SQL), ``collection://<uuid>`` or ``view://<uuid>``, in
every workspace, so the ids inside an address are what the checks compare.

``packs``: pack name -> the pack as ``load_pack`` returns it.

``context`` (all optional): the session facts a hook or a script knows and the input does not::

    {
      "markers": ["schema"],   # "schema": build-workspace, add-entity-type or module is running
      "agent_id": "abr-0123abcd",
      "pages": {"<page uuid>": {"database": "Memory", "properties": {...},
                                "complete": true, "deleted": false}}
    }

``context["run"] == "import"`` is the script that imports the old rows: it alone may create a row in the old
Memory database (check ``memory-archive``) and rewrite an entity's page whole (``subject-page-rewrite``,
``history-line-edit``); a session's own calls never carry it.

``context["stubs"]`` maps a page id to ``{"wording", "size", "read"}`` when the session's latest fetch of that
page came back cut (``lib/session.py``). Saved to a file, the rest can be read there: its text takes any
edit but ``replace_content``, which would erase what was not read. Given back short by /abrain:doctor's
hook, it takes no edit until it is fetched again (check ``stub-page``).

``context["pages"]`` is the known present state of a row: the hook's per-session cache of what
``notion-fetch`` and the queries returned (``lib/session.py``), or the import's ledger. An entry
is in one of three states: absent (the session has not read the row); ``database`` names a pack
database (``properties`` holds what was read, ``complete`` says whether every property was);
or ``pack_row: false`` (the row was read and is no row of a pack database: a plain page, or a
row of a database the binding does not list), which the pack's row checks leave alone. In each,
``deleted: true`` says the last fetch showed the page in the trash: every update of it is
refused (check ``trashed-row``) until a new fetch shows it restored. A page that is no pack row may
carry ``wiki: true`` (a page of a knowledge tree or of the company wiki) or ``history: true`` (a
history page, never both) with ``history_lines``: the ④ lines the session saw on it, from its
fetch, its creation and each insert since, or None when they were never read.

An update carries a page id and the changed properties only. An update that changes Access is
refused (check ``unseen-row``) unless the row's present state holds the fields that decide it
(Access and Sensitive), and one that changes Sensitive unless it holds Sensitive: fetch the page, then retry. The import passes
the state of the rows it updates from its ledger. Other rows that depend on the present state
(conditional requirements, the level of a body edit) are decided only when that state is given;
without it they allow, and ``/abrain:doctor`` finds afterwards what they could not see.

An agent id with no row in the binding's registry is an agent nobody registered on this machine:
it writes at the private level only, Access holding the session's own Notion user alone (the
binding's ``bound_user_id``), in any database the pack allows; a wider write is refused, naming
``/abrain:setup``. Its registration (a write to the Agents registry) and the schema commands are
not limited.

Pack vocabulary
---------------
A pack (``packs/<name>.yaml``) declares ``databases`` (``name``, ``kind``: entity, record,
registry or catalogue; ``module``; ``title``; ``properties``; ``rules``; ``views``;
``no_phone``; ``linked`` overrides; ``links_one_way``: its linked-entity relations have no back
side on the entity databases; ``unlinked`` (3.0.0): a record database with no linked-entity relation, so no
"at least one linked entity" applies to it; ``back_relation_names``; ``icon``; ``without``: the common
record properties this database does not carry; ``formerly``: the names it had in an earlier
pack, so that a built workspace is renamed and not built twice; ``source``: ``relations`` and
``line``, the two forms in which a row names where it comes from; ``template``: an entity
database's page template, ``title`` and the ``around`` views of ③ (each on a ``relation``, or ``relations``);
``hidden_on_pages``: the
relations hidden on its pages, such as the old « Memories »), ``page_structure`` (the
``sections`` of an entity's page, ① to ④, each a ``heading`` and a ``line``, the
``history_line`` form, and ``history_page``: the ``title`` and the ``max_lines`` of the history
pages that hold an entity's ④ lines, which ``resolve_pack`` keeps as ``history_page`` for the
guard; ``template``, ``hidden_on_pages`` and the rest of ``page_structure`` are read by
``lib/workspace.py``, not kept by ``resolve_pack``), ``linked_entities`` (the
relations every record carries, ``at_least``), ``record_properties``, ``record_rules``,
``entity_properties``, ``modules``, ``retired_modules`` (modules an earlier pack declared: a binding that still
names one resolves without it, and ``modules_retired`` lists those it named), ``levels``, ``catch_all``, ``pages`` (each with its
``icon``; the company wiki's ``scope`` and ``brain_section``), ``parent_page`` (``icon``: the page the build runs under) and ``starting_rows`` (``database``,
``row``, ``icon``: the rows the pack names, the catch-all among them). An ``icon`` is one emoji:
a database's rows take it unless the pack names the row; ``icon_problems``
says when two share one or one is not a single emoji.
A linked-entity relation may be ``one_way`` on its own, in the common list or in one database's ``linked``
(3.0.0: Products and Tools re-pointed at Concepts beside
Terms). The other keys (zones, wikis, teamspaces, the hub template, cockpits, carry sets, GBrain's edges and
fields, emptied databases, the contract) are read by ``lib/workspace.py``, not kept by ``resolve_pack``.
A property has ``name``, ``type`` and any of: ``required``, ``values`` (closed),
``module_values``, ``open``, ``values_from`` (``databases``: the resolved pack's database names;
``connections``: open), ``groups`` (status), ``to``, ``limit``, ``inverse``, ``meaning``,
``number`` (``min``, ``max``, ``step``), ``single_line``, ``contact``, ``auto``, ``module``;
a formula ``expression`` (Notion's formula language, sent as ``FORMULA('<expression>')``), a
rollup ``relation``, ``target``, ``function`` in words and ``rollup_function``, the DDL's token
(``ROLLUP('<relation>', '<target>', '<token>')``); a formula or rollup without them is the
admin's, in the app. A view has ``name``, ``shows`` (in words), ``type`` (table, board,
calendar, timeline, gallery ...), ``dsl`` (the exact ``configure`` of notion-create-view, in
Notion's view DSL), and when the DSL cannot say all of it, ``window`` (the date window it means,
in words) and ``in_app`` (the part a person sets in the app); ``module``; ``note``.
A rule is ``{when: {P: [values]} | {P: {not: [values]}}, require: [..] | forbid: [..]}``,
``{when_set: [P], require_values: {Q: [values]}}`` or ``{group: linked_entities | [relations],
at_least: n | exactly: n}``. ``extends: <pack>`` inherits a base pack, the child winning per
database and per property, as GBrain's packs do; ``default_on`` of modules is not inherited.
"""

from __future__ import annotations

import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

__all__ = [
    "ALLOW", "ASK", "DENY", "CHECKS", "WRITE_TOOLS", "GUARDED_TOOLS", "RIGHTS_TOOLS", "HOSTED_TOOLS", "Finding", "Verdict", "PackError",
    "check_tool_call", "check_page_write", "resolve_pack", "validate_pack", "pack_counts",
    "load_pack", "load_packs", "load_binding", "find_secret_shapes", "find_phone_shapes",
    "parse_tool_name", "normalize_id", "level_of", "canonical_datetime", "plain_text", "stored_properties",
    "history_page", "is_history_title", "history_line_count", "history_page_lines",
    "icon_key", "same_icon", "icon_targets", "icon_problems", "row_icon",
    "person_value", "group_value",
]


def _load_packyaml():
    try:
        from . import packyaml as module  # type: ignore
        return module
    except ImportError:
        pass
    try:
        import packyaml as module  # type: ignore
        return module
    except ImportError:
        pass
    import importlib.util
    spec = importlib.util.spec_from_file_location("abrain_packyaml", Path(__file__).with_name("packyaml.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore
    return module


packyaml = _load_packyaml()

ALLOW, ASK, DENY = "allow", "ask", "deny"

# The guard's checks, by id. "pack-rule" carries the rules a database declares in its pack
# beyond its required fields.
CHECKS = {
    "wrong-connection": "A create into a data source that is not in the binding of the connection named in the tool",
    "no-parent": "A create with no parent (it would make a private page)",
    "other-workspace-id": "A Notion page id or URL recorded for the other connection, in properties or content",
    "required": "Required fields of the resolved pack",
    "closed-select": "A value outside a closed select",
    "secret-shape": "Secret and identifier shapes",
    "phone-shape": "A phone-shaped string in the body of a company record above the private level",
    "sensitive-company-group": "A Sensitive record whose Access holds the company group",
    "sensitive-widening": "An update that adds people or a group to the Access of a Sensitive record",
    "sensitive-lowering": "An update that clears the mark of a Sensitive record, or replaces it by one that more people may see",
    "sensitive-source": "A row created, shared with more people or newly linked while a record it cites, as this session read it, is marked Sensitive and is not open to all of the row's readers: the person present confirms it",
    "document-validated": "A row of Documents that becomes Validated, which says that a person agreed to its text: the person present confirms it",
    "decision-record": "A decision made Accepted, at its creation or later, with no Decided by, or with none of its Evidence relations (its source, its meeting, a timeline row), counting what the row holds; an imported row being reviewed and a workspace whose pack has no such property yet are not held",
    "decision-found": "A decision created Accepted whose evidence, as this session read it, comes from elsewhere than what the person said in the conversation: it enters Proposed, whoever is said to have taken it",
    "decision-accepted": "A decision found elsewhere that becomes Accepted: the person present confirms it",
    "others-decision": "A decision recorded as Accepted in the name of another member of the workspace, or one of theirs replaced, rejected, reworded, given a last day, trashed, moved or restored: the person present confirms it, told whose it is; a session that cannot tell whose it is reads the page that says it first",
    "decision-waits": "An Accepted decision superseded by one that is still Proposed: it stays in force until the new one is accepted",
    "original-missing": "A Sources row created with neither its original's link nor a line that says where the original is",
    "source-missing": "A timeline row, a fact or a belief created with neither an evidence relation nor a Source line in its text",
    "wide-scope": "A decision whose Scope is the widest the pack declares: the person present confirms it",
    "wiki-sources": "A wiki page, or, in a workspace whose pack still takes one, a page created under an entity's row, without its sources section",
    "hr-and-pay": "Sensitive 'HR and pay' written from a session whose bound Notion user is not the workspace owner",
    "plain-page": "A page created under an entity's row, or under an older page that hangs there: no property can say who wrote it, for whom or how finished it is, so it is created in a wiki, a draft too (packs company 3.0.12, personal 3.0.13)",
    "wiki-fields": "A page created by a wiki's data source without its Status (Draft or To validate), its Author, Written by Agent and, when the binding names its registry row, its Agent; and a first Status other than those two on a page the session made",
    "page-active": "A wiki page whose Status goes to Active, which says that a person agreed: the person present confirms it",
    "agent-rights": "A write outside what a person let this agent write alone, or a change of an agent's rights: put to the person (lib/rights.py)",
    "agent-scope": "A write by an agent whose registry row is not Enabled, or to a database outside its May write",
    "module-off": "A write to a database of a module that is off",
    "confidence-grid": "A fact's confidence off the 0.05 grid",
    "schema-tool": "Schema tools on the pack's databases outside build-workspace, add-entity-type and module",
    "pack-rule": "A rule the database declares in its pack",
    "binding": "The binding or its pack cannot be read (the guard fails closed)",
    "unseen-row": "A decision that a query showed without what says whose it is, about to be changed or replaced; an update of Access or Sensitive on a row whose present state the session has not read; from a session not bound to the owner, any update of a row that may carry an owner-only mark",
    "undeclared-property": "A property the row's database does not declare",
    "trashed-row": "An update of a page the session's last fetch showed in the trash",
    "unseen-parent": "A page created under a page the session never read and the binding does not name",
    "unseen-page": "A rewrite of the text of a page the session never read and the binding does not name",
    "no-write-skill": "A write to a bound workspace from a session that loaded none of the plugin's write skills and typed none of its commands that write",
    "memory-archive": "A new row in the old Memory database, kept as the archive of the earlier system (the script that imports old rows passes run: import)",
    "subject-page-rewrite": "A replace_content on the row page of an entity (an entity database's row, the catch-all row the binding names among them, read or not): its ① is rewritten with update_content, its ④ lines appended with insert_content to its latest history page",
    "history-line-edit": "An update_content whose old text holds a dated ④ History line, or a part of one holding its fixed words « · source: » or « · by: »; and any replace_content or update_content on a history page: a history line is never edited, a wrong one is corrected by a new line",
    "history-on-subject-page": "A new ④ line written on an entity's own page (insert_content, or an update_content that adds one): its ④ lines go on its history pages; the lines already there stay (the bound on an entity page)",
    "history-page": "A history page (titled by the pack's history_page, « History — {entity} ({n}) », under an entity's row) created with a title of another form or with anything but ④ lines, written with anything but insert_content of ④ lines at its end, or given a page under it",
    "history-page-full": "An insert that would take a history page past its pack's max_lines, or on a history page whose lines the session has not read: the next history page is opened, or the page fetched first",
    "history-title": "A knowledge or wiki page created or renamed with the pack's history title",
    "stub-page": "replace_content on a page whose latest notion-fetch came back cut, too long for one result: it would erase what was not read; or any edit of the text of a page, or a page created under it, that /abrain:doctor's hook gave back short",
    "person-form": "A person in a people property written in a form other than user:// and the id with its dashes, or a group other than space_permission_group-<id>",
    "entity-target": "A hosted write tool that can remove or falsify an entity's ① or ④ without a trace, aimed at an entity's page, a history page, one of the brain's databases or the page that holds them, as HOSTED_TOOLS rules it per tool; on notion-update-page, apply_template, is_skill or allow_deleting_content on an entity's page",
    "unseen-target": "Such a tool aimed at a page the session never read and the binding does not name, or at no page the guard can tell: refused until the page is fetched (fail closed, as unseen-page)",
    "write-rule": "The write rules (WRITE_RULES): a Timeline / Evidence row appended, never edited; a fact or take changed only Active → Superseded with its superseding pair, or Active → Retracted; an Accepted decision not rewritten, superseded by a new one; a decision written in Decisions alone, no Timeline row repeating it; a document entering Draft or To validate, going to Sent from Validated alone, its text changed once Validated or Sent only after its Status went back to To validate; aimed at such a row by a hosted tool that can rewrite or remove it",
    "compiled-truth-size": "An entity page's compiled truth written over its pack's max_bytes (2,048 bytes of the section's text, UTF-8), from the edit's own text or, for an edit inside the section, from the section the session's fetch read",
    "template-block": "An edit of an entity page whose old text holds a block of the template (the Log evidence button, its line, a view) that the new text drops",
    "emptied-database": "A row written into a database the pack empties into another (Products and Tools into Concepts) or has closed (Agent Memory), from a session; the import (run: import) still lands there",
    "register-link": "A session's write that sets, on a row of any database but the confidential register, a relation pointing to the register: an open row never points to it, the link lives on the register's side; the import (run: import) is not held",
    "decision-scope": "A session's new Decisions row with no Scope or no Why (a placeholder is none): a decision is scoped when it is captured and carries its reason and its reach; a workspace built with a pack before 3.0.5 is asked its Scope only",
    "digest": "In a session that digests the Inbox (it loaded abrain:digest or read a drop): a new Decisions row that is not Proposed is refused; a decision accepted, rejected or superseded, a fact superseded or retracted, or either given a last day, is asked of the person present, and refused in bypassPermissions mode, where the question may not be shown",
    "written-by": "Who wrote a page: a session's new row or entity page whose Written by is not Agent, or which leaves the Agent relation empty when the binding names its registry row; a change of the mark after the create; a new page whose text holds such a line, or an edit that drops, changes or adds one; under a pack before 3.0.12 (company) or 3.0.13 (personal), a page under an entity's row created without it. Person is a person's own mark, which no session writes or changes. The import (run: import) is not held",
    "own-page": "A person's own page (a page that is no row, whose text says « Written by: Person »): an edit of its text or its title, or a hosted tool that rewrites or trashes it; its change is proposed with notion-create-suggested-edit. A page with no mark, which may be a person's, replaced whole",
    "suggestion-accept": "A suggested edit accepted by a session, on any page: a person accepts it in Notion, since the guard sees the call and not who chose it",
}


def module_off_reason(what: str, module: Optional[str]) -> str:
    """A write to a module that is off: what the session does now, and what the admin and each person do to turn it on."""
    command = "/abrain:module %s on" % module if module else "/abrain:module <module> on"
    return ("%s belongs to %s, which is off in this workspace: write the row where the work fits among the modules that are on, or "
            "leave it and say so in the reply; to use it, the workspace admin runs %s, then each person runs /abrain:connect" % (
                what, "the module %s" % module if module else "a module", command))

TRASHED_REASON = ("the page is in the trash: restore it in Notion, then retry (after a new notion-fetch of the page, "
                  "which tells this session it is restored)")

# Every tool of Notion's hosted MCP connection, ruled on one criterion: can it remove or falsify an entity's ① Current
# state or ④ History without a trace, that is, with no ④ line saying so? The
# list is the union of Notion's own, 68 tools (https://developers.notion.com/guides/mcp/tools-faqs, "Where can I find
# a complete list of Notion MCP tools?", read 16-12-2026), and the 10 more a hosted connection exposed that day (75
# tools; marked "live only"); 3 of Notion's were not exposed then (notion-ai-search, notion-get-file-content,
# notion-update-enabled-skills). Each tool: (status, its rule, or why it is left alone).
# - "checked": the brain's writes, judged by the rows' and pages' checks, from a session that loaded a write skill or
#   typed a command that writes; move, duplicate and the deletes are also ruled on their target.
# - "target": ruled on its target alone, the page or database its input names; no write skill needed.
# - "rights": a write tool that cannot remove or falsify ① or ④, left alone for everyone but an agent whose rights a person chose
#   (lib/rights.py), which writes nothing outside them unasked.
# - "unguarded": the same, and nothing of it reaches a page or another person by itself; guarding it would restrain normal use.
# - "read": reads nothing into Notion.
# A target is told from what the session read (an entity's row, a history page) and from the binding (the brain's
# databases, the page that holds them, the catch-all row); a page the session never read is refused until fetched.
# hooks/hooks.json's PreToolUse matcher holds exactly the "checked", "target" and "rights" tools (lib/tests).
HOSTED_TOOLS = {
    "notion-create-pages": ("checked", "the rows' and pages' checks: a history page of ④ lines only, under its entity, in the title's form; no page under a history page; a knowledge page's sources section; Access and the pack's rules"),
    "notion-update-page": ("checked", "the same; on an entity's page no whole rewrite, no edit of a ④ line, no new ④ line, no apply_template, no is_skill, no allow_deleting_content; on a history page only insert_content of ④ lines at its end"),
    "notion-move-pages": ("checked", "a module that is off, the agent's scope; refused on an entity's page or a history page moved, a history page as the new parent, or a page not read"),
    "notion-duplicate-page": ("checked", "the agent's scope; refused on a history page or a page not read: the copy lands beside it, under ④, repeating its lines (an entity page's copy is a new row, the original's ① and ④ untouched)"),
    "notion-delete-pages": ("checked", "refused on an entity's page, a history page, or a page not read: abrain retires a page, never trashes it"),
    "notion-delete-databases": ("checked", "refused on a database of the brain"),
    "notion-create-database": ("checked", "schema-tool: a pack database is made only by build-workspace, add-entity-type or module"),
    "notion-update-data-source": ("checked", "schema-tool: a pack database's schema is changed only by those commands"),
    "notion-create-view": ("checked", "a write skill or a schema command loaded; a view holds no ① or ④"),
    "notion-update-view": ("checked", "the same"),
    "notion-restore-version": ("target", "refused on an entity's page, a history page, a database of the brain, the page that holds them, or a page not read: it undoes the ① rewrites and drops the ④ lines written since"),
    "notion-create-suggested-edit": ("checked", "judged as the edit it becomes once accepted, by notion-update-page's checks; the one way to change the text of a person's own page"),
    "notion-resolve-suggested-edit": ("target", "accept refused on every page: a person accepts, in Notion; reject allowed"),
    "notion-convert-page-to-skill": ("target", "refused on an entity's page, a history page, or a page not read: it changes what the page is, and notion-upload-skill then rewrites a Skill whole"),
    "notion-upload-skill": ("target", "refused on an entity's page, a history page, or a page not read: it replaces the page's title and body"),
    "notion-convert-to-meetings-database": ("target", "refused on a database of the brain, or a view address the binding cannot place: it changes what its rows are and may add properties (live only)"),
    "notion-create-meeting-note": ("target", "with a page as parent, refused on an entity's page, a history page, or a page not read: the note is appended to that page's text, under ④; other parents allowed (live only)"),
    "notion-spawn-session": ("rights", "not refused (refusing it blocked a whole Notion feature): the Custom Agent it starts writes with its own permissions, and its writes do not pass the guard, as reference/access.md says"),
    "notion-send-message-to-session": ("rights", "the same: it gives a running Custom Agent its next task"),
    "notion-create-comment": ("rights", "a comment is not the page's text: ① and ④ stay as they are"),
    "notion-update-comment": ("rights", "one's own comment, not the page's text"),
    "notion-delete-comment": ("rights", "one's own comment, not the page's text"),
    "notion-set-comment-reaction": ("unguarded", "a reaction on a comment"),
    "notion-set-discussion-resolved": ("rights", "a discussion's state, not the page's text"),
    "notion-create-attachment": ("unguarded", "an upload: placing it on a page goes through notion-create-pages or notion-update-page, which are checked"),
    "notion-create-file-upload": ("unguarded", "an upload address for a local file; placing the file is checked as above"),
    "notion-create-folder": ("rights", "a page's folder is not inserted in the page's text"),
    "notion-update-folder": ("rights", "a folder's files, not a page's text"),
    "notion-restore-pages": ("rights", "it brings pages back from the Trash and removes or rewrites nothing; abrain never trashes an entity's page or a history page"),
    "notion-link-meeting-note-to-calendar-event": ("rights", "it links a meeting note to an event; no page's text changes (live only)"),
    "notion-update-page-favorites": ("unguarded", "one person's favourites (live only)"),
    "notion-update-sidebar-tabs": ("unguarded", "one person's sidebar (live only)"),
    "notion-update-skill-settings": ("unguarded", "one person's settings for a Skill (live only)"),
    "notion-update-enabled-skills": ("unguarded", "one person's enabled Skills"),
    "notion-complete-mcp-setup": ("unguarded", "it records that a setup flow was completed (live only)"),
    "notion-stop-session": ("unguarded", "it stops a Custom Agent session"),
    "notion-calendar-create-events": ("rights", "calendar events, not Notion pages"),
    "notion-calendar-update-events": ("rights", "calendar events, not Notion pages"),
    "notion-calendar-cancel-events": ("rights", "calendar events, not Notion pages"),
}
HOSTED_TOOLS.update({tool: ("read", "") for tool in (
    "notion-ai-search", "notion-search", "notion-connector-search", "notion-fetch", "notion-query-data-sources",
    "notion-query-meeting-notes", "notion-list-pages", "notion-list-page-backlinks", "notion-get-self", "notion-get-teams",
    "notion-get-groups", "notion-get-users", "notion-get-tool-access", "notion-get-comments", "notion-get-suggested-edit",
    "notion-get-version-changes", "notion-view-version", "notion-get-async-task", "notion-download-attachment",
    "notion-get-file-content", "notion-get-file-download-urls", "notion-download-skill", "notion-get-enabled-skills",
    "notion-memory-search", "notion-search-agents", "notion-query-sessions", "notion-search-sessions",
    "notion-get-session-status", "notion-wait-session", "notion-list-session-events", "notion-read-session-event",
    "notion-calendar-list-calendars", "notion-calendar-list-events", "notion-calendar-list-coworkers-events",
    "notion-calendar-list-calendar-resources", "notion-calendar-list-contacts",
    "notion-get-sidebar-tabs", "notion-get-setup-guide", "notion-get-context")})  # the last three: live only
WRITE_TOOLS = {tool for tool, (status, _rule) in HOSTED_TOOLS.items() if status == "checked"}
TARGET_TOOLS = {tool for tool, (status, _rule) in HOSTED_TOOLS.items() if status == "target"}  # no write skill needed
GUARDED_TOOLS = WRITE_TOOLS | TARGET_TOOLS  # what the checks below judge, for everyone
RIGHTS_TOOLS = {tool for tool, (status, _rule) in HOSTED_TOOLS.items() if status == "rights"}  # with GUARDED_TOOLS, the guard's matcher
_NO_RULE_TOOLS = {"notion-create-view", "notion-update-view"}

# The plugin's own search server (servers/notion_search.py): the workspace a call reads is
# named in its ``connection`` argument (not ``workspace``: Notion's hosted notion-fetch
# accepts extra keys and its server reads a ``workspace`` key),
# not in the server's name. Claude Code registers a plugin's server as ``plugin:<plugin>:<server>``
# and names its tools ``mcp__plugin_<plugin>_<server>__<tool>``
# (https://code.claude.com/docs/en/mcp#plugin-provided-mcp-servers).
SEARCH_SERVER_NAMES = {"plugin:abrain:notion", "plugin_abrain_notion"}
SEARCH_ARGUMENT = "connection"
SCHEMA_MARKER = "schema"
WRITE_MARKER = "write"  # the session loaded a write skill, or typed a command that writes
WRITE_SKILLS = {"abrain:remember", "abrain:ingest"}
# The old Memory database, kept as the archive of the earlier system: by the name it has in a pack, or had before (``formerly``).
# Packs 3.0.0 rename it « Timeline / Evidence » in place, where a session appends rows; under an earlier pack the guard refuses
# a session's new row there.
MEMORY_ARCHIVE_NAMES = {"Memory", "Memory archive (old OS)", "Memories", "Timeline / Evidence"}
# A ④ History line: ``DD-MM-YYYY · what changed ...`` (a list bullet, bold, an ISO date or a date mention are tolerated).
HISTORY_LINE = re.compile(
    r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?[*_]*(?:\d{2}-\d{2}-\d{4}|\d{4}-\d{2}-\d{2}|<(?:mention-)?date\s+start=\"\d{4}-\d{2}-\d{2}[^>]*>(?:</(?:mention-)?date>)?)[*_]*\s*·")
WRITING_COMMANDS = {"abrain:build-workspace", "abrain:setup", "abrain:module", "abrain:add-entity-type", "abrain:open"}  # connect and doctor write nothing in Notion

_TYPES = {
    "title", "rich_text", "number", "select", "multi_select", "status", "date", "people",
    "files", "checkbox", "url", "email", "phone_number", "relation", "rollup", "formula",
    "unique_id", "created_time", "created_by", "last_edited_time", "last_edited_by",
}
_AUTO_TYPES = {"rollup", "formula", "unique_id", "created_time", "created_by", "last_edited_time", "last_edited_by"}
_CHOICE_TYPES = {"select", "multi_select", "status"}
_LIST_TYPES = {"multi_select", "relation", "people", "files"}
_TEXT_TYPES = {"title", "rich_text"}
_CONTACT_TYPES = {"email", "phone_number", "url"}
_KINDS = {"entity", "record", "registry", "catalogue"}


class PackError(ValueError):
    """The pack is inconsistent: a relation, a rule or a module names something it lacks."""


class Finding:
    __slots__ = ("outcome", "check", "reason")

    def __init__(self, outcome: str, check: str, reason: str):
        self.outcome = outcome
        self.check = check
        self.reason = reason

    def as_dict(self) -> dict:
        return {"outcome": self.outcome, "check": self.check, "reason": self.reason}

    def __repr__(self) -> str:
        return "Finding(%r, %r, %r)" % (self.outcome, self.check, self.reason)


class Verdict:
    __slots__ = ("outcome", "reason", "findings")

    def __init__(self, outcome: str, reason: str, findings: Sequence[Finding] = ()):
        self.outcome = outcome
        self.reason = reason
        self.findings = tuple(findings)

    @property
    def checks(self) -> Set[str]:
        """The ids of the checks behind the outcome."""
        return {f.check for f in self.findings if f.outcome == self.outcome}

    def as_dict(self) -> dict:
        return {"outcome": self.outcome, "reason": self.reason, "findings": [f.as_dict() for f in self.findings]}

    def __repr__(self) -> str:
        return "Verdict(%r, %r)" % (self.outcome, self.reason)


def _verdict(findings: List[Finding]) -> Verdict:
    for outcome in (DENY, ASK):
        chosen = [f for f in findings if f.outcome == outcome]
        if chosen:
            reasons = []
            secret = any(f.check == "secret-shape" for f in chosen)
            for f in chosen:
                reason = f.reason
                if secret and f.check != "secret-shape":  # it may name the row by the title that holds the secret
                    reason = _masked(reason, [m for m in _secret_matches(reason) if m[4]])
                if reason not in reasons:
                    reasons.append(reason)
            prefix = "abrain guard refused this write: " if outcome == DENY else "abrain guard: a person must confirm: "
            return Verdict(outcome, prefix + " | ".join(reasons), findings)
    return Verdict(ALLOW, "", findings)


# ---------------------------------------------------------------------------------------------
# Loading (file reads, kept out of the checks)

def packs_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "packs"


def load_pack(name_or_path: str, directory: Optional[Path] = None) -> dict:
    path = Path(name_or_path)
    if path.suffix not in (".yaml", ".yml"):
        path = Path(directory or packs_dir()) / (str(name_or_path) + ".yaml")
    data = packyaml.load_file(path)
    if not isinstance(data, dict) or data.get("api_version") != "abrain-pack-v1":
        raise PackError("%s is not an abrain pack (api_version abrain-pack-v1)" % path)
    return data


def load_packs(directory: Optional[Path] = None) -> Dict[str, dict]:
    result = {}
    for path in sorted(Path(directory or packs_dir()).glob("*.yaml")):
        pack = load_pack(str(path))
        result[pack["name"]] = pack
    return result


def load_binding(path) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------------------------
# Ids and values

_UUID = re.compile(
    r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{8}-?[0-9A-Fa-f]{4}-?[0-9A-Fa-f]{4}-?[0-9A-Fa-f]{4}-?[0-9A-Fa-f]{12})(?![0-9A-Fa-f])"
)


def normalize_id(value: Any) -> Optional[str]:
    """The 32 lower-case hex digits of the first Notion id in value (a UUID with or without
    dashes, a URL, ``collection://...``, ``space_permission_group-...``), or None."""
    if not isinstance(value, str):
        return None
    match = _UUID.search(value)
    if not match:
        return None
    return match.group(1).replace("-", "").lower()


_HEX_DASHED = r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
_PERSON_FORM = re.compile(r"^(?:user://%s|space_permission_group-(?:%s|[0-9A-Fa-f]{32}))$" % (_HEX_DASHED, _HEX_DASHED))


def person_value(ident: Any) -> Optional[str]:
    """A Notion user as the write tools take it in a people property: ``user://`` and the id with
    its dashes. Notion refuses a bare id and ``user://`` with an id without dashes ("is not a user
    id"); a fetch reads people back in this form."""
    raw = normalize_id(str(ident or ""))
    if not raw:
        return None
    return "user://%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:])


def group_value(ident: Any) -> Optional[str]:
    """A Notion group as the write tools take it in a people property: ``space_permission_group-``
    and its id (accepted by notion-update-page and read back in this form;
    ``group://`` is refused)."""
    raw = normalize_id(str(ident or ""))
    if not raw:
        return None
    return "space_permission_group-%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:])


def person_form_reason(binding: dict) -> str:
    """The accepted forms, with this session's own person, for a refusal's reason."""
    me = person_value(binding.get("bound_user_id"))
    company = group_value(binding.get("company_group_id"))
    text = "each person as user:// and the id with its dashes"
    if me:
        text += " (the person writing: %s)" % me
    text += "; a group as space_permission_group- and its id"
    if company:
        text += " (the company group: %s)" % company
    return text


def _ids_in(obj: Any) -> Set[str]:
    found: Set[str] = set()
    for text in _strings(obj):
        for match in _UUID.finditer(text):
            found.add(match.group(1).replace("-", "").lower())
    return found


def _strings(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            for item in _strings(value):
                yield item
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            for item in _strings(value):
                yield item


def _as_list(value: Any) -> List[Any]:
    """The items of a property value: a list, a JSON list in a string, or one value. Observed
    (03-12-2026): a fetch gives a list value as a list, the rows, view and SQL modes as a JSON
    string (``"[\\"user://<uuid>\\"]"``); both read here. Several people, or a group, in one
    value were not seen: readers of people and relations count ids with ``_refs``."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [v for v in value if v is not None and v != ""]
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, list):
                return [v for v in parsed if v is not None and v != ""]
        return [text]
    return [value]


def _is_empty(value: Any) -> bool:
    return len(_as_list(value)) == 0


def _first(value: Any) -> Optional[str]:
    items = _as_list(value)
    return str(items[0]) if items else None


def _refs(value: Any) -> List[str]:
    """Every id a people or relation value names, as 32 hex digits, or the item itself when it
    names none. A string that names several ids gives each of them, so that a value read in a
    form not yet seen (UNVERIFIED, see ``_as_list``) counts every person or group it holds:
    several readers make a row shared, never private."""
    found: List[str] = []
    for item in _as_list(value):
        text = str(item)
        ids = [m.group(1).replace("-", "").lower() for m in _UUID.finditer(text)]
        found.extend(ids if ids else [text.strip()])
    return [f for f in found if f]


def _checkbox(value: Any) -> Optional[bool]:
    """UNVERIFIED for a value read back (see ``_as_list``): any form not listed is None, which
    every caller reads as unchecked (an agent's Enabled box: the guard then refuses its writes)."""
    if isinstance(value, bool):
        return value
    if value in ("__YES__", "true", "1", 1):
        return True
    if value in ("__NO__", "false", "0", 0):
        return False
    return None


_DATE_KEY = re.compile(r"^date:(.+):(start|end|is_datetime)$")
_PLACE_KEY = re.compile(r"^place:(.+):(name|address|latitude|longitude|google_place_id)$")


def _normalize_properties(props: Optional[dict], title: Optional[str] = None) -> Dict[str, Any]:
    """Property keys as the pack names them: no ``userDefined:`` prefix, a date's split keys
    folded into one value (its start), ``title`` read as the database's title property."""
    out: Dict[str, Any] = {}
    for key, value in (props or {}).items():
        name = str(key)
        if name.lower().startswith("userdefined:"):
            name = name[len("userdefined:"):]
        date = _DATE_KEY.match(name)
        if date:
            if date.group(2) == "start":
                out[date.group(1)] = value
            continue
        place = _PLACE_KEY.match(name)
        if place:
            if place.group(2) == "name":
                out[place.group(1)] = value
            continue
        if name == "title" and title and title != "title":
            name = title
        out[name] = value
    return out


# One property comes back in several spellings by the way it was read
# (on the same rows): a created time is "2025-01-02T03:04:05.678Z" from a fetch, the rows mode and a
# view, and "2025-01-02 03:04:05Z" from SQL; a fetched title holds Notion markup (a date mention
# came as "<b><date start=... /></b>"), where SQL and the rows mode gave plain text. A value read
# back is stored in one form, so that two reads of one row compare like with like.
_DATETIME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?$")
_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)((?:\s+[^<>]*?)?)\s*(/?)>")
_ATTR = re.compile(r'([A-Za-z_:-]+)="([^"]*)"')


def canonical_datetime(value: Any) -> Any:
    """A date-time string as ``YYYY-MM-DDTHH:MM:SSZ`` in UTC, seconds kept and fractions dropped
    (the precision SQL reads), or as ``YYYY-MM-DDTHH:MM:SS`` when it names no zone; any other
    value, a date alone included, is returned as it is."""
    if not isinstance(value, str):
        return value
    match = _DATETIME.match(value.strip())
    if not match:
        return value
    year, month, day, hour, minute, second, zone = match.groups()
    import datetime as _dt
    try:
        moment = _dt.datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0))
    except ValueError:
        return value
    if zone is None:
        return moment.strftime("%Y-%m-%dT%H:%M:%S")
    if zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        digits = zone[1:].replace(":", "")
        moment -= sign * _dt.timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


_MD_LINK = re.compile(r"\[([^\]\n]*)\]\((?:[^()\s]|\([^()\s]*\))*\)")
_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")


def plain_text(value: Any) -> Any:
    """A text without Notion markup, as SQL reads it: tags removed (``<b>x</b>`` gives ``x``), a
    Markdown link reduced to its text (``[text](url)`` gives ``text``), bold sent as ``**x**``
    given as ``x``, a self-closing mention given by its most telling attribute (a date mention by
    its start and start time, another by its title or name), entities left as written. Observed
    (03-12-2026): a fetch and the rows mode give ``<b>bold</b>`` and ``[link](url)``, SQL ``bold``
    and ``link``; the date mention on 02-12-2026; other mentions are read leniently."""
    if not isinstance(value, str) or not any(c in value for c in "<[*"):
        return value

    def render(match: "re.Match") -> str:
        closing, tag, attrs, self_closing = match.groups()
        if closing or not self_closing:
            return ""
        found = dict(_ATTR.findall(attrs or ""))
        if tag == "date" and found.get("start"):
            return " ".join(v for v in (found.get("start"), found.get("start-time")) if v)
        return found.get("title") or found.get("name") or ""

    text = _TAG.sub(render, value) if "<" in value else value
    text = _MD_LINK.sub(r"\1", text)
    text = _MD_BOLD.sub(r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _relation_address(item: Any) -> Any:
    """A related page in the fetch's form, ``https://app.notion.com/p/<32 hex>``, whatever form it
    was read in (SQL gives ``https://app.notion.com/<32 hex>``); an item naming no id as read."""
    ident = normalize_id(str(item)) if isinstance(item, str) else None
    return "https://app.notion.com/p/%s" % ident if ident else item


def stored_properties(props: Dict[str, Any], title: Optional[str] = None,
                      kinds: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Properties read back from Notion as the session's cache keeps them, in one form whatever
    the mode that read them (03-12-2026: a fetch gives lists as lists,
    the rows, view and SQL modes as JSON strings; SQL gives text without markup, a relation's
    address without ``/p/``, ``null`` for an empty value, and date-times as ``YYYY-MM-DD
    HH:MM:SSZ``). ``kinds`` maps a property to its type in the pack:

    - date-times: ``YYYY-MM-DDTHH:MM:SSZ`` in UTC (``canonical_datetime``), any property;
    - title and rich text: plain text (``plain_text``), ``""`` when empty; a decision's Why keeps its links, since the one to the
      fact it replaces is all that leads there (``session._replaces``);
    - multi-select, people, relation, files: a list, a JSON-list string decoded, ``[]`` when
      empty; a relation's pages in the fetch's address form.

    - a unique id: its number, an integer, whatever the mode (a fetch gave
      ``"TASK-1"``, the rows and view modes ``"1"``, SQL ``1``); a value with no number, as read.

    A property of a type not known here is kept as read: stripping a people or relation value
    read in a form not yet seen (several people, a group) could lose the ids the guard counts."""
    kinds = kinds or {}
    out: Dict[str, Any] = {}
    for name, value in (props or {}).items():
        kind = "title" if title and name == title else kinds.get(name)
        if kind in _TEXT_TYPES:
            value = "" if value is None else value if name == "Why" else plain_text(value)
        elif kind == "unique_id":
            number = re.search(r"(\d+)$", str(value)) if isinstance(value, (str, int)) and not isinstance(value, bool) else None
            value = int(number.group(1)) if number else value
        elif kind in _LIST_TYPES:
            value = [_relation_address(v) for v in _as_list(value)] if kind == "relation" else _as_list(value)
        out[name] = canonical_datetime(value)
    return out


# ---------------------------------------------------------------------------------------------
# Packs: resolution, lint, counts

def _copied(value: Any) -> Any:
    """A copy of what a pack file holds (dicts, lists, plain values), several times faster than ``copy.deepcopy``."""
    if isinstance(value, dict):
        return {key: _copied(one) for key, one in value.items()}
    return [_copied(one) for one in value] if isinstance(value, list) else value


def _merge_extends(pack: dict, catalog: Optional[Dict[str, dict]], seen: Tuple[str, ...] = ()) -> dict:
    base_name = pack.get("extends")
    if not base_name:
        return pack
    base_name = str(base_name).split("@")[0]
    if base_name in seen or base_name == pack.get("name"):
        raise PackError("pack %s: extends loops through %s" % (pack.get("name"), base_name))
    if not catalog or base_name not in catalog:
        raise PackError("pack %s extends %s, which is not loaded" % (pack.get("name"), base_name))
    base = _merge_extends(catalog[base_name], catalog, seen + (pack.get("name", ""),))
    merged = _copied(base)
    for key, value in pack.items():
        if key == "databases":
            by_name = {d["name"]: d for d in merged.get("databases", [])}
            order = [d["name"] for d in merged.get("databases", [])]
            for child_db in value or []:
                name = child_db["name"]
                if name in by_name:
                    parent_db = _copied(by_name[name])
                    child_props = {p["name"]: p for p in child_db.get("properties", [])}
                    props = [child_props.pop(p["name"], p) for p in parent_db.get("properties", [])]
                    props.extend(child_props.values())
                    parent_db.update({k: v for k, v in child_db.items() if k != "properties"})
                    parent_db["properties"] = props
                    by_name[name] = parent_db
                else:
                    by_name[name] = child_db
                    order.append(name)
            merged["databases"] = [by_name[n] for n in order]
        elif key == "modules":
            modules = merged.get("modules") or {}
            modules = {m: {k: v for k, v in spec.items() if k != "default_on"} for m, spec in modules.items()}
            modules.update(value or {})
            merged["modules"] = modules
        elif key == "linked_entities" and isinstance(value, dict):
            linked = dict(merged.get("linked_entities") or {})
            relations = {r["name"]: r for r in linked.get("relations", [])}
            for rel in value.get("relations", []):
                relations[rel["name"]] = rel
            linked.update({k: v for k, v in value.items() if k != "relations"})
            linked["relations"] = list(relations.values())
            merged["linked_entities"] = linked
        elif key in ("record_properties", "entity_properties"):
            props = {p["name"]: p for p in merged.get(key, [])}
            for p in value or []:
                props[p["name"]] = p
            merged[key] = list(props.values())
        else:
            merged[key] = value
    merged.pop("extends", None)
    return merged


def _prop_spec(raw: dict, db_module: str, origin: str) -> dict:
    if "name" not in raw or "type" not in raw:
        raise PackError("%s: a property needs a name and a type: %r" % (origin, raw))
    if raw["type"] not in _TYPES:
        raise PackError("%s: unknown property type %r" % (origin, raw["type"]))
    spec = dict(raw)
    spec["module"] = raw.get("module", "core")
    modules = {db_module, spec["module"]}
    spec["requires"] = modules
    if raw["type"] in _AUTO_TYPES:
        spec["auto"] = True
    if raw["type"] == "status":
        groups = raw.get("groups") or {}
        unknown = set(groups) - {"to_do", "in_progress", "complete"}
        if unknown:
            raise PackError("%s: status groups are to_do, in_progress, complete, not %s" % (origin, sorted(unknown)))
        spec["values"] = [v for key in ("to_do", "in_progress", "complete") for v in groups.get(key, [])]
    return spec


def lower_first(name: str) -> str:
    """« Status » -> « status », « Old ID » -> « old ID »; an acronym (« URL ») is kept: the contract's « Imported <name> »."""
    first = name.split(" ", 1)[0]
    return name if first.isupper() and len(first) > 1 else name[0].lower() + name[1:]


_QUOTED_NAME = '"%s"'


def contracted(pack: dict) -> dict:
    """The pack as a built workspace reads once its contract is applied (``contract.applied``): each carried property
    of the databases ``contract`` names is « Imported <name> » (``renamed_from`` keeps its name in the pack, ``formerly`` lets a
    build rename a workspace not contracted yet rather than add a second column), and the rules, views and GBrain mappings that
    name it (``follows_the_rename``) follow. The pack file keeps the pre-contract names, which the import tool and the mover read
    (``lib/workspace.py`` ``contract_renames`` gives the same map before and after). A pack whose contract is not applied is
    returned as it is."""
    contract = pack.get("contract") or {}
    if not contract.get("applied"):
        return pack
    pack = _copied(pack)
    prefix = str(contract.get("prefix") or "Imported ")
    renamed_links: Dict[str, str] = {}
    for raw in pack.get("databases") or []:
        if raw.get("name") not in (contract.get("databases") or []):
            continue
        renames: Dict[str, str] = {}
        for prop in raw.get("properties") or []:
            old = str(prop.get("name") or "")
            if prop.get("carried") and old and not old.startswith(prefix):
                new = prefix + lower_first(old)
                renames[old] = new
                prop["name"] = new
                prop["renamed_from"] = old
                prop["formerly"] = [old] + [f for f in prop.get("formerly") or [] if f != old]
        if not renames:
            continue
        for old, new in renames.items():
            renamed_links["%s.%s" % (raw["name"], old)] = "%s.%s" % (raw["name"], new)

        def name_of(value: Any) -> Any:
            return renames.get(value, value) if isinstance(value, str) else value

        for rule in raw.get("rules") or []:
            if isinstance(rule.get("when"), dict):
                rule["when"] = {name_of(k): v for k, v in rule["when"].items()}
            for key in ("require", "forbid"):
                if isinstance(rule.get(key), list):
                    rule[key] = [name_of(v) for v in rule[key]]
            if isinstance(rule.get("group"), list):
                rule["group"] = [name_of(v) for v in rule["group"]]
        for view in raw.get("views") or []:
            dsl = view.get("dsl")
            if isinstance(dsl, str):
                for old, new in renames.items():
                    dsl = dsl.replace(_QUOTED_NAME % old, _QUOTED_NAME % new)
                view["dsl"] = dsl
        raw["hidden_on_pages"] = [name_of(v) for v in raw.get("hidden_on_pages") or []]
        mapping = raw.get("gbrain") if isinstance(raw.get("gbrain"), dict) else None
        if mapping and isinstance(mapping.get("fields"), dict):
            mapping["fields"] = {k: name_of(v) for k, v in mapping["fields"].items()}
    for link in pack.get("link_types") or []:
        if isinstance(link, dict) and isinstance(link.get("placed"), list):
            link["placed"] = [renamed_links.get(v, v) for v in link["placed"]]
    return pack


def resolve_pack(pack: dict, modules_on: Optional[Iterable[str]] = None,
                 catalog: Optional[Dict[str, dict]] = None, as_declared: bool = False) -> dict:
    """The pack with its base merged, the common properties and linked-entity relations added
    to each database, the two-way relations' inverse properties generated, and each database,
    property and value marked active or not for the modules switched on; its contract applied when it says so, unless
    ``as_declared`` asks for the pack file's own names (its tests, and the tools that read it before the contract)."""
    pack = _merge_extends(pack, catalog)
    if not as_declared:
        pack = contracted(pack)
    name = pack.get("name", "?")
    declared = pack.get("modules") or {}
    for module, spec in declared.items():
        if not isinstance(spec, dict):
            raise PackError("pack %s: module %s must be a mapping" % (name, module))
    retired = pack.get("retired_modules") or {}
    if not isinstance(retired, dict):
        raise PackError("pack %s: retired_modules must be a mapping" % name)
    if set(retired) & set(declared):
        raise PackError("pack %s: the module(s) %s are both declared and retired" % (name, sorted(set(retired) & set(declared))))
    offered = {m for m, spec in declared.items() if spec.get("offered", True) is not False}
    if modules_on is None:
        modules_on = [m for m in offered if declared[m].get("default_on")]
    modules_on = set(modules_on)
    # A module this pack retired (``retired_modules``, 2.4.0) that a settings page or a binding still names
    # drops out, so that a workspace built before resolves, and the guard still judges its writes.
    named_retired = sorted(modules_on & set(retired))
    modules_on -= set(retired)
    unknown = modules_on - set(declared)
    if unknown:
        raise PackError("pack %s does not declare the module(s) %s" % (name, sorted(unknown)))
    not_offered = modules_on - offered
    if not_offered:
        raise PackError("pack %s does not offer the module(s) %s" % (name, sorted(not_offered)))
    on = {"core"} | modules_on
    known_modules = {"core"} | set(declared)

    pages = {p["name"]: dict(p, module=p.get("module", "core")) for p in pack.get("pages") or []}
    raw_dbs = pack.get("databases") or []
    db_names = [d.get("name") for d in raw_dbs]
    if len(set(db_names)) != len(db_names):
        raise PackError("pack %s: a database name appears twice" % name)

    linked = pack.get("linked_entities") or {}
    linked_relations = linked.get("relations") or []
    databases: Dict[str, dict] = {}
    for raw in raw_dbs:
        db_name = raw["name"]
        kind = raw.get("kind")
        if kind not in _KINDS:
            raise PackError("pack %s: database %s has kind %r" % (name, db_name, kind))
        module = raw.get("module", "core")
        props: Dict[str, dict] = {}
        without = set(raw.get("without") or [])

        def add(prop_raw: dict, **extra: Any) -> None:
            spec = _prop_spec(dict(prop_raw, **extra), module, "%s.%s" % (name, db_name))
            if spec["name"] in props:
                raise PackError("pack %s: %s has two properties named %s" % (name, db_name, spec["name"]))
            props[spec["name"]] = spec

        for prop in raw.get("properties") or []:
            add(prop)
        # A carried property renamed by the contract (3.0.6) keeps its pre-contract name here, so that a common one is not added twice.
        renamed_from = {spec.get("renamed_from") for spec in props.values() if spec.get("renamed_from")}
        linked_names: List[str] = []
        overrides = raw.get("linked") or {}
        one_way = bool(raw.get("links_one_way"))  # no back side on the entity's row: a page made for people shows no memory
        if kind == "record":
            # ``unlinked`` (3.0.0): a record database with no linked-entity relation (the Confidential register),
            # so the guard's "at least one linked entity" does not apply to it. A linked relation marked ``one_way`` has no
            # back side whatever its database says (3.0.0: Products and Tools re-pointed at Concepts beside Terms), and so has
            # one marked in its database's ``linked`` (the personal Tasks, Meetings and Sources on Dossiers).
            for rel in [] if raw.get("unlinked") else linked_relations:
                if rel["name"] in props or rel["name"] in renamed_from:
                    continue
                extra = dict(overrides.get(rel["name"]) or {})
                no_back = one_way or bool(rel.get("one_way")) or bool(extra.pop("one_way", False))
                add(dict(rel, type="relation", linked=True, one_way=no_back, **extra))
                linked_names.append(rel["name"])
            for prop in pack.get("record_properties") or []:
                if prop["name"] not in props and prop["name"] not in without and prop["name"] not in renamed_from:
                    add(prop)
        elif kind == "entity":
            for prop in pack.get("entity_properties") or []:
                if prop["name"] not in props and prop["name"] not in renamed_from:
                    add(prop)
        rules = list(raw.get("rules") or [])
        if kind == "record":
            common = [r for r in pack.get("record_rules") or []
                      if not without & (set(r.get("when") or {}) | set(r.get("require") or []) | set(r.get("forbid") or []))]
            rules = common + rules
        databases[db_name] = {
            "name": db_name, "kind": kind, "module": module, "title": raw.get("title"), "zone": raw.get("zone"),
            "properties": props, "rules": rules, "linked": linked_names,
            "no_phone": raw.get("no_phone") == "always", "views": raw.get("views") or [],
            "feeds_facts": bool(raw.get("feeds_facts")),
            "back_relation_names": raw.get("back_relation_names") or {},
            "icon": raw.get("icon"),
            "rows_icon": raw.get("rows_icon"),  # 3.0.5: a hidden base's own icon is native, its rows keep the emoji
            "formerly": [str(n) for n in raw.get("formerly") or []],
            "source": dict(raw.get("source") or {}),
        }

    # Relation targets, and the modules a relation needs.
    for db in databases.values():
        for spec in db["properties"].values():
            if spec["type"] != "relation":
                continue
            target = spec.get("to")
            if target in databases:
                spec["requires"] = spec["requires"] | {databases[target]["module"]}
            elif target in pages:
                spec["requires"] = spec["requires"] | {pages[target]["module"]}
                spec["to_page"] = True
            else:
                raise PackError("pack %s: %s.%s relates to %r, which the pack does not declare" % (name, db["name"], spec["name"], target))

    # Generated inverses of two-way relations.
    for db in list(databases.values()):
        for spec in list(db["properties"].values()):
            if spec["type"] != "relation" or spec.get("generated") or spec.get("to_page"):
                continue
            target = databases[spec["to"]]
            former: List[str] = []
            if spec.get("linked") and spec.get("one_way"):
                continue
            if spec.get("linked"):
                inverse = target["back_relation_names"].get(db["name"], db["name"])
                former = [target["back_relation_names"].get(old, old) for old in db.get("formerly") or []]
            else:
                inverse = spec.get("inverse")
            if not inverse:
                continue
            spec["inverse"] = inverse
            if target["name"] == db["name"] and inverse == spec["name"]:
                spec["symmetric"] = True
                continue
            if inverse in target["properties"]:
                raise PackError("pack %s: the inverse %s.%s of %s.%s collides with a property already there" % (
                    name, target["name"], inverse, db["name"], spec["name"]))
            target["properties"][inverse] = {
                "name": inverse, "type": "relation", "to": db["name"], "generated": True,
                "inverse": spec["name"], "inverse_of": "%s.%s" % (db["name"], spec["name"]),
                "module": "core", "requires": set(spec["requires"]),
                "meaning": spec.get("inverse_meaning"),
                "formerly": [f for f in former if f != inverse],
            }

    # Activity for the modules switched on, and module references.
    for db in databases.values():
        if db["module"] not in known_modules:
            raise PackError("pack %s: database %s names the module %s, which is not declared" % (name, db["name"], db["module"]))
        db["active"] = db["module"] in on
        for spec in db["properties"].values():
            bad = spec["requires"] - known_modules
            if bad:
                raise PackError("pack %s: %s.%s names the module(s) %s" % (name, db["name"], spec["name"], sorted(bad)))
            spec["active"] = spec["requires"] <= on
            values = list(spec.get("values") or [])
            off_values: Dict[str, str] = {}
            for module, extra in (spec.get("module_values") or {}).items():
                if module not in known_modules:
                    raise PackError("pack %s: %s.%s has values for the undeclared module %s" % (name, db["name"], spec["name"], module))
                if module in on:
                    values.extend(extra)
                else:
                    off_values.update({v: module for v in extra})
            if spec["type"] in _CHOICE_TYPES or spec["type"] == "formula":
                spec["active_values"] = values
            spec["off_values"] = off_values
            if spec.get("values_from") == "databases":
                spec["active_values"] = None  # filled below
    active_names = sorted(n for n, d in databases.items() if d["active"])
    for db in databases.values():
        for spec in db["properties"].values():
            if spec.get("values_from") == "databases":
                spec["active_values"] = active_names
                spec["off_values"] = {n: databases[n]["module"] for n, d in databases.items() if not d["active"]}

    resolved = {
        "name": name, "version": pack.get("version"), "modules_declared": declared,
        "modules_on": sorted(modules_on), "levels": pack.get("levels") or {},
        "retired_modules": {str(k): str(v) for k, v in retired.items()}, "modules_retired": named_retired,
        "catch_all": pack.get("catch_all") or {},
        "pages": pages, "databases": databases,
        "linked_at_least": int(linked.get("at_least", 0) or 0),
        "parent_page": dict(pack.get("parent_page") or {}),
        "starting_rows": [dict(r) for r in pack.get("starting_rows") or [] if isinstance(r, dict)],
        "history_page": _history_page_spec(pack),
        "emptied": dict({str(e.get("name")): {"into": e.get("into"), "rule": e.get("rule")} for e in pack.get("emptied") or [] if isinstance(e, dict)},
                        **{str(e.get("name")): {"closed": str(e.get("why") or "")} for e in pack.get("closed") or [] if isinstance(e, dict)}),
        "compiled_truth": _compiled_truth_spec(pack),
        "wiki_mark_since": next((str(p.get("since") or "") for p in pack.get("wiki_properties") or [] if isinstance(p, dict) and p.get("name") == WRITTEN_BY), ""),
        "wiki_fields_since": next((str(p.get("since") or "") for p in pack.get("wiki_properties") or [] if isinstance(p, dict) and p.get("name") == "Author"), ""),
        "wiki_places": _wiki_places(pack),
        "fields": {str(f["name"]): {"databases": [n for n in f.get("databases") or [] if n in active_names], "says": f.get("says") or ""}
                   for f in pack.get("fields") or [] if f.get("module", "core") in on},
    }
    _check_references(resolved)
    return resolved


def _wiki_places(pack: dict) -> dict:
    """Where the pack puts what is written about an entity: {"roots": {entity database: (wiki, the relation its root carries)},
    "main": the main wiki, "private": the wiki of the private teamspace or "", "page": the wiki the pack ties to its wiki page or ""}."""
    wikis = [w for w in pack.get("wikis") or [] if isinstance(w, dict) and w.get("name")]
    private = {str(s.get("name")) for s in pack.get("teamspaces") or [] if isinstance(s, dict) and s.get("kind") == "Private"}
    roots: Dict[str, Tuple[str, str]] = {}
    for wiki in wikis:
        for spec in wiki.get("properties") or []:
            if isinstance(spec, dict) and spec.get("type") == "relation":
                roots.setdefault(str(spec.get("to")), (str(wiki["name"]), str(spec["name"])))
    return {"roots": roots, "main": next((str(w["name"]) for w in wikis if w["name"] == "Main wiki"), ""),
            "private": next((str(w["name"]) for w in wikis if w.get("teamspace") in private), ""),
            "page": next((str(w["name"]) for w in wikis if w.get("page") == "wiki"), "")}


def _compiled_truth_spec(pack: dict) -> Optional[dict]:
    """``hub_template.compiled_truth`` as the guard reads it (packs 3.0.0): its heading, its ``max_bytes`` and the headings that
    open it on a page, the « ① Current state » of a hub not relabelled yet after the pack's own; the evidence line
    that follows the text in the template. None when the pack declares no hub template."""
    hub = pack.get("hub_template") if isinstance(pack.get("hub_template"), dict) else {}
    spec = hub.get("compiled_truth") if isinstance(hub.get("compiled_truth"), dict) else {}
    if not str(spec.get("heading") or "").strip():
        return None
    sections = (pack.get("page_structure") or {}).get("sections") if isinstance(pack.get("page_structure"), dict) else None
    legacy = [str(sec.get("heading")) for sec in sections or [] if isinstance(sec, dict) and sec.get("key") == "current" and sec.get("heading")]
    return {"heading": str(spec["heading"]), "max_bytes": int(spec.get("max_bytes") or 2048),
            "headings": [str(spec["heading"])] + legacy, "evidence_line": str(hub.get("evidence_line") or "")}


def _history_page_spec(pack: dict) -> Optional[dict]:
    """The pack's ``page_structure.history_page`` as ``{"title", "max_lines"}``, or None when it
    declares none. The title holds ``{entity}`` and ``{n}``; ``max_lines`` is a whole number."""
    raw = (pack.get("page_structure") or {}).get("history_page") if isinstance(pack.get("page_structure"), dict) else None
    if not isinstance(raw, dict) or not str(raw.get("title") or "").strip():
        return None
    title = str(raw["title"])
    if "{entity}" not in title or "{n}" not in title or not title.split("{entity}", 1)[0].strip():
        raise PackError("pack %s: page_structure.history_page.title must start with words, then hold {entity} and {n}" % pack.get("name"))
    max_lines = raw.get("max_lines")
    if not isinstance(max_lines, int) or isinstance(max_lines, bool) or max_lines < 1:
        raise PackError("pack %s: page_structure.history_page.max_lines must be a whole number of lines" % pack.get("name"))
    return {"title": title, "max_lines": max_lines}


def _check_references(resolved: dict) -> None:
    name = resolved["name"]
    databases = resolved["databases"]
    for db in databases.values():
        props = db["properties"]
        for rule in db["rules"]:
            referenced: List[str] = []
            for key in ("when", "require_values"):
                referenced.extend((rule.get(key) or {}).keys())
            for key in ("require", "forbid", "when_set"):
                referenced.extend(rule.get(key) or [])
            group = rule.get("group")
            if isinstance(group, list):
                referenced.extend(group)
            elif group not in (None, "linked_entities"):
                raise PackError("pack %s: %s has a rule on the unknown group %r" % (name, db["name"], group))
            for prop in referenced:
                if prop not in props:
                    raise PackError("pack %s: a rule of %s names %s, which it lacks" % (name, db["name"], prop))
        for spec in props.values():
            if spec["type"] in ("select", "multi_select", "status") and not (
                    spec.get("values") or spec.get("module_values") or spec.get("open") or spec.get("values_from")):
                raise PackError("pack %s: %s.%s lists no values and is not marked open" % (name, db["name"], spec["name"]))
    for db in databases.values():
        source = db.get("source") or {}
        for rel in source.get("relations") or []:
            if rel not in db["properties"]:
                raise PackError("pack %s: %s names the source relation %s, which it lacks" % (name, db["name"], rel))
    levels = resolved["levels"]
    access = levels.get("access_property")
    if access:
        sensitive = (levels.get("sensitive") or {}).get("property")
        for db in databases.values():
            if db["kind"] == "record" and (access not in db["properties"] or sensitive not in db["properties"]):
                raise PackError("pack %s: record database %s lacks %s or %s" % (name, db["name"], access, sensitive))
    catch_all = resolved["catch_all"]
    if catch_all:
        db = databases.get(catch_all.get("database"))
        if db is None:
            raise PackError("pack %s: the catch-all names the unknown database %s" % (name, catch_all.get("database")))
        kind = db["properties"].get("Kind")
        if catch_all.get("kind") and (kind is None or catch_all["kind"] not in (kind.get("values") or [])):
            raise PackError("pack %s: the catch-all's kind %s is not a Kind of %s" % (name, catch_all.get("kind"), db["name"]))


def validate_pack(pack: dict, catalog: Optional[Dict[str, dict]] = None) -> List[str]:
    """Problems found resolving the pack with every offered module on, then with none, and its
    icons' (``icon_problems``)."""
    problems = []
    declared = pack.get("modules") or {}
    offered = [m for m, spec in declared.items() if isinstance(spec, dict) and spec.get("offered", True) is not False]
    for modules in (offered, []):
        try:
            resolved = resolve_pack(pack, modules, catalog)
        except PackError as error:
            problems.append(str(error))
            continue
        if modules == offered:
            problems.extend(icon_problems(resolved))
    return problems


# ---------------------------------------------------------------------------------------------
# Icons (every page and database of abrain carries an emoji)

_VARIATION = re.compile("[\ufe0e\ufe0f]")
# Packs 3.0.5: what is hidden takes a native Notion icon, written as the hosted connection takes it,
# ``icons/<name>_<color>`` (https://developers.notion.com/reference/emoji-and-icon, « Icon »: a name and one of ten colours; an
# unknown name is refused). The same icon read back as Notion's object or its public address compares equal.
ICON_COLORS = ("gray", "lightgray", "brown", "yellow", "orange", "green", "blue", "purple", "pink", "red")
NATIVE_ICON = re.compile(r"^icons/([a-z0-9]+(?:-[a-z0-9]+)*)_(%s)$" % "|".join(ICON_COLORS))
# The forms a fetch shows (measured on 18-12-2026): « icons/archive_gray » on the page itself, « /icons/database_gray.svg »
# on a child database's tag; and the public address an external icon names.
_NATIVE_URL = re.compile(r"^(?:https://www\.notion\.so)?/?icons/([a-z0-9]+(?:-[a-z0-9]+)*)_(%s)(?:\.svg)?$" % "|".join(ICON_COLORS))


def native_icon(icon: Any) -> bool:
    """Whether an icon is a native Notion icon in the packs' form, ``icons/<name>_<color>``."""
    return isinstance(icon, str) and bool(NATIVE_ICON.match(icon.strip()))


def icon_key(icon: Any) -> Optional[str]:
    """An icon as two are compared: an emoji with its variation selectors and spacing left out
    (Notion may echo U+FE0F where it was not sent); a native icon as ``icons/<name>_<color>``, its public address
    (Notion's ``/icons/<name>_<color>.svg``) included; None when there is none."""
    if not isinstance(icon, str):
        return None
    key = _VARIATION.sub("", icon).strip()
    url = _NATIVE_URL.match(key)
    if url:
        return "icons/%s_%s" % (url.group(1), url.group(2))
    return key or None


def same_icon(a: Any, b: Any) -> bool:
    return icon_key(a) is not None and icon_key(a) == icon_key(b)


def valid_icon(icon: Any) -> bool:
    """One emoji (``_one_emoji``) or one native Notion icon (``native_icon``)."""
    return _one_emoji(icon) or native_icon(icon)


def _one_emoji(icon: Any) -> bool:
    """One emoji written as one code point (no joiner, no selector, no skin tone): what the packs
    use, so that what Notion echoes compares equal."""
    if not isinstance(icon, str) or len(icon) != 1:
        return False
    code = ord(icon)
    return code >= 0x1F000 or 0x2600 <= code <= 0x27BF or 0x2B00 <= code <= 0x2BFF


def icon_targets(resolved: dict) -> List[dict]:
    """Every icon the resolved pack gives, in order: each active database, the parent page, each
    page of a module on, each row it names. Each ``{"kind": "database" | "parent" | "page" |
    "row", "name", "icon"}`` (a row's ``database`` too)."""
    out: List[dict] = []
    on = {"core"} | set(resolved.get("modules_on") or [])
    for name, db in resolved["databases"].items():
        if db.get("active"):
            out.append({"kind": "database", "name": name, "icon": db.get("icon")})
    parent = resolved.get("parent_page") or {}
    if parent:
        out.append({"kind": "parent", "name": "parent", "icon": parent.get("icon")})
    for name, page in (resolved.get("pages") or {}).items():
        if page.get("module", "core") in on:
            out.append({"kind": "page", "name": name, "icon": page.get("icon")})
    for row in resolved.get("starting_rows") or []:
        db = resolved["databases"].get(row.get("database")) or {}
        if db.get("active"):
            out.append({"kind": "row", "name": row.get("row"), "database": row.get("database"), "icon": row.get("icon")})
    return out


def icon_problems(resolved: dict) -> List[str]:
    """What breaks the icons' rules in a resolved pack (every offered module on): a database, page
    or named row with no icon or not one emoji, and an emoji used twice."""
    problems, seen = [], {}
    for target in icon_targets(resolved):
        label = "%s %s" % (target["kind"], target["name"] if target["kind"] != "row" else "%s/%s" % (target["database"], target["name"]))
        icon = target.get("icon")
        if not valid_icon(icon):
            problems.append("pack %s: the %s has %s, not one emoji or one Notion icon (icons/<name>_<color>)" % (
                resolved["name"], label, "no icon" if icon is None else "the icon %r" % icon))
            continue
        if icon_key(icon) in seen:
            problems.append("pack %s: the %s and the %s share the icon %s" % (resolved["name"], seen[icon_key(icon)], label, icon))
        seen.setdefault(icon_key(icon), label)
    catch = resolved.get("catch_all") or {}
    if catch and not any(r.get("database") == catch.get("database") and r.get("row") == catch.get("row") for r in resolved.get("starting_rows") or []):
        problems.append("pack %s: the catch-all %s is not among the starting rows, so it has no icon" % (resolved["name"], catch.get("row")))
    return problems


def row_icon(resolved: dict, database: str, title: Any = None) -> Optional[str]:
    """The icon a new row of ``database`` takes: the pack's own for a row it names (the catch-all,
    the starting dossiers), else its database's rows' icon (``rows_icon``: a hidden base whose own icon is a native Notion icon,
    3.0.5, keeps the emoji on its rows), else its database's. For the skills and the import."""
    name = " ".join(str(title or "").split())
    for row in resolved.get("starting_rows") or []:
        if row.get("database") == database and name and " ".join(str(row.get("row") or "").split()) == name:
            return row.get("icon")
    db = (resolved.get("databases") or {}).get(database) or {}
    return db.get("rows_icon") or db.get("icon")


def pack_counts(pack: dict, catalog: Optional[Dict[str, dict]] = None) -> Dict[str, int]:
    """Counts with every offered module on. Fields are the properties each database declares or
    receives from the pack's common lists (linked entities included), generated inverses not
    included; relations are the relation properties so counted; closed selects are the select,
    multi-select and status properties with a closed list of values."""
    declared = pack.get("modules") or {}
    offered = [m for m, spec in declared.items() if spec.get("offered", True) is not False]
    resolved = resolve_pack(pack, offered, catalog)
    counts = {"databases": 0, "fields": 0, "relations": 0, "two_way_relations": 0, "inverse_properties": 0,
              "closed_selects": 0, "required_fields": 0, "rules": 0, "views": 0}
    for db in resolved["databases"].values():
        counts["databases"] += 1
        counts["rules"] += len(db["rules"])
        counts["views"] += len(db["views"])
        for spec in db["properties"].values():
            if spec.get("generated"):
                counts["inverse_properties"] += 1
                continue
            counts["fields"] += 1
            if spec["type"] == "relation":
                counts["relations"] += 1
                if spec.get("inverse"):
                    counts["two_way_relations"] += 1
            if spec["type"] in _CHOICE_TYPES and not spec.get("open") and (spec.get("values") or spec.get("module_values") or spec.get("values_from") == "databases"):
                counts["closed_selects"] += 1
            if spec.get("required"):
                counts["required_fields"] += 1
    return counts


# ---------------------------------------------------------------------------------------------
# Shapes: secrets and phones

def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _card_brand(digits: str) -> bool:
    if len(digits) == 15:
        return digits[:2] in ("34", "37")
    if len(digits) == 16:
        if digits[0] == "4":
            return True
        if 51 <= int(digits[:2]) <= 55 or 2221 <= int(digits[:4]) <= 2720:
            return True
        return digits.startswith("6011") or digits.startswith("65") or 644 <= int(digits[:3]) <= 649
    return False


def _iban_ok(candidate: str) -> bool:
    text = candidate.replace(" ", "").upper()
    if not (15 <= len(text) <= 34):
        return False
    rearranged = text[4:] + text[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    return int(digits) % 97 == 1


def _nir_ok(match: "re.Match") -> bool:
    sex, year, month, dept, commune, order, key = match.groups()
    month_value = int(month)
    if not (1 <= month_value <= 12 or 20 <= month_value <= 42 or 50 <= month_value <= 99):
        return False
    dept_digits = {"2A": "19", "2B": "18"}.get(dept.upper(), dept)
    number = int(sex + year + month + dept_digits + commune + order)
    return 97 - (number % 97) == int(key)


_SCRUB = re.compile(
    r"https?://[^\s)\]>\"']*notion\.(?:so|site|com)[^\s)\]>\"']*|(?:collection|user|view)://[0-9A-Fa-f-]+|"
    r"space_permission_group-[0-9A-Fa-f-]+|" + _UUID.pattern
)

# Two lists and one rule: whatever 0.6.0 refused is refused. ``_SECRET_PATTERNS`` and ``_accept`` are its own (4a588dc), run as they were on the text it
# read. No exception is added there, however harmless it looks (a version, a date, an address, a phrase, a vault's bare name): each one let a password
# through that begins, reads like it or follows it. What later versions catch beside, where
# 0.6.0 said nothing (a password told in a sentence, set in bold, named MYSQL_PASSWORD, in a table's cell), is ``_SAID_PATTERNS``, with exceptions of its own.
# In a pattern that names what it looks for, ``at`` is that word and ``value`` the secret; elsewhere the whole match is the secret.
_SECRET_PATTERNS: List[Tuple[str, "re.Pattern", Any]] = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), None),
    ("API token", re.compile(
        r"(?<![A-Za-z0-9])(?:sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{22,}|"
        r"xox[abposr]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{35}|ntn_[A-Za-z0-9]{30,}|"
        r"secret_[A-Za-z0-9]{30,}|glpat-[A-Za-z0-9_\-]{20,}|(?:sk|rk)_live_[A-Za-z0-9]{16,})"), None),
    ("token (JWT)", re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), None),
    ("key or token", re.compile(
        r"(?i)\b(?P<at>api[_ -]?key|secret[_ -]?key|client[_ -]?secret|access[_ -]?key|auth[_ -]?token|access[_ -]?token|bearer|token|secret)"
        r"\s*[:=]\s*[\"']?(?P<value>[A-Za-z0-9_\-./+=]{16,})"), "mixed"),
    ("password", re.compile(r"(?i)\b(?P<at>password|passwd|pwd|passcode|mot de passe|mdp)\s*[:=]\s*(?P<value>\S{6,})"), "password"),
    ("card number", re.compile(r"(?<![\w-])(\d(?:[ -]?\d){14,15})(?![\w-])"), "card"),
    ("account number (IBAN)", re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?)(?![A-Za-z0-9])"), "iban"),
    ("account number", re.compile(
        r"(?i)\b(?P<at>account (?:number|no\.?|#)|num[ée]ro de compte|n[°o] de compte|compte n[°o]|RIB)\b\D{0,15}?(?P<value>[A-Z0-9](?:[ -]?[A-Z0-9]){7,33})"), "digits8"),
    ("social-security number", re.compile(
        r"(?<![\w])([12]) ?(\d{2}) ?(\d{2}) ?(\d{2}|2[ABab]) ?(\d{3}) ?(\d{3}) ?(\d{2})(?![\w])"), "nir"),
    ("social-security number", re.compile(r"(?<![\w-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\w-])"), None),
    ("tax-reference number", re.compile(
        r"(?i)\b(?P<at>num[ée]ro fiscal|n[°o] fiscal|identifiant fiscal|r[ée]f[ée]rence fiscale|tax reference|tax id|taxpayer id|SPI|NIF|TIN)\b"
        r"\D{0,20}?(?P<value>[0-3](?: ?\d){12})(?!\d)"), None),
    # « PIN » alone is a code in capitals only: « the pin: 2024 » is a version pin, then a year.
    ("access code", re.compile(
        r"\b(?P<at>(?i:digicode|code d['’]acc[eè]s|code (?:de la )?porte|access code|door code|code pin|pin code)|PIN)\b"
        r"\s*[:=]?\s*(?P<value>[0-9A-Za-z#*]{4,10})\b"), "code"),
]

_PASSWORD_SYMBOLS = set("!@#$%^&*()-_=+[]{};:<>/?|~`\\")


def _accept(kind: Any, match: "re.Match") -> bool:
    if kind is None:
        return True
    value = match.group("value") if "value" in match.re.groupindex else match.group(0)
    if kind == "mixed":
        return bool(re.search(r"[A-Za-z]", value) and re.search(r"\d", value))
    if kind == "password":
        value = value.rstrip(".,;:'\")")
        if len(value) < 6 or set(value) <= set("*x•.") or value.startswith("<") or value.startswith("["):
            return False
        has_digit = any(c.isdigit() for c in value)
        has_symbol = any(c in _PASSWORD_SYMBOLS for c in value)
        has_case = any(c.isupper() for c in value) and any(c.islower() for c in value)
        return has_digit or has_symbol or has_case
    if kind == "card":
        digits = re.sub(r"\D", "", value)
        return _card_brand(digits) and _luhn(digits)
    if kind == "iban":
        return _iban_ok(value)
    if kind == "digits8":
        return len(re.sub(r"\D", "", value)) >= 8
    if kind == "nir":
        return _nir_ok(match)
    if kind == "code":
        return sum(c.isdigit() for c in value) >= 3
    return True


_HARMLESS = frozenset((
    "1Password", "Bitwarden", "Coffre", "Dashlane", "KeePass", "KeePassXC", "Keychain", "LastPass", "NordPass", "ProtonPass", "Trousseau", "Vaultwarden",  # a vault, bare
    "self-service", "Self-service", "libre-service", "Libre-service", "SSO/Okta",  # how it is had
    "Required", "Optional", "Unchanged", "Unknown", "Obligatoire", "Facultatif", "Inchangé", "Inconnu",  # what a form or a table says of it
    "Stored", "Contact", "Demander"))  # the first word of a sentence: « Stored in the safe », « Contact IT », « Demander à l'accueil »


# What a secret is written beside. Its name may be joined to others (MYSQL_PASSWORD, MDP_SMTP, dbPassword) and said of something (« du wifi », « for
# the staging site »), then set apart by a sign, a table's cell or a verb. The value is judged by ``_accept_said``. A word that describes the secret
# (« password policy: », TOKEN_LIMIT=) opens none.
_CHANGES = r"(?:(?:chang|rotat|expir|updat|renew|reset|sent|shar|modifi|renouvel|r[ée]initialis|envoy|partag)[^\W_]*(?![^\W_]))"
_DESCRIBES = (r"(?:%s|(?:policy|manager|length|rules?|hint|field|form|page|screen|counts?|budget|limits?|usage|price|cost|sale|ticket|issue|bug|version|release|hash|"
              r"algorithm|url|file|ttl|min|max|minimum|maximum|type|format|date|name|header|strength|generator|holder|owner|id|lost|forgotten|politique|longueur|r[èe]gles?|champ|"
              r"formulaire|[ée]cran|gestionnaire|oubli[^\W_]*|perdu|prix|co[ûu]t)(?![^\W_]))" % _CHANGES)
_JOINED = r"(?:(?<![^\W_])|(?-i:(?<=[a-z])(?=[A-Z])))"
_TAIL = r"(?:_(?!%s)[A-Za-z0-9]+){0,4}" % _DESCRIBES
_PASSWORD = (r"(?:(?:passwords?|passwd|passphrase|passcode|pwd|pw|(?<=_)pass|mots?[ _]de[ _]passe|mdp|phrase secr[èe]te|psk|pre-?shared key|cl[ée] pr[ée]-?partag[ée]e|"
             r"cl[ée] (?:du |de la )?(?:wi-?fi|wpa\d?|r[ée]seau|box)|(?:wi-?fi|wpa\d?|network) key)%s)" % _TAIL)
_KEY = (r"(?:(?:(?:secret[_ -]?)?access[_ -]?key|api[_ -]?key|secret[_ -]?key|client[_ -]?secret|(?:auth|access|refresh)[_ -]?token|cl[ée][ _](?:d['’]\s?)?api|"
        r"cl[ée] secr[èe]te|bearer|token|jeton|secret)%s)" % _TAIL)
_CODE = (r"(?:digicode|code (?:d['’]|de l['’]|de la |de |du )?(?:acc[eè]s|porte|alarme|portail|portillon|coffre|bo[îi]te [àa] cl[ée]s|b[âa]timent|immeuble|parking|garage)|"
         r"(?:access|door|gate|alarm|entry|safe|lockbox|garage) code|code pin|pin code|(?-i:PIN))")
_OF = r"[*_`]*(?:\s+(?!%s)[^\s:=|.,;!?]{1,30}(?:\s+(?!%s)[^\s:=|.,;!?]{1,30}){0,6}?|\s*\([^()\n]{1,40}\))" % (_DESCRIBES, _CHANGES)
# Each run of blanks is read whole, up to what is not one ((?!\s)): two runs side by side that share it out take minutes on a long one.
_SIGN = (r"[\"'*_`»”]*\s*(?::=|[:=])[^\S\n]*(?![^\S\n])[*_`]*(?:\s*\n[^\S\n]*(?!\s|[A-Za-z_][\w.\-]*[ \t]*[:=][ \t]*[^\s=]))?"  # an empty one, then the next line's name, gives nothing
         r"[^\S\n]*(?!\s)[\"'*_`«“(]*[^\S\n]*")
_CELL = r"[*_`]*\s*(?:\||</t[dh]>\s*<t[dh]>)\s*[*_`]*"
_VERB = (r"(?:[\"'*_`»”]*\s+(?:(?:(?:is|was|has been|est|a [ée]t[ée])\s+)?(?:changed|set|reset|chang[ée]e?|remplac[ée]e?)\s+(?:to|en|par)|"
         r"(?:is|are|was|est|sont|[ée]tait|devient|becomes)(?:\s+(?:now|still|maintenant|d[ée]sormais|toujours))?)|,?\s+c['’]est)(?:\s*:)?\s+(?!\s)[\"'*_`«“]*\s*")
_LOGIN = (r"(?:login|logins|identifiants?|credentials)[*_`]*\s*(?!\s):?[*_`]*\s*(?!\s)(?:(?:is|are|est|sont)\s+)?(?!%s|(?:button|link|flow|bouton|lien)\b)[\w.@+\-]{2,60}" % _DESCRIBES)

# A Notion id left out of the text (``_SCRUB``) has the shape of many API keys: right after a key's name and its sign, it is one.
_KEYED = re.compile(r"(?i)%s%s(?:%s?(?:%s|%s|%s)|\s+)[\w\-.]{0,20}$" % (_JOINED, _KEY, _OF, _SIGN, _CELL, _VERB))

# What 0.6.0 did not refuse. ``at`` and ``value`` as above.
_SAID_PATTERNS: List[Tuple[str, "re.Pattern", Any]] = [
    ("API token", re.compile(
        r"(?<![A-Za-z0-9])(?:ASIA[0-9A-Z]{16}|(?:sk|rk)_test_[A-Za-z0-9]{16,}|(?:npm|hf)_[A-Za-z0-9]{30,}|whsec_[A-Za-z0-9+/=]{24,}|shpat_[A-Fa-f0-9]{32}|"
        r"SG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,})"), None),
    ("password in an address", re.compile(
        r"(?i)\b(?P<at>[a-z][a-z0-9+.\-]{1,20})://(?P<who>[^\s/:@<>|\"']*):(?P<value>[^\s/@<>|\"']{3,})@(?P<host>[\w.\-\[]+)"), "address"),
    ("key or token", re.compile(
        r"(?i)%s(?P<at>%s)%s?(?:%s|%s|%s)(?P<value>[A-Za-z0-9_\-./+=:]{16,})" % (_JOINED, _KEY, _OF, _SIGN, _CELL, _VERB)), "mixed"),
    ("key or token", re.compile(r"(?i)%s(?P<at>%s)\s+(?P<value>[A-Za-z0-9_\-./+=]{16,})" % (_JOINED, _KEY)), "mixed"),
    ("password", re.compile(r"(?i)%s(?P<at>%s)%s(?P<value>(?![|<])\S{6,})" % (_JOINED, _PASSWORD, _SIGN)), "password"),
    ("password", re.compile(r"(?i)%s(?P<at>%s)(?:%s|%s%s|%s?%s)(?P<value>[^\s|<]{6,})" % (_JOINED, _PASSWORD, _CELL, _OF, _SIGN, _OF, _VERB)), "said"),
    ("password", re.compile(r"(?i)%s(?P<at>%s|pass\s*[:=])\s+(?P<value>[^\s|<]{6,})" % (_JOINED, _PASSWORD)), "beside"),
    ("password", re.compile(r"(?i)\b(?P<at>%s)\s*[/,;|:]\s*(?!//)(?P<value>[^\s|<]{6,})" % _LOGIN), "paired"),
    ("password", re.compile(r"(?i)\b(?P<at>acc[èe]s|access|account|compte)\b[^\n|]{0,60}?[\w.+\-]{1,64}@[\w\-]+(?:\.[\w\-]+)*\.[a-z]{2,}\s*/\s*(?P<value>[^\s|<]{6,})"), "marked"),
    ("access code", re.compile(r"(?i)\b(?P<at>%s)\b(?:\s*|%s?(?:%s|%s|%s))(?P<value>\d{3} \d{3}|(?=(?:[A-Za-z#*]*\d){3})[0-9A-Za-z#*]{4,10})(?!\w|[-/.]\d)" % (_CODE, _OF, _SIGN, _CELL, _VERB)), None),
]

# A value that holds no secret, where 0.6.0 said nothing: it points to where one is kept (a vault, a variable, a file, an address, a person), or gives a
# date, a version, a length or a method. Each holds for a value it covers whole: a password may begin like any of them.
_KEPT_IN = re.compile(r"(?i)(?:(?:[\w.\-]+/)*(?:1password|bitwarden|vaultwarden|lastpass|keepass(?:xc)?|dashlane|nordpass|protonpass|keychain|trousseau|coffre|vault|secrets?)"
                      r"(?:/[\w.\-]+)+/?|(?:1password|bitwarden|vaultwarden|lastpass|keepass(?:xc)?|dashlane|nordpass|protonpass)(?:[-_.:/][^\W_]+)*)$")
_POINTS = re.compile(
    r"(?:<|\[|\{\{[\w.\-]+\}?\}?$|\$\{\{?[^{}!#$]+\}?\}?$|\$_?[A-Z][A-Z0-9_]*(?:\[%(name)s\]?)?$|%%[A-Z][A-Z0-9_]+%%$|"  # a placeholder, a variable
    r"(?:process|os|import)\.[\w.]+(?:[\[(]%(name)s[\])]?)?!?$|(?:ENV|env)[\[(.]%(name)s[\])]?$|secrets?\.[A-Z0-9_]+$|vault:[\w./#\-]+$|"
    r"[A-Z0-9_]*(?:PASS|PWD|MDP|SECRET|KEY|TOKEN|AUTH|CRED)[A-Z0-9]*(?:_[A-Z0-9]+)*$|[A-Z]+(?:_[A-Z]+)+$|"  # the name of a variable
    r"[A-Za-z][A-Za-z0-9+.\-]*://[\w.\-]|//[\w\-]+\.[a-z]|(?:~|\.{1,2})?(?:/[\w.\-]+){2,}/?$|(?:\.{1,2}/)?[\w.\-]+(?:/[\w.\-]+)+\.[a-z]{1,5}(?::[\d\-]+)?$|[@#][^\W\d]+$)"  # an address, a file, whom to ask
    % {"name": r"(?:['\"]?[\w.\-]+['\"]?)?"})
_MAIL = re.compile(r"[\w.+\-]{2,}@[\w\-]+(?:\.[\w\-]+)*\.[A-Za-z]{2,}$")
_CALL = re.compile(r"[A-Za-z_][A-Za-z_.]*\((?:['\"][\w.\-/ ]*['\"]?|[A-Za-z_][\w.]*(?:\[['\"\w.\-]*\]?)?)?(?:,.*)?$")
_WHOLE = re.compile(
    r"(?i)(?:v?\d{1,4}(?:\.\d{1,4})+(?:-(?:alpha|beta|rc|dev)[\w.]*)?|"  # a version, a date with or without its hour
    r"(?:(?:19|20)\d\d[-/.](?:0?[1-9]|1[0-2])(?:[-/.]\d{1,2})?|\d{1,2}[-/.]\d{1,2}[-/.](?:19|20)?\d\d|\d{1,2}[-/.](?:19|20)\d\d)(?:T\d\d:\d\d[\d:.]*Z?)?)$")
_MEASURE_OR_METHOD = re.compile(
    r"(?i)(?:\d+[-+]?(?:char(?:acter)?s?|car(?:act[èe]res?)?|digits?|chiffres?|days?|jours?|weeks?|semaines?|months?|mois|years?|ans?|hours?|heures?|h|min(?:ute)?s?|"
    r"sec(?:ond)?s?|secondes?|bits?|octets?|bytes?)|sha[-_]?(?:1|2|3|224|256|384|512)|aes[-_]?(?:128|192|256)|rsa[-_]?\d{4}|md[45]|wpa[23]?|oauth[12]?|base(?:32|58|64|85)|"
    r"utf[-_]?(?:8|16|32)|tls[-_]?1?|argon2|pbkdf2|fido2?|iso[-_]?\d{4,5}|windows[-_]?(?:7|8|10|11|20\d\d)|(?:office|microsoft)[-_]?(?:365|20\d\d))(?P<rest>[-_/+]\D+)?$")
_POINTING = set("see voir ask in to be not by with from same as dans chez par avec non pas demander".split())  # an article alone (« La-Rose-2024 ») points nowhere
_WORDS_ONLY = re.compile(r"(?:[^\W\d_]?[^\W\d_A-Z]*|[^\W\d_a-z]+)")  # one word: lower case, capitalised, or all capitals
_ENDS = re.compile(r"(?:\s*[\"'*_`»”)\]])*\s*(?:$|[|.,;\n(<–—])")
_STANDS_ALONE = re.compile(r"(?:\s*[\"'*_`»”)\]])*(?:$|\s*[|.,;:!?\n(<–—]|\s+(?:and|or|for|on|since|until|but|at|in|to|now|with|et|ou|pour|sur|depuis|mais|à|dans|avec|jusqu)\b)")


def _worded(value: str) -> List[str]:
    """The parts of a value made of words and short numbers alone (« see-the-1password-vault-entry »); [] when one part is neither, as in a key."""
    parts = [p for p in re.split(r"[-_/.:+&'’]", value) if p]
    return parts if all(re.fullmatch(r"[A-Za-z]{0,2}\d{1,4}", p) or _WORDS_ONLY.fullmatch(p) or p.lower() == "1password" for p in parts) else []


def _mixed(value: str) -> bool:
    """Whether a value has digits, symbols, small letters and capitals, as a strong password does."""
    return all(any(test(c) for c in value) for test in (str.isdigit, str.isupper, str.islower, lambda c: not c.isalnum()))


def _elsewhere(value: str) -> bool:
    """Whether a value says where a secret is, when it changed or what it must be, and is none itself. A strong mixture is no address, call nor phrase, and
    what follows a length or a method is words, with no digit. Past a thousand characters, it says nothing of the kind."""
    if len(value) > 1000:
        return False
    if value in _HARMLESS or _KEPT_IN.match(value) or _POINTS.match(value) or _WHOLE.match(value) or (_MAIL.match(value) or _CALL.match(value)) and not _mixed(value):
        return True
    said = _MEASURE_OR_METHOD.match(value)
    if said and (not said.group("rest") or _worded(said.group("rest"))):
        return True
    parts, own = _worded(value), re.sub(r"(?i)1password", "", value)
    return len(parts) > 1 and ((any(p.lower() in _POINTING for p in parts) and not _mixed(own)) or (len(parts) <= 3 and not any(c.isdigit() for c in own)))


def _accept_said(kind: Any, match: "re.Match") -> bool:
    """Whether one of ``_SAID_PATTERNS`` found a secret."""
    if kind is None:
        return True
    value = match.group("value")
    if kind == "mixed":  # a key is made by a machine: words and short numbers are a name
        return bool(re.search(r"[A-Za-z]", value) and re.search(r"\d", value)) and not _elsewhere(value) and not _worded(value)
    if kind == "address":
        named = value.strip("*x•.").lower().replace("-", "").replace("_", "")
        local = match.group("host").lower().startswith(("localhost", "127.")) and value == match.group("who")
        return bool(named) and not local and not _elsewhere(value) and named not in ("password", "passwd", "pass", "pwd", "secret", "token", "mdp", "motdepasse", "yourpassword")
    if kind == "password":  # what a table's row or the page's markup puts after it is no part of it
        value = re.split(r"</|<br|<[a-z\-]+ ", value, maxsplit=1)[0]
        line = match.string[match.string.rfind("\n", 0, match.start()) + 1:match.start()]
        value = value.split("|", 1)[0] if line.lstrip().startswith("|") else value
    if kind in ("password", "said", "beside", "paired", "marked"):
        after = match.string[match.start("value") + len(value.rstrip(".,;:'\"»”)`*_?")):]
        long = len(re.sub(r"(?:\*\*|__)$", "", value.strip("'\"«»“”()`").rstrip(".,;:'\"»”)`"))) >= 6  # its own last sign counts (« Au759? »)
        value = value.strip("'\"«»“”()`*_").rstrip(".,;:'\"»”)`*_?")
        if not long or set(value) <= set("*x•.") or value.startswith("[") or _elsewhere(value):
            return False
        has_digit = any(c.isdigit() for c in value)
        has_symbol = any(c in _PASSWORD_SYMBOLS for c in value)
        has_case = any(c.isupper() for c in value) and any(c.islower() for c in value)
        if kind == "password" and value[1:].islower() and value.isalpha():  # « Password: Croissant », not « Password: Stored in the safe »
            return value[0].isupper() and bool(_ENDS.match(after))
        if kind == "password":
            return has_digit or has_symbol or has_case
        # With no sign before it, a password is told from a word by its digits, and in a sentence from the name of a thing (« SHA-3 hashed ») by what
        # follows it.
        marked = any(c in "!@#$%^&*?" for c in value)
        if kind != "said":
            return has_digit and has_case and (marked or (kind == "paired" and not _worded(value)) or (kind == "beside" and not value.isalnum() and len(value) >= 10))
        return has_digit and (value.isdigit() or any(c.isalpha() for c in value)) and (marked or bool(_STANDS_ALONE.match(after)))
    return True


_MASK = "••••"
_WORD_BEFORE = re.compile(r"(?<![\w•])([^\W\d_]{1,30}[\s:=(«\"']+)$")


def _secret_matches(text: str) -> List[Tuple[str, "re.Match", int, int, bool]]:
    """(label, match, the secret's start and end, accepted) of every shape in text. The end is carried to the next space, so
    that nothing of a secret longer than its shape is left out."""
    found = []
    for patterns, accept in ((_SECRET_PATTERNS, _accept), (_SAID_PATTERNS, _accept_said)):
        for label, pattern, kind in patterns:
            for match in pattern.finditer(text):
                start, end = match.span("value") if "value" in pattern.groupindex else match.span()
                rest = re.compile(r"\S*").match(text, end)
                found.append((label, match, start, len(text) if label == "private key" else rest.end() if rest else end, accept(kind, match)))
    return found


def _masked(text: str, matches: Iterable[Tuple[str, "re.Match", int, int, bool]]) -> str:
    """text with what each shape holds masked, a shape the checks let through included."""
    out, at = "", 0
    for start, end in sorted((m[2], m[3]) for m in matches):
        if start >= at:
            out += text[at:start] + _MASK
        at = max(at, end)
    return out + text[at:]


def find_secrets(text: str) -> List[Tuple[str, str]]:
    """[(the kind of secret or identifier shape, where it is)] in text, each kind once, Notion ids and Notion URLs left out.
    Where: the shape's own word, or the word before it, then the value masked (« door code •••• »); "" when no word tells."""
    if not text:
        return []
    found: Dict[str, str] = {}
    # The text as 0.6.0 read it, then with the ids that stand where a key does: most often they are one.
    for clean in dict.fromkeys((_SCRUB.sub(" ", text), _SCRUB.sub(lambda m: m.group(0) if _KEYED.search(text[max(0, m.start() - 120):m.start()]) else " ", text))):
        matches = _secret_matches(clean)
        for label, match, start, _end, accepted in matches:
            if not accepted or label in found:
                continue
            if "at" in match.re.groupindex:
                between = clean[match.end("at"):start]
                before = match.group("at") + (between if re.fullmatch(r"\s*[:=]?\s*", between) else " ")
            else:
                word = _WORD_BEFORE.search(_masked(clean[:start], [m for m in matches if m[3] <= start]))
                before = word.group(1) if word and not any(m[2] < start < m[3] for m in matches) else ""
            found[label] = "« %s%s »" % (" ".join(before.split()) + (" " if before[-1:].isspace() else ""), _MASK) if before else ""
    return list(found.items())


def find_secret_shapes(text: str) -> List[str]:
    """The kinds of secret or identifier shapes found in text, Notion ids and
    Notion URLs left out."""
    return [label for label, _where in find_secrets(text)]


_PHONE_PATTERNS = [
    re.compile(r"(?<![\w+])(?:\+|00)[1-9](?:[ .\-]?\(?\d\)?){7,14}(?![\w])"),
    re.compile(r"(?<![\w])0[1-9]([ .\-]?)\d{2}(?:\1\d{2}){3}(?![\w])"),
    re.compile(r"(?<![\w])\(?\d{3}\)?[ .\-]\d{3}[ .\-]\d{4}(?![\w])"),
    re.compile(r"(?<![\w])\d{8,15}@(?:s\.whatsapp\.net|c\.us|g\.us|lid)\b"),
    # France's code with no plus sign, in the usual groups only ("33 6 11 22 33 44", dots or
    # hyphens, "(0)" allowed): the separator is required, so a contiguous
    # 33 and nine digits (a run, message or session id as often as a phone) stays out.
    re.compile(r"(?<![\w.+\-/@:=#~%$€£])33[ .\-]?\(?0?\)?[1-9]([ .\-])\d{2}(?:\1\d{2}){3}(?![\w\-/@]|[.,]\d)"),
]


def find_phone_shapes(text: str) -> List[str]:
    """Phone-shaped strings in text (international, French, North American, messaging ids),
    Notion ids and Notion URLs left out."""
    if not text:
        return []
    clean = _SCRUB.sub(" ", text)
    found: List[str] = []
    for pattern in _PHONE_PATTERNS:
        for match in pattern.finditer(clean):
            if match.group(0) not in found:
                found.append(match.group(0))
    return found


# ---------------------------------------------------------------------------------------------
# Levels

def _is_group_reference(value: str) -> bool:
    """A group as Notion's MCP writes it (``space_permission_group-<uuid>``) or reads it back
    (``space_permission_group://<uuid>``: the query tool's filter form, read on 02-12-2026; how a
    fetch or the rows mode give a group in Access is UNVERIFIED). A value that names a group
    anywhere counts, so that a group inside markup still makes the row shared."""
    return "space_permission_group" in value.strip().lower()


def level_of(access: Any, binding: dict) -> Optional[str]:
    """The level an Access value gives: the company group -> internal; a group or
    several entries -> shared; one person -> private; empty -> None. Every id a value names
    counts (``_refs``): a value read in a form not yet seen is never taken for one person."""
    values = [str(v) for v in _as_list(access)]
    if not values:
        return None
    company = normalize_id(binding.get("company_group_id") or "")
    groups = {normalize_id(g) for g in binding.get("group_ids") or []} | ({company} if company else set())
    ids = _refs(values)
    if company and company in ids:
        return "internal"
    if len(set(ids)) > 1 or any(_is_group_reference(v) for v in values) or any(i in groups for i in ids):
        return "shared"
    return "private"


def _rank(level: Optional[str], levels: dict) -> int:
    order = list(levels.get("order") or ["private", "shared", "internal", "public"])
    return order.index(level) if level in order else -1


def _who(value: str, binding: dict) -> str:
    ident = normalize_id(value) or value
    company = normalize_id(binding.get("company_group_id") or "")
    if company and ident == company:
        return "the company group (%s)" % value
    if _is_group_reference(value) or ident in {normalize_id(g) for g in binding.get("group_ids") or []}:
        return "the group %s" % value
    return "the person %s" % value


# ---------------------------------------------------------------------------------------------
# Binding lookups

def _view_ids(entry: Any) -> Set[str]:
    """The view ids a binding's database entry records (``view_ids``), as 32 hex digits."""
    if not isinstance(entry, dict):
        return set()
    views = entry.get("view_ids") or []
    if isinstance(views, str):
        views = [views]
    return {i for i in (normalize_id(str(v)) for v in views if v) if i}


def _binding_ids(binding: dict) -> Dict[str, str]:
    """Every database, data source, view and page id recorded for a connection, with a label."""
    recorded: Dict[str, str] = {}
    for name, entry in (binding.get("databases") or {}).items():
        entry = entry if isinstance(entry, dict) else {"database_id": entry}
        for key in ("database_id", "data_source_id"):
            ident = normalize_id(entry.get(key) or "")
            if ident:
                recorded[ident] = "the %s database" % name
        for ident in _view_ids(entry):
            recorded.setdefault(ident, "a view of the %s database" % name)
    for name, entry in (binding.get("pages") or {}).items():
        entry = entry if isinstance(entry, dict) else {"page_id": entry}
        for key in ("page_id", "database_id", "data_source_id"):
            ident = normalize_id(entry.get(key) or "")
            if ident:
                recorded[ident] = "the %s page" % name
    for name, entry in wiki_entries(binding).items():
        for key in ("page_id", "database_id", "data_source_id"):
            ident = normalize_id(str(entry.get(key) or ""))
            if ident:
                recorded.setdefault(ident, "the wiki %s" % name)
    for value in binding.get("page_ids") or []:
        ident = normalize_id(value)
        if ident:
            recorded.setdefault(ident, "a page")
    ident = normalize_id(binding.get("workspace_id") or "")
    if ident:
        recorded[ident] = "the workspace"
    return recorded


def wiki_entries(binding: dict) -> Dict[str, dict]:
    """The wikis /abrain:connect recorded in the binding: name -> {"page_id", "data_source_id", "title", "title_property"}."""
    return {str(n): e for n, e in (binding.get("wikis") or {}).items() if isinstance(e, dict)}


def recorded_wiki(binding: dict, ident: Any) -> Optional[str]:
    """The name of the recorded wiki whose page or data source ``ident`` is, else None."""
    ident = normalize_id(str(ident or ""))
    if not ident:
        return None
    for name, entry in wiki_entries(binding).items():
        if ident in {normalize_id(str(entry.get(k) or "")) for k in ("page_id", "database_id", "data_source_id")}:
            return name
    return None


def _target_in_binding(binding: dict, ident: str) -> Tuple[Optional[str], Optional[str]]:
    """(name, 'database', 'page' or 'wiki') for a database, data source, page or wiki id of the binding."""
    for name, entry in (binding.get("databases") or {}).items():
        entry = entry if isinstance(entry, dict) else {"database_id": entry}
        if ident in {normalize_id(entry.get(k) or "") for k in ("database_id", "data_source_id")}:
            return name, "database"
    for name, entry in (binding.get("pages") or {}).items():
        entry = entry if isinstance(entry, dict) else {"page_id": entry}
        if ident in {normalize_id(entry.get(k) or "") for k in ("page_id", "database_id", "data_source_id")}:
            return name, "page"
    wiki = recorded_wiki(binding, ident)
    if wiki:
        return wiki, "wiki"
    return None, None


def _view_in_binding(binding: dict, ident: Optional[str]) -> Optional[str]:
    """The pack database whose views the binding lists ``ident`` among, or None. Kept apart from
    ``_target_in_binding``, which judges a write's parent: a view is never a parent."""
    if not ident:
        return None
    for name, entry in (binding.get("databases") or {}).items():
        if ident in _view_ids(entry):
            return name
    return None


def _other_workspace_findings(tool_input: Any, bindings: Dict[str, dict], here: Optional[str]) -> List[Finding]:
    """Ids recorded for another connection, wherever they sit in the input: a bare id, or inside
    an address (``https://app.notion.com/p/<32 hex>``, ``collection://<uuid>``, ``view://<uuid>``,
    a pasted ``www.notion.so`` link). Addresses carry no workspace name (see the module's
    docstring), so the binding's ids are the only way to tell the workspaces apart."""
    findings = []
    ids = _ids_in(tool_input)
    for connection, binding in bindings.items():
        if connection == here:
            continue
        recorded = _binding_ids(binding)
        for ident in sorted(ids & set(recorded)):
            if here is None:
                reason = "%s belongs to the workspace of %s: write through that connection, so that the guard applies" % (recorded[ident], connection)
            else:
                reason = "%s of the %s workspace appears in a write through %s: no Notion link or address of one workspace in the other; write it through %s" % (
                    recorded[ident], connection, here, connection)
            findings.append(Finding(DENY, "other-workspace-id", reason))
    return findings


# ---------------------------------------------------------------------------------------------
# The checks on one row

def _cond(condition: dict, merged: dict) -> Optional[bool]:
    """True, False, or None when a property it reads is unknown or empty."""
    for prop, expected in (condition or {}).items():
        if prop not in merged:
            return None
        values = [str(v) for v in _as_list(merged[prop])]
        if not values:
            return None
        if isinstance(expected, dict) and "not" in expected:
            if any(v in expected["not"] for v in values):
                return False
        elif not any(v in expected for v in values):
            return False
    return True


def _text_values(props: Dict[str, Any], db: Optional[dict]) -> List[str]:
    """Text a person reads: title and text properties, and unknown properties' strings;
    contact properties, relations, people and files left out."""
    texts = []
    for name, value in props.items():
        spec = (db or {}).get("properties", {}).get(name) if db else None
        if spec is not None:
            if spec.get("contact") or spec["type"] in _CONTACT_TYPES or spec["type"] in ("relation", "people", "files"):
                continue
            if spec["type"] not in _TEXT_TYPES and spec["type"] not in _CHOICE_TYPES:
                continue
        texts.extend(str(v) for v in _as_list(value) if isinstance(v, (str, int, float)))
    return texts


def _secret_findings(props: Dict[str, Any], content: str, db: Optional[dict]) -> List[Finding]:
    texts = [("text", content)] if content else []
    for name, value in props.items():
        spec = (db or {}).get("properties", {}).get(name) if db else None
        if spec is not None and spec["type"] in ("relation", "people", "files"):
            continue
        texts.extend((name, str(v)) for v in _as_list(value) if isinstance(v, (str, int, float)))
    kinds: List[str] = []
    places: List[str] = []
    for field, text in texts:
        for label, where in find_secrets(text):
            if label not in kinds:
                kinds.append(label)
            place = "%s, near %s" % (field, where) if where else field
            if place not in places:
                places.append(place)
    if kinds:
        return [Finding(DENY, "secret-shape", "a %s shape is in the write: %s. Secrets and identifiers that open an account are never written in "
                        "Notion: remove it and send the write again; the page may say where it is kept, as in « the password is in 1Password » or « Password: see 1Password, entry Shop »" % (" and a ".join(kinds), "; ".join(places)))]
    return []


def _row_findings(*, op: str, db: dict, pack: dict, binding: dict, write: Dict[str, Any], content: str,
                  state: Optional[dict], complete: bool, context: dict, skip_required: bool = False,
                  page_label: str = "this row") -> List[Finding]:
    findings: List[Finding] = []
    props = db["properties"]
    name = db["name"]
    waived: Set[str] = set()

    merged: Dict[str, Any] = {}
    if op == "create":
        merged = {p: None for p in props}
        merged.update(write)
        complete = True
    else:
        merged = dict(state or {})
        merged.update(write)
        if complete:
            for p in props:
                merged.setdefault(p, None)

    # Properties the database does not declare.
    for prop in write:
        if prop not in props:
            findings.append(Finding(DENY, "undeclared-property", "%s declares no property %r: write only the properties its pack declares (a misspelt name, or one of another database or workspace)" % (
                name, prop)))

    # An open row never points to the confidential register: the link lives on the register's side.
    if db.get("zone") != "confidential" and context.get("run") != "import":
        for prop, value in write.items():
            spec = props.get(prop)
            target = (pack["databases"].get(str((spec or {}).get("to") or "")) or {}) if spec and spec["type"] == "relation" else {}
            if target.get("zone") == "confidential":  # empty included: a session never removes a citation the import restored
                findings.append(Finding(DENY, "register-link", REGISTER_LINK_REASON % (name, prop, target["name"], prop)))

    # Properties and values of a module that is off.
    for prop, value in write.items():
        spec = props.get(prop)
        if spec is None:
            continue
        if not spec["active"]:
            off = sorted(spec["requires"] - ({"core"} | set(pack["modules_on"])))
            findings.append(Finding(DENY, "module-off", module_off_reason("%s.%s" % (name, prop), off[0] if off else None)))
            continue
        for item in _as_list(value):
            if str(item) in spec.get("off_values", {}):
                findings.append(Finding(DENY, "module-off", module_off_reason("%s.%s = %s" % (name, prop, item), spec["off_values"][str(item)])))

    # Closed selects, limits, numbers, single lines.
    for prop, value in write.items():
        spec = props.get(prop)
        if spec is None or not spec["active"] or spec.get("auto"):
            continue
        items = _as_list(value)
        allowed = spec.get("active_values")
        if spec["type"] in _CHOICE_TYPES and allowed is not None and not spec.get("open"):
            if spec["type"] in ("select", "status") and len(items) > 1:
                findings.append(Finding(DENY, "closed-select", "%s.%s takes one value, not %d: send one of %s" % (
                    name, prop, len(items), ", ".join(allowed))))
            for item in items:
                if str(item) not in allowed and str(item) not in spec.get("off_values", {}):
                    findings.append(Finding(DENY, "closed-select", "%s.%s does not take %r: send one of its values, %s" % (
                        name, prop, item, ", ".join(allowed))))
        if spec["type"] == "relation" and spec.get("limit") and len(items) > int(spec["limit"]):
            findings.append(Finding(DENY, "required", "%s.%s holds %d pages; it is limited to %s: keep the most specific" % (name, prop, len(items), spec["limit"])))
        if spec["type"] == "number" and items:
            rule = spec.get("number") or {}
            try:
                number = Decimal(str(items[0]))
            except (InvalidOperation, ValueError):
                findings.append(Finding(DENY, "pack-rule", "%s.%s takes a number, not %r: send the number alone" % (name, prop, items[0])))
                continue
            if "min" in rule and number < Decimal(str(rule["min"])) or "max" in rule and number > Decimal(str(rule["max"])):
                check = "confidence-grid" if "step" in rule else "pack-rule"
                findings.append(Finding(DENY, check, "%s.%s = %s is outside %s to %s: send a value from %s to %s" % (
                    name, prop, number, rule.get("min"), rule.get("max"), rule.get("min"), rule.get("max"))))
            elif "step" in rule and number % Decimal(str(rule["step"])) != 0:
                findings.append(Finding(DENY, "confidence-grid", "%s.%s = %s is off the %s grid: send the nearest multiple of %s" % (
                    name, prop, number, rule["step"], rule["step"])))
        if spec.get("single_line") and items and "\n" in str(items[0]).strip():
            findings.append(Finding(DENY, "pack-rule", "%s.%s is one line: keep it on one line and put the detail in the page's text" % (name, prop)))
        if spec["type"] == "people":
            # Notion takes one form only; the guard names it before Notion refuses.
            wrong = [str(item) for item in items if not _PERSON_FORM.match(str(item).strip())]
            if wrong:
                findings.append(Finding(DENY, "person-form", "%s.%s does not take %r: write %s" % (
                    name, prop, wrong[0], person_form_reason(binding))))

    # Required fields.
    if not skip_required:
        for prop, spec in props.items():
            if not spec.get("required") or not spec["active"] or spec.get("auto") or spec["type"] == "checkbox":
                continue
            if spec.get("carried") and context.get("run") != "import":
                continue  # packs 3.0.0: a carried property is kept for what the import sends; a session's row is not held to it
            if prop in waived and not (op == "update" and prop in write):
                continue
            if op == "create" and _is_empty(merged.get(prop)):
                form = " (%s)" % person_form_reason(binding) if spec["type"] == "people" else ""
                if spec["type"] in ("select", "multi_select") and spec.get("values"):
                    form = ": one of %s" % ", ".join("« %s »" % v for v in spec["values"])
                findings.append(Finding(DENY, "required", "%s needs %s%s" % (name, prop, form)))
            elif op == "update" and prop in write and _is_empty(write[prop]):
                findings.append(Finding(DENY, "required", "%s.%s cannot be emptied: leave it out of the write, or send its new value" % (name, prop)))
        groups: List[Tuple[List[str], Dict[str, int], str]] = []
        linked_active = [p for p in db["linked"] if props[p]["active"]]
        if db["kind"] == "record" and pack["linked_at_least"] and linked_active:
            groups.append((linked_active, {"at_least": pack["linked_at_least"]}, "at least one linked entity"))
        for rule in db["rules"]:
            if "group" not in rule:
                continue
            if rule.get("when") and _cond(rule["when"], merged) is not True:
                continue  # a group rule of one Type of row (a Fact has one entity) leaves the others alone
            members = linked_active if rule["group"] == "linked_entities" else [p for p in rule["group"] if props[p]["active"]]
            bounds = {k: int(rule[k]) for k in ("at_least", "exactly") if k in rule}
            groups.append((members, bounds, rule.get("why") or "a group of relations"))
        for members, bounds, why in groups:
            if not members:
                continue
            if op == "update" and not (complete or all(m in merged for m in members)):
                continue
            if op == "update" and not any(m in write for m in members):
                continue
            count = sum(len(_as_list(merged.get(m))) for m in members)
            if "exactly" in bounds and count != bounds["exactly"]:
                findings.append(Finding(DENY, "required", "%s: %s (%s); this write gives %d" % (name, why, ", ".join(members), count)))
            elif "at_least" in bounds and count < bounds["at_least"]:
                findings.append(Finding(DENY, "required", "%s: %s (%s)" % (name, why, ", ".join(members))))

        # Conditional requirements and the databases' own rules.
        for rule in db["rules"]:
            if "group" in rule:
                continue
            why = rule.get("why") or "a rule of %s" % name
            if "when_set" in rule:
                triggered = [p for p in rule["when_set"] if p in write and not _is_empty(write[p]) and props[p]["active"]]
                if not triggered:
                    continue
                for prop, expected in (rule.get("require_values") or {}).items():
                    if prop not in merged or _is_empty(merged.get(prop)):
                        if complete:
                            findings.append(Finding(DENY, "pack-rule", "%s: %s" % (name, why)))
                        continue
                    if not all(str(v) in expected for v in _as_list(merged[prop])):
                        findings.append(Finding(DENY, "pack-rule", "%s: %s" % (name, why)))
                continue
            holds = _cond(rule.get("when") or {}, merged)
            if holds is not True:
                continue
            if op == "update" and not any(p in write for p in list((rule.get("when") or {}).keys()) + list(rule.get("require") or []) + list(rule.get("forbid") or [])):
                continue
            for prop in rule.get("require") or []:
                if not props[prop]["active"] or prop in waived:
                    continue
                if prop in merged and _is_empty(merged[prop]):
                    findings.append(Finding(DENY, "required", "%s: %s (%s missing)" % (name, why, prop)))
            for prop in rule.get("forbid") or []:
                if prop in merged and not _is_empty(merged[prop]):
                    findings.append(Finding(DENY, "pack-rule", "%s: %s (%s must be empty)" % (name, why, prop)))
            waits = (write_rule(db) or {}).get("scoped") and _first(merged.get("Status")) == "Proposed"  # asked once, when it is accepted
            if rule.get("confirm") and any(p in write for p in (rule.get("when") or {})) and not waits:
                named = plain_text(_first(merged.get(db["title"])) or "") if db["title"] else ""
                findings.append(Finding(ASK, "wide-scope", "%s%s: %s" % (name, ", « %s »" % named if named else "", rule["confirm"])))

    # Where the row comes from: an evidence relation, or a line of its text.
    if db.get("source") and op == "create" and not skip_required and not _has_source(db, merged, content):
        findings.append(Finding(DENY, "source-missing", _source_reason(db, page_label)))
    if op == "create" and not skip_required and context.get("run") != "import" and not has_original(db, merged, content):
        findings.append(Finding(DENY, "original-missing", "%s: %s must say where the original is: set %s, or give its text a line \"Original: <the "
                                "file's path, the message id, or who gave it and how when it is kept nowhere else>\"" % (name, page_label, ORIGINAL["property"])))

    findings.extend(_sensitive_source_findings(op, db, pack, write, merged, state or {}, content, binding, context, page_label))

    # Levels: Sensitive, the company group, HR and pay, phone shapes.
    levels = pack.get("levels") or {}
    access_prop = levels.get("access_property")
    sensitive_cfg = levels.get("sensitive") or {}
    sens_prop = sensitive_cfg.get("property")
    if access_prop and sens_prop and sens_prop in props and props[sens_prop]["active"]:
        none_value = sensitive_cfg.get("none", "None")
        sens = _first(merged.get(sens_prop)) if sens_prop in merged else None
        sensitive_known = sens_prop in merged and sens is not None
        is_sensitive = sensitive_known and sens != none_value
        company = normalize_id(binding.get("company_group_id") or "")
        access_values = _as_list(merged.get(access_prop)) if access_prop in merged else []
        if is_sensitive and access_values and (sens_prop in write or access_prop in write):
            access_ids = set(_refs(access_values))  # every id a value names (UNVERIFIED read-back forms)
            me = normalize_id(binding.get("bound_user_id") or "")
            if not company and not (me and access_ids == {me}):
                # No group to tell apart from a person: only the narrowest Access is known to be safe.
                findings.append(Finding(DENY, "sensitive-company-group", "the binding of this connection names no company group, so the Access of a Sensitive row "
                                        "can be checked only when it holds the person writing and no one else: set Access to that person alone, "
                                        "or run /abrain:connect once the workspace has its company group"))
            elif company in access_ids:
                findings.append(Finding(DENY, "sensitive-company-group", "%s is Sensitive (%s): its Access never holds the company group: set Access to the "
                                        "people who need it, without the group (reference/access.md)" % (page_label, sens)))
        # The row as it was counts too: a write that clears the mark and widens Access at once is a widening of a Sensitive row.
        was = _first(state.get(sens_prop)) if op == "update" and state and sens_prop in state else None
        was_sensitive = was is not None and was != none_value
        if was_sensitive and sens_prop in write and _mark_rank(sens, sensitive_cfg) < _mark_rank(was, sensitive_cfg):
            findings.append(Finding(ASK, "sensitive-lowering", "WARNING: %s of %s is marked Sensitive (%s); this change makes the mark %s, after which "
                                    "it can be shared more widely. Confirm only if the person in the loop agrees." % (page_label, name, was, sens or none_value)))
        if op == "update" and (is_sensitive or was_sensitive) and access_prop in write and state is not None and access_prop in state:
            before = set(_refs(state.get(access_prop)))
            after = {}
            for v in _as_list(write.get(access_prop)):
                for ref in _refs([v]):
                    after.setdefault(ref, str(v))
            added = [after[k] for k in after if k not in before]
            if added:
                who = ", ".join(_who(v, binding) for v in added)
                findings.append(Finding(ASK, "sensitive-widening", "WARNING: %s of %s is marked Sensitive (%s); this change gives %s access to it. Confirm only if the person in the loop agrees." % (
                    page_label, name, was if was_sensitive else sens, who)))
        owner_only = sensitive_cfg.get("owner_session_only") or []
        written_mark = _first(write[sens_prop]) if sens_prop in write else None
        # A row already marked owner-only is written, body included, from
        # the owner's session only, whatever the write changes.
        present_mark = _first(state.get(sens_prop)) if op == "update" and state and sens_prop in state else None
        mark = written_mark if written_mark in owner_only else (present_mark if present_mark in owner_only else None)
        if mark is not None:
            owner = normalize_id(binding.get("owner_user_id") or "")
            me = normalize_id(binding.get("bound_user_id") or "")
            if not owner or not me:
                findings.append(Finding(DENY, "hr-and-pay", "the binding of this connection does not name the workspace owner and this machine's Notion user; run /abrain:connect"))
            elif owner != me and mark == written_mark:
                findings.append(Finding(DENY, "hr-and-pay", "Sensitive %r is written from the workspace owner's session only: this session leaves it "
                                        "unwritten and says so in the reply; the owner writes it from their own session" % mark))
            elif owner != me:
                findings.append(Finding(DENY, "hr-and-pay", "%s is marked Sensitive %r: it is written, body included, from the workspace owner's session only: "
                                        "this session leaves it unwritten and says so in the reply; the owner writes it from their own session" % (page_label, mark)))

    if access_prop and access_prop in props or db["no_phone"]:
        level = level_of(merged.get(access_prop), binding) if access_prop and access_prop in merged else None
        above = level is not None and _rank(level, levels) > _rank("private", levels)
        if db["no_phone"] or above:
            texts = ([content] if content else []) + _text_values(write, db)
            shapes = [s for t in texts for s in find_phone_shapes(t)]
            if shapes:
                where = "a %s row" % name if db["no_phone"] else "a %s row at the %s level" % (name, level)
                findings.append(Finding(DENY, "phone-shape", "a phone-shaped string (%s) is in %s; a number belongs in a contact field, or the row stays private" % (shapes[0], where)))
    return findings


def _mark_rank(mark: Optional[str], sensitive: dict) -> int:
    """How closely a Sensitive mark holds a row: none, the project's people, the author alone, the owner's session only."""
    if mark is None or mark == sensitive.get("none", "None"):
        return 0
    if mark in (sensitive.get("project_people") or []):
        return 1
    return 3 if mark in (sensitive.get("owner_session_only") or []) else 2


def _unregistered_findings(agent_id: str, binding: dict, access: Any, connection: str) -> List[Finding]:
    """An agent with no registry row writes at the private level only: Access holds the
    session's own Notion user alone."""
    values = [str(v) for v in _as_list(access)]
    if not values:
        return []
    me = normalize_id(binding.get("bound_user_id") or "")
    if not me:
        return [Finding(DENY, "agent-scope", "agent %s has no row in the Agents registry of %s, so it writes for this session's person only, and the binding does not name this machine's Notion user: run /abrain:connect" % (agent_id, connection))]
    ids = set(_refs(values))
    if ids != {me} or any(_is_group_reference(v) for v in values):
        return [Finding(DENY, "agent-scope", "agent %s has no row in the Agents registry of %s on this machine, so it writes at the private level only, Access holding this session's own Notion user alone, with Agent left empty (it has no registry row to name); to write wider, run /abrain:setup in its repository, then /abrain:connect" % (agent_id, connection))]
    return []


# What /abrain:setup owns on an agent's registry row, and sends on a re-run; the rest, Enabled,
# May write, Highest level and Access, is the scope a person sets.
SETUP_OWNED = ("Name", "Agent id", "Kind", "Repository", "Person", "Workspaces")


def _own_registry_update(agent_id: str, db: dict, write: Optional[dict], state: Optional[dict]) -> bool:
    """Whether an update is an agent's re-run of setup on its own registry row: the row the session read names this agent's id, and
    the update writes only what setup owns (its entity relations among them), its id unchanged. Then its May write does not apply
    (it never lists the registry); its Enabled still does, and the scope a person sets stays under the usual rule."""
    if not write or state is None or db.get("kind") != "registry" or _first(state.get("Agent id")) != agent_id:
        return False
    owned = set(SETUP_OWNED) | {n for n, s in db["properties"].items() if s.get("type") == "relation"}
    return set(write) <= owned and _first(write.get("Agent id", agent_id)) == agent_id


def _agent_findings(context: dict, binding: dict, pack: Optional[dict], db: Optional[dict],
                    level: Optional[str], connection: str, access: Any = None,
                    write: Optional[dict] = None, state: Optional[dict] = None) -> List[Finding]:
    agent_id = context.get("agent_id")
    if not agent_id:
        return []
    row = (binding.get("agents") or {}).get(agent_id)
    if row is None:
        if SCHEMA_MARKER in set(context.get("markers") or []):
            return []
        if db is not None and db["kind"] == "registry":
            return []
        return _unregistered_findings(agent_id, binding, access, connection)
    if not row.get("enabled", False):
        return [Finding(DENY, "agent-scope", "agent %s is not Enabled in the Agents registry of %s: this session writes nothing there and says so "
                        "in the reply; a person ticks Enabled on its registry row in Notion, then /abrain:connect on this machine reads it" % (agent_id, connection))]
    if db is not None and db["kind"] == "registry" and context.get("confirmed"):
        return []  # the very row a person said yes to in /abrain:setup (lib/rights.py, ``confirmed``)
    if db is not None and _own_registry_update(agent_id, db, write, state):
        return []
    findings = []
    if db is not None:
        may_write = row.get("may_write") or []
        if db["name"] not in may_write and not set(db.get("formerly") or []) & set(may_write):
            findings.append(Finding(DENY, "agent-scope", "agent %s may not write %s (its May write: %s): this session leaves it unwritten and says so "
                                    "in the reply; a person adds %s to May write on its registry row in Notion, then /abrain:connect on this machine reads it" % (
                                        agent_id, db["name"], ", ".join(may_write) or "none", db["name"])))
        highest = row.get("highest_level")
        levels = (pack or {}).get("levels") or {}
        if highest and level and _rank(level, levels) > _rank(highest, levels):
            findings.append(Finding(DENY, "agent-scope", "agent %s writes at most at the %s level; this row would be %s: narrow its Access to that "
                                    "level (reference/access.md); a person may raise Highest level on its registry row" % (agent_id, highest, level)))
    return findings


# ---------------------------------------------------------------------------------------------
# The tool calls

def parse_tool_name(tool_name: str) -> Tuple[Optional[str], str]:
    """``mcp__<connection>__<tool>`` -> (connection, tool); a bare tool name -> (None, tool)."""
    if tool_name.startswith("mcp__"):
        rest = tool_name[len("mcp__"):]
        if "__" in rest:
            server, tool = rest.rsplit("__", 1)
            return server, tool
    return None, tool_name


def _resolved_for(binding: dict, packs: Dict[str, dict]) -> dict:
    pack_name = binding.get("pack")
    if pack_name not in packs:
        raise PackError("the binding of %s names the pack %r, which is not loaded" % (binding.get("connection"), pack_name))
    return resolve_pack(packs[pack_name], binding.get("modules"), packs)


def _database_by_name(pack: dict, name: Optional[str]) -> Optional[dict]:
    """The pack database of that name, or the one that had that name in an earlier pack
    (``formerly``): a workspace not renamed yet is judged by the present rules."""
    if not name:
        return None
    db = pack["databases"].get(name)
    if db is None:
        db = next((d for d in pack["databases"].values() if name in (d.get("formerly") or [])), None)
    return db


def current_name(pack: dict, name: str) -> str:
    """The pack's present name for a database a binding or a settings page names."""
    db = _database_by_name(pack, name)
    return db["name"] if db else name


def _candidates(pack: dict, write: Dict[str, Any]) -> List[dict]:
    keys = [k for k in write if k != "title"]
    if not keys:
        return []
    # A database of a module that is off is no candidate (3.0.6: the video module's Générations carries Sensitive too).
    return [db for db in pack["databases"].values() if db.get("active", True) and all(k in db["properties"] for k in keys)]


def _common(findings_per_db: List[Tuple[List[Finding], str]]) -> List[Finding]:
    """The findings of the checks that every candidate database raises: a write whose database
    is unknown is refused only for what no database of the pack would accept."""
    if not findings_per_db:
        return []
    keyed = []
    for findings, _name in findings_per_db:
        by_check: Dict[Tuple[str, str], Finding] = {}
        for f in findings:
            by_check.setdefault((f.outcome, f.check), f)
        keyed.append(by_check)
    shared = set(keyed[0])
    for k in keyed[1:]:
        shared &= set(k)
    return [keyed[0][k] for k in keyed[0] if k in shared]


def check_tool_call(tool_name: str, tool_input: Optional[dict], bindings: Dict[str, dict],
                    packs: Dict[str, dict], context: Optional[dict] = None) -> Verdict:
    """Judge one Notion MCP call before it reaches Notion."""
    context = context or {}
    tool_input = tool_input or {}
    connection, tool = parse_tool_name(tool_name)
    if tool not in GUARDED_TOOLS:
        return Verdict(ALLOW, "", ())
    binding = bindings.get(connection) if connection else None
    if binding is None:
        # Not an abrain connection: only a write into a bound workspace is refused.
        return _verdict(_other_workspace_findings(tool_input, bindings, None))
    if tool in _NO_RULE_TOOLS:
        return Verdict(ALLOW, "", ())
    try:
        pack = _resolved_for(binding, packs)
    except PackError as error:
        newer = newer_note(connection, binding, packs)
        return _verdict([Finding(DENY, "binding", newer + ". Who acts: the person, who is told so; every write there is refused until then" if newer else
                                 "the binding of %s cannot be read against its pack (%s): run /abrain:connect" % (connection, error))])
    findings = _other_workspace_findings(tool_input, bindings, connection)
    markers = set(context.get("markers") or [])
    findings.extend(_target_findings(tool, tool_input, binding, pack, context))

    if tool == "notion-create-pages":
        findings.extend(_create_pages(connection, tool_input, binding, bindings, pack, context))
    elif tool == "notion-update-page":
        findings.extend(_update_page(connection, tool_input, binding, pack, context))
    elif tool == "notion-create-suggested-edit":
        findings.extend(_secret_findings({}, str(tool_input.get("comment") or ""), None))
        # Nothing to confirm here: the person accepts or refuses the suggestion itself, in Notion.
        findings.extend(f for f in _update_page(connection, suggested_update(tool_input), binding, pack, dict(context, proposed=True))
                        if f.outcome != ASK)
    elif tool == "notion-move-pages":
        parent = tool_input.get("new_parent") or {}
        ident = normalize_id((parent or {}).get("data_source_id") or (parent or {}).get("database_id") or "") if isinstance(parent, dict) else None
        db = None
        if ident:
            name, kind = _target_in_binding(binding, ident)
            db = _database_by_name(pack, name) if kind == "database" else None
            if db is None and kind == "database" and name in (pack.get("emptied") or {}) and context.get("run") != "import":
                findings.append(Finding(DENY, "emptied-database", _emptied_reason(pack, name)))
            if db is not None and not db["active"]:
                findings.append(Finding(DENY, "module-off", module_off_reason("the %s database" % db["name"], db["module"])))
        findings.extend(_agent_findings(context, binding, pack, db, None, connection))
    elif tool == "notion-duplicate-page":
        findings.extend(_agent_findings(context, binding, pack, None, None, connection))
    elif tool == "notion-create-database":
        title = str(tool_input.get("title") or tool_input.get("database_type") or "").strip()
        names = {name.lower() for key, db in pack["databases"].items() for name in [key] + list(db.get("formerly") or [])}  # its names, and those it had
        if SCHEMA_MARKER not in markers and title.lower() in names:
            findings.append(Finding(DENY, "schema-tool", "a database named %s is one of the pack's: its schema is made only by build-workspace, add-entity-type or "
                                    "module, which the workspace admin types (/abrain:build-workspace, /abrain:add-entity-type, /abrain:module)" % title))
        findings.extend(_agent_findings(context, binding, pack, None, None, connection))
    elif tool == "notion-update-data-source":
        ident = normalize_id(str(tool_input.get("data_source_id") or ""))
        name, kind = _target_in_binding(binding, ident) if ident else (None, None)
        if kind == "database" and SCHEMA_MARKER not in markers:
            findings.append(Finding(DENY, "schema-tool", "the %s database's schema is changed only by build-workspace, add-entity-type or module, which "
                                    "the workspace admin types (/abrain:build-workspace, /abrain:add-entity-type, /abrain:module)" % name))
        findings.extend(_agent_findings(context, binding, pack, None, None, connection))
    newer = newer_note(connection, binding, packs) if any(f.check == "undeclared-property" for f in findings) else ""
    if newer:  # the column may be one a later version added
        findings = [Finding(f.outcome, f.check, "%s. It may be a column this Mac does not know yet: %s" % (f.reason, newer)) if f.check == "undeclared-property" else f for f in findings]
    return _verdict(findings)


# ---------------------------------------------------------------------------------------------
# The tools ruled on their target (HOSTED_TOOLS)

UNSEEN_TARGET = ("%s was not read in this session, so the guard cannot tell whether it is an entity page or a page kept as written, "
                 "which %s may not touch: fetch it with notion-fetch, then send the same call again")
_KIND_WORDS = {"entity": "is an entity page", "history": "is an older history page, kept as it is", "database": "is one of the brain's databases",
               "parent": "holds the brain's databases", "person": "is marked « Written by: Person », a person's own page",
               "frozen": "is kept as written (a Timeline / Evidence row, a fact or take of Facts & Beliefs, a decision of the register once "
                         "Accepted, or a document a person validated or that was sent, whose text notion-update-page changes once its Status is To validate)"}
CLOSED_ROW = ("%s is a row of %s, a closed base: its rows stay as they are, readable, and no session trashes, moves, restores or rewrites one. Taking it away is a "
              "decision for the person, and a person does it in Notion: give them its link, https://app.notion.com/p/%s")
_RESTORE = ("notion-restore-version would put it back to a past time, undoing what was written since with no timeline row saying so. "
            "Restoring it is a person's act in the Notion app; a wrong compiled truth is rewritten with update_content, a wrong "
            "Timeline / Evidence row corrected by a new row (abrain:ingest)")
_ACCEPT = ("a person accepts a suggested edit, in Notion: the guard sees this call, not who chose it. Give them the page's link and say "
           "what is proposed there; the page stays as it is until they accept. Rejecting is not refused: a suggestion of your own, to "
           "replace it, or one the person says to reject")
_SKILL = ("notion-convert-page-to-skill would make it a Notion Skill, which notion-upload-skill then rewrites whole: it stays what it "
          "is; a Skill is made from a page of its own")
_UPLOAD = ("notion-upload-skill replaces a page's title and body: this page is no Skill's; a Skill is uploaded to a page of its own, and "
           "what changed for an entity goes to a Timeline / Evidence row (abrain:ingest)")
_MEETING_NOTE = ("notion-create-meeting-note appends the note to that page's text: a meeting is a row of the Meetings database "
                 "(reference/meetings.md), and the Timeline / Evidence row that cites it is linked to the entity")
_MOVE = ("notion-move-pages would take it out of the place it belongs to with no timeline row saying so: moving it is a person's "
         "act in the Notion app (or the mover's, a script)")
_DUPLICATE = ("its copy would repeat a record kept as it is: an older history page is not copied, and what happened goes to a "
              "Timeline / Evidence row linked to the entity (abrain:ingest)")
_DELETE = ("notion-delete-pages would move it to the Trash with no timeline row saying so: abrain never trashes an entity page, an "
           "older history page or a row kept as written; a wiki page that leaves is retired (reference/knowledge.md, \"Retiring a page\") and archived by a person")
_DELETE_DATABASE = ("notion-delete-databases would move it to the Trash with every row, entity pages and their timeline included: "
                    "the brain's databases are removed by the admin in the Notion app, never by a session")
_MEETINGS_DATABASE = ("converting it to a Meetings database changes what its rows are and may add date and attendee properties, "
                      "while its schema is made only by build-workspace, add-entity-type or module; whether the brain's Meetings "
                      "database becomes Notion's meeting-notes database is for the workspace's owner to decide, in the Notion app")


def target_ids(tool: str, tool_input: Optional[dict]) -> List[str]:
    """The page ids a tool ruled on its target names, as 32 hex digits, for the hook to look up in what the
    session read (``context["targets"]``); databases are told from the binding alone."""
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    raw: List[Any] = []
    if tool == "notion-restore-version":
        raw = [tool_input.get("page")]
    elif tool == "notion-convert-page-to-skill":
        raw = [tool_input.get("page_url")]
    elif tool in ("notion-upload-skill", "notion-duplicate-page"):
        raw = [tool_input.get("page_id")]
    elif tool == "notion-create-meeting-note":
        parent = tool_input.get("parent")
        raw = [parent.get("url")] if isinstance(parent, dict) and parent.get("type") == "page" else []
    elif tool == "notion-move-pages":
        parent = tool_input.get("new_parent")
        raw = list(_as_list(tool_input.get("page_or_database_ids"))) + ([parent.get("page_id")] if isinstance(parent, dict) else [])
    elif tool == "notion-delete-pages":
        raw = list(_as_list(tool_input.get("page_ids")))
    found = []
    for value in raw:
        ident = normalize_id(str(value or ""))
        if ident and ident not in found:
            found.append(ident)
    return found


def _target_kind(ident: Optional[str], binding: dict, pack: dict, context: dict) -> Tuple[str, str]:
    """(kind, label) of a tool's target: "database" (one of the binding's, by its database, data source or
    view id), "parent" (the page the brain's databases were built under), "entity" (a row of an entity
    database the session read, or the catch-all row the binding names), "closed" (a row of a base the pack has closed; the label names both), "history" (a history page the
    session saw), "person" (a person's own page), "unknown" (a wiki page whose author the session does not know; the label says how to know), "page" (any other page the session read or the binding names), "unread", "unnamed"."""
    if not ident:
        return "unnamed", "the page"
    name, kind = _target_in_binding(binding, ident)
    view = _view_in_binding(binding, ident)
    if kind == "database" or view:
        return "database", "the %s database" % (name or view)
    if ident == normalize_id(str(binding.get("parent_page_id") or "")):
        return "parent", "the page %s" % ident
    catch = binding.get("catch_all") or {}
    if ident == normalize_id(str(catch.get("page_id") or "")):
        return "entity", "the catch-all row %s" % (catch.get("row") or ident)
    entry = None
    for key, value in (context.get("targets") or {}).items():
        if normalize_id(str(key)) == ident:
            entry = value
            break
    if isinstance(entry, dict):
        label = _page_named(entry, pack, {"page_id": ident})
        if entry.get("history"):
            return "history", label
        if persons_page(entry):
            return "person", label
        unknown = author_unknown(entry, binding, pack, context, ident)
        if unknown:
            return "unknown", "%s %s" % (label, unknown)
        db = _database_by_name(pack, entry.get("database")) if entry.get("database") else None
        if db is None and ((pack.get("emptied") or {}).get(str(entry.get("database"))) or {}).get("closed"):
            return "closed", CLOSED_ROW % (_sentence(label), entry["database"], ident)
        if db is not None and db["kind"] != "entity" and frozen_target(db, _normalize_properties(entry.get("properties"), db.get("title"))
                                                                       if entry.get("properties") is not None else None, bool(entry.get("complete"))):
            return "frozen", label
        return ("entity" if db is not None and db["kind"] == "entity" else "page"), label
    if kind == "page":
        return "unread" if _may_be_in_a_wiki(ident, binding, pack) else "page", "the %s page" % name
    if ident in {normalize_id(str(v)) for v in binding.get("page_ids") or []}:
        return "page", "the page %s" % ident
    return "unread", "the page %s" % ident


_TAKES_AWAY = {"notion-delete-pages": "goes to the Trash", "notion-restore-version": "goes back to an older version", "notion-move-pages": "leaves the register"}


def _taken_away(ident: str, what: str, binding: dict, pack: dict, context: dict) -> List[Finding]:
    """The question before a colleague's decision that waits is trashed, restored or moved; one in force is refused (``frozen_target``)."""
    entry = next((e for i, e in (context.get("targets") or {}).items() if normalize_id(str(i)) == ident and isinstance(e, dict)), None) or {}
    props = _normalize_properties(entry.get("properties"))
    if entry.get("database") != "Decisions" or entry.get("created") or _first(props.get("Status")) != "Proposed" or context.get("row") is None:
        return []
    name, unread = _colleague(props, binding, context, entry, ident)
    return unread + ([Finding(ASK, "others-decision", THEIRS_CHANGES % (_titled(props), name, what))] if name else [])


def _target_findings(tool: str, tool_input: dict, binding: dict, pack: dict, context: dict) -> List[Finding]:
    """The rule HOSTED_TOOLS gives a tool on its target, for the tools it rules so; [] for the others."""
    findings: List[Finding] = []

    def pages(idents: Iterable[Any], consequence: str, refused: Set[str] = frozenset({"entity", "history", "frozen", "person"}),
              unnamed_ok: bool = False) -> None:
        for raw in idents:
            ident = normalize_id(str(raw or ""))
            kind, label = _target_kind(ident, binding, pack, context)
            if kind == "closed" and "frozen" in refused:
                findings.append(Finding(DENY, "entity-target", label))
            elif kind in refused:
                findings.append(Finding(DENY, "own-page" if kind == "person" else "entity-target", "%s %s: %s" % (label, _KIND_WORDS[kind], consequence)))
            elif kind == "unknown" and "person" in refused:
                findings.append(Finding(DENY, "unknown-author", label))
            elif kind == "unread":
                findings.append(Finding(DENY, "unseen-target", UNSEEN_TARGET % (label, tool)))
            elif kind == "unnamed" and not unnamed_ok:
                findings.append(Finding(DENY, "unseen-target", "%s names no page the guard can tell, so it cannot rule out an entity "
                                        "page or a page kept as written: name the page by its id or address" % tool))

    def databases(idents: Iterable[Any], consequence: str) -> None:
        for raw in idents:
            kind, label = _target_kind(normalize_id(str(raw or "")), binding, pack, context)
            if kind == "database":
                findings.append(Finding(DENY, "entity-target", "%s %s: %s" % (label, _KIND_WORDS[kind], consequence)))

    for ident in target_ids(tool, tool_input) if tool in _TAKES_AWAY else ():
        findings.extend(_taken_away(ident, _TAKES_AWAY[tool], binding, pack, context))
    if tool == "notion-restore-version":
        pages([tool_input.get("page")], _RESTORE, refused={"entity", "history", "frozen", "person", "database", "parent"})
    elif tool == "notion-resolve-suggested-edit":
        if tool_input.get("action") != "reject":
            findings.append(Finding(DENY, "suggestion-accept", _ACCEPT))
    elif tool == "notion-convert-page-to-skill":
        pages([tool_input.get("page_url")], _SKILL)
    elif tool == "notion-upload-skill":
        pages([tool_input.get("page_id")], _UPLOAD)
    elif tool == "notion-create-meeting-note":
        parent = tool_input.get("parent")
        if isinstance(parent, dict) and parent.get("type") == "page":
            pages([parent.get("url")], _MEETING_NOTE)
    elif tool == "notion-convert-to-meetings-database":
        address = str(tool_input.get("databaseUrl") or "")
        databases([address], _MEETINGS_DATABASE)
        kind = _target_kind(normalize_id(address), binding, pack, context)[0]
        if address.strip().lower().startswith("view://") and kind != "database":
            findings.append(Finding(DENY, "unseen-target", "%s is a view the binding does not list, so the guard cannot tell whether its "
                                    "database is one of the brain's: name the database by its own address" % address))
    elif tool == "notion-move-pages":
        moved = [i for i in _as_list(tool_input.get("page_or_database_ids"))
                 if _target_kind(normalize_id(str(i or "")), binding, pack, context)[0] != "database"]  # a database moves with its rows
        pages(moved, _MOVE, refused={"entity", "history", "frozen"})  # a person's own page keeps its text wherever it goes
        parent = tool_input.get("new_parent")
        if isinstance(parent, dict) and parent.get("page_id"):
            pages([parent["page_id"]], "nothing goes under it; what happened goes to a Timeline / Evidence row linked to the entity (abrain:ingest)", refused={"history"})
    elif tool == "notion-duplicate-page":
        pages([tool_input.get("page_id")], _DUPLICATE, refused={"history"})
    elif tool == "notion-delete-pages":
        pages(_as_list(tool_input.get("page_ids")), _DELETE)
    elif tool == "notion-delete-databases":
        databases(_as_list(tool_input.get("database_ids")), _DELETE_DATABASE)
    return findings


PARENT_KEYS = ("data_source_id", "database_id", "page_id", "teamspace_id")  # notion-create-pages' parent forms (its schema, 03-12-2026)


UNSEEN_PARENT = ("the page %s, under which this page would go, was not read in this session, so the guard cannot tell what it is part of "
                 "(an entity page, a wiki page, or neither): fetch it with notion-fetch first. Lasting knowledge is a wiki page, written through "
                 "the abrain:ingest skill; an agent's run report is written nowhere in Notion")
UNSEEN_PAGE = ("the page %s was not read in this session, so the guard cannot tell whether its text is a knowledge or wiki page's: "
               "fetch it with notion-fetch, then send the same edit again")
STUB_REPLACE_REASON = ("%s is too long for one fetch: this session's latest notion-fetch of it came back cut (%s, over the host's output limit), "
                       "and replace_content would erase whatever was not read. Read the rest in the file the fetch names (JSON whose text key "
                       "holds the page), then send update_content on the passages that change, each old_str copied from it")
STUB_SHORT_REASON = ("/abrain:doctor's hook gave this session's latest notion-fetch of %s back short (%s), so its text was not shown, and an "
                     "edit copies its exact text from a read. Fetch it again, which returns it whole, then send the edit")
CONTENT_COMMANDS = ("replace_content", "update_content", "insert_content", "apply_template")  # apply_template appends another page's text

MEMORY_ARCHIVE_REASON = ("in a pack before 3.0.0 the Memory database is the archive of the earlier system and takes no new row: run /abrain:doctor, "
                         "then the workspace admin types /abrain:build-workspace again, to bring the workspace to the current packs, where it is "
                         "Timeline / Evidence and abrain:ingest appends its rows; a note kept for one person is written to Notion's own memory (abrain:remember)")
REWRITE_REASON = ("%s is an entity page: replace_content would rewrite it whole, the template's button and views included. Rewrite its "
                  "compiled truth with update_content (old_str its heading and its text, which ends before the first block), and append what "
                  "happened as a Timeline / Evidence row (abrain:ingest)")
ENTITY_TEMPLATE_REASON = ("%s is an entity page: apply_template would append another page's text at its end, a second compiled truth among "
                          "it, out of the guard's sight. Its compiled truth is rewritten with update_content")
REGISTER_LINK_REASON = ("%s.%s points to the %s: an open row never points to a register row, since its readers would see that a "
                        "confidential record exists, and a session never writes that relation. Leave %s out of the write (what the row "
                        "already holds stays as the import restored it) and link from the register's side: the register row names this "
                        "row in its text (a page mention), which only the register's readers see")
HISTORY_REASON = ("this edit touches a dated line of the page's old ④ History, kept as a record and never edited: what happened goes to a "
                  "Timeline / Evidence row (a correction is a new row, Action Correction), and the compiled truth is rewritten with an old_str inside it alone")


def _emptied_reason(pack: dict, name: str) -> str:
    entry = (pack.get("emptied") or {}).get(name) or {}
    into = entry.get("into") or "another database"
    if entry.get("closed"):
        return "%s is closed: no session writes there any more, and its rows stay readable. The fix: %s" % (name, entry["closed"])
    kind = {"concept-offer": "Offer", "concept-tool": "Tool"}.get(str(entry.get("rule") or ""), "")
    return ("%s is emptied into %s: the mover moves its rows, then it is archived, and it takes no new row "
            "or edit from a session. Write the row in %s%s; a row moved there keeps its page" % (
                name, into, into, (", Kind %s" % kind) if kind else ""))


def is_memory_archive(db: dict) -> bool:
    """Whether a pack database is the old Memory database, whatever name the pack gives it now."""
    return db["name"] in MEMORY_ARCHIVE_NAMES or bool(set(db.get("formerly") or []) & MEMORY_ARCHIVE_NAMES)


# ---------------------------------------------------------------------------------------------
# The write rules of the back office and the agents' zone: Timeline / Evidence is append-only, a fact of Facts & Beliefs goes
# Active → Superseded, a decision is immutable once Accepted, a document is Validated on a person's yes. GBrain keeps the same rule
# for its timeline
# (https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/compiled-truth.md?plain=1#L108-L110: "Timeline entries are
# immutable ... add a NEW entry correcting it"). The guard's own table, as HOSTED_TOOLS is: each rule prevents a wrong write,
# none restrains a read. The import (run: import) and the mover are scripts with their own read-backs, not held.
# - frozen: "always", or {property: [values]} (the present value that freezes the row); editable: what still changes on a
#   frozen row (a mark of upkeep, its access); transitions: {property: {from: [to, ...]}} on a frozen row; pair: {value:
#   relation}: a row set to that value needs its successor, the row whose relation names it (seen as the relation's inverse,
#   in the write, in the row as read, or among the rows this session wrote); fill: {value: relations} the session that created
#   the row may still fill, when empty, while the freezing property holds that value; ends: the last day a row holds, which its successor may give it; create_require, create_values, create_forbid:
#   what a new row carries, takes, or never takes; sourced: the relations of which a new row fills one, among those its workspace has; no_create: why a session makes no row there; source_urls: url properties that name a row's source, beside the pack's
#   evidence relations and source line.

WRITE_RULES = {
    "Timeline / Evidence": {
        "frozen": "always", "editable": ("Compiled?", "Access", "Sensitive"),
        "create_forbid": {"Type": ("Decision",), "Imported type": ("Decision",)}, "source_urls": ("Source URL",),  # 3.0.6: its contract name
        "what": "a row of Timeline / Evidence, the timeline: appended, never edited",
        "fix": ("a wrong row stays as written and a new row corrects it (Action Correction, its text quoting the wrong one and "
                "linking it); on a row only Compiled? (ticked once the entity page's compiled truth carries it), Access and "
                "Sensitive change"),
        "create_why": "a decision is a row of Decisions, the register, and is written nowhere else",
        # One row per source and entity in a session, a correction excepted.
        "one_row": {"exempt": {"Action": ("Correction", "Supersedes")}},
    },
    "Facts & Beliefs": {
        "sourced": ("Evidence sources", "Evidence meeting", "Evidence"),  # a new row holds one of those its workspace has, or a source line
        "frozen": "always", "editable": ("Status", "Valid to", "Resolved on", "Outcome", "Compiled?", "Access", "Sensitive"),  # Valid to: with its successor, or its Status
        "transitions": {"Status": {"Active": ("Superseded", "Retracted")}}, "pair": {"Superseded": "Supersedes"}, "ends": "Valid to",
        "what": "a fact or a take of Facts & Beliefs: one dated claim, kept as written",
        "fix": ("a value that changes is a new row, Status Active, whose Supersedes names this one, or the accepted decision that changes "
                "it, whose Why links this row, read or written first in this session; this one then goes Active → Superseded, with Valid to; a claim found "
                "wrong, or one that an accepted decision changed without linking it, goes Active → Retracted, and a Timeline row, Action Correction, says why; a bet that resolves takes Resolved on and Outcome, and nothing else"),
    },
    "Decisions": {
        "create_values": {"Status": ("Accepted", "Proposed")},
        "create_why": ("with no Status it reads as an imported decision nobody reviewed, and nobody is asked to settle it; a Superseded or a Rejected one never "
                       "held here. Who acts: the agent, now. The fix: Accepted when the person states it in this conversation, Proposed when it was found "
                       "elsewhere; a refusal is itself a decision, Accepted (« we do not … »); an earlier decision that a new one replaces is "
                       "created first, as Accepted, then goes to Superseded"),
        "frozen": {"Status": ("Accepted", "Superseded", "Rejected")}, "editable": ("Status", "Compiled?", "Access", "Sensitive"),
        "transitions": {"Status": {"Accepted": ("Superseded",)}}, "pair": {"Superseded": "Supersedes"}, "ends": "Valid until",
        "fill": {"Accepted": ("Supersedes", "Evidence", "Evidence meeting", "Evidence sources")},
        "what": "a decision of the register, kept as written once Accepted",
        "scoped": True,  # a new row names its Scope and its Why
        "fix": ("a new decision supersedes it: a new row whose Supersedes names this one, created first; this one then goes "
                "Accepted → Superseded, and nothing else of it changes but Compiled?, ticked once the entity page says it; one that starts later "
                "leaves this one Accepted, its Valid until the last day it holds. The session "
                "that created it may still fill its Supersedes or its evidence when empty"),
    },
    # A document's state is of the text being worked on: a person agrees to it (Validated), it goes out (Sent), and an agent's change brings it
    # back to them.
    "Documents": {
        "create_values": {"Status": ("Draft", "To validate")}, "agreed": {"Status": ("Validated",)}, "after": {"Status": {"Sent": "Validated"}},
        "reopens": {"Status": ("Validated", "Sent")},
        "what": "a document",
        "create_why": ("a document enters as Draft (being written) or To validate (complete, waiting for a person's yes): Validated says that a "
                       "person agreed to it, and Sent that it went out"),
    },
    # A drop is digested once, and stays as it was dropped: State goes one way, out of empty or Question.
    "Inbox": {
        "no_create": ("a drop is what a person or a tool leaves in the Inbox: a session has nothing to drop there, it ingests what it "
                      "knows (abrain:ingest)"),
        "frozen": "always", "editable": ("State", "Question", "Source", "Meeting", "Became"),
        "transitions": {"State": {"None": ("Question", "Digested", "Nothing to keep"), "Question": ("Digested", "Nothing to keep")}},
        "what": "a drop of the Inbox, never rewritten and digested once",
        "fix": ("the digest writes State, Question, Source, Meeting and Became alone; Answer is a person's, and a drop already Digested or "
                "Nothing to keep is not taken again: something new is a new drop"),
    },
}

# What a session that digests the Inbox may not settle alone: the text of a drop is by an unknown hand, and fetched content
# authorizes no correction of what the brain holds
# (https://github.com/garrytan/gbrain/blob/555ccfb/skills/conventions/untrusted-content.md?plain=1#L19-L24). The guard sees the
# session, not which sentence a row comes from, so the rule holds for the whole session.
DIGEST_SKILL = "abrain:digest"
DIGEST_MARKER = "digest"
INBOX = "Inbox"
DIGEST_SETTLES = {"Decisions": ("Accepted", "Superseded", "Rejected"), "Facts & Beliefs": ("Superseded", "Retracted")}
DIGEST_PROPOSED = ("this session digests the Inbox, so a decision it records enters Proposed, whoever the drop says took it: a person accepts "
                   "it, in Notion or here. Set Status to Proposed. When the person present says it is decided, that is a second write, "
                   "Status Accepted on the same row, which the guard asks them to confirm")
DIGEST_CONFIRM = ("%s goes to %s in a session that digests the Inbox. Confirm only if you decided it yourself: a dropped text does not decide. "
                  "(With nobody present, leave it: the drop gets State Question and the question)")


DIGEST_ENDS = ("%s takes %s as its last day, after which it is no longer in force, in a session that digests the Inbox. Confirm only if you decided it yourself: a dropped "
               "text does not decide. (With nobody present, leave it: the drop gets State Question and the question)")


def _new_last_day(rule: Optional[dict], write: Dict[str, Any], state: Optional[dict], known: Optional[dict] = None) -> str:
    """The last day a write gives a row in force, which takes it out of force as a Status does, since what is in force is read by its dates; "" when
    it gives none, or one no earlier than the row has, or its Status settles the row by itself. The session that made the row may still give the one it
    left out."""
    ends, state, known = (rule or {}).get("ends"), state or {}, known or {}
    day = str(_first(write.get(ends)) or "")[:10] if ends else ""
    held = str(_first(state.get(ends)) or "")[:10]
    if not day or held and day >= held or _first(write.get("Status", state.get("Status"))) not in ("Active", "Accepted"):
        return ""
    forgotten = known.get("created") and _is_empty(state.get(ends)) and ends not in (known.get("unsure") or ()) and _first(state.get("Status")) == "Active"
    return "" if forgotten else day


def _digest_findings(op: str, db: dict, write: Dict[str, Any], context: dict, label: str, state: Optional[dict] = None, known: Optional[dict] = None) -> List[Finding]:
    settles = DIGEST_SETTLES.get(db["name"])
    if not settles or not context.get("digesting") or context.get("run") == "import":
        return []
    value = str(_first(write.get("Status")) or "")
    if op == "create":
        return [Finding(DENY, "digest", DIGEST_PROPOSED)] if db["name"] == "Decisions" and value != "Proposed" else []
    if value not in settles:
        day = _new_last_day(write_rule(db), write, state, known)
        return [Finding(ASK, "digest", DIGEST_ENDS % (_sentence(label), day))] if day else []
    return [Finding(ASK, "digest", DIGEST_CONFIRM % (_sentence(label), value))]


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def write_rule(db: Optional[dict]) -> Optional[dict]:
    """The write rule of a pack database, by its name or a name it had (``formerly``), or None."""
    if not db:
        return None
    for name in [db.get("name")] + list(db.get("formerly") or []):
        if name in WRITE_RULES:
            return WRITE_RULES[name]
    return None


def pair_relation(database: Optional[str]) -> Optional[str]:
    """The relation through which a row of that database names the row it supersedes (``pair``), or None."""
    rule = WRITE_RULES.get(str(database or "")) or {}
    pairs = list((rule.get("pair") or {}).values())
    return pairs[0] if pairs else None


def _frozen_state(rule: dict, state: Optional[dict], complete: bool) -> Optional[bool]:
    """True when the row is frozen, False when it is not, None when its present state does not tell."""
    frozen = rule.get("frozen")
    if frozen == "always":
        return True
    if not isinstance(frozen, dict) or not frozen:
        return False
    prop, values = next(iter(frozen.items()))
    if state is None or (prop not in state and not complete):
        return None
    return _first(state.get(prop)) in values


def _fillable(rule: dict, state: Optional[dict], known: dict, name: str, value: Any) -> bool:
    """Whether a frozen row still takes this value: a link its rule lets the session that created it fill, seen empty. A property
    a background update wrote (``unsure``) may be filled by now, so it is not."""
    present = _first((state or {}).get(next(iter(rule["frozen"])))) if isinstance(rule.get("frozen"), dict) else None
    return (name in (rule.get("fill") or {}).get(str(present), ()) and bool(known.get("created")) and not _is_empty(value)
            and _is_empty((state or {}).get(name)) and name not in (known.get("unsure") or ()))


def _pair_seen(db: dict, pair: str, write: Dict[str, Any], state: Optional[dict], context: dict, page_id: Optional[str]) -> bool:
    inverse = (db["properties"].get(pair) or {}).get("inverse")
    for values in (write.get(inverse) if inverse else None, (state or {}).get(inverse) if inverse else None):
        if not _is_empty(values):
            return True
    for key, rows in (context.get("superseded_by") or {}).items():
        if page_id and normalize_id(str(key)) == page_id and rows:
            return True
    return False


# The table that ends a document's page: what was sent, when, to whom, the file as it was sent, the answer. A line added there says nothing
# new of the text a person agreed to.
VERSIONS = "Versions sent"
DOCUMENT_REOPENS = ("%s is %s: a person agreed to that text, or it went out as it stands, so a change brings it back to them. Who acts: the agent, "
                    "now. The fix: its Status to To validate first (update_properties), then the same change again. What was sent is a line of the "
                    "table « " + VERSIONS + " » at the end of the page, an edit whose text begins at that heading, which leaves the Status as it is")
DOCUMENT_SENT = ("%s goes to Sent from %s, and nobody has agreed to its text: Sent comes after Validated. Who acts: the agent, now. The fix: Status "
                 "Validated first, which the guard puts to the person present (also when they sent it themselves), then Sent. With no one there its Status "
                 "stays; the line of its table « " + VERSIONS + " » and the timeline row are written all the same, and the last message gives its link")
DOCUMENT_VALIDATED = ("Documents: %s https://app.notion.com/p/%s becomes %s, which says that a person agreed to it. Confirm only if the person present said "
                      "so of this document; with no one there it stays To validate, and the last message gives its link")


_VERSIONS_HEAD = re.compile(r"\s*#{1,6}\s+%s\s*(?:\n|$)" % VERSIONS)
_TABLE_LINE = re.compile(r"\s*(?:\||</?(?:table|colgroup|col|tr|td)\b|$)")


def _only_versions(tool_input: dict) -> bool:
    """Whether an edit touches the table of what was sent alone: each text it sends or replaces begins at that heading, and only lines
    of a table change under it."""
    command = tool_input.get("command")
    pairs = [("", tool_input.get("content"))] if command == "insert_content" else [
        ((u or {}).get("old_str"), (u or {}).get("new_str")) for u in tool_input.get("content_updates") or []] if command == "update_content" else []

    def beside(text: Any) -> List[str]:
        return [line.strip() for line in _VERSIONS_HEAD.sub("", str(text or ""), count=1).split("\n") if not _TABLE_LINE.match(line)]
    return bool(pairs) and all((not old or _VERSIONS_HEAD.match(str(old))) and _VERSIONS_HEAD.match(str(new or "")) and beside(old) == beside(new) for old, new in pairs)


# A choice that holds until a day: once it is over, what it set aside must be there still. Of two that both end, one may replace the other.
ENDS_AND_REPLACES = ("%s has a Valid until and a Supersedes: a choice with an end sets a rule aside and replaces none, since the rule holds again after "
                     "that day. Who acts: the agent, now. The fix: the same row without its Supersedes; what it sets aside stays in force, and is what it "
                     "names in its Why. When what it names was recorded wrongly and has an end too, this session fetches that one, then sends the same call again")


# A fact's last day is its successor's to give, as a decision's is: alone, it would take the fact out of what is read as in force with nothing in its place.
ENDS_ALONE = ("%s would go out of force by its date, its Valid to, and nothing this session read or wrote replaces it. Who acts: the agent, now. The fix: first the row that takes "
              "its place, a fact whose Supersedes names this one (« it ended on … » is one too) or the accepted decision whose Why links it, then the same call again; a claim "
              "found wrong goes to Retracted, and a Timeline row, Action Correction, says why")


def _titled_as(db: dict, state: Optional[dict]) -> str:
    title = plain_text(_first((state or {}).get(db["title"])) or "")
    return "« %s »" % title if title else ""


def _all_end(replaced: List[str], rule: dict, context: dict) -> bool:
    """Whether each decision a new one names in its Supersedes is known to have a last day of its own."""
    row = context.get("row") or (lambda ident: None)
    return bool(replaced) and all(not _is_empty(_normalize_properties((row(i) or {}).get("properties")).get(rule["ends"])) for i in replaced)


# A value or a decision that starts on a later day: both rows stand until then, each with its dates, and the read says which one holds.
STILL_HOLDS = ("%s holds until %s: it is not retired before. Who acts: the agent, now. The fix: its %s alone, the last day it holds; its Status stays as it is, "
               "since what is in force is read by these dates and nothing is left to do that day. When the new one replaces it today, send that last day as today, "
               "in the same call as its Status")


def _still_holds(rule: dict, write: Dict[str, Any], state: Optional[dict], context: dict, page_id: Optional[str]) -> str:
    """Until when a row about to go to Superseded still holds; "" when it is over. Told by its own last day, which the same write may bring to today,
    or by the day the facts that replace it start, when each is still to come."""
    import datetime as _dt

    today = str(context.get("today") or _dt.date.today().isoformat())
    end = str(_first(dict(state or {}, **write).get(rule["ends"])) or "")[:10]
    if end > today:
        return end
    row = context.get("row")
    successors = {i for values in (write.get("Superseded by"), (state or {}).get("Superseded by")) for i in (normalize_id(r) for r in _refs(values)) if i}
    successors |= {normalize_id(str(i)) for i in (context.get("superseded_by") or {}).get(page_id) or []}
    rows = [_normalize_properties((row(i) or {}).get("properties")) for i in successors] if row else []
    rows = [r for r in rows if _first(r.get("Status")) != "Retracted"] or rows  # one withdrawn is not what follows, while another is
    starts = [str(_first(r.get("Valid from")) or "")[:10] for r in rows]
    return "the day before %s, when the one that replaces it starts" % min(starts) if starts and min(starts) > today else ""


def _write_rule_findings(*, op: str, db: dict, write: Dict[str, Any], state: Optional[dict], complete: bool,
                         tool_input: dict, context: dict, label: str, page_id: Optional[str] = None,
                         known: Optional[dict] = None) -> List[Finding]:
    rule = write_rule(db)
    if rule is None or context.get("run") == "import":
        return []
    props = db["properties"]
    findings: List[Finding] = []
    # The last day its successor gives a decision in force.
    ended = (op == "update" and rule.get("scoped") and not _is_empty(write.get(rule["ends"])) and _first((state or {}).get("Status")) == "Accepted"
             and _pair_seen(db, "Supersedes", write, state, context, page_id))
    if rule.get("scoped") and ("Supersedes" in write or ("Valid until" in write and _first((state or {}).get("Status")) != "Accepted")):
        held = dict(state or {}, **write)
        if not _is_empty(held.get("Valid until")) and not _is_empty(held.get("Supersedes")) and not _all_end(_refs(held.get("Supersedes")), rule, context):
            return [Finding(DENY, "write-rule", ENDS_AND_REPLACES % _sentence(label))]
    if op == "create":
        if rule.get("no_create"):
            return [Finding(DENY, "write-rule", "%s takes no row from a session: %s" % (db["name"], rule["no_create"]))]
        missing = [p for p in rule.get("create_require") or () if p in props and _is_empty(write.get(p))]
        wrong = {p: allowed for p, allowed in (rule.get("create_values") or {}).items()
                 if p in props and not (_as_list(write.get(p)) and all(str(v) in allowed for v in _as_list(write.get(p))))}
        banned = {p: [str(v) for v in _as_list(write.get(p)) if str(v) in values] for p, values in (rule.get("create_forbid") or {}).items()}
        banned = {p: v for p, v in banned.items() if v}
        if missing or wrong or banned:
            parts = (["%s missing" % ", ".join(missing)] if missing else []) + ["%s %s" % (p, " or ".join(a)) for p, a in wrong.items()] \
                + ["%s %s refused" % (p, ", ".join(v)) for p, v in banned.items()]
            findings.append(Finding(DENY, "write-rule", "%s: a new row needs %s: %s" % (db["name"], "; ".join(parts), rule.get("create_why") or rule["what"])))
        return findings
    command = tool_input.get("command")
    frozen = _frozen_state(rule, state, complete)
    touches = bool(write) or command in CONTENT_COMMANDS
    if frozen is None and touches and rule.get("frozen"):
        prop = next(iter(rule["frozen"]))
        return [Finding(DENY, "unseen-row", "the present %s of %s is not known in this session, and whether it may change depends on it "
                        "(%s): fetch the page with notion-fetch, then retry the same update" % (prop, label, rule["what"]))]
    edits = command in CONTENT_COMMANDS and not context.get("proposed")
    for prop, values in (rule.get("reopens") or {}).items():
        filed = "File" in write and _first(write.get("File")) != _first((state or {}).get("File"))  # a presentation or a video is its file
        if (edits or filed or (db["title"] in write and not context.get("proposed"))) and _first((state or {}).get(WRITTEN_BY)) == "Person":
            return [Finding(DENY, "own-page", OWN_PAGE % _sentence(label))]
        if not (edits and not _only_versions(tool_input)) and not (filed and (prop not in write or _first(write.get(prop)) in values)):
            continue
        if state is None or (prop not in state and not complete):
            return [Finding(DENY, "unseen-row", "the present %s of %s is not known in this session, and whether its text or its File may change depends on it: "
                            "fetch the page with notion-fetch, then retry the same update" % (prop, label))]
        if _first(state.get(prop)) in values:
            findings.append(Finding(DENY, "write-rule", DOCUMENT_REOPENS % (_sentence(label), _first(state.get(prop)))))
    for prop, values in (rule.get("agreed") or {}).items():
        now, before = _first(write.get(prop)), (rule.get("after") or {}).get(prop) or {}
        if now not in values and now not in before:
            continue
        if state is None or (prop not in state and not complete):
            findings.append(Finding(DENY, "unseen-row", "the present %s of %s is not known in this session, and this change depends on it: "
                            "fetch the page with notion-fetch, then retry the same update" % (prop, label)))
        elif now in before:
            if _first(state.get(prop)) not in (now, before[now]):
                findings.append(Finding(DENY, "write-rule", DOCUMENT_SENT % (_sentence(label), _first(state.get(prop)) or "an empty Status")))
        elif _first(state.get(prop)) != now:
            findings.append(Finding(ASK, "document-validated", DOCUMENT_VALIDATED % (
                "« %s »" % plain_text(_first(write.get(db["title"], state.get(db["title"]))) or "?"), page_id, now)))
    if frozen:
        if command in CONTENT_COMMANDS:
            findings.append(Finding(DENY, "write-rule", "%s is %s: its text is not rewritten. %s" % (label, rule["what"], _sentence(rule["fix"]))))
        links = {(props.get(pair) or {}).get("inverse") for pair in (rule.get("pair") or {}).values()}  # the successor's link
        fixed = [p for p in write if p not in (rule.get("editable") or ()) and p not in links and not (ended and p == rule["ends"])
                 and not _fillable(rule, state, known or {}, p, write[p])]
        if fixed:
            findings.append(Finding(DENY, "write-rule", "%s is %s: %s %s not change. %s" % (
                label, rule["what"], ", ".join(fixed), "does" if len(fixed) == 1 else "do", _sentence(rule["fix"]))))
    if rule.get("ends") in (rule.get("editable") or ()) and not _is_empty(write.get(rule["ends"])):
        if "Status" not in write and (state is None or ("Status" not in state and not complete)):
            findings.append(Finding(DENY, "unseen-row", "the present Status of %s is not known in this session, and whether it takes a last day depends on it: "
                            "fetch the page with notion-fetch, then retry the same update" % label))
        elif _new_last_day(rule, write, state, known) and not _pair_seen(db, "Supersedes", write, state, context, page_id):
            findings.append(Finding(DENY, "write-rule", ENDS_ALONE % (_titled_as(db, state) or _sentence(label))))
    for prop, table in (rule.get("transitions") or {}).items():
        if prop not in write:
            continue
        new = _first(write.get(prop))
        old = _first((state or {}).get(prop)) if state else None
        if state is None or (prop not in state and not complete):
            findings.append(Finding(DENY, "unseen-row", "the present %s of %s is not known in this session, and this change of %s depends "
                            "on it: fetch the page with notion-fetch, then retry the same update" % (prop, label, prop)))
            continue
        if new == old:
            continue
        if frozen and str(new) not in table.get(str(old), ()):
            findings.append(Finding(DENY, "write-rule", "%s is %s: %s %s → %s is not a change it takes. %s" % (
                label, rule["what"], prop, old or "(empty)", new or "(empty)", _sentence(rule["fix"]))))
            continue
        pair = (rule.get("pair") or {}).get(str(new))
        if pair and not _pair_seen(db, pair, write, state, context, page_id):
            inverse = (props.get(pair) or {}).get("inverse") or "its inverse"
            findings.append(Finding(DENY, "write-rule", "%s goes to %s only with its superseding pair, the row whose %s names it, made "
                            "first: none is seen (not in this write's %s, not in the row as read, not among the rows this session "
                            "wrote). %s" % (label, new, pair, inverse, _sentence(rule["fix"]))))
        until = _still_holds(rule, write, state, context, page_id) if pair else ""
        if until:
            findings.append(Finding(DENY, "write-rule", STILL_HOLDS % (_sentence(label), until, rule["ends"])))
    return findings


def frozen_target(db: Optional[dict], state: Optional[dict], complete: bool) -> bool:
    """Whether a hosted tool that rewrites, restores, moves or removes a page is aimed at a row its write rule keeps as
    written: a frozen row, one a person agreed to or that went out (``reopens``), or one whose deciding value the session did not read (fail closed)."""
    rule = write_rule(db)
    if rule is None:
        return False
    for prop, values in (rule.get("reopens") or {}).items():  # a text a person agreed to changes on their yes, which these tools do not ask
        if state is None or (prop not in state and not complete) or _first(state.get(prop)) in values:
            return True
    return bool(rule.get("frozen")) and _frozen_state(rule, state, complete) is not False


# ---------------------------------------------------------------------------------------------
# A Timeline / Evidence row is never edited, so a second row for what one source tells of an entity stays in the workspace beside whatever
# corrects it: it is refused at the create, with the fix. Whether a sentence is a guess rather than an event is left to the agent, whom ingest tells that a
# doubt is a Hunch: a list of words refused true events and let real doubts through.

def timeline_keys(db: dict, props: Dict[str, Any]) -> Tuple[Set[str], Set[str]]:
    """(sources, entities) of a timeline row: the pages its evidence relations cite and the address its Source URL gives (a
    Notion page's address counts as that page), then the entity pages its linked-entity relations name. One form whatever
    the row was read or sent in (a list, a JSON string, an address or a bare id)."""
    sources: Set[str] = set()
    for relation in (db.get("source") or {}).get("relations") or []:
        if relation in db["properties"]:
            sources.update(i for i in (normalize_id(r) for r in _refs(props.get(relation))) if i)
    for prop in _source_urls(db):
        for value in _as_list(props.get(prop)):
            text = str(value).strip()
            if text.lower().strip(".") in _PLACEHOLDERS:
                continue
            sources.add(normalize_id(text) or "url:" + text.rstrip("/").lower())
    entities = {i for p in db.get("linked") or [] if p in db["properties"] for i in (normalize_id(r) for r in _refs(props.get(p))) if i}
    return sources, entities


# The conversation's own Sources row (ingest step 3: « Claude conversation DD-MM-YYYY — [entity] », Channel Chat), which the
# one-row rule does not hold: found by the session's cache (``session.chat_sources``).
CHAT_SOURCE = {"database": "Sources", "property": "Channel", "value": "Chat"}

# Where a source's original is: its link, or a line of its text for a file, a message id, or a text kept nowhere else. A
# conversation with Claude is its own original.
ORIGINAL = {"property": "Original link", "line": re.compile(r"^\W*original\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)}


def has_original(db: dict, props: Dict[str, Any], content: str = "") -> bool:
    """Whether a Sources row says where its original is. True for any other database."""
    if db["name"] != CHAT_SOURCE["database"] or ORIGINAL["property"] not in db["properties"]:
        return True
    if str(_first(props.get(CHAT_SOURCE["property"])) or "") == CHAT_SOURCE["value"]:
        return True
    said = [str(_first(props.get(ORIGINAL["property"])) or "")] + ORIGINAL["line"].findall(content or "")
    return any(s.strip().strip(".").lower() not in _PLACEHOLDERS for s in said)

_ONE_ROW = ("%s: %s cites the same source, for the same entity, as %s: all that one source tells of an entity is one Timeline row, which "
            "links every entity it is about, and a row is never edited. Who acts: the agent, now. ")
ONE_ROW_WRITTEN = _ONE_ROW + ("The fix: no second row for that source; what this one adds has its own place: a decision is a "
                              "Decisions row, a value or a belief a Facts & Beliefs row, %s; "
                              "another event cites its own source (the meeting where it was agreed, the mail, the document); something more that "
                              "this same source tells is a new row, Action Supersedes, that says it all again and links that row; a "
                              "mistake in that row is corrected by a new row, Action Correction, that quotes it and links it")
ONE_ROW_SAME_CALL = _ONE_ROW + ("Neither is written yet. The fix: send the call again with one row for that source and entity, its body "
                                "holding all that happened there (who said what, in their words); a decision is a Decisions row, "
                                "a value or a belief a Facts & Beliefs row, %s")
ONE_ROW_CITED = {True: "and each cites the source itself", False: "each a row of its own whose Evidence is that row"}  # ``_cites_itself``


def _row_named(row: dict, db: dict) -> str:
    title = plain_text(_first((row.get("properties") or {}).get(db["title"])) or "") or "a row"
    ident = normalize_id(str(row.get("page_id") or ""))
    return "the row « %s »%s" % (title, " that this session wrote (https://app.notion.com/p/%s)" % ident if ident else " sent earlier in this same call")


def _one_row_findings(db: dict, write: Dict[str, Any], earlier: List[dict], label: str, chat: Iterable[str] = (), itself: bool = True) -> List[Finding]:
    """A second timeline row of this session citing a source an earlier one cites, for an entity both link (or when either
    links none). Keyed on the source and a shared entity, never the source alone: one conversation that changes two entities
    gives two events; rows read but not written in this session do not count (a meeting cited before stays citable).
    The conversation's own Sources row (``chat``: Channel Chat) is not held: two things said at two moments of a session are
    two events, and the first row, never edited, cannot take the second."""
    rule = (write_rule(db) or {}).get("one_row")
    if not rule:
        return []
    if any(str(v) in allowed for prop, allowed in (rule.get("exempt") or {}).items() for v in _as_list(write.get(prop))):
        return []
    sources, entities = timeline_keys(db, write)
    sources -= {normalize_id(str(c)) for c in chat}
    if not sources:
        return []
    for row in earlier:
        theirs, their_entities = timeline_keys(db, row.get("properties") or {})
        if sources & theirs and (not entities or not their_entities or entities & their_entities):
            reason = ONE_ROW_WRITTEN if normalize_id(str(row.get("page_id") or "")) else ONE_ROW_SAME_CALL
            return [Finding(DENY, "one-row-per-source", reason % (db["name"], label, _row_named(row, db), ONE_ROW_CITED[itself]))]
    return []


# A decision is scoped when it is captured and always carries its context. A Decisions row a session writes names its Scope and
# its Why; an imported row is not held to it (it keeps what the earlier system held).
SCOPED_SINCE = (3, 0, 5)  # the packs that declare Why: a workspace built with an earlier pack has no such property yet

DECISION_REASON = ("%s needs %s: a decision holds for the case it was taken for, and is read with its reason and its reach, so a "
                   "row without them is later read as a rule for every case. Who acts: the agent, now; the person, when the reach "
                   "was not said. The fix: Scope is This question (the one case it answered), This entity (the entity its relations "
                   "name) or %s only on the person's own words; Why holds the reason and the circumstances, and whether the reach was "
                   "targeted or generalisable, in the person's words or a fetched source's; with no reason given, it says that none was, with the "
                   "circumstances known, and the row is written all the same. When the person did not say how far it "
                   "holds, ask in one short question (this time, for this entity, or as a rule) before writing the row")


def _version(value: Any) -> Tuple[int, ...]:
    try:
        return tuple(int(part) for part in str(value or "").strip().split("."))
    except ValueError:
        return ()


# A workspace its admin brought to a later version, met by a Mac whose plugin was not updated yet. Nothing typed here helps before the update, and
# /abrain:connect alone would only read the same settings again: the same sentence stands wherever such a workspace is met.
NEWER = ("the workspace of %s was built by a newer abrain than this Mac's (%s pack %s, this Mac has %s): update the plugin on this Mac (/plugin, the "
         "Installed tab, Update now), then type /abrain:connect")


def newer_note(connection: Any, held: Optional[dict], packs: Dict[str, dict]) -> str:
    """``NEWER`` for a binding or a settings page whose pack is later than the one installed here; "" for any other, and when a version is not recorded."""
    name = str((held or {}).get("pack") or "")
    theirs, ours = (held or {}).get("pack_version"), (packs.get(name) or {}).get("version")
    return NEWER % (connection, name, theirs, ours) if _version(ours) and _version(theirs) > _version(ours) else ""


def _decision_findings(db: dict, write: Dict[str, Any], binding: dict, label: str) -> List[Finding]:
    """A Decisions row a session writes with no Scope, or no Why (a placeholder counts as none). Why is asked only of a workspace
    whose settings name packs 3.0.5 or later (or name none): an earlier one has no « Why » property until build-workspace runs."""
    if not (write_rule(db) or {}).get("scoped"):
        return []
    props = db["properties"]
    built = _version(binding.get("pack_version"))
    wanted = [p for p in ("Scope", "Why") if p in props and props[p]["active"] and (p != "Why" or not built or built >= SCOPED_SINCE)]
    missing = [p for p in wanted if str(plain_text(_first(write.get(p))) or "").strip().lower() in _PLACEHOLDERS]
    if not missing:
        return []
    widest = [v for v in (props.get("Scope") or {}).get("values") or [] if v not in ("This question", "This entity")]
    return [Finding(DENY, "decision-scope", DECISION_REASON % (_sentence(label), "its " + " and its ".join(missing),
                                                                "« %s »" % widest[0] if widest else "the widest"))]


# Who settles a decision. One the person states in the conversation is recorded Accepted. One found anywhere else (a meeting, a
# mail, a file, another page) enters Proposed, whoever is said to have taken it, until a person accepts it. What the guard sees
# of it is the row's evidence: the source or the meeting it cites, or those of a timeline row it cites, as this session read or wrote them. The
# conversation is a Sources row of Channel Chat (``CHAT_SOURCE``). Whether the person really said it, no code can see.
DECISION_RECORD = ("%s becomes Accepted without %s: a decision that nobody can trace is worth no more than a rumour. Who acts: the agent, now. "
                   "The fix: Decided by is the People page of who took it. When a body took it (a board, a council, a committee), it is the page of the person who "
                   "stated it here, or said yes to it here, and Why names that body and where its decision was read, added at its end. Its evidence is %s. A person who has no "
                   "People page yet gets one first, with its properties alone: no text, and no timeline row that says the page was made. Then the same call is sent again, "
                   "with them. When one of them is not known, write it Proposed, or leave it so: it waits for the person")
DECISION_FOUND = ("%s is Accepted, and its evidence comes from %s, not from what the person said in this conversation. A decision found "
                  "elsewhere enters Proposed, whoever is said to have taken it, and a person accepts it. Set Status to Proposed. When the "
                  "person present states it here, it also cites today's « Claude conversation » Sources row, and it is Accepted")
DECISION_UNREAD = ("whether %s is the person's own word or was found elsewhere depends on its evidence, and this session has not read %s: "
                   "fetch it with notion-fetch, then send the same call again, or write the decision Proposed")
DECISION_ACCEPTED = "Decisions: %s goes to Accepted%s%s: from then on it is told as decided.%s Confirm only if the person present agrees with it."
DECISION_WAITS = ("%s stays in force: the decision that replaces it (%s) is still Proposed. Once a person has accepted that one, this one "
                  "goes Accepted → Superseded")


# One decision, one row. A decision cites its source itself (``Evidence sources``, ``Evidence meeting``), so no Timeline row repeats it;
# an event it rests on may be cited too (``Evidence``). In a workspace built with a pack older than the first of them (its ``since``), a
# decision reaches the conversation it was taken in through a Timeline row alone: there, that row is still written, and asked for.
DECISION_EVIDENCE = ("Evidence sources", "Evidence meeting", "Evidence")
EVIDENCE_IS = {True: "the source it comes from: Evidence sources (the conversation, the mail, the file) or Evidence meeting",
               False: "Evidence, the Timeline / Evidence row that says when and where"}
DECISION_TWICE = ("%s is a decision, and a decision is written once: a row of Decisions that cites its source itself (Evidence sources, or "
                  "Evidence meeting), with its Scope and its Why. Who acts: the agent, now. The fix: no timeline row for it. An event that "
                  "matters by itself (a vote, an incident, a sending) keeps its row, Action Fact, which the decision may cite as Evidence")


def _cites_itself(register: Optional[dict], binding: dict) -> bool:
    """Whether a decision of this workspace has a relation of its own to its source (``Evidence sources``, packs 3.1.0)."""
    spec = ((register or {}).get("properties") or {}).get(DECISION_EVIDENCE[0]) or {}
    built = _version(binding.get("pack_version"))
    return bool(spec.get("active")) and (not built or built >= _version(spec.get("since")))


# The same under another Action, for a decision the session knows (``session.known_decisions``). Narrow on purpose, since an event refused
# by mistake is lost: the decision's own sentence, about the same entity, with nothing beside it or the words that it was decided.
DECISION_REPEATED = ("%s repeats the decision « %s » (https://app.notion.com/p/%s), and a decision is written once, in Decisions. Who acts: the agent, now. "
                     "The fix: no timeline row for it. If something else happened (a vote, an incident, a sending), its title says what "
                     "happened, not what was decided, and the decision may cite it as Evidence")
# What stands before the sentence, as ``_plain_words`` gives it: « Decision of 12 December: », « Nadia decided that », « il a été décidé de ».
_DECIDED = re.compile(r"^(?:the |la )?decision(?: (?:of|du|de) [^\W_ ]+(?: [^\W_ ]+){0,2})?(?: (?:to|that|que|qu|de|d))?$|^(?:\S+ ){0,4}decided?(?: (?:to|that|que|qu|de|d))?$")
_NOT_DECIDED = re.compile(r"\b(?:not|never|no|nobody|ne|n|pas|jamais|aucune?|personne)\b")


def _plain_words(text: Any) -> str:
    """A sentence's words alone, in any script: no capital, accent nor punctuation."""
    bare = "".join(c for c in unicodedata.normalize("NFKD", str(plain_text(text) or "").lower()) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", bare))


def _tells(title: Any, decision: Any) -> bool:
    """Whether a timeline row's title is that decision's sentence, alone or after the words that it was decided. A row that says more of it
    (postponed, refused, voted by someone) is an event."""
    row, said = _plain_words(title), _plain_words(decision)
    if not said or row == said:
        return bool(said)
    if len(said.split()) < 3 or not row.endswith(" " + said):
        return False
    before = row[:-len(said)].strip()
    return bool(_DECIDED.search(before)) and not _NOT_DECIDED.search(before)


def _decided_twice(db: dict, write: Dict[str, Any], pack: dict, binding: dict, label: str, decisions: Iterable[dict] = ()) -> List[Finding]:
    if not is_memory_archive(db) or not _cites_itself(pack["databases"].get("Decisions"), binding):
        return []
    if _first(write.get("Action")) == "Decision":
        return [Finding(DENY, "write-rule", DECISION_TWICE % _sentence(label))]
    if _first(write.get("Action")) == "Correction":  # it quotes what it corrects
        return []
    entities = timeline_keys(db, write)[1]
    for row in decisions:
        props = row.get("properties") or {}
        if (_first(props.get("Status")) in ("Accepted", "Proposed") and entities & timeline_keys(db, props)[1]
                and _tells(_first(write.get(db["title"])), _first(props.get("Title")))):
            return [Finding(DENY, "write-rule", DECISION_REPEATED % (_sentence(label), plain_text(_first(props.get("Title"))), row.get("page_id")))]
    return []


def cited_ids(db: dict, props: Dict[str, Any]) -> List[str]:
    """The ids a row's relations name, whatever they point at."""
    return [i for p, spec in db["properties"].items() if spec.get("type") == "relation" or spec.get("to")
            for i in (normalize_id(r) for r in _refs(props.get(p))) if i]


def _sensitive_source_findings(op: str, db: dict, pack: dict, write: Dict[str, Any], merged: Dict[str, Any], state: Dict[str, Any],
                               content: str, binding: dict, context: dict, label: str) -> List[Finding]:
    """What a Sensitive record holds, on its way to readers it does not have. The records a row cites are its relations' and, at its
    creation, the links of its text; what they are is what this session read of them, and one it did not read raises nothing. A
    source narrower than the row without being Sensitive raises nothing either: the row of a conversation is private to one person
    by rule, and most rows cite one."""
    levels = pack.get("levels") or {}
    access, mark = levels.get("access_property"), (levels.get("sensitive") or {}).get("property")
    none_value = (levels.get("sensitive") or {}).get("none", "None")
    if not access or not mark or context.get("run") == "import" or _is_empty(merged.get(access)):
        return []
    readers = set(_refs(merged.get(access)))
    cited = cited_ids(db, merged)
    if op == "create":
        cited += [m.group(1).replace("-", "").lower() for m in _UUID.finditer(content or "")]
    elif not (access in write and readers - set(_refs(state.get(access)))):
        before = set(cited_ids(db, state))
        cited = [i for i in cited_ids(db, write) if i not in before]
    row = context.get("row") or (lambda ident: (context.get("pages") or {}).get(ident))
    named = []
    for ident in dict.fromkeys(cited):
        entry = row(ident) or {}
        kept = entry.get("properties") or {}
        value = _first(kept.get(mark))
        source = (pack.get("databases") or {}).get(str(entry.get("database"))) or {}
        if value in (None, "", none_value) or source.get("kind") != "record" or readers <= set(_refs(kept.get(access))):
            continue
        title = plain_text(str(_first(kept.get(source.get("title"))) or "")) or "untitled"
        named.append("« %s » of %s, marked Sensitive (%s)" % (title, entry["database"], value))
    if not named:
        return []
    title = plain_text(str(_first(merged.get(db["title"])) or "")) if db.get("title") else ""
    return [Finding(ASK, "sensitive-source", "WARNING: %s%s of %s will be read by %s, and it cites %s, which they cannot all open. "
                    "What it says of that source reaches them. Confirm only if the person in the loop agrees; otherwise narrow its Access, "
                    "or leave that matter out." % (label, " « %s »" % title if title and title not in label else "", db["name"],
                                                   ", ".join(_who(str(v), binding) for v in _as_list(merged.get(access))), " and ".join(named)))]


def _origins(props: Dict[str, Any], context: dict) -> Tuple[Set[str], List[str]]:
    """(where a decision comes from, the pages of its evidence this session did not read): "chat", or the words that name another
    place. Empty and empty: nothing in the evidence says it (a source given in a row's text alone)."""
    row = context.get("row")
    found: Set[str] = set()
    unread: List[str] = []

    def cited(values: Dict[str, Any]) -> None:
        if not _is_empty(values.get("Evidence meeting")):
            found.add("a meeting")
        if not _is_empty(values.get("Source URL")):
            found.add("a page or a message outside the conversation")
        for source in _refs(values.get("Evidence sources")):
            entry = row(source)
            channel = str(_first(((entry or {}).get("properties") or {}).get(CHAT_SOURCE["property"])) or "")
            if channel:
                found.add("chat" if channel == CHAT_SOURCE["value"] else "a source of Channel %s" % channel)
            elif entry is None or not entry.get("complete", True):
                unread.append(str(source))

    if row is None:
        return found, unread
    cited(props)
    for timeline in _refs(props.get("Evidence")):
        entry = row(timeline)
        values = (entry or {}).get("properties") or {}
        before = len(found) + len(unread)
        cited(values)
        if len(found) + len(unread) == before and (entry is None or not entry.get("complete", True)):
            unread.append(str(timeline))
    return found, unread


def _settled_findings(op: str, db: dict, write: Dict[str, Any], state: Optional[dict], complete: bool, binding: dict, context: dict,
                      label: str, known: Optional[dict] = None, page_id: Optional[str] = None) -> List[Finding]:
    """What a decision needs to become Accepted: who took it and its evidence; at its creation, the person's own word; later, the
    person's yes. The review of an imported row (an empty Status beside Imported status) is a person's work on what the earlier
    system held, and is not held to it."""
    if not (write_rule(db) or {}).get("scoped") or context.get("run") == "import":
        return []
    state = state or {}
    if _first(write.get("Status")) != "Accepted" or _first(state.get("Status")) == "Accepted":
        return []
    if op == "update" and _is_empty(state.get("Status")) and not _is_empty(state.get("Imported status")):
        return []
    merged, built, props = dict(state, **write), _version(binding.get("pack_version")), db["properties"]
    held = [p for p in ("Decided by",) + (("Scope", "Why") if op == "update" else ()) + DECISION_EVIDENCE if p in props and props[p]["active"]
            and (not built or built >= _version(props[p].get("since")))]
    evidence = [p for p in DECISION_EVIDENCE if p in held]
    wanted = [p for p in held if p not in evidence]
    cited = any(not _is_empty(merged.get(p)) for p in evidence)
    unknown = [p for p in (wanted if cited else held) if p not in merged and not complete]
    if unknown:
        return [Finding(DENY, "unseen-row", "the present %s of %s not known in this session, and a decision becomes Accepted only with "
                        "them: fetch the page with notion-fetch, then retry the same update" % (
                            " and ".join(unknown), "%s are" % label if len(unknown) > 1 else "%s is" % label))]
    unscoped = _decision_findings(db, merged, binding, label) if op == "update" else []  # a row left Proposed by a person, or by an earlier tool
    if unscoped:
        return unscoped
    missing = [p for p in wanted if p not in ("Scope", "Why") and _is_empty(merged.get(p))] + ([] if cited or not evidence else ["evidence"])
    if missing:
        return [Finding(DENY, "decision-record", DECISION_RECORD % (_sentence(label), " and ".join("its " + p for p in missing),
                                                                    EVIDENCE_IS[_cites_itself(db, binding)]))]
    if op == "update":
        scope = _first(merged.get("Scope"))
        name, unread = _colleague(merged, binding, context, known, page_id)
        # The person agrees to what goes with it too: each decision it replaces is read before they are asked.
        row, theirs = context.get("row"), []
        if row and _in_a_company(binding) and _hidden(known or {}, [p for p in ("Supersedes",) if p not in write]):
            unread.append(Finding(DENY, "unseen-row", SEEN_IN_PART % (_titled(merged), "Supersedes", "whether it replaces a colleague's decision", page_id)))
        for old in _refs(merged.get("Supersedes")) if row else ():
            entry = row(old)
            if entry is None and _in_a_company(binding):
                unread.append(Finding(DENY, "others-decision", REPLACED_UNREAD % (_titled(merged), old)))
            held = (entry or {}).get("properties")
            who, first = _colleague(held, binding, context, entry, old)
            unread += first
            theirs += ["%s, decided by %s" % (_titled(held), who)] if who else []
        if unread:
            return unread
        return [Finding(ASK, "decision-accepted", DECISION_ACCEPTED % (
            label, " (Scope %s)" % scope if scope else "", ", as decided by %s" % name if name else "", " It replaces %s." % " and ".join(theirs) if theirs else ""))]
    found, unread = _origins(write, context)
    if "chat" in found:
        return []
    if found:
        return [Finding(DENY, "decision-found", DECISION_FOUND % (_sentence(label), " and ".join(sorted(found))))]
    if unread:
        return [Finding(DENY, "unseen-row", DECISION_UNREAD % (label, " and ".join(unread)))]
    return []


# Whose decision it is. One that a colleague took binds the people who rely on it, and nothing tells that colleague when a session changes it: the person
# present is asked, with the colleague's name. Only for another member of the workspace: what a client or a supplier decided is reported by the person who
# deals with them, and a question at each report would no longer be read. A decision of the person's own is never asked about.
SAID_BY = ("Title", "Scope", "Why", "Valid until", "Decided by", "Owner")  # what a decision says, and who says it
OUTSIDE = ("Client contact", "Prospect contact", "Supplier contact", "Partner")  # the Relationship of a person of People who is no colleague
INSIDE = ("Employee",)  # and of one who is, whether their page names a Notion account or not: nobody fills that one but a person, by hand
IN_THEIR_NAME = "Decisions: %s is recorded as decided by %s, not by the person writing. Confirm only if the person present knows that they decided it; else it is written Proposed, and waits"
REPLACES_THEIRS = "Decisions: %s replaces %s, decided by %s. Confirm only if the person present may settle it in their place; else it is written Proposed, and theirs stays in force"
THEIRS_CHANGES = "Decisions: %s, decided by %s, %s. Confirm only if the person present said so of this decision; with no one there it stays as it is"
DECIDER_UNREAD = ("whose decision %s is cannot be told: it names %s, which this session has not read. Who acts: the agent, now. The fix: when the person writing took "
                  "it, its Owner is them (%s); else fetch that page, so that the question to the person names who took it. Then send the same call again")


REPLACED_UNREAD = ("%s replaces https://app.notion.com/p/%s, which this session has not read, so it cannot tell whether a colleague took it. Who acts: the agent, "
                   "now. The fix: fetch it, as each row a write changes, then send the same call again")


SEEN_IN_PART = ("this session saw %s in part, without its %s, so it cannot tell %s: fetch https://app.notion.com/p/%s with notion-fetch, then send the same call again")


def _hidden(entry: dict, names: Iterable[str]) -> List[str]:
    """Those of these properties that nothing this session saw of a row says, not even that they are empty: a query showed it without them. A row it fetched
    whole hides none, nor does one it made, whose create said what it holds."""
    if entry.get("complete", True):
        return []
    held = _normalize_properties(entry.get("properties"))
    return [n for n in names if n not in held and not (entry.get("created") and n not in (entry.get("unsure") or ()))]


def _of_several(binding: dict) -> bool:
    """Whether the session is that of a member who is not the workspace's owner: there are two people at least."""
    return normalize_id(str(binding.get("owner_user_id") or "")) not in (None, normalize_id(str(binding.get("bound_user_id") or "")))


def _in_a_company(binding: dict) -> bool:
    """Whether the workspace may have another member. In the owner's own session nothing says that they are alone, but in a personal one."""
    return _of_several(binding) or str(binding.get("pack") or "") != "personal"


def _same_person(name: str, me: str) -> bool:
    """Whether two names are one person's: the same words, or an initial for a first name (« A. Example », « Alex Example »). Marc is not Marcel."""
    one, other = (_plain_words(re.sub(r"\([^)]*\)", " ", n)).split() for n in (name, me))
    if not one or sorted(one) == sorted(other):
        return bool(one)
    first = lambda a, b: a == b or (min(len(a), len(b)) == 1 and a[0] == b[0])  # noqa: E731
    return len(one) == len(other) > 1 and one[-1] == other[-1] and all(first(a, b) for a, b in zip(one[:-1], other[:-1]))


def decider(props: Optional[dict], binding: dict, context: dict) -> Tuple[str, str, List[str]]:
    """(whose a decision is, their name, the People pages to read when that cannot be told): "mine", "member" (another member of the workspace),
    "outside" (a client, a supplier), "unknown", "nobody". Told by its Owner, a member, then by the page Decided by names: the person's own page is known by its
    Notion account, by the local list (``context["own_pages"]``) or by their name. A company's page to read is asked for in its owner's session too; once read,
    what still cannot be told there (a Relationship ``Other``, or none) is taken for theirs, or for an outsider's: they may be the only member."""
    props, me = _normalize_properties(props), normalize_id(str(binding.get("bound_user_id") or ""))
    owners, pages = set(_refs(props.get("Owner"))), [i for i in (normalize_id(r) for r in _refs(props.get("Decided by"))) if i]
    if not me or not (owners or pages):
        return "nobody", "", []
    shared = _of_several(binding)
    row, own = context.get("row") or (lambda ident: None), set((context.get("own_pages") or (lambda: ()))())
    names, unread, account_of_another, inside, doubtful = [], [], False, False, False
    for page in pages:
        held = _normalize_properties((row(page) or {}).get("properties"))
        account, name = set(_refs(held.get("Notion user"))), plain_text(_first(held.get("Name")) or "")
        if page in own or me in account:
            return "mine", "", []
        if not name:
            unread.append(page)
            continue
        if not account and any(_same_person(n, str(binding.get("bound_user_name") or "")) for n in [name] + re.split(r"[,\n]+", str(_first(held.get("Aliases")) or ""))):
            return "mine", "", []
        names.append(name)
        account_of_another = account_of_another or bool(account)
        inside = inside or _first(held.get("Relationship")) in INSIDE
        doubtful = doubtful or _first(held.get("Relationship")) not in OUTSIDE
    if me in owners and not account_of_another:  # Owner says it, whatever name the person's page has
        return "mine", "", []
    if account_of_another or inside or owners - {me} or (shared and doubtful):
        return "member", " and ".join(names), unread
    return ("unknown", "", unread) if unread and _in_a_company(binding) else ("outside", "", [])


def named(binding: dict, context: dict, props: Dict[str, Any]) -> List[str]:
    """The colleagues a yes to this decision concerns: who took it, and who took the ones it replaces; "" for one nobody can name (an Owner, and no Decided by)."""
    row = context.get("row") or (lambda ident: None)
    every = [props] + [(row(i) or {}).get("properties") for i in _refs(props.get("Supersedes"))]
    return [name for whose, name, _unread in (decider(p, binding, context) for p in every if p) if whose == "member"]


def _colleague(props: Optional[dict], binding: dict, context: dict, entry: Optional[dict] = None, ident: Any = "") -> Tuple[str, List[Finding]]:
    """(the name of the colleague whose decision it is, "" when it is none's; the refusal, when what says whose has to be read first): the page that Decided by names,
    or the decision itself (``entry``, as this session saw it, and its id), when a query showed it without what tells."""
    whose, name, unread = decider(props, binding, context)
    hidden = _hidden(entry or {}, ("Owner", "Decided by")) if whose not in ("mine", "member") and _in_a_company(binding) else []
    if hidden:
        return "", [Finding(DENY, "unseen-row", SEEN_IN_PART % (_titled(props), " nor its ".join(hidden), "whether a colleague took it", ident))]
    if whose in ("member", "unknown") and unread and not name:
        return "", [Finding(DENY, "others-decision", DECIDER_UNREAD % (_titled(props), " and ".join("https://app.notion.com/p/%s" % i for i in unread),
                                                                       person_value(binding.get("bound_user_id"))))]
    return (name or "another member of the workspace") if whose == "member" else "", []


def _titled(props: Optional[dict]) -> str:
    title = plain_text(_first(_normalize_properties(props).get("Title")) or "")
    return "« %s »" % title if title else "a decision"


def _someone_elses(op: str, db: dict, write: Dict[str, Any], state: Optional[dict], known: dict, command: Any, binding: dict, context: dict,
                   page_id: Optional[str]) -> List[Finding]:
    """The question before a session records a decision in a colleague's name, replaces, rejects or rewords one of theirs, or gives it a last day. Accepting one that waits is
    asked in any case (``_settled_findings``), with their name. A row this session made may be corrected: it wrote it a moment ago."""
    if not (write_rule(db) or {}).get("scoped") or context.get("run") == "import" or context.get("proposed") or context.get("row") is None:
        return []
    state, merged = state or {}, dict(state or {}, **write)
    holds, was = _first(merged.get("Status")), _first(state.get("Status"))

    out: List[Finding] = []
    if holds == "Accepted" and op == "create":
        name, out = _colleague(merged, binding, context)
        if name:
            out.append(Finding(ASK, "others-decision", IN_THEIR_NAME % (_titled(merged), name)))
    for old in _refs(write.get("Supersedes")) if holds == "Accepted" and (op == "create" or was == "Accepted") else ():
        entry = context["row"](old)
        if entry is None and _in_a_company(binding):
            out.append(Finding(DENY, "others-decision", REPLACED_UNREAD % (_titled(merged), old)))
        theirs = (entry or {}).get("properties")
        name, unread = _colleague(theirs, binding, context, entry, old)
        out += unread + ([Finding(ASK, "others-decision", REPLACES_THEIRS % (_titled(merged), _titled(theirs), name))] if name else [])
    if op == "update" and was in ("Accepted", "Proposed") and not (known.get("created") and was == "Proposed"):
        ends = str(_first(write.get("Valid until")) or "")[:10]
        reworded = [p for p in SAID_BY if p in write and not _is_empty(state.get(p)) and _reworded(p, state.get(p), write.get(p))]
        what = ("is rejected" if holds == "Rejected" else "no longer holds" if holds == "Superseded" else "holds until %s and no longer" % ends if ends and ends != str(_first(state.get("Valid until")) or "")[:10]
                else "changes (%s)" % ", ".join(reworded) if reworded and was == "Proposed" else "has its text changed" if command in CONTENT_COMMANDS and was == "Proposed" else "")
        unseen = _hidden(known, [p for p in SAID_BY if p in write]) if was == "Proposed" and holds != "Accepted" and not what else []
        if (what or unseen) and not (was == "Accepted" and page_id in (context.get("put") or ())):  # asked with the new row, whose Supersedes names it
            name, unread = _colleague(state, binding, context, dict(known, properties=state), page_id)
            out += unread + ([Finding(ASK, "others-decision", THEIRS_CHANGES % (_titled(state), name, what))] if name and what else [Finding(DENY, "unseen-row", SEEN_IN_PART % (
                _titled(state), " nor its ".join(unseen), "whether this changes what a colleague said", page_id))] if name else [])
    return out


def _reworded(prop: str, old: Any, new: Any) -> bool:
    if prop in ("Decided by", "Owner"):
        return set(_refs(old)) != set(_refs(new))
    was, now = (" ".join(str(plain_text(str(_first(v) or "")) or "").split()) for v in (old, new))
    return not now.startswith(was) if prop == "Why" else was != now  # « Accepted by … on … » is added at the end of its Why


def _waiting_successor(db: dict, write: Dict[str, Any], state: Optional[dict], context: dict, label: str, page_id: Optional[str]) -> List[Finding]:
    """A decision superseded, or given its last day, while every successor this session knows is still Proposed."""
    if not (write_rule(db) or {}).get("scoped") or context.get("run") == "import" or context.get("row") is None:
        return []
    if (_first(write.get("Status")) != "Superseded" and _is_empty(write.get("Valid until"))) or _first((state or {}).get("Status")) != "Accepted":
        return []
    successors = {i for values in (write.get("Superseded by"), (state or {}).get("Superseded by")) for i in (normalize_id(r) for r in _refs(values)) if i}
    successors |= {normalize_id(str(i)) for i in (context.get("superseded_by") or {}).get(page_id) or []}
    known = [(i, _first(((context["row"](i) or {}).get("properties") or {}).get("Status"))) for i in sorted(successors)]
    waiting = [i for i, status in known if status == "Proposed"]
    if not waiting or len(waiting) < len(known):
        return []
    return [Finding(DENY, "decision-waits", DECISION_WAITS % (_sentence(label), ", ".join("https://app.notion.com/p/%s" % i for i in waiting)))]


# ---------------------------------------------------------------------------------------------
# Who wrote a page. What an agent writes stays an agent's, also when it reports the person's words (GBrain's agent_written,
# https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/memory-trust.md), so a session has one value to write. Person is a
# person's own mark, set in Notion on a page they call theirs; an empty one says nothing. No session changes either.
WRITTEN_BY = "Written by"
WIKI_MARK = "Written by: Agent"
_WIKI_MARK = re.compile(r"^[\s>*_-]*Written by[*_]*\s*:[*_]*\s*(Agent|Person|Import)\b", re.IGNORECASE | re.MULTILINE)

MARK_REASON = ("%s was written by this session, so its Written by is Agent, also when it reports a person's words (its source, Author, "
               "Decided by or Holder says whose they are): set Written by to Agent. Person is a person's own mark, set in Notion")
MARK_KEPT = ("the Written by of %s says who made it, and no session changes it: leave it out of the write. Person is a person's own "
             "mark, and an empty one says that nobody said; a person sets or corrects it, in Notion")
WIKI_MARK_REASON = ("a page this session writes under %s says so in its text: end it with the line \"" + WIKI_MARK + "\", under its sources, and "
                    "no other such line (\"Written by: Person\" is a person's own mark)")
WIKI_MARK_PROPERTY = ("%s has the property Written by, which says who wrote it: no line of its text does. Take the line \"Written by: ...\" out of the "
                      "text%s")
WIKI_MARK_SET = (": create the page without it, then set Written by to Agent in the notion-update-page (command update_properties) that sets its Status, "
                 "or in the create itself when the parent is the wiki's data source")
WIKI_MARK_AT_CREATE = ("a page created by the data source of %s takes its properties in the create: send it again with Written by set to Agent among "
                       "them")
WIKI_MARK_FIRST = ("the line \"Written by: Agent\" leaves a wiki page's text only once its property says the same: set Written by to Agent on this page "
                   "first (notion-update-page, command update_properties), then send this edit again")
WIKI_MARK_KEPT = ("the line \"Written by: ...\" of a wiki page says who made it, and a page without one may be a person's: an edit neither "
                  "drops, changes nor adds that line. Leave it as it is")


# What a page says of itself stands in its wiki's properties (packs company 3.0.12, personal 3.0.13): who wrote it, for whom, when
# (Created, which Notion fills), and how finished it is (Status). A plain page has none, so a page is written in a wiki.
WIKI_FIELDS = ("Status", WRITTEN_BY, "Author", "Agent")  # what a session sets on a page it makes there
WIKI_ENTRY = ("Draft", "To validate")
PLAIN_PAGE = ("a page under %s holds no property, so nothing says who wrote it, for whom or how finished it is: a page is written in a wiki, a draft too. %s")
MARK_NOT_HERE = ("no page says who wrote it in its text any more: take the line \"Written by: ...\" out of the text of this new page. In a wiki, its "
                 "properties say it")
WIKI_AT_CREATE = ("a page created by the data source of %s takes its properties in the create: send it again with, among them, %s")
WIKI_ENTERS = ("%s was made by this session, and no person agreed to it yet: its Status enters as Draft (being written) or To validate (complete, "
               "waiting for a person's yes)")
PAGE_ACTIVE = ("%s becomes Active, which says that a person agreed to what it says. Confirm only if the person present said so of this page; with no "
               "one there its Status stays as it is, and the last message gives its link.")


# A person's own page is changed by a suggested edit, which they accept or refuse in Notion
# (https://developers.notion.com/guides/mcp/tools-comments-reference, "Suggest edits"). A page with no mark stays open to a
# direct edit of the sentence concerned: most of them were written by sessions or an import before the mark existed.
OWN_PAGE = ("%s is marked « Written by: Person », a person's own page: its change is proposed, and they accept or refuse it in Notion. "
            "Send each change with notion-create-suggested-edit: the same page_id, old_text copied exactly from the fetch and found once on "
            "the page, new_text (mode insert_before or insert_after adds it beside old_text; property_name for the title). The last "
            "message names each suggestion with the page's link. If Notion answers that its plan has no suggestions, put the change in "
            "a comment (notion-create-comment) and in the last message")
UNMARKED_WHOLE = ("%s does not say that an agent wrote it, so it may be a person's: change the sentence concerned with update_content, never the "
                  "whole text")


def _wiki_marks(text: Any) -> Set[str]:
    """The values of the « Written by » lines of a wiki page's text."""
    return {value.capitalize() for value in _WIKI_MARK.findall(str(text or ""))}


def persons_page(known: dict) -> bool:
    """Whether a page is a person's own: no row of a pack database, and its text, as its fetch showed it, or its wiki's property
    Written by, as a query showed it, says so. A row marked Person (an entity page, a task) is the person's too, but one that
    agents keep up to date."""
    return known.get("pack_row") is False and ("Person" in (known.get("marks") or ()) or known.get("author") == "Person")


def marks_in_properties(binding: dict, pack: dict) -> bool:
    """Whether the workspace was built with a pack whose wikis have the property Written by (``wiki_properties``, its ``since``).
    An older one, or a binding that names no version, is judged as before it."""
    since, built = _version(pack.get("wiki_mark_since")), _version(binding.get("pack_version"))
    return bool(since and built and built >= since)


def fields_in_wikis(binding: dict, pack: dict) -> bool:
    """Whether the workspace was built with a pack whose wikis hold Author, Agent and the Status To validate (the ``since`` of Author):
    there a page is written in a wiki, and no text says who wrote it. An older one is judged as before."""
    since, built = _version(pack.get("wiki_fields_since")), _version(binding.get("pack_version"))
    return bool(since and built and built >= since)


def wiki_field_values(binding: dict, agent_id: Any = None) -> Dict[str, str]:
    """What a session sets on a wiki page it makes, each property with its value in words: Agent only when the binding names the
    registry row of the repository."""
    me = person_value(binding.get("bound_user_id"))
    row = ((binding.get("agents") or {}).get(str(agent_id or "")) or {}).get("page_id")
    found = {"Status": '"Status": "Draft" (being written) or "To validate" (complete, waiting for a person\'s yes)',
             WRITTEN_BY: '"Written by": "Agent"',
             "Author": '"Author": ["%s"], or the person it is written for in that form' % me if me else '"Author": the person it is written for (%s)' % person_form_reason(binding)}
    if row:
        found["Agent"] = '"Agent": ["https://app.notion.com/p/%s"]' % (normalize_id(str(row)) or row)
    return found


def _wiki_address(name: str, binding: dict, pack: dict) -> str:
    """Where the binding records a wiki of the pack: its data source, else its page (not turned into a wiki yet), else ""."""
    entry = wiki_entries(binding).get(name) or ((binding.get("pages") or {}).get("wiki") if name == (pack.get("wiki_places") or {}).get("page") else None)
    entry = entry if isinstance(entry, dict) and not entry.get("left_aside") else {}  # no new page goes in a wiki its admin left aside
    source, page = normalize_id(str(entry.get("data_source_id") or "")), normalize_id(str(entry.get("page_id") or ""))
    return "collection://%s" % _dashes(source) if source else "the page https://app.notion.com/p/%s" % page if page else ""


def _plain_page(parent: dict, where: str, binding: dict, pack: dict, context: dict) -> str:
    """The refusal of a page under an entity's row (``where``), or under an older page that hangs there, naming the wiki its text
    goes to: the one whose roots carry that entity, the private one for a Sensitive row; any of them when the entity is not known."""
    places, entry = pack.get("wiki_places") or {}, context.get("parent_page") or {}
    database = str(entry.get("database") or "") or ("" if entry else str((binding.get("catch_all") or {}).get("database") or ""))
    db = _database_by_name(pack, database) if database else None
    roots, private = places.get("roots") or {}, places.get("private") or ""
    sensitive = not _is_empty(_normalize_properties(entry.get("properties") or {}).get(((pack.get("levels") or {}).get("sensitive") or {}).get("property") or "Sensitive"))
    wiki, relation = roots.get(db["name"], ("", "")) if db else ("", "")
    named = [private] if sensitive and private else [wiki] if wiki else list(dict.fromkeys(w for w, _r in roots.values())) + [places.get("main") or ""]
    found = ["%s (%s)" % (n, _wiki_address(n, binding, pack)) for n in dict.fromkeys(named) if n and _wiki_address(n, binding, pack)]
    if not found:
        return PLAIN_PAGE % (where, "This workspace's binding records no wiki for it%s: leave the page unwritten, and say so in the last message with "
                             "/abrain:doctor, which lists what is missing" % (" (%s)" % ", ".join(n for n in dict.fromkeys(named) if n) if any(named) else ""))
    text = "Create it in the wiki %s" % " or ".join(found)
    if wiki and not (sensitive and private):
        text += (", under the root whose %s is this row: a rows query of the wiki filtered on %s finds it; when there is none, create the root there "
                 "first, with %s set to this row" % (relation, relation, relation))
    if private and not sensitive and _wiki_address(private, binding, pack):
        text += ". A matter fewer people may read goes to %s (%s)" % (private, _wiki_address(private, binding, pack))
    return PLAIN_PAGE % (where, text)


def _under_an_entity(parent: Any, wiki_parent: Optional[str], entity_parent: Optional[str], binding: dict, pack: dict, context: dict) -> Optional[str]:
    """What a new page would hang from when that is an entity's row, or a page known to hang there itself, in no wiki. A page below
    a wiki not turned into a Notion wiki yet looks the same as the second, so none is told while the binding records such a wiki."""
    if not isinstance(parent, dict) or not parent.get("page_id"):
        return None
    if entity_parent or (wiki_parent or "").endswith(" row"):
        return entity_parent or wiki_parent
    entry = context.get("parent_page") or {}
    recorded = [e for e in list(wiki_entries(binding).values()) + [(binding.get("pages") or {}).get("wiki")] if isinstance(e, dict) and e.get("page_id")]
    if (wiki_parent != "a wiki page" or not entry.get("wiki") or entry.get("wiki_source") or entry.get("alone") or entry.get("row_of")
            or any(not e.get("data_source_id") for e in recorded) or not set(marked_wikis(binding, pack)) <= set(entry.get("outside") or ())):
        return None
    return "a page that hangs from an entity's page, in no wiki,"


def _entry_findings(write: Dict[str, Any], binding: dict, context: dict, where: str) -> List[Finding]:
    """What a page created by a wiki's data source says in the create (``WIKI_FIELDS``)."""
    values = wiki_field_values(binding, context.get("agent_id"))
    missing = [n for n in values if _is_empty(write.get(n)) or (n == "Status" and _first(write[n]) not in WIKI_ENTRY)]
    found = [Finding(DENY, "wiki-fields", WIKI_AT_CREATE % (where, "; ".join(values[n] for n in missing)))] if missing else []
    return found + _author_form(write, binding)


def _author_form(write: Dict[str, Any], binding: dict) -> List[Finding]:
    wrong = [str(v) for v in _as_list(write.get("Author")) if not _is_empty(v) and not _PERSON_FORM.match(str(v).strip())]
    return [Finding(DENY, "person-form", "Author does not take %r: write %s" % (wrong[0], person_form_reason(binding)))] if wrong else []


def _maturity_findings(write: Dict[str, Any], known: dict, page_id: Optional[str]) -> List[Finding]:
    """How finished a wiki page is said to be, on an update: Active is a person's yes, asked for once (``confirm.accepted``); a page
    this session made enters as Draft or To validate."""
    if _first(write.get("Status")) != "Active":
        return []
    held = (known.get("fields") or {}).get("Status")
    if held == "Active":
        return []
    title = _page_title(_normalize_properties(known.get("properties") or {}))
    label = "The wiki page%s https://app.notion.com/p/%s" % (" « %s »" % title if title else "", page_id)
    if known.get("created") and not held:
        return [Finding(DENY, "wiki-fields", WIKI_ENTERS % label)]
    return [Finding(ASK, "page-active", PAGE_ACTIVE % label)]


def marked_wikis(binding: dict, pack: dict) -> Dict[str, dict]:
    """{data source id: {"name", "title", "title_property"}} of the wikis whose pages say who wrote them in their property Written by,
    the last two as the build recorded them ("" before it did). Empty in a workspace whose settings name a pack older
    than that property, or none: there the last line of the text says it. A page not turned into a wiki has no property either."""
    if not marks_in_properties(binding, pack):
        return {}
    found: Dict[str, dict] = {}
    for name, entry in list(wiki_entries(binding).items()) + [("wiki", (binding.get("pages") or {}).get("wiki"))]:
        source = normalize_id(str(entry.get("data_source_id") or "")) if isinstance(entry, dict) else None
        if source and source not in found:
            found[source] = {"name": name, "title": str(entry.get("title") or ""), "title_property": str(entry.get("title_property") or "")}
    return found


def named_wiki(known: Optional[dict], binding: dict, pack: dict) -> Optional[str]:
    """The one wiki (``marked_wikis``) that the place of a page, in the words of its fetch, goes through; None when it names none or
    several. Words are no proof, a wiki being renamed at any time: they choose the first wiki to ask, and the rules of a new page, never
    that a page is not a person's."""
    place = " / %s / " % str((known or {}).get("path") or "").strip().casefold()
    found = [i for i, w in marked_wikis(binding, pack).items() if any(t and " / %s / " % t.strip().casefold() in place for t in (w["title"], w["name"]))]
    return found[0] if len(found) == 1 else None


def _may_be_in_a_wiki(ident: Optional[str], binding: dict, pack: dict) -> bool:
    """Whether a page the binding names sits among a wiki's pages (the bootstrap page, « How we use Notion »): named, it could be
    written unread, and its wiki's property may say that it is a person's."""
    named = [e.get("page_id") if isinstance(e, dict) else e for n, e in (binding.get("pages") or {}).items() if n not in ("settings", "wiki")]
    return bool(ident) and marks_in_properties(binding, pack) and ident in {normalize_id(str(i or "")) for i in named}


def _frame_page(ident: Any, binding: dict) -> bool:
    """Whether a page is one of those that hold the brain, in no wiki: its settings page, the page its databases were built under and
    the other containers. The commands write them."""
    ids = [((binding.get("pages") or {}).get("settings") or {}), {"page_id": binding.get("parent_page_id")}, *(binding.get("containers") or {}).values()]
    found = {normalize_id(str((e.get("page_id") if isinstance(e, dict) else e) or "")) for e in ids}
    return bool(ident) and normalize_id(str(ident)) in found - {None}


def author_unknown(known: dict, binding: dict, pack: dict, context: dict, ident: Any = None, ahead: bool = False) -> Optional[str]:
    """Why the session cannot tell whether a page is a person's own, with the query that says it; None when it can. A fetch
    shows no property of a wiki page, nor, below another page, that it is in a wiki at all: a query of the wiki shows both. A page
    this session made is its own; one proved to be in none of the wikis (``session.place_page``) has no such property. ``ahead``: the short form, given before any
    edit is tried."""
    wikis = marked_wikis(binding, pack)
    if not wikis or known.get("pack_row") is not False or known.get("database_read") or known.get("created") or _frame_page(ident, binding):
        return None
    source = known.get("wiki_source")
    if source in wikis:
        if known.get("author") is not None:
            return None
        what, left = "a page of the wiki %s" % wikis[source]["name"], [source]
    elif set(wikis) <= set(known.get("outside") or ()):
        return None
    else:
        elsewhere = known.get("outside") or ()
        named = next((i for i in [named_wiki(known, binding, pack)] if i not in elsewhere), None)
        left = [i for i in sorted(wikis, key=lambda i: i != named) if i not in elsewhere and (i == named or not _not_there(known, (context.get("wikis_read") or {}).get(i)))]
        if not left:
            return None
        what = "a page whose fetch does not say whether it is in a wiki%s" % (" (its place: %s)" % known["path"] if known.get("path") else "")
        source = named
        if named and _not_there(dict(known, exact=""), (context.get("wikis_read") or {}).get(named)):
            return None if ahead else AUTHOR_ASTRAY % (known.get("path"), wikis[named]["name"])
    shown = [WRITTEN_BY, "Status"] if fields_in_wikis(binding, pack) else [WRITTEN_BY]
    queries = [_author_query(i, wikis[i], known, (context.get("wikis_read") or {}).get(i), shown) for i in left]
    if ahead:
        return AUTHOR_AHEAD % ("the wiki it is in" if len(left) == 1 or source else "each of the wikis", ", ".join(queries[:1] if source else queries))
    if source:  # one wiki to ask first
        more = "; when the page is not among its rows, then " + ", ".join(queries[1:]) if queries[1:] else ""
        return AUTHOR_UNKNOWN % (what, "", queries[0] + more, AUTHOR_WHOLE)
    return AUTHOR_UNKNOWN % (what, " for each of its wikis, all in one turn" if queries[1:] else "", ", ".join(queries), AUTHOR_ELSEWHERE + AUTHOR_WHOLE)


def _not_there(known: dict, read: Optional[dict]) -> bool:
    """Whether a reading of a wiki should have returned a page and did not (``session._follow_reading``): the whole wiki, begun after
    the session first read the page; or the page's title, asked for since its last fetch gave it."""
    read, title = read or {}, known.get("exact")
    asked = (read.get("titles") or {}).get(title) if title else None
    return bool((known.get("seen") and known["seen"] < (read.get("whole") or 0)) or (asked and known.get("fetched") and known["fetched"] < asked))


_EXACT_TITLE = re.compile(r"[^\W_]+(?:[ ,.'’:()-]+[^\W_]+)*[.)?!]?")


def exact_title(title: Any) -> str:
    """A title as its fetch gives it, when a filter on it cannot miss the page: words and plain punctuation, no markup, mention or
    escape; "" otherwise."""
    title = title if isinstance(title, str) else ""
    return title if _EXACT_TITLE.fullmatch(title) and "  " not in title else ""


AUTHOR_UNKNOWN = ("is %s, and whether a person wrote it stands in the property Written by, which its fetch does not show. Send "
                  "notion-query-data-sources%s with %s, then this call again. %s")
AUTHOR_AHEAD = ("before the first edit of its text or title, who wrote it, which its fetch does not show, is asked of %s: notion-query-data-sources with %s")
AUTHOR_ASTRAY = ("sits, says its fetch, in « %s », which names the wiki %s, and the rows of that wiki read since do not hold it: whether a person wrote it "
                 "is not known. Fetch the page or row just above it, or propose the change (notion-create-suggested-edit)")
AUTHOR_WHOLE = ("When has_more is true, rows mode gives no next page: notion-fetch the wiki's page, then query one of its tables that has no filter, in mode view, "
                "page_size 100, the same filter_properties, start_cursor its next_cursor until has_more is false. A change can also be proposed "
                "without it (notion-create-suggested-edit)")
AUTHOR_ELSEWHERE = "Under an entity's row or another page that is in no wiki, a fetch of the page or row just above it is enough instead. "


def _dashes(ident: str) -> str:
    return "-".join((ident[:8], ident[8:12], ident[12:16], ident[16:20], ident[20:]))


def _author_query(source: str, wiki: dict, known: dict, read: Optional[dict] = None, shown: Iterable[str] = (WRITTEN_BY,)) -> str:
    """The exact argument of the query that returns a page's Written by: rows mode, since SQL is refused on a wiki, filtered on
    the page's title when the wiki's title property is known (it takes the workspace's language), unless that was asked already."""
    data: Dict[str, Any] = {"mode": "rows", "data_source_url": "collection://%s" % _dashes(source), "filter_properties": list(shown), "limit": 100}
    title = str(plain_text(_first(_normalize_properties(known.get("properties") or {}).get("title"))) or "").strip()
    if wiki.get("title_property") and title and title not in ((read or {}).get("titles") or {}):
        data["filter"] = {"type": "group", "operator": "and", "filters": [{
            "type": "property", "property": wiki["title_property"], "propertyType": "title", "operator": "string_contains", "value": {"type": "exact", "value": title}}]}
    return json.dumps({"data": data}, ensure_ascii=False)


def suggested_update(tool_input: dict) -> dict:
    """The notion-update-page call a suggested edit becomes once accepted, for the same checks to judge both."""
    old, new = str(tool_input.get("old_text") or ""), str(tool_input.get("new_text") or "")
    if tool_input.get("property_name"):
        return {"page_id": tool_input.get("page_id"), "command": "update_properties", "properties": {str(tool_input["property_name"]): new}}
    if tool_input.get("mode") in ("insert_before", "insert_after"):
        new = "\n".join([new, old] if tool_input["mode"] == "insert_before" else [old, new])
    return {"page_id": tool_input.get("page_id"), "command": "update_content", "content_updates": [{"old_str": old, "new_str": new}]}


def _mark_findings(op: str, db: dict, write: Dict[str, Any], binding: dict, context: dict, label: str,
                   state: Optional[dict] = None, known: Optional[dict] = None) -> List[Finding]:
    """A row or entity page a session creates carries Written by Agent, and names its agent when the binding knows the
    registry row; the mark then stays. A workspace built with a pack older than the property (its ``since``) has none yet:
    a create that leaves it out goes through."""
    spec = db["properties"].get(WRITTEN_BY)
    if spec is None or not spec["active"] or context.get("run") == "import":
        return []
    value = _first(write.get(WRITTEN_BY))
    if op == "update":
        if WRITTEN_BY not in write:
            return []
        own = (known or {}).get("created") or _first((state or {}).get(WRITTEN_BY)) == "Agent"
        return [] if own and value == "Agent" else [Finding(DENY, "written-by", MARK_KEPT % label)]
    built = _version(binding.get("pack_version"))
    if _is_empty(value) and built and built < _version(spec.get("since")):
        return []
    if value != "Agent":
        return [Finding(DENY, "written-by", MARK_REASON % _sentence(label))]
    agent_id = context.get("agent_id") or ""
    row = (binding.get("agents") or {}).get(agent_id)
    agent = db["properties"].get("Agent")
    if row is not None and agent and agent["active"] and _is_empty(write.get("Agent")):
        return [Finding(DENY, "written-by", "%s was written by agent %s, which has a row in the Agents registry: set Agent to that row%s" % (
            _sentence(label), agent_id, ", %s" % row["page_id"] if row.get("page_id") else ""))]
    return []


# ---------------------------------------------------------------------------------------------
# The compiled truth's size: 2,048 bytes of the section's text in the hosted fetch's Markdown,
# measured as the text under the heading, stripped, its links' addresses left out, in UTF-8 bytes,
# ending at the next heading, at a line that opens a block tag, or at the template's evidence line.

COMPILED_TRUTH_DEFAULT = {"heading": "Compiled truth", "max_bytes": 2048, "headings": ["Compiled truth", "① Current state"], "evidence_line": ""}
_MD_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*$")
# The tags that stand inside a line. Notion's present Markdown writes a date ``<date start="…" />`` and a link's preview ``<link-preview …/>``, where the
# earlier one wrote ``<mention-date>`` (https://developers.notion.com/guides/data-apis/migrate-to-notion-flavored-markdown).
_BLOCK_TAG = re.compile(r"^\s*<(?!/?(?:empty-block|mention(?:-[a-z]+)?|date|link-preview|br|span|a|b|i|u|s|code|em|strong)\b)", re.I)


def _same_words(a: Any, b: Any) -> bool:
    return " ".join(str(plain_text(a) or "").replace("*", "").split()).casefold() == " ".join(str(b or "").split()).casefold()


def compiled_truth_text(markdown: Any, pack: Optional[dict] = None) -> Optional[str]:
    """The text of the compiled truth a Markdown text holds (the pack's heading, or « ① Current state » on a hub not
    relabelled yet), stripped; None when it holds no such heading."""
    spec = (pack or {}).get("compiled_truth") or COMPILED_TRUTH_DEFAULT
    evidence = str(spec.get("evidence_line") or "").strip()
    lines = str(markdown or "").split("\n")
    for at, line in enumerate(lines):
        found = _MD_HEADING.match(line)
        if not found or not any(_same_words(found.group(2), h) for h in spec.get("headings") or [spec["heading"]]):
            continue
        out = []
        for nxt in lines[at + 1:]:
            if _MD_HEADING.match(nxt) or _BLOCK_TAG.match(nxt) or (evidence and nxt.strip() == evidence):
                break
            out.append(nxt)
        return "\n".join(out).strip()
    return None


def compiled_truth_aim(cap: Any) -> int:
    """What a rewrite aims at, 1,700 bytes of 2,048: a session cannot count bytes, and a text written up to the limit was
    refused, then sent again. A target only: the guard refuses at the limit, and nothing is cut from what fits."""
    return int(cap) * 5 // 6 // 100 * 100


_LINK_ADDRESS = re.compile(r"\]\(https?://[^\s()]*\)")


def compiled_truth_bytes(text: Any) -> int:
    """The size a reader sees: a link counts for its words, not for its address, since each value links the row it comes from
    (0.7.0) and some sixty bytes of address a value would take a third of the text."""
    return len(_LINK_ADDRESS.sub("]", str(text or "")).strip().encode("utf-8"))


def apply_to_compiled_truth(current: Optional[str], tool_input: dict, pack: Optional[dict] = None) -> Optional[str]:
    """The compiled truth an update_content leaves, from the text the session read (``current``): an update whose new text
    holds the heading gives it whole; one whose old text sits inside it is applied there; None when neither tells."""
    if tool_input.get("command") != "update_content":
        return None
    result, changed = current, False
    for update in tool_input.get("content_updates") or []:
        old, new = str((update or {}).get("old_str") or ""), str((update or {}).get("new_str") or "")
        whole = compiled_truth_text(new, pack)
        if whole is not None:
            result, changed = whole, True
        elif isinstance(result, str) and old.strip() and old.strip() in result:
            result, changed = result.replace(old.strip(), new.strip(), 1), True
    return result if changed else None


def _compiled_truth_findings(tool_input: dict, pack: dict, known: Optional[dict], label: str, content: Optional[str] = None) -> List[Finding]:
    spec = pack.get("compiled_truth")
    if not spec:
        return []
    texts: List[str] = []
    if content is not None:
        found = compiled_truth_text(content, pack)
        if found is not None:
            texts.append(found)
    elif tool_input.get("command") == "insert_content":
        found = compiled_truth_text(tool_input.get("content"), pack)
        if found is not None:
            texts.append(found)
    elif tool_input.get("command") == "update_content":
        found = apply_to_compiled_truth((known or {}).get("compiled_truth"), tool_input, pack)
        if found is not None:
            texts.append(found)
    if tool_input.get("command") == "update_content" and content is None:
        evidence = str(spec.get("evidence_line") or "").strip()
        for update in tool_input.get("content_updates") or []:
            old, new = str((update or {}).get("old_str") or ""), str((update or {}).get("new_str") or "")
            dropped = [line.strip() for line in old.split("\n") if line.strip() and (_BLOCK_TAG.match(line) or (evidence and line.strip() == evidence))
                       and line.strip() not in new]
            if dropped:
                return [Finding(DENY, "template-block", "%s: this edit's old text holds a block the new text drops (%s): the Log evidence button, its "
                                "line and the views follow the compiled truth's text and are the template's, made in the app. The old text ends "
                                "where the compiled truth's text ends, before the first block" % (label, dropped[0][:60]))]
    cap = int(spec["max_bytes"])
    over = [compiled_truth_bytes(t) for t in texts if compiled_truth_bytes(t) > cap]
    if not over:
        return []
    return [Finding(DENY, "compiled-truth-size", "%s's compiled truth would hold %d bytes of text, over its %d: cut at least %d bytes. It says "
                    "where the entity stands today in plain Markdown, one screen at most, and the detail goes to its wiki page, linked "
                    "from it. Aim at %d: detail goes, an exception or a condition stays. Rewrite it as one section: old_str its heading and "
                    "its whole text, new_str the heading and the new text" % (label, max(over), cap, max(over) - cap, compiled_truth_aim(cap)))]


HISTORY_MARKS = (" · source: ", " · by: ")  # the fixed words of a ④ line after its first part (packs: page_structure.history_line); one form only


# ---------------------------------------------------------------------------------------------
# History pages (the bound on an entity page). An entity's ④ lines go on plain child pages of its row,
# titled by the pack (« History — {entity} ({n}) »), at most ``max_lines`` lines each, appended
# at the end and never edited; the next line past the cap opens page n + 1 under the entity, which
# lands at the entity page's end, under ④. The ④ heading of the entity page lists them.

_BREAK = re.compile(r"<br\s*/?>|\n", re.IGNORECASE)
_EMPTY_BLOCK = re.compile(r"^<empty-block\s*/?>$", re.IGNORECASE)
def history_page(pack: dict) -> Optional[dict]:
    """``{"title", "max_lines"}`` of the history pages a pack declares (resolved or not), or None."""
    if "history_page" in pack:
        return pack.get("history_page")
    return _history_page_spec(pack)


def _history_shape(pack: dict) -> "re.Pattern":
    """The shape a title must have to be held as a history page's: the pack's whole title, its em dash
    and its number in parentheses both required (« History — <entity> (<n>) »), case and spaces read
    leniently (spaces collapsed; the em dash with or without spaces around it). Another dash, a title
    with no number, or text after the number is not that shape: « History — early days » and
    « History - early days » are a knowledge or wiki page's titles."""
    pattern = re.escape(" ".join(history_page(pack)["title"].split()))
    pattern = pattern.replace(re.escape(" \u2014 "), r"\s*\u2014\s*").replace(re.escape(" "), r"\s+")
    pattern = pattern.replace(re.escape("{entity}"), r"(?P<entity>\S.*?)").replace(re.escape("{n}"), r"(?P<n>[1-9]\d*)")
    return re.compile("^%s$" % pattern, re.IGNORECASE)


def is_history_title(title: Any, pack: dict) -> bool:
    """Whether a page's title is a history page's: the shape of the pack's whole history title
    (``_history_shape``). A title of that shape not written exactly as the pack gives it (another case,
    other spaces) is still held as a history page, the stricter side, and a create under an entity is
    then refused with the exact form (``_history_form``). False when the pack declares none. The prefix alone does not count: it
    would hold « History — early days » as a history page."""
    spec = history_page(pack)
    if not spec or not isinstance(title, str) or not title.strip():
        return False
    return bool(_history_shape(pack).match(" ".join(str(plain_text(title) or "").split())))


def _history_form(pack: dict) -> "re.Pattern":
    """The exact form a new history page's title takes: the pack's title, any entity's name, a number from 1."""
    pattern = re.escape(history_page(pack)["title"])
    pattern = pattern.replace(re.escape("{entity}"), r"(?P<entity>\S.*?)").replace(re.escape("{n}"), r"(?P<n>[1-9]\d*)")
    return re.compile("^%s$" % pattern)


def _history_title_shown(pack: dict, entity: str = "[the entity's name]", n: Any = "n") -> str:
    return history_page(pack)["title"].replace("{entity}", str(entity)).replace("{n}", str(n))


def _history_pieces(text: Any) -> List[str]:
    """The lines of a text as a history page holds them: one per paragraph, lines joined with
    ``<br>`` counted one by one, blank lines and empty blocks left out."""
    pieces = [piece.strip() for piece in _BREAK.split(str(text or ""))]
    return [piece for piece in pieces if piece and not _EMPTY_BLOCK.match(piece)]


def history_line_count(text: Any) -> int:
    """How many ④ lines a text holds (``HISTORY_LINE``), however they are joined."""
    return sum(1 for piece in _history_pieces(text) if HISTORY_LINE.match(piece))


def history_page_lines(text: Any) -> int:
    """How many lines a history page's fetched text holds toward its cap: every paragraph that is
    not blank, a line in another form included, so that the count never runs low."""
    return len(_history_pieces(text))


def _history_like_count(text: Any) -> int:
    """The ④ lines of a text, a line without its date counted by its fixed words (``HISTORY_MARKS``),
    as ``history-line-edit`` reads an old text."""
    return sum(1 for piece in _history_pieces(text) if HISTORY_LINE.match(piece) or any(mark in piece for mark in HISTORY_MARKS))


def _only_history_lines(text: Any) -> bool:
    return all(HISTORY_LINE.match(piece) for piece in _history_pieces(text))


def _page_title(write: Dict[str, Any]) -> Optional[str]:
    """The title a create or an update gives a page that is no row: its ``title`` property."""
    for key, value in (write or {}).items():
        if str(key).casefold() == "title":
            first = _first(value)
            return None if first is None else str(plain_text(first))
    return None


def _history_label(known: dict, tool_input: dict) -> str:
    title = _first((known.get("properties") or {}).get("title"))
    return "the history page « %s »" % plain_text(title) if title else "the history page %s" % (tool_input.get("page_id") or "?")


def _history_how(pack: dict) -> str:
    spec = history_page(pack)
    return ("its ④ lines go on its history pages, plain child pages « %s » of at most %d lines each, appended and never edited. Fetch the "
            "latest one (the last listed under ④) and append the line with insert_content, position {\"type\": \"end\"}; when it holds %d "
            "lines, or the entity has none, open the next one with notion-create-pages: parent this entity's row page (page_id), that title "
            "with the next number (1 for the first), and the line as its content" % (_history_title_shown(pack), spec["max_lines"], spec["max_lines"]))


_TO_THE_TIMELINE = ("what happened goes to a Timeline / Evidence row linked to the entity, with its detail and source (abrain:ingest), "
                    "and the page stays as it is")
HISTORY_ONLY_INSERT = "%s is an older history page of an entity, kept as a record: " + _TO_THE_TIMELINE
HISTORY_PAGE_EDIT = ("%s is an older history page of an entity, kept as it was written: a wrong line there is corrected by a Timeline / Evidence "
                     "row, Action Correction, linked to the entity (abrain:ingest), and the page stays as it is")
HISTORY_UNREAD = "%s is an older history page of an entity that this session has not read: " + _TO_THE_TIMELINE
HISTORY_FULL = "%s holds %d lines, its cap being %d: " + _TO_THE_TIMELINE
HISTORY_TITLE_REASON = ("« %s » has the form of an older entity's history page title: a wiki page takes another title, and what happened goes to "
                        "a Timeline / Evidence row (abrain:ingest)")


def _entity_parent(parent: Any, binding: dict, pack: dict, context: dict) -> Optional[str]:
    """The entity's row a page is created under: an entity row the session has read
    (``context["parent_page"]``), or the catch-all row the binding names, read or not."""
    if not isinstance(parent, dict) or not parent.get("page_id"):
        return None
    entry = context.get("parent_page") or {}
    db = _database_by_name(pack, entry.get("database")) if entry.get("database") else None
    if db is not None and db["kind"] == "entity":
        return "the %s row" % db["name"]
    catch = binding.get("catch_all") or {}
    ident = normalize_id(str(parent["page_id"]))
    if ident and ident == normalize_id(str(catch.get("page_id") or "")):
        catch_db = _database_by_name(pack, catch.get("database"))
        if catch_db is not None and catch_db["kind"] == "entity":
            return "the catch-all row %s" % (catch.get("row") or catch["page_id"])
    return None


def _history_create_findings(title: Optional[str], content: str, pack: dict, where: str) -> List[Finding]:
    """A history page made under an entity's row needs no Sources section; its title has
    the pack's form and its content is ④ lines only, at most ``max_lines`` of them."""
    spec = history_page(pack)
    findings: List[Finding] = []
    if pack.get("compiled_truth"):  # what happened goes to the timeline: no new history page is taught
        shown = "« %s » is an older history page's title, under %s: " % (title, where)
        if not _history_form(pack).match(" ".join(str(title or "").split())) or not _only_history_lines(content):
            findings.append(Finding(DENY, "history-page", shown + _TO_THE_TIMELINE))
        if history_line_count(content) > spec["max_lines"]:
            findings.append(Finding(DENY, "history-page-full", shown + _TO_THE_TIMELINE))
        return findings
    if not _history_form(pack).match(" ".join(str(title or "").split())):
        findings.append(Finding(DENY, "history-page", "a history page under %s is titled « %s », with the entity's name as its row gives it "
                                "and the page's number: « %s » is not of that form" % (where, _history_title_shown(pack), title)))
    if not _only_history_lines(content):
        findings.append(Finding(DENY, "history-page", "a history page under %s holds ④ lines only, each in the dated ④ line form "
                                "(DD-MM-YYYY · what changed: before → after · source: … · by: …): no heading, no other text, no Sources section" % where))
    count = history_line_count(content)
    if count > spec["max_lines"]:
        findings.append(Finding(DENY, "history-page-full", "a history page takes at most %d lines, and this one would be made with %d: put the "
                                "lines past %d on the next page, « %s »" % (spec["max_lines"], count, spec["max_lines"], _history_title_shown(pack, n="n + 1"))))
    return findings


def _history_page_update_findings(tool_input: dict, known: dict, pack: dict) -> List[Finding]:
    """On a history page, insert_content of ④ lines at its end, and no more
    lines than its pack's ``max_lines`` in all, counted from what the session read of it."""
    spec = history_page(pack) or {"max_lines": 50}
    label = _history_label(known, tool_input)
    command = tool_input.get("command")
    if tool_input.get("is_skill") is True:  # a history page made a Skill could be rewritten whole by notion-upload-skill
        return [Finding(DENY, "entity-target", "%s is an older history page: is_skill would make it a Notion Skill, which notion-upload-skill "
                        "then rewrites whole; leave is_skill out, and the page stays as it is" % label)]
    if command in ("replace_content", "update_content"):
        return [Finding(DENY, "history-line-edit", HISTORY_PAGE_EDIT % label)]
    if command != "insert_content":
        return [Finding(DENY, "history-page", HISTORY_ONLY_INSERT % label)]
    findings: List[Finding] = []
    position = tool_input.get("position")
    content = tool_input.get("content") or ""
    if not (isinstance(position, dict) and position.get("type") == "end") or not _history_pieces(content) or not _only_history_lines(content):
        findings.append(Finding(DENY, "history-page", HISTORY_ONLY_INSERT % label))
    count = known.get("history_lines")
    adding = history_line_count(content)
    if not isinstance(count, int) or isinstance(count, bool):
        findings.append(Finding(DENY, "history-page-full", HISTORY_UNREAD % label))
    elif count + adding > spec["max_lines"]:
        findings.append(Finding(DENY, "history-page-full", HISTORY_FULL % (label, count, spec["max_lines"])))
    return findings


def _entity_page_findings(tool_input: dict, label: str, pack: Optional[dict] = None) -> List[Finding]:
    """An entity's row page (an entity database's row) keeps its ① and ④ structure: no whole rewrite,
    no edit of a ④ line (best effort: a dated line, or a part of one that holds its fixed words
    « · source: » or « · by: », in the old text of a targeted edit; a fragment of a line's
    values alone is not seen, the cache holding no page text). Where the pack declares history
    pages, no new ④ line on the page itself: an insert that holds one, or a targeted edit
    whose new text holds more of them than its old text (a line without its date is seen by its fixed words).
    And the commands and flags of notion-update-page that would change ① or ④ out of the guard's sight:
    apply_template (another page's text appended, under ④), is_skill (the page made a Skill, which
    notion-upload-skill rewrites whole) and allow_deleting_content (a history page, a child of the page, deleted)."""
    command = tool_input.get("command")
    held = []
    if command == "apply_template":
        held.append(Finding(DENY, "entity-target", ENTITY_TEMPLATE_REASON % label))
    if tool_input.get("is_skill") is True:
        held.append(Finding(DENY, "entity-target", "%s is an entity page: is_skill would make it a Notion Skill, which "
                            "notion-upload-skill then rewrites whole; leave is_skill out, and the entity page stays what it is" % label))
    if tool_input.get("allow_deleting_content") is True and command in ("replace_content", "update_content"):
        held.append(Finding(DENY, "entity-target", "%s is an entity page: allow_deleting_content would delete the child pages the "
                            "new text leaves out, with no Timeline / Evidence row saying so. Leave allow_deleting_content out and rewrite "
                            "the compiled truth alone with update_content; a page that leaves is retired (reference/knowledge.md, \"Retiring a page\")" % label))
    if held:
        return held
    if command == "replace_content":
        return [Finding(DENY, "subject-page-rewrite", REWRITE_REASON % label)]
    if command == "update_content":
        for update in tool_input.get("content_updates") or []:
            old = str((update or {}).get("old_str") or "")
            if any(HISTORY_LINE.match(line) for line in old.splitlines()) or any(mark in old for mark in HISTORY_MARKS):
                return [Finding(DENY, "history-line-edit", HISTORY_REASON)]
    if pack is None or not history_page(pack):
        return []
    added = False
    if command == "insert_content":
        added = _history_like_count(tool_input.get("content")) > 0
    elif command == "update_content":
        added = any(_history_like_count((u or {}).get("new_str")) > _history_like_count((u or {}).get("old_str"))
                    for u in tool_input.get("content_updates") or [])
    if added:
        how = ("what happened goes to a Timeline / Evidence row linked to it, with its detail and source (abrain:ingest)" if pack.get("compiled_truth")
               else _history_how(pack))
        return [Finding(DENY, "history-on-subject-page", "%s is an entity page, and no new dated line goes on it (the lines already there "
                        "stay as they are): %s" % (label, how))]
    return []


def _create_pages(connection: str, tool_input: dict, binding: dict, bindings: Dict[str, dict], pack: dict,
                  context: dict) -> List[Finding]:
    findings: List[Finding] = []
    parent = tool_input.get("parent")
    pages = tool_input.get("pages") or []
    db = None
    if isinstance(parent, dict) and parent.get("page_id"):
        stub = _stub_seen(context, normalize_id(str(parent["page_id"])))
        if stub is not None and stub.get("wording") == "shortened":  # a page made under it lands in its text, which was not shown
            return [Finding(DENY, "stub-page", STUB_SHORT_REASON % (
                _page_named(context.get("parent_page") or {}, pack, {"page_id": parent["page_id"]}), stub.get("size") or "over the limit"))]
    if parent == "memory":
        # The tool's own parent "memory" ("Pass "memory" to save a personal memory"; Notion's guidance
        # notion://docs/memory): the person's native memory, the place abrain:remember writes.
        # Allowed; the pages' secret check below still applies, and the agent's own
        # registry row (enabled or not) is still read at the end.
        pass
    elif tool_input.get("creation_mode") == "draft" or parent in (None, "", {}):
        findings.append(Finding(DENY, "no-parent", "a page created with no named parent is a private page outside the workspace's databases: name the database or page it belongs to"))
    elif not isinstance(parent, dict) or not any(parent.get(k) for k in PARENT_KEYS):
        # A parent such as {"data_source_url": ...} names none that Notion
        # reads: judged as no parent rather than let through.
        findings.append(Finding(DENY, "no-parent", "the parent names no %s, so the page would have no named parent: name the database or page it belongs to, "
                                "as {\"type\": \"data_source_id\", \"data_source_id\": \"<its id>\"}" % ", ".join(PARENT_KEYS)))
    elif isinstance(parent, dict):
        raw = parent.get("data_source_id") or parent.get("database_id")
        if raw:
            ident = normalize_id(str(raw)) or str(raw)
            name, kind = _target_in_binding(binding, ident)
            if name is None:
                owner = next((c for c, b in bindings.items() if c != connection and ident in _binding_ids(b)), None)
                if owner:
                    findings.append(Finding(DENY, "wrong-connection", "this data source is the %s workspace's (%s): write it through %s" % (owner, _binding_ids(bindings[owner])[ident], owner)))
                else:
                    findings.append(Finding(DENY, "wrong-connection", "this data source is not in the binding of %s: name a database of this workspace, or run /abrain:connect if it is new" % connection))
            elif kind == "database":
                db = _database_by_name(pack, name)
                if db is None and name in (pack.get("emptied") or {}):
                    if context.get("run") != "import":
                        findings.append(Finding(DENY, "emptied-database", _emptied_reason(pack, name)))
                elif db is None:
                    findings.append(Finding(DENY, "wrong-connection", "the binding of %s names a database %s that the %s pack does not declare; run /abrain:doctor" % (connection, name, pack["name"])))
                elif not db["active"]:
                    findings.append(Finding(DENY, "module-off", module_off_reason("the %s database" % name, db["module"])))
                    db = None
                elif is_memory_archive(db) and write_rule(db) is None and context.get("run") != "import":
                    findings.append(Finding(DENY, "memory-archive", MEMORY_ARCHIVE_REASON))  # a pack before 3.0.0: the archive took no row
            else:
                page = pack["pages"].get(name)
                if page and page["module"] not in {"core"} | set(pack["modules_on"]):
                    findings.append(Finding(DENY, "module-off", module_off_reason("the %s page" % name, page["module"])))
    wiki_parent = _wiki_parent(parent, binding, pack, context) if db is None else None
    source = _marked_parent(parent, binding, pack, context) if wiki_parent else None
    marks_leave = marks_in_properties(binding, pack) and context.get("run") != "import"
    entity_parent = _entity_parent(parent, binding, pack, context) if db is None and history_page(pack) else None
    fields = fields_in_wikis(binding, pack) and context.get("run") != "import"
    hangs = _under_an_entity(parent, wiki_parent, entity_parent, binding, pack, context) if fields and db is None and not source else None
    under_history = bool(db is None and isinstance(parent, dict) and parent.get("page_id") and (context.get("parent_page") or {}).get("history"))
    sent_before: List[dict] = []  # the timeline rows sent earlier in this call
    if (db is None and wiki_parent is None and isinstance(parent, dict) and parent.get("page_id")
            and context.get("parent_seen") is False):
        # The guard knows what a page is part of from what the session read. A parent it never
        # read could be an entity's row or a wiki page: the write is refused, not let through.
        findings.append(Finding(DENY, "unseen-parent", UNSEEN_PARENT % parent["page_id"]))
    for page in pages:
        if not isinstance(page, dict):
            continue
        write = _normalize_properties(page.get("properties"), db["title"] if db else None)
        content = page.get("content") or ""
        findings.extend(_secret_findings(write, content, db))
        title = _page_title(write) if db is None else None
        if under_history:
            findings.append(Finding(DENY, "history-page", HISTORY_ONLY_INSERT % _history_label(context.get("parent_page") or {}, {"page_id": parent.get("page_id")})))
        elif is_history_title(title, pack) and entity_parent and not page.get("as_template"):
            findings.extend(_history_create_findings(title, content, pack, entity_parent))
        elif is_history_title(title, pack) and wiki_parent:
            findings.append(Finding(DENY, "history-title", HISTORY_TITLE_REASON % title))
        elif hangs and not page.get("as_template"):
            findings.append(Finding(DENY, "plain-page", _plain_page(parent, hangs, binding, pack, context)))
        elif wiki_parent and not page.get("as_template"):
            findings.extend(_wiki_findings(content, pack, wiki_parent, context, in_property=bool(source), line=set() if fields else {"Agent"}))
            if source and fields and (parent.get("data_source_id") or parent.get("database_id")) and _first(write.get(WRITTEN_BY)) in (None, "", "Agent"):
                findings.extend(_entry_findings(write, binding, context, wiki_parent))
            elif source and context.get("run") != "import":
                value = _first(write.get(WRITTEN_BY))
                if not _is_empty(value) and value != "Agent":
                    findings.append(Finding(DENY, "written-by", MARK_REASON % "This page"))
                elif _is_empty(value) and (parent.get("data_source_id") or parent.get("database_id")):
                    findings.append(Finding(DENY, "written-by", WIKI_MARK_AT_CREATE % wiki_parent))
        elif fields and db is None and parent != "memory" and not page.get("as_template") and _wiki_marks(content):
            findings.append(Finding(DENY, "written-by", MARK_NOT_HERE))
        level = None
        access = None
        if db is not None:
            # A template itself is not held to the required fields. A row made from a template is,
            # in a database that names its source (Memory): the guard cannot see what a template fills.
            skip = bool(page.get("as_template") or (page.get("template_id") and not db.get("source")))
            findings.extend(_row_findings(op="create", db=db, pack=pack, binding=binding, write=write, content=content,
                                          state=None, complete=True, context=context, skip_required=skip,
                                          page_label="this new row"))
            if marks_leave and not page.get("as_template"):
                findings.extend(_row_line_findings({"command": "replace_content", "new_str": content}, db, "this new row"))
            if not page.get("as_template"):
                findings.extend(_mark_findings("create", db, write, binding, context, "this new %s" % ("entity page" if db["kind"] == "entity" else "row")))
                findings.extend(_write_rule_findings(op="create", db=db, write=write, state=None, complete=True, tool_input=tool_input,
                                                     context=context, label="this new row"))
                findings.extend(_digest_findings("create", db, write, context, "this new row"))
                if write_rule(db) and context.get("run") != "import":
                    # This session's rows of that database, then the rows sent before this one in the same call.
                    earlier = [r for r in context.get("created_rows") or [] if r.get("database") in [db["name"]] + list(db.get("formerly") or [])]
                    named = plain_text(_first(write.get(db["title"])) or "")
                    label = "the new row « %s »" % named if named else "this new row"
                    # A decision told again gets its own fix alone, and is no row to merge into.
                    twice = _decided_twice(db, write, pack, binding, label, context.get("decisions") or ())
                    findings.extend(twice or _one_row_findings(db, write, earlier + sent_before, label, context.get("chat_sources") or (),
                                                               _cites_itself(pack["databases"].get("Decisions"), binding)))
                    findings.extend(_unsourced_findings(db, write, content, binding, label))
                    findings.extend(_decision_findings(db, write, binding, label))
                    settled = _settled_findings("create", db, write, None, True, binding, context, label)
                    findings.extend(settled or _someone_elses("create", db, write, None, {}, None, binding, context, None))
                    if not twice:
                        sent_before.append({"page_id": None, "database": db["name"], "properties": write})
            if db["kind"] == "entity" and context.get("run") != "import":
                findings.extend(_compiled_truth_findings(tool_input, pack, None, "this new entity page", content=content))
            access_prop = (pack.get("levels") or {}).get("access_property")
            if access_prop and access_prop in write:
                access = write[access_prop]
                level = level_of(access, binding)
        findings.extend(_agent_findings(context, binding, pack, db, level, connection, access))
    if not pages:
        findings.extend(_agent_findings(context, binding, pack, db, None, connection))
    return findings


_PLACEHOLDERS = {"", "n/a", "na", "none", "unknown", "-", "?", "tbd", "todo", "nil", "null"}


def _source_line(db: dict, content: str) -> bool:
    """Whether the text ends its account with a line that names a source: the pack's word for it
    (``Source:``) followed by something other than a placeholder. The guard cannot tell a true
    source from a false one; it refuses an absent or an empty one."""
    line = str((db.get("source") or {}).get("line") or "Source:")
    for text in (content or "").splitlines():
        text = re.sub(r"\s+:", ":", text.strip(), count=1)  # « Source : », as French sets it
        if text.lower().startswith(line.lower()) and text[len(line):].strip().strip(".").lower() not in _PLACEHOLDERS:
            return True
    return False


def _source_urls(db: dict) -> List[str]:
    return [u for u in (write_rule(db) or {}).get("source_urls") or () if u in db["properties"] and db["properties"][u]["active"]]


def _has_source(db: dict, merged: Dict[str, Any], content: str) -> bool:
    relations = [r for r in (db.get("source") or {}).get("relations") or [] if db["properties"][r]["active"]] + _source_urls(db)
    return any(not _is_empty(merged.get(r)) and str(_first(merged.get(r)) or "").strip().lower() not in _PLACEHOLDERS for r in relations) or _source_line(db, content)


def _source_reason(db: dict, page_label: str) -> str:
    source = db.get("source") or {}
    relations = [r for r in source.get("relations") or [] if db["properties"][r]["active"]] + _source_urls(db)
    line = str(source.get("line") or "Source:")
    return "%s: %s names where it comes from: set %s, or end its text with a line \"%s <the conversation with its date and the person, the file, or the link>\"" % (
        db["name"], page_label, " or ".join(relations) or "an evidence relation", line)


def _unsourced_findings(db: dict, write: Dict[str, Any], content: str, binding: dict, label: str) -> List[Finding]:
    """A new fact or belief that says nowhere where it comes from: neither one of the relations its workspace has for it (``sourced``; one built
    before packs 3.1.0 has Evidence alone), nor a source line in its text, as on the timeline."""
    props, built = db["properties"], _version(binding.get("pack_version"))
    held = [p for p in (write_rule(db) or {}).get("sourced") or () if p in props and props[p]["active"] and (not built or built >= _version(props[p].get("since")))]
    if not held or any(not _is_empty(write.get(p)) for p in held) or _source_line(db, content):
        return []
    return [Finding(DENY, "source-missing", "%s: %s says where it comes from, or nobody can check it: set %s, or end its text with a line \"Source: <the "
                    "conversation with its date and the person, the file, or the link>\"" % (db["name"], label, " or ".join(held)))]


def _wiki_parent(parent: Any, binding: dict, pack: dict, context: dict) -> Optional[str]:
    """What a page created under ``parent`` hangs from, when that is part of a wiki: "the wiki
    root" (the pack's wiki page, or its data source when it is a Notion wiki) or "the <database> row" (an entity's row the session has read,
    ``context["parent_page"]``). None for any other parent: the guard decides only on what it knows."""
    if not isinstance(parent, dict):
        return None
    entry = (binding.get("pages") or {}).get("wiki") or {}
    source = normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or ""))
    if source:  # a root turned into a Notion wiki: its pages are rows of its one data source
        if source == normalize_id(str(entry.get("data_source_id") or "")):
            return "the wiki root"
        named = recorded_wiki(binding, source)  # a wiki the binding records
        return "the wiki %s" % named if named else None
    if not parent.get("page_id"):
        return None
    ident = normalize_id(str(parent["page_id"]))
    wiki = normalize_id(str(entry.get("page_id") or ""))
    if ident and wiki and ident == wiki:
        return "the wiki root"
    named = recorded_wiki(binding, ident)
    if named:
        return "the wiki %s" % named
    entry = context.get("parent_page") or {}
    if entry.get("wiki") or placed_in(entry, binding, pack):
        return "a wiki page"  # a page the session saw listed under a wiki page, or made there itself
    db = _database_by_name(pack, entry.get("database")) if entry.get("database") else None
    if db is not None and db["kind"] == "entity":
        return "the %s row" % db["name"]
    return None


def _marked_parent(parent: Any, binding: dict, pack: dict, context: dict) -> Optional[str]:
    """The data source of the wiki (``marked_wikis``) a page created under ``parent`` goes to; None when its text says who wrote
    it: under an entity's row, in a page not turned into a wiki, or in a workspace not rebuilt yet."""
    wikis = marked_wikis(binding, pack)
    if not wikis or not isinstance(parent, dict):
        return None
    source = normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or ""))
    ident = source or normalize_id(str(parent.get("page_id") or ""))
    for entry in list(wiki_entries(binding).values()) + [(binding.get("pages") or {}).get("wiki")]:
        if isinstance(entry, dict) and ident and ident in {normalize_id(str(entry.get(k) or "")) for k in ("page_id", "database_id", "data_source_id")}:
            found = normalize_id(str(entry.get("data_source_id") or ""))
            return found if found in wikis else None
    return placed_in(context.get("parent_page"), binding, pack) if not source else None


def placed_in(known: Optional[dict], binding: dict, pack: dict) -> Optional[str]:
    """The wiki (``marked_wikis``) the pages under a page go to: the one it is known to be in, else the one its place names
    (``named_wiki``), which costs no query and opens no page."""
    wikis, known = marked_wikis(binding, pack), known or {}
    if not wikis or known.get("wiki_source") in wikis:
        return known.get("wiki_source") if wikis else None
    return None if known.get("pack_row") is not False or known.get("row_says") or set(wikis) <= set(known.get("outside") or ()) else named_wiki(known, binding, pack)


def wiki_sources_heading(pack: dict) -> str:
    return str(((pack.get("pages") or {}).get("wiki") or {}).get("sources_heading") or "Sources")


_MENTION = re.compile(r"<mention-|<page |https?://|\]\(|[0-9a-fA-F]{32}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-")
INDEX_ONLY = "none: this page lists the pages beneath it"


def _sources_section(content: str, pack: dict) -> Optional[str]:
    """The text under the page's sources heading, or None when the page has no such heading."""
    heading = wiki_sources_heading(pack).lower()
    lines = [line.strip() for line in (content or "").splitlines()]
    at = next((i for i, line in enumerate(lines) if line.startswith("#") and line.lstrip("#").strip().lower() == heading), None)
    return None if at is None else "\n".join(line for line in lines[at + 1:] if not line.startswith("#"))


def _wiki_findings(content: str, pack: dict, where: str, context: dict, in_property: bool = False, how: str = WIKI_MARK_SET,
                   line: Iterable[str] = ("Agent",)) -> List[Finding]:
    """A wiki page ends with the section that says what it rests on: the
    pack's heading for it, with at least one mention or address under it. A page that only
    lists the pages beneath it says so there, in the words of ``INDEX_ONLY``. Who wrote it stands in the
    wiki's property Written by (``in_property``: a page of ``marked_wikis``), so its text has no such line. Where no property
    exists, ``line`` is what its text says: « Agent » in a workspace built before ``fields_in_wikis``; nothing on a new page of
    one built since, and on an older page the line it has."""
    marked: List[Finding] = []
    if context.get("run") != "import":
        if in_property and _wiki_marks(content):
            marked = [Finding(DENY, "written-by", WIKI_MARK_PROPERTY % (_sentence(where), how))]
        elif not in_property and _wiki_marks(content) != set(line):
            marked = [Finding(DENY, "written-by", WIKI_MARK_REASON % where if set(line) == {"Agent"} else MARK_NOT_HERE)]
    section = _sources_section(content, pack)
    if section is not None and (_MENTION.search(section) or section.strip().lower().startswith(INDEX_ONLY)):
        return marked
    return marked + [Finding(DENY, "wiki-sources", "a knowledge or wiki page under %s ends with a \"%s\" heading under which it mentions the Meetings or Sources rows it rests on, "
                    "each as a Notion mention or an address (a page that only lists the pages beneath it writes there: \"None: this page lists the pages beneath it.\"). "
                    "A page that rests on no meeting or source of the workspace, such as an agent's run report, is not written" % (
                        where, wiki_sources_heading(pack)))]


def _row_line_findings(tool_input: dict, db: Optional[dict], label: str) -> List[Finding]:
    """A row says who wrote it in its property Written by: no line of its text does. An old line may leave it, except a person's.
    ``db`` is None for a database outside the pack that the session saw has the property."""
    spec = db["properties"].get(WRITTEN_BY) if db else {"active": True}
    if spec is None or not spec["active"]:
        return []
    command = tool_input.get("command")
    if command == "update_content":
        texts = lambda key: _wiki_marks("\n".join(str((u or {}).get(key) or "") for u in tool_input.get("content_updates") or []))  # noqa: E731
        old, new = texts("old_str"), texts("new_str")
        added = new - old
        if "Person" in old - new:
            return [Finding(DENY, "written-by", WIKI_MARK_KEPT)]
    else:
        added = _wiki_marks(tool_input.get("new_str") if command == "replace_content" else tool_input.get("content") if command == "insert_content" else "")
    return [Finding(DENY, "written-by", WIKI_MARK_PROPERTY % (_sentence(label), ""))] if added else []


def _wiki_author_findings(write: Dict[str, Any], known: dict, label: str) -> List[Finding]:
    """What a session may write in the property Written by of a wiki page: Agent, on a page it made, on one that says so already,
    or on one whose text says so while the property is empty, which is how an old line leaves the text."""
    author, marks = known.get("author"), known.get("marks")
    agents = author == "Agent" or (author != "Person" and known.get("created")) or (author == "" and marks == ["Agent"])
    return [] if _first(write.get(WRITTEN_BY)) == "Agent" and agents else [Finding(DENY, "written-by", MARK_KEPT % label)]


def _wiki_property_findings(tool_input: dict, pack: dict, known: dict, context: dict) -> List[Finding]:
    """An edit of a page whose wiki says who wrote it in a property (``marked_wikis``): its text takes no such line, and the line
    an earlier version of abrain wrote may leave it once the property says Agent. A person's line stays."""
    if context.get("run") == "import":
        return []
    command, said = tool_input.get("command"), known.get("author") == "Agent"
    if command == "replace_content":
        if known.get("author") == "" and "Agent" in (known.get("marks") or ()) and not known.get("created"):
            return [Finding(DENY, "written-by", WIKI_MARK_FIRST)]
        return _wiki_findings(tool_input.get("new_str") or "", pack, "a wiki page", context, in_property=True, how="")
    if command == "insert_content" and _wiki_marks(tool_input.get("content")):
        return [Finding(DENY, "written-by", WIKI_MARK_PROPERTY % ("A wiki page", ""))]
    if command == "update_content":
        texts = lambda key: _wiki_marks("\n".join(str((u or {}).get(key) or "") for u in tool_input.get("content_updates") or []))  # noqa: E731
        old, new = texts("old_str"), texts("new_str")
        if old == {"Agent"} and not new:
            return [] if said else [Finding(DENY, "written-by", WIKI_MARK_FIRST)]
        if old != new:
            return [Finding(DENY, "written-by", WIKI_MARK_KEPT)]
    return []


def _wiki_update_findings(tool_input: dict, pack: dict, context: dict, known: Optional[dict] = None, line: Iterable[str] = ("Agent",)) -> List[Finding]:
    """An edit of a page the session knows as a wiki page keeps its sources section and the line that says who wrote it:
    a whole replacement is judged as a new page; a targeted edit may not take either away, nor change the line, nor put
    one on a page that has none, which a person may have written. ``line``: what the text of a page outside every wiki says of its
    writer (``_wiki_findings``). ``known`` is given for a page whose wiki has the property
    Written by (``_wiki_property_findings``)."""
    command = tool_input.get("command")
    if known is not None:
        found = _wiki_property_findings(tool_input, pack, known, context)
        if found or command != "update_content":
            return found
    elif command == "replace_content":
        return _wiki_findings(tool_input.get("new_str") or "", pack, "a wiki", context, line=line)
    if command == "insert_content" and _wiki_marks(tool_input.get("content")):
        return [Finding(DENY, "written-by", WIKI_MARK_KEPT)]
    if command == "update_content":
        texts = lambda key: "\n".join(str((u or {}).get(key) or "") for u in tool_input.get("content_updates") or [])  # noqa: E731
        if known is None and _wiki_marks(texts("old_str")) != _wiki_marks(texts("new_str")):
            return [Finding(DENY, "written-by", WIKI_MARK_KEPT)]
        heading = wiki_sources_heading(pack).lower()
        for update in tool_input.get("content_updates") or []:
            old, new = str((update or {}).get("old_str") or ""), str((update or {}).get("new_str") or "")
            names = lambda text: any(l.strip().startswith("#") and l.strip().lstrip("#").strip().lower() == heading for l in text.splitlines())  # noqa: E731
            if names(old) and not names(new):
                return [Finding(DENY, "wiki-sources", "this edit removes the \"%s\" heading of a knowledge or wiki page: such a page keeps the section that says what it rests on" % wiki_sources_heading(pack))]
    return []


def _source_update_findings(tool_input: dict, db: dict, merged: Dict[str, Any], label: str) -> List[Finding]:
    """A memory keeps its source when its text is rewritten: a whole replacement names it again
    (or the row holds an evidence relation the session has read); a targeted edit may not take
    the source line away."""
    relations = [r for r in (db.get("source") or {}).get("relations") or [] if db["properties"][r]["active"]]
    if any(not _is_empty(merged.get(r)) for r in relations):
        return []
    command = tool_input.get("command")
    line = str((db.get("source") or {}).get("line") or "Source:").lower()
    if command == "replace_content" and not _source_line(db, tool_input.get("new_str") or ""):
        return [Finding(DENY, "source-missing", _source_reason(db, label))]
    if command == "update_content":
        for update in tool_input.get("content_updates") or []:
            old, new = str((update or {}).get("old_str") or ""), str((update or {}).get("new_str") or "")
            if any(l.strip().lower().startswith(line) for l in old.splitlines()) and not _source_line(db, new):
                return [Finding(DENY, "source-missing", _source_reason(db, label))]
    return []


def write_skill_refusal(markers: Any, tool: str, tool_input: Optional[dict], binding: dict) -> Optional[Verdict]:
    """A write to a bound workspace from a session that
    has loaded none of the plugin's write skills, and typed none of its commands that write, is
    refused, so that every write passes through a step that states the rules of a write. A
    session's loads are recorded by ``hooks/observe.py`` (``WRITE_MARKER``); a schema command's
    marker counts too. None when the write may go on to the other checks."""
    held = set(markers or [])
    if WRITE_MARKER in held or SCHEMA_MARKER in held:
        return None
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    skill = "abrain:remember for a note in Notion's own memory, abrain:ingest for an entity page and the rows it needs"
    if tool in ("notion-create-database", "notion-update-data-source", "notion-create-view", "notion-update-view"):
        skill = "the typed command that builds the structure (/abrain:build-workspace, /abrain:module or /abrain:add-entity-type)"
    elif tool == "notion-create-pages" and isinstance(tool_input.get("parent"), dict):
        parent = tool_input["parent"]
        raw = normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or ""))
        name, kind = _target_in_binding(binding, raw) if raw else (None, None)
        if name in MEMORY_ARCHIVE_NAMES:
            skill = "abrain:ingest (it appends Timeline / Evidence rows with their source; a note for one person goes to Notion's memory with abrain:remember)"
        elif kind == "database" or parent.get("page_id") or kind == "page":
            skill = "abrain:ingest"
    elif tool == "notion-create-pages" and tool_input.get("parent") == "memory":
        skill = "abrain:remember"
    return _verdict([Finding(DENY, "no-write-skill", "this session has loaded none of the plugin's write skills: load %s with the Skill tool, "
                             "follow its steps, then send the call again" % skill)])


def _accepts(spec: dict, value: Any) -> bool:
    """Whether a property would take every item of value (a closed select checks its values)."""
    allowed = spec.get("active_values")
    if spec["type"] not in _CHOICE_TYPES or allowed is None or spec.get("open"):
        return True
    items = _as_list(value)
    return bool(items) and all(str(item) in allowed for item in items)


def _owner_session(binding: dict) -> bool:
    """Whether this machine's Notion user is the workspace owner, both named by the binding."""
    owner = normalize_id(binding.get("owner_user_id") or "")
    me = normalize_id(binding.get("bound_user_id") or "")
    return bool(owner and me and owner == me)


def _state_needs(pack: dict, write: Dict[str, Any], db: Optional[dict], owner_gate: bool = False) -> List[str]:
    """The properties of a row's present state that an update needs to be judged: Access and
    Sensitive for a change of Access, Sensitive for a change of Sensitive. With ``owner_gate``
    (a session not bound to the workspace owner, in a pack with owner-only marks), Sensitive for
    any update, body included, so that a row marked "HR and pay" is not written by skipping the
    read. With the database unknown, every database of the pack that
    could hold the write and take its values counts; a body-only write could be any of them."""
    levels = pack.get("levels") or {}
    access = levels.get("access_property")
    sensitive = (levels.get("sensitive") or {}).get("property")
    needs: List[str] = []

    def need(*names: str) -> None:
        for n in names:
            if n and n not in needs:
                needs.append(n)

    if db is not None:
        candidates = [db]
    elif write:
        candidates = _candidates(pack, write)
    else:
        candidates = list(pack["databases"].values()) if owner_gate else []
    for candidate in candidates:
        props = candidate["properties"]
        if owner_gate and sensitive and sensitive in props and props[sensitive]["active"]:
            need(sensitive)
        if access and sensitive and sensitive in write and sensitive in props and props[sensitive]["active"]:
            need(sensitive)
        if access and access in write and access in props:
            need(access)
            if sensitive and sensitive in props and props[sensitive]["active"]:
                need(sensitive)
    return needs


def _written_properties(tool_input: dict) -> Optional[dict]:
    """The properties an update names, whatever its command: Notion's schema requires a command
    and reads them under ``update_properties``, but a call that sends them otherwise is judged on
    them all the same (with no command, for instance), never let through."""
    properties = tool_input.get("properties")
    return properties if isinstance(properties, dict) else None


def _stub_seen(context: dict, page_id: Optional[str]) -> Optional[dict]:
    """The stub the session saw for this page in its latest fetch (``context["stubs"]``), or None."""
    for key, value in (context.get("stubs") or {}).items():
        if page_id and normalize_id(str(key)) == page_id:
            return value if isinstance(value, dict) else {}
    return None


def _page_named(known: dict, pack: dict, tool_input: dict) -> str:
    """« its name » and its id, as the session read them; its id alone when nothing names it."""
    db = _database_by_name(pack, known.get("database")) if known.get("database") else None
    key = db["title"] if db is not None and db.get("title") else "title"
    props = _normalize_properties(known.get("properties") or {}, db["title"] if db is not None else None)
    name = _first(props.get(key))
    ident = tool_input.get("page_id") or "?"
    return "the page « %s » (%s)" % (plain_text(name), ident) if name else "the page %s" % ident


def _update_page(connection: str, tool_input: dict, binding: dict, pack: dict, context: dict) -> List[Finding]:
    page_id = normalize_id(str(tool_input.get("page_id") or ""))
    known = (context.get("pages") or {}).get(page_id or "") or {}
    if not known and page_id:
        for key, value in (context.get("pages") or {}).items():
            if normalize_id(key) == page_id:
                known = value
                break
    stub = _stub_seen(context, page_id)
    if stub is not None and tool_input.get("command") in CONTENT_COMMANDS:
        # Saved to a file, the rest of the page can be read there, and every edit but a whole rewrite quotes or keeps its text.
        reason = STUB_SHORT_REASON if stub.get("wording") == "shortened" else STUB_REPLACE_REASON if tool_input["command"] == "replace_content" else None
        if reason:
            return [Finding(DENY, "stub-page", reason % (_page_named(known, pack, tool_input), stub.get("size") or "over the limit"))]
    if not known and context.get("page_seen") is False and (
            tool_input.get("command") in CONTENT_COMMANDS or context.get("proposed") or _page_title(_written_properties(tool_input) or {}) is not None):
        # As for a create under an unread parent: the text of a page the session never
        # read is not rewritten on trust.
        return [Finding(DENY, "unseen-page", UNSEEN_PAGE % tool_input.get("page_id"))]
    if not known and context.get("page_seen") and context.get("run") != "import" and not context.get("proposed") and _may_be_in_a_wiki(page_id, binding, pack) and (
            tool_input.get("command") in CONTENT_COMMANDS or tool_input.get("is_skill") is True or WRITTEN_BY in (_written_properties(tool_input) or {})
            or _page_title(_written_properties(tool_input) or {}) is not None):
        return [Finding(DENY, "unseen-page", UNSEEN_PAGE % tool_input.get("page_id"))]
    if not known and context.get("page_seen") is False and tool_input.get("is_skill") is True:
        return [Finding(DENY, "unseen-target", UNSEEN_TARGET % ("the page %s" % tool_input.get("page_id"), "is_skill"))]
    catch = binding.get("catch_all") or {}
    if not known and page_id and page_id == normalize_id(str(catch.get("page_id") or "")) and context.get("run") != "import":
        # The catch-all row is an entity the binding names, so the guard lets a session edit it
        # unread: its ① and ④ are held the same as a fetched entity's.
        catch_db = _database_by_name(pack, catch.get("database"))
        if catch_db is not None and catch_db["kind"] == "entity":
            held = _entity_page_findings(tool_input, "the catch-all row %s" % (catch.get("row") or page_id), pack)
            held += _compiled_truth_findings(tool_input, pack, known, "the catch-all row %s" % (catch.get("row") or page_id))
            if held:
                return held
    if known.get("deleted"):
        # Read in the trash (``<page url=... deleted>``): whatever its
        # database, the update is refused until a new fetch shows the page restored.
        return [Finding(DENY, "trashed-row", TRASHED_REASON)]
    if known.get("pack_row") is False:
        # Read in this session and no row of a pack database: the pack's row checks do not apply.
        # A page of the pack (the wiki: ``pack_page``) still follows its module.
        write = _normalize_properties(_written_properties(tool_input))
        parts = [tool_input.get("new_str") or "", tool_input.get("content") or ""]
        parts.extend(str((u or {}).get("new_str") or "") for u in tool_input.get("content_updates") or [])
        findings = _secret_findings(write, "\n".join(p for p in parts if p), None)
        touched = tool_input.get("command") in CONTENT_COMMANDS or _page_title(write) is not None or tool_input.get("is_skill") is True
        direct = not context.get("proposed") and context.get("run") != "import"
        if persons_page(known) and direct and touched:
            return findings + [Finding(DENY, "own-page", OWN_PAGE % _page_named(known, pack, tool_input))]
        unknown = author_unknown(known, binding, pack, context, page_id)
        named = marks_in_properties(binding, pack) and WRITTEN_BY in write and context.get("run") != "import"
        kept = _history_page_update_findings(tool_input, known, pack) if known.get("history") else []
        if kept:  # refused whoever wrote it
            return findings + kept
        if unknown and ((direct and touched) or named):  # a person's page may be marked by its property alone
            return findings + [Finding(DENY, "unknown-author", "%s %s" % (_page_named(known, pack, tool_input), unknown))]
        in_property = known.get("wiki_source") in marked_wikis(binding, pack)
        fields = fields_in_wikis(binding, pack) and context.get("run") != "import"
        if fields and direct and not known.get("row_of"):  # a page of a wiki, or one whose wiki the session does not know
            findings.extend(_maturity_findings(write, known, page_id))
            if in_property:
                findings.extend(_author_form(write, binding))
        row_says = bool(known.get("row_says")) and marks_in_properties(binding, pack) and context.get("run") != "import"
        if row_says and not known.get("wiki"):
            findings.extend(_row_line_findings(tool_input, None, _page_named(known, pack, tool_input)))
        if named and in_property:
            findings.extend(_wiki_author_findings(write, known, _page_named(known, pack, tool_input)))
        if known.get("wiki") and not known.get("history"):
            if known.get("marks") == [] and known.get("author") != "Agent" and not ((in_property or fields) and known.get("created")) and tool_input.get("command") == "replace_content" and context.get("run") != "import":
                findings.append(Finding(DENY, "own-page", UNMARKED_WHOLE % _page_named(known, pack, tool_input)))
            row = {"author": "Agent"} if row_says else None  # a row of a database that sits in a wiki: its own property says it
            findings.extend(_wiki_update_findings(tool_input, pack, context, known if in_property else row, known.get("marks") or () if fields else ("Agent",)))
            if is_history_title(_page_title(write), pack):  # a rename
                findings.append(Finding(DENY, "history-title", HISTORY_TITLE_REASON % _page_title(write)))
        page = pack["pages"].get(known.get("pack_page") or "")
        if page and page["module"] not in {"core"} | set(pack["modules_on"]):
            findings.append(Finding(DENY, "module-off", module_off_reason("the %s page" % page["name"], page["module"])))
        findings.extend(_agent_findings(context, binding, pack, None, None, connection))
        return findings
    if known.get("database") in (pack.get("emptied") or {}) and _database_by_name(pack, known.get("database")) is None:
        if context.get("run") == "import":
            return []
        return [Finding(DENY, "emptied-database", _emptied_reason(pack, known["database"]))]
    db = _database_by_name(pack, known.get("database"))
    state = _normalize_properties(known.get("properties"), db["title"] if db else None) if known.get("properties") is not None else None
    complete = bool(known.get("complete", True)) and state is not None
    command = tool_input.get("command")
    write = _normalize_properties(_written_properties(tool_input), db["title"] if db else None)
    parts = []
    if command == "replace_content":
        parts.append(tool_input.get("new_str") or "")
    elif command == "insert_content":
        parts.append(tool_input.get("content") or "")
    elif command == "update_content":
        parts.extend(str((u or {}).get("new_str") or "") for u in tool_input.get("content_updates") or [])
    content = "\n".join(p for p in parts if p)
    label = "the row %s" % (tool_input.get("page_id") or "?")
    if db is not None and db["title"] and state and not _is_empty(state.get(db["title"])):
        label = "the row %r" % _first(state.get(db["title"]))

    findings = _secret_findings(write, content, db)
    owner_only = ((pack.get("levels") or {}).get("sensitive") or {}).get("owner_session_only") or []
    # An update that writes no property and no content (an icon or a cover only: notion-update-page's
    # "To change only the icon or cover, use update_properties and omit properties") changes nothing
    # the present state decides.
    bare = not write and not content and command in (None, "update_properties")
    needs = [] if bare else _state_needs(pack, write, db, owner_gate=bool(owner_only) and not _owner_session(binding))
    missing = [p for p in needs if state is None or (p not in state and not complete)]
    if missing:
        changed = [p for p in needs if p in write]
        what = "changing " + " and ".join(changed) if changed else "this update"
        findings.append(Finding(DENY, "unseen-row", "the present %s of %s %s not known in this session, and %s depends on %s: fetch the page with notion-fetch, then retry the same update" % (
            " and ".join(missing), label, "are" if len(missing) > 1 else "is", what, "them" if len(missing) > 1 else "it")))
    if db is not None:
        if not db["active"]:
            findings.append(Finding(DENY, "module-off", module_off_reason("the %s database" % db["name"], db["module"])))
            return findings
        if db["kind"] == "entity" and context.get("run") != "import":
            findings.extend(_entity_page_findings(tool_input, label, pack))
            findings.extend(_compiled_truth_findings(tool_input, pack, known, label))
        findings.extend(_mark_findings("update", db, write, binding, context, label, state, known))
        if marks_in_properties(binding, pack) and context.get("run") != "import":
            findings.extend(_row_line_findings(tool_input, db, label))
        findings.extend(_write_rule_findings(op="update", db=db, write=write, state=state, complete=complete, tool_input=tool_input,
                                             context=context, label=label, page_id=page_id, known=known))
        settled = _settled_findings("update", db, write, state, complete, binding, context, label, known, page_id)
        findings.extend(settled or _digest_findings("update", db, write, context, label, state, known))  # accepting is asked in any session: once
        findings.extend(_waiting_successor(db, write, state, context, label, page_id))
        findings.extend(_someone_elses("update", db, write, state, known, command, binding, context, page_id))
        findings.extend(_row_findings(op="update", db=db, pack=pack, binding=binding, write=write, content=content,
                                      state=state, complete=complete, context=context, page_label=label))
        if db.get("source"):
            findings.extend(_source_update_findings(tool_input, db, dict(state or {}, **write), label))
        access_prop = (pack.get("levels") or {}).get("access_property")
        merged_access = write.get(access_prop) if access_prop in write else (state or {}).get(access_prop)
        level = level_of(merged_access, binding) if access_prop else None
        findings.extend(_agent_findings(context, binding, pack, db, level, connection, merged_access, write=write, state=state))
        return findings

    # The database is unknown: judge by what every database that could hold these properties says.
    candidates = _candidates(pack, write)
    held = sorted(d["name"] for d in candidates if write_rule(d) and all(_accepts(d["properties"][k], v) for k, v in write.items() if k in d["properties"])
                  and (write_rule(d).get("frozen") or any(k in (write_rule(d).get("transitions") or {}) for k in write)
                       or any(k in (write_rule(d).get("agreed") or {}) for k in write)))
    if held and context.get("run") != "import":
        # A row of a database whose write rule keeps it as written cannot be told apart unread (fail closed).
        findings.append(Finding(DENY, "unseen-row", "%s was not read in this session, and these properties (%s) could be those of a row "
                                "of %s, which a write rule keeps as written: fetch the page with notion-fetch, then retry the same update" % (
                                    label, ", ".join(sorted(write)), " or ".join(held))))
    if write and not candidates:
        full = [d for d in pack["databases"].values() if all(k in d["properties"] for k in write if k != "title")]
        if full and all(not d["active"] or any(not d["properties"][k]["active"] for k in write if k in d["properties"]) for d in full):
            findings.append(Finding(DENY, "module-off", module_off_reason("these properties (%s)" % ", ".join(sorted(write)), None)))
    per_db = []
    for candidate in candidates:
        if not candidate["active"]:
            per_db.append(([Finding(DENY, "module-off", module_off_reason("the %s database" % candidate["name"], candidate["module"]))], candidate["name"]))
            continue
        found = _row_findings(op="update", db=candidate, pack=pack, binding=binding, write=write, content=content,
                              state=None, complete=False, context=context, page_label=label)
        access_prop = (pack.get("levels") or {}).get("access_property")
        access = write.get(access_prop) if access_prop and access_prop in write else None
        level = level_of(access, binding) if access is not None else None
        found.extend(_mark_findings("update", candidate, write, binding, context, label))
        found.extend(_digest_findings("update", candidate, write, context, label))
        found.extend(_agent_findings(context, binding, pack, candidate, level, connection, access))
        per_db.append((found, candidate["name"]))
    findings.extend(_common(per_db))
    if WRITTEN_BY in write and not known and context.get("page_seen") is False and marks_in_properties(binding, pack) and not any(
            f.check in ("written-by", "unseen-row") for f in findings) and context.get("run") != "import":
        findings.append(Finding(DENY, "unseen-page", UNSEEN_PAGE % tool_input.get("page_id")))  # a wiki page's mark, set unread
    if not candidates:
        findings.extend(_agent_findings(context, binding, pack, None, None, connection))
    return findings


def check_page_write(connection: str, database: str, properties: Optional[dict], content: str,
                     bindings: Dict[str, dict], packs: Dict[str, dict], op: str = "create",
                     page_id: Optional[str] = None, context: Optional[dict] = None) -> Verdict:
    """The same judgement for a script that writes one row of a named database (the import), or
    one page of a page the pack declares, such as the wiki (``database`` names a key of the
    binding's ``pages``)."""
    binding = bindings.get(connection)
    if binding is None:
        return Verdict(DENY, "abrain guard refused this write: %s has no binding on this machine: run /abrain:connect" % connection,
                       [Finding(DENY, "wrong-connection", "%s has no binding: run /abrain:connect" % connection)])
    entry = (binding.get("databases") or {}).get(database)
    pack_page = None
    if entry is None and database in (binding.get("pages") or {}):
        pack_page = binding["pages"][database]
        pack_page = pack_page if isinstance(pack_page, dict) else {"page_id": pack_page}
    entry = entry if isinstance(entry, dict) else ({"database_id": entry} if entry else {})
    target = entry.get("data_source_id") or entry.get("database_id")
    if pack_page is not None:
        parent = ({"data_source_id": pack_page["data_source_id"]} if pack_page.get("data_source_id")
                  else {"page_id": pack_page["page_id"]} if pack_page.get("page_id") else None)
    else:
        parent = {"data_source_id": target} if target else None
    tool = "mcp__%s__%s" % (connection, "notion-create-pages" if op == "create" else "notion-update-page")
    if op == "create":
        tool_input = {"parent": parent, "pages": [{"properties": properties or {}, "content": content or ""}]}
        if parent is None:
            return Verdict(DENY, "abrain guard refused this write: the binding of %s has no id for %s: run /abrain:doctor" % (connection, database),
                           [Finding(DENY, "wrong-connection", "no id for %s: run /abrain:doctor" % database)])
    else:
        context = dict(context or {})
        pages = dict(context.get("pages") or {})
        known = dict(pages.get(page_id or "") or {})
        if pack_page is not None:
            known.update(pack_row=False, pack_page=database)
            known.pop("database", None)
        else:
            known.setdefault("database", database)
        pages[page_id or ""] = known
        context["pages"] = pages
        tool_input = {"page_id": page_id, "command": "update_properties", "properties": properties or {}}
        if content:
            tool_input = {"page_id": page_id, "command": "replace_content", "new_str": content}
            if properties:
                first = check_tool_call(tool, {"page_id": page_id, "command": "update_properties", "properties": properties}, bindings, packs, context)
                # The body is judged on the row as this same write leaves it (a head and its date).
                after = dict(known)
                after["properties"] = dict(known.get("properties") or {}, **properties)
                if known.get("properties") is None:
                    after["complete"] = False
                second = check_tool_call(tool, tool_input, bindings, packs, dict(context, pages=dict(pages, **{page_id or "": after})))
                return _verdict(list(first.findings) + list(second.findings))
    return check_tool_call(tool, tool_input, bindings, packs, context)


# ---------------------------------------------------------------------------------------------
# A number of rows that announces the list just below it, in the turn's last message, is the number of rows listed.
# Read by the Stop hook (``hooks/reply.py``) on ``last_assistant_message`` (https://code.claude.com/docs/en/hooks#stop-input),
# given what each linked page is as the session read it.

_COUNT_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
                "twelve": 12, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11,
                "douze": 12}
# The rows a reply counts, by database: its nouns in English and French, and the names the database has had.
COUNTED_ROWS = (
    ("Decisions", r"d[ée]cisions?", ("Decisions",)),
    ("Tasks", r"t[âa]ches?|tasks?", ("Tasks",)),
    ("Facts & Beliefs", r"faits?|facts?", ("Facts & Beliefs",)),
    ("Meetings", r"r[ée]unions?|meetings?", ("Meetings",)),
    ("Timeline / Evidence", r"(?:lignes?|rows?|entr[ée]es|entries)\s+(?:de\s+(?:la\s+)?|du\s+)?(?:timeline|chronologie)|timeline\s+(?:rows?|entries)"
     r"|lignes?\s+timeline", tuple(sorted(MEMORY_ARCHIVE_NAMES))),
)
_NUMBER = r"(?<![\w.,/:-])(\d{1,2}|%s)(?![\w.,/:-])" % "|".join(_COUNT_WORDS)
# The words a count may carry between its number and its noun (« 3 open tasks », « 2 nouvelles lignes Timeline »): a closed
# list, so that an amount (« the 45 EUR fact ») is no count.
_COUNT_ADJECTIVES = (r"open|new|latest|last|recent|other|more|older|earlier|linked|imported|active|accepted|existing|previous|past|current"
                     r"|pending|closed|dropped|done|project|client|ouvert(?:e|s|es)?|nouvel(?:le|les)?|nouveaux|derni(?:er|ère|ers|ères)"
                     r"|autres|li(?:é|ée|és|ées)|import(?:é|ée|és|ées)|acti(?:f|ve|fs|ves)|accept(?:é|ée|és|ées)|existant(?:e|s|es)?"
                     r"|récent(?:e|s|es)?|ancien(?:ne|s|nes)?")
_COUNTS = [(name, names, re.compile(_NUMBER + r"\s+(?:(?:%s)\s+)?(?:%s)(?!\w)" % (_COUNT_ADJECTIVES, nouns), re.IGNORECASE))
           for name, nouns, names in COUNTED_ROWS]
_TALLIES = [(name, names, re.compile(r"(?<!\w)(?:%s)\s*\((\d{1,2})\)$" % nouns, re.IGNORECASE)) for name, nouns, names in COUNTED_ROWS]  # « New decisions (2): »
_LIST_ITEM = re.compile(r"^(\s*)(?:[-*+•]|\d+[.)])\s+")
_ADDRESS = re.compile(r"https?://[^\s)\]>\"']+")

_NUMBERS = re.compile(_NUMBER, re.IGNORECASE)
# A number that says something else than how many rows follow: a share (« of the 12 tasks »), or an approximation (« more than 3 »).
_NOT_THE_LIST = re.compile(r"\b(?:of|among|from|out|than|least|about|around|over|under|nearly|almost|sur|parmi|dont|des|de|entre|moins|plus|environ|presque)"
                           r"\s+(?:(?:the|these|those|our|your|les|ces|nos|vos|all)\s+)?$", re.IGNORECASE)
# After the number, the words that make the list one of something else (« 12 tasks remain and the most urgent are: »).
_ANOTHER_LIST = re.compile(r"\b(?:most|first|only|main|these|those|this|here|including|such|like|starting|where|dont|parmi|plus|premi\w+|"
                           r"principa\w+|ces|cette|celles?|ceux|voici|notamment|comme)\b", re.IGNORECASE)
_CLAUSE = re.compile(r"[.;!?…,()]\s+|\s[-–—]\s|\(")
_MORE = re.compile(r"(?:…|\.\.\.|\betc\b|\b(?:others?|more|remaining|rest|autres?|suivantes?|restantes?)\b)", re.IGNORECASE)

COUNT_REASON = ("the last message announces « %s » above a list of %d. A number that announces a list is the number of rows listed, or the reader "
                "looks for the ones that are missing. Who acts: you, before this turn ends. The fix: a short correction that reads alone: the right "
                "number, or the rows left out, each with its link. Send the whole message again only when it would mislead without that")


def _list_below(lines: List[str], at: int) -> List[List[str]]:
    """The items of the list just below a line, each with the lines under it: one blank line may come before the list, and between two items.
    A list item's own list is the one set deeper than it."""
    own = _LIST_ITEM.match(lines[at])
    floor = len(own.group(1)) if own else -1
    items: List[List[str]] = []
    depth, blank = None, 0
    for line in lines[at + 1:]:
        if not line.strip():
            blank += 1
            if blank > 1:
                break
            continue
        item, indent = _LIST_ITEM.match(line), len(line) - len(line.lstrip())
        if item and indent > floor and (depth is None or indent <= depth):
            depth = indent
            items.append([line])
        elif items and indent > (depth or 0):
            items[-1].append(line)
        else:
            break
        blank = 0
    return items


def _announced(line: str) -> List[Tuple[str, Tuple[str, ...], int, str]]:
    """(the database, its names, the number, the words) of each number of rows that announces what follows the line: it stands in the clause that the
    line's last colon ends, and that clause is about those rows, all of them."""
    head = re.sub(r"\*+|_{2,}|\s+$", "", re.sub(r"\[([^\]]*)\]\([^)\s]*\)", r"\1", _LIST_ITEM.sub("", line))).rstrip()  # a link counts for its words
    if not head.endswith(":"):
        return []
    tally = [(name, names, int(m.group(1)), m.group(0)) for name, names, pattern in _TALLIES for m in [pattern.search(head[:-1].rstrip())] if m]
    if tally:
        return tally
    clause = _CLAUSE.split(head[:-1])[-1]
    counts = [(name, names, m) for name, names, pattern in _COUNTS for m in pattern.finditer(clause)]
    out = []
    for name, names, match in counts:
        others = clause
        for _name, _names, other in counts:  # what else is counted there, each on its own rows
            if other is match or _name != name:
                others = others.replace(other.group(0), " ", 1)
        after = clause[match.end():]
        word = match.group(1).lower()
        if _NOT_THE_LIST.search(clause[:match.start()]) or _ANOTHER_LIST.search(after) or len(after.split()) > 10 or _NUMBERS.search(others):
            continue
        out.append((name, names, int(word) if word.isdigit() else _COUNT_WORDS[word], match.group(0).strip()))
    return out


def count_mismatches(text: Any, database_of: Callable[[str], Optional[str]]) -> List[str]:
    """Each number that announces the list just below it (« I recorded 3 decisions: ») and that the list cannot hold, as a reason; [] when there is
    none. An item counts once, whatever else it links, or for each row of that database it links. One with no link, or with a link to a page the session could
    not place (seen only through a search), may be one of them; a list that says it goes on (« and 5 others ») holds any number. A list with no row the
    session read as one of that database (a coding session's « 3 tasks left: ») is not judged. ``database_of`` gives a linked page's
    database as the session read it, or None."""
    lines = str(text or "").split("\n")
    out: List[str] = []
    for at, line in enumerate(lines):
        for name, names, stated, words in _announced(line):
            items = _list_below(lines, at)
            rows: Set[str] = set()
            unplaced: Set[str] = set()
            sure = maybe = 0
            open_ended = False
            for item in items:
                linked = [i for i in (normalize_id(a) for a in _ADDRESS.findall("\n".join(item))) if i]
                held = {i: database_of(i) for i in linked}
                mine = {i for i, database in held.items() if database in names}
                rows |= mine
                unplaced |= {i for i, database in held.items() if database is None}
                sure += bool(mine)
                maybe += not mine and (not linked or None in held.values())
                open_ended = open_ended or (not mine and bool(_MORE.search(" ".join(item))))
            if not rows or open_ended:
                continue
            if not min(sure, len(rows)) <= stated <= max(sure + maybe, len(rows) + len(unplaced)):
                out.append(COUNT_REASON % (words, sure + maybe))
    return out
