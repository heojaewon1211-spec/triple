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
    def __init__(self, answers=None):
        self.calls, self.answers = [], answers or {}

    def screen_to_shot(self, x, y):
        return x / 2, y / 2

    def _a(self, name, *a):
        self.calls.append((name, *a))
        return self.answers.get(name, "OK")

    def press_element(self, text):
        return self._a("press_element", text)

    def click(self, x, y):
        return self._a("click", x, y)

    def type_text(self, text):
        return self._a("type_text", text)

    def press_key(self, keys):
        return self._a("press_key", keys)

    def settle(self):
        self.calls.append(("settle",))


def test_replay_presses_by_name_types_and_keys():
    d = Direct()
    out = replay([{"action": "click", "name": "새 메모", "kind": "Button", "x": 100, "y": 200},
                  {"action": "type", "text": "장보기"}, {"action": "key", "keys": "Return"}], d)
    assert [c for c in d.calls if c[0] != "settle"] == [
        ("press_element", "새 메모"), ("type_text", "장보기"), ("press_key", "Return")]
    assert "3/3" in out


def test_replay_clicks_the_place_when_the_name_is_not_found():
    d = Direct({"press_element": "No element named like '새 메모' in the window in front."})
    replay([{"action": "click", "name": "새 메모", "kind": "Button", "x": 100, "y": 200}], d)
    assert ("click", 50.0, 100.0) in d.calls  # screen pixels to screenshot pixels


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
