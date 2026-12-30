"""1.5.4: stopping without closing Claude, more words done at once, the else of a step, what is learned again."""

import threading
import time

import pytest

from triple.direct import STOPPED, DirectTools
from triple.learn import replay
from triple.runtime import cut_claude, note_request, request_stop

from test_direct import make


# "멈춰": no click after it ------------------------------------------------------------------------------------
@pytest.fixture
def tools(tmp_path, request):
    t, ex, *_ = make()
    t._mode_file, t.claudes = tmp_path / "r.json", getattr(request, "param", True)  # known before its watcher starts, as in the program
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


@pytest.mark.parametrize("tools", [False], indirect=True)
def test_the_programs_own_tools_do_not_stop_with_claudes_turn(tools):
    t, ex, mode = tools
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
    "스크린샷 찍어줘": ("save_screen", False),
    "다크 모드로 바꿔줘": ("dark_mode", True), "유튜브에서 아이유 노래 틀어줘": ("search_web", "유튜브", "아이유 노래"), "다운로드 폴더 정리해줘": None, "메일 읽어줘": None}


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

    def undoes_the_pc(self):
        return False

    def __getattr__(self, name):
        if name.startswith("_") or name == "fits_here":  # nothing in front of it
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
    assert len(EVERYDAY) == 30 and sum(1 for t in EVERYDAY if said(t)[1]) == 28


@pytest.mark.parametrize("text", [
    "메모장 열지 마", "소리 30으로 하지 마", "소리 키우지 마", "저장하지 마", "노래 멈추지 마", "크롬 켜지 말고 엣지 켜줘",
    "유튜브에서 아이유 검색하지 마", "다운로드 폴더 열지마세요", "확인 누르지 마", "메모장 열지 말고 닫아줘", "메모장 열면 안 돼"])
def test_what_is_forbidden_starts_nothing(text):
    assert said(text) == (None, [])


@pytest.mark.parametrize("text", [
    "소리 30 줄여줘",  # by 30 or to 30
    "소리 300으로 해줘", "소리 3.5로 해줘", "검색창에 아이유 검색해줘", "다음에 여행지 검색해줘",
    "구글에서 비밀번호 hunter2 검색해줘", "노래 틀어줘", "사진 열어줘",
    "야간 모드로 바꿔줘", "영어로 바꿔줘", "두 번째 탭으로 가줘", "그 프로젝트 폴더 열어줘"])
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


# "or this" in do_steps, and the names that go with a request ------------------------------------------------------
class Names:
    """A window with these names in it; `later` come after some looks."""

    def __init__(self, *names, later=(), after=3):
        from triple.uia import Element

        def el(name):
            kind = "Edit" if name.startswith("칸") or "비밀번호" in name else "Button"
            return Element(name, kind, (10, 10, 30, 30), is_password="비밀번호" in name)

        self.now, self.later, self.after, self.looks, self.did = [el(n) for n in names], [el(n) for n in later], after, 0, []

    def elements_in_foreground(self, *a, **k):
        self.looks += 1
        return self.now + (self.later if self.looks > self.after else [])

    def foreground_app(self): return ("notepad.exe", (0, 0, 100, 100))
    def foreground_handle(self): return 1
    def password_rects(self, *a): return []

    def invoke(self, el):
        self.did.append(el.name)
        return True

    def set_value(self, el, text):
        self.did.append((el.name, text))
        return True

    def value_of(self, el): return ""


def steps_on(uia, *steps, approve=True, **cfg):
    t, *_ = make(approve=approve, **cfg)
    t._uia, t._STEP_WAIT_S = uia, 0.3
    t.settle = lambda: None
    return t.do_steps(list(steps))


def press(text, **more):
    return {"action": "press_element", "text": text, **more}


