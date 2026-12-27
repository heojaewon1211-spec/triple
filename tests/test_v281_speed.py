"""2.8.1: what an action spends beside the action itself."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace as NS

import pytest

from triple.actions import Executor
from triple.config import Config
from triple.screen import Geometry
from triple.uia import Element, WindowsUIA

from test_fast_paths import desk  # noqa: F401


# keys one after the other ---------------------------------------------------------------------------------
def settles(t, *steps) -> int:
    waited = []
    t.settle = lambda **k: waited.append(k)
    said = t.do_steps([{"action": "press_key", "keys": s} if isinstance(s, str) else s for s in steps])
    assert "Error" not in said and "not done" not in said, said
    return len(waited)


WORD = {"action": "type_text", "text": "우유"}


def test_keys_in_a_document_are_not_waited_for(desk):  # noqa: F811
    t, uia, ex, _ = desk()
    uia.focused = Element("본문", "Document", (0, 0, 600, 400))
    said = iter(("다.", "\n", "\n", "\n\n"))  # before and after each Enter
    uia.text_before_caret = lambda n: next(said) if n == 2 else None
    assert settles(t, "ctrl+end", "Enter", "shift+Return", WORD) == 0
    assert [c[0] for c in ex.calls][:2] == ["key", "key"]
    assert settles(t, "Page_Down", "shift+Up", "BackSpace", WORD) == 0


@pytest.mark.parametrize("kind, keys, following", [
    ("Edit", "Enter", WORD), ("Edit", "Down", WORD),  # it sends a field, or chooses from what drops down
    ("Document", "ctrl+v", WORD), ("Document", "ctrl+s", WORD), ("Document", "alt", WORD), ("Document", "Escape", WORD), ("Document", "Tab", WORD),
    ("Button", "Left", WORD), ("ListItem", "Delete", WORD),
])
def test_what_may_open_or_change_something_is_waited_for(desk, kind, keys, following):  # noqa: F811
    t, uia, _, _ = desk(confirm_final_presses=False)
    uia.focused = Element("거기", kind, (0, 0, 600, 400))
    assert settles(t, keys, following) == 1


def test_an_enter_that_sends_is_waited_for(desk):  # noqa: F811
    t, uia, _, _ = desk(confirm_final_presses=False)
    uia.focused = Element("글", "Document", (0, 0, 600, 400))
    for before, after in (("다.", ""), ("다.", "다."), ("\n\n", "\n\n"), (None, "\n"), ("다.", None)):
        said = iter([before] + [after] * 9)
        uia.text_before_caret = lambda n, said=said: next(said) if n == 2 else None
        assert settles(t, "Enter", WORD) == 1, (before, after)


def test_a_page_and_a_button_after_it_are_waited_for(desk):  # noqa: F811
    t, uia, _, _ = desk()
    uia.focused = Element("글", "Document", (0, 0, 600, 400))
    uia.app = "C:\\chrome.exe"
    uia.front_exe = lambda: "C:\\chrome.exe"
    assert settles(t, "Down", WORD) == 1 and settles(t, "End", WORD) == 0
    uia.front_exe = lambda: "C:\\notepad.exe"
    assert settles(t, "End", {"action": "scroll", "x": 1, "y": 1}) == 1


# the pointer ----------------------------------------------------------------------------------------------
class Mouse:
    def __init__(self, at):
        self.at, self.path = at, []

    @property
    def position(self):
        return self.at

    @position.setter
    def position(self, p):
        self.at = p
        self.path.append(p)


def test_a_short_way_takes_less_and_no_way_nothing():
    took = {}
    for name, at in (("far", (900, 900)), ("near", (530, 400)), ("there", (500, 400))):
        mouse = Mouse(at)
        ex = Executor(Geometry(0, 0, 1000, 1000, 1.0), mouse=mouse, keyboard=object(), move_seconds=0.2)
        began = time.perf_counter()
        ex._move([500, 400], rest=0)
        took[name] = time.perf_counter() - began
        assert mouse.path[-1] == (500, 400)
        if name == "there":
            assert mouse.path == [(500, 400)]
    assert took["far"] >= 0.18 and took["near"] < took["far"] / 2 and took["there"] < 0.02


# where the passwords are ----------------------------------------------------------------------------------
class Found(list):
    Length = property(len)
    GetElement = list.__getitem__


def field(name, left, password=False):
    return NS(CachedName=name, CachedControlType=1, CachedIsPassword=password, CachedBoundingRectangle=NS(left=left, top=0, right=left + 10, bottom=10))


def windows(*looks, unseen=()):
    """A pretend UI Automation with a window for each of `looks`."""
    core = NS(CreateOrCondition=lambda *a: a, CreatePropertyCondition=lambda *a: a, CreateCacheRequest=lambda: NS(AddProperty=lambda p: None))
    wins = [NS(IsOffscreen=n in unseen, Element=NS(FindAllBuildCache=lambda scope, which, want, look=look: look())) for n, look in enumerate(looks)]
    auto = NS(PropertyId=NS(IsPasswordProperty=1, ControlTypeProperty=2, NameProperty=3, BoundingRectangleProperty=4), ControlType=NS(EditControl=1),
              GetRootControl=lambda: NS(GetChildren=lambda: wins))
    uia = WindowsUIA(auto=auto)
    uia._core = lambda: core
    return uia


def test_all_windows_are_asked_for_passwords_at_once():
    together = threading.Barrier(4, timeout=3)

    def look(left):
        def found():
            together.wait()  # comes on only when four are asked at the same time
            return Found([field("암호", left, True), field("이름", left + 100)])
        return found

    uia = windows(*(look(n * 1000) for n in range(4)), lambda: 1 / 0, unseen={4})
    assert sorted(r[0] for r in uia.password_rects()) == [0, 1000, 2000, 3000]


def test_a_window_that_goes_away_hides_no_other():
    def gone():
        raise OSError("the window is gone")

    uia = windows(lambda: Found([field("비밀번호", 5)]), gone, lambda: Found([field("", 7, True)]))
    assert sorted(r[0] for r in uia.password_rects()) == [5, 7]
    assert windows().password_rects() == [] and len(windows(lambda: Found([field("", 7, True)])).password_rects()) == 1


def test_a_window_that_never_answers_shows_nothing_and_others_look_next_time():
    from PIL import Image

    from triple.uia import privacy_mask

    never, stuck = threading.Event(), [True]

    def hangs():
        if stuck[0]:
            never.wait(5)
        return Found([field("", 9, True)])

    uia = windows(lambda: Found(), hangs)
    uia._CREW_S, uia.LOOK_S = 0.05, (1.0, 1.0)
    img = privacy_mask(Image.new("RGB", (4, 4), "white"), None, Config(), uia)
    assert img.getpixel((0, 0)) == (0, 0, 0)
    stuck[0] = False
    assert [r[0] for r in uia.password_rects()] == [9]
    never.set()


def test_without_windows_the_front_is_what_ui_automation_says():
    uia = windows()
    uia.foreground_app = lambda: ("C:\\app.exe", (0, 0, 1, 1))
    assert uia._front_number() == 0 and uia.front_exe() == "C:\\app.exe"
