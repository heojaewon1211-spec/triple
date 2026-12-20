"""On-screen overlay: status banner, click markers, annotations and the confirmation pill.

Tk runs in its own thread; other threads talk to it through a queue.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
from typing import Callable

_KEY_COLOR = "#ff00fe"  # painted pixels in this colour are see-through
_ACCENT = "#d97757"
_FONT = ("Segoe UI", 12)


def _toplevel_hwnd(widget_id: int) -> int:
    import ctypes

    GA_ROOT = 2
    return ctypes.windll.user32.GetAncestor(widget_id, GA_ROOT) or widget_id


def _exclude_from_capture(widget_id: int) -> None:
    """Keep the overlay out of screenshots so Claude never sees (or clicks) our own drawings."""
    if sys.platform != "win32":
        return
    import ctypes

    WDA_EXCLUDEFROMCAPTURE = 0x11  # Windows 10 2004+
    ctypes.windll.user32.SetWindowDisplayAffinity(_toplevel_hwnd(widget_id), WDA_EXCLUDEFROMCAPTURE)


def _make_click_through(widget_id: int) -> None:
    if sys.platform != "win32":
        return
    import ctypes

    GWL_EXSTYLE = -20
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    user32 = ctypes.windll.user32
    hwnd = _toplevel_hwnd(widget_id)
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW)
    _exclude_from_capture(widget_id)


class BaseOverlay:
    """Console fallback used when the overlay is off or Tk is unavailable.

    Messages go to stderr: under `triple mcp`, stdout and stdin carry the MCP protocol. For the same
    reason a non-interactive overlay never reads stdin; it declines confirmations instead.
    """

    interactive = True

    def start(self) -> None: ...
    def close(self) -> None: ...

    def status(self, text: str) -> None:
        print(f"[triple] {text}", file=sys.stderr, flush=True)

    def mark(self, x: int, y: int, label: str = "", color: str = _ACCENT, seconds: float = 1.5) -> None: ...

    def annotate(self, x: int, y: int, text: str, seconds: float = 6.0) -> None:
        print(f"[triple] (at {x},{y}) {text}", file=sys.stderr, flush=True)

    def clear(self) -> None: ...

    def confirm(self, message: str, seconds: float, proceed_on_timeout: bool = False) -> bool:
        if not self.interactive:
            print(f"[triple] declined (no overlay to ask on): {message}", file=sys.stderr, flush=True)
            return False
        try:
            answer = input(f"[triple] Allow: {message}? [y/N] ")
        except EOFError:
            return False
        return answer.strip().lower() in {"y", "yes"}

    def ask_task(self) -> str | None:
        if not self.interactive:
            return None
        try:
            return input("[triple] Task: ").strip() or None
        except EOFError:
            return None


class Overlay(BaseOverlay):
    def __init__(self, left: int, top: int, width: int, height: int) -> None:
        self.box = (left, top, width, height)
        self._q: queue.Queue[Callable] = queue.Queue()
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._root = None
        self._failed: Exception | None = None

    # lifecycle ---------------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="triple-overlay", daemon=True)
        self._thread.start()
        self._ready.wait(5)
        if self._failed:
            raise RuntimeError(f"overlay failed to start: {self._failed}")

    def close(self) -> None:
        # No local reference to the Tk root here: it must be freed in the overlay thread.
        if self._root is not None:
            self._post(lambda: self._root.quit())
            if self._thread and self._thread is not threading.current_thread():
                self._thread.join(2)

    def _post(self, fn: Callable) -> None:
        self._q.put(fn)

    def _run(self) -> None:
        try:
            import tkinter as tk

            left, top, width, height = self.box
            root = tk.Tk()
            root.overrideredirect(True)
            root.geometry(f"{width}x{height}+{left}+{top}")
            root.attributes("-topmost", True)
            root.configure(bg=_KEY_COLOR)
            if sys.platform == "win32":
                root.attributes("-transparentcolor", _KEY_COLOR)
            canvas = tk.Canvas(root, bg=_KEY_COLOR, highlightthickness=0, width=width, height=height)
            canvas.pack(fill="both", expand=True)
            root.update_idletasks()
            _make_click_through(root.winfo_id())
            self._root, self._canvas, self._tk = root, canvas, tk
            self._status_items: list[int] = []
            root.after(30, self._pump)
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            self._failed = exc
            self._ready.set()
            return
        self._ready.set()
        root.mainloop()
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass
        # Drop Tk references in this thread so the interpreter is freed where it was created.
        self._root = self._canvas = None
        del root

    def _pump(self) -> None:
        try:
            while True:
                self._q.get_nowait()()
        except queue.Empty:
            pass
        self._root.after(30, self._pump)

    def _local(self, x: int, y: int) -> tuple[int, int]:
        return x - self.box[0], y - self.box[1]

    # drawing -------------------------------------------------------------------
    def status(self, text: str) -> None:
        super().status(text)

        def draw():
            c = self._canvas
            for item in self._status_items:
                c.delete(item)
            width = self.box[2]
            label = c.create_text(width // 2, 22, text=f"Triple  ·  {text}", fill="white", font=_FONT)
            x0, y0, x1, y1 = c.bbox(label)
            bg = c.create_rectangle(x0 - 14, y0 - 6, x1 + 14, y1 + 6, fill="#1f1e1d", outline=_ACCENT, width=2)
            c.tag_raise(label, bg)
            self._status_items = [bg, label]

        self._post(draw)

    def mark(self, x: int, y: int, label: str = "", color: str = _ACCENT, seconds: float = 1.5) -> None:
        lx, ly = self._local(x, y)

        def draw():
            c = self._canvas
            r = 18
            items = [c.create_oval(lx - r, ly - r, lx + r, ly + r, outline=color, width=3)]
            if label:
                items.append(c.create_text(lx + r + 6, ly, text=label, anchor="w", fill=color, font=_FONT))
            self._root.after(int(seconds * 1000), lambda: [c.delete(i) for i in items])

        self._post(draw)

    def annotate(self, x: int, y: int, text: str, seconds: float = 6.0) -> None:
        lx, ly = self._local(x, y)

        def draw():
            c = self._canvas
            r = 30
            ring = c.create_oval(lx - r, ly - r, lx + r, ly + r, outline="#ffd400", width=4)
            label = c.create_text(lx, ly + r + 16, text=text, fill="white", font=_FONT, width=360)
            x0, y0, x1, y1 = c.bbox(label)
            bg = c.create_rectangle(x0 - 8, y0 - 4, x1 + 8, y1 + 4, fill="#1f1e1d", outline="#ffd400")
            c.tag_raise(label, bg)
            self._root.after(int(seconds * 1000), lambda: [c.delete(i) for i in (ring, bg, label)])

        self._post(draw)

    def clear(self) -> None:
        self._post(lambda: (self._canvas.delete("all"), self._status_items.clear()))

    # dialogs -------------------------------------------------------------------
    def confirm(self, message: str, seconds: float, proceed_on_timeout: bool = False) -> bool:
        """Countdown pill with Cancel / Now. When the countdown ends it cancels, or proceeds if asked to."""
        done = threading.Event()
        result = {"ok": False}

        def build():
            tk = self._tk
            win = tk.Toplevel(self._root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#1f1e1d", highlightbackground=_ACCENT, highlightthickness=2)
            left, top, width, _ = self.box
            win.geometry(f"+{left + width // 2 - 220}+{top + 60}")
            text = tk.Label(win, text="", fg="white", bg="#1f1e1d", font=_FONT, wraplength=420, justify="left")
            text.pack(padx=14, pady=(10, 6))
            row = tk.Frame(win, bg="#1f1e1d")
            row.pack(pady=(0, 10))
            deadline = time.monotonic() + seconds

            def finish(ok: bool):
                if not done.is_set():
                    result["ok"] = ok
                    done.set()
                    win.destroy()

            tk.Button(row, text="Cancel", command=lambda: finish(False), width=10).pack(side="left", padx=6)
            tk.Button(row, text="Now", command=lambda: finish(True), width=10).pack(side="left", padx=6)

            def tick():
                if done.is_set():
                    return
                left_s = deadline - time.monotonic()
                if left_s <= 0:
                    finish(proceed_on_timeout)
                    return
                then = "Running" if proceed_on_timeout else "Cancelling"
                text.config(text=f"About to {message}\n{then} in {left_s:0.1f}s")
                win.after(100, tick)

            win.update_idletasks()
            _exclude_from_capture(win.winfo_id())
            tick()

        self._post(build)
        done.wait()
        return result["ok"]

    def ask_task(self) -> str | None:
        done = threading.Event()
        result: dict[str, str | None] = {"task": None}

        def build():
            tk = self._tk
            win = tk.Toplevel(self._root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#1f1e1d", highlightbackground=_ACCENT, highlightthickness=2)
            left, top, width, height = self.box
            win.geometry(f"560x48+{left + width // 2 - 280}+{top + height // 3}")
            entry = tk.Entry(win, font=("Segoe UI", 14), bg="#2b2a28", fg="white", insertbackground="white", relief="flat")
            entry.pack(fill="both", expand=True, padx=8, pady=8)

            def finish(value):
                if not done.is_set():
                    result["task"] = value
                    done.set()
                    win.destroy()

            entry.bind("<Return>", lambda e: finish(entry.get().strip() or None))
            entry.bind("<Escape>", lambda e: finish(None))
            win.update_idletasks()
            _exclude_from_capture(win.winfo_id())
            win.after(50, lambda: (win.focus_force(), entry.focus_set()))

        self._post(build)
        done.wait()
        return result["task"]


def make_overlay(enabled: bool, left: int, top: int, width: int, height: int,
                 interactive: bool = True) -> BaseOverlay:
    fallback = BaseOverlay()
    fallback.interactive = interactive
    if not enabled:
        return fallback
    overlay = Overlay(left, top, width, height)
    try:
        overlay.start()
    except RuntimeError as exc:
        print(f"[triple] {exc}; using the console instead", file=sys.stderr)
        return fallback
    return overlay