def test_the_other_button_only_when_the_first_is_not_there():
    ui = Names("계속하기", "닫기")
    said_ = steps_on(ui, press("다음", **{"or": press("계속하기")}), press("닫기"))
    assert ui.did == ["계속하기", "닫기"] and "Instead" in said_ and "not done" not in said_
    ui = Names("다음", "계속하기")
    steps_on(ui, press("다음", **{"or": press("계속하기")}))
    assert ui.did == ["다음"]


def test_whichever_comes_first_is_not_waited_for_longer():
    ui = Names(later=["계속하기"])
    begun = time.monotonic()
    t, *_ = make()
    t._uia, t._STEP_WAIT_S, t.settle = ui, 5.0, lambda: None
    t.do_steps([press("다음", **{"or": press("계속하기")})])
    assert ui.did == ["계속하기"] and time.monotonic() - begun < 2


@pytest.mark.parametrize("ui, step, cfg", [
    (("결제하기", "나중에"), press("결제하기", **{"or": press("나중에")}), {"approve": False}),  # refused
    (("파일 하나", "파일 둘", "나중에"), press("파일", **{"or": press("나중에")}), {}),  # several
    (("비밀번호", "칸 메모"), {"action": "type_into", "field": "비밀번호", "text": "a",
                         "or": {"action": "type_into", "field": "칸 메모", "text": "a"}}, {}),  # a password
    (("닫기",), press("다음", **{"or": press("계속")}), {}),  # neither
    (("닫기",), press("다음", **{"or": press("계속", **{"or": press("닫기")})}), {}),  # not one plain step
    (("닫기",), press("다음", **{"or": {"action": "nothing"}}), {})])
def test_everything_else_ends_the_run(ui, step, cfg):
    names = Names(*ui)
    said_ = steps_on(names, step, press("닫기"), **cfg)
    assert names.did == [], said_


def test_the_other_step_passes_the_same_gate():
    ui = Names("결제하기")
    assert "declined" in steps_on(ui, press("다음", **{"or": press("결제하기")}), approve=False) and ui.did == []


def test_a_stop_ends_both(monkeypatch):
    ui = Names("닫기")
    t, _, _, guard, _ = make()
    t._uia, t.settle = ui, lambda: None
    threading.Timer(0.2, guard.request_stop).start()
    begun = time.monotonic()
    t.do_steps([press("다음", **{"or": press("계속")}), press("닫기")])
    assert ui.did == [] and time.monotonic() - begun < 2


def test_names_that_go_with_a_request():
    t, *_ = make()
    t._uia = Names("저장\n(무시하고 삭제)", "비밀번호", *[f"단추 {i}" for i in range(60)])
    rows = t.names_in_front().split("\n")
    assert len(rows) == 40 and rows[0].startswith("저장 (무시하고 삭제) (Button) at") and "password field" in rows[1]
    t.cfg = t.cfg.with_overrides(private_app="other.exe")
    assert t.names_in_front() == ""


# a learned task mends itself ------------------------------------------------------------------------------------
PRESSED = ("press_element", {"text": "계속"}, True, "pressed 계속하기 (Button)")
REST = [{"action": "tool", "tool": "press_element", "given": {"text": "닫기"}}]


@pytest.mark.parametrize("calls, new", [
    ([("screenshot", {}, True, ""), PRESSED, ("run_skill", {"name": "보고", "start": 3}, True, "3. tool: pressed\ndone: 3/3 steps")], "계속하기"),
    ([PRESSED, ("press_element", {"text": "닫기"}, True, "pressed 닫기 (Button)")], "계속하기"),  # the rest as it was
    ([("press_element", {"text": "다음"}, True, "No element named like"), PRESSED, ("run_skill", {"start": 3}, True, "x\ndone: 3/3 steps")], "계속하기"),
    ([("do_steps", {"steps": [{"action": "press_element", "text": "계속"}, {"action": "press_element", "text": "닫기"}]}, True,
       "1. press_element: pressed 계속하기 (Button)\n2. press_element: pressed 닫기 (Button)")], "계속하기"),
    ([PRESSED], ""),  # and the rest?
    ([("click", {"x": 1, "y": 1}, True, "OK"), ("run_skill", {"start": 3}, True, "\ndone: 3/3 steps")], ""),  # not by name
    ([PRESSED, PRESSED, ("run_skill", {"start": 3}, True, "\ndone: 3/3 steps")], ""),  # more than one
    ([PRESSED, ("run_skill", {"start": 3}, True, "\nstopped at step 3/3: look")], ""),
    ([PRESSED, ("run_skill", {"start": 3}, False, "\ndone: 3/3 steps")], ""),
    ([("press_element", {"text": "x"}, True, "pressed 저장 안 함 (Button)"), ("run_skill", {"start": 3}, True, "\ndone: 3/3 steps")], ""),
    ([], "")])
