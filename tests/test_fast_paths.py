"""1.4: safety by what is pressed, numbered elements, reflexes, programs, files and sheets without clicking."""
import time

import pytest

from triple import files, sheets
from triple.apps import Apps, open_and_wait
from triple.appmap import AppMap
from triple.bridge import Bridge
from triple.config import Config
from triple.direct import DirectTools, Runtime
from triple.guard import Guard
from triple.ocr import Line, matching
from triple.reflex import Handoff, Reflex, _said_text
from triple.runtime import write_mode
from triple.safety import final_press
from triple.uia import Element

from test_core import FakeScreen, RecordingOverlay


def E(name, kind="Button", rect=(0, 0, 100, 30), **kw):
    return Element(name, kind, rect, **kw)


class UIA:
    def __init__(self, *elements):
        self.elements, self.invoked, self.title, self.focused = list(elements), [], "앱", None

    def elements_in_foreground(self, *_, **__):
        return self.elements

    def describe_at(self, x, y):
        return next((e for e in self.elements if e.rect[0] <= x < e.rect[2] and e.rect[1] <= y < e.rect[3]), None)

    element_at = describe_at

    def describe_focused(self):
        return self.focused

    def text_before_caret(self, n):
        return self.before[-n:]

    before = ""

    def foreground_title(self):
        return self.title

    def foreground_app(self):
        return ("C:\\Program Files\\App\\app.exe", (0, 0, 1920, 1080))

    def invoke(self, e):
        self.invoked.append(e.name)
        return True

    def set_value(self, e, text):
        self.invoked.append((e.name, text))
        return True


class Exec:
    def __init__(self):
        self.calls = []

    def run(self, name, params):
        self.calls.append((name, params))
        return "OK"


@pytest.fixture
def desk(tmp_path):
    def make(*elements, live=True, approve=True, **cfg):
        uia, ex, ov = UIA(*elements), Exec(), RecordingOverlay(approve)
        t = DirectTools(Config(live=live, confirm_seconds=0, action_settle_max_ms=0, action_settle_ms=0, **cfg),
                        lambda c: Runtime(FakeScreen(), ex, ov, Guard()), uia=uia)
        t._appmap = AppMap(tmp_path / "map.json")
        t._apps = Apps(tmp_path / "apps.json", scan=dict)
        t._apps._use({"메모장": "Notepad!App", "Google Chrome": "Chrome"})
        return t, uia, ex, ov
    return make


# what a press does ------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,what", [
    ("결제하기", "결제"), ("Place your order", "결제"), ("구매 확정", "결제"), ("삭제", "삭제"), ("Delete", "삭제"),
    ("휴지통 비우기", "삭제"), ("보내기", "보내기"), ("Send", "보내기"), ("게시", "게시"), ("Post", "게시"),
    ("게시글 삭제", "삭제"), ("결제 수단 삭제", "삭제"), ("삭제된 항목 비우기", "삭제"), ("Delete posts", "삭제"),
])
def test_final_buttons(name, what):
    assert final_press(name) == what


@pytest.mark.parametrize("name", ["저장", "보낸편지함", "결제 내역", "게시판", "Format", "Format Painter", "Sent", "최근 삭제된 항목",
                                  "다음", "File", "Settings", "Transferred files", "Backspace"])
def test_harmless_names(name):
    assert final_press(name) is None


def test_a_final_press_asks_even_when_claude_forgot(desk):
    t, uia, ex, ov = desk(E("결제하기"), approve=False)
    assert t.press_element("결제하기").startswith("The user declined")
    assert t.click(50, 15).startswith("The user declined")
    assert uia.invoked == [] and ex.calls == []
    assert len(ov.confirms) == 2 and "결제" in ov.confirms[0][0] and ov.confirms[0][1] is False


def test_enter_on_a_focused_send_button_asks(desk):
    t, uia, ex, _ = desk(approve=False)
    uia.focused = E("보내기")
    assert t.press_key("Return").startswith("The user declined") and ex.calls == []
    uia.focused = E("보내기", "Edit")
    assert t.press_key("Return") == "OK"


