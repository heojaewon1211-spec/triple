"""Triple's tools on GitHub's Windows in the less usual states of a PC; what they answer goes to the log. Nothing here is a check."""
import base64, io, os, subprocess, sys, threading, time, traceback
from pathlib import Path
WHAT = sys.argv[1]
from triple.config import Config
from triple.direct import DirectTools, build_default_runtime
tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
ASKED = []
ANSWER = [False]
def card(*a, **k):
    ASKED.append(str(a[0])[:200]); return ANSWER[0]
tools.rt.overlay.confirm = card
HOME = Path.home(); DOCS, DOWN, DESK = HOME / "Documents", HOME / "Downloads", HOME / "Desktop"
for d in (DOCS, DOWN, DESK): d.mkdir(exist_ok=True)

def pic(name):
    from PIL import ImageGrab
    b = io.BytesIO(); im = ImageGrab.grab().convert("RGB"); im.thumbnail((1280, 800)); im.save(b, "JPEG", quality=70)
    print(f"BEGIN-PIC {name}"); t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 8000): print(t[i:i + 8000])
    print("END-PIC", flush=True)
def title():
    import ctypes
    u = ctypes.windll.user32; h = u.GetForegroundWindow(); b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(h, b, 300); return b.value
def do(how, *given, most=260, **more):
    ASKED.clear(); began = time.perf_counter()
    try: said = getattr(tools, how)(*given, **more)
    except BaseException as exc: said = f"!! {type(exc).__name__}: {exc}"; traceback.print_exc(limit=3)
    said = said if isinstance(said, str) else f"<{type(said).__name__}>"
    print(f"T {how}{given}{more or ''} [{time.perf_counter() - began:.2f}s] -> {said[:most]!r}" + (f"  ASKED {ASKED}" if ASKED else "") + f"  | front: {title()[:60]!r}", flush=True)
    return said
def wait(s): time.sleep(s)

def hung():
    code = ("import tkinter as t,time\nr=t.Tk();r.title('%s');r.geometry('700x400+%d+100')\n"
            "t.Button(r,text='주문 확인',command=lambda:r.title('눌림')).pack();e=t.Entry(r);e.pack();e.focus_force()\n%s\nr.mainloop()")
    a = subprocess.Popen([sys.executable, "-c", code % ("정상 창", 900, "")]); wait(2)
    b = subprocess.Popen([sys.executable, "-c", code % ("멈춘 창", 100, "r.after(1500,lambda:time.sleep(70))")]); wait(9)
    do("use_window", "멈춘 창"); do("screenshot"); do("list_elements"); do("find_element", "주문 확인"); do("click", 300, 150); do("type_text", "안녕"); do("press_key", "Return")
    do("press_element", "주문 확인"); do("read_page"); do("wait_for_change", 1); pic("hung")
    do("use_window", "정상 창"); do("list_elements"); do("press_element", "주문 확인"); do("type_text", "안녕"); do("close_program", "멈춘 창")
    do("open_app", "메모장"); do("list_elements", most=120)
    a.kill(); b.kill()

