"""Record Triple's own window at work on a real Windows desktop, for a demo film.

The window, the overlay, the mouse, the typing, the files and the card are Triple's own and really happen. What Claude
decides is written down here, because a CI machine has no Claude sign-in. The recording goes to the log as base64
between BEGIN-VIDEO and END-VIDEO, with the time of every step as "AT <seconds> <what>".
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import os
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["APPDATA"] = tempfile.mkdtemp()
os.environ["TRIPLE_APP"] = "1"

from triple import app as app_module  # noqa: E402
from triple import app_window, overlay  # noqa: E402
from triple.claude_session import TextDelta, ToolUse, TurnEnd  # noqa: E402

user32 = ctypes.windll.user32
SIZE = (1600, 900)
START = [0.0]
FILES = ["회의록_12월.docx", "견적서_최종.pdf", "가족여행_01.jpg", "가족여행_02.jpg", "제품사진.png", "발표영상.mp4",
         "계약서.pdf", "현장촬영.mp4", "로고시안.png"]
KIND = {".docx": "문서", ".pdf": "문서", ".jpg": "사진", ".png": "사진", ".mp4": "영상"}


def at(what: str) -> None:
    print(f"AT {time.time() - START[0]:.2f} {what}", flush=True)


class Scripted:
    """Stands in for what Claude would decide; every tool it names is really carried out by Triple."""

    session_id = "demo"

    def __init__(self, tools) -> None:
        self.t = tools
        self.done = threading.Event()

    def _do(self, name: str, /, **given):
        yield ToolUse("mcp__triple__" + name, given)
        at(f"{name} start")
        said = str(getattr(self.t, name)(**given))
        at(f"{name} -> {said[:160]!r}")

    def _say(self, text: str):
        for word in text.split(" "):
            yield TextDelta(word + " ")
            time.sleep(0.05)

    def send(self, text):
        at(f"request: {text}")
        time.sleep(0.7)
        if "장보기" in text:
            yield from self._say("메모장을 열고 적을게요.\n\n")
            self.t.status("메모장 여는 중")
            yield from self._do("open_app", name="메모장")
            front(240, 130, 1000, 600)
            time.sleep(0.6)
            self.t.status("장보기 목록 적는 중")
            for line in ("장보기 목록", "우유 2개", "달걀 한 판", "사과 5개", "식빵"):
                yield from self._do("type_text", text=line + "\n")
                time.sleep(0.35)
            time.sleep(1.2)
            yield from self._say("메모장에 **장보기 목록 4가지**를 적었어요.")
        elif "정리" in text:
            yield from self._say("파일을 종류별로 나눌게요.\n\n")
            yield from self._do("list_files", folder="다운로드")
            yield from self._do("use_window", title="Downloads")
            time.sleep(0.8)
            self.t.status("파일 9개 정리하는 중")
            yield from self._do("move_files", moves=[{"from": f"다운로드/{f}", "to": f"다운로드/{KIND[Path(f).suffix]}/{f}"}
                                                     for f in FILES])
            time.sleep(2.2)
            yield from self._say("파일 9개를 정리했어요.\n\n- 문서 3개\n- 사진 4개\n- 영상 2개")
        else:
            yield from self._say("계산기로 계산할게요.\n\n")
            self.t.status("계산기 여는 중")
            yield from self._do("open_app", name="계산기")
            front(560, 140, 420, 600)
            time.sleep(0.9)
            self.t.status("1,250 × 12 누르는 중")
            for keys in ("1", "2", "5", "0", "Multiply", "1", "2", "Equals"):
                yield from self._do("press_element", text=keys)
            time.sleep(1.2)
            yield from self._say("1,250 × 12 = **15,000**이에요.")
        self.done.set()
        yield TurnEnd(True)

    def interrupt(self):
        pass

    close = interrupt


class Hand:
    """The user's own hand: the pointer travels, clicks and types."""

    def __init__(self, tools, page, window) -> None:
        from pynput.keyboard import Controller as Keys
        from pynput.mouse import Button, Controller

        self.mouse, self.keys, self.left = Controller(), Keys(), Button.left
        self.tools, self.page, self.window = tools, page, window

    def _mine(self) -> None:
        if self.tools._rt is not None:
            self.tools._rt.guard.mark_injected()

    def go(self, x: float, y: float, seconds: float = 0.55) -> None:
        x0, y0 = self.mouse.position
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            p = 1 - left / seconds
            p = p * p * (3 - 2 * p)
            self._mine()
            self.mouse.position = (x0 + (x - x0) * p, y0 + (y - y0) * p)
            time.sleep(0.012)
        self.mouse.position = (x, y)

    def click(self, x: float, y: float) -> None:
        self.go(x, y)
        time.sleep(0.12)
        self._mine()
        self.mouse.click(self.left)

    def on_page(self, selector: str) -> tuple[float, float]:
        r = self.page.evaluate_js(f"(()=>{{const r=document.querySelector('{selector}').getBoundingClientRect(),d=devicePixelRatio;"
                                  "return [(r.x+r.width/2)*d,(r.y+r.height/2)*d]})()")
        p = wintypes.POINT(round(r[0]), round(r[1]))
        user32.ClientToScreen(self.window._hwnd, ctypes.byref(p))
        return p.x, p.y

    def press(self, selector: str) -> None:
        self.click(*self.on_page(selector))

    def type(self, text: str) -> None:
        for ch in text:
            self._mine()
            self.keys.type(ch)
            time.sleep(0.075)


