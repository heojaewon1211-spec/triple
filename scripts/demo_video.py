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
import re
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
from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd  # noqa: E402

user32 = ctypes.windll.user32
SIZE = (1600, 900)
START = [0.0]
FILES = ["회의록_12월.docx", "견적서_최종.pdf", "가족여행_01.jpg", "가족여행_02.jpg", "제품사진.png", "발표영상.mp4",
         "계약서.pdf", "현장촬영.mp4", "로고시안.png"]
KIND = {".docx": "문서", ".pdf": "문서", ".jpg": "사진", ".png": "사진", ".mp4": "영상"}


def at(what: str) -> None:
    print(f"AT {time.time() - START[0]:.2f} {what}", flush=True)


def title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(hwnd, buf, 300)
    return buf.value


def browser(url: str, words: str) -> int:
    """A window of Edge on a web page, loaded and put away until its turn."""
    exe = next(p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                           r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if Path(p).exists())
    subprocess.Popen([exe, "--no-first-run", "--no-default-browser-check", "--new-window", "--lang=ko",
                      "--force-renderer-accessibility", f"--user-data-dir={tempfile.gettempdir()}\\demo-edge", url])
    end = time.time() + 25
    while time.time() < end:
        time.sleep(1)
        hwnd = user32.GetForegroundWindow()
        if words in title(hwnd):
            user32.ShowWindow(hwnd, 9)
            user32.SetWindowPos(hwnd, 0, 160, 60, 1290, 800, 0x40)
            time.sleep(4)
            user32.ShowWindow(hwnd, 6)
            print("page ready:", title(hwnd), flush=True)
            return hwnd
    print("page not ready:", title(user32.GetForegroundWindow()), flush=True)
    return user32.GetForegroundWindow()


