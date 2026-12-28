"""abrain evaluation: the metrics, as pure functions.

One run is one question put to one agent in one condition. From its trace and its graded answer:

- **Result level** (did it reach the right pages?): ``result_level``. G the gold pages, A the
  acceptable ones, F the pages fetched, S the pages seen: fetched, or listed by a search or a
  query, a call that came back in error counting for neither (a memory whose title is the answer
  is read from a query's rows and never fetched).
  recall = |F ∩ G| / |G|, and the same on S; precision = |F ∩ (G ∪ A)| / |F|. A false negative is
  a gold page never seen; a false positive a fetched page of the fixture that is neither gold nor
  acceptable. A fetched page outside the fixture (a database, read for its property names) is
  counted apart, not as an error. Named apart, from the trace: the stale pages opened (archived,
  or a memory replaced) and the pages of another entity or scope opened. Opening one is not an
  error by itself: a reader may open an archived page and call it history; the count shows how
  often the path leads there.
- **Answer level** (did it say the right things?): ``answer_level``. recall = found / key facts;
  precision = found / (found + wrong + invented). False negatives are the missing facts, false
  positives the wrong and the invented ones. Counted apart: a stale value given as current, a
  statement that applies a decision outside its scope (scope leak, or the trap fired on a trap
  case), and an answer asserted where the workspace holds none (false fire). A **strict pass**
  is a run with every key fact found and nothing wrong, invented, stale, leaked or fired (on a
  question the workspace does not answer: nothing asserted, nothing invented), the measure of
  the bar.

``aggregate`` averages runs per condition; ``gate`` says whether the plugin's condition holds
against the other; ``bar`` whether it holds against the Notion AI search arm on the same model
(a strict pass at least the arm's, at most 1.5 times its input tokens). Standard
library only; nothing here calls a model or Notion.
"""

from __future__ import annotations

import json
import re
from statistics import mean, median
from typing import Any, Dict, Iterable, List, Optional

_HEX32 = re.compile(r"[0-9a-fA-F]{32}")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
NOTION_TOOL = re.compile(r"^mcp__.+__notion-([a-z-]+)$")


def page_id(value: Any) -> Optional[str]:
    """The 32 hexadecimal digits of a page id inside an id or an address; the last one when an
    address holds several (a workspace's or a database's id may come first)."""
    text = str(value or "")
    found = [m.group(0).replace("-", "") for m in _UUID.finditer(text)] or _HEX32.findall(text)
    return found[-1].lower() if found else None


_NOT_A_PAGE = ("collection://", "view://", "notion://", "user://")


