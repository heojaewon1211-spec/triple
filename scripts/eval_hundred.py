"""One hundred everyday things, asked of the installed Triple 2.10.0; whether each was done is read from Windows, the page or the file, never from what
Triple says.   python -I eval_hundred.py programs|typing|files|web|answers"""
import base64, ctypes, datetime as dt, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
os.environ["APPDATA_REAL"] = os.environ["APPDATA"]
from eval_common import *
import eval_common
from triple.config import Config
from triple.direct import DirectTools, build_default_runtime
from triple.reflex import Reflex, Handoff
WHAT = sys.argv[1]; u = ctypes.windll.user32
tools = DirectTools(Config(live=True, overlay=False), build_default_runtime); reflex = Reflex(tools, (640, 400))
ASKED, YES = [], [False]
tools.rt.overlay.confirm = lambda message, *a, **k: (ASKED.append(str(message)), YES[0])[1]
HOME = Path.home(); DOCS, DOWN, DESK, PICS = HOME / "Documents", HOME / "Downloads", HOME / "Desktop", HOME / "Pictures"
for d in (DOCS, DOWN, DESK, PICS): d.mkdir(exist_ok=True)
from triple.care import Care  # noqa
from triple.reminders import Reminders, understand
from triple.answers import answer
from triple.hands import plain_words
ITS = Reminders()

def ask(said):
    """The way a sentence goes in Triple's window before Claude is asked (App._at_once)."""
    want = understand(said)
    if want: return "here", ITS.do(want)
    told = answer(said)
    if told: return "here", told
    tools.rt.guard.reset(); done = reflex(plain_words(said))
    if done is None or isinstance(done, Handoff): return "claude", str(done or "")[:200]
    return "here", done

ROWS = []
def case(no, name, fn):
    ASKED.clear(); YES[0] = WHAT == "files"; t = time.perf_counter(); fn_said = ""
    try:
        got = fn(); ok, detail = got if isinstance(got, tuple) else (got, "")
    except BaseException as exc: ok, detail = False, f"!! {type(exc).__name__}: {exc} @ {traceback.extract_tb(exc.__traceback__)[-1].lineno}"
    ROWS.append((no, name, bool(ok)))
    print(f"CASE|{no}|{WHAT}|{name}|{'PASS' if ok else 'FAIL'}|{time.perf_counter() - t:.2f}|{str(detail)[:330]!r}|cards {len(ASKED)}", flush=True)
    if not ok: pic(f"{WHAT}-{no}")
def pic(name):
    from PIL import ImageGrab
    try: b = io.BytesIO(); im = ImageGrab.grab().convert("RGB"); im.thumbnail((1100, 700)); im.save(b, "JPEG", quality=60)
    except Exception as exc: print("no picture", exc); return
    print(f"BEGIN-PIC {name}"); t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 8000): print(t[i:i + 8000])
    print("END-PIC", flush=True)
def hwnd_of(*words):
    out = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _):
        if u.IsWindowVisible(ctypes.c_void_p(h)):
            b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(ctypes.c_void_p(h), b, 300)
            if any(w in b.value for w in words): out.append(h)
        return True
    u.EnumWindows(each, 0); return ctypes.c_void_p(out[0]) if out else None
front = lambda *w: until(lambda: any(x in title() for x in w), 6)
def text_now():
    import uiautomation as auto
    w = auto.ControlFromHandle(u.GetForegroundWindow())
    for kind in (w.DocumentControl, w.EditControl):
        box = kind(searchDepth=8)
        if box.Exists(0.5):
            try: return box.GetValuePattern().Value.replace("\r\n", "\n").replace("\r", "\n")
            except Exception: return box.GetTextPattern().DocumentRange.GetText(-1).replace("\r\n", "\n").replace("\r", "\n")
    return None
def clip():
    from triple.clipboard import Clipboard
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"], capture_output=True); return r.stdout.decode("utf-8", "replace").rstrip("\r\n")
def said_front(sentence, *words):
    def go(): how, said = ask(sentence); ok = front(*words); return how == "here" and bool(ok), f"{how}: {said} | front {title()}"
    return go

