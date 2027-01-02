"""User-in-control guard: Esc twice stops the agent; the user's own mouse or keyboard input pauses it."""

from __future__ import annotations

import threading
import time
from collections import deque


class Guard:
    """Tracks stop and pause state.

    Our own injected events are marked with `mark_injected()`; any input that arrives outside
    a short window after such a mark is treated as the user taking over.
    """

    def __init__(self, double_esc_window: float = 1.0, inject_grace: float = 0.25,
                 resume_after: float = 2.0) -> None:
        self.double_esc_window = double_esc_window
        self.inject_grace = inject_grace
        self.resume_after = resume_after
        self._stop = threading.Event()
        self._stop_count = 0  # grows on every stop request, so a long call can tell even after a reset
        self._last_injected = 0.0
        self._last_user_input = 0.0
        self._last_esc = 0.0
        self._lock = threading.Lock()
        self._listeners: list = []
        self.presses: deque = deque(maxlen=32)  # (when, x, y) of the user's own clicks, for who waits for one (triple.guiding)

    # state -------------------------------------------------------------------
    def mark_injected(self) -> None:
        with self._lock:
            self._last_injected = time.monotonic()

    stopped_at = 0.0  # when the last stop came (clock time, the same in every process)

    def request_stop(self) -> None:
        with self._lock:
            self._stop_count += 1
            self.stopped_at = time.time()
        self._stop.set()

    @property
    def stop_count(self) -> int:
        with self._lock:
            return self._stop_count

    def reset(self) -> None:
        self._stop.clear()
        with self._lock:
            self._last_user_input = 0.0
            self._last_esc = 0.0

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def _is_injected(self, now: float) -> bool:
        with self._lock:
            return now - self._last_injected < self.inject_grace

    def user_active(self) -> bool:
        """True while the user has touched the mouse or keyboard recently."""
        with self._lock:
            return time.monotonic() - self._last_user_input < self.resume_after

    def wait_while_user_active(self, on_pause=None) -> None:
        """Block until the user has been idle for `resume_after` seconds (or a stop)."""
        notified = False
        while self.user_active() and not self.stopped:
            if not notified and on_pause:
                on_pause()
                notified = True
            time.sleep(0.1)

    # input events --------------------------------------------------------------
    def _ours(self, now: float, injected: bool | None) -> bool:
        """Whether an event came from Triple itself.

        `injected` is the OS flag pynput reports on Windows (True for synthetic input). When it is
        unknown we fall back to the timing heuristic around `mark_injected()`.
        """
        if injected is not None:
            return injected
        return self._is_injected(now)

    def on_user_input(self, now: float | None = None, injected: bool | None = None) -> None:
        now = time.monotonic() if now is None else now
        if self._ours(now, injected):
            return
        with self._lock:
            self._last_user_input = now

    _SHAKE_PX, _SHAKE_S = 8, 0.6
    _rest = (0.0, 0.0, 0.0)  # where the mouse lay, and since when

    def on_mouse_move(self, x: float, y: float, injected: bool | None = None, now: float | None = None) -> None:
        """A sensor that trembles or a bumped desk is not the user: that would hold every step back for ever."""
        now = time.monotonic() if now is None else now
        if self._ours(now, injected):
            self._rest = (x, y, now)
            return
        x0, y0, since = self._rest
        if now - since > self._SHAKE_S:
            self._rest = (x, y, now)
        elif max(abs(x - x0), abs(y - y0)) >= self._SHAKE_PX:
            self.on_user_input(now, injected)

    def on_press(self, x: float, y: float, injected: bool | None = None, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if not self._ours(now, injected):
            self.presses.append((now, x, y))

    def on_escape(self, now: float | None = None, injected: bool | None = None) -> None:
        now = time.monotonic() if now is None else now
        if self._ours(now, injected):
            return
        with self._lock:
            double = now - self._last_esc <= self.double_esc_window
            self._last_esc = now
        if double:
            self.request_stop()

    # listeners ---------------------------------------------------------------
    def start(self) -> None:
        from pynput import keyboard, mouse

        # pynput >= 1.8 passes an extra `injected` argument on Windows; *rest accepts both forms.
        def flag(rest) -> bool | None:
            return bool(rest[0]) if rest else None

        def on_press(key, *rest):
            if key == keyboard.Key.esc:
                self.on_escape(injected=flag(rest))
            self.on_user_input(injected=flag(rest))

        def on_move(x, y, *rest):
            self.on_mouse_move(x, y, flag(rest))

        def on_click(x, y, button, pressed, *rest):
            if pressed:
                self.on_press(x, y, flag(rest))
            self.on_user_input(injected=flag(rest))

        def on_scroll(x, y, dx, dy, *rest):
            self.on_user_input(injected=flag(rest))

        kl = keyboard.Listener(on_press=on_press)
        ml = mouse.Listener(on_move=on_move, on_click=on_click, on_scroll=on_scroll)
        kl.daemon = ml.daemon = True
        kl.start()
        ml.start()
        self._listeners = [kl, ml]

    def close(self) -> None:
        for listener in self._listeners:
            listener.stop()
        self._listeners = []
