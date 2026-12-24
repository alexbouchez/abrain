"""abrain: reading a session's transcript from its end. Standard library only, and nothing of the plugin: a hook that needs one line
of a long session loads this and no more. The lines are Claude Code's own (``transcript_path``,
https://code.claude.com/docs/en/hooks#common-input-fields)."""

from __future__ import annotations

import json
import os
from typing import Any, Optional


def lines_from_the_end(path: Any, end: Optional[int] = None, block: int = 1 << 20):
    """The file's lines, the last one first, read a block at a time: a long session's log is hundreds of megabytes, and the turn
    is at its end. ``end`` is where to start from, the file's size by default."""
    with open(os.path.expanduser(str(path or "")), "rb") as handle:
        at, rest = handle.seek(0, os.SEEK_END) if end is None else end, b""
        while at > 0:
            size = min(block, at)
            at -= size
            handle.seek(at)
            parts = (handle.read(size) + rest).split(b"\n")
            rest = parts[0]
            for line in reversed(parts[1:]):
                yield line.decode("utf-8", "replace")
        yield rest.decode("utf-8", "replace")


def entries_from_the_end(path: Any, end: Optional[int], *words: str):
    """The entries whose line holds one of ``words``, the last one first."""
    for line in lines_from_the_end(path, end):
        if not any(word in line for word in words):
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            yield entry
