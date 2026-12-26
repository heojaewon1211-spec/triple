"""Switches of Windows and of its desktop that need no settings window and nobody to look (2.8.0): Wi-Fi and Bluetooth, dark mode, two
windows side by side, a new folder. Opening the settings and finding the switch there takes seconds, with Claude ten and more."""

from __future__ import annotations

import re
import sys
from pathlib import Path

_DONE = r"\s?(?:줘요|줘|주세요|줄래|봐|놔|둬|요)?$"
_RADIO = re.compile(r"^(?:(?P<wifi>와이\s?파이|무선\s?인터넷|wi-?fi)|(?P<blue>블루\s?투스|bluetooth))(?:를|을|가|이|은|는)?\s*(?:좀\s*)?(?:다시\s*)?"
                    r"(?:(?P<on>켜|켜놔|활성화해|turn on|on)|(?P<off>꺼|꺼놔|비활성화해|off)|(?P<ask>켜져\s?있(?:어|니|나|는지|나요|어요)|켜졌(?:어|니|나)|꺼져\s?있(?:어|니|나|는지|나요|어요)))"
                    r"(?:\s*(?:알려|확인해))?" + r"\s?(?:줘요|줘|주세요|줄래|봐|요)?$", re.I)
_DARK = re.compile(r"^(?:(?:윈도우|컴퓨터|화면|시스템)(?:를|을)?\s*)?(?:(?P<dark>다크|어두운|dark)\s?(?:모드|테마|mode)|(?P<light>라이트|밝은|light)\s?(?:모드|테마|mode))(?:를|을|로|으로)?\s*(?:좀\s*)?"
                   r"(?:(?P<on>켜|바꿔|해|전환해|설정해|변경해)|(?P<off>꺼|해제해))" + _DONE, re.I)
_NAME = r"[^\s,]+?(?:\s[^\s,]+?)?"
_AND = r"(?:이랑|랑|하고|과|와|,)\s*"
_BESIDE = re.compile(rf"^(?:(?P<a>{_NAME}?)\s?{_AND}(?P<b>{_NAME}?)(?:을|를|창을)?|(?:(?:이|열린|지금)\s?)?창\s?(?:두|2)\s?개(?:를|을)?|두\s?창(?:을|를)?)\s*(?:화면(?:에)?\s*)?(?:나란히|반반(?:으로|씩)?|양쪽(?:에|으로)|좌우로|반씩)\s*"
                     r"(?:띄워|놔|놓아|배치해|보여|열어|정렬해|붙여|해|두|나눠)?" + _DONE)
_LEFT_RIGHT = re.compile(rf"^(?P<a>{_NAME}?)(?:은|는|을|를)?\s*(?P<side>왼쪽|오른쪽)(?:에|으로)?\s*(?:놓고|두고|놔두고|띄우고|,)?\s*(?P<b>{_NAME}?)(?:은|는|을|를)?\s*(?:왼쪽|오른쪽)(?:에|으로)?\s*(?:띄워|놔|놓아|배치해|보여|붙여|둬|두)" + _DONE)
_PLACE = r"(?:바탕\s?화면|다운로드|내\s?문서|문서|사진|음악|동영상)"
_FOLDER = re.compile(rf"^(?P<place>{_PLACE})(?:\s?폴더)?\s*(?:에다가?|에|안에)\s*(?:새\s*)?(?P<quote>[\"'“‘]?)(?P<name>\S.{{0,39}}?)[\"'”’]?(?:이?라는|\s?이름의|\s?이름으로)?\s*(?:새\s*)?폴더(?:를|을)?\s*(?:하나\s*)?(?:만들어|생성해|추가해)" + _DONE)
_FOLDER_HERE = re.compile(r"^(?:여기(?:에|다)?\s*|이\s?폴더(?:에|\s?안에)\s*)?새\s?폴더(?:를|을)?\s*(?:하나\s*)?(?:만들어|생성해|추가해)" + _DONE)
_NOT_A_PROGRAM = re.compile(r"^(?:이거|그거|저거|이것|그것|이|그|저|둘|두\s?개|창|파일|사진|문서|글자|표|그림|이미지)$")
_NO_NAME = re.compile(r"[\\/:*?\"<>|]|^(?:이|그|저|날짜별|월별|종류별)\s|^새$|별$|마다|별로|각각")


def radio(said: str) -> tuple[str, bool | None] | None:
    """("wifi", True) in "와이파이 켜줘"; None as the second when it is asked whether it is on."""
    hit = _RADIO.match(said)
    if hit is None or said.endswith(("켜", "꺼")) and len(said.split()) < 2:
        return None
    return "wifi" if hit["wifi"] else "bluetooth", None if hit["ask"] else bool(hit["on"])


def dark(said: str) -> bool | None:
    hit = _DARK.match(said)
    return None if hit is None else bool(hit["dark"]) == bool(hit["on"])


