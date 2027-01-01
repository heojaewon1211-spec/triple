"""On-screen overlay: status pill, the agent's cursor, annotations and the confirmation pill.

Tk runs in its own thread; other threads talk to it through a queue.

Design: Triple's mark is three dots in a triangle. In the status pill it shows the state (still,
turning while Claude thinks, hollow in a dry run). As the cursor it flies to where the next action
lands, closes into a point and sends out one ring, so the user sees where and what before it happens.
"""

from __future__ import annotations

import gc
import math
import os
import queue
import sys
import threading
import time
from typing import Callable

_KEY_COLOR = "#ff00fe"  # painted pixels in this colour are see-through

PALETTE = {  # 0.1.1 design (docs/design/overlay-0.1.1.html)
    "ink": "#141A24",     # pill and card background: deep blue graphite, readable over light and dark screens
    "surface": "#1C2330",  # fields inside a card
    "line": "#2C3545",
    "paper": "#F4F6FA",
    "muted": "#8C96A8",
    "live": "#2BC4B4",    # really acting
    "dry": "#A398FF",     # dry run: only showing
    "listen": "#5DB6FF",  # the user's turn: listening and writing down
    "paused": "#FFB547",  # the user has control, or a confirmation is asked
    "error": "#FF6B6E",
    "done": "#6FDDA0",
}
_FONT = ("Malgun Gothic", 11)
_FONT_BOLD = ("Malgun Gothic", 11, "bold")
_FONT_SMALL = ("Malgun Gothic", 9)
_FONT_SMALL_BOLD = ("Malgun Gothic", 9, "bold")
_FONT_LARGE = ("Malgun Gothic", 12)
_FONT_BODY = ("Malgun Gothic", 10)
_FONT_TITLE = ("Malgun Gothic", 13, "bold")

_ACTION_WORDS = {
    "left_click": "클릭", "double_click": "더블클릭", "triple_click": "세 번 클릭",
    "right_click": "오른쪽 클릭", "middle_click": "가운데 클릭", "mouse_move": "이동",
    "left_click_drag": "드래그", "left_mouse_down": "누르기", "left_mouse_up": "떼기",
    "scroll": "스크롤", "type": "입력", "key": "키 누르기", "hold_key": "키 누르고 있기",
}
_STATE_WORDS = {"thinking": "생각 중", "working": "실행 중", "paused": "일시정지",
                "stopped": "중지됨", "done": "완료", "error": "오류",
                "listening": "듣는 중", "transcribing": "받아 적는 중", "live": "라이브"}
_STOP_HINT = "Esc 두 번: 중지"


# pure helpers (tested) -------------------------------------------------------------------
def action_words(label: str) -> tuple[str, bool]:
    """'dry run: left_click' -> ('클릭', True). Unknown names pass through."""
    dry = label.startswith("dry run: ")
    name = label[len("dry run: "):] if dry else label
    return _ACTION_WORDS.get(name, name), dry


def mode_style(live: bool, state: str) -> tuple[str, str]:
    """The word and colour the status pill shows for a mode and state."""
    if state in ("paused", "error", "done"):
        return _STATE_WORDS[state], PALETTE[state]
    if state in ("listening", "transcribing", "live"):  # the user's turn: same look in a dry run
        return _STATE_WORDS[state], PALETTE["listen"]
    if state == "stopped":
        return _STATE_WORDS[state], PALETTE["muted"]
    if not live:
        return "미리보기", PALETTE["dry"]
    return _STATE_WORDS.get(state, "실행 중"), PALETTE["live"]


def pill_layout(widths: list[int], scale: float = 1.0) -> dict:
    """Where the status pill's parts go, from the left edge: the mark, then each text with a thin divider
    between them (0.1.1 design: 14 in, 12 between mark and word, 12 either side of a divider, 18 out)."""
    p = lambda n: round(n * scale)  # noqa: E731
    glyph_x, x = p(14 + 11), p(14 + 22 + 12)
    text_x, divider_x = [], []
    for i, w in enumerate(widths):
        if i:
            divider_x.append(x + p(12))
            x += p(25)
        text_x.append(x)
        x += w
    return {"glyph_x": glyph_x, "text_x": text_x, "divider_x": divider_x, "width": x + p(18)}


def flight_frames(seconds: float) -> int:
    """Animation frames (18 ms each) for the dots' flight, so they land together with the real mouse."""
    return max(3, round(seconds / 0.018))


def rounded_rect(x0: float, y0: float, x1: float, y1: float, r: float) -> list[float]:
    """Polygon points for a rounded rectangle (draw with smooth=True)."""
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
            x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]


