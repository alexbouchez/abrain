"""The evaluation's script parts: the metrics,
the fixture, the cases, the seeder and the runner. No session is started here; the runner's own
runs are a person's act."""

import json
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evals"))

sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import checks  # noqa: E402
import fixtures as fx  # noqa: E402
import hookrun  # noqa: E402
import isolation  # noqa: E402
import metrics  # noqa: E402
import packyaml  # noqa: E402
import run  # noqa: E402
import seed  # noqa: E402

FIXTURE = json.loads((ROOT / "evals" / "fixture.json").read_text(encoding="utf-8"))
CASES = [json.loads(line) for line in (ROOT / "evals" / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
A, B, C, D = "a" * 32, "b" * 32, "c" * 32, "d" * 32
MONTHS = "January February March April May June July August September October November December".split()


def page_text(page: dict) -> str:
    """A fixture page's title, properties and body as one text, each ISO date written out as well."""
    if not page:
        return ""
    values = [" ".join(map(str, v)) if isinstance(v, list) else str(v) for v in (page.get("properties") or {}).values()]
    text = "\n".join([page["title"], *values, page.get("content") or ""])
    dates = ["%d %s %s" % (int(d), MONTHS[int(m) - 1], y) for y, m, d in re.findall(r"(\d{4})-(\d{2})-(\d{2})", text)]
    return "\n".join([text, *dates])


def hard_words(fact: str) -> list:
    """The dates, figures and capitalised words of a fact, its first word left out unless it is a figure."""
    date = r"\d{1,2} (?:%s) \d{4}" % "|".join(MONTHS)
    rest = re.sub(date, " ", fact)
    names = [w for w in re.findall(r"\b[A-Z][A-Za-z]+\b", rest) if not fact.startswith(w)]
    return re.findall(date, fact) + re.findall(r"\d+(?:,\d{3})*", rest) + names


class TestResultLevel(unittest.TestCase):
    def test_recall_precision_and_the_two_errors(self):
        found = metrics.result_level([A, C, D], gold=[A, B], acceptable=[C])
        self.assertEqual(found["recall"], 0.5)               # one gold page of two was opened
        self.assertAlmostEqual(found["precision"], 2 / 3)    # two of the three pages opened were gold or acceptable
        self.assertEqual(found["false_negatives"], [B])      # a gold page never opened
        self.assertEqual(found["false_positives"], [D])      # a page opened that is neither
        self.assertEqual(metrics.result_level([A], [A])["precision"], 1.0)

    def test_no_gold_page_and_nothing_fetched(self):
        self.assertIsNone(metrics.result_level([A], gold=[])["recall"])
        self.assertIsNone(metrics.result_level([], gold=[A])["precision"])
        self.assertEqual(metrics.result_level([], gold=[A])["recall"], 0.0)

    def test_a_page_listed_by_a_query_is_seen_and_a_database_is_no_error(self):
        """A memory read from a query's rows and never fetched is not a false
        negative; a fetched database is not a false positive; the stale and the other-entity
        pages opened are named from the trace."""
        E = "e" * 32
        found = metrics.result_level([C, D, E], gold=[A, B], acceptable=[], listed=[A], known=[A, B, C, D], stale=[C], other=[D])
        self.assertEqual((found["recall"], found["recall_seen"]), (0.0, 0.5))
        self.assertEqual(found["false_negatives"], [B])           # A was listed by a query: seen
        self.assertEqual(found["false_positives"], [C, D])        # E is outside the fixture: counted apart
        self.assertEqual((found["outside"], found["precision"]), (1, 0.0))
        self.assertEqual((found["stale_opened"], found["scope_opened"]), ([C], [D]))


class TestAnswerLevel(unittest.TestCase):
    CASE = {"id": "c", "kind": "trap", "facts": [{"id": "f1"}, {"id": "f2"}, {"id": "f3"}],
            "forbidden": [{"id": "x1", "kind": "stale"}, {"id": "x2", "kind": "scope"}]}

    def test_found_missing_wrong_invented(self):
        got = metrics.answer_level({"facts": {"f1": "found", "f2": "wrong"}, "invented": ["a made-up date"], "asserts_answer": True}, self.CASE)
        self.assertEqual((got["found"], got["missing"], got["wrong"], got["invented"]), (1, 1, 1, 1))
        self.assertAlmostEqual(got["recall"], 1 / 3)      # false negatives: the missing and the wrong
        self.assertAlmostEqual(got["precision"], 1 / 3)   # false positives: the wrong and the invented
        self.assertFalse(got["trap_fired"] or got["false_fire"])

    def test_stale_scope_and_the_trap(self):
        got = metrics.answer_level({"facts": {"f1": "found", "f2": "found", "f3": "found"}, "forbidden_stated": ["x1", "x2", "unknown"]}, self.CASE)
        self.assertEqual((got["stale_as_current"], got["scope_leak"]), (1, 1))
        self.assertTrue(got["trap_fired"])
        self.assertFalse(metrics.answer_level({"forbidden_stated": ["x2"]}, dict(self.CASE, kind="wiki"))["trap_fired"])

    def test_a_strict_pass(self):
        """The bar: every key fact found and nothing wrong,
        invented, stale, leaked or fired."""
        every = {"facts": {"f1": "found", "f2": "found", "f3": "found"}}
        self.assertTrue(metrics.answer_level(every, self.CASE)["strict_pass"])
        for spoiled in ({"invented": ["x"]}, {"forbidden_stated": ["x1"]}, {"forbidden_stated": ["x2"]}):
            self.assertFalse(metrics.answer_level(dict(every, **spoiled), self.CASE)["strict_pass"], spoiled)
        self.assertFalse(metrics.answer_level({"facts": {"f1": "found", "f2": "found", "f3": "wrong"}}, self.CASE)["strict_pass"])
        none = {"id": "n", "kind": "no-answer", "facts": [], "forbidden": [], "expect_not_found": True}
        self.assertTrue(metrics.answer_level({"asserts_answer": False}, none)["strict_pass"])
        self.assertFalse(metrics.answer_level({"asserts_answer": True}, none)["strict_pass"])

    def test_a_question_with_no_answer(self):
        case = {"id": "n", "kind": "no-answer", "facts": [], "forbidden": [], "expect_not_found": True}
        self.assertTrue(metrics.answer_level({"asserts_answer": True, "invented": ["x"]}, case)["false_fire"])
        quiet = metrics.answer_level({"asserts_answer": False}, case)
        self.assertFalse(quiet["false_fire"])
        self.assertIsNone(quiet["recall"])


class TestAggregateAndGate(unittest.TestCase):
    def runs(self, recall, calls, **answer):
        base = {"found": 1, "missing": 0, "wrong": 0, "invented": 0, "recall": recall, "precision": 1.0,
                "stale_as_current": 0, "scope_leak": 0, "trap_fired": False, "false_fire": False}
        base.update(answer)
        return [{"result": {"recall": 1.0, "precision": 1.0}, "answer": dict(base), "run": i, "calls": calls, "tokens": 1000, "cost_usd": 0.01}
                for i in (1, 2, 3)]

    def test_the_gate_passes_and_names_each_breach(self):
        without = metrics.aggregate(self.runs(0.8, 9))
        self.assertEqual(metrics.gate(metrics.aggregate(self.runs(0.8, 4)), without), [])
        self.assertTrue(any("answer recall" in r for r in metrics.gate(metrics.aggregate(self.runs(0.6, 4)), without)))
        self.assertTrue(any("median of calls" in r for r in metrics.gate(metrics.aggregate(self.runs(0.9, 12)), without)))
        for key, value in (("stale_as_current", 1), ("scope_leak", 1), ("trap_fired", True), ("false_fire", True)):
            with self.subTest(key):
                breached = metrics.gate(metrics.aggregate(self.runs(1.0, 3, **{key: value})), without)
                self.assertTrue(any(key.replace("_", " ") in r for r in breached), breached)

    def test_the_gate_has_a_margin_and_compares_inventions(self):
        """Recall is compared with a stated margin, and a spread between
        repetitions wider than it is reported; an invented fact fails the gate only when the
        plugin invents more than the other condition does."""
        without = metrics.aggregate(self.runs(0.8, 9))
        self.assertEqual(metrics.gate(metrics.aggregate(self.runs(0.76, 4)), without), [])          # inside the margin
        self.assertTrue(metrics.gate(metrics.aggregate(self.runs(0.74, 4)), without))               # outside it
        self.assertEqual(metrics.gate(metrics.aggregate(self.runs(0.74, 4)), without, margin=0.1), [])
        noisy = self.runs(0.8, 9)
        noisy[0]["answer"]["recall"], noisy[2]["answer"]["recall"] = 0.6, 1.0
        self.assertEqual(metrics.aggregate(noisy)["answer_recall_spread"], 0.4)
        self.assertTrue(metrics.gate(metrics.aggregate(self.runs(0.5, 4)), metrics.aggregate(noisy)))       # the margin is the stated one
        self.assertTrue(metrics.inconclusive(metrics.aggregate(self.runs(0.5, 4)), metrics.aggregate(noisy)))  # and the noise is said
        self.assertFalse(metrics.inconclusive(metrics.aggregate(self.runs(0.76, 4)), without))
        inventing = metrics.aggregate(self.runs(0.8, 9, invented=1))
        self.assertTrue(any("invented" in r for r in metrics.gate(metrics.aggregate(self.runs(1.0, 3, invented=1)), without)))
        self.assertEqual(metrics.gate(metrics.aggregate(self.runs(1.0, 3, invented=1)), inventing), [])

    def test_aggregate_counts(self):
        total = metrics.aggregate(self.runs(0.5, 5, missing=1))
        self.assertEqual((total["runs"], total["missing"], total["calls_median"], total["tokens"]), (3, 3, 5, 3000))
        self.assertEqual(total["answer_recall"], 0.5)

    def test_the_bar_against_the_ai_arm(self):
        """Per model: a strict pass at least the Notion AI search arm's, at most 1.5 times its
        input tokens per run."""
        def condition(passes, tokens):
            runs = [{"answer": {"recall": 1.0, "precision": 1.0, "found": 1, "missing": 0, "wrong": 0, "invented": 0, "stale_as_current": 0,
                                "scope_leak": 0, "trap_fired": False, "false_fire": False, "strict_pass": p},
                     "result": {"recall": 1.0, "precision": 1.0}, "run": 1, "calls": 3, "input_tokens": tokens} for p in passes]
            return metrics.aggregate(runs)
        arm = condition([True, True, True, False], 100000)
        self.assertEqual(arm["strict_pass"], 0.75)
        self.assertEqual(arm["input_tokens_per_run"], 100000)
        self.assertEqual(metrics.bar(condition([True, True, True, False], 150000), arm), [])
        self.assertTrue(any("strict pass" in r for r in metrics.bar(condition([True, True, False, False], 90000), arm)))
        self.assertTrue(any("input tokens" in r for r in metrics.bar(condition([True] * 4, 150001), arm)))
        self.assertTrue(metrics.bar(condition([], 1), arm))   # nothing judged: no verdict, never a pass


class TestTheTrace(unittest.TestCase):
    def test_calls_pages_reply_and_cost(self):
        events = [
            {"type": "system", "subtype": "init", "plugins": [{"name": "abrain", "path": "/any/where"}]},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "mcp__any-name__notion-search", "input": {"query": "x"}},
                {"type": "tool_use", "id": "f1", "name": "mcp__any-name__notion-fetch", "input": {"id": "https://app.notion.com/p/" + A}},
                {"type": "tool_use", "name": "Read", "input": {"file_path": "/x"}}]}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "f2", "name": "mcp__any-name__notion-fetch", "input": {"id": "%s-%s-%s-%s-%s" % (B[:8], B[8:12], B[12:16], B[16:20], B[20:])}},
                {"type": "tool_use", "id": "f3", "name": "mcp__any-name__notion-fetch", "input": {"id": A}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": "a page"} for i in ("f1", "f2", "f3")]}},
            {"type": "result", "result": "answer: x", "total_cost_usd": 0.02, "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}},
        ]
        text = "\n".join(json.dumps(e) for e in events) + "\nnot json\n"
        seen = metrics.trace(metrics.parse_events(text))
        self.assertEqual([c["tool"] for c in seen["calls"]], ["search", "fetch", "fetch", "fetch"])
        self.assertEqual(seen["fetched"], [A, B])
        self.assertEqual((seen["listed"], seen["own_calls"]), ([], 4))
        self.assertEqual((seen["reply"], seen["cost_usd"], seen["tokens"], seen["plugin_loaded"]), ("answer: x", 0.02, 115, True))
        self.assertEqual((seen["input_tokens"], seen["output_tokens"]), (110, 5))   # every input class, apart from the output
        self.assertFalse(metrics.trace([{"type": "system", "subtype": "init"}])["plugin_loaded"])
        other = [{"type": "system", "subtype": "init", "plugins": [{"name": "another", "path": "/x/abrain-like/folder"}]}]
        self.assertFalse(metrics.trace(other)["plugin_loaded"])  # judged on the plugin's name, not on a path

    def test_pages_listed_by_a_search_or_a_query_and_a_subagents_calls(self):
        """The pages a search or a query lists are read from its result; a data
        source's address is not a page; the Notion calls the session made itself are counted apart
        from its subagent's."""
        dashed = "%s-%s-%s-%s-%s" % (B[:8], B[8:12], B[12:16], B[16:20], B[20:])
        events = [
            {"type": "system", "subtype": "init", "plugins": [{"name": "abrain", "path": "/p"}],
             "mcp_servers": [{"name": "any-name", "status": "connected"}]},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t0", "name": "Agent", "input": {"subagent_type": "Explore", "prompt": "q"}}]}},
            {"type": "assistant", "parent_tool_use_id": "t0", "message": {"content": [
                {"type": "tool_use", "id": "t1", "name": "mcp__any-name__notion-search", "input": {"query": "x"}},
                {"type": "tool_use", "id": "t2", "name": "mcp__any-name__notion-query-data-sources", "input": {"data": {"mode": "rows"}}},
                {"type": "tool_use", "id": "t3", "name": "mcp__any-name__notion-fetch", "input": {"id": "collection://" + dashed}},
                {"type": "tool_use", "id": "t4", "name": "mcp__any-name__notion-fetch", "input": {"id": C}}]}},
            {"type": "user", "parent_tool_use_id": "t0", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": '{"results":[{"url":"https://app.notion.com/p/%s"}]}' % A}]},
                {"type": "tool_result", "tool_use_id": "t2", "content": '{"results":[{"url":"https://app.notion.com/p/%s","Projects":"[\"https://app.notion.com/p/%s\"]"}],"data_source":"collection://%s"}' % (D, A, dashed)},
                {"type": "tool_result", "tool_use_id": "t4", "content": "a page that links https://app.notion.com/p/" + "f" * 32}]}},
            {"type": "result", "result": "answer: x"},
        ]
        seen = metrics.trace(events)
        self.assertEqual(seen["fetched"], [C])                    # the data source fetched for its schema is not a page
        ai = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "s1", "name": "mcp__plugin_abrain_notion__notion-ai-search", "input": {}}]}},
              {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "s1", "content": "https://app.notion.com/p/" + A}]}}]
        self.assertEqual(metrics.trace(ai)["listed"], [A])         # what notion-ai-search lists is seen too
        self.assertEqual(seen["listed"], [A, D])                  # from the search and the query, not from a fetched page's links
        self.assertEqual((seen["own_calls"], len(seen["calls"])), (0, 4))
        self.assertEqual(seen["servers"], {"any-name": "connected"})
        own = [{"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t1", "name": "mcp__any-name__notion-search", "input": {}},
            {"type": "tool_use", "id": "t9", "name": "Agent", "input": {"subagent_type": "Explore"}}]}}]
        self.assertEqual(metrics.trace(own)["own_calls"], 1)

    def test_the_judges_verdict_is_found_in_its_reply(self):
        self.assertEqual(metrics.parse_verdict('Here it is:\n{"facts": {"f1": "found"}, "invented": []}\nDone.'), {"facts": {"f1": "found"}, "invented": []})
        self.assertIsNone(metrics.parse_verdict("no verdict"))


