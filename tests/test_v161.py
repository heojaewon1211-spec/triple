"""1.6.1: more is done without Claude."""
from types import SimpleNamespace as Bag

import pytest

from triple.direct import DirectTools
from triple.reflex import Handoff, Reflex
from triple.sentences import understand

from test_app import PretendHands, make  # noqa: F401 - a fixture


@pytest.mark.parametrize("text, steps", [
    ("화면에서 시작을 누르고, 나오는 창에서 알겠어요를 눌러줘", [("press", "시작"), ("press", "알겠어요")]),
    ("적용을 눌러줘. 안내 창이 나오면 나중에를 누르고, 안 나오면 그냥 넘어가. 그다음 처음으로를 눌러줘",
     [("press", "적용"), ("maybe", "나중에", "처음으로"), ("press", "처음으로")]),
    ("적용 눌러줘 창이 뜨면 닫기 누르고 저장 눌러줘", [("press", "적용"), ("maybe", "닫기", "저장"), ("press", "저장")]),
    ("보기 탭의 격자를 켜줘", [("tab", "보기"), ("press", "격자 켜기")]),
    ("이름은 김하나, 전화는 010-1234 적어줘", [("fill", "이름", "김하나"), ("fill", "전화", "010-1234")]),
    ("이름은 김하나, 도시는 서울로 적어줘. 제출은 하지 마", [("fill", "이름", "김하나"), ("fill", "도시", "서울")]),
    ("이 화면의 마법사를 끝까지 넘겨줘", [("through",)]),
])
def test_understood(text, steps):
    assert understand(text) == steps


@pytest.mark.parametrize("text", [
    "로그인 누르지 말고 가입 눌러줘", "두 번째 상품 눌러줘", "제일 싼 상품 눌러줘", "메일 답장 쓰고 저장 눌러줘", "그거 눌러줘",
    "메모장에 우유 적어줘", "이름은 김하나, 메모는 고양이라고 적어줘", "이름은 김하나, 메모는 회의를 적어줘", "날짜는 오늘, 이름은 김하나 적어줘",
    "이름은 김하나이고, 메모는 회의 적어줘", "저장 눌러줘. 그리고 메일 보내줘", "안내 창이 나오면 닫기 눌러줘", "저장 눌러도 돼?",
    "이 화면의 공지를 한 줄로 요약해줘", "엄마한테 갔다고 하고 저장 눌러줘", "이름은 김하나, 이름은 김둘 적어줘"])
def test_not_certain_is_claudes(text):
    assert understand(text) is None


class Screen:
    """Pages of buttons; a press goes to the page it leads to."""

    def __init__(self, pages, at="1"):
        self.pages, self.at, self.pressed, self.typed = pages, at, [], {}

    def elements_in_foreground(self, *a, **k):
        return [Bag(name=n, kind=k, center=(5, 5), rect=(0, 0, 9, 9), hidden=False, is_password=False, to=to, handle=None)
                for n, k, to in self.pages[self.at]]

    def invoke(self, el):
        self.pressed.append(el.name)
        self.at = el.to or self.at
        return True

    def set_value(self, el, text):
        self.typed[el.name] = text
        return True


def tools(screen, monkeypatch):
    from triple.config import Config
    from triple.safety import SafetyGate

    guard = Bag(stop_count=0, reset=lambda: None)
    nothing = lambda *a, **k: None  # noqa: E731
    parts = dict(cfg=Config(private_app=True), uia=screen, rt=Bag(guard=guard, overlay=Bag(mark=nothing)), apps=Bag(asked=nothing),
                 appmap=Bag(pressed=nothing), gate=SafetyGate(Config().max_type_chars), _read=lambda s, t: [],
                 mode=lambda s: "drive", _stopped=lambda s: False, settle=nothing, _wait_then_stopped=lambda *a: False,
                 new_request=nothing, _stay_behind=lambda s, act: act(), asks_to_save=lambda s: False, _until_changed=nothing)
    d = object.__new__(type("Tools", (DirectTools,), {**parts, "_undo": None, "_undo_next": None, "_depth": Bag(n=1)}))
    monkeypatch.setattr(d, "_matches", lambda text, deep=True: [
        e for e in screen.elements_in_foreground() if text.casefold() in e.name.casefold()])
    return d


def go(screen, monkeypatch, text):
    return Reflex(tools(screen, monkeypatch), (0, 0), skills=lambda: Bag(all=lambda: []))(text)


def test_a_wizard_to_its_end(monkeypatch):
    s = Screen({"1": [("다음 >", "Button", "2"), ("취소", "Button", None)], "2": [("계속하기", "Button", "3")],
                "3": [("마침", "Button", "4")], "4": [("닫기", "Button", None)]})
    assert go(s, monkeypatch, "마법사를 끝까지 넘겨줘") == "끝까지 넘기기" and s.pressed == ["다음 >", "계속하기", "마침"]


