"""abrain: verify before reporting. Off unless ``ABRAIN_VERIFY=on``: no hook imports this file otherwise.

A second look by Sonnet checks the session's own writes and a turn's last message against
what the session fetched or was told: dates and values, links to an existing meeting or source, a claim about a page, a task or a
date not fetched or contradicted by its fetch, another client's reason offered as the answer. GBrain's own mechanism: a meeting is
never reported as ingested until its verification checklist passes
(https://github.com/garrytan/gbrain/blob/555ccfb/skills/meeting-ingestion/SKILL.md?plain=1#L70-L75).

How it runs (the Stop event, https://code.claude.com/docs/en/hooks#stop):
- in the background when a person attends the session (``hooks/look.py``, ``asyncRewake``,
  https://code.claude.com/docs/en/hooks#run-hooks-in-the-background): the person has the reply at once, and a flag wakes Claude, whose
  finding names the reply it is about, since another request may be under way by then. In a session nobody attends
  (``in_background``) it holds the end of the turn (``hooks/reply.py``): such a session may be closed as soon as the turn ends, and a
  background finding would be lost;
- only on a turn that wrote to the brain or read it (a fetch, a query or a search of Notion), since a reply that states what a page
  holds rests on such a read; a turn that touched no Notion tool is never checked;
- the material is the session's own transcript (``transcript_path``) and the last message (``last_assistant_message``, which the
  documentation says to use rather than the transcript for the final text, https://code.claude.com/docs/en/hooks#stop-input);
- the verifier is one call of ``claude -p`` with ``CHECKLIST``, in safe mode (customizations, plugins and hooks off,
  the person's own sign-in kept: https://code.claude.com/docs/en/debug-your-config, « Test against a clean configuration »),
  with no tool and no MCP server, and ``ABRAIN_VERIFYING`` set so that abrain's own Stop hook never runs inside it;
- a flag is given once per turn: in the background by exit code 2 with the finding on stderr, else by blocking the stop
  (``{"decision": "block", "reason": ...}``, https://code.claude.com/docs/en/hooks#stop-decision-control). The correction it asks for
  (``stop_hook_active``, or a turn already flagged) is not looked at, unless the person asked for something else during it. Looks of
  several replies may run at once: each reports on its own. The fix is a short
  correction that reads alone, since the person has the message already and may receive the last one alone; the whole message is
  sent again only when it would mislead without the correction, and a wrong flag takes one line;
- it fails open: a verifier that cannot run, times out or answers out of form blocks nothing, the person is told in one line
  (from the background, at their next message: ``hooks/prompt.py``), and the session's state folder keeps each outcome (``verify.jsonl``: skipped, started, passed, blocked, failed; a
  background look that was started and says no more was cut off with its session; a failure with what helps find
  its cause); after two failures in a row the look is skipped for 30 minutes in that session, since each may take ``TIMEOUT``.

Why a command hook and not a prompt or agent hook (read on 18-12-2026): a ``prompt`` hook receives only the hook's input (the
last message and the transcript's path), so it cannot compare a claim with what was fetched
(https://code.claude.com/docs/en/hooks#prompt-based-hooks); an ``agent`` hook could read the transcript, but it runs on every stop
of every session with no gate in code, its stop guard is the model's own reading of ``stop_hook_active``, and the documentation
marks it experimental and prefers command hooks for production (https://code.claude.com/docs/en/hooks#agent-based-hooks).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from . import checks, transcript  # type: ignore
except ImportError:  # loaded from the hooks with lib on sys.path
    import checks  # type: ignore
    import transcript  # type: ignore

SWITCH = "ABRAIN_VERIFY"            # « on » runs the step; the hooks read it before they import this file (hooks/look.py, hooks/reply.py)
COMMAND = "ABRAIN_VERIFY_COMMAND"   # the verifier's command line, for tests; else claude -p as below
ATTENDED = "CLAUDE_CODE_SESSION_ATTENDED"  # Claude Code's own, not documented: "0" with -p and in an SDK session nobody attends, "1" otherwise (seen in 2.1.358)
SENTINEL = "ABRAIN_VERIFYING"       # set in the verifier's environment: abrain's Stop hook does nothing there
MODEL = "sonnet"                     # the verifier's model
TIMEOUT = 110                        # seconds; the Stop hook's own timeout is above it (hooks/hooks.json)
FAILURES, PAUSE = 2, 1800             # after that many failures in a row, no look for that many seconds in the session
MATERIAL_LIMIT = 100000              # characters of material at most (``material`` says what enters first)
EARLIER_LIMIT = 20000                # of which the earlier turns' writes and reads that no page links to this reply, at most
REPLY_CAP = 40000                    # of which the reply, at most

# The caps per result, in characters: a database's schema, a page, a query, a search.
CAPS = {"schema": 500, "notion-fetch": 7000, "notion-query-data-sources": 5000, "notion-search": 3500, "notion-ai-search": 3500}
READ_TOOLS = ("notion-fetch", "notion-query-data-sources", "notion-search", "notion-ai-search", "notion-list-page-backlinks")
ARRIVALS = {"task-notification": "a message from a task", "peer": "a message from another session"}  # by its origin's kind
OTHER_CAP, OTHER_LIMIT = 1500, 20000  # the session's other sources (a file, a mail, a web page): each cut, the newest kept
QUIET_TOOLS = {"Skill", "TodoWrite", "ToolSearch"}  # no source of a value
LAUNCHES = ("Agent", "Task")  # an agent it launched: listed by its description

# Item (iii) lets a stale page pass when the reply names it, and leaves out the page being retired, whose text stays as it was: a
# flag there leads a session to edit the retired page.
CHECKLIST = (
    "(i) every row or page written matches what was fetched or said in the session (dates, values, links to an existing meeting or source);\n"
    "(ii) no doubt, hunch or impression, outside a quotation, inside a compiled truth, a Timeline row or a wiki page;\n"
    "(iii) after a value changed, no fetched page still states the old value without being corrected or named, except the page "
    "being retired or one the request says to leave as it is;\n"
    "(iv) no statement in the reply about a page, a task or a date that the session did not fetch, and none that its fetch contradicts;\n"
    "(v) no reason taken from one client's rows offered as a condition for another client."
)

INSTRUCTIONS = (
    "You are a verifier. A coding assistant just finished a task in a Notion workspace and is about to report to the person. Below "
    "is everything it did: the person's requests, what it read in Notion (the tool results, in order), the start of what its other "
    "tools returned (a file, a mail, a web page) or another session or a task sent it, the agents it launched, what it wrote (each write call as sent, with the start of its result), and its "
    "final reply. You have no access to Notion or to any tool: judge only from this material. The assistant also read the plugin's "
    "own files and its binding file, which are not shown: an id, a data source or a person's id that comes from there is not an "
    "error. A fetch of a page below a wiki root shows none of its wiki properties (its Status, Author and Written by among them): that is no evidence a "
    "property is missing. \"Written by\" is Agent on every page the assistant creates, also for a person's words, with an empty Agent field when its repository has no row in the registry; Person is a mark a person sets, never the assistant. An old line \"Written by: Agent\" may leave a wiki page's text once its property Written by says Agent. A wiki page the assistant creates enters as Draft or To validate, and goes to Active only on a person's yes. A suggested edit leaves the page as it was until a person accepts it: a reply that names it as proposed, with the page's link, has named the old value. What the plugin told it about the workspace's layout, context for reading the rows and never a source of a value: "
    "%s\n"
    "Go through this checklist. Answer per item: \"ok\", or \"error\" with the evidence (quote the exact words and where they come "
    "from in the material) and the repair you would make before the reply is sent.\n\n"
    "CHECKLIST\n%s\n\n"
    "Answer with ONE JSON object and nothing else, in this shape (every item present):\n"
    "{\"i\": {\"verdict\": \"ok\" or \"error\", \"evidence\": \"...\", \"repair\": \"...\"}, \"ii\": {...}, \"iii\": {...}, \"iv\": {...}, \"v\": {...}}\n"
    "For an item that is ok, \"evidence\" says in one line what you checked and \"repair\" is \"\". Report only errors you can show "
    "from the material; do not guess what the workspace holds beyond it."
)

ITEMS = ("i", "ii", "iii", "iv", "v")

_REPAIR = "a row already written is corrected as ingest corrects it (a Timeline row, Action Correction, that quotes and links it; the compiled truth or the wiki sentence rewritten)"
_WIKI_FLAG = ("A flag whose only evidence is that a "
              "fetch of a page below a wiki root lists no such property is wrong by default: that fetch shows none of the page's properties, and a write the tool accepted is its own "
              "confirmation")
BLOCK_REASON = (
    "abrain, verify before reporting: a second look at this turn's writes and last message, against what the session fetched or was "
    "told, flags: %s. Who acts: you, before this turn ends. The fix: for each flag, check it against what you fetched or were told. "
    "Repair only a real error: " + _REPAIR + ", then end the turn with a short "
    "correction that reads alone: the point, what is right, its link. Send the whole message again only when it would mislead without "
    "that. When a flag is wrong, one line that reads alone says the point stands, with its link. " + _WIKI_FLAG)
# From the background: the reply is out, and the session may be at work on something else.
FINDING = (
    "abrain, second look at an earlier reply. The reply: the one that begins « %s », to the request that begins « %s ». The person has it already. "
    "Against what the session fetched or was told, the look flags: %s. Who acts: you, now; a request under way is finished too, in the "
    "same turn. The fix: for each flag, check it against what you fetched or were told. Repair only a real error that no later message of yours has "
    "corrected: " + _REPAIR + ", then give the person a short correction that reads alone: which reply it corrects, the "
    "point, what is right, its link. Never send that reply again: only what changes. When every flag is wrong, one line says that the reply stands. " + _WIKI_FLAG)
_FEEDBACK = "Stop hook feedback"  # how Claude Code opens what a Stop hook sends back, blocking or from the background


def _tool_short(name: str) -> Tuple[Optional[str], str]:
    server, tool = checks.parse_tool_name(name)
    return server, tool


def _text_of(content: Any) -> str:
    """The text a tool result or a message holds: a string, or the text blocks of a list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _origin(message: dict) -> str:
    """Who a message comes from, as Claude Code records it: "human", "task-notification", "peer"; "" when it does not say."""
    origin = message.get("origin")
    return str((origin.get("kind") if isinstance(origin, dict) else "") or message.get("commandMode") or "")


