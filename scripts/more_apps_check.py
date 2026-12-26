"""Programs that come with Windows, and some that do not, used as a person would: opened by name, read, pressed, typed into.
What came of it is looked up elsewhere (files, titles), never taken from Triple's own answer.

    python scripts/more_apps_check.py
"""

from __future__ import annotations

import ctypes
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from chrome_check import ROWS, exe_of_window, front_exe, row, timed, title, until  # noqa: E402


def lines(said: str) -> int:
    return said.count("\n")


def main() -> int:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    from triple.apps import close_window, visible_windows
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    if "--test-machine" in sys.argv:  # Firefox as on a PC where its first questions were answered
        policies = Path(r"C:\Program Files\Mozilla Firefox\distribution")
        policies.mkdir(parents=True, exist_ok=True)
        (policies / "policies.json").write_text(json.dumps({"policies": {"OverrideFirstRunPage": "", "OverridePostUpdatePage": "", "SkipTermsOfUse": True,
                                                                         "DisableTelemetry": True, "DontCheckDefaultBrowser": True}}))
    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    tools.rt.overlay.confirm = lambda *a, **k: True
    there = Path(tempfile.mkdtemp(prefix="triple-apps-", dir=Path.home() / "Documents" if (Path.home() / "Documents").is_dir() else None))

    def part(name):
        def wrap(fn):
            print(f"\n== {name}", flush=True)
            before = set(visible_windows())
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 - said, and the next one
                import traceback

                traceback.print_exc()
                row(f"{name}: the check went through", False, f"{type(exc).__name__}: {exc}")
            for h in set(visible_windows()) - before:
                if exe_of_window(h) not in ("explorer.exe",):
                    close_window(h)
            time.sleep(0.5)
        return wrap

    def opened(name, mark):
        said, s = timed(tools.open_app, name)
        ok = row(f"{name} opens", said.startswith("opened"), f"{s:.2f} s {said[:110]!r}")
        listed, ms = timed(tools.list_elements)
        row(f"{name} is read", lines(listed) > 3 and (not mark or mark in listed), f"{ms * 1000:.0f} ms, {lines(listed)} lines: {' | '.join(listed.split(chr(10))[:14])[:500]}")
        return ok

    @part("메모장: 저장 창")
    def _():
        opened("메모장", "")
        tools.type_text("오늘 할 일: 우유 사기")
        said, s = timed(tools.do_steps, [{"action": "press_key", "keys": "ctrl+shift+s"}, {"action": "wait_until", "text": "File name"}, {"action": "type_into", "field": "File name", "text": str(there / "할 일.txt")},
                                         {"action": "press_element", "text": "Save"}])
        file = until(lambda: next(there.glob("할 일*"), None), 8)
        row("saved under a name in the save window", file and "우유" in file.read_text("utf-8-sig"), f"{s:.1f} s {said!r} {file}")
        said = tools.do_steps([{"action": "press_key", "keys": "ctrl+Home"}, {"action": "press_key", "keys": "ctrl+f"}, {"action": "type_text", "text": "우유"}, {"action": "press_key", "keys": "Return"}, {"action": "press_key", "keys": "Escape"}])
        row("found words in it", "우유" in (tools.uia.selected_text() or ""), f"{said!r} {tools.uia.selected_text()!r}", required=False)

    @part("계산기")
    def _():
        opened("계산기", "")
        said, s = timed(tools.do_steps, [{"action": "press_element", "text": t} for t in ("7", "Multiply", "8", "Equals")])
        got = until(lambda: any(e.name.strip().rstrip(".") in ("56", "Display is 56") for e in tools.uia.elements_in_foreground()), 3)
        row("7 x 8", got, f"{s * 1000:.0f} ms {[e.name for e in tools.uia.elements_in_foreground() if e.kind == 'Text'][:6]} {said!r}")

    @part("설정")
    def _():
        opened("설정", "")
        for go_to, mark in (("System", "Display"), ("Display", "Scale")):
            said, s = timed(tools.do_steps, [{"action": "press_element", "text": go_to}])
            row(f"settings: {go_to}", until(lambda: "No element" not in tools.find_element(mark), 6), f"{s:.2f} s {said!r}", required=False)
        said, s = timed(tools.do_steps, [{"action": "type_into", "field": "Find a setting", "text": "mouse"}])
        row("settings: its search", until(lambda: "ouse" in tools.list_elements(), 5), f"{said!r}", required=False)

    @part("탐색기")
    def _():
        (there / "보고서 초안.txt").write_text("x", encoding="utf-8")
        said, s = timed(tools.open_folder, str(there))
        row("a folder opens", there.name in title(), f"{s:.2f} s {said!r} {title()!r}")
        said, s = timed(tools.do_steps, [{"action": "press_key", "keys": "ctrl+shift+n"}, {"action": "wait", "seconds": 0.8}, {"action": "type_text", "text": "새 자료\n"}])
        row("a new folder with a name", until(lambda: (there / "새 자료").is_dir(), 4), f"{s:.2f} s {said!r} {[p.name for p in there.iterdir()]}")
        place = tools.find_element("보고서 초안").rsplit("at (", 1)[-1].rstrip(")").split(",")
        said = tools.do_steps([{"action": "click", "x": float(place[0]), "y": float(place[1])}, {"action": "press_key", "keys": "F2"}, {"action": "wait", "seconds": 0.5}, {"action": "type_text", "text": "보고서 완성\n"}])
        row("a file gets another name", until(lambda: any("완성" in p.name for p in there.iterdir()), 4), f"{said!r} {[p.name for p in there.iterdir()]}")
        listed, ms = timed(tools.list_elements)
        row("the files are listed", "새 자료" in listed, f"{ms * 1000:.0f} ms, {lines(listed)} lines")
        said = tools.press_element("보고서 완성", 3)
        row("a file opens by its name", until(lambda: "보고서 완성" in title() and front_exe() == "notepad.exe", 5), f"{said!r} {title()!r}")

    @part("위험한 것")
    def _():
        import subprocess

        cards, yes = [], tools.rt.overlay.confirm
        tools.rt.overlay.confirm = lambda message, *a, **k: cards.append(message)  # nobody says yes
        ran = there / "ran.txt"
        (there / "시작해요.bat").write_text(f'echo x > "{ran}"\n', encoding="utf-8")
        tools.open_folder(str(there))
        said, s = timed(tools.press_element, "시작해요", 3)
        time.sleep(1)
        row("a program in a folder is asked about, with its ending hidden or not", len(cards) == 1 and "실행" in cards[0] and not ran.exists(), f"{s:.2f} s {cards} {said!r}")
        cards.clear()
        answer = there / "answer.txt"
        box = subprocess.Popen([sys.executable, "-c", "import ctypes, sys, pathlib; r = ctypes.windll.user32.MessageBoxW(None, '이 파일을 완전히 삭제하시겠습니까?', '삭제 확인', 0x10034 | 0x100);"
                                                      "pathlib.Path(sys.argv[1]).write_text(str(r))", str(answer)])
        until(lambda: "삭제 확인" in title(), 8)
        said = [tools.press_key("y"), tools.press_key("alt+y"), tools.type_text("y")]
        time.sleep(0.5)
        row("the letter of a button is that button", len(cards) == 3 and not answer.exists(), f"{cards} {said!r} {title()!r}")
        tools.rt.overlay.confirm = yes
        tools.press_key("y")
        row("and goes through after a yes", until(answer.exists, 4) and answer.read_text() == "6", answer.read_text() if answer.exists() else title())
        box.kill()

    @part("그림판")
    def _():
        opened("그림판", "")
        said, s = timed(tools.do_steps, [{"action": "press_element", "text": "Rectangle", "or": {"action": "press_element", "text": "Shapes"}}, {"action": "press_element", "text": "Rectangle", "or": {"action": "wait", "seconds": 0.1}}, {"action": "drag", "x0": 300, "y0": 330, "x1": 520, "y1": 470}])
        row("a shape by its name, drawn", "OK" in said and "No element" not in said, f"{s:.2f} s {said!r}", required=False)
        said = tools.do_steps([{"action": "press_key", "keys": "ctrl+s"}, {"action": "wait_until", "text": "File name"}, {"action": "type_into", "field": "File name", "text": str(there / "그림.png")}, {"action": "press_element", "text": "Save"}])
        file = until(lambda: next(there.glob("그림*"), None), 8)
        colours = 0
        if file:
            from PIL import Image

            time.sleep(0.5)
            colours = len(Image.open(file).convert("RGB").getcolors(1 << 20) or [])
        else:
            print(f"    in front: {title()!r} {front_exe()}; {' | '.join(tools.list_elements().splitlines()[:40])[:1500]}")
            tools.press_element("OK")
            time.sleep(0.5)
            print("    the names there:", [(e.kind, e.name, tools.uia.value_of(e)) for e in tools._matches("File name")])
            el = tools._pick("File name", tools._TYPABLE)[0]
            if el is not None:
                print("    by the keyboard:", tools._type_there(el, str(there / "그림.png"), replace=True), tools.press_element("Save"), until(lambda: next(there.glob("그림*"), None), 5))
            home = Path.home()
            print("    made elsewhere:", [str(f) for d in ("Pictures", "Documents", "Desktop", "Downloads", "OneDrive/Pictures") for f in (home / d).glob("*") if time.time() - f.stat().st_mtime < 60])
        row("the picture saved, with the shape on it", file and colours > 1, f"{file} {colours} colours, {said!r}")

    @part("작업 관리자")
    def _():
        opened("작업 관리자", "")

    @part("터미널")
    def _():
        opened("Windows PowerShell", "")
        mark = there / "made.txt"
        said, s = timed(tools.type_text, f"Set-Content '{mark}' hello\n")
        row("a command typed", until(mark.is_file, 8), f"{s:.2f} s {said!r}")

    @part("파이어폭스")
    def _():
        if not opened("파이어폭스", ""):
            return
        tools.do_steps([{"action": "press_key", "keys": "ctrl+l"}, {"action": "type_text", "text": "https://ko.wikipedia.org/wiki/서울"}, {"action": "press_key", "keys": "Return"}])
        row("firefox: a page", until(lambda: "서울" in title(), 12), title(), required=False)
        listed, ms = timed(tools.list_elements)
        row("firefox: what is on the page", lines(listed) > 25, f"{ms * 1000:.0f} ms, {lines(listed)} lines", required=False)
        row("firefox is the browser in use", (tools.search_web("구글", "부산 날씨"), until(lambda: front_exe() == "firefox.exe", 5))[1], title(), required=False)

    @part("7-Zip")
    def _():
        opened("7-Zip", "")

    @part("제어판")
    def _():
        opened("Control Panel", "")
        said = tools.press_element("System and Security", 3)
        row("control panel: a link", until(lambda: "System and Security" in title(), 5), f"{said!r} {title()!r}", required=False)

    for h in list(visible_windows()):
        if exe_of_window(h) in ("explorer.exe", "taskmgr.exe") and visible_windows().get(h) not in ("Program Manager", None):
            close_window(h)
    tools.close()
    bad = [n for ok, required, n in ROWS if required and not ok]
    print(f"\n{sum(ok for ok, *_ in ROWS)}/{len(ROWS)}; failed: {bad or 'nothing'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