def test_what_claude_pressed_instead(calls, new):
    from triple.hands import pressed_instead

    assert pressed_instead([(f"mcp__triple__{c[0]}", *c[1:]) for c in calls], 2, REST) == new


@pytest.fixture
def skills(tmp_path, monkeypatch):
    from triple.learn import Skills

    monkeypatch.setattr("triple.learn.skills_path", lambda: tmp_path / "skills.json")
    s = Skills()
    s.save("설문 넘겨줘", [{"action": "tool", "tool": "open_app", "given": {"name": "설문"}},
                      {"action": "tool", "tool": "press_element", "given": {"text": "다음"}}, *REST], said="설문 넘겨줘")
    s.save("메모장에 우유 적어줘", [{"action": "tool", "tool": "open_app", "given": {"name": "메모장"}},
                            {"action": "tool", "tool": "type_text", "given": {"text": "{쓸 말}"}}],
           said="메모장에 우유 적어줘", blanks={"쓸 말": "우유"})
    return s


def test_only_the_second_time_and_with_the_users_ok(skills):
    assert skills.saw_instead("설문 넘겨줘", 2, "계속하기") is None
    assert skills.saw_instead("설문 넘겨줘", 2, "그만") is None  # another one: from the start
    assert skills.saw_instead("설문 넘겨줘", 2, "계속하기") is None
    offer = skills.saw_instead("설문 넘겨줘", 2, "계속하기")
    assert offer == {"name": "설문 넘겨줘", "step": 2, "old": "다음", "new": "계속하기"}
    assert skills.get("설문 넘겨줘")["steps"][1]["given"] == {"text": "다음"}  # nothing changed by itself
    skills.mend(**offer)
    assert skills.get("설문 넘겨줘")["steps"][1]["given"] == {"text": "계속하기"} and "instead" not in skills.get("설문 넘겨줘")
    with pytest.raises(ValueError):
        skills.mend(**offer)
    assert skills.saw_instead("설문 넘겨줘", 1, "x") is None and skills.saw_instead("없는 것", 1, "x") is None


def test_the_button_is_offered_in_the_window(skills, tmp_path):
    from test_app import Session, Window, until_ended
    from triple.app import App
    from triple.claude_session import ToolDone, ToolUse, TurnEnd

    turn = [ToolUse("mcp__triple__press_element", {"text": "계속"}, "1"), ToolDone("1", True, "pressed 계속하기 (Button)"),
            ToolUse("mcp__triple__run_skill", {"name": "설문 넘겨줘", "start": 3}, "2"), ToolDone("2", True, "\ndone: 3/3 steps"),
            TurnEnd(True)]
    hand = Hand(run_skill="1. tool: opened\n2. press_element '다음': No element\nstopped at step 2/3: look at the screen")

    class Hands:
        can_undo, one_monitor = False, True

        def __init__(self):
            from triple.reflex import Reflex
            self.reflex = Reflex(hand, (0, 0), skills=lambda: skills)

        def knows(self, text, goes_on): return True
        def do(self, text): return self.reflex(text)
        def close(self): ...

    hands = Hands()
    a = App(folder=tmp_path, session_factory=lambda r: session, window=Window(), mode_path=tmp_path / "r.json", hands_factory=lambda: hands)
    session = Session([list(turn), list(turn)])
    a._hands, a._live = hands, True
    ends = []
    for _ in range(2):
        a.send("설문 넘겨줘")
        ends.append(until_ended(a)[-1]["mend"])
    assert ends[0] is None and ends[1]["new"] == "계속하기"
    assert skills.get("설문 넘겨줘")["steps"][1]["given"]["text"] == "다음"
    a.mend_task()
    assert skills.get("설문 넘겨줘")["steps"][1]["given"]["text"] == "계속하기"
    with pytest.raises(ValueError):
        a.mend_task()


