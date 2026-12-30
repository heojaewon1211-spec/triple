"""Executes computer toolset member calls with pynput."""

from __future__ import annotations

import re
import sys
import time
from typing import Callable

from .held import BUTTON, forget, held, let_go_for_the_dead, write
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
    "volumeup": "media_volume_up", "volume_up": "media_volume_up", "volumedown": "media_volume_down",
    "volume_down": "media_volume_down", "volumemute": "media_volume_mute", "volume_mute": "media_volume_mute",
    "playpause": "media_play_pause", "nexttrack": "media_next", "prevtrack": "media_previous",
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


def key_number(char: str, scan=None) -> int | None:
    """The number of the key that has this character without shift. Given only the character, pynput sends a letter
    pressed together with shift as text, and no program takes ctrl+shift+p for a shortcut then."""
    if char.isascii() and char.isalnum():
        return ord(char.upper())
    if scan is None:
        import ctypes

        user32 = ctypes.windll.user32
        user32.VkKeyScanW.restype, user32.VkKeyScanW.argtypes = ctypes.c_short, [ctypes.c_wchar]
        scan = user32.VkKeyScanW
    found = scan(char)
    return found & 0xFF if found >= 0 and not found >> 8 else None


def resolve_key(name: str):
    from pynput.keyboard import Key, KeyCode

    raw = name.strip()
    low = raw.lower()
    if low in _SPECIAL_KEYS:
        return getattr(Key, _SPECIAL_KEYS[low])
    char = _CHAR_ALIASES.get(low) or (raw.lower() if raw.isalpha() else raw)
    if len(char) == 1:
        number = key_number(char) if sys.platform == "win32" else None
        return KeyCode(vk=number, char=char) if number else KeyCode.from_char(char)
    raise ActionError(f"unknown key: {name!r}")


def parse_combo(text: str) -> list:
    parts = [p for p in text.split("+") if p != ""]
    if text.endswith("++"):
        parts.append("+")
    if not parts:
        raise ActionError("empty key combination")
    return [resolve_key(p) for p in parts]


def _is_a_letter(keys: list) -> bool:
    """R, or shift+R: with ctrl or alt Windows does not make 한글 of it."""
    from pynput.keyboard import Key

    char = getattr(keys[-1], "char", None) or ""
    return len(char) == 1 and char.isascii() and char.isalpha() and all(k in (Key.shift, Key.shift_l, Key.shift_r) for k in keys[:-1])


def _letters_go_as_they_are():
    """With the Korean keyboard in 한 mode a lone R is ㄱ, and no program takes it as its shortcut. To letters for the
    press; returns what puts the mode back, None where there is nothing to do."""
    import ctypes

    user32, imm = ctypes.windll.user32, ctypes.windll.imm32
    user32.GetForegroundWindow.restype = imm.ImmGetDefaultIMEWnd.restype = ctypes.c_void_p
    imm.ImmGetDefaultIMEWnd.argtypes = [ctypes.c_void_p]
    user32.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    ime = imm.ImmGetDefaultIMEWnd(user32.GetForegroundWindow())
    if not ime:
        return None

    def ask(what: int, value: int = 0) -> int:
        got = ctypes.c_size_t()
        sent = user32.SendMessageTimeoutW(ime, 0x0283, what, value, 0x0002, 200, ctypes.byref(got))  # WM_IME_CONTROL, SMTO_ABORTIFHUNG
        return got.value if sent else 0

    mode = ask(0x0001)  # IMC_GETCONVERSIONMODE
    if not mode & 1 or not ask(0x0005):  # IME_CMODE_NATIVE, IMC_GETOPENSTATUS
        return None
    ask(0x0002, mode & ~1)
    return lambda: ask(0x0002, mode)


def _numbers(keys: list) -> list[int]:
    """The keys as Windows numbers them, for triple.held."""
    return [vk for vk in (getattr(getattr(k, "value", k), "vk", None) for k in keys) if vk]


