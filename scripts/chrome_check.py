"""Chrome and Edge the way people have them: started by their name, in the user's own profile, without a switch that
helps. Pages of our own say what really arrived.

    python scripts/chrome_check.py [--browser chrome] [--look] [--web]

--look prints what Triple sees, --web visits real sites too (they may be different every day: nothing fails there).
"""

from __future__ import annotations

import argparse
import ctypes
import http.server
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROWS: list[tuple[bool, bool, str]] = []
CAME: list[dict] = []  # what the pages told: the truth about each step


def row(name: str, ok: bool, detail: str = "", required: bool = True) -> bool:
    ROWS.append((bool(ok), required, name))
    print(f"  {'PASS' if ok else 'FAIL' if required else 'note'}  {name}{'  - ' + str(detail)[:330] if detail else ''}", flush=True)
    return bool(ok)


HEAD = """<!doctype html><html lang=ko><meta charset=utf-8><title>%s</title><style>body{font:18px sans-serif;margin:24px}
button,input,select,a{font-size:18px;margin:6px}</style><script>
const did = (what, more='') => fetch('/did?' + new URLSearchParams({what, more, page: document.title}));</script>"""

FORM = HEAD % "크롬 점검" + """<h1>크롬 점검 첫 쪽</h1>
<input id=q aria-label="검색어" oninput="did('input', this.value)"><button onclick="did('press', q.value); document.title='눌림: ' + q.value">찾아보기</button>
<input id=pw type=password aria-label="비밀번호">
<label><input type=checkbox onchange="did('check', this.checked)">약관 읽음</label>
<label>과일 <select onchange="did('select', this.value)"><option>사과<option>배<option>포도</select></label>
<div contenteditable role=textbox aria-label="본문" oninput="did('edit', this.innerText)" style="border:1px solid;min-height:60px;margin:6px"></div>
<div onclick="did('div', 1)" style="cursor:pointer;display:inline-block;background:#cde;padding:8px">카드 열기</div>
<a href="/two">둘째 쪽</a> <a href="/two?new" target=_blank>새 탭으로 가기</a>
<button onclick="setTimeout(() => late.innerHTML='<button onclick=did(\\'late\\')>늦게 온 버튼</button>', 1500)">기다려 보기</button><span id=late></span>
<iframe src="http://localhost:%d/inner" width=500 height=80 title="안쪽"></iframe>
<div id=host></div><script>host.attachShadow({mode:'open'}).innerHTML='<button>그림자 버튼</button>';
host.shadowRoot.querySelector('button').onclick = () => did('shadow')</script>
<div contenteditable aria-label="메모장칸" oninput="did('note', this.innerText)" style="border:1px solid;min-height:40px"></div>
<div contenteditable role=textbox aria-multiline=false aria-label="채팅 칸" oninput="did('chat', this.innerText)" onkeydown="if(event.key==='Enter'){event.preventDefault();did('chat-sent', this.innerText)}" style="border:1px solid;min-height:30px"></div>
<textarea aria-label="긴 글" oninput="did('area', this.value)"></textarea><input type=date aria-label="날짜" oninput="did('date', this.value)" onchange="did('date', this.value)">
<input type=range aria-label="밝기" min=0 max=100 value=20 onchange="did('range', this.value)"><input type=number aria-label="수량" oninput="did('number', this.value)">
<div role=combobox aria-label="도시" aria-expanded=false tabindex=0 style="border:1px solid;width:200px" onclick="cities.hidden=!cities.hidden">도시 고르기</div>
<div id=cities role=listbox hidden><div role=option onclick="did('city', this.innerText)">부산</div><div role=option onclick="did('city', this.innerText)">대구</div></div>
<div role=switch aria-checked=false tabindex=0 onclick="did('switch')" aria-label="알림 켜기" style="width:60px;height:24px;background:#ddd"></div>
<button id=next disabled onclick="did('next')">다음 단계로</button><input aria-label="닉네임" oninput="setTimeout(()=>{next.disabled=!this.value},400)">
<button disabled>품절된 상품</button><button onclick="did('alert', confirm('정말 할까요?'))">물어보기</button>
<div style="position:relative" onmouseover="menu.hidden=false">메뉴 위에 올리기<div id=menu hidden><a href="#x" onclick="did('hover')">숨은 메뉴</a></div></div>
<label><input type=radio name=r onchange="did('radio', '작게')">작게</label><label><input type=radio name=r onchange="did('radio', '크게')">크게</label>
<div style="height:2200px">아래로 더 있음</div><div onclick="did('far-card')" style="background:#cde;padding:8px">아래 카드</div><button onclick="did('below')">맨 아래 버튼</button>"""
TWO = HEAD % "둘째 쪽" + "<h1>둘째 쪽</h1><p>여기까지 왔어요</p><button onclick=\"did('two')\">둘째 버튼</button><script>did('two-open')</script>"
JOIN = HEAD % "회원 정보" + """<h1>회원 정보</h1><p><label>이름 * <input onchange="did('이름', this.value)"></label></p>
<p><label>휴대폰 번호 (필수) <input onchange="did('전화', this.value)"></label></p><p><label>생년월일 <input type=date onchange="did('생일', this.value)"></label></p>
<fieldset><legend>성별</legend><label><input type=radio name=s onchange="did('성별', '남')">남</label><label><input type=radio name=s onchange="did('성별', '여')">여</label></fieldset>
<p><label for=job>직업</label><select id=job onchange="did('직업', this.value)"><option>선택하세요<option>학생<option>회사원<option>자영업</select></p>
<p><label><input type=checkbox onchange="did('약관', this.checked)">[필수] 이용약관에 동의합니다</label></p><p><label><input type=checkbox onchange="did('광고', this.checked)">[선택] 광고 수신에 동의합니다</label></p>
<button onclick="did('저장', document.querySelector('input').value)">저장</button>"""
SHOP = HEAD % "가게" + """<form action=/found><input name=w aria-label="상품 검색"></form><p>무선 마우스 9,900원</p>
<button onclick="ask.showModal()">장바구니 정리</button><dialog id=ask><p>장바구니의 항목이 모두 삭제됩니다.</p><button onclick="did('emptied'); ask.close()">확인</button><button onclick="ask.close()">취소</button></dialog>"""
MAIL = HEAD % "편지" + """<h1>받은편지함</h1><button onclick="setTimeout(() => w.hidden = false, 400)">편지쓰기</button><div id=w hidden><input aria-label="수신자" oninput="did('to', this.value)">
<input aria-label="제목" oninput="did('subject', this.value)"><div contenteditable role=textbox aria-multiline=true aria-label="편지 본문" style="height:120px;border:1px solid" oninput="did('body', this.innerText.trim())"></div>
<button onclick="did('sent')">보내기</button></div>"""
PAY = HEAD % "주문서" + """<h1>주문서</h1><table><tr><td>상품 금액<td>30,000원<tr><td>배송비<td>3,000원<tr><th>총 결제금액<td><b>33,000원</b></table><button onclick="did('paid')">결제하기</button>"""
CHIPS = HEAD % "편지 2" + """<div style="display:flex;gap:6px"><span>수신자</span><div role=listbox aria-label="받은 주소"><div role=option aria-selected=false tabindex=0>김민수 (minsu@example.com)</div></div><input aria-label="수신자" size=8></div>
<p><input aria-label="제목" value="견적서"></p><div contenteditable role=textbox aria-multiline=true aria-label="편지 본문" style="height:120px;border:1px solid">내일 뵙겠습니다</div><button onclick="did('sent')">보내기</button>"""
TALK = HEAD % "대화방" + """<p>민수: 저녁에 시간 돼?</p><div contenteditable role=textbox aria-label="민수에게 메시지 보내기" style="height:40px;border:1px solid"></div><button onclick="did('sent')">전송</button>"""
BIN = HEAD % "보관함" + """<div role=listbox aria-multiselectable=true aria-label="사진"><div role=option aria-selected=true tabindex=0>바다.jpg</div><div role=option aria-selected=false tabindex=0>산.jpg</div>
<div role=option aria-selected=true tabindex=0>강.jpg</div></div><button onclick="did('gone')">삭제</button>"""
INNER = HEAD % "안쪽" + "<button onclick=\"did('inner')\">안쪽 버튼</button>"
MANY = HEAD % "많은 글" + "".join(f"<p><a href='/two?{i}'>소식 {i}번 이야기</a> <span>{i}분 전</span> <button>저장 {i}</button></p>" for i in range(1500)) + \
    "<button onclick=\"did('many')\">끝에 있는 버튼</button>"