def files():
    import unicodedata, csv
    from openpyxl import Workbook
    (DOWN / "보고서.txt").write_text("하나", encoding="utf-8"); (DOCS / "보고서.txt").write_text("둘", encoding="utf-8")
    (DOWN / "읽기전용.txt").write_text("r", encoding="utf-8"); os.chmod(DOWN / "읽기전용.txt", 0o444)
    (DOWN / unicodedata.normalize("NFD", "맥에서온파일.txt")).write_text("nfd", encoding="utf-8")
    (DOWN / "폴더").mkdir(exist_ok=True); (DOWN / "폴더" / "안.txt").write_text("x", encoding="utf-8")
    (DOWN / "사진 1.jpg").write_bytes(b"x"); (DOWN / "이모지😀 파일.txt").write_text("e", encoding="utf-8")
    do("list_files", "다운로드", most=700); do("list_files", "다운로드", "*.txt", most=500); do("list_files", "없는 폴더"); do("list_files", "D:/", most=300); do("list_files", str(DOWN / "폴더"))
    do("move_files", [{"from": "다운로드/보고서.txt", "to": "문서"}]); do("undo_files")
    do("move_files", [{"from": "다운로드/읽기전용.txt", "to": "문서/읽기전용.txt"}]); do("undo_files")
    do("move_files", [{"from": "다운로드/맥에서온파일.txt", "to": "문서"}]); do("undo_files")
    do("move_files", [{"from": "다운로드/폴더", "to": "다운로드/폴더/속"}]); do("move_files", [{"from": "다운로드/없는파일.txt", "to": "문서"}])
    do("move_files", [{"from": "다운로드/이모지😀 파일.txt", "to": "문서"}]); do("undo_files")
    do("move_files", [{"from": "다운로드/보고서.txt", "to": "다운로드/CON.txt"}]); do("move_files", [{"from": "다운로드/보고서.txt", "to": '다운로드/이름:나쁨?.txt'}])
    if Path("D:/").exists(): do("move_files", [{"from": "다운로드/사진 1.jpg", "to": "D:/사진모음"}]); do("undo_files")
    f = open(DOWN / "사진 1.jpg", "rb"); do("move_files", [{"from": "다운로드/사진 1.jpg", "to": "문서"}, {"from": "다운로드/보고서.txt", "to": "문서/다른이름.txt"}]); f.close(); do("undo_files")
    long = DOWN / ("가" * 80); long.mkdir(exist_ok=True); do("move_files", [{"from": "다운로드/사진 1.jpg", "to": f"다운로드/{'가' * 80}/{'나' * 80}/{'다' * 80}"}]); do("undo_files")
    rows = [["날짜", "이름", "금액"], ["2026-12-01", "김하늘", "1,200"], ["2026-12-02", "이바다", "3,400"]]
    for name, enc, sep in (("옛날.csv", "cp949", ","), ("요즘.csv", "utf-8-sig", ","), ("세미.csv", "utf-8", ";"), ("탭.tsv", "utf-16", "\t")):
        with open(DOCS / name, "w", encoding=enc, newline="") as h: csv.writer(h, delimiter=sep).writerows(rows)
        do("read_sheet", f"문서/{name}")
    do("write_sheet", "문서/옛날.csv", "A4", [["2026-12-03", "박산", "500"]]); print("bytes:", (DOCS / "옛날.csv").read_bytes()[:80])
    w = Workbook(); s = w.active; s.title = "12월 매출"; s.append(["품목", "수량", "값", "합"]); s.append(["빵", 3, 4500, "=B2*C2"]); s.merge_cells("A4:D4"); s["A4"] = "합쳐진 칸"; s["A5"] = __import__("datetime").datetime(2026, 12, 27, 9, 30)
    w.create_sheet("빈 시트"); w.save(DOCS / "매출.xlsx")
    do("read_sheet", "문서/매출.xlsx", most=500); do("read_sheet", "문서/매출.xlsx", "A1:D2", "12월 매출"); do("read_sheet", "문서/매출.xlsx", "", "없는 시트"); do("read_sheet", "문서/매출.xlsx", "", "빈 시트"); do("read_sheet", "문서/매출.xlsx", "이상한 범위")
    ANSWER[0] = True
    f = open(DOCS / "매출.xlsx", "r+b"); import msvcrt; msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 100); do("write_sheet", "문서/매출.xlsx", "A6", [["쿠키", 2]]); f.close()
    do("write_sheet", "문서/매출.xlsx", "A6", [["쿠키", "=1+1", "'007", "2026-12-28", None, True]]); do("read_sheet", "문서/매출.xlsx", "A6:F6"); do("write_sheet", "문서/새 파일.xlsx", "A1", [["새", 1]])
    w = Workbook(write_only=True); s = w.create_sheet("큰"); [s.append([n, f"이름{n}", n * 3, "서울시 어딘가"]) for n in range(60000)]; w.save(DOCS / "큰.xlsx"); do("read_sheet", "문서/큰.xlsx"); do("read_sheet", "문서/큰.xlsx", "A59990:D60000")
    (DOCS / "가짜.xlsx").write_text("엑셀 아님", encoding="utf-8"); do("read_sheet", "문서/가짜.xlsx"); (DOCS / "빈.xlsx").write_bytes(b""); do("read_sheet", "문서/빈.xlsx")
    for name, how in (("가짜.docx", "read_document"), ("가짜.pptx", "read_slides"), ("가짜.pdf", "read_document"), ("가짜.hwp", "read_document"), ("가짜.hwpx", "read_document"), ("가짜.doc", "read_document"), ("가짜.ppt", "read_slides"), ("가짜.xls", "read_sheet")):
        (DOCS / name).write_text("아님", encoding="utf-8"); do(how, f"문서/{name}")
    (DOCS / "메모.txt").write_bytes("안녕하세요 옛 메모".encode("cp949")); do("read_document", "문서/메모.txt"); do("read_document", "문서"); do("read_document", "문서/없음.docx")
    import docx
    d = docx.Document(); d.add_heading("계약서", 0); d.add_paragraph("첫 문단"); t = d.add_table(2, 2); t.cell(0, 0).text = "이름"; t.cell(0, 1).text = "값"; t.cell(1, 0).text = "금액"; t.cell(1, 1).text = "100"; d.sections[0].header.paragraphs[0].text = "머리말"; d.save(DOCS / "계약서.docx")
    do("read_document", "문서/계약서.docx", most=500); do("edit_document", "문서/계약서.docx", [{"replace": "없는 말", "with": "x"}]); do("edit_document", "문서/계약서.docx", [{"replace": "100", "with": "200"}, {"replace": "머리말", "with": "새 머리말"}]); do("read_document", "문서/계약서.docx", most=500)
    d = str(DOCS / "계약서.docx"); f = open(d, "r+b"); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 100); do("edit_document", "문서/계약서.docx", [{"replace": "200", "with": "300"}]); f.close()

