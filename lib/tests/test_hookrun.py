"""hookrun.py gives what a new interpreter gives: the tests of the hooks rest on it."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hookrun

SCRIPTS = {
    "answers": "import json, sys\nd = json.loads(sys.stdin.read())\nprint(json.dumps(d, ensure_ascii=False))",
    "sends back": "import sys\nsys.stderr.write('not this way\\n')\nsys.exit(2)",
    "ends with a message": "import sys\nsys.exit('no binding')",
    "ends on nothing": "import sys\nprint('done')\nsys.exit()",
    "reads its place": "import os, sys\nprint(os.getcwd(), os.environ.get('GIVEN'), os.environ.get('HOME'), sys.argv, __name__)",
    "imports nothing of abrain": "import sys\nprint([m for m in ('checks', 'session', 'verify', 'runs', 'starttext', 'workspace') if m in sys.modules])",
}


class TestAForkedHook(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.script = Path(tmp.name) / "script.py"

    def both(self, text, stdin="{}"):
        self.script.write_text(text, encoding="utf-8")
        env = {"GIVEN": "yes", "PATH": os.environ.get("PATH", "")}
        real = subprocess.run([sys.executable, "-I", "-B", str(self.script)], input=stdin, capture_output=True, text=True, env=env, timeout=60)
        with mock.patch.dict(os.environ, {"ABRAIN_TEST_REAL_HOOKS": "0"}):
            return hookrun.run(self.script, stdin, env), real

    def test_it_answers_as_a_new_interpreter(self):
        for name, text in SCRIPTS.items():
            with self.subTest(name):
                forked, real = self.both(text, '{"name": "Café Mûre"}')
                self.assertEqual((forked.returncode, forked.stdout, forked.stderr), (real.returncode, real.stdout, real.stderr))

    def test_an_error_gives_its_traceback_and_nothing_stays_for_the_next(self):
        forked, real = self.both("import json\njson.kept = 1\nraise ValueError('broken')")
        self.assertEqual((forked.returncode, real.returncode), (1, 1))
        self.assertTrue(forked.stderr.rstrip().endswith("ValueError: broken"), forked.stderr)
        self.assertEqual(self.both("import json\nprint(hasattr(json, 'kept'))")[0].stdout.strip(), "False")

    def test_one_that_never_ends_is_stopped(self):
        self.script.write_text("import time\ntime.sleep(60)", encoding="utf-8")
        with mock.patch.dict(os.environ, {"ABRAIN_TEST_REAL_HOOKS": "0"}), self.assertRaises(subprocess.TimeoutExpired):
            hookrun.run(self.script, "", {}, timeout=0.5)


if __name__ == "__main__":
    unittest.main()
