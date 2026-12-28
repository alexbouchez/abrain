#!/usr/bin/env python3
"""abrain evaluation: the runner.

For each case, in each condition, several times: one headless session (Haiku by default) started in
an empty folder, with one Notion connection and its three read tools, and two built-in tools,
``Skill`` and ``Read``.

- ``without``: the question alone (``briefs/bare.md``), no plugin.
- ``ai``: the Notion AI search arm of the bar: the same, plus ``notion-search`` and
  ``notion-ai-search`` from the plugin's search server, answering as Notion does
  (``ABRAIN_EVIDENCE_CONTRACT=off``); no plugin.
- ``with``: the plugin as installed: its folder loaded, its search server labelling its results
  (``ABRAIN_EVIDENCE_CONTRACT=on``). ``ai`` and ``with`` differ by the plugin alone.

The person's own set-up reaches no session: ``--setting-sources ""`` leaves out their settings,
plugins, skills, hooks and instruction files, ``--strict-mcp-config`` their MCP servers, and
``--settings`` their claude.ai connectors, auto memory and Claude Code's bundled skills
(https://code.claude.com/docs/en/cli-reference#cli-flags,
https://code.claude.com/docs/en/agent-sdk/claude-code-features#what-settingsources-does-not-control).
Each session's start event is then checked: a run in which anything else was loaded is not counted.
``--safe-mode`` would not do: it keeps a ``--mcp-config`` server and the plugin's hooks from running.

``--strict-mcp-config`` skips a plugin's own MCP servers, so the plugin's search server reaches a
session only when ``--mcp-config`` declares it, as ``--search-server`` names it
(``plugin_abrain_notion``, under which its tools keep the names the plugin gives them). The runner
writes each condition's own MCP config from that one file.

``with`` loads a copy of the plugin without ``evals/`` and ``lib/tests/``, and ``isolation.py`` lets
``Read`` open only that copy and the binding folder, so that no session reads the answers.

Each run keeps its transcript (the plugin's checks at the stop read it) and has a state folder of
its own. Its trace is read (the Notion calls, the pages fetched and listed), its answer graded by a
Haiku judge that holds the key and the text of the source pages and has no tool, and the figures of
``metrics.py`` printed per condition, with the gate's verdict on ``with`` against ``without``. Every
run is a model session on your account.

    python3 evals/run.py --list
    python3 evals/run.py --connection <name> --mcp-config <file> --binding-dir <folder>
                         --seed-map <file> --state-seed <folder> --out <folder>
                         [--split dev|held|all] [--runs 3] [--conditions without,ai,with]
                         [--case 'wiki-*'] [--cases <file>] [--keys <file>] [--jobs 4] [--dry-run]

``--connection`` is the name of the Notion server that reaches the workspace under test;
``--mcp-config`` a file that declares that server and the search server (no other is loaded);
``--binding-dir`` a folder that holds that workspace's binding file and no other (the plugin's
start-up text names every workspace bound in its folder: another one there would reach the
sessions and their saved transcripts);
``--state-seed`` the alias table ``seed.py aliases`` wrote, which the plugin finds on an installed
machine;
``--seed-map`` the JSON file ``{fixture key: page id}`` that ``seed.py`` wrote (a workspace's own
cases name page ids directly and need none). ``--cases`` and ``--keys`` run another set in the
same format: a workspace's own questions, with their keys kept outside any repository.
``--dry-run`` prints each command and starts no session.

The first run of each condition is checked before any other is paid for: what loaded, the
connection connected, the session started and ended without error. The runner stops there
otherwise.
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
# The built-in tools of every session ("--tools ... Which built-in tools are available",
# https://code.claude.com/docs/en/cli-reference#cli-flags): the plugin opens its skills and their reference files with them.
SESSION_TOOLS = ("Skill", "Read")
# "A bare tool name removes the matching tools from Claude's context" (--disallowedTools, same page).
BUILT_IN = ("Bash", "Write", "Edit", "NotebookEdit", "Glob", "Grep", "WebFetch", "WebSearch", "TodoWrite", "Agent")
# What a session that starts the runner would pass on to the sessions it measures; the sign-in token stays.
SCRUBBED = ("CLAUDE", "ABRAIN", "NOTION", "MCP_CONNECTION", "MAX_MCP_OUTPUT_TOKENS")
KEPT = ("CLAUDE_CODE_OAUTH_TOKEN",)
# Claude Code's own skills and agents that a session with none of the person's set-up still lists. Another name is taken for
# something of the person's: the run is not counted, and the message names it.
OWN_SKILLS = ("doctor", "plugin-authoring")
OWN_AGENTS = ("claude", "claude-code-guide", "Explore", "general-purpose", "Plan", "statusline-setup", "web-fetch")
# Arguments that would change what a session loads or may do.
NOT_FOR_CLAUDE_ARGS = ("--add-dir", "--allowed-tools", "--allowedTools", "--append-system-prompt", "--bare", "--dangerously-skip-permissions",
                       "--mcp-config", "--no-session-persistence", "--permission-mode", "--plugin-dir", "--plugin-url", "--safe-mode",
                       "--setting-sources", "--settings", "--system-prompt", "--tools")


def load_cases(path: Path, keys: Path = None) -> list:
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if keys:  # a private file completes the cases it names: their question, facts, forbidden statements and sources
        private = {k["id"]: k for k in (json.loads(line) for line in keys.read_text(encoding="utf-8").splitlines() if line.strip())}
        cases = [dict(c, **private.get(c["id"], {})) for c in cases]
    return cases


def isolation(roots: list) -> list:
    """The arguments that keep the person's own set-up out of a session, and give it the evaluation's two hooks
    (``isolation.py``), ``roots`` being the folders ``Read`` may open."""
    hook = {"type": "command", "command": sys.executable, "args": ["-I", "-B", str(HERE / "isolation.py")], "timeout": 10, "onFailure": "block"}
    gate = dict(hook, args=hook["args"] + [str(Path(root).expanduser()) for root in roots])
    settings = {"disableClaudeAiConnectors": True, "autoMemoryEnabled": False, "disableBundledSkills": True,
                "hooks": {"PreToolUse": [{"matcher": "Read", "hooks": [gate]}], "InstructionsLoaded": [{"hooks": [hook]}]}}
    return ["--setting-sources", "", "--strict-mcp-config", "--settings", json.dumps(settings)]


def plugin_tree(args) -> str:
    """The folder the ``with`` condition loads: the copy ``main`` made, else the tree named."""
    return str(getattr(args, "tree", None) or Path(getattr(args, "plugin_dir", None) or HERE.parent).expanduser())


def stage_plugin(source: Path, target: Path) -> None:
    """A copy of the plugin without what holds the answers: ``evals/`` and the tests."""
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".git", "evals", "tests", "__pycache__"))


def mcp_config(servers: dict, condition: str, args) -> dict:
    """One condition's MCP config, from the servers ``--mcp-config`` declares: the connection, and for ``ai`` and ``with`` the
    search server, which answers as Notion does in ``ai`` and with the plugin's labels, as installed, in ``with``."""
    kept = {args.connection: servers[args.connection]}
    if condition != "without" and args.search_server:
        entry = servers[args.search_server]
        env = dict(entry.get("env") or {}, ABRAIN_EVIDENCE_CONTRACT="on" if condition == "with" else "off")
        if args.binding_dir:
            env["CLAUDE_PLUGIN_OPTION_BINDING_PATH"] = str(Path(args.binding_dir).expanduser())
        kept[args.search_server] = dict(entry, env=env)
    return {"mcpServers": kept}


