"""Windows end to end: the features that need real Windows, on a real desktop.

It really clicks and types: it opens Notepad, drives it through Triple's MCP server in LIVE mode (the
path Claude uses), reads Notepad's text back through Windows UI Automation, and checks the overlay,
screen capture, the voice, the hotkeys, the Triple pane's bridge and the CLI. CI runs it on windows-latest;
on your own PC, run it only when you can leave the mouse and keyboard alone for a minute:

    .\\.venv\\Scripts\\python scripts\\windows_check.py [--shots folder]

Exit code 1 when a required check fails. Checks that need hardware a CI machine lacks (speakers, a
microphone) are reported but not required.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

RESULTS: list[tuple[str, bool, bool, str]] = []
ROOT = Path(__file__).resolve().parents[1]
# The server as the user runs it; when a call hangs, where every thread stands comes out every minute and a half.
SERVER = ["-c", "import faulthandler, sys; faulthandler.dump_traceback_later(90, repeat=True); "
                "from triple.cli import main; sys.argv[0] = 'triple'; sys.exit(main())", "mcp"]


def report(name: str, ok: bool, detail: str = "", required: bool = True) -> None:
    RESULTS.append((name, ok, required, detail))
    mark = "PASS" if ok else ("FAIL" if required else "note")
    print(f"  {mark}  {name}{'  - ' + detail if detail else ''}", flush=True)


def guarded(name: str, required: bool = True):
    def wrap(fn):
        def run(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as exc:  # noqa: BLE001 - a check that raises has failed, the rest still run
                report(name, False, f"{type(exc).__name__}: {exc}", required)
        return run
    return wrap


# screen and overlay ----------------------------------------------------------------------------
@guarded("screen capture")
def check_screen(shots: Path) -> None:
    from triple.screen import Screen, settle

    s = Screen()
    img = s.screenshot()
    t = time.perf_counter()
    s.signature()
    look_ms = (time.perf_counter() - t) * 1000
    changed, seconds = settle(s.signature)
    img.save(shots / "1-desktop.png")
    report("screen capture", img.size[0] > 0, f"{img.size[0]}x{img.size[1]}, a look {look_ms:.0f} ms, "
           f"a still screen settled in {seconds:.2f}s")


@guarded("overlay (tkinter, excluded from capture)")
def check_overlay(shots: Path) -> None:
    from triple.overlay import Overlay, make_overlay
    from triple.screen import Screen

    g = Screen().geometry
    o = make_overlay(True, g.left, g.top, g.width, g.height)
    report("overlay starts", isinstance(o, Overlay), type(o).__name__)
    o.set_mode(True)
    o.set_state("working")
    o.status("트리플 Windows 점검")
    o.mark(g.left + 200, g.top + 200, "left_click")
    o.annotate(g.left + 400, g.top + 300, "여기를 누르세요")
    time.sleep(1.0)
    shot = Screen().screenshot()
    shot.save(shots / "2-overlay-hidden-from-capture.png")
    o.close()
    report("overlay draws and closes", True, "the screenshot above should NOT show it (excluded from capture)")


@guarded("fast paths: programs, numbers, reading, files, sheets")
def check_fast_paths(shots: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    from triple import files, ocr, sheets
    from triple.apps import Apps
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    apps = Apps(shots / "apps.json")
    apps.refresh()
    names = [n for n, _ in (apps._names or {}).values()]
    report("programs listed from the Start menu", len(names) > 5, f"{len(names)}: {', '.join(names[:6])}")

    img = Image.new("RGB", (700, 160), "white")
    ImageDraw.Draw(img).text((40, 50), "Start Game", fill="black", font=ImageFont.truetype("arial.ttf", 40))
    t = time.perf_counter()
    lines = ocr.read(img)
    report("reading words from a picture (Windows OCR)", bool(ocr.matching(lines, "Start Game")),
           f"available: {ocr.available()}, {(time.perf_counter() - t) * 1000:.0f} ms, {lines}")
    if not lines and ocr._worker is not None:
        try:
            ocr._worker.submit(ocr._recognize, img).result(10)
        except Exception as exc:  # noqa: BLE001 - say why
            print(f"        {type(exc).__name__}: {exc}")

    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    tools.rt.overlay.confirm = lambda *a, **k: True
    try:
        t = time.perf_counter()
        said = tools.open_app("메모장")
        report("open_app: a program by its Korean name", said.startswith("opened") and "otepad" in said,
               f"{said[:80]} in {time.perf_counter() - t:.2f}s")
        said = tools.list_elements()
        report("list_elements numbers the window", re.search(r"^\d+ File \(MenuItem\)", said, re.M) is not None,
               said[:120].replace("\n", " | "))
        m = re.search(r"^(\d+) File \(MenuItem\)", said, re.M)
        if m:
            said = tools.press_number(int(m.group(1)))
            report("press_number", said.startswith("pressed File"), said[:80])
            tools.press_key("Escape", 2)
        long = "가나다 abc 0123456789 " * 12 + "끝"
        t0 = time.perf_counter()
        said = tools.do_steps([{"action": "press_key", "keys": "ctrl+a"}, {"action": "press_key", "keys": "BackSpace"},
                               {"action": "type_text", "text": f"첫 줄\n{long}\n{long}\n셋"}])
        took = (time.perf_counter() - t0) * 1000
        want = f"첫 줄\n{long}\n{long}\n셋"
        same, until = False, time.perf_counter() + 6
        while not same and time.perf_counter() < until:
            same = notepad_text().replace("\r\n", "\n").replace("\r", "\n") == want
            time.sleep(0.05)
        report("long text arrives whole and in order", same, f"{took:.0f} ms; {notepad_text()[:60]!r}")
        said = tools.type_text("지울 글")
        typed = notepad_text()
        try:
            caret = repr(tools.uia.text_before_caret(4))
        except Exception as exc:  # noqa: BLE001 - shown in the report
            caret = repr(exc)
        undone = tools.undo_last()
        report("undo_last takes typed text back", "지울 글" in typed and "지울 글" not in notepad_text(), f"{said}; {undone}; before the cursor: {caret}")
        report("task_steps keeps the length, not the text", "(4자)" in tools.steplog.recent()
               and "지울 글" not in tools.steplog.recent(), tools.steplog.recent(3).replace("\n", " | ")[:200])

        import uiautomation as auto

        from triple.apps import visible_windows

        subprocess.Popen(["mspaint.exe"])
        until = time.time() + 40  # this PC is busy: once Paint was not there after 4 s, and Notepad had nothing to be behind of
        while time.time() < until and not any("Paint" in t for t in visible_windows().values()):
            time.sleep(0.2)
        time.sleep(2)
        behind = tools.use_window("Notepad")
        report("use_window brings a window to the front", "is in front" in behind
               and auto.GetForegroundControl().ClassName == "Notepad", behind[:100])
        report("use_window: and the other one", "is in front" in tools.use_window("Paint"), required=False)
        tools._mode_file, tools._approved = shots / "mode.json", "background"
        from triple.runtime import write_mode

        write_mode("background", tools._mode_file)
        said = tools.use_window("Notepad")
        field = tools.type_into("Text Editor", "뒤에서 쓴 글")
        front = auto.GetForegroundControl().Name
        report("works in a window behind the user's own", "뒤에서 쓴 글" in notepad_text() and "Paint" in front,
               f"{said[:60]}; {field}; in front: {front}")
    finally:
        for exe in ("notepad.exe", "mspaint.exe"):
            subprocess.run(["taskkill", "/f", "/im", exe], capture_output=True)
        tools.close()

    from triple.schedule import Schedules, cancel_schedule, run_powershell, schedule_task

    store = Schedules(shots / "watch.json")
    said = schedule_task("다운로드 폴더에 파일이 생기면", "알려줘", store=store)
    state = run_powershell("(Get-ScheduledTask -TaskPath '\\Triple\\').Settings | "
                           "ForEach-Object { $_.ExecutionTimeLimit + ' ' + $_.MultipleInstances }").stdout.strip()
    cancel_schedule(1, store=store)
    report("a schedule that waits for a file is registered, without a time limit", "PT0S IgnoreNew" in state, f"{said} | {state}")

    from triple.monitors import check_monitors

    good, lines = check_monitors()
    report("the pointer goes where Triple points, on every monitor", good, " ".join(lines)[:300])

    from triple.watchfor import TextWatch, screen_texts

    page = shots / "wait.html"
    page.write_text("<meta charset=utf-8><title>기다림</title><p id=p>대기</p><script>setTimeout(()=>{p.textContent="
                    "'내려받기 완료됨'},9000)</script>", encoding="utf-8")
    watch = TextWatch({"text": "내려받기 완료"}, screen_texts)
    browser = subprocess.Popen([find_browser(), "--no-first-run", "--new-window", "--force-renderer-accessibility",
                                f"--user-data-dir={shots / 'wait-profile'}", page.resolve().as_uri()])
    came, t = "", time.perf_counter()
    try:
        while not came and time.perf_counter() - t < 25:
            time.sleep(1)
            came = watch.look()
    finally:
        browser.kill()
    report("words that come up on the screen are noticed", bool(came), f"after {time.perf_counter() - t:.0f}s")

    behind_another(shots)

    folder = files.resolve("다운로드") / "triple-check"
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(100):
        (folder / f"{i}.txt").write_text(str(i))
    t = time.perf_counter()
    said = files.carry_out(files.plan([{"from": f"다운로드/triple-check/{i}.txt", "to": f"다운로드/triple-check/모음/{i}.txt"}
                                       for i in range(100)]))
    took = time.perf_counter() - t
    back = files.undo()
    report("100 files moved and put back", said.startswith("moved 100") and back == "put back 100 file(s)",
           f"{took * 1000:.0f} ms; {back}")
    book = folder / "표.xlsx"
    said = sheets.write(sheets.plan(str(book), "A1", [["이름", 1]]))
    report("a spreadsheet written and read without Excel", "이름\t1" in sheets.read(str(book)), said)
    import shutil

    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)  # the one above still works in the Notepad that is closed
    for turn, wait in enumerate((1.5, 0.3, 0.0)):  # also when somebody is quick: chosen, and Delete at once
        three = folder / f"지울 것 {turn}"
        three.mkdir()
        for name in ("하나.txt", "둘.txt", "셋.txt"):
            (three / name).write_text("x", encoding="utf-8")
        window = subprocess.Popen(["explorer.exe", str(three)])
        cards: list[str] = []
        looks: list[tuple] = []
        until = time.monotonic() + 15
        while time.monotonic() < until and three.name not in tools._title():
            time.sleep(0.3)
        time.sleep(1.5)
        truth = "not asked"  # it takes time: the others are about being quick
        for _ in range(5):
            tools.press_key("ctrl+a")
            time.sleep(wait)
            if wait < 1:
                break
            truth = chosen_in(three.name)
            if truth.count("txt") == 3 or truth.count(",") == 2:  # a window that has just come up let go of it (seen twice on the test PC)
                break
        ask, tools.rt.overlay.confirm = tools.rt.overlay.confirm, lambda message, *a, **k: cards.append(message) or False
        real = tools.uia.elements_in_foreground

        def look(*a, **k):
            began = time.monotonic()
            got = real(*a, **k)
            looks.append((round((time.monotonic() - began) * 1000), len(got), [(e.name, e.state) for e in got if e.kind in ("ListItem", "DataItem")][:4], k))
            return got

        tools.uia.elements_in_foreground = look
        said = tools.press_key("Delete")
        del tools.uia.elements_in_foreground
        tools.rt.overlay.confirm = ask
        report(f"2.8.1: the card names the files that are chosen in Explorer ({wait} s after they were)",
               bool(cards) and "고른 것" in cards[0] and all(n in cards[0] for n in ("하나", "둘", "셋")) and len(list(three.iterdir())) == 3,
               f"{cards} {said!r} in {tools._title()!r}; Explorer itself: {truth}, now {chosen_in(three.name)}; looks {looks} {getattr(tools.uia, 'last_quick_error', '')}")
        if three.name in tools._title():
            tools.press_key("alt+F4")
        time.sleep(1)
        window.poll()
    shutil.rmtree(folder, ignore_errors=True)


# what is new in 2.10.0 --------------------------------------------------------------------------------
@guarded("2.10.0: shown how, the speed of the mouse, a list row by row, pictures, a command that empties a file")
def check_2100(shots: Path) -> None:
    import shutil
    import threading

    import openpyxl
    from PIL import Image
    from pynput.keyboard import Controller as Keys, Key
    from pynput.mouse import Button, Controller as Mouse

    from triple import files, pace, pictures
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime
    from triple.learn import Skills
    from triple.runtime import write_mode
    from triple.screen import Screen

    folder = files.resolve("다운로드") / "triple-2100"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    tools = DirectTools(Config(live=True, overlay=True), build_default_runtime)
    tools._mode_file = shots / "mode-2100.json"
    cards: list[str] = []
    answer = [True]
    tools.rt.overlay.confirm = lambda message, *a, **k: cards.append(str(message)) or answer[0]
    mouse, keys, guard = Mouse(), Keys(), tools.rt.guard
    try:
        subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], capture_output=True)
        tools.open_app("메모장")
        write_mode("guide", tools._mode_file)

        def user_presses(name: str, then: str = "") -> None:  # the real mouse; Windows marks it as made by a program, so Triple is told that it was the user's
            time.sleep(1.5)
            spot = next(e for e in tools.uia.elements_in_foreground(200) if e.name == name).center
            mouse.position = spot
            time.sleep(0.2)
            Screen().screenshot().save(shots / "shown-how.png")
            mouse.click(Button.left)
            guard.on_press(*spot, injected=False)
            time.sleep(0.4)
            keys.type(then)

        threading.Thread(target=user_presses, args=("File",), daemon=True).start()
        before = notepad_text()
        t = time.perf_counter()
        said = tools.show_step("File", "여기서 '파일'을 눌러요", wait_s=15)
        took = time.perf_counter() - t
        report("2.10.0: shown a button, it waits for the user's own press and goes on", said.startswith("OK, the user pressed 'File'") and took < 8, f"{took:.1f} s; {said}")
        keys.tap(Key.esc)
        time.sleep(0.4)
        threading.Thread(target=user_presses, args=("Text Editor", "hello"), daemon=True).start()
        said = tools.show_step("Text Editor", "여기에 인사를 적어요", wait_s=20)
        report("2.10.0: shown a field, it goes on when the user has filled it in", said.startswith("OK, the user filled in") and "hello" in notepad_text(), f"{said}; {notepad_text()[:40]!r}")
        refused = tools.type_text("내가 씀")
        report("2.10.0: nothing is pressed or typed in guide mode", refused.startswith("Guide mode") and "내가 씀" not in notepad_text() and before == "", refused[:60])

        write_mode("drive", tools._mode_file)
        g = tools.rt.screen.geometry
        (w, h), times = g.shot_size, {}
        for way in ("instant", "slow"):
            pace.change(way, "fast", tools._mode_file)
            tools.click(w * 0.45, h * 0.45)
            t = time.perf_counter()
            tools.move(w * 0.9, h * 0.9)
            times[way] = round((time.perf_counter() - t) * 1000)
        pace.change("usual", "fast", tools._mode_file)
        report("2.10.0: '천천히' and '빨리' change how the mouse moves at once", times["slow"] > times["instant"] + 100, str(times))

        book = openpyxl.Workbook()
        for row in (["이름", "날짜"], ["김민수", "3일"], ["이영희", "4일"], ["박철수", "5일"]):
            book.active.append(row)
        book.save(folder / "명단.xlsx")
        tools.press_key("ctrl+a")
        tools.press_key("Delete")
        Skills().save("점검 줄마다", [{"action": "tool", "tool": "type_text", "given": {"text": "{이름}님 {날짜}에 만나요\n"}}], said="{이름}님 {날짜}에 만나요 적어줘", blanks={"이름": "김민수", "날짜": "3일"})
        cards.clear()
        t = time.perf_counter()
        said = tools.run_rows("점검 줄마다", str(folder / "명단.xlsx"))
        ms = (time.perf_counter() - t) * 1000
        text = notepad_text()
        once = all(text.count(line) == 1 for line in ("김민수님 3일에 만나요", "이영희님 4일에 만나요", "박철수님 5일에 만나요"))
        report("2.10.0: a learned task for each row of an Excel list, with one card, without Claude", said.startswith("OK, done for 3") and once and len(cards) == 1, f"{ms:.0f} ms; {said}; {text[:90]!r}; {cards}")
        said = tools.run_rows("점검 줄마다", str(folder / "명단.xlsx"))
        report("2.10.0: no row is done twice", said.startswith("Nothing to do") and notepad_text() == text, said[:90])

        lying = Image.effect_noise((3000, 2000), 60).convert("RGB")
        about = Image.Exif()
        about[0x0112] = 6  # it was taken upright
        about.get_ifd(0x8825).update({1: "N", 2: (37.0, 30.0, 0.0), 3: "E", 4: (127.0, 0.0, 0.0)})
        lying.save(folder / "사진.jpg", quality=95, exif=about)
        was = (folder / "사진.jpg").stat().st_size
        said = tools.change_picture([str(folder / "사진.jpg")], size="500KB", strip=True)
        made = [p for p in folder.glob("*.jpg") if p.name != "사진.jpg"]
        fine = len(made) == 1 and made[0].stat().st_size <= 500 * 1024 and not pictures.where_taken(made[0]) and Image.open(made[0]).height > Image.open(made[0]).width
        report("2.10.0: a photo made smaller, upright, without where it was taken; the first one as it was", fine and (folder / "사진.jpg").stat().st_size == was and bool(pictures.where_taken(folder / "사진.jpg")), said[:200])
        back = tools.undo_last()
        report("2.10.0: and taken back", not [p for p in folder.glob("*.jpg") if p.name != "사진.jpg"], back[:90])

        keep = folder / "중요.txt"
        keep.write_text("지우면 안 됨", encoding="utf-8")
        shell = subprocess.Popen(["cmd.exe", "/k", "cd /d " + str(folder)], creationflags=subprocess.CREATE_NEW_CONSOLE)
        until = time.time() + 15
        while time.time() < until and "cmd" not in tools._title().lower():
            tools.use_window("cmd.exe")
            time.sleep(0.4)
        cards.clear()
        answer[0] = False
        typed = tools.type_text("type nul > 중요.txt")
        entered = tools.press_key("Return")
        time.sleep(1)
        report("2.10.0: a command that empties a file is asked about, and a no keeps the file", bool(cards) and keep.read_text(encoding="utf-8") == "지우면 안 됨", f"{cards}; {typed[:60]}; {entered[:80]}; {tools._title()!r}")
        shell.kill()
    finally:
        write_mode("drive", tools._mode_file)
        Skills().remove("점검 줄마다")
        subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], capture_output=True)
        tools.close()
        shutil.rmtree(folder, ignore_errors=True)


# design and code: a canvas, slides, a code editor ------------------------------------------------------
CANVAS = """<meta charset=utf-8><title>캔버스 대기</title><body style="margin:0"><canvas id=c></canvas><script>
c.width=innerWidth;c.height=innerHeight;const d=c.getContext('2d'),X=Math.round(c.width*.61),Y=Math.round(c.height*.47);
d.fillStyle='#ff00ff';d.fillRect(X-3,Y-3,6,6);let from;
c.onpointerdown=e=>{from=[e.clientX-X,e.clientY-Y];document.title='캔버스 '+(Math.max(...from.map(Math.abs))<=3?'맞음':'빗나감')
+' '+from.map(Math.round)};</script>"""


@guarded("design: a small handle on a canvas")
def check_canvas(shots: Path) -> None:
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    page = shots / "canvas.html"
    page.write_text(CANVAS, encoding="utf-8")
    # A small picture of the screen, as on a 4K monitor: one of its points stands for several real ones.
    tools = DirectTools(Config(live=True, overlay=False, screenshot_long_edge=500), build_default_runtime)
    browser = subprocess.Popen([find_browser(), "--no-first-run", "--new-window", "--force-renderer-accessibility",
                                f"--user-data-dir={shots / 'canvas-profile'}", page.resolve().as_uri()])

    def handle(img):
        w, h = img.size
        px = img.convert("RGB").load()
        hits = [(x, y) for y in range(h) for x in range(w) if px[x, y][0] > 200 and px[x, y][1] < 90 and px[x, y][2] > 200]
        if not hits:
            return None
        xs, ys = [x for x, _ in hits], [y for _, y in hits]
        print(f"        {len(hits)} points, x {min(xs)}-{max(xs)}, y {min(ys)}-{max(ys)} of {w}x{h}")
        return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2) if max(xs) - min(xs) < 40 else None

    try:
        until = time.time() + 40  # a browser's first start on a busy PC; and another browser's window may be in front of it
        while time.time() < until and "캔버스" not in tools._title():
            tools.use_window("캔버스")
            time.sleep(0.5)
        tools.settle()
        w, h = tools.rt.screen.geometry.shot_size
        spot, said = None, ""
        for x0, y0 in ((w * i / 4, h * j / 4) for j in range(4) for i in range(4)):
            spot = handle(tools.show_zoom(x0, y0, x0 + w / 4, y0 + h / 4))
            if spot:
                break
        if spot:
            said = tools.click(*spot, in_zoom=True)
            time.sleep(1)
        report("design: a 6-pixel handle on a canvas is hit through zoom", "맞음" in browser_title(),
               f"{spot} {said}; {browser_title()[:50]}")
    finally:
        browser.kill()
        tools.close()


@guarded("slides without PowerPoint")
def check_slides() -> None:
    from triple import files, slides

    path = files.resolve("다운로드") / "triple-check.pptx"
    try:
        t = time.perf_counter()
        said = slides.write(slides.plan(str(path), [{"add": "content", "title": f"제목 {i}", "body": ["가", "나"]} for i in range(30)]))
        took = (time.perf_counter() - t) * 1000
        slides.write(slides.plan(str(path), [{"replace": "제목 7", "with": "바뀐 제목"}]))
        text = slides.read(str(path))
        report("30 slides made, one changed and read back, without PowerPoint", "바뀐 제목" in text and "slide 30 " in text,
               f"{took:.0f} ms; {said}")
    finally:
        for f in path.parent.glob("triple-check*.pptx"):
            f.unlink()


@guarded("code in VS Code", required=False)
def check_code(shots: Path) -> None:
    from triple import workapps
    from triple.clipboard import Clipboard
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    board = Clipboard()
    board.put("사용자가 복사한 글")
    report("the clipboard is read and written", board.text() == "사용자가 복사한 글")
    if workapps.find_editor("vscode") is None:
        report("VS Code", False, "not on this Windows", required=False)
        return
    user = Path(os.environ["APPDATA"]) / "Code" / "User"
    user.mkdir(parents=True, exist_ok=True)
    if not (user / "settings.json").exists():
        (user / "settings.json").write_text('{"security.workspace.trust.enabled": false, "workbench.startupEditor": "none", '
                                            '"telemetry.telemetryLevel": "off", "update.mode": "none", '
                                            '"chat.disableAIFeatures": true}', encoding="utf-8")
    file = shots.resolve() / "triple_check_code.py"
    file.write_text("# one\n# two\n# three\n", encoding="utf-8")
    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    tools.rt.overlay.confirm = lambda *a, **k: True
    code = "def f(x):\n    if x:\n        return [x, (1, 2), {\"a\": 'b'}]\n    return None\n"
    try:
        t = time.perf_counter()
        said = tools.open_code(str(file), 3, "vscode")
        report("code: a file opens in VS Code", said.startswith("opened"), f"{said[:120]!r} in {time.perf_counter() - t:.1f}s")
        time.sleep(5)
        el = tools._focused()
        print(f"        in focus: {el}")
        typed = tools.type_text(code)
        time.sleep(1)
        saved = tools.press_key("ctrl+s")
        time.sleep(2)
        got = file.read_text(encoding="utf-8").replace("\r\n", "\n")
        report("code: goes in whole at the line, brackets and indents once", got == "# one\n# two\n" + code + "# three\n",
               f"{typed}; {saved}; {got!r}")
        report("code: the user's clipboard is as it was", board.text() == "사용자가 복사한 글")
        tools.screenshot().save(shots / "8-code.png")
        def saved(want) -> tuple[bool, str]:
            tools.press_key("ctrl+s")
            until, got = time.perf_counter() + 5, ""
            while time.perf_counter() < until:
                got = file.read_text(encoding="utf-8")
                if want(got):
                    return True, got
                time.sleep(0.2)
            return False, got

        again = tools.open_code(str(file), 1, "vscode")
        time.sleep(1.5)
        before = file.read_text(encoding="utf-8")
        tools.press_key("ctrl+shift+k")  # delete this line: a shortcut with shift and a letter
        good, got = saved(lambda t: t == before.replace("# one\n", "", 1))
        report("code: ctrl+shift+k reaches the editor", good, f"{again[:50]!r}; {got!r}")
        before = got
        steps = [tools.press_key("ctrl+shift+p"), tools.type_text("Transform to Uppercase")]
        time.sleep(0.7)
        print("        on the screen:", [ln.text for ln, _ in tools._read()][:14], steps)
        steps = tools.press_key("Escape")
        tools.do_steps([{"action": "press_key", "keys": "ctrl+a"}])
        steps = tools.do_steps([{"action": "press_key", "keys": "ctrl+shift+p"},
                                {"action": "type_text", "text": "Transform to Uppercase"},
                                {"action": "press_key", "keys": "Return"}])
        time.sleep(1.5)
        good, got = saved(lambda t: t == before.upper())
        report("code: a command by its name", good, f"{steps!r}; {got!r}")
        print("        on the screen at the end:", [ln.text for ln, _ in tools._read()][:14])
    finally:
        subprocess.run(["taskkill", "/f", "/im", "Code.exe"], capture_output=True)
        tools.close()


@guarded("a table typed with tabs", required=False)
def check_table_typing() -> None:
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    try:
        tools.open_app("메모장")
        text = "\n".join("\t".join(f"r{r}c{c}" for c in range(5)) for r in range(10))
        t = time.perf_counter()
        said = tools.type_text(text)
        took = time.perf_counter() - t
        time.sleep(1)
        same = notepad_text().replace("\r\n", "\n").replace("\r", "\n") == text
        report("50 cells typed with tabs", same and took < 10, f"{took * 1000:.0f} ms ({took * 20:.0f} ms a cell); {said[:80]}")
    finally:
        subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], capture_output=True)
        tools.close()


# the MCP server in LIVE mode on Notepad ------------------------------------------------------------
def notepad_text() -> str:
    import uiautomation as auto

    win = auto.WindowControl(searchDepth=1, ClassName="Notepad")
    if not win.Exists(5):
        raise RuntimeError("no Notepad window")
    for ctrl in (win.EditControl(searchDepth=6), win.DocumentControl(searchDepth=6)):
        if ctrl.Exists(1):
            try:
                return ctrl.GetValuePattern().Value
            except Exception:  # noqa: BLE001 - the other kind of text control
                try:
                    return ctrl.GetTextPattern().DocumentRange.GetText(-1)
                except Exception:  # noqa: BLE001
                    continue
    raise RuntimeError("Notepad's text control was not found")


def bring_to_front(class_name: str) -> bool:
    """Put a window in front, as a person's click would (Windows keeps new windows of other processes back)."""
    import uiautomation as auto

    win = auto.WindowControl(searchDepth=1, ClassName=class_name)
    if not win.Exists(10):
        return False
    try:
        win.SetActive()
        win.SetFocus()
    except Exception:  # noqa: BLE001 - try the click below anyway
        pass
    rect = win.BoundingRectangle
    auto.Click((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
    time.sleep(0.5)
    return True


def missing(res) -> bool:
    """A tool answer that means it did not find or do the thing."""
    t = text_of(res)
    return t.startswith(("No ", "Error", "Blocked", "Dry run", "The user", "More than one")) or "not found" in t


def text_of(res) -> str:
    return " ".join(getattr(c, "text", "") or "" for c in res.content)


def image_of(res) -> str:
    """The base64 picture in a tool answer (a screenshot may come with a note about changes)."""
    return next(c.data for c in res.content if c.type == "image")


def kinds(res) -> list[str]:
    return [c.type for c in res.content]


async def drive_notepad(shots: Path) -> None:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    proc = subprocess.Popen(["notepad.exe"])
    time.sleep(2.5)
    report("Notepad in front", bring_to_front("Notepad"))
    params = StdioServerParameters(command=sys.executable, args=[*SERVER, "--live"],
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()

            async def call(tool: str, args: dict):
                return await asyncio.wait_for(session.call_tool(tool, args), 200)

            res = await call("screenshot", {})
            report("MCP screenshot", "image" in kinds(res))

            found = await call("find_element", {"text": "Text Editor"})
            ftxt = text_of(found)
            m = re.search(r"\((\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)\)", ftxt)
            report("find_element (UI Automation)", bool(m), ftxt[:120])
            if m:
                res = await call("click", {"x": float(m.group(1)), "y": float(m.group(2))})
                # 0.2.2: the screen that settled, only the part that changed, or words alone when nothing did
                report("click (live) returns the settled screen", kinds(res) == ["text", "image"]
                       or "did not change" in text_of(res), text_of(res)[:80].replace("\n", " "))

            res = await call("type_text", {"text": "트리플 type_text 테스트 "})
            report("type_text (Korean, live)", not text_of(res).startswith(("Error", "Blocked", "Dry")),
                   text_of(res)[:80])
            res = await call("press_key", {"keys": "Return"})
            report("press_key", kinds(res)[0] == "text" and "Error" not in text_of(res), text_of(res)[:80])
            time.sleep(0.5)
            typed = notepad_text()
            report("Korean typed correctly (type_text)", "트리플 type_text 테스트" in typed, repr(typed[:50]))
            res = await call("do_steps", {"steps": [{"action": "type_text", "text": "do_steps 한 번에 "},
                                                    {"action": "press_key", "keys": "Return"},
                                                    {"action": "type_text", "text": "두 줄째"}]})
            time.sleep(0.5)
            typed = notepad_text()
            report("do_steps: several actions in one call", "do_steps 한 번에" in typed and "두 줄째" in typed
                   and "3. type_text" in text_of(res), repr(typed[-40:]))

            res = await call("type_into", {"field": "Text Editor", "text": "type_into 테스트"})
            report("type_into (UI Automation, no pointer)", not missing(res), text_of(res)[:100])

            time.sleep(0.5)
            text = notepad_text()
            report("Notepad really has the text", "type_text 테스트" in text or "type_into 테스트" in text,
                   repr(text[:80]))

            import uiautomation as auto

            asking = asyncio.create_task(call("confirm", {"action": "점검: 아무것도 하지 않음"}))
            await asyncio.sleep(1.5)
            front = auto.GetForegroundControl().ClassName
            res = await asking
            report("confirmation card leaves the focus in the app", front == "Notepad", front)
            report("confirmation with no click declines", "declined" in text_of(res).lower()
                   or "not approved" in text_of(res).lower(), text_of(res)[:80])
            res = await call("wait_for_change", {"timeout_seconds": 1})
            report("wait_for_change", any(w in text_of(res) for w in ("nothing changed", "settled", "nothing more changed", "changed since the last picture")),
                   text_of(res)[:80])
            res = await call("scroll", {"x": 300, "y": 300, "direction": "down", "amount": 2})
            report("scroll", "Error" not in text_of(res), text_of(res)[:60])
            res = await call("press_element", {"text": "File"})
            report("press_element (menu)", not missing(res), text_of(res)[:100], required=False)
            await call("press_key", {"keys": "Escape"})
            res = await call("press_key", {"keys": "super+l"})
            report("safety gate blocks Win+L", text_of(res).startswith("Blocked"), text_of(res)[:60])
            res = await call("annotate", {"x": 200, "y": 200, "text": "점검"})
            report("annotate", "shown" in text_of(res))
            res = await call("screenshot", {})
            if "image" in kinds(res):
                import base64

                (shots / "3-notepad-after.png").write_bytes(base64.b64decode(image_of(res)))
    finally:
        proc.kill()


@guarded("MCP server, live, on Notepad")
def check_mcp(shots: Path) -> None:
    asyncio.run(drive_notepad(shots))


# a website in a real browser -------------------------------------------------------------------------
PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>트리플 웹 점검</title></head>
<body style="font:20px sans-serif;padding:40px">
<h1>트리플 웹 점검</h1>
<label for="q">검색어</label> <input id="q" aria-label="검색어" style="font-size:20px">
<button id="go" onclick="document.title='받음: '+document.getElementById('q').value;
document.getElementById('out').textContent='받음: '+document.getElementById('q').value">보내기</button>
<p id="out"></p><a href="#done" onclick="document.title='링크 눌림'">다음 페이지</a>
<p><button onclick="setTimeout(function(){var d=document.createElement('p');d.textContent='완료됨';
document.body.appendChild(d)},1200)">천천히 끝내기</button></p>
<p><label for="pw">비밀번호</label> <input id="pw" type="password" value="secret-1234"
 style="font-size:28px;width:360px;height:48px;background:#ffffff"></p>
</body></html>"""


def browser_title() -> str:
    import uiautomation as auto

    for cls in ("Chrome_WidgetWin_1",):
        win = auto.WindowControl(searchDepth=1, ClassName=cls)
        if win.Exists(3):
            return win.Name
    return ""


def chosen_in(folder: str) -> str:
    """What Explorer itself says is chosen in the window of this folder."""
    try:
        import comtypes.client

        for window in comtypes.client.CreateObject("Shell.Application", dynamic=True).Windows():
            if window.LocationName == folder:
                return ", ".join(item.Name for item in window.Document.SelectedItems()) or "nothing"
        return "no such window"
    except Exception as exc:  # noqa: BLE001 - only told beside a failure
        return f"{type(exc).__name__}: {exc}"


def behind_another(shots: Path) -> None:
    """A password in sight is found, also after a maximized window went over it and away again; under it nobody looks for it."""
    import ctypes

    from triple.uia import WindowsUIA

    page = shots / "password.html"
    page.write_text("<meta charset=utf-8><title>암호 창</title><p style='margin-top:300px'><input type=password value=secret aria-label=암호>", encoding="utf-8")
    uia, user32 = WindowsUIA(), ctypes.windll.user32

    def look(want: bool, seconds: float = 20) -> tuple[list, int]:
        until = time.monotonic() + seconds
        while True:
            began = time.perf_counter()
            found = uia.password_rects()
            took = round((time.perf_counter() - began) * 1000)
            if bool(found) == want or time.monotonic() > until:
                return found, took
            time.sleep(0.3)

    def front(words: str) -> int:
        until = time.monotonic() + 15
        while words not in uia.foreground_title() and time.monotonic() < until:
            time.sleep(0.2)
        return uia.foreground_handle() if words in uia.foreground_title() else 0

    browser = subprocess.Popen([find_browser(), "--no-first-run", "--new-window", "--start-maximized", "--force-renderer-accessibility",
                                f"--user-data-dir={shots / 'password-profile'}", page.resolve().as_uri()])
    at_first = look(True)
    before = uia.foreground_handle()
    note = subprocess.Popen(["notepad.exe"])
    over = front("Notepad")
    user32.ShowWindow(over, 3)
    time.sleep(1)
    under = look(False, 5) if over and over != before else ([], -1)
    user32.ShowWindow(over, 9)  # its size from before: the page looks out at the sides
    time.sleep(1)
    again = look(True, 5)
    note.kill()
    browser.kill()
    report("2.8.1: a password is found wherever its window can be seen", len(at_first[0]) == 1 and under == ([], under[1]) and under[1] >= 0 and again[0] == at_first[0],
           f"alone {at_first}, under a maximized window {under}, beside a small one {again} (place, ms)")


def find_browser() -> str | None:
    for path in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
        if Path(path).exists():
            return path
    return None


async def drive_website(shots: Path) -> None:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    browser = find_browser()
    if not browser:
        report("a browser to test with", False, "neither Edge nor Chrome found")
        return
    page = shots / "page.html"
    page.write_text(PAGE, encoding="utf-8")
    profile = shots / "browser-profile"
    proc = subprocess.Popen([browser, "--no-first-run", "--no-default-browser-check", "--new-window",
                             "--force-renderer-accessibility", f"--user-data-dir={profile}", page.resolve().as_uri()])
    time.sleep(6)
    report("browser in front", bring_to_front("Chrome_WidgetWin_1"))
    params = StdioServerParameters(command=sys.executable, args=[*SERVER, "--live"],
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    config = shots / "no-cards.toml"  # a second server for the press itself: nobody is here to click the card
    config.write_text("confirm_final_presses = false\n", encoding="utf-8")
    second = StdioServerParameters(command=sys.executable, args=[*SERVER, "--live", "--no-overlay",
                                                                 "--config", str(config.resolve())], env=params.env)
    try:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session, \
                stdio_client(second) as (read2, write2), ClientSession(read2, write2) as free:
            await session.initialize()
            await free.initialize()
            report("browser opened the page", "트리플 웹 점검" in browser_title(), browser_title()[:60])
            res = await session.call_tool("find_element", {"text": "보내기"})
            report("web: find_element finds a button", "보내기" in text_of(res) and "(" in text_of(res),
                   text_of(res)[:100])
            res = await session.call_tool("type_into", {"field": "검색어", "text": "트리플"})
            report("web: type_into a text field (Korean)", not missing(res), text_of(res)[:100])
            t0 = time.perf_counter()
            res = await session.call_tool("press_element", {"text": "보내기"})
            report("web: a send button asks first, and no answer means no",
                   "did not answer" in text_of(res) and time.perf_counter() - t0 > 5 and "받음" not in browser_title(),
                   f"{text_of(res)[:80]} after {time.perf_counter() - t0:.0f}s")
            res = await free.call_tool("press_element", {"text": "보내기"})
            report("web: press_element presses a button", not missing(res), text_of(res)[:100])
            await session.call_tool("wait_for_change", {"timeout_seconds": 3})
            title = browser_title()
            report("web: the page really reacted", "받음: 트리플" in title, title[:60])
            # The same by pointer, as Claude does on a site without good names: screenshot coordinates.
            found = await session.call_tool("find_element", {"text": "다음 페이지"})
            m = re.search(r"\((\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)\)", text_of(found))
            if m:
                res = await session.call_tool("click", {"x": float(m.group(1)), "y": float(m.group(2))})
                time.sleep(1)
                report("web: click on a link by coordinates", "링크 눌림" in browser_title(), browser_title()[:60])
            else:
                report("web: click on a link by coordinates", False, text_of(found)[:100])
            await session.call_tool("press_element", {"text": "천천히 끝내기"})
            t0 = time.perf_counter()
            res = await session.call_tool("wait_until", {"text": "완료됨", "timeout_seconds": 10})
            took = time.perf_counter() - t0
            report("web: wait_until returns when something appears", "appeared" in text_of(res) and took < 6,
                   f"{text_of(res)[:60]} after {took:.1f}s")
            res = await session.call_tool("recent_changes", {"seconds": 20})
            report("recent_changes: timeline and key frames", "image" in kinds(res) and "ago at" in text_of(res),
                   text_of(res)[:80].replace("\n", " "))
            res = await session.call_tool("screenshot", {})
            if "image" in kinds(res):
                res.content = [c for c in res.content if c.type == "image"]
                import base64
                import io

                from PIL import Image

                raw = base64.b64decode(image_of(res))
                (shots / "4-website-after.png").write_bytes(raw)
                pw = await session.call_tool("find_element", {"text": "비밀번호"})
                spots = [(float(a), float(b)) for a, b in
                         re.findall(r"\(Edit\) at \((\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)\)", text_of(pw))]
                if spots:
                    img = Image.open(io.BytesIO(raw)).convert("L")
                    x, y = spots[0]
                    dark = max(img.getpixel((int(x) + dx, int(y))) for dx in (-60, -20, 0, 20, 60))
                    report("web: a password field is blacked out for Claude", dark < 30,
                           f"brightest of 5 points in the field: {dark}")
                else:
                    report("web: a password field is blacked out for Claude", False, text_of(pw)[:100])
    finally:
        proc.kill()


@guarded("a website in a real browser")
def check_website(shots: Path) -> None:
    asyncio.run(drive_website(shots))


@guarded("moving while the user is still speaking")
def check_ahead(shots: Path) -> None:
    """1.5.6 on the real desktop: the words come as they do from the microphone, no sound and no Claude."""
    from triple import apps
    from triple.ahead import Ahead
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime
    from triple.reflex import Reflex

    page = shots / "ahead.html"
    page.write_text("<!doctype html><meta charset=utf-8><title>말하는 중 점검</title><h1>점검</h1>"
                    + "".join(f"<p><button onclick=\"document.title+=' [{n}]'\">{n}</button>" for n in ("설정", "다음 단계", "보내기")),
                    encoding="utf-8")
    cfg = Config(live=True, overlay=False)
    tools = DirectTools(cfg, build_default_runtime)
    reflex, happened, ready = Reflex(tools, (400, 300)), [], []
    ahead = Ahead(reflex, lambda: cfg, on_done=lambda done, after: happened.append((done.label, after)))
    ahead.on_ready = ready.append

    def say(*parts: str, wait: float = 6.0):
        """The words so far, one part after another, then the end of the sentence: what had been done before it."""
        happened.clear()
        ready.clear()
        now = ahead.begin()
        time.sleep(1.0)
        begun = time.perf_counter()
        for part in parts:
            told = ahead._clock() - now.begun
            ahead.words(part, called=True)
            time.sleep(0.4)
        while time.perf_counter() - begun < wait and not (happened and not now.running):
            time.sleep(0.05)
        return now, [(label, round(after - told, 2)) for label, after in happened]  # seconds after its words were heard

    browser, proc = find_browser(), None
    try:
        tools.rt
        before = apps.visible_windows()
        now, did = say("메모장", "메모장 열고")
        report("ahead: a program opens before the sentence ends", len(did) == 1
               and re.search("notepad|메모장", apps.visible_windows().get(apps.front_window(), ""), re.I) is not None,
               f"{did} {apps.visible_windows().get(apps.front_window())!r}")
        opened = apps.front_window()
        out = ahead.finish(now, "메모장 열고 아니 취소")
        time.sleep(1.0)
        report("ahead: taken back when the user takes it back", opened not in apps.visible_windows(),
               f"undone {out.undone}, left {out.left}, was there before: {opened in before}")
        if not browser:
            return
        proc = subprocess.Popen([browser, "--no-first-run", "--no-default-browser-check", "--new-window",
                                 "--force-renderer-accessibility", f"--user-data-dir={shots / 'ahead-profile'}",
                                 page.resolve().as_uri()])
        time.sleep(6)
        bring_to_front("Chrome_WidgetWin_1")
        now, did = say("설정", "설정 눌러줘", wait=1.5)
        ahead.finish(now, "설정 눌러줘 아니 취소")
        time.sleep(0.5)
        report("ahead: a button taken back in the same breath is not pressed", not did and "[설정]" not in browser_title(), f"{did}")
        now, did = say("설정", "설정 누르고", "설정 누르고 조금", "설정 누르고 조금 기다려줘")  # what follows is heard twice (2.8.0)
        out = ahead.finish(now, "설정 누르고 조금 기다려줘")
        time.sleep(0.5)
        report("ahead: a spoken button is pressed before the sentence ends",
               len(did) == 1 and browser_title().count("[설정]") == 1 and out.rest.startswith("조금 기다려"),
               f"{did}, names read after {ready}, {browser_title()[:60]!r}, rest {out.rest!r}")
        now, did = say("보내기 버튼", "보내기 버튼 눌러", wait=2.5)
        ahead.finish(now, "보내기 버튼 누르지 마")
        report("ahead: 보내기 is never pressed early", not did and "[보내기]" not in browser_title(), f"{did}")
    finally:
        if proc is not None:
            proc.kill()
        tools.close()


# other kinds of apps ----------------------------------------------------------------------------------
def window_name(class_name: str) -> str:
    import uiautomation as auto

    win = auto.WindowControl(searchDepth=1, ClassName=class_name)
    return win.Name if win.Exists(3) else ""


def document_text(class_name: str) -> str:
    import uiautomation as auto

    win = auto.WindowControl(searchDepth=1, ClassName=class_name)
    for ctrl in (win.DocumentControl(searchDepth=8), win.EditControl(searchDepth=8)):
        if ctrl.Exists(2):
            try:
                return ctrl.GetTextPattern().DocumentRange.GetText(-1)
            except Exception:  # noqa: BLE001
                try:
                    return ctrl.GetValuePattern().Value
                except Exception:  # noqa: BLE001
                    continue
    return ""


async def drive_apps(shots: Path) -> None:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(command=sys.executable, args=[*SERVER, "--live"],
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(tool, args):
            return await session.call_tool(tool, args)

        async def shot(name):
            res = await call("screenshot", {})
            if "image" in kinds(res):
                import base64

                (shots / name).write_bytes(base64.b64decode(image_of(res)))
            return res

        # WordPad: a rich-text document
        wordpad = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows NT" / "Accessories" / "wordpad.exe"
        if wordpad.exists():
            proc = subprocess.Popen([str(wordpad)])
            try:
                time.sleep(3)
                bring_to_front("WordPadClass")
                res = await call("type_text", {"text": "워드패드에서 트리플 입력 "})
                time.sleep(0.5)
                text = document_text("WordPadClass")
                report("WordPad: type Korean into a document", "트리플" in text, repr(text[:50]))
                await shot("5-wordpad.png")
            finally:
                proc.kill()
        else:
            report("WordPad", False, "not on this Windows", required=False)

        # Paint: drag on a canvas, the screen must change where it was drawn
        proc = subprocess.Popen(["mspaint.exe"])
        try:
            time.sleep(3)
            if bring_to_front("MSPaintApp"):
                from triple.screen import Screen

                scr = Screen()
                g = scr.geometry
                before = scr.signature()
                w, h = g.shot_size
                res = await call("drag", {"x0": w * 0.35, "y0": h * 0.45, "x1": w * 0.6, "y1": h * 0.6})
                time.sleep(0.5)
                report("Paint: drag draws on the canvas", scr.signature() != before and not missing(res),
                       text_of(res)[:60])
                await shot("6-paint.png")
            else:
                report("Paint", False, "no Paint window", required=False)
        finally:
            proc.kill()

        # File Explorer: find a folder by name in a list and open it
        # C:\ has few folders, so "Users" is on screen: Windows lists expose only the items shown
        # (further down, Claude scrolls first).
        proc = subprocess.Popen(["explorer.exe", "C:\\"])
        try:
            time.sleep(4)
            if bring_to_front("CabinetWClass"):
                part = await call("find_element", {"text": "Use"})  # before opening it: the list, not the title
                why = ""
                if "Users (ListItem)" not in text_of(part):
                    from triple.uia import WindowsUIA

                    probe = WindowsUIA()
                    probe.find_in_lists("Use")
                    why = f" | list walk: {getattr(probe, 'last_list_error', 'no error')}"
                report("Explorer: find by part of a name further down the list", "Users (ListItem)" in text_of(part),
                       text_of(part)[:100].replace("\n", "; ") + why, required=False)
                res = await call("find_element", {"text": "Users"})
                if missing(res):  # say why: which window is in front, how far the search got
                    import uiautomation as auto

                    from triple.uia import WindowsUIA

                    front = auto.GetForegroundControl()
                    t0 = time.perf_counter()
                    els = WindowsUIA().elements_in_foreground(max_elements=4000, budget_s=3.0)
                    took = time.perf_counter() - t0
                    items = [f"{e.name}({e.kind})" for e in els if e.kind in ("ListItem", "DataItem", "TreeItem")]
                    print(f"    front: {front.ClassName!r} {front.Name!r}; walked {len(els)} in {took:.1f}s; "
                          f"items: {items[:15]}", flush=True)
                    for control, _d in auto.WalkControl(front, includeTop=True, maxDepth=30):
                        if control.ControlTypeName != "ListControl":
                            continue
                        try:
                            pat = control.GetPattern(auto.PatternId.ItemContainerPattern)
                            raw = pat.pattern.FindItemByProperty(None, auto.PropertyId.NameProperty, "Users")
                            print(f"    list {control.Name!r}: ItemContainer found {bool(raw)}", flush=True)
                        except Exception as exc:  # noqa: BLE001
                            print(f"    list {control.Name!r}: {type(exc).__name__}: {exc}", flush=True)
                    print(f"    find_in_lists: {WindowsUIA().find_in_lists('Users')}", flush=True)
                report("Explorer: find a folder in the list", "Users" in text_of(res) and not missing(res),
                       text_of(res)[:80])
                m = re.search(r"\((\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)\)", text_of(res))
                if m:
                    await call("click", {"x": float(m.group(1)), "y": float(m.group(2)), "clicks": 2})
                    time.sleep(2)
                    report("Explorer: double-click opens it", "Users" in window_name("CabinetWClass"),
                           window_name("CabinetWClass")[:60])
                await shot("7-explorer.png")
            else:
                report("File Explorer", False, "no Explorer window")
        finally:
            import uiautomation as auto

            explorer = auto.WindowControl(searchDepth=1, ClassName="CabinetWClass")
            if explorer.Exists(1):
                explorer.GetWindowPattern().Close()

        # Calculator: press buttons by name (not on every Windows edition)
        proc = subprocess.Popen(["calc.exe"])
        time.sleep(4)
        import uiautomation as auto

        calc = auto.WindowControl(searchDepth=1, Name="Calculator")
        if calc.Exists(5):
            calc.SetActive()
            said = []
            classic = calc.ClassName == "CalcFrame"  # Windows Server: the old calculator names its keys "7", "Add"
            for name in ("7", "Add", "8", "Equals") if classic else ("Seven", "Plus", "Eight", "Equals"):
                res = await call("press_element", {"text": name})
                said.append(f"{name}: {text_of(res).splitlines()[0][:70] if text_of(res) else '(no text)'}")
                time.sleep(0.3)
            shown = ""
            if classic:
                for control, _d in auto.WalkControl(calc, includeTop=False, maxDepth=12):
                    if control.ControlTypeName == "TextControl" and control.AutomationId in ("150", "158"):
                        try:
                            value = control.GetLegacyIAccessiblePattern().Value or ""
                        except Exception:  # noqa: BLE001 - the name alone
                            value = ""
                        shown += f" {control.Name} {value}"
                shown = shown.strip()
            else:
                result = calc.TextControl(AutomationId="CalculatorResults")
                shown = result.Name if result.Exists(3) else ""
            if "15" not in shown:  # say why: what each press answered, and what the window holds
                front = auto.GetForegroundControl()
                print(f"    calc window {calc.ClassName!r}; front {front.ClassName!r} {front.Name!r}", flush=True)
                print(f"    presses: {said}; shown: {shown!r}", flush=True)
                for control, _d in auto.WalkControl(calc, includeTop=False, maxDepth=12):
                    if control.ControlTypeName in ("TextControl", "ButtonControl"):
                        print(f"      {control.ControlTypeName} id={control.AutomationId!r} name={control.Name!r}", flush=True)
            report("Calculator: press buttons by name", "15" in shown, shown[:40] or " | ".join(said)[:200], required=False)
            await shot("8-calculator.png")
            subprocess.run(["taskkill", "/f", "/im", "CalculatorApp.exe"], capture_output=True)
        else:
            report("Calculator", False, "not on this Windows edition", required=False)


@guarded("other apps")
def check_apps(shots: Path) -> None:
    asyncio.run(drive_apps(shots))


# voice, hotkeys, bridge, CLI -----------------------------------------------------------------------
@guarded("Windows voice (SAPI)", required=False)
def check_voice() -> None:
    from triple.speech import PersistentSpeaker

    r = PersistentSpeaker().say("트리플 음성 점검입니다.", lambda: False)
    report("Windows voice (SAPI)", r == "spoken", r, required=False)


@guarded("hotkeys (keyboard hook)")
def check_hotkeys() -> None:
    from triple.hearing import HoldHotkey

    hk = HoldHotkey("ctrl+shift+space", lambda: None, lambda: None)
    hk.start()
    time.sleep(0.5)
    hk.close()
    report("hotkeys (keyboard hook)", True)


@guarded("microphone", required=False)
def check_mic() -> None:
    import sounddevice

    inputs = [d for d in sounddevice.query_devices() if d.get("max_input_channels", 0) > 0]
    report("microphone", bool(inputs), f"{len(inputs)} input device(s)", required=False)


@guarded("Triple pane bridge")
def check_bridge() -> None:
    r = subprocess.run([sys.executable, "-m", "triple", "bridge"], input="say 점검.\nlive on\nquit\n",
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    events = []
    for line in r.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    names = [e.get("event") for e in events]
    report("Triple pane bridge", "ready" in names and r.returncode == 0,
           ", ".join(f"{e.get('event')}:{e.get('state') or e.get('message', '')}"[:60] for e in events))


@guarded("tray icon and start with Windows")
def check_tray_and_autostart() -> None:
    from triple import autostart
    from triple.tray import start_tray

    tray = start_tray(is_live=lambda: False, set_live=lambda on: None, open_settings=lambda: None,
                      run_check=lambda: None, quit=lambda: None)
    report("tray icon", tray is not None, "shown in the notification area" if tray else "no tray")
    if tray is not None:
        time.sleep(1)
        tray.stop()
    was = autostart.is_on()
    autostart.set_on(True)
    on = autostart.is_on()
    autostart.set_on(was)
    report("start with Windows (Run key on, then back)", on and autostart.is_on() == was, autostart.command())


def notepad_field_center() -> tuple[int, int]:
    import uiautomation as auto

    win = auto.WindowControl(searchDepth=1, ClassName="Notepad")
    for ctrl in (win.EditControl(searchDepth=6), win.DocumentControl(searchDepth=6)):
        if ctrl.Exists(1):
            r = ctrl.BoundingRectangle
            return (r.left + r.right) // 2, (r.top + r.bottom) // 2
    raise RuntimeError("Notepad's text control was not found")


async def drive_learning() -> None:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    from pynput.keyboard import Controller as Keys, Key
    from pynput.mouse import Button, Controller as Mouse

    from triple.apps import visible_windows

    subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
    proc = subprocess.Popen(["notepad.exe"])
    time.sleep(2.5)
    bring_to_front("Notepad")
    params = StdioServerParameters(command=sys.executable, args=[*SERVER, "--live"],
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            res = await session.call_tool("start_learning", {"name": "점검 배우기"})
            report("learn: start watching the user", "Learning" in text_of(res), text_of(res)[:80])
            time.sleep(1)
            mouse, keys = Mouse(), Keys()
            mouse.position = notepad_field_center()  # the "user" does the task with the real mouse and keyboard
            mouse.click(Button.left)
            time.sleep(0.5)
            keys.type("learned by watching")
            keys.tap(Key.enter)
            time.sleep(0.3)
            keys.type("second line")
            time.sleep(0.3)
            with keys.pressed(Key.ctrl, Key.alt):
                keys.tap("s")
            res = await session.call_tool("wait_learning", {"timeout": 10})
            got = text_of(res)
            report("learn: Ctrl+Alt+S saves what the user did", "Saved" in got and "learned by watching" in got
                   and "second line" in got, got.replace("\n", " | ")[:220])
        subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
        proc = subprocess.Popen(["notepad.exe"])
        time.sleep(2.5)
        bring_to_front("Notepad")
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            want = "learned by watching\nsecond line"
            before = notepad_text().replace("\r\n", "\n").replace("\r", "\n").count(want)  # Notepad may restore text
            res = await session.call_tool("run_skill", {"name": "점검 배우기"})
            time.sleep(1)
            text = notepad_text().replace("\r\n", "\n").replace("\r", "\n")
            report("learn: run_skill does it again in a new window", text.count(want) > before,
                   f"{text!r} | {text_of(res).splitlines()[-1][:80] if text_of(res) else ''}")
            await session.call_tool("forget_skill", {"name": "점검 배우기"})

            # 0.3.3: right click, double click, drag and wheel; a text changed at its front
            await session.call_tool("start_learning", {"name": "점검 마우스"})
            time.sleep(1)
            x, y = notepad_field_center()
            mouse.position = (x, y)
            mouse.click(Button.left)
            time.sleep(0.8)
            with keys.pressed(Key.ctrl):
                keys.tap(Key.home)
            keys.type("front ")
            time.sleep(0.5)
            mouse.click(Button.left, 2)
            time.sleep(0.8)
            mouse.press(Button.left)
            for i in range(1, 7):
                mouse.position = (x + 10 * i, y + 5 * i)
                time.sleep(0.03)
            mouse.release(Button.left)
            time.sleep(0.8)
            mouse.scroll(0, -1)
            mouse.scroll(0, -1)
            time.sleep(0.5)
            mouse.click(Button.right)
            time.sleep(0.8)
            keys.tap(Key.esc)
            time.sleep(0.5)
            with keys.pressed(Key.ctrl, Key.alt):
                keys.tap("s")
            res = await session.call_tool("wait_learning", {"timeout": 10})
            got = text_of(res)
            for what, sign in (("double click", "double-click"), ("drag", "drag from"), ("wheel", "scroll down 2"),
                               ("right click", "right-click"), ("text added in front, once", "press ctrl+Home")):
                report(f"learn: {what}", sign in got, got.replace("\n", " | ")[:400])
            subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
            gone_by = time.time() + 20  # a busy PC takes a while to take the window away, and until then it is there to be clicked
            while time.time() < gone_by and any("Notepad" in t for t in visible_windows().values()):
                time.sleep(0.2)
            res = await session.call_tool("run_skill", {"name": "점검 마우스"})
            report("learn: stops instead of clicking when the window is gone", "stopped at step 1" in text_of(res),
                   text_of(res)[:200])
            await session.call_tool("forget_skill", {"name": "점검 마우스"})
    finally:
        subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)


@guarded("learning by being shown (real mouse and keyboard)")
def check_learning() -> None:
    asyncio.run(drive_learning())


@guarded("/triple finds the Python that has Triple")
def check_where(shots: Path) -> None:
    from triple.where import remember_python

    base = (shots / "내 폴더 with space").resolve()  # a user name can have both
    remember_python(sys.executable, base / "triple" / "python.txt")
    # the very command the Claude app pane runs (plugins/triple/hooks/register.tsx)
    r = subprocess.run(["cmd", "/d", "/c", "cd /d %APPDATA%\\triple&& type python.txt"], capture_output=True,
                       env={**os.environ, "APPDATA": str(base)}, timeout=30)
    said = r.stdout.decode("utf-8", "replace").strip()
    report("/triple reads where Triple is installed", said.lower() == sys.executable.lower(), said[:120])


@guarded("settings window")
def check_settings_window(shots: Path) -> None:
    import tkinter as tk

    from triple.settings_window import SettingsWindow

    root = tk.Tk()
    try:
        w = SettingsWindow(root)
        root.geometry("700x540+40+40")
        for i in range(5):
            w.tabs.select(i)
            root.update()
        w.tabs.select(0)
        root.update()
        time.sleep(0.5)
        root.update()
        from mss import tools

        from triple.screen import open_mss

        with open_mss() as s:
            img = s.grab({"left": 40, "top": 40, "width": 700, "height": 540})
            tools.to_png(img.rgb, img.size, output=str(shots / "settings-window.png"))
        report("settings window: six tabs and the start-with-Windows switch",
               len(w.tabs.tabs()) == 6 and w.autostart is not None)
    finally:
        root.destroy()


@guarded("scheduled tasks (Windows Task Scheduler)")
def check_schedule() -> None:
    from triple.schedule import Schedules, cancel_schedule, run_powershell, schedule_task

    said = schedule_task("평일 오전 8시 30분", "점검용 예약: 아무것도 하지 않음")
    sid = int(re.search(r"#(\d+)", said).group(1))
    r = run_powershell(f"(Get-ScheduledTask -TaskName 'Triple {sid}' -TaskPath '\\Triple\\').Triggers[0].DaysOfWeek")
    report("schedule: registered with Task Scheduler", r.returncode == 0 and r.stdout.strip() != "",
           f"{said} | days {r.stdout.strip()}")
    for when, ask in (("1시간마다", "Repetition.Interval"), ("매달 1일 9시", "DaysInterval"), ("30분 뒤", "StartBoundary")):
        said = schedule_task(when, "점검용 예약: 아무것도 하지 않음")
        other = int(re.search(r"#(\d+)", said).group(1))
        r = run_powershell(f"(Get-ScheduledTask -TaskName 'Triple {other}' -TaskPath '\\Triple\\').Triggers[0].{ask}")
        report(f"schedule: {when}", r.returncode == 0 and r.stdout.strip() != "", f"{said} | {r.stdout.strip()}")
        cancel_schedule(other)
    cancel_schedule(sid)
    r = run_powershell(f"Get-ScheduledTask -TaskName 'Triple {sid}' -TaskPath '\\Triple\\' -ErrorAction SilentlyContinue")
    report("schedule: cancelled and gone", r.stdout.strip() == "" and Schedules().get(sid) is None)


@guarded("Triple's own window")
def check_app(shots: Path) -> None:
    """The real window with a pretend Claude (scripts/app_check.py), in a process of its own as the user has it."""
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "app_check.py"), "--shots", str(shots)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=330)
    rows = [json.loads(line[4:]) for line in r.stdout.splitlines() if line.startswith("ROW ")]
    for name, ok, detail in rows:
        report(name, ok, detail)
    report("app: the window opened, worked and closed", r.returncode == 0 and len(rows) >= 9,
           f"exit {r.returncode}, {len(rows)} checks; " + r.stderr[-700:].replace("\n", " | "))


_ASK_FROM_BELOW = """import ctypes, sys
from ctypes import wintypes as w
sys.path.insert(0, {root!r})
from triple import apps

class Label(ctypes.Structure):
    _fields_ = [("sid", ctypes.c_void_p), ("attributes", w.DWORD)]

a, k = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32")
k.GetCurrentProcess.restype = w.HANDLE
a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
a.SetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
token, sid = w.HANDLE(), ctypes.c_void_p()
a.OpenProcessToken(k.GetCurrentProcess(), 0x0088, ctypes.byref(token))
a.ConvertStringSidToSidW("S-1-16-8192", ctypes.byref(sid))  # the level of an ordinary program
label = Label(sid, 0x20)
if not a.SetTokenInformation(token, 25, ctypes.byref(label), ctypes.sizeof(label) + 12):
    sys.exit("not lowered: " + str(ctypes.get_last_error()))
print(apps.above_us({hwnd}))
"""


@guarded("a program that runs as administrator")
def check_above_us() -> None:
    """Seen from an ordinary program, a window of this one's rights takes no keys."""
    import tempfile

    from triple import apps

    root = subprocess.Popen(["notepad.exe"])
    try:
        end = time.time() + 15
        while time.time() < end and not (pads := [h for h, t in apps.visible_windows().items() if "otepad" in t]):
            time.sleep(0.2)
        hwnd = pads[0] if pads else 0
        report("admin: a window of equal rights takes them", hwnd and not apps.above_us(hwnd))
        work = Path(tempfile.mkdtemp())
        (work / "ask.py").write_text(_ASK_FROM_BELOW.format(root=str(ROOT), hwnd=hwnd), encoding="utf-8")
        r = subprocess.run([sys.executable, str(work / "ask.py")], capture_output=True, text=True, timeout=60)
        said = r.stdout.strip() or r.stderr[-300:]
        report("admin: a window above us is known", said == "True", said)
    finally:
        root.kill()


@guarded("Triple's own window: its tools")
def check_app_tools() -> None:
    """The very command the window gives Claude Code for its tools."""
    import tempfile

    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    from triple.app import console_python
    from triple.claude_session import write_mcp_config

    path = write_mcp_config(Path(tempfile.mkdtemp()) / "mcp.json", live=True, speak=False, python=console_python(),
                            extra_args=["--app", "--monitor", "1"])
    server = json.loads(Path(path).read_text(encoding="utf-8"))["mcpServers"]["triple"]

    async def go():
        params = StdioServerParameters(command=server["command"], args=server["args"], env=dict(os.environ))
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return kinds(await asyncio.wait_for(session.call_tool("screenshot", {}), 60))

    report("app: Claude's tools start from it", "image" in asyncio.run(go()))


@guarded("the bar's stop button")
def check_stop_button() -> None:
    from pynput.mouse import Button, Controller

    from triple.overlay import make_overlay
    from triple.screen import Screen

    os.environ["TRIPLE_APP"] = "1"
    try:
        g = Screen().geometry
        overlay = make_overlay(True, g.left, g.top, g.width, g.height, interactive=False)
    finally:
        del os.environ["TRIPLE_APP"]
    pressed = []
    try:
        overlay.on_stop = lambda: pressed.append(1)
        overlay.set_mode(True)
        overlay.status("합계 넣는 중")
        time.sleep(0.6)
        box = overlay._stop_box
        report("bar: a stop button while it works", box is not None, str(box))
        if box:
            x, y = g.left + (box[0] + box[2]) // 2, g.top + (box[1] + box[3]) // 2
            mouse = Controller()
            mouse.position = (x, y)
            time.sleep(0.2)
            mouse.click(Button.left)
            time.sleep(0.4)
            report("bar: pressing it stops", pressed == [1], str(pressed))
            overlay.mark(x, y, "left_click")  # Claude's own click there
            mouse.click(Button.left)
            time.sleep(0.4)
            report("bar: Claude's click goes past it", pressed == [1], str(pressed))
        overlay.set_busy(False)
        time.sleep(0.3)
        report("bar: gone when nothing is being done", overlay._stop_box is None and not overlay._status_items)
    finally:
        overlay.close()


@guarded("the first look of a new program")
def check_first_look() -> None:
    """Windows once never answered the first search for password fields: a new Triple each time, four at once."""
    code = ("import time; from triple.config import Config; from triple.direct import DirectTools; "
            "t = time.perf_counter(); got = DirectTools(Config()).screenshot(); "
            "print('LOOK', round((time.perf_counter() - t) * 1000), flush=True); import os; os._exit(0)")
    times, stuck = [], 0
    for _ in range(6):
        ps = [subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                               encoding="utf-8", errors="replace") for _ in range(4)]
        for p in ps:
            try:
                out = p.communicate(timeout=30)[0]
                times += [int(line.split()[1]) for line in out.splitlines() if line.startswith("LOOK")]
            except subprocess.TimeoutExpired:
                p.kill()
                stuck += 1
    late = sum(ms > 4900 for ms in times)
    report("the first look always comes", len(times) == 24 and not stuck,
           f"{len(times)} of 24, middle {sorted(times)[len(times) // 2] if times else 0} ms, slowest {max(times, default=0)} ms, "
           f"{late} after a second try")