def triad(cx: float, cy: float, spread: float, angle: float) -> list[tuple[float, float]]:
    """Centres of Triple's three dots: an equilateral triangle `spread` from the centre."""
    return [(cx + spread * math.cos(angle + k * 2 * math.pi / 3 - math.pi / 2),
             cy + spread * math.sin(angle + k * 2 * math.pi / 3 - math.pi / 2)) for k in range(3)]


def keep_inside(x: float, y: float, w: float, h: float, width: float, height: float) -> tuple[float, float]:
    """Move a box of size w x h at (x, y) back inside the screen area."""
    return max(0, min(max(x, 0), width - w)), max(0, min(max(y, 0), height - h))


def companion_look(state: str, live: bool) -> tuple[str, str]:
    """Colour and motion of the companion by state (the three dots beside the pointer)."""
    styles = {"listening": "rings", "transcribing": "spin", "thinking": "spin", "working": "trail",
              "paused": "still", "error": "shake", "done": "check", "live": "follow"}
    style = styles.get(state, "follow")
    if state in ("paused", "error", "done"):
        return PALETTE[state], style
    if state in ("listening", "transcribing", "live"):
        return PALETTE["listen"], style
    return (PALETTE["live"] if live else PALETTE["dry"]), style


def ring_radii(level: float, t: float) -> list[float]:
    """Two rings that swell with the voice and breathe a little on their own."""
    r = 13 + 46 * min(max(level, 0.0), 0.6) + 2 * math.sin(t * 6)
    return [r, r + 9]


def shake_offsets(amp: int = 7) -> list[int]:
    """One short shake, then still: what an error does."""
    return [amp, -amp, amp - 2, -(amp - 2), 3, -3, 0]


def trail(path: list[tuple[float, float]], n: int = 4) -> list[tuple[float, float, float]]:
    """The last `n` positions of a flight, the oldest the smallest: the dots' trail."""
    pts = path[-n:]
    k = len(pts)
    return [(x, y, 1.2 + 2.4 * (i + 1) / k) for i, (x, y) in enumerate(pts)]


def _dots_per_inch(left: int, top: int, width: int, height: int) -> float | None:
    """Of the screen the overlay is on, as its user set it in Windows (96 is 100%)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    try:
        user32 = ctypes.WinDLL("user32")
        user32.MonitorFromPoint.argtypes, user32.MonitorFromPoint.restype = [wintypes.POINT, wintypes.DWORD], ctypes.c_void_p
        x, y = wintypes.UINT(), wintypes.UINT()
        screen = user32.MonitorFromPoint(wintypes.POINT(left + width // 2, top + height // 2), 2)
        if ctypes.WinDLL("shcore").GetDpiForMonitor(ctypes.c_void_p(screen), 0, ctypes.byref(x), ctypes.byref(y)) == 0 and x.value:
            return float(x.value)
    except (OSError, AttributeError):
        pass
    return None


# Windows window styles ----------------------------------------------------------------------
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


WS_EX_NOACTIVATE = 0x08000000


def _no_activate(hwnd: int, user32=None) -> None:
    """A window that never takes the keyboard focus (it still takes clicks)."""
    if user32 is None:
        import ctypes

        user32 = ctypes.windll.user32
    GWL_EXSTYLE = -20
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_NOACTIVATE)


def _return_focus(previous: int, ours: set[int], user32=None) -> None:
    """If one of our windows took the focus, give it back to the window the user had."""
    if user32 is None:
        import ctypes

        user32 = ctypes.windll.user32
    if previous and previous not in ours and user32.GetForegroundWindow() in ours:
        user32.SetForegroundWindow(previous)


def _give_focus(hwnd: int, user32=None) -> None:
    """Hand the keyboard focus back to a window (the user's app, after Triple's typing box closes)."""
    if not hwnd or (user32 is None and sys.platform != "win32"):
        return
    if user32 is None:
        import ctypes

        user32 = ctypes.windll.user32
    try:
        user32.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001 - the window closed meanwhile
        pass


def _foreground() -> int:
    if sys.platform != "win32":
        return 0
    import ctypes

    return ctypes.windll.user32.GetForegroundWindow() or 0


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
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
                          | WS_EX_NOACTIVATE)
    _exclude_from_capture(widget_id)


class BaseOverlay:
    """Console fallback used when the overlay is off or Tk is unavailable.

    Messages go to stderr: under `triple mcp`, stdout and stdin carry the MCP protocol. For the same
    reason a non-interactive overlay never reads stdin; it declines confirmations instead.
    """

    interactive = True
    live = False
    state = "working"
    quiet = False  # under Triple's own window: the bar shows only while something is being done
    on_stop: Callable[[], None] | None = None  # what the bar's stop button does

    unanswered = False  # the last card: time ran out before anyone pressed a button

    def set_busy(self, on: bool) -> None: ...

    def answer_card(self, ok: bool) -> None:
        """The card that is up was answered elsewhere: on the user's phone."""

    @property
    def can_ask(self) -> bool:
        """Whether ask_task can show a typing box (or read the console)."""
        return self.interactive

    def start(self) -> None: ...
    def close(self) -> None: ...

    def set_mode(self, live: bool) -> None:
        self.live = live

    def set_state(self, state: str) -> None:
        self.state = state

    def set_level(self, level: float) -> None: ...

    def status(self, text: str) -> None:
        print(f"[triple] {text}", file=sys.stderr, flush=True)

    def mark(self, x: int, y: int, label: str = "", color: str | None = None, seconds: float = 1.5) -> None: ...

    def annotate(self, x: int, y: int, text: str, seconds: float = 6.0) -> None:
        print(f"[triple] (at {x},{y}) {text}", file=sys.stderr, flush=True)

    def unbox(self) -> None:
        """The boxes go at once: what they showed is done."""

    def box(self, x0: int, y0: int, x1: int, y1: int, text: str = "", seconds: float = 6.0) -> None:
        print(f"[triple] (box {x0},{y0}-{x1},{y1}) {text}", file=sys.stderr, flush=True)

    def arrow(self, x0: int, y0: int, x1: int, y1: int, text: str = "", seconds: float = 6.0) -> None:
        print(f"[triple] (arrow {x0},{y0}->{x1},{y1}) {text}", file=sys.stderr, flush=True)

    def clear(self) -> None: ...

    def confirm(self, message: str, seconds: float, proceed_on_timeout: bool = False) -> bool:
        self.unanswered = not self.interactive  # nobody saw the question: not the same as a no
        if self.unanswered:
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


