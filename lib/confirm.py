"""abrain: a person's yes to a write the guard puts to them, in the permission modes where the guard's own question
may not reach them.

A PreToolUse hook's ``"ask"`` prompts the person (https://code.claude.com/docs/en/hooks#pretooluse-decision-control). In
``bypassPermissions`` mode Claude Code skips the prompts but those of a short list, and a hook's ``"ask"`` is not on it,
while the ``AskUserQuestion`` tool is (https://code.claude.com/docs/en/permission-modes#actions-no-mode-auto-approves). A
hook's ``"deny"`` holds in every mode (https://code.claude.com/docs/en/hooks-guide#hooks-and-permission-modes). So in
those modes the guard refuses the write and gives a question to put with ``AskUserQuestion``; ``hooks/observe.py`` reads
the person's answer from that tool's own result; the same write, sent again unchanged, then goes through, once.

What counts as a yes: the option ``YES``, chosen by the person, to a question that holds the guard's text whole. Anything
else (another option, a typed reply, a dialog closed or timed out, a result of another shape) is none, and the write
stays refused. A hook of the person's own that answers ``AskUserQuestion`` for them answers this too.

Decisions have a second way, in every mode, so that one yes serves all those of a turn: the session asks once, in its own words
and the person's language, a question that holds each decision's sentence, its Scope, its row's link and the colleague who took it. On one of ``ACCEPT``, the
write that sets Status to Accepted on a row the question holds goes through with no question of its own (``accepted``), once. A
wiki page that becomes Active, or a document that becomes Validated, goes the same way: the question holds its title, its link and that word.
``/abrain:setup`` puts its summary to the person the same way (``ask``, ``given``), before it writes anything.
Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, Iterable, Optional

try:
    from . import checks, session  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import session  # type: ignore

YES, NO = "Yes, write it", "No"
ACCEPT = ("Yes, accept them", "Oui, les accepter")
# plan: "In interactive terminal sessions with bypass permissions available", planning runs without prompts too.
MODES = ("bypassPermissions", "plan")
_LEAD = "abrain guard: a person must confirm: "
_ASIDE = re.compile(r"(«[^»]*»)|\s*Confirm only if[^|]*|WARNING: ")  # said to the session, not to the person; a row's quoted words stay


def _folder(session_id: str, env: Optional[Dict[str, str]] = None):
    return session.session_dir(session_id, env) / "confirm"


def _same(text: Any) -> str:
    return " ".join(str(text or "").split())


def code_of(connection: str, tool: str, tool_input: Any, reason: str) -> str:
    """One write and what is asked of it: a call changed in any way, or judged otherwise, has another code."""
    sent = {k: v for k, v in (tool_input or {}).items() if k != "allow_async"}
    text = json.dumps([connection, tool, sent, reason], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:10]


def ask(session_id: str, code: str, text: str, env: Optional[Dict[str, str]] = None) -> str:
    """Hold a question open under this code; its text, which ``record`` then looks for in the person's answers."""
    question = "%s [abrain %s]" % (_same(text), code)
    session._write_json(_folder(session_id, env) / (code + ".json"), {"question": question})
    return question


def given(session_id: str, code: str, env: Optional[Dict[str, str]] = None) -> bool:
    """Whether the person said yes to the question of that code (their yes is then used up)."""
    path = _folder(session_id, env) / (code + ".json")
    held = session._read_json(path)
    if not isinstance(held, dict) or held.get("yes") is not True:
        return False
    path.unlink()
    return True


def request(session_id: str, connection: str, tool: str, tool_input: Any, reason: str, env: Optional[Dict[str, str]] = None) -> Optional[str]:
    """None when the person said yes to this very write (their yes is then used up), else the refusal that gives the question."""
    code = code_of(connection, tool, tool_input, reason)
    if given(session_id, code, env):
        return None
    asked = reason[len(_LEAD):] if reason.startswith(_LEAD) else reason
    question = ask(session_id, code, _ASIDE.sub(lambda m: m.group(1) or "", asked), env)
    otherwise = "Otherwise, or with no AskUserQuestion (a subagent, a run with no one there), leave it unwritten and say so."
    return ("abrain guard refused this write until the person present says yes: %s\nAsk them with AskUserQuestion: this question, word "
            "for word, with the options \"%s\" and \"%s\":\n%s\nOn « %s », send this same call again, unchanged. %s" % (
                asked, YES, NO, question, YES, otherwise))