@guarded("CLI")
def check_cli() -> None:
    from triple.logs import log_path

    log = log_path()
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    report("log file (the MCP server wrote to it)", "started (mcp)" in text, str(log))
    for args in (["--version"], ["config", "--path"], ["doctor"], ["report", "--no-open", "--no-bench"]):
        r = subprocess.run([sys.executable, "-m", "triple", *args], capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
        out = (r.stdout + r.stderr).strip().splitlines()
        report(f"triple {' '.join(args)}", r.returncode in (0, 1) and bool(out),
               (out[-1] if out else "")[:100])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="windows-check")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    if sys.platform != "win32":
        print("This check is for Windows.")
        return 2
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    print("[screen and overlay]")
    check_screen(shots)
    check_overlay(shots)
    print("\n[Claude's tools, live, on Notepad]")
    check_mcp(shots)
    print("\n[fast paths: programs, numbers, reading, files, sheets]")
    check_fast_paths(shots)
    print("\n[new in 2.10.0]")
    check_2100(shots)
    print("\n[design and code: a canvas, slides, VS Code]")
    check_canvas(shots)
    check_slides()
    check_code(shots)
    check_table_typing()
    print("\n[a website in a real browser]")
    check_website(shots)
    print("\n[moving while the user speaks]")
    check_ahead(shots)
    print("\n[other apps: WordPad, Paint, File Explorer, Calculator]")
    check_apps(shots)
    print("\n[Triple's own window]")
    check_app(shots)
    check_app_tools()
    check_above_us()
    check_stop_button()
    check_first_look()
    print("\n[voice, keys, pane, CLI]")
    check_voice()
    check_mic()
    check_hotkeys()
    check_bridge()
    check_tray_and_autostart()
    check_schedule()
    check_settings_window(shots)
    check_where(shots)
    check_learning()
    check_cli()
    failed = [r for r in RESULTS if not r[1] and r[2]]
    notes = [r for r in RESULTS if not r[1] and not r[2]]
    print(f"\n{sum(1 for r in RESULTS if r[1])}/{len(RESULTS)} passed"
          + (f"; {len(notes)} note(s) for hardware this machine lacks" if notes else ""))
    for name, _, _, detail in failed:
        print(f"  FAIL {name}: {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
