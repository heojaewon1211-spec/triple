"""Does the assistant notice things on a real Windows: notifications of other programs, windows that wait or hang, films, idle hands?

    python scripts/care_check.py --test-machine

It shows notifications and opens small windows of its own; it changes nothing else.
"""
import argparse
import ctypes
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from triple import care, lookout, toast  # noqa: E402
from triple.nudges import Nudges  # noqa: E402

bad: list[str] = []


def check(name: str, ok: bool, more="") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {name} {more}", flush=True)
    if not ok:
        bad.append(name)


def until(what, seconds: float = 12.0, every: float = 0.3):
    end = time.monotonic() + seconds
    while True:
        got = what()
        if got or time.monotonic() > end:
            return got
        time.sleep(every)


OTHER = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime] | Out-Null
$x = [Windows.Data.Xml.Dom.XmlDocument]::new()
$x.LoadXml('<toast><visual><binding template="ToastGeneric"><text>Kim</text><text>Could you send me the report today?</text></binding></visual></toast>')
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""

WINDOW = """
import sys, time, tkinter as tk
kind = sys.argv[1]
r = tk.Tk(); r.geometry('360x200+80+80')
if kind == 'modal':
    r.title('Report'); r.update()
    from tkinter import messagebox
    r.after(200, lambda: messagebox.askyesno('Save changes?', 'Do you want to save?'))
    r.mainloop()
elif kind == 'hang':
    r.title('Busy program'); r.update(); time.sleep(40)
elif kind == 'wrong':
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, 'The file cannot be opened because it is damaged.', 'Report', 0x10)
elif kind == 'full':
    r.title('Film'); r.attributes('-fullscreen', True); r.attributes('-topmost', True); r.update(); r.focus_force(); r.after(12000, r.destroy); r.mainloop()
"""


