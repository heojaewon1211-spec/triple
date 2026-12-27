"""2.8.1: what went wrong when every tool was tried by itself on Windows, and what was added then."""
import datetime as dt
import struct
import sys
import time
import unicodedata
import zlib
from pathlib import Path

import pytest
from test_everyday import did
from test_fast_paths import E, desk  # noqa: F401

from triple import answers, apps, documents, files, hwp, sheets, this_pc, trash
from triple.reminders import _sentence, understand

NOW = dt.datetime(2026, 12, 28, 10, 0)  # a Monday


# files -------------------------------------------------------------------------------------------------
@pytest.fixture
def home(tmp_path):
    for name in ("Documents", "Downloads", "Desktop", "Pictures"):
        (tmp_path / name).mkdir()
    return tmp_path


def test_a_name_written_by_a_mac_is_found(home):
    apart = unicodedata.normalize("NFD", "한글 보고서.txt")
    (home / "Documents" / apart).write_text("x")
    assert files.resolve("문서/한글 보고서.txt", home).exists()


@pytest.mark.parametrize("name", ["CON.txt", "a:b.txt", "무엇?.txt", "aux"])
def test_names_windows_cannot_have_are_refused_before_the_user_is_asked(home, name):
    (home / "Documents" / "a.txt").write_text("x")
    with pytest.raises(ValueError):
        files.plan([{"from": "문서/a.txt", "to": f"문서/{name}"}], home)


def test_where_a_file_goes(home):
    (home / "Downloads" / "a.jpg").write_text("x")
    to = lambda where: files.plan([{"from": "다운로드/a.jpg", "to": where}], home)[0][1].relative_to(home.resolve()).as_posix()  # noqa: E731
    assert to("문서/사진모음") == "Documents/사진모음/a.jpg" and to("문서/2026.12") == "Documents/2026.12/a.jpg"  # a folder that is not there yet
    assert to("다운로드/새 이름") == "Downloads/새 이름.jpg" and to("다운로드/모음/") == "Downloads/모음/a.jpg" and to("문서/b.jpeg") == "Documents/b.jpeg"


def test_a_folder_is_found_by_its_name(home):
    (home / "Documents" / "2026" / "제주 여행").mkdir(parents=True)
    assert files.find_folder("제주여행", home).name == "제주 여행"
    with pytest.raises(ValueError, match="no folder"):
        files.find_folder("없는 것", home)
    (home / "Desktop" / "일").mkdir()
    (home / "Downloads" / "일").mkdir()
    with pytest.raises(ValueError, match="more than one"):
        files.find_folder("일", home)


# tables ------------------------------------------------------------------------------------------------
def _cells(home, name, raw):
    (home / "Documents" / name).write_bytes(raw)
    return sheets.read(f"문서/{name}", home=home)


def test_tables_with_tabs_semicolons_and_utf16(home):
    assert "김\t3000" in _cells(home, "a.tsv", "이름\t금액\n김\t3000\n".encode())
    assert "김\t1,5" in _cells(home, "b.csv", "이름;금액\n김;1,5\n박;2,5\n".encode())
    assert "김\t3000" in _cells(home, "c.csv", "이름\t금액\n김\t3000\n".encode("utf-16"))


def test_an_old_excel_file_is_read(home):
    xlwt = pytest.importorskip("xlwt")
    book = xlwt.Workbook()
    ws = book.add_sheet("매출")
    for i, row in enumerate([["이름", "금액"], ["김", 3000], ["박", 2.5]]):
        for j, v in enumerate(row):
            ws.write(i, j, v)
    book.save(str(home / "Documents" / "옛날.xls"))
    said = sheets.read("문서/옛날.xls", home=home)
    assert "김\t3000" in said and "박\t2.5" in said


def test_a_web_page_that_calls_itself_xls_is_read(home):
    page = "<html><table><tr><th>날짜</th><th>금액</th></tr><tr><td>12-27</td><td>3,000</td></tr></table></html>"
    assert "12-27\t3,000" in _cells(home, "거래내역.xls", page.encode())


