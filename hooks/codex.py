#!/usr/bin/env python3
"""abrain on Codex: one script for every Codex event, which calls the plugin's own hooks.

The rules stay where they are: this file holds none. It turns what Codex sends into what
``start.py``, ``prompt.py``, ``guard.py``, ``observe.py``, ``command.py`` and ``reply.py`` read, runs
them, and turns their answer into one Codex takes. ``hooks/codex.json`` wires it:
``codex.py <start|prompt|guard|after|shell|reply>``.

What differs on Codex (https://learn.chatgpt.com/docs/hooks; the source links are pinned to the
version read, github.com/openai/codex/blob/rust-v0.166.0/codex-rs/):

- **Names.** Every character of a tool's name outside ``[A-Za-z0-9_]`` becomes ``_``
  (codex-mcp/src/mcp/mod.rs, ``sanitize_responses_api_tool_name``): ``notion-create-pages`` of the
  server ``notion-company`` is ``mcp__notion_company__notion_create_pages``. The tool is put back to
  Notion's name and the server to the binding that has that name once written so. When two
  bindings could be meant, or when Codex added a hash because two servers collide, a guarded write
  is refused: a write is never judged by a guess.
- **No question from a hook.** ``permissionDecision: "ask"`` is not supported, and the call goes
  through: what the guard would ask is refused, and the reason says who can make the change.
- **A hook that fails lets the call through**, unless it exits with 2: the guard exits with 2 on
  any error, and before its time runs out.
- **No ``Skill`` tool and no typed-command event.** A skill is loaded by ``$abrain:<name>`` in the
  prompt, or by the model reading its ``SKILL.md`` in the shell. Both record what the guard needs;
  a prompt that starts with ``$abrain:<command>`` runs the command's deterministic part.
- **Shorter results.** Codex shows its model about 10,000 tokens of a tool's result: a page longer
  than that was not read whole, so its text is not replaced whole; a passage that was seen can change.
- The reply check counts the rows a message announces. Its second look reads Claude Code's
  transcript, which Codex has not: it does not run.

Standard library only.
"""

import contextlib
import io
import json
import os
import re
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEARCH_SERVER = "abrain_search"  # mcp.json's « abrain-search », as Codex writes it
SHOWN = 40000  # bytes: 10,000 tokens (models-manager/models.json, truncation_policy), 4 bytes each (utils/string/src/truncate.rs)
GUARD_SECONDS = 15  # codex.json gives the guard 30: past its timeout, Codex would let the call through
_HASH = re.compile(r"_[0-9a-f]{12}$")
_NAMED = re.compile(r"\[\$abrain:([a-z-]+)\]\([^)]*\)|(?<![\w$])\$abrain:([a-z-]+)")
_SKILL_FILE = re.compile(r"\b([a-z-]+)/SKILL\.md\b")


def _load():
    for folder in (str(ROOT / "hooks"), str(ROOT / "lib")):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    import checks
    import session
    return checks, session


def run_hook(name, payload):
    """What ``hooks/<name>.py`` answers to this payload: its JSON, or {} when it says nothing."""
    _load()
    module = __import__(name)
    out, stdin = io.StringIO(), sys.stdin
    sys.stdin = io.StringIO(json.dumps(payload))
    try:
        with contextlib.redirect_stdout(out):
            code = module.main()
    finally:
        sys.stdin = stdin
    if code:
        raise RuntimeError("%s.py exited with %s" % (name, code))
    return json.loads(out.getvalue()) if out.getvalue().strip() else {}


def wording(text):
    """The plugin's messages name Claude Code's ways: said here as a person does them on Codex."""
    return (text.replace("/abrain:", "$abrain:").replace("with the Skill tool", "by reading its SKILL.md in the shell")
            .replace("update or reinstall the plugin (/plugin)", "update or reinstall the plugin (codex plugin)")
            .replace("(/plugin, the Installed tab, Update now)", "(codex plugin)"))


def context_of(answer):
    return wording((answer.get("hookSpecificOutput") or {}).get("additionalContext") or "")


def say(event, *texts):
    text = "\n".join(t for t in texts if t)
    if text:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))
    return 0


# ---------------------------------------------------------------------------------------------
# Names

