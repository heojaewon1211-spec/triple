"""Executes computer toolset member calls with pynput."""

from __future__ import annotations

import time
from typing import Callable

from .screen import Geometry

# xdotool-style key names Claude uses -> pynput Key attribute names.
_SPECIAL_KEYS = {
    "return": "enter", "enter": "enter", "kp_enter": "enter",
    "tab": "tab", "escape": "esc", "esc": "esc", "space": "space",
    "backspace": "backspace", "delete": "delete", "del": "delete",
    "insert": "insert", "home": "home", "end": "end",
    "page_up": "page_up", "pageup": "page_up", "prior": "page_up",
    "page_down": "page_down", "pagedown": "page_down", "next": "page_down",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "shift": "shift", "shift_l": "shift", "shift_r": "shift_r",
    "ctrl": "ctrl", "control": "ctrl", "control_l": "ctrl", "control_r": "ctrl_r",
    "alt": "alt", "alt_l": "alt", "alt_r": "alt_r", "option": "alt",
    "super": "cmd", "super_l": "cmd", "super_r": "cmd_r", "win": "cmd", "cmd": "cmd", "meta": "cmd",
    "caps_lock": "caps_lock", "num_lock": "num_lock", "print": "print_screen",
    "menu": "menu", "pause": "pause",
    "audiovolumeup": "media_volume_up", "xf86audioraisevolume": "media_volume_up",
    "audiovolumedown": "media_volume_down", "xf86audiolowervolume": "media_volume_down",
    "audiomute": "media_volume_mute", "xf86audiomute": "media_volume_mute",
}
for _n in range(1, 21):
    _SPECIAL_KEYS[f"f{_n}"] = f"f{_n}"

_CHAR_ALIASES = {
    "minus": "-", "plus": "+", "equal": "=", "comma": ",", "period": ".",
    "slash": "/", "backslash": "\\", "semicolon": ";", "apostrophe": "'",
    "grave": "`", "bracketleft": "[", "bracketright": "]",
}


# Seconds the real mouse takes to glide to a target, by `mouse_speed`. 0 jumps.
MOUSE_SPEEDS = {"instant": 0.0, "fast": 0.12, "normal": 0.3, "slow": 0.7}


class ActionError(Exception):
    """An action that could not be carried out; reported back to Claude."""


def check_keys(text: str) -> None:
    """Raise ActionError for a key name the executor would not know, without touching the keyboard."""
    parts = [p for p in text.split("+") if p != ""]
    if text.endswith("++"):
        parts.append("+")
    if not parts:
        raise ActionError("empty key combination")
    for part in parts:
        raw = part.strip()
        if raw.lower() not in _SPECIAL_KEYS and raw.lower() not in _CHAR_ALIASES and len(raw) != 1:
            raise ActionError(f"unknown key: {part!r}")


def resolve_key(name: str):
    from pynput.keyboard import Key, KeyCode

    raw = name.strip()
    low = raw.lower()
    if low in _SPECIAL_KEYS:
        return getattr(Key, _SPECIAL_KEYS[low])
    if low in _CHAR_ALIASES:
        return KeyCode.from_char(_CHAR_ALIASES[low])
    if len(raw) == 1:
        return KeyCode.from_char(raw.lower() if raw.isalpha() else raw)
    raise ActionError(f"unknown key: {name!r}")


def parse_combo(text: str) -> list:
    parts = [p for p in text.split("+") if p != ""]
    if text.endswith("++"):
        parts.append("+")
    if not parts:
        raise ActionError("empty key combination")
    return [resolve_key(p) for p in parts]


