"""1.4.3: design programs, PowerPoint files and code editors."""
from pathlib import Path

import pytest

from triple import apps, clipboard, workapps
from triple.clipboard import Busy, paste
from triple.direct import STOPPED
from triple.screen import Geometry
from triple.workapps import code_file, find_editor, goes_in_whole, open_command, which

from test_fast_paths import E, desk, home  # noqa: F401 - fixtures

CODE_EXE = r"C:\Users\me\AppData\Local\Programs\Microsoft VS Code\Code.exe"


# slides -------------------------------------------------------------------------------------------------
@pytest.fixture
def deck(home):
    pytest.importorskip("pptx")
    from triple import slides

    def write(changes, name="다운로드/발표.pptx"):
        return slides.write(slides.plan(name, changes, home=home))
    write.read = lambda which="", name="다운로드/발표.pptx": slides.read(name, which, home=home)
    write.folder = home / "Downloads"
    return write


def test_a_new_deck_is_wide_and_its_places_fit(deck):
    from pptx import Presentation

    said = deck([{"add": "title", "title": "트리플", "body": "소개"},
                 {"add": "content", "title": "할 일", "body": ["하나", "둘"], "notes": "천천히"}])
    assert "now 2 slide(s)" in said and "as it was" not in said
    text = deck.read()
    assert "13.3 x 7.5" in text and "하나 ⏎ 둘" in text and "notes: 천천히" in text and "slide 2 " not in deck.read("1")
    p = Presentation(str(deck.folder / "발표.pptx"))
    for slide in p.slides:
        for s in slide.placeholders:
            assert s.left >= 0 and s.left + s.width <= p.slide_width
            assert abs((s.left + s.width / 2) / p.slide_width - 0.5) < 0.02  # in the middle, not in a 4:3 corner


def test_new_words_keep_the_look_and_a_copy_stays(deck):
    from pptx import Presentation
    from pptx.util import Pt

    deck([{"add": "content", "title": "2025 계획", "body": ["가"]}])
    file = deck.folder / "발표.pptx"
    p = Presentation(str(file))
    par = p.slides[0].shapes.title.text_frame.paragraphs[0]
    par.runs[0].text = "20"
    par.runs[0].font.size, par.runs[0].font.bold = Pt(50), True
    par.add_run().text = "25 계획"  # PowerPoint cuts words like this
    p.save(str(file))
    said = deck([{"replace": "2025", "with": "2026"}, {"slide": 1, "shape": "title", "x": 10, "y": 5, "w": 80, "h": 12}])
    assert "발표 (이전).pptx" in said and (deck.folder / "발표 (이전).pptx").exists()
    run = Presentation(str(file)).slides[0].shapes.title.text_frame.paragraphs[0].runs[0]
    assert run.text == "2026" and run.font.size == Pt(50) and "x 10 y 5 w 80 h 12): 2026 계획" in deck.read()
    deck([{"slide": 1, "shape": "제목", "text": "첫 줄\n둘째 줄", "color": "#1F6FEB"}])
    frame = Presentation(str(file)).slides[0].shapes.title.text_frame
    assert [x.text for x in frame.paragraphs] == ["첫 줄", "둘째 줄"]
    assert all(x.runs[0].font.bold and str(x.runs[0].font.color.rgb) == "1F6FEB" for x in frame.paragraphs)


def test_tables_boxes_and_pictures(deck):
    from PIL import Image
    from pptx import Presentation

    deck([{"add": "blank"}])
    file = deck.folder / "발표.pptx"
    p = Presentation(str(file))
    table = p.slides[0].shapes.add_table(2, 2, 0, 0, 999999, 999999)
    table.table.cell(0, 0).text = "이름"
    p.save(str(file))
    Image.new("RGB", (40, 20), "red").save(deck.folder / "a.png")
    deck([{"slide": 1, "shape": table.shape_id, "cell": [2, 2], "text": "3000"}, {"replace": "이름", "with": "성함"},
          {"slide": 1, "textbox": "메모", "x": 5, "y": 80, "w": 90, "h": 10, "size": 20},
          {"slide": 1, "picture": "다운로드/a.png", "x": 60, "y": 20, "w": 30}])
    text = deck.read()
    assert "성함 /  |  / 3000" in text and "x 5 y 80 w 90 h 10): 메모" in text and "x 60 y 20 w 30" in text


