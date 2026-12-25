"""How long Triple took, from the end of the user's speech: one line per request on the console.

Steps: 글자 (the words are transcribed), 네 (the quick acknowledgement), 첫마디 (Claude's first spoken
sentence), 작업 시작 (the worker got its task), 첫 동작 (the first action on screen). Before the end of the speech,
counted from its start: 먼저 동작 (the first thing done early), 말중 클릭 (a button pressed), 준비 시작 (the names on the screen are read).
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable

EARLY = [("early", "먼저 동작"), ("click", "말중 클릭"), ("ready", "준비 시작")]  # from the start of the speech
STEPS = [("words", "글자"), ("ack", "네"), ("voice", "첫마디"), ("work", "작업 시작"), ("act", "첫 동작")]


def _stderr(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


class Latency:
    _before: list[str] = []

    def __init__(self, clock: Callable[[], float] = time.monotonic, out: Callable[[str], None] = _stderr) -> None:
        self._clock, self._out = clock, out
        self._lock = threading.Lock()
        self._t0: float | None = None
        self._marks: dict[str, float] = {}
        self._early: dict[str, float] = {}

    def early(self, name: str, after: float) -> None:
        """Something happened `after` seconds from the start of the speech that is still going on."""
        with self._lock:
            self._early.setdefault(name, after)

    def start(self) -> None:
        """The user's speech just ended (a request that never finished is printed now)."""
        with self._lock:
            line = self._take()
            self._before = [f"{label} {self._early[key]:.2f}s" for key, label in EARLY if key in self._early]
            self._early = {}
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
        parts = self._before + [f"{label} {self._marks[key]:.2f}s" for key, label in STEPS if key in self._marks]
        self._t0, self._marks = None, {}
        return "[지연] 말 끝부터 · " + " · ".join(parts)