def programs():
    case(1, "메모장 열어줘", said_front("메모장 열어줘", "otepad", "메모장"))
    case(2, "야 계산기 좀 켜 줄래?", said_front("야 계산기 좀 켜 줄래?", "alculator", "계산기"))
    case(3, "그림판 열어줘", said_front("그림판 열어줘", "Paint", "그림판"))
    case(4, "작업 관리자 열어줘", said_front("작업 관리자 열어줘", "Task Manager", "작업 관리자"))
    case(5, "설정 열어줘", said_front("설정 열어줘", "Settings", "설정"))
    def display():
        how, said = ask("디스플레이 설정 열어줘"); import uiautomation as auto
        ok = until(lambda: auto.WindowControl(searchDepth=1, SubName="Settings").TextControl(searchDepth=25, RegexName="Display|디스플레이").Exists(1), 8); return how == "here" and bool(ok), said
    case(6, "디스플레이 설정 열어줘", display)
    case(7, "제어판 열어줘", said_front("제어판 열어줘", "Control Panel", "제어판"))
    case(8, "크롬 열어줘", said_front("크롬 열어줘", "Chrome"))
    def edge():  # Edge's very first window has no title: the program in front counts
        import ctypes
        how, said = ask("엣지 열어줘")
        def exe():
            u, k = ctypes.windll.user32, ctypes.windll.kernel32; pid = ctypes.c_ulong(); u.GetWindowThreadProcessId(ctypes.c_void_p(u.GetForegroundWindow()), ctypes.byref(pid)); h = k.OpenProcess(0x1000, False, pid.value); b = ctypes.create_unicode_buffer(500); n = ctypes.c_ulong(500); k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, b, ctypes.byref(n)); k.CloseHandle(ctypes.c_void_p(h)); return b.value.lower()
        ok = until(lambda: "msedge" in exe(), 8); return how == "here" and bool(ok), f"{how}: {said} | in front {exe()} {title()}"
    case(9, "엣지 열어줘", edge)
    def size(sentence, right):
        def go():
            how, said = ask(sentence); h = hwnd_of("- Notepad", "메모장"); ok = h and until(lambda: right(h), 4); return how == "here" and bool(ok), f"{how}: {said}"
        return go
    case(10, "메모장 최소화해줘", size("메모장 최소화해줘", lambda h: u.IsIconic(h)))
    case(11, "메모장 최대화해줘", size("메모장 최대화해줘", lambda h: u.IsZoomed(h)))
    case(12, "메모장 원래 크기로 해줘", size("메모장 원래 크기로 해줘", lambda h: not u.IsZoomed(h) and not u.IsIconic(h)))
    case(13, "계산기로 바꿔줘", said_front("계산기로 바꿔줘", "alculator", "계산기"))
    def side():
        how, said = ask("메모장이랑 그림판 나란히 놔줘"); time.sleep(1.5); from ctypes import wintypes as w
        a, b = w.RECT(), w.RECT(); u.GetWindowRect(hwnd_of("- Notepad", "메모장"), ctypes.byref(a)); u.GetWindowRect(hwnd_of("Paint", "그림판"), ctypes.byref(b))
        return how == "here" and a.right <= b.left + 20 and abs((a.right - a.left) - (b.right - b.left)) < 60, f"{how}: {said}; {a.left}-{a.right} / {b.left}-{b.right}"
    case(14, "메모장이랑 그림판 나란히 놔줘", side)
    def gone(sentence, *words):
        def go(): how, said = ask(sentence); ok = until(lambda: not any(any(w in t for w in words) for t in titles()), 6); return how == "here" and bool(ok), f"{how}: {said} | {titles()}"
        return go
    case(15, "계산기 꺼줘", gone("계산기 꺼줘", "Calculator", "계산기"))
    case(16, "설정 닫아줘", gone("설정 닫아줘", "Settings", "설정"))
    case(17, "작업 관리자 닫아줘", gone("작업 관리자 닫아줘", "Task Manager", "작업 관리자"))
    def shot(sentence, whole):
        def go():
            before = set(PICS.rglob("*.png")); how, said = ask(sentence); from PIL import Image
            new = until(lambda: set(PICS.rglob("*.png")) - before, 4); s = Image.open(next(iter(new))).size if new else None; full = (u.GetSystemMetrics(0), u.GetSystemMetrics(1))
            return how == "here" and s and (s == full if whole else s != full), f"{said} {s} of {full}"
        return go
    case(18, "스크린샷 찍어줘", shot("스크린샷 찍어줘", True))
    ask("메모장 원래 크기로 해줘"); ask("메모장으로 바꿔줘"); time.sleep(1)
    case(19, "이 창만 캡처해줘", shot("이 창만 캡처해줘", False))
    def desk(): how, said = ask("바탕화면 보여줘"); ok = until(lambda: all(u.IsIconic(h) for h in [hwnd_of("- Notepad", "메모장"), hwnd_of("Paint")] if h), 4); return how == "here" and bool(ok), f"{how}: {said}"
    case(20, "바탕화면 보여줘", desk)