class Scripted:
    """Stands in for what Claude would decide; every tool it names is really carried out by Triple."""

    session_id = "demo"

    def __init__(self, tools) -> None:
        self.t, self.n = tools, 0
        self.done = threading.Event()

    def warm(self): ...

    def use_model(self, model): ...

    def _do(self, name: str, /, **given):
        self.n += 1
        nr = f"{id(self)}-{self.n}"
        yield ToolUse("mcp__triple__" + name, given, nr)
        at(f"{name} start")
        said = str(getattr(self.t, name)(**given))
        at(f"{name} -> {said[:160]!r}")
        yield ToolDone(nr, True, said)

    def _say(self, text: str):
        for word in text.split(" "):
            yield TextDelta(word + " ")
            time.sleep(0.05)

    def send(self, text, pictures=None, **more):
        at(f"request: {text}")
        time.sleep(0.7)
        if "장보기" in text:
            yield from self._say("메모장을 열고 적을게요.\n\n")
            self.t.status("메모장 여는 중")
            yield from self._do("open_app", name="메모장")
            front(240, 130, 1000, 600)
            time.sleep(0.6)
            self.t.status("장보기 목록 적는 중")
            for line in ("장보기 목록", "우유 2개", "달걀 한 판", "사과 5개", "식빵", "버터", "딸기잼", "커피"):
                yield from self._do("type_text", text=line + "\n")
                time.sleep(0.9)
            time.sleep(0.8)
            yield from self._say("메모장에 **장보기 목록 7가지**를 적었어요.")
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
        elif "매출" in text:
            yield from self._three()
        elif "폰에서" in text:
            yield from self._say("폰에서 할게요.\n\n")
            yield ToolUse("mcp__triple__phone_do", {}, "p1")
            time.sleep(2.2)
            yield ToolDone("p1", True, "1. opened")
            yield from self._say("폰에서 설정을 열고 **디스플레이**로 들어갔어요.")
        elif "기억" in text:
            from triple.memory import Memory

            yield ToolUse("mcp__triple__remember", {"text": "메일은 지메일로"}, "m1")
            Memory().remember("메일은 지메일로 보낸다")
            Memory().remember("보고서 글꼴은 맑은 고딕")
            yield ToolDone("m1", True, "remembered")
            yield from self._say("기억했어요. 다음부터 **지메일**로 할게요.")
        elif "미리" in text:
            yield from self._say("실제로 누르지 않고 보여만 드릴게요.\n\n")
            yield from self._do("use_window", title="Calculator")
            self.t.status("미리보기: 1,250 × 12")
            for keys in ("1", "2", "5", "0", "Multiply", "1", "2", "Equals"):
                yield from self._do("press_element", text=keys)
                time.sleep(0.45)
            time.sleep(0.8)
            yield from self._say("계산기에서 1, 2, 5, 0, ×, 1, 2, =를 누를 거예요. **아직 아무것도 누르지 않았어요.**")
        elif "글꼴" in text:
            yield from self._do("use_window", title="Notepad")
            time.sleep(0.6)
            at("menus: " + self.t.list_elements()[:900].replace("\n", " / "))
            spot = self._where("Format") or (351, 130)
            yield from self._do("highlight", x0=spot[0] - 34, y0=spot[1] - 14, x1=spot[0] + 34, y1=spot[1] + 14, text="여기를 누르세요")
            time.sleep(0.8)
            yield from self._do("arrow", x0=spot[0] + 230, y0=spot[1] + 170, x1=spot[0] + 22, y1=spot[1] + 22, text="서식 > 글꼴")
            time.sleep(3.5)
            yield from self._say("위쪽 **Format(서식)** 메뉴에서 **Font(글꼴)**를 누르면 돼요.")
        elif "위키백과" in text:
            yield from self._web()
        elif "시안" in text:
            yield from self._design()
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

    def _three(self):
        yield from self._say("셋으로 나눠서 동시에 할게요.\n\n")
        for n, (name, task) in enumerate((("표 도우미", "표"), ("발표 도우미", "발표"))):
            yield ToolUse("mcp__triple__give_to_helper", {"name": name, "task": task}, f"h{n}")
            yield ToolDone(f"h{n}", True, "given")
        time.sleep(1.5)
        yield from self._do("edit_document", file="문서/12월 보고서.docx", changes=REPORT)
        time.sleep(4)
        yield from self._say("보고서를 고쳤어요. 표와 발표자료는 도우미가 만들고 있어요.")

    def _web(self):
        yield from self._say("위키백과에서 찾아볼게요.\n\n")
        self.t.status("검색 칸 찾는 중")
        x, y = self._where("위키백과 검색") or (700, 165)
        yield from self._do("click", x=x, y=y)
        time.sleep(0.6)
        self.t.status("세종대왕 검색하는 중")
        yield from self._do("type_text", text="세종대왕")
        time.sleep(1.4)
        yield from self._do("press_key", keys="Return")
        time.sleep(3)
        self.t.status("글 읽는 중")
        at("title: " + title(user32.GetForegroundWindow()))
        for _ in range(3):
            yield from self._do("scroll", x=760, y=520, direction="down", amount=3)
            time.sleep(0.7)
        time.sleep(0.8)
        yield from self._say("세종은 조선의 **제4대 왕**이에요.\n\n- 재위: 1418~1450년\n- 1443년 훈민정음 창제")

    def _where(self, name: str):
        said = self.t.find_element(name)
        at(f"find {name}: {said[:300]!r}")
        m = re.search(r"at \((\d+), (\d+)\)", said)
        return (int(m[1]), int(m[2])) if m else None

    def _design(self):
        yield from self._say("홈페이지 첫 화면을 그릴게요.\n\n")

        def pick(name):  # a colour or a size in the panel on the left
            spot = self._where(name)
            if spot:
                yield from self._do("click", x=spot[0], y=spot[1])
                time.sleep(0.15)

        def box(key, colour, x0, y0, x1, y1):
            yield from self._do("press_key", keys=key)
            time.sleep(0.15)
            if colour:
                yield from pick(colour)
            yield from self._do("drag", x0=x0, y0=y0, x1=x1, y1=y1)
            time.sleep(0.2)

        def words(text, x, y, bigger=0):
            yield from self._do("press_key", keys="t")
            yield from self._do("click", x=x, y=y)
            time.sleep(0.2)
            yield from self._do("type_text", text=text)
            yield from self._do("press_key", keys="Escape")
            if bigger:
                yield from self._do("press_key", keys="ctrl+shift+period", repeat=bigger)
            time.sleep(0.2)

        self.t.status("화면 틀 그리는 중")
        yield from self._do("press_key", keys="r")
        time.sleep(0.6)
        at("panel: " + self.t.list_elements()[:3500].replace("\n", " / "))
        yield from box("r", "transparent", 450, 215, 1400, 745)
        yield from box("r", "#b2f2bb", 450, 215, 1400, 275)
        self.t.status("글자 넣는 중")
        yield from words("동네 빵집", 480, 245)
        yield from words("오늘 구운 빵,\n아침 7시에 만나요", 500, 340, 5)
        self.t.status("버튼과 그림 넣는 중")
        yield from box("r", "#ffec99", 500, 500, 680, 555)
        yield from words("예약하기", 527, 528)
        yield from box("o", "#ffc9c9", 1050, 305, 1330, 545)
        for i, x in enumerate((500, 780, 1060)):
            yield from box("r", "#a5d8ff" if i == 0 else None, x, 610, x + 250, 720)
        time.sleep(0.4)
        yield from self._do("press_key", keys="Escape")
        time.sleep(1)
        yield from self._say("**홈페이지 첫 화면 시안**을 그렸어요. 색이나 글자는 말하면 바꿀게요.")

    def interrupt(self):
        pass

    close = interrupt