def beside(said: str) -> tuple[str, str] | None:
    """(left, right) in "크롬이랑 엑셀 나란히 놔줘"; ("", "") for the two windows used last."""
    hit = _LEFT_RIGHT.match(said)
    if hit and said.count("왼쪽") == 1 == said.count("오른쪽"):
        pair = (hit["a"], hit["b"]) if hit["side"] == "왼쪽" else (hit["b"], hit["a"])
    else:
        hit = _BESIDE.match(said)
        if hit is None:
            return None
        pair = (hit["a"] or "", hit["b"] or "")
    pair = tuple(re.sub(r"\s?창$|(?<=\S)[은는을를]$", "", p.strip()) for p in pair)
    return None if any(_NOT_A_PROGRAM.match(p) for p in pair) or bool(pair[0]) != bool(pair[1]) else pair


def folder(said: str) -> tuple[str, str] | None:
    """(place, name) in "바탕화면에 회의록 폴더 만들어줘"; ("", "") for a new one in the window in front."""
    if _FOLDER_HERE.match(said):
        return "", ""
    hit = _FOLDER.match(said)
    if hit is None or not hit["quote"] and _NO_NAME.search(hit["name"]) or re.search(r"[\\/:*?\"<>|]", hit["name"]):
        return None
    return re.sub(r"\s", "", hit["place"]).removeprefix("내"), hit["name"].strip()


# doing it ---------------------------------------------------------------------------------------------------------
def turn_radio(kind: str, on: bool | None) -> str:
    """"on" or "off" as it is now. OSError when there is no such radio, or Windows does not let us."""
    if sys.platform != "win32":
        raise OSError("this is for Windows")
    import asyncio

    try:
        from winrt.windows.devices.radios import Radio, RadioAccessStatus, RadioKind, RadioState
    except ImportError as exc:
        raise OSError(f"a part is missing: {exc}") from None

    async def go() -> str:
        if on is not None and await Radio.request_access_async() != RadioAccessStatus.ALLOWED:
            raise OSError("Windows does not let programs switch it (설정 > 개인정보 > 라디오)")
        want = RadioKind.WI_FI if kind == "wifi" else RadioKind.BLUETOOTH
        those = [r for r in await Radio.get_radios_async() if r.kind == want]
        if not those:
            raise OSError(f"this PC has no {'Wi-Fi' if kind == 'wifi' else 'Bluetooth'}")
        if on is not None:
            for r in those:
                if await r.set_state_async(RadioState.ON if on else RadioState.OFF) != RadioAccessStatus.ALLOWED:
                    raise OSError("Windows did not switch it")
        return "on" if any(r.state == RadioState.ON for r in those) else "off"

    return asyncio.run(go())


def turn_dark(on: bool) -> None:
    if sys.platform != "win32":
        raise OSError("this is for Windows")
    import ctypes
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(not on))
    for _ in range(2):  # open programs and the taskbar change at once
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 200, None)


def put_beside(left: int, right: int) -> None:
    """Each on its half of the monitor the left one is on, the taskbar left free; the borders nobody sees are counted out."""
    import ctypes
    from ctypes import wintypes

    class Monitor(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    user32, monitor = ctypes.windll.user32, Monitor(ctypes.sizeof(Monitor))
    user32.MonitorFromWindow.restype = ctypes.c_void_p
    user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromWindow(ctypes.c_void_p(left), 2)), ctypes.byref(monitor))
    a = monitor.work
    middle = (a.left + a.right) // 2
    for hwnd, x0, x1 in ((right, middle, a.right), (left, a.left, middle)):
        window = ctypes.c_void_p(hwnd)
        user32.ShowWindow(window, 9)  # not small, not over the whole screen
        whole, seen = wintypes.RECT(), wintypes.RECT()
        user32.GetWindowRect(window, ctypes.byref(whole))
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(window, 9, ctypes.byref(seen), ctypes.sizeof(seen)):
            seen = whole
        dx0, dy0, dx1, dy1 = seen.left - whole.left, seen.top - whole.top, whole.right - seen.right, whole.bottom - seen.bottom
        if not user32.SetWindowPos(window, None, x0 - dx0, a.top - dy0, x1 - x0 + dx0 + dx1, a.bottom - a.top + dy0 + dy1, 0x0040):
            raise OSError("Windows did not let the window be moved")


def make_folder(name: str, place: str, home: Path | None = None) -> tuple[Path, bool]:
    """(the folder, whether it is new)."""
    from .files import resolve

    base = resolve(place, home)
    if not base.is_dir():
        raise OSError(f"no folder {base}")
    clean = name.strip().rstrip(".")
    if not clean or re.search(r"[\\/:*?\"<>|]", clean) or clean.upper() in {"CON", "PRN", "AUX", "NUL"}:
        raise OSError("this cannot be the name of a folder")
    path = base / clean
    if path.is_file():
        raise OSError(f"a file has that name: {path}")
    new = not path.exists()
    path.mkdir(exist_ok=True)
    return path, new
