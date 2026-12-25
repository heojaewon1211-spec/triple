"""1.5.4: stopping without closing Claude, more words done at once, the else of a step, what is learned again."""

import time

import pytest

from triple.direct import STOPPED, DirectTools
from triple.learn import replay
from triple.runtime import cut_claude, note_request, request_stop

from test_direct import make


# "멈춰": no click after it ------------------------------------------------------------------------------------
@pytest.fixture
def tools(tmp_path):
    t, ex, *_ = make()
    t._mode_file, t.claudes = tmp_path / "r.json", True
    t.settle = lambda: None
    t.rt
    yield t, ex, tmp_path / "r.json"
    t.close()


@pytest.mark.parametrize("stop", [cut_claude, request_stop])
@pytest.mark.parametrize("asked_again", [False, True])  # by voice the next request comes in the same breath
@pytest.mark.parametrize("way", ["do_steps", "skill"])
def test_no_click_after_a_stop(tools, stop, asked_again, way):
    t, ex, mode = tools
    real = ex.run

    def run(name, params):
        real(name, params)
        if len(ex.calls) == 2:
            stop(mode)
            if asked_again:
                note_request(mode)
        return "OK"

    ex.run = run
    if way == "do_steps":
        said = t.do_steps([{"action": "press_key", "keys": k} for k in "abcde"])
    else:
        said = replay([{"action": "tool", "tool": "press_key", "given": {"keys": k}} for k in "abcde"], t)
    assert len(ex.calls) == 2 and STOPPED in said
    time.sleep(0.25)  # the watcher has looked at the file as well
    if not asked_again:
        assert t.click(1, 1) == STOPPED
        note_request(mode)
    assert t.click(1, 1) == "OK" and len(ex.calls) == 3


def test_the_programs_own_tools_do_not_stop_with_claudes_turn(tools):
    t, ex, mode = tools
    t.claudes = False
    cut_claude(mode)
    assert t.click(1, 1) == "OK"


def test_the_mcp_server_follows_claudes_turn():
    from triple.config import Config
    from triple.mcp_server import create_server

    assert create_server(Config())._triple_direct.claudes and not DirectTools(Config()).claudes


# more words done at once ----------------------------------------------------------------------------------------
EVERYDAY = {  # thirty things people say to a PC; None: Claude's, and it should stay so
    "메모장 열어줘": ("open_app", "메모장"), "크롬 켜줘": ("open_app", "크롬"), "계산기 실행해줘": ("open_app", "계산기"),
    "유튜브에서 아이유 검색해줘": ("search_web", "유튜브", "아이유"),
    "네이버에서 오늘 날씨를 검색해줘": ("search_web", "네이버", "오늘 날씨"),
    "구글에 파이썬 설치 방법 검색해줘": ("search_web", "구글", "파이썬 설치 방법"),
    "새 탭에서 비행기 표 검색해줘": ("search_web", "구글", "비행기 표"),
    "다운로드 폴더 열어줘": ("open_folder", "다운로드"), "문서 폴더 좀 열어줘": ("open_folder", "문서"),
    "휴지통 열어줘": ("open_folder", "휴지통"), "크롬으로 바꿔줘": ("switch_window", "크롬"),
    "창 바꿔줘": ("press_key", "alt+Tab", 1), "카톡으로 가줘": ("switch_window", "카톡"),
    "소리 30으로 해줘": ("set_volume", 30), "볼륨 50%로 맞춰줘": ("set_volume", 50),
    "소리 좀 줄여줘": ("press_key", "audiovolumedown", 5), "노래 멈춰줘": ("play_music", False),
    "다음 곡 틀어줘": ("press_key", "nexttrack", 1), "방금 닫은 탭 다시 열어줘": ("press_key", "ctrl+shift+t", 1),
    "되돌려줘": ("press_key", "ctrl+z", 1), "저장해줘": ("press_key", "ctrl+s", 1),
    "창 최소화해줘": ("press_key", "super+Down", 2), "전체 화면으로 해줘": ("press_key", "F11", 1),
    "맨 아래로 내려줘": ("press_key", "ctrl+End", 1), "인쇄해줘": ("press_key", "ctrl+p", 1),
    "스크린샷 찍어줘": ("press_key", "super+shift+s", 1),
    "다크 모드로 바꿔줘": None, "유튜브에서 아이유 노래 틀어줘": None, "다운로드 폴더 정리해줘": None, "메일 읽어줘": None}


class Hand:
    def __init__(self, saving=False, **answers):
        from triple.apps import Apps

        self.did, self.saving, self.answers = [], saving, answers
        self.cfg = type("C", (), {"shortcuts": {}})()
        self.apps = Apps(path="/nowhere", scan=dict)
        self.apps._use({"Chrome": "chrome"})
        self.rt = type("R", (), {"guard": type("G", (), {"stop_count": 0, "reset": lambda s: None})()})()

    def settle(self): ...
    def new_request(self): ...
    def _focus_now(self): ...

    def asks_to_save(self):
        return self.saving

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a, **k: self.did.append((name, *a)) or self.answers.get(name, "OK")


def said(text, **more):
    from triple.reflex import Reflex

    hand = Hand(**more)
    return Reflex(hand, (0, 0), skills=lambda: type("S", (), {"all": lambda s: []})())(text), hand.did


