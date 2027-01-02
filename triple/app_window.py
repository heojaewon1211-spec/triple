"""The window of `triple app`: Windows' own web view (WebView2) with the page in triple/appui.

No port is opened and nothing is loaded from the internet: the page is a file, and it talks to triple.app through
the web view. While Triple works the window is minimised and left out of screenshots; the answer comes in a small
window at the bottom right, which never takes the keyboard from the program the user is in.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from .app import App, NoWindow
from .runtime import show_app, show_app_after

UI = Path(__file__).with_name("appui")
SMALL = (420, 340)
_CLIENT = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"  # the WebView2 runtime, in Windows' list of programs


def has_webview2() -> bool:
    import winreg

    places = ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{_CLIENT}"),
              (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{_CLIENT}"),
              (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{_CLIENT}"))
    for root, path in places:
        try:
            with winreg.OpenKey(root, path) as key:
                if winreg.QueryValueEx(key, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def small_place(work: tuple[int, int, int, int], scale: float) -> tuple[int, int, int, int]:
    """x, y, width, height of the small window: bottom right of the part of the screen that is free."""
    left, top, right, bottom = work
    gap = round(16 * scale)
    w, h = min(round(SMALL[0] * scale), right - left - 2 * gap), min(round(SMALL[1] * scale), bottom - top - 2 * gap)
    return right - w - gap, bottom - h - gap, w, h


class Window(NoWindow):
    """The real window. All of it is plain Win32 on the window's handle, so any thread may ask."""

    def __init__(self, tell) -> None:
        self._tell = tell  # the page: small or not
        self._window = None
        self._hwnd = 0
        self._aside = self._small = False
        self._was: tuple[int, int, int, int] | None = None
        self._was_zoomed = False
        self._lock = threading.RLock()
        self._u = None

    def attach(self, window) -> None:
        import ctypes
        from ctypes import wintypes as w

        self._window = window
        self._hwnd = int(window.native.Handle.ToInt64())
        u = self._u = ctypes.WinDLL("user32")
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.SetWindowDisplayAffinity.argtypes = [w.HWND, w.DWORD]
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        for name in ("IsIconic", "IsZoomed", "IsWindowVisible", "SetForegroundWindow", "GetDpiForWindow"):
            getattr(u, name).argtypes = [w.HWND]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
        u.LoadImageW.restype = w.HANDLE
        u.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        for which, size in ((0, 16), (1, 32)):  # the title bar's icon and the taskbar's
            icon = u.LoadImageW(None, str(UI / "triple.ico"), 1, size, size, 0x10)
            if icon:
                u.SendMessageW(self._hwnd, 0x80, which, icon)

    # while Triple works ------------------------------------------------------------------------------------
    def begin(self) -> None:
        """A request starts: from here on Claude's screenshots leave this window out."""
        with self._lock:
            self._aside = False
            if self._hwnd:
                self._u.SetWindowDisplayAffinity(self._hwnd, 0x11)

    def step_aside(self) -> None:
        with self._lock:
            if not self._hwnd:
                return
            u, h = self._u, self._hwnd
            if not self._aside and u.IsWindowVisible(h) and not u.IsIconic(h) and not self._small:
                self._was, self._was_zoomed = self._rect(), bool(u.IsZoomed(h))
            self._aside = True
            if u.IsWindowVisible(h) and not u.IsIconic(h):
                u.ShowWindow(h, 6)  # minimised, and the window before it comes to the front
                for _ in range(60):  # what is pressed or read next must not land here, nor in the moment in which no window at all is in front
                    if u.GetForegroundWindow() not in (h, None, 0):
                        break
                    time.sleep(0.01)

    def in_front(self) -> bool:
        """Does it lie, in its full size, over what the user would be asking about?"""
        with self._lock:
            return bool(self._hwnd) and not self._small and self._u.GetForegroundWindow() == self._hwnd

    def in_sight(self) -> bool:
        return not self._hwnd or bool(self._u.IsWindowVisible(self._hwnd))

    def come_back(self) -> None:
        with self._lock:
            if not self._hwnd:
                return
            self._u.SetWindowDisplayAffinity(self._hwnd, 0)
            if not self._aside:
                return
            self._aside = False
            import ctypes
            from ctypes import wintypes as w

            u, h = self._u, self._hwnd
            area = w.RECT()
            u.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)  # the screen without the taskbar
            x, y, wide, high = small_place((area.left, area.top, area.right, area.bottom), u.GetDpiForWindow(h) / 96)
            front = u.GetForegroundWindow()
            u.ShowWindow(h, 4)  # shown, the keyboard stays where it is
            u.SetWindowPos(h, w.HWND(-1), x, y, wide, high, 0x10 | 0x40)
            self._small = True
        self._tell(True)
        if front and front != h:
            threading.Thread(target=self._leave_the_keyboard, args=(front,), daemon=True).start()

    def _leave_the_keyboard(self, front: int) -> None:
        """After Triple typed something itself Windows lets it take the front, and the page takes it as it comes back."""
        from .apps import bring_forward

        for _ in range(40):
            if self._u.GetAsyncKeyState(1) & 0x8000 or not self._small:  # the user went to it
                return
            if self._u.GetForegroundWindow() == self._hwnd:
                bring_forward(front)
            time.sleep(0.01)

    def expand(self) -> None:
        with self._lock:
            if not self._hwnd:
                return
            u, h = self._u, self._hwnd
            from ctypes import wintypes as w

            was_small, self._small = self._small, False
            if u.IsIconic(h) or not u.IsWindowVisible(h):
                self._window.show()
                u.ShowWindow(h, 9)
            if was_small:
                x, y, wide, high = self._was or (80, 60, 1160, 780)
                u.SetWindowPos(h, w.HWND(-2), x, y, wide, high, 0x40)
                if self._was_zoomed:
                    u.ShowWindow(h, 3)
            u.SetForegroundWindow(h)
        self._tell(False)

    def _rect(self) -> tuple[int, int, int, int]:
        import ctypes
        from ctypes import wintypes as w

        r = w.RECT()
        self._u.GetWindowRect(self._hwnd, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top


def page_size(area: tuple[int, int, int, int], scale: float, want: tuple[int, int] = (1160, 780)) -> tuple[int, int]:
    """The size to open with: all of it on the screen, also on a small laptop (1366 x 768)."""
    left, top, right, bottom = area
    return max(360, min(want[0], int((right - left) / scale) - 16)), max(280, min(want[1], int((bottom - top) / scale) - 16))


def _use_less(page, less: bool) -> None:
    """Out of sight, the page may give back the memory it can do without (WebView2's own way; it goes on running)."""
    try:
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
        from System import Action

        core = page.native.browser.webview

        def tell():
            core.CoreWebView2.MemoryUsageTargetLevel = Level.Low if less else Level.Normal

        page.native.BeginInvoke(Action(tell))
    except Exception as exc:  # noqa: BLE001 - an older WebView2 does without
        print(f"[triple] the page keeps its memory: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)


def _drawn(page, tries: int = 45, pause: float = 2.0) -> bool:
    """Waits for the page. WebView2's own browser can end, or be refused (E_ABORT), while it starts, and nothing asks for it again then: the
    window stays white. Asked again here; while the first try is still on its way, asking gives that one and changes nothing. False: it never came."""
    from System import Action

    core: list = []

    def again() -> None:
        try:
            web = page.native.browser.webview
            core[:] = [web.CoreWebView2 is not None]
            if not core[0]:
                web.EnsureCoreWebView2Async(None)
        except Exception as exc:  # noqa: BLE001 - the next one
            print(f"[triple] the web view: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    for _ in range(tries):
        if page.events.loaded.wait(pause):
            return True
        try:
            page.native.BeginInvoke(Action(again))
        except Exception:  # noqa: BLE001 - the window is closing
            return True
    return bool(core and core[0])  # it is there and only slow


def _only_one():
    """A name Windows gives to one Triple at a time; None when another has it."""
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    handle = k.CreateMutexW(None, False, "Local\\TripleAppWindow")
    return None if ctypes.get_last_error() == 183 else (handle or True)


def marked_text(limit: int = 8000) -> str:
    """What the user has marked in the program in front; nothing is pressed or copied for it."""
    from .uia import make_uia

    out: list[str] = []

    def read() -> None:
        try:
            out.append((make_uia().selected_text() or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:limit])
        except Exception:  # noqa: BLE001 - a program that does not tell: Triple opens without it
            pass

    t = threading.Thread(target=read, daemon=True)
    t.start()
    t.join(0.8)  # a program that hangs does not keep the window away
    return out[0] if out else ""


def _shortcut(keys: str, press) -> None:
    """The shortcut that brings Triple up from any program (settings: type_hotkey). Taken by another one: none."""
    import ctypes
    from ctypes import wintypes as w

    parts = [p.strip("<> ").lower() for p in keys.split("+")]
    mods = sum({"alt": 1, "ctrl": 2, "shift": 4, "cmd": 8}.get(p, 0) for p in parts[:-1])
    if not mods or len(parts[-1]) != 1 or not parts[-1].isalnum() or not parts[-1].isascii():
        return
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]

    def wait() -> None:
        if not u.RegisterHotKey(None, 1, mods | 0x4000, ord(parts[-1].upper())):
            print(f"[triple] {keys} belongs to another program", file=sys.stderr, flush=True)
            return
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x312:
                press()

    threading.Thread(target=wait, name="triple-shortcut", daemon=True).start()


def _tray(app: App, window: Window, leave):
    try:
        import pystray
        from PIL import Image

        def new(icon, item):
            window.expand()
            app._emit("new")

        menu = pystray.Menu(
            pystray.MenuItem("Triple 열기", lambda icon, item: window.expand(), default=True),
            pystray.MenuItem("새 대화", new),
            pystray.MenuItem("\"트리플\" 부르면 듣기", lambda icon, item: app.listen(not app._listening),
                             checked=lambda item: app._listening),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("종료", lambda icon, item: leave()))
        icon = pystray.Icon("triple-app", Image.open(UI / "icon.png"), "Triple", menu)
        icon.run_detached()
        return icon
    except Exception as exc:  # noqa: BLE001 - no notification area: closing the window ends Triple then
        print(f"[triple] no tray icon: {type(exc).__name__}: {exc}", file=sys.stderr)
        return None


def run(hidden: bool = False, on_ready=None) -> int:
    if sys.platform != "win32":
        print("[triple] Triple's own window is for Windows.", file=sys.stderr)
        return 1
    from .screen import enable_dpi_awareness

    enable_dpi_awareness()  # before the web view, which would settle for the scale of the main monitor: what is done
    try:  # here without Claude would then miss on a second monitor with another scale
        import webview
    except ImportError:
        raise RuntimeError("창에 필요한 것이 설치되지 않았어요. 설치 파일(MSI)로 다시 설치하거나 "
                           'pip install "triple[windows,mcp,voice]" 를 해 주세요.') from None
    mine = _only_one()
    if mine is None:
        show_app()
        return 0
    if not has_webview2():
        import webbrowser

        webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/consumer/")
        raise RuntimeError("Microsoft Edge WebView2가 필요해요. 열린 페이지에서 설치한 뒤 다시 켜 주세요.")
    import ctypes

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Triple.App")  # its own place on the taskbar
    holder: dict = {}
    window = Window(lambda small: holder["app"]._emit("small", on=small))
    app = holder["app"] = App(window=window)
    from ctypes import wintypes

    area = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
    wide, high = page_size((area.left, area.top, area.right, area.bottom), ctypes.windll.user32.GetDpiForSystem() / 96)
    page = webview.create_window("Triple", (UI / "index.html").resolve().as_uri(), js_api=app, width=wide, height=high,
                                 min_size=(360, 280), hidden=hidden, background_color="#FFFFFF", text_select=True)
    state = {"leaving": False, "tray": None, "white": False}

    def leave() -> None:
        state["leaving"] = True
        page.destroy()

    def closing():
        if state["leaving"] or state["tray"] is None:
            return True
        page.hide()  # still there for schedules and "트리플, ..."; the tray's 종료 ends it
        return False

    def shown() -> None:
        started = time.time()
        for _ in range(100):  # the handle comes with the window
            if getattr(page, "native", None) is not None:
                break
            time.sleep(0.05)
        window.attach(page)
        app._leave = leave
        state["tray"] = _tray(app, window, leave)

        def drawn() -> None:
            if not _drawn(page) and not state["leaving"]:
                state["white"] = True
                leave()

        threading.Thread(target=drawn, name="triple-drawn", daemon=True).start()
        threading.Thread(target=take_drops, name="triple-drops", daemon=True).start()
        _shortcut(app._cfg().type_hotkey, lambda: app._write(marked_text(), window.expand))
        if on_ready is not None:
            threading.Thread(target=on_ready, args=(page, app, window, leave), daemon=True).start()
        rounds, small = 0, False
        while not state["leaving"]:
            time.sleep(0.4)
            rounds += 1
            if rounds % 75 == 0:
                app._tidy()
            if small != (not window.in_sight()):
                small = not small
                _use_less(page, small)
            if show_app_after(started):
                started = time.time()
                window.expand()

    def take_drops() -> None:
        """Files put into the window: only the web view's own side is told where they are, the page is not."""
        def dropped(event: dict) -> None:
            files = (event.get("dataTransfer") or {}).get("files") or []
            named = [(str(f.get("name") or ""), f.get("pywebviewFullPath")) for f in (files.values() if isinstance(files, dict) else files) if isinstance(f, dict)]
            if named:
                app._dropped(named)

        try:
            if page.events.loaded.wait(60):
                page.dom.document.on("drop", dropped)
        except Exception as exc:  # noqa: BLE001 - the page says by itself that it heard nothing
            print(f"[triple] files cannot be dropped: {type(exc).__name__}: {exc}", file=sys.stderr)

    page.events.closing += closing
    try:
        webview.start(shown, gui="edgechromium")
    finally:
        state["leaving"] = True
        app._close()
        if state["tray"] is not None:
            state["tray"].stop()
    if state["white"]:
        raise RuntimeError("Windows의 웹 화면(WebView2)이 시작되지 않아서 창을 그리지 못했어요. PC를 다시 시작한 뒤 켜 주세요.")
    return 0