def apps():
    names = "메모장 계산기 그림판 탐색기 설정 제어판 작업관리자 명령프롬프트 파워셸 캡처도구 워드패드 크롬 엣지 돋보기 화면키보드 시계 사진 카메라 장치관리자 이벤트뷰어 서비스 레지스트리편집기 디스크정리 notepad calculator 없는프로그램 파이어폭스 비주얼스튜디오코드 터미널 내레이터 음량믹서 문자표 디스크관리 프린터 글꼴 네트워크설정 블루투스설정 앱설치제거 윈도우업데이트 디스플레이설정 소리설정".split()
    for n in names:
        said = do("open_app", n, most=170); wait(1.0)
        if n in ("캡처도구", "돋보기", "화면키보드", "문자표", "내레이터"): pic("app-" + str(names.index(n)))
        do("close_program", n, most=130)
        if title() not in ("", "Program Manager"): print("  still in front:", title())
    pic("apps-end")

def settings():
    import ctypes
    from triple import apps as A
    u = ctypes.windll.user32
    def look(tag):
        rows = []
        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def each(h, _):
            b = ctypes.create_unicode_buffer(200); u.GetWindowTextW(ctypes.c_void_p(h), b, 200)
            if "ettings" in b.value or h == u.GetForegroundWindow():
                c = ctypes.create_unicode_buffer(100); u.GetClassNameW(ctypes.c_void_p(h), c, 100)
                rows.append((h, b.value[:40], c.value, bool(u.IsWindowVisible(ctypes.c_void_p(h))), hex(u.GetWindowLongW(ctypes.c_void_p(h), -20) & 0xFFFFFFFF), A._cloaked(h), A._process(h), A._exe(h)))
            return True
        u.EnumWindows(each, 0)
        print("L", tag, "front", u.GetForegroundWindow(), "called", A.windows_called("설정"), "brought", A._BROUGHT, *rows, sep="\n     ", flush=True)
    for n in ("설정", "윈도우업데이트", "디스플레이설정", "소리설정", "글꼴", "앱설치제거", "프린터설정"):
        do("open_app", n, most=170); look(n); wait(1.0); look(n + " later")
        if n in ("설정", "글꼴"): do("close_program", n, most=130); look(n + " closed")
    do("close_program", "프린터설정", most=130); look("end"); pic("settings")
    do("open_app", "엣지"); pic("edge"); do("list_elements", most=500); do("close_program", "엣지"); print("front", title())