# Like Figma, Canva and Miro: everything on one canvas, nothing has a name, keys choose the tool.
DRAW = HEAD % "무제 – Figma" + """<style>body{margin:0;overflow:hidden}</style><canvas id=c style="display:block;cursor:crosshair"></canvas><script>
const x = c.getContext('2d'); c.width = innerWidth; c.height = innerHeight; let tool = 'v', from = null, at = null, shapes = [], zoom = 1;
const paint = () => { x.fillStyle = '#f4f4f4'; x.fillRect(0, 0, c.width, c.height); x.font = '20px sans-serif';
  for (const s of shapes) { x.fillStyle = s.t === 'text' ? '#111' : '#58f'; s.t === 'text' ? x.fillText(s.s, s.x, s.y) : x.fillRect(s.x, s.y, s.w, s.h) } };
const px = devicePixelRatio, place = e => [Math.round(e.screenX * px), Math.round(e.screenY * px)].join();
addEventListener('keydown', e => { if (at) { if (e.key === 'Escape') { did('text', at.s); at = null; tool = 'v' } else if (e.key.length === 1) { at.s += e.key; paint() } return }
  if ('rtvo'.includes(e.key) && !e.ctrlKey) { tool = e.key; did('tool', tool) } if (e.ctrlKey && e.key === 'd') { e.preventDefault(); did('duplicate') } });
addEventListener('pointerdown', e => { from = [e.clientX, e.clientY, place(e)]; if (tool === 't') { at = {t: 'text', s: '', x: e.clientX, y: e.clientY}; shapes.push(at); from = null } else if (tool === 'v') did('click', place(e)) });
let moves = 0; addEventListener('pointermove', () => { if (from) moves++ });
addEventListener('pointerup', e => { if (from && tool === 'r') { shapes.push({t: 'r', x: from[0], y: from[1], w: e.clientX - from[0], h: e.clientY - from[1]}); did('rect', from[2] + ' ' + place(e) + ' ' + moves); tool = 'v' } from = null; moves = 0; paint() });
addEventListener('wheel', e => { e.preventDefault(); if (e.ctrlKey) did('zoom', e.deltaY < 0 ? 'in' : 'out'); else did('pan', 1) }, {passive: false});
addEventListener('compositionend', e => { if (at) { at.s += e.data; paint() } }); paint()</script>"""
REACT = HEAD % "틀" + """<div id=root></div><script>
// as React does it: the page only believes a value whose setter it did not see itself
const i = document.createElement('input'); i.setAttribute('aria-label', '이름'); root.append(i);
let last = ''; const d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
Object.defineProperty(i, 'value', {get() { return d.get.call(this) }, set(v) { last = v; d.set.call(this, v) }});
i.addEventListener('input', () => { const v = d.get.call(i); if (v !== last) { last = v; did('react', v) } });</script>"""


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        at = urlparse(self.path)
        if at.path == "/did":
            CAME.append({k: v[0] for k, v in parse_qs(at.query, keep_blank_values=True).items()})
            body = b"ok"
        else:
            page = {"/": FORM.replace("%d", str(self.server.server_port)), "/two": TWO, "/inner": INNER, "/many": MANY, "/join": JOIN, "/shop": SHOP, "/mail": MAIL, "/pay": PAY, "/chips": CHIPS, "/talk": TALK, "/bin": BIN, "/found": HEAD % ("찾은 것: " + parse_qs(at.query).get("w", [""])[0]) + "<h1>찾은 것</h1>", "/react": REACT, "/draw": DRAW}.get(at.path)
            if page is None:
                self.send_response(404)
                self.end_headers()
                return
            body = page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def until(ask, seconds: float):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        try:
            got = ask()
        except Exception:  # noqa: BLE001 - the page is changing
            got = None
        if got:
            return got
        time.sleep(0.03)
    return None


