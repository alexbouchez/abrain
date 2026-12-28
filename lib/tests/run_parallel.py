#!/usr/bin/env python3
"""Run the unit tests in parallel processes, standard library only.

    python3 lib/tests/run_parallel.py [-j JOBS]

Each test module is one process; the modules that hold many slow tests (SPLIT) are cut by class, or test by
test, so no process has to carry the whole of one. A unit is run as ``python3 -m unittest <name>`` from
this folder, exactly as the plain ``python3 -m unittest discover -s lib/tests`` would run it.
The runner fails (exit 1) if any unit fails, or if a unit's output has no "Ran N tests" line, and
prints the totals so they can be compared with the plain command (tests run, expected failures).
"""

import argparse
import concurrent.futures
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPLIT = {"test_build_replay": "test", "test_upgrade": "test", "test_hooks": "class", "test_commands": "class", "test_evals": "class",
         "test_codex": "class"}


def discover():
    """The units, the longest first, so that the last process to start is a short one: a whole build replayed in each test of
    test_build_replay, then the modules cut by class, then the other modules, the largest file first."""
    units, whole = [], []
    sys.path.insert(0, str(HERE))
    for path in sorted(HERE.glob("test_*.py")):
        module = path.stem
        if module not in SPLIT:
            whole.append((-path.stat().st_size, module))
            continue
        loaded = __import__(module)
        for name in sorted(vars(loaded)):
            cls = getattr(loaded, name)
            if isinstance(cls, type) and issubclass(cls, unittest.TestCase) and cls.__module__ == module:
                tests = unittest.defaultTestLoader.getTestCaseNames(cls)
                if tests and SPLIT[module] == "class":
                    units.append((1, -len(tests), "%s.%s" % (module, name)))
                units += [(0, 0, "%s.%s.%s" % (module, name, test)) for test in tests if SPLIT[module] == "test"]
    return [unit[-1] for unit in sorted(units)] + [module for _size, module in sorted(whole)]


def run(unit):
    started = time.time()
    proc = subprocess.run([sys.executable, "-m", "unittest", unit], cwd=str(HERE), capture_output=True, text=True)
    return unit, proc.returncode, proc.stdout + proc.stderr, time.time() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 4)
    jobs = parser.parse_args().jobs
    started = time.time()
    units = discover()
    ran = expected = 0
    failed = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for unit, code, output, seconds in pool.map(run, units):
            found = re.search(r"^Ran (\d+) tests? in", output, re.MULTILINE)
            if not found:
                code, output = code or 1, output + "\nno 'Ran N tests' line: the unit did not run its tests\n"
            ran += int(found.group(1)) if found else 0
            expected += sum(int(n) for n in re.findall(r"expected failures=(\d+)", output))
            print("%-5s %6.1f s  %s" % ("ok" if code == 0 else "FAIL", seconds, unit))
            if code != 0:
                failed.append(unit)
                print(output)
    print("\nRan %d tests in %d processes, %.1f s; expected failures=%d; %s"
          % (ran, len(units), time.time() - started, expected, "FAILED: " + ", ".join(failed) if failed else "OK"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