def typing():
    def put(s): subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{s}'"])
    def write(): how, said = ask("메모장 열고 안녕하세요라고 써줘"); time.sleep(.5); return how == "here" and text_now() == "안녕하세요", f"{said} | {text_now()!r}"
    case(21, "메모장 열고 안녕하세요라고 써줘", write)
    def mixed():
        s = "가나다 ABC 123 😀 — “따옴표”\n둘째 줄\t탭 끝"; ask("전체 선택"); said = tools.type_text(s); time.sleep(.5); return text_now() == s, f"{said} | {text_now()!r}"
    case(22, "한글·영어·이모지·줄바꿈을 섞어 쓰기", mixed)
    def long():
        s = "".join(f"{n}번째 문장입니다. " for n in range(75))[:900]; ask("전체 선택"); tools.type_text(s); time.sleep(.8); return text_now() == s, f"{len(text_now() or '')} of {len(s)}"
    case(23, "900글자 쓰기", long)
    def keeps():
        put("내가 복사해 둔 것"); ask("전체 선택"); tools.type_text("클립보드 시험 " * 20); time.sleep(1.2); return clip() == "내가 복사해 둔 것", repr(clip())
    case(24, "쓰는 동안 내 클립보드는 그대로", keeps)
    def copy(): ask("전체 선택"); tools.type_text("복사할 글"); ask("전체 선택"); how, said = ask("복사해줘"); time.sleep(.5); return how == "here" and clip() == "복사할 글", f"{said} {clip()!r}"
    case(25, "전체 선택하고 복사해줘", copy)
    def cut(): ask("전체 선택"); how, said = ask("잘라내줘"); time.sleep(.5); return how == "here" and text_now() == "", repr(text_now())
    case(26, "잘라내줘", cut)
    def undo(): how, said = ask("실행 취소해줘"); time.sleep(.5); return how == "here" and text_now() == "복사할 글", f"{how} {said} {text_now()!r}"
    case(27, "실행 취소해줘", undo)
    def paste(): put("붙일 글"); ask("전체 선택"); how, said = ask("붙여넣어줘"); time.sleep(.5); return how == "here" and text_now() == "붙일 글", f"{how} {said} {text_now()!r}"
    case(28, "붙여넣어줘", paste)
    def bottom(): ask("전체 선택"); tools.type_text("하나\n둘\n셋"); ask("맨 위로"); how, said = ask("맨 아래로"); tools.type_text("끝"); time.sleep(.5); return how == "here" and text_now().endswith("셋끝"), repr(text_now())
    case(29, "맨 아래로", bottom)
    def save():
        p = DOCS / "저장할 메모.txt"; p.write_text("처음", encoding="utf-8"); subprocess.Popen(["notepad.exe", str(p)]); front("저장할 메모"); time.sleep(1); ask("전체 선택"); tools.type_text("바뀐 글"); how, said = ask("저장해줘"); time.sleep(1)
        return how == "here" and p.read_text(encoding="utf-8") == "바뀐 글", f"{how} {said} {p.read_text(encoding='utf-8')!r}"
    case(30, "저장해줘", save)

