"""Where the time of everyday steps goes, on a real Windows desktop: the middle of several runs, and the functions that take it.

    python scripts/where_time_goes.py run --out new.json [--deep]     (this checkout; --deep: with a profile of each step)
    PYTHONPATH=<old checkout> python scripts/where_time_goes.py run --out old.json
    python scripts/where_time_goes.py compare old.json new.json

It really clicks and types: leave the mouse and keyboard alone for two minutes.
"""

from __future__ import annotations

import argparse
import cProfile
import functools
import io
import json
import pstats
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from scorecard import kill, make_tools, wait_for

LONG = "<meta charset=utf-8><title>긴 글</title><h1>소식</h1><input aria-label=이름><button onclick=\"document.title='눌림'\">확인하기</button><p>" + "".join(
    f'<p>소식 {n}번 문단입니다. <a href="#{n}">소식 {n}번 이야기</a> <button>좋아요 {n}</button>' for n in range(1500))
LETTER = """<meta charset=utf-8><title>편지</title><h1>새 편지</h1><input aria-label=받는사람 value=kim@example.com><input aria-label=제목 value=회의>
<textarea aria-label=본문>내일 3시에 봐요</textarea><button onclick="document.title='보냄'">보내기</button>"""


class Rows:
    def __init__(self, deep: bool) -> None:
        self.rows: dict[str, dict] = {}
        self.deep = deep

    def step(self, name: str, fn, repeat: int = 7, before=None, good=lambda said: True) -> None:
        times, problem, profile = [], "", cProfile.Profile() if self.deep else None
        for n in range(repeat):
            try:
                if before:
                    before()
                t = time.perf_counter()
                said = profile.runcall(fn) if profile is not None else fn()
                times.append((time.perf_counter() - t) * 1000)
                if not good(said):
                    problem = str(said)[:200]
            except Exception as exc:  # noqa: BLE001 - the others still count
                problem = f"{type(exc).__name__}: {exc}"[:200]
        self.rows[name] = {"ms": round(statistics.median(times), 1) if times else None, "most": round(max(times), 1) if times else None, "problem": problem}
        print(f"  {name}: {self.rows[name]}", flush=True)
        if profile is not None and times:
            for order, most in (("tottime", 9), ("cumulative", 22)):
                out = io.StringIO()
                pstats.Stats(profile, stream=out).strip_dirs().sort_stats(order).print_stats(most)
                lines = [x for x in out.getvalue().splitlines() if x[:1] == " " and x.strip() and x.strip()[0].isdigit() and "function calls" not in x]
                print(f"    -- {order}, of {len(times)} runs\n" + "\n".join("    " + x for x in lines), flush=True)


def cold() -> dict[str, float]:
    code = ("import time; a = time.perf_counter(); from triple.config import Config; from triple.direct import DirectTools; b = time.perf_counter(); "
            "t = DirectTools(Config()); t.screenshot(); c = time.perf_counter(); t.list_elements(); d = time.perf_counter(); "
            "print('COLD', (b - a) * 1000, (c - b) * 1000, (d - c) * 1000, flush=True); import os; os._exit(0)")
    got = []
    for _ in range(5):
        t = time.perf_counter()
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
        line = next((x for x in out.splitlines() if x.startswith("COLD")), "")
        if line:
            got.append([*map(float, line.split()[1:]), (time.perf_counter() - t) * 1000])
    return dict(zip(("new program: imports", "new program: first picture", "new program: first list", "new program: all of it"),
                    (round(statistics.median(x), 1) for x in zip(*got))))


def forget() -> None:
    """Each time as if this page was never read."""
    from triple import safety

    for fn in (safety.gives_orders, getattr(safety, "may_give_orders", None)):
        if hasattr(fn, "cache_clear"):
            fn.cache_clear()


def what_hides() -> None:
    """The windows from the front one backwards, and whether what is behind them is known to be hidden."""
    import ctypes
    from ctypes import wintypes

    from triple import uia

    user32, stack = uia._user32(), uia._top_windows()
    seen = uia.in_sight([(w[0], w[1], w[3]) for w in stack])
    for hwnd, rect, hides, likely, *_ in stack:
        name, r = ctypes.create_unicode_buffer(80), wintypes.RECT()
        user32.GetClassNameW(wintypes.HWND(hwnd), name, 80)
        print(f"    {name.value}: {rect}, hides {hides} {likely}, in sight {hwnd in seen}, style {user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF:08x}, "
              f"ex {user32.GetWindowLongW(hwnd, -20) & 0xFFFFFFFF:08x}, region {user32.GetWindowRgnBox(hwnd, ctypes.byref(r))}", flush=True)


