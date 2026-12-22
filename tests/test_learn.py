"""0.3.0: learn by being shown. Triple watches the user do a task once (clicks with the names of what was
clicked, typing, keys) and can do it again by name; nothing typed into a password field is kept."""
import pytest

from triple.learn import Skills, StepBuilder, replay


class El:
    def __init__(self, name, kind="Button", password=False, window="메모장"):
        self.name, self.kind, self.is_password, self.window = name, kind, password, window


def test_clicks_typing_and_keys_become_steps():
    b = StepBuilder()
    b.click(100, 200, El("새 메모", "Button"))
    for ch in "장보기":
        b.char(ch)
    b.key("enter")
    for ch in "우유":
        b.char(ch)
    b.key("ctrl+s")
    steps = b.finish()
    assert steps == [
        {"action": "click", "name": "새 메모", "kind": "Button", "window": "메모장", "x": 100, "y": 200},
        {"action": "type", "text": "장보기"},
        {"action": "key", "keys": "Return"},
        {"action": "type", "text": "우유"},
        {"action": "key", "keys": "ctrl+s"},
    ]


def test_backspace_edits_the_typing():
    b = StepBuilder()
    for ch in "메모장x":
        b.char(ch)
    b.key("backspace")
    assert b.finish() == [{"action": "type", "text": "메모장"}]


def test_nothing_typed_into_a_password_field_is_kept():
    b = StepBuilder()
    b.click(10, 10, El("비밀번호", "Edit", password=True))
    for ch in "hunter2":
        b.char(ch, password=True)
    b.key("enter")
    steps = b.finish()
    assert {"action": "type", "secret": True} in steps
    assert "hunter2" not in str(steps)


def test_what_looks_like_a_card_number_is_not_kept():
    b = StepBuilder()
    for ch in "4111 1111 1111 1111":
        b.char(ch)
    assert "4111" not in str(b.finish())


def test_skills_are_saved_listed_and_removed(tmp_path):
    s = Skills(tmp_path / "skills.json")
    s.save("주간 보고", [{"action": "key", "keys": "ctrl+n"}])
    assert [k["name"] for k in s.all()] == ["주간 보고"] and s.get("주간 보고")["steps"][0]["keys"] == "ctrl+n"
    assert s.remove("주간 보고") and s.get("주간 보고") is None


class Direct:
    def __init__(self, answers=None, at=None, front="메모장", places=None):
        self.calls, self.answers = [], answers or {}
        self.at, self.front, self.places = at, front, places or {}

    def what_is_at(self, x, y):
        return self.at

    def window_in_front(self):
        return self.front

    def place_of(self, name, kind=""):
        return self.places.get(name)

    def drag(self, *a):
        return self._a("drag", *a)

    def scroll(self, x, y, direction, amount):
        return self._a("scroll", x, y, direction, amount)

    def screen_to_shot(self, x, y):
        return x / 2, y / 2

    def _a(self, name, *a):
        self.calls.append((name, *a))
        return self.answers.get(name, "OK")

    def press_element(self, text):
        return self._a("press_element", text)

    def click(self, x, y, button="left", clicks=1):
        return self._a("click", x, y, *(() if (button, clicks) == ("left", 1) else (button, clicks)))

    def type_text(self, text):
        return self._a("type_text", text)

    def press_key(self, keys):
        return self._a("press_key", keys)

    def settle(self):
        self.calls.append(("settle",))


def test_replay_presses_by_name_types_and_keys():
    d = Direct(places={"새 메모": (100, 200)})
    out = replay([{"action": "click", "name": "새 메모", "kind": "Button", "x": 100, "y": 200},
                  {"action": "type", "text": "장보기"}, {"action": "key", "keys": "Return"}], d)
    assert [c for c in d.calls if c[0] != "settle"] == [
        ("press_element", "새 메모"), ("type_text", "장보기"), ("press_key", "Return")]
    assert "3/3" in out


STEP = {"action": "click", "name": "새 메모", "kind": "Button", "window": "메모장", "x": 100, "y": 200}


def test_replay_never_clicks_a_place_where_something_else_is_now():
    d = Direct(at=El("모두 삭제"))
    out = replay([STEP, {"action": "type", "text": "x"}], d, wait_s=0)
    assert d.calls == [] and "stopped at step 1/2" in out and "start=2" in out


def test_replay_clicks_the_place_when_the_same_thing_is_still_there():
    d = Direct({"press_element": "More than one matches"}, at=El("새 메모"))  # the recorded one of several
    assert "1/1" in replay([STEP], d, wait_s=0)
    assert ("click", 50.0, 100.0) in d.calls  # screen pixels to screenshot pixels


def test_replay_does_not_press_the_same_name_in_another_window():
    d = Direct(front="계산기", places={"새 메모": (5, 5)})
    out = replay([STEP], d, wait_s=0)
    assert d.calls == [] and "not in front" in out
    d = Direct(front="바탕 화면", at=El("새 메모"))  # seen at its place: that very one is clicked
    replay([STEP], d, wait_s=0)
    assert [c[0] for c in d.calls] == ["click", "settle"]