def test_an_approval_covers_one_press_of_its_kind(desk):
    t, uia, _, ov = desk(E("보내기"), E("삭제", rect=(200, 0, 300, 30)))
    assert t.confirm("김 대리에게 메일 보내기") == "approved"
    assert t.press_element("보내기").startswith("pressed") and len(ov.confirms) == 1
    ov.approve = False
    assert t.press_element("보내기").startswith("The user declined")  # the approval is used up
    ov.approve = True
    t.confirm("메일 보내기")
    ov.approve = False
    assert t.press_element("삭제").startswith("The user declined")  # another kind of press


def test_silence_is_never_an_approval(desk):
    t, _, _, ov = desk(confirm_timeout_action="proceed")
    t.confirm("파일 삭제")
    t.confirm("김부장에게 메일을 보낼까요?")
    t.confirm("파일을 지워도 될까요?")
    t.confirm("휴지통을 비울까요?")
    t.confirm("창 크기 바꾸기")
    assert [p for _, p in ov.confirms] == [False] * 4 + [True]


def test_a_line_break_on_a_send_button_asks(desk):
    t, uia, ex, _ = desk(approve=False)
    uia.focused = E("보내기")
    assert t.type_text("내용\n").startswith("The user declined") and ex.calls == []
    assert t.type_text("내용\t\n").startswith("The user declined")
    assert t.type_text("내용\t\r\n").startswith("The user declined") and t.type_text("내용\r").startswith("The user")
    assert ex.calls == [("type", {"text": "내용"}), ("type", {"text": "\t"})] * 2


def test_private_mode_tells_nothing_about_other_apps(desk):
    t, _, _, _ = desk(E("비밀 메일", "ListItem"), private_app="notepad.exe")
    assert "비밀 메일" not in t.list_elements() + t.find_element("비밀")


def test_timeouts_never_approve_a_final_press(desk):
    t, _, _, ov = desk(E("삭제"), confirm_timeout_action="proceed")
    t.press_element("삭제")
    assert ov.confirms[0][1] is False


def test_the_check_can_be_turned_off_and_dry_runs_do_not_ask(desk):
    t, _, _, ov = desk(E("삭제"), confirm_final_presses=False)
    assert t.press_element("삭제").startswith("pressed") and ov.confirms == []
    t, _, _, ov = desk(E("삭제"), live=False)
    assert t.press_element("삭제").startswith("Dry run") and ov.confirms == []


# numbers and steps ------------------------------------------------------------------------------------
def test_list_elements_numbers_what_can_be_pressed(desk):
    t, uia, ex, _ = desk(E("파일", "MenuItem"), E("제목", "Text"), E("숨은", hidden=True), E("비밀번호", "Edit", is_password=True),
                         E("저장", rect=(200, 0, 300, 30)), E("닫기", rect=(400, 0, 500, 30)))
    said = t.list_elements()
    assert "1 파일 (MenuItem)" in said and "2 비밀번호 (password field)" in said and "3 저장" in said
    assert "제목" not in said and "숨은" not in said
    assert t.press_number(3) == "pressed 저장 (Button)" and uia.invoked == ["저장"]
    assert t.press_number(2) == "OK" and ex.calls[-1][0] == "left_click"
    assert t.press_number(99).startswith("No such number")


def test_a_number_is_checked_again_before_the_press(desk):
    t, uia, _, _ = desk(E("저장"))
    t.list_elements()
    uia.title = "다른 창"
    assert t.press_number(1).startswith("Error: another window")
    uia.title = "앱"
    uia.elements = []
    assert t.press_number(1).startswith("Error: it is not there")
    assert uia.invoked == []