def test_a_wrong_change_saves_nothing(deck):
    deck([{"add": "title", "title": "그대로"}])
    before = (deck.folder / "발표.pptx").read_bytes()
    for bad in ([{"slide": 9, "shape": 1, "text": "x"}], [{"replace": "없는 말", "with": "x"}], [{"slide": 1, "shape": 99, "text": "x"}],
                [{"replace": "그대로", "with": "바뀜"}, {"slide": 1, "textbox": "x"}], [{"slide": 1, "shape": 2, "x": "10"}],
                [{"slide": 1}], [{"slide": 1, "textbox": "q", "x": 1, "y": 1, "w": -5, "h": 5}], [{"slide": 1, "shape": 2, "text": "x", "color": "red"}], [{"add": "nothing like it"}]):
        with pytest.raises(ValueError):
            deck(bad)
    assert (deck.folder / "발표.pptx").read_bytes() == before and len(list(deck.folder.glob("*.pptx"))) == 1
    (deck.folder / "~$발표.pptx").write_text("")
    with pytest.raises(ValueError, match="open in PowerPoint"):
        deck([{"replace": "그대로", "with": "바뀜"}])
    with pytest.raises(ValueError):
        deck.read(name="다운로드/발표.pptm")


def test_slides_ask_first(desk, home, monkeypatch):
    pytest.importorskip("pptx")
    from triple import files

    monkeypatch.setattr(files, "_known", lambda n: home / files._KOREAN[n] if n in files._KOREAN else None)
    monkeypatch.setattr(Path, "home", lambda: home)
    t, _, _, ov = desk(approve=False)
    assert "declined" in t.edit_slides("다운로드/a.pptx", [{"add": "title"}]) and "슬라이드 1장 추가" in ov.confirms[0][0]
    assert not (home / "Downloads/a.pptx").exists()
    t, _, _, _ = desk(live=False)
    assert t.edit_slides("다운로드/a.pptx", [{"add": "title"}]).startswith("Dry run")


# small things on a canvas -------------------------------------------------------------------------------
def test_a_point_of_the_zoomed_picture_is_hit_exactly(desk):
    t, uia, ex, _ = desk()
    g = t.rt.screen.geometry = Geometry(1920, 0, 3840, 2160, 0.35)  # a big second monitor, seen small
    assert "call zoom first" in t.click(5, 5, in_zoom=True)
    t.zoom = lambda *a: type("Img", (), {"size": (1000, 500)})()
    t.show_zoom(100, 100, 200, 150)
    left, top = g.to_screen(100, 100)
    right, bottom = g.to_screen(200, 150)
    t.click(333, 77, in_zoom=True)
    want = (left + 333 * (right - left) / 1000, top + 77 * (bottom - top) / 500)
    got = g.to_screen(*ex.calls[-1][1]["coordinate"])
    assert abs(got[0] - want[0]) <= 1 and abs(got[1] - want[1]) <= 1  # the screenshot alone is off by up to 3
    t.drag(0, 0, 1000, 500, in_zoom=True)
    assert g.to_screen(*ex.calls[-1][1]["coordinate"]) == (right, bottom)
    assert "outside" in t.click(1001, 5, in_zoom=True)
    said = t.do_steps([{"action": "click", "x": 10, "y": 10, "in_zoom": True}])
    assert "OK" in said
    uia.foreground_handle = lambda: 77
    assert "call zoom again" in t.click(5, 5, in_zoom=True)