class Executor:
    """Maps toolset members to real input. `on_inject` lets the takeover guard ignore our own events."""

    def __init__(self, geometry: Geometry, on_inject: Callable[[], None] | None = None,
                 type_delay: float = 0.008, should_stop: Callable[[], bool] | None = None,
                 mouse=None, keyboard=None, move_seconds: float = 0.0,
                 should_yield: Callable[[], bool] | None = None) -> None:
        if mouse is None or keyboard is None:
            from pynput.keyboard import Controller as KController
            from pynput.mouse import Controller as MController

            mouse = mouse or MController()
            keyboard = keyboard or KController()
        self.geo = geometry
        self.mouse = mouse
        self.kb = keyboard
        self.on_inject = on_inject or (lambda: None)
        self.should_stop = should_stop or (lambda: False)
        self.type_delay = type_delay
        self.move_seconds = move_seconds
        self.should_yield = should_yield or (lambda: False)

    # helpers -------------------------------------------------------------
    def _check_stop(self) -> None:
        if self.should_stop():
            raise ActionError("stopped by the user")

    def _sleep(self, seconds: float) -> None:
        """Sleep in short slices so a stop request lands within ~50 ms."""
        end = time.monotonic() + seconds
        while True:
            self._check_stop()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.05, left))

    def _mark(self) -> None:
        self.on_inject()

    def _move(self, coord, glide: bool = True) -> None:
        if coord is None:
            return
        if not (isinstance(coord, (list, tuple)) and len(coord) == 2):
            raise ActionError(f"bad coordinate: {coord!r}")
        target = self.geo.to_screen(coord[0], coord[1])
        if glide and self.move_seconds > 0:
            # Glide like a hand would (ease in and out), so the user can follow it; still stoppable, and
            # the user grabbing the mouse ends it at once.
            sx, sy = self.mouse.position
            steps = max(4, int(self.move_seconds / 0.01))
            for i in range(1, steps):
                self._check_stop()
                if self.should_yield():
                    raise ActionError("the user took the mouse; look at the screen again before retrying")
                t = i / steps
                ease = t * t * (3 - 2 * t)
                self._mark()
                self.mouse.position = (round(sx + (target[0] - sx) * ease), round(sy + (target[1] - sy) * ease))
                time.sleep(self.move_seconds / steps)
        self._mark()
        self.mouse.position = target
        time.sleep(0.03)

    def _with_modifiers(self, text: str | None, fn: Callable[[], None]) -> None:
        mods = parse_combo(text) if text else []
        for m in mods:
            self._mark()
            self.kb.press(m)
        try:
            fn()
        finally:
            for m in reversed(mods):
                self._mark()
                self.kb.release(m)

    def _click(self, button_name: str, count: int, params: dict) -> None:
        from pynput.mouse import Button

        button = getattr(Button, button_name)
        self._move(params.get("coordinate"))

        def do():
            self._mark()
            self.mouse.click(button, count)

        self._with_modifiers(params.get("text"), do)

    # members ---------------------------------------------------------------
    def run(self, name: str, params: dict) -> str:
        handler = getattr(self, f"do_{name}", None)
        if handler is None:
            raise ActionError(f"unsupported action: {name}")
        result = handler(params)
        return result or "OK"

    def do_left_click(self, p):
        self._click("left", 1, p)

    def do_right_click(self, p):
        self._click("right", 1, p)

    def do_middle_click(self, p):
        self._click("middle", 1, p)

    def do_double_click(self, p):
        self._click("left", 2, p)

    def do_triple_click(self, p):
        self._click("left", 3, p)

    def do_mouse_move(self, p):
        self._move(p.get("coordinate"))

    def do_left_mouse_down(self, p):
        from pynput.mouse import Button

        self._mark()
        self.mouse.press(Button.left)

    def do_left_mouse_up(self, p):
        from pynput.mouse import Button

        self._mark()
        self.mouse.release(Button.left)

    def do_left_click_drag(self, p):
        from pynput.mouse import Button

        start, end = p.get("start_coordinate"), p.get("coordinate")
        if start is None or end is None:
            raise ActionError("left_click_drag needs start_coordinate and coordinate")

        def do():
            self._move(start)
            self._mark()
            self.mouse.press(Button.left)
            try:
                sx, sy = start
                ex, ey = end
                steps = 12
                for i in range(1, steps + 1):
                    self._check_stop()
                    self._move([sx + (ex - sx) * i / steps, sy + (ey - sy) * i / steps], glide=False)
            finally:
                self._mark()
                self.mouse.release(Button.left)

        self._with_modifiers(p.get("text"), do)

    def do_scroll(self, p):
        direction = p.get("scroll_direction", "down")
        amount = int(p.get("scroll_amount", 3))
        dx, dy = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}.get(direction, (None, None))
        if dx is None:
            raise ActionError(f"bad scroll_direction: {direction!r}")
        self._move(p.get("coordinate"))

        def do():
            for _ in range(max(1, amount)):
                self._check_stop()
                self._mark()
                self.mouse.scroll(dx, dy)
                time.sleep(0.02)

        self._with_modifiers(p.get("text"), do)

    def do_type(self, p):
        text = str(p.get("text", ""))
        for ch in text:
            self._check_stop()
            self._mark()
            if ch == "\n":
                from pynput.keyboard import Key

                self.kb.tap(Key.enter)
            else:
                self.kb.type(ch)
            time.sleep(self.type_delay)

    def do_key(self, p):
        keys = parse_combo(str(p.get("text", "")))
        repeat = int(p.get("repeat", 1) or 1)
        repeat = min(max(repeat, 1), 100)
        for _ in range(repeat):
            self._check_stop()
            for k in keys:
                self._mark()
                self.kb.press(k)
            for k in reversed(keys):
                self._mark()
                self.kb.release(k)
            time.sleep(0.02)

    def do_hold_key(self, p):
        keys = parse_combo(str(p.get("text", "")))
        duration = min(max(float(p.get("duration", 1)), 0), 300)
        for k in keys:
            self._mark()
            self.kb.press(k)
        try:
            end = time.monotonic() + duration
            while time.monotonic() < end:
                self._check_stop()
                self._mark()
                time.sleep(0.05)
        finally:
            for k in reversed(keys):
                self._mark()
                self.kb.release(k)

    def do_wait(self, p):
        self._sleep(min(max(float(p.get("duration", 1)), 0), 300))

    def do_cursor_position(self, p):
        x, y = self.mouse.position
        sx, sy = self.geo.to_shot(x, y)
        return f"X={sx},Y={sy}"