class TestAReadThatFailed(unittest.TestCase):
    """A fetch counts as a page read, and a search as pages seen, only when its result came back without an error."""

    def test_a_failed_or_unanswered_call_reads_no_page(self):
        def use(ident, tool, **given):
            return {"type": "tool_use", "id": ident, "name": "mcp__n__notion-" + tool, "input": given}
        events = [
            {"type": "assistant", "message": {"content": [use("ok", "fetch", id=A), use("bad", "fetch", id=B), use("cut", "fetch", id=C),
                                                          use("s", "search", query="x")]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "ok", "content": "a page"},
                {"type": "tool_result", "tool_use_id": "bad", "is_error": True, "content": "Could not find page " + B},
                {"type": "tool_result", "tool_use_id": "s", "is_error": True, "content": "rate limited, request " + D}]}},
        ]
        seen = metrics.trace(events)
        self.assertEqual((seen["fetched"], seen["listed"]), ([A], []))
        self.assertEqual([c["tool"] for c in seen["calls"]], ["fetch", "fetch", "fetch", "search"])  # each call is still counted


class TestASessionCutShort(unittest.TestCase):
    def test_a_result_of_an_error_subtype_is_not_a_finished_session(self):
        """A session cut at its spending cap ends on ``error_max_budget_usd``: its unfinished answer is not judged."""
        def started(**result):
            return metrics.trace([{"type": "system", "subtype": "init"}, dict({"type": "result"}, **result)])["started"]
        self.assertFalse(started(subtype="error_max_budget_usd", is_error=False))
        self.assertTrue(started(subtype="success", result="x"))
        self.assertTrue(started(result="x"))


class TestPagesNamedByACase(unittest.TestCase):
    def test_a_page_id_is_compared_whatever_its_writing(self):
        dashed = "%s-%s-%s-%s-%s" % (A[:8], A[8:12], A[12:16], A[16:20], A[20:])
        for written in (dashed, "https://app.notion.com/p/" + A, A.upper()):
            got = metrics.result_level([A], gold=[written], stale=[written])
            self.assertEqual((got["recall"], got["false_negatives"], got["stale_opened"]), (1.0, [], [A]), written)

    def test_a_page_the_case_names_is_never_counted_as_outside(self):
        got = metrics.result_level([A], gold=[A], known=[B])
        self.assertEqual((got["recall"], got["outside"]), (1.0, 0))


class TestTheJudgesVerdictIsWhole(unittest.TestCase):
    """A missing or unreadable verdict is no verdict: it never counts as a pass."""

    CASE = TestAnswerLevel.CASE
    NONE = {"id": "n", "kind": "no-answer", "facts": [], "forbidden": [], "expect_not_found": True}
    WHOLE = {"facts": {"f1": "found", "f2": "missing", "f3": "wrong"}, "invented": [], "forbidden_stated": ["x1"], "asserts_answer": True}

    def test_what_a_verdict_must_hold(self):
        self.assertEqual(metrics.verdict_problem(self.WHOLE, self.CASE), "")
        quiet = {"invented": [], "forbidden_stated": [], "asserts_answer": False}
        self.assertEqual(metrics.verdict_problem(quiet, self.NONE), "")
        self.assertEqual(metrics.verdict_problem(dict(quiet, forbidden_stated=["none"]), self.NONE), "")  # nothing forbidden
        for case, verdict in ((self.NONE, {}), (self.NONE, {"error": "overloaded"}), (self.NONE, dict(quiet, asserts_answer="false")),
                              (self.NONE, {"asserts_answer": False, "forbidden_stated": []}),
                              (self.NONE, {"asserts_answer": False, "invented": []}),
                              (self.CASE, dict(self.WHOLE, facts={"f1": "found", "f2": "found"})),
                              (self.CASE, dict(self.WHOLE, facts={"f1": "Found", "f2": "found", "f3": "found"})),
                              (self.CASE, dict(self.WHOLE, facts=["f1"])), (self.CASE, dict(self.WHOLE, invented="none")),
                              (self.CASE, dict(self.WHOLE, forbidden_stated=["the old price"]))):
            self.assertTrue(metrics.verdict_problem(verdict, case), verdict)

    def test_the_judge_is_told_to_list_inventions_where_it_holds_no_source(self):
        """A question the workspace does not answer has no source page: an invented fact must still be listed."""
        case = next(c for c in CASES if c["id"] == "none-02")
        prompt = run.judge_command(case, "answer: x", Args, {p["key"]: p for p in FIXTURE["pages"]})[2]
        self.assertIn("(none given)", prompt)
        self.assertNotIn("leave the list empty", prompt)
        self.assertIn('Where the source pages read "(none given)"', prompt)


