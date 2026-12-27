"""What is different on a Korean user's PC: the Korean keyboard is on (and in 한 mode), the desktop is kept in OneDrive under a
Korean name, programs are called by Korean names in Start. On a test machine only: it changes this Windows.

    python scripts/korean_pc_check.py --test-machine
"""
from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from chrome_check import ROWS, row, timed, until  # noqa: E402

user32 = ctypes.windll.user32
user32.LoadKeyboardLayoutW.restype = user32.GetKeyboardLayout.restype = ctypes.c_void_p
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]


def tap(vk: int) -> None:
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)
    time.sleep(0.08)


def layout_of(hwnd: int) -> int:
    return (user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(hwnd, None)) or 0) & 0xFFFF


def keyboard(tools) -> None:
    """Letters go in as they are, whatever mode the Korean keyboard is in."""
    from triple.apps import front_window

    r = subprocess.run(["powershell", "-NoProfile", "-Command", "Set-WinUserLanguageList -LanguageList ko-KR,en-US -Force; (Get-WinUserLanguageList).LanguageTag -join ','"],
                       capture_output=True, text=True, timeout=120)
    print("    languages:", r.stdout.strip(), r.stderr.strip()[-300:], flush=True)
    tools.open_app("메모장")
    hwnd = front_window()
    korean = user32.LoadKeyboardLayoutW("00000412", 1)
    user32.PostMessageW(hwnd, 0x50, 0, korean)
    there = until(lambda: layout_of(hwnd) == 0x412, 5)
    row("the Korean keyboard is on", there, f"{layout_of(hwnd):#x}", required=False)

    def text() -> str:
        tools.press_key("ctrl+a")
        tools.press_key("ctrl+c")
        time.sleep(0.2)
        got = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"], capture_output=True, timeout=60)
        tools.press_key("End")
        return got.stdout.decode("utf-8", "replace").strip()

    for vk in b"GKS":
        tap(vk)
    typed = text()
    if "gks" in typed.lower():
        tap(0x15)  # 한/영
        tools.press_key("ctrl+a")
        for vk in b"GKS":
            tap(vk)
        typed = text()
    row("한 mode: the keys g k s are 한", "한" in typed, repr(typed), required=False)
    for name, words in (("English", "Hello World abc 123!"), ("Korean", "안녕하세요 반갑습니다"), ("an address", "https://www.naver.com/"), ("long", "가나다 ABC def 12,000원 " * 6)):
        tools.press_key("ctrl+a")
        said, s = timed(tools.type_text, words)
        got = text()
        row(f"in 한 mode, {name} goes in as it is", got == words.strip(), f"{s:.2f} s {said!r} {got[:80]!r}")
    # a syllable that is still being put together when Triple begins
    tools.press_key("ctrl+a")
    for vk in b"GKS":
        tap(vk)
    tools.type_text("abc")
    row("behind a syllable that is not finished", text().endswith("abc"), repr(text()))
    tools.press_key("ctrl+a")
    tools.press_key("y")
    row("a letter key is that letter", text() == "y", repr(text()))
    tools.press_key("ctrl+a")
    for vk in b"GKS":
        tap(vk)
    row("and the keyboard is in 한 mode again", "한" in text(), repr(text()))
    tools.press_key("ctrl+a")
    tools.press_key("BackSpace")
    tools.press_key("ctrl+s")
    ask = until(lambda: "No element" not in tools.find_element("File name:"), 5) or until(lambda: "No element" not in tools.find_element("파일 이름"), 1)
    row("ctrl+s in 한 mode", ask, tools.list_elements()[:200].replace("\n", " | "))
    tools.press_key("Escape")


def folders(tools) -> None:
    """The desktop is in OneDrive, as Windows 11 sets it up, with its Korean name."""
    import winreg

    from triple import files
    from triple.reflex import Reflex

    reflex = Reflex(tools, (5, 5))
    home = Path(os.environ["USERPROFILE"], "OneDrive")
    where = {"Desktop": home / "바탕 화면", "Personal": home / "문서", "{374DE290-123F-4565-9164-39C4925E467B}": home / "받은 것"}
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    was = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
        for name, folder in where.items():
            folder.mkdir(parents=True, exist_ok=True)
            was[name] = winreg.QueryValueEx(key, name)
            winreg.SetValueEx(key, name, 0, winreg.REG_EXPAND_SZ, str(folder))
    try:
        (where["Desktop"] / "회의록.txt").write_text("내일 3시 회의", encoding="utf-8")
        (home / "받은 것").mkdir(exist_ok=True)
        (home / "받은 것" / "계약서.txt").write_text("계약", encoding="utf-8")
        said, s = timed(tools.list_files, "바탕화면", "회의록*")
        row("a file on that desktop is found", "회의록" in said, f"{s:.2f} s {said[:150]!r}")
        said = tools.read_document("바탕화면/회의록.txt")
        row("and read", "내일 3시 회의" in said, repr(said[:100]))
        for words, there in (("바탕화면에 있는 회의록 열어줘", "회의록"), ("방금 받은 파일 열어줘", "계약서"), ("블루투스 설정 열어줘", ""), ("화면 밝기 올려줘", None), ("지금 몇 시야?", None)):
            said, s = timed(reflex, words)
            since = time.perf_counter()  # Notepad is "Untitled" until it has read the file
            while there and there not in tools._title() and time.perf_counter() - since < 3:
                time.sleep(0.02)
            row(f"without Claude: {words}", bool(said) and (there is None or there in tools._title()), f"{s:.2f} s {said!r} {tools._title()!r} {time.perf_counter() - since:.2f} s later", required=there is not None)
        said = tools.move_files([{"from": "바탕화면/회의록.txt", "to": "문서/회의/회의록.txt"}])
        row("and moved", (where["Personal"] / "회의" / "회의록.txt").exists(), repr(said[:150]))
        said, s = timed(tools.open_folder, "바탕화면")
        row("that desktop opens", said.startswith("opened"), f"{s:.2f} s {said[:120]!r}")
        print("    folders:", getattr(files, "__file__", ""), flush=True)
    finally:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            for name, (value, kind) in was.items():
                winreg.SetValueEx(key, name, 0, kind, value)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--test-machine", action="store_true", required=True)
    p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    tools.rt.overlay.confirm = lambda *a, **k: True
    for part in (folders, keyboard):
        print(f"\n== {part.__name__}", flush=True)
        try:
            part(tools)
        except Exception as exc:  # noqa: BLE001 - said, and the next one
            import traceback

            traceback.print_exc()
            row(f"{part.__name__}: the check went through", False, f"{type(exc).__name__}: {exc}")
    bad = [n for ok, required, n in ROWS if required and not ok]
    print(f"\n{sum(ok for ok, *_ in ROWS)}/{len(ROWS)}; failed: {bad or 'nothing'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