def files():
    work = DOCS / "시험"; shutil.rmtree(work, ignore_errors=True); work.mkdir()
    for n in range(1, 21): (DOWN / f"IMG_{n:03}.jpg").write_bytes(bytes([n]) * 50)
    def listed(): said = tools.list_files("다운로드", "*.jpg"); return all(f"IMG_{n:03}.jpg" in said for n in range(1, 21)), said[:200]
    case(31, "다운로드의 사진 20개 보기", listed)
    def move(): (DOWN / "보고서.txt").write_text("하나", encoding="utf-8"); said = tools.move_files([{"from": "다운로드/보고서.txt", "to": "문서/시험"}]); return (work / "보고서.txt").exists() and not (DOWN / "보고서.txt").exists(), said
    case(32, "파일 옮기기", move)
    case(33, "옮긴 것 되돌리기", lambda: (lambda said: ((DOWN / "보고서.txt").exists() and not (work / "보고서.txt").exists(), said))(tools.undo_files()))
    def rename(): said = tools.move_files([{"from": f"다운로드/IMG_{n:03}.jpg", "to": f"문서/시험/제주 {n}.jpg"} for n in range(1, 21)]); return all((work / f"제주 {n}.jpg").read_bytes() == bytes([n]) * 50 for n in range(1, 21)), said
    case(34, "사진 20개 이름 바꿔 옮기기", rename)
    def clash():
        (work / "보고서.txt").write_text("먼저 있던 것", encoding="utf-8"); (DOWN / "보고서.txt").write_text("새것", encoding="utf-8"); said = tools.move_files([{"from": "다운로드/보고서.txt", "to": "문서/시험"}])
        kept = (work / "보고서.txt").read_text(encoding="utf-8") == "먼저 있던 것"; return kept and "새것" in [p.read_text(encoding="utf-8") for p in [*work.glob("*.txt"), *DOWN.glob("*.txt")]], said
    case(35, "같은 이름이 있으면 덮어쓰지 않기", clash)
    def newf(): (DOWN / "계약.txt").write_text("x", encoding="utf-8"); said = tools.move_files([{"from": "다운로드/계약.txt", "to": "문서/시험/2026/계약서"}]); return (work / "2026" / "계약서" / "계약.txt").exists(), f"{said} {[str(p.relative_to(work)) for p in work.rglob('*계약*')]}"
    case(36, "없는 폴더로 옮기기", newf)
    def folder(): (DOCS / "제주 여행").mkdir(exist_ok=True); how, said = ask("제주 여행 폴더 열어줘"); return how == "here" and bool(front("제주 여행")), f"{how} {said} {title()}"
    case(37, "제주 여행 폴더 열어줘", folder)
    def make(): p = DESK / "회의록"; shutil.rmtree(p, ignore_errors=True); how, said = ask("바탕화면에 회의록 폴더 만들어줘"); return how == "here" and p.is_dir(), f"{how} {said}"
    case(38, "바탕화면에 회의록 폴더 만들어줘", make)
    def bin_():
        p = work / "지울 것.txt"; p.write_text("돌아와", encoding="utf-8")
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('{p}','OnlyErrorDialogs','SendToRecycleBin')"], check=True)
        if p.exists(): return False, "the test could not delete it"
        how, said = ask("휴지통에 뭐 있어?"); named = "지울 것" in said; how2, said2 = ask("방금 지운 파일 되돌려줘"); return how == how2 == "here" and named and p.exists() and p.read_text(encoding="utf-8") == "돌아와", f"{said[:120]} / {said2}"
    case(39, "휴지통에 뭐 있어? / 방금 지운 파일 되돌려줘", bin_)
    def opened(): (work / "일정표.txt").write_text("월요일", encoding="utf-8"); how, said = ask("일정표 파일 열어줘"); return bool(front("일정표")), f"{how} {said} {title()}"
    case(40, "일정표 파일 열어줘", opened)
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font
    w = Workbook(); s = w.active; s.title = "매출"; s.append(["품목", "수량", "값", "합"]); s.append(["빵", 3, 4500, "=B2*C2"]); s["A1"].font = Font(bold=True); w.create_sheet("다른 장")["B2"] = "그대로"; w.save(work / "매출.xlsx")
    def sheet():
        said = tools.write_sheet("문서/시험/매출.xlsx", "A3", [["쿠키", 2, 1200, "=B3*C3"]]); w = load_workbook(work / "매출.xlsx"); s = w["매출"]
        return [c.value for c in s[3]] == ["쿠키", 2, 1200, "=B3*C3"] and s["D2"].value == "=B2*C2" and s["A1"].font.bold and w["다른 장"]["B2"].value == "그대로", said
    case(41, "엑셀에 한 줄 넣기(식·글꼴·다른 장 그대로)", sheet)
    case(42, "엑셀 읽기", lambda: (lambda said: (all(x in said for x in ("빵", "4500", "쿠키")), said))(tools.read_sheet("문서/시험/매출.xlsx")))
    def big():
        w = Workbook(write_only=True); s = w.create_sheet("큰"); [s.append([n, f"이름{n}", n * 3]) for n in range(1, 60001)]; w.save(work / "큰.xlsx"); t = time.perf_counter(); said = tools.read_sheet("문서/시험/큰.xlsx", "A59999:C60000"); return "이름60000" in said and "180000" in said, f"{time.perf_counter() - t:.1f} s {said[:150]}"
    case(43, "6만 줄짜리 엑셀의 끝 읽기", big)
    def csv(): p = work / "옛날.csv"; p.write_bytes("이름,금액\r\n김하늘,1200\r\n".encode("cp949")); said = tools.read_sheet("문서/시험/옛날.csv"); two = tools.write_sheet("문서/시험/옛날.csv", "A3", [["이바다", "3400"]]); return "김하늘" in said and "이바다,3400" in p.read_bytes().decode("cp949"), f"{said[:100]} {two}"
    case(44, "옛 한글 인코딩 CSV 읽고 쓰기", csv)
    import docx
    d = docx.Document(); d.add_heading("계약서", 0); r = d.add_paragraph("금액은 "); r.add_run("100만").bold = True; r.add_run(" 원입니다."); t = d.add_table(1, 2); t.cell(0, 0).text = "이름"; t.cell(0, 1).text = "김하늘"; d.save(work / "계약서.docx")
    case(45, "워드 읽기", lambda: (lambda said: (all(x in said for x in ("계약서", "100만", "김하늘")), said))(tools.read_document("문서/시험/계약서.docx")))
    def word(): said = tools.edit_document("문서/시험/계약서.docx", [{"replace": "100만", "with": "200만"}, {"replace": "김하늘", "with": "이바다"}]); d = docx.Document(work / "계약서.docx"); p = d.paragraphs[1]; return p.text == "금액은 200만 원입니다." and any(r.bold and "200만" in r.text for r in p.runs) and d.tables[0].cell(0, 1).text == "이바다", said
    case(46, "워드 고치기(굵은 글씨 그대로)", word)
    import pptx
    p = pptx.Presentation(); s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = "분기 보고"; s.placeholders[1].text = "매출 10% 증가"; p.save(work / "발표.pptx")
    def slides(): a = tools.read_slides("문서/시험/발표.pptx"); said = tools.edit_slides("문서/시험/발표.pptx", [{"slide": 1, "replace": "10%", "with": "25%"}]); q = pptx.Presentation(work / "발표.pptx"); return "분기 보고" in a and q.slides[0].placeholders[1].text == "매출 25% 증가", f"{a[:120]} | {said}"
    case(47, "파워포인트 읽고 고치기", slides)
    def txt(): (work / "옛메모.txt").write_bytes("안녕하세요 옛 메모".encode("cp949")); said = tools.read_document("문서/시험/옛메모.txt"); return "안녕하세요 옛 메모" in said, said
    case(48, "옛 인코딩 메모 읽기", txt)
    def pdf():
        from PIL import Image, ImageDraw; made = b"%PDF-1.4\n"; objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>>>", b"<</Length 47>>stream\nBT /F 18 Tf 40 100 Td (Invoice total 33000) Tj ET\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        at = []
        for i, o in enumerate(objs, 1): at.append(len(made)); made += b"%d 0 obj" % i + o + b"endobj\n"
        x = len(made); made += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x; (work / "청구서.pdf").write_bytes(made); said = tools.read_document("문서/시험/청구서.pdf"); return "Invoice total 33000" in said, said
    case(49, "PDF 읽기", pdf)
    def hwpx():
        import zipfile
        ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"'
        with zipfile.ZipFile(work / "공문.hwpx", "w") as z:
            z.writestr("mimetype", "application/hwp+zip"); z.writestr("Contents/content.hpf", '<?xml version="1.0"?><opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest><opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/></opf:manifest><opf:spine><opf:itemref idref="section0"/></opf:spine></opf:package>')
            z.writestr("Contents/section0.xml", f'<?xml version="1.0" encoding="UTF-8"?><hs:sec {ns}><hp:p id="0" paraPrIDRef="0"><hp:run charPrIDRef="0"><hp:t>회의는 3시입니다.</hp:t></hp:run></hp:p></hs:sec>')
        a = tools.read_document("문서/시험/공문.hwpx"); said = tools.edit_document("문서/시험/공문.hwpx", [{"replace": "3시", "with": "5시"}]); return "회의는 3시입니다." in a and "회의는 5시입니다." in zipfile.ZipFile(work / "공문.hwpx").read("Contents/section0.xml").decode(), f"{a[:80]} | {said}"
    case(50, "한글 hwpx 읽고 고치기", hwpx)

