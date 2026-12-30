"""2.7.2: Chrome as people have it: programs by any of their names, pages in the browser in use, fields that believe only the keyboard."""

from __future__ import annotations

import sys

import pytest

from test_fast_paths import E as named
from test_fast_paths import desk  # noqa: F401

from triple.apps import Apps
from triple.uia import Element

START = {"Google Chrome": "Chrome", "Microsoft Edge": "MSEdge", "Visual Studio Code": "Code", "Notepad": "np", "Excel": "xl",
         "Adobe Acrobat": "ac", "Calculator": "calc", "Discord": "dc", "Word": "wd", "WordPad": "wp", "Xbox Game Bar": "gb", "Xbox": "xb"}


@pytest.fixture(autouse=True)
def _only_the_programs_named_here(monkeypatch):
    """GitHub's Windows has Chrome, which is then found although these Start menus do not name it."""
    import triple.apps

    monkeypatch.setattr(triple.apps, "registered", lambda exe: "")


def programs(found=START):
    apps = Apps("/nonexistent/apps.json", scan=lambda: dict(found))
    apps._use(found)
    return apps


@pytest.mark.parametrize("name, app_id", [
    ("Chrome", "Chrome"), ("chrome", "Chrome"), ("크롬", "Chrome"), ("구글 크롬", "Chrome"), ("크롬 브라우저", "Chrome"), ("Google Chrome", "Chrome"),
    ("Edge", "MSEdge"), ("엣지", "MSEdge"), ("마이크로소프트 엣지", "MSEdge"), ("메모장", "np"), ("Notepad", "np"), ("VS Code", "Code"),
    ("엑셀", "xl"), ("Excel", "xl"), ("Microsoft Excel", "xl"), ("Acrobat", "ac"), ("계산기", "calc"), ("디스코드", "dc"), ("디스코드 앱", "dc"),
    ("Word", "wd"), ("워드", "wd"), ("xbox", "xb"), ("Game Bar", "gb")])
def test_a_program_by_any_of_its_names(name, app_id):
    assert programs().find(name)[1] == "shell:AppsFolder\\" + app_id


def test_one_that_is_not_there_is_not_guessed():
    apps = programs({"Photo Viewer": "a", "Photo Editor": "b"})
    assert apps.find("Photo") is None and apps.near("Photo") == ["Photo Editor", "Photo Viewer"]
    assert apps.find("크롬") is None and apps.find("한글") is None


def test_what_was_installed_meanwhile_is_found():
    apps = programs({"Notepad": "np"})
    apps._scan = lambda: START
    assert apps.find("크롬") is None
    assert apps.asked("크롬 열어줘")[1].endswith("Chrome")  # looked again by itself
    apps._scan = lambda: 1 / 0
    assert apps.asked("없는것 열어줘") is None  # and not at every sentence


C, E, W = r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Edge\msedge.exe", r"C:\Triple\pythonw.exe"


@pytest.mark.parametrize("named, front, windows, default, there", [
    ("", C, [C, E], "MSEdgeHTM", C),  # Chrome is in front, Edge is Windows' own: the mail opens in Chrome
    ("", W, [W, C, E], "MSEdgeHTM", C),  # Triple's window is in front: the one used last
    ("", W, [W, E, C], "ChromeHTML", ""),  # the user chose one in Windows
    ("", E, [E, C], "ChromeHTML", E),
    ("", W, [W], "MSEdgeHTM", ""),
    ("크롬", E, [E, C], "MSEdgeHTM", C),
    ("웨일", E, [E, C], "MSEdgeHTM", "")])
def test_which_browser(named, front, windows, default, there):
    from triple.browsers import choose

    assert choose(named, front, windows, default) == there


def test_a_named_browser_is_the_one():
    from triple.instant import in_browser, search_in

    assert search_in("크롬에서 서울 날씨 검색해줘") == ("구글", "서울 날씨", "크롬")
    assert search_in("크롬에서 유튜브에서 아이유 검색해줘") == ("유튜브", "아이유", "크롬")
    assert search_in("유튜브에서 아이유 검색해줘") == ("유튜브", "아이유")
    assert in_browser("크롬 브라우저에서 유튜브 열어줘") == ("크롬", "유튜브 열어줘")
    assert in_browser("크롬 열어줘") == ("", "크롬 열어줘")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows itself there")
