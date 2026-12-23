"""One session's refresh, as a real process, for test_search_refresh_race.py (not a test module).

    python3 -I -B refresh_worker.py <plugin root> <store file> <token endpoint> <start epoch> [fail-puts]

Opens the file-backed stand-in for the Keychain item, waits for the start time so that every worker
leaves at the same moment, refreshes once through ``Upstream`` and prints one JSON line: the outcome,
never a token."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

root, store_file, endpoint, start = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
fail_puts = int(sys.argv[5]) if len(sys.argv) > 5 else 0
sys.path.insert(0, str(Path(root) / "servers"))
import notion_search as ns  # noqa: E402


class FileStore:
    """The Keychain item as a file: the same get/put/delete, a put that can be made to fail as
    ``security`` failed (exit 45)."""

    def __init__(self, path, fail_puts=0):
        self.path, self.fail_puts = path, fail_puts

    def get(self, account):
        try:
            return json.loads(Path(self.path).read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def put(self, account, value):
        if self.fail_puts > 0:
            self.fail_puts -= 1
            raise ns.NoStore("the Keychain refused the token (security exited 45)")
        fd, tmp = tempfile.mkstemp(dir=str(Path(self.path).parent))
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(value))
        os.replace(tmp, self.path)

    def delete(self, account):
        return False


while time.time() < start:
    time.sleep(0.001)
up = ns.Upstream(FileStore(store_file, fail_puts), "ws")
try:
    up._refresh()
    out = {"ok": True, "warning": bool(getattr(up, "warning", None))}
except Exception as error:  # noqa: BLE001
    out = {"ok": False, "error": "%s: %s" % (type(error).__name__, error)}
print(json.dumps(out))