# a .hwp made here, by the public description of the format ----------------------------------------------
def _ole(path: Path, streams: dict[tuple[str, ...], bytes]) -> None:
    """A small file of the old Office kind: every stream has sectors of its own, so none may be short."""
    entries, sectors, fat = [["Root Entry", 5, None, []]], [], []

    def put(data: bytes) -> int:
        first, blocks = len(sectors), [data[i:i + 512].ljust(512, b"\0") for i in range(0, len(data), 512)]
        sectors.extend(blocks)
        fat.extend([*range(first + 1, first + len(blocks)), 0xFFFFFFFE])
        return first

    for where, data in streams.items():
        parent = 0
        for part in where[:-1]:
            known = next((i for i in entries[parent][3] if entries[i][0] == part), None)
            if known is None:
                entries.append([part, 1, None, []])
                known = len(entries) - 1
                entries[parent][3].append(known)
            parent = known
        entries.append([where[-1], 2, data.ljust(4096, b"\0"), []])
        entries[parent][3].append(len(entries) - 1)
    after = {}
    raw = b""
    for _, _, _, below in entries:  # brothers and sisters: a row, each to the right of the one before
        below.sort(key=lambda i: (len(entries[i][0]), entries[i][0].upper()))
        after.update(zip(below, below[1:]))
    for i, (name, kind, data, below) in enumerate(entries):
        start = put(data) if data is not None else 0xFFFFFFFE
        text = (name + "\0").encode("utf-16-le")
        raw += text.ljust(64, b"\0") + struct.pack("<HBBIII", len(text), kind, 1, 0xFFFFFFFF, after.get(i, 0xFFFFFFFF), below[0] if below else 0xFFFFFFFF) \
            + bytes(16 + 4 + 16) + struct.pack("<IQ", start if data is not None or i else 0xFFFFFFFE, len(data or b""))
    folder = put(raw)
    table = len(sectors)
    fat.append(0xFFFFFFFD)
    sectors.append(b"".join(struct.pack("<I", x) for x in fat + [0xFFFFFFFF] * (128 - len(fat))))
    head = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(16) + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + bytes(6) \
        + struct.pack("<IIIIIIIII", 0, 1, folder, 0, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0) + struct.pack("<I", table) + b"\xff" * (108 * 4)
    path.write_bytes(head + b"".join(sectors))


def _rec(tag: int, level: int, data: bytes) -> bytes:
    long = len(data) >= 0xFFF
    return struct.pack("<I", tag | level << 10 | (0xFFF if long else len(data)) << 20) + (struct.pack("<I", len(data)) if long else b"") + data


def _para(level: int, text: str) -> bytes:
    return _rec(66, level, bytes(22)) + _rec(67, level + 1, (text + "\r").encode("utf-16-le"))


def _cell(level: int, column: int, row: int, text: str) -> bytes:
    return _rec(72, level, bytes(8) + struct.pack("<HHHH", column, row, 1, 1) + bytes(20)) + _para(level, text)


def _hwp(path: Path, flags: int = 1) -> Path:
    anchor = struct.pack("<8H", 11, 0x6C62, 0x7462, 0, 0, 0, 0, 11) + "\r".encode("utf-16-le")
    body = _para(0, "계약서") + _para(0, "길고 긴 글 " * 900) + _rec(66, 0, bytes(22)) + _rec(67, 1, anchor) \
        + _rec(71, 1, b" lbt" + bytes(40)) + _rec(72, 2, bytes(16)) + _para(2, "<표 1> 금액") + _rec(77, 2, bytes(20)) \
        + _cell(2, 0, 0, "항목") + _cell(2, 1, 0, "금액") + _cell(2, 0, 1, "월세") + _cell(2, 1, 1, "50만 원") + _para(0, "끝")
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    packed = z.compress(body) + z.flush() if flags & 1 else body
    _ole(path, {("FileHeader",): b"HWP Document File".ljust(32, b"\0") + struct.pack("<II", 0x05000300, flags), ("BodyText", "Section0"): packed})
    return path