def sanitized(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", str(name)) or "_"


def notion_tool(name, known):
    """Notion's name of a tool Codex renamed, or None when it is none of Notion's."""
    for candidate in (name, _HASH.sub("", name)):
        candidate = candidate.replace("_", "-")
        if candidate in known:
            return candidate
    return None


def servers_configured():
    """The names of the MCP servers in Codex's own settings, as the person wrote them."""
    home = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()
    try:
        text = (home / "config.toml").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return set()
    return {quoted or bare for quoted, bare in re.findall(r'(?m)^\s*\[mcp_servers\.(?:"([^"\]]+)"|([A-Za-z0-9_-]+))\]', text)}


def connection_named(segment, names):
    """(the connection a server's name on Codex stands for, whether it is certain)."""
    base = _HASH.sub("", segment)
    if base != segment and any(sanitized(n) == base for n in names):
        return None, False  # a hash: two servers of this session have that name
    found = [n for n in names if sanitized(n) == segment]
    if len(found) > 1:
        return None, False
    return (found[0] if found else segment), True


def as_claude_code(payload):
    """(the payload with the tool's name as Claude Code gives it, whether the connection is certain);
    (None, True) when the tool is not one of Notion's."""
    checks, session = _load()
    rest = str(payload.get("tool_name") or "")
    if not rest.startswith("mcp__") or "__" not in rest[5:]:
        return None, True
    segment, name = rest[5:].rsplit("__", 1)
    tool = notion_tool(name, checks.HOSTED_TOOLS)
    if tool is None:
        return None, True
    if segment == SEARCH_SERVER:
        return dict(payload, tool_name="mcp__plugin_abrain_notion__%s" % tool), True
    names = set(session.bound_connections())
    import runs
    run = runs.Store(runs.run_dir(str(payload.get("session_id") or ""))).get("run") or {}
    asked = (run.get("opts") or {}).get("connection")  # $abrain:connect --connection <a name not bound yet>
    if asked:
        names.add(asked)
    connection, certain = connection_named(segment, names)
    if certain and connection == segment and segment not in names:  # not bound yet: the name a binding will take
        connection, certain = connection_named(segment, servers_configured())
    return dict(payload, tool_name="mcp__%s__%s" % (connection or segment, tool)), certain


# ---------------------------------------------------------------------------------------------
# Events

def start(payload):
    text = context_of(run_hook("start", payload))
    _checks, session = _load()
    here = ("On Codex: a tool named here with dashes has underscores (notion-fetch is notion_fetch); a command the skills write "
            "/abrain:<name> is typed $abrain:<name>, first in the message. In abrain's skills, ${CLAUDE_PLUGIN_ROOT} is %s and "
            "${user_config.binding_path} is %s; loading a skill is reading its SKILL.md whole." % (ROOT, session.binding_folder()))
    if not session.guard_off():
        here += " The guard refuses what it would ask a person elsewhere."
    return say("SessionStart", text, here)


def prompt(payload):
    text = str(payload.get("prompt") or "")
    first = _NAMED.match(text.lstrip())
    name = (first.group(1) or first.group(2)) if first else None
    args = text.lstrip()[first.end():].strip() if first else ""
    seen = dict(payload, prompt="/abrain:%s %s" % (name, args)) if first else payload
    said = [context_of(run_hook("prompt", seen))]  # closes the last command's run first
    checks, _session = _load()
    import runs
    typed = {"hook_event_name": "UserPromptExpansion", "session_id": payload.get("session_id"), "cwd": payload.get("cwd")}
    if name:
        event = dict(typed, command_name="abrain:" + name, command_args=args)
        said.append(context_of(run_hook("observe", event)))
        if name in runs.COMMANDS:
            said.append(context_of(run_hook("command", event)))
    for match in _NAMED.finditer(text):  # Codex gives the model every skill the prompt names, wherever it is
        other = match.group(1) or match.group(2)
        if other == name:
            continue
        if "abrain:" + other in checks.WRITE_SKILLS:
            said.append(context_of(run_hook("observe", dict(typed, command_name="abrain:" + other, command_args=""))))
        elif other in runs.COMMANDS:
            said.append("abrain: $abrain:%s did nothing: a command is typed first in the message." % other)
    return say("UserPromptSubmit", *said)


def deny(reason):
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": wording(reason)}}))
    return 0


def guard(payload):
    checks, session = _load()
    if session.guard_off() or not session.bound_connections():
        return 0  # turned off, or nothing is bound here, as in guard.py
    named, certain = as_claude_code(payload)
    if named is None:
        return 0
    if not certain:
        if checks.parse_tool_name(named["tool_name"])[1] not in checks.GUARDED_TOOLS:
            return 0
        return deny("abrain guard refused this write: two Notion connections have the same name once Codex has written it (%s), so the guard "
                    "cannot tell which workspace this is: a person renames one of the MCP servers, or deletes the binding file "
                    "of the name no server has any more" %
                    payload.get("tool_name"))
    # Codex has no AskUserQuestion: the guard's question for the modes without prompts (lib/confirm.py) could never be answered.
    asked = {k: v for k, v in named.items() if k != "permission_mode"}
    answer = (run_hook("guard", asked).get("hookSpecificOutput")) or {}
    outcome, reason = answer.get("permissionDecision"), str(answer.get("permissionDecisionReason") or "")
    if not outcome or outcome == checks.ALLOW:
        return 0
    if outcome == checks.ASK:
        reason += " | Codex has no way for the guard to ask: this session leaves the change unmade and tells the person, who makes it in Notion if they agree"
    return deny(reason)


def bound_already(named):
    """Why ``connect`` stops on a workspace this machine binds under another name, or "". The two
    bindings would hold the same ids, and the guard, here and in Claude Code, refuses in one
    connection the ids of the other. Its ``--parent`` names one structure of several: left alone."""
    checks, session = _load()
    import notionread
    import runs
    connection, tool = checks.parse_tool_name(named["tool_name"])
    run = runs.Store(runs.run_dir(str(named.get("session_id") or ""))).get("run") or {}
    if tool != "notion-get-self" or run.get("command") != "connect" or (run.get("opts") or {}).get("parent"):
        return ""
    bindings, _errors = session.load_bindings()
    here = (notionread.parse_self(named.get("tool_response")) or {}).get("workspace_id")
    other = [n for n, b in sorted(bindings.items()) if here and checks.normalize_id(str(b.get("workspace_id") or "")) == here]
    if connection in bindings or not other:
        return ""
    return ("abrain connect: %s reaches the workspace this machine already binds as %s: nothing is written for %s. A person renames the MCP "
            "server %s to %s in Codex's settings: Codex then uses that binding." % (connection, other[0], connection, connection, other[0]))


def after(payload):
    named, certain = as_claude_code(payload)
    if named is None or not certain:
        return 0  # nothing recorded: the guard then asks for a read
    response = payload.get("tool_response")
    if isinstance(response, dict) and isinstance(response.get("content"), list):
        named["tool_response"] = response["content"]  # Codex gives the whole result object, Claude Code its content
    bound = bound_already(named)
    if bound:
        return say("PostToolUse", bound)
    import notionread
    texts = [b["text"] for b in named.get("tool_response") or [] if isinstance(b, dict) and isinstance(b.get("text"), str)]
    if len("".join(texts).encode("utf-8", "replace")) > SHOWN:
        notionread.SAVED_OVER = 0  # the model was shown a cut result, whatever its length in characters
    os.environ["ABRAIN_WHOLE_RESULTS"] = "on"  # only the hooks' notes go back to Codex: a result given back short would stay whole
    said = [context_of(run_hook("observe", named)), context_of(run_hook("command", named))]
    return say("PostToolUse", *said)


def shell(payload):
    """The model read a write skill's file: what Claude Code's ``Skill`` tool tells the guard there.
    The command names the file and its result shows the skill's own heading."""
    checks, _session = _load()
    command = json.dumps(payload.get("tool_input") or {}, ensure_ascii=False)
    shown = json.dumps(payload.get("tool_response"), ensure_ascii=False)
    said = []
    for name in sorted(set(_SKILL_FILE.findall(command))):
        if "abrain:" + name in checks.WRITE_SKILLS and "# %s\\n" % name in shown:
            said.append(context_of(run_hook("observe", {"hook_event_name": "PostToolUse", "tool_name": "Skill", "session_id": payload.get("session_id"),
                                                        "tool_input": {"skill": "abrain:" + name}})))  # the ids a write needs
    say("PostToolUse", *said)
    return 0


def reply(payload):
    os.environ["ABRAIN_VERIFY"] = "off"  # it reads Claude Code's transcript
    answer = run_hook("reply", payload)
    if answer:
        sys.stdout.write(json.dumps(dict(answer, reason=wording(str(answer.get("reason") or "")))))
    return 0


EVENTS = {"start": start, "prompt": prompt, "guard": guard, "after": after, "shell": shell, "reply": reply}


def main(argv):
    event, raw = argv[1], sys.stdin.read()
    if event == "shell" and "SKILL.md" not in raw:
        return 0  # every other command of the session's shell
    os.environ.pop("CLAUDE_PROJECT_DIR", None)  # Codex started from a Claude Code session: the folder is the input's cwd
    if event == "guard" and hasattr(signal, "SIGALRM"):
        def late(_signum, _frame):
            raise TimeoutError("no verdict after %d seconds" % GUARD_SECONDS)
        signal.signal(signal.SIGALRM, late)
        signal.alarm(GUARD_SECONDS)
    return EVENTS[event](json.loads(raw or "{}"))


if __name__ == "__main__":
    try:
        code = main(sys.argv)
    except BaseException as error:  # noqa: BLE001  (the guard fails closed; the other hooks never stop a turn)
        if sys.argv[1:2] == ["guard"]:
            sys.stderr.write("abrain guard refused this write: the guard failed (%s: %s); run $abrain:doctor\n" % (type(error).__name__, error))
            code = 2
        else:
            sys.stderr.write("abrain: the %s hook failed (%s: %s)\n" % (" ".join(sys.argv[1:2]), type(error).__name__, error))
            code = 1
    sys.exit(code)