def _send_keys(events: list[tuple[int, int, int]]) -> int:
    """(key, scan code, flags) of each event to Windows in one call: whole and in order, also when Triple is ended by
    force in the middle of it. Returns how many it took."""
    import ctypes
    from ctypes import wintypes

    class Key(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class Union(ctypes.Union):
        _fields_ = [("ki", Key), ("pad", ctypes.c_byte * (32 if ctypes.sizeof(ctypes.c_void_p) == 8 else 24))]

    class Input(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", Union)]

    given = (Input * len(events))()
    for e, (key, scan, flags) in zip(given, events):
        e.type = 1  # INPUT_KEYBOARD
        e.ki = Key(key, scan, flags, 0, 0)
    return ctypes.windll.user32.SendInput(len(given), given, ctypes.sizeof(Input))


class Executor:
    """Maps toolset members to real input. `on_inject` lets the takeover guard ignore our own events."""

    def __init__(self, geometry: Geometry, on_inject: Callable[[], None] | None = None,
                 type_delay: float = 0.008, should_stop: Callable[[], bool] | None = None,
                 mouse=None, keyboard=None, move_seconds: float = 0.0,
                 should_yield: Callable[[], bool] | None = None) -> None:
        self.batch_typing = keyboard is None and sys.platform == "win32"
        if self.batch_typing:
            let_go_for_the_dead()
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

    def _move(self, coord, glide: bool = True, rest: float = 0.03) -> None:
        if coord is None:
            return
        if not (isinstance(coord, (list, tuple)) and len(coord) == 2):
            raise ActionError(f"bad coordinate: {coord!r}")
        target = self.geo.to_screen(coord[0], coord[1])
        if glide and self.move_seconds > 0:
            # Glide like a hand would (ease in and out), so the user can follow it; still stoppable, and
            # the user grabbing the mouse ends it at once.
            sx, sy = self.mouse.position
            far = max(abs(target[0] - sx), abs(target[1] - sy))
            seconds = self.move_seconds * min(1.0, far / 300)  # a short way takes less, and where it is already takes nothing
            steps = max(4, int(seconds / 0.01)) if far > 2 else 1
            for i in range(1, steps):
                self._check_stop()
                if self.should_yield():
                    raise ActionError("the user took the mouse; look at the screen again before retrying")
                t = i / steps
                ease = t * t * (3 - 2 * t)
                self._mark()
                self.mouse.position = (round(sx + (target[0] - sx) * ease), round(sy + (target[1] - sy) * ease))
                time.sleep(seconds / steps)
        self._mark()
        self.mouse.position = target
        time.sleep(rest)

    def _with_modifiers(self, text: str | None, fn: Callable[[], None]) -> None:
        self._while_down(parse_combo(text) if text else [], fn)

    def _while_down(self, keys: list, fn: Callable[[], None], button: bool = False) -> None:
        """Do it with these keys down (`button`: it holds the mouse button too), noted for as long as they are."""
        with held([*_numbers(keys), *([BUTTON] if button else [])] if self.batch_typing else []):
            down = []
            try:
                for k in keys:
                    self._mark()
                    down.append(k)
                    self.kb.press(k)
                fn()
            finally:
                for k in reversed(down):
                    self._mark()
                    self.kb.release(k)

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

        if self.batch_typing:
            write([BUTTON])
        self._mark()
        self.mouse.press(Button.left)

    def do_left_mouse_up(self, p):
        from pynput.mouse import Button

        self._mark()
        self.mouse.release(Button.left)
        if self.batch_typing:
            forget()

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
                    self._move([sx + (ex - sx) * i / steps, sy + (ey - sy) * i / steps], glide=False, rest=0.03 if i == 1 else 0.012)
                time.sleep(0.12)  # a busy program takes the last place only now; let go sooner and it falls short
            finally:
                self._mark()
                self.mouse.release(Button.left)

        self._while_down(parse_combo(p["text"]) if p.get("text") else [], do, button=True)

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

    def _send_chars(self, chars: str) -> None:
        """Characters straight to Windows in one call: they arrive in order and whole, without a key each."""
        raw = chars.encode("utf-16-le")
        units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
        events = [(0, unit, 0x0004 | up) for unit in units for up in (0, 0x0002)]  # KEYEVENTF_UNICODE, KEYEVENTF_KEYUP
        sent = _send_keys(events)
        if sent != len(events):
            raise ActionError("Windows did not take the text (a window of an administrator program is in front?)")

    # Shorter text is typed; a plain Windows text field takes longer text whole.
    INSERT_FROM = 25

    def _type_long(self, text: str) -> str:
        """Put long text in at once where the field can take it. Returns what is still to be typed.

        Keys wait in the program's queue and a message overtakes them, so the first characters go in as keys:
        once they stand before the cursor, everything typed earlier has been dealt with too."""
        from .plainfield import PlainField

        field = PlainField.focused()
        if field is None:
            return text
        head, rest = text[:8], text[8:]
        was = field.state()
        self._send_chars(head)
        until = time.monotonic() + 1.0
        while time.monotonic() < until:
            now = field.state()
            if now is not None and now != was and field.before_caret(now).endswith(head):
                if self.should_yield():
                    raise ActionError("the user is typing; look at the screen again before going on")
                self._check_stop()
                return "" if field.insert(rest) else rest
            time.sleep(0.005)
        return rest

    def do_type(self, p):
        text = str(p.get("text", ""))
        if self.batch_typing and len(text) > 1:
            queue = re.findall(r"[\n\r\t]|[^\n\r\t]+", text.replace("\r\n", "\n"))[::-1]
            while queue:
                piece = queue.pop()
                self._check_stop()
                if self.should_yield():
                    raise ActionError("the user is typing; look at the screen again before going on")
                self._mark()
                if piece in "\n\r\t":
                    from pynput.keyboard import Key

                    self.kb.tap(Key.tab if piece == "\t" else Key.enter)
                elif len(piece) >= self.INSERT_FROM:
                    rest = self._type_long(piece)
                    queue += reversed([rest[i:i + 24] for i in range(0, len(rest), 24)])
                else:
                    self._send_chars(piece)
                time.sleep(self.type_delay)
            return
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
        back = _letters_go_as_they_are() if self.batch_typing and _is_a_letter(keys) else None
        try:
            for _ in range(repeat):
                self._check_stop()
                self._press_together(keys)
                time.sleep(0.02)
        finally:
            if back:
                time.sleep(0.05)  # the program takes the key a moment later
                back()

    def _press_together(self, keys: list) -> None:
        """Down and up again. On Windows in one call: pressed one by one, ctrl stayed down when Triple was ended between two."""
        codes = [getattr(k, "value", k) for k in keys]
        if self.batch_typing and all(hasattr(c, "_parameters") and (c.vk or ord(c.char) < 0x10000) for c in codes):
            told = [c._parameters(True) for c in codes] + [c._parameters(False) for c in reversed(codes)]
            events = [(e["wVk"], e["wScan"], e["dwFlags"]) for e in told]
            self._mark()
            sent = _send_keys(events)
            if sent != len(events):
                if sent:
                    _send_keys(events[len(keys):])
                raise ActionError("Windows did not take the key (the screen is locked, or it asks for permission?)")
            return
        for k in keys:
            self._mark()
            self.kb.press(k)
        for k in reversed(keys):
            self._mark()
            self.kb.release(k)

    def do_hold_key(self, p):
        keys = parse_combo(str(p.get("text", "")))
        duration = min(max(float(p.get("duration", 1)), 0), 300)

        def wait():
            end = time.monotonic() + duration
            while time.monotonic() < end:
                self._check_stop()
                self._mark()
                time.sleep(0.05)

        self._while_down(keys, wait)

    def do_wait(self, p):
        self._sleep(min(max(float(p.get("duration", 1)), 0), 300))

    def do_cursor_position(self, p):
        x, y = self.mouse.position
        sx, sy = self.geo.to_shot(x, y)
        return f"X={sx},Y={sy}"