@pytest.mark.parametrize("flags", [0, 1])
def test_an_old_hangul_file_is_read(home, flags):
    pytest.importorskip("olefile")
    _hwp(home / "Documents" / "계약.hwp", flags)
    blocks = hwp.blocks(home / "Documents" / "계약.hwp")
    assert [b.text for b in blocks if hasattr(b, "text")][0] == "계약서"
    table = next(b for b in blocks if hasattr(b, "rows"))
    assert [[c.text for c in r.cells] for r in table.rows] == [["항목", "금액"], ["월세", "50만 원"]]
    said = documents.read("문서/계약.hwp", home=home)
    assert "계약서" in said and "50만 원" in said and "<표 1> 금액" in said and "끝" in said


def test_an_old_hangul_file_that_cannot_be_read_says_why(home):
    pytest.importorskip("olefile")
    with pytest.raises(ValueError, match="password"):
        hwp.blocks(_hwp(home / "a.hwp", 3))
    (home / "b.hwp").write_bytes(b"not one of them")
    with pytest.raises(ValueError, match="not a Hangul"):
        hwp.blocks(home / "b.hwp")
    _hwp(home / "Documents" / "c.hwp")
    with pytest.raises(ValueError, match="hwpx"):
        documents.plan("문서/c.hwp", [{"replace": "계약서", "with": "약속"}], home=home)


# the recycle bin ---------------------------------------------------------------------------------------
def _thrown_away(own: Path, code: str, was: Path, at: dt.datetime, text="x", folder=False) -> None:
    own.mkdir(exist_ok=True)
    data = own / f"$R{code}"
    if folder:
        data.mkdir()
        (data / "in.txt").write_text(text, encoding="utf-8")
    else:
        data.write_text(text, encoding="utf-8")
    stamp = int((at.astimezone(dt.timezone.utc) - dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc)).total_seconds() * 1e7)
    name = str(was) + "\0"
    (own / f"$I{code}").write_bytes(struct.pack("<QQQI", 2, len(text), stamp, len(name)) + name.encode("utf-16-le"))


def test_what_was_deleted_comes_back(tmp_path):
    own, docs = tmp_path / "bin", tmp_path / "docs"
    _thrown_away(own, "AAAAAA.txt", docs / "계약서 최종.txt", NOW - dt.timedelta(days=2))
    _thrown_away(own, "BBBBBB.txt", docs / "메모.txt", NOW, "새것")
    _thrown_away(own, "CCCCCC", docs / "사진", NOW - dt.timedelta(seconds=1), folder=True)
    (own / "$IDDDDDD.txt").write_bytes(b"broken")
    gone = trash.items([own])
    assert [g.path.name for g in gone] == ["메모.txt", "사진", "계약서 최종.txt"] and gone[0].at == NOW
    assert [g.path.name for g in trash.last(gone)] == ["메모.txt", "사진"]
    assert trash.told(gone).startswith("휴지통에 3개") and "메모.txt" in trash.table(gone)
    assert trash.restore(trash.last(gone)) == [docs / "메모.txt", docs / "사진"]
    assert (docs / "메모.txt").read_text(encoding="utf-8") == "새것" and (docs / "사진" / "in.txt").exists()
    left = trash.items([own])
    assert [g.path.name for g in trash.named(left, "계약서")] == ["계약서 최종.txt"] and not trash.named(left, "메모")
    (docs / "계약서 최종.txt").write_text("이미 있음", encoding="utf-8")
    with pytest.raises(ValueError, match="not written over"):
        trash.restore(left)
    assert (docs / "계약서 최종.txt").read_text(encoding="utf-8") == "이미 있음" and trash.items([own])


@pytest.mark.parametrize("said, want", [
    ("방금 지운 파일 되돌려줘", ("last", "파일")), ("실수로 삭제한 폴더 복구해줘", ("last", "폴더")), ("휴지통에서 계약서 꺼내줘", ("named", "계약서")),
    ("삭제한 보고서 파일 복원해줘", ("named", "보고서")), ("휴지통에 뭐 있어?", ("list", "")), ("휴지통 비워줘", None), ("방금 쓴 글 되돌려줘", None), ("되돌려줘", None)])
def test_words_about_the_bin(said, want):
    assert trash.asked(said) == want