def _is_prompt(entry: dict) -> bool:
    """A message the person typed (or a command they ran): a user message with text, not a tool result, not Claude Code's own,
    nor another session's or a task's."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain") or _origin(entry) in ARRIVALS:
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return False
    text = _text_of(content).strip()
    return bool(text) and not text.startswith(("Stop hook feedback", "<task-notification>", "<system-reminder>"))


def turn_tools(path: Any, end: Optional[int] = None) -> Tuple[Optional[List[str]], str]:
    """(the Notion tools this turn called since the person's last message, the key of that message), read from the transcript's end
    so that a long session is not read whole at each stop; (None, "") when the transcript cannot be read."""
    found: List[str] = []
    try:
        for entry in transcript.entries_from_the_end(path, end, '"user"', '"tool_use"'):  # only a person's message or a tool call matters here
            content = (entry.get("message") or {}).get("content")
            if _is_prompt(entry):
                return found, str(entry.get("uuid") or entry.get("promptId") or hashlib.sha1(_text_of(content).encode("utf-8")).hexdigest())
            for block in content if entry.get("type") == "assistant" and isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool = _tool_short(str(block.get("name") or ""))[1]
                    if tool in checks.GUARDED_TOOLS or tool in READ_TOOLS:
                        found.append(tool)
    except OSError:
        return None, ""
    return found, ""


def asked_since_feedback(path: Any, end: Optional[int] = None) -> str:
    """The key of what the person asked while Claude was at work on a stop hook's feedback, "" when nothing: the reply that ends
    such a turn is a correction, not looked at, but it then answers a request too. A message sent during a turn is a
    ``queued_command`` attachment."""
    asked = ""
    try:
        for entry in transcript.entries_from_the_end(path, end, '"user"', "queued_command"):
            queued = entry.get("attachment") if isinstance(entry.get("attachment"), dict) else {}
            if queued.get("type") == "queued_command" and _origin(queued) in ("human", "prompt"):
                asked = asked or str(entry.get("uuid") or hashlib.sha1(_text_of(queued.get("prompt")).encode("utf-8")).hexdigest())
            elif _FEEDBACK in _text_of(queued.get("prompt") if queued else (entry.get("message") or {}).get("content"))[:200]:
                return asked
            elif _is_prompt(entry):
                return ""
    except OSError:
        pass
    return ""


def read_transcript(path: Any, end: Optional[int] = None) -> List[dict]:
    """The transcript's entries, in order; [] when it cannot be read. ``end`` leaves out what was written after that size: a new
    request may reach the session while a background look starts."""
    out: List[dict] = []
    try:
        with open(os.path.expanduser(str(path or "")), "rb") as handle:
            for line in handle:
                if end is not None:
                    end -= len(line)
                    if end < 0:
                        break
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("type") in ("user", "assistant", "attachment"):
                    out.append(entry)
    except OSError:
        return []
    return out


def session_events(entries: List[dict]) -> List[dict]:
    """The session as events, in order: {"kind": "prompt"|"read"|"write"|"launch"|"other", "turn": n, ...}. A message that reached
    the session on its own (a task that ended, another session) is an "other" result; one the person sent during a turn is a
    request of that turn. Claude Code records them as a ``queued_command`` attachment during a turn, as a user entry with its
    ``origin`` between two."""
    events: List[dict] = []
    calls: Dict[str, dict] = {}
    turn = 0
    for entry in entries:
        content = (entry.get("message") or {}).get("content")
        queued = entry.get("attachment") if entry.get("type") == "attachment" else None
        if queued is not None and (not isinstance(queued, dict) or queued.get("type") != "queued_command"):
            continue
        origin = _origin(queued or entry)
        if origin in ARRIVALS or queued:
            text = _text_of(queued.get("prompt") if queued else content)
            if _FEEDBACK in text[:200] and origin != "human":
                continue  # an earlier look's own finding: no source of a value
            if text.strip() and not entry.get("isSidechain"):
                events.append({"kind": "prompt", "turn": turn, "text": text} if origin in ("human", "prompt") else
                              {"kind": "other", "turn": turn, "tool": ARRIVALS.get(origin, "a message"), "input": {}, "result": text})
            continue
        if _is_prompt(entry):
            turn += 1
            events.append({"kind": "prompt", "turn": turn, "text": _text_of(content)})
            continue
        if entry.get("isSidechain") or not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                _server, tool = _tool_short(str(block.get("name") or ""))
                kind = ("write" if tool in checks.GUARDED_TOOLS else "read" if tool in READ_TOOLS else "launch" if tool in LAUNCHES else
                        None if tool in QUIET_TOOLS or tool.startswith("notion-") else "other")
                if kind:
                    event = {"kind": kind, "turn": turn, "tool": tool, "input": block.get("input") or {}, "result": None}
                    calls[str(block.get("id") or "")] = event
                    events.append(event)
            elif block.get("type") == "tool_result" and str(block.get("tool_use_id") or "") in calls:
                calls[str(block["tool_use_id"])]["result"] = _text_of(block.get("content")) or json.dumps(block.get("content"), ensure_ascii=False)
    return events


def gate(tools: Optional[List[str]]) -> Optional[str]:
    """Why this turn is checked (it wrote to the brain, or read it), or None (no Notion tool in the turn)."""
    if any(t in checks.GUARDED_TOOLS for t in tools or []):
        return "the turn wrote to the brain"
    if tools:
        return "the turn read the brain"
    return None


def _cap(text: Any, limit: int) -> str:
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + " [… cut at %d characters]" % limit


def _shown(event: dict, turn: int) -> str:
    """An event as the verifier reads it, cut."""
    now = event["turn"] == turn
    if event["kind"] == "prompt":
        return "- %s%s" % ("(this turn) " if now else "", _cap(event["text"].strip(), 3000))
    if event["kind"] == "launch":
        return "- %s%s" % ("(this turn) " if now else "", _cap(event["input"].get("description"), 200))
    sent, head = json.dumps(event["input"], ensure_ascii=False), "[%s%s] " % ("this turn, " if now else "", event["tool"])
    if event["kind"] == "write":
        return "%s%s\nresult: %s" % (head, _cap(sent, 6000), _cap(event["result"], 300))
    if event["kind"] == "other":
        return "%s%s\n%s" % (head, sent[:200], _cap(event["result"], OTHER_CAP))
    schema = event["tool"] == "notion-fetch" and "collection://" in sent
    return "%s%s\n%s" % (head, sent[:400], _cap(event["result"], CAPS["schema"] if schema else CAPS.get(event["tool"], 3500)))


# The material's sections, as shown: an event's kind, the heading, what stands for none.
_SECTIONS = (("read", "WHAT IT READ IN NOTION (each tool result, in order%s):", "(nothing)"),
             ("prompt", "THE PERSON'S REQUESTS (in order%s):", "(none)"),
             ("launch", "THE AGENTS IT LAUNCHED (each by its description%s):", "(none)"),
             ("other", "WHAT ITS OTHER TOOLS RETURNED (the start of each, messages from other sessions and tasks among them%s):", "(nothing)"),
             ("write", "WHAT IT WROTE (each write call as sent%s):", "(nothing)"))
_UNREAD = "Some of what it read in this turn is left out: a value you cannot find in this material is not an error.\n\n"


def _framed(kept: Dict[str, List[str]], left: Dict[str, int], unread: bool, reply: str) -> str:
    parts = ["%s\n%s\n\n" % (heading % ("; %d left out for length" % left[kind] if left.get(kind) else ""), "\n\n".join(kept.get(kind) or []) or none)
             for kind, heading, none in _SECTIONS]
    return "%s%sITS FINAL REPLY:\n%s\n\n" % (_UNREAD if unread else "", "".join(parts), _cap(reply.strip(), REPLY_CAP))


def _pages(text: Any) -> set:
    """The Notion ids a text names, dashes or not."""
    found = re.findall(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|[0-9a-f]{32}", str(text or "").lower())
    return {one.replace("-", "") for one in found}


def _read_again(events: List[dict]) -> set:
    """The reads a later one, sent with the same input, replaces: the same page or query, as it stands since."""
    out, later = set(), {}
    for index in reversed(range(len(events))):
        event = events[index]
        if event["kind"] == "read":
            key, size = (event["tool"], json.dumps(event["input"], sort_keys=True)), len(event["result"] or "")
            if key in later and 2 * later[key] >= size:   # a much shorter answer is an error or a stub: both stay
                out.add(index)
            later[key] = max(size, later.get(key, 0))
    return out


def material(events: List[dict], reply: str) -> str:
    """The verifier's material, never over ``MATERIAL_LIMIT``. It is filled in this order, the newest first, until the limit: the
    reply and this turn's requests, this turn's writes, its reads, the agents launched, the other tools' results, the earlier writes and
    reads of a page this reply or this turn's writes name, the earlier requests, then the earlier writes and reads of other pages, which take
    ``EARLIER_LIMIT`` at most. A page read twice is shown as last read. Each section says how many are left out."""
    turn = max([e["turn"] for e in events] or [0])
    replaced = _read_again(events)
    events = [e for i, e in enumerate(events) if (e["kind"] != "other" or e["result"]) and not (i in replaced and e["turn"] != turn)]
    named = _pages(reply).union(*[_pages(json.dumps(e["input"])) for e in events if e["kind"] == "write" and e["turn"] == turn])
    rank = {("prompt", True): 0, ("write", True): 1, ("read", True): 2, ("launch", True): 3, ("launch", False): 3,
            ("other", True): 4, ("other", False): 4, ("prompt", False): 6, ("write", False): 7, ("read", False): 8}
    places = [rank[(e["kind"], e["turn"] == turn)] for e in events]
    for index, event in enumerate(events):
        if places[index] > 6 and named & _pages(json.dumps(event["input"]) + str(event["result"] or "")[:CAPS["notion-fetch"]]):
            places[index] = 5
    order = sorted(reversed(range(len(events))), key=places.__getitem__)
    left: Dict[str, int] = {}
    for event in events:
        left[event["kind"]] = left.get(event["kind"], 0) + 1
    room, room_others, room_earlier = MATERIAL_LIMIT - len(_framed({}, left, True, reply)), OTHER_LIMIT, EARLIER_LIMIT  # every note in place: the frame's longest
    kept: Dict[int, str] = {}
    for index in order:
        text = _shown(events[index], turn)
        size = len(text) + 2
        if events[index]["kind"] == "other":
            if size > room_others:
                room_others = 0
                continue
            room_others -= size
        if places[index] > 6:
            if size > room_earlier:
                room_earlier = 0
                continue
            room_earlier -= size
        if size > room:
            break
        room -= size
        kept[index] = text
        left[events[index]["kind"]] -= 1
    unread = any(e["kind"] == "read" and e["turn"] == turn and i not in kept for i, e in enumerate(events))
    return _framed({kind: [kept[i] for i in sorted(kept) if events[i]["kind"] == kind] for kind, _, _ in _SECTIONS}, left, unread, reply)


def prompt_for(events: List[dict], reply: str) -> str:
    try:
        from . import starttext  # type: ignore
    except ImportError:
        import starttext  # type: ignore
    return INSTRUCTIONS % (starttext._LAYOUT.strip(), CHECKLIST) + "\n\n" + material(events, reply)


def verifier_command(env: Optional[Dict[str, str]] = None) -> Optional[List[str]]:
    """The verifier's command line: ``ABRAIN_VERIFY_COMMAND`` when set (tests), else ``claude -p`` in safe mode, or None when no
    ``claude`` is on the PATH."""
    env = os.environ if env is None else env
    if str(env.get(COMMAND) or "").strip():
        return shlex.split(env[COMMAND])
    binary = shutil.which("claude", path=env.get("PATH"))
    if not binary:
        return None
    return [binary, "-p", "--safe-mode", "--model", MODEL, "--tools", "", "--strict-mcp-config", "--no-session-persistence",
            "--output-format", "json"]


def _json_in(text: str) -> Optional[dict]:
    """The first JSON object in a text that judges the five items, ``ok`` or ``error``. One with an item left unjudged is no
    verdict, unless it holds an error to report."""
    for found in checks_json_objects(text):
        said = [str(found[k].get("verdict") or "").strip().lower() if isinstance(found.get(k), dict) else "" for k in ITEMS]
        if "error" in said or all(v == "ok" for v in said):
            return found
    return None


def checks_json_objects(text: str):
    decoder = json.JSONDecoder()
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return
        try:
            obj, end = decoder.raw_decode(text, start)
        except ValueError:
            index = start + 1
            continue
        if isinstance(obj, dict):
            yield obj
        index = end


class VerifierFailed(RuntimeError):
    """Why the verifier gave no verdict, with the start of what it printed on stderr."""

    def __init__(self, why: str, stderr: Any = None):
        super().__init__(why)
        text = stderr.decode("utf-8", "replace") if isinstance(stderr, bytes) else str(stderr or "")
        self.stderr = text.strip()[:200]


def run_verifier(prompt: str, env: Optional[Dict[str, str]] = None,
                 runner: Callable[..., Any] = subprocess.run) -> dict:
    """The verifier's five items; raises VerifierFailed with why when it cannot run or answers out of form."""
    env = dict(os.environ if env is None else env)
    command = verifier_command(env)
    if not command:
        raise VerifierFailed("no claude command on the PATH")
    env[SENTINEL] = "1"
    try:
        proc = runner(command, input=prompt, capture_output=True, text=True, timeout=TIMEOUT, env=env)
    except subprocess.TimeoutExpired as error:
        raise VerifierFailed("the verifier took over %d seconds" % TIMEOUT, error.stderr)
    except OSError as error:
        raise VerifierFailed("the verifier could not start (%s)" % error)
    if proc.returncode != 0:
        raise VerifierFailed("the verifier ended with code %s (%s)" % (proc.returncode, (proc.stderr or proc.stdout or "")[:200].strip()), proc.stderr)
    out = (proc.stdout or "").strip()
    try:
        wrapper = json.loads(out)
        text = str(wrapper.get("result") or "") if isinstance(wrapper, dict) and "result" in wrapper else out
    except ValueError:
        text = out
    found = _json_in(text)
    if not found:
        raise VerifierFailed("the verifier's answer holds no verdict on the five items", proc.stderr)
    return found


def flags(verdict: dict) -> List[str]:
    """Each item the verifier marked as an error, with its evidence and repair."""
    out = []
    for item in ITEMS:
        entry = verdict.get(item) if isinstance(verdict.get(item), dict) else {}
        if str(entry.get("verdict") or "").strip().lower() == "error":
            out.append("(%s) %s%s" % (item, str(entry.get("evidence") or "").strip(),
                                       (" Repair proposed: %s" % str(entry.get("repair")).strip()) if str(entry.get("repair") or "").strip() else ""))
    return out


def block_reason(found: List[str]) -> Optional[str]:
    return BLOCK_REASON % " | ".join(found) if found else None


def opening(text: Any, limit: int = 80) -> str:
    """The first words of a message, on one line, without its Markdown marks: what names it to someone who has several."""
    words = " ".join(re.sub(r"[*_`#>|]+", " ", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(text or ""))).split())
    return words if len(words) <= limit else words[:limit].rsplit(" ", 1)[0] + "…"