def command(case: dict, condition: str, args) -> list:
    """The headless session of one run. Every condition gets the same brief, model, built-in tools and
    connection; ``ai`` adds the search server's tools, ``with`` adds them and the plugin, with the
    reads of its files."""
    prompt = Path(getattr(args, "brief", None) or HERE / "briefs" / "bare.md").read_text(encoding="utf-8").replace("{question}", case["question"])
    search = getattr(args, "search_server", None)
    if condition == "ai" and not search:
        raise ValueError("the ai condition needs --search-server: the name the MCP config gives the plugin's search server")
    allowed = ["mcp__%s__%s" % (args.connection, tool) for tool in READ_TOOLS] + ["Skill"]  # Read is judged by the gate
    off = list(BUILT_IN) + [t for t in (getattr(args, "off", None) or "").split(",") if t]
    if search and condition in ("ai", "with"):
        allowed += ["mcp__%s__%s" % (search, tool) for tool in SEARCH_TOOLS]
    elif search:
        off.append("mcp__%s" % search)
    # The transcript file is kept: the plugin's checks at the stop read it, and without it they are skipped.
    cmd = [args.claude, "-p", prompt.strip(), "--model", args.model, "--output-format", "stream-json", "--verbose", "--include-hook-events",
           "--max-budget-usd", str(args.max_cost_per_run), "--tools", ",".join(SESSION_TOOLS),
           "--allowedTools", ",".join(allowed), "--disallowedTools", ",".join(off)]
    cmd += isolation([plugin_tree(args)] + [p for p in [getattr(args, "binding_dir", None)] if p] if condition == "with" else [])
    config = (getattr(args, "configs", None) or {}).get(condition) or args.mcp_config
    if config:
        cmd += ["--mcp-config", config]
    if condition == "with":
        cmd += ["--plugin-dir", plugin_tree(args)]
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
            "--max-budget-usd", str(args.max_cost_per_run), "--disallowedTools", "*"] + isolation([]) + shlex.split(getattr(args, "judge_args", None) or "")


