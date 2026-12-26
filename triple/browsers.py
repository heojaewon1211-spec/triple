"""Which browser a page opens in: the one the user named, else the one they are using. Windows' own choice is Edge
until somebody changes it: "크롬 들어가서 이메일에 들어가줘" opened Chrome and then the mail in Edge."""

from __future__ import annotations

import subprocess
import sys
import time

from .safety import BROWSERS

EXES = {"크롬": "chrome.exe", "구글크롬": "chrome.exe", "chrome": "chrome.exe", "googlechrome": "chrome.exe",
        "엣지": "msedge.exe", "edge": "msedge.exe", "microsoftedge": "msedge.exe", "마이크로소프트엣지": "msedge.exe",
        "웨일": "whale.exe", "네이버웨일": "whale.exe", "whale": "whale.exe", "naverwhale": "whale.exe",
        "파이어폭스": "firefox.exe", "firefox": "firefox.exe", "브레이브": "brave.exe", "brave": "brave.exe",
        "오페라": "opera.exe", "opera": "opera.exe"}


def exe_named(name: str) -> str:
    from .apps import squash

    return EXES.get(squash(name).removesuffix("브라우저").removesuffix("browser"), "")


def usual() -> str:
    """The kind of page Windows opens links with ("ChromeHTML", "MSEdgeHTM"), "" when not known."""
    if sys.platform != "win32":
        return ""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as key:
            return str(winreg.QueryValueEx(key, "ProgId")[0])
    except OSError:
        return ""


def choose(named: str = "", front: str = "", windows=None, default: str | None = None) -> str:
    """The path of the browser to open a page in, "" for Windows' own choice. `front`: the program in front."""
    from .apps import program_of, registered, visible_windows

    def exe(path: str) -> str:
        return path.replace("\\", "/").rsplit("/", 1)[-1].lower()

    want = exe_named(named) if named else ""
    if want and exe(front) == want:
        return front
    if want:
        return registered(want) or next((p for p in (windows if windows is not None else map(program_of, visible_windows()))
                                         if exe(p) == want), "")
    if exe(front) in BROWSERS:
        return front
    default = usual() if default is None else default
    if default and not default.startswith("MSEdge"):
        return ""  # chosen by the user themselves
    # Triple's own window may be in front: the browser that was used last (windows come front one first)
    return next((p for p in (windows if windows is not None else map(program_of, visible_windows())) if exe(p) in BROWSERS), "")


def show(url: str, path: str, opener, wait_s: float = 2.5, should_stop=lambda: False) -> bool:
    """Open the page and see that its browser is in front (what is typed next goes there)."""
    from .apps import bring_forward, front_window, program_of, visible_windows

    if path:
        subprocess.Popen([path, url])
    elif opener(url) is False:
        return False
    if sys.platform != "win32":
        return True

    def is_it(program: str) -> bool:
        exe = program.replace("\\", "/").rsplit("/", 1)[-1].lower()
        return program.lower() == path.lower() if path else exe in BROWSERS

    begun = time.monotonic()
    while time.monotonic() - begun < wait_s and not should_stop():
        if is_it(program_of(front_window())):
            return True
        if time.monotonic() - begun > 0.6:  # Windows may keep it behind
            there = next((h for h in visible_windows() if is_it(program_of(h))), 0)
            if there and bring_forward(there):
                return True
        time.sleep(0.03)
    return True