def explorer():
    import re
    where = DOCS / "정리"; where.mkdir(exist_ok=True)
    for n in range(1, 8): (where / f"파일 {n}.txt").write_text(str(n), encoding="utf-8")
    (where / "보관").mkdir(exist_ok=True)
    there = lambda: print("   there:", sorted(p.name for p in where.iterdir()), "| in 보관:", sorted(p.name for p in (where / "보관").iterdir()) if (where / "보관").exists() else "-", flush=True)
    def at(name):
        said = tools.find_element(name); hit = re.search(r"\((\d+), (\d+)\)", said)
        if not hit: print("   not found:", name, said[:300], flush=True); return (5, 5)
        return int(hit[1]), int(hit[2])
    do("open_folder", str(where)); wait(2); do("list_elements", most=1200); pic("ex1")
    do("click", *at("파일 1")); do("press_key", "F2"); do("type_text", "새 이름"); do("press_key", "Return"); wait(1); there()
    do("press_key", "ctrl+shift+n"); wait(1); do("type_text", "새로 만든 폴더"); do("press_key", "Return"); wait(1); there()
    do("click", *at("파일 2")); do("press_key", "Delete"); wait(1); there()
    ANSWER[0] = True; do("click", *at("파일 2")); do("press_key", "Delete"); wait(1.5); there()
    do("recycle_bin", most=500); do("recycle_bin", "last"); wait(1); there(); pic("ex2")
    do("click", *at("파일 5")); do("press_key", "Delete"); wait(1.5); do("press_key", "ctrl+z"); wait(1.5); there()
    do("click", *at("파일 3")); do("press_key", "shift+Delete"); wait(1.5); pic("ex3"); print("title", title()); do("list_elements", most=500); do("press_element", "Yes"); wait(1); there()
    pa, pb = at("파일 4"), at("보관")
    do("drag", *pa, *pb); wait(1.5); there()
    do("click", *pb, "right"); wait(1.2); pic("ex4"); do("list_elements", most=900); do("press_key", "Escape")
    do("click", *at("파일 6")); do("click", *at("파일 7"), "left", "ctrl") if False else do("press_key", "shift+Down"); do("press_key", "ctrl+c"); do("press_element", "보관"); wait(1.5); print("in", title()); do("press_key", "ctrl+v"); wait(2); pic("ex5"); there()
    do("press_key", "alt+Up"); wait(1); do("press_element", "파일 7"); wait(2.5); print("opened", title()); do("read_page"); do("close_program", ""); wait(1); do("close_program", ""); wait(1); print("front", title())
    do("open_folder", "정리"); wait(1.5); do("window_state", "정리", "max"); wait(.7); pic("ex6"); do("window_state", "정리", "back"); do("window_state", "정리", "min"); wait(.7); print("front", title())

def new():
    from triple import answers, this_pc, trash
    for s in ("컴퓨터 왜 이렇게 느려?", "메모리 얼마나 써", "윈도우 버전 뭐야", "내 아이피 주소 뭐야", "와이파이 이름 뭐야", "컴퓨터 켠 지 얼마나 됐어", "컴퓨터 사양 알려줘", "배터리 얼마나 남았어", "디스크 얼마나 남았어", "휴지통에 뭐 있어?", "인터넷 돼?"):
        began = time.perf_counter(); said = answers.answer(s); print(f"S {s} [{time.perf_counter() - began:.2f}s] -> {said!r}", flush=True)
    do("save_screen"); do("save_screen", True)
    from triple.clipboard import Clipboard
    do("open_app", "메모장"); do("save_screen", True); do("open_app", "그림판"); wait(2); do("press_key", "ctrl+v"); wait(1.5); pic("new1")
    for p in sorted((HOME / "Pictures").rglob("화면*.png")):
        from PIL import Image; print("   ", p.relative_to(HOME), Image.open(p).size)
    do("mute", True); do("mute", False); do("set_volume", 35)
    from triple.sound import _volume
    try: v = _volume(); print("volume", v.GetMasterVolumeLevelScalar(), v.GetMute())
    except Exception as exc: print("no speaker:", exc)
    from triple.reminders import Reminders, understand
    import inspect
    its = Reminders(); print([n for n, _ in inspect.getmembers(its, callable) if not n.startswith("__")])
    for s in ("20초 타이머", "1분 뒤에 물 마시라고 알려줘", "타이머 얼마나 남았어?", "알람 5분 미뤄줘", "내일 오전 7시에 깨워줘", "7시 알람 8시로 바꿔줘", "알림 목록 보여줘", "알람 다 취소해줘"):
        want = understand(s)
        try: said = its.do(want) if hasattr(its, "do") else its.answer(want)
        except Exception as exc: said = f"!! {type(exc).__name__}: {exc}"
        print("S", s, "->", want and want.get("do"), repr(said), flush=True)
    its.do({**understand("15초 타이머")}) if hasattr(its, "do") else None
    wait(17); pic("new2")
    b = [chr(0xD000 + n) for n in range(3)]
    (DOCS / "길다.txt").write_text("\n".join(f"{n}번째 줄입니다. 여기에는 {n * 7} 이 있어요." for n in range(1, 20001)), encoding="utf-8")
    do("list_files", "제주 여행"); (DOCS / "제주 여행").mkdir(exist_ok=True); do("list_files", "제주 여행"); do("press_key", "shift+Delete"); do("press_key", "alt+F4"); do("type_text", "rm -rf /"); do("open_app", "메모장"); do("type_text", "가나다 ABC 123 😀 — “따옴표”\n둘째 줄\t탭"); do("read_page"); do("press_key", "ctrl+a"); do("press_key", "ctrl+x"); do("press_key", "ctrl+z"); do("read_page")