@pytest.mark.skipif(sys.platform != "win32", reason="Windows keeps the bin")
def test_the_bin_of_this_windows(tmp_path):
    import ctypes
    from ctypes import wintypes as w

    class Op(ctypes.Structure):
        _fields_ = [("hwnd", w.HWND), ("func", w.UINT), ("src", w.LPCWSTR), ("dst", w.LPCWSTR), ("flags", w.WORD), ("aborted", w.BOOL), ("map", ctypes.c_void_p), ("title", w.LPCWSTR)]

    name = f"트리플 시험 {time.time_ns()}.txt"
    path = Path.home() / name
    path.write_text("돌아와", encoding="utf-8")
    assert ctypes.windll.shell32.SHFileOperationW(ctypes.byref(Op(None, 3, f"{path}\0", None, 0x0040 | 0x0010 | 0x0004 | 0x0400))) == 0  # to the bin, without a word
    assert not path.exists()
    try:
        assert trash.restore(trash.named(trash.items(), name)) == [path] and path.read_text(encoding="utf-8") == "돌아와"
    finally:
        path.unlink(missing_ok=True)


# this PC -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said, want", [
    ("컴퓨터 왜 이렇게 느려?", "slow"), ("뭐가 제일 많이 잡아먹어", "slow"), ("메모리 얼마나 써", "memory"), ("램 몇 기가야", "memory"), ("윈도우 버전 뭐야", "version"),
    ("내 아이피 주소 뭐야", "address"), ("무슨 와이파이 쓰고 있어", "wifi"), ("컴퓨터 켠 지 얼마나 됐어", "since"), ("컴퓨터 사양 알려줘", "parts"), ("CPU 사용량 얼마나 돼", "slow"),
    ("노트북 추천해줘", ""), ("윈도우 업데이트 해줘", ""), ("인터넷이 왜 느려", ""), ("메모리 카드 정리해줘", ""), ("윈도우 11 설치해줘", ""), ("IP 카메라 찾아줘", ""), ("컴퓨터 꺼줘", "")])
def test_questions_about_this_pc(said, want):
    assert this_pc.asked(said) == want