def window(kind: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", WINDOW, kind])


def allow() -> None:
    """On this test machine nobody can press "allow" in the settings: what that button does."""
    import winreg

    from winrt.windows.ui.notifications.management import UserNotificationListener

    print("  access before:", UserNotificationListener.current.get_access_status(), flush=True)
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\userNotificationListener"
        for path in (base, base + r"\NonPackaged"):
            try:
                with winreg.CreateKey(root, path) as key:
                    print("  was:", [winreg.EnumValue(key, i)[:2] for i in range(winreg.QueryInfoKey(key)[1])], flush=True)
                    winreg.SetValueEx(key, "Value", 0, winreg.REG_SZ, "Allow")
            except OSError as exc:
                print("  ", exc, flush=True)
    print("  access after:", UserNotificationListener.current.get_access_status(), flush=True)


def notifications() -> None:
    seen = lookout.windows_notices()
    if seen is None:
        allow()
        seen = lookout.windows_notices()
    print("  the notification centre:", "not to be seen" if seen is None else f"{len(seen)} there", flush=True)
    check("Windows lets Triple see notifications", seen is not None)
    if seen is None:
        return
    print("  ", subprocess.run(["powershell", "-NoProfile", "-Command", OTHER], capture_output=True, text=True, timeout=60).stderr[:300], flush=True)
    got = until(lambda: [n for n in lookout.windows_notices() or [] if n.title == "Kim"])
    check("a notification of another program is read", bool(got), got[:1])
    if not got:
        return
    look = lookout.Notices()
    now = time.time()
    look.look(now)
    said = [n for n in look.look(now + 400) if "Kim" in n.text]
    check("it is told as a question nobody answered", len(said) == 1 and said[0].kind == "reply", said[:1])


def own_notification() -> None:
    pressed: list = []
    check("a notification with buttons", toast.show("자비스", "회의 10분 전이에요. 자료를 열까요?", ["열기", "나중에"], pressed.append))
    got = until(lambda: [n for n in lookout.windows_notices() or [] if "10분 전" in n.body])
    print("  read back:", got[:1], flush=True)
    look = lookout.Notices()
    now = time.time()
    look.look(now)
    check("Triple does not answer its own notification", not [n for n in look.look(now + 400) if "자비스" in n.text or "자료" in n.text])


def windows() -> None:
    here = [window("modal"), window("hang")]
    try:
        asks = until(lambda: [w for w in lookout.all_windows() if w.asks and "Save" in w.title], 20)
        check("a question that holds its window up", bool(asks), asks[:1])
        # Windows calls a window hung after it left a message unanswered for five seconds
        def hung():
            for h, t in ((w.hwnd, w.title) for w in lookout.all_windows()):
                if "Busy" in t:
                    ctypes.windll.user32.PostMessageW(ctypes.c_void_p(h), 0, 0, 0)
            return [w for w in lookout.all_windows() if w.hangs]
        hangs = until(hung, 25, 1.0)
        check("a program that does not answer", bool(hangs), hangs[:1])
        from dataclasses import replace

        look = lookout.Windows(lambda: [replace(w, front=False) for w in lookout.all_windows()])  # as when the user went on to another window
        look.look(0.0)
        said = look.look(200.0)
        check("both are told", len(said) >= 2 and all(n.kind == "stuck" for n in said), [n.text for n in said])
    finally:
        for p in here:
            p.kill()


def went_wrong() -> None:
    box = window("wrong")
    try:
        there = until(lambda: [w for w in lookout.all_windows() if w.dialog and w.title == "Report"], 20)
        check("Windows' kind of message", bool(there), there or lookout.all_windows())
        look = lookout.Windows()
        look.look(0.0)
        said = [n for n in look.look(10.0) if "damaged" in n.text]
        check("a message that something went wrong is read", len(said) == 1, said and said[0].text)
    finally:
        box.kill()


def moment() -> None:
    check("nothing over the whole screen", not lookout.occupied(), f"microphone in use: {lookout.mic_in_use()}")
    p = window("full")
    try:
        ok = until(lookout.occupied, 15)
        state = ctypes.c_int()
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        check("a film over the whole screen", bool(ok), f"Windows says {state.value}, in front: {[w for w in lookout.all_windows() if w.front]}")
    finally:
        p.kill()
    time.sleep(1)
    ctypes.windll.user32.mouse_event(1, 5, 5, 0, 0)
    first = lookout.idle_s()
    time.sleep(2)
    check("how long nobody touched it", first < 1.5 and 1.5 < lookout.idle_s() < 6, f"{first:.2f} {lookout.idle_s():.2f}")


class App:
    _running = None
    _chats = type("C", (), {"all": staticmethod(list)})()
    _talking = _closed = False
    _window = type("W", (), {"in_front": staticmethod(lambda: False)})()

    def __init__(self):
        self.events = []

    def _emit(self, kind, **values):
        self.events.append((kind, values))

    def _cfg(self):
        from triple.config import load_config

        return load_config()


def switches() -> None:
    from triple import apps, switches as s

    here = [window("full"), window("hang")]
    here[0].kill()
    here.append(subprocess.Popen(["notepad.exe"]))
    try:
        two = until(lambda: (lambda w: w[:2] if len(w) > 1 else None)([h for h, t in apps.visible_windows().items() if "Busy" in t or "Notepad" in t]), 20)
        note = [h for h in two or [] if "Notepad" in apps.visible_windows().get(h, "")]
        busy = [h for h in two or [] if h not in note]
        if note and busy:
            from ctypes import wintypes

            s.put_beside(note[0], note[0])
            seen = wintypes.RECT()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(note[0]), 9, ctypes.byref(seen), ctypes.sizeof(seen))
            wide = ctypes.windll.user32.GetSystemMetrics(0)
            check("a window fills its half exactly", abs(seen.left) <= 1 and abs(seen.right - wide // 2) <= 2 and seen.top <= 1, (seen.left, seen.top, seen.right, seen.bottom, wide))
        else:
            check("two windows to put beside each other", False, apps.visible_windows())
    finally:
        for p in here:
            p.kill()
    for kind in ("wifi", "bluetooth"):
        try:
            print("  ", kind, s.turn_radio(kind, None), flush=True)
        except OSError as exc:
            check(f"{kind}: told that there is none", "has no" in str(exc), exc)
    import winreg

    def light() -> int:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0]

    start = time.perf_counter()
    s.turn_dark(True)
    took, dark = time.perf_counter() - start, light()
    s.turn_dark(False)
    check("dark mode and back", dark == 0 and light() == 1, f"{took * 1000:.0f} ms")


def the_bin() -> None:
    """On this test machine: a file of its own is thrown away, counted and gone."""
    import tempfile

    from triple.switches import in_the_bin, turn_power

    path = Path(tempfile.mkdtemp()) / "weg.txt"
    path.write_text("x" * 5000)
    subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName Microsoft.VisualBasic; "
                    f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('{path}', 'OnlyErrorDialogs', 'SendToRecycleBin')"], capture_output=True, timeout=60)
    count, size = in_the_bin()
    turn_power("bin")
    check("the bin is counted and emptied", count >= 1 and size >= 5000 and in_the_bin() == (0, 0), (count, size))


def leave_alarms() -> None:
    """Set by a program that is over by the time they are due, as when Triple was closed."""
    code = ("import datetime as dt; from triple.toast import Ring; r = Ring(); now = dt.datetime.now(); "
            "print(r.set('soon', now + dt.timedelta(seconds=15), '라면 3분 지났어요!', True), r.set('later', now + dt.timedelta(hours=5), '약 먹으세요.', False), r.set('gone', now + dt.timedelta(hours=6), 'x', False))")
    said = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=Path(__file__).resolve().parent.parent)
    check("alarms are left with Windows", said.stdout.split() == ["True"] * 3, said.stdout + said.stderr)
    ring = toast.Ring()
    ring.take_away("gone")
    check("one is taken away again", sorted(k for k, _ in ring.waiting()) == ["later", "soon"], ring.waiting())