@pytest.mark.parametrize("text", EVERYDAY)
def test_everyday_words(text):
    want, (label, did) = EVERYDAY[text], said(text)
    assert did == ([want] if want else []) and (label is None) == (want is None)


def test_most_of_them_need_no_claude():
    assert len(EVERYDAY) == 30 and sum(1 for t in EVERYDAY if said(t)[1]) == 26


@pytest.mark.parametrize("text", [
    "메모장 열지 마", "소리 30으로 하지 마", "소리 키우지 마", "저장하지 마", "노래 멈추지 마", "크롬 켜지 말고 엣지 켜줘",
    "유튜브에서 아이유 검색하지 마", "다운로드 폴더 열지마세요", "확인 누르지 마", "메모장 열지 말고 닫아줘", "메모장 열면 안 돼"])
def test_what_is_forbidden_starts_nothing(text):
    assert said(text) == (None, [])


@pytest.mark.parametrize("text", [
    "소리 30 줄여줘",  # by 30 or to 30
    "소리 300으로 해줘", "소리 3.5로 해줘", "아이유 검색해줘", "검색창에 아이유 검색해줘", "다음에 여행지 검색해줘",
    "유튜브에서 아이유 검색하고 첫 번째 틀어줘", "구글에서 비밀번호 hunter2 검색해줘", "노래 틀어줘", "사진 열어줘",
    "다크 모드로 바꿔줘", "영어로 바꿔줘", "두 번째 탭으로 가줘", "프로젝트 폴더 열어줘"])
def test_what_is_not_certain_is_claudes(text):
    assert said(text) == (None, [])


def test_the_last_letter_of_a_search_stays():
    from triple.instant import search_in

    assert [search_in(f"네이버에서 {w} 검색해줘")[1] for w in ("가을", "여름을", "아이유를", "을지로", "\"봄 노래\"", "마을을")] == [
        "가을", "여름", "아이유", "을지로", "봄 노래", "마을"]


def test_a_window_that_asks_to_save_is_not_answered():
    for text in ("저장 안 함 눌러줘", "Don't save 눌러줘"):
        assert said(text)[1] == []
    assert said("확인 눌러줘", saving=True) == (None, []) and said("확인 눌러줘")[1] == [("press_element", "확인")]
    assert said("파일 눌러줘", saving=True)[1] == [("press_element", "파일")]


def test_a_window_that_is_not_there_is_claudes():
    assert said("집으로 가줘", switch_window="No window of '집' is open.")[0] is None


def test_the_window_of_a_program_not_a_page_about_it(monkeypatch):
    import triple.apps as apps

    monkeypatch.setattr(apps, "visible_windows", lambda: {1: "크롬 쓰는 법 - 메모장", 2: "둘 - Google Chrome", 3: "셋 - Google Chrome"})
    assert [apps.window_called(n) for n in ("크롬", "메모장", "엣지")] == [2, 1, 0]


def test_a_search_opens_in_the_users_browser_and_only_really_when_live(tmp_path):
    for live in (True, False):
        opened = []
        t, *_ = make(live=live)
        t._opener = opened.append
        said_ = t.search_web("유튜브", "아이유 & 밤편지")
        assert opened == (["https://www.youtube.com/results?search_query=%EC%95%84%EC%9D%B4%EC%9C%A0+%26+%EB%B0%A4%ED%8E%B8%EC%A7%80"]
                          if live else []) and said_.startswith("opened" if live else "Dry run")
        assert t.search_web("evil.example", "x").startswith("No search")


def test_the_volume_and_back(monkeypatch):
    import triple.sound as sound

    now = [40]
    monkeypatch.setattr(sound, "set_volume", lambda p: now.append(p) or now[-2])
    t, *_ = make()
    assert t.set_volume(30).startswith("the volume is 30 (it was 40)") and now[-1] == 30
    assert ": OK" in t.undo_last() and now[-1] == 40
    assert t.set_volume(101).startswith("Error")


# "좀" is how it is asked, not what is typed --------------------------------------------------------------------
@pytest.mark.parametrize("kept, words, now, value", [
    ("메모장에 우유 적어줘", "우유", "메모장에 계란 좀 적어줘", "계란"),
    ("메모장에 우유를 적어줘", "우유", "메모장에 계란을 좀 적어줘", "계란"),
    ("메모장에 우유 좀 적어줘", "우유", "메모장에 계란 적어줘", "계란"),
    ("메모장에 우유 좀 적어줘", "우유", "메모장에 계란 좀 적어줘", "계란"),
    ("메모장에 우유 적어줘", "우유", "메모장에 계란 하나 적어줘", "계란 하나"),
    ("메모장에 우유 적어줘", "우유", "메모장에 계란 하나 좀 적어줘", "계란 하나"),
    ("메모장에 우유 적어줘", "우유", "메모장에 좀약 적어줘", "좀약"),
    ("메모장에 우유 적어줘", "우유", "메모장에 좀 적어줘", None)])
def test_a_softening_word_is_not_typed(kept, words, now, value):
    from triple.hands import words_for

    assert words_for(kept, {"쓸 말": words}, now) == (value and {"쓸 말": value})