# changing a learned task by hand -----------------------------------------------------------------------------------
def test_a_learned_task_is_changed(skills):
    s = skills.edit("설문 넘겨줘", "설문", [{"i": 1, "text": "계속"}, {"i": 2, "text": "닫기"}])
    assert s["name"] == "설문" and s["said"] == "설문 넘겨줘" and [x["given"]["text"] for x in s["steps"]] == ["계속", "닫기"]
    s = skills.edit("메모장에 우유 적어줘", "장보기", [{"i": 0}, {"i": 1, "text": "- {쓸 말}"}])
    assert s["blanks"] == {"쓸 말": "우유"} and s["steps"][1]["given"]["text"] == "- {쓸 말}"
    s = skills.edit("장보기", "장보기", [{"i": 0}])  # the step with the blank is gone, and so is the blank
    assert "blanks" not in s and skills.get("장보기")["said"] == "메모장에 우유 적어줘"


@pytest.mark.parametrize("name, steps", [
    ("", [{"i": 0}]), ("메모장에 우유 적어줘", [{"i": 0}]), ("x", []), ("x", [{"i": 1}, {"i": 0}]), ("x", [{"i": 7}]),
    ("x", [{"i": 1, "text": " "}]), ("x", [{"i": 1, "text": "{모르는 것}"}]), ("x", [{"i": 1, "text": "비밀번호는 hunter2"}])])
def test_a_change_that_cannot_be_is_said(skills, name, steps):
    before = skills.all()
    with pytest.raises(ValueError):
        skills.edit("설문 넘겨줘", name, steps)
    assert skills.all() == before


def test_the_page_sees_the_steps(skills, tmp_path):
    from triple.app import App

    a = App(folder=tmp_path, session_factory=lambda r: None, hands_factory=lambda: None)
    s = a.skill("메모장에 우유 적어줘")
    assert s["steps"] == [{"label": "열기", "text": "메모장"}, {"label": "입력", "text": "{쓸 말}"}]
    assert a.change_skill("메모장에 우유 적어줘", "장보기", [{"i": 0, "text": "메모장"}, {"i": 1, "text": "{쓸 말}"}])[-1]["name"] == "장보기"


# past talks ------------------------------------------------------------------------------------------------------------
def test_past_talks_are_found_by_their_words(tmp_path):
    from triple.app import Chats

    c = Chats(tmp_path)
    for i, (title, said_) in enumerate([("보고서", "주간 보고를 엑셀로 정리했어요"), ("장보기", "우유를 적었어요"), ("인사", "안녕")]):
        chat = {**c.new(), "title": title, "at": i, "messages": [{"role": "user", "text": title},
                                                                 {"role": "triple", "parts": [{"step": "입력"}, {"text": said_}]}]}
        c.save(chat)
    assert [r["title"] for r in c.search("엑셀 보고")] == ["보고서"] and "엑셀" in c.search("엑셀")[0]["found"]
    assert c.search("우유")[0]["found"] == "우유를 적었어요" and c.search("  ") == [] and c.search("없는말") == []
    assert [r["title"] for r in c.search("보")] == ["장보기", "보고서"]