def declared_hooks(tree: str) -> dict:
    """hook event -> how many hooks the plugin's ``hooks.json`` declares for it."""
    path = Path(tree) / "hooks" / "hooks.json"
    groups = json.loads(path.read_text(encoding="utf-8"))["hooks"] if path.exists() else {}
    return {event: sum(len(group.get("hooks") or []) for group in entries) for event, entries in groups.items()}


def intruder(seen: dict, condition: str, connection: str, search_server: str = None, tree: str = None) -> str:
    """What a session loaded that its condition does not have, or did not load that it should, from its start event and its
    hook events. Empty when there is nothing to say."""
    with_plugin = condition == "with"
    for plugin in seen.get("plugins") or []:
        name, source = str(plugin.get("name")), str(plugin.get("source"))
        ours = with_plugin and name == "abrain" and source == "abrain@inline" \
            and (not tree or os.path.realpath(str(plugin.get("path"))) == os.path.realpath(tree))
        if not source.endswith("@builtin") and not ours:
            return "another plugin was loaded: %s" % source
    if seen.get("plugin_errors"):
        return "a plugin did not load: %s" % json.dumps(seen["plugin_errors"])[:300]
    servers = {connection} | ({search_server} if search_server and condition != "without" else set())
    extra = sorted(set(seen.get("servers") or {}) - servers)
    if extra:
        return "another MCP server was loaded: %s" % ", ".join(extra)
    built_in = sorted(t for t in seen.get("tools") or [] if not t.startswith("mcp__"))
    if built_in != sorted(SESSION_TOOLS):
        return "the built-in tools are %s, not %s" % (", ".join(built_in) or "none", ", ".join(SESSION_TOOLS))
    extra = [s for s in seen.get("skills") or [] if s not in OWN_SKILLS and not (with_plugin and s.startswith("abrain:"))]
    extra += [a for a in seen.get("agents") or [] if a not in OWN_AGENTS]
    if extra:
        return "another skill or agent was loaded: %s" % ", ".join(extra)
    if seen.get("memory_paths"):
        return "auto memory is on"
    if seen.get("output_style") not in (None, "", "default"):
        return "an output style is set: %s" % seen["output_style"]
    ran, declared = seen.get("hooks") or {}, declared_hooks(tree) if with_plugin and tree else {}
    # With the plugin, a turn may be opened again (its checks can wake the session): the hooks of a turn are counted without it only.
    for event in ("SessionStart",) + (() if with_plugin else ("UserPromptSubmit", "Stop")):
        if ran.get(event, 0) > declared.get(event, 0):
            return "another %s hook ran" % event
    if with_plugin and declared.get("Stop") and not ran.get("Stop"):
        return "the plugin's checks at the end of the turn did not run"
    return ""