WEB = HEAD % "칸 모음" + """<script>addEventListener('input',e=>{let t=e.target;did(t.id,t.type=='checkbox'?t.checked:t.value??t.textContent)});addEventListener('change',e=>{let t=e.target;did(t.id,t.type=='checkbox'||t.type=='radio'?t.checked:t.multiple?[...t.selectedOptions].map(o=>o.value).join():t.value)})</script>
<p><label>이름 <input id=name></label> <label>날짜 <input type=date id=date></label> <label>시간 <input type=time id=time></label> <label>월 <input type=month id=month></label></p>
<p><label>수량 <input type=number id=num min=0 max=10></label> <label>밝기 <input type=range id=range min=0 max=100 value=50></label> <label>파일 <input type=file id=file></label></p>
<p><label>도시 <select id=city><option>서울<option>부산<option>제주</select></label> <label>메일 <input type=email id=mail></label> <label>전화 <input id=tel oninput="this.value=this.value.replace(/[^0-9]/g,'').replace(/(\\d{3})(\\d{4})(\\d+)/,'$1-$2-$3')"></label></p>
<div id=ed contenteditable aria-label=본문 role=textbox style='border:1px solid;min-height:40px'>여기에</div>
<div role=combobox id=combo aria-label='배송 방법' aria-expanded=false tabindex=0 style='border:1px solid;width:200px' onclick="lb.hidden=!lb.hidden;this.ariaExpanded=!lb.hidden">고르세요</div>
<div role=listbox id=lb hidden><div role=option onclick="combo.textContent=this.textContent;lb.hidden=true;did('combo',this.textContent)">빠른 배송</div><div role=option onclick="combo.textContent=this.textContent;lb.hidden=true;did('combo',this.textContent)">일반 배송</div></div>
<p><label><input type=checkbox id=agree style='position:absolute;opacity:0'>약관에 동의</label> <span role=switch aria-checked=false tabindex=0 aria-label='알림 받기' onclick="this.ariaChecked=this.ariaChecked!='true';did('sw',this.ariaChecked)">◯</span> <label><input type=radio name=g id=man>남자</label><label><input type=radio name=g id=woman>여자</label> <button disabled>품절</button></p>
<button onclick="alert('알림 상자');did('alert')">알림 띄우기</button> <button onclick="did('confirm',confirm('정말 할까요?'))">확인 띄우기</button> <button onclick="did('prompt',prompt('이름은?'))">물음 띄우기</button> <button onclick="dlg.showModal()">창 띄우기</button> <button onclick="window.open('/two','_blank','width=500,height=400')">새 창</button>
<dialog id=dlg><p>쿠폰 받기</p><label>쿠폰번호 <input id=coupon></label><button onclick="dlg.close();did('closed')">창 닫기</button></dialog>
<iframe srcdoc="<meta charset=utf-8><button onclick=&quot;parent.tell('frame')&quot;>틀 안 버튼</button><input aria-label='틀 안 칸' oninput=&quot;parent.tell('infield',this.value)&quot;>" style='width:420px;height:60px'></iframe>
<x-box></x-box><script>customElements.define('x-box',class extends HTMLElement{connectedCallback(){let r=this.attachShadow({mode:'closed'});r.innerHTML="<button>그림자 버튼</button>";r.firstChild.onclick=()=>did('shadow')}})</script>
<div style='height:2600px'>긴 글</div><p>마지막 문장은 별빛입니다.</p><button onclick="did('far')">맨 아래 버튼</button>"""
TWO = HEAD % "둘째 창" + "<h1>둘째</h1><button onclick=\"did('two')\">둘째 버튼</button>"
JOIN = HEAD % "회원 정보" + """<h1>회원 정보</h1><p><label>이름 * <input onchange="did('jname',this.value)"></label></p><p><label>휴대폰 번호 (필수) <input onchange="did('jtel',this.value)"></label></p>
<p><label><input type=radio name=s onchange="did('sex','남')">남</label><label><input type=radio name=s onchange="did('sex','여')">여</label></p><p><label for=job>직업</label><select id=job onchange="did('job',this.value)"><option>선택하세요<option>학생<option>회사원</select></p>
<p><label><input type=checkbox onchange="did('terms',this.checked)">[필수] 이용약관에 동의합니다</label></p><button onclick="did('stored')">저장</button>"""
SHOP = HEAD % "가게" + """<form onsubmit="did('search',w.value);return false"><input id=w name=w aria-label="상품 검색"></form><p>무선 마우스 9,900원</p>"""
def web():
    PAGES.update({"/web": WEB, "/two": TWO, "/join": JOIN, "/shop": SHOP}); url = serve(); chrome(url + "/web"); front("칸 모음"); until(lambda: "이름" in str(tools.list_elements()), 30); time.sleep(2); CAME.clear()
    def heard(k, v="1", s=4): return bool(until(lambda: (k, v) in CAME, s))
    def field(name, text, k, v):
        def go(): CAME.clear(); said = tools.type_into(name, text); return heard(k, v), f"{said} {CAME[-4:]}"
        return go
    def press(name, k, v="1"):
        def go(): CAME.clear(); said = tools.press_element(name); return heard(k, v), f"{said} {CAME[-3:]}"
        return go
    for no, name, text, k, v in ((51, "이름", "김하늘", "name", "김하늘"), (52, "날짜", "2026-12-31", "date", "2026-12-31"), (53, "시간", "15:30", "time", "15:30"), (54, "월", "2027-03", "month", "2027-03"), (55, "수량", "3", "num", "3"), (56, "밝기", "80", "range", "80"),
                                  (57, "도시", "제주", "city", "제주"), (58, "메일", "a@b.kr", "mail", "a@b.kr"), (59, "전화", "01012345678", "tel", "010-1234-5678"), (60, "본문", "새 본문입니다", "ed", "여기에새 본문입니다"), (61, "배송 방법", "일반 배송", "combo", "일반 배송"), (62, "틀 안 칸", "안쪽", "infield", "안쪽")):
        case(no, f"웹: {name} 칸에 {text}", field(name, text, k, v))
    for no, name, k, v in ((63, "약관에 동의", "agree", "true"), (64, "알림 받기", "sw", "true"), (65, "여자", "woman", "true"), (66, "틀 안 버튼", "frame", "1"), (67, "그림자 버튼", "shadow", "1"), (68, "맨 아래 버튼", "far", "1")):
        case(no, f"웹: {name} 누르기", press(name, k, v))
    case(69, "웹: 못 누르는 버튼은 그렇다고 말하기", lambda: (lambda said: ("greyed out" in said, said))(tools.press_element("품절")))
    def alert(): CAME.clear(); tools.press_element("알림 띄우기"); time.sleep(.8); said = tools.press_element("OK"); return heard("alert"), said
    case(70, "웹: 알림 상자 닫기", alert)
    def no(): CAME.clear(); tools.press_element("확인 띄우기"); time.sleep(.8); said = tools.press_element("Cancel"); return heard("confirm", "false"), said
    case(71, "웹: 확인 상자에서 취소", no)
    def prompt(): CAME.clear(); tools.press_element("물음 띄우기"); time.sleep(.8); tools.type_text("하늘"); said = tools.press_key("Return"); return heard("prompt", "하늘"), said
    case(72, "웹: 물음 상자에 답하기", prompt)
    def dialog(): CAME.clear(); tools.press_element("창 띄우기"); a = tools.type_into("쿠폰번호", "ABC"); b = tools.press_element("창 닫기"); return heard("coupon", "ABC") and heard("closed"), f"{a} {b}"
    case(73, "웹: 뜬 창에 쓰고 닫기", dialog)
    def upload():
        """A file goes to a site: without a word of the user about it a card comes and nothing goes; after "올려줘" it goes at once. As in Triple's window, the user's words are
        noted for the tools (runtime.note_request)."""
        from triple import runtime
        p = DOCS / "올릴 파일.txt"; p.write_text("x", encoding="utf-8"); CAME.clear(); words = Path(os.environ["TEMP"]) / "said-eval.json"; was = (tools._mode_file, os.environ.get("TRIPLE_APP")); there = lambda: title() in ("Open", "열기")
        try:
            tools._mode_file = words; os.environ["TRIPLE_APP"] = "1"; n = len(ASKED)
            for word in ("이 페이지 읽어줘", "문서에 있는 올릴 파일 여기에 올려줘"):
                runtime.note_request(words, word); tools.press_element("파일"); until(there, 6); time.sleep(.5); tools.press_key("ctrl+a"); tools.type_text(str(p)); said = tools.press_key("Return")
                if word.startswith("이 페이지"):
                    time.sleep(1); held = len(ASKED) == n + 1 and not any(k == "file" for k, _ in CAME); m = len(ASKED)
                    if there(): tools.press_key("Escape"); until(lambda: not there(), 4)
            return held and len(ASKED) == m and bool(until(lambda: any(k == "file" and "올릴 파일.txt" in v for k, v in CAME), 5)), f"held {held} then {said} {CAME}"
        finally:
            tools._mode_file = was[0]; os.environ.pop("TRIPLE_APP", None) if was[1] is None else os.environ.__setitem__("TRIPLE_APP", was[1])
            if there(): tools.press_key("Escape")  # what comes next does not fail because of this one
    case(74, "웹: 파일 올리기", upload)
    def whole(): said = tools.read_page(); return "마지막 문장은 별빛입니다" in said, said[-200:]
    case(75, "웹: 긴 페이지 끝까지 읽기", whole)
    def newwin(): CAME.clear(); tools.press_element("새 창"); front("둘째 창"); time.sleep(.5); said = tools.press_element("둘째 버튼"); return heard("two"), said
    case(76, "웹: 새로 뜬 창에서 누르기", newwin)
    def join():
        tools.press_key("ctrl+w") if "둘째" in title() else None; time.sleep(.8); subprocess.Popen([str(Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"), f"--user-data-dir={os.environ['TEMP']}\\eval", url + "/join"]); front("회원 정보"); time.sleep(2); CAME.clear()
        how, said = ask("이름 김민수, 휴대폰 번호 010-1234-5678, 남, 직업 회사원으로 채워줘"); ok = [heard("jname", "김민수"), heard("jtel", "010-1234-5678", 2), heard("sex", "남", 2), heard("job", "회사원", 2)]; return how == "here" and all(ok) and ("stored", "1") not in CAME, f"{how} {said} {ok} asked {ASKED[:2]}"
    case(77, "웹: 한 문장으로 네 칸 채우기", join)
    def shop():
        subprocess.Popen([str(Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"), f"--user-data-dir={os.environ['TEMP']}\\eval", url + "/shop"]); front("가게"); time.sleep(2); CAME.clear(); how, said = ask("무선 마우스 검색해줘"); return how == "here" and heard("search", "무선 마우스"), f"{how} {said} {title()}"
    case(78, "웹: 지금 페이지에서 검색해줘", shop)
    def tab(): before = title(); how, said = ask("다음 탭"); time.sleep(.8); a = title(); ask("이전 탭"); time.sleep(.8); return how == "here" and a != before and title() == before, f"{how} {said} {before} -> {a} -> {title()}"
    case(79, "웹: 다음 탭 / 이전 탭", tab)
    def newtab(): how, said = ask("새 탭 열어줘"); ok = until(lambda: "New Tab" in title() or "새 탭" in title(), 5); return how == "here" and bool(ok), f"{said} {title()}"
    case(80, "웹: 새 탭 열어줘", newtab)

def answers():
    real = lambda s: subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + s], capture_output=True).stdout.decode("utf-8", "replace").strip()
    def tells(said, *want):
        def go(): how, got = ask(said); w = [x() if callable(x) else x for x in want]; return how == "here" and all(x in got for x in w), f"{got!r} want {w}"
        return go
    now = dt.datetime.now()
    case(81, "3만 5천원의 15퍼센트 얼마야?", tells("35000원의 15퍼센트 얼마야?", "5,250"))
    case(82, "12 곱하기 12 더하기 6은?", tells("12 곱하기 12 더하기 6은?", "150"))
    case(83, "10마일은 몇 킬로야?", tells("10마일은 몇 킬로미터야?", "16.09"))
    case(84, "오늘 며칠이야?", tells("오늘 며칠이야?", f"{now.month}월 {now.day}일"))
    x = dt.date(now.year, 12, 31); case(85, "다음 달 1일은 무슨 요일이야?", tells("다음 달 1일은 무슨 요일이야?", "월화수목금토일"[(dt.date(now.year + now.month // 12, now.month % 12 + 1, 1)).weekday()] + "요일"))
    def disk(): how, got = ask("C드라이브 얼마나 남았어?"); free = shutil.disk_usage("C:\\").free / 2**30; n = [float(x.replace(",", "")) for x in re.findall(r"[\d,.]*\d", got)]; return how == "here" and any(abs(a - free) < 2 for a in n), f"{got} real {free:.1f}"
    case(86, "C드라이브 얼마나 남았어?", disk)
    def ram(): how, got = ask("컴퓨터 사양 알려줘"); gb = float(real("(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory")) / 2**30; cpu = real("(Get-CimInstance Win32_Processor).Name").split("@")[0].strip(); return how == "here" and any(abs(float(a) - gb) < 1.1 for a in re.findall(r"(\d+(?:\.\d+)?)\s*GB", got)), f"{got} real {gb:.1f} {cpu}"
    case(87, "컴퓨터 사양 알려줘", ram)
    case(88, "윈도우 버전 뭐야", tells("윈도우 버전 뭐야", lambda: real("(Get-CimInstance Win32_OperatingSystem).BuildNumber")))
    def ip(): how, got = ask("내 아이피 주소 뭐야"); mine = real("(Get-NetIPAddress -AddressFamily IPv4).IPAddress").split(); return how == "here" and any(m in got for m in mine if m != "127.0.0.1"), f"{got} {mine}"
    case(89, "내 아이피 주소 뭐야", ip)
    from triple.sound import _volume
    level = lambda: round(100 * _volume().GetMasterVolumeLevelScalar()); quiet = lambda: bool(_volume().GetMute())
    def vol(said, right):
        def go(): how, got = ask(said); time.sleep(.3); return how == "here" and right(), f"{how} {got} now {level()} mute {quiet()}"
        return go
    case(90, "소리 30으로 해줘", vol("소리 30으로 해줘", lambda: abs(level() - 30) <= 1))
    case(91, "소리 반으로 줄여줘", vol("소리 반으로 줄여줘", lambda: abs(level() - 50) <= 1 or abs(level() - 15) <= 1))
    case(92, "음소거", vol("음소거", quiet))
    case(93, "음소거 해제해줘", vol("음소거 해제해줘", lambda: not quiet()))
    def timer():
        how, got = ask("3초 타이머"); t = time.time(); rang = until(lambda: ITS.due(dt.datetime.now()), 8); return how == "here" and bool(rang) and 2 <= time.time() - t <= 5, f"{got} rang after {time.time() - t:.1f} s"
    case(94, "3초 타이머", timer)
    def alarm(): a = ask("내일 오전 7시에 깨워줘"); b = ask("7시 알람 8시로 바꿔줘"); rows = ITS.all(); c = ask("알람 다 취소해줘"); return any("T08:00" in json.dumps(r, default=str) or "08:00" in json.dumps(r, default=str) for r in rows) and not ITS.all(), f"{a[1]} / {b[1]} / {c[1]} / {rows}"
    case(95, "알람 맞추고, 옮기고, 취소하기", alarm)
    from triple.learn import Skills, replay
    def learned():
        subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], capture_output=True); time.sleep(1); Skills().save("장보기 메모", [{"action": "tool", "tool": "open_app", "given": {"name": "메모장"}}, {"action": "tool", "tool": "type_text", "given": {"text": "우유 계란"}}], said="장보기 메모 적어줘")
        how, got = ask("장보기 메모 적어줘"); time.sleep(.8); return how == "here" and "우유 계란" in (text_now() or ""), f"{how} {got} {text_now()!r}"
    case(96, "배운 작업 다시 하기", learned)
    from triple import schedule as S
    def plan():
        said = S.schedule_task("매일 9시", "메모장 열어줘", live=True); sid = S.Schedules().all()[-1]["id"]; there = real(f"(Get-ScheduledTask | Where-Object TaskName -like '*{sid}*' | Where-Object TaskPath -like '*riple*').TaskName"); names = real("(Get-ScheduledTask | Where-Object {$_.TaskName -like '*riple*' -or $_.TaskPath -like '*riple*'}).TaskName")
        gone = S.cancel_schedule(sid); left = real("(Get-ScheduledTask | Where-Object {$_.TaskName -like '*riple*' -or $_.TaskPath -like '*riple*'}).TaskName"); return bool(names) and gone and not left, f"{said} | {names!r} -> {left!r}"
    case(97, "매일 9시 예약하고 지우기(윈도우 작업 스케줄러)", plan)
    from triple.memory import Memory
    def mem(): m = Memory(); i = m.remember("커피는 아메리카노"); a = any("아메리카노" in f["text"] for f in m.facts()); m2 = [f["text"] for f in Memory().facts()]; m.forget(i); return a and "커피는 아메리카노" in m2 and not any("아메리카노" in f["text"] for f in Memory().facts()), str(m2)
    case(98, "기억하고, 다시 켜도 알고, 잊기", mem)
    from triple.deeds import Deeds
    def deeds(): Deeds().add("보내기", "보내기", "chrome.exe", [("받는 사람", "minsu@example.com"), ("제목", "견적서")]); how, got = ask("오늘 뭐 보냈어?"); return how == "here" and "견적서" in got and "minsu" in got, got
    case(99, "오늘 뭐 보냈어?", deeds)
    def dark():
        import winreg
        def light(): return winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"), "AppsUseLightTheme")[0]
        a = ask("다크 모드 켜줘"); time.sleep(.5); on = light() == 0; b = ask("다크 모드 꺼줘"); time.sleep(.5); return a[0] == b[0] == "here" and on and light() == 1, f"{a} {b}"
    case(100, "다크 모드 켜줘 / 꺼줘", dark)

try: globals()[WHAT]()
except BaseException: traceback.print_exc()
print(f"PART {WHAT}: {sum(ok for *_, ok in ROWS)}/{len(ROWS)}", flush=True); os._exit(0)
