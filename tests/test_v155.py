"""1.5.5: a task ends with its last step, without one more answer from Claude, when nothing speaks against it."""

import asyncio

import pytest
from test_app import Session, make, until_ended  # noqa: F401 - make is a fixture

from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd
from triple.hands import STILL, TOLD, TOLD_STILL, last_words, steps_to_keep, surely_done

PRESSED = "1. press_element: pressed 저장 (Button)"


@pytest.mark.parametrize("raw,count,new,came_up,over", [
    (PRESSED, 1, set(), False, True),
    (PRESSED, 1, {"저장했어요"}, False, True),
    (PRESSED, 1, {"이름을 입력하세요"}, False, False),  # a complaint
    (PRESSED, 1, {"정말 바꿀까요?", "확인", "취소"}, False, False),  # a question
    (PRESSED, 1, {"Something went wrong: error 5"}, True, False),
    (PRESSED, 2, set(), False, False),  # a step is missing
    ("1. press_element: No element named like '저장' in the window in front.", 1, set(), False, False),
    ("1. press_element: No element named like 'a'. Instead:\n2. press_element: pressed b (Button)", 2, set(), False, False),
    ("1. type_into: typed into 이름\n2. type_into: typed into 메모", 2, set(), False, True),
    ("1. type_into: typed into 이름\n2. press_element: Error: 저장 cannot be pressed", 2, set(), False, False),
    ("1. click: OK", 1, set(), False, False),  # what is at the point is not known
    ("1. click: OK", 1, {"환영합니다"}, True, True),
    ("1. click: OK\n2. press_element: pressed 저장 (Button)", 2, set(), False, False),
    ("1. press_key: OK", 1, set(), False, False),
    ("1. open_app: opened 메모장: '제목 없음' is in front", 1, {"확인", "취소"}, False, True),
    ("1. open_app: started 메모장; its window has not come yet", 1, set(), False, False),
    ("1. set_volume: the volume is 30 (it was 10)", 1, set(), False, True),
    ("1. press_element: The user declined: 결제", 1, set(), False, False),
    ("", 0, set(), True, False)])
def test_when_a_task_is_surely_done(raw, count, new, came_up, over):
    assert surely_done(raw, count, new, came_up) is over


def test_a_click_that_led_to_the_named_button_was_right():
    raw = "1. click: OK\n2. press_element: pressed 격자 켜기 (Button)"
    assert surely_done(raw, 2, set(), False, led_there=True) and not surely_done(raw, 2, set(), False)
    assert not surely_done("1. press_element: pressed a (Button)\n2. click: OK", 2, set(), False, led_there=True)


def test_the_last_words():
    assert last_words("x\n" + TOLD, " 눌렀어요. ") == "눌렀어요."
    assert last_words("x\n" + TOLD_STILL, "눌렀어요.") == "눌렀어요. " + STILL
    assert last_words("x", "눌렀어요.") == last_words("x\n" + TOLD, "") == ""
    assert last_words(TOLD + " in a page", "눌렀어요.") == ""


def turn(answer, **given):
    return [TextDelta("누를게요."), ToolUse("mcp__triple__press_element", {"text": "저장", **given}, "t1"),
            ToolDone("t1", True, answer), TextDelta("다시 봤어요."), TurnEnd(True, "")]


def test_the_turn_ends_with_the_step(make, tmp_path):
    a = make(turn(PRESSED + "\n" + TOLD, say_after="저장을 눌렀어요."), [TextDelta("네."), TurnEnd(True, "네.")])
    a.set_mode(True)
    r = a.send("화면에서 저장 버튼 눌러 놔")
    seen = until_ended(a)
    said = "".join(e["text"] for e in seen if e["type"] == "text")
    assert said == "누를게요.\n\n저장을 눌렀어요." and a.sessions[0].cut.is_set()
    assert a._keepable[1] == [{"action": "tool", "tool": "press_element", "given": {"text": "저장"}}]
    a.send("고마워", r["chat"])
    until_ended(a)
    assert "it was done, the user did not stop you" in a.sessions[0].sent[1]


def test_else_claude_goes_on(make):
    a = make(turn(PRESSED, say_after="저장을 눌렀어요."))
    a.set_mode(True)
    a.send("화면에서 저장 버튼 눌러 놔")
    said = "".join(e["text"] for e in until_ended(a) if e["type"] == "text")
    assert "다시 봤어요." in said and "저장을 눌렀어요." not in said and not a.sessions[0].cut.is_set()
    assert a._keepable[1][0]["given"] == {"text": "저장"}