def test_replay_waits_for_a_menu_that_is_still_opening(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: d.places.update({"새 메모": (7, 8)}))
    d = Direct()
    assert "1/1" in replay([STEP], d)


def test_replay_goes_on_from_a_step():
    d = Direct()
    replay([{"action": "key", "keys": "a"}, {"action": "key", "keys": "b"}], d, start=2)
    assert ("press_key", "b") in d.calls and ("press_key", "a") not in d.calls


def test_replay_right_double_drag_and_scroll_follow_the_window():
    d = Direct(places={"새 메모": (300, 400)})  # the window moved by (200, 200)
    replay([STEP | {"button": "right"}, STEP | {"clicks": 2}, STEP | {"action": "drag", "x2": 120, "y2": 240}], d, wait_s=0)
    assert [c for c in d.calls if c[0] != "settle"] == [
        ("click", 150, 200, "right", 1), ("click", 150, 200, "left", 2), ("drag", 150, 200, 160, 220)]
    d = Direct(at=El("다른 줄"))
    replay([{"action": "scroll", "x": 10, "y": 20, "window": "메모장", "direction": "down", "amount": 4}], d, wait_s=0)
    assert ("scroll", 5, 10, "down", 4) in d.calls


def test_replay_stops_at_a_blocked_step_and_asks_for_secrets():
    d = Direct({"press_key": "Blocked by Triple's safety gate."})
    out = replay([{"action": "key", "keys": "super+l"}, {"action": "type", "text": "x"}], d)
    assert len([c for c in d.calls if c[0] != "settle"]) == 1 and "stopped" in out.lower()
    out = replay([{"action": "type", "secret": True}], Direct())
    assert "password" in out.lower()


# watching the user (the hooks call these) ---------------------------------------------------------------
from triple.learn import LiveRecorder  # noqa: E402


class UIA:
    """A desktop with a Notepad text field whose value the user changes."""

    def __init__(self):
        self.value = ""
        self.field = El("텍스트 편집기", "Edit", window="제목 없음 - 메모장")
        self.button = El("저장", "Button", window="제목 없음 - 메모장")

    def describe_at(self, x, y):
        return self.button if x > 500 else self.field

    def value_of(self, element):
        return self.value if element is self.field else None


def test_korean_typed_through_the_ime_is_read_from_the_field():
    uia = UIA()
    rec = LiveRecorder(uia)
    rec.on_click(100, 100)  # into the text field
    uia.value = "안녕하세요 트리플"  # the IME typed it: no characters reached the keyboard hook
    rec.on_key("enter")
    rec.on_click(600, 50)  # 저장
    steps = rec.finish()
    assert steps[0]["name"] == "텍스트 편집기"
    assert {"action": "type", "text": "안녕하세요 트리플"} in steps
    assert steps[-1]["name"] == "저장" and steps[-1]["window"] == "제목 없음 - 메모장"


def test_only_what_was_added_to_the_field_is_typed_again():
    uia = UIA()
    uia.value = "장보기:"
    rec = LiveRecorder(uia)
    rec.on_click(100, 100)
    uia.value = "장보기: 우유"
    rec.on_click(600, 50)
    assert {"action": "type", "text": " 우유"} in rec.finish()


def test_the_stop_keys_end_learning_and_are_not_a_step():
    ended = []
    rec = LiveRecorder(UIA(), on_stop=lambda: ended.append(1))
    rec.on_key("ctrl+alt+s")
    assert ended == [1] and rec.finish() == []


from triple.learn import key_event  # noqa: E402


def test_keys_from_the_hook_become_names_or_characters():
    assert key_event(char="a", vk=0x41, special=None, mods=set()) == ("char", "a")
    assert key_event(char="\x13", vk=0x53, special=None, mods={"ctrl"}) == ("key", "ctrl+s")  # Ctrl+S
    assert key_event(char="s", vk=0x53, special=None, mods={"ctrl", "alt"}) == ("key", "ctrl+alt+s")
    assert key_event(char=None, vk=None, special="enter", mods=set()) == ("key", "enter")
    assert key_event(char=None, vk=None, special="tab", mods={"shift"}) == ("key", "shift+tab")
    assert key_event(char="A", vk=0x41, special=None, mods={"shift"}) == ("char", "A")  # shift alone types
    assert key_event(char=None, vk=None, special="ctrl_l", mods={"ctrl"}) is None  # a modifier alone


def test_lines_typed_with_enter_are_one_text_read_from_the_field():
    """At the moment Enter is pressed the window has not taken the keys before it yet (found on Windows):
    the text is read once, when the user leaves the field, line breaks included."""
    uia = UIA()
    rec = LiveRecorder(uia)
    rec.on_click(100, 100)
    for ch in "learn":
        rec.on_char(ch)
    rec.on_key("enter")
    uia.value = "learned by watching\r\nsecond line"
    rec.on_click(600, 50)
    steps = rec.finish()
    assert steps[1] == {"action": "type", "text": "learned by watching\nsecond line"}
    assert steps[2]["name"] == "저장" and len(steps) == 3


