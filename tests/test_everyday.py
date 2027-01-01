"""2.7.2: what people say all day goes without Claude; what only sounds like it does not."""
from types import SimpleNamespace

import pytest
from test_fast_paths import desk  # noqa: F401
from test_v154 import Hand

from triple.config import Config
from triple.reflex import Reflex
from triple.uia import Element


class PC(Hand):
    def __init__(self, front="chrome.exe"):
        super().__init__()
        self.cfg, self.front = type("C", (), {"shortcuts": Config().shortcuts})(), front
        self.apps._use({"Chrome": "chrome", "KakaoTalk": "k", "PowerPoint": "p", "Excel": "e", "메모장": "n", "계산기": "c"})

    def _front_app(self):
        return self.front

    def _with_states(self):
        return []

    def _page_awaited(self): ...

    def _of_the_page(self, found):
        return found, []


def did(text, front="chrome.exe"):
    pc = PC(front)
    Reflex(pc, (0, 0), skills=lambda: type("S", (), {"all": lambda s: []})())(text)
    return pc.did


@pytest.mark.parametrize("text, want", [
    ("크롬 켜고 네이버 들어가줘", [("open_shortcut", "네이버", "크롬")]), ("크롬 열어서 유튜브 틀어줘", [("open_shortcut", "유튜브", "크롬")]),
    ("크롬에서 네이버 열고 날씨 검색해줘", [("search_web", "네이버", "날씨", "크롬")]), ("유튜브 들어가서 아이유 검색해줘", [("search_web", "유튜브", "아이유")]),
    ("메모장 켜서 오늘 할 일이라고 써줘", [("open_app", "메모장"), ("type_text", "오늘 할 일")]), ("네이버 지도 열어줘", [("open_app", "네이버지도")]),
    ("인스타 들어가줘", [("open_app", "인스타")]), ("파워포인트 띄워줘", [("open_app", "파워포인트")]), ("지메일 열어줘", [("open_shortcut", "지메일")]),
    ("무신사 들어가서 반팔 검색해줘", [("open_app", "무신사"), ("search_on_page", "반팔")]), ("나무위키에서 세종대왕을 검색해줘", [("open_app", "나무위키"), ("search_on_page", "세종대왕")]),
    ("창 닫아줘", [("close_program", "")]), ("이 창 닫아줘", [("close_program", "")]), ("크롬 꺼줘", [("close_program", "크롬")]), ("메모장 창 닫아줘", [("close_program", "메모장")]),
    ("탭 닫아줘", [("press_key", "ctrl+w", 1)]), ("붙여넣어줘", [("press_key", "ctrl+v", 1)]), ("찾기 창 열어줘", [("press_key", "ctrl+f", 1)]),
    ("왼쪽 반으로 붙여줘", [("press_key", "super+Left", 1)]), ("창 오른쪽으로 옮겨줘", [("press_key", "super+Right", 1)]), ("새 창 열어줘", [("press_key", "ctrl+n", 1)]),
    ("시크릿 창 열어줘", [("press_key", "ctrl+shift+n", 1)]), ("즐겨찾기에 추가해줘", [("press_key", "ctrl+d", 1)]), ("글자 좀 키워줘", [("press_key", "ctrl+equal", 1)]),
    ("조금 더 내려줘", [("scroll_front", "down", 5, (0, 0))]), ("위로 올려줘", [("scroll_front", "up", 5, (0, 0))]), ("내 문서 열어줘", [("open_folder", "내문서")]), ("크롬으로 창 바꿔줘", [("switch_window", "크롬")]),
])
def test_without_claude(text, want):
    assert [d for d in did(text) if d[0] != "settle"] == want


@pytest.mark.parametrize("text", [
    "다 꺼줘", "전부 닫아줘", "팝업 닫아줘", "크롬 끄지 마", "쇼핑몰 들어가서 신발 검색하고 제일 싼 거 담아줘", "크롬 켜고 끄는 방법 알려줘", "크롬 열고 싶어", "네이버 들어가서 로그인하는 법 좀 알려줘", "크롬 열고 뭐 했더라?", "메모장에 고양이라고 적어줘",
    "어제 산 거 검색해줘", "구글에서 비밀번호 hunter2 검색해줘", "네이버에서 비밀번호 hunter2 검색하고 결과 알려줘", "내려받기 해줘", "크롬 왜 꺼졌어?", "엑셀 저장하고 닫아줘", "이거 닫아줘", "그 창 닫아줘", "트리플 꺼줘", "왼쪽으로 가줘"])