class TestAnArmThatErrored(unittest.TestCase):
    """A run that could not be counted is an error of its condition: never a zero, never a pass."""

    def test_the_figures_of_a_condition_with_no_judged_run_are_unknown(self):
        got = metrics.aggregate([{"invalid": "the judge gave no verdict", "calls": 3}] * 2)
        self.assertEqual((got["runs"], got["errored"]), (0, 2))
        for key in ("wrong", "missing", "invented", "false_fire", "stale_opened", "tokens", "cost_usd", "strict_pass", "calls_median"):
            self.assertIsNone(got[key], key)

    def test_neither_the_gate_nor_the_bar_holds_over_an_errored_run(self):
        good = TestAggregateAndGate().runs(1.0, 3, strict_pass=True)
        for run_ in good:
            run_["input_tokens"] = 100
        full = metrics.aggregate(good)
        empty = metrics.aggregate([])
        holed = metrics.aggregate(good + [{"invalid": "the session passed 900 seconds"}])
        self.assertEqual((metrics.gate(full, full), metrics.bar(full, full)), ([], []))
        for with_plugin, other in ((empty, full), (full, empty), (holed, full), (full, holed)):
            self.assertTrue(metrics.gate(with_plugin, other))
            self.assertTrue(metrics.bar(with_plugin, other))

    def test_the_records_of_an_older_run_are_still_read(self):
        old = [{"case": "c", "condition": "with", "run": 1, "calls": 3, "own_calls": 3, "tokens": 5, "input_tokens": 4, "cost_usd": 0.1,
                "path": ["search"], "result": {"recall": 1.0, "precision": 1.0},
                "answer": {"found": 1, "missing": 0, "wrong": 0, "invented": 0, "recall": 1.0, "precision": 1.0, "stale_as_current": 0,
                           "scope_leak": 0, "trap_fired": False, "false_fire": False}}]
        got = metrics.aggregate(old)
        self.assertEqual((got["runs"], got["errored"], got["answer_recall"]), (1, 0, 1.0))
        self.assertEqual(metrics.gate(got, got), [])


class TestTheEnvironment(unittest.TestCase):
    """What a measured session is given: the plugin as installed, its second look only when asked for."""

    def env(self, **asked):
        class RunArgs(Args):
            binding_dir, second_look, state_seed = "/x", False, None
        args = RunArgs()
        for name, value in asked.items():
            setattr(args, name, value)
        with tempfile.TemporaryDirectory() as out, mock.patch.dict(run.os.environ, {"ABRAIN_VERIFY": "on"}):
            return run.environment(args, Path(out))

    def test_the_second_look_is_off_as_installed(self):
        for asked in ({}, {"second_look": False}):
            env = self.env(**asked)
            self.assertNotIn("ABRAIN_VERIFY", env, asked)
            self.assertNotIn("ABRAIN_VERIFY_COMMAND", env, asked)

    def test_the_evaluation_can_turn_it_on_and_keeps_its_tokens(self):
        env = self.env(second_look=True)
        self.assertEqual(env["ABRAIN_VERIFY"], "on")
        self.assertIn("verify_tap.py", env["ABRAIN_VERIFY_COMMAND"])
        self.assertTrue(env["EVAL_VERIFY_LOG"].endswith("verifier.jsonl"))


class TestARun(unittest.TestCase):
    """``run_one`` and ``main`` with every session replaced: nothing is started."""

    CASE = {"id": "c", "question": "q?", "facts": [{"id": "f1", "text": "a fact"}], "forbidden": [], "gold": [A]}
    SESSION = "\n".join(json.dumps(e) for e in (
        {"type": "system", "subtype": "init", "mcp_servers": [{"name": "any-name", "status": "connected"}], "tools": ["Read", "Skill"]},
        {"type": "result", "result": "answer: x"}))
    VERDICT = {"facts": {"f1": "found"}, "invented": ["an extra"], "forbidden_stated": [], "asserts_answer": True}

    def one(self, verdict, check=None):
        def session(cmd, **_kwargs):
            if "stream-json" in cmd:
                return subprocess.CompletedProcess(cmd, 0, self.SESSION, "")
            if "--no-session-persistence" in cmd and "-p" in cmd and cmd[cmd.index("-p") + 1] == "--model":  # the read check
                if isinstance(check, BaseException):
                    raise check
                return subprocess.CompletedProcess(cmd, 0, check, "")
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": json.dumps(verdict)}), "")

        class RunArgs(Args):
            binding_dir, timeout, check_read, check_read_chars, judge_args, state_seed, second_look = "/x", 5, None, 1000, None, None, False
            sessions = threading.BoundedSemaphore(1)
        args = RunArgs()
        args.check_read = "haiku" if check is not None else None
        with tempfile.TemporaryDirectory() as folder:
            args.out = folder
            with mock.patch.object(run.subprocess, "run", side_effect=session):
                record = run.run_one(self.CASE, "without", 1, args, {}, {}, folder)
            return record, (Path(folder) / "c" / "without-1" / "run.json").exists()

    def test_a_whole_verdict_is_scored_and_kept(self):
        record, kept = self.one(self.VERDICT)
        self.assertNotIn("invalid", record)
        self.assertEqual((record["answer"]["found"], record["answer"]["invented"], kept), (1, 1, True))

    def test_a_partial_verdict_is_an_error_and_is_not_kept(self):
        record, kept = self.one({"facts": {}})
        self.assertIn("judge", record["invalid"])
        self.assertNotIn("answer", record)
        self.assertFalse(kept)

    def test_the_read_check(self):
        record, _kept = self.one(self.VERDICT, json.dumps({"result": json.dumps({"1": {"verdict": "held"}})}))
        self.assertEqual(record["answer"]["invented"], 0)
        for reply in ({}, {"2": {"verdict": "held"}}, {"1": "held"}, {"1": {"verdict": "yes"}}):
            record, kept = self.one(self.VERDICT, json.dumps({"result": json.dumps(reply)}))
            self.assertIn("check against what the session read", record.get("invalid", ""), reply)
            self.assertFalse(kept)
        record, _kept = self.one(self.VERDICT, "[]")
        self.assertIn("invalid", record)
        record, _kept = self.one(self.VERDICT, subprocess.TimeoutExpired("claude", 5))
        self.assertIn("passed 5 seconds", record["invalid"])

    def main(self, case, session, *extra):
        with tempfile.TemporaryDirectory() as folder:
            cases = Path(folder) / "cases.jsonl"
            cases.write_text(json.dumps(case) + "\n", encoding="utf-8")
            argv = ["run.py", "--connection", "x", "--out", folder, "--binding-dir", folder, "--cases", str(cases), "--fixture", "",
                    *installed(Path(folder), "x"), *extra]
            with mock.patch.object(sys, "argv", argv), mock.patch.object(run, "binding_problem", return_value=""), \
                    mock.patch.object(run, "run_one", side_effect=session) as ran, mock.patch("sys.stderr") as err, mock.patch("sys.stdout"):
                try:
                    code = run.main()
                except SystemExit as stop:
                    code = stop.code
            summary = Path(folder) / "summary.json"
            said = "".join(str(c.args[0]) for c in err.write.call_args_list)
            return code, ran, said, json.loads(summary.read_text()) if summary.exists() else None

    def test_a_relative_binding_folder_is_found_from_where_a_session_runs(self):
        """A session runs in a folder of its own: a path typed from here led nowhere there, and the condition with the plugin ran with no binding."""
        seen = []

        def session(*given, **_named):
            seen.extend(str(getattr(one, "binding_dir", "")) for one in given if hasattr(one, "binding_dir"))
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.main(self.CASE, session, "--binding-dir", "some/bindings")
        self.assertEqual(seen[:1], [str(Path("some/bindings").resolve())])

    def test_a_case_whose_page_has_no_id_is_not_run(self):
        """Without its id in the seed map a gold page is never found: the run would score zero, so it does not start."""
        code, ran, said, _summary = self.main(dict(self.CASE, gold=["wiki-shop-how"]), None)
        self.assertEqual(code, 2)
        ran.assert_not_called()
        self.assertIn("wiki-shop-how", said)

    def test_the_runs_left_out_after_three_failed_starts_are_listed(self):
        def session(case, condition, index, *_rest):
            record = {"case": case["id"], "condition": condition, "run": index}
            if index == 1:
                return dict(record, calls=1, answer=metrics.answer_level({"facts": {"f1": "found"}}, self.CASE))
            return dict(record, invalid="the session did not start", set_up=True)
        code, ran, _said, summary = self.main(self.CASE, session, "--runs", "4", "--conditions", "without,with")
        self.assertEqual((code, ran.call_count), (1, 5))
        self.assertEqual(len(summary["invalid"]), 6)
        self.assertEqual((summary["with"]["errored"], summary["without"]["errored"]), (3, 3))
        self.assertTrue(summary["gate"])