def set_size() -> None:
    import win32api

    mode = win32api.EnumDisplaySettings(None, -1)
    mode.PelsWidth, mode.PelsHeight = SIZE
    print("display:", win32api.ChangeDisplaySettings(mode, 0))


BACKDROP = """
import ctypes, tkinter as tk
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r = tk.Tk(); w, h = r.winfo_screenwidth(), r.winfo_screenheight()
r.overrideredirect(True); r.geometry(f"{w}x{h}+0+0")
c = tk.Canvas(r, width=w, height=h, highlightthickness=0); c.pack()
a, b = (224, 236, 233), (150, 190, 184)
for y in range(h):
    c.create_line(0, y, w, y, fill="#%02x%02x%02x" % tuple(round(p + (q - p) * y / h) for p, q in zip(a, b)))
r.update(); u = ctypes.windll.user32; top = u.GetAncestor(r.winfo_id(), 2)
u.SetWindowLongW(top, -20, u.GetWindowLongW(top, -20) | 0x08000000)
u.SetWindowPos(top, ctypes.c_void_p(1), 0, 0, 0, 0, 0x13)
r.after(230000, r.destroy); r.mainloop()
"""


def desktop() -> None:
    import winreg

    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    print("screen", w, h, flush=True)
    shell = user32.FindWindowW("Progman", None)
    view = user32.FindWindowExW(shell, 0, "SHELLDLL_DefView", None)
    if view:
        user32.ShowWindow(view, 0)  # the icons
    subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"])
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Notepad") as key:  # letters big enough for a film
        winreg.SetValueEx(key, "iPointSize", 0, winreg.REG_DWORD, 260)
        winreg.SetValueEx(key, "lfFaceName", 0, winreg.REG_SZ, "Malgun Gothic")
    subprocess.Popen([sys.executable, "-c", BACKDROP])
    dialog = user32.FindWindowW("#32770", "System Properties")  # the runner's own note about its paging file
    if dialog:
        user32.PostMessageW(dialog, 0x10, 0, 0)
    downloads = Path.home() / "Downloads"
    downloads.mkdir(exist_ok=True)
    for f in FILES:
        (downloads / f).write_bytes(b"demo")
    subprocess.Popen(["explorer.exe", str(downloads)])
    time.sleep(9)
    user32.ShowWindow(user32.FindWindowW("CabinetWClass", None), 6)


def front(x: int, y: int, w: int, h: int) -> None:
    hwnd = user32.GetForegroundWindow()
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, 0, x, y, w, h, 0x40)


