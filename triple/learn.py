"""Learning by being shown: the user does a task once while Triple watches, and Triple can do it again.

While learning, Triple records each click with the name of what was clicked (Windows UI Automation), the
window, and the place; typing is gathered into one step until a key such as Enter; keys and shortcuts are
steps of their own. Nothing typed into a password field is kept (the step only says a secret goes there),
nor anything that looks like a card or ID number. Skills are kept on this PC in
%APPDATA%\\triple\\skills.json. Replaying presses by name where it can (the window may have moved), clicks
the place otherwise, and goes through the same safety gate and Esc Esc as anything else.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from .config import default_config_path
from .memory import looks_secret

_LOCK = threading.Lock()
_KEY_NAMES = {"enter": "Return", "return": "Return", "tab": "Tab", "esc": "Escape", "escape": "Escape",
              "delete": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
              "home": "Home", "end": "End", "page_up": "Page_Up", "page_down": "Page_Down"}


def skills_path() -> Path:
    return default_config_path().with_name("skills.json")


class StepBuilder:
    """Turns what the user does into steps."""

    def __init__(self) -> None:
        self.steps: list[dict] = []
        self._typing: list[str] = []
        self._secret = False

    def _flush(self) -> None:
        if self._secret:
            self.steps.append({"action": "type", "secret": True})
        elif self._typing:
            text = "".join(self._typing)
            private = looks_secret(text) or _digits(text)
            self.steps.append({"action": "type", "secret": True} if private else {"action": "type", "text": text})
        self._typing, self._secret = [], False

    def click(self, x: int, y: int, element=None) -> None:
        self._flush()
        step = {"action": "click", "x": int(x), "y": int(y)}
        if element is not None:
            if getattr(element, "name", ""):
                step["name"] = element.name
            if getattr(element, "kind", ""):
                step["kind"] = element.kind
            if getattr(element, "window", ""):
                step["window"] = element.window
        self.steps.append({k: step[k] for k in ("action", "name", "kind", "window", "x", "y") if k in step})

    def char(self, ch: str, password: bool = False) -> None:
        if password:
            if self._typing and not self._secret:
                self._flush()
            self._secret = True
            return
        if self._secret:
            self._flush()
        self._typing.append(ch)

    def key(self, name: str) -> None:
        name = name.lower()
        if name == "backspace" and self._typing and not self._secret:
            self._typing.pop()
            return
        if name == "space":
            self.char(" ")
            return
        self._flush()
        keys = "+".join(_KEY_NAMES.get(p, p) for p in name.split("+"))
        self.steps.append({"action": "key", "keys": keys})

    def finish(self) -> list[dict]:
        self._flush()
        return list(self.steps)


def _digits(text: str) -> bool:
    """Mostly digits and long: a card, account or ID number typed without a label."""
    d = sum(c.isdigit() for c in text)
    return d >= 12 and d >= 0.8 * len(text.replace(" ", "").replace("-", ""))


class Skills:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else skills_path()

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def save(self, name: str, steps: list[dict]) -> None:
        name = " ".join(name.split())[:80]
        if not name:
            raise ValueError("a skill needs a name")
        with _LOCK:
            items = [x for x in self._load() if x["name"] != name]
            items.append({"name": name, "at": time.strftime("%Y-%m-%d %H:%M"), "steps": steps})
            self._save(items)

    def all(self) -> list[dict]:
        return self._load()

    def get(self, name: str) -> dict | None:
        want = " ".join(name.split()).casefold()
        return next((x for x in self._load() if x["name"].casefold() == want), None)

    def remove(self, name: str) -> bool:
        with _LOCK:
            items = self._load()
            kept = [x for x in items if x["name"].casefold() != " ".join(name.split()).casefold()]
            if len(kept) == len(items):
                return False
            self._save(kept)
            return True


def describe_steps(steps: list[dict]) -> str:
    lines = []
    for i, s in enumerate(steps, 1):
        if s["action"] == "click":
            what = f"'{s['name']}' ({s.get('kind', '')})" if s.get("name") else "a place"
            lines.append(f"{i}. click {what} at screen ({s['x']}, {s['y']})" +
                         (f" in {s['window']}" if s.get("window") else ""))
        elif s["action"] == "type":
            lines.append(f"{i}. type " + ("a password or number (ask the user)" if s.get("secret") else repr(s["text"])))
        else:
            lines.append(f"{i}. press {s['keys']}")
    return "\n".join(lines)


_STOPS = ("Blocked", "Error", "The user", "Dry run")


def replay(steps: list[dict], direct) -> str:
    """Do the steps again through Triple's own tools (safety gate, Esc Esc, the overlay)."""
    done = []
    for i, s in enumerate(steps, 1):
        if s["action"] == "type" and s.get("secret"):
            done.append(f"{i}. a password or private number goes here: ask the user, Triple did not keep it")
            return "\n".join(done) + f"\nstopped at step {i}/{len(steps)}"
        if s["action"] == "click":
            result = direct.press_element(s["name"]) if s.get("name") else "No name"
            if result.startswith(("No ", "More than one", "Accessibility")):
                result = direct.click(*direct.screen_to_shot(s["x"], s["y"]))
        elif s["action"] == "type":
            result = direct.type_text(s["text"])
        else:
            result = direct.press_key(s["keys"])
        done.append(f"{i}. {s['action']}: {result}")
        if result.startswith(_STOPS):
            return "\n".join(done) + f"\nstopped at step {i}/{len(steps)}"
        if s["action"] in ("click", "key"):
            direct.settle()
    return "\n".join(done) + f"\ndone: {len(steps)}/{len(steps)} steps"