def invalid_reason(seen: dict, condition: str, connection: str, search_server: str = None, tree: str = None) -> str:
    """Why a run cannot be counted: the plugin is in the wrong state for its condition, the
    connection did not connect, the search server the ``ai`` and ``with`` conditions get is not
    connected (the ``ai`` arm would then be ``without`` under another name), or the session loaded
    something else (``intruder``). Empty when the run is valid."""
    if not seen.get("started"):
        return "the session did not start or ended on an error (is this configuration folder signed in?)"
    wanted = condition == "with"  # without and ai run with no plugin
    if seen["plugin_loaded"] != wanted:
        return "the plugin is %s in the %s condition" % ("loaded" if seen["plugin_loaded"] else "not loaded", condition)
    status = (seen.get("servers") or {}).get(connection)
    if status != "connected":
        return "the connection %s is %s" % (connection, status or "absent")
    if search_server and condition in ("ai", "with"):
        status = (seen.get("servers") or {}).get(search_server)
        if status != "connected":
            return "the search server %s is %s in the %s condition" % (search_server, status or "absent", condition)
    return intruder(seen, condition, connection, search_server, tree) if "tools" in seen else ""


def instructions_loaded(log: Path) -> str:
    """Why a session cannot be counted: the instruction files it loaded (``isolation.py``), none when nothing was."""
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return "an instruction file was loaded: %s" % ", ".join(json.loads(line) for line in lines) if lines else ""


def binding_problem(folder: str, connection: str) -> str:
    """Why the binding folder cannot be used: the plugin's start-up text names every workspace
    bound in it, so it must hold the scratch workspace's binding and no other."""
    found = sorted(p.name for p in Path(folder).expanduser().glob("*.json")) if folder else []
    if found != ["%s.json" % connection]:
        return ("--binding-dir must name a folder that holds %s.json and no other binding (found: %s): the plugin's start-up text "
                "lists every workspace bound there, and it is saved in each transcript" % (connection, ", ".join(found) or "none"))
    return ""


def clean_environment(args, log: Path) -> dict:
    """The environment of any session the runner starts: nothing of the session that runs the evaluation, the configuration
    folder ``--config-dir`` names, and where the instruction files it loads are written."""
    env = {k: v for k, v in os.environ.items() if k in KEPT or not k.startswith(SCRUBBED)}
    config = getattr(args, "config_dir", None)
    if config:
        env["CLAUDE_CONFIG_DIR"] = str(Path(config).expanduser().resolve())
    env["EVAL_LOADED_LOG"] = str(log.resolve())
    return env


