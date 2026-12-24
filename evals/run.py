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
                         [--case 'wiki-*'] [--cases <file>] [--keys <file>] [--jobs 4] [--persist] [--dry-run]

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
ended without error. The runner stops there otherwise. The measured sessions and the judges read the account's default
configuration folder (``CLAUDE_CONFIG_DIR`` is removed from their environment with every ``CLAUDE`` variable): run it only where
that folder holds no plugin and no instruction file, so that nothing of the person's own set-up reaches a condition.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import BoundedSemaphore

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
# What a session that starts the runner would pass on to the sessions it measures.
SCRUBBED = ("CLAUDE", "ABRAIN", "NOTION", "MCP_CONNECTION", "MAX_MCP_OUTPUT_TOKENS")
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
    prompt = Path(getattr(args, "brief", None) or HERE / "briefs" / "question.md").read_text(encoding="utf-8").replace("{question}", case["question"])
    search = getattr(args, "search_server", None)
    if condition == "ai" and not search:
        raise ValueError("the ai condition needs --search-server: the name the MCP config gives the plugin's search server")
    allowed = ["mcp__%s__%s" % (args.connection, tool) for tool in READ_TOOLS]
    off = list(BUILT_IN) + [t for t in (getattr(args, "off", None) or "").split(",") if t]
    if search and condition in ("ai", "with"):
        allowed += ["mcp__%s__%s" % (search, tool) for tool in SEARCH_TOOLS]
    elif search:
        off.append("mcp__%s" % search)
    cmd = [args.claude, "-p", prompt.strip(), "--model", args.model, "--output-format", "stream-json", "--verbose",
           "--max-budget-usd", str(args.max_cost_per_run), "--allowedTools", ",".join(allowed), "--disallowedTools", ",".join(off)]
    # The plugin's checks at the stop read the session's transcript file: with no persistence there is
    # none, they are skipped, and the plugin measured is not the plugin installed.
    cmd += ["--include-hook-events"] if getattr(args, "persist", False) else ["--no-session-persistence"]
    config = (getattr(args, "with_mcp_config", None) if condition == "with" else None) or args.mcp_config
    if config:
        cmd += ["--mcp-config", config, "--strict-mcp-config"]
    if condition == "with":
        cmd += ["--plugin-dir", str(Path(getattr(args, "plugin_dir", None) or HERE.parent).expanduser())]
    return cmd + shlex.split(args.claude_args or "")


def unknown_keys(cases: list, pages: dict) -> dict:
    """case id -> the pages it names that the fixture does not hold. Such a case would measure nothing: its gold page is never
    found, and its judge holds no text of it."""
    found = {}
    for case in cases:
        named = [k for part in ("gold", "acceptable", "stale_pages", "other_pages") for k in case.get(part) or []]
        missing = [k for k in dict.fromkeys(named) if k not in pages]
        if missing:
            found[case["id"]] = missing
    return found


def pages_without_id(cases: list, ids: dict) -> dict:
    """case id -> the pages it names that stand for no page id, neither through the seed map nor
    written as one. Such a page is never found in a trace: the run would score it as missed."""
    found = {}
    for case in cases:
        named = [k for part in ("gold", "acceptable", "stale_pages", "other_pages") for k in case.get(part) or []]
        missing = [k for k in dict.fromkeys(named) if not metrics.page_id(ids.get(k, k))]
        if missing:
            found[case["id"]] = missing
    return found


def sources_text(case: dict, pages: dict) -> str:
    """The text the judge checks an extra detail against: the case's gold and acceptable pages
    from the fixture, as a reader sees them (a key is written as its page's title), or the
    ``sources`` a private keys file gives for a workspace's own case."""
    if case.get("sources"):
        return str(case["sources"])
    listed = list(case.get("gold") or []) + list(case.get("acceptable") or [])
    parts = []
    for key in dict.fromkeys(k for k in listed if k in pages):
        page = pages[key]
        head = "%s (%s)" % (page["title"], page["kind"])
        props = "; ".join("%s: %s" % (k, seed.readable(", ".join(v) if isinstance(v, list) else str(v), pages))
                          for k, v in (page.get("properties") or {}).items())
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
            "--max-budget-usd", str(args.max_cost_per_run), "--disallowedTools", "*"] + shlex.split(getattr(args, "judge_args", None) or "")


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