def came(what: str, seconds: float = 3.0):
    return until(lambda: next((c for c in CAME if c["what"] == what), None), seconds)


def timed(fn, *a, **k):
    t = time.perf_counter()
    out = fn(*a, **k)
    return out, time.perf_counter() - t


def title() -> str:
    u = ctypes.windll.user32
    buf = ctypes.create_unicode_buffer(300)
    u.GetWindowTextW(u.GetForegroundWindow(), buf, 300)
    return buf.value


def go(tools, url: str) -> str:
    return tools.do_steps([{"action": "press_key", "keys": "ctrl+l"}, {"action": "type_text", "text": url}, {"action": "press_key", "keys": "Return"}])


def in_korean() -> None:
    """Chrome and Edge as a Korean Windows has them: their own words are Korean (on a test machine only)."""
    import winreg

    for path in (r"SOFTWARE\Policies\Google\Chrome", r"SOFTWARE\Policies\Microsoft\Edge"):
        with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            winreg.SetValueEx(key, "ApplicationLocaleValue", 0, winreg.REG_SZ, "ko")


def as_used_before() -> None:
    """A PC whose browsers were started before: their first questions are answered (on a test machine only)."""
    import os
    import winreg

    there = Path(os.environ["LOCALAPPDATA"], "Google", "Chrome", "User Data")
    there.mkdir(parents=True, exist_ok=True)
    (there / "First Run").touch()
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\Microsoft\Edge") as key:
        winreg.SetValueEx(key, "HideFirstRunExperience", 0, winreg.REG_DWORD, 1)


def close_all(exe: str) -> None:
    from triple.apps import close_window

    for h in windows(exe):
        close_window(h)
    until(lambda: not windows(exe), 5)


def ways(exe: str, app_id: str) -> None:
    """How long until the window is there, by each way Windows has to start a program."""
    import os
    import statistics

    from triple.apps import registered

    path = registered(exe) or exe
    for name, start in (("explorer", lambda: subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id])),
                        ("shell", lambda: os.startfile("shell:AppsFolder\\" + app_id)), ("path", lambda: os.startfile(path))):
        took = []
        for _ in range(4):
            close_all(exe)
            time.sleep(0.7)
            t = time.perf_counter()
            start()
            took.append(time.perf_counter() - t if until(lambda: windows(exe), 10) else 99)
        print(f"    {exe} by {name}: {' '.join(f'{x:.2f}' for x in took)} s, middle {statistics.median(took):.2f}", flush=True)
    close_all(exe)


NAMES = {"chrome": ("Chrome", "크롬", "chrome.exe", "chrome"), "edge": ("Edge", "엣지", "msedge.exe", "microsoftedge")}


