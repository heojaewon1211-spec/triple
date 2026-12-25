"""The scorecard: the same jobs on two versions of Triple, on a real Windows desktop.

    python scripts/scorecard.py run --out new.json                     (this checkout)
    PYTHONPATH=<old checkout> python scripts/scorecard.py run --out old.json
    python scripts/scorecard.py compare old.json new.json
    python scripts/scorecard.py tasks --out new.json                   (twenty whole tasks: scripts/score_tasks.py)

Every job is done the quickest way that version of Triple offers. Two things are kept apart, because only
one of them is Triple's: the time on this PC (measured here), and how many times Claude has to answer
before the job is done (counted, by how the version works; each answer takes seconds, on the user's plan).
It really clicks and types: leave the mouse and keyboard alone for a minute.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KOREAN = "트리플이 얼마나 빨리 글을 쓰는지 재는 문장입니다. " * 10


def make_tools():
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    def runtime(cfg):
        rt = build_default_runtime(cfg)
        rt.overlay.confirm = lambda *a, **k: True  # the user's own click on the card is not Triple's time
        rt.guard.wait_while_user_active = lambda on_pause=None: None
        return rt

    return DirectTools(Config(live=True, overlay=False), runtime)


def windows_of(cls: str) -> list:
    import uiautomation as auto

    return [w for w in auto.GetRootControl().GetChildren() if w.ClassName == cls]


def kill(name: str) -> None:
    subprocess.run(["taskkill", "/f", "/im", name], capture_output=True)
    time.sleep(0.6)


def wait_for(test, seconds: float = 10) -> bool:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        try:
            if test():
                return True
        except Exception:  # noqa: BLE001 - a COMError while the window is changing: look again
            pass
        time.sleep(0.02)
    return False


def in_front(cls: str) -> bool:
    import uiautomation as auto

    w = auto.GetForegroundControl()
    return bool(w and (w.GetTopLevelControl() or w).ClassName == cls)


class Card:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def job(self, name: str, turns: int | None, fn, repeat: int = 3, before=None, after=None) -> None:
        times, problem = [], ""
        for _ in range(repeat):
            try:
                if before:
                    before()
                t = time.perf_counter()
                ok = fn()
                took = (time.perf_counter() - t) * 1000
                if ok is False or isinstance(ok, str):
                    problem = str(ok)[:300]
                else:
                    times.append(took)
            except Exception as exc:  # noqa: BLE001 - this job failed, the others still count
                problem = f"{type(exc).__name__}: {exc}"[:300]
            finally:
                if after:
                    after()
        self.rows[name] = {"ms": round(statistics.median(times)) if times else None, "ok": len(times), "of": repeat,
                           "claude": turns, "problem": problem}
        print(f"  {name}: {self.rows[name]}", flush=True)


def run(out: str) -> int:
    import triple
    import uiautomation as auto

    print(f"[triple] {triple.__version__} from {Path(triple.__file__).parent}")
    t = make_tools()
    t.rt
    new = hasattr(t, "open_app")
    card = Card()

    def ok(said: str, *want: str):
        return True if not said.startswith(("Error", "No ", "More than", "Blocked", "The user")) and all(
            w in said for w in want) else said

    # 1. "메모장 열어줘"
    if new:
        from triple.reflex import Reflex

        t.apps.refresh()
        reflex = Reflex(t, (400, 300))

        def open_notepad():
            return reflex("메모장 열어줘") is not None and wait_for(lambda: in_front("Notepad"), 5)
    else:
        def open_notepad():  # what Claude would send, at its best: one call
            t.do_steps([{"action": "press_key", "keys": "super"}, {"action": "type_text", "text": "notepad"},
                        {"action": "press_key", "keys": "Return"}])
            return wait_for(lambda: in_front("Notepad"), 10)
    card.job("프로그램 열기 (메모장)", 0 if new else 2, open_notepad, before=lambda: kill("notepad.exe"))

    # 2-4. in Notepad
    kill("notepad.exe")
    subprocess.Popen(["notepad.exe"])
    wait_for(lambda: windows_of("Notepad"))
    time.sleep(1)
    win = windows_of("Notepad")[0]

    def front():
        win.SetActive()
        r = win.BoundingRectangle
        auto.Click((r.left + r.right) // 2, (r.top + r.bottom) // 2)
        time.sleep(0.3)

    front()
    edit = win.EditControl(searchDepth=6)
    if not edit.Exists(1):
        edit = win.DocumentControl(searchDepth=6)

    def text_now() -> str:
        try:
            return edit.GetValuePattern().Value
        except Exception:  # noqa: BLE001
            return edit.GetTextPattern().DocumentRange.GetText(-1)

    def typed():
        t.type_text(KOREAN)
        return wait_for(lambda: text_now().strip() == KOREAN.strip(), 3) or f"typed {text_now()[:80]!r}"

    def empty():
        t.press_key("ctrl+a")
        t.press_key("BackSpace")
        time.sleep(0.2)

    card.job(f"글 쓰기 ({len(KOREAN)}자)", None, typed, before=empty)

    def press_file():
        return ok(reflex("File 눌러줘") or "No") if new else ok(t.press_element("File"))

    card.job("버튼 누르기 (File)", 0 if new else 2, press_file, before=front, after=lambda: t.press_key("Escape", 2))

    def dialog():
        said = t.do_steps([{"action": "press_element", "text": "File"}, {"action": "press_element", "text": "Save As..."},
                           {"action": "type_into", "field": "File name:", "text": "점검"}])
        return True if "3. type_into: typed" in said else said.replace("\n", " | ")

    card.job("세 단계 (File > Save As > 이름)", None, dialog, before=front, after=lambda: t.press_key("Escape", 2))
    kill("notepad.exe")

    # 5. a window with a great many elements
    subprocess.Popen(["explorer.exe", r"C:\Windows\System32"])
    wait_for(lambda: in_front("CabinetWClass"), 15)
    time.sleep(3)
    front_now = in_front("CabinetWClass")
    card.job("큰 창에서 찾기 (탐색기, 보이는 것)", None, lambda: front_now and ok(t.find_element("Name")))
    t0 = time.perf_counter()
    found = t.uia.elements_in_foreground()
    print(f"  ({len(found)} elements in {(time.perf_counter() - t0) * 1000:.0f} ms; "
          f"{getattr(t.uia, 'last_quick_error', 'no error')})")
    if hasattr(t, "_look_ahead"):
        for names in (("Name",), ("Name", "notepad")):
            t0 = time.perf_counter()
            for _ in range(3):
                t.uia.elements_named(*names)
            print(f"  ({len(names)} name(s) in one look: {(time.perf_counter() - t0) * 1000 / 3:.0f} ms)")
    # Explorer may hide the .exe
    card.job("큰 창에서 찾기 (목록 아래 notepad)", None, lambda: front_now and ok(t.find_element("notepad")))
    for w in windows_of("CabinetWClass"):
        w.GetWindowPattern().Close()

    # 6. twenty files renamed
    base = Path.home() / "Downloads" / "triple-scorecard"
    n = 20

    def fresh():
        import shutil

        shutil.rmtree(base, ignore_errors=True)
        base.mkdir(parents=True)
        for i in range(n):
            (base / f"a{i:02}.txt").write_text(str(i))

    def renamed():
        return count() == n

    def count():  # b00.txt, or b00.txt.txt when Explorer hides the .txt being typed
        return sum(any((base / f"b{i:02}.txt{x}").exists() for x in ("", ".txt")) for i in range(n))

    if new:
        def rename():
            said = t.move_files([{"from": str(base / f"a{i:02}.txt"), "to": str(base / f"b{i:02}.txt")} for i in range(n)])
            return renamed() or said
        card.job(f"파일 {n}개 이름 바꾸기", 3, rename, before=fresh)
    else:
        def show():
            fresh()
            subprocess.Popen(["explorer.exe", str(base)])
            wait_for(lambda: in_front("CabinetWClass"), 10)
            time.sleep(2)
            for name in ("a00.txt", "a00"):
                spot = t.place_of(name)
                if spot:
                    t.click(*t.screen_to_shot(*spot))
                    break

        def rename():  # F2, the name, Tab goes on to the next file: the quickest way by keyboard
            steps = [{"action": "press_key", "keys": "F2"}]
            for i in range(n):
                steps += [{"action": "press_key", "keys": "ctrl+a"}, {"action": "type_text", "text": f"b{i:02}.txt"},
                          {"action": "press_key", "keys": "Tab" if i < n - 1 else "Return"}]
            for i in range(0, len(steps), 20):
                t.do_steps(steps[i:i + 20])
            return wait_for(renamed, 3) or f"{count()} of {n} renamed"

        def shut():
            for w in windows_of("CabinetWClass"):
                w.GetWindowPattern().Close()
            time.sleep(0.5)
        # look, four calls of 20 steps, the last words
        card.job(f"파일 {n}개 이름 바꾸기", 6, rename, repeat=2, before=show, after=shut)
    import shutil

    shutil.rmtree(base, ignore_errors=True)

    # 7. a spreadsheet (no Excel needed)
    if new:
        sheet = Path.home() / "Downloads" / "triple-scorecard.xlsx"
        rows = [[f"이름{i}", i, i * 2.5] for i in range(1000)]
        card.job("엑셀 3000칸 쓰기", 2, lambda: ok(t.write_sheet(str(sheet), "A1", rows), "3000"),
                 before=lambda: sheet.unlink(missing_ok=True))
        sheet.unlink(missing_ok=True)

    Path(out).write_text(json.dumps({"version": triple.__version__, "from": str(Path(triple.__file__).parent),
                                     "rows": card.rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    t.close()
    return 0


def compare(old: str, new: str) -> int:
    a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (old, new))
    if b.get("tasks"):
        import score_tasks

        print("\n".join(score_tasks.compare(a, b)))
        return 0
    print(f"| 일 | {a['version']} | 새 버전 | 이 PC에서 | Claude 답변 수 |\n|---|---|---|---|---|")
    for name, n in b["rows"].items():
        o = a["rows"].get(name)

        def shown(r):
            return "없음" if r is None else ("실패" if r["ms"] is None else f"{r['ms']} ms ({r['ok']}/{r['of']})")

        times = f"{o['ms'] / max(1, n['ms']):.1f}배" if o and o["ms"] and n["ms"] is not None else "-"
        turns = "-" if n["claude"] is None else f"{o['claude'] if o else '?'} → {n['claude']}"
        print(f"| {name} | {shown(o)} | {shown(n)} | {times} | {turns} |")
        for r in (o, n):
            if r and r["problem"]:
                print(f"<!-- {name}: {r['problem']} -->")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", default="scorecard.json")
    c = sub.add_parser("compare")
    c.add_argument("old")
    c.add_argument("new")
    w = sub.add_parser("tasks")
    w.add_argument("--out", default="tasks.json")
    w.add_argument("--only", action="append", help="part of a task's name (may be repeated)")
    w.add_argument("--times", type=int, default=3)
    w.add_argument("--without-claude", action="store_true")
    args = ap.parse_args()
    if args.cmd == "compare":
        return compare(args.old, args.new)
    if sys.platform != "win32":
        print("The scorecard is for Windows.")
        return 2
    if args.cmd == "tasks":
        import score_tasks

        return score_tasks.run(args.out, args.only, args.times, args.without_claude)
    os.environ.setdefault("APPDATA", tempfile.gettempdir())
    return run(args.out)


if __name__ == "__main__":
    sys.exit(main())