def test_a_step_waits_for_its_button_to_appear(desk):
    t, uia, _, _ = desk(E("파일", "MenuItem"))
    real = uia.invoke

    def invoke(e):
        if e.name == "파일":
            import threading

            threading.Timer(0.3, lambda: uia.elements.append(E("새로 만들기", "MenuItem", (0, 40, 9, 50)))).start()
        return real(e)

    uia.invoke = invoke
    said = t.do_steps([{"action": "press_element", "text": "파일"}, {"action": "press_element", "text": "새로 만들기"}])
    assert "2. press_element: pressed 새로 만들기" in said
    assert t.appmap.ways("app.exe") == ["파일 > 새로 만들기"]


def test_words_on_a_picture_are_pressed_when_nothing_has_a_name(desk, monkeypatch):
    import triple.ocr

    monkeypatch.setattr(triple.ocr, "read", lambda img: [Line("게임 시작", (4, 4, 12, 12))])
    t, _, ex, _ = desk()
    assert t.press_element("게임시작") == "OK" and ex.calls[-1][0] == "left_click"
    assert "read from the picture" in t.find_element("게임")
    monkeypatch.setattr(triple.ocr, "read", lambda img: [Line("구매하기", (4, 4, 12, 12))])
    t, _, ex, _ = desk(approve=False)
    assert t.press_element("구매하기").startswith("The user declined") and ex.calls == []


def test_ocr_matching_ignores_spaces():
    lines = [Line("로 그 인", (0, 0, 1, 1)), Line("로그인 유지", (0, 0, 1, 1))]
    assert matching(lines, "로그인") == [lines[0]]


# programs ----------------------------------------------------------------------------------------------
def test_programs_by_the_names_people_say(tmp_path):
    a = Apps(tmp_path / "a.json", scan=dict)
    a._use({"Google Chrome": "Chrome", "Excel": "XL", "Word": "W", "Photoshop 2025": "P", "Photoshop 2026": "Q"})
    assert a.asked("크롬 켜줘")[1] == "shell:AppsFolder\\Chrome"
    assert a.asked("엑셀 좀 열어줘")[1].endswith("XL")
    assert a.asked("계산기 실행해줘")[1] == "calc.exe"
    assert a.asked("photoshop 열어줘") is None  # two of them
    assert a.asked("엑셀") is None and a.asked("엑셀 파일 열어줘") is None and a.asked("창문 열어줘") is None


def test_open_waits_only_until_the_window_is_there(monkeypatch):
    import triple.apps as apps

    windows = {1: "바탕"}
    monkeypatch.setattr(apps, "visible_windows", lambda: dict(windows))
    monkeypatch.setattr(apps, "front_window", lambda: 1)
    monkeypatch.setattr(apps, "bring_forward", lambda h: True)
    t = time.monotonic()
    assert open_and_wait("x", start=lambda target: windows.update({2: "메모장"})) == "메모장"
    assert time.monotonic() - t < 0.5
    assert open_and_wait("x", timeout=0.1, start=lambda target: None) == ""


# reflexes ----------------------------------------------------------------------------------------------
@pytest.fixture
def reflex(desk, monkeypatch):
    def make(*elements, skills=(), **kw):
        t, uia, ex, ov = desk(*elements, **kw)
        t.opened = []
        t.open_app = lambda name: t.opened.append(name) or f"opened {name}: '' is in front"

        class Kept:
            def all(self):
                return [{"name": n} for n in skills]
        return Reflex(t, (10, 10), skills=Kept), t, uia, ex
    return make


def test_simple_commands_are_done_without_claude(reflex):
    r, t, uia, ex = reflex(E("저장"))
    assert r("메모장 열어줘") == "메모장 열기" and t.opened == ["메모장"]
    assert r("저장 버튼 눌러줘") == "저장 누름" and uia.invoked == ["저장"]
    assert r("소리 키워줘") == "소리 크게" and ex.calls[-1][1]["repeat"] == 5
    assert r("메모장 열고 안녕하세요라고 써줘") == "메모장 열기 → “안녕하세요” 입력"
    assert ex.calls[-1] == ("type", {"text": "안녕하세요"})