# keys ---------------------------------------------------------------------------------------------------
def test_programs_are_known_by_name_or_by_page():
    assert which(r"C:\x\Figma.exe").name == "Figma" and which("chrome.exe", "내 디자인 – Figma - Chrome").name == "Figma"
    assert which("msedge.exe", "발표 - Canva - 프로필 1 - Edge").name == "Canva"
    assert which("chrome.exe", "Figma 사용법 - 블로그") is None and which("notepad.exe", "x - Figma") is None
    assert which(CODE_EXE).name == "VS Code" and which("pycharm64.exe").name == "JetBrains"


def test_every_key_told_is_a_key_triple_can_press():
    from triple.actions import check_keys

    for app in workapps.APPS:
        for item in app.keys.split(", "):
            for keys in item.split(" ")[0].split("/"):
                if keys not in ("arrows", "For") and keys.islower() or "+" in keys or keys[:1] == "F" and keys[1:].isdigit():
                    if "arrow" not in keys and keys not in ("new", "slides"):
                        check_keys(keys)


def test_keys_are_told_once_in_a_while(desk):
    t, uia, _, _ = desk()
    uia.foreground_app = lambda: ("C:\\x\\Figma.exe", (0, 0, 9, 9))
    assert "shift+a auto layout" in t.known_ways() and t.known_ways() == ""
    t._keys_told.clear()
    t.cfg = __import__("dataclasses").replace(t.cfg, private_app="notepad.exe")
    assert t.known_ways() == ""


# code ---------------------------------------------------------------------------------------------------
class Board:
    def __init__(self, held="내 글", busy=False):
        self.held, self.busy, self.n, self.log = held, busy, 0, []

    def text(self):
        if self.busy:
            raise Busy("the user has a picture")
        return self.held

    def put(self, text):
        self.held, self.n = text, self.n + 1
        self.log.append(text)

    def sequence(self):
        return self.n


@pytest.fixture
def editor(desk, monkeypatch):
    monkeypatch.setattr(clipboard.time, "sleep", lambda s: None)

    def make(name="main.py", kind="Edit", **kw):
        t, uia, ex, ov = desk(**kw)
        uia.foreground_app = lambda: (CODE_EXE, (0, 0, 9, 9))
        uia.focused = E(name, kind)
        t._clipboard, t.LIST_COMES = Board(), 0.0
        return t, uia, ex, ov
    return make


def test_code_goes_in_whole_and_the_clipboard_comes_back(editor):
    t, _, ex, _ = editor()
    code = "def f(x):\n    return [x]\n"
    assert t.type_text(code) == "OK"
    assert ex.calls == [("key", {"text": "ctrl+v"})] and t._clipboard.log == [code, "내 글"]
    assert t.type_text("hello") == "OK" and ex.calls[-1] == ("type", {"text": "hello"})  # nothing to double


def test_code_is_typed_in_the_terminal_and_elsewhere(editor):
    t, _, ex, _ = editor("Terminal 1, powershell")
    t.type_text("python -c \"print(1)\"")
    assert ex.calls[0][0] == "type" and t._clipboard.log == []
    assert not goes_in_whole("notepad.exe", "f(x)") and goes_in_whole(CODE_EXE, "f(x)")


def test_a_picture_on_the_clipboard_is_never_lost(editor):
    t, _, ex, _ = editor()
    t._clipboard.busy = True
    assert "Error" in t.type_text("f(x)") and ex.calls == []


def test_what_the_user_copies_meanwhile_stays():
    b = Board()
    paste("code", lambda: b.put("방금 복사한 것"), b, 0)
    assert b.held == "방금 복사한 것"


def test_the_clipboard_comes_back_when_the_key_fails():
    b = Board()
    with pytest.raises(ZeroDivisionError):
        paste("code", lambda: 1 / 0, b, 0)
    assert b.held == "내 글"


def test_a_password_field_in_an_editor_is_left_alone(editor):
    t, _, ex, _ = editor("비밀번호")
    assert "password" in t.type_text("a(b)") and ex.calls == [] and t._clipboard.log == []