def record(session_id: str, response: Any, env: Optional[Dict[str, str]] = None) -> int:
    """Keep each yes of an ``AskUserQuestion`` result (``AskUserQuestionOutput``: ``answers`` maps a question's text to the
    option chosen; https://code.claude.com/docs/en/agent-sdk/typescript). Returns how many were kept."""
    answers = response.get("answers") if isinstance(response, dict) else None
    if not isinstance(answers, dict) or response.get("response") or response.get("afkTimeoutMs"):
        return 0
    notes = response.get("annotations") if isinstance(response.get("annotations"), dict) else {}
    folder, kept = _folder(session_id, env), 0
    for question, answer in answers.items():
        if answer in ACCEPT and not (notes.get(question) or {}).get("unanswered"):
            text = _same(question)
            session._write_json(folder / "decisions" / (hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:10] + ".json"),
                                {"accepted": text, "used": []})
            kept += 1
    for path in folder.glob("*.json") if folder.is_dir() else ():
        held = session._read_json(path)
        wanted = _same(held.get("question")) if isinstance(held, dict) else ""
        for question, answer in answers.items():
            if wanted and wanted in _same(question) and answer == YES and not (notes.get(question) or {}).get("unanswered"):
                session._write_json(path, dict(held, yes=True))
                kept += 1
                break
    return kept


def outdated(session_id: str, tool_input: Any, env: Optional[Dict[str, str]] = None) -> None:
    """A page's text, or the file it stands for, changed after a yes: that yes was to what the person had read, so it is used up for the
    page. A line of what was sent (``checks._only_versions``) says nothing new of it."""
    sent = tool_input or {}
    page = checks.normalize_id(str(sent.get("page_id") or ""))
    changes = sent.get("command") in checks.CONTENT_COMMANDS and not checks._only_versions(sent)
    if not page or not (changes or "File" in (checks._written_properties(sent) or {})):
        return
    folder = _folder(session_id, env)
    for path in list(folder.glob("*.json")) + list((folder / "decisions").glob("*.json")) if folder.is_dir() else ():
        held = session._read_json(path)
        if not isinstance(held, dict) or page not in _same(held.get("accepted") or held.get("question")).replace("-", "").lower():
            continue
        session._write_json(path, dict(held, used=(held.get("used") or []) + [page]) if "accepted" in held else dict(held, yes=False))


def _whole(row: dict, name: str) -> bool:
    """Whether what this session knows of a row says that a property is empty: it fetched the row, or made it, and then knows what it sent."""
    return bool(row.get("complete") or name in (row.get("properties") or {}) or (row.get("created") and name not in (row.get("unsure") or ())))


def accepted(session_id: str, row: Optional[dict], tool_input: Any, colleagues: Iterable[str] = (), env: Optional[Dict[str, str]] = None) -> bool:
    """Whether the person already accepted this decision, wiki page or document, in a question that held several (their yes is then used
    up for it). The question holds the row's id, and its sentence and Scope as this session knows them, with the name of each colleague whose
    decision it is or replaces (``checks.named``: "" for one that nobody can name, whom no question held, so the guard asks); for a page, its link and title, and the word Active. The write sets Status alone, and for a decision its Why
    when it only adds to it (« Accepted by … on … »), and its Decided by when it names nobody yet: a person named there keeps their place."""
    sent = checks._written_properties(tool_input or {}) or {}
    page = checks.normalize_id(str((tool_input or {}).get("page_id") or ""))
    held = (row or {}).get("properties") or {}

    def text(value: Any) -> str:
        return _same(checks.plain_text(str(checks._first(value) or "")))
    title, scope, why = text(held.get("Title")), text(held.get("Scope")), text(held.get("Why"))
    wiki, document = (row or {}).get("pack_row") is False, (row or {}).get("database") == "Documents"
    if wiki or document:  # a page of a wiki that becomes Active, a document that becomes Validated
        title, scope = _same(checks._page_title(checks._normalize_properties(held))) if wiki else title, "Active" if wiki else "Validated"
        if not page or not title or set(sent) != {"Status"} or checks._first(sent["Status"]) != scope:
            return False
    elif not page or not title or checks._first(sent.get("Status")) != "Accepted" or set(sent) - {"Status", "Why", "Decided by"}:
        return False
    elif "Decided by" in sent and (not checks._is_empty(held.get("Decided by")) or not _whole(row or {}, "Decided by")):
        return False
    if "Why" in sent and not (why and text(sent["Why"]).startswith(why)):
        return False
    folder = _folder(session_id, env) / "decisions"
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        yes = session._read_json(path)
        said = _same(yes.get("accepted")) if isinstance(yes, dict) else ""
        if title in said and scope in said and all(name and _same(name) in said for name in colleagues) and page in said.replace("-", "").lower() and page not in (yes.get("used") or []):
            session._write_json(path, dict(yes, used=(yes.get("used") or []) + [page]))
            return True
    return False
