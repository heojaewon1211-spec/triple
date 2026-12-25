"""Record Triple's live talk on a real Windows desktop, for a demo film.

The window, the ears (Whisper), what is done while the voice still speaks, the mouse and the typing are Triple's own and
really happen. The voice is Microsoft's (no microphone here), and what Claude decides is written down below, because a
CI machine has no Claude sign-in. The recording goes to the log as base64; every step as "AT <seconds> <what>".
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["APPDATA"] = tempfile.mkdtemp()
os.environ["TRIPLE_APP"] = "1"
FILM = Path(tempfile.mkdtemp())
os.environ["TRIPLE_FILM"] = str(FILM)
(Path(os.environ["APPDATA"]) / "triple").mkdir()
(Path(os.environ["APPDATA"]) / "triple" / "config.toml").write_text(
    '[shortcuts]\n"위키백과" = "https://ko.wikipedia.org/wiki/위키백과:대문"\n', encoding="utf-8")

from triple import app as app_module  # noqa: E402
from triple import app_window, overlay  # noqa: E402
from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd  # noqa: E402

user32 = ctypes.windll.user32
START = [0.0]
LINES = {"memo": "메모장 열고, 장보기 목록에 우유 두 개랑 달걀이랑 식빵 적어 줘",
         "calc": "계산기 열고, 아니야, 취소해 줘",
         "wiki": "위키백과 들어가서, 세종대왕이 어떤 분인지 찾아 줘",
         "instead": "아니, 세종대왕 말고 이순신 장군으로 다시 찾아 줘",
         "press": "그리고 여기서, 역사 보기 버튼 눌러 줘"}


def at(what: str) -> None:
    print(f"AT {time.time() - START[0]:.2f} {what}", flush=True)


def title() -> str:
    buf = ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 200)
    return buf.value


class Scripted:
    """Stands in for what Claude would decide; every tool it names is really carried out by Triple."""

    session_id = "demo"

    def __init__(self, tools) -> None:
        self.t, self.cut, self.n = tools, threading.Event(), 0
        self.done = threading.Event()

    def _do(self, name: str, /, **given):
        if self.cut.is_set():
            return
        self.n += 1
        yield ToolUse("mcp__triple__" + name, given, str(self.n))
        at(f"{name} start {given}")
        said = str(getattr(self.t, name)(**given))
        at(f"{name} -> {said[:160]!r}")
        yield ToolDone(str(self.n), True, said)

    def _say(self, text: str):
        for word in text.split(" "):
            if self.cut.is_set():
                return
            yield TextDelta(word + " ")
            time.sleep(0.04)

    def send(self, text, pictures=None, **more):
        self.cut.clear()
        self.done.clear()
        at(f"request: {text!r}")
        time.sleep(0.6)
        first = text.split("\n")[0]
        if "메모장" in first or "우유" in first:
            if "notepad" not in title().lower():
                yield from self._do("open_app", name="메모장")
            for line in ("장보기 목록", "우유 2개", "달걀", "식빵"):
                yield from self._do("type_text", text=line + "\n")
                time.sleep(0.2)
            yield from self._say("장보기 목록을 적었어요.")
        elif "순신" in first:
            yield from self._find("이순신")
            yield from self._say("이순신으로 다시 찾았어요.")
        elif "세종" in first or "위키" in first:
            if "위키백과" not in title():
                yield from self._do("open_shortcut", name="위키백과")
                time.sleep(2)
            yield from self._find("세종대왕")
            for _ in range(12):
                yield from self._do("scroll", x=760, y=520, direction="down", amount=2)
                self.cut.wait(1.2)
            yield from self._say("세종대왕 글을 찾았어요.")
        else:
            yield from self._say("네, 알겠어요.")
        at("cut" if self.cut.is_set() else "answered")
        yield TurnEnd(not self.cut.is_set(), "stopped" if self.cut.is_set() else "")
        self.done.set()

    def _find(self, what: str):
        yield from self._do("press_key", keys="ctrl+Home")
        spot = None
        for _ in range(8):
            said = self.t.find_element("위키백과 검색")
            at(f"find: {said[:200]!r}")
            m = re.search(r"at \((\d+), (\d+)\)", said)
            if m:
                spot = int(m[1]), int(m[2])
                break
            time.sleep(0.3)
        yield from self._do("click", x=(spot or (700, 165))[0], y=(spot or (700, 165))[1])
        yield from self._do("press_key", keys="ctrl+a")
        yield from self._do("type_text", text=what)
        time.sleep(0.4)
        yield from self._do("press_key", keys="Return")
        time.sleep(1.8)
        at("title: " + title())

    def use_model(self, model): ...

    def interrupt(self):
        at("interrupted")
        self.cut.set()

    def close(self):
        self.cut.set()


def voices() -> None:
    import numpy as np

    from triple.speech import _edge_synth, decode_mp3

    from triple.config import load_config
    from triple.hearing import make_transcriber

    ears = make_transcriber(load_config())
    ears.load()  # so that nothing is downloaded while it is filmed
    for name, text in LINES.items():
        pcm, rate = decode_mp3(_edge_synth(text, "ko-KR-SunHiNeural", "+0%"))
        x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        x = 0.6 * np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x)
        loud = np.nonzero(np.abs(x) > 400)[0]
        x = x[max(loud[0] - 800, 0):loud[-1] + 800].astype(np.int16)
        with wave.open(str(FILM / f"{name}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(x.tobytes())
        print("VOICE", name, round(len(x) / 16000, 2), text, "| heard:", ears.transcribe(x.tobytes()), flush=True)


def set_size() -> None:
    import win32api

    mode = win32api.EnumDisplaySettings(None, -1)
    mode.PelsWidth, mode.PelsHeight = 1600, 900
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
r.after(400000, r.destroy); r.mainloop()
"""


