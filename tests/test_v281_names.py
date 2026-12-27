"""2.8.1: browsers and the programs built like them name their fields only a moment after somebody asks."""
import time
from types import SimpleNamespace as NS

from triple.uia import WindowsUIA, looks_like_password


def control(name, kind, password=False):
    return NS(Name=name, ControlTypeName=kind + "Control", BoundingRectangle=NS(left=0, top=0, right=90, bottom=20), IsPassword=password,
              ProcessId=0, GetTopLevelControl=lambda: None, GetParentControl=lambda: None)


def answering(*answers):
    """A pretend UI Automation that gives these one after another, and the last from then on."""
    asked = []

    def focused():
        asked.append(1)
        return answers[min(len(asked), len(answers)) - 1]
    return WindowsUIA(auto=NS(GetFocusedControl=focused)), asked


PANE = control("", "Pane")


def test_a_password_field_is_known_at_the_first_question():
    uia, _ = answering(PANE, PANE, control("암호", "Edit", True))
    assert looks_like_password(uia.describe_focused())


def test_the_terminal_of_an_editor_is_known_at_the_first_question():
    uia, _ = answering(PANE, None, control("Terminal 1, pwsh", "Edit"))
    assert uia.describe_focused().name == "Terminal 1, pwsh"


def test_a_window_without_names_is_waited_for_once(monkeypatch):
    monkeypatch.setattr(WindowsUIA, "NAMES_COME", .1)
    uia, asked = answering(PANE)
    assert uia.describe_focused().kind == "Pane"
    asked.clear()
    began = time.perf_counter()
    assert uia.describe_focused().kind == "Pane" and len(asked) == 1 and time.perf_counter() - began < .05


def test_a_field_is_not_waited_for():
    uia, asked = answering(control("", "Edit"))
    assert uia.describe_focused().kind == "Edit" and len(asked) == 1


def test_a_button_with_only_a_picture_is_known_at_the_first_click():
    said = [PANE, PANE, control("삭제", "Button")]
    uia = WindowsUIA(auto=NS(ControlFromPoint=lambda x, y: said.pop(0) if len(said) > 1 else said[0]))
    assert uia.pressed_at(5, 5).name == "삭제"


def test_a_click_beside_everything_waits_once_for_a_window(monkeypatch):
    monkeypatch.setattr(WindowsUIA, "NAMES_COME", .1)
    asked = []
    uia = WindowsUIA(auto=NS(ControlFromPoint=lambda x, y: asked.append(1) or PANE))
    uia.pressed_at(5, 5)
    asked.clear()
    uia.pressed_at(5, 5)
    assert len(asked) == 1