def alarms() -> None:
    from winrt.windows.ui.notifications import ToastNotificationManager

    def came():
        return [t.tag for t in ToastNotificationManager.history.get_history_with_id("Triple.App")]

    check("it came at its time, with Triple closed", until(lambda: "soon" in came(), 20), came())
    ring = toast.Ring()
    check("the other one still waits", [k for k, _ in ring.waiting()] == ["later"], ring.waiting())
    ring.take_away("later")


PAGE = """<!doctype html><meta charset=utf-8><title>올리기</title><h1>파일 올리기</h1><p id=a>업로드 중 10%</p><p>완료되면 여기에 표시됩니다</p>
<script>let n = 10; const t = setInterval(() => { n += 15; if (n < 100) a.textContent = `업로드 중 ${n}%`; else { a.textContent = '업로드가 완료되었습니다'; clearInterval(t) } }, 2500)</script>"""
CONSOLE = "$Host.UI.RawUI.WindowTitle='Work 1'; 1..6 | % { \"step $_ of 6\"; Start-Sleep 2 }; 'Build succeeded'; Start-Sleep 90"


def over_before(eyes, words) -> tuple:
    """이거 끝나면 알려줘, said when it was over already: told after a moment, not never."""
    from triple import awaited

    one = awaited.begin(awaited.understand("이거 끝나면 알려줘"), eyes)
    print("  ", awaited.told(one), flush=True)
    got = until(lambda: one.look(time.time(), eyes), 20, 1.0)
    return bool(got) and got[0].startswith("이미 끝난 것 같아요") and any(w in got[0] for w in words), got and got[0]