def test_a_push_picked_by_its_name_is_asked_about(editor):
    t, _, ex, ov = editor("input", approve=False)
    t.press_key("ctrl+shift+p")
    t.type_text("Git: Push")
    assert "declined" in t.press_key("Return") and ("key", {"text": "Return", "repeat": 1}) not in ex.calls
    t.press_key("ctrl+shift+p")
    assert "declined" in t.type_text("Git: Push\n")
    t.press_key("ctrl+shift+p")
    t.type_text("Format Document")
    assert t.press_key("Return") == "OK" and len(ov.confirms) == 2
    for command in ("Delete Line", ">Delete All Left"):
        t.press_key("ctrl+shift+p")
        assert t.type_text(command + "\n") == "OK" and len(ov.confirms) == 2
    t.type_text("push the button")
    assert t.press_key("Return") == "OK"  # only words in the file


def test_dangerous_code_still_asks_and_a_stop_ends_it(editor):
    t, _, ex, _ = editor(approve=False)
    assert "declined" in t.type_text("rm -rf /\n") and ex.calls == []
    t.rt.guard.request_stop()
    assert t.type_text("f(x)") == STOPPED and t._clipboard.log == []


def test_editors_open_a_file_at_a_line_without_a_shell():
    f = Path("tests/test_v143.py").resolve()
    assert open_command("vscode", "Code.exe", f, 12) == ["Code.exe", "--goto", f"{f}:12"]
    assert open_command("vscode", "Code.exe", f.parent, 1) == ["Code.exe", str(f.parent)]
    assert open_command("notepad++", "n.exe", f, 3) == ["n.exe", "-n3", str(f)]
    assert open_command("pycharm", "p.exe", f, 3) == ["p.exe", "--line", "3", str(f)]
    with pytest.raises(ValueError):
        open_command("notepad++", "n.exe", f.parent, 1)
    editors = {"vscode": ["a"], "pycharm": ["b*"]}
    there = lambda p: {"b*": ["b2024", "b2025"]}.get(p, [])  # noqa: E731
    assert find_editor("파이참", editors, there) == find_editor("", editors, there) == ("pycharm", "b2025")
    assert find_editor("cursor", editors, there) is None
    with pytest.raises(ValueError):
        code_file(str(f) + ".none")


def test_open_code_waits_for_its_window(desk, monkeypatch):
    import subprocess

    f = Path(__file__).resolve()
    t, _, _, _ = desk()
    ran = []
    monkeypatch.setattr(workapps, "find_editor", lambda name="": ("vscode", "Code.exe"))
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: ran.append(cmd))
    monkeypatch.setattr(apps, "visible_windows", lambda: {5: "test_v143.py - triple - Visual Studio Code"} if ran else {})
    monkeypatch.setattr(apps, "bring_forward", lambda h: True)
    assert "at line 7 in vscode: it is in front" in t.open_code(str(f), 7) and ran[0][-1].endswith("test_v143.py:7")
    t, _, _, _ = desk(live=False)
    assert t.open_code(str(f)).startswith("Dry run") and len(ran) == 1


def test_nothing_is_typed_before_the_list_of_commands_is_there(editor, monkeypatch):
    import triple.direct as direct

    t, _, ex, _ = editor()
    t.LIST_COMES = 2.0
    looks, order = iter([b"a", b"a", b"a", b"b"]), []
    t.rt.screen.signature = lambda: order.append("look") or next(looks, b"b")
    t.rt.executor.run = lambda name, params: order.append(name) or "OK"
    monkeypatch.setattr(direct.time, "sleep", lambda s: None)
    t.press_key("ctrl+shift+p")
    t.type_text("Format Document")
    assert order == ["look", "key", "look", "look", "look", "type"]


def test_a_letter_with_shift_is_a_key_not_text():
    from triple.actions import key_number

    layout = {"/": 0xBF, "?": 0x1BF, "한": -1}
    assert [key_number(c, layout.get) for c in "pP5/?한"] == [0x50, 0x50, 0x35, 0xBF, None, None]