class LiveRecorder:
    """Watches the user while Triple learns. The keyboard and mouse hooks call on_click, on_char and on_key.

    What a text field ends up holding is read from the field itself when the user leaves it (a click
    elsewhere, Tab, the end): Korean typed through the IME never reaches a keyboard hook as characters, and
    at the moment a key is pressed the window has not yet taken the keys before it. Line breaks typed with
    Enter are part of that text; in a one-line field Enter stays a key after the text (it submits).
    Ctrl+Alt+S ends learning."""

    STOP = "ctrl+alt+s"
    _TYPED = ("Edit", "Document", "ComboBox")

    def __init__(self, uia, on_stop=lambda: None) -> None:
        self.uia, self._on_stop = uia, on_stop
        self.builder = StepBuilder()
        self._field = None  # (element, its value when the user went into it, where its steps start)

    def _leave_field(self) -> None:
        if self._field is None:
            return
        element, before, mark = self._field
        self._field = None
        b = self.builder
        b._flush()
        if getattr(element, "is_password", False):
            return  # what was typed is already a secret step
        try:
            after = self.uia.value_of(element)
        except Exception:  # noqa: BLE001 - keep what the keyboard hook saw
            after = None
        if after is None:
            return
        added = after[len(before):] if before and after.startswith(before) else after
        text = added.replace("\r\n", "\n").replace("\r", "\n")
        multiline = "\n" in text
        if multiline:
            text = text.lstrip("\n") if not before else text
        in_field = b.steps[mark:]
        enters = [s for s in in_field if s == {"action": "key", "keys": "Return"}]
        others = [s for s in in_field if s["action"] == "key" and s not in enters]
        typed = []
        if text:
            typed = [{"action": "type", "secret": True} if looks_secret(text) or _digits(text)
                     else {"action": "type", "text": text}]
        b.steps[mark:] = others + typed + ([] if multiline else enters)

    def on_click(self, x: int, y: int) -> None:
        self._leave_field()
        try:
            element = self.uia.describe_at(x, y)
        except Exception:  # noqa: BLE001 - the place alone still replays
            element = None
        self.builder.click(x, y, element)
        if element is not None and getattr(element, "kind", "") in self._TYPED:
            try:
                self._field = (element, self.uia.value_of(element) or "", len(self.builder.steps))
            except Exception:  # noqa: BLE001
                self._field = None

    def on_char(self, ch: str) -> None:
        password = bool(self._field and getattr(self._field[0], "is_password", False))
        self.builder.char(ch, password=password)

    def on_key(self, name: str) -> None:
        if name.lower() == self.STOP:
            self._on_stop()
            return
        if name.lower() == "tab":
            self._leave_field()
        self.builder.key(name)

    def finish(self) -> list[dict]:
        self._leave_field()
        return self.builder.finish()


_MODIFIER_KEYS = {"ctrl", "ctrl_l", "ctrl_r", "alt", "alt_l", "alt_r", "alt_gr", "shift", "shift_l", "shift_r",
                  "cmd", "cmd_l", "cmd_r"}


def key_event(char: str | None, vk: int | None, special: str | None, mods: set[str]):
    """One key from the hook: ("char", "a"), ("key", "ctrl+s") or None for a modifier alone. With Ctrl or
    Alt held, Windows hands over a control character, so the letter comes from the virtual-key code."""
    held = [m for m in ("ctrl", "alt") if m in mods]
    if special is not None:
        if special in _MODIFIER_KEYS:
            return None
        name = "+".join(held + (["shift"] if "shift" in mods and special != "space" else []) + [special])
        return ("key", name)
    if held:
        letter = chr(vk).lower() if vk is not None and 0x30 <= vk <= 0x5A else (char or "").lower()
        return ("key", "+".join(held + [letter])) if letter else None
    return ("char", char) if char else None


def hook(recorder: "LiveRecorder"):
    """Start the Windows (pynput) mouse and keyboard hooks for a recorder; returns a function that stops them."""
    from pynput import keyboard, mouse

    mods: set[str] = set()

    def on_click(x, y, button, pressed):
        if pressed and button == mouse.Button.left:
            recorder.on_click(int(x), int(y))

    def base(name: str) -> str:
        return {"ctrl_l": "ctrl", "ctrl_r": "ctrl", "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
                "shift_l": "shift", "shift_r": "shift"}.get(name, name)

    def on_press(key):
        special = getattr(key, "name", None)
        if special in _MODIFIER_KEYS:
            mods.add(base(special))
            return
        event = key_event(getattr(key, "char", None), getattr(key, "vk", None), special, mods)
        if event is None:
            return
        kind, value = event
        recorder.on_char(value) if kind == "char" else recorder.on_key(value)

    def on_release(key):
        special = getattr(key, "name", None)
        if special in _MODIFIER_KEYS:
            mods.discard(base(special))

    m = mouse.Listener(on_click=on_click)
    k = keyboard.Listener(on_press=on_press, on_release=on_release)
    m.start()
    k.start()

    def stop() -> None:
        m.stop()
        k.stop()

    return stop
