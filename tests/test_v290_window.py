"""2.9.0: Triple's own window while a task goes on: out of the way, small afterwards, and where the user had it when it is opened again."""
import ctypes
import threading
from types import SimpleNamespace as NS

import pytest

from triple import app_window
from triple.app_window import Window, page_size, small_place

MINE, OTHER = 11, 22


class User32:
    """A screen of 1920 x 1080 with a taskbar, Triple's window and one other."""

    def __init__(self, zoomed=False):
        self.shown, self.small, self.zoomed, self.front, self.place, self.hidden_from_pictures, self.top = True, False, zoomed, MINE, (100, 90, 1160, 780), False, False

    def SetWindowDisplayAffinity(self, h, how): self.hidden_from_pictures = how == 0x11
    def IsWindowVisible(self, h): return self.shown
    def IsIconic(self, h): return self.small
    def IsZoomed(self, h): return self.zoomed
    def GetForegroundWindow(self): return self.front
    def GetDpiForWindow(self, h): return 96
    def GetAsyncKeyState(self, key): return 0

    def SetForegroundWindow(self, h):
        self.front = getattr(h, "value", h)

    def ShowWindow(self, h, how):
        if how == 6:
            self.small, self.front = True, OTHER
        else:
            self.small, self.shown = False, True
        self.zoomed = how == 3

    def GetWindowRect(self, h, r):
        x, y, w, t = self.place
        r._obj.left, r._obj.top, r._obj.right, r._obj.bottom = x, y, x + w, y + t

    def SystemParametersInfoW(self, what, _, r, __):
        r._obj.left, r._obj.top, r._obj.right, r._obj.bottom = 0, 0, 1920, 1040

    def SetWindowPos(self, h, after, x, y, w, t, how):
        self.place, self.top = (x, y, w, t), ctypes.c_long(after.value or 0).value == -1


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr("triple.apps.bring_forward", lambda h: True)

    def go(**how):
        told = []
        w = Window(told.append)
        w._u, w._hwnd = User32(**how), MINE
        w._window = NS(show=lambda: setattr(w._u, "shown", True))
        return w, w._u, told
    yield go
    for t in threading.enumerate():
        if t is not threading.current_thread() and "leave_the_keyboard" in t.name:
            t.join(2)


def test_out_of_the_way_small_and_back_where_it_was(make):
    w, u, told = make()
    assert w.in_front() and w.in_sight()
    w.begin()
    assert u.hidden_from_pictures
    w.step_aside()
    assert u.small and u.front == OTHER and not w.in_front()
    w.step_aside()  # a second step of the task
    w.come_back()
    assert u.place == small_place((0, 0, 1920, 1040), 1.0) and u.top and not u.small and not u.hidden_from_pictures
    assert u.front == OTHER and told == [True] and not w.in_front()
    w.expand()
    assert u.place == (100, 90, 1160, 780) and not u.top and u.front == MINE and told == [True, False] and w.in_front()


def test_a_maximized_one_is_maximized_again(make):
    w, u, _ = make(zoomed=True)
    w.begin(), w.step_aside(), w.come_back(), w.expand()
    assert u.zoomed


def test_a_task_without_the_screen_leaves_it_where_it_is(make):
    w, u, told = make()
    w.begin()
    w.come_back()
    assert u.place == (100, 90, 1160, 780) and told == [] and not u.hidden_from_pictures


def test_small_already_when_the_next_task_begins(make):
    w, u, _ = make()
    w.begin(), w.step_aside(), w.come_back()
    w.begin(), w.step_aside(), w.come_back(), w.expand()
    assert u.place == (100, 90, 1160, 780)  # not the small place


def test_hidden_beside_the_clock_it_is_shown_when_asked_for(make):
    w, u, _ = make()
    u.shown = False
    assert not w.in_sight()
    w.expand()
    assert u.shown and u.front == MINE


def test_before_the_window_is_there_nothing_happens():
    w = Window(lambda small: 1 / 0)
    w.begin(), w.step_aside(), w.come_back(), w.expand()
    assert not w.in_front() and w.in_sight()


@pytest.mark.parametrize("area,scale", [((0, 0, 1366, 728), 1.0), ((0, 0, 1280, 680), 1.5), ((-1920, 0, 0, 1040), 1.25), ((0, 0, 500, 400), 2.0)])
def test_it_fits_on_every_screen(area, scale):
    x, y, w, h = small_place(area, scale)
    assert area[0] <= x and area[1] <= y and x + w <= area[2] and y + h <= area[3]
    wide, high = page_size(area, scale)
    assert wide >= 360 and high >= 280 and (wide * scale <= area[2] - area[0] or wide == 360)


def test_marked_words(monkeypatch):
    monkeypatch.setattr("triple.uia.make_uia", lambda: NS(selected_text=lambda: " a\r\nb\rc " + "x" * 9000))
    assert app_window.marked_text(5) == "a\nb\nc"
    monkeypatch.setattr("triple.uia.make_uia", lambda: 1 / 0)
    assert app_window.marked_text() == ""


def test_the_page_is_all_here():
    """Nothing is loaded from the internet."""
    page = (app_window.UI / "index.html").read_text(encoding="utf-8") + (app_window.UI / "app.css").read_text(encoding="utf-8")
    assert "http://" not in page.replace("http://www.w3.org", "") and "src=\"https" not in page and "url(https" not in page


def test_the_moment_without_any_window_in_front_is_waited_out(make, monkeypatch):
    """While one window gives way to another Windows names none; what was read then was nothing, and a picture went along instead of the text."""
    w, u, _ = make()
    monkeypatch.setattr("time.sleep", lambda s: None)
    fronts = [MINE, None, 0, None, OTHER]
    monkeypatch.setattr(u, "GetForegroundWindow", lambda: fronts.pop(0) if len(fronts) > 1 else fronts[0], raising=False)
    fronts.insert(0, MINE)  # in_front() asks first
    w.step_aside()
    assert u.small and fronts == [OTHER]


def test_the_reader_waits_for_a_window_too(monkeypatch):
    from triple.uia import WindowsUIA

    monkeypatch.setattr("time.sleep", lambda s: None)
    there = [None, None, "it"]
    assert WindowsUIA(auto=NS(GetForegroundControl=lambda: there.pop(0)))._front() == "it"
    assert WindowsUIA(auto=NS(GetForegroundControl=lambda: None))._front() is None  # really none: as before


class Page:
    """A window whose web view comes at the n-th time it is asked for."""

    def __init__(self, comes_at, slow=False):
        self.asked, self.loaded, web = 0, threading.Event(), NS(CoreWebView2=None)

        def ensure(_):
            self.asked += 1
            if self.asked == comes_at:
                web.CoreWebView2 = object()
                if not slow:
                    self.loaded.set()
        web.EnsureCoreWebView2Async = ensure
        self.events, self.native = NS(loaded=self.loaded), NS(BeginInvoke=lambda do: do(), browser=NS(webview=web))


def test_a_web_view_that_did_not_start_is_asked_for_again(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "System", NS(Action=lambda fn: fn))
    page = Page(3)
    assert app_window._drawn(page, tries=6, pause=0.001) and page.asked == 3
    page = Page(1, slow=True)  # it is there and the page only slow: left alone
    assert app_window._drawn(page, tries=4, pause=0.001) and page.asked == 1
    assert not app_window._drawn(Page(99), tries=4, pause=0.001)  # never: said in words by run(), instead of a white window