def test_a_site_in_the_named_browser(tmp_path):
    from triple.reflex import Reflex
    from triple.config import Config

    did = []
    hand = type("D", (), {"cfg": Config(), "apps": programs(), "open_shortcut": lambda s, *a: did.append(a) or "opened"})()
    label, act = Reflex(hand, (0, 0), skills=lambda: type("S", (), {"all": lambda s: []})())._one("크롬에서 유튜브 열어줘")
    act()
    assert did == [("유튜브", "크롬")] and "크롬" in label


# pages -----------------------------------------------------------------------------------------------------------------
class Page:
    """A page in Chrome: what UI Automation says, and what the page itself believed."""

    def __init__(self, *elements, rich=(), box=()):
        self.all, self.rich, self.box, self.said, self.shown = list(elements), rich, box, [], {}

    def foreground_app(self): return C, (0, 0, 1000, 800)
    def foreground_title(self): return "편지 - Google Chrome"
    def foreground_handle(self): return 7
    def elements_in_foreground(self, *a, **k): return self.all
    def only_typed(self, e): return e.name in self.rich
    def focus(self, e): self.said.append(("focus", e.name)); return True
    def into_view(self, e): self.said.append(("view", e.name)); return Element(e.name, e.kind, (100, 100, 200, 140), handle=e.handle)
    def element_at(self, x, y): return None
    def value_of(self, e): return self.shown.get(e.name, "")
    def number_of(self, e): return None  # it does not tell
    def set_value(self, e, text): self.said.append(("set", e.name, text)); return True
    def invoke(self, e): return e.name not in self.box
    def enabled(self, e): return self.said.append(("ask", e.name)) or len(self.said) > 2
    def describe_focused(self): return None
    def describe_at(self, x, y): return None


def hands(tmp_path, page):
    from test_core import RecordingOverlay

    from triple.config import Config
    from triple.direct import DirectTools, Runtime
    from triple.guard import Guard
    from triple.screen import Geometry

    class Hand:
        calls: list = []

        def run(self, name, params):
            self.calls.append((name, params))
            return "OK"

    ex = Hand()
    ex.calls = []
    scr = type("S", (), {"geometry": Geometry(0, 0, 1000, 800, 1.0), "screenshot": lambda s: None})()
    return DirectTools(Config(live=True), lambda c: Runtime(scr, ex, RecordingOverlay(), Guard()), uia=page,
                       mode_file=tmp_path / "runtime.json"), ex


def test_a_mail_is_typed_not_put_there(tmp_path):
    page = Page(Element("본문", "Edit", (10, 10, 300, 90)), Element("제목", "Edit", (10, 0, 300, 9)), rich=("본문",))
    t, ex = hands(tmp_path, page)
    assert t.type_into("제목", "안녕") == "typed into 제목" and page.said == [("set", "제목", "안녕")]
    assert t.type_into("본문", "반가워요") == "typed into 본문"
    assert ("set", "본문", "반가워요") not in page.said and ex.calls[-1] == ("type", {"text": "반가워요"})
    page.shown["본문"] = "반가워요"
    t.type_into("본문", "반갑습니다")  # Triple's own words are put right
    assert [c[1].get("text") for c in ex.calls[-2:]] == ["ctrl+a", "반갑습니다"]
    page.shown["본문"] = "내가 쓰던 글"
    assert "after what was there: '내가 쓰던 글'" in t.type_into("본문", "추신")  # the user's own stay
    assert [c[1].get("text") for c in ex.calls[-2:]] == ["ctrl+End", "추신"]


def test_a_card_that_is_only_a_box_is_clicked(tmp_path):
    page = Page(Element("카드 열기", "Text", (900, 3000, 990, 3030), hidden=True), box=("카드 열기",))
    t, ex = hands(tmp_path, page)
    assert t.press_element("카드 열기") == "pressed 카드 열기 (Text)"
    assert ex.calls[-1][0] == "left_click"
    page.element_at = lambda x, y: Element("쿠키를 받으시겠어요", "Group", (150, 0, 990, 130))
    assert "lies over 카드 열기" in t.press_element("카드 열기")


def test_a_grey_button_gets_a_moment_and_is_told(tmp_path):
    page = Page(Element("다음", "Button", (10, 10, 60, 30), enabled=False))
    t, _ = hands(tmp_path, page)
    assert t.press_element("다음") == "pressed 다음 (Button)"  # it woke up
    page.enabled = lambda e: False
    assert "greyed out" in t.press_element("다음")


