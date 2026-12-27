"""Record Triple's own window at work on a real Windows desktop, for the film that introduces it.

The window, the overlay, the mouse, the typing, the ears, the files and the cards are Triple's own and really happen. What
Claude decides is written down here, because a CI machine has no Claude sign-in, and the voice comes from a file. The
recording goes to the log as base64 between BEGIN-VIDEO and END-VIDEO, with the time of every step as "AT <seconds> <what>".
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
os.environ["REAL_APPDATA"] = os.environ["APPDATA"]
if sys.argv[1] != "code":  # the editor keeps its settings there too
    os.environ["APPDATA"] = tempfile.mkdtemp()
os.environ["TRIPLE_APP"] = "1"
FILM = Path(tempfile.mkdtemp())
os.environ["TRIPLE_FILM"] = str(FILM)
(Path(os.environ["APPDATA"]) / "triple").mkdir(exist_ok=True)
(Path(os.environ["APPDATA"]) / "triple" / "config.toml").write_text(
    '[shortcuts]\n"위키백과" = "https://ko.wikipedia.org/wiki/위키백과:대문"\n', encoding="utf-8")

from triple import app as app_module  # noqa: E402
from triple import app_window, overlay  # noqa: E402
from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd  # noqa: E402

user32 = ctypes.windll.user32
TAKE = sys.argv[1]
SIZE, PERCENT = (1920, 1080), 150
START, LAST = [0.0], [""]
FILES = ["회의록_12월.docx", "견적서_최종.pdf", "가족여행_01.jpg", "가족여행_02.jpg", "제품사진.png", "발표영상.mp4", "계약서.pdf", "현장촬영.mp4", "로고시안.png"]
KIND = {".docx": "문서", ".pdf": "문서", ".jpg": "사진", ".png": "사진", ".mp4": "영상"}
CARD: dict = {}
SAID: set = set()
ONE = threading.Lock()


def at(what: str) -> None:
    LAST[0] = what
    print(f"AT {time.time() - START[0]:.2f} {what}", flush=True)


def title(hwnd=None) -> str:
    buf = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(hwnd or user32.GetForegroundWindow(), buf, 300)
    return buf.value


def front(x: int, y: int, w: int, h: int, hwnd=None) -> None:
    hwnd = hwnd or user32.GetForegroundWindow()
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, 0, x, y, w, h, 0x40)


# what Claude would decide ------------------------------------------------------------------------------------------
class Scripted:
    session_id = "film"

    def __init__(self, tools) -> None:
        self.t, self.n, self.cut, self.done = tools, 0, threading.Event(), threading.Event()

    def warm(self): ...

    def use_model(self, model): ...

    def interrupt(self):
        at("interrupted")
        self.cut.set()

    def close(self):
        self.cut.set()

    def _do(self, name: str, /, **given):
        if self.cut.is_set():
            return
        self.n += 1
        nr = f"{id(self)}-{self.n}"
        yield ToolUse("mcp__triple__" + name, given, nr)
        at(f"{name} start")
        said = str(getattr(self.t, name)(**given))
        at(f"{name} -> {said[:160]!r}")
        yield ToolDone(nr, True, said)

    def _say(self, text: str):
        for word in text.split(" "):
            if self.cut.is_set():
                return
            yield TextDelta(word + " ")
            time.sleep(0.045)

    def send(self, text, pictures=None, **more):
        self.cut.clear()
        self.done.clear()
        first = text.split("\n")[0]
        at(f"request: {text!r}")
        time.sleep(0.5)
        yield from self._turn(first)
        at("cut" if self.cut.is_set() else "answered")
        self.done.set()
        yield TurnEnd(not self.cut.is_set(), "stopped" if self.cut.is_set() else "")

    def _turn(self, said: str):
        if "커피" in said:
            yield from self._do("type_text", text="커피\n")
            yield from self._say("커피도 적었어요.")
        elif "메모장" in said or "우유" in said:
            if "notepad" not in title().lower():
                yield from self._do("open_app", name="메모장")
            self.t.status("쇼핑 목록 적는 중")
            for line in ("쇼핑 목록", "우유 2개", "달걀", "식빵"):
                yield from self._do("type_text", text=line + "\n")
                time.sleep(0.2)
            yield from self._say("쇼핑 목록을 적었어요.")
        elif "순신" in said:
            yield from self._find("이순신")
            yield from self._say("이순신으로 다시 찾았어요.")
        elif "세종" in said or "위키" in said:
            if "위키백과" not in title():
                yield from self._do("open_shortcut", name="위키백과")
                time.sleep(2)
            yield from self._find("세종대왕")
            for _ in range(12):
                yield from self._do("scroll", x=900, y=620, direction="down", amount=2)
                self.cut.wait(1.1)
            yield from self._say("세종대왕 글을 찾았어요.")
        elif "정리" in said:
            yield from self._say("파일을 종류별로 나눌게요.\n\n")
            yield from self._do("list_files", folder="다운로드")
            yield from self._do("use_window", title="Downloads")
            self.t.status("파일 9개 정리하는 중")
            time.sleep(0.6)
            yield from self._do("move_files", moves=[{"from": f"다운로드/{f}", "to": f"다운로드/{KIND[Path(f).suffix]}/{f}"} for f in FILES])
            time.sleep(1.6)
            yield from self._say("파일 9개를 정리했어요.\n\n- 문서 3개\n- 사진 4개\n- 영상 2개")
        elif "매출" in said:
            yield from self._say("셋으로 나눠서 동시에 할게요.\n\n")
            for n, (name, task) in enumerate((("표 도우미", "표"), ("발표 도우미", "발표"))):
                yield ToolUse("mcp__triple__give_to_helper", {"name": name, "task": task}, f"h{n}")
                yield ToolDone(f"h{n}", True, "given")
            time.sleep(1.2)
            yield from self._do("edit_document", file="문서/12월 보고서.docx", changes=REPORT)
            time.sleep(3)
            yield from self._say("보고서를 고쳤어요. 표와 발표자료는 도우미가 만들고 있어요.")
        elif "테스트" in said:
            code = "문서/빵집 주문/order.py"
            yield from self._say("코드를 열고 테스트부터 돌려 볼게요.\n\n")
            yield from self._do("open_code", file=code, line=1)
            self.t.status("테스트 돌리는 중")
            time.sleep(1.2)
            yield from self._do("press_key", keys="ctrl+`")
            time.sleep(7)
            yield from self._do("type_text", text="python -m pytest\n")
            time.sleep(3.6)
            for line, right in ((10, "        won += PRICE[name] * count\n"), (16, "    if won >= 30000:\n")):
                yield from self._do("open_code", file=code, line=line)
                self.t.status("틀린 줄 고치는 중")
                time.sleep(1.2)
                yield from self._do("press_key", keys="ctrl+l")
                time.sleep(0.5)
                yield from self._do("type_text", text=right)
                time.sleep(0.9)
            yield from self._do("press_key", keys="ctrl+s")
            time.sleep(0.6)
            self.t.status("테스트 다시 돌리는 중")
            yield from self._do("press_key", keys="ctrl+`")
            time.sleep(0.5)
            yield from self._do("type_text", text="python -m pytest\n")
            time.sleep(3.6)
            yield from self._do("type_text", text='git commit -qam "수량을 곱하고, 3만 원부터 무료 배달"\n')
            time.sleep(1.2)
            self.t.status("올리는 중")
            yield from self._do("press_key", keys="ctrl+shift+p")
            time.sleep(0.7)
            yield from self._do("type_text", text="Git: Push")
            time.sleep(1.2)
            yield from self._do("press_key", keys="Return")
            time.sleep(3)
            yield from self._say("두 줄이 틀려 있었어요.\n\n- 빵값에 수량을 안 곱했어요\n- 딱 3만 원이면 배달비가 붙었어요\n\n고쳤고, 테스트 4개가 모두 통과해서 올렸어요.")
        elif "발표 시작" in said:
            yield from self._do("use_window", title="신메뉴 발표")
            time.sleep(0.8)
            self.t.status("2번 제목 바꾸는 중")
            yield from self._do("click", x=SPOTS["slide 2"][0], y=SPOTS["slide 2"][1])
            time.sleep(1.0)
            yield from self._do("click", x=SPOTS["title 2"][0], y=SPOTS["title 2"][1], clicks=2)
            time.sleep(0.8)
            yield from self._do("press_key", keys="ctrl+a")
            yield from self._do("type_text", text="딸기 듬뿍 케이크")
            time.sleep(1.0)
            yield from self._do("press_key", keys="Escape")
            yield from self._do("press_key", keys="Escape")
            time.sleep(0.8)
            self.t.status("발표 중")
            yield from self._do("press_key", keys="F5")
            time.sleep(3.5)
            for _ in range(3):
                yield from self._do("press_key", keys="Right")
                time.sleep(1.9)
            yield from self._say("제목을 바꾸고 발표를 시작했어요.")
        elif "발표자료" in said:
            import film_deck

            deck = "문서/신메뉴 발표.pptx"
            yield from self._say("빵집 양식에 맞춰 4장으로 만들게요.\n\n")
            self.t.status("발표자료 만드는 중")
            yield from self._do("read_slides", file=deck)
            time.sleep(0.5)
            yield from self._do("edit_slides", file=deck, changes=film_deck.CHANGES)
            time.sleep(0.8)
            yield from self._do("open_folder", name=deck)
            time.sleep(4)
            self.t.status("4장을 살펴보는 중")
            for n in (2, 3, 4):
                yield from self._do("click", x=SPOTS[f"slide {n}"][0], y=SPOTS[f"slide {n}"][1])
                time.sleep(1.3)
            yield from self._say("신메뉴 발표 4장을 만들었어요. 포스터는 2번에 넣었어요.")
        elif "포스터" in said:
            yield from self._say("디자인 앱에서 만들어 볼게요.\n\n")
            yield from self._do("use_window", title="Polotno")
            self.t.status("바탕색 고르는 중")
            time.sleep(0.6)
            yield from self._go(r"Background \(Button\)")
            yield from self._go(r"Pick color \(Button\)")
            yield from self._colour("FBDAD6")
            self.t.status("사진 넣는 중")
            yield from self._go(r"Assets \(Button\)")
            yield from self._go(r"Uploads \(TabItem\)")
            yield from self._go(r"Upload assets \(Button\)")
            time.sleep(2.2)
            at("dialog: " + title())
            yield from self._do("type_text", text=str(Path.home() / "Downloads" / "딸기케이크.png"))
            yield from self._do("press_key", keys="Return")
            time.sleep(3)
            at("uploaded: " + self.t.list_elements()[:2500].replace("\n", " | "))
            if not self._spot(r"Position \(Button\)", 0.5):  # not on the page by itself: a click on it puts it there
                yield from self._do("click", x=250, y=430)
                time.sleep(1.2)
            yield from self._do("drag", x0=1292, y0=606, x1=1292, y1=666)
            self.t.status("글자 넣는 중")
            yield from self._go(r"Text \(Button\)")
            yield from self._go(r"Add a heading \(Button\)")
            yield from self._words("딸기 케이크", 412)
            yield from self._go(r"Font family \(Button\)")
            yield from self._do("type_text", text="Black Han")
            time.sleep(0.9)
            yield from self._go(r"Black Han Sans \(Button\)")
            yield from self._size("120")
            yield from self._go(r"Add a subheading \(Button\)")
            yield from self._words("겨울에만 구워요", 334)
            yield from self._go(r"Font family \(Button\)")
            yield from self._do("type_text", text="Black Han")
            time.sleep(0.9)
            yield from self._go(r"Black Han Sans \(Button\)")
            yield from self._size("58")
            yield from self._go(r"Pick color \(Button\)")
            yield from self._colour("3B2420")
            yield from self._do("click", x=1760, y=800)
            yield from self._say("포스터를 만들었어요. 바꿀 데가 있으면 말해 주세요.")
        elif "빨갛게" in said:
            yield from self._do("use_window", title="Polotno")
            time.sleep(0.5)
            self.t.status("제목 바꾸는 중")
            yield from self._do("click", x=1292, y=412)
            time.sleep(0.6)
            yield from self._size("172")
            yield from self._go(r"Pick color \(Button\)")
            yield from self._colour("E4334F")
            yield from self._do("click", x=1760, y=800)
            self.t.status("그림으로 저장하는 중")
            time.sleep(0.8)
            yield from self._go(r"Download \(Button\)")
            yield from self._go(r"Download PNG \(Button\)")
            time.sleep(3)
            yield from self._say("제목을 키우고 빨갛게 바꿨어요. 그림은 다운로드에 저장했어요.")
        elif "메일" in said:
            yield from self._say("메일 창에 써 볼게요.\n\n")
            yield from self._do("use_window", title="메일 쓰기")
            self.t.status("메일 쓰는 중")
            time.sleep(0.4)
            yield from self._do("type_into", field="받는 사람", text="김민수 <minsu@example.com>")
            time.sleep(0.3)
            yield from self._do("type_into", field="제목", text="12월 견적서 보내 드려요")
            time.sleep(0.3)
            yield from self._do("type_into", field="본문", text="안녕하세요, 민수 님.\n말씀하신 견적서를 첨부했어요.\n확인하시고 궁금한 점 있으면 편하게 말씀해 주세요.")
            time.sleep(0.5)
            yield from self._do("press_element", text="보내기")
            time.sleep(1.2)
            yield from self._say("김민수 님께 메일을 보냈어요.")
        else:
            yield from self._say("네, 알겠어요.")

    def _spot(self, pattern: str, seconds: float = 5):
        end = time.time() + seconds
        while time.time() < end:
            m = re.search(r"(?:^|[|\n] ?)\d+ " + pattern + r"[^|\n]*? at \((\d+), (\d+)\)", self.t.list_elements())
            if m:
                return int(m[m.lastindex - 1]), int(m[m.lastindex])
            time.sleep(0.2)
        at(f"NOT THERE: {pattern}")
        return None

    def _go(self, pattern: str):
        spot = self._spot(pattern)
        if spot:
            yield from self._do("click", x=spot[0], y=spot[1])
        time.sleep(0.6)

    def _colour(self, code: str):
        yield from self._go(r"\(no name\) \(Edit\) = '[0-9a-fA-F]{6}'")
        yield from self._do("press_key", keys="ctrl+a")
        yield from self._do("type_text", text=code)
        yield from self._do("press_key", keys="Return")
        time.sleep(0.5)
        yield from self._do("press_key", keys="Escape")
        time.sleep(0.4)

    def _words(self, text: str, y: int):
        time.sleep(0.4)
        yield from self._do("click", x=1292, y=606, clicks=2)
        time.sleep(0.4)
        yield from self._do("press_key", keys="ctrl+a")
        yield from self._do("type_text", text=text)
        time.sleep(0.4)
        yield from self._do("click", x=1760, y=800)  # beside the page: the writing ends
        time.sleep(0.5)
        yield from self._do("click", x=1292, y=594)
        time.sleep(0.7)
        yield from self._do("drag", x0=1292, y0=594, x1=1292, y1=y)
        time.sleep(0.5)

    def _size(self, n: str):
        up = self._spot(r"Increment \(Button\)")
        yield from self._do("click", x=(up or (1091, 153))[0] - 46, y=165, clicks=2)
        yield from self._do("press_key", keys="ctrl+a")
        yield from self._do("type_text", text=n)
        yield from self._do("press_key", keys="Return")
        time.sleep(0.5)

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
        time.sleep(0.3)
        yield from self._do("press_key", keys="Return")
        time.sleep(1.6)
        at("title: " + title())


SPOTS = {"slide 1": (150, 270), "slide 2": (150, 398), "slide 3": (150, 522), "slide 4": (150, 646), "title 2": (600, 420)}
SALES = [["품목", "11월", "12월", "합계"], ["식빵", 820, 1130, "=B2+C2"], ["케이크", 460, 980, "=B3+C3"], ["쿠키", 310, 540, "=B4+C4"],
         ["합계", "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)"]]
SLIDES = [{"add": "title", "title": "12월 매출 보고", "body": ["동네 빵집"]},
          {"add": "content", "title": "케이크가 두 배로 늘었어요", "body": ["케이크 460만 원에서 980만 원", "식빵 820만 원에서 1,130만 원", "쿠키 310만 원에서 540만 원"]},
          {"add": "content", "title": "1월에 할 일", "body": ["케이크 예약 받기", "아침 7시 식빵 늘리기"]}]
REPORT = [{"replace": "11월", "with": "12월"}, {"replace": "1,590만 원", "with": "2,650만 원"}, {"add": "케이크 판매가 두 배로 늘었습니다.", "style": "bullet"}]


class Helper:
    session_id = "helper"

    def __init__(self, tools) -> None:
        self.t = tools

    def send(self, task, pictures=None, **more):
        time.sleep(1.5 if task == "표" else 2.5)
        name, given = (("write_sheet", {"file": "문서/12월 매출.xlsx", "start": "A1", "rows": SALES}) if task == "표"
                       else ("edit_slides", {"file": "문서/12월 매출 발표.pptx", "changes": SLIDES}))
        yield ToolUse("mcp__triple__" + name, given, "1")
        with ONE:
            said = str(getattr(self.t, name)(**given))
        at(f"helper {name} -> {said[:200]!r}")
        yield ToolDone("1", True, said)
        time.sleep(1)
        yield TextDelta("12월 매출 표를 만들었어요. 합계는 식으로 넣었어요." if task == "표" else "발표자료 3장을 만들었어요.")
        yield TurnEnd(True)

    def interrupt(self): ...

    close = interrupt


# the user's own hand -----------------------------------------------------------------------------------------------
class Hand:
    def __init__(self, tools, page, window) -> None:
        from pynput.keyboard import Controller as Keys
        from pynput.mouse import Button, Controller

        self.mouse, self.keys, self.left = Controller(), Keys(), Button.left
        self.tools, self.page, self.window = tools, page, window

    def _mine(self) -> None:
        if self.tools._rt is not None:
            self.tools._rt.guard.mark_injected()

    def go(self, x: float, y: float, seconds: float = 0.6) -> None:
        x0, y0 = self.mouse.position
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            p = 1 - left / seconds
            p = p * p * (3 - 2 * p)
            self._mine()
            self.mouse.position = (x0 + (x - x0) * p, y0 + (y - y0) * p)
            time.sleep(0.01)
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
            time.sleep(0.06)


# the desktop -------------------------------------------------------------------------------------------------------
def set_size() -> None:
    import win32api

    mode = win32api.EnumDisplaySettings(None, -1)
    mode.PelsWidth, mode.PelsHeight = SIZE
    print("display:", win32api.ChangeDisplaySettings(mode, 0), flush=True)

    class Luid(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]

    class Head(ctypes.Structure):
        _fields_ = [("type", ctypes.c_int), ("size", wintypes.UINT), ("adapter", Luid), ("id", wintypes.UINT)]

    class Get(ctypes.Structure):
        _fields_ = [("head", Head), ("least", ctypes.c_int), ("now", ctypes.c_int), ("most", ctypes.c_int)]

    class Set(ctypes.Structure):
        _fields_ = [("head", Head), ("to", ctypes.c_int)]

    paths, modes = wintypes.UINT(), wintypes.UINT()
    user32.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes))
    p, m = (ctypes.c_byte * (72 * paths.value))(), (ctypes.c_byte * (64 * modes.value))()
    print("paths:", user32.QueryDisplayConfig(2, ctypes.byref(paths), p, ctypes.byref(modes), m, None), paths.value)
    source = Head.from_buffer_copy(bytes(4) + bytes(4) + bytes(p)[:12])  # the source of the first path: adapter and id
    get = Get(Head(-3, ctypes.sizeof(Get), source.adapter, source.id))
    print("scale:", user32.DisplayConfigGetDeviceInfo(ctypes.byref(get)), get.least, get.now, get.most, flush=True)
    steps = [100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500]
    to = Set(Head(-4, ctypes.sizeof(Set), source.adapter, source.id), get.least + steps.index(PERCENT))  # `least` is how far 100% is below the recommended one
    print("scale set:", user32.DisplayConfigSetDeviceInfo(ctypes.byref(to)), "to", to.to, flush=True)
    time.sleep(3)


BACKDROP = """
import ctypes, tkinter as tk
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r = tk.Tk(); w, h = r.winfo_screenwidth(), r.winfo_screenheight()
r.overrideredirect(True); r.geometry(f"{w}x{h}+0+0")
c = tk.Canvas(r, width=w, height=h, highlightthickness=0); c.pack()
a, b = (214, 230, 226), (128, 176, 168)
for y in range(h):
    c.create_line(0, y, w, y, fill="#%02x%02x%02x" % tuple(round(p + (q - p) * y / h) for p, q in zip(a, b)))