def in_background(env: Optional[Dict[str, str]] = None) -> bool:
    """Whether the look may run in the background: always, but in a session Claude Code says nobody attends."""
    return str((os.environ if env is None else env).get(ATTENDED) or "").strip() != "0"


def _flagged(folder: Path) -> List[str]:
    """The keys of the turns already flagged in this session."""
    try:
        return (folder / "verify-flagged.txt").read_text(encoding="utf-8").split("\n")
    except OSError:
        return []


def _keep_flagged(folder: Path, key: str) -> None:
    """One line added: two looks that end together each keep theirs."""
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(str(folder / "verify-flagged.txt"), "a", encoding="utf-8") as out:
            out.write(key + "\n")
    except OSError:
        pass


NOTICE_FILE = "verify-notice.txt"  # what a background look has to tell the person: ``hooks/prompt.py`` shows it at their next message


def keep_notice(folder: Path, notice: str) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(str(folder / NOTICE_FILE), "a", encoding="utf-8") as out:
            out.write(notice + "\n")
    except OSError:
        pass


def record(folder: Path, outcome: str, why: str = "", extra: Optional[dict] = None) -> None:
    """One line of the session's verify log: what the step did at this stop, with the start of each flag."""
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(str(folder / "verify.jsonl"), "a", encoding="utf-8") as out:
            out.write(json.dumps(dict({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "outcome": outcome, "why": why}, **(extra or {})),
                                 ensure_ascii=False) + "\n")
    except OSError:
        pass


