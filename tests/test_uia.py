"""Accessibility (Windows UI Automation): find elements, act without moving the pointer, hide passwords."""
from PIL import Image

from triple.config import Config
from triple.direct import DirectTools, Runtime
from triple.guard import Guard
from triple.runtime import MODES, write_mode
from triple.screen import Geometry
from triple.uia import Element, mask_outside, mask_rects
from test_core import RecordingOverlay


class Scr:
    geometry = Geometry(0, 0, 200, 100, 0.5)  # screenshots are half size

    def screenshot(self):
        return Image.new("RGB", (100, 50), "white")


class FakeUIA:
    def __init__(self, elements=(), app_rects=()):
        self.elements, self.app_rects, self.invoked = list(elements), list(app_rects), []

    def elements_in_foreground(self):
        return self.elements

    elements_in_windows = elements_in_foreground

    def foreground_app(self):
        return ("C:/Windows/notepad.exe", self.app_rects[0]) if self.app_rects else None

    def element_at(self, x, y):
        return next((e for e in self.elements if e.rect[0] <= x <= e.rect[2] and e.rect[1] <= y <= e.rect[3]), None)

    def invoke(self, element):
        self.invoked.append(element.name)
        return True

    def window_rects(self, app):
        return self.app_rects


class Exec:
    def __init__(self):
        self.calls = []

    def run(self, name, params):
        self.calls.append(name)
        return "OK"


SEND = Element("보내기", "Button", (100, 40, 140, 60), False)
PW = Element("비밀번호", "Edit", (20, 20, 60, 30), True)


def tools(tmp_path, uia, **cfg):
    ex = Exec()
    t = DirectTools(Config(live=True, confirm_seconds=0, **cfg), lambda c: Runtime(Scr(), ex, RecordingOverlay(), Guard()),
                    uia=uia, mode_file=tmp_path / "runtime.json")
    return t, ex


def test_mask_rects_blacks_out_in_screenshot_coordinates():
    img = Image.new("RGB", (100, 50), "white")
    out = mask_rects(img, [(20, 20, 60, 30)], Geometry(0, 0, 200, 100, 0.5))
    assert out.getpixel((15, 12)) == (0, 0, 0) and out.getpixel((40, 40)) == (255, 255, 255)


def test_mask_outside_keeps_only_the_app():
    img = Image.new("RGB", (100, 50), "white")
    out = mask_outside(img, [(0, 0, 100, 100)], Geometry(0, 0, 200, 100, 0.5))
    assert out.getpixel((10, 10)) == (255, 255, 255) and out.getpixel((80, 10)) == (0, 0, 0)


def test_screenshots_hide_password_fields(tmp_path):
    t, _ = tools(tmp_path, FakeUIA([PW, SEND]))
    img = t.screenshot()
    assert img.getpixel((20, 12)) == (0, 0, 0) and img.getpixel((60, 25)) == (255, 255, 255)


def test_private_mode_shows_only_the_chosen_app(tmp_path):
    t, _ = tools(tmp_path, FakeUIA(app_rects=[(0, 0, 100, 100)]), private_app="notepad.exe", mask_passwords=False)
    img = t.screenshot()
    assert img.getpixel((10, 10)) == (255, 255, 255) and img.getpixel((80, 10)) == (0, 0, 0)


def test_private_mode_with_the_app_closed_shows_nothing(tmp_path):
    t, _ = tools(tmp_path, FakeUIA(), private_app="notepad.exe", mask_passwords=False)
    assert t.screenshot().getpixel((50, 25)) == (0, 0, 0)


def test_find_element_gives_screenshot_coordinates(tmp_path):
    t, _ = tools(tmp_path, FakeUIA([SEND, PW]))
    out = t.find_element("보내기")
    assert "보내기" in out and "(60, 25)" in out and "비밀번호" not in out


def test_press_element_invokes_without_the_mouse(tmp_path):
    uia = FakeUIA([SEND])
    t, ex = tools(tmp_path, uia)
    assert "pressed" in t.press_element("보내기") and uia.invoked == ["보내기"] and ex.calls == []


def test_press_element_follows_dry_run(tmp_path):
    uia = FakeUIA([SEND])
    t, ex = tools(tmp_path, uia)
    write_mode("dry", tmp_path / "runtime.json")
    assert "Dry run" in t.press_element("보내기") and uia.invoked == []


def test_background_mode_clicks_through_accessibility(tmp_path):
    assert "background" in MODES
    uia = FakeUIA([SEND])
    t, ex = tools(tmp_path, uia)
    write_mode("background", tmp_path / "runtime.json")
    assert "background" in t.click(60, 25) and uia.invoked == ["보내기"] and ex.calls == []
    assert "pointer" in t.drag(0, 0, 10, 10) and ex.calls == []
    # The keyboard would land in whatever app the user is using: background mode refuses it too.
    assert "type_into" in t.press_key("ctrl+s") and ex.calls == []


def test_without_accessibility_find_says_so(tmp_path):
    t, _ = tools(tmp_path, None)
    assert "not available" in t.find_element("보내기")
