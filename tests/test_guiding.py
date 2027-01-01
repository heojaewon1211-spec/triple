"""2.10.0: shown how, one step at a time: Triple points, the user presses, the next step comes (triple/guiding.py)."""
import threading
import time
from types import SimpleNamespace as NS

import pytest
from test_app import make, until_ended  # noqa: F401 - a fixture
from test_fast_paths import E, desk  # noqa: F401 - a fixture

from triple import guiding
from triple.claude_session import TextDelta, ToolUse, TurnEnd
from triple.direct import STOPPED
from triple.guard import Guard
from triple.runtime import read_mode


@pytest.mark.parametrize("said", ["엑셀에서 표 만드는 법 알려줘", "사진 첨부하는 방법을 가르쳐줘", "어디 눌러야 해?", "이제 뭘 눌러야 돼?", "내가 할게 안내해줘", "직접 해볼 테니까 알려줘", "안내 모드로 해줘", "따라 할 수 있게 보여줘",
                                  "프린터 설정하는 방법 좀 차근차근 알려줘", "트리플, 어디를 클릭해야 하는지 알려줘", "와이파이 어떻게 켜는지 알려줘", "가리켜 줘"])
def test_wants_to_be_shown(said):
    assert guiding.wanted(said)


@pytest.mark.parametrize("said", ["메모장 열어줘", "보내는 방법 알려주고 바로 보내줘", "날씨 알려줘", "저장 버튼 눌러줘", "안내 방송 틀어줘", "내가 할게", "이 메일 보여줘", "방법이 없네", "김민수에게 어디인지 알려줘라고 보내줘"])
def test_wants_it_done(said):
    assert not guiding.wanted(said)


def test_words_in_the_middle_of_it():
    assert all(guiding.goes_on(w) for w in ("눌렀어", "응 했어요", "다음은?", "다음은 뭐야?", "안 보여", "없는데요", "어디 있어?"))
    assert not any(guiding.goes_on(w) for w in ("메모장 열어줘", "그냥 네가 해줘", "다음 탭 눌러줘", "저장해줘"))


# waiting for the press ----------------------------------------------------------------------------------
BUTTON = (100, 100, 200, 130)


def wait(guard, after=None, **more):
    drawn = []
    if after:
        threading.Timer(0.08, after).start()
    given = {"where": lambda: BUTTON, "title": lambda: "앱", "wait_s": 1.0, "tick": 0.005, **more}
    return guiding.wait_for_the_user(guard, drawn.append, **given), drawn


def test_the_press_in_the_box_ends_it_and_one_beside_it_does_not():
    g = Guard()
    (how, beside), drawn = wait(g, lambda: (g.on_press(500, 500, False), g.on_press(150, 115, False)))
    assert (how, beside) == ("pressed", 1) and drawn == [BUTTON]
    assert wait(g, wait_s=0.1)[0] == ("late", 0)  # the press before it began is not one


def test_what_triple_presses_itself_is_not_the_user():
    g = Guard()
    assert wait(g, lambda: g.on_press(150, 115, True), wait_s=0.3)[0] == ("late", 0)
    g.mark_injected()
    g.on_press(150, 115)
    assert not g.presses


def test_another_window_a_button_that_went_and_a_stop():
    g, title, here = Guard(), ["앱"], [BUTTON]
    assert wait(g, lambda: title.__setitem__(0, "다른 창"), title=lambda: title[0])[0][0] == "changed"
    assert wait(g, where=lambda: None)[0][0] == "gone"
    assert wait(g, g.request_stop, stopped=lambda: g.stopped)[0][0] == "stopped"
    assert here


def test_a_button_that_moves_is_followed(monkeypatch):
    monkeypatch.setattr(guiding, "_AGAIN_S", 0.03)
    g, at = Guard(), [BUTTON]
    (how, _), drawn = wait(g, lambda: (at.__setitem__(0, (300, 300, 400, 330)), time.sleep(0.1), g.on_press(350, 315, False)), where=lambda: at[0])
    assert how == "pressed" and drawn[-1] == (300, 300, 400, 330)
    assert wait(g, lambda: at.__setitem__(0, None), where=lambda: at[0])[0][0] == "gone"


def test_a_field_is_done_when_it_was_left_or_nothing_more_is_typed(monkeypatch):
    monkeypatch.setattr(guiding, "_QUIET_S", 0.2)
    g, text, inside = Guard(), [""], [False]

    def types():
        g.on_press(150, 115, False)
        inside[0] = True
        for c in "김민수":
            text[0] += c
            time.sleep(0.05)
    field = {"value": lambda: text[0], "focused": lambda: inside[0], "wait_s": 3.0}
    begun = time.monotonic()
    assert wait(g, types, **field)[0][0] == "filled" and text[0] == "김민수" and time.monotonic() - begun > 0.3
    text[0], inside[0] = "", True
    assert wait(g, lambda: (text.__setitem__(0, "a"), inside.__setitem__(0, False)), **field)[0][0] == "filled"
    inside[0] = True
    assert wait(g, lambda: inside.__setitem__(0, False), **{**field, "value": lambda: None})[0][0] == "left"  # a password: what it is nobody asks


