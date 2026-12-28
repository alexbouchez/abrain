#!/usr/bin/env python3
"""abrain observer: what the guard needs to know of the session, recorded by hooks.

- PostToolUse on the ``Skill`` tool, and UserPromptExpansion on a typed command: the session's
  markers, never written by a skill's own text: ``schema`` for ``abrain:build-workspace``,
  ``abrain:add-entity-type`` and ``abrain:module``; ``write`` for the write skills (``remember``,
  ``ingest``) and for a typed command whose run writes. Recorded by the
  hook's ``session_id``, which a subagent's hooks carry too, so a subagent writes on its parent's
  loads. ``digest`` for ``abrain:digest``, whose session settles nothing alone. An input this hook cannot read records nothing: the guard then refuses the write.
- PostToolUse on ``notion-fetch``, ``notion-query-data-sources`` and ``notion-create-pages`` of a
  bound connection: the rows the session has read or created, one file per page (a fetch also
  records whether the page is in the trash; a create that ran in the background records none).
  A fetch the model saw as a stub (Claude Code's "saved to a file" text, or a whole result over
  50,000 characters) marks its page ``stub`` until a fetch the model sees whole.
- PostToolUse on ``notion-update-page``: the update merged into the row already cached, or, when
  it ran in the background, the properties it wrote forgotten until the next fetch.

- For an agent whose rights a person chose, where each page read or made sits, and what it is linked to (``rights.remember``).
- PostToolUse on ``AskUserQuestion``: the person's yes to a write the guard put to them (``lib/confirm.py``), and their
  answers to ``/abrain:setup``'s questions (``runs.on_answer``).

- After a fetch of an entity page, or an edit of its compiled truth, one line of context says how much of
  the section's size is used (``session.compiled_truth_room``;
  https://code.claude.com/docs/en/hooks#add-context-for-claude).

- After a page is made in a wiki, one line gives the update that sets what it does not say yet (its Status, Written by, its Author and
  Agent): a page made under a page takes no property at its create (``session.unmarked_note``).

- After a fact or a decision goes to Superseded, or takes the last day it holds, one note when no search of the session could find the pages that restate it (``settle.unsearched``).

- When ``ingest`` loads, one note gives what a write takes from the binding files (``starttext.write_note``), so that none is read.
- Then, and after a fetch in a session that writes, the query that says who wrote a wiki page, when only that query does (``session.author_note``).
- PostToolUse on the ``Skill`` tool for ``abrain:digest``: the reads the typed command's hook would give (``runs.on_expand``).

Prints nothing else. An error is reported on stderr with a non-zero exit, which Claude Code shows
as a non-blocking hook error: the tool call has already run.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import checks  # noqa: E402
import confirm  # noqa: E402
import notionread  # noqa: E402
import rights  # noqa: E402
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
    if name == checks.DIGEST_SKILL:
        out.append(checks.DIGEST_MARKER)
    return out


def give(event, name, session_id):
    """The write note, when the skill that writes rows loads (``starttext.write_note``), and who wrote the pages read so far (``session.author_note``)."""
    if str(name or "").strip().lstrip("/") == "abrain:ingest":
        import starttext
        bindings = session.load_bindings()[0]
        try:
            packs = checks.load_packs()
        except Exception:  # noqa: BLE001  (the write note needs none)
            packs = None
        note = "\n".join(n for n in [starttext.write_note(bindings)] + [
            session.author_note(session_id, c, b, packs) for c, b in bindings.items() if not session.guard_off()] if n)
        if note:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": note}}))
    return 0


def main() -> int:
    hook_input = json.loads(sys.stdin.read() or "{}")
    event = hook_input.get("hook_event_name")
    session_id = str(hook_input.get("session_id") or "")
    if event == "UserPromptExpansion":
        name = hook_input.get("command_name")
        for marker in _markers(name, hook_input.get("command_args")):
            session.set_marker(session_id, marker, "typed /%s" % name)
        return give(event, name, session_id)
    if event != "PostToolUse":
        return 0
    tool_input = hook_input.get("tool_input") or {}
    if hook_input.get("tool_name") == "Skill":
        name = tool_input.get("skill") or tool_input.get("command") or tool_input.get("name")
        for marker in _markers(name, tool_input.get("args")):
            session.set_marker(session_id, marker, "Skill tool: %s" % name)
        if str(name or "").lstrip("/") == checks.DIGEST_SKILL:
            # Loaded by Claude (a scheduled task, a request in other words), no typed command answers it: its reads come from here.
            import runs
            note = runs.on_expand("digest", tool_input.get("args"), session_id, session.project_dir(hook_input))
            sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))
            return 0
        return give(event, name, session_id)
    if hook_input.get("tool_name") == "AskUserQuestion":
        confirm.record(session_id, hook_input.get("tool_response"))
        if (session.session_dir(session_id) / "run" / "run.json").is_file():  # a command is open: setup reads its questions' answers
            import runs
            note = runs.on_answer(session_id, hook_input.get("tool_response"))
            if note:
                sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))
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
    agent = session.agent_of(session.project_dir(hook_input), bindings)
    limited = rights.of(bindings, connection, agent) is not None  # an agent with rights: where each page sits is kept too
    _held = session.hold_records(session_id)  # until this process ends: two results may be recorded at once
    if tool in READ_TOOLS:
        # A result over Claude Code's output limit reaches this hook as a "saved to a file" text:
        # read from that file, or else nothing is recorded (never "no rows"), so the guard asks for
        # a fetch. What the file holds feeds the guard's checks; a fetch the model
        # saw as a stub still marks its page, which then takes no whole rewrite.
        response, _problem = notionread.full_result(hook_input.get("tool_response"), hook_input.get("transcript_path"))
        if tool == "notion-fetch":
            session.remember_fetch_seen(session_id, connection, tool_input, hook_input.get("tool_response"), response,
                                        call=str(hook_input.get("tool_use_id") or ""))
        if response is None:
            return 0
        kept = session.remember_read(session_id, connection, tool, tool_input, response, bindings, packs)
        if limited:
            rights.remember(session_id, connection, tool, tool_input, response, bindings[connection])
        page = kept[0] if kept and tool == "notion-fetch" else None
    elif tool == "notion-update-page":
        confirm.outdated(session_id, tool_input)
        changed = session.remember_write(session_id, connection, tool_input, packs, bindings,
                                         tool_response=hook_input.get("tool_response"))
        if limited:
            rights.remember(session_id, connection, tool, tool_input, hook_input.get("tool_response"), bindings[connection])
        page = tool_input.get("page_id") if changed and tool_input.get("command") == "update_content" else None
    else:
        return 0
    if tool == "notion-create-pages" and kept or tool == "notion-update-page" and changed:
        session.replacement_asked(session_id, connection, bindings[connection], kept if tool == "notion-create-pages" else [tool_input.get("page_id")])
    note = session.compiled_truth_room(session_id, connection, page, bindings, packs, aim=tool == "notion-fetch") if page else ""
    ended = checks._normalize_properties(tool_input.get("properties")) if tool == "notion-update-page" and changed and tool_input.get("properties") else {}
    if checks._first(ended.get("Status")) == "Superseded" or ended.get("Valid to") or ended.get("Valid until"):
        import settle  # loaded as a row is retired, or takes its last day, alone

        path = hook_input.get("transcript_path")
        note = "\n".join(n for n in (settle.told(settle.unsearched(session_id, bindings, path, "told")),
                                     settle.pointed(settle.standing(session_id, bindings, path, "told"), "told")) if n)
    if tool == "notion-fetch" and page and not note and checks.WRITE_MARKER in session.markers(session_id):
        note = session.author_note(session_id, connection, bindings[connection], packs, page)
    if tool == "notion-create-pages" and kept:
        note = session.unmarked_note(*session.unmarked_of(session_id, connection, bindings[connection], packs, agent.get("agent_id"), only=kept))
    if note:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # noqa: BLE001
        sys.stderr.write("abrain: what this call showed was not recorded for the guard (%s: %s)\n" % (type(error).__name__, error))
        sys.exit(1)