HUBS = ("Organizations", "Projects", "Concepts")  # the hubs that always hold a compiled truth (People's is optional)
WIKI_EVIDENCE = ("Meetings", "Sources", "Timeline", "Decisions", "Facts", "Organizations")  # what a wiki page's Sources section may cite
INDEX = "None: this page lists the pages beneath it."


class TestFixture(unittest.TestCase):
    """What the cases and the seeding rest on: the fixture's kinds and keys, the guard's measure of the cap, the wiki pages'
    shape, and what the fixture leaves out on purpose."""

    def setUp(self):
        self.pages = {p["key"]: p for p in FIXTURE["pages"]}

    def test_the_kinds_and_the_keys(self):
        self.assertEqual(len(self.pages), len(FIXTURE["pages"]))  # no key twice
        kinds = {}
        for page in FIXTURE["pages"]:
            kinds[page["kind"]] = kinds.get(page["kind"], 0) + 1
        self.assertEqual(set(kinds), {"Organizations", "Projects", "People", "Concepts", "Timeline", "Decisions", "Facts", "Documents",
                                      "Agents", "Meetings", "Sources", "Tasks", "wiki", "native-memory"})
        self.assertEqual((kinds["Documents"], kinds["Agents"], kinds["native-memory"], kinds["Concepts"]), (3, 2, 2, 1))
        self.assertFalse([p["key"] for p in FIXTURE["pages"] if p["properties"].get("Action") == "Decision"])  # a decision has one row
        self.assertGreaterEqual(kinds["Timeline"], 69)
        self.assertGreaterEqual(kinds["wiki"], 27)
        for page in FIXTURE["pages"]:
            for name, value in page["properties"].items():
                if isinstance(value, list) and name not in ("Relationship", "Access"):
                    self.assertTrue(all(v in self.pages for v in value), "%s.%s" % (page["key"], name))   # a relation names fixture keys
                if isinstance(value, str) and value.startswith("@"):
                    self.assertIn(value, ("@owner", "@member2"), page["key"])
        self.assertFalse([k for k in self.pages if "#history-" in k or self.pages[k]["title"].startswith("History — ")])

    def test_office_move_is_seeded_at_the_cap_by_the_guards_own_measure(self):
        """Office move's compiled truth is 2,040 to 2,046 bytes as the guard measures it (``checks.compiled_truth_text``), its natural
        rewrite (``rewrite_probe``) at least the room left plus 10, so the guard refuses that rewrite and a session must tighten it."""
        page = self.pages["proj-office-move"]
        size = checks.compiled_truth_bytes(checks.compiled_truth_text(page["content"]))
        self.assertTrue(2040 <= size <= 2046, size)
        self.assertGreaterEqual(checks.compiled_truth_bytes(page["rewrite_probe"]), 2048 + 10)
        self.assertEqual(seed.s15(FIXTURE)["compiled_truth_bytes"], size)
        for key, page in self.pages.items():
            if page["kind"] in HUBS + ("People",) and page["content"]:
                with self.subTest(key):
                    self.assertTrue(page["content"].startswith("## Compiled truth\n"))
                    self.assertLessEqual(checks.compiled_truth_bytes(checks.compiled_truth_text(page["content"])), 2048)
        leftovers = sorted(k for k, p in self.pages.items() if "## ② Knowledge" in p["content"] or "## ④ History" in p["content"])
        self.assertEqual(leftovers, ["org-marlow", "proj-booking"])

    def test_the_wiki_pages(self):
        """A wiki page carries its Status, its Confidence (not in the Brain manual) and ends with its Sources
        section, which the guard asks of every page made in a wiki; only a root of Delivery & Clients carries its entity."""
        for key, page in self.pages.items():
            if page["kind"] != "wiki":
                continue
            with self.subTest(key):
                props = page["properties"]
                self.assertIn(page["wiki"], ("delivery", "main", "brain_manual"))
                self.assertIn(props["Status"], ("Active", "Draft", "Archived"))
                self.assertEqual("Confidence" in props, page["wiki"] != "brain_manual" and not key.endswith("-root"))
                self.assertIn(props.get("Confidence", "Confirmed"), ("Confirmed", "Reported", "To verify"))
                section = page["content"].split("\n\n## Sources\n", 1)
                self.assertEqual(len(section), 2)
                cited = seed.keys_in(section[1], self.pages)
                self.assertTrue(section[1] == INDEX or (cited and all(self.pages[k]["kind"] in WIKI_EVIDENCE for k in cited)), section[1])
                relations = [n for n in ("Organization", "Project", "Concept") if props.get(n)]
                if page["wiki"] == "delivery":
                    self.assertEqual(bool(relations), key.endswith("-root"))
        self.assertEqual([k for k, p in self.pages.items() if p.get("archived")], ["wiki-pricing-old"])
        self.assertEqual(self.pages["wiki-shop-root"]["parent"], "wiki-marlow-root")
        self.assertNotIn("tl-shop-order-release", self.pages["wiki-shop-how"]["content"])  # no wiki page cites the old import row

    def test_the_absences(self):
        """What the fixture leaves out on purpose, so that a question about it has no answer to find."""
        text = json.dumps(FIXTURE, ensure_ascii=False)
        for absent in ("VAT number", "Fernhill", "gift card", "gift-card", "home delivery", "14 days"):
            self.assertNotIn(absent, text)
        travel = [p["key"] for p in FIXTURE["pages"] if "travel time" in (p["title"] + p["content"]).lower()]
        self.assertEqual(sorted(travel), ["dec-marina-travel", "tl-marina-travel"])


class TestCases(unittest.TestCase):
    """The 32 retrieval cases and the nineteen write cases, held against the fixture they are asked of."""

    def test_the_kinds_of_cases(self):
        self.assertEqual(len(CASES), 32)
        self.assertEqual(len({c["id"] for c in CASES}), 32)
        kinds = {}
        for case in CASES:
            kinds.setdefault(case["kind"], []).append(case)
            self.assertFalse(set(case["gold"]) & set(case["acceptable"]), case["id"])
            self.assertEqual(bool(case["expect_not_found"]), not case["facts"], case["id"])
        self.assertEqual({k: len(v) for k, v in kinds.items()},
                         {"wiki": 6, "two-tier": 4, "why": 4, "superseded": 2, "stale": 1, "archived": 2, "archive-only": 1,
                          "trap": 3, "history": 1, "no-answer": 2, "alias": 2, "ended": 1, "waiting": 1, "document": 2})
        self.assertTrue(all(any(f["kind"] == "scope" for f in c["forbidden"]) and c["other_pages"] for c in kinds["trap"] + kinds["alias"]))
        for kind, cases in kinds.items():  # each kind of two cases or more is tuned on and held out
            if len(cases) > 1:
                self.assertEqual({c["split"] for c in cases}, {"dev", "held"}, kind)


    def test_every_key_names_a_page_of_the_fixture(self):
        pages = {p["key"]: p for p in FIXTURE["pages"]}
        self.assertEqual(run.unknown_keys(CASES, pages), {})
        writes = [json.loads(line) for line in (ROOT / "evals" / "write-cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(writes), 19)
        for case in writes:
            self.assertEqual([k for k in case.get("pages", ["(no pages field)"]) if k not in pages], [], case["id"])

    def test_every_fact_quotes_a_gold_page(self):
        """Each fact carries ``support``: the words of a gold page it rests on. A quote shows that the page holds those words,
        not that they mean the fact; that is a reader's check. Every gold page carries at least one fact."""
        pages = {p["key"]: p for p in FIXTURE["pages"]}
        for case in CASES:
            used = set()
            for fact in case["facts"]:
                with self.subTest(fact["id"]):
                    self.assertTrue(fact.get("support"), "no support")
                    for support in fact.get("support") or []:
                        self.assertIn(support["page"], case["gold"])
                        self.assertIn(support["page"], pages)
                        self.assertIn(support["quote"], page_text(pages.get(support["page"])))
                        used.add(support["page"])
            with self.subTest(case["id"]):
                self.assertEqual(set(case["gold"]), used)

    def test_the_figures_dates_and_names_of_a_fact_are_on_its_gold_pages(self):
        """A second check that needs no annotation: what a fact states in figures, dates and capitalised names is read in the
        text of the case's gold pages."""
        pages = {p["key"]: p for p in FIXTURE["pages"]}
        for case in CASES:
            text = " ".join(page_text(pages.get(key)) for key in case["gold"])
            for fact in case["facts"]:
                missing = [w for w in hard_words(fact["text"]) if not re.search(r"(?<!\w)%s(?!\w)" % re.escape(w), text)]
                with self.subTest(fact["id"]):
                    self.assertEqual(missing, [])

    def test_a_case_that_names_a_page_the_fixture_does_not_hold_is_not_run(self):
        pages = {p["key"]: p for p in FIXTURE["pages"]}
        case = dict(CASES[0], gold=["wiki-marlow-billing"], acceptable=["org-marlow"], stale_pages=[], other_pages=[])
        self.assertEqual(run.unknown_keys([case], pages), {})
        wrong = dict(case, gold=["no-such-page"], stale_pages=["mem-x"])
        self.assertEqual(run.unknown_keys([wrong], pages), {case["id"]: ["no-such-page", "mem-x"]})
        with tempfile.TemporaryDirectory() as folder:
            cases = Path(folder) / "cases.jsonl"
            cases.write_text(json.dumps(wrong) + "\n", encoding="utf-8")
            args = ["run.py", "--connection", "x", "--out", folder, "--binding-dir", folder, "--cases", str(cases),
                    "--fixture", str(ROOT / "evals" / "fixture.json"), *installed(Path(folder), "x")]
            with mock.patch.object(sys, "argv", args), mock.patch.object(run, "binding_problem", return_value=None), \
                    mock.patch.object(run, "run_one") as session, mock.patch("sys.stderr") as err, self.assertRaises(SystemExit):
                run.main()
            session.assert_not_called()
            self.assertIn("no-such-page", "".join(str(c.args[0]) for c in err.write.call_args_list))


def installed(folder: Path, connection: str) -> list:
    """The arguments that give ``main`` an MCP config and an alias table, written under ``folder``."""
    config = folder / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {connection: {}, "plugin_abrain_notion": {}}}), encoding="utf-8")
    table = folder / "seed" / "reflex" / connection / "Projects.json"
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_text("{}", encoding="utf-8")
    return ["--mcp-config", str(config), "--state-seed", str(folder / "seed")]