def desktop() -> None:
    import winreg

    subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"])
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Notepad") as key:
        winreg.SetValueEx(key, "iPointSize", 0, winreg.REG_DWORD, 260)
        winreg.SetValueEx(key, "lfFaceName", 0, winreg.REG_SZ, "Malgun Gothic")
        for name, v in (("iWindowPosX", 260), ("iWindowPosY", 80), ("iWindowPosDX", 1000), ("iWindowPosDY", 620)):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, v)
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\Microsoft\Edge") as key:
        for name in ("HideFirstRunExperience", "RestoreOnStartup"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1 if name[0] == "H" else 5)
        for name in ("BrowserSignin", "HubsSidebarEnabled", "TranslateEnabled", "DefaultBrowserSettingEnabled"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 0)
        winreg.SetValueEx(key, "NewTabPageLocation", 0, winreg.REG_SZ, "about:blank")
    subprocess.Popen([sys.executable, "-c", BACKDROP])
    for name in ("System Properties", "Performance Options", "Virtual Memory", "System Properties"):  # the runner's own
        dialog = user32.FindWindowW("#32770", name)
        if dialog:
            user32.PostMessageW(dialog, 0x10, 0, 0)
            time.sleep(0.3)
    # The browser is open already, as it mostly is.
    os.startfile("https://www.wikipedia.org/")
    time.sleep(12)
    from triple import apps

    for h, name in apps.visible_windows().items():
        print("window:", h, name, flush=True)
        if "Edge" in name:
            user32.ShowWindow(h, 9)
            user32.SetWindowPos(h, 0, 20, 10, 1560, 830, 0x40)
            time.sleep(1)
            user32.ShowWindow(h, 6)


def say(name: str) -> None:
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(str(FILM / f"{name}.wav").encode(), ("127.0.0.1", 47156))


def heard(what: str, seconds: float, since: int = 0) -> bool:
    """Until the ears wrote it down."""
    end = time.time() + seconds
    while time.time() < end:
        log = FILM / "ears.log"
        if log.exists() and what in log.read_text(encoding="utf-8")[since:]:
            return True
        time.sleep(0.05)
    return False


def size() -> int:
    log = FILM / "ears.log"
    return len(log.read_text(encoding="utf-8")) if log.exists() else 0