# the tools' side -------------------------------------------------------------------------------------------------
class Uia:
    def __init__(self, comes):
        self.names, self.comes, self.pressed = ["저장"], comes, 0

    def elements_in_foreground(self, *a, **k):
        from triple.uia import Element

        return [Element(n, "Button" if n in ("저장", "확인", "취소") else "Text", (10, 10, 60, 30)) for n in self.names]

    def invoke(self, el):
        self.names, self.pressed = [*self.names, *self.comes], self.pressed + 1
        return True

    def foreground_app(self):
        return "notepad.exe", (0, 0, 100, 100)

    def foreground_handle(self):
        return 1


def press(monkeypatch, comes=(), in_window=True, live=True, changes=True, steps=None, **given):
    from PIL import Image

    from test_core import RecordingOverlay
    from triple.config import Config
    from triple.direct import Runtime
    from triple.guard import Guard
    from triple.mcp_server import create_server

    monkeypatch.setenv("TRIPLE_APP", "1" if in_window else "")
    uia = Uia(list(comes))

    class Scr:
        from triple.screen import Geometry

        geometry = Geometry(0, 0, 100, 100, 1.0)

        def screenshot(self):
            return Image.new("RGB", (100, 100), "black" if changes and uia.pressed else "white")

    class Exec:
        def run(self, name, params):
            return "OK"

    server = create_server(Config(live=live, action_settle_ms=0, confirm_seconds=0), runtime_factory=lambda c: None,
                           direct_factory=lambda c: Runtime(Scr(), Exec(), RecordingOverlay(), Guard()))
    direct = server._triple_direct
    direct._uia, direct._may_see = uia, lambda: True
    tool, what = ("do_steps", {"steps": steps}) if steps else ("press_element", {"text": "저장"})
    res = asyncio.run(server.call_tool(tool, {**what, **given}))
    blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
    return uia, [getattr(b, "text", None) or "" for b in blocks]


def test_a_pressed_button_ends_the_turn_without_a_picture(monkeypatch):
    uia, said = press(monkeypatch, ["저장했어요"], say_after="저장을 눌렀어요.")
    assert uia.pressed == 1 and len(said) == 1 and last_words(said[0], "눌렀어요.") == "눌렀어요."


def test_nothing_changed_is_said_too(monkeypatch):
    _, said = press(monkeypatch, changes=False, say_after="저장을 눌렀어요.")
    assert last_words(said[0], "눌렀어요.") == "눌렀어요. " + STILL


@pytest.mark.parametrize("more", [dict(comes=["정말요?", "확인", "취소"]), dict(comes=["이름을 입력하세요"]),
                                  dict(comes=["저장 안 함"]), dict(live=False), dict(say_after=" ")])
def test_otherwise_claude_sees_what_came(monkeypatch, more):
    uia, said = press(monkeypatch, **{"say_after": "저장을 눌렀어요.", **more})
    assert not last_words(said[0], "눌렀어요.")
    if more.get("live", True):
        assert len(said) == 2  # the words and the picture
        assert ("확인 (Button)" in said[0]) == ("확인" in more.get("comes", []))


def test_an_expected_word_proves_it_only_when_it_is_new(monkeypatch):
    step = [{"action": "click", "x": 5, "y": 5}, {"action": "press_element", "text": "저장", "expect": "끝났어요"}]
    _, said = press(monkeypatch, ["끝났어요"], steps=step, say_after="저장했어요.")
    assert last_words(said[0], "저장했어요.") == "저장했어요."
    step[1]["expect"] = "저장"  # the button itself
    _, said = press(monkeypatch, ["끝났어요"], steps=step, say_after="저장했어요.")
    assert not last_words(said[0], "저장했어요.")


def test_only_triples_own_window_offers_it(monkeypatch):
    from triple.config import Config
    from triple.mcp_server import create_server

    for value, there in (("1", True), ("", False)):
        monkeypatch.setenv("TRIPLE_APP", value)
        tools = {t.name: t for t in asyncio.run(create_server(Config(), task_tools=False).list_tools())}
        for name in ("do_steps", "press_element"):
            t = tools[name]
            schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None)
            assert ("say_after" in schema["properties"]) is there is ("say_after" in t.description)