def test_enter_in_a_one_line_field_stays_a_key_after_the_text():
    uia = UIA()
    rec = LiveRecorder(uia)
    rec.on_click(100, 100)
    rec.on_key("enter")  # search: Enter submits
    uia.value = "트리플"
    steps = rec.finish()
    assert steps[1:] == [{"action": "type", "text": "트리플"}, {"action": "key", "keys": "Return"}]


# 0.3.3 ---------------------------------------------------------------------------------------------------
def typed(before, after, *keys):
    uia = UIA()
    uia.value = before
    rec = LiveRecorder(uia)
    rec.on_click(100, 100)
    for k in keys:
        rec.on_key(k)
    uia.value = after
    rec.on_click(600, 50)
    return rec.finish()[1:-1]


def test_changing_a_text_is_not_typed_twice():
    assert typed("장보기", "오늘 장보기") == [{"action": "key", "keys": "ctrl+Home"}, {"action": "type", "text": "오늘 "}]
    assert typed("장보기", "장보기 우유") == [{"action": "key", "keys": "ctrl+End"}, {"action": "type", "text": " 우유"}]
    assert typed("old", "new", "ctrl+a") == [{"action": "key", "keys": "ctrl+a"}, {"action": "type", "text": "new"}]
    [edit] = typed("사과 배 귤", "사과 감 귤", "left", "backspace")
    assert (edit["action"], edit["text"], edit["removed"], edit["after"]) == ("edit", "감", "배", "사과 ")
    assert typed("같음", "같음", "left") == []


def test_replay_leaves_an_edit_in_the_middle_to_claude():
    d = Direct()
    out = replay([{"action": "edit", "text": "감", "removed": "배", "after": "사과 "}, {"action": "key", "keys": "Return"}], d)
    assert d.calls == [] and "'감'" in out and "start=2" in out


def test_a_paste_stays_a_paste_and_a_shortcut_comes_after_the_text():
    assert typed("", "어제 복사한 것", "ctrl+v") == [{"action": "key", "keys": "ctrl+v"}]
    uia = UIA()
    rec = LiveRecorder(uia)
    rec.on_click(100, 100)
    uia.value = "보고서"
    rec.on_key("ctrl+s")
    assert rec.finish()[1:] == [{"action": "type", "text": "보고서"}, {"action": "key", "keys": "ctrl+s"}]


class Login(UIA):
    focused = None

    def describe_focused(self):
        if isinstance(self.focused, Exception):
            raise self.focused
        return self.focused


@pytest.mark.parametrize("key", ["tab", "enter", None])
@pytest.mark.parametrize("target", [El("암호", "Edit", password=True), El("비밀번호", "Edit"), OSError("no answer")])
def test_a_password_reached_without_a_click_is_not_kept(key, target):
    if key == "enter" and isinstance(target, Exception):
        pytest.skip("Enter stays in the field the user clicked")
    uia = Login()
    rec = LiveRecorder(uia)
    rec.on_click(*((100, 100) if key else (600, 50)))  # the name field, or a button that opens a sign-in dialog
    if key:
        uia.value = "hong"
        rec.on_key(key)
    uia.focused = target
    for ch in "hunter2":
        rec.on_char(ch)
    steps = rec.finish()
    assert "hunter2" not in str(steps) and {"action": "type", "secret": True} in steps
    assert not key or {"action": "type", "text": "hong"} in steps


def test_korean_typed_after_tab_is_read_from_the_field_with_the_focus():
    uia = Login()
    rec = LiveRecorder(uia)
    uia.focused = uia.field
    rec.on_key("tab")
    rec.on_char("r")  # what the hook sees of Korean typing
    uia.value = "가"
    before = rec._field
    assert before is not None
    assert {"action": "type", "text": "가"} in rec.finish()


def test_right_double_click_drag_and_wheel_become_steps():
    rec = LiveRecorder(UIA())
    rec.on_click(600, 50, "right", at=1.0)
    rec.on_click(600, 80, "left", at=2.0)
    rec.on_click(601, 80, "left", at=2.2)
    rec.on_release(601, 80)
    rec.on_click(700, 80, "left", at=5.0)
    rec.on_release(760, 120)
    for _ in range(3):
        rec.on_scroll(700, 300, 0, -1)
    rec.on_scroll(700, 300, 0, 1)
    a, b, c, d, e = rec.finish()
    assert a["button"] == "right" and b["clicks"] == 2 and "clicks" not in c
    assert (c["action"], c["x"], c["x2"], c["y2"]) == ("drag", 700, 760, 120)
    assert (d["direction"], d["amount"], e["direction"]) == ("down", 3, "up") and "name" not in d


def test_triples_own_window_is_not_part_of_the_task():
    uia = UIA()
    uia.button.own = True
    rec = LiveRecorder(uia)
    rec.on_click(600, 50)
    assert rec.finish() == []


def test_the_windows_key_is_part_of_a_shortcut():
    assert key_event(char="r", vk=0x52, special=None, mods={"cmd"}) == ("key", "super+r")