def check(which: str, look: bool, web: bool) -> None:
    english, browser, exe, app = NAMES[which]
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    tools.rt.overlay.confirm = lambda *a, **k: True
    from triple.reflex import Handoff, Reflex

    print(f"\n== {browser}", flush=True)
    try:
        said, s = timed(tools.open_app, english)
        row("it opens by its English name, the first time ever", said.startswith("opened"), f"{said[:120]!r} {s:.1f} s")
        tools.apps.look_again(browser)
        names = tools.apps._names or {}
        print("    programs:", ", ".join(n for n, _ in names.values())[:1500], flush=True)
        if app in names or "google" + app in names:
            ways(exe, (names.get(app) or names.get("google" + app))[1])
            ways("notepad.exe", next(v[1] for k, v in names.items() if k == "notepad"))
        said, s = timed(tools.open_app, browser)
        row("it opens by its Korean name", said.startswith("opened"), f"{said[:120]!r} {s:.1f} s")
        if look:
            for after in (0, 0.5, 1.5, 3):
                time.sleep(after)
                said, s = timed(tools.list_elements)
                print(f"    after {after} more s: {said.count(chr(10))} lines in {s * 1000:.0f} ms: {' | '.join(said.split(chr(10))[:60])[:1500]}", flush=True)
        said, s = timed(go, tools, base + "/")
        row("an address typed and gone to", until(lambda: "크롬 점검" in title(), 8), f"{title()!r} {s:.1f} s; {said[-120:]!r}")
        t = time.perf_counter()
        seen = until(lambda: "찾아보기" in tools.find_element("찾아보기") and "No element" not in tools.find_element("찾아보기"), 15)
        row("the page's buttons are seen", seen, f"{time.perf_counter() - t:.2f} s after the title; {tools.find_element('찾아보기')!r}")
        said, s = timed(tools.list_elements)
        row("list_elements shows the page", "검색어" in said and "찾아보기" in said, f"{said.count(chr(10))} lines, {s * 1000:.0f} ms")
        if look:
            print("    " + said.replace("\n", "\n    ")[:3500], flush=True)

        def step(name, do, what, more=None, required=True):
            CAME.clear()
            said, s = timed(do)
            got = came(what)
            if more is not None and got:
                # the page tells each letter in a request of its own: on a busy PC the last one was measured up to 2.8 s after the field had all of it
                got = until(lambda: any(c["what"] == what and c["more"] == more for c in CAME), 8)
            row(name, got, f"{s * 1000:.0f} ms; {str(said)[:140]!r}; came: {CAME[-2:]}" + ("" if got else f"; the page now: {tools.list_elements()[:900]!r}"), required)

        step("text into a field", lambda: tools.type_into("검색어", "아이유 노래"), "input", "아이유 노래")
        step("a button", lambda: tools.press_element("찾아보기"), "press", "아이유 노래")
        step("a check box", lambda: tools.press_element("약관 읽음"), "check", "true")
        step("text into a rich text field (mail, chat)", lambda: tools.type_into("본문", "안녕하세요 반가워요"), "edit", "안녕하세요 반가워요")
        row("a password field is the user's", "password" in tools.type_into("비밀번호", "x"), "")
        step("something that is only a box with a click", lambda: tools.press_element("카드 열기"), "div")
        step("a button inside a frame of another site", lambda: tools.press_element("안쪽 버튼"), "inner")
        step("a button in a shadow", lambda: tools.press_element("그림자 버튼"), "shadow")
        step("text into a note without a role", lambda: tools.type_into("메모장칸", "우유 사기"), "note", "우유 사기")
        step("the same put right", lambda: tools.type_into("메모장칸", "우유와 빵 사기"), "note", "우유와 빵 사기")
        step("text into a chat field of one line", lambda: tools.type_into("채팅 칸", "지금 가는 중"), "chat", "지금 가는 중")
        step("text into a long field", lambda: tools.type_into("긴 글", "첫 줄\n둘째 줄"), "area", "첫 줄\n둘째 줄")
        step("a date", lambda: tools.type_into("날짜", "2026-12-31"), "date", "2026-12-31")
        step("a number", lambda: tools.type_into("수량", "3"), "number", "3")
        step("a slider", lambda: tools.type_into("밝기", "70"), "range", "70")
        step("a choice made of boxes", lambda: tools.do_steps([{"action": "press_element", "text": "도시"}, {"action": "press_element", "text": "대구"}]), "city", "대구")
        step("a switch", lambda: tools.press_element("알림 켜기"), "switch")
        step("one of two", lambda: tools.press_element("크게"), "radio", "크게")
        step("a button that wakes up after a field", lambda: tools.do_steps([{"action": "type_into", "field": "닉네임", "text": "밤"}, {"action": "press_element", "text": "다음 단계로"}]), "next")
        said, s = timed(tools.press_element, "품절된 상품")
        row("a grey button is told", "greyed out" in said, f"{said!r} {s:.1f} s")
        step("a question of the page", lambda: tools.do_steps([{"action": "press_element", "text": "물어보기"}, {"action": "press_element", "text": "확인" if "확인" in tools.list_elements() else "OK"}]), "alert", "true")
        over = tools.uia.into_view(until(lambda: tools._matches("메뉴 위에 올리기"), 6)[0])
        step("a menu that comes under the pointer", lambda: (tools.move(*tools.rt.screen.geometry.to_shot(*over.center)), tools.do_steps([{"action": "press_element", "text": "숨은 메뉴"}]))[1], "hover")
        step("a box with a click far below", lambda: tools.press_element("아래 카드"), "far-card")
        said = tools.list_elements()
        row("the list tells what is filled in and what is on", "= '아이유 노래'" in said or "on at" in said, said.replace("\n", " | ")[:300])
        step("a button that comes later", lambda: tools.do_steps([{"action": "press_element", "text": "기다려 보기"},
                                                                  {"action": "press_element", "text": "늦게 온 버튼"}]), "late")
        step("a button far below", lambda: tools.press_element("맨 아래 버튼"), "below")
        step("a choice", lambda: tools.do_steps([{"action": "press_element", "text": "과일"}, {"action": "press_element", "text": "포도"}]), "select", "포도")
        step("a choice by its name in one go", lambda: tools.type_into("과일", "배"), "select", "배")
        said = tools.type_into("과일", "수박")
        row("what a list does not have is told, with what it has", "사과" in said and "포도" in said, said)
        go(tools, base + "/join")
        until(lambda: "No element" not in tools.find_element("휴대폰"), 6)
        reflex = Reflex(tools, (5, 5))
        CAME.clear()
        said, s = timed(reflex, "이름 김민수, 생년월일 2000-03-05, 전화번호 010-1234-5678, 여자, 직업은 회사원, 약관 동의로 채우고 저장해줘")
        want = {("이름", "김민수"), ("생일", "2000-03-05"), ("전화", "010-1234-5678"), ("성별", "여"), ("직업", "회사원"), ("약관", "true"), ("저장", "김민수")}
        filled = until(lambda: want <= {(c["what"], c["more"]) for c in CAME}, 4)
        row("a whole form from one sentence, without Claude", filled and not isinstance(said, Handoff), f"{s:.2f} s {said!r} lacks {want - {(c['what'], c['more']) for c in CAME}}")
        go(tools, base + "/shop")
        until(lambda: "No element" not in tools.find_element("상품 검색"), 6)
        cards, yes = [], tools.rt.overlay.confirm
        tools.rt.overlay.confirm = lambda message, *a, **k: cards.append(message)
        said = tools.do_steps([{"action": "press_element", "text": "장바구니 정리"}, {"action": "press_element", "text": "확인"}])
        row("a window that only tells of a deletion is asked about", len(cards) == 1 and "삭제" in cards[0] and not any(c["what"] == "emptied" for c in CAME), f"{cards} {said!r}")
        tools.press_element("취소")
        tools.rt.overlay.confirm = yes
        go(tools, base + "/mail")
        until(lambda: "No element" not in tools.find_element("편지쓰기"), 6)
        cards.clear()
        CAME.clear()
        tools.rt.overlay.confirm = lambda message, *a, **k: cards.append(message)
        said, s = timed(reflex, "kim@example.com한테 제목 회의, 내용 내일 3시에 봐요로 메일 보내줘")
        want = {("to", "kim@example.com"), ("subject", "회의"), ("body", "내일 3시에 봐요")}
        filled = until(lambda: want <= {(c["what"], c["more"]) for c in CAME}, 4)
        row("a mail from one sentence, without Claude, asked about before it goes", filled and len(cards) == 1 and "보내기" in cards[0] and not any(c["what"] == "sent" for c in CAME),
            f"{s:.2f} s {said!r} {cards} {CAME[-3:]}")
        row("2.8.1: the card says who gets it and what it says", all(w in cards[-1] for w in ("받는 사람: kim@example.com", "제목: 회의", "내용: “내일 3시에 봐요”")), repr(cards[-1:]))

        def instead(message, *a, **k):  # the page puts in somebody else while the user reads
            tools.type_into("수신자", "other@example.com")
            return True

        tools.rt.overlay.confirm = instead
        said = tools.press_element("보내기")
        row("2.8.1: somebody else is put in while the user is asked: not sent", "changed while" in said and not any(c["what"] == "sent" for c in CAME), said[:200])
        from triple.answers import answer
        from triple.deeds import Deeds

        def agrees(message, *a, **k):
            cards.append(message)
            return True

        def pressed(page, first, button, what, holds, kept):
            go(tools, base + page)
            until(lambda: "No element" not in tools.find_element(first), 6)
            cards.clear()
            CAME.clear()
            if page == "/talk":
                tools.type_into("민수에게 메시지 보내기", "응, 저녁에 봐")
            until(lambda: len(tools._goes(what, button, None)) >= len(holds) - 1, 4)  # the names of a page come a moment after it
            before = len(Deeds().all())
            _, took = timed(tools._goes, what, button, None)
            said, s = timed(tools.press_element, button)
            rows = Deeds().all()[before:]
            row(f"2.8.1: {page}: the card tells it, and it is remembered", len(cards) == 1 and all(h in cards[0] for h in holds) and until(lambda: CAME, 4) and len(rows) == 1
                and rows[0]["what"] == what and kept in str(rows[0]), f"{s * 1000:.0f} ms, of it {took * 1000:.0f} ms a look at what goes; {said!r} {cards} {rows}")

        tools.rt.overlay.confirm = agrees
        pressed("/chips", "보내기", "보내기", "보내기", ("minsu@example.com", "제목: 견적서", "내용: “내일 뵙겠습니다”"), "minsu@example.com")
        pressed("/talk", "전송", "전송", "보내기", ("받는 곳: 민수", "내용: “응, 저녁에 봐”"), "응, 저녁에 봐")
        pressed("/pay", "결제하기", "결제하기", "결제", ("총 결제금액", "33,000원"), "33,000원")
        pressed("/bin", "삭제", "삭제", "삭제", ("고른 것: 바다.jpg, 강.jpg",), "바다.jpg")
        said = answer("오늘 뭐 보냈어?")
        row("2.8.1: asked what was sent", "minsu@example.com" in said and "민수에게" in said and "33,000" not in said, repr(said[:300]))
        go(tools, base + "/mail")
        until(lambda: "No element" not in tools.find_element("편지쓰기"), 6)
        tools.press_element("편지쓰기")
        until(lambda: "No element" not in tools.find_element("편지 본문"), 6)
        tools.rt.overlay.confirm = yes
        CAME.clear()
        said, s = timed(reflex, "제목은 안녕하세요 내용은 잘 지내시죠로 써 줄래?")
        want = {("subject", "안녕하세요"), ("body", "잘 지내시죠")}
        row("two fields without a comma", until(lambda: want <= {(c["what"], c["more"]) for c in CAME}, 4), f"{s:.2f} s {said!r} {CAME[-3:]}")
        address = title()
        for words, there in (("야 새 탭 좀 열어 줄래?", lambda: title() != address), ("컨트롤 더블유 눌러 주시겠어요?", lambda: title() == address),
                             ("please open a new tab", lambda: title() != address), ("close this tab", lambda: title() == address)):
            said, s = timed(reflex, words)
            row(f"however it is said: {words}", isinstance(said, str) and not isinstance(said, Handoff) and until(there, 4), f"{s:.2f} s {said!r} {title()!r}")
        said, s = timed(reflex, "인터넷 켜 주세요")
        row("the internet is the browser", isinstance(said, str) and not isinstance(said, Handoff), f"{s:.2f} s {said!r} {title()!r}")
        go(tools, base + "/shop")
        until(lambda: "No element" not in tools.find_element("상품 검색"), 6)
        address = title()
        for words, there in (("새 탭 열어줘", lambda: title() != address), ("맨 앞 탭으로 가줘", lambda: address.split(" - ")[0] in title()), ("마지막 탭으로 가줘", lambda: address.split(" - ")[0] not in title()), ("탭 닫아줘", lambda: title() == address)):
            said, s = timed(reflex, words)
            row(f"tabs: {words}", isinstance(said, str) and not isinstance(said, Handoff) and until(there, 4), f"{s:.2f} s {said!r} {title()!r}")
        said, s = timed(reflex, "노트북 검색해줘")
        row("a search with no place named: the field of the page", until(lambda: "찾은 것: 노트북" in title(), 5) and not isinstance(said, Handoff), f"{s:.2f} s {said!r} {title()!r}")
        go(tools, base + "/shop")
        until(lambda: "No element" not in tools.find_element("상품 검색") and "찾은" not in title(), 6)
        said, s = timed(reflex, "여기서 무선 마우스를 검색해서 제일 싼 걸 알려줘")
        row("the search of the site, the rest is Claude's", until(lambda: "찾은 것: 무선 마우스" in title(), 5) and isinstance(said, Handoff), f"{s:.2f} s {said!r} {title()!r}")
        go(tools, base + "/")  # the browser would make "/found?w=..." of it, the page it was on last
        row("the address that was typed, not what the browser makes of it", until(lambda: "점검" in title(), 6), title())
        step("a link", lambda: tools.press_element("둘째 쪽"), "two-open")
        step("a button on the next page, at once", lambda: tools.do_steps([{"action": "press_element", "text": "둘째 버튼"}]), "two")
        tools.press_key("alt+Left")
        row("back", until(lambda: "점검" in title() or "눌림" in title(), 5), title())
        step("a link that opens a tab", lambda: tools.do_steps([{"action": "press_element", "text": "새 탭으로 가기"}]), "two-open")
        row("the new tab is in front", until(lambda: "둘째" in title(), 5), title())
        step("a button in the new tab, at once", lambda: tools.do_steps([{"action": "press_element", "text": "둘째 버튼"}]), "two")
        tools.press_key("ctrl+w")
        row("the tab closed again", until(lambda: "점검" in title() or "눌림" in title(), 5), title())
        go(tools, base + "/react")
        until(lambda: "No element" not in tools.find_element("이름"), 6)
        step("text into a React field", lambda: tools.type_into("이름", "김민수"), "react", "김민수")
        go(tools, base + "/many")
        until(lambda: "많은 글" in title(), 8)
        for name, do in (("a long page listed", tools.list_elements), ("again", tools.list_elements),
                         ("one name found on it", lambda: tools.find_element("소식 1200번 이야기")), ("again", lambda: tools.find_element("소식 1200번 이야기"))):
            said, s = timed(do)
            row(f"long page: {name}", s < 1.5, f"{s * 1000:.0f} ms, {said.count(chr(10)) + 1} lines, {said[:80]!r}", required=False)
        for name, do in (("by name", lambda: tools.uia.elements_named("없는 이름표")), ("in lists", lambda: tools.uia.find_in_lists("없는 이름표")),
                         ("the page there?", tools._page_awaited), ("read from the picture", lambda: tools._read("없는 이름표")), ("the picture", tools.screenshot)):
            print(f"      {name}: {timed(do)[1] * 1000:.0f} ms", flush=True)
        said, s = timed(tools.find_element, "없는 이름표")
        row("long page: a name that is not there", s < 1.5, f"{s * 1000:.0f} ms {said!r}", required=False)
        step("long page: the button at its end", lambda: tools.press_element("끝에 있는 버튼"), "many")

        # it runs already
        subprocess.Popen(["notepad.exe"])
        until(lambda: "메모장" in title() or "otepad" in title(), 8)
        before = len(windows(exe))
        said, s = timed(tools.switch_window, browser)
        row("back to it by its name", exe in front_exe(), f"{said[:100]!r} {s * 1000:.0f} ms; {title()!r}")
        tools.switch_window("메모장")
        said, s = timed(tools.open_app, browser)
        row("opened again while it runs", exe in front_exe(), f"{said[:100]!r} {s:.1f} s; {title()!r}; windows {before} -> {len(windows(exe))}")
        reflex = Reflex(tools, (500, 400))
        for words, mark in ((f"{browser}에서 서울 날씨 검색해줘", "날씨"), (f"{browser}에서 유튜브 열어줘", "YouTube"), ("네이버 열어줘", "NAVER")):
            tools.switch_window("메모장") if browser in words else None
            said, s = timed(reflex, words)
            row(f"{words!r} without Claude, in that browser", front_exe() == exe, f"{said!r} {s:.2f} s; {title()!r}")
            row("   its page came", until(lambda: mark in title(), 10), title(), required=False)
        if web:
            real(tools, look)
    finally:
        server.shutdown()
        tools.close()