def test_what_only_sounds_like_it(text):
    assert did(text) == []


@pytest.mark.parametrize("text, done, left", [
    ("유튜브에서 뉴진스 노래 검색하고 첫 번째 거 틀어줘", [("search_web", "유튜브", "뉴진스 노래")], "첫 번째 거 틀어줘"),
    ("쿠팡 들어가서 물티슈 검색해서 제일 싼 거 담아줘", [("search_web", "쿠팡", "물티슈")], "제일 싼 거 담아줘"),
    ("무신사에서 반팔 검색한 다음에 후기 많은 순으로 보여줘", [("open_app", "무신사"), ("search_on_page", "반팔")], "후기 많은 순으로 보여줘"),
    ("크롬 켜고 지메일 들어가서 안 읽은 메일 요약해줘", None, None), ("지메일 들어가서 안 읽은 메일 요약해줘", [("open_shortcut", "지메일")], "안 읽은 메일 요약해줘"),
    ("메모장 열고 가을에 대한 시 한 편 써줘", [("open_app", "메모장")], "가을에 대한 시 한 편 써줘")])
def test_the_beginning_is_done_and_the_rest_is_claudes(text, done, left):
    from triple.reflex import Handoff

    pc = PC()
    said = Reflex(pc, (0, 0), skills=lambda: type("S", (), {"all": lambda s: []})())(text)
    assert isinstance(said, Handoff)
    if done is not None:
        assert [d for d in pc.did if d[0] != "settle"] == done and f"Left for you: {left!r}" in said.note


def test_keys_of_a_browser_only_there():
    assert did("북마크 추가해줘", "explorer.exe") == []  # ctrl+d deletes in Explorer


@pytest.mark.parametrize("said, text", [("우유 사기", "우유 사기"), ("노트북이", "노트북"), ("오늘 할 일이", "오늘 할 일"), ("고양이", None), ("떡볶이", None), ("노트북", None), ("이", None)])
def test_the_words_before_rago(said, text):
    from triple.sentences import before_said

    assert before_said(said) == text


def test_an_address_is_what_was_typed(desk):  # noqa: F811
    t, uia, ex, _ = desk()
    uia.foreground_app = lambda: ("C:\\chrome.exe", (0, 0, 1920, 1080))
    t.press_key("ctrl+l")
    t.type_text("github.com\n")
    assert [(n, p.get("text")) for n, p in ex.calls][-4:] == [("key", "ctrl+l"), ("type", "github.com"), ("key", "Delete"), ("key", "Return")]
    ex.calls.clear()
    t.type_text("github.com")  # now into the page: nothing of it is taken away
    assert [(n, p.get("text")) for n, p in ex.calls] == [("type", "github.com")]


def test_what_a_small_window_says_is_told(desk):  # noqa: F811
    t, uia, _, _ = desk(Element("그림을 저장할 수 없습니다.", "Text", (10, 10, 300, 30)), Element("확인", "Button", (200, 60, 280, 90)))
    assert t.names_in_front().splitlines()[0] == "The window says: 그림을 저장할 수 없습니다."
    assert "The window says: 그림을 저장할 수 없습니다." in t.list_elements().splitlines()
    uia.elements += [Element(f"단추 {i}", "Button", (10, 100 + 30 * i, 90, 120 + 30 * i)) for i in range(8)]
    assert "The window says" not in t.names_in_front()  # a whole program: its picture and its names