@pytest.mark.parametrize("text", [
    "그거 눌러줘", "엄마에게 사랑해라고 써줘", "메모장에 안녕하세요라고 써줘", "고양이라고 써줘",
    "시를 써줘", "없는버튼 눌러줘", "받은 메일 정리해줘", "뭐라고 써줘", "두 번째 거 눌러줘", "열어줘", "",
])
def test_anything_less_than_certain_goes_to_claude(reflex, text):
    r, t, uia, ex = reflex(E("저장"))
    assert r(text) is None
    assert t.opened == [] and uia.invoked == [] and ex.calls == []


@pytest.mark.parametrize("text", ["메모장 열고 오늘 날씨 정리해줘", "메모장 열고 문 닫고 자라라고 써줘"])
def test_only_the_opening_is_certain(reflex, text):
    """Since 2.7.2 that much is done at once; nothing is pressed or written, that is Claude's."""
    r, t, uia, ex = reflex(E("저장"))
    said = r(text)
    assert said.startswith(text) and said.note and len(t.opened) == 1 and uia.invoked == [] and ex.calls == []


def test_a_command_half_done_is_handed_over_with_what_was_done(reflex, monkeypatch):
    r, t, _, _ = reflex()
    real = t.press_element
    monkeypatch.setattr(t, "press_element", lambda text, wait_s=0: real(text, wait_s=min(wait_s, 0.1)))
    done = r("메모장 열고 저장 눌러줘")
    assert isinstance(done, Handoff) and "already did: 메모장 열기" in done and t.opened == ["메모장"]


def test_a_learned_task_runs_by_its_name(reflex):
    r, t, _, _ = reflex(skills=["주간 보고"])
    ran = []
    t.run_skill = lambda name: ran.append(name) or "done: 3/3 steps"
    assert r("주간 보고 해줘") == "배운 작업: 주간 보고" and ran == ["주간 보고"]
    assert r("주간 보고가 뭐야") is None
    t.run_skill = lambda name: "1. click: OK\nstopped at step 2/3: look at the screen"
    assert isinstance(r("주간 보고 해줘"), Handoff)


def test_a_learned_task_the_user_stopped_stays_stopped(reflex):
    from triple.direct import STOPPED

    r, t, _, _ = reflex(skills=["주간 보고"])
    t.run_skill = lambda name: f"1. click: OK\n2. click: {STOPPED}\nstopped at step 2/5"
    done = r("주간 보고 해줘")
    assert done.endswith("멈췄어요") and not isinstance(done, Handoff)


def test_background_refusals_go_to_claude(reflex, monkeypatch):
    r, t, _, _ = reflex()
    monkeypatch.setattr(t, "scroll", lambda *a: "Background mode keeps the user's pointer where it is")
    assert r("스크롤 내려줘") is None


def test_a_final_press_by_reflex_still_asks(reflex):
    r, _, uia, _ = reflex(E("삭제"), approve=False)
    assert r("삭제 눌러줘").endswith("하지 않았어요") and uia.invoked == []


def test_said_text():
    assert _said_text('"고양이"') == "고양이" and _said_text("고양이") is None and _said_text("감사합니다") == "감사합니다"


class Quiet:
    def say(self, *a):
        pass

    cut = idle = say


def bridge(tmp_path, reflex, mode="drive"):
    out, p = [], tmp_path / "runtime.json"
    write_mode(mode, p)
    b = Bridge(Config(), out.append, None, Quiet(), lambda a, c: None, run_async=lambda fn: fn(), mode_path=p,
               reflex=reflex)
    return b, out


def test_the_pane_does_simple_commands_itself(tmp_path, reflex):
    r, t, _, _ = reflex()
    b, out = bridge(tmp_path, r)
    b._decide("트리플 메모장 열어줘", called_already=False)
    assert {"event": "acted", "text": "메모장 열어줘", "label": "메모장 열기"} in out
    assert not any(e["event"] == "heard" for e in out)
    b.command("busy on")
    b._decide("트리플 메모장 열어줘", called_already=False)
    assert {"event": "heard", "text": "메모장 열어줘"} in out and t.opened == ["메모장"]


