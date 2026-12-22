"""0.2.1: the overlay never takes the keyboard focus from the user's app (found on a real Windows desktop:
typing went into the overlay, and UI Automation searched the overlay instead of the app in front)."""
from triple.overlay import _no_activate, _return_focus


class User32:
    def __init__(self, front=111):
        self.front, self.styles, self.set_front = front, {}, []

    def GetWindowLongW(self, hwnd, index):
        return self.styles.get(hwnd, 0)

    def SetWindowLongW(self, hwnd, index, style):
        self.styles[hwnd] = style

    def GetForegroundWindow(self):
        return self.front

    def SetForegroundWindow(self, hwnd):
        self.set_front.append(hwnd)
        self.front = hwnd
        return 1


def test_overlay_windows_do_not_activate():
    u = User32()
    _no_activate(222, u)
    assert u.styles[222] & 0x08000000  # WS_EX_NOACTIVATE


def test_focus_goes_back_to_the_app_the_user_had():
    u = User32(front=222)  # the overlay took it
    _return_focus(previous=111, ours={222}, user32=u)
    assert u.set_front == [111]


def test_focus_is_left_alone_when_the_overlay_did_not_take_it():
    u = User32(front=333)  # the user moved on to another app meanwhile
    _return_focus(previous=111, ours={222}, user32=u)
    assert u.set_front == []


def test_closing_the_typing_box_gives_the_focus_back():
    from triple.overlay import _give_focus

    u = User32(front=999)  # the typing box
    _give_focus(111, u)
    assert u.set_front == [111]
    _give_focus(0, u)  # nothing was in front before: nothing to give back
    assert u.set_front == [111]