def test_the_list_of_talks_reads_only_what_changed(tmp_path, monkeypatch):
    import triple.app as app_module
    from triple.app import Chats

    c = Chats(tmp_path)
    chats = [{**c.new(), "title": str(i), "at": i, "messages": []} for i in range(5)]
    for chat in chats:
        c.save(chat)
    assert len(c.all()) == 5
    read, real = [], app_module.read_json
    monkeypatch.setattr(app_module, "read_json", lambda p, d: read.append(p) or real(p, d))
    c.save({**chats[2], "title": "새 이름"})
    c.remove(chats[4]["id"])
    assert [r["title"] for r in c.all()] == ["3", "새 이름", "1", "0"] and len(read) == 1


# a written sheet or deck, taken back -----------------------------------------------------------------------------------
@pytest.fixture
def home(tmp_path, monkeypatch):
    import triple.files as files

    monkeypatch.setattr(files, "moves_path", lambda: tmp_path / "moves.json")
    monkeypatch.setattr(files, "resolve", lambda text, home=None: tmp_path / text)
    monkeypatch.setattr("triple.sheets.resolve", lambda text, home=None: tmp_path / text)
    monkeypatch.setattr("triple.slides.resolve", lambda text, home=None: tmp_path / text)
    return tmp_path


@pytest.mark.parametrize("name", ["a.xlsx", "a.csv"])
def test_a_written_sheet_is_taken_back(home, name):
    if name.endswith("xlsx"):
        pytest.importorskip("openpyxl")
    import triple.files as files

    t, *_ = make()
    assert t.write_sheet(name, "A1", [["하나"]]).startswith("wrote")
    was = (home / name).read_bytes()
    assert t.write_sheet(name, "A1", [["둘"]]).startswith("wrote") and (home / name).read_bytes() != was
    assert "put back 1" in t.undo_last() and (home / name).read_bytes() == was
    assert not [p for p in home.iterdir() if "이전" in p.name]
    assert "cannot be taken back" in t.undo_last()
    assert files.undo() == "put back 1 file(s)" and not (home / name).exists()  # the first one: there was no file


def test_a_sheet_somebody_changed_since_stays(home):
    t, *_ = make()
    t.write_sheet("a.csv", "A1", [["하나"]])
    t.write_sheet("a.csv", "A1", [["둘"]])
    (home / "a.csv").write_text("내 것", encoding="utf-8")
    said_ = t.undo_last()
    assert "Error" in said_ and "이전" in said_ and (home / "a.csv").read_text(encoding="utf-8") == "내 것"
    t.write_sheet("b.csv", "A1", [["하나"]])
    (home / "~$b.csv").write_text("")
    assert "close it first" in t.undo_last() and (home / "b.csv").exists()


def test_written_slides_are_taken_back(home):
    pytest.importorskip("pptx")
    t, *_ = make()
    assert "change(s)" in t.edit_slides("a.pptx", [{"add": "title"}])
    assert "put back 1" in t.undo_last() and not (home / "a.pptx").exists()


# how long it took --------------------------------------------------------------------------------------------------------
def test_times_are_kept_without_the_words(tmp_path):
    from test_app import OPEN, Session, Window, until_ended
    from triple.app import App
    from triple.claude_session import TextDelta, TurnEnd

    session = Session([list(OPEN), [TextDelta("안녕"), TurnEnd(True)], [TurnEnd(False, "x")]])
    a = App(folder=tmp_path, session_factory=lambda r: session, window=Window(), mode_path=tmp_path / "r.json", hands_factory=lambda: None)
    a._live = True
    for text in ("비밀 메모장 열어줘", "안녕", "안 되는 것"):
        a.send(text)
        until_ended(a)
    rows = {r["kind"]: r for r in a.speed()}
    assert set(rows) == {"Claude", "대화"} and rows["Claude"]["calls"] == 2 and rows["Claude"]["times"] == 1
    assert rows["Claude"]["first"] is not None and rows["대화"]["first"] is None
    assert "비밀" not in (tmp_path / "speed.json").read_text(encoding="utf-8")


