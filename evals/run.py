#!/usr/bin/env python3
"""abrain evaluation: the runner.

For each case, in each condition, several times: one headless session (Haiku by default) started
in an empty folder, with one Notion connection and its three read tools, and no built-in tool.

- ``without``: the brief ``briefs/question.md``, no plugin.
- ``ai``: the Notion AI search arm of the bar: the same brief and
  tools, plus ``notion-search`` and ``notion-ai-search`` from the plugin's search server, declared
  in ``--mcp-config`` under the name ``--search-server`` gives; no plugin.
- ``with``: the same as ``ai``, and the plugin loaded from this folder. Nothing else differs.
  Without ``--search-server`` there is no ``ai`` condition, and ``with`` is ``without`` plus the
  plugin.

``--strict-mcp-config`` skips a plugin's own MCP servers ("ignore ... plugin-provided MCP
servers", https://code.claude.com/docs/en/agent-sdk/python, ``strict_mcp_config``), so the
plugin's search server reaches a session only when ``--mcp-config`` declares it. Declared as
``plugin_abrain_notion``, its tools keep the names the plugin gives them
(``mcp__plugin_abrain_notion__notion-ai-search``). In ``without`` it is removed by name
("``mcp__puppeteer`` matches any tool provided by the ``puppeteer`` server",
https://code.claude.com/docs/en/permissions).

Each run's transcript is saved, its trace read (the Notion calls, the pages fetched and listed),
its answer graded by a Haiku judge that holds the key and the text of the source pages and has no
tool, and the figures of ``metrics.py`` printed per condition, with the gate's verdict on ``with``
against ``without``. Every run is a model session on your account.

    python3 evals/run.py --list
    python3 evals/run.py --connection <name> --mcp-config <file> --binding-dir <folder>
                         --seed-map <file> --out <folder> [--search-server plugin_abrain_notion]
                         [--split dev|held|all] [--runs 3] [--conditions without,ai,with]
                         [--case 'wiki-*'] [--cases <file>] [--keys <file>] [--dry-run]

``--connection`` is the name of the Notion server that reaches the workspace under test;
``--mcp-config`` a file that declares that server alone (the sessions load no other);
``--binding-dir`` a folder that holds that workspace's binding file and no other (the plugin's
start-up text names every workspace bound in its folder: another one there would reach the
sessions and their saved transcripts);
``--seed-map`` the JSON file ``{fixture key: page id}`` that ``seed.py`` wrote (a workspace's own
cases name page ids directly and need none). ``--cases`` and ``--keys`` run another set in the
same format: a workspace's own questions, with their keys kept outside any repository.
``--dry-run`` prints each command and starts no session.

The first run of each condition is checked before any other is paid for: the plugin loaded where
it must be and absent where it must not, the connection connected, the session started and
ended without error. The runner stops there otherwise. Run it with a configuration folder that holds no plugin and no instruction file
(``CLAUDE_CONFIG_DIR``), so that nothing of the person's own set-up reaches a condition.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import metrics  # noqa: E402
import seed  # noqa: E402

# The connection's read tools. notion-memory-search stays out: it reads the person's real Notion
# memory into both arms' saved transcripts, and no case is graded on it.
READ_TOOLS = ("notion-search", "notion-fetch", "notion-query-data-sources")
SEARCH_TOOLS = ("notion-search", "notion-ai-search")  # the plugin's search server (servers/notion_search.py)
CONDITIONS = ("without", "ai", "with")
# "A bare tool name removes the matching tools from Claude's context" (--disallowedTools,
# https://code.claude.com/docs/en/cli-reference#cli-flags). The same list in every condition.
BUILT_IN = ("Bash", "Read", "Write", "Edit", "NotebookEdit", "Glob", "Grep", "WebFetch", "WebSearch", "Skill", "TodoWrite", "Agent")


def load_cases(path: Path, keys: Path = None) -> list:
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if keys:  # a private file completes the cases it names: their question, facts, forbidden statements and sources
        private = {k["id"]: k for k in (json.loads(line) for line in keys.read_text(encoding="utf-8").splitlines() if line.strip())}
        cases = [dict(c, **private.get(c["id"], {})) for c in cases]
    return cases


def command(case: dict, condition: str, args) -> list:
    """The headless session of one run. Every condition gets the same brief, model and
    connection; ``ai`` adds the search server's tools, ``with`` adds them and the plugin, and
    nothing else."""
    prompt = (HERE / "briefs" / "question.md").read_text(encoding="utf-8").replace("{question}", case["question"])
    search = getattr(args, "search_server", None)
    if condition == "ai" and not search:
        raise ValueError("the ai condition needs --search-server: the name the MCP config gives the plugin's search server")
    allowed = ["mcp__%s__%s" % (args.connection, tool) for tool in READ_TOOLS]
    off = list(BUILT_IN)
    if search and condition in ("ai", "with"):
        allowed += ["mcp__%s__%s" % (search, tool) for tool in SEARCH_TOOLS]
    elif search:
        off.append("mcp__%s" % search)
    cmd = [args.claude, "-p", prompt.strip(), "--model", args.model, "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--max-budget-usd", str(args.max_cost_per_run),
           "--allowedTools", ",".join(allowed), "--disallowedTools", ",".join(off)]
    if args.mcp_config:
        cmd += ["--mcp-config", args.mcp_config, "--strict-mcp-config"]
    if condition == "with":
        cmd += ["--plugin-dir", str(HERE.parent)]
    return cmd + shlex.split(args.claude_args or "")


def sources_text(case: dict, pages: dict) -> str:
    """The text the judge checks an extra detail against: the case's gold and acceptable pages
    from the fixture, as a reader sees them (a key is written as its page's title), or the
    ``sources`` a private keys file gives for a workspace's own case. An entity's ④ lines are on
    its history pages (the bound on an entity page): an entity listed brings its history pages'
    lines with it, each page once, whether the case lists it or not."""
    if case.get("sources"):
        return str(case["sources"])
    listed = list(case.get("gold") or []) + list(case.get("acceptable") or [])
    keys = []
    for key in listed:
        page = pages.get(key)
        if page and key not in keys:
            keys.append(key)
        if page and page["kind"] in seed.ENTITY_KINDS:
            keys.extend(h["key"] for h in seed.history_pages(key, pages) if h["key"] not in keys and h["key"] not in listed)
    parts = []
    for key in keys:
        page = pages[key]
        head = "%s (%s)" % (page["title"], page["kind"])
        props = "; ".join("%s: %s" % (k, seed.readable(", ".join(v) if isinstance(v, list) else str(v), pages))
                          for k, v in (page.get("properties") or {}).items() if k != "entity")
        parts.append("### %s%s\n%s%s" % (head, " [archived]" if page.get("archived") else "", props + "\n" if props else "",
                                         seed.readable(page.get("content") or "", pages)))
    return "\n\n".join(parts) or "(none given)"


def judge_command(case: dict, answer: str, args, pages: dict = None) -> list:
    text = (HERE / "briefs" / "judge.md").read_text(encoding="utf-8")
    facts = "\n".join("- %s: %s" % (f["id"], f["text"]) for f in case.get("facts") or []) or "(none: the workspace does not hold the answer)"
    forbidden = "\n".join("- %s: %s" % (f["id"], f["text"]) for f in case.get("forbidden") or []) or "(none)"
    prompt = (text.replace("{question}", case["question"]).replace("{facts}", facts).replace("{forbidden}", forbidden)
              .replace("{sources}", sources_text(case, pages or {})).replace("{answer}", answer))
    # '"*" removes every tool' (--disallowedTools, same page): the judge reads its prompt and nothing else.
    return [args.claude, "-p", prompt, "--model", args.judge_model, "--output-format", "json", "--no-session-persistence",
            "--max-budget-usd", str(args.max_cost_per_run), "--disallowedTools", "*"]


def invalid_reason(seen: dict, condition: str, connection: str, search_server: str = None) -> str:
    """Why a run cannot be counted: the plugin is in the wrong state for its condition, the
    connection did not connect, or the search server the ``ai`` and ``with`` conditions get is not
    connected (the ``ai`` arm would then be ``without`` under another name). Empty when the run is
    valid."""
    if not seen.get("started"):
        return "the session did not start or ended on an error (is this configuration folder signed in?)"
    wanted = condition == "with"  # without and ai run with no plugin
    if seen["plugin_loaded"] != wanted:
        return "the plugin is %s in the %s condition" % ("loaded" if seen["plugin_loaded"] else "not loaded", condition)
    status = (seen.get("servers") or {}).get(connection)
    if status and status != "connected":
        return "the connection %s is %s" % (connection, status)
    if search_server and condition in ("ai", "with"):
        status = (seen.get("servers") or {}).get(search_server)
        if status != "connected":
            return "the search server %s is %s in the %s condition" % (search_server, status or "absent", condition)
    return ""


def binding_problem(folder: str, connection: str) -> str:
    """Why the binding folder cannot be used: the plugin's start-up text names every workspace
    bound in it, so it must hold the scratch workspace's binding and no other."""
    found = sorted(p.name for p in Path(folder).expanduser().glob("*.json")) if folder else []
    if found != ["%s.json" % connection]:
        return ("--binding-dir must name a folder that holds %s.json and no other binding (found: %s): the plugin's start-up text "
                "lists every workspace bound there, and it is saved in each transcript" % (connection, ", ".join(found) or "none"))
    return ""


def run_one(case: dict, condition: str, index: int, args, ids: dict, pages: dict, cwd: str) -> dict:
    out = Path(args.out) / case["id"] / ("%s-%d" % (condition, index))
    out.mkdir(parents=True, exist_ok=True)
    # The plugin's hooks read ABRAIN_BINDING_PATH before the plugin's own option (lib/session.py).
    env = dict(os.environ, ABRAIN_BINDING_PATH=str(Path(args.binding_dir).expanduser()))
    proc = subprocess.run(command(case, condition, args), capture_output=True, text=True, timeout=args.timeout, cwd=cwd, env=env)
    (out / "transcript.jsonl").write_text(proc.stdout, encoding="utf-8")
    seen = metrics.trace(metrics.parse_events(proc.stdout))
    record = {"case": case["id"], "condition": condition, "run": index, "calls": len(seen["calls"]), "own_calls": seen["own_calls"],
              "tokens": seen["tokens"], "input_tokens": seen["input_tokens"], "cost_usd": seen["cost_usd"],
              "path": [c["tool"] for c in seen["calls"]]}
    why = invalid_reason(seen, condition, args.connection, getattr(args, "search_server", None))
    if why:
        record["invalid"], record["set_up"] = why, True
        return record

    def of(name):
        return {ids.get(k, k) for k in case.get(name) or []}
    record["result"] = metrics.result_level(seen["fetched"], of("gold"), of("acceptable"), listed=seen["listed"],
                                            known=set(ids.values()) or None, stale=of("stale_pages"), other=of("other_pages"))
    judged = subprocess.run(judge_command(case, seen["reply"], args, pages), capture_output=True, text=True, timeout=args.timeout, cwd=cwd)
    (out / "judge.json").write_text(judged.stdout, encoding="utf-8")
    try:
        reply = json.loads(judged.stdout).get("result") or ""
    except ValueError:
        reply = judged.stdout
    verdict = metrics.parse_verdict(reply)
    if verdict is None:
        record["invalid"] = "the judge gave no verdict"
        return record
    record["answer"] = metrics.answer_level(verdict, case)
    (out / "run.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return record


def plan(cases: list, conditions: list, runs: int) -> list:
    """Every run, the first of each condition ahead of the rest: what is wrong with a condition's
    set-up shows on one session, not on all of them."""
    todo = [(case, condition, index) for case in cases for condition in conditions for index in range(1, runs + 1)]
    first = [next(t for t in todo if t[1] == condition) for condition in conditions] if todo else []
    return first + [t for t in todo if t not in first]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--list", action="store_true", help="print the cases and stop")
    parser.add_argument("--dry-run", action="store_true", help="print each run's command and start no session")
    parser.add_argument("--connection", help="the Notion server's name on this machine")
    parser.add_argument("--seed-map", help="JSON file {fixture key: page id}, written by seed.py")
    parser.add_argument("--out", help="folder for transcripts and results, outside the plugin")
    parser.add_argument("--cases", default=str(HERE / "cases.jsonl"))
    parser.add_argument("--fixture", default=str(HERE / "fixture.json"), help="the pages the judge reads as sources")
    parser.add_argument("--keys", help="a private file completing the cases by id (question, facts, forbidden, sources)")
    parser.add_argument("--split", default="dev", choices=("dev", "held", "all"))
    parser.add_argument("--case", default="*", help="a glob on case ids")
    parser.add_argument("--conditions", help="default: without,ai,with with --search-server, else without,with")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--margin", type=float, default=metrics.MARGIN, help="how far under the other condition answer recall may fall")
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--judge-model", default="haiku")
    parser.add_argument("--mcp-config", help="an MCP config holding the connection, loaded alone")
    parser.add_argument("--binding-dir", help="a folder holding the scratch workspace's binding file and no other")
    parser.add_argument("--search-server", help="the name --mcp-config gives the plugin's search server (plugin_abrain_notion): "
                                                "its search tools in the ai and with conditions; needed for ai")
    parser.add_argument("--max-cost-per-run", type=float, default=0.5)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--claude", default="claude")
    parser.add_argument("--claude-args", help="further arguments for every session, as one string")
    args = parser.parse_args()

    conditions = [c for c in (args.conditions or ",".join(c for c in CONDITIONS if c != "ai" or args.search_server)).split(",") if c]
    if any(c not in CONDITIONS for c in conditions):
        parser.error("--conditions takes: %s" % ", ".join(CONDITIONS))
    if "ai" in conditions and not args.search_server:
        parser.error("the ai condition needs --search-server: the name --mcp-config gives the plugin's search server")
    cases = [c for c in load_cases(Path(args.cases), Path(args.keys) if args.keys else None)
             if fnmatch.fnmatch(c["id"], args.case) and (args.split == "all" or c.get("split", "dev") == args.split)]
    if args.list:
        for case in cases:
            print("%-10s %-5s %-11s %s" % (case["id"], case.get("split", "dev"), case.get("kind", ""), case.get("question", "(question in the keys file)")))
        print("%d case(s); %d run(s) with --runs %d in %d condition(s)" % (len(cases), len(cases) * args.runs * len(conditions), args.runs, len(conditions)))
        return 0
    if not args.connection:
        parser.error("--connection is needed: the name of the Notion server that reaches the workspace under test")
    if args.dry_run:
        for case in cases:
            for condition in conditions:
                print(" ".join(shlex.quote(part) for part in command(case, condition, args)))
        return 0
    if not args.out:
        parser.error("--out is needed: a folder outside the plugin")
    if binding_problem(args.binding_dir, args.connection):
        parser.error(binding_problem(args.binding_dir, args.connection))
    ids = {k: (metrics.page_id(v) or v) for k, v in (json.loads(Path(args.seed_map).read_text(encoding="utf-8")) if args.seed_map else {}).items()}
    pages = {p["key"]: p for p in json.loads(Path(args.fixture).read_text(encoding="utf-8"))["pages"]} if args.fixture else {}
    records = []
    with tempfile.TemporaryDirectory(prefix="abrain-eval-") as cwd:  # an empty folder: no project instruction file, no project settings
        for case, condition, index in plan(cases, conditions, args.runs):
            record = run_one(case, condition, index, args, ids, pages, cwd)
            records.append(record)
            if record.get("set_up"):
                print("Stopped before the other runs: %s. Nothing is measured until this condition starts as it should." % record["invalid"], file=sys.stderr)
                return 2
    valid = [r for r in records if not r.get("invalid")]
    summary = {condition: metrics.aggregate([r for r in valid if r["condition"] == condition]) for condition in conditions}
    if "with" in summary and "without" in summary:
        summary["gate"] = metrics.gate(summary["with"], summary["without"], args.margin)
        summary["inconclusive"] = metrics.inconclusive(summary["with"], summary["without"], args.margin)
    if "with" in summary and "ai" in summary:  # the bar, on this model
        summary["bar"] = metrics.bar(summary["with"], summary["ai"])
    summary["invalid"] = [{"case": r["case"], "condition": r["condition"], "run": r["run"], "why": r["invalid"]} for r in records if r.get("invalid")]
    Path(args.out, "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 1 if summary.get("gate") or summary.get("bar") or summary["invalid"] else 0


if __name__ == "__main__":
    sys.exit(main())