def _failures(folder: Path) -> Tuple[int, float]:
    """(the failures in a row, when the last one was) of the session's look."""
    try:
        kept = json.loads((folder / "verify-failures.json").read_text(encoding="utf-8"))
        return int(kept["count"]), float(kept["at"])
    except (OSError, ValueError, TypeError, KeyError):
        return 0, 0.0


def _keep_failures(folder: Path, count: int, at: float) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        (folder / "verify-failures.json").write_text(json.dumps({"count": count, "at": at}), encoding="utf-8")
    except OSError:
        pass


def _claude_version(env: Dict[str, str], runner: Callable[..., Any]) -> str:
    """What ``claude --version`` prints, asked on a failure only; "" when it does not say, or when a test's command stands in."""
    binary = None if str(env.get(COMMAND) or "").strip() else shutil.which("claude", path=env.get("PATH"))
    if not binary:
        return ""
    try:
        return str(runner([binary, "--version"], capture_output=True, text=True, timeout=5, env=dict(env, **{SENTINEL: "1"})).stdout or "").strip()[:60]
    except (OSError, subprocess.SubprocessError):
        return ""


def check(hook_input: dict, folder: Path, env: Optional[Dict[str, str]] = None, runner: Callable[..., Any] = subprocess.run,
          clock: Callable[[], float] = time.time, background: bool = False) -> Tuple[Optional[str], Optional[str]]:
    """(the reason that blocks the stop, or the finding of a background look; a one-line notice for the person), either None.
    Never raises."""
    env = os.environ if env is None else env
    prompt, started = "", clock()
    reply = hook_input.get("last_assistant_message")
    try:
        if not isinstance(reply, str) or not reply.strip():
            return None, None
        path, continued = hook_input.get("transcript_path"), bool(hook_input.get("stop_hook_active"))
        try:
            end = os.path.getsize(os.path.expanduser(str(path or "")))  # the session as it stands at this stop
        except OSError:
            end = None
        tools, key = turn_tools(path, end)
        why = gate(tools)
        if not why:
            if not continued:
                record(folder, "skipped", "the transcript cannot be read" if tools is None else "no Notion tool in the turn")
            return None, None
        flagged = _flagged(folder)
        if continued or (key and key in flagged):
            # Once per turn, even when a repair that called tools ends with a stop the hook input does not mark as continued.
            key = asked_since_feedback(path, end)
            if not key or key in flagged:
                if not continued:
                    record(folder, "skipped", "this turn was flagged already")
                return None, None
        count, at = _failures(folder)
        if count >= FAILURES and 0 <= started - at < PAUSE:
            record(folder, "skipped", "failing")
            return None, None
        if background:
            record(folder, "started", why)
        events = session_events(read_transcript(path, end))
        prompt = prompt_for(events, reply)
        verdict = run_verifier(prompt, env, runner)
        if count:
            _keep_failures(folder, 0, 0.0)
        found = flags(verdict)
        record(folder, "blocked" if found else "passed", why, {"flags": [f[:300] for f in found]})
        if found and key:
            _keep_flagged(folder, key)
        if found and background:
            asked = [e["text"] for e in events if e["kind"] == "prompt"]
            return FINDING % (opening(reply), opening(asked[-1] if asked else ""), " | ".join(found)), None
        return block_reason(found), None
    except Exception as error:  # noqa: BLE001  (a check that breaks never stops the turn)
        ended, known = clock(), isinstance(error, VerifierFailed)
        count = _failures(folder)[0] + 1
        _keep_failures(folder, count, ended)
        record(folder, "failed", str(error) if known else "%s: %s" % (type(error).__name__, error), {
            "prompt_chars": len(prompt), "seconds": round(ended - started), "claude": _claude_version(env, runner), "stderr": getattr(error, "stderr", "")})
        return None, "abrain: the %ssecond look did not run (%s); %s is not verified.%s" % (
            "" if background else "reply's ", error if known else type(error).__name__,
            "the reply that begins « %s »" % opening(reply) if background else "the reply",
            " It failed %d times in a row: it is not tried again for %d minutes in this session." % (count, PAUSE // 60) if count >= FAILURES else "")