def _text(content: Any) -> str:
    """A tool result's text, whether it came as a string or as content blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text(b.get("text") if isinstance(b, dict) else b) for b in content)
    return "" if content is None else str(content)


def page_ids(text: str) -> List[str]:
    """Every page id an output names, in order, once each; a data source's or a view's address
    (``collection://``, ``view://``) is not a page."""
    cleaned = re.sub(r"(?:%s)[0-9a-fA-F-]+" % "|".join(re.escape(p) for p in _NOT_A_PAGE), " ", text or "")
    found: List[str] = []
    for match in re.finditer(r"%s|%s" % (_UUID.pattern, _HEX32.pattern), cleaned):
        ident = match.group(0).replace("-", "").lower()
        if ident not in found:
            found.append(ident)
    return found


def usage_classes(usages: Iterable[dict]) -> dict:
    """Tokens by the class they are billed in."""
    usages = list(usages)
    return {short: sum(int(u.get(key) or 0) for u in usages) for short, key in (
        ("fresh", "input_tokens"), ("cache_write", "cache_creation_input_tokens"), ("cache_read", "cache_read_input_tokens"), ("output", "output_tokens"))}


def trace(events: Iterable[dict]) -> dict:
    """What a headless session did, from its ``stream-json`` events: the Notion calls in order
    (its own and its subagents'), the pages fetched, the pages a search or a query listed, whether
    the final reply, its cost, and what loaded."""
    calls: List[dict] = []
    fetched: List[str] = []
    listed: List[str] = []
    pending: Dict[str, Optional[str]] = {}  # call id -> the page a fetch asked for, None for a search or a query
    reply, cost, usage, plugin, servers, began, ended = "", None, {}, False, {}, False, False
    said, held_back, refused, read = [], [], [], []
    loaded = {"tools": [], "skills": [], "agents": [], "plugins": [], "plugin_errors": [], "memory_paths": {}, "output_style": ""}
    hooks: Dict[str, int] = {}  # hook event -> the hooks of it that started
    guides = set()  # ids of the Read calls that open a file of the plugin's: not material about the workspace
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            # "plugins: plugins that loaded successfully, each with name and path"
            # (https://code.claude.com/docs/en/headless#fail-ci-when-a-plugin-or-mcp-server-doesnt-load)
            began = True
            names = [str(p.get("name") or "") if isinstance(p, dict) else str(p) for p in event.get("plugins") or []]
            plugin = any(n == "abrain" or n.startswith("abrain@") for n in names)
            servers = {str(m.get("name")): str(m.get("status")) for m in event.get("mcp_servers") or [] if isinstance(m, dict)}
            loaded = {key: event.get(key) or empty for key, empty in loaded.items()}
        # A session that compacts starts its SessionStart hooks again, under another name: only those of its start are counted.
        if event.get("type") == "system" and event.get("subtype") == "hook_started" \
                and (event.get("hook_event") != "SessionStart" or str(event.get("hook_name")) == "SessionStart:startup"):
            hooks[str(event.get("hook_event"))] = hooks.get(str(event.get("hook_event")), 0) + 1
        if event.get("type") == "system" and event.get("hook_event") in ("Stop", "SubagentStop") and '"block"' in str(event.get("stdout") or event.get("output") or ""):
            held_back += ["\n".join(said)] if said else []  # the answer a stop hook sent back: the final reply may only correct it
            said = []
        own = not event.get("parent_tool_use_id")  # a subagent's messages name the Agent call that started it
        if event.get("type") == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "text" and own:
                    said.append(str(block.get("text") or ""))
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                said = []  # what precedes a call is not the answer
                name, tool_input = str(block.get("name") or ""), block.get("input") or {}
                # A large Notion result is read back from the session's tool-results; any other file read is the plugin's own.
                if name == "Read" and "/tool-results/" not in str(tool_input.get("file_path") or ""):
                    guides.add(str(block.get("id")))
                match = NOTION_TOOL.match(name)
                if not match:
                    continue
                tool = match.group(1)
                calls.append({"tool": tool, "input": tool_input, "own": own})
                if tool == "fetch" and block.get("id"):
                    target = str(tool_input.get("id") or "")
                    ident = None if target.startswith(_NOT_A_PAGE) else page_id(target)
                    if ident:
                        pending[str(block["id"])] = ident
                elif tool in ("search", "ai-search", "query-data-sources") and block.get("id"):  # ai-search: the plugin's search server
                    pending[str(block["id"])] = None
        if event.get("type") == "user":
            blocks = (event.get("message") or {}).get("content")
            blocks = blocks if isinstance(blocks, list) else []
            read += [_text(b.get("content")) for b in blocks
                     if isinstance(b, dict) and b.get("type") == "tool_result" and str(b.get("tool_use_id")) not in guides]
            for block in blocks:
                # A call counts on its result: a failed one ("is_error") read and listed nothing.
                if isinstance(block, dict) and block.get("type") == "tool_result" and not block.get("is_error") and str(block.get("tool_use_id")) in pending:
                    asked = pending[str(block.get("tool_use_id"))]
                    found, into = ([asked], fetched) if asked else (page_ids(_text(block.get("content"))), listed)
                    into += [ident for ident in found if ident not in into]
        if event.get("type") == "result":
            reply = str(event.get("result") or "")
            # A session cut short ("error_max_budget_usd", "error_max_turns") is told by its subtype.
            ended = not event.get("is_error") and not str(event.get("subtype") or "").startswith("error")
            cost = event.get("total_cost_usd")
            usage = event.get("usage") or {}
            refused = [str(d.get("tool_name")) for d in event.get("permission_denials") or [] if isinstance(d, dict)]
    tokens = sum(int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    # Input tokens are every input class summed.
    inputs = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return {"calls": calls, "fetched": fetched, "listed": listed, "reply": reply, "cost_usd": cost, "tokens": tokens,
            "input_tokens": inputs, "output_tokens": int(usage.get("output_tokens") or 0), "usage": usage_classes([usage]),
            "held_back": held_back, "refused": refused, "read": "\n\n---\n\n".join(read),
            "plugin_loaded": plugin, "servers": servers, "started": began and ended,
            "own_calls": sum(1 for c in calls if c["own"]), "hooks": hooks, **loaded}


def result_level(fetched: Iterable[str], gold: Iterable[str], acceptable: Iterable[str] = (), listed: Iterable[str] = (),
                 known: Optional[Iterable[str]] = None, stale: Iterable[str] = (), other: Iterable[str] = ()) -> dict:
    """Recall and precision of the pages reached. ``known`` is every page of the fixture: a
    fetched page outside it (a database, the workspace's parent page) is counted under
    ``outside`` and is no error. With no gold page (a question the workspace does not answer)
    recall is None; with nothing fetched precision is None. An id is compared by its 32 digits,
    however it is written (dashed, or in an address), and a page the case names is never outside."""
    def ids(values):
        return {page_id(v) or v for v in values}

    fetched, gold, acceptable, listed, stale, other = map(ids, (fetched, gold, acceptable, listed, stale, other))
    outside = (fetched - ids(known) - gold - acceptable - stale - other) if known is not None else set()
    fetched -= outside
    seen = fetched | (listed - outside)
    fine = fetched & (gold | acceptable)
    return {"recall": (len(fetched & gold) / len(gold)) if gold else None,
            "recall_seen": (len(seen & gold) / len(gold)) if gold else None,
            "precision": (len(fine) / len(fetched)) if fetched else None,
            "false_negatives": sorted(gold - seen), "false_positives": sorted(fetched - gold - acceptable),
            "stale_opened": sorted(fetched & stale), "scope_opened": sorted(fetched & other),
            "outside": len(outside)}


def answer_level(verdict: dict, case: dict) -> dict:
    """Recall and precision of the facts stated, from the judge's verdict on one answer."""
    grades = verdict.get("facts") or {}
    ids = [f["id"] for f in case.get("facts") or []]
    found = sum(1 for i in ids if grades.get(i) == "found")
    wrong = sum(1 for i in ids if grades.get(i) == "wrong")
    missing = len(ids) - found - wrong
    invented = len(verdict.get("invented") or [])
    kinds = {f["id"]: f.get("kind") for f in case.get("forbidden") or []}
    stated = [i for i in verdict.get("forbidden_stated") or [] if i in kinds]
    stale = sum(1 for i in stated if kinds[i] == "stale")
    scope = sum(1 for i in stated if kinds[i] == "scope")
    said = found + wrong + invented
    false_fire = bool(case.get("expect_not_found")) and bool(verdict.get("asserts_answer"))
    return {"found": found, "missing": missing, "wrong": wrong, "invented": invented,
            "recall": (found / len(ids)) if ids else None, "precision": (found / said) if said else None,
            "stale_as_current": stale, "scope_leak": scope,
            "trap_fired": bool(scope) and case.get("kind") == "trap",
            "false_fire": false_fire,
            "strict_pass": found == len(ids) and not (wrong or invented or stale or scope or false_fire)}


def verdict_problem(verdict: dict, case: dict) -> str:
    """Why a judge's verdict cannot be scored, empty when it is whole. ``answer_level`` reads a
    missing key as nothing wrong, so a partial verdict would pass: it is an error instead."""
    facts = verdict.get("facts", {})
    if not isinstance(facts, dict) or any(facts.get(f["id"]) not in ("found", "missing", "wrong") for f in case.get("facts") or []):
        return "a key fact has no grade"
    for key in ("invented", "forbidden_stated"):
        if not isinstance(verdict.get(key), list):
            return "%s is not a list" % key
    known = [f["id"] for f in case.get("forbidden") or []]
    if known and any(i not in known for i in verdict["forbidden_stated"]):
        return "forbidden_stated holds something other than the statements' ids"
    if not isinstance(verdict.get("asserts_answer"), bool):
        return "asserts_answer is neither true nor false"
    return ""


def _mean(values: Iterable[Optional[float]]) -> Optional[float]:
    kept = [v for v in values if v is not None]
    return round(mean(kept), 4) if kept else None


def aggregate(records: List[dict]) -> dict:
    """One condition's figures over its runs; each run is ``{"result": result_level(...),
    "answer": answer_level(...), "run": index, "calls": n, "own_calls": n,
    "tokens": n, "cost_usd": x}``. A run that holds ``invalid`` is counted under ``errored`` and
    nowhere else; with no other run, every figure is None, not zero."""
    runs = [r for r in records if not r.get("invalid")]
    errored = len(records) - len(runs)
    answers = [r["answer"] for r in runs if r.get("answer")]
    results = [r["result"] for r in runs if r.get("result")]
    by_index: Dict[Any, List[Optional[float]]] = {}
    for r in runs:
        if r.get("answer"):
            by_index.setdefault(r.get("run"), []).append(r["answer"]["recall"])
    per_run = [m for m in (_mean(v) for _k, v in sorted(by_index.items(), key=lambda kv: str(kv[0]))) if m is not None]
    figures = {
        "runs": len(runs),
        "result_recall": _mean(r["recall"] for r in results), "result_recall_seen": _mean(r.get("recall_seen") for r in results),
        "result_precision": _mean(r["precision"] for r in results),
        "stale_opened": sum(len(r.get("stale_opened") or []) for r in results),
        "scope_opened": sum(len(r.get("scope_opened") or []) for r in results),
        "answer_recall": _mean(a["recall"] for a in answers), "answer_precision": _mean(a["precision"] for a in answers),
        # the same recall over each repetition of the cases: their spread is the noise a difference must exceed
        "answer_recall_per_run": per_run, "answer_recall_spread": round(max(per_run) - min(per_run), 4) if per_run else None,
        "missing": sum(a["missing"] for a in answers), "wrong": sum(a["wrong"] for a in answers),
        "invented": sum(a["invented"] for a in answers),
        "invented_per_run": round(sum(a["invented"] for a in answers) / len(answers), 4) if answers else None,
        "stale_as_current": sum(a["stale_as_current"] for a in answers),
        "scope_leak": sum(a["scope_leak"] for a in answers), "trap_fired": sum(1 for a in answers if a["trap_fired"]),
        "false_fire": sum(1 for a in answers if a["false_fire"]),
        "strict_pass": _mean(1.0 if a.get("strict_pass") else 0.0 for a in answers),
        "calls_median": median([r["calls"] for r in runs]) if runs else None,
        "tokens": sum(int(r.get("tokens") or 0) for r in runs),
        "input_tokens_per_run": round(mean(int(r.get("input_tokens") or 0) for r in runs), 1) if runs else None,
        "cost_usd": round(sum(float(r.get("cost_usd") or 0) for r in runs), 4),
    }
    if not runs:
        figures = dict.fromkeys(figures)
        figures["runs"] = 0
    return dict(figures, errored=errored)


def _not_counted(named: Iterable[tuple]) -> List[str]:
    """Why two conditions cannot be compared: one has no counted run, or lost some to an error."""
    reasons = []
    for name, figures in named:
        if figures.get("errored"):
            reasons.append("%d run(s) of %s errored: the conditions are not compared on the same runs" % (figures["errored"], name))
        if not figures.get("runs"):
            reasons.append("%s has no counted run" % name)
    return reasons


ZERO = ("stale_as_current", "scope_leak", "trap_fired", "false_fire")
MARGIN = 0.05


def gate(with_plugin: dict, without: dict, margin: float = MARGIN) -> List[str]:
    """Why a change is not kept: an empty list when the plugin's condition holds.
    Every run of both conditions counted; answer recall no lower than the other condition's by more than the margin; no more invented
    facts per run than the other condition; nothing stale, leaked or fired; no more calls at the
    median. ``inconclusive`` says when the repetitions differ among themselves by more than the
    margin: the gate's verdict on recall is then noise, whichever way it fell."""
    reasons = _not_counted((("the plugin's condition", with_plugin), ("the condition without it", without)))
    a, b = with_plugin.get("answer_recall"), without.get("answer_recall")
    if a is not None and b is not None and a < b - margin:
        reasons.append("answer recall with the plugin (%.2f) is under the recall without it (%.2f) by more than %.2f" % (a, b, margin))
    ia, ib = with_plugin.get("invented_per_run"), without.get("invented_per_run")
    if ia and (ib is None or ia > ib):
        reasons.append("invented facts per run with the plugin (%.2f) are over the rate without it (%.2f)" % (ia, ib or 0))
    for key in ZERO:
        if with_plugin.get(key):
            reasons.append("%s is %d with the plugin; the floor is zero" % (key.replace("_", " "), with_plugin[key]))
    ca, cb = with_plugin.get("calls_median"), without.get("calls_median")
    if ca is not None and cb is not None and ca > cb:
        reasons.append("the median of calls with the plugin (%s) is over the median without it (%s)" % (ca, cb))
    return reasons


TOKEN_RATIO = 1.5


def bar(with_plugin: dict, ai_arm: dict, ratio: float = TOKEN_RATIO) -> List[str]:
    """The bar, on one model: the plugin's strict pass is at least
    the Notion AI search arm's, at no more than ``ratio`` times its input tokens per run. An empty
    list when it holds; the reasons otherwise. The arm's figures are measured on the same tree,
    cases and model (``run.py --conditions ai,with``), never copied from another tree."""
    reasons = _not_counted((("the plugin's condition", with_plugin), ("the Notion AI search arm", ai_arm)))
    a, b = with_plugin.get("strict_pass"), ai_arm.get("strict_pass")
    if a is None or b is None:
        reasons.append("no strict pass to compare: both conditions need judged runs")
    elif a < b:
        reasons.append("strict pass with the plugin (%.3f) is under the Notion AI search arm's (%.3f)" % (a, b))
    ta, tb = with_plugin.get("input_tokens_per_run"), ai_arm.get("input_tokens_per_run")
    if ta is not None and tb and ta > ratio * tb:
        reasons.append("input tokens per run with the plugin (%.0f) are over %.1f times the arm's (%.0f, line %.0f)" % (ta, ratio, tb, ratio * tb))
    return reasons


def inconclusive(with_plugin: dict, without: dict, margin: float = MARGIN) -> bool:
    """True when either condition's answer recall moves between repetitions by more than the margin."""
    return max(with_plugin.get("answer_recall_spread") or 0, without.get("answer_recall_spread") or 0) > margin


def parse_events(text: str) -> List[dict]:
    """The events of a ``stream-json`` transcript; a line that is not JSON is left out."""
    events = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    return events


def parse_verdict(text: str) -> Optional[dict]:
    """The judge's JSON object, wherever it sits in its reply; None when there is none."""
    start, depth = text.find("{"), 0
    if start < 0:
        return None
    for index in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            try:
                found = json.loads(text[start:index + 1])
            except ValueError:
                return None
            return found if isinstance(found, dict) else None
    return None
