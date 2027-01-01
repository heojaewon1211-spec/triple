"""Windows UI Automation for Triple: find elements by name, act without moving the pointer, and keep
password fields and other apps out of the screenshots Claude sees.

The Windows side uses the optional `uiautomation` package (pip install -e ".[windows]"). Everything else
here is plain geometry, so it is tested anywhere with a fake backend.
"""

from __future__ import annotations

import functools
import hashlib
import queue
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw

Rect = tuple[int, int, int, int]  # left, top, right, bottom in screen pixels


@dataclass
class Element:
    name: str
    kind: str
    rect: Rect
    is_password: bool = False
    handle: Any = field(default=None, repr=False, compare=False)
    window: str = field(default="", compare=False)  # the top-level window's title, when asked for
    hidden: bool = field(default=False, compare=False)  # scrolled out of view, or behind a closed tab
    own: bool = field(default=False, compare=False)  # Triple's own window (its overlay)
    enabled: bool = field(default=True, compare=False)
    state: str = field(default="", compare=False)  # what it holds, or whether it is on, when asked for

    @property
    def center(self) -> tuple[int, int]:
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2


_PASSWORD_WORDS = re.compile(
    r"password|passcode|passwort|\bPIN\b|\bPW\b|\bCVC\b|\bCVV\b|비밀번호|패스워드|비번|보안카드|암호(?!화)|パスワード",
    re.IGNORECASE)


def looks_like_password(e: Element) -> bool:
    """A password field, or a text field labelled like one (some browsers do not report IsPassword)."""
    # Labels count only on text fields: a browser's page (Document) is named after its title.
    return e.is_password or (e.kind == "Edit" and bool(_PASSWORD_WORDS.search(e.name)))


def same_app(path: str, app: str) -> bool:
    """'C:\\Windows\\notepad.exe' is notepad.exe; 'evilnotepad.exe' is not."""
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower() == app.lower()


def inside(point: tuple[int, int], rect: Rect) -> bool:
    return rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]


def _to_shot(geo, rect: Rect) -> Rect:
    x0, y0 = geo.to_shot(rect[0], rect[1])
    x1, y1 = geo.to_shot(rect[2], rect[3])
    return x0, y0, x1, y1


def mask_rects(img: Image.Image, rects: list[Rect], geo) -> Image.Image:
    """Black out screen rectangles (password fields) in a screenshot."""
    if not rects:
        return img
    out = img.copy()
    draw = ImageDraw.Draw(out)
    for rect in rects:
        draw.rectangle(_to_shot(geo, rect), fill=(0, 0, 0))
    return out


def mask_outside(img: Image.Image, keep: list[Rect], geo) -> Image.Image:
    """Keep only the given screen rectangles (the chosen app's windows); everything else goes black."""
    out = Image.new(img.mode, img.size, (0, 0, 0))
    for rect in keep:
        box = _to_shot(geo, rect)
        box = (max(0, box[0]), max(0, box[1]), min(img.width, box[2]), min(img.height, box[3]))
        if box[2] > box[0] and box[3] > box[1]:
            out.paste(img.crop(box), box[:2])
    return out


def hides_banks(cfg) -> bool:
    return bool(getattr(cfg, "mask_banks", False)) and getattr(cfg, "bank_presses", "never") == "never"


def privacy_mask(img: Image.Image, geo, cfg, uia, shown=()) -> Image.Image:
    """What Claude may see of a screenshot. Fails closed: when it cannot tell, Claude sees black.

    Private mode (cfg.private_app): only that app, and only while it is in front, so nothing on top of it
    leaks. Passwords (cfg.mask_passwords): every password field in the visible windows is blacked out. Banks (cfg.mask_banks): their
    windows are black as a whole, except `shown`, which the user lets Claude see.
    """
    black = Image.new(img.mode, img.size, (0, 0, 0))
    if cfg.private_app:
        front = None
        if uia is not None:
            try:
                front = uia.foreground_app()
            except Exception:  # noqa: BLE001
                front = None
        if not front or not same_app(front[0], cfg.private_app):
            return black
        img = mask_outside(img, [front[1]], geo)
    if cfg.mask_passwords and uia is not None:
        try:
            if hasattr(uia, "password_rects"):  # Windows finds every one itself
                rects = uia.password_rects((img, geo)) if getattr(uia, "knows_pictures", False) else uia.password_rects()
            else:
                rects = [e.rect for e in uia.elements_in_windows() if looks_like_password(e)]
        except Exception:  # noqa: BLE001 - cannot see where the passwords are: show nothing
            return black
        img = mask_rects(img, rects, geo)
    if hides_banks(cfg) and hasattr(uia, "bank_places"):
        try:
            img = mask_rects(img, uia.bank_places(shown), geo)
        except Exception:  # noqa: BLE001 - cannot see where they are
            return black
    return img


class MaskedScreen:
    """A Screen whose pictures go through privacy_mask: for Triple's own API agent."""

    def __init__(self, screen, cfg, uia) -> None:
        self._screen, self._cfg, self._uia = screen, cfg, uia
        self.geometry = screen.geometry

    def screenshot(self) -> Image.Image:
        return privacy_mask(self._screen.screenshot(), self.geometry, self._cfg, self._uia)

    def zoom(self, region) -> Image.Image:
        img = self._screen.zoom(region)
        g = self.geometry
        x0, y0, x1, y1 = region
        sx0, sy0 = g.to_screen(min(x0, x1), min(y0, y1))
        sx1, sy1 = g.to_screen(max(x0, x1), max(y0, y1))
        width = max(1, sx1 - sx0)
        sub = type(g)(sx0, sy0, width, max(1, sy1 - sy0), img.width / width)
        return privacy_mask(img, sub, self._cfg, self._uia)


_COM = threading.local()


def _tell_its_list(control) -> None:
    """The field of a classic list with a field (the name in a save window) changes without a word when it is not typed
    in: its window then saves under the name it had. So that window is told, as when keys are pressed."""
    import sys

    hwnd = getattr(control, "NativeWindowHandle", 0)
    if sys.platform != "win32" or not hwnd or control.ClassName not in ("Edit", "ComboBox"):
        return
    import ctypes
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32")
    user32.GetParent.restype, user32.GetParent.argtypes = w.HWND, [w.HWND]
    user32.GetDlgCtrlID.argtypes = [w.HWND]
    user32.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.c_void_p]
    combo = hwnd if control.ClassName == "ComboBox" else user32.GetParent(hwnd)
    name = ctypes.create_unicode_buffer(40)
    user32.GetClassNameW(w.HWND(combo), name, 40)
    if name.value != "ComboBox":
        return
    for what in (6, 5):  # CBN_EDITUPDATE, CBN_EDITCHANGE
        user32.SendMessageTimeoutW(user32.GetParent(combo), 0x0111, (what << 16) | (user32.GetDlgCtrlID(combo) & 0xFFFF), combo, 2, 500, None)


def _at_once(act, *args):
    """The uiautomation package sleeps half a second after every press; Triple watches the screen instead."""
    try:
        return act(*args, waitTime=0)
    except TypeError:  # a version, or a stand-in, without that argument
        return act(*args)


def _window_text(control) -> str:
    """All that stands in an older field (Notepad's), asked of its window."""
    try:
        import ctypes

        hwnd, ask = control.NativeWindowHandle, ctypes.windll.user32.SendMessageTimeoutW
        ask.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
        got = ctypes.c_size_t()
        if not hwnd or not ask(hwnd, 0x000E, 0, None, 2, 1000, ctypes.byref(got)):  # WM_GETTEXTLENGTH, SMTO_ABORTIFHUNG
            return ""
        text = ctypes.create_unicode_buffer(min(got.value, 2_000_000) + 1)
        ask(hwnd, 0x000D, len(text), ctypes.cast(text, ctypes.c_void_p), 2, 2000, ctypes.byref(got))  # WM_GETTEXT
        return text.value
    except Exception:  # noqa: BLE001 - it has no window of its own
        return ""