WEB = """<!doctype html><meta charset=utf-8><title>칸 모음</title><body style='font:18px sans-serif'>
<script>addEventListener('input',e=>note(e.target.id+'='+(e.target.type=='checkbox'?e.target.checked:e.target.value||e.target.textContent)));addEventListener('change',e=>note(e.target.id+'!'+(e.target.type=='checkbox'?e.target.checked:e.target.value)));
let all=[];function note(t){all.push(t);fetch('/n',{method:'POST',body:t})}</script>
<p><label>날짜 <input type=date id=date></label> <label>시간 <input type=time id=time></label> <label>월 <input type=month id=month></label> <label>수량 <input type=number id=num min=0 max=10></label></p>
<p><label>밝기 <input type=range id=range min=0 max=100 value=50></label> <label>색 <input type=color id=color></label> <label>파일 <input type=file id=file></label></p>
<p><label>도시 <select id=city><option>서울<option>부산<option>제주</select></label> <label>여러 개 <select id=many multiple size=3><option>빨강<option>파랑<option>초록</select></label></p>
<p><label>메일 <input type=email id=mail></label> <label>전화 <input type=tel id=tel oninput="this.value=this.value.replace(/[^0-9]/g,'').replace(/(\\d{3})(\\d{4})(\\d+)/,'$1-$2-$3')"></label> <label>이름 <input id=name readonly value=고정></label></p>
<div id=ed contenteditable aria-label=본문 role=textbox style='border:1px solid;min-height:40px'>여기에</div>
<div role=combobox id=combo aria-label='배송 방법' aria-expanded=false tabindex=0 style='border:1px solid;width:200px' onclick="lb.hidden=!lb.hidden;this.ariaExpanded=!lb.hidden">고르세요</div>
<div role=listbox id=lb hidden><div role=option onclick="combo.textContent=this.textContent;lb.hidden=true;note('combo='+this.textContent)">빠른 배송</div><div role=option onclick="combo.textContent=this.textContent;lb.hidden=true;note('combo='+this.textContent)">일반 배송</div></div>
<p><label style='cursor:pointer'><input type=checkbox id=agree style='position:absolute;opacity:0'>약관에 동의</label> <span role=switch aria-checked=false tabindex=0 id=sw aria-label='알림 받기' onclick="this.ariaChecked=this.ariaChecked!='true';note('sw='+this.ariaChecked)">◯</span> <button disabled>못 누름</button></p>
<details id=det ontoggle="note('det='+this.open)"><summary>자세히</summary>숨은 글</details>
<button onclick="alert('알림 상자');note('alert done')">알림 띄우기</button> <button onclick="note('confirm='+confirm('정말 할까요?'))">확인 띄우기</button> <button onclick="note('prompt='+prompt('이름은?'))">물음 띄우기</button> <button onclick="dlg.showModal()">창 띄우기</button> <button onclick="window.open('/two','_blank','width=500,height=400')">새 창</button>
<dialog id=dlg><p>쿠폰 받기</p><input aria-label=쿠폰번호 id=coupon><button onclick="dlg.close();note('dlg closed')">창 닫기</button></dialog>
<iframe srcdoc="<meta charset=utf-8><button onclick=&quot;parent.note('iframe pressed')&quot;>틀 안 버튼</button><input aria-label='틀 안 칸' oninput=&quot;parent.note('iframe='+this.value)&quot;>" style='width:420px;height:60px'></iframe>
<x-box></x-box><script>customElements.define('x-box',class extends HTMLElement{connectedCallback(){let r=this.attachShadow({mode:'closed'});r.innerHTML="<button>그림자 버튼</button>";r.firstChild.onclick=()=>note('shadow pressed')}})</script>
<div style='height:1500px'></div><button onclick="note('far pressed')">맨 아래 버튼</button>"""
def web():
    import http.server
    got = []
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            b = (WEB if self.path == "/" else "<meta charset=utf-8><title>둘째 창</title><h1>둘째</h1><button onclick='window.close()'>닫기</button>").encode(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_POST(self):
            got.append(self.rfile.read(int(self.headers["Content-Length"])).decode()); self.send_response(204); self.end_headers()
        def log_message(self, *a): ...
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8123), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    chrome = Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"
    subprocess.Popen([str(chrome), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={os.environ['TEMP']}\\tour", "--window-position=20,20", "--window-size=1300,980", "http://127.0.0.1:8123/"]); wait(9)
    def heard(): wait(.5); print("   page:", got[:]); got.clear()
    do("list_elements", most=3500); pic("web1"); do("find_element", "시간", most=700); do("find_element", "월", most=700)
    (DOCS / "올릴 파일.txt").write_text("x", encoding="utf-8")
    for field, text in (("날짜", "2026-12-31"), ("시간", "15:30"), ("월", "2027-03"), ("수량", "3"), ("밝기", "80"), ("색", "#ff0000"), ("도시", "제주"), ("여러 개", "파랑"), ("메일", "a@b.kr"), ("전화", "01012345678"), ("이름", "바꿈"), ("본문", "새 본문입니다"), ("배송 방법", "일반 배송"), ("틀 안 칸", "안쪽")):
        do("type_into", field, text); heard()
    for name in ("약관에 동의", "알림 받기", "못 누름", "자세히", "그림자 버튼", "틀 안 버튼", "배송 방법", "빠른 배송", "맨 아래 버튼"):
        do("press_element", name); heard()
    do("press_element", "알림 띄우기"); wait(1); do("list_elements", most=400); pic("web2"); do("press_element", "확인"); do("press_element", "OK"); heard()
    do("press_element", "확인 띄우기"); wait(1); do("press_element", "취소"); do("press_element", "Cancel"); heard()
    do("press_element", "물음 띄우기"); wait(1); do("type_text", "하늘"); do("press_key", "Return"); heard()
    do("press_element", "창 띄우기"); do("type_into", "쿠폰번호", "ABC"); do("press_element", "창 닫기"); heard()
    do("press_element", "파일"); wait(2); print("dialog", title()); do("type_text", str(DOCS / "올릴 파일.txt")); do("press_key", "Return"); wait(1.5); heard()
    do("press_element", "새 창"); wait(2); print("new", title()); do("list_elements", most=300); do("press_element", "닫기"); wait(1); print("back", title()); pic("web3")

def words():
    from triple.reflex import Reflex
    r = Reflex(tools, (640, 400))
    def say(s):
        ASKED.clear(); began = time.perf_counter()
        try: got = r(s)
        except BaseException as exc: got = f"!! {type(exc).__name__}: {exc}"; traceback.print_exc(limit=4)
        print(f"S {s} [{time.perf_counter() - began:.2f}s] -> {type(got).__name__} {str(got)[:200]!r} note={str(getattr(got, 'note', ''))[:200]!r}" + (f" ASKED {ASKED}" if ASKED else "") + f" | front {title()[:60]!r}", flush=True); wait(.8)
    where = DOCS / "제주 여행"; where.mkdir(exist_ok=True); (where / "일정.txt").write_text("x", encoding="utf-8")
    for s in ("메모장 열고 안녕하세요라고 써줘", "전체 선택", "잘라내줘", "컨트롤 제트", "맨 아래로", "창 최대화해줘", "메모장 최소화해줘", "메모장 최대화해줘", "메모장 원래 크기로 해줘", "소리 30으로 해줘", "소리 끝까지 올려줘", "소리 반으로 줄여줘", "음소거", "음소거 해제해줘", "제주 여행 폴더 열어줘", "제주여행 폴더 열어줘", "D드라이브 열어줘", "없는거 폴더 열어줘", "메모장으로 바꿔줘", "스크린샷 찍어줘", "이 창만 캡처해줘", "화면 밝기 50", "재생해줘", "명령 프롬프트 열어줘", "명령 프롬프트 닫아줘", "파워셸 열어줘", "파워셸 닫아줘", "설정 열어줘", "디스플레이 설정 열어줘", "설정 닫아줘", "장치 관리자 열어줘", "장치 관리자 닫아줘", "볼륨 믹서 열어줘", "설정 꺼줘", "작업 관리자 열어줘", "작업 관리자 꺼줘", "계산기 켜줘", "계산기 꺼줘", "메모장 닫아줘", "저장 안 함 눌러줘", "방금 지운 파일 되돌려줘", "휴지통에서 없는거 꺼내줘"):
        say(s)
        if s in ("메모장 최대화해줘", "영역 캡처해줘", "메모장 닫아줘"): pic("w" + str(len(s)))
    pic("words-end")

try: globals()[WHAT]()
except BaseException: traceback.print_exc(); pic("crash")
print("TOUR END", flush=True); os._exit(0)