def waited_for() -> None:
    """이거 끝나면 알려줘: a page and a console, each behind another window, and a notification."""
    import tempfile

    from triple import awaited
    from triple.apps import visible_windows

    eyes = awaited.Eyes()
    folder = Path(tempfile.mkdtemp())
    (folder / "up.html").write_text(PAGE, encoding="utf-8")
    edge = next((p for p in (Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"), Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")) if p.exists()), None)
    started = []
    for what, title in [("a console", "Work 1"), *([("a page", "올리기")] if edge else [])]:
        # each only when its turn comes: a page opened beside the console was over before anyone watched it
        started.append(subprocess.Popen(["conhost.exe", "powershell", "-NoProfile", "-Command", CONSOLE] if what == "a console" else
                                        [str(edge), f"--user-data-dir={folder / 'p'}", "--no-first-run", "--new-window", (folder / "up.html").as_uri()]))
        hwnd = until(lambda: next((h for h, t in visible_windows().items() if title in t), 0), 25)
        if not hwnd:
            check(f"{what} is there to be watched", False, list(visible_windows().values()))
            continue
        eyes.front = lambda h=hwnd: h
        until(lambda: any(w in line for line in eyes.window(hwnd)[1] for w in ("step", "업로드")), 8)
        t = time.perf_counter()
        one = awaited.begin(awaited.understand("이거 끝나면 알려줘"), eyes)
        took = (time.perf_counter() - t) * 1000
        print("  ", awaited.told(one), f"{took:.0f} ms", one.lines[:6], flush=True)
        over = window("full") if what == "a page" else None  # something else covers the whole screen
        got = until(lambda: one.look(time.time(), eyes), 40, 1.0)
        check(f"{what}: told when it is over", bool(got) and ("완료되었습니다" in got[0] or "succeeded" in got[0]), got and got[0])
        check(f"{what}: that it was over already", *over_before(eyes, ("완료되었습니다", "succeeded")))
        if over:
            over.kill()
    started.append(subprocess.Popen('conhost.exe cmd /k "title Work 2 & ping -n 8 127.0.0.1 > nul"'))  # ends without a word
    hwnd = until(lambda: next((h for h, t in visible_windows().items() if "Work 2" in t), 0), 25)
    eyes.front = lambda: hwnd
    one = awaited.begin(awaited.understand("이거 끝나면 알려줘"), eyes)
    print("  ", awaited.told(one), one.lines[:6], flush=True)
    got = until(lambda: one.look(time.time(), eyes), 25, 1.0)
    check("a command that ends without a word", bool(got) and got[0].startswith("끝났어요"), (got and got[0], eyes.window(hwnd)))
    check("a command window where nothing runs", *over_before(eyes, ("이미 끝난 것 같아요.",)))
    one = awaited.begin(awaited.understand("Kim한테 답장 오면 알려줘"), eyes)
    subprocess.run(["powershell", "-NoProfile", "-Command", OTHER], capture_output=True, timeout=60)
    got = until(lambda: one.look(time.time(), eyes), 12)
    check("a notification that was waited for", bool(got) and "Kim" in got[0], got)
    for p in started:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)


def cost(folder: Path) -> None:
    """Looking around must not be felt on a slow PC."""
    nudges = Nudges(folder / "nudges.json")
    nudges.set("on", True)
    nudges.set("briefing", False)
    app = App()
    one = care.Care(app, nudges, toast=lambda *a: None)
    signals = one.signals()
    for name, signal in signals.items():
        signal(time.time())
        start = time.perf_counter()
        for _ in range(5):
            signal(time.time())
        print(f"  {name}: {(time.perf_counter() - start) / 5 * 1000:.1f} ms", flush=True)
    before, start = time.process_time(), time.perf_counter()
    for _ in range(10):
        one.tick()
    took, used = (time.perf_counter() - start) / 10 * 1000, (time.process_time() - before) / 10 * 1000
    check("a look around is short", took < 400, f"{took:.0f} ms, of the processor {used:.0f} ms")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-machine", action="store_true", required=True)
    parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import tempfile

    for part in (leave_alarms, notifications, own_notification, windows, went_wrong, moment, switches, waited_for, the_bin, alarms):
        try:
            part()
        except Exception as exc:  # noqa: BLE001 - the other parts are checked all the same
            check(part.__name__, False, f"{type(exc).__name__}: {exc}")
    with tempfile.TemporaryDirectory() as folder:
        cost(Path(folder))
    print(f"\n{len(bad)} failed" if bad else "\nall right", bad)
    return bool(bad)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    threading.Event().wait(0.1)
    sys.exit(code)
