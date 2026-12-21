"""How long Triple took, from the end of the user's speech: one line per request on the console.

Steps: 글자 (the words are transcribed), 네 (the quick acknowledgement), 첫마디 (Claude's first spoken
sentence), 작업 시작 (the worker got its task), 첫 동작 (the first action on screen).
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable

STEPS = [("words", "글자"), ("ack", "네"), ("voice", "첫마디"), ("work", "작업 시작"), ("act", "첫 동작")]


def _stderr(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


class Latency:
    def __init__(self, clock: Callable[[], float] = time.monotonic, out: Callable[[str], None] = _stderr) -> None:
        self._clock, self._out = clock, out
        self._lock = threading.Lock()
        self._t0: float | None = None
        self._marks: dict[str, float] = {}

    def start(self) -> None:
        """The user's speech just ended (a request that never finished is printed now)."""
        with self._lock:
            line = self._take()
            self._t0, self._marks = self._clock(), {}
        if line:
            self._out(line)

    def mark(self, name: str) -> None:
        """A step happened; the first of each counts. "act" or "settled" (no work) ends the request."""
        with self._lock:
            if self._t0 is None:
                return
            if name in dict(STEPS) and name not in self._marks:
                self._marks[name] = self._clock() - self._t0
            line = self._take() if name in ("act", "settled") else ""
        if line:
            self._out(line)

    def _take(self) -> str:
        if self._t0 is None or not self._marks:
            self._t0 = None
            return ""
        parts = [f"{label} {self._marks[key]:.2f}s" for key, label in STEPS if key in self._marks]
        self._t0, self._marks = None, {}
        return "[지연] 말 끝부터 · " + " · ".join(parts)