def test_the_only_window_of_a_program_is_closed(desk, monkeypatch):  # noqa: F811
    from triple import apps

    open_, closed = {1: "매출.xlsx - Excel", 2: "제목 없음 - 메모장", 3: "할 일 - 메모장"}, []
    monkeypatch.setattr(apps, "visible_windows", lambda: dict(open_))
    monkeypatch.setattr(apps, "front_window", lambda: 1)
    monkeypatch.setattr(apps, "close_window", lambda h: (closed.append(h), open_.pop(h) if h == 1 else None))
    t, _, _, _ = desk()
    assert t.close_program("메모장").startswith("No one window to close: 2") and closed == []  # which of the two is for the user to say
    assert t.close_program("") == "closed '매출.xlsx - Excel'" and closed == [1]
    open_.pop(2)
    assert "still open" in t.close_program("메모장") and closed == [1, 3]  # it asks whether to save: the user's


def test_the_desktop_and_triple_itself_are_not_closed(desk, monkeypatch):  # noqa: F811
    from triple import apps

    closed = []
    monkeypatch.setattr(apps, "visible_windows", lambda: {1: "Program Manager", 2: "Triple"})
    monkeypatch.setattr(apps, "is_own", lambda h: h == 2)
    monkeypatch.setattr(apps, "close_window", closed.append)
    t, _, _, _ = desk()
    for front in (1, 2):
        monkeypatch.setattr(apps, "front_window", lambda f=front: f)
        assert t.close_program("").startswith("No one window") and closed == []


def test_a_search_in_any_site(desk):  # noqa: F811
    field = Element("검색어를 입력하세요", "Edit", (10, 10, 300, 40))
    t, uia, ex, _ = desk(field, Element("검색", "Button", (310, 10, 360, 40)))
    seen = []
    t.search_here = lambda f, words, button: seen.append((f.name, words, button.name)) or "OK"
    assert t.search_on_page("반팔") == "OK" and seen == [("검색어를 입력하세요", "반팔", "검색")]


def test_a_window_that_fills_in_its_own_words_meanwhile(desk):  # noqa: F811
    name, save = Element("File name:", "Edit", (10, 10, 300, 40)), Element("Save", "Button", (310, 10, 360, 40))
    t, uia, ex, _ = desk(name, save)
    holds, again = {"File name:": ""}, []
    uia.value_of = lambda e: holds.get(e.name)
    uia.set_value = lambda e, words: holds.update({e.name: words}) or True
    uia.of_a_page = lambda e: False
    t._type_there = lambda e, words, replace=False: again.append(words) or holds.update({e.name: words})
    t.type_into("File name", "C:\\a\\그림.png")
    holds["File name:"] = "Untitled.png"  # the save window was still coming up
    t.press_element("Save")
    assert again == ["C:\\a\\그림.png"] and holds["File name:"] == "C:\\a\\그림.png"
    t.type_into("File name", "1000")
    holds["File name:"] = "1,000"  # the same, as the program writes it
    t.press_element("Save")
    t.type_into("File name", "안녕")
    t.press_key("Return")
    holds["File name:"] = ""  # sent, and empty again: nothing of it comes back
    t.press_element("Save")
    assert again == ["C:\\a\\그림.png"]


@pytest.mark.parametrize("closing, front, name, opened", [
    (True, 2, "엣지", ""),  # the window in front was just closing, and what lay below it came up: nothing was opened yet
    (True, 3, "계산기", "계산기"), (False, 2, "메모", "할 일 - 메모"), (False, 1, "Word", "보고서 - Word")])
def test_what_comes_up_when_another_window_closes_is_not_the_program(monkeypatch, closing, front, name, opened):
    from triple import apps

    now, at = {1: "보고서 - Word", 2: "할 일 - 메모", 3: "계산기"}, [1]
    monkeypatch.setattr(apps, "visible_windows", lambda: dict(now))
    monkeypatch.setattr(apps, "front_window", lambda: at[0])
    monkeypatch.setattr(apps, "_minimized", lambda h: False)
    clock = [0.0]
    # apps' own clock: with time.sleep itself exchanged, a thread another test had left ran this one 676512 s on
    monkeypatch.setattr(apps, "time", SimpleNamespace(monotonic=lambda: clock[0], time=lambda: clock[0],
                                                      sleep=lambda s: clock.__setitem__(0, clock[0] + s)))

    def start(target):
        at[0] = front
        if closing:
            now.pop(1)
    assert apps.open_and_wait("x", timeout=3.0, start=start, name=name) == opened
    assert clock[0] < 1.2 or not opened