def test_the_pane_in_preview_sends_everything_to_claude(tmp_path, reflex):
    r, t, _, _ = reflex()
    b, out = bridge(tmp_path, r, mode="dry")
    b._decide("트리플 메모장 열어줘", called_already=False)
    assert any(e["event"] == "heard" for e in out) and t.opened == []


def test_a_program_opens_mid_sentence_only_once(tmp_path, reflex):
    r, t, _, ex = reflex()
    b, out = bridge(tmp_path, r)
    b.on_start()
    b.on_partial_text("트리플 메모장")
    b.on_partial_text("트리플 메모장 실행")
    assert t.opened == []
    b.on_partial_text("트리플 메모장 열어줘")
    b._decide("트리플 메모장 열고 안녕하세요라고 써줘", called_already=False)
    assert t.opened == ["메모장"] and ex.calls[-1] == ("type", {"text": "안녕하세요"})


def test_a_program_stopped_while_opening_ends_the_sentence(tmp_path, reflex):
    from triple.direct import STOPPED

    r, t, _, ex = reflex()
    b, out = bridge(tmp_path, r)
    t.open_app = lambda name: STOPPED
    b.on_start()
    b.on_partial_text("트리플 메모장 열어줘")
    b._decide("트리플 메모장 열고 안녕하세요라고 써줘", called_already=False)
    assert ex.calls == [] and not any(e["event"] in ("heard", "acted") for e in out)


# files -------------------------------------------------------------------------------------------------
@pytest.fixture
def home(tmp_path):
    (tmp_path / "Downloads").mkdir()
    for n in ("a.pdf", "b.pdf", "c.txt"):
        (tmp_path / "Downloads" / n).write_text(n)
    return tmp_path


def test_files_move_in_one_go_and_back(home):
    todo = files.plan([{"from": f"다운로드/{n}", "to": f"문서/PDF/{n}"} for n in ("a.pdf", "b.pdf")], home)
    assert files.carry_out(todo).startswith("moved 2 of 2")
    assert (home / "Documents/PDF/a.pdf").read_text() == "a.pdf"
    assert files.undo() == "put back 2 file(s)" and (home / "Downloads/a.pdf").exists()
    assert not (home / "Documents").exists() and files.undo() == "Nothing to undo."
    assert "2 item(s)" in files.listing("다운로드", "*.PDF", home)


@pytest.mark.parametrize("moves", [
    [{"from": "다운로드/a.pdf", "to": "다운로드/b.pdf"}],  # over a file
    [{"from": "다운로드/a.pdf", "to": "문서/x.pdf"}, {"from": "다운로드/b.pdf", "to": "문서/X.pdf"}],  # the same place twice
    [{"from": "다운로드/none", "to": "문서/x"}], [{"from": "다운로드/a.pdf", "to": "/etc/x"}],
    [{"from": "다운로드/../../x", "to": "문서/x"}], [{"from": "다운로드/a.pdf", "to": "~/.ssh/x"}], [], [{}],
])
def test_a_batch_with_any_problem_moves_nothing(home, moves):
    with pytest.raises(ValueError):
        files.plan(moves, home)
    assert len(list((home / "Downloads").iterdir())) == 3


def test_moving_asks_once(desk, home, monkeypatch):
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(files, "_known", lambda n: home / files._KOREAN.get(n, n) if n in files._KOREAN or n in files._KOREAN.values() else None)
    t, _, _, ov = desk(approve=False)
    moves = [{"from": "다운로드/a.pdf", "to": "문서/a.pdf"}]
    assert t.move_files(moves).startswith("The user declined") and (home / "Downloads/a.pdf").exists()
    ov.approve = True
    assert t.move_files(moves).startswith("moved 1 of 1") and len(ov.confirms) == 2


