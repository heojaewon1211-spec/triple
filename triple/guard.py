"""User-in-control guard: Esc twice stops the agent; the user's own mouse or keyboard input pauses it."""

from __future__ import annotations

import threading
import time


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
        self._last_injected = 0.0
        self._last_user_input = 0.0
        self._last_esc = 0.0
        self._lock = threading.Lock()
        self._listeners: list = []

    # state -------------------------------------------------------------------
    def mark_injected(self) -> None:
        with self._lock:
            self._last_injected = time.monotonic()

    def request_stop(self) -> None:
        self._stop.set()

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
    def on_user_input(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if self._is_injected(now):
            return
        with self._lock:
            self._last_user_input = now

    def on_escape(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if self._is_injected(now):
            return
        with self._lock:
            double = now - self._last_esc <= self.double_esc_window
            self._last_esc = now
        if double:
            self.request_stop()

    # listeners ---------------------------------------------------------------
    def start(self) -> None:
        from pynput import keyboard, mouse

        def on_press(key):
            if key == keyboard.Key.esc:
                self.on_escape()
            self.on_user_input()

        def on_move(x, y):
            self.on_user_input()

        def on_click(x, y, button, pressed):
            self.on_user_input()

        def on_scroll(x, y, dx, dy):
            self.on_user_input()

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
