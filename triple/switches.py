"""Switches of Windows and of its desktop that need no settings window and nobody to look (2.8.0): Wi-Fi and Bluetooth, dark mode, two
windows side by side, a new folder. Opening the settings and finding the switch there takes seconds, with Claude ten and more."""

from __future__ import annotations

import ctypes
import re
import subprocess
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


_PC = r"(?:(?:이|내)\s?)?(?:컴퓨터|노트북|피시|피씨|pc|윈도우|시스템)"
_POWER = {"off": re.compile(rf"^{_PC}(?:를|을)?\s*(?:좀\s*)?(?:완전히\s*)?(?:꺼|종료(?:해|시켜)?|끄고\s?싶어){_DONE}", re.I),
          "restart": re.compile(rf"^{_PC}(?:를|을)?\s*(?:좀\s*)?(?:다시\s?시작|재시작|재부팅|리부팅|껐다\s?켜)(?:해|시켜)?{_DONE}", re.I),
          "sleep": re.compile(rf"^(?:{_PC}(?:를|을)?\s*)?(?:절전(?:\s?모드)?|잠자기(?:\s?모드)?|슬립\s?모드)(?:로|으로)?\s*(?:해|바꿔|전환해|켜|들어가|재워|가){_DONE}|^{_PC}(?:를|을)?\s*재워{_DONE}", re.I),
          "screen": re.compile(rf"^(?:모니터|화면)(?:만|을|를)?\s*(?:좀\s*)?(?:꺼){_DONE}"),
          "lock": re.compile(rf"^(?:{_PC}|화면)(?:를|을)?\s*(?:좀\s*)?(?:잠가|잠궈|잠금(?:\s?해)?){_DONE}", re.I),
          "bin": re.compile(rf"^휴지통(?:을|를)?\s*(?:좀\s*|싹\s*|다\s*)*(?:비워|비우기|정리해){_DONE}")}
POWER = {"off": "컴퓨터 끄기", "restart": "컴퓨터 다시 시작", "sleep": "절전 모드", "screen": "화면 끄기", "lock": "화면 잠그기", "bin": "휴지통 비우기"}


def power(said: str) -> str:
    """"컴퓨터 꺼줘", "휴지통 비워줘": which of POWER; "" when it is none."""
    return next((kind for kind, way in _POWER.items() if way.match(said)), "") if not re.fullmatch(r"\S{1,3}", said) else ""


_SHOT = re.compile(r"^(?:(?:지금|현재|이|전체|모니터)\s*)*(?P<what>화면|창|스크린)?(?:을|를|만)?\s*(?:전체를?\s*)?(?:스크린\s?샷|캡[처쳐]|스샷|찍어)(?:을|를)?\s*(?:(?:하나|한\s?장|한\s?번)\s*)?(?:찍어|해|저장해|떠|남겨)?(?:서\s*저장해)?" + _DONE)
_ONLY_WINDOW = re.compile(r"(?:^|\s)(?:이\s*)?창(?:만|을|\s)")


def picture(said: str) -> bool | None:
    """"스크린샷 찍어줘": is only the window in front meant? None when no picture of the screen is."""
    hit = _SHOT.match(said)
    if hit is None or said.endswith("찍어줘") and not re.search(r"캡|샷", said) and not hit["what"]:  # "찍어줘" alone
        return None
    return bool(_ONLY_WINDOW.search(said))


def in_the_bin() -> tuple[int, int]:
    """(how many, how many bytes) lie in the bin of all drives."""
    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("bytes", ctypes.c_longlong), ("count", ctypes.c_longlong)]

    info = Info(ctypes.sizeof(Info))
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)):
        raise OSError("the bin cannot be asked")
    return info.count, info.bytes


def turn_power(kind: str) -> None:
    """The user said yes to it (off, restart, bin). Programs with unsaved work are asked by Windows as usual: nothing is forced."""
    if kind in ("off", "restart"):
        done = subprocess.run(["shutdown", "/s" if kind == "off" else "/r", "/t", "0"], capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if done.returncode:
            raise OSError(done.stderr.decode("utf-8", "replace").strip()[:200] or "Windows does not shut down")
    elif kind == "sleep":
        if not ctypes.windll.powrprof.SetSuspendState(0, 0, 0):
            raise OSError("this PC does not go to sleep")
    elif kind == "screen":
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(0xFFFF), 0x0112, 0xF170, 2)  # everybody, WM_SYSCOMMAND, SC_MONITORPOWER, off
    elif kind == "lock":
        if not ctypes.windll.user32.LockWorkStation():
            raise OSError("this PC cannot be locked")
    elif kind == "bin":
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 1 | 2 | 4)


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


def light_now() -> dict[str, int]:
    """How the two switches (programs, taskbar) stand; Windows itself takes 1 where nothing is written."""
    import winreg

    out = {}
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _LOOK) as key:
        for name in _LIGHTS:
            try:
                out[name] = int(winreg.QueryValueEx(key, name)[0])
            except OSError:
                out[name] = 1
    return out


_LOOK = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_LIGHTS = ("AppsUseLightTheme", "SystemUsesLightTheme")


def turn_dark(on: bool, exactly: dict[str, int] | None = None) -> None:
    """`exactly`: each switch as it was (light_now)."""
    if sys.platform != "win32":
        raise OSError("this is for Windows")
    import ctypes
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _LOOK) as key:
        for name in _LIGHTS:
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, (exactly or {}).get(name, int(not on)))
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