def draw(which: str) -> None:
    """Design on a canvas: shapes, words, duplicates and zoom, to the pixel; then editors on the web that need no login."""
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    tools.rt.overlay.confirm = lambda *a, **k: True
    g = tools.rt.screen.geometry
    try:
        tools.open_app(NAMES[which][1])
        for _ in range(4):  # Chrome's own news may come in front in its first seconds
            go(tools, f"http://127.0.0.1:{server.server_port}/draw")
            if until(lambda: "Figma" in title(), 4) and not until(lambda: "Figma" not in title(), 1.5):
                break
        said = tools.list_elements()
        row("draw: Claude is told the keys of the program", "r rectangle" in said, said[-300:])

        def off(asked, got) -> int:
            return max(abs(a - b) for a, b in zip(asked, got))

        for (x0, y0), (x1, y1) in (((200, 260), (420, 400)), ((500, 300), (507, 306)), ((800, 600), (560, 480))):
            CAME.clear()
            said, s = timed(tools.do_steps, [{"action": "press_key", "keys": "r"}, {"action": "drag", "x0": x0, "y0": y0, "x1": x1, "y1": y1}])
            got = came("rect")
            nums = [int(n) for n in got["more"].replace(",", " ").split()] if got else []
            far = off([*g.to_screen(x0, y0), *g.to_screen(x1, y1)], nums) if nums else 99
            row(f"draw: a rectangle {x1 - x0} x {y1 - y0} to the pixel", far <= 1, f"{far} px off, {nums[4] if nums else 0} moves, {s * 1000:.0f} ms, {said!r}")
        CAME.clear()
        said, s = timed(tools.do_steps, [{"action": "press_key", "keys": "t"}, {"action": "click", "x": 240, "y": 520}, {"action": "type_text", "text": "Hello 트리플 여름 세일"}, {"action": "press_key", "keys": "Escape"}])
        got = came("text")
        row("draw: words on the canvas", got and got["more"] == "Hello 트리플 여름 세일", f"{got} {s * 1000:.0f} ms")
        CAME.clear()
        tools.press_key("ctrl+d")
        row("draw: a key of the page, not of the browser", came("duplicate"), str(CAME))
        CAME.clear()
        tools.show_zoom(180, 240, 440, 420)
        said = tools.click(100, 100, in_zoom=True)
        got = came("click")
        row("draw: a click in the zoomed picture", got, f"{said!r} {got}")
        read = tools._read("여름")
        row("draw: words on the canvas are read from the picture", read, str(read)[:200], required=False)
        for name, url, keys in (("tldraw", "https://www.tldraw.com/", "r"), ("Excalidraw", "https://excalidraw.com/", "r"), ("Photopea", "https://www.photopea.com/", ""),
                                ("Figma", "https://www.figma.com/", ""), ("Canva", "https://www.canva.com/ko_kr/", ""), ("Penpot", "https://penpot.app/", ""), ("draw.io", "https://app.diagrams.net/?splash=0&ui=min", ""), ("Miro", "https://miro.com/", "")):
            go(tools, url)
            time.sleep(9)
            listed, ms = timed(tools.list_elements)
            before = tools.raw_screenshot() if hasattr(tools, "raw_screenshot") else None
            if keys:
                tools.press_key("Escape")
                tools.do_steps([{"action": "press_key", "keys": keys}, {"action": "drag", "x0": 380, "y0": 330, "x1": 620, "y1": 470}])
                time.sleep(0.6)
            after = tools.raw_screenshot() if keys else None
            changed = changed_in(before, after, (380, 330, 620, 470)) if keys and before is not None else None
            row(f"draw: {name}", listed.count("\n") > 8 and changed is not False, f"{ms * 1000:.0f} ms, {listed.count(chr(10))} lines, drawn: {changed}; {title()!r}", required=False)
            print("    " + " | ".join(listed.split("\n")[:60])[:1800], flush=True)
    finally:
        server.shutdown()
        tools.close()