def test_it_stops_where_something_is_to_be_chosen(monkeypatch):
    s = Screen({"1": [("다음", "Button", "2")], "2": [("약관에 동의", "CheckBox", None), ("다음", "Button", "3")], "3": []})
    done = go(s, monkeypatch, "마법사를 끝까지 넘겨줘")
    assert isinstance(done, Handoff) and "약관에 동의" in done and s.pressed == ["다음"]


def test_it_stops_when_the_page_stays(monkeypatch):
    s = Screen({"1": [("다음", "Button", None)]})
    assert isinstance(go(s, monkeypatch, "다음을 끝까지 눌러줘"), Handoff) and s.pressed == ["다음"]


def test_two_ways_on_are_claudes(monkeypatch):
    s = Screen({"1": [("다음", "Button", "2"), ("계속 구경하기", "Button", "2")]})
    assert go(s, monkeypatch, "마법사를 끝까지 넘겨줘") is None and s.pressed == []


@pytest.mark.parametrize("comes", [True, False])
def test_a_window_that_may_come(monkeypatch, comes):
    s = Screen({"1": [("적용", "Button", "2" if comes else "3")], "2": [("나중에", "Button", "3")], "3": [("처음으로", "Button", "4")], "4": []})
    go(s, monkeypatch, "적용을 눌러줘. 창이 나오면 나중에를 누르고, 안 나오면 넘어가. 그다음 처음으로를 눌러줘")
    assert s.pressed == (["적용", "나중에", "처음으로"] if comes else ["적용", "처음으로"])


def test_nothing_is_written_when_a_field_is_not_there(monkeypatch):
    fields = [("이름", "Edit", None), ("전화", "Edit", None)]
    s = Screen({"1": fields})
    assert go(s, monkeypatch, "이름은 김하나, 메모는 회의 적어줘") is None and s.typed == {}
    go(s, monkeypatch, "이름은 김하나, 전화는 010-1234 적어줘")
    assert s.typed == {"이름": "김하나", "전화": "010-1234"}


def test_words_before_the_name(monkeypatch):
    s = Screen({"1": [("맞춤법", "Button", None)]})
    assert go(s, monkeypatch, "화면에서 맞춤법 버튼 눌러줘") == "맞춤법 누름" and s.pressed == ["맞춤법"]


STEPS = [{"action": "tool", "tool": "press_element", "given": {"text": "격자"}}]


@pytest.fixture
def after(make, tmp_path, monkeypatch):  # noqa: F811
    from triple.learn import Skills

    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    a = make(hands=PretendHands())
    a._live = True

    def ask(words, button="격자"):
        a._after(words, True, [["mcp__triple__press_element", {"text": button}, True, f"pressed {button} (Button)"]], "했어요.")
        return [s["said"] for s in Skills().all()]
    return a, ask


def test_twice_the_same_is_kept(after):
    a, ask = after
    assert ask("격자 켜줘") == [] and ask("격자 켜줘") == ["격자 켜줘"] and a._keepable is None


def _list(word, field="할 일"):
    return [["mcp__triple__open_app", {"name": "메모장"}, True, "opened 메모장"], ["mcp__triple__type_into", {"field": field, "text": word}, True, "typed into"]]


def test_twice_with_other_words_is_kept_for_all_words(after):
    from triple.learn import Skills, fill

    a, _ = after
    a._after("장보기에 우유 적어줘", True, _list("우유"), "적었어요.")
    assert Skills().all() == []
    a._after("장보기에 계란 적어줘", True, _list("계란"), "적었어요.")
    kept = Skills().all()
    assert [(s["said"], s["blanks"]) for s in kept] == [("장보기에 우유 적어줘", {"쓸 말": "우유"})]
    assert fill(kept[0], {"쓸 말": "두부"})[1]["given"] == {"field": "할 일", "text": "두부"}


@pytest.mark.parametrize("words, calls", [("장보기에 계란 적어줘", _list("계란", "메모")), ("장보기에 계란 적어줘", _list("달걀")), ("일기에 계란 적어줘", _list("계란")),
                                          ("장보기에 계란 적고 저장해줘", _list("계란"))])
def test_another_way_or_other_words_around_it_is_not(after, words, calls):
    from triple.learn import Skills

    a, _ = after
    a._after("장보기에 우유 적어줘", True, _list("우유"), "적었어요.")
    a._after(words, True, calls, "적었어요.")
    assert Skills().all() == []


@pytest.mark.parametrize("words", ["메일 보내줘", "사진 전부 옮겨줘"])
def test_what_needs_care_is_not_kept_by_itself(after, words):
    _, ask = after
    ask(words)
    assert ask(words) == []


def test_done_another_way_or_turned_off_is_not_kept(after):
    a, ask = after
    ask("격자 켜줘")
    assert ask("격자 켜줘", "눈금") == []
    a._cfg = lambda cfg=a._cfg().with_overrides(keep_repeated=False): cfg
    assert ask("격자 켜줘", "눈금") == []