def _label_and_words(line: str) -> tuple[str, str]:
    """"받는 사람: 민수" -> its two columns; a sentence has no label."""
    label, colon, words = line.partition(": ")
    return (label, words) if colon and len(label) <= 9 and words.strip() else ("", line)


class Overlay(BaseOverlay):
    can_ask = True

    def __init__(self, left: int, top: int, width: int, height: int, pill_at: str = "top",
                 flight_seconds: float = 0.12) -> None:
        self.area = (left, top, width, height)
        self.scale = 1.0  # 1.5 on a screen set to 150%: everything drawn grows with its letters
        self.flight_seconds = flight_seconds
        self.pill_at = pill_at  # "bottom" for the voice conversation, so it never covers the action pill
        self._q: queue.Queue[Callable] = queue.Queue()
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._root = None
        self._failed: Exception | None = None
        self._text = ""
        self._angle = 0.0
        self._cursor_gen = 0
        self._cursor_at: tuple[float, float] | None = None
        self._cursor_items: list[int] = []
        self._companion_items: list[int] = []
        self._asking = False
        self._level = 0.0
        self._state_at = time.monotonic()
        self.quiet = os.environ.get("TRIPLE_APP") == "1"
        self._busy = True
        self._stop_win = None
        self._stop_box: tuple[int, int, int, int] | None = None  # on the overlay, while the button is there
        self._way_until = 0.0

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

            left, top, width, height = self.area
            previous = _foreground()  # the user's app: it keeps the keyboard focus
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
            dpi = _dots_per_inch(left, top, width, height) or root.winfo_fpixels("1i")
            root.tk.call("tk", "scaling", dpi / 72)
            self.scale = min(max(dpi / 96, 1.0), 4.0)
            _make_click_through(root.winfo_id())
            if sys.platform == "win32":
                _return_focus(previous, {_toplevel_hwnd(root.winfo_id())})
            self._root, self._canvas, self._tk = root, canvas, tk
            self._status_items: list[int] = []
            self._glyph_items: list[int] = []
            self._glyph_at = (0.0, 0.0)
            root.after(30, self._pump)
            root.after(60, self._spin)
            root.after(50, self._companion)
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
        # Drop Tk references in this thread so the interpreter is freed where it was created. Widgets caught
        # in reference cycles (callbacks that close over them) are collected here too: if another thread's
        # garbage collection freed them, Tcl would abort the whole process ("deleted by the wrong thread").
        self._root = self._canvas = self._tk = self._stop_win = None
        del root, canvas
        gc.collect()

    def _pump(self) -> None:
        while True:
            try:
                job = self._q.get_nowait()
            except queue.Empty:
                break
            try:
                job()
            except Exception as exc:  # noqa: BLE001 - one bad drawing must not stop every later one
                print(f"[triple] overlay: {type(exc).__name__}: {exc}", file=sys.stderr)
        if self._root is not None:
            self._root.after(30, self._pump)

    def _wait(self, done: threading.Event) -> None:
        """Wait for a dialog, but not past the overlay's own life."""
        while not done.wait(0.2):
            if self._root is None or (self._thread is not None and not self._thread.is_alive()):
                return

    def _local(self, x: int, y: int) -> tuple[int, int]:
        return x - self.area[0], y - self.area[1]

    def _px(self, n):
        """So many pixels at 100%, on this screen."""
        return round(n * self.scale) if isinstance(n, int) else n * self.scale

    # the mark ------------------------------------------------------------------
    def _dots(self, cx, cy, spread, angle, r, color, hollow, rim=True) -> list[int]:
        # A dark rim keeps the dots readable on light and dark screens; a dry run shows them hollow.
        c, spread, r = self._canvas, self._px(spread), self._px(r)
        if hollow:
            return [c.create_oval(x - r, y - r, x + r, y + r, fill=PALETTE["ink"], outline=color, width=2)
                    for x, y in triad(cx, cy, spread, angle)]
        return [c.create_oval(x - r, y - r, x + r, y + r, fill=color,
                              outline=PALETTE["ink"] if rim else color, width=1.5 if rim else 1)
                for x, y in triad(cx, cy, spread, angle)]

    def _draw_glyph(self) -> None:
        for item in self._glyph_items:
            self._canvas.delete(item)
        if not self._status_items:
            self._glyph_items = []
            return
        _, color = mode_style(self.live, self.state)
        x, y = self._glyph_at
        self._glyph_items = self._dots(x, y, 7, self._angle, 3.6, color, hollow=not self.live, rim=False)

    def _spin(self) -> None:
        if self.state == "thinking" and self._status_items:
            self._angle += 0.22
            self._draw_glyph()
        self._root.after(60 if self.state == "thinking" else 200, self._spin)

    # status pill -----------------------------------------------------------------
    def set_mode(self, live: bool) -> None:
        super().set_mode(live)
        self._post(self._draw_status)

    def set_state(self, state: str) -> None:
        if state != self.state:
            self._state_at = time.monotonic()
        super().set_state(state)
        self._post(self._draw_status)

    def set_level(self, level: float) -> None:
        """The voice's loudness (0..1) while listening: the companion's rings follow it."""
        self._level = level

    # the companion ---------------------------------------------------------------------
    def _companion(self) -> None:
        try:
            self._draw_companion()
        finally:
            if self._root is not None:
                self._root.after(50 if self._companion_items else 150, self._companion)

    def _draw_companion(self) -> None:
        c = self._canvas
        for item in self._companion_items:
            c.delete(item)
        self._companion_items = []
        state, age = self.state, time.monotonic() - self._state_at
        hidden = (state in ("working", "stopped", "idle") or (state == "done" and age > 1.6)
                  or (state == "error" and age > 4) or self._cursor_items)
        if hidden:
            return
        p = self._px
        px, py = self._root.winfo_pointerxy()
        x, y = self._local(px + p(24), py + p(26))
        color, style = companion_look(state, self.live)
        items = []
        if style == "shake":
            offs = shake_offsets()
            x += p(offs[min(int(age / 0.05), len(offs) - 1)])
        if style == "rings":
            for r in map(p, ring_radii(self._level, age)):
                items.append(c.create_oval(x - r, y - r, x + r, y + r, outline=color, width=p(2)))
        if style == "check":
            items.append(c.create_oval(x - p(12), y - p(12), x + p(12), y + p(12), fill=PALETTE["ink"], outline=color, width=p(2)))
            items.append(c.create_line(x - p(6), y, x - p(1), y + p(5), x + p(7), y - p(5), fill=color, width=p(3), capstyle="round"))
        else:
            angle = age * 4 if style == "spin" else 2.1
            items += self._dots(x, y, 7, angle, 3.6, color, hollow=not self.live and state not in
                                ("listening", "transcribing", "live", "paused", "error"))
        self._companion_items = items

    def status(self, text: str) -> None:
        super().status(text)
        self._text = text
        self._post(self._draw_status)

    def _draw_status(self) -> None:
        c = self._canvas
        for item in self._status_items:
            c.delete(item)
        if self.quiet and (not self._busy or self.state in ("stopped", "idle", "live")):
            self._status_items = []
            self._draw_glyph()
            self._place_stop(None)
            return
        word, color = mode_style(self.live, self.state)
        mid, p = self.area[2] // 2, self._px
        cy = p(30) if self.pill_at == "top" else self.area[3] - p(90)
        texts = [(word, color, _FONT_BOLD), (self._text, PALETTE["paper"], _FONT),
                 (_STOP_HINT, PALETTE["muted"], _FONT_SMALL)]
        items = [c.create_text(0, cy, text=t, fill=f, font=font, anchor="w") for t, f, font in texts if t]
        widths = [c.bbox(i)[2] - c.bbox(i)[0] for i in items]
        layout = pill_layout(widths, self.scale)
        x0 = mid - layout["width"] // 2
        for item, x in zip(items, layout["text_x"]):
            c.coords(item, x0 + x, cy)
        dividers = [c.create_line(x0 + x, cy - p(8), x0 + x, cy + p(8), fill=PALETTE["line"], width=p(1))
                    for x in layout["divider_x"]]
        pill = c.create_polygon(rounded_rect(x0, cy - p(18), x0 + layout["width"], cy + p(18), p(18)), smooth=True,
                                fill=PALETTE["ink"], outline=color, width=p(1.5))
        c.tag_lower(pill)
        self._status_items = [pill, *dividers, *items]
        self._glyph_at = (x0 + layout["glyph_x"], cy)
        self._draw_glyph()
        self._place_stop((x0 + layout["width"] + p(8), cy - p(18)))

    def set_busy(self, on: bool) -> None:
        if on != self._busy:
            self._busy = on
            self._post(self._draw_status)

    def _place_stop(self, at: tuple[int, int] | None) -> None:
        """The round ■ beside the bar: a small window of its own, because the overlay lets every click through."""
        if at is None or self.on_stop is None or time.monotonic() < self._way_until:
            self._stop_box = None
            if self._stop_win is not None:
                self._stop_win.withdraw()
            return
        p, size = self._px, self._px(36)
        if self._stop_win is None:
            tk = self._tk
            previous = _foreground()
            win = tk.Toplevel(self._root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg=_KEY_COLOR)
            if sys.platform == "win32":
                win.attributes("-transparentcolor", _KEY_COLOR)
            b = tk.Canvas(win, width=size, height=size, bg=_KEY_COLOR, highlightthickness=0, cursor="hand2")
            b.create_oval(1, 1, size - 2, size - 2, fill=PALETTE["paper"], outline=PALETTE["ink"])
            b.create_rectangle(p(13), p(13), size - p(14), size - p(14), fill=PALETTE["ink"], width=0)
            b.pack()
            b.bind("<Button-1>", lambda e: self.on_stop and self.on_stop())
            win.update_idletasks()
            _exclude_from_capture(win.winfo_id())
            if sys.platform == "win32":
                _no_activate(_toplevel_hwnd(win.winfo_id()))
                _return_focus(previous, {_toplevel_hwnd(win.winfo_id())})
            self._stop_win = win
        x, y = at
        self._stop_win.geometry(f"{size}x{size}+{self.area[0] + x}+{self.area[1] + y}")
        self._stop_win.deiconify()
        self._stop_box = (x, y, x + size, y + size)

    def _make_way(self, x: int, y: int) -> None:
        """Claude cannot see the stop button, so a click meant for what is under it must not land on it."""
        box = self._stop_box
        if box is None or not (box[0] - 6 <= x <= box[2] + 6 and box[1] - 6 <= y <= box[3] + 6):
            return
        self._way_until = time.monotonic() + 1.5
        gone = threading.Event()
        self._post(lambda: (self._place_stop(None), self._root.update_idletasks(), gone.set(),
                            self._root.after(1600, self._draw_status)))
        gone.wait(0.3)

    # the agent's cursor -------------------------------------------------------------
    def mark(self, x: int, y: int, label: str = "", color: str | None = None, seconds: float = 1.5) -> None:
        tx, ty = self._local(x, y)
        self._make_way(tx, ty)
        word, dry = action_words(label)
        color = color or (PALETTE["dry"] if dry else PALETTE["live"])
        self._post(lambda: self._fly(tx, ty, word, color, dry))

    def _clear_cursor(self) -> None:
        for item in self._cursor_items:
            self._canvas.delete(item)
        self._cursor_items = []

    def _fly(self, tx, ty, word, color, hollow) -> None:
        self._cursor_gen += 1
        gen = self._cursor_gen
        p = self._px
        sx, sy = self._cursor_at or (tx - p(60), ty - p(60))
        path: list[tuple[float, float]] = []
        n = flight_frames(self.flight_seconds)
        frames = [("fly", i / n) for i in range(1, n + 1)] + [("close", i / 3) for i in range(1, 4)] \
            + [("ring", i / 9) for i in range(1, 10)]

        def step(k: int) -> None:
            if gen != self._cursor_gen or self._root is None:
                return
            self._clear_cursor()
            c = self._canvas
            if k < len(frames):
                phase, t = frames[k]
                ease = 1 - (1 - t) ** 3
                if phase == "fly":
                    cx, cy = sx + (tx - sx) * ease, sy + (ty - sy) * ease
                    path.append((cx, cy))
                    self._cursor_items = [c.create_oval(px - p(r), py - p(r), px + p(r), py + p(r), fill=color, outline="")
                                          for px, py, r in trail(path[:-1])]
                    self._cursor_items += self._dots(cx, cy, 16, ease * 2.1, 5, color, hollow)
                elif phase == "close":
                    self._cursor_items = self._dots(tx, ty, 16 - 11 * ease, 2.1, 5, color, hollow)
                else:
                    r = p(8 + 30 * ease)
                    self._cursor_items = [
                        c.create_oval(tx - r, ty - r, tx + r, ty + r, outline=color, width=max(1, round(p(3 - 2 * t)))),
                        *self._dots(tx, ty, 5, 2.1, 5, color, hollow)]
                self._root.after(18, lambda: step(k + 1))
                return
            # Rest: a small mark and a label, until the next action or 3 s of quiet.
            self._cursor_at = (tx, ty)
            self._cursor_items = self._dots(tx, ty, 8, 2.1, 4.5, color, hollow)
            self._cursor_items += self._chip(tx + p(18), ty + p(16), word, color)
            self._root.after(3000, lambda: gen == self._cursor_gen and self._clear_cursor())

        step(0)

    def _chip(self, x, y, text, color) -> list[int]:
        c, p = self._canvas, self._px
        label = c.create_text(x + p(10), y + p(12), text=text, fill=color, font=_FONT_SMALL, anchor="w")
        x0, y0, x1, y1 = c.bbox(label)
        bg = c.create_polygon(rounded_rect(x0 - p(10), y0 - p(5), x1 + p(10), y1 + p(5), p(10)), smooth=True,
                              fill=PALETTE["ink"], outline=PALETTE["line"])
        c.tag_raise(label, bg)
        self._keep_on_screen(c, [bg, label])
        return [bg, label]

    def _keep_on_screen(self, c, items) -> None:
        x0, y0, x1, y1 = c.bbox(*items)
        nx, ny = keep_inside(x0, y0, x1 - x0, y1 - y0, self.area[2], self.area[3])
        if (nx, ny) != (x0, y0):
            for item in items:
                c.move(item, nx - x0, ny - y0)

    # pointing things out -------------------------------------------------------------
    def annotate(self, x: int, y: int, text: str, seconds: float = 6.0) -> None:
        lx, ly = self._local(x, y)

        def draw():
            c, p = self._canvas, self._px
            items = [c.create_oval(lx - p(30), ly - p(30), lx + p(30), ly + p(30), outline=PALETTE["ink"], width=p(4)),
                     c.create_oval(lx - p(26), ly - p(26), lx + p(26), ly + p(26), outline=PALETTE["live"], width=p(3))]
            label = c.create_text(lx, ly + p(47), text=text, fill=PALETTE["paper"], font=_FONT, width=p(340), anchor="n")
            x0, y0, x1, y1 = c.bbox(label)
            card = c.create_polygon(rounded_rect(x0 - p(14), y0 - p(10), x1 + p(14), y1 + p(10), p(12)), smooth=True,
                                    fill=PALETTE["ink"], outline=PALETTE["live"])
            tail = c.create_polygon(lx - p(7), y0 - p(8), lx + p(7), y0 - p(8), lx, y0 - p(17), fill=PALETTE["live"])
            c.tag_raise(label, card)
            self._keep_on_screen(c, [card, label, tail])
            items += [card, tail, label]
            self._root.after(int(seconds * 1000), lambda: [c.delete(i) for i in items])

        self._post(draw)

    def box(self, x0: int, y0: int, x1: int, y1: int, text: str = "", seconds: float = 6.0) -> None:
        a, b = self._local(x0, y0)
        c_, d = self._local(x1, y1)

        def draw():
            c, p = self._canvas, self._px
            around = rounded_rect(a - p(4), b - p(4), c_ + p(4), d + p(4), p(8))
            items = [c.create_polygon(around, smooth=True, fill="", outline=PALETTE["ink"], width=p(5)),
                     c.create_polygon(around, smooth=True, fill="", outline=PALETTE["live"], width=p(3))]
            if text:
                items += self._chip(a - p(6), d + p(6), text, PALETTE["paper"])
            self._boxes = [*self._boxes[-40:], *items]
            self._root.after(int(seconds * 1000), lambda: [c.delete(i) for i in items])

        self._post(draw)

    _boxes: list = []

    def unbox(self) -> None:
        def wipe():
            for item in self._boxes:
                self._canvas.delete(item)
            self._boxes = []

        self._post(wipe)

    def arrow(self, x0: int, y0: int, x1: int, y1: int, text: str = "", seconds: float = 6.0) -> None:
        a, b = self._local(x0, y0)
        c_, d = self._local(x1, y1)

        def draw():
            c, p = self._canvas, self._px
            items = [c.create_line(a, b, c_, d, fill=PALETTE["ink"], width=p(8), arrow="last", arrowshape=(p(20), p(22), p(9)),
                                   capstyle="round"),
                     c.create_line(a, b, c_, d, fill=PALETTE["live"], width=p(4), arrow="last", arrowshape=(p(18), p(20), p(8)),
                                   capstyle="round")]
            if text:
                items += self._chip(a - p(10), b - p(30), text, PALETTE["paper"])
            self._root.after(int(seconds * 1000), lambda: [c.delete(i) for i in items])

        self._post(draw)

    def clear(self) -> None:
        def wipe():
            self._canvas.delete("all")
            self._status_items, self._glyph_items, self._cursor_items = [], [], []
            self._place_stop(None)

        self._post(wipe)

    # dialogs -------------------------------------------------------------------
    def _card(self, width: int, y: int, accent: str | None = None):
        tk, width, y = self._tk, self._px(width), self._px(y)
        win = tk.Toplevel(self._root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=PALETTE["ink"], highlightbackground=PALETTE["line"], highlightthickness=1)
        if accent:  # a strip in the card's colour across the top: what kind of card this is, at a glance
            tk.Frame(win, bg=accent, height=self._px(4), width=width).pack(fill="x")
        left, top, box_w, _ = self.area
        win.geometry(f"+{left + box_w // 2 - width // 2}+{top + y}")
        return win

    def _button(self, parent, text: str, bg: str, fg: str, command: Callable) -> None:
        b = self._tk.Label(parent, text=text, bg=bg, fg=fg, font=_FONT_BOLD, padx=self._px(18), pady=self._px(7), cursor="hand2")
        b.bind("<Button-1>", lambda e: command())
        b.pack(side="left", padx=(self._px(8), 0))

    def confirm(self, message: str, seconds: float, proceed_on_timeout: bool = False) -> bool:
        """Countdown card with 취소 / 지금 실행. When time runs out it cancels, or proceeds if asked to."""
        done = threading.Event()
        result = {"ok": False, "late": False}

        def build():
            tk, p = self._tk, self._px
            previous = _foreground()  # the card is clicked, never typed into: the app keeps the focus
            win = self._card(460, 64, accent=PALETTE["paused"])
            tk.Label(win, text="확인이 필요해요", fg=PALETTE["paused"], bg=PALETTE["ink"],
                     font=_FONT_SMALL_BOLD, anchor="w").pack(fill="x", padx=p(20), pady=(p(14), p(4)))
            asks, *rest = message.split("\n")
            tk.Label(win, text=asks, fg=PALETTE["paper"], bg=PALETTE["ink"], font=_FONT_LARGE if len(message) > 300 else _FONT_TITLE,
                     wraplength=p(420), justify="left", anchor="w").pack(fill="x", padx=p(20))
            if rest:  # who gets it and what it says, one under the other, so that a glance is enough
                told = tk.Frame(win, bg=PALETTE["surface"])
                told.pack(fill="x", padx=p(20), pady=(p(10), 0))
                told.columnconfigure(1, weight=1)
                for i, line in enumerate(rest):
                    label, words = _label_and_words(line)
                    above, below = p(8 if i == 0 else 3), p(8 if i == len(rest) - 1 else 3)
                    if label:
                        tk.Label(told, text=label, fg=PALETTE["muted"], bg=PALETTE["surface"], font=_FONT_SMALL).grid(
                            row=i, column=0, sticky="nw", padx=(p(12), p(10)), pady=(above + p(1), below))
                    tk.Label(told, text=words, fg=PALETTE["paused" if label == "주의" else "paper"], bg=PALETTE["surface"], font=_FONT_BODY,
                             wraplength=p(300 if label else 390), justify="left").grid(
                        row=i, column=1 if label else 0, columnspan=1 if label else 2, sticky="w", padx=(p(0 if label else 12), p(12)), pady=(above, below))
            bar = tk.Canvas(win, width=p(420), height=p(4), bg=PALETTE["line"], highlightthickness=0)
            bar.pack(padx=p(20), pady=(p(14), 0))
            fill = bar.create_rectangle(0, 0, p(420), p(4), fill=PALETTE["paused"], width=0)
            row = tk.Frame(win, bg=PALETTE["ink"])
            row.pack(fill="x", padx=p(20), pady=(p(12), p(16)))
            note = tk.Label(row, text="", fg=PALETTE["muted"], bg=PALETTE["ink"], font=_FONT_SMALL)
            note.pack(side="left")
            deadline = time.monotonic() + seconds

            def finish(ok: bool):
                if not done.is_set():
                    self._finish_card = None
                    result["ok"] = ok
                    done.set()
                    win.destroy()
                    self._root.after_idle(gc.collect)  # free the dialog's widget cycles in this thread

            self._button(row, "지금 실행", PALETTE["paused"], PALETTE["ink"], lambda: finish(True))
            row.winfo_children()[-1].pack_configure(side="right")
            self._button(row, "취소", PALETTE["line"], PALETTE["paper"], lambda: finish(False))
            row.winfo_children()[-1].pack_configure(side="right")

            def tick():
                if done.is_set():
                    return
                left_s = deadline - time.monotonic()
                if left_s <= 0:
                    result["late"] = not proceed_on_timeout
                    finish(proceed_on_timeout)
                    return
                bar.coords(fill, 0, 0, p(420) * left_s / max(seconds, 0.001), p(4))
                then = "실행" if proceed_on_timeout else "취소"
                note.config(text=f"{left_s:0.1f}초 뒤 {then}")
                win.after(50, tick)

            win.update_idletasks()
            low = p(64) + win.winfo_reqheight() - self.area[3]
            if low > 0:  # its buttons must be on the screen, however much it says
                win.geometry(f"+{self.area[0] + self.area[2] // 2 - p(230)}+{self.area[1] + max(0, p(64) - low)}")
            _exclude_from_capture(win.winfo_id())
            if sys.platform == "win32":
                _no_activate(_toplevel_hwnd(win.winfo_id()))
                _return_focus(previous, {_toplevel_hwnd(win.winfo_id())})
            self._finish_card = finish
            tick()

        from .claims import MAIN, me, one_card

        if me() != MAIN:
            message = f"[도우미] {message}"
        with one_card(seconds):  # not on top of the question of another Triple
            self._post(build)
            self._wait(done)
        self.unanswered = result["late"]  # nobody was there: not the same as a no
        return result["ok"]

    _finish_card: Callable[[bool], None] | None = None

    def answer_card(self, ok: bool) -> None:
        self._post(lambda: self._finish_card and self._finish_card(ok))

    def ask_task(self) -> str | None:
        if self._asking:  # one typing box at a time
            return None
        self._asking = True
        done = threading.Event()
        result: dict[str, str | None] = {"task": None}

        def build():
            tk, p = self._tk, self._px
            previous = _foreground()  # the app the user was in: it gets the focus back when the box closes
            win = self._card(560, round(self.area[3] / 3 / self.scale), accent=PALETTE["live"])
            tk.Label(win, text="무엇을 할까요?", fg=PALETTE["muted"], bg=PALETTE["ink"],
                     font=_FONT_SMALL_BOLD, anchor="w").pack(fill="x", padx=p(20), pady=(p(14), p(6)))
            entry = tk.Entry(win, font=("Malgun Gothic", 14), bg=PALETTE["surface"], fg=PALETTE["paper"],
                             insertbackground=PALETTE["live"], relief="flat", width=1,
                             highlightthickness=1, highlightbackground=PALETTE["line"],
                             highlightcolor=PALETTE["live"])
            entry.pack(fill="x", padx=p(20), ipady=p(8))
            tk.Label(win, text="Enter 보내기 · Esc 닫기", fg=PALETTE["muted"], bg=PALETTE["ink"],
                     font=_FONT_SMALL, anchor="w").pack(fill="x", padx=p(20), pady=(p(8), p(16)))

            def finish(value):
                if not done.is_set():
                    result["task"] = value
                    done.set()
                    win.destroy()
                    _give_focus(previous)
                    self._asking = False
                    self._root.after_idle(gc.collect)

            entry.bind("<Return>", lambda e: finish(entry.get().strip() or None))
            entry.bind("<Escape>", lambda e: finish(None))
            win.update_idletasks()
            _exclude_from_capture(win.winfo_id())
            win.after(50, lambda: (win.focus_force(), entry.focus_set()))

        self._post(build)
        try:
            self._wait(done)
        finally:
            self._asking = False
        return result["task"]


def make_overlay(enabled: bool, left: int, top: int, width: int, height: int,
                 interactive: bool = True, pill_at: str = "top", flight_seconds: float = 0.12) -> BaseOverlay:
    fallback = BaseOverlay()
    fallback.interactive = interactive
    if not enabled:
        return fallback
    overlay = Overlay(left, top, width, height, pill_at=pill_at, flight_seconds=flight_seconds)
    try:
        overlay.start()
    except RuntimeError as exc:
        print(f"[triple] {exc}; using the console instead", file=sys.stderr)
        return fallback
    return overlay