def changed_in(a, b, box) -> bool:
    from PIL import ImageChops

    try:
        a, b = (i if hasattr(i, "crop") else i[0] for i in (a, b))
        return ImageChops.difference(a.convert("RGB").crop(box), b.convert("RGB").crop(box)).getbbox() is not None
    except Exception as exc:  # noqa: BLE001
        print("   ", type(exc).__name__, exc)
        return False


def real(tools, look: bool) -> None:
    for site, words, mark in (("구글", "서울 날씨", "날씨"), ("유튜브", "아이유", "아이유"), ("네이버", "맛집", "맛집"), ("위키백과", "세종대왕", "세종")):
        said, s = timed(tools.search_web, site, words)
        t = time.perf_counter()
        found = until(lambda: mark in tools.list_elements(), 12)
        listed, ms = timed(tools.list_elements)
        row(f"web: {site}", found, f"{s:.1f} s, page {time.perf_counter() - t:.1f} s, list {ms * 1000:.0f} ms {listed.count(chr(10))} lines; {title()!r} {said[:80]!r}", required=False)
        if look:
            print("    " + " | ".join(listed.split("\n")[:70])[:2500], flush=True)
    for name, url in (("mail", "https://mail.google.com/"), ("naver", "https://www.naver.com/"), ("youtube", "https://www.youtube.com/")):
        go(tools, url)
        time.sleep(4)
        listed, ms = timed(tools.list_elements)
        row(f"web: {name}", listed.count("\n") > 12, f"list {ms * 1000:.0f} ms {listed.count(chr(10))} lines; {title()!r}", required=False)
        if look:
            print("    " + " | ".join(listed.split("\n")[:70])[:2500], flush=True)