# the tool ------------------------------------------------------------------------------------------------
@pytest.fixture
def shown(desk):  # noqa: F811
    t, uia, ex, ov = desk(E("보내기", "Button", (100, 100, 200, 130)), E("제목", "Edit", (0, 200, 300, 230)), E("암호", "Edit", (0, 300, 300, 330), is_password=True))
    t.mode = lambda: "guide"
    ov.boxes, ov.gone = [], []
    ov.box = lambda *a: ov.boxes.append(a)
    ov.unbox = lambda: ov.gone.append(True)
    return NS(t=t, uia=uia, ex=ex, ov=ov, g=t.rt.guard)


def test_a_button_is_shown_and_the_users_own_press_ends_it(shown):
    threading.Timer(0.1, lambda: shown.g.on_press(150, 115, False)).start()
    said = shown.t.show_step("보내기", "여기를 눌러 보내요", wait_s=3)
    assert said == "OK, the user pressed '보내기': go on with the next step."
    assert shown.ov.boxes[0][:5] == (100, 100, 200, 130, "누르면 바로 보내기 · 여기를 눌러 보내요") and shown.ov.gone and not shown.ex.calls and not shown.uia.invoked


@pytest.mark.parametrize("name, note, beside", [("결제하기", "다음으로 넘어가요", "누르면 바로 결제 · 다음으로 넘어가요"), ("삭제", "", "누르면 바로 삭제 · 여기를 눌러 주세요"), ("다음", "여기요", "여기요"),
                                                ("결제하기", "여기서 결제돼요", "여기서 결제돼요")])
def test_what_a_press_would_do_stands_beside_it_whatever_the_note_says(desk, name, note, beside):  # noqa: F811
    t, uia, ex, ov = desk(E(name, "Button", (100, 100, 200, 130)))  # no card comes when it is the user who presses
    t.mode, ov.boxes = lambda: "guide", []
    ov.box, ov.unbox = lambda *a: ov.boxes.append(a), lambda: None
    t.show_step(name, note, wait_s=1)
    assert ov.boxes[0][4] == beside


def test_nothing_is_shown_where_nobody_sees_it(shown):
    for did in (shown.t.show_step(x=5000, y=10, wait_s=1), shown.t.annotate(5000, 10, "여기"), shown.t.highlight(0, 0, 9000, 10), shown.t.arrow(-500, 0, 10, 10)):
        assert did.startswith("Error:") and "outside the picture" in did
    assert not shown.ov.boxes


def test_what_cannot_be_shown_is_said(shown):
    shown.t._read = lambda want=None: []
    assert shown.t.show_step("없는 것", wait_s=1).startswith("Error: nothing named") and shown.t.show_step().startswith("Error: what is to be shown")
    assert shown.t.show_step("보내기", wait_s=1).startswith("Not yet")
    shown.g.request_stop()
    assert shown.t.show_step("보내기", wait_s=1) == STOPPED


def test_by_its_place_where_it_has_no_name(shown):
    threading.Timer(0.1, lambda: shown.g.on_press(*shown.t.rt.screen.geometry.to_screen(700, 500), False)).start()
    assert shown.t.show_step(x=700, y=500, wait_s=3).startswith("OK, the user pressed it")


def test_a_password_is_never_read(shown):
    shown.uia.value_of = lambda el: (_ for _ in ()).throw(AssertionError("read")) if el.is_password else ""
    shown.uia.focused = shown.uia.elements[2]
    threading.Timer(0.3, lambda: setattr(shown.uia, "focused", shown.uia.elements[0])).start()
    said = shown.t.show_step("암호", wait_s=3)
    assert said.startswith("OK, the user was in '암호'") and "theirs to know" in said


def test_in_guide_mode_nothing_else_acts(shown):
    assert shown.t.click(10, 10).startswith("Guide mode") and "show_step" in shown.t.click(10, 10) and not shown.ex.calls


# the window ----------------------------------------------------------------------------------------------
def test_a_turn_in_which_they_are_shown_presses_nothing(make, tmp_path):  # noqa: F811
    modes = []

    class Hands:
        one_monitor, can_undo = True, False

        def knows(self, *a, **k):
            raise AssertionError("asked to do it")

        def __getattr__(self, name):
            return lambda *a, **k: ""
    a = make([ToolUse("mcp__triple__show_step", {"text": "보내기"}), TextDelta("다 됐어요."), TurnEnd(True)], [TextDelta("여기예요."), TurnEnd(True)], [TextDelta("네."), TurnEnd(True)], hands=Hands())
    real = a._talk
    a._talk = lambda *args: modes.append(read_mode(tmp_path / "runtime.json")) or real(*args)
    a.set_mode(True)
    for said in ("메일 보내는 방법 알려줘", "다음은?"):
        a.send(said)
        ended = until_ended(a)[-1]
        assert not ended["problem"], ended
    assert modes == ["guide", "guide"] and "show_step" in a.sessions[0].sent[0]
    a._hands = None
    a.send("그냥 네가 보내줘")
    until_ended(a)
    assert modes[-1] == "drive" and "show_step" not in a.sessions[0].sent[2]
