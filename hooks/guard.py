#!/usr/bin/env python3
"""abrain guard: the PreToolUse hook on the Notion write tools, and on the
hosted connection's other tools that can remove or falsify an entity's ① or ④ (``checks.HOSTED_TOOLS``).

Reads the hook's JSON on stdin, the binding files of this machine, the packs and what the session
has read (``lib/session.py``), never Notion, and judges the call with ``lib/checks.py``.

- allow: prints nothing and exits 0, so Claude Code's own permission settings still apply;
- deny or ask: prints ``hookSpecificOutput.permissionDecision`` with its reason and exits 0; in a permission mode
  where an ask may not reach the person, a write to confirm is refused until they say yes (``lib/confirm.py``);
- a machine with no binding folder is not bound: every call is left alone; so is every call under ``ABRAIN_GUARD=off``;
- a write to a bound workspace from a session that has loaded none of the plugin's write skills,
  and typed none of its commands that write, is refused (``hooks/observe.py`` records the loads);
  a tool ruled on its target alone (``checks.TARGET_TOOLS``) needs no write skill: it is judged on the page
  or database it names, from what the session read of it (``context["targets"]``);
- an agent whose rights a person chose writes outside them only on a person's yes (``lib/rights.py``); the tools of
  ``checks.RIGHTS_TOOLS`` (comments, folders, calendar, other agents' sessions) are judged for it alone;
- an error inside the guard denies the call with its reason; a guard that cannot start or
  times out blocks it through ``onFailure: "block"`` in ``hooks.json``.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import checks  # noqa: E402
import confirm  # noqa: E402
import rights  # noqa: E402
import session  # noqa: E402


def decide(outcome: str, reason: str) -> int:
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": outcome, "permissionDecisionReason": reason}}))
    return 0


def misshapen(tool_input: dict) -> str:
    """What to send again when an argument of a write is not of its type; "" when each is. Small models quote a list or an object as text."""
    for name, kind, words in (("pages", list, "a list of objects"), ("content_updates", list, "a list of objects, each with old_str and new_str"),
                              ("properties", dict, "an object"), ("parent", dict, "an object")):
        value = tool_input.get(name)
        if value is None or (name == "parent" and isinstance(value, str) and not value.lstrip().startswith("{")):
            continue  # a parent may be one word, "memory"
        if not isinstance(value, kind) or (kind is list and not all(isinstance(one, dict) for one in value)):
            return "%s must be %s, not text: send the same call again with %s as JSON, no quotes around it" % (name, words, name)
    return ""


def main() -> int:
    if session.guard_off():
        return 0
    hook_input = json.loads(sys.stdin.read() or "{}")
    bindings, errors = session.load_bindings()
    if not bindings and not errors:
        return 0
    try:
        connection, tool = session.connection_of(hook_input, bindings)
        if tool not in checks.GUARDED_TOOLS and (tool not in checks.RIGHTS_TOOLS or connection not in bindings):
            return 0
        if connection in errors:
            return decide(checks.DENY, "abrain guard refused this write: the binding file of %s cannot be read (%s): run /abrain:connect" % (
                connection, errors[connection]))
        try:
            packs = checks.load_packs()
        except Exception as error:  # noqa: BLE001  (a pack that cannot be read refuses bound writes)
            if connection in bindings:
                return decide(checks.DENY, "abrain guard refused this write: the packs of the plugin cannot be read (%s): update or "
                              "reinstall the plugin (/plugin), then run /abrain:doctor" % error)
            packs = {}
        tool_input = hook_input.get("tool_input") or {}
        quoted = misshapen(tool_input) if connection in bindings else None
        if quoted:
            return decide(checks.DENY, "abrain guard refused this write: " + quoted)
        session_id = str(hook_input.get("session_id") or "")
        context = {"markers": session.markers(session_id)}
        if connection in bindings and tool in checks.WRITE_TOOLS:
            # A write goes through a write skill or a typed command that writes. A
            # subagent's hooks carry its parent's session_id, so it writes on the parent's loads.
            unskilled = checks.write_skill_refusal(context["markers"], tool, tool_input, bindings[connection])
            if unskilled:
                return decide(unskilled.outcome, unskilled.reason)
        if connection in bindings and tool == "notion-create-pages":
            # The rows this session wrote: a second timeline row for one source and entity is refused.
            context["created_rows"] = session.created_rows(session_id, connection)
            context["decisions"] = session.known_decisions(session_id, connection)  # none is told again on the timeline
            context["chat_sources"] = session.chat_sources(session_id, connection)  # the conversation's own rows: not held
        if connection in bindings and tool in checks.WRITE_TOOLS:
            # A session that digests the Inbox settles nothing alone (``checks.DIGEST_SETTLES``).
            context["digesting"] = checks.DIGEST_MARKER in context["markers"] or session.read_a_drop(session_id, connection)
        if connection in bindings:
            # A row as this session read or wrote it: where a decision's evidence comes from, whether its successor waits, whose it is.
            context.update(session.deciding(session_id, connection), put=session.said(session_id, "put"))
            # The pages a tool ruled on its target names, as the session read them; None for one it never read.
            context["targets"] = {}
            for ident in checks.target_ids(tool, tool_input):
                entry = session.read_row(session_id, connection, ident)
                if entry is None and session.database_read(session_id, connection, ident):
                    entry = {"pack_row": False, "database_read": True}  # a database fetched whole, not one of the brain's
                context["targets"][ident] = entry
            context["wikis_read"] = session.wikis_read(session_id, connection)  # read whole, and when
            context["place"] = lambda ident: rights.place(session_id, connection, ident)
            context["confirmed"] = rights.confirmed(session_id, connection, tool, tool_input, bindings[connection])
        agent = session.agent_of(session.project_dir(hook_input), bindings)
        if agent.get("agent_id"):
            context["agent_id"] = agent["agent_id"]
        # What the session read decides what a page is part of. A page it never read, and that the
        # binding does not name, is said so to the checks, which refuse the write (fail closed).
        named = checks._binding_ids(bindings[connection]) if connection in bindings else {}
        named_parent = checks.normalize_id(str((bindings.get(connection) or {}).get("parent_page_id") or ""))
        parent = tool_input.get("parent") if tool == "notion-create-pages" else None
        if isinstance(parent, dict) and parent.get("page_id") and connection in bindings:
            entry = session.known_row(session_id, connection, parent["page_id"])
            if entry is not None:
                context["parent_page"] = entry
            ident = checks.normalize_id(str(parent["page_id"]))
            context["parent_seen"] = entry is not None or ident in named or (bool(ident) and ident == named_parent)
            stub = session.stub_of(session_id, connection, ident)
            if stub is not None:  # its latest fetch was seen as a stub
                context["stubs"] = {ident: stub}
        if tool in ("notion-update-page", "notion-create-suggested-edit") and connection in bindings:
            entry = session.read_row(session_id, connection, tool_input.get("page_id"), tool_input)
            ident = checks.normalize_id(str(tool_input.get("page_id")))
            if entry is not None:
                context["pages"] = {ident: entry}
                successors = session.superseding_rows(session_id, connection, ident, entry.get("database"))
                if successors:  # a row this session wrote names this one in its Supersedes
                    context["superseded_by"] = {ident: successors}
            context["page_seen"] = entry is not None or ident in named or (bool(ident) and ident == named_parent)
            stub = session.stub_of(session_id, connection, ident)
            if stub is not None:  # its latest fetch was seen as a stub: no whole rewrite
                context["stubs"] = {ident: stub}
        if tool == "notion-update-page" and connection in bindings and tool_input.get("command") == "update_content":
            import settle  # loaded for the text edits alone

            unasked = settle.unasked_finish(session_id, connection, tool_input, bindings[connection], packs)
            if unasked:  # an earlier session's update, finished alone: only proposed on a person's page
                return decide(checks.DENY, unasked)
        verdict = checks.check_tool_call("mcp__%s__%s" % (connection, tool), tool_input, bindings, packs, context)
        if connection in bindings:
            added = rights.findings(tool, tool_input, bindings, connection, packs, agent, context)
            if added:
                verdict = checks._verdict(list(verdict.findings) + added)
        if verdict.outcome == checks.ASK and set(verdict.checks) - {"agent-rights"} in ({"decision-accepted"}, {"page-active"}, {"document-validated"}):
            row = session.read_row(session_id, connection, tool_input.get("page_id"), tool_input) or {}
            becomes = dict(row.get("properties") or {}, **(checks._written_properties(tool_input) or {}))  # who took it, when this very write says so
            colleagues = checks.named(bindings[connection], context, becomes) if row.get("database") == "Decisions" else []
            if confirm.accepted(session_id, row, tool_input, colleagues):
                return 0  # one of the decisions, wiki pages or documents the person accepted together
        if verdict.outcome == checks.ASK and hook_input.get("permission_mode") in confirm.MODES:
            refusal = confirm.request(session_id, connection, tool, tool_input, verdict.reason)
            return decide(checks.DENY, refusal) if refusal else 0
    except Exception as error:  # noqa: BLE001  (the guard fails closed)
        return decide(checks.DENY, "abrain guard refused this write: the guard failed (%s: %s); run /abrain:doctor" % (
            type(error).__name__, error))
    if verdict.outcome == checks.ALLOW:
        return 0
    return decide(verdict.outcome, verdict.reason)


if __name__ == "__main__":
    sys.exit(main())