def test_the_list_tells_what_is_filled_in(tmp_path):
    page = Page(Element("받는 사람", "Edit", (10, 10, 300, 30), state="a@b.c"), Element("약관", "CheckBox", (10, 40, 90, 60), state="on"),
                Element("비밀번호", "Edit", (10, 70, 90, 90), state="hunter2"), Element("보내기", "Button", (10, 100, 90, 120), enabled=False))
    t, _ = hands(tmp_path, page)
    said = t.list_elements()
    assert "받는 사람 (Edit) = 'a@b.c' at" in said and "약관 (CheckBox) on at" in said and "보내기 (Button, greyed out) at" in said
    assert "hunter2" not in said


def test_a_page_not_told_yet_is_waited_for(tmp_path):
    import time

    page = Page(Element("주소창", "Edit", (100, 40, 900, 60)))
    t, _ = hands(tmp_path, page)
    asked = []

    def told():
        asked.append(1)
        if len(asked) > 4 and len(page.all) == 1:
            page.all.append(Element("보내기", "Button", (10, 200, 90, 230)))
        return len(asked) > 4
    page.page_told = told
    assert "보내기" in t.list_elements()
    asked.clear()
    page.all.pop()
    assert "보내기" in t.find_element("보내기")
    page.page_told = lambda: False  # a page with nothing at all: waited for once
    t._PAGE_S = 0.2
    t.list_elements()
    t0 = time.perf_counter()
    t.list_elements()
    assert time.perf_counter() - t0 < 0.15
    page.page_told, page.foreground_title = lambda: None, lambda: "다른 이름으로 저장"  # Chrome's save window has no page
    t._PAGE_S = 5
    t0 = time.perf_counter()
    t.list_elements()
    assert time.perf_counter() - t0 < 1


def test_a_chat_of_one_line_and_a_date(tmp_path):
    chat, day = Element("채팅", "Edit", (10, 10, 300, 90)), Element("날짜", "Edit", (10, 100, 300, 120))
    page = Page(chat, day)
    page.after_set = lambda e, text, before: "shown" if e is chat else "not"
    # the order an American Chrome shows; the largest number tells which is which
    page.parts = lambda e: [(Element(n, "Spinner", (0, 0, 9, 9)), m) for n, m in (("월", 12), ("일", 31), ("년", 275760), ("시", 12), ("분", 59), ("오전", 1))]
    t, ex = hands(tmp_path, page)
    assert t.type_into("채팅", "가는 중") == "typed into 채팅"
    assert [c[1]["text"] for c in ex.calls] == ["ctrl+a", "가는 중"]
    ex.calls.clear()
    assert t.type_into("날짜", "2026-12-31T21:05") == "typed into 날짜"
    assert [c[1]["text"] for c in ex.calls] == ["12", "31", "2026", "09", "05", "p"]
    assert "2026-12-31" in t.type_into("날짜", "내일")


def test_steps_wait_for_a_name(tmp_path):
    page = Page(Element("저장", "Button", (10, 10, 60, 30)))
    t, _ = hands(tmp_path, page)
    said = t.do_steps([{"action": "wait_until", "text": "저장"}, {"action": "press_element", "text": "저장"}])
    assert "appeared at" in said and "pressed 저장" in said
    said = t.do_steps([{"action": "wait_until", "text": "없음", "timeout": 0.5}, {"action": "press_element", "text": "저장"}])
    assert "were not done" in said


@pytest.mark.parametrize("name, app_id", [("Windows PowerShell", "ps"), ("7-Zip", "7z"), ("포토샵", "ph"), ("Photoshop", "ph"), ("Python 3.13", None)])
def test_versions_and_what_lies_beside_a_program(name, app_id):
    apps = programs({"Windows PowerShell 5.1": "ps", "Windows PowerShell ISE": "ise", "7-Zip File Manager": "7z", "7-Zip Help": "7h",
                     "Photoshop 2026": "ph", "Photoshop Express": "pe", "Python 3.13 (64-bit)": "a", "Python 3.13 (32-bit)": "b"})
    hit = apps.find(name)
    assert (hit and hit[1].rsplit("\\")[-1]) == app_id


def test_figma_and_canva_open_on_the_web_where_the_program_is_not(tmp_path):
    t, _ = hands(tmp_path, Page())
    went = []
    t._opener, t._apps = lambda url: went.append(url) or True, programs({"Notepad": "np"})
    assert "on the web" in t.open_app("피그마") and t.open_app("Canva").startswith("opened Canva")
    assert went == ["https://www.figma.com/files", "https://www.canva.com"]
    assert programs({"Figma": "fg"}).find("피그마")[1].endswith("fg")
    assert t.apps.asked("피그마 열어줘")[1].startswith("https:") and t.apps.asked("피그마로 배너 만들어줘") is None