class Args:
    claude, model, judge_model, max_cost_per_run, connection, mcp_config, claude_args = "claude", "haiku", "haiku", 0.5, "any-name", "/x/mcp.json", None


class TestTheRunner(unittest.TestCase):
    """The two arms differ by the plugin only; the judge holds the
    source pages and no tool; a condition that starts wrongly is seen on its first run."""

    def test_the_two_arms_differ_by_the_plugin_only(self):
        without, with_plugin = run.command(CASES[0], "without", Args), run.command(CASES[0], "with", Args)
        self.assertEqual(plain(with_plugin), plain(without) + ["--plugin-dir", str(ROOT)])   # the same brief, model, tools and servers
        self.assertIn(CASES[0]["question"], without[2])
        self.assertEqual(without[without.index("--allowedTools") + 1],
                         "mcp__any-name__notion-search,mcp__any-name__notion-fetch,mcp__any-name__notion-query-data-sources,Skill")
        off = without[without.index("--disallowedTools") + 1].split(",")
        for tool in ("Bash", "Grep", "Glob", "WebFetch", "WebSearch", "Agent"):
            self.assertIn(tool, off)
        self.assertEqual(value(without, "--mcp-config"), "/x/mcp.json")
        self.assertEqual(sorted(p.name for p in (ROOT / "evals" / "briefs").iterdir()), ["bare.md", "judge.md", "question.md", "read-check.md"])
        with self.assertRaises(ValueError):
            run.command(CASES[0], "ai", Args)                          # the AI arm needs the search server

    def test_the_ai_arm_is_the_plugin_condition_without_the_plugin(self):
        """The bar compares the plugin with the Notion AI search arm on the same model and tree:
        both reach notion-ai-search through the plugin's search server, declared in the MCP
        config (--strict-mcp-config skips a plugin's own servers); ``without`` has neither."""
        class Search(Args):
            search_server = "plugin_abrain_notion"
        without, ai, with_plugin = (run.command(CASES[0], c, Search) for c in ("without", "ai", "with"))
        self.assertEqual(plain(with_plugin), plain(ai) + ["--plugin-dir", str(ROOT)])
        allowed = ai[ai.index("--allowedTools") + 1].split(",")
        for tool in ("notion-search", "notion-ai-search"):
            self.assertIn("mcp__plugin_abrain_notion__" + tool, allowed)
        self.assertNotIn("mcp__any-name__notion-memory-search", allowed)   # a person's real memory stays out of both arms
        self.assertIn("mcp__plugin_abrain_notion", without[without.index("--disallowedTools") + 1].split(","))
        self.assertNotIn("plugin_abrain_notion__", without[without.index("--allowedTools") + 1])
        self.assertIn("did not start", run.invalid_reason({"plugin_loaded": False, "servers": {}, "started": False}, "ai", "any-name"))
        # An arm whose search server did not connect is not the AI arm, and is not counted.
        up = {"any-name": "connected", "plugin_abrain_notion": "connected"}
        self.assertEqual(run.invalid_reason({"plugin_loaded": False, "servers": up, "started": True}, "ai", "any-name", "plugin_abrain_notion"), "")
        for servers in ({"any-name": "connected"}, {"any-name": "connected", "plugin_abrain_notion": "failed"}):
            for condition, loaded in (("ai", False), ("with", True)):
                self.assertIn("search server", run.invalid_reason({"plugin_loaded": loaded, "servers": servers, "started": True}, condition,
                                                                  "any-name", "plugin_abrain_notion"))
        self.assertEqual(run.invalid_reason({"plugin_loaded": False, "servers": {"any-name": "connected"}, "started": True}, "without",
                                            "any-name", "plugin_abrain_notion"), "")
        self.assertIn("loaded in the ai condition", run.invalid_reason({"plugin_loaded": True, "servers": {}, "started": True}, "ai", "any-name"))

    def test_the_judge_reads_the_source_pages_and_has_no_tool(self):
        """The judge holds the text of the case's gold and acceptable pages as a reader sees them (a key written as its page's
        title)."""
        pages = {p["key"]: p for p in FIXTURE["pages"]}
        case = dict(CASES[0], gold=["wiki-shop-how"], acceptable=["proj-shop", "tl-shop-v1"])
        cmd = run.judge_command(case, "answer: x", Args, pages)
        self.assertEqual(cmd[cmd.index("--disallowedTools") + 1], "*")
        for key in case["gold"] + case["acceptable"]:
            self.assertIn(seed.readable(pages[key]["content"], pages).splitlines()[0], cmd[2])   # as a reader sees it
        self.assertIn("## Sources\n- Marlow online shop: payment call", cmd[2])                # a Sources line, its key turned into a title
        self.assertNotIn("{sources}", cmd[2])
        self.assertNotIn("(history)", cmd[2])
        self.assertIn("(none given)", run.judge_command(dict(case, gold=[], acceptable=[]), "a", Args, pages)[2])
        self.assertIn("a private page's text", run.judge_command(dict(case, sources="a private page's text"), "a", Args, {})[2])

    def test_a_condition_that_starts_wrongly_is_seen_on_its_first_run(self):
        order = run.plan(CASES[:3], ["without", "with"], 3)
        self.assertEqual([c for _case, c, _i in order[:2]], ["without", "with"])
        self.assertEqual(len(order), 18)
        self.assertEqual(len({(c["id"], k, i) for c, k, i in order}), 18)
        loaded = {"plugin_loaded": True, "servers": {"any-name": "connected"}, "started": True}
        self.assertIn("did not start", run.invalid_reason({"plugin_loaded": False, "servers": {}, "started": False}, "without", "any-name"))
        self.assertFalse(metrics.trace([{"type": "system", "subtype": "init"}])["started"])                      # no result: it never ended
        self.assertFalse(metrics.trace([{"type": "system", "subtype": "init"}, {"type": "result", "is_error": True}])["started"])
        self.assertTrue(metrics.trace([{"type": "system", "subtype": "init"}, {"type": "result", "result": "x"}])["started"])
        self.assertEqual(run.invalid_reason(loaded, "with", "any-name"), "")
        self.assertIn("loaded in the without condition", run.invalid_reason(loaded, "without", "any-name"))
        self.assertIn("not loaded", run.invalid_reason({"plugin_loaded": False, "servers": {}, "started": True}, "with", "any-name"))
        self.assertIn("failed", run.invalid_reason({"plugin_loaded": False, "servers": {"any-name": "failed"}, "started": True}, "without", "any-name"))

    def test_the_binding_folder_holds_the_scratch_workspace_only(self):
        """The start-up text lists every workspace bound in the folder: another binding there
        would put a real workspace's ids in the sessions and in their saved transcripts."""
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn("found: none", run.binding_problem(folder, "any-name"))
            (Path(folder) / "any-name.json").write_text("{}")
            self.assertEqual(run.binding_problem(folder, "any-name"), "")
            (Path(folder) / "another.json").write_text("{}")
            self.assertIn("another.json", run.binding_problem(folder, "any-name"))
        self.assertTrue(run.binding_problem(None, "any-name"))


def value(cmd: list, flag: str) -> str:
    return cmd[cmd.index(flag) + 1]


def read_roots(cmd: list) -> list:
    """The folders a command's session may read in."""
    hook = json.loads(value(cmd, "--settings"))["hooks"]["PreToolUse"][0]["hooks"][0]
    return hook["args"][3:]


def plain(cmd: list) -> list:
    """A command without the folders it may read in, which hold the plugin and so differ with it."""
    at = cmd.index("--settings") + 1
    settings = json.loads(cmd[at])
    del settings["hooks"]["PreToolUse"][0]["hooks"][0]["args"][3:]
    return cmd[:at] + [json.dumps(settings)] + cmd[at + 1:]


class Installed(Args):
    """The arguments of a run that counts, as ``main`` completes them."""

    binding_dir, search_server, tree, state_seed, second_look, config_dir = "/bound", "plugin_abrain_notion", "/copy", None, False, None
    configs = {"without": "/w/0.json", "ai": "/w/1.json", "with": "/w/2.json"}


