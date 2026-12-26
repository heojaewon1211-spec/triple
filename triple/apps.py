"""Opening programs at once: "메모장 열어줘" needs no model and no Start menu.

Programs are the ones Windows itself lists in Start (with the names the user sees, Korean ones on a Korean
Windows) plus everyday names people say ("엑셀", "크롬"). The list is kept in %APPDATA%\\triple\\apps.json and
renewed once a day in the background, so finding a program takes well under a millisecond.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import default_config_path

DAY = 24 * 3600
# What people say -> what the Start list may call it, then a command that always works on Windows.
ALIASES: dict[str, tuple[tuple[str, ...], str]] = {
    "메모장": (("notepad",), "notepad.exe"), "계산기": (("calculator",), "calc.exe"),
    "그림판": (("paint",), "mspaint.exe"), "탐색기": (("file explorer",), "explorer.exe"),
    "파일탐색기": (("file explorer",), "explorer.exe"), "내컴퓨터": ((), "explorer.exe"),
    "윈도우설정": (("settings",), "ms-settings:"), "작업관리자": (("task manager",), "taskmgr.exe"),
    "크롬": (("google chrome", "chrome"), ""), "엣지": (("microsoft edge", "edge"), ""),
    "웨일": (("naver whale", "whale", "네이버 웨일"), ""), "파이어폭스": (("firefox",), ""),
    "엑셀": (("excel", "microsoft excel"), ""), "워드": (("word", "microsoft word"), ""),
    "파워포인트": (("powerpoint", "microsoft powerpoint"), ""), "피피티": (("powerpoint",), ""),
    "아웃룩": (("outlook", "outlook (classic)"), ""), "한글": (("한글", "한컴오피스 한글", "hwp"), ""),
    "카톡": (("카카오톡", "kakaotalk"), ""), "카카오톡": (("kakaotalk",), ""),
    "디스코드": (("discord",), ""), "슬랙": (("slack",), ""), "노션": (("notion",), ""),
    "줌": (("zoom", "zoom workplace"), ""), "스팀": (("steam",), ""), "스포티파이": (("spotify",), ""),
    "브이에스코드": (("visual studio code",), ""), "비주얼스튜디오코드": (("visual studio code",), ""),
    "클로드": (("claude",), ""), "캡처도구": (("snipping tool",), ""), "포토샵": (("adobe photoshop",), ""),
}
_OPEN = re.compile(r"(?:을|를|좀)?(?:열어줘요|열어줘|열어요|열어|켜줘요|켜줘|켜요|켜|실행해줘요|실행해줘|실행해|실행|틀어줘)$")
_LOCK = threading.Lock()


def squash(text: str) -> str:
    return re.sub(r"[\s.,!?~。…]+", "", text).casefold()


def apps_path() -> Path:
    return default_config_path().with_name("apps.json")


def _start_apps() -> dict[str, str]:
    """{"메모장": "Microsoft.WindowsNotepad_...!App"}: what Start shows, from Windows itself."""
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    found = {}
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        name, _, app_id = line.partition("\t")
        if name.strip() and app_id.strip() and not re.search(r"uninstall|제거|read ?me|https?://", line, re.I):
            found[name.strip()] = app_id.strip()
    return found


def only_opens(text: str, name: str) -> bool:
    """Is `text` nothing but "<name> 열어줘"?"""
    plain = squash(text)
    bare = _OPEN.sub("", plain)
    return bare != plain and bare == squash(name)


def finished_opening(text: str) -> bool:
    """Has the verb been said to its end ("메모장 열어줘")? "크롬 실행" may go on as "실행 중인지 봐줘"."""
    return squash(text).endswith(("줘", "요", "주세요"))


class Apps:
    def __init__(self, path: Path | None = None, scan=_start_apps) -> None:
        self.path = Path(path) if path else apps_path()
        self._scan = scan
        self._names: dict[str, tuple[str, str]] | None = None  # squashed -> (name, app id)

    def _use(self, found: dict[str, str]) -> None:
        self._names = {squash(k): (k, v) for k, v in found.items() if squash(k)}

    def load(self) -> None:
        """The kept list now; a new one in the background when it is a day old or missing."""
        data = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        found = data.get("apps") if isinstance(data, dict) else None
        self._use(found if isinstance(found, dict) else {})
        if sys.platform == "win32" and not (found and 0 <= time.time() - float(data.get("at", 0)) < DAY):
            threading.Thread(target=self.refresh, name="triple-apps", daemon=True).start()

    def refresh(self) -> None:
        with _LOCK:
            try:
                found = self._scan()
                if not found:
                    return
                self._use(found)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(json.dumps({"at": time.time(), "apps": found}, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)
            except Exception as exc:  # noqa: BLE001 - the everyday names still work
                print(f"[triple] programs: {type(exc).__name__}: {exc}", file=sys.stderr)

    def find(self, name: str) -> tuple[str, str] | None:
        """(name, target) of the program called `name`, else None: never a guess between several."""
        if self._names is None:
            self.load()
        want = squash(name)
        if not want:
            return None
        names = self._names or {}
        if want in names:
            shown, app_id = names[want]
            return shown, f"shell:AppsFolder\\{app_id}"
        if want in ALIASES:
            others, command = ALIASES[want]
            for other in others:
                if squash(other) in names:
                    return name.strip(), f"shell:AppsFolder\\{names[squash(other)][1]}"
            return (name.strip(), command) if command else None
        if len(want) >= 3:
            starts = {v for k, v in names.items() if k.startswith(want)}
            if len(starts) == 1:
                shown, app_id = starts.pop()
                return shown, f"shell:AppsFolder\\{app_id}"
        return None

    def asked(self, text: str) -> tuple[str, str] | None:
        """The program in "메모장 열어줘": only its name and an opening verb, nothing else."""
        plain = squash(text)
        bare = _OPEN.sub("", plain)
        return self.find(bare) if bare and bare != plain else None


def launch(target: str) -> None:
    """Start it the way Start does (so a program that is a store app works too)."""
    if sys.platform != "win32":
        raise OSError("opening programs is for Windows")
    if target.startswith("shell:"):
        subprocess.Popen(["explorer.exe", target])
    else:
        os.startfile(target)  # noqa: S606 - a fixed command from ALIASES


# windows ----------------------------------------------------------------------------------------------
def visible_windows() -> dict[int, str]:
    """{handle: title} of the ordinary windows on screen."""
    if sys.platform != "win32":
        return {}
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: dict[int, str] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        tool = user32.GetWindowLongW(hwnd, -20) & 0x80  # WS_EX_TOOLWINDOW: Triple's overlay and the like
        if n and user32.IsWindowVisible(hwnd) and not tool:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            found[int(hwnd)] = buf.value
        return True

    user32.EnumWindows(each, 0)
    return found


def window_called(name: str) -> int:
    """The window of the program people call `name` (the one used last when it has several), else 0. The program is
    the last part of a title ("매출.xlsx - Excel"): a page about it is not it."""
    want = squash(name)
    names = {want, *(squash(o) for o in ALIASES.get(want, ((), ""))[0])}
    for hwnd, title in visible_windows().items():  # the front one first
        if squash(re.split(r"\s+[-–—]\s+", title.strip())[-1]) in names:
            return hwnd
    return 0


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    import ctypes
    from ctypes import wintypes

    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def window_center(hwnd: int) -> tuple[int, int]:
    import ctypes
    from ctypes import wintypes

    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def front_window() -> int:
    if sys.platform != "win32":
        return 0
    import ctypes

    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def above_us(hwnd: int) -> bool:
    """Is this the window of a program that runs as administrator, while Triple does not? Windows drops every key and
    click for it without a word. Tens of microseconds."""
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes as w

    kernel32, advapi32 = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = kernel32.OpenProcess.restype = w.HANDLE
    kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel32.CloseHandle.argtypes = [w.HANDLE]
    advapi32.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]

    advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, w.DWORD]
    advapi32.GetSidSubAuthority.restype = ctypes.POINTER(w.DWORD)

    def level(process) -> int | None:
        """What Windows goes by (the integrity level): 0x2000 an ordinary program, 0x3000 one of an administrator."""
        token, size = w.HANDLE(), w.DWORD()
        if not advapi32.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
            return 0x3000 if ctypes.get_last_error() == 5 else None  # not even to be asked
        try:
            label = (ctypes.c_void_p * 16)()  # TOKEN_MANDATORY_LABEL: first of all the address of the level's SID
            if not advapi32.GetTokenInformation(token, 25, label, ctypes.sizeof(label), ctypes.byref(size)):
                return None
            return advapi32.GetSidSubAuthority(label[0], advapi32.GetSidSubAuthorityCount(label[0])[0] - 1)[0]
        finally:
            kernel32.CloseHandle(token)

    ours = level(kernel32.GetCurrentProcess())
    if ours is None or ours >= 0x3000:
        return False
    pid = w.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return False
    try:
        return (level(process) or 0) >= 0x3000
    finally:
        kernel32.CloseHandle(process)


def bring_forward(hwnd: int) -> bool:
    """Put a window in front. Windows keeps new windows of other programs back unless asked by the thread
    that has the focus, so join that thread for a moment."""
    import ctypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    if front_window() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    mine, theirs = kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(front_window(), None)
    joined = bool(theirs and theirs != mine and user32.AttachThreadInput(mine, theirs, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if joined:
            user32.AttachThreadInput(mine, theirs, False)
    if front_window() != hwnd:
        user32.SwitchToThisWindow(hwnd, True)
    time.sleep(0.02)
    return front_window() == hwnd


def screen_locked() -> bool:
    """Is the screen locked (or does Windows ask for a password over everything)? Clicks and keys reach nothing then."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    try:
        info, size = ctypes.c_void_p(), wintypes.DWORD()
        wts = ctypes.WinDLL("wtsapi32")
        wts.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                                                    ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
        wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        # WTSSessionInfoEx of this session: a level, then (at 8) its number, its state and its flags; flags 0: locked
        if wts.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(info), ctypes.byref(size)):
            try:
                if size.value >= 20 and ctypes.c_int32.from_address(info.value + 16).value == 0:
                    return True
            finally:
                wts.WTSFreeMemory(info)
        user32 = ctypes.WinDLL("user32")
        user32.OpenInputDesktop.restype = wintypes.HANDLE
        user32.CloseDesktop.argtypes = [wintypes.HANDLE]
        desktop = user32.OpenInputDesktop(0, False, 0x0100)
        if desktop:
            user32.CloseDesktop(desktop)
        return not desktop
    except (OSError, AttributeError, ValueError):
        return False


def close_window(hwnd: int) -> bool:
    """Ask a window to close, as its × does (it may still ask the user something)."""
    import ctypes

    return bool(ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0))  # WM_CLOSE


def open_and_wait(target: str, timeout: float = 6.0, should_stop=lambda: False, start=launch) -> str:
    """Start a program and wait only until its window is there and in front. Returns its title, or ""."""
    before, first = visible_windows(), front_window()
    start(target)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not should_stop():
        now = visible_windows()
        new = [h for h in now if h not in before]
        if new:
            front = front_window()
            hwnd = front if front in new else new[0]
            for _ in range(5):
                if bring_forward(hwnd) or front_window() == hwnd:
                    return visible_windows().get(hwnd, now[hwnd])
                time.sleep(0.1)
            return ""  # there, but behind another window: nothing may be typed as if it were in front
        front = front_window()
        if front != first and front in now:  # it was running: its window came forward
            return now[front]
        time.sleep(0.03)
    return ""