@pytest.mark.parametrize("title, name", [
    ("배너 – Figma - Google Chrome", "Figma"), ("Excalidraw Whiteboard - Google Chrome", "Excalidraw"), ("회의 - Miro - Google Chrome", "Miro"),
    ("tldraw • very good free whiteboard - Google Chrome", "tldraw"), ("제목 없는 문서 - Google 문서 - Google Chrome", "Google Docs"),
    ("예산 - Google Sheets - Google Chrome", "Google Sheets"), ("발표 - Google Slides - Google Chrome", "Google Slides"),
    ("Miro 회의 후기 - 네이버 블로그 - Google Chrome", None)])
def test_editors_on_the_web_and_their_keys(title, name):
    from triple.workapps import which

    work = which(C, title)
    assert (work and work.name) == name and which(r"C:\\Windows\\notepad.exe", title) is None


def test_on_a_canvas_no_step_waits_for_something_to_come_up(tmp_path):
    page = Page()
    t, _ = hands(tmp_path, page)
    waits = []
    t.settle = lambda quick=False: waits.append(quick)
    draw = [{"action": "press_key", "keys": "r"}, {"action": "drag", "x0": 10, "y0": 10, "x1": 90, "y1": 90}, {"action": "press_key", "keys": "t"}]
    t.do_steps(draw)
    page.foreground_title = lambda: "배너 – Figma - Google Chrome"
    t.do_steps(draw)
    assert waits == [False, False, True, True]


def test_an_empty_note_says_its_own_name(tmp_path):
    page = Page(Element("메모", "Edit", (10, 10, 300, 90)), rich=("메모",))
    page.shown["메모"] = "메모"
    t, ex = hands(tmp_path, page)
    assert t.type_into("메모", "우유") == "typed into 메모" and [c[1]["text"] for c in ex.calls] == ["우유"]
    page.shown["메모"] = "우유"
    t.type_into("메모", "빵")
    assert [c[1]["text"] for c in ex.calls] == ["우유", "ctrl+a", "빵"]


# drop-down lists, and what a picture is sent with ----------------------------------------------------------
class ListUIA:
    """A page with a drop-down list: its choices are there only while it is open."""
    title, only_when_open = "주문 - Chrome", ("검정", "흰색", "흰색 (품절)")

    def __init__(self):
        self.open, self.taken = False, None
        self.box = Element("색상", "ComboBox", (100, 100, 300, 130), state="고르세요")

    def _all(self):
        return [self.box, *(Element(n, "ListItem", (100, 140 + 30 * i, 300, 165 + 30 * i)) for i, n in enumerate(self.only_when_open) if self.open)]

    def elements_in_foreground(self, *a, **k):
        return self._all()

    def find(self, text, *a, **k):
        return [e for e in self._all() if text.casefold() in e.name.casefold()]

    find_in_lists = lambda self, *a, **k: []  # noqa: E731
    only_chooses = lambda self, el: el.kind == "ComboBox"  # noqa: E731

    def invoke(self, el):
        if el.kind == "ListItem":
            self.taken, self.open = el.name, False
        else:
            self.open = not self.open
        return True

    def foreground_app(self):
        return ("C:\\chrome.exe", (0, 0, 1920, 1080))

    def foreground_title(self):
        return self.title


def test_a_choice_of_a_list_is_taken_by_its_name(desk):  # noqa: F811
    t, _, ex, _ = desk()
    t._uia = u = ListUIA()
    assert t.type_into("색상", "흰색") == "chose 흰색 in 색상" and u.taken == "흰색" and not u.open
    said = t.type_into("색상", "빨강")
    assert said.startswith("Error") and "검정, 흰색" in said and not u.open  # closed again, and Claude knows what there is
    assert ex.calls == []  # nothing typed, nothing clicked by its place


def test_names_come_with_what_is_in_the_fields(desk):  # noqa: F811
    t, uia, _, _ = desk(named("이메일", "Edit"), named("광고 받기", "CheckBox", rect=(0, 32, 100, 58)), named("가입", rect=(0, 60, 100, 90)))
    uia.elements[0].state, uia.elements[1].state, uia.elements[2].enabled = "kim@a.kr", "off", False
    uia.fields_out_of_sight = lambda: [named("주소", "Edit")]
    rows = t.names_in_front().splitlines()
    assert rows[0].startswith("이메일 (Edit) = 'kim@a.kr' at") and rows[1].startswith("광고 받기 (CheckBox) off at")
    assert rows[2:] == ["가입 (Button, greyed out) at (50, 75)", "Not in sight (type_into and press_element go there by themselves): 주소 (Edit)"], rows
