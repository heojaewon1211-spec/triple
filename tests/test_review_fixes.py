"""Fixes from the review of the pane, bridge, accessibility and gate work."""
import json
import time

import pytest
from PIL import Image

from triple.config import Config
from triple.direct import STOPPED, DirectTools, Runtime
from triple.guard import Guard
from triple.runtime import read_mode, request_stop, stop_requested_after, write_mode
from triple.safety import SafetyGate, Verdict
from triple.screen import Geometry
from triple.uia import Element
from test_core import FakeScreen, RecordingOverlay


# the mode file ------------------------------------------------------------------------------
class Exec:
    def __init__(self):
        self.calls = []

    def run(self, name, params):
        self.calls.append((name, params))
        return "OK"


def tools(tmp_path, live=False, approve=True, uia=None, **cfg):
    ex, ov = Exec(), RecordingOverlay(approve)
    t = DirectTools(Config(live=live, confirm_seconds=0, **cfg), lambda c: Runtime(FakeScreen(), ex, ov, Guard()),
                    mode_file=tmp_path / "runtime.json", uia=uia)
    return t, ex, ov


def test_the_server_starts_from_its_own_flag_not_yesterdays_file(tmp_path):
    from triple.runtime import reset_mode

    write_mode("drive", tmp_path / "runtime.json")
    reset_mode(live=False, path=tmp_path / "runtime.json")
    assert read_mode(tmp_path / "runtime.json") == "dry"


def test_switching_up_to_drive_asks_on_screen_first(tmp_path):
    t, ex, ov = tools(tmp_path, approve=False)
    write_mode("drive", tmp_path / "runtime.json")  # e.g. written by something other than the user
    assert "Dry run" in t.click(1, 1) and ex.calls == [] and ov.confirms
    assert read_mode(tmp_path / "runtime.json") == "dry"


def test_an_approved_switch_to_drive_acts(tmp_path):
    t, ex, ov = tools(tmp_path, approve=True)
    write_mode("drive", tmp_path / "runtime.json")
    assert t.click(1, 1) == "OK" and len(ov.confirms) == 1
    t.click(2, 2)
    assert len(ov.confirms) == 1  # asked once per switch


def test_a_stop_from_the_voice_reaches_the_actions(tmp_path):
    p = tmp_path / "runtime.json"
    t0 = time.time()
    assert not stop_requested_after(t0 - 1, p)
    request_stop(p)
    assert stop_requested_after(t0 - 1, p) and not stop_requested_after(time.time() + 1, p)
    write_mode("dry", p)
    assert stop_requested_after(t0 - 1, p)  # the mode and the stop live side by side


def test_the_run_task_tool_follows_the_chosen_mode(tmp_path):
    import asyncio

    from triple.mcp_server import create_server

    started = []

    class Runner:
        pass

    server = create_server(Config(), runtime_factory=lambda c: started.append(c.live) or (_ for _ in ()).throw(RuntimeError()),
                           direct_factory=lambda c: Runtime(FakeScreen(), Exec(), RecordingOverlay(), Guard()))
    server._triple_direct._mode_file = tmp_path / "runtime.json"
    write_mode("guide", tmp_path / "runtime.json")
    out = asyncio.run(server.call_tool("triple_run_task", {"task": "x", "live": True}))
    text = str(out)
    assert "Guide" in text


# the gate -------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,params,verdict", [
    ("left_click", {"coordinate": [1, 1], "text": "super+l"}, Verdict.BLOCK),
    ("key", {"text": "super+l+x"}, Verdict.BLOCK),
    ("key", {"text": "ctrl+alt+shift+Delete"}, Verdict.BLOCK),
    ("left_click", {"coordinate": [1, 1], "text": "alt+F4"}, Verdict.CONFIRM),
    ("left_click", {"coordinate": [1, 1], "text": "ctrl"}, Verdict.ALLOW),
    ("key", {"text": "ctrl+shift+s"}, Verdict.ALLOW),
])
def test_blocked_keys_cannot_ride_along(name, params, verdict):
    assert SafetyGate().check(name, params).verdict is verdict