# sheets ------------------------------------------------------------------------------------------------
def test_sheets_are_read_and_written_whole(home):
    pytest.importorskip("openpyxl")
    said = sheets.write(sheets.plan("문서/돈.xlsx", "B2", [["이름", "금액"], ["김", 3000]], "합계", home))
    assert said.startswith("wrote 4 cell(s)") and "김\t3000" in sheets.read("문서/돈.xlsx", "B2:C3", home=home)
    said = sheets.write(sheets.plan("문서/돈.xlsx", "C3", [[5000]], home=home))
    assert "돈 (이전).xlsx" in said and "5000" in sheets.read("문서/돈.xlsx", home=home)
    assert "3000" in sheets.read("문서/돈 (이전).xlsx", home=home)
    with pytest.raises(ValueError):
        sheets.plan("문서/돈.xlsx", "??", [[1]], home=home)
    with pytest.raises(ValueError):
        sheets.read("문서/돈.xlsx", sheet="없음", home=home)


def test_a_file_with_charts_is_left_alone(home):
    openpyxl = pytest.importorskip("openpyxl")
    from openpyxl.chart import BarChart, Reference

    wb = openpyxl.Workbook()
    wb.active["A1"] = 1
    chart = BarChart()
    chart.add_data(Reference(wb.active, min_col=1, min_row=1))
    wb.active.add_chart(chart, "C1")
    path = home / "Downloads/chart.xlsx"
    wb.save(path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="charts"):
        sheets.write(sheets.plan("다운로드/chart.xlsx", "A1", [[2]], home=home))
    assert path.read_bytes() == before


