"""A wait for what the last picture shows already does not run to its end."""
import time

import pytest

from test_uia import FakeUIA, tools
from triple.uia import Element


class Screen:
    def __init__(self, *frames):
        self.frames = list(frames)

    def signature(self):
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]


def waited(tmp_path, frames, seconds, shown):
    t, _ = tools(tmp_path, FakeUIA())
    t.rt.screen = Screen(*frames)
    began = time.monotonic()
    return t.wait_for_change(seconds, shown), time.monotonic() - began


def test_what_the_picture_shows_already_is_not_waited_for(tmp_path):
    said, s = waited(tmp_path, [b"a"], 5, b"a")
    assert "already" in said and s < 1.5


def test_what_came_since_the_picture_is_told_at_once(tmp_path):
    said, s = waited(tmp_path, [b"b"], 60, b"a")
    assert "has changed" in said and s < 1


@pytest.mark.parametrize("shown", [None, b"a"])
def test_a_change_that_comes_is_seen(tmp_path, shown):
    said, s = waited(tmp_path, [b"a", b"a", b"a", b"a", b"b"], 5, shown)
    assert "changed and settled" in said and s < 1.5


def test_a_wait_without_a_picture_goes_on_to_its_end(tmp_path):
    said, s = waited(tmp_path, [b"a"], 1.4, None)
    assert "nothing changed in 1" in said and s >= 1.3


class Rich(FakeUIA):
    """A field of a page that takes keys only; `loses`: so many times the end of the text does not arrive."""

    def __init__(self, loses):
        super().__init__([Element("본문", "Edit", (10, 10, 90, 40))])
        self.loses, self.text, self.typed = loses, "", 0

    def only_typed(self, el):
        return True

    def focus(self, el):
        return True

    def value_of(self, el):
        return self.text


@pytest.mark.parametrize("loses, said, typed", [(0, "typed into 본문", 1), (1, "typed into 본문", 2), (9, "Error: 본문 took only part", 2)])
def test_text_that_arrives_in_part_is_typed_again(tmp_path, loses, said, typed):
    page = Rich(loses)
    t, ex = tools(tmp_path, page)
    t._patience = 0.1

    def run(name, params):
        if name == "type":
            page.typed += 1
            page.text = params["text"] if page.typed > loses else params["text"][:5]
        return "OK"

    ex.run = run
    assert t.type_into("본문", "안녕하세요 반가워요").startswith(said) and page.typed == typed


class Blinks(FakeUIA):
    """A page that names nothing at the first look(s)."""

    def __init__(self, elements, looks):
        super().__init__(elements)
        self.looks = looks

    def set_value(self, el, text):
        return True

    def elements_in_foreground(self, *a, **k):
        self.looks -= 1
        return [] if self.looks >= 0 else super().elements_in_foreground(*a, **k)


def test_there_is_none_is_said_only_after_a_second_look(tmp_path, monkeypatch):
    from triple.uia import Element

    there = [Element("찾아보기", "Button", (0, 0, 90, 30)), Element("검색어", "Edit", (0, 40, 90, 70))]
    t, _ = tools(tmp_path, Blinks(there, 1))
    assert t.press_element("찾아보기").startswith("pressed")
    t, _ = tools(tmp_path, Blinks(there, 1))
    assert "No element" not in t.find_element("찾아보기")
    t, _ = tools(tmp_path, Blinks(there, 1))
    assert not t.type_into("검색어", "노래").startswith("No field")
    t, _ = tools(tmp_path, Blinks(there, 6))  # a page in a browser that is being built anew
    monkeypatch.setattr(t, "_front_app", lambda: "chrome.exe")
    assert t.press_element("찾아보기").startswith("pressed")
    t, _ = tools(tmp_path, FakeUIA(there))
    assert t.press_element("없는 단추").startswith("No element")