def environment(args, out: Path) -> dict:
    """The environment of one measured session: nothing of the session that runs the evaluation, the
    binding under test, a state folder of its own (seeded with ``--state-seed``, such as the alias
    table a real session finds there), and, with ``--second-look``, the verifier
    turned on, its command wrapped so that its tokens are kept."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(SCRUBBED)}
    # The plugin's hooks read ABRAIN_BINDING_PATH before the plugin's own option (lib/session.py).
    env["ABRAIN_BINDING_PATH"] = str(Path(args.binding_dir).expanduser())
    if getattr(args, "persist", False):
        state = (out / "state").resolve()
        if state.exists():
            shutil.rmtree(state)
        shutil.copytree(Path(args.state_seed).expanduser(), state) if args.state_seed else state.mkdir()
        env["ABRAIN_STATE_DIR"] = str(state)
    if getattr(args, "persist", False) and getattr(args, "second_look", False):  # off as installed
        env["ABRAIN_VERIFY"] = "on"
        env["ABRAIN_VERIFY_COMMAND"] = shlex.join([sys.executable, "-I", str(HERE / "verify_tap.py")])
        env["EVAL_VERIFY_LOG"] = str((out / "verifier.jsonl").resolve())
    return env


def verifier(out: Path) -> dict:
    """What the plugin's check at the stop did and cost: its outcomes, and its own model's tokens,
    which the session's usage does not count."""
    path = out / "verifier.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    outcomes = [json.loads(line).get("outcome") for f in sorted((out / "state").glob("sessions/*/verify.jsonl")) for line in f.read_text(encoding="utf-8").splitlines()]
    return dict(metrics.usage_classes([r["out"].get("usage") or {} for r in lines]), runs=len(lines), outcomes=outcomes, seconds=sum(r["seconds"] for r in lines),
                prompt_chars=sum(r["prompt_chars"] for r in lines), cost_usd=sum(float(r["out"].get("total_cost_usd") or 0) for r in lines))


def reply_of(stdout: str):
    """The ``result`` text of a ``--output-format json`` session, None when the output is not that."""
    try:
        return str(json.loads(stdout).get("result") or "")
    except (ValueError, AttributeError):
        return None


def run_one(case: dict, condition: str, index: int, args, ids: dict, pages: dict, cwd: str) -> dict:
    out = Path(args.out) / case["id"] / ("%s-%d" % (condition, index))
    if (out / "run.json").exists():  # an interrupted evaluation goes on where it stopped
        return json.loads((out / "run.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "verifier.jsonl").unlink(missing_ok=True)
    env = environment(args, out)
    args.sessions.acquire()  # the measured sessions are what loads Notion; the judges only read their prompt
    began = time.time()
    base = {"case": case["id"], "condition": condition, "run": index, "split": case.get("split", "dev"), "kind": case.get("kind", ""), "at": round(began)}
    try:
        proc = subprocess.run(command(case, condition, args), capture_output=True, text=True, timeout=args.timeout, cwd=cwd, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return dict(base, invalid="the session passed %d seconds" % args.timeout)
    finally:
        args.sessions.release()
    seconds = round(time.time() - began, 1)
    (out / "transcript.jsonl").write_text(proc.stdout, encoding="utf-8")
    seen = metrics.trace(metrics.parse_events(proc.stdout))
    record = dict(base, seconds=seconds, calls=len(seen["calls"]), own_calls=seen["own_calls"],
                  tokens=seen["tokens"], input_tokens=seen["input_tokens"], usage=seen["usage"], cost_usd=seen["cost_usd"],
                  path=[c["tool"] for c in seen["calls"]], refused=seen["refused"], verifier=verifier(out))
    why = invalid_reason(seen, condition, args.connection, getattr(args, "search_server", None))
    if why:
        record["invalid"], record["set_up"] = why, True
        return record

    def of(name):
        return {ids.get(k, k) for k in case.get(name) or []}
    record["result"] = metrics.result_level(seen["fetched"], of("gold"), of("acceptable"), listed=seen["listed"],
                                            known=set(ids.values()) or None, stale=of("stale_pages"), other=of("other_pages"))
    answer = "\n\n".join(seen["held_back"] + [seen["reply"]])  # what a stop hook sent back is still on the person's screen
    (out / "answer.md").write_text(answer, encoding="utf-8")
    try:
        judged = subprocess.run(judge_command(case, answer, args, pages), capture_output=True, text=True, timeout=args.timeout, cwd=cwd,
                                env={k: v for k, v in os.environ.items() if not k.startswith(SCRUBBED)}, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        record["invalid"] = "the judge passed %d seconds" % args.timeout
        return record
    (out / "judge.json").write_text(judged.stdout, encoding="utf-8")
    reply = reply_of(judged.stdout)
    verdict = metrics.parse_verdict(judged.stdout if reply is None else reply)
    problem = "none in its reply" if verdict is None else metrics.verdict_problem(verdict, case)
    if problem:
        record["invalid"] = "the judge gave no whole verdict: %s" % problem
        return record
    if args.check_read and verdict.get("invented"):
        # A key's pages never hold all a right answer may say: what the judge calls invented is looked for in what the session read.
        prompt = ((HERE / "briefs" / "read-check.md").read_text(encoding="utf-8")
                  .replace("{statements}", "\n".join("%d. %s" % (n, s) for n, s in enumerate(verdict["invented"], 1)))
                  .replace("{read}", seen["read"][-args.check_read_chars:]))
        try:
            checked = subprocess.run([args.claude, "-p", "--model", args.check_read, "--output-format", "json", "--no-session-persistence",
                                      "--disallowedTools", "*"] + shlex.split(args.judge_args or ""), input=prompt, capture_output=True, text=True,
                                     timeout=args.timeout, cwd=cwd, env={k: v for k, v in os.environ.items() if not k.startswith(SCRUBBED)})
        except subprocess.TimeoutExpired:
            record["invalid"] = "the check against what the session read passed %d seconds" % args.timeout
            return record
        (out / "read-check.json").write_text(checked.stdout, encoding="utf-8")
        held = metrics.parse_verdict(reply_of(checked.stdout) or "") or {}
        grades = [(held.get(str(n)) if isinstance(held.get(str(n)), dict) else {}).get("verdict") for n in range(1, len(verdict["invented"]) + 1)]
        if any(g not in ("held", "absent", "contradicted") for g in grades):
            record["invalid"] = "the check against what the session read gave no verdict on each statement"
            return record
        verdict["outside_key"] = verdict["invented"]
        verdict["invented"] = [s for s, g in zip(verdict["invented"], grades) if g != "held"]
        verdict["read_check"] = held
    record["verdict"] = verdict
    record["answer"] = metrics.answer_level(verdict, case)
    (out / "run.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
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
    parser.add_argument("--brief", help="another prompt in place of briefs/question.md, with {question} in it: briefs/bare.md is the question as a "
                                        "person types it, so that where to look and how to answer come from the condition alone")
    parser.add_argument("--plugin-dir", help="the abrain tree the with condition loads: this one by default, another version to compare it")
    parser.add_argument("--off", help="more tools taken out of every condition's context, comma-separated. A tool left in sight and not allowed "
                                       "is refused, and a light model may stop there instead of searching (notion-get-context, which the "
                                       "connector's own instructions ask for first)")
    parser.add_argument("--jobs", type=int, default=1, help="how many measured sessions run side by side, once the first of each condition is checked")
    parser.add_argument("--persist", action="store_true", help="keep each session's transcript file, which the plugin's checks at the stop "
                                                               "read; the files go to the configuration folder's projects/")
    parser.add_argument("--second-look", action="store_true", help="with --persist, turn on the plugin's second look (ABRAIN_VERIFY=on), off as "
                                                                   "installed, and keep its tokens")
    parser.add_argument("--state-seed", help="with --persist, a folder copied as each session's own plugin state (the alias table)")
    parser.add_argument("--check-read", metavar="MODEL", help="look for each statement the judge calls invented in the pages and results the session "
                                                              "read, with this model: only what is not there counts as invented")
    parser.add_argument("--check-read-chars", type=int, default=600000)
    parser.add_argument("--judge-args", help="further arguments for the judge's session, as one string")
    parser.add_argument("--with-mcp-config", help="another MCP config for the with condition: the evidence contract left on there and off in ai")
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
    args.sessions = BoundedSemaphore(max(1, args.jobs))
    if binding_problem(args.binding_dir, args.connection):
        parser.error(binding_problem(args.binding_dir, args.connection))
    ids = {k: (metrics.page_id(v) or v) for k, v in (json.loads(Path(args.seed_map).read_text(encoding="utf-8")) if args.seed_map else {}).items()}
    pages = {p["key"]: p for p in json.loads(Path(args.fixture).read_text(encoding="utf-8"))["pages"]} if args.fixture else {}
    unknown = unknown_keys(cases, pages) if pages else {}
    if unknown:
        parser.error("%d of %d case(s) name pages the fixture does not hold, so nothing was run: %s" % (
            len(unknown), len(cases), "; ".join("%s: %s" % (case, ", ".join(keys)) for case, keys in unknown.items())))
    unmapped = pages_without_id(cases, ids)
    if unmapped:
        parser.error("%d of %d case(s) name pages that have no page id, so nothing was run (is the --seed-map complete?): %s" % (
            len(unmapped), len(cases), "; ".join("%s: %s" % (case, ", ".join(keys)) for case, keys in unmapped.items())))
    records = []
    with tempfile.TemporaryDirectory(prefix="abrain-eval-") as cwd:  # an empty folder: no project instruction file, no project settings
        if args.persist:  # a folder that lasts: the transcripts of every run are kept under its one name
            cwd = str(Path(args.out).resolve() / "empty")
            Path(cwd).mkdir(parents=True, exist_ok=True)
        todo = plan(cases, conditions, args.runs)
        for case, condition, index in todo[:len(conditions)]:
            record = run_one(case, condition, index, args, ids, pages, cwd)
            records.append(record)
            if record.get("set_up"):
                print("Stopped before the other runs: %s. Nothing is measured until this condition starts as it should." % record["invalid"], file=sys.stderr)
                return 2
        broken = []

        def one(item):
            if len(broken) >= 3:  # a sign-in or a quota that gives out would spoil every run left
                case, condition, index = item
                return {"case": case["id"], "condition": condition, "run": index, "invalid": "not run: three sessions had already failed to start"}
            record = run_one(*item, args, ids, pages, cwd)
            if record.get("set_up"):
                broken.append(record)
            print("%s %s-%d %s" % (record["case"], record["condition"], record["run"], record.get("invalid") or record["answer"]["strict_pass"]), file=sys.stderr, flush=True)
            return record
        with ThreadPoolExecutor(max_workers=2 * args.jobs if args.jobs > 1 else 1) as pool:
            records += list(pool.map(one, todo[len(conditions):]))
    summary = {condition: metrics.aggregate([r for r in records if r["condition"] == condition]) for condition in conditions}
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