def environment(args, out: Path) -> dict:
    """The environment of one measured session: the clean one, the binding under test, a state folder of its own (seeded with
    ``--state-seed``, the alias table an installed plugin finds there: never the machine's shared folder, where the tables of
    the workspaces really connected may be), and, with ``--second-look``, the verifier turned on, its command wrapped so that
    its tokens are kept."""
    env = clean_environment(args, out / "instructions.jsonl")
    # The plugin's hooks read ABRAIN_BINDING_PATH before the plugin's own option (lib/session.py).
    env["ABRAIN_BINDING_PATH"] = str(Path(args.binding_dir).expanduser())
    state = (out / "state").resolve()
    if state.exists():
        shutil.rmtree(state)
    shutil.copytree(Path(args.state_seed).expanduser(), state) if args.state_seed else state.mkdir()
    env["ABRAIN_STATE_DIR"] = str(state)
    if getattr(args, "second_look", False):  # off as installed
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
    for name in ("verifier.jsonl", "instructions.jsonl", "judge-instructions.jsonl"):
        (out / name).unlink(missing_ok=True)
    env = environment(args, out)
    grader = clean_environment(args, out / "judge-instructions.jsonl")
    args.sessions.acquire()  # the measured sessions are what loads Notion; the judges only read their prompt
    began = time.time()
    base = {"case": case["id"], "condition": condition, "run": index, "split": case.get("split", "dev"), "kind": case.get("kind", ""), "at": round(began)}
    try:
        with tempfile.TemporaryDirectory(dir=cwd) as empty:  # a folder per run: no project file, and no other run's saved results
            proc = subprocess.run(command(case, condition, args), capture_output=True, text=True, timeout=args.timeout, cwd=empty, env=env,
                                  stdin=subprocess.DEVNULL)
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
    why = (invalid_reason(seen, condition, args.connection, getattr(args, "search_server", None), plugin_tree(args))
           or instructions_loaded(out / "instructions.jsonl"))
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
                                env=grader, stdin=subprocess.DEVNULL)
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
                                      "--disallowedTools", "*"] + isolation([]) + shlex.split(args.judge_args or ""), input=prompt,
                                     capture_output=True, text=True, timeout=args.timeout, cwd=cwd, env=grader)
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
    why = instructions_loaded(out / "judge-instructions.jsonl")
    if why:
        record["invalid"] = "in the judge's session %s" % why
        return record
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
    parser.add_argument("--brief", help="another prompt in place of briefs/bare.md (the question alone), with {question} in it: briefs/question.md "
                                        "also says how to search and the shape of the answer")
    parser.add_argument("--plugin-dir", help="the abrain tree the with condition loads: this one by default, another version to compare it")
    parser.add_argument("--off", help="more tools taken out of every condition's context, comma-separated. A tool left in sight and not allowed "
                                       "is refused, and a light model may stop there instead of searching (notion-get-context, which the "
                                       "connector's own instructions ask for first)")
    parser.add_argument("--jobs", type=int, default=1, help="how many measured sessions run side by side, once the first of each condition is checked")
    parser.add_argument("--second-look", action="store_true", help="turn on the plugin's second look (ABRAIN_VERIFY=on), off as installed, "
                                                                   "and keep its tokens")
    parser.add_argument("--state-seed", help="a folder copied as each session's own plugin state: the alias table that seed.py aliases writes, "
                                             "needed for the with condition")
    parser.add_argument("--config-dir", help="the sessions' configuration folder (CLAUDE_CONFIG_DIR), signed in; this shell's by default")
    parser.add_argument("--check-read", metavar="MODEL", help="look for each statement the judge calls invented in the pages and results the session "
                                                              "read, with this model: only what is not there counts as invented")
    parser.add_argument("--check-read-chars", type=int, default=600000)
    parser.add_argument("--judge-args", help="further arguments for the judge's session, as one string")
    parser.add_argument("--mcp-config", help="an MCP config declaring the connection and the search server: each condition gets its own from it")
    parser.add_argument("--binding-dir", help="a folder holding the scratch workspace's binding file and no other")
    parser.add_argument("--search-server", default="plugin_abrain_notion",
                        help="the name --mcp-config gives the plugin's search server: its search tools in the ai and with conditions")
    parser.add_argument("--max-cost-per-run", type=float, default=0.5)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--claude", default="claude")
    parser.add_argument("--claude-args", help="further arguments for every session, as one string")
    args = parser.parse_args()
    args.binding_dir = str(Path(args.binding_dir).expanduser().resolve()) if args.binding_dir else args.binding_dir  # a session runs in a folder of its own
    args.config_dir = args.config_dir or os.environ.get("CLAUDE_CONFIG_DIR")

    conditions = [c for c in (args.conditions or ",".join(CONDITIONS)).split(",") if c]
    if any(c not in CONDITIONS for c in conditions):
        parser.error("--conditions takes: %s" % ", ".join(CONDITIONS))
    if {"ai", "with"} & set(conditions) and not args.search_server:
        parser.error("the ai and with conditions need --search-server: the plugin installs its search server")
    refused = [a for a in shlex.split(args.claude_args or "") if a.split("=")[0] in NOT_FOR_CLAUDE_ARGS]
    if refused:
        parser.error("--claude-args cannot take %s: it changes what a session loads or may do" % ", ".join(refused))
    cases = [c for c in load_cases(Path(args.cases), Path(args.keys) if args.keys else None)
             if fnmatch.fnmatch(c["id"], args.case) and (args.split == "all" or c.get("split", "dev") == args.split)]
    if args.list:
        for case in cases:
            print("%-10s %-5s %-11s %s" % (case["id"], case.get("split", "dev"), case.get("kind", ""), case.get("question", "(question in the keys file)")))
        print("%d case(s); %d run(s) with --runs %d in %d condition(s)" % (len(cases), len(cases) * args.runs * len(conditions), args.runs, len(conditions)))
        return 0
    if not args.connection:
        parser.error("--connection is needed: the name of the Notion server that reaches the workspace under test")
    if not args.mcp_config:
        parser.error("--mcp-config is needed: the file that declares the connection and the search server")
    servers = json.loads(Path(args.mcp_config).expanduser().read_text(encoding="utf-8")).get("mcpServers") or {}
    needed = [args.connection] + ([args.search_server] if {"ai", "with"} & set(conditions) else [])
    absent = [name for name in needed if name not in servers]
    if absent:
        parser.error("--mcp-config does not declare %s" % ", ".join(absent))
    with tempfile.TemporaryDirectory(prefix="abrain-eval-") as work:  # outside the plugin: no project instruction file or settings
        args.tree = str(Path(work) / "plugin")
        stage_plugin(Path(args.plugin_dir or HERE.parent).expanduser(), Path(args.tree))
        args.configs = {}
        for condition in conditions:
            args.configs[condition] = str(Path(work) / ("mcp-%d.json" % len(args.configs)))
            Path(args.configs[condition]).write_text(json.dumps(mcp_config(servers, condition, args)), encoding="utf-8")
        if args.dry_run:
            for case in cases:
                for condition in conditions:
                    print(" ".join(shlex.quote(part) for part in command(case, condition, args)))
            return 0
        return measure(parser, args, cases, conditions, work)


def measure(parser, args, cases: list, conditions: list, work: str) -> int:
    """The runs of ``main``, their summary and the exit code."""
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
    if "with" in conditions and not list(Path(args.state_seed or os.devnull).expanduser().glob("reflex/%s/*.json" % args.connection)):
        parser.error("--state-seed is needed for the with condition: a folder holding the workspace's alias table (seed.py aliases), "
                     "which an installed plugin has")
    records = []
    todo = plan(cases, conditions, args.runs)
    for case, condition, index in todo[:len(conditions)]:
        record = run_one(case, condition, index, args, ids, pages, work)
        records.append(record)
        if record.get("set_up"):
            print("Stopped before the other runs: %s. Nothing is measured until this condition starts as it should." % record["invalid"], file=sys.stderr)
            return 2
    broken = []

    def one(item):
        if len(broken) >= 3:  # a sign-in or a quota that gives out would spoil every run left
            case, condition, index = item
            return {"case": case["id"], "condition": condition, "run": index, "invalid": "not run: three sessions had already failed to start"}
        record = run_one(*item, args, ids, pages, work)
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