def film(tools, claude, page, app, window, leave) -> None:
    out = Path(tempfile.mkdtemp()) / "demo.mp4"
    rec = None
    try:
        import imageio_ffmpeg

        js = page.evaluate_js
        end = time.time() + 30
        while js("$('#mode')?.value") not in ("dry", "live", "drive") and time.time() < end:
            time.sleep(0.2)
        hand = Hand(tools, page, window)
        hand.mouse.position = (1180, 760)
        user32.SetWindowPos(window._hwnd, 0, 220, 60, 1160, 760, 0x40)
        tools.rt  # noqa: B018 - the overlay is up before the camera runs
        window.expand()
        time.sleep(1.5)
        w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        rec = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "gdigrab", "-framerate",
                                "30", "-draw_mouse", "1", "-i", "desktop", "-vf", f"crop={w // 2 * 2}:{h // 2 * 2}",
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(out)],
                               stdin=subprocess.PIPE)
        START[0] = time.time()
        time.sleep(2.5)

        def ask(text: str, during=None) -> None:
            claude.done.clear()
            hand.press("#text")
            at("typing")
            hand.type(text)
            time.sleep(0.35)
            hand.press("#b-go")
            if during:
                threading.Thread(target=during, daemon=True).start()
            claude.done.wait(60)
            time.sleep(0.5)
            at("answered")
            time.sleep(3)

        def card() -> None:
            tk_at = None
            end = time.time() + 20
            while time.time() < end and not tk_at:
                tk_at = CARD.get("at")
                time.sleep(0.1)
            if tk_at:
                time.sleep(1.8)
                at("pressing the card")
                hand.click(*tk_at)

        ask("메모장에 장보기 목록 적어줘")
        subprocess.run(["taskkill", "/im", "notepad.exe", "/f"], capture_output=True)
        folder = user32.FindWindowW("CabinetWClass", None)
        user32.ShowWindow(folder, 9)
        user32.SetForegroundWindow(folder)
        time.sleep(0.4)
        user32.SetWindowPos(folder, 0, 230, 120, 1100, 620, 0x40)
        time.sleep(0.8)
        hand.press("#b-big")
        time.sleep(1)
        ask("다운로드 폴더 정리해줘", card)
        hand.press("#b-big")
        time.sleep(1)
        ask("1250 곱하기 12 계산해줘")
        hand.press("#b-big")
        time.sleep(1)
        at("schedules")
        hand.press("[data-page=schedules]")
        time.sleep(1)
        hand.press(".form input")
        hand.type("매일 9시")
        hand.click(*hand.on_page(".form input:nth-of-type(2), .form label + label input, .form input + input"))
        hand.type("메일 정리해줘")
        time.sleep(0.4)
        hand.press(".form .btn")
        time.sleep(2.5)
        at("end")
    except Exception as exc:  # noqa: BLE001 - what was filmed so far still comes out
        import traceback

        traceback.print_exc()
        at(f"failed: {exc}")
    finally:
        if rec:
            rec.communicate(b"q", timeout=30)
            data = out.read_bytes()
            print("SIZE", len(data), "SHA", hashlib.sha256(data).hexdigest())
            text = base64.b64encode(data).decode()
            print("BEGIN-VIDEO")
            for i in range(0, len(text), 8000):
                print(text[i:i + 8000])
            print("END-VIDEO", flush=True)
        leave()


CARD: dict = {}


def main() -> None:
    threading.Timer(240, lambda: os._exit(3)).start()
    try:
        set_size()
    except Exception as exc:  # noqa: BLE001 - filmed in the size there is
        print("size not changed:", exc)
    # The film must show what Claude's own screenshots leave out.
    overlay._exclude_from_capture = lambda widget_id: None
    begin = app_window.Window.begin

    def seen(self):
        begin(self)
        self._u.SetWindowDisplayAffinity(self._hwnd, 0)

    app_window.Window.begin = seen
    button = overlay.Overlay._button

    def noted(self, row, text, *rest, **more):
        got = button(self, row, text, *rest, **more)
        if text == "지금 실행":
            widget = row.winfo_children()[-1]
            widget.after(400, lambda: CARD.update(at=(widget.winfo_rootx() + widget.winfo_width() // 2,
                                                      widget.winfo_rooty() + widget.winfo_height() // 2)))
        return got

    overlay.Overlay._button = noted
    desktop()
    from triple.config import Config
    from triple.direct import DirectTools
    from triple.runtime import default_mode_path

    tools = DirectTools(Config(live=True, confirm_seconds=12, mouse_speed="normal"), mode_file=default_mode_path())
    claude = Scripted(tools)
    app_module.App._claude = lambda self, resume: claude
    app_module.find_claude = lambda: "claude"
    app_module.signed_in = lambda c: True
    start = app_module.App.start

    def ready(self):
        self._live = True
        return start(self)

    app_module.App.start = ready
    app_module.App._look_for_update = lambda self: None
    app_window.run(on_ready=lambda *a: film(tools, claude, *a))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