def test_what_direct_writing_would_break_is_refused_or_kept(home):
    openpyxl = pytest.importorskip("openpyxl")
    d = home / "Downloads"
    (d / "주소.csv").write_text('이름,"서울시\n강남구"\n', encoding="utf-8", newline="")
    sheets.write(sheets.plan("다운로드/주소.csv", "A2", [["김"]], home=home))
    assert '"서울시\n강남구"' in (d / "주소.csv").read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    openpyxl.Workbook().save(d / "보고.xlsm")
    with pytest.raises(ValueError, match="macro"):
        sheets.write(sheets.plan("다운로드/보고.xlsm", "A1", [[1]], home=home))
    sheets.write(sheets.plan("다운로드/식.xlsx", "A1", [[1], ["=A1*2"]], home=home))
    book = openpyxl.Workbook()
    book.active["A1"] = openpyxl.worksheet.formula.ArrayFormula("A1:A2", "=B1:B2*2")
    book.save(d / "배열.xlsx")
    book = openpyxl.Workbook()
    book.active.append(["x", "=1+1"])
    book.active.append([1, 2])
    book.save(d / "틀린크기.xlsx")
    import zipfile

    with zipfile.ZipFile(d / "틀린크기.xlsx") as z:
        parts = {n: z.read(n) for n in z.namelist()}
    n = "xl/worksheets/sheet1.xml"
    parts[n] = parts[n].replace(b'ref="A1:B2"', b'ref="A1"').replace(b'</row><row r="2"', b'<c r="C1" t="str"><f>IF(1,"")</f><v></v></c></row><row r="2"')
    assert b'ref="A1"' in parts[n] and b"C1" in parts[n]
    with zipfile.ZipFile(d / "틀린크기.xlsx", "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    assert sheets.read("다운로드/틀린크기.xlsx", home=home).split("\n")[1:] == ["x\t=1+1 (not worked out until Excel opens it)\t", "1\t2"]
    assert "=1+1 (not" in sheets.read("다운로드/틀린크기.xlsx", "A:C", home=home)
    assert "=1+1 (not" in sheets.read("다운로드/틀린크기.xlsx", "1:2", home=home)
    book = openpyxl.Workbook()
    book.active["A1"], book.active["A1048576"] = 1, 2
    book.save(d / "먼칸.xlsx")
    assert len(sheets.read("다운로드/먼칸.xlsx", home=home)) < 20000
    assert "=B1:B2*2 (not" in sheets.read("다운로드/배열.xlsx", home=home)
    assert "=A1*2 (not worked out" in sheets.read("다운로드/식.xlsx", home=home)


def test_csv_from_korean_excel(home):
    (home / "Downloads/x.csv").write_bytes("이름,값\n김,1\n".encode("cp949"))
    assert "김\t1" in sheets.read("다운로드/x.csv", home=home)
    sheets.write(sheets.plan("다운로드/x.csv", "B3", [[7]], home=home))
    assert sheets.read("다운로드/x.csv", home=home).endswith("\t7")


# the app map ---------------------------------------------------------------------------------------------
def test_the_map_keeps_ways_not_secrets(tmp_path):
    now = [0.0]
    m = AppMap(tmp_path / "m.json", clock=lambda: now[0])
    for n in ("파일", "저장", "파일", "저장"):
        m.pressed("C:\\X\\App.exe", n)
        now[0] += 1
    assert m.ways("app.exe")[0] == "파일 > 저장"
    now[0] += 100
    m.pressed("app.exe", "설정")
    assert not any("설정" in w for w in m.ways("app.exe"))
    (tmp_path / "m.json").write_text("broken")
    assert m.ways("app.exe") == []


def test_one_field_seen_twice_is_one_field(desk):
    t, uia, _, _ = desk(E("파일 이름:", "ComboBox", (0, 0, 200, 30)), E("파일 이름:", "Edit", (5, 5, 150, 25)))
    assert t.type_into("파일 이름:", "점검") == "typed into 파일 이름:"
    uia.elements.append(E("파일 이름:", "Edit", (0, 90, 200, 120)))
    assert t.type_into("파일 이름:", "점검").startswith("More than one")


def test_a_press_does_not_sleep_after_it():
    from triple.uia import WindowsUIA

    slept = []

    class Pattern:
        def Invoke(self, waitTime=0.5):
            slept.append(waitTime)

    class Handle:
        def GetInvokePattern(self):
            return Pattern()

    assert WindowsUIA(auto=object()).invoke(E("x", handle=Handle())) and slept == [0]


class Field:
    """A text field as Windows tells about it; keys arrive a little later than they are sent."""

    def __init__(self, text="", takes=True):
        self.text, self.takes, self.coming, self.inserted = text, takes, "", []

    def state(self):
        now = (self.text, len(self.text), len(self.text))
        self.text, self.coming = self.text + self.coming, ""
        return now

    def before_caret(self, state):
        return state[0]

    def insert(self, text):
        if self.takes:
            self.text += text
            self.inserted.append(text)
        return self.takes


@pytest.mark.parametrize("takes", [True, False])
def test_long_text_goes_in_whole_after_the_keys_before_it(monkeypatch, takes):
    from triple import plainfield
    from triple.actions import Executor

    field = Field("앞 ", takes)
    monkeypatch.setattr(plainfield.PlainField, "focused", classmethod(lambda cls: field))
    ex = Executor(None, mouse=object(), keyboard=type("K", (), {"tap": lambda self, k: None})())
    ex.batch_typing, ex.type_delay = True, 0
    ex._send_chars = lambda chars: setattr(field, "coming", field.coming + chars)
    text = "가나다라마바사아자차" * 5
    ex.do_type({"text": text})
    field.state()
    assert field.text == "앞 " + text and field.inserted == ([text[8:]] if takes else [])


def test_a_plain_field_is_counted_the_way_windows_counts():
    from triple.plainfield import PlainField

    assert PlainField(1, True, None).before_caret(("가\r\n나다", 3, 3)) == "가\r나"
    assert PlainField(1, False, None).before_caret(("가\r\n나다", 4, 4)) == "가\r\n나"
    assert PlainField(1, False, None).before_caret(("가나", 0, 2)) == ""
    said = {0x0E: 10, 0xD5: 12, 0xC2: 1}
    assert PlainField(1, False, lambda m, w=0, text=None: said[m]).insert("12345") is False  # over its limit


def test_silence_is_no_yes_to_a_dangerous_command(desk):
    t, _, _, ov = desk(confirm_timeout_action="proceed")
    t.type_text("format d:")
    assert ov.confirms and not ov.confirms[-1][1]