SALES = [["품목", "11월", "12월", "합계"], ["식빵", 820, 1130, "=B2+C2"], ["케이크", 460, 980, "=B3+C3"], ["쿠키", 310, 540, "=B4+C4"],
         ["합계", "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)"]]
SLIDES = [{"add": "title", "title": "12월 매출 보고", "body": ["동네 빵집"]},
          {"add": "content", "title": "케이크가 두 배로 늘었어요", "body": ["케이크 460만 원에서 980만 원", "식빵 820만 원에서 1,130만 원", "쿠키 310만 원에서 540만 원"]},
          {"add": "content", "title": "1월에 할 일", "body": ["케이크 예약 받기", "아침 7시 식빵 늘리기"]}]
REPORT = [{"replace": "11월", "with": "12월"}, {"replace": "1,590만 원", "with": "2,650만 원"},
          {"add": "케이크 판매가 두 배로 늘었습니다.", "style": "bullet"}]


class Helper:
    """What one of the two helpers would decide; the file is really written by Triple."""

    session_id = "helper"

    def __init__(self, tools) -> None:
        self.t = tools

    def send(self, task, pictures=None, **more):
        time.sleep(2.5 if task == "표" else 4)
        name, given = (("write_sheet", {"file": "문서/12월 매출.xlsx", "start": "A1", "rows": SALES}) if task == "표"
                       else ("edit_slides", {"file": "문서/12월 매출 발표.pptx", "changes": SLIDES}))
        yield ToolUse("mcp__triple__" + name, given, "1")
        with ONE:
            said = str(getattr(self.t, name)(**given))
        at(f"helper {name} -> {said[:200]!r}")
        yield ToolDone("1", True, said)
        time.sleep(1.2)
        yield TextDelta("12월 매출 표를 만들었어요. 합계는 식으로 넣었어요." if task == "표" else "발표자료 3장을 만들었어요.")
        yield TurnEnd(True)

    def interrupt(self): ...

    close = interrupt


ONE = threading.Lock()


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
r.after(400000, r.destroy); r.mainloop()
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
    for name in ("System Properties", "Performance Options", "Virtual Memory", "System Properties"):  # the runner's own
        dialog = user32.FindWindowW("#32770", name)
        if dialog:
            user32.PostMessageW(dialog, 0x10, 0, 0)
            time.sleep(0.3)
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
            claude.done.wait(90)
            time.sleep(0.5)
            at("answered")
            time.sleep(3)

        def user(text: str, then: float = 2.5) -> None:  # said while Triple works
            at(f"said: {text}")
            app.send(text, spoken=False)
            time.sleep(then)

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
                CARD.clear()

        globals()["take_" + TAKE](hand, js, app, window, ask, card, user)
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
PAGES: list[int] = []
TAKE = sys.argv[1]
WEB = TAKE == "web"


def big(hand, js) -> None:
    if js("getComputedStyle(document.querySelector('#b-big')).display") != "none":
        hand.press("#b-big")
        time.sleep(1)


def shut(*names) -> None:
    for name in names:
        subprocess.run(["taskkill", "/im", name, "/f"], capture_output=True)


def take_main(hand, js, app, window, ask, card, user) -> None:
    hand.press("#text")
    at("typing instant")
    hand.type("계산기 열어줘")
    time.sleep(0.3)
    at("instant sent")
    hand.press("#b-go")
    time.sleep(5)
    at("instant over")
    shut("CalculatorApp.exe", "calc.exe", "win32calc.exe")
    big(hand, js)
    hand.press("#b-new")
    time.sleep(0.8)

    def talk() -> None:
        time.sleep(3.6)
        user("어디까지 했어?", 2.8)
        user("잠깐", 3)
        user("이어서", 1)

    ask("메모장에 장보기 목록 적어줘", talk)
    shut("notepad.exe")
    folder = user32.FindWindowW("CabinetWClass", None)
    user32.ShowWindow(folder, 9)
    user32.SetForegroundWindow(folder)
    time.sleep(0.4)
    user32.SetWindowPos(folder, 0, 230, 120, 1100, 620, 0x40)
    time.sleep(0.8)
    big(hand, js)
    hand.press("#b-new")
    time.sleep(0.8)
    ask("다운로드 폴더 정리해줘", card)
    at("undo")
    js("[...document.querySelectorAll('.after button')].find((b) => b.textContent.includes('되돌리')).id = 'undo-it'; 0")
    hand.press("#undo-it")
    time.sleep(4)