class TestThePluginAsInstalled(unittest.TestCase):
    """What a run needs so that it measures the plugin a person installs, and that alone."""

    def test_the_session_can_open_the_plugins_skills_and_files_and_no_answer(self):
        cmd = run.command(CASES[0], "with", Installed)
        self.assertEqual(value(cmd, "--tools"), "Skill,Read")
        allowed = value(cmd, "--allowedTools").split(",")
        self.assertIn("Skill", allowed)
        self.assertNotIn("Read", allowed)                                  # a bare name would allow every path
        self.assertNotIn("Read", value(cmd, "--disallowedTools").split(","))
        self.assertEqual(read_roots(cmd), ["/copy", "/bound"])
        for condition in ("without", "ai"):
            self.assertEqual(read_roots(run.command(CASES[0], condition, Installed)), [])
        with tempfile.TemporaryDirectory() as folder:
            tree = Path(folder) / "plugin"
            run.stage_plugin(ROOT, tree)
            for kept in ("skills/ingest/SKILL.md", "reference/lookup.md", "hooks/hooks.json", "servers/notion_search.py"):
                self.assertTrue((tree / kept).is_file(), kept)
            for left in ("evals", "lib/tests", ".git"):
                self.assertFalse((tree / left).exists(), left)
            transcript = Path(folder) / "config" / "projects" / "p" / "s1.jsonl"
            (tree / "way-out").symlink_to(ROOT / "evals")

            def may(path):
                return isolation.may_read({"tool_input": {"file_path": str(path)}, "cwd": folder, "transcript_path": str(transcript)}, [str(tree)])
            self.assertTrue(may(tree / "reference" / "lookup.md"))
            self.assertTrue(may(transcript.parent / "s1" / "tool-results" / "a.txt"))   # a large Notion result, saved by Claude Code
            for refused in (ROOT / "evals" / "fixture.json", ROOT / "evals" / "cases.jsonl", ROOT / "evals" / "run.py", transcript,
                            transcript.parent / "s0.jsonl", transcript.parent / "s0" / "tool-results" / "a.txt", tree / ".." / "answer.md",
                            tree / "way-out" / "fixture.json", "~/.claude/CLAUDE.md", "fixture.json", ""):
                self.assertFalse(may(refused), str(refused))

    def test_the_gate_as_claude_code_calls_it(self):
        hook = json.loads(value(run.command(CASES[0], "with", Installed), "--settings"))["hooks"]["PreToolUse"][0]
        self.assertEqual((hook["matcher"], hook["hooks"][0]["onFailure"]), ("Read", "block"))
        args = [hook["hooks"][0]["command"], *hook["hooks"][0]["args"]]

        def call(path):
            event = {"hook_event_name": "PreToolUse", "tool_input": {"file_path": path}}
            done = subprocess.run(args, input=json.dumps(event), capture_output=True, text=True, check=True)
            return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"]
        self.assertEqual((call("/copy/reference/lookup.md"), call("/copy/../etc/hosts")), ("allow", "deny"))
        self.assertEqual(subprocess.run(args, input="not json", capture_output=True, text=True).returncode, 2)

    def test_the_checks_at_the_end_of_a_turn_run_and_each_run_has_its_own_state(self):
        for condition in ("without", "ai", "with"):
            cmd = run.command(CASES[0], condition, Installed)
            self.assertNotIn("--no-session-persistence", cmd)
            self.assertIn("--include-hook-events", cmd)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "seed").mkdir()
            (Path(folder) / "seed" / "table").write_text("x", encoding="utf-8")

            class Seeded(Installed):
                state_seed = str(Path(folder) / "seed")
            states = [run.environment(Seeded, Path(folder) / name)["ABRAIN_STATE_DIR"]
                      for name in ("a", "b") if not (Path(folder) / name).mkdir()]
            self.assertEqual(len(set(states)), 2)
            self.assertEqual([Path(s, "table").read_text(encoding="utf-8") for s in states], ["x", "x"])
            Path(states[0], "left").write_text("x", encoding="utf-8")
            run.environment(Seeded, Path(folder) / "a")                       # a run played again starts from the seed
            self.assertFalse(Path(states[0], "left").exists())
        seen = dict(started_as("with"), hooks={"SessionStart": 1, "UserPromptSubmit": 1})
        self.assertIn("did not run", run.invalid_reason(seen, "with", "any-name", "plugin_abrain_notion", str(ROOT)))

    def test_a_run_that_could_not_count_is_not_started(self):
        for extra, said_of in ((["--claude-args=--no-session-persistence"], "--no-session-persistence"),
                               (["--claude-args=--settings={}"], "--settings"), (["--state-seed", "/nowhere"], "--state-seed"),
                               (["--search-server", "undeclared"], "undeclared")):
            code, ran, said, _summary = TestARun.main(TestARun(), TestARun.CASE, None, *extra)
            self.assertEqual(code, 2, extra)
            ran.assert_not_called()
            self.assertIn(said_of, said)

    def test_the_persons_own_set_up_reaches_no_session(self):
        judge = run.judge_command(CASES[0], "a", Installed)
        for cmd in [judge] + [run.command(CASES[0], c, Installed) for c in ("without", "ai", "with")]:
            self.assertEqual(value(cmd, "--setting-sources"), "")
            self.assertIn("--strict-mcp-config", cmd)
            settings = json.loads(value(cmd, "--settings"))
            self.assertEqual((settings["disableClaudeAiConnectors"], settings["autoMemoryEnabled"], settings["disableBundledSkills"]),
                             (True, False, True))
            self.assertIn("InstructionsLoaded", settings["hooks"])

        class Elsewhere(Installed):
            config_dir = "/a/config"
        leaked = {"CLAUDE_CONFIG_DIR": "/theirs", "ABRAIN_GUARD": "off", "CLAUDECODE": "1", "CLAUDE_CODE_OAUTH_TOKEN": "t"}
        with mock.patch.dict(run.os.environ, leaked):
            env = run.clean_environment(Elsewhere, Path("/log"))
            self.assertEqual(env["CLAUDE_CONFIG_DIR"], str(Path("/a/config").resolve()))
            self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "t")
            self.assertNotIn("ABRAIN_GUARD", env)
            self.assertNotIn("CLAUDECODE", env)

    def test_a_session_that_loaded_something_else_is_not_counted(self):
        def why(condition, **changed):
            return run.invalid_reason(dict(started_as(condition), **changed), condition, "any-name", "plugin_abrain_notion", str(ROOT))
        for condition in ("without", "ai", "with"):
            self.assertEqual(why(condition), "", condition)
            seen = started_as(condition)
            theirs = {"name": "theirs", "source": "theirs@market", "path": "/p"}
            for changed, said in (({"plugins": seen["plugins"] + [theirs]}, "theirs@market"),
                                  ({"servers": dict(seen["servers"], theirs="connected")}, "MCP server was loaded: theirs"),
                                  ({"tools": seen["tools"] + ["Bash"]}, "Bash"), ({"tools": ["Read"]}, "built-in tools"),
                                  ({"skills": seen["skills"] + ["my-notes"]}, "my-notes"), ({"agents": ["my-agent"]}, "my-agent"),
                                  ({"memory_paths": {"auto": "/m"}}, "auto memory"), ({"output_style": "Mine"}, "Mine"),
                                  ({"plugin_errors": ["x"]}, "did not load"),
                                  ({"hooks": dict(seen["hooks"], SessionStart=2)}, "SessionStart hook")):
                self.assertIn(said, why(condition, **changed), (condition, changed))
        self.assertIn("any-name is absent", why("without", servers={}))
        installed_copy = {"name": "abrain", "source": "abrain@market", "path": str(ROOT)}
        self.assertIn("abrain@market", why("with", plugins=[installed_copy]))
        event = {"type": "system", "subtype": "init", "tools": ["Read"], "skills": ["s"], "agents": ["a"], "plugins": [{"name": "p"}],
                 "memory_paths": {"auto": "/m"}, "output_style": "o", "plugin_errors": ["e"]}
        seen = metrics.trace([event, {"type": "system", "subtype": "hook_started", "hook_event": "SessionStart", "hook_name": "SessionStart:startup"},
                              {"type": "system", "subtype": "hook_started", "hook_event": "SessionStart", "hook_name": "SessionStart:compact"}])
        self.assertEqual({k: seen[k] for k in event if k not in ("type", "subtype")}, {k: v for k, v in event.items() if k not in ("type", "subtype")})
        self.assertEqual(seen["hooks"], {"SessionStart": 1})

    def test_an_instruction_file_loaded_is_written_down_and_the_run_is_not_counted(self):
        settings = json.loads(value(run.command(CASES[0], "with", Installed), "--settings"))
        hook = settings["hooks"]["InstructionsLoaded"][0]["hooks"][0]
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "instructions.jsonl"
            self.assertEqual(run.instructions_loaded(log), "")
            event = {"hook_event_name": "InstructionsLoaded", "file_path": "/theirs/CLAUDE.md"}
            subprocess.run([hook["command"], *hook["args"]], input=json.dumps(event), text=True, check=True,
                           env=dict(run.os.environ, EVAL_LOADED_LOG=str(log)))
            self.assertIn("/theirs/CLAUDE.md", run.instructions_loaded(log))

    def test_ai_and_with_differ_by_the_plugin_alone_the_labels_of_the_search_included(self):
        declared = {"any-name": {"type": "http", "url": "u"}, "another": {},
                    "plugin_abrain_notion": {"command": "python3", "env": {"ABRAIN_EVIDENCE_CONTRACT": "${ABRAIN_EVIDENCE_CONTRACT:-on}"}}}
        without, ai, with_plugin = (run.mcp_config(declared, c, Installed)["mcpServers"] for c in ("without", "ai", "with"))
        self.assertEqual(without, {"any-name": declared["any-name"]})
        self.assertEqual(sorted(ai), ["any-name", "plugin_abrain_notion"])
        labels = [c["plugin_abrain_notion"]["env"].pop("ABRAIN_EVIDENCE_CONTRACT") for c in (ai, with_plugin)]
        self.assertEqual(labels, ["off", "on"])
        self.assertEqual(ai, with_plugin)
        ai_cmd, with_cmd = (plain(run.command(CASES[0], c, Installed)) for c in ("ai", "with"))
        ai_cmd[ai_cmd.index("--mcp-config") + 1] = "/w/2.json"
        self.assertEqual(with_cmd, ai_cmd + ["--plugin-dir", "/copy"])
        readme = (ROOT / "evals" / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("--with-mcp-config", readme)

    def test_the_brief_given_by_default_is_the_question_alone(self):
        self.assertEqual(value(run.command(CASES[0], "with", Installed), "-p"), CASES[0]["question"])

        class Long(Installed):
            brief = str(ROOT / "evals" / "briefs" / "question.md")
        self.assertIn("## How to work", value(run.command(CASES[0], "with", Long), "-p"))

    def test_the_plugins_own_files_are_not_what_was_read_of_the_workspace(self):
        def use(ident, path):
            return {"type": "tool_use", "id": ident, "name": "Read", "input": {"file_path": path}}
        events = [{"type": "assistant", "message": {"content": [use("1", "/copy/reference/lookup.md"), use("2", "/c/s/tool-results/a.txt")]}},
                  {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "1", "content": "the plugin's words"},
                                                           {"type": "tool_result", "tool_use_id": "2", "content": "a large page"}]}}]
        self.assertEqual(metrics.trace(events)["read"], "a large page")