def run(out: str, deep: bool) -> int:
    from triple.config import Config
    from triple.hands import make_hands

    import triple

    print("triple from", triple.__file__, flush=True)
    rows, folder = Rows(deep), Path(tempfile.mkdtemp())
    subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"], capture_output=True)
    for name, ms in cold().items():
        rows.rows[name] = {"ms": ms, "most": ms, "problem": ""}
        print(f"  {name}: {ms}", flush=True)
    tools = make_tools()
    ok = lambda said: not str(said).startswith(("Error", "No ", "Blocked", "More than", "The user"))  # noqa: E731
    title = lambda word: wait_for(lambda: word in tools._title(), 12)  # noqa: E731

    hands = make_hands(Config(), folder / "mode")
    subprocess.Popen(["notepad.exe"])
    title("Notepad")
    time.sleep(1.5)
    rows.step("a picture", tools.screenshot)
    rows.step("Notepad: listed", tools.list_elements, good=ok)
    rows.step("Notepad: a key", lambda: tools.press_key("end"), good=ok)
    rows.step("Notepad: a word typed", lambda: tools.type_text("가나다 "), good=ok)
    rows.step("Notepad: the menu File", lambda: tools.press_element("File"), before=lambda: (tools.press_key("esc"), time.sleep(0.4)), good=ok)
    for _ in range(3):  # the list, the menu bar, and once more
        tools.press_key("esc")
        time.sleep(0.3)
    rows.step("three steps: End, Enter, a word", lambda: tools.do_steps([{"action": "press_key", "keys": "end"}, {"action": "press_key", "keys": "enter"}, {"action": "type_text", "text": "우유"}]), good=ok)
    rows.step("said: 메모장 열어줘", lambda: hands.do("메모장 열어줘"), repeat=3, good=lambda s: s is not None)
    rows.step("said: 맨 위로", lambda: hands.do("맨 위로 올려줘"), good=lambda s: s is not None)
    rows.step("the picture for Claude", hands.look)
    rows.step("the names for Claude", hands.names)
    subprocess.Popen(["explorer.exe", r"C:\Windows\System32"])
    title("System32")
    time.sleep(2)
    rows.step("Explorer: listed", tools.list_elements, good=ok)
    rows.step("Explorer: a file far below", lambda: tools.find_element("notepad"), good=ok)
    def explorer() -> None:
        said = tools.use_window("System32")
        if not ok(said):
            print("  ! no way back to Explorer:", said, "|", tools.use_window(), flush=True)
        time.sleep(0.3)

    kill("notepad.exe")  # the ones from above all have the same title
    (folder / "switch me.txt").write_text("가나다", encoding="utf-8")
    subprocess.Popen(["notepad.exe", str(folder / "switch me.txt")])
    title("switch me")
    time.sleep(1)
    rows.step("switch: Notepad", lambda: tools.use_window("switch me"), before=explorer, good=ok)
    explorer()
    tools.rt.overlay.confirm = lambda *a, **k: False
    rows.step("Explorer: Delete, nothing chosen", lambda: tools.press_key("Delete"), good=lambda s: "The user" in s)
    tools.press_key("home")
    tools.press_key("shift+down")
    time.sleep(0.4)
    rows.step("Explorer: Delete, up to the card", lambda: tools.press_key("Delete"), good=lambda s: "The user" in s)
    kill("notepad.exe")

    chrome = next((p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",) if Path(p).exists()), None)
    if chrome:
        for name, page in (("long", LONG), ("letter", LETTER)):
            (folder / f"{name}.html").write_text(page, encoding="utf-8")
        show = functools.partial(subprocess.Popen)
        show([chrome, "--no-first-run", "--no-default-browser-check", "--start-maximized", f"--user-data-dir={folder / 'chrome'}", (folder / "long.html").as_uri()])
        title("긴 글")
        time.sleep(3)
        rows.step("page of 3,000: listed", tools.list_elements, good=ok)
        rows.step("page of 3,000: a button", lambda: tools.press_element("확인하기"), good=ok)
        rows.step("page of 3,000: a field", lambda: tools.type_into("이름", "김민수"), good=ok)
        rows.step("page of 3,000: one far below", lambda: tools.find_element("소식 1200번 이야기"), good=ok)
        rows.step("page of 3,000: all of its words", tools.read_page, repeat=3, before=forget, good=ok)
        rows.step("page of 3,000: its words once more", tools.read_page, repeat=3, good=ok)
        rows.step("a picture, a maximized page in front", tools.screenshot)
        if deep:
            what_hides()
        rows.step("said: 확인하기 눌러줘", lambda: hands.do("확인하기 눌러줘"), good=lambda s: s is not None)
        rows.step("scrolled", lambda: tools.scroll(400, 300, "down", 3), good=ok)
        rows.step("dragged", lambda: tools.drag(300, 300, 420, 360), good=ok)
        show([chrome, f"--user-data-dir={folder / 'chrome'}", (folder / "letter.html").as_uri()])
        title("편지")
        time.sleep(1.5)
        rows.step("a letter: 보내기, up to the card", lambda: tools.press_element("보내기"), good=lambda s: "The user" in s)
        tools.rt.overlay.confirm = lambda *a, **k: True
        rows.step("a letter: 보내기, allowed", lambda: tools.press_element("보내기"), good=ok)
        kill("chrome.exe")
    explorer()  # it stayed open behind the page, as somebody's windows do
    tools.press_key("alt+F4")
    time.sleep(1)
    print("  left open:", tools.use_window(), flush=True)
    hands.close()
    tools.close()
    Path(out).write_text(json.dumps(rows.rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def compare(old: str, new: str) -> int:
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (old, new))
    print("| 일 | 2.8.0 | 새 버전 | |\n|---|---|---|---|")
    for name in b:
        was, now = a.get(name, {}), b[name]
        times = f"{was['ms'] / now['ms']:.1f}배" if was.get("ms") and now["ms"] else "-"
        print(f"| {name} | {was.get('ms')} ms{' !' if was.get('problem') else ''} | {now['ms']} ms{' !' if now['problem'] else ''} | {times} |")
    for name in b:
        for which, r in (("old", a.get(name, {})), ("new", b[name])):
            if r.get("problem"):
                print(f"<!-- {which} {name}: {r['problem']} -->")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="what", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", required=True)
    r.add_argument("--deep", action="store_true")
    c = sub.add_parser("compare")
    c.add_argument("old")
    c.add_argument("new")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(run(args.out, args.deep) if args.what == "run" else compare(args.old, args.new))