def film(tools, claude, page, app, window, leave) -> None:
    out, rec = FILM / "demo.mp4", None
    try:
        import imageio_ffmpeg

        real = app._heard

        def logged(event):
            if event.get("event") != "level":
                at(f"ears: {event}")
            real(event)

        app._heard = logged
        app._ears_factory = lambda cb: app_module.Ears(cb, popen=lambda cmd, **kw: subprocess.Popen(
            [sys.executable, str(ROOT / "scripts" / "demo_ears.py")], **{**kw, "creationflags": 0x08000000 | 0x8000, "stderr": open(FILM / "err.txt", "w")}))
        js = page.evaluate_js
        end = time.time() + 30
        while js("$('#mode')?.value") not in ("dry", "live") and time.time() < end:
            time.sleep(0.2)
        user32.SetWindowPos(window._hwnd, 0, 220, 60, 1160, 760, 0x40)
        tools.rt  # noqa: B018
        window.expand()
        START[0] = time.time()
        # Once before the camera runs, so that Whisper is loaded.
        js("$('#b-live').click(); 0")
        print("ready:", heard("microphone open", 240), flush=True)
        time.sleep(26)
        js("$('#b-end').click(); 0")
        time.sleep(2)
        from pynput.mouse import Button, Controller

        mouse = Controller()
        mouse.position = (1000, 700)
        rec = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "gdigrab", "-framerate",
                                "15", "-draw_mouse", "1", "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast",
                                "-crf", "20", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE,
                               creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        START[0] = time.time()
        time.sleep(1.5)
        r = js("(()=>{const r=document.querySelector('#b-live').getBoundingClientRect(),d=devicePixelRatio;"
               "return [(r.x+r.width/2)*d,(r.y+r.height/2)*d]})()")
        p = wintypes.POINT(round(r[0]), round(r[1]))
        user32.ClientToScreen(window._hwnd, ctypes.byref(p))
        x0, y0 = mouse.position
        for i in range(41):
            q = i / 40
            q = q * q * (3 - 2 * q)
            tools.rt.guard.mark_injected()
            mouse.position = (x0 + (p.x - x0) * q, y0 + (p.y - y0) * q)
            time.sleep(0.015)
        n = size()
        tools.rt.guard.mark_injected()
        mouse.click(Button.left)
        at("live pressed")
        heard("microphone open", 30, n)
        time.sleep(2.5)

        def turn(name: str, answer: bool = True, wait: float = 40) -> None:
            n = size()
            at(f"say {name}")
            say(name)
            heard(f"voice end {name}", 20, n)
            if answer:
                heard("answer start", wait, n)
                heard("answer end", 15, n)
            time.sleep(1.8)

        turn("memo")
        turn("calc", answer=False)
        time.sleep(3)
        n = size()
        say("wiki")
        heard("voice end wiki", 20, n)
        end = time.time() + 40
        while time.time() < end and not ("scroll" in LAST[0]):
            time.sleep(0.05)
        time.sleep(2.2)
        turn("instead")
        time.sleep(1)
        turn("press", answer=False)
        time.sleep(5)
        at("end " + title())
    except Exception as exc:  # noqa: BLE001 - what was filmed so far still comes out
        import traceback

        traceback.print_exc()
        at(f"failed: {exc}")
    finally:
        for f in ("err.txt",):
            print("EARS-ERR", (FILM / f).read_text(errors="replace")[-3000:] if (FILM / f).exists() else "")
        if (FILM / "ears.log").exists():
            for line in (FILM / "ears.log").read_text(encoding="utf-8").splitlines():
                t, _, what = line.partition(" ")
                print(f"AT {float(t) - START[0]:.2f} EAR {what}")
        if rec:
            rec.communicate(b"q", timeout=60)
            data = out.read_bytes()
            print("SIZE", len(data), "SHA", hashlib.sha256(data).hexdigest())
            text = base64.b64encode(data).decode()
            print("BEGIN-VIDEO")
            for i in range(0, len(text), 8000):
                print(text[i:i + 8000])
            print("END-VIDEO", flush=True)
        os._exit(0)


LAST = [""]


def main() -> None:
    global at
    plain = at

    def at(what: str) -> None:  # noqa: F811
        LAST[0] = what
        plain(what)

    threading.Timer(840, lambda: os._exit(3)).start()
    try:
        set_size()
    except Exception as exc:  # noqa: BLE001
        print("size not changed:", exc)
    voices()
    overlay._exclude_from_capture = lambda widget_id: None
    begin = app_window.Window.begin

    def seen(self):
        begin(self)
        self._u.SetWindowDisplayAffinity(self._hwnd, 0)

    app_window.Window.begin = seen
    desktop()
    from triple.config import load_config
    from triple.direct import DirectTools
    from triple.runtime import default_mode_path

    tools = DirectTools(load_config().with_overrides(live=True, mouse_speed="normal"), mode_file=default_mode_path())
    tools.claudes = True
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
    os._exit(0)


if __name__ == "__main__":
    main()