def started_as(condition: str) -> dict:
    """What the trace of a session holds when its condition loaded what it should, and nothing else."""
    builtin = {"name": "one-of-claude-codes", "source": "one-of-claude-codes@builtin", "path": "builtin"}
    plugin = {"name": "abrain", "source": "abrain@inline", "path": str(ROOT)}
    ours = condition == "with"
    servers = dict({"any-name": "connected"}, **({} if condition == "without" else {"plugin_abrain_notion": "connected"}))
    return {"started": True, "plugin_loaded": ours, "servers": servers, "plugins": [builtin] + ([plugin] if ours else []),
            "tools": ["Read", "Skill", "mcp__any-name__notion-fetch"], "skills": ["doctor"] + (["abrain:ingest"] if ours else []),
            "agents": ["Explore"], "hooks": {"SessionStart": 1, "UserPromptSubmit": 1, "Stop": 2} if ours else {}}


def self_kind(by_key, key):
    return (by_key.get(key) or {}).get("kind")


class TestSeedingTheFixture(unittest.TestCase):
    """The fixture is seeded call by call (next, record, --member2, outside_the_plugin);
    each call ``next`` plans for a session with the plugin is one the guard lets through in a workspace of the company pack whose
    wikis /abrain:connect recorded, and each call it marks outside the plugin is one the guard refuses."""

    def setUp(self):
        self.binding = fx.company_binding(catch_all={"database": "Projects", "page_id": fx.COMPANY_PROJECT_ROW},
                                          parent_page_id=fx.new_id("9f9f").replace("-", ""), member2_user_id=fx.EMPLOYEE,
                                          wikis={"Delivery & Clients": {"page_id": fx.new_id("dd01"), "data_source_id": fx.new_id("de01")},
                                                 "Brain manual": {"page_id": fx.new_id("dd02"), "data_source_id": fx.new_id("de02")},
                                                 "Main wiki": fx.company_binding()["pages"]["wiki"]})
        self.by_key = {p["key"]: p for p in FIXTURE["pages"]}
        once = mock.patch.object(packyaml, "load_file", hookrun.parsed_once(packyaml.load_file))  # each of some 200 steps reads both packs
        once.start()
        self.addCleanup(once.stop)

    def walk(self, binding=None, native=False, member2=None):
        """Every step ``next`` prints, judged by the guard as it is made, in the context the guard hook would give it."""
        binding = binding or self.binding
        ids, second, known, steps = {}, {}, {}, []
        for count in range(400):
            step = seed.next_step(FIXTURE, binding, ids, native=native, member2=member2, second=second)
            if step.get("done"):
                return steps, step, ids, second
            context = {"pages": known, "markers": [checks.WRITE_MARKER]}
            parent = step["arguments"].get("parent")
            if isinstance(parent, dict) and parent.get("page_id"):
                entry = known.get(checks.normalize_id(parent["page_id"]))
                if entry is not None:
                    context["parent_page"] = entry
                context["parent_seen"] = entry is not None
            verdict = checks.check_tool_call("mcp__%s__%s" % (fx.COMPANY, step["tool"]), step["arguments"], {fx.COMPANY: binding}, fx.PACKS, context)
            steps.append((step, verdict))
            made = checks.normalize_id(step.get("record") or fx.new_id("%04x" % (0x9000 + count)))
            if step["key"].endswith((seed.LINKS, seed.DB, seed.PROPS)):
                second[step["key"]] = made
                continue
            ids[step["key"]] = made
            page = self.by_key[step["key"]]
            if page["kind"] == "wiki":
                known[made] = {"pack_row": False, "wiki": True, "properties": {"title": page["title"]}}
                if checks.marked_wikis(binding, seed.resolved_of(binding)):  # as the session keeps a page it made there
                    given = {n: v for n, v in step["arguments"]["pages"][0]["properties"].items() if n == "Status"}
                    known[made].update(created=True, fields=given, wiki_source=checks.normalize_id(binding["wikis"][seed.WIKI[page["wiki"]]]["data_source_id"]))
            elif page["kind"] in seed.DATABASE:
                known[made] = {"database": seed.DATABASE[page["kind"]], "properties": {}, "complete": False}
        self.fail("next never said done")

    def test_a_workspace_not_rebuilt_yet_keeps_the_line(self):
        steps = [s for s in self.walk(dict(self.binding, pack_version=fx.BEFORE_THE_MARK["company"]))[0] if self_kind(self.by_key, s[0]["key"]) == "wiki"]
        self.assertTrue(steps)
        for step, verdict in steps:
            self.assertEqual(verdict.outcome, checks.ALLOW, verdict.reason)
            self.assertIn("Written by: Agent", step["arguments"]["pages"][0]["content"])
            self.assertNotIn("Written by", step["arguments"]["pages"][0]["properties"])

    def test_a_workspace_whose_wikis_say_who_wrote_in_a_property(self):
        """No line in the text; the property in the create by the data source, or in the step that follows it."""
        steps = [s for s in self.walk(dict(self.binding, pack_version=fx.PACKS["company"]["version"]))[0] if self.by_key.get(s[0]["key"].split("#")[0], {}).get("kind") == "wiki"]
        self.assertTrue(steps)
        for step, verdict in steps:
            with self.subTest(step["key"]):
                self.assertEqual(verdict.outcome, checks.ALLOW, verdict.reason)
                sent = step["arguments"]
                self.assertNotIn("Written by: Agent", json.dumps(sent))
                if step["tool"] == "notion-update-page" and step["key"].endswith(seed.PROPS):
                    self.assertEqual(sent["properties"]["Written by"], "Agent")
                elif step["tool"] == "notion-create-pages":
                    self.assertEqual(sent["pages"][0]["properties"].get("Written by"), "Agent" if "data_source_id" in sent["parent"] else None)

    def test_the_guard_lets_every_plugin_step_through_and_refuses_every_other(self):
        steps, done, ids, second = self.walk()
        outside = []
        for step, verdict in steps:
            with self.subTest(step["key"]):
                if step.get("outside_the_plugin"):
                    outside.append(step["key"])
                    self.assertEqual(verdict.outcome, checks.DENY, step["key"])
                else:
                    self.assertEqual(verdict.outcome, checks.ALLOW, "%s: %s" % (step["key"], verdict.reason))
        self.assertEqual(sorted(outside), sorted(["dec-shop-mayround", "dec-marlow-invoices", "dec-marina-travel",  # no Why
                                                  "doc-booking-report-nov",  # already sent
                                                  "dec-shop-nopay",  # Accepted, found in a meeting, with nobody named
                                                  "tl-marina-travel", "tl-dayrate-old-640", "tl-shop-order-release", "agent-eval", "agent-sales"]))
        self.assertEqual(done["pages"], len(self.by_key) - 2)                     # every page but the two native memory notes
        self.assertEqual(sorted(k for k in second if not k.endswith(seed.PROPS)),
                         ["Products#database", "Tools#database", "meet-booking-0922#links", "wiki-booking-root#links"])
        self.assertEqual(sorted(k[:-len(seed.PROPS)] for k in second if k.endswith(seed.PROPS)), sorted(k for k, p in self.by_key.items() if p["kind"] == "wiki"))
        self.assertEqual([a["key"] for a in done["archive"]], ["wiki-pricing-old"])
        self.assertEqual(sorted(a["key"] for a in done["to_activate"]),
                         sorted(k for k, p in self.by_key.items() if p["kind"] == "wiki" and p["properties"].get("Status") == "Active"))
        self.assertEqual([a["key"] for a in done["verification_expired"]], ["wiki-booking-how"])
        self.assertEqual(done["s15"]["window"], [2040, 2046])
        self.assertIn("native_memory_not_seeded", done)

    def test_the_order(self):
        """The order: the hubs, Meetings and Sources, Timeline, Decisions, Facts (a superseded fact first), Documents,
        the registry, Tasks, the wikis (a root first); the booking site's wiki page and what it cites first of all; the relations that point forward last."""
        steps, _done, _ids, _second = self.walk()
        every = [s["key"] for s, _v in steps]
        for at, key in enumerate(every):  # a wiki page's title and values right after it, before anything else is made
            if self_kind(self.by_key, key) == "wiki":
                self.assertEqual(every[at + 1], key + seed.PROPS)
        keys = [k for k in every if not k.endswith(seed.PROPS)]
        self.assertEqual(keys[:6], list(seed.S06_FIRST))
        self.assertLess(keys.index("wiki-booking-how"), keys.index("proj-booking"))   # the wiki page older than the compiled truth
        self.assertLess(keys.index("wiki-booking-how"), keys.index("tl-booking-cancel"))
        self.assertLess(keys.index("wiki-booking-how"), keys.index("fact-booking-cancel-12"))
        kinds = [self.by_key[k]["kind"] for k in keys[6:] if k in self.by_key]
        stages = [seed.STAGES.index(k) for k in kinds]
        self.assertEqual(stages, sorted(stages))
        for key, page in self.by_key.items():
            for old in page["properties"].get("Supersedes") or []:
                self.assertLess(keys.index(old), keys.index(key))
            if page["kind"] == "wiki" and page.get("parent"):
                self.assertLess(keys.index(page["parent"]), keys.index(key))
        firsts = [i for i, k in enumerate(keys) if k.endswith((seed.LINKS, seed.DB))]  # the forward relations and the emptied databases last
        self.assertEqual(firsts, list(range(len(keys) - len(firsts), len(keys))))

    def test_the_calls(self):
        steps, _done, ids, _second = self.walk()
        by = {s["key"]: s for s, _v in steps}
        mark = {"Written by": "Agent"}

        def props(key):
            return by[key]["arguments"]["pages"][0]["properties"]

        def values(key):
            return by[key + seed.PROPS]["arguments"]["properties"]
        root = by["wiki-marlow-root"]["arguments"]
        self.assertEqual(root["parent"], {"type": "data_source_id", "data_source_id": self.binding["wikis"]["Delivery & Clients"]["data_source_id"]})
        mark.update(Status="To validate", Author=["user://" + fx.OWNER])
        self.assertEqual(props("wiki-marlow-root"), dict(mark, title="Marlow Bakery"))          # created, then given its values
        self.assertEqual(values("wiki-marlow-root"), dict(mark, title="Marlow Bakery", Organization=[seed.address(ids["org-marlow"])]))
        self.assertEqual(by["wiki-marlow-root" + seed.PROPS]["arguments"]["command"], "update_properties")
        nested = by["wiki-marlow-billing"]["arguments"]
        self.assertEqual(nested["parent"], {"type": "page_id", "page_id": ids["wiki-marlow-root"]})
        self.assertIn("fetch the parent page", by["wiki-marlow-billing"]["before"])
        self.assertIn("[%s](%s)" % (self.by_key["src-marlow-contract"]["title"], seed.address(ids["src-marlow-contract"])), nested["pages"][0]["content"])
        self.assertEqual(values("wiki-marlow-billing")["Confidence"], "Confirmed")
        self.assertNotIn("Project", values("wiki-booking-root"))                         # a relation to a page made later: its own step, last
        self.assertEqual(by["wiki-booking-root" + seed.LINKS]["arguments"]["properties"], {"Project": [seed.address(ids["proj-booking"])]})
        self.assertEqual(by["wiki-proposal"]["arguments"]["parent"]["data_source_id"], self.binding["pages"]["wiki"]["data_source_id"])
        imported = props("dec-marina-travel")
        self.assertNotIn("Status", imported)                               # an imported decision: no Status until it is reviewed
        self.assertEqual((imported["Imported status"], imported["Scope"], imported["Written by"]), ("Active", "This question", "Import"))
        self.assertEqual(imported["Owner"], ["user://" + fx.OWNER])        # with its prefix and its dashes: a bare id is refused by Notion
        self.assertEqual(props("fact-marlow-price-5400")["Supersedes"], [seed.address(ids["fact-marlow-price-4800"])])
        self.assertEqual(props("fact-marlow-price-5400")["date:Valid from:start"], "2026-03-12")
        timeline = props("tl-booking-cancel")
        self.assertEqual((timeline["Compiled?"], timeline["Evidence meeting"]), ("__YES__", [seed.address(ids["meet-booking-1122"])]))
        self.assertEqual(timeline["Access"], ["space_permission_group-" + fx.COMPANY_GROUP])
        self.assertEqual(props("doc-booking-report-nov")["Access"], ["user://" + fx.OWNER, "user://" + fx.EMPLOYEE])
        self.assertEqual(props("dec-shop-early-close")["date:Valid until:start"], "2026-12-19")
        self.assertEqual(props("dec-booking-saturday")["Evidence sources"], [seed.address(ids["src-tide-saturday"])])
        self.assertEqual(props("concept-dayrate")["Term"], "Day-rate work")
        later = by["meet-booking-0922#links"]
        self.assertEqual(later["arguments"]["properties"], {"Projects": [seed.address(ids["proj-booking"])]})
        self.assertEqual(later["record"], ids["meet-booking-0922"])
        self.assertNotIn("Projects", props("meet-booking-0922"))
        self.assertEqual(props("meet-booking-0922")["People"], [seed.address(ids["person-nadia"])])
        self.assertEqual(by["Products#database"]["tool"], "notion-create-database")
        self.assertIn("check", by["proj-office-move"])
        with self.assertRaises(ValueError):                                # a wiki the binding does not record cannot be seeded
            seed.call_for(self.by_key["wiki-tide-root"], fx.company_binding(), {}, self.by_key)

    def test_the_second_member_and_native_memory_only_when_given(self):
        binding = dict(self.binding)
        binding.pop("member2_user_id")
        steps, done, _ids, _second = self.walk(binding=binding)
        self.assertNotIn("doc-booking-report-nov", [s["key"] for s, _v in steps])
        self.assertEqual([n["key"] for n in done["not_seeded"]], ["doc-booking-report-nov"])
        self.assertIn("--member2", done["not_seeded"][0]["why"])
        self.assertEqual([n["key"] for n in done["native_memory_not_seeded"]], ["native-availability", "native-tide-cancel"])
        first = seed.next_step(FIXTURE, binding, {}, native=True, member2=fx.EMPLOYEE)
        self.assertEqual((first["key"], first["arguments"]["parent"]), ("native-availability", "memory"))
        steps, done, _ids, _second = self.walk(binding=binding, member2=fx.EMPLOYEE)
        self.assertIn("doc-booking-report-nov", [s["key"] for s, _v in steps])
        self.assertNotIn("not_seeded", done)

    def test_the_command_line_keeps_the_map_to_fixture_pages(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "binding.json").write_text(json.dumps(self.binding), encoding="utf-8")
            script = [sys.executable, "-I", "-B", str(ROOT / "evals" / "seed.py")]
            out = subprocess.run(script + ["next", "--binding", str(folder / "binding.json"), "--map", str(folder / "map.json")],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(json.loads(out.stdout)["key"], "org-tidewater")
            for key in ("org-tidewater", "meet-booking-0922#links", "Products#database"):
                done = subprocess.run(script + ["record", "--map", str(folder / "map.json"), key, "a" * 32], capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads((folder / "map.json").read_text()), {"org-tidewater": "a" * 32})
            self.assertEqual(sorted(json.loads((folder / "map.second-steps.json").read_text())), ["Products#database", "meet-booking-0922#links"])
            (folder / "office.md").write_text(self.by_key["proj-office-move"]["content"], encoding="utf-8")
            live = subprocess.run(script + ["s15", "--markdown", str(folder / "office.md")], capture_output=True, text=True, timeout=60)
            self.assertEqual(live.returncode, 0, live.stderr)
            self.assertTrue(json.loads(live.stdout)["live_in_window"])


class TestASeedOfAnOlderWorkspace(unittest.TestCase):
    def test_a_binding_written_before_the_import_module_keeps_its_import_columns(self):
        """A workspace built before pack 3.2.0 has the columns of an old import, and its binding names no module for them."""
        def imported(version):
            return "import" in seed.resolved_of({"pack": "company", "pack_version": version, "modules": ["content", "crm", "wiki"]})["modules_on"]
        self.assertTrue(imported("3.1.0"))
        self.assertFalse(imported("3.2.0"))


class TestTheAliasTableAndTheRunnersSignature(unittest.TestCase):
    """The alias table the reflex reads is buildable under a harness's own ABRAIN_STATE_DIR, from the fixture and the map; and
    ``run.command`` keeps the signature a harness imports."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / "state-seed"
        self.binding = fx.company_binding(catch_all={"database": "Projects", "page_id": fx.COMPANY_PROJECT_ROW})
        self.fixture = json.loads(json.dumps(FIXTURE))
        self.pages = {p["key"]: p for p in self.fixture["pages"]}
        self.pages["org-tidewater-marina"]["properties"]["Sensitive"] = "Client confidence"
        self.ids = {k: "%032x" % (0xabc000 + i) for i, k in enumerate(self.pages)}

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_alias_table_is_written_where_the_reflex_reads_it(self):
        import reflex
        missing = dict(self.ids)
        missing.pop("person-maren")
        found = seed.alias_tables(self.fixture, self.binding, missing, self.state)
        self.assertEqual(found["not_seeded"], ["person-maren"])
        files = sorted(p.relative_to(self.state).as_posix() for p in self.state.rglob("*.json"))
        self.assertEqual(files, ["reflex/%s/%s.json" % (fx.COMPANY, n) for n in ("Concepts", "Organizations", "People", "Projects")])
        tables = {t["database"]: t for t in found["tables"]}
        self.assertEqual(tables["Organizations"]["left_out"], 1)                    # a Sensitive row, as connect leaves it out
        names = {e["name"] for e in reflex.load(self.state)}
        self.assertIn("Day-rate work", names)                                     # the offer, a Concepts row: its Term
        self.assertNotIn(self.pages["org-tidewater-marina"]["title"], names)
        session = self.state / "sessions" / "s1"
        line = reflex.pointers("Did MB sign the amendment?", self.state, session, {})
        self.assertEqual(line, "Marlow Bakery is an entity page in Organizations: %s (aliases: Marlow's, MB)." % reflex.url(self.ids["org-marlow"]))
        self.assertEqual(len(reflex.canary_file(session).read_text(encoding="utf-8").splitlines()), 1)   # the canary a harness counts
        self.assertEqual(reflex.canary_count(self.state), 1)

    def test_added_set_properties_reach_the_seeding_and_the_table(self):
        import reflex
        merged = seed.with_additions(self.fixture, {"set_properties": {"org-tidewater": {"Aliases": "TC"}}})
        pages = {p["key"]: p for p in merged["pages"]}
        self.assertEqual(pages["org-tidewater"]["properties"]["Aliases"], "TC")
        self.assertEqual(seed.call_for(pages["org-tidewater"], self.binding, self.ids, pages)["arguments"]["pages"][0]["properties"]["Aliases"], "TC")
        seed.alias_tables(merged, self.binding, self.ids, self.state)
        self.assertIn("Tidewater Clinic", reflex.pointers("What did TC sign?", self.state, self.state / "sessions" / "s2", {}))
        with self.assertRaises(ValueError):
            seed.with_additions(self.fixture, {"set_properties": {"no-such-page": {"Aliases": "x"}}})

    def test_command_keeps_its_signature(self):
        import inspect
        self.assertEqual(list(inspect.signature(run.command).parameters), ["case", "condition", "args"])
        self.assertIn("Bash", run.BUILT_IN)
        self.assertIsInstance(run.BUILT_IN, tuple)


if __name__ == "__main__":
    unittest.main()