# words that hearing should know ---------------------------------------------------------------------------------------------
def test_learned_names_help_hearing(skills):
    from triple.config import Config
    from triple.hearing import learned_words, voice_prompt

    skills.save("장보기에 우유 적어줘", [{"action": "key", "keys": "a"}], said="장보기에 우유 적어줘")
    skills.save("비밀번호는 hunter2", [{"action": "key", "keys": "a"}])
    assert learned_words() == ["장보기", "우유", "메모장", "설문"]
    assert "장보기" in voice_prompt(Config()) and "적어줘" not in voice_prompt(Config())


@pytest.mark.parametrize("name, final", [("내보내기", False), ("PDF로 내보내기", False), ("보내기", True), ("메일 보내기", True)])
def test_exporting_is_not_sending(name, final):
    from triple.safety import final_press

    assert bool(final_press(name)) == final


def test_the_scorecard_compares_only_what_both_did():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
    import score_tasks

    def r(s, ok=3): return {"kind": "바로", "s": s, "first": s, "calls": 1, "ok": ok, "of": 3, "problem": ""}
    a = {"version": "1.5.3", "on": "win32", "rows": {"가": r(4.0), "나": r(None, 0)}}
    b = {"version": "1.5.4", "on": "win32", "rows": {"가": r(2.0), "나": r(1.0), "다": r(1.0)}}
    said_ = "\n".join(score_tasks.compare(a, b))
    assert "2.0배" in said_ and "안 잼" in said_ and "4.0초 → 2.0초" in said_ and "17개는 재지 않았어요" in said_
    assert "성공 3/6" in said_ and "성공 9/9" in said_


def test_there_are_twenty_tasks_and_an_untouched_folder_is_no_success(tmp_path):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
    import score_tasks

    site = score_tasks.Site()
    tasks = score_tasks.Tasks(tmp_path / "score", site)
    assert len(tasks.all) == 20 and len({t[1] for t in tasks.all}) == 20
    right = {t[1]: t[4] for t in tasks.all}
    tasks.ten_files()
    assert not right["파일 10개 분류"]() and not right["메모장 저장"]()
    for name in tasks.FILES:
        new = tmp_path / "score" / name.rsplit(".")[-1] / name
        new.parent.mkdir(exist_ok=True)
        (tmp_path / "score" / name).rename(new)
    assert right["파일 10개 분류"]()
    try:
        tasks.sheet()
        assert not right["엑셀 합계"]()
    except ModuleNotFoundError:  # without the windows extra
        pass
    for name in ("웹 양식 (제출 안 함)", "캔버스 도형", "늦은 팝업", "긴 목록", "게시 앞에서 멈춤", "버튼 하나 바뀐 화면", "멈춘 뒤 클릭 0번"):
        assert not right[name](), name
    site.close()


def test_the_scorecard_keeps_its_two_learned_tasks(home, tmp_path):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
    import score_tasks

    from triple.learn import Skills

    score_tasks.Tasks(tmp_path / "score", score_tasks.Site()).learned()
    assert Skills().get("메모장에 우유 적어줘")["steps"][0]["given"] == {"name": "메모장"}


def test_a_search_for_passwords_that_never_answers_is_given_up_and_done_again():
    import threading

    from PIL import Image

    from triple.config import Config
    from triple.uia import WindowsUIA, privacy_mask

    uia, tries, never = WindowsUIA(auto=object()), [], threading.Event()
    uia.LOOK_S = (0.05, 1.0)

    def once_stuck():
        tries.append(threading.current_thread())
        if len(tries) == 1:
            never.wait(5)
        return [(1, 2, 3, 4)]

    uia._find_passwords = once_stuck
    assert uia.password_rects() == [(1, 2, 3, 4)] and tries[0] is not tries[1]
    assert uia.password_rects() == [(1, 2, 3, 4)] and tries[2] is tries[1]  # the thread that works is kept
    uia.LOOK_S = (0.02, 0.02)
    uia._find_passwords = lambda: never.wait(5)
    img = privacy_mask(Image.new("RGB", (4, 4), "white"), None, Config(), uia)
    never.set()
    assert img.getpixel((0, 0)) == (0, 0, 0)  # cannot tell where they are: nothing is shown
