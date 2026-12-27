"""Watch the screen continuously, as close to video as Claude can use (it reads pictures, not video).

A thread looks at a small grey copy of the screen a few times a second and records each change: when it
started, where it was, when the screen settled, and the full screen at those two moments. Nothing is
sent by itself: Triple tells Claude what happened while it was thinking, sends the key frames when asked
(recent_changes), compares before and after an action without an extra screenshot, and waits for things
to appear (wait_until).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image


@dataclass
class Change:
    started_at: float
    box: tuple[int, int, int, int]  # in screenshot pixels
    settled_at: float | None = None
    frames: list = field(default_factory=list)  # the full screen when it started and when it settled


def _box(before: Image.Image, after: Image.Image, threshold: int = 40, min_pixels: int = 3):
    """Where two small frames differ, or None. A few stray pixels (a caret) are not a change."""
    from PIL import ImageChops

    diff = ImageChops.difference(before, after).point(lambda v: 255 if v > threshold else 0)
    if diff.histogram()[255] < min_pixels:
        return None
    return diff.getbbox()


class ScreenWatcher:
    def __init__(self, grab_small: Callable[[], Image.Image], grab_full: Callable[[], Image.Image], scale: float,
                 fps: float = 5.0, keep: int = 12, quiet_ticks: int = 2, clock: Callable[[], float] = time.monotonic):
        self._grab_small, self._grab_full, self._scale = grab_small, grab_full, scale
        self._interval = 1.0 / max(0.5, fps)
        self._quiet_needed = quiet_ticks
        self._clock = clock
        self._lock = threading.Lock()
        self._events: deque[Change] = deque(maxlen=keep)
        self._prev: Image.Image | None = None
        self._current: Change | None = None
        self._quiet = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._wanted = threading.Event()
        self._wanted_at = clock()

    # the loop ---------------------------------------------------------------------------------
    def tick(self) -> None:
        """One look at the screen (the thread calls it a few times a second; tests call it directly)."""
        small = self._grab_small()
        now = self._clock()
        with self._lock:
            prev, self._prev = self._prev, small
        if prev is None:
            return
        box = _box(prev, small)
        if box is not None:
            full_box = tuple(int(v * self._scale) for v in box)
            if self._current is None:
                change = Change(started_at=now, box=full_box)
                change.frames.append(self._safe_full())
                with self._lock:
                    self._current = change
                    self._events.append(change)
            else:
                b = self._current.box
                self._current.box = (min(b[0], full_box[0]), min(b[1], full_box[1]),
                                     max(b[2], full_box[2]), max(b[3], full_box[3]))
            self._quiet = 0
        elif self._current is not None:
            self._quiet += 1
            if self._quiet >= self._quiet_needed:
                self._current.settled_at = now
                self._current.frames.append(self._safe_full())
                with self._lock:
                    self._current = None
                self._quiet = 0

    def _safe_full(self):
        try:
            return self._grab_full()
        except Exception:  # noqa: BLE001 - the record stays useful without its picture
            return None

    IDLE_S = 45.0  # nobody asked for so long: the task is over, and so is the watching until the next one
    SHARE = 6  # it rests at least so many times as long as a look took: never more than a seventh of a processor

    def wanted(self) -> "ScreenWatcher":
        self._wanted_at = self._clock()
        self._wanted.set()
        return self

    def _run(self) -> None:
        while not self._stop.is_set():
            if self._clock() - self._wanted_at > self.IDLE_S:
                self._wanted.clear()
                if self._clock() - self._wanted_at > self.IDLE_S:  # not asked in this very moment
                    self._wanted.wait()
                continue
            started = time.monotonic()
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - a missed look is not worth stopping the watch
                pass
            took = time.monotonic() - started
            self._stop.wait(max(self._interval - took, took * self.SHARE))

    def start(self) -> "ScreenWatcher":
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="triple-screen-watch", daemon=True)
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._wanted.set()

    # what it saw --------------------------------------------------------------------------------
    def latest_small(self) -> Image.Image | None:
        with self._lock:
            return self._prev

    def busy(self) -> bool:
        """Is the screen changing right now?"""
        with self._lock:
            return self._current is not None

    def events_since(self, moment: float) -> list[Change]:
        with self._lock:
            return [e for e in self._events if e.started_at > moment]

    @staticmethod
    def note(events: list[Change], now: float) -> str:
        """One line for Claude: what changed while it was not looking."""
        if not events:
            return ""
        parts = []
        for e in events[-3:]:
            x0, y0, x1, y1 = e.box
            when = f"{now - e.started_at:.1f}s ago"
            how = f"settled after {e.settled_at - e.started_at:.1f}s" if e.settled_at else "still changing"
            parts.append(f"{when} at ({x0}, {y0})-({x1}, {y1}), {how}")
        return (f"(While you were not looking the screen changed {len(events)} time(s): " + "; ".join(parts)
                + ". recent_changes shows the frames; screenshot shows it now.)")


def filmstrip(changes: list[Change], width: int = 640) -> Image.Image | None:
    """The key frames of some changes, side by side per change (start | settled), one row each."""
    rows = []
    for c in changes:
        pics = [f for f in c.frames if f is not None]
        if not pics:
            continue
        thumbs = []
        for f in pics[:2]:
            w, h = f.size
            s = (width // 2) / w
            thumbs.append(f.convert("RGB").resize((max(1, int(w * s)), max(1, int(h * s)))))
        row = Image.new("RGB", (sum(t.width for t in thumbs) + 8 * (len(thumbs) - 1), max(t.height for t in thumbs)),
                        (40, 40, 40))
        x = 0
        for t in thumbs:
            row.paste(t, (x, 0))
            x += t.width + 8
        rows.append(row)
    if not rows:
        return None
    sheet = Image.new("RGB", (max(r.width for r in rows), sum(r.height for r in rows) + 8 * (len(rows) - 1)),
                      (40, 40, 40))
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height + 8
    return sheet