def take_files(hand, js, app, window, ask, card, user) -> None:
    subprocess.Popen(["explorer.exe", str(Path.home() / "Documents")])
    time.sleep(3)
    front(230, 120, 1100, 620)
    time.sleep(1)
    window.expand()
    time.sleep(1)
    ask("12월 매출로 표, 보고서, 발표자료 만들어줘", lambda: [card() for _ in range(3)])
    time.sleep(7)
    big(hand, js)
    time.sleep(4)
    for f in sorted((Path.home() / "Documents").glob("12월*")):
        print("FILE", f.name, base64.b64encode(f.read_bytes()).decode(), flush=True)


def take_web(hand, js, app, window, ask, card, user) -> None:
    for n, (hwnd, text) in enumerate(zip(PAGES, ("위키백과에서 세종대왕 찾아줘", "빵집 홈페이지 시안 그려줘"))):
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.5)
        window.expand()
        time.sleep(0.8)
        if n:
            hand.press("#b-new")
            time.sleep(0.6)
        ask(text)
        user32.ShowWindow(hwnd, 6)


def take_pages(hand, js, app, window, ask, card, user) -> None:
    os.startfile("notepad.exe")
    time.sleep(2)
    front(240, 90, 1000, 600)
    window.expand()
    time.sleep(1)
    ask("메모장 글꼴은 어디서 바꿔?")
    shut("notepad.exe")
    big(hand, js)
    hand.press("#b-new")
    time.sleep(0.6)
    ask("메일은 지메일로 쓰는 거 기억해줘")
    big(hand, js)
    at("schedules")
    hand.press("[data-page=schedules]")
    time.sleep(1)
    hand.press(".form input")
    hand.type("매일 9시")
    hand.press(".form input + input")
    hand.type("메일 정리해줘")
    time.sleep(0.3)
    hand.press(".form label input")
    time.sleep(0.3)
    hand.press(".form .btn")
    time.sleep(3)
    at("skills")
    hand.press("[data-page=skills]")
    time.sleep(2)
    hand.press("#page .row .btn")
    time.sleep(6)
    at("skill over")
    shut("notepad.exe")
    big(hand, js)
    hand.press("#b-new")
    time.sleep(0.6)
    ask("폰에서 설정 열고 디스플레이 눌러줘")
    big(hand, js)
    hand.press("#b-new")
    app.set_mode(False)
    js("mode(false); 0")
    os.startfile("calc.exe")
    time.sleep(2.5)
    front(560, 140, 420, 600)
    time.sleep(0.5)
    window.expand()
    time.sleep(0.8)
    at("dry")
    ask("1250 곱하기 12, 미리 보여줘")
    shut("CalculatorApp.exe", "calc.exe", "win32calc.exe")
    big(hand, js)
    app.set_mode(True)
    js("mode(true); 0")
    at("settings")
    hand.press("[data-page=settings]")
    time.sleep(2)
    at("settings scroll")
    js("(()=>{const p=document.querySelector('#page');const t0=performance.now(),to=p.scrollHeight-p.clientHeight;"
       "const s=()=>{const k=Math.min(1,(performance.now()-t0)/6000);p.scrollTop=to*k;if(k<1)requestAnimationFrame(s)};s()})(); 0")
    time.sleep(8)


def main() -> None:
    threading.Timer(600, lambda: os._exit(3)).start()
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
    if WEB:
        PAGES.append(browser("https://ko.wikipedia.org/", "위키백과"))
        PAGES.append(browser("https://excalidraw.com/", "Excalidraw"))
    if TAKE == "files":
        docs = Path.home() / "Documents"
        docs.mkdir(exist_ok=True)
        import triple.documents as documents

        from triple import files as _files  # noqa: F401
        documents.write(documents.plan("문서/12월 보고서.docx", [
            {"add": "11월 매출 보고서", "style": "title"}, {"add": "요약", "style": "h1"},
            {"add": "11월 매출은 1,590만 원입니다.", "style": "normal"}, {"add": "눈에 띄는 점", "style": "h1"},
            {"add": "식빵이 가장 많이 팔렸습니다.", "style": "bullet"}]))
    if TAKE == "pages":
        from triple.learn import Skills

        Skills().save("회의 메모 준비", [{"action": "tool", "tool": "open_app", "given": {"name": "메모장"}},
                                    {"action": "tool", "tool": "type_text", "given": {"text": "회의 메모\n참석자:\n정한 일:\n"}}], said="회의 메모 준비해줘")
    from triple.config import Config
    from triple.direct import DirectTools
    from triple.runtime import default_mode_path

    tools = DirectTools(Config(live=True, confirm_seconds=12, mouse_speed="normal"), mode_file=default_mode_path())
    claude = Scripted(tools)
    app_module.App._claude = lambda self, resume: claude
    app_module.App._helper_session = lambda self, slot, path: Helper(DirectTools(
        Config(live=True, confirm_seconds=12), lambda c: tools.rt, mode_file=path))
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