r.update(); u = ctypes.windll.user32; top = u.GetAncestor(r.winfo_id(), 2)
u.SetWindowLongW(top, -20, u.GetWindowLongW(top, -20) | 0x08000000)
u.SetWindowPos(top, ctypes.c_void_p(1), 0, 0, 0, 0, 0x13)
r.after(500000, r.destroy); r.mainloop()
"""

MAIL = """<!doctype html><html lang=ko><meta charset=utf-8><title>메일 쓰기</title><style>
*{box-sizing:border-box}body{margin:0;font:17px/1.5 'Malgun Gothic',sans-serif;color:#1d2430;background:#fff}
header{display:flex;align-items:center;justify-content:space-between;padding:16px 26px;border-bottom:1px solid #e4e7ec}
h1{font-size:20px;margin:0}button{font:600 16px 'Malgun Gothic';border:0;border-radius:9px;background:#2459d6;color:#fff;padding:10px 24px;cursor:pointer}
label{display:flex;align-items:center;border-bottom:1px solid #eef0f3;margin:0 26px;color:#7a8393}label span{width:92px}
input{flex:1;font:inherit;color:#1d2430;border:0;outline:0;padding:13px 0;background:none}
#b{margin:0 26px;padding:18px 0;min-height:180px;outline:0;white-space:pre-wrap;font-size:18px;line-height:1.7}
.file{margin:0 26px;display:inline-block;border:1px solid #dfe3e9;border-radius:9px;padding:9px 14px;font-size:15px;color:#4a5465}
#ok{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);background:#1d2430;color:#fff;border-radius:9px;padding:12px 22px}</style>
<header><h1>새 메일</h1><button onclick="document.getElementById('ok').hidden=false;fetch('/sent')">보내기</button></header>
<label><span>받는 사람</span><input aria-label="받는 사람"></label><label><span>제목</span><input aria-label="제목"></label>
<div id=b contenteditable role=textbox aria-multiline=true aria-label="본문"></div><div class=file>견적서_12월.pdf</div><div id=ok hidden>메일을 보냈어요</div></html>"""


def serve() -> None:
    class Web(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/sent":
                at("the page says: sent")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(MAIL.encode())

        def log_message(self, *a): ...

    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", 8124), Web).serve_forever, daemon=True).start()


def edge(*args) -> None:
    exe = next(p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if Path(p).exists())
    subprocess.Popen([exe, "--no-first-run", "--no-default-browser-check", "--lang=ko", "--force-renderer-accessibility", *args])


def desktop() -> None:
    import winreg

    print("screen", user32.GetSystemMetrics(0), user32.GetSystemMetrics(1), "dpi", user32.GetDpiForSystem(), flush=True)
    subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"])
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Notepad") as key:
        for name, v in (("iPointSize", 240), ("iWindowPosX", 170), ("iWindowPosY", 60), ("iWindowPosDX", 760), ("iWindowPosDY", 540)):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, v)
        winreg.SetValueEx(key, "lfFaceName", 0, winreg.REG_SZ, "Malgun Gothic")
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\Microsoft\Edge") as key:
        for name, v in (("HideFirstRunExperience", 1), ("RestoreOnStartup", 5), ("BrowserSignin", 0), ("HubsSidebarEnabled", 0), ("TranslateEnabled", 0), ("DefaultBrowserSettingEnabled", 0)):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, v)
        winreg.SetValueEx(key, "NewTabPageLocation", 0, winreg.REG_SZ, "about:blank")
    subprocess.Popen([sys.executable, "-c", BACKDROP])
    time.sleep(2)
    for name in ("System Properties", "Performance Options", "Virtual Memory", "System Properties"):  # the runner's own
        dialog = user32.FindWindowW("#32770", name)
        if dialog:
            user32.PostMessageW(dialog, 0x10, 0, 0)
            time.sleep(0.3)
    downloads = Path.home() / "Downloads"
    downloads.mkdir(exist_ok=True)
    if TAKE == "files":
        for f in FILES:
            (downloads / f).write_bytes(b"demo")
        subprocess.Popen(["explorer.exe", str(downloads)])
        time.sleep(8)
        folder = user32.FindWindowW("CabinetWClass", None)
        front(250, 130, 1420, 830, folder)
        time.sleep(0.5)
        user32.ShowWindow(folder, 6)
    if TAKE == "live":
        os.startfile("https://www.wikipedia.org/")
        time.sleep(12)
        from triple import apps

        for h, name in apps.visible_windows().items():
            print("window:", h, name, flush=True)
            if "Edge" in name:
                front(60, 20, 1800, 1000, h)
                time.sleep(1)
                user32.ShowWindow(h, 6)
    if TAKE == "mail":
        serve()
        edge("--app=http://127.0.0.1:8124/", f"--user-data-dir={tempfile.gettempdir()}\\film-edge")
        time.sleep(9)
        print("mail page:", title(), flush=True)
        front(330, 110, 1260, 860)
        time.sleep(1)
        user32.ShowWindow(user32.GetForegroundWindow(), 6)
    if TAKE == "code":
        import film_code

        film_code.setup(Path.home() / "Documents" / "빵집 주문")
        from triple import workapps

        subprocess.Popen([workapps.find_editor("vscode")[1], str(Path.home() / "Documents" / "빵집 주문")])
        time.sleep(14)
        front(60, 20, 1800, 1000)
        time.sleep(1)
        user32.ShowWindow(user32.GetForegroundWindow(), 6)
    if TAKE == "design":
        import shutil

        shutil.copy(ROOT / "scripts/film/cake.png", downloads / "딸기케이크.png")
        edge("--app=https://studio.polotno.com/", f"--user-data-dir={tempfile.gettempdir()}\\film-edge")
        time.sleep(16)
        print("design page:", title(), flush=True)
        front(20, 10, 1880, 1012)
        time.sleep(1)
        user32.ShowWindow(user32.GetForegroundWindow(), 6)
    if TAKE == "slides":
        import shutil

        import film_deck

        for folder in ("Documents", "Pictures"):
            (Path.home() / folder).mkdir(exist_ok=True)
        shutil.copy(ROOT / "scripts/film/cake.png", Path.home() / "Pictures/딸기케이크.png")
        shutil.copy(ROOT / "scripts/film/poster.png", downloads / "딸기-케이크-겨울에만-구워요.png")
        film_deck.style(Path.home() / "Documents" / "신메뉴 발표.pptx")
        user = Path(os.environ["REAL_APPDATA"]) / "LibreOffice/4/user"
        user.mkdir(parents=True, exist_ok=True)
        item = '<item oor:path="/org.openoffice.{}"><prop oor:name="{}" oor:op="fuse"><value>{}</value></prop></item>'
        (user / "registrymodifications.xcu").write_text('<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                                                        + "".join(item.format(*x) for x in (("Office.Linguistic/General", "UILocale", "ko"), ("Setup/L10N", "ooLocale", "ko"), ("Office.Common/Misc", "FirstRun", "false"), ("Office.Common/Misc", "ShowTipOfTheDay", "false"),
                                                                                            ("Office.Common/Misc", "ShowDonation", "false"), ("Setup/Office", "ooSetupInstCompleted", "true"))) + "</oor:items>", encoding="utf-8")
        shutil.copy(ROOT / "scripts/film/cake.png", FILM / "x.png")
        film_deck.style(FILM / "first.pptx")
        os.startfile(FILM / "first.pptx")  # the very first start asks how it should look
        time.sleep(26)
        from triple import apps

        for _ in range(4):
            for h, name in apps.visible_windows().items():
                print("window:", h, name, flush=True)
                if "LibreOffice" in name:
                    if "first" in name:
                        front(0, 0, 1920, 1032, h)
                        user32.ShowWindow(h, 3)
                        time.sleep(1)
                    user32.PostMessageW(h, 0x10, 0, 0)
                    time.sleep(1.5)
    if TAKE == "docs":
        import triple.documents as documents
        from triple import files as _files  # noqa: F401

        docs = Path.home() / "Documents"
        docs.mkdir(exist_ok=True)
        documents.write(documents.plan("문서/12월 보고서.docx", [
            {"add": "11월 매출 보고서", "style": "title"}, {"add": "요약", "style": "h1"}, {"add": "11월 매출은 1,590만 원입니다.", "style": "normal"},
            {"add": "눈에 띄는 점", "style": "h1"}, {"add": "식빵이 가장 많이 팔렸습니다.", "style": "bullet"}]))
        subprocess.Popen(["explorer.exe", str(docs)])
        time.sleep(7)
        front(250, 130, 1420, 830, user32.FindWindowW("CabinetWClass", None))


# the ears ----------------------------------------------------------------------------------------------------------
def voices() -> None:
    import imageio_ffmpeg

    for f in (ROOT / "scripts" / "film").glob("*.ogg"):
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(f), "-af", "adelay=250", "-ar", "16000", "-ac", "1", str(FILM / f"{f.stem}.wav")], check=True)


def say(name: str) -> None:
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(str(FILM / f"{name}.wav").encode(), ("127.0.0.1", 47156))


def size() -> int:
    log = FILM / "ears.log"
    return len(log.read_text(encoding="utf-8")) if log.exists() else 0


def heard(what: str, seconds: float, since: int = 0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        log = FILM / "ears.log"
        if log.exists() and what in log.read_text(encoding="utf-8")[since:]:
            return True
        time.sleep(0.05)
    return False


# the takes ---------------------------------------------------------------------------------------------------------
def film(tools, claude, page, app, window, leave) -> None:
    out, rec = FILM / "film.mp4", None
    try:
        import imageio_ffmpeg

        js = page.evaluate_js
        end = time.time() + 30
        while js("$('#mode')?.value") not in ("dry", "live") and time.time() < end:
            time.sleep(0.2)
        hand = Hand(tools, page, window)
        hand.mouse.position = (1500, 960)
        place = (250, 70, 1420, 880)
        user32.SetWindowPos(window._hwnd, 0, *place, 0x40)
        tools.rt  # noqa: B018 - the overlay is up before the camera runs
        window.expand()
        js("[...document.querySelectorAll('button')].find(b => b.textContent.includes('실제 조작으로 시작'))?.click(); 0")  # asked once, at the very first start
        print("scale of the overlay:", tools.rt.overlay.scale, flush=True)
        if TAKE == "live":
            real = app._heard

            def logged(event):
                if event.get("event") != "level":
                    at(f"ears: {event}")
                SAID.add(event.get("message", ""))
                real(event)

            app._heard = logged
            app._ears_factory = lambda cb: app_module.Ears(cb, popen=lambda cmd, **kw: subprocess.Popen(
                [sys.executable, str(ROOT / "scripts" / "film_ears.py")], **{**kw, "creationflags": 0x08000000 | 0x8000, "stderr": open(FILM / "err.txt", "w")}))
            START[0] = time.time()
            js("$('#b-live').click(); 0")  # once before the camera runs, so that the ears are loaded
            print("ready:", heard("microphone open", 240), flush=True)
            end = time.time() + 240
            while time.time() < end and not ({"음성 모델 준비됐어요.", "이제 더 빨리 알아들어요."} <= SAID):
                time.sleep(0.3)
            print("models:", SAID, flush=True)
            time.sleep(3)
            for _ in range(2):  # for nothing: the first words take longer
                n = size()
                say("what")
                print("warm:", heard("voice end what", 20, n), heard("answer end", 30, n), flush=True)
                time.sleep(3)
            js("$('#b-end').click(); 0")
            time.sleep(1)
            js("$('#b-new').click(); 0")
        time.sleep(2)
        rec = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "gdigrab", "-framerate", "24" if TAKE == "live" else "30", "-draw_mouse", "1", "-i", "desktop",
                                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", "-pix_fmt", "yuv420p" if TAKE == "live" else "yuv444p", str(out)], stdin=subprocess.PIPE,
                               creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS if TAKE == "live" else 0)
        START[0] = time.time()
        time.sleep(2)

        def big() -> None:
            if js("getComputedStyle(document.querySelector('#b-big')).display") != "none":
                hand.press("#b-big")
                time.sleep(1)

        def ask(text: str, during=None, claudes: bool = True) -> None:
            claude.done.clear()
            hand.press("#text")
            at("typing")
            hand.type(text)
            time.sleep(0.35)
            at("enter")
            hand.press("#b-go")
            if during:
                threading.Thread(target=during, daemon=True).start()
            if claudes:
                claude.done.wait(150)
            time.sleep(0.5)
            at("told")
            time.sleep(2.5)

        def card(look: float = 2.4) -> None:
            end = time.time() + 90
            while time.time() < end and not CARD.get("at"):
                time.sleep(0.05)
            if CARD.get("at"):
                at(f"card at {CARD}")
                time.sleep(look)
                hand.go(*CARD["at"])
                at("pressing the card")
                spot = CARD.pop("at")
                hand.click(*spot)

        globals()["take_" + TAKE](hand, js, app, window, ask, card, big)
        time.sleep(1)
        at("end")
    except Exception as exc:  # noqa: BLE001 - what was filmed so far still comes out
        import traceback

        traceback.print_exc()
        at(f"failed: {exc}")
    finally:
        if (FILM / "err.txt").exists():
            print("EARS-ERR", (FILM / "err.txt").read_text(errors="replace")[-2000:])
        if (FILM / "ears.log").exists():
            for line in (FILM / "ears.log").read_text(encoding="utf-8").splitlines():
                t, _, what = line.partition(" ")
                print(f"AT {float(t) - START[0]:.2f} EAR {what}")
        if rec:
            rec.communicate(b"q", timeout=60)
            small = FILM / "small.mp4"
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(out), "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv444p", "-g", "30", str(small)])
            data = small.read_bytes()
            print("SIZE", out.stat().st_size, len(data), "SHA", hashlib.sha256(data).hexdigest())
            text = base64.b64encode(data).decode()
            print("BEGIN-VIDEO")
            for i in range(0, len(text), 8000):
                print(text[i:i + 8000])
            print("END-VIDEO", flush=True)
        os._exit(0)


def take_live(hand, js, app, window, ask, card, big) -> None:
    n = size()
    hand.press("#b-live")
    at("live pressed")
    hand.go(1650, 1000)
    heard("microphone open", 30, n)
    time.sleep(2)

    def turn(name: str, wait: float = 40) -> None:
        n = size()
        at(f"say {name}")
        say(name)
        heard(f"voice end {name}", 20, n)
        heard("answer start", wait, n)
        heard("answer end", 15, n)
        time.sleep(1.4)

    turn("memo")
    turn("more")
    n = size()
    at("say wiki")
    say("wiki")
    heard("voice end wiki", 20, n)
    end = time.time() + 40
    while time.time() < end and "scroll" not in LAST[0]:
        time.sleep(0.05)
    time.sleep(2)
    turn("instead")
    time.sleep(2)
    at("title " + title())


def take_files(hand, js, app, window, ask, card, big) -> None:
    user32.ShowWindow(user32.FindWindowW("CabinetWClass", None), 9)
    window.expand()
    time.sleep(1)
    ask("다운로드 폴더 정리해 줘", card)
    at("undo")
    js("[...document.querySelectorAll('.after button')].find((b) => b.textContent.includes('되돌리')).id = 'undo-it'; 0")
    hand.press("#undo-it")
    time.sleep(3.5)


def take_docs(hand, js, app, window, ask, card, big) -> None:
    window.expand()
    time.sleep(1)
    ask("12월 매출로 표, 보고서, 발표자료 만들어 줘", lambda: [card(1.4) for _ in range(3)])
    time.sleep(7)
    big()
    time.sleep(3)
    for f in sorted((Path.home() / "Documents").glob("12월*")):
        print("FILE", f.name, base64.b64encode(f.read_bytes()).decode(), flush=True)


def take_code(hand, js, app, window, ask, card, big) -> None:
    window.expand()
    time.sleep(1)
    ask("주문 코드 테스트가 왜 실패하는지 보고 고쳐서 올려 줘", lambda: card(2.6))
    big()
    time.sleep(3)
    where = Path.home() / "Documents" / "빵집 주문"
    print("CODE", (where / "order.py").read_text(encoding="utf-8"))
    print("LOG", subprocess.run(["git", "log", "--oneline", "origin/main"], cwd=where, capture_output=True, text=True, encoding="utf-8").stdout, flush=True)


def take_design(hand, js, app, window, ask, card, big) -> None:
    window.expand()
    time.sleep(1)
    ask("딸기 케이크 포스터 만들어 줘. 사진은 다운로드에 있어")
    big()
    time.sleep(0.6)
    ask("제목 더 크게, 빨갛게 하고 저장해 줘")
    time.sleep(1)
    for f in sorted((Path.home() / "Downloads").glob("*")):
        print("DOWNLOADED", f.name, f.stat().st_size)
        if f.suffix == ".png" and f.name != "딸기케이크.png":
            print("FILE", f.name, base64.b64encode(f.read_bytes()).decode(), flush=True)


def take_slides(hand, js, app, window, ask, card, big) -> None:
    window.expand()
    time.sleep(1)
    ask("신메뉴 발표자료 만들어 줘. 포스터도 넣고", lambda: card(2.6))
    big()
    time.sleep(1)
    ask("2번 제목을 '딸기 듬뿍 케이크'로 바꾸고 발표 시작해 줘")
    time.sleep(2)
    f = Path.home() / "Documents" / "신메뉴 발표.pptx"
    print("FILE", f.name, base64.b64encode(f.read_bytes()).decode(), flush=True)


def take_mail(hand, js, app, window, ask, card, big) -> None:
    user32.ShowWindow(user32.FindWindowW(None, "메일 쓰기"), 9)
    time.sleep(0.6)
    window.expand()
    time.sleep(1)
    ask("민수한테 견적서 보냈다고 메일 써 줘", lambda: card(3.6))
    big()
    ask("오늘 뭐 보냈어?", claudes=False)
    at("the record")
    hand.press("[data-page=assistant]")
    time.sleep(2)
    js("(()=>{const h=[...document.querySelectorAll('#page h2,#page h3,#page b')].find(e=>/보내|결제|기록/.test(e.textContent)); h&&h.scrollIntoView({behavior:'smooth',block:'center'})})(); 0")
    time.sleep(3)


def take_care(hand, js, app, window, ask, card, big) -> None:
    app._care.nudges.set("briefing", False)
    downloads = Path.home() / "Downloads"
    hand.press("[data-page=assistant]")
    time.sleep(1.4)
    js("[...document.querySelectorAll('#page input[type=checkbox]')].find(b => b.getAttribute('aria-label') === '먼저 말 걸기').id = 'first'; 0")
    hand.press("#first")
    at("turned on")
    time.sleep(3)
    hand.press("#b-new")
    time.sleep(0.8)
    ask("30분 뒤에 빨래 꺼내라고 알려 줘", claudes=False)
    part = downloads / "설계도면.zip.crdownload"
    part.write_bytes(b"x" * 40_000_000)
    ask("다운로드 끝나면 알려 줘", claudes=False)
    part.rename(downloads / "설계도면.zip")
    at("downloaded")
    end = time.time() + 45
    while time.time() < end and "다 받았어요" not in (js("document.body.innerText") or ""):
        time.sleep(0.2)
    at("told of the download")
    time.sleep(4)
    from triple.nudges import Nudge

    toast()
    from triple import lookout

    look, now = lookout.Notices(), time.time()
    end = now + 15
    while time.time() < end and not any(n.title == "김부장" for n in lookout.windows_notices() or []):
        time.sleep(0.3)
    look.look(now)
    said = [n for n in look.look(now + 400) if isinstance(n, Nudge) and "김부장" in n.text]
    print("waiting:", said, flush=True)
    app._care.nudges.take(said[0], __import__("datetime").datetime.now(), busy=False, away=False)
    app._care._say(said[:1])
    at("told who waits")
    time.sleep(5)


def toast() -> None:
    from care_check import allow

    allow()
    subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", base64.b64encode(r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime] | Out-Null
$x = [Windows.Data.Xml.Dom.XmlDocument]::new()
$x.LoadXml('<toast><visual><binding template="ToastGeneric"><text>김부장</text><text>견적서 언제 받을 수 있을까요?</text></binding></visual></toast>')
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($x))
""".encode("utf-16-le")).decode()], capture_output=True, timeout=60)


def main() -> None:
    threading.Timer(840, lambda: os._exit(3)).start()
    try:
        set_size()
    except Exception as exc:  # noqa: BLE001 - filmed in the size there is
        print("size not changed:", exc, flush=True)
    print("aware:", ctypes.windll.shcore.SetProcessDpiAwareness(2), flush=True)
    voices()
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
            widget.after(300, lambda: CARD.update(at=(widget.winfo_rootx() + widget.winfo_width() // 2, widget.winfo_rooty() + widget.winfo_height() // 2)))
        return got

    overlay.Overlay._button = noted
    desktop()
    from triple.config import Config
    from triple.direct import DirectTools
    from triple.runtime import default_mode_path

    tools = DirectTools(Config(live=True, confirm_seconds=14, mouse_speed="normal", shortcuts={"위키백과": "https://ko.wikipedia.org/wiki/위키백과:대문"}), mode_file=default_mode_path())
    tools.claudes = True
    claude = Scripted(tools)
    app_module.App._claude = lambda self, resume: claude
    app_module.App._helper_session = lambda self, slot, path: Helper(DirectTools(Config(live=True, confirm_seconds=14), lambda c: tools.rt, mode_file=path))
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
    try:
        main()
    except BaseException:  # noqa: BLE001 - the backdrop would keep the machine waiting
        import traceback

        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