# press_element picks carefully ----------------------------------------------------------------
class UIA:
    def __init__(self, elements, focused=None, front=None):
        self.elements, self.invoked, self.values = elements, [], []
        self.front = front

    def elements_in_windows(self):
        return self.elements

    elements_in_foreground = elements_in_windows

    def element_at(self, x, y):
        return None

    def invoke(self, el):
        self.invoked.append(el.name)
        return True

    def set_value(self, el, text):
        self.values.append((el.name, text))
        return True

    def window_rects(self, app):
        return []

    def foreground_app(self):
        return self.front


SAVE = Element("Save", "Button", (0, 0, 10, 10))
DONT = Element("Don't Save", "Button", (20, 0, 30, 10))
LABEL = Element("Save changes to the file?", "Text", (0, 20, 30, 30))


def test_press_element_prefers_the_exact_button(tmp_path):
    uia = UIA([LABEL, DONT, SAVE])
    t, *_ = tools(tmp_path, live=True, uia=uia)
    assert "pressed Save" in t.press_element("save") and uia.invoked == ["Save"]


def test_press_element_refuses_when_it_is_unclear(tmp_path):
    uia = UIA([Element("Save draft", "Button", (0, 0, 9, 9)), Element("Save as", "Button", (10, 0, 19, 9))])
    t, *_ = tools(tmp_path, live=True, uia=uia)
    out = t.press_element("sav")
    assert uia.invoked == [] and "Save draft" in out and "Save as" in out


# background mode keeps away from the user's keyboard focus ------------------------------------
def test_background_mode_types_into_a_named_field_not_the_focus(tmp_path):
    field = Element("받는 사람", "Edit", (0, 0, 50, 10))
    uia = UIA([field])
    t, ex, _ = tools(tmp_path, live=True, uia=uia)
    write_mode("background", tmp_path / "runtime.json")
    assert "type_into" in t.type_text("안녕") and ex.calls == []
    assert "typed" in t.type_into("받는 사람", "dana@example.com")
    assert uia.values == [("받는 사람", "dana@example.com")]


def test_type_into_never_fills_a_password_field(tmp_path):
    uia = UIA([Element("암호", "Edit", (0, 0, 50, 10), True)])
    t, *_ = tools(tmp_path, live=True, uia=uia)
    assert "password" in t.type_into("암호", "x").lower() and uia.values == []


# privacy fails closed --------------------------------------------------------------------------
class Broken(UIA):
    def elements_in_windows(self):
        raise RuntimeError("COM error")

    elements_in_foreground = elements_in_windows


def test_password_masking_fails_closed(tmp_path):
    t, *_ = tools(tmp_path, uia=Broken([]))
    img = t.screenshot()
    assert img.getpixel((10, 10)) == (0, 0, 0)


def test_private_mode_needs_the_app_in_front(tmp_path):
    t, *_ = tools(tmp_path, uia=UIA([], front=("chrome.exe", (0, 0, 50, 50))), private_app="notepad.exe",
                  mask_passwords=False)
    assert t.screenshot().getpixel((10, 10)) == (0, 0, 0)


def test_private_mode_hides_other_apps_from_find(tmp_path):
    inside = Element("Notepad menu", "MenuItem", (0, 0, 10, 10))
    outside = Element("Bank balance", "Text", (500, 500, 510, 510))
    t, *_ = tools(tmp_path, uia=UIA([inside, outside], front=("C:/Windows/notepad.exe", (0, 0, 100, 100))),
                  private_app="notepad.exe", mask_passwords=False)
    out = t.find_element("a")
    assert "Notepad" in out and "Bank" not in out


def test_private_app_names_must_match_exactly():
    from triple.uia import same_app

    assert same_app("C:/Windows/notepad.exe", "notepad.exe")
    assert not same_app("C:/x/evilnotepad.exe", "notepad.exe")


def test_the_api_agent_sees_masked_screens_too():
    from triple.uia import MaskedScreen

    class Plain:
        geometry = Geometry(0, 0, 200, 100, 0.5)

        def screenshot(self):
            return Image.new("RGB", (100, 50), "white")

        def zoom(self, region):
            return Image.new("RGB", (100, 50), "white")

    pw = Element("암호", "Edit", (20, 20, 60, 30), True)
    screen = MaskedScreen(Plain(), Config(), UIA([pw]))
    assert screen.geometry is Plain.geometry
    assert screen.screenshot().getpixel((20, 12)) == (0, 0, 0)
    assert MaskedScreen(Plain(), Config(), Broken([])).screenshot().getpixel((90, 40)) == (0, 0, 0)