def exe_of_window(hwnd: int) -> str:
    k, pid, buf, n = ctypes.windll.kernel32, ctypes.c_ulong(), ctypes.create_unicode_buffer(400), ctypes.c_ulong(400)
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid.value)
    if not h:
        return ""
    k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(n))
    k.CloseHandle(ctypes.c_void_p(h))
    return buf.value.rsplit("\\", 1)[-1].lower()


def front_exe() -> str:
    return exe_of_window(ctypes.windll.user32.GetForegroundWindow() or 0)


def windows(exe: str) -> list[int]:
    from triple.apps import visible_windows

    return [h for h in visible_windows() if exe_of_window(h) == exe]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--browser", action="append", choices=list(NAMES))
    p.add_argument("--look", action="store_true")
    p.add_argument("--test-machine", action="store_true", help="answer the browsers' first questions beforehand (changes this PC)")
    p.add_argument("--web", action="store_true")
    p.add_argument("--korean", action="store_true", help="the browsers' own words in Korean (with --test-machine)")
    p.add_argument("--draw", action="store_true", help="only the canvas and the editors on the web")
    a = p.parse_args()
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    if a.test_machine:
        as_used_before()
        if a.korean:
            in_korean()
    for browser in a.browser or list(NAMES):
        try:
            draw(browser) if a.draw else check(browser, a.look, a.web)
        except Exception as exc:  # noqa: BLE001 - said, and the next one
            import traceback

            traceback.print_exc()
            row(f"{browser}: the check went through", False, f"{type(exc).__name__}: {exc}")
    bad = [n for ok, required, n in ROWS if required and not ok]
    print(f"\n{sum(ok for ok, *_ in ROWS)}/{len(ROWS)}; failed: {bad or 'nothing'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
