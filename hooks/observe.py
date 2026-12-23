#!/usr/bin/env python3
"""abrain observer: what the guard needs to know of the session, recorded by hooks.

- PostToolUse on the ``Skill`` tool, and UserPromptExpansion on a typed command: the session's
  markers, never written by a skill's own text: ``schema`` for ``abrain:build-workspace``,
  ``abrain:add-entity-type`` and ``abrain:module``; ``write`` for the write skills (``remember``,
  ``ingest``) and for a typed command whose run writes. Recorded by the
  hook's ``session_id``, which a subagent's hooks carry too, so a subagent writes on its parent's
  loads. An input this hook cannot read records nothing: the guard then refuses the write.
- PostToolUse on ``notion-fetch``, ``notion-query-data-sources`` and ``notion-create-pages`` of a
  bound connection: the rows the session has read or created, one file per page (a fetch also
  records whether the page is in the trash; a create that ran in the background records none).
  A fetch the model saw as a stub (Claude Code's "saved to a file" text, or a whole result over
  50,000 characters) marks its page ``stub`` until a fetch the model sees whole.
- PostToolUse on ``notion-update-page``: the update merged into the row already cached, or, when
  it ran in the background, the properties it wrote forgotten until the next fetch.

- After a fetch of an entity page, or an edit of its compiled truth, one line of context says how much of
  the section's size is used (``session.compiled_truth_room``;
  https://code.claude.com/docs/en/hooks#add-context-for-claude).

Prints nothing else. An error is reported on stderr with a non-zero exit, which Claude Code shows
as a non-blocking hook error: the tool call has already run.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import checks  # noqa: E402
import notionread  # noqa: E402
import session  # noqa: E402

READ_TOOLS = {"notion-fetch", "notion-query-data-sources", "notion-create-pages"}


def _markers(name, args):
    """The session markers a skill or a command sets. A command sets them only when its run
    writes: not in a dry run, and add-entity-type and open only with --apply (``runs.applies``).
    A write skill sets ``write`` whatever its arguments."""
    name = str(name or "").strip().lstrip("/")
    command = name.split(":", 1)[-1]
    out = []

    def applies():
        import runs  # the commands' argument rules
        return runs.applies(command, args)

    if session.marker_for_skill(name) == checks.SCHEMA_MARKER and applies():
        out.append(checks.SCHEMA_MARKER)
    if name in checks.WRITE_SKILLS or (name in checks.WRITING_COMMANDS and applies()):
        out.append(checks.WRITE_MARKER)
    return out


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    event = hook_input.get("hook_event_name")
    session_id = str(hook_input.get("session_id") or "")
    if event == "UserPromptExpansion":
        name = hook_input.get("command_name")
        for marker in _markers(name, hook_input.get("command_args")):
            session.set_marker(session_id, marker, "typed /%s" % name)
        return 0
    if event != "PostToolUse":
        return 0
    tool_input = hook_input.get("tool_input") or {}
    if hook_input.get("tool_name") == "Skill":
        name = tool_input.get("skill") or tool_input.get("command") or tool_input.get("name")
        for marker in _markers(name, tool_input.get("args")):
            session.set_marker(session_id, marker, "Skill tool: %s" % name)
        return 0
    bindings, _errors = session.load_bindings()
    if not bindings:
        return 0
    connection, tool = session.connection_of(hook_input, bindings)
    if connection not in bindings:
        return 0
    try:
        packs = checks.load_packs()
    except Exception:  # noqa: BLE001  (titles are a convenience; the rows are kept without them)
        packs = None
    if tool in READ_TOOLS:
        # A result over Claude Code's output limit reaches this hook as a "saved to a file" text:
        # read from that file, or else nothing is recorded (never "no rows"), so the guard asks for
        # a fetch. What the file holds feeds the guard's checks; a fetch the model
        # saw as a stub still marks its page, whose text then takes no edit.
        response, _problem = notionread.full_result(hook_input.get("tool_response"), hook_input.get("transcript_path"))
        if tool == "notion-fetch":
            session.remember_fetch_seen(session_id, connection, tool_input, hook_input.get("tool_response"), response)
        if response is None:
            return 0
        kept = session.remember_read(session_id, connection, tool, tool_input, response, bindings, packs)
        page = kept[0] if kept and tool == "notion-fetch" else None
    elif tool == "notion-update-page":
        changed = session.remember_write(session_id, connection, tool_input, packs, bindings,
                                         tool_response=hook_input.get("tool_response"))
        page = tool_input.get("page_id") if changed and tool_input.get("command") == "update_content" else None
    else:
        return 0
    room = session.compiled_truth_room(session_id, connection, page, bindings, packs) if page else ""
    if room:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": room}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        sys.stderr.write("abrain: what this call showed was not recorded for the guard (%s: %s)\n" % (type(error).__name__, error))
        sys.exit(1)
