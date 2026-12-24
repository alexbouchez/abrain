#!/usr/bin/env python3
"""abrain guard: the PreToolUse hook on the Notion write tools, and on the
hosted connection's other tools that can remove or falsify an entity's ① or ④ (``checks.HOSTED_TOOLS``).

Reads the hook's JSON on stdin, the binding files of this machine, the packs and what the session
has read (``lib/session.py``), never Notion, and judges the call with ``lib/checks.py``.

- allow: prints nothing and exits 0, so Claude Code's own permission settings still apply;
- deny or ask: prints ``hookSpecificOutput.permissionDecision`` with its reason and exits 0;
- a machine with no binding folder is not bound: every call is left alone;
- a write to a bound workspace from a session that has loaded none of the plugin's write skills,
  and typed none of its commands that write, is refused (``hooks/observe.py`` records the loads);
  a tool ruled on its target alone (``checks.TARGET_TOOLS``) needs no write skill: it is judged on the page
  or database it names, from what the session read of it (``context["targets"]``);
- an error inside the guard denies the call with its reason; a guard that cannot start or
  times out blocks it through ``onFailure: "block"`` in ``hooks.json``.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import checks  # noqa: E402
import session  # noqa: E402


def decide(outcome: str, reason: str) -> int:
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": outcome, "permissionDecisionReason": reason}}))
    return 0


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    bindings, errors = session.load_bindings()
    if not bindings and not errors:
        return 0
    try:
        connection, tool = session.connection_of(hook_input, bindings)
        if tool not in checks.GUARDED_TOOLS:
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
            context["chat_sources"] = session.chat_sources(session_id, connection)  # the conversation's own rows: not held
        if connection in bindings:
            # The pages a tool ruled on its target names, as the session read them; None for one it never read.
            context["targets"] = {}
            for ident in checks.target_ids(tool, tool_input):
                entry = session.read_row(session_id, connection, ident)
                if entry is None and session.database_read(session_id, connection, ident):
                    entry = {"pack_row": False, "database_read": True}  # a database fetched whole, not one of the brain's
                context["targets"][ident] = entry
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
            if stub is not None:  # its latest fetch was seen as a stub: no page goes under it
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
            if stub is not None:  # its latest fetch was seen as a stub: its text takes no edit
                context["stubs"] = {ident: stub}
        verdict = checks.check_tool_call("mcp__%s__%s" % (connection, tool), tool_input, bindings, packs, context)
    except Exception as error:  # noqa: BLE001  (the guard fails closed)
        return decide(checks.DENY, "abrain guard refused this write: the guard failed (%s: %s); run /abrain:doctor" % (
            type(error).__name__, error))
    if verdict.outcome == checks.ALLOW:
        return 0
    return decide(verdict.outcome, verdict.reason)


if __name__ == "__main__":
    sys.exit(main())
