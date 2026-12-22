"""0.2.2: a tray icon for `triple voice`: live listening on or off, settings, check, quit."""
import sys
import types

import pytest


@pytest.fixture
def fake_pystray(monkeypatch):
    made = {}

    class MenuItem:
        def __init__(self, text, action, checked=None, default=False):
            self.text, self.action, self.checked = text, action, checked

    class Menu:
        SEPARATOR = object()

        def __init__(self, *items):
            self.items = items

    class Icon:
        def __init__(self, name, image, title, menu):
            made.update(name=name, image=image, title=title, menu=menu, icon=self)
            self.stopped = False

        def run_detached(self):
            made["running"] = True

        def stop(self):
            self.stopped = True

        def update_menu(self):
            made["updated"] = made.get("updated", 0) + 1

    monkeypatch.setitem(sys.modules, "pystray", types.SimpleNamespace(Icon=Icon, Menu=Menu, MenuItem=MenuItem))
    return made


def items(made):
    return {i.text: i for i in made["menu"].items if hasattr(i, "text")}


def test_the_tray_offers_live_listening_settings_check_and_quit(fake_pystray):
    from triple.tray import start_tray

    state = {"live": False, "quit": False, "settings": 0, "check": 0}
    tray = start_tray(is_live=lambda: state["live"], set_live=lambda on: state.update(live=on),
                      open_settings=lambda: state.update(settings=state["settings"] + 1),
                      run_check=lambda: state.update(check=state["check"] + 1),
                      quit=lambda: state.update(quit=True))
    assert fake_pystray["running"] and fake_pystray["title"].startswith("Triple")
    menu = items(fake_pystray)
    assert set(menu) >= {"라이브 듣기", "설정", "점검", "종료"}
    live = menu["라이브 듣기"]
    assert live.checked(live) is False
    live.action(fake_pystray["icon"], live)
    assert state["live"] is True and live.checked(live) is True
    menu["설정"].action(fake_pystray["icon"], menu["설정"])
    menu["점검"].action(fake_pystray["icon"], menu["점검"])
    menu["종료"].action(fake_pystray["icon"], menu["종료"])
    assert state["settings"] == 1 and state["check"] == 1 and state["quit"] and fake_pystray["icon"].stopped
    tray.stop()


def test_no_tray_without_pystray(monkeypatch):
    from triple.tray import start_tray

    monkeypatch.setitem(sys.modules, "pystray", None)  # import fails
    assert start_tray(is_live=lambda: False, set_live=lambda on: None, open_settings=lambda: None,
                      run_check=lambda: None, quit=lambda: None) is None


def test_the_icon_is_drawn():
    from triple.tray import tray_image

    img = tray_image(live=True)
    assert img.size == (64, 64) and img.getbbox() is not None


def test_the_tray_can_start_triple_with_windows(fake_pystray):
    from triple.tray import start_tray

    on = {"v": False}
    start_tray(is_live=lambda: False, set_live=lambda v: None, open_settings=lambda: None, run_check=lambda: None,
               quit=lambda: None, starts_with_windows=lambda: on["v"], set_starts_with_windows=lambda v: on.update(v=v))
    item = items(fake_pystray)["Windows 시작 시 켜기"]
    assert item.checked(item) is False
    item.action(fake_pystray["icon"], item)
    assert on["v"] is True and item.checked(item) is True