def test_the_processes_of_a_program_are_counted_together():
    gb = 1024 ** 3
    before = {1: ("chrome.exe", 0, 0), 2: ("chrome.exe", 0, 0), 3: ("a.exe", 5, 0)}
    after = {1: ("chrome.exe", 10_000_000, gb), 2: ("chrome.exe", 10_000_000, gb), 3: ("a.exe", 5, gb // 2), 9: ("new.exe", 90_000_000, 1)}
    load, rows = this_pc.busiest(before, after, 1.0, 4)
    assert load == 50 and rows[0] == ("chrome.exe", 50, 2.0) and dict((r[0], r[1]) for r in rows)["new.exe"] == 0


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
@pytest.mark.parametrize("what", ["slow", "memory", "version", "since", "parts"])
def test_windows_answers(what):
    said = this_pc.told(what)
    print(what, said)
    assert said and "None" not in said


def test_questions_go_to_the_right_place(monkeypatch):
    monkeypatch.setattr(answers.sys, "platform", "win32")
    monkeypatch.setattr(this_pc, "told", lambda what: f"<{what}>")
    monkeypatch.setattr(trash, "items", lambda: [])
    assert answers.answer("컴퓨터 왜 이렇게 느려?") == "<slow>" and answers.answer("휴지통에 뭐 있어?") == "휴지통이 비어 있어요."


# said, and done at once --------------------------------------------------------------------------------
@pytest.mark.parametrize("said, want", [
    ("스크린샷 찍어줘", ("save_screen", False)), ("이 창만 캡처해줘", ("save_screen", True)), ("방금 지운 파일 되돌려줘", ("recycle_bin", "last")), ("휴지통에서 계약서 꺼내줘", ("recycle_bin", "계약서")),
    ("크롬 최소화해줘", ("window_state", "크롬", "min")), ("엑셀 창 최대화해줘", ("window_state", "엑셀", "max")), ("음소거 해제해줘", ("mute", False)), ("음소거", ("mute", True)),
    ("소리 다시 켜줘", ("mute", False)), ("여행 폴더 열어줘", ("open_folder", "여행")), ("D드라이브 열어줘", ("open_folder", "D:")), ("소리 반으로 줄여줘", ("set_volume", 50)),
    ("소리 끝까지 올려줘", ("set_volume", 100)), ("음악 재생해줘", ("play_music", True)), ("잘라내줘", ("press_key", "ctrl+x", 1)), ("컨트롤 제트", ("press_key", "ctrl+z", 1)), ("영역 캡처해줘", ("press_key", "super+shift+s", 1))])
def test_new_words(said, want):
    assert [d for d in did(said) if d[0] != "settle"] == [want]


def test_what_came_of_it_is_told():
    from triple.reflex import _with_what_came as told

    assert told("화면 찍기", r"saved C:\Users\a\Pictures\스크린샷\화면 1.png; it is on the clipboard too") == "화면 찍기: 스크린샷 폴더의 ‘화면 1.png’ (바로 붙여넣을 수 있어요)"
    assert told("방금 지운 것 되돌리기", r"put back 4: C:\a\1.txt; C:\a\2.txt; C:\a\3.txt; C:\a\4.txt") == "되돌렸어요: 1.txt, 2.txt, 3.txt 외 1개"
    assert told("붙여넣기", "OK") == "붙여넣기"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' windows")
def test_a_real_window_small_large_and_back():
    import ctypes
    import subprocess

    user = ctypes.windll.user32
    name = f"triple-size-{time.time_ns()}"
    p = subprocess.Popen([sys.executable, "-c", f"import tkinter as t; r = t.Tk(); r.title('{name}'); r.geometry('300x200'); r.mainloop()"])
    try:
        end = time.monotonic() + 20
        while not (found := [h for h, t in apps.visible_windows().items() if t == name]) and time.monotonic() < end:
            time.sleep(0.1)
        for way, is_it in (("min", user.IsIconic), ("max", user.IsZoomed), ("back", lambda h: not user.IsIconic(h) and not user.IsZoomed(h))):
            apps.show_as(found[0], way)
            end = time.monotonic() + 5
            while not is_it(found[0]) and time.monotonic() < end:
                time.sleep(0.05)
            assert is_it(found[0]), way
    finally:
        p.kill()


@pytest.mark.parametrize("said", ["사진 찍어줘", "도장 찍어줘", "사진 크게 해줘", "상위 폴더 열어줘", "이 폴더 열어줘", "스크린샷 찍어서 민수한테 보내줘", "음악 틀어줘", "방금 지운 거 되돌려줘", "받은 파일 폴더 열어줘", "메모장 작게 해줘"])
def test_what_is_still_claudes(said):
    assert did(said) == []


def test_brightness_by_its_number_alone():
    from triple import everyday

    assert everyday._BRIGHT.match("화면 밝기 50")["n"] == "50" and not everyday._BRIGHT.match("밝기 50 사진")


def test_miles_in_everyday_words():
    assert answers.answer("5마일 몇 키로야") == "약 8.05키로예요."


# reminders ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said, want", [("회의라고", "회의예요."), ("전화하라고", "전화하세요."), ("약 먹으라고", "약 먹으세요."), ("일기라고", "일기예요."), ("이번 주라고", "이번 주예요."), ("물 주라고", "물 주세요."), ("일기 쓰라고", "일기 쓰세요.")])
def test_what_is_said_then(said, want):
    assert _sentence(said) == want


def test_words_for_reminders():
    assert understand("3시 되면 회의라고 알려줘", NOW)["at"].hour == 15
    assert understand("금요일 9시에 분리수거 하라고 알려줘", NOW)["at"].date() == dt.date(2027, 1, 1)
    assert understand("타이머 멈춰줘", NOW)["do"] == "drop"


def test_a_moved_alarm_keeps_its_half_of_the_day(tmp_path):
    from triple.reminders import Reminders

    its = Reminders(tmp_path / "r.json") if "path" in Reminders.__init__.__code__.co_varnames else Reminders()
    row = {"id": "a", "at": "2026-12-29 07:00:00", "every": None, "timer": False, "text": "일어나세요.", "name": ""}
    seen = []
    its.drop, its.add, its.told = lambda ids: None, lambda at, *_: seen.append(at) or row, lambda *_: ""
    its._move(row, understand("7시 알람 8시로 바꿔줘", NOW), NOW)
    its._move(row, understand("7시 알람 오후 8시로 바꿔줘", NOW), NOW)
    assert [(a.day, a.hour) for a in seen] == [(29, 8), (29, 20)]


# programs that do not answer; windows of another name ---------------------------------------------------
def test_a_program_that_hangs_is_not_asked(desk, monkeypatch):  # noqa: F811
    t, uia, ex, _ = desk(E("확인"))
    t._patience = 0.05
    uia.not_responding = lambda point=None: "그림판"
    for said in (t.list_elements(), t.press_element("확인"), t.type_into("이름", "김")):
        assert "not responding" in str(said), said
    assert not uia.invoked and not ex.calls
    uia.not_responding = lambda point=None: ""
    assert "확인" in str(t.list_elements())


def test_a_window_opened_under_another_name_is_closed_by_it(monkeypatch):
    monkeypatch.setattr(apps, "visible_windows", lambda: {7: "C:\\Windows\\system32\\cmd.exe", 8: "문서 - 메모장"})
    monkeypatch.setattr(apps, "_exe", lambda h: "windowsterminal.exe")
    monkeypatch.setattr(apps, "_process", lambda h: 70 + h)
    monkeypatch.setitem(apps._BROUGHT, "명령프롬프트", (7, 77))
    assert apps.windows_called("명령프롬프트") == [7]
    monkeypatch.setitem(apps._BROUGHT, "명령프롬프트", (7, 1))  # that number belongs to another program by now
    assert apps.windows_called("명령프롬프트") == []


def test_a_late_window_of_another_program_is_not_the_opened_one(monkeypatch):
    monkeypatch.setattr(apps, "_exe", lambda h: "chrome.exe")
    assert apps._another(1, "엣지") and not apps._another(1, "크롬") and not apps._another(1, "아무 프로그램")


def test_a_program_that_begins_with_a_window_without_a_title_has_come(monkeypatch):
    clock = iter(x / 10 for x in range(1000))
    monkeypatch.setattr(apps.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(apps.time, "sleep", lambda s: None)
    monkeypatch.setattr(apps, "visible_windows", lambda: {1: "문서"})
    fronts = iter([1] + [9] * 500)
    monkeypatch.setattr(apps, "front_window", lambda: next(fronts))
    monkeypatch.setattr(apps, "_minimized", lambda h: False)
    monkeypatch.setattr(apps, "_process", lambda h: 5)
    monkeypatch.setattr(apps, "_exe", lambda h: "msedge.exe" if h == 9 else "x.exe")
    assert apps.open_and_wait("edge", 6.0, start=lambda t: None, name="엣지") == "엣지"


def test_one_window_small_or_large(desk, monkeypatch):  # noqa: F811
    t, *_ = desk()
    shown = []
    monkeypatch.setattr(apps, "windows_called", lambda name: [5] if name == "크롬" else [5, 6])
    monkeypatch.setattr(apps, "is_own", lambda h: False)
    monkeypatch.setattr(apps, "visible_windows", lambda: {5: "새 탭 - Chrome"})
    monkeypatch.setattr(apps, "show_as", lambda h, way: shown.append((h, way)))
    assert "Chrome" in t.window_state("크롬", "min") and shown == [(5, "min")]
    assert t.window_state("엑셀", "max").startswith("No one window") and len(shown) == 1


def test_a_small_window_made_large_is_brought_forward_only_when_it_is(monkeypatch):
    import ctypes
    from types import SimpleNamespace as N

    did, small = [], iter([True, True, False])
    monkeypatch.setattr(ctypes, "windll", N(user32=N(ShowWindowAsync=lambda h, way: did.append(way))), raising=False)
    monkeypatch.setattr(apps, "_minimized", lambda h: next(small))
    monkeypatch.setattr(apps, "bring_forward", lambda h: did.append("front") if next(small, None) is None else did.append("too early"))
    apps.show_as(5, "max")
    apps.show_as(5, "min")
    assert did == [3, "front", 6]


def test_a_picture_of_the_screen_is_kept(desk, home, monkeypatch):  # noqa: F811
    from PIL import Image

    from triple import clipboard

    t, *_ = desk()
    monkeypatch.setattr(files.Path, "home", lambda: home)
    monkeypatch.setattr(clipboard, "put_picture", lambda img: (_ for _ in ()).throw(clipboard.Busy("no")))
    t.rt.screen.monitor, t.rt.screen._grab = {}, lambda box: Image.new("RGB", (200, 100), "red")
    kept = [Path(t.save_screen().removeprefix("saved ")) for _ in range(2)]  # in the same second: none replaces the other
    try:
        assert kept[0] != kept[1] and all(Image.open(p).size == (200, 100) for p in kept)
    finally:
        for p in kept:
            p.unlink()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' clipboard")
def test_a_picture_on_the_clipboard():
    from PIL import Image, ImageGrab

    from triple.clipboard import Clipboard, put_picture

    put_picture(Image.new("RGBA", (31, 17), "blue"))
    got = ImageGrab.grabclipboard()
    assert got.size == (31, 17) and got.convert("RGB").getpixel((3, 3)) == (0, 0, 255)
    Clipboard().put(None)


# what is filled in, but not with words -----------------------------------------------------------------
@pytest.mark.parametrize("kind", ["Slider", "Spinner"])
def test_a_number_is_set(desk, kind):  # noqa: F811
    t, uia, *_ = desk(E("수량", "Text"), E("수량", kind, rect=(0, 40, 100, 70)))
    seen = {}
    uia.parts, uia.number_of = lambda e: [], lambda e: seen.get("n", 1.0)
    uia.set_number = lambda e, n: seen.__setitem__("n", min(n, 10)) or seen["n"]
    assert t.type_into("수량", "3") == "set 수량 to 3" and seen["n"] == 3
    assert "it takes no 50" in t.type_into("수량", "50개")


def test_the_whole_field_comes_before_its_parts(desk):  # noqa: F811
    t, *_ = desk(E("시간", "Text"), E("시간", "Group", rect=(0, 40, 90, 60)), E("Hours 시간", "Spinner", rect=(0, 40, 30, 60)), E("Minutes 시간", "Spinner", rect=(30, 40, 60, 60)))
    assert t._pick_now("시간", t._TYPABLE)[0].kind == "Group"
    assert t._pick_now("Hours 시간", t._TYPABLE)[0].kind == "Spinner"


def test_a_short_note_is_read_from_the_editor_itself(desk):  # noqa: F811
    t, uia, *_ = desk()
    uia.text_in_front = lambda: "우유 사기"
    t._read = lambda *_: (_ for _ in ()).throw(AssertionError("the picture is not needed"))
    assert t._lines_in_front() == (["우유 사기"], "")


@pytest.mark.parametrize("keys, words", [("shift+Delete", "휴지통에 두지 않고"), ("alt+F4", "창을 닫아요"), ("ctrl+shift+w", "모두 닫아요"), ("super+r", "실행 창")])
def test_the_card_of_a_key_is_in_the_users_words(keys, words):
    from triple.safety import SafetyGate, Verdict, card_for

    said = SafetyGate().check("key", {"text": keys})
    assert said.verdict is Verdict.CONFIRM and words in card_for("key", {"text": keys}, said.reason)


def test_the_card_of_a_command_shows_it():
    from triple.safety import SafetyGate, card_for

    given = {"text": "rm -rf /home"}
    said = card_for("type", given, SafetyGate().check("type", given).reason)
    assert said.startswith("이 명령을 입력할까요?") and "rm -rf /home" in said and "폴더를 통째로 지우는 명령" in said


def test_every_kind_of_command_has_its_words():
    from triple.safety import _DANGEROUS_TEXT, _IN_KOREAN

    assert {what for _, what in _DANGEROUS_TEXT} <= set(_IN_KOREAN)


def test_a_file_that_is_open_elsewhere_is_named_so():
    from triple.direct import _why

    exc = PermissionError(13, "Permission denied", "C:\\a.xlsx")
    exc.winerror = 32
    assert "another program" in _why(exc) or "open" in _why(exc)