class _Later:
    """A control made only when it is used: most of a window's elements are only looked at."""

    def __init__(self, auto, element) -> None:
        self._auto, self._raw, self._control = auto, element, None

    def __getattr__(self, name):
        if self._control is None:
            self._control = self._auto.Control.CreateControlFromElement(self._raw)
        return getattr(self._control, name)


def _com(fn):
    """UI Automation is COM: each thread that calls it needs COM set up, and the elements it returns are
    used later on the same thread, so COM is set up once per thread and left up for the thread's life."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        init = getattr(self.auto, "UIAutomationInitializerInThread", None)
        if init is not None and getattr(_COM, "holder", None) is None:
            holder = init()
            holder.__enter__()
            _COM.holder = holder
        return fn(self, *args, **kwargs)
    return wrapper


def _user32():
    """With prototypes of its own: other packages change those of ctypes.windll.user32, which all share."""
    global _USER32
    if _USER32 is None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.restype = user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.IsWindow.argtypes = user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.IsWindowVisible.argtypes = user32.IsIconic.argtypes = [wintypes.HWND]
        user32.GetWindowRect.argtypes = user32.GetWindowRgnBox.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
        user32.IsHungAppWindow.argtypes = [wintypes.HWND]
        user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        _USER32 = user32
    return _USER32


_USER32 = None


def _hangs(hwnd: int) -> bool:
    """Its program has not looked at what Windows tells it for 5 s ("응답 없음"), or Windows shows a stand-in for it."""
    import ctypes

    user32, kind = _user32(), ctypes.create_unicode_buffer(16)
    return bool(user32.IsHungAppWindow(hwnd)) or bool(user32.GetClassNameW(hwnd, kind, 16)) and kind.value == "Ghost"


def _process_of(hwnd: int) -> int:
    from ctypes import byref, wintypes

    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(hwnd, byref(pid))
    return pid.value


def _title_of(hwnd: int) -> str:
    from ctypes import create_unicode_buffer

    text = create_unicode_buffer(_user32().GetWindowTextLengthW(hwnd) + 1)
    _user32().GetWindowTextW(hwnd, text, len(text))
    return text.value


def _of_chromium(hwnd: int) -> bool:
    """A browser, or a program made as one (Slack, Teams, VS Code, Discord)."""
    import ctypes

    kind = ctypes.create_unicode_buffer(32)
    return bool(_user32().GetClassNameW(hwnd, kind, 32)) and kind.value.startswith("Chrome_WidgetWin_")


def _wait_less(auto) -> None:
    """UI Automation waits 20 s for each answer of a program that hangs. The newer client of Windows can be told to give up sooner."""
    try:
        import comtypes.client

        inner = getattr(auto, "uiautomation", auto)
        client = getattr(inner, "_AutomationClient").instance()
        newer = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=client.UIAutomationCore.IUIAutomation2)
        newer.TransactionTimeout = 8000
        client.IUIAutomation = newer
    except Exception:  # noqa: BLE001 - an older Windows: it waits as long as before
        pass


def _top_windows() -> list[tuple[int, Rect, bool, bool, bool]]:
    """(number, place, surely hides what is behind it, very likely does, would if it were as large) of every window that Windows shows,
    the one in front first."""
    import ctypes
    from ctypes import wintypes

    user32, dwm = _user32(), ctypes.WinDLL("dwmapi")
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    left, top, wide, high = (user32.GetSystemMetrics(n) for n in (76, 77, 78, 79))  # all monitors together
    numbers: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        numbers.append(int(hwnd or 0))
        return True

    user32.EnumWindows(each, 0)
    out = []
    for hwnd in numbers:
        cloaked, r = wintypes.DWORD(), wintypes.RECT()
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            continue
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # on another desktop, or a Store app that sleeps
        if cloaked.value or dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) and not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            continue
        rect = (max(r.left, left), max(r.top, top), min(r.right, left + wide), min(r.bottom, top + high))
        if rect[2] - rect[0] < 8 or rect[3] - rect[1] < 8:
            continue
        # An ordinary maximized window hides what is behind it. One that draws itself with DirectComposition nearly always does (a browser), but
        # a terminal can be made to let the others shine through, and does not say so.
        ex = user32.GetWindowLongW(hwnd, -20)
        solid = not ex & (0x80000 | 0x20) and not user32.GetWindowRgnBox(hwnd, ctypes.byref(r))  # WS_EX_LAYERED, WS_EX_TRANSPARENT
        likely = solid and user32.GetWindowLongW(hwnd, -16) & 0x01C00000 == 0x01C00000  # WS_MAXIMIZE and WS_CAPTION
        out.append((hwnd, rect, likely and not ex & 0x200000, likely, solid))  # WS_EX_NOREDIRECTIONBITMAP
    return out


def in_sight(windows: list[tuple[int, Rect, bool]]) -> list[int]:
    """Of `windows` (number, place, hides what is behind it), the front one first, those of which any part can be seen."""
    return list(uncovered(windows))


def uncovered(windows: list[tuple[int, Rect, bool]]) -> dict[int, list[Rect]]:
    """The same with the parts of each that can be seen."""
    seen, before = {}, []
    for number, rect, hides in windows:
        parts = [rect]
        for x0, y0, x1, y1 in before:
            left = []
            for a, b, c, d in parts:
                t, u, v, w = max(a, x0), max(b, y0), min(c, x1), min(d, y1)
                left += [(a, b, c, u), (a, w, c, d), (a, u, t, w), (v, u, c, w)] if t < v and u < w else [(a, b, c, d)]
            parts = [p for p in left if p[0] < p[2] and p[1] < p[3]]
        if parts:
            seen[number] = parts
        if hides:
            before.append(rect)
    return seen


def _looks(picture, parts: list[Rect]) -> bytes:
    """What `picture` (an image and its Geometry) shows at these places of the screen, as a few bytes to compare."""
    img, geo = picture
    seen = hashlib.blake2b(digest_size=16)
    for part in parts:
        x0, y0, x1, y1 = _to_shot(geo, part)
        x0, y0, x1, y1 = max(0, x0 + 1), max(0, y0 + 1), min(img.width, x1 - 1), min(img.height, y1 - 1)  # not the edge of the next window
        if x0 < x1 and y0 < y1:
            seen.update(b"%d,%d,%d,%d:" % (x0, y0, x1, y1))
            seen.update(img.crop((x0, y0, x1, y1)).tobytes())
    return seen.digest()


@dataclass
class _Looked:
    """What one look through a window found, and how the window looked then."""
    whole: bytes  # all of its place, whatever lies on it
    open: bytes  # the parts that nothing solid lies on
    rects: list[Rect]
    at: float
    since: float  # it has looked like that
    sure: bool = False  # looked through twice: the first answer of a page that has just come may be empty


class _Aside:
    """One thread of its own for a search that must come back in time. Windows has been seen never to answer the very
    first call of a program (once on the test PC); whoever waits here then goes on, and the stuck thread is left behind."""

    def __init__(self) -> None:
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        threading.Thread(target=self._run, name="triple-uia", daemon=True).start()

    def _run(self) -> None:
        try:  # what Microsoft asks of a UI Automation client: no windows on its thread, and the multithreaded kind
            import comtypes

            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            _COM.holder = self
        except (ImportError, OSError, AttributeError):
            pass  # not on Windows, or this thread was set up by the import: _com does it
        while True:
            fn, answer = self._jobs.get()
            try:
                answer.put((True, fn()))
            except Exception as exc:  # noqa: BLE001 - handed to the one who asked
                answer.put((False, exc))

    def ask(self, fn, seconds: float):
        answer: queue.SimpleQueue = queue.SimpleQueue()
        self._jobs.put((fn, answer))
        try:
            ok, got = answer.get(timeout=seconds)
        except queue.Empty:
            raise TimeoutError("Windows did not answer") from None
        if not ok:
            raise got
        return got


class WindowsUIA:
    """The real backend, on Windows with the `uiautomation` package."""

    def __init__(self, max_elements: int = 800, max_depth: int = 30, auto=None) -> None:
        self._on_windows = auto is None and sys.platform == "win32"
        if auto is None:
            import uiautomation as auto

        self.auto = auto
        if self._on_windows:
            _wait_less(auto)
        self.max_elements, self.max_depth = max_elements, max_depth
        self._nameless: set[int] = set()  # windows whose names never came
        self._named: set[int] = set()  # windows whose names came only when asked for

    target: int = 0  # the window worked in while the user uses another one (background mode)

    def _front_number(self) -> int:
        """The window of _front() from Windows itself, which takes no time (UI Automation: 2 ms, and some actions ask 15 times); 0: not known."""
        if not self._on_windows:
            return 0
        user32 = _user32()
        if self.target and not user32.IsWindow(self.target):
            raise RuntimeError("the window Triple was working in is gone")
        hwnd = self.target or user32.GetForegroundWindow()
        return int(user32.GetAncestor(hwnd, 2) or hwnd or 0) if hwnd else 0  # GA_ROOT

    def not_responding(self, point: tuple[int, int] | None = None) -> str:
        """The title of the window in front (or at `point` of the screen) when its program hangs, else "". It takes no time."""
        if not self._on_windows:
            return ""
        import ctypes
        from ctypes import wintypes

        user32 = _user32()
        hwnd = int(user32.WindowFromPoint(wintypes.POINT(*map(int, point))) or 0) if point else self._front_number()
        hwnd = int(user32.GetAncestor(hwnd, 2) or hwnd) if hwnd else 0
        if not hwnd or not _hangs(hwnd):
            return ""
        title = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(hwnd, title, 200)
        return re.sub(r"\s*\((?:응답 없음|Not Responding)\)$", "", title.value) or "the program"

    def front_places(self) -> list[Rect]:
        """Where the program in front is on the screen: its window, and what it opened outside of it (a menu, a small window)."""
        front = self._front_number()
        if not front:
            return []
        from ctypes import byref, wintypes

        def owner(hwnd: int) -> int:
            pid = wintypes.DWORD()
            _user32().GetWindowThreadProcessId(hwnd, byref(pid))
            return pid.value

        mine = owner(front)
        found = []
        for hwnd, rect, *_ in _top_windows():
            if hwnd == front or owner(hwnd) == mine:
                found.append(rect)
            if hwnd == front:
                return found
        return []

    @_com
    def bank_places(self, shown=()) -> list[Rect]:
        """Where a window of a bank, or one that belongs to it, can be seen; without those of `shown` (numbers of windows)."""
        if not self._on_windows:
            return []
        from .safety import is_a_bank
        from .workapps import exe_of

        user32, found, banks = _user32(), [], {}

        def bank(hwnd: int) -> bool:
            if hwnd not in banks:
                banks[hwnd] = is_a_bank(exe_of(self._process_path(_process_of(hwnd))), _title_of(hwnd))
            return banks[hwnd]

        for hwnd, parts in uncovered([w[:3] for w in _top_windows()]).items():
            these = {hwnd, int(user32.GetAncestor(hwnd, 3) or hwnd)}  # GA_ROOTOWNER: a question of the bank's program is the bank's too
            if not these & set(shown) and any(bank(n) for n in these):
                found += parts
        self.banks_hidden = bool(found)
        return found

    banks_hidden = False  # was there one in the last picture?

    def front_exe(self) -> str:
        """The program of the window in front."""
        hwnd = self._front_number()
        if not hwnd:
            front = self.foreground_app()
            return front[0] if front else ""
        from ctypes import byref, wintypes

        pid = wintypes.DWORD()
        _user32().GetWindowThreadProcessId(hwnd, byref(pid))
        return self._process_path(pid.value)

    def _front(self):
        """The window in front, or the one chosen to work in behind it."""
        if self.target:
            try:
                control = self.auto.ControlFromHandle(self.target)
                if control and control.Exists(0, 0):
                    return control
            except Exception:  # noqa: BLE001 - it was closed
                pass
            raise RuntimeError("the window Triple was working in is gone")
        for _ in range(30):  # while one window gives way to another, Windows names none for a moment
            if (control := self.auto.GetForegroundControl()) is not None:
                return control
            time.sleep(0.01)
        return None

    @_com
    def texts_on_screen(self, skip=("claude.exe", "pythonw.exe", "python.exe")) -> list[str]:
        """The names of everything in the visible windows, but not in the chat with Claude, where the words
        being waited for are written too."""
        found, said = [], {}
        for which, program, get in self._open_windows(30):
            try:
                if re.split(r"[\\/]", self._process_path(program()))[-1].lower() in skip:
                    continue
                win = get()
                rows = self._all_at_once(win, 3000) if win is not None else None
                if rows is None:
                    raise OSError("no answer")
                said[which] = [e.name for e in rows if e.name and not e.hidden and not looks_like_password(e)]
            except Exception:  # noqa: BLE001 - it does not answer now: what it said last, or its words would seem to have come up when it does again
                said[which] = self._said.get(which, [])
            found += said[which]
        self._said = said
        return found

    _said: dict = {}

    def _open_windows(self, most: int) -> list[tuple]:
        """(which, its program's number when asked, its control when asked) of each window in sight, the front one first. Windows lists them: UI Automation's own list
        waits for one program after the other, and one that does not answer (a browser that is just starting) ended the whole look."""
        if self._on_windows:
            return [(n, functools.partial(_process_of, n), lambda n=n: None if _hangs(n) else self.auto.ControlFromHandle(n)) for n, *_ in _top_windows()[:most]]
        return [(i, lambda w=w: w.ProcessId, lambda w=w: w) for i, w in enumerate(self.auto.GetRootControl().GetChildren()[:most]) if not w.IsOffscreen]

    def _element(self, control) -> Element | None:
        try:
            r = control.BoundingRectangle
            rect = (r.left, r.top, r.right, r.bottom)
            if rect[2] <= rect[0] or rect[3] <= rect[1]:
                return None
            is_password = bool(getattr(control, "IsPassword", False))
            kind = control.ControlTypeName or ""
            if kind.endswith("Control") and len(kind) > 7:
                kind = kind[:-7]  # "EditControl" -> "Edit": the names Triple's rules use
            return Element(control.Name or "", kind, rect, is_password, control)
        except Exception:  # noqa: BLE001 - elements vanish while walking
            return None

    def _core(self):
        """UI Automation itself, under the uiautomation package (which does not export it at its top)."""
        inner = getattr(self.auto, "uiautomation", self.auto)
        return getattr(inner, "_AutomationClient").instance().IUIAutomation

    @_com
    def elements_named(self, *texts: str, limit: int = 4000) -> list[Element] | None:
        """Those whose name contains one of `texts`: Windows looks, only they come over. None when it cannot say."""
        root = self._front()
        return self._all_at_once(root, limit, texts) if root is not None else None

    def _all_at_once(self, root, limit: int, named: tuple[str, ...] = (), states: bool = False,
                     kinds: tuple[str, ...] = (), in_sight: bool = False, words: bool = False) -> list[Element] | None:
        """Every element under `root` with its name, kind and place in ONE call to the app (a walk asks the app
        five times per element). None when this Windows or this app cannot."""
        try:
            auto = self.auto
            core = self._core()
            ids = auto.PropertyId
            want = core.CreateCacheRequest()
            wanted = [ids.NameProperty, ids.ControlTypeProperty, ids.BoundingRectangleProperty, ids.IsPasswordProperty,
                      ids.IsOffscreenProperty, ids.IsEnabledProperty, ids.IsKeyboardFocusableProperty]
            edits = getattr(ids, "IsTextEditPatternAvailableProperty", 0)
            wanted += [edits] if edits else []
            if words:  # to be read only: a long page has thousands of them
                wanted, edits = wanted[:4], 0
            if states:
                wanted += [ids.ValueValueProperty, ids.ToggleToggleStateProperty, ids.SelectionItemIsSelectedProperty]
            for pid in wanted:
                want.AddProperty(pid)
            which = None
            for text in named:
                one = core.CreatePropertyConditionEx(ids.NameProperty, text, 3)  # IgnoreCase | MatchSubstring
                which = one if which is None else core.CreateOrCondition(which, one)
            for kind in kinds:
                one = core.CreatePropertyCondition(ids.ControlTypeProperty, getattr(auto.ControlType, kind + "Control"))
                which = one if which is None else core.CreateOrCondition(which, one)
            if in_sight:  # a page of a thousand links has twenty on the screen: only they come over
                which = core.CreatePropertyCondition(ids.IsOffscreenProperty, False)
            which = which or core.CreateTrueCondition()
            found = root.Element.FindAllBuildCache(7, which, want)  # TreeScope_Subtree
            names = auto.ControlTypeNames
            out: list[Element] = []
            for i in range(found.Length):
                e = found.GetElement(i)
                r = e.CachedBoundingRectangle
                rect = (r.left, r.top, r.right, r.bottom)
                if rect[2] <= rect[0] or rect[3] <= rect[1]:
                    continue
                kind = names.get(e.CachedControlType, "")
                kind = kind[:-7] if kind.endswith("Control") else kind
                if kind == "Group" and edits and e.CachedIsKeyboardFocusable and e.GetCachedPropertyValue(edits):
                    kind = "Edit"  # a part of a page that is written in (mail, notes) and does not call itself a field
                out.append(Element(e.CachedName or "", kind, rect, bool(e.CachedIsPassword), _Later(auto, e),
                                   hidden=not words and bool(e.CachedIsOffscreen), enabled=words or bool(e.CachedIsEnabled),
                                   state=self._state(e, kind, ids) if states else ""))
                if len(out) >= limit:
                    break
            return out
        except Exception as exc:  # noqa: BLE001 - walk instead
            self.last_quick_error = f"{type(exc).__name__}: {exc}"
            return None

    @staticmethod
    def _state(e, kind: str, ids) -> str:
        """"on" or "off", or the words in a field: what a picture would be taken for."""
        try:
            if kind in ("CheckBox", "Button"):
                on = e.GetCachedPropertyValueEx(ids.ToggleToggleStateProperty, True)
                return ("off", "on", "partly on")[on] if isinstance(on, int) and 0 <= on < 3 else ""
            if kind in ("ListItem", "DataItem"):
                return "chosen" if e.GetCachedPropertyValueEx(ids.SelectionItemIsSelectedProperty, True) is True else ""
            if kind in ("RadioButton", "TabItem"):
                return {True: "on", False: "off"}.get(e.GetCachedPropertyValueEx(ids.SelectionItemIsSelectedProperty, True), "")
            if kind in ("Edit", "ComboBox", "Spinner", "Slider") and not e.CachedIsPassword:
                said = e.GetCachedPropertyValueEx(ids.ValueValueProperty, True)
                return " ".join(said.split()) if isinstance(said, str) else ""
        except Exception:  # noqa: BLE001 - it does not tell
            pass
        return ""

    @_com
    def elements_in_foreground(self, max_elements: int | None = None, budget_s: float | None = None,
                               states: bool = False) -> list[Element]:
        """Elements of the window in front (with `states` only those in sight, and what each holds). A search by name
        looks further (File Explorer's folder tree and ribbon alone pass 800 before its file list), within a time budget."""
        limit = max_elements or self.max_elements
        deadline = time.monotonic() + budget_s if budget_s else None
        root = self._front()
        quick = self._all_at_once(root, limit, states=states, in_sight=states) if root is not None else None
        if quick:
            return quick
        found: list[Element] = []
        for control, _depth in self.auto.WalkControl(root, includeTop=True, maxDepth=self.max_depth):
            el = self._element(control)
            if el is not None:
                found.append(el)
            if len(found) >= limit or (deadline is not None and time.monotonic() > deadline):
                break
        return found

    def _find_item(self, pattern, name: str):
        """ItemContainer's FindItemByProperty from the start of the list. The uiautomation wrapper wants a
        start element; the COM call takes NULL for "from the beginning", so call that directly."""
        auto = self.auto
        raw = getattr(pattern, "pattern", None)
        if raw is not None:
            try:
                ele = raw.FindItemByProperty(None, auto.PropertyId.NameProperty, name)
                if ele:
                    return auto.Control.CreateControlFromElement(ele)
            except Exception:  # noqa: BLE001 - try the wrapper
                pass
        try:
            return pattern.FindItemByProperty(None, auto.PropertyId.NameProperty, name)
        except Exception:  # noqa: BLE001
            return None

    def _items_containing(self, pattern, want: str, deadline: float, limit: int = 8) -> list:
        """Walk a list's items from the start (FindItemByProperty with no property: the next item, virtualized
        ones included) and keep those whose name contains `want`."""
        import time

        auto = self.auto
        raw = getattr(pattern, "pattern", None)
        if raw is None:
            return []
        try:  # "no property": an empty VARIANT (comtypes does not turn None into one here)
            from comtypes.automation import VARIANT

            empty = VARIANT()
        except Exception:  # noqa: BLE001
            empty = None
        found, prev = [], None
        while time.monotonic() < deadline and len(found) < limit:
            try:
                ele = raw.FindItemByProperty(prev, 0, empty)
            except Exception as exc:  # noqa: BLE001 - this list cannot be walked this way
                self.last_list_error = f"{type(exc).__name__}: {exc}"
                break
            if not ele:
                break
            try:
                if want in (ele.CurrentName or "").casefold():
                    found.append(auto.Control.CreateControlFromElement(ele))
            except Exception:  # noqa: BLE001 - an item that went away
                pass
            prev = ele
        return found

    @_com
    def find_in_lists(self, name: str, max_lists: int = 20, partial_budget_s: float = 2.0) -> list[Element]:
        """An item by its exact name inside the lists, trees and grids of the window in front, even when it
        is off screen (Windows lists expose only the items shown): found through the list itself, brought
        into being and scrolled into view, as a person would scroll to it."""
        auto = self.auto
        root = self._front()
        import time

        found: list[Element] = []
        patterns = []
        containers = 0
        lists = ("List", "Tree", "DataGrid", "Table")
        quick = self._all_at_once(root, 1000, kinds=lists) if root is not None else None
        controls = ((e.handle, 0) for e in quick) if quick is not None else \
            auto.WalkControl(root, includeTop=True, maxDepth=self.max_depth)
        for control, _depth in controls:
            try:
                if control.ControlTypeName not in ("ListControl", "TreeControl", "DataGridControl", "TableControl"):
                    continue
                if self._of_a_page(control):  # all of it is there already: nothing more to find by scrolling
                    continue
                # GetPattern by id: the uiautomation release in use has no GetItemContainerPattern helper
                pattern = control.GetPattern(auto.PatternId.ItemContainerPattern)
            except Exception:  # noqa: BLE001 - no such pattern on this control
                continue
            if pattern is None:
                continue
            containers += 1
            patterns.append(pattern)
            item = self._find_item(pattern, name)
            if item:
                for pid, act in ((auto.PatternId.VirtualizedItemPattern, "Realize"),
                                 (auto.PatternId.ScrollItemPattern, "ScrollIntoView")):
                    try:
                        p = item.GetPattern(pid)
                        if p is not None:
                            _at_once(getattr(p, act))
                    except Exception:  # noqa: BLE001 - already realized, or not scrollable
                        pass
                el = self._element(item)
                if el is not None:
                    found.append(el)
            if containers >= max_lists:
                break
        if not found and patterns:  # no exact name: a part of one ("Use" for "Users"), within a time budget
            deadline = time.monotonic() + partial_budget_s
            want = name.strip().casefold()
            for pattern in patterns:
                for item in self._items_containing(pattern, want, deadline):
                    try:
                        p = item.GetPattern(auto.PatternId.VirtualizedItemPattern)
                        if p is not None:
                            _at_once(p.Realize)
                    except Exception:  # noqa: BLE001 - already realized
                        pass
                    el = self._element(item)
                    if el is not None:
                        found.append(el)
                if time.monotonic() > deadline:
                    break
            if len(found) == 1:  # one clear match: bring it into view, as for an exact name
                try:
                    p = found[0].handle.GetPattern(auto.PatternId.ScrollItemPattern)
                    if p is not None:
                        _at_once(p.ScrollIntoView)
                        el = self._element(found[0].handle)
                        if el is not None:
                            found = [el]
                except Exception:  # noqa: BLE001 - not scrollable
                    pass
        return found

    LOOK_S = (5.0, 10.0)  # the first try, and one more on a new thread
    _aside = None

    knows_pictures = True

    def password_rects(self, picture=None) -> list[Rect]:
        """See _find_passwords; TimeoutError when Windows does not answer (privacy_mask then shows nothing)."""
        find = functools.partial(self._find_passwords, picture=picture) if picture is not None else self._find_passwords
        for seconds in self.LOOK_S:
            aside = self._aside = self._aside or _Aside()
            try:
                return aside.ask(find, seconds)
            except TimeoutError:
                if self._aside is aside:
                    self._aside = None
        raise TimeoutError("Windows did not say where the password fields are")

    @_com
    def _find_passwords(self, max_windows: int = 10, picture=None) -> list[Rect]:
        """Every password field (flagged, or a text field labelled like one) in the visible windows, found
        by UI Automation itself (FindAll): no cap on how many elements a window has, unlike a walk.

        `picture`: the image to be masked and its Geometry. A window takes up to 0.1 s to be looked through, so one that looks in it exactly
        as it did then has its fields where they were: the same picture with the same places blacked out shows nothing new."""
        everywhere: list[Rect] = []
        known, self._looked = self._looked, {}
        view = (picture[1], picture[0].size) if picture is not None else None
        pictured, self._pictured = self._pictured, {}
        spare = time.monotonic() + self.AGAIN_S
        for n, (key, window, behind, *shown) in enumerate(self._seen_windows(max_windows)):
            for other in [k for k in pictured if k[0] == key and k[1] != view][-4:]:  # a zoomed picture has its own
                self._pictured[other] = pictured[other]
            now = time.monotonic()
            if behind and now - known.get(key, (-self.BEHIND_S,))[0] < self.BEHIND_S:
                self._looked[key] = known[key]
                everywhere += known[key][1]
                continue
            if self._on_windows and _hangs(key[0]):  # it cannot say where they are: where they were, else nothing of it is shown
                self._looked[key] = known.get(key) or (now - self.BEHIND_S, [key[1]])
                everywhere += self._looked[key][1]
                continue
            was, looks = pictured.get((key, view)), None
            if picture is not None:
                whole = _looks(picture, [key[1]])
                parts = shown[0] if shown else [key[1]]
                looks = (whole, _looks(picture, parts) if parts != [key[1]] and len(parts) <= 24 else whole)
                if was is not None and self._may_reuse(was, looks, now, n == 0, spare):
                    self._pictured[key, view] = was
                    self._looked[key] = known.get(key) or (was.at, was.rects)
                    everywhere += was.rects
                    continue
            rects = self._passwords_on(key[0], (shown[0] if shown else None) or [key[1]], window) if self._on_windows else self._passwords_in(window)
            if rects is None:
                continue
            self._looked[key] = (now, rects)
            if looks:
                same = was is not None and was.open == looks[1] and was.rects == rects
                since = was.since if same else now
                self._pictured[key, view] = _Looked(*looks, rects, now, since, same and now - since >= self.SURE_S)
            everywhere += rects
        return everywhere

    def _may_reuse(self, was: _Looked, looks: tuple[bytes, bytes], now: float, front: bool, spare: float) -> bool:
        """Is what was found in a window still good? Whatever is only to be looked at once more waits its turn: a picture never
        waits for all the windows of a full desktop."""
        age, wait = now - was.at, now >= spare
        if was.whole == looks[0]:
            return was.sure and (age < self.KEPT_S or wait) or not was.sure and not front and wait
        return not front and was.open == looks[1] and (age < self.BEHIND_S or age < self.KEPT_S and wait)

    WAKE_S = 1.5
    _woken: frozenset = frozenset()  # browser windows that have said what is on their page

    def _passwords_on(self, hwnd: int, parts: list[Rect], window) -> list[Rect] | None:
        """A browser makes the names and fields of a page only for somebody who asks, and the first to ask gets an answer without them (12 of 12
        times; all had them 30 ms later): asked again until the page tells."""
        if not _of_chromium(hwnd):
            return self._passwords_in(window)
        self.catch_up(hwnd, parts)
        rects, begun = self._passwords_in(window), time.monotonic()
        while rects is not None and hwnd not in self._woken:
            time.sleep(0.03)
            try:
                told = self._page_tells(window())
            except Exception:  # noqa: BLE001 - it is changing
                told = False
            rects, waited = self._passwords_in(window), time.monotonic() - begun
            if told or waited > (0.2 if told is None else self.WAKE_S):  # None: no page at all (a menu of the browser)
                self._woken = self._woken | {hwnd}
        return rects

    @_com
    def catch_up(self, hwnd: int = 0, parts: list[Rect] | None = None) -> None:
        """Places on a page come up to half a second late once it was scrolled (Chrome and Edge: what they told was off by the whole way, and
        the black box over a password with it). Asked what is at a point of it, a browser tells them all before it answers; that takes 3 ms.
        `hwnd`: this window, the one in front otherwise; `parts`: where it can be seen."""
        if not self._on_windows:
            return
        import ctypes
        from ctypes import wintypes

        try:
            hwnd, r = hwnd or _user32().GetForegroundWindow() or 0, wintypes.RECT()
            if not hwnd or not _of_chromium(hwnd) or not parts and not _user32().GetWindowRect(hwnd, ctypes.byref(r)):
                return
            x0, y0, x1, y1 = max(parts or [(r.left, r.top, r.right, r.bottom)], key=lambda p: (p[2] - p[0]) * (p[3] - p[1]))
            self.element_at((x0 + x1) // 2, (y0 + y1) // 2)
        except Exception:  # noqa: BLE001 - it went away
            pass

    def _passwords_in(self, window) -> list[Rect] | None:
        """Where the password fields of one window are; None when it went away."""
        auto, core = self.auto, self._core()
        cond = core.CreateOrCondition(
            core.CreatePropertyCondition(auto.PropertyId.IsPasswordProperty, True),
            core.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, auto.ControlType.EditControl))
        want = core.CreateCacheRequest()
        for pid in (auto.PropertyId.NameProperty, auto.PropertyId.ControlTypeProperty, auto.PropertyId.BoundingRectangleProperty,
                    auto.PropertyId.IsPasswordProperty):
            want.AddProperty(pid)
        try:
            found = window().FindAllBuildCache(4, cond, want)  # TreeScope_Descendants
        except Exception:  # noqa: BLE001 - a window that went away
            return None
        rects: list[Rect] = []
        for i in range(found.Length):
            e = found.GetElement(i)
            r = e.CachedBoundingRectangle
            rect = (r.left, r.top, r.right, r.bottom)
            kind = "Edit" if e.CachedControlType == auto.ControlType.EditControl else ""
            if rect[2] > rect[0] and rect[3] > rect[1] and looks_like_password(Element(e.CachedName or "", kind, rect, bool(e.CachedIsPassword))):
                rects.append(rect)
        return rects

    AGAIN_S = 0.15  # so long one picture may take to look once more through windows that look as they did
    SURE_S = 1.0
    KEPT_S = 60.0
    _pictured: dict = {}
    BEHIND_S = 10.0  # a window behind a maximized one is looked through again only after so long
    _looked: dict = {}

    def _seen_windows(self, most: int) -> list[tuple]:
        """(which, what gives its element, is it most likely hidden, the parts nothing solid lies on) of each window that may be in sight. Windows itself knows them at once
        (UI Automation takes 30 ms to list them), and also which are behind a maximized one."""
        if self._on_windows:
            get, windows = self._core().ElementFromHandle, _top_windows()
            maybe, likely, parts = (uncovered([(w[0], w[1], w[n]) for w in windows]) for n in (2, 3, 4))
            return [((number, rect), functools.partial(get, number), number not in likely, parts.get(number, [])) for number, rect, *_ in windows if number in maybe]
        seen = []
        for win in self.auto.GetRootControl().GetChildren()[:most * 3]:
            try:
                if not win.IsOffscreen:
                    seen.append((len(seen), lambda w=win: w.Element, False))
            except Exception:  # noqa: BLE001 - a window that went away
                continue
        return seen[:most]

    @_com
    def elements_in_windows(self, max_windows: int = 10, per_window: int = 300) -> list[Element]:
        """Elements of every visible top-level window (password fields anywhere on screen)."""
        found: list[Element] = []
        for win in self.auto.GetRootControl().GetChildren()[:max_windows * 3]:
            try:
                if win.IsOffscreen:
                    continue
            except Exception:  # noqa: BLE001
                continue
            count = 0
            for control, _depth in self.auto.WalkControl(win, includeTop=True, maxDepth=self.max_depth):
                el = self._element(control)
                if el is not None:
                    found.append(el)
                    count += 1
                if count >= per_window:
                    break
            max_windows -= 1
            if max_windows <= 0:
                break
        return found

    def _process_path(self, pid: int) -> str:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        try:
            buf = ctypes.create_unicode_buffer(260)
            size = wintypes.DWORD(260)
            return buf.value if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) else ""
        finally:
            kernel32.CloseHandle(handle)

    @_com
    def foreground_app(self) -> tuple[str, Rect] | None:
        win = self._front()
        try:
            top = win.GetTopLevelControl() or win
            r = top.BoundingRectangle
            return self._process_path(top.ProcessId), (r.left, r.top, r.right, r.bottom)
        except Exception:  # noqa: BLE001
            return None

    @_com
    def set_value(self, element: Element, text: str) -> bool:
        try:
            _at_once(element.handle.GetValuePattern().SetValue, text)
            _tell_its_list(element.handle)
            return True
        except Exception:  # noqa: BLE001
            return False

    @_com
    def describe_at(self, x: int, y: int) -> Element | None:
        """The element at a screen point, with the title of its window (for learning by being shown)."""
        return self._described(self.auto.ControlFromPoint(x, y))

    _PRESSES = ("Button", "SplitButton", "MenuItem", "Hyperlink")

    @_com
    def pressed_at(self, x: int, y: int) -> Element | None:
        """What a click at a point presses: the button around an icon or a word, else what is there."""
        return self._once_named(lambda: self._pressed_now(x, y), always=False)

    def _pressed_now(self, x: int, y: int) -> Element | None:
        control = self.auto.ControlFromPoint(x, y)
        first = self._described(control)
        at = first
        for _ in range(5):
            if at is None or (at.kind in self._PRESSES and at.name.strip()):
                break
            control = control.GetParentControl()
            at = self._element(control) if control else None
        return at if at is not None and at.kind in self._PRESSES and at.name.strip() else first

    @_com
    def describe_focused(self) -> Element | None:
        """The element that has the keyboard focus, with the title of its window.

        Browsers and the programs built like them (VS Code, chat programs) make their names only once somebody asks:
        the first answer is a pane without a name, and the field itself comes up to 0.1 s later. Taken as it is, a
        password field would pass for no field at all. A window that has no names to give is waited for only once."""
        return self._once_named(lambda: self._described(self.auto.GetFocusedControl()))

    def _once_named(self, ask, always: bool = True) -> Element | None:
        """What `ask` finds, after the names of the window are there. `always`: also in a window that gave names before."""
        el, window = ask(), self._front_number()
        if self._says_what(el) or window in self._nameless or not always and window in self._named:
            return el
        until = time.monotonic() + self.NAMES_COME
        while time.monotonic() < until:
            time.sleep(.03)
            now = ask()
            if self._says_what(now):
                self._named.add(window)
                return now
            el = now or el
        self._nameless.add(window)
        return el

    NAMES_COME = .6

    @staticmethod
    def _says_what(el: Element | None) -> bool:
        return el is not None and (bool(el.name.strip()) or el.kind not in ("Pane", "Window", "Custom", "Group", "Document"))

    def _described(self, control) -> Element | None:
        import os

        el = self._element(control)
        if el is not None:
            try:
                el.window = (control.GetTopLevelControl() or control).Name or ""
                el.own = control.ProcessId == os.getpid()
            except Exception:  # noqa: BLE001 - the element alone is enough
                pass
        return el

    @_com
    def foreground_title(self) -> str:
        """The title of the window in front ("" when there is none)."""
        hwnd = self._front_number()
        if hwnd:
            from ctypes import create_unicode_buffer

            text = create_unicode_buffer(_user32().GetWindowTextLengthW(hwnd) + 1)
            _user32().GetWindowTextW(hwnd, text, len(text))
            if text.value:
                return text.value
        control = self._front()
        return ((control.GetTopLevelControl() or control).Name or "") if control else ""

    @_com
    def foreground_handle(self) -> int:
        hwnd = self._front_number()
        if hwnd:
            return hwnd
        control = self._front()
        return int((control.GetTopLevelControl() or control).NativeWindowHandle)

    @_com
    def text_in_front(self, most: int = 12000) -> list | str:
        """Everything written in the window in front, also what is further down: a document's own text, else the pieces (name, kind, place)."""
        root = self._front()
        paper = self._paper(root)
        if paper is not None and self._of_a_page(paper.handle):
            found = self._all_at_once(paper.handle, most, kinds=("Text", "Hyperlink", "ListItem", "DataItem", "HeaderItem"), words=True) or []
        else:
            fields = [paper] if paper is not None else []
            if not fields:  # the large field of an editor
                window = root.BoundingRectangle
                large = 0.25 * max(1, (window.right - window.left) * (window.bottom - window.top))
                fields = [e for e in self._all_at_once(root, 200, kinds=("Edit",)) or []
                          if not e.hidden and not e.is_password and (e.rect[2] - e.rect[0]) * (e.rect[3] - e.rect[1]) > large]
            for e in fields:
                text = self.value_of(e)
                if text and text.strip():
                    return text
            found = self._all_at_once(root, most, kinds=("Text", "ListItem", "DataItem", "TreeItem", "HeaderItem"), words=True) or []
        return [(e.name, e.kind, e.rect) for e in found if not e.is_password]

    def _paper(self, root) -> Element | None:
        """The largest document in sight. The first one that comes is it when it fills more than half of the window; looking for all of them takes as
        long as a page is long."""
        def size(r) -> int:
            return (r[2] - r[0]) * (r[3] - r[1])

        try:
            core, auto = self._core(), self.auto
            e = root.Element.FindFirst(4, core.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, auto.ControlType.DocumentControl))
            r, w = e.CurrentBoundingRectangle, root.BoundingRectangle
            rect = (r.left, r.top, r.right, r.bottom)
            if 2 * size(rect) > size((w.left, w.top, w.right, w.bottom)) and not e.CurrentIsOffscreen and not e.CurrentIsPassword:
                return Element(e.CurrentName or "", "Document", rect, handle=_Later(auto, e))
        except Exception:  # noqa: BLE001 - there is none, or it does not tell: all of them
            pass
        papers = [e for e in self._all_at_once(root, 60, kinds=("Document",)) or [] if not e.hidden and not e.is_password]
        return max(papers, key=lambda e: size(e.rect), default=None)

    @_com
    def text_before_caret(self, length: int) -> str | None:
        """The `length` characters before the cursor in the field with the focus (None: selected text, or unknown)."""
        control = self.auto.GetFocusedControl()
        if control.ClassName == "Edit" and control.NativeWindowHandle:  # the classic field tells no caret as a range
            packed = self.auto.SendMessage(control.NativeWindowHandle, 0x00B0, 0, 0) & 0xFFFFFFFF  # EM_GETSEL
            start, end = packed & 0xFFFF, packed >> 16
            value = control.GetValuePattern().Value
            if start != end or len(value) >= 0xFFFF:
                return None
            return value[:end].replace("\r\n", "\n")[-length:]
        selected = control.GetTextPattern().GetSelection()
        if len(selected) != 1 or selected[0].GetText(-1):
            return None
        r = selected[0]
        r.MoveEndpointByUnit(self.auto.TextPatternRangeEndpoint.Start, self.auto.TextUnit.Character, -length, waitTime=0)
        return r.GetText(-1).replace("\r\n", "\n").replace("\r", "\n")

    @_com
    def selected_text(self) -> str:
        """The text marked in the field or page with the focus ("" when there is none or it does not tell)."""
        control = self.auto.GetFocusedControl()
        if control is None or control.IsPassword:
            return ""
        if control.ClassName == "Edit" and control.NativeWindowHandle:
            packed = self.auto.SendMessage(control.NativeWindowHandle, 0x00B0, 0, 0) & 0xFFFFFFFF  # EM_GETSEL
            return control.GetValuePattern().Value[packed & 0xFFFF:packed >> 16]
        for _ in range(4):  # a page tells through the document around the part with the focus
            if control is None:
                break
            try:
                parts = [r.GetText(-1) for r in control.GetTextPattern().GetSelection()]
                if any(parts):
                    return "\n".join(p for p in parts if p)
            except Exception:  # noqa: BLE001 - this one has no text: the one around it may
                pass
            control = control.GetParentControl()
        return ""

    @_com
    def value_of(self, element: Element) -> str | None:
        """What a text field holds now (None when it cannot be read)."""
        c = element.handle
        try:
            value = c.GetPattern(self.auto.PatternId.ValuePattern).Value
            if len(value or "") >= 4095:  # Windows gives no more of the older fields this way
                value = max(value, _window_text(c), key=len)
            if value or not self._of_a_page(c):
                return value
        except Exception:  # noqa: BLE001 - a document: its text instead
            pass
        try:
            return c.GetPattern(self.auto.PatternId.TextPattern).DocumentRange.GetText(-1)
        except Exception:  # noqa: BLE001
            return None

    @_com
    def element_at(self, x: int, y: int) -> Element | None:
        return self._element(self.auto.ControlFromPoint(x, y))

    @_com
    def unfolds_a_list(self, el: Element) -> bool:
        """The arrow of a drop-down list: Windows calls it like the button it stands beside ("열기" in the box where a file is chosen)."""
        try:
            return el.handle.GetParentControl().ControlType == self.auto.ControlType.ComboBoxControl
        except Exception:  # noqa: BLE001 - it does not say
            return False

    @_com
    def leads_to(self, element: Element) -> str:
        """Where a link goes ("" when it is not one, or does not say)."""
        if element.kind != "Hyperlink":
            return ""
        try:
            return str(element.handle.GetValuePattern().Value or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def _of_a_page(self, control) -> bool:
        """Of a web page (a browser's, or a program made as one: Slack, Teams, Notion)."""
        try:
            return control.GetPropertyValue(self.auto.PropertyId.FrameworkIdProperty) in ("Chrome", "Gecko")
        except Exception:  # noqa: BLE001 - not known
            return False

    @_com
    def is_a_page(self, element: Element) -> bool:
        """A web page, in a browser or in a program made as one."""
        return self._of_a_page(element.handle)

    @_com
    def called_in_code(self, element: Element) -> str:
        """What the program or the page calls an element in its own code: its id, its class and its description."""
        c, pid = element.handle, self.auto.PropertyId
        names = [str(c.GetPropertyValue(p) or "") for p in (pid.AutomationIdProperty, pid.ClassNameProperty, pid.HelpTextProperty)]
        for child in c.GetChildren()[:3]:  # the picture in it
            names += [str(child.GetPropertyValue(p) or "") for p in (pid.AutomationIdProperty, pid.ClassNameProperty, pid.NameProperty)]
        return " ".join(n for n in names if n)[:400]

    @_com
    def with_access_key(self, letter: str) -> list[Element]:
        """The buttons and links of the window in front that alt and this letter press."""
        auto, core, root = self.auto, self._core(), self._front()
        if root is None:
            return []
        want = core.CreateCacheRequest()
        for pid in (auto.PropertyId.NameProperty, auto.PropertyId.ControlTypeProperty, auto.PropertyId.BoundingRectangleProperty, auto.PropertyId.AccessKeyProperty):
            want.AddProperty(pid)
        kinds = {auto.ControlType.ButtonControl: "Button", auto.ControlType.HyperlinkControl: "Hyperlink", auto.ControlType.SplitButtonControl: "SplitButton", auto.ControlType.MenuItemControl: "MenuItem"}
        cond = None
        for kind in kinds:
            one = core.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, kind)
            cond = one if cond is None else core.CreateOrCondition(cond, one)
        found, out = root.Element.FindAllBuildCache(4, cond, want), []  # TreeScope_Descendants
        for i in range(found.Length):
            e = found.GetElement(i)
            key = str(e.GetCachedPropertyValue(auto.PropertyId.AccessKeyProperty) or "")
            if key and key.replace(" ", "").rsplit("+", 1)[-1].casefold() == letter.casefold():
                r = e.CachedBoundingRectangle
                out.append(Element(e.CachedName or "", kinds.get(e.CachedControlType, "Button"), (r.left, r.top, r.right, r.bottom)))
        return out

    @_com
    def only_typed(self, element: Element) -> bool:
        """A part of a page that is edited in place (mail, chat, notes): words put there any other way are shown,
        but its page never hears of them, and the mail goes out empty."""
        try:
            return self._of_a_page(element.handle) and "multiline=true" in str(
                element.handle.GetPropertyValue(self.auto.PropertyId.AriaPropertiesProperty))
        except Exception:  # noqa: BLE001 - not known
            return False

    @_com
    def after_set(self, element: Element, text: str, before: str | None) -> str:
        """What became of words that were put into a field of a page: "" (it has them); "shown" (they stand in the page
        itself, as in a part that is edited in place, and the page has not heard of them); "not" (a date, or a field
        that believes only keys)."""
        def plain(words) -> str:
            return " ".join(str(words or "").split())

        c = element.handle
        want, was = plain(text), plain(before)
        day = re.compile(r"\d{4}[-./]\d{1,2}(?:[-./]\d{1,2})?(?:[T ]\d{1,2}:\d{2}(?::\d{2})?)?|\d{1,2}:\d{2}(?::\d{2})?")
        if not self._of_a_page(c):
            return ""
        if want == was:
            if day.fullmatch(want):  # what a date field showed can be from before the last change
                threading.Event().wait(0.1)
            if not day.fullmatch(want) or plain(self.value_of(element)) == want:
                return ""
        end = time.monotonic() + 0.4
        # The page says it a moment later. A date is there or not: another one is what the field held before, told late.
        while (now := plain(self.value_of(element))) == was or day.fullmatch(want) and day.fullmatch(now) and [*map(int, re.findall(r"\d+", now))] != [*map(int, re.findall(r"\d+", want))]:
            if time.monotonic() > end:
                return "not"
            threading.Event().wait(0.01)
        try:
            first = c.GetFirstChildControl()
            return "shown" if first is not None and first.ControlTypeName == "TextControl" and plain(first.Name) \
                and want.startswith(plain(first.Name)[:30]) else ""
        except Exception:  # noqa: BLE001 - not known
            return ""

    @_com
    def of_a_page(self, element: Element) -> bool:
        return self._of_a_page(element.handle)

    @_com
    def parts(self, element: Element) -> list[tuple[Element, int]]:
        """The year, month, day, hour ... of a date or time field, each with the largest number it takes."""
        found = []
        try:
            for control, _depth in self.auto.WalkControl(element.handle, maxDepth=4):
                if control.ControlTypeName == "SpinnerControl":
                    e, most = self._element(control), control.GetPattern(self.auto.PatternId.RangeValuePattern).Maximum
                    if e is not None:
                        found.append((e, int(most)))
        except Exception:  # noqa: BLE001 - not such a field
            return []
        return found

    @_com
    def page_told(self) -> bool | None:
        """Does the page in the window in front say what is on it? (A browser begins to only when it is asked.) None
        when there is no page."""
        root = self._front()
        return None if root is None else self._page_tells(root.Element)

    def _page_tells(self, window) -> bool | None:
        core, ids, kinds = self._core(), self.auto.PropertyId, self.auto.ControlType
        page = core.CreatePropertyCondition(ids.ControlTypeProperty, kinds.DocumentControl)
        said = None
        for kind in ("Text", "Hyperlink", "Button", "Edit", "Image", "ListItem"):
            one = core.CreatePropertyCondition(ids.ControlTypeProperty, getattr(kinds, kind + "Control"))
            said = one if said is None else core.CreateOrCondition(said, one)
        first = window.FindFirst(4, page)  # TreeScope_Descendants
        if not first:
            return None
        if first.FindFirst(4, said):
            return True
        pages = window.FindAll(4, page)  # a side bar may be a page too: the largest one is meant
        areas = []
        for i in range(pages.Length):
            r = pages.GetElement(i).CurrentBoundingRectangle
            areas.append(((r.right - r.left) * (r.bottom - r.top), i))
        return bool(pages.GetElement(max(areas)[1]).FindFirst(4, said)) if areas else False

    @_com
    def press_of_the_browser(self, element: Element) -> bool:
        """A button of a question of the browser's own ("사이트에서 알림을 보내려고 해요", 확인): it takes no press in its
        first half second, so that nobody presses it by accident, and says nothing. Pressed again when it is still there."""
        c = element.handle
        try:
            if c.ClassName != "MdTextButton":
                return False
            for _ in range(14):
                threading.Event().wait(0.05)
                r = c.BoundingRectangle
                if c.IsOffscreen or r.right <= r.left:
                    return False
            _at_once(c.GetInvokePattern().Invoke)
            return True
        except Exception:  # noqa: BLE001 - it is gone: it was pressed
            return False

    def _range(self, element: Element):
        return element.handle.GetPattern(self.auto.PatternId.RangeValuePattern)

    @_com
    def number_of(self, element: Element) -> float | None:
        try:
            return float(self._range(element).Value)
        except Exception:  # noqa: BLE001 - it has none
            return None

    @_com
    def set_number(self, element: Element, number: float) -> float | None:
        """A number field or a bar with a knob, set at once. What it stands at then; None when it does not take one this way."""
        try:
            p = self._range(element)
            was = float(p.Value)
            if p.IsReadOnly:
                return None
            number = min(max(number, p.Minimum), p.Maximum) if p.Maximum > p.Minimum else number
            _at_once(p.SetValue, number)
            end = time.monotonic() + 0.4
            while (now := float(self._range(element).Value)) == was != number and time.monotonic() < end:
                threading.Event().wait(0.02)
            return None if now == was != number else now
        except Exception:  # noqa: BLE001 - not that kind of field
            return None

    @_com
    def mark_in_list(self, element: Element, wanted: list[str]) -> list[str] | None:
        """Exactly these of a list are marked. What is not in it (then nothing is changed); None when it is no such list."""
        try:
            there = {" ".join((c.Name or "").split()).casefold(): c for c, _ in self.auto.WalkControl(element.handle, maxDepth=3)
                     if c.ControlTypeName == "ListItemControl"}
            if not there:
                return None
            missing = [w for w in wanted if " ".join(w.split()).casefold() not in there]
            if missing:
                return missing
            for i, w in enumerate(wanted):
                p = there[" ".join(w.split()).casefold()].GetSelectionItemPattern()
                _at_once(p.AddToSelection if i else p.Select)
            return []
        except Exception:  # noqa: BLE001 - not to be marked this way
            return None

    @_com
    def only_chooses(self, element: Element) -> bool:
        """A drop-down list: one of its choices is taken, nothing is typed."""
        if element.kind != "ComboBox":
            return False
        try:
            edits = getattr(self.auto.PropertyId, "IsTextEditPatternAvailableProperty", 0)
            return not (edits and element.handle.GetPropertyValue(edits)) and not any(
                c.ControlTypeName == "EditControl" for c in element.handle.GetChildren())
        except Exception:  # noqa: BLE001 - not known
            return False

    @_com
    def fields_out_of_sight(self) -> list[Element]:
        """What is filled in or ticked further up or down in the window in front."""
        root = self._front()
        found = self._all_at_once(root, 400, states=True, kinds=("Edit", "ComboBox", "CheckBox", "RadioButton")) if root is not None else None
        return [e for e in found or [] if e.hidden]

    @_com
    def focus(self, element: Element) -> bool:
        """Give it the keyboard. Did it take it?"""
        try:
            _at_once(element.handle.SetFocus)
            for _ in range(10):
                if element.handle.HasKeyboardFocus:
                    return True
                threading.Event().wait(0.02)
        except Exception:  # noqa: BLE001
            pass
        return False

    @_com
    def into_view(self, element: Element) -> Element:
        """Scrolled to where it can be seen, with the place it has then."""
        c = element.handle
        try:
            p = c.GetPattern(self.auto.PatternId.ScrollItemPattern)
            if p is None:
                return element
            _at_once(p.ScrollIntoView)
            was = None
            for _ in range(25):  # a page may glide there
                now = self._element(c)
                if now is None:
                    return element
                if now.rect == was:
                    return now
                was = now.rect
                threading.Event().wait(0.03)
            return now
        except Exception:  # noqa: BLE001 - not to be scrolled
            return element

    @_com
    def enabled(self, element: Element) -> bool:
        try:
            return bool(element.handle.IsEnabled)
        except Exception:  # noqa: BLE001 - not known: it is tried
            return True

    @_com
    def invoke(self, element: Element) -> bool:
        c = element.handle
        if element.hidden:  # a page opens the choices of a box, and some programs press, only what is in sight
            self.into_view(element)
        for pattern, action in (("GetInvokePattern", "Invoke"), ("GetTogglePattern", "Toggle"),
                                ("GetSelectionItemPattern", "Select"), ("GetExpandCollapsePattern", "Expand"),
                                ("GetLegacyIAccessiblePattern", "DoDefaultAction")):
            try:
                p = getattr(c, pattern)()
                if p is not None:
                    _at_once(getattr(p, action))
                    return True
            except Exception:  # noqa: BLE001 - try the next pattern
                continue
        return False

    @_com
    def window_rects(self, app: str) -> list[Rect]:
        rects: list[Rect] = []
        if self._on_windows:
            return [rect for number, rect, *_ in _top_windows() if same_app(self._process_path(_process_of(number)), app)]
        for win in self.auto.GetRootControl().GetChildren():
            try:
                if same_app(self._process_path(win.ProcessId), app):
                    r = win.BoundingRectangle
                    rects.append((r.left, r.top, r.right, r.bottom))
            except Exception:  # noqa: BLE001
                continue
        return rects


def make_uia():
    """The Windows backend when it can be used, else None (accessibility features say so)."""
    if sys.platform != "win32":
        return None
    try:
        return WindowsUIA()
    except Exception:  # noqa: BLE001 - the windows extra is not installed
        return None
