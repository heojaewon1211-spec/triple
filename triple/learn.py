"""Learning by being shown: the user does a task once while Triple watches, and Triple can do it again.

While learning, Triple records each click with the name of what was clicked (Windows UI Automation), the
window, and the place; typing is gathered into one step until a key such as Enter; keys and shortcuts are
steps of their own. Nothing typed into a password field is kept (the step only says a secret goes there),
nor anything that looks like a card or ID number. Skills are kept on this PC in
%APPDATA%\\triple\\skills.json. Replaying finds what was clicked by its name (the window may have moved), or at
the old place when the same thing is still there. When neither is so it stops and says which step is next,
and never clicks blindly. It goes through the same safety gate and Esc Esc as anything else.
"""

from __future__ import annotations

import copy
import json
import os
import re
import time
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json
from .memory import looks_secret
from .uia import looks_like_password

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
        self.where: dict = {}  # the window and the field that the keys go to now
        self._typed_at: dict = {}

    def _flush(self) -> None:
        if self._secret:
            self.steps.append({"action": "type", "secret": True})
        elif self._typing:
            text = "".join(self._typing)
            private = looks_secret(text) or _digits(text)
            self.steps.append({"action": "type", "secret": True} if private else {"action": "type", "text": text, **self._typed_at})
        self._typing, self._secret = [], False

    def click(self, x: int, y: int, element=None, button: str = "left") -> None:
        self._flush()
        self.steps.append(self._place("click", x, y, element, **({} if button == "left" else {"button": button})))

    def scroll(self, x: int, y: int, direction: str, amount: int, element=None) -> None:
        """Turns of the wheel in one direction are one step."""
        self._flush()
        last = self.steps[-1] if self.steps else {}
        if last.get("action") == "scroll" and last["direction"] == direction and _near(last, x, y, 40):
            last["amount"] += amount
            return
        step = self._place("scroll", x, y, element, direction=direction, amount=amount)
        for key in ("name", "kind"):  # what is under the pointer while scrolling is by chance
            step.pop(key, None)
        self.steps.append(step)

    @staticmethod
    def _place(action: str, x: int, y: int, element, **more) -> dict:
        step = {"action": action, "x": int(x), "y": int(y)}
        if element is not None:
            if getattr(element, "name", ""):
                step["name"] = element.name
            if getattr(element, "kind", ""):
                step["kind"] = element.kind
            if getattr(element, "window", ""):
                step["window"] = element.window
        return {k: step[k] for k in ("action", "name", "kind", "window", "x", "y") if k in step} | more

    def char(self, ch: str, password: bool = False) -> None:
        if password:
            if self._typing and not self._secret:
                self._flush()
            self._secret = True
            return
        if self._secret:
            self._flush()
        if not self._typing:
            self._typed_at = dict(self.where)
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
        self.steps.append({"action": "key", "keys": keys, **({} if _anywhere(keys) else self.where)})

    def finish(self) -> list[dict]:
        self._flush()
        return list(self.steps)


def _near(step: dict, x: int, y: int, within: int) -> bool:
    return abs(step["x"] - x) <= within and abs(step["y"] - y) <= within


def _anywhere(keys: str) -> bool:
    """Windows itself takes these, whatever is in front."""
    parts = set(keys.lower().split("+"))
    return "super" in parts or "alt" in parts and bool(parts & {"tab", "escape", "esc"}) or parts <= {"print", "printscreen", "print_screen"}


def _digits(text: str) -> bool:
    """Mostly digits and long: a card, account or ID number typed without a label."""
    d = sum(c.isdigit() for c in text)
    return d >= 12 and d >= 0.8 * len(text.replace(" ", "").replace("-", ""))


_NEEDS = {"click": ("x", "y"), "drag": ("x", "y", "x2", "y2"), "scroll": ("x", "y", "direction", "amount"), "type": (), "edit": ("text",),
          "key": ("keys",), "tool": ("tool", "given")}


def _is_a_task(x) -> bool:
    """The file can be changed by hand, or by a program that went wrong: what is no task in it is passed over."""
    if not isinstance(x, dict) or not isinstance(x.get("name"), str) or not x["name"].strip() or not isinstance(x.get("steps"), list) or not x["steps"] \
            or not isinstance(x.get("blanks") or {}, dict) or not isinstance(x.get("instead") or {}, dict):
        return False
    for s in x["steps"]:
        need = _NEEDS.get(s.get("action")) if isinstance(s, dict) and isinstance(s.get("action"), str) else None
        if need is None or any(k not in s for k in need) or s["action"] == "type" and not s.get("secret") and not isinstance(s.get("text"), str) \
                or any(k in s and (isinstance(s[k], bool) or not isinstance(s[k], (int, float)) or abs(s[k]) > 10 ** 6) for k in ("x", "y", "x2", "y2", "amount", "clicks")) \
                or any(k in s and not isinstance(s[k], str) for k in ("name", "kind", "window", "came_from", "field", "app", "keys", "tool", "direction", "button")) \
                or s["action"] == "tool" and not isinstance(s["given"], dict):
            return False
    return True


class Skills:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else skills_path()

    def _load(self) -> list[dict]:
        return [x for x in read_json(self.path, []) if _is_a_task(x)]

    def _save(self, items: list[dict]) -> None:
        write_json(self.path, items)

    def save(self, name: str, steps: list[dict], said: str = "", blanks: dict | None = None) -> None:
        """`said`: the sentence that starts it, word for word, when it is not only a name."""
        name = " ".join(name.split())[:80]
        if not name:
            raise ValueError("a skill needs a name")
        with locked(self.path):
            items = [x for x in self._load() if x["name"] != name]
            items.append({"name": name, "at": time.strftime("%Y-%m-%d %H:%M"), "steps": steps, **({"said": said} if said else {}),
                          **({"blanks": blanks} if blanks else {})})
            self._save(items)

    def all(self) -> list[dict]:
        return self._load()

    def set_blank(self, name: str, text: str, blank: str) -> int:
        """`text` in what the task types becomes the blank `blank`, asked for each time. How many places."""
        blank = " ".join(blank.split())[:30]
        if not text or not blank or re.search(r"[{}]", blank):
            raise ValueError("a blank needs the text it replaces and a name")
        with locked(self.path):
            items = self._load()
            for x in items:
                if x["name"].casefold() == " ".join(name.split()).casefold():
                    places = [s for s in x["steps"] if s["action"] == "type" and text in s.get("text", "")]
                    for s in places:
                        s["text"] = s["text"].replace(text, "{" + blank + "}")
                    if places:
                        x.setdefault("blanks", {})[blank] = text
                        self._save(items)
                    return len(places)
        return 0

    def get(self, name: str) -> dict | None:
        want = " ".join(name.split()).casefold()
        return next((x for x in self._load() if x["name"].casefold() == want), None)

    def remove(self, name: str) -> bool:
        with locked(self.path):
            items = self._load()
            kept = [x for x in items if x["name"].casefold() != " ".join(name.split()).casefold()]
            if len(kept) == len(items):
                return False
            self._save(kept)
            return True


    def _change(self, name: str, change) -> dict:
        with locked(self.path):
            items = self._load()
            skill = next((x for x in items if x["name"].casefold() == " ".join(name.split()).casefold()), None)
            if skill is None:
                raise ValueError("그런 배운 일이 없어요.")
            change(skill, items)
            self._save(items)
            return skill

    def saw_instead(self, name: str, step: int, new: str) -> dict | None:
        """Claude pressed `new` where step `step` (from 1) no longer found its button. The second time the same worked
        it can be offered to the user: {"name", "step", "old", "new"}; before that None."""
        offer: list[dict] = []

        def change(skill, _items):
            old = pressed_name(skill["steps"][step - 1]) if 0 < step <= len(skill["steps"]) else ""
            if not old or not new.strip() or old.casefold() == new.casefold():
                return
            seen = skill.get("instead") or {}
            same = (seen.get("step"), seen.get("old"), seen.get("new")) == (step, old, new)
            skill["instead"] = {"step": step, "old": old, "new": new, "times": seen["times"] + 1 if same else 1}
            if skill["instead"]["times"] >= 2:
                offer.append({"name": skill["name"], "step": step, "old": old, "new": new})

        try:
            self._change(name, change)
        except ValueError:  # forgotten meanwhile
            return None
        return offer[0] if offer else None

    def mend(self, name: str, step: int, old: str, new: str) -> None:
        """With the user's OK: step `step` presses `new` from now on."""
        def change(skill, _items):
            s = skill["steps"][step - 1] if 0 < step <= len(skill["steps"]) else {}
            if pressed_name(s) != old:
                raise ValueError("그 사이에 배운 일이 바뀌었어요.")
            if s["action"] == "tool":
                s["given"] = {**s["given"], "text": new}
            else:
                s["name"] = new
                s.pop("kind", None)
            skill.pop("instead", None)

        self._change(name, change)

    def edit(self, name: str, new_name: str, steps: list[dict]) -> dict:
        """Another name, steps left out, other words in a step. `steps`: [{"i": its number from 0, "text": ...}], in order."""
        def change(skill, items):
            title = " ".join(str(new_name).split())[:80]
            if not title:
                raise ValueError("이름을 적어 주세요.")
            if any(x is not skill and x["name"].casefold() == title.casefold() for x in items):
                raise ValueError("같은 이름의 배운 일이 이미 있어요.")
            numbers = [int(s["i"]) for s in steps]
            if numbers != sorted(set(numbers)) or not all(0 <= n < len(skill["steps"]) for n in numbers):
                raise ValueError("그 사이에 배운 일이 바뀌었어요. 다시 열어 주세요.")
            blanks, kept = skill.get("blanks") or {}, []
            for asked in steps:
                old = skill["steps"][int(asked["i"])]
                where, now = words_of(old), str(asked.get("text", "")).strip()
                if where is not None and "text" in asked and now != where[1]:
                    if not now or len(now) > 2000:
                        raise ValueError("빈칸으로 둘 수 없어요. 필요 없는 단계는 빼 주세요.")
                    if looks_secret(now) or _digits(now):
                        raise ValueError("비밀번호나 카드 번호 같은 것은 기억하지 않아요.")
                    if set(re.findall(r"\{[^{}]*\}|[{}]", now)) - {"{" + b + "}" for b in blanks}:
                        raise ValueError("중괄호 { }는 쓸 수 없어요.")
                    if where[0] == "text" and old["action"] != "tool":
                        old = {**old, "text": now}
                    else:
                        old = {**old, "given": {**old["given"], where[0]: now}}
                kept.append(old)
            if not any(s.get("tool") not in ("wait", "wait_until", "use_window") for s in kept):
                raise ValueError("할 일이 하나는 남아야 해요. 다 필요 없으면 지워 주세요.")
            left = {b: w for b, w in blanks.items() if any("{" + b + "}" in json.dumps(s, ensure_ascii=False) for s in kept)}
            skill.update(name=title, steps=kept, blanks=left)
            if not left:
                skill.pop("blanks")
            skill.pop("instead", None)

        return self._change(name, change)


def pressed_name(step: dict) -> str:
    """The button a step presses by its name, else ""."""
    if step.get("action") == "tool" and step.get("tool") == "press_element":
        return str(step["given"].get("text", ""))
    plain = step.get("action") == "click" and not step.get("button") and step.get("clicks", 1) == 1
    return str(step.get("name", "")) if plain else ""


_WORDS_OF = {"type_text": "text", "type_into": "text", "press_element": "text", "open_app": "name", "search_web": "words"}


def words_of(step: dict) -> tuple[str, str] | None:
    """(where, what) of the words in a step that the user may change."""
    if step.get("action") == "type" and "text" in step:
        return "text", str(step["text"])
    key = _WORDS_OF.get(str(step.get("tool"))) if step.get("action") == "tool" else None
    return (key, str(step["given"].get(key, ""))) if key else None


def fill(skill: dict, values: dict) -> list[dict]:
    """The steps with the blanks filled in."""
    from .hands import typed_in

    blanks = {b: " ".join(str(values.get(b, "")).split()) for b in skill.get("blanks", {})}

    def put(text: str) -> str:
        return re.sub(r"\{([^{}]+)\}", lambda m: blanks.get(m.group(1), m.group(0)), text)

    def filled(s: dict) -> dict:
        if s["action"] == "type" and "text" in s:
            return {**s, "text": put(s["text"])}
        s = copy.deepcopy(s)
        place = typed_in(s)
        if place:
            place[0][place[1]] = put(place[0][place[1]])
        return s

    return [filled(s) if blanks else s for s in skill["steps"]]


def describe_steps(steps: list[dict]) -> str:
    return "\n".join(f"{i}. {_describe(s)}" for i, s in enumerate(steps, 1))


def _describe(s: dict) -> str:
    action = s["action"]
    if action == "tool" and s["tool"] == "phone_do":
        return "on the phone: " + ", ".join(f"{k} {v!r}" for k, v in s["given"]["steps"][0].items())
    if action == "tool":
        return f"{s['tool']} " + ", ".join(repr(v) for v in s["given"].values())
    where = f" in {s['window']}" if s.get("window") else ""
    what = f"'{s['name']}' ({s.get('kind', '')})" if s.get("name") else "a place"
    if action == "click":
        how = {2: "double-click", 3: "triple-click"}.get(s.get("clicks", 1), "click")
        button = f"{s['button']}-" if s.get("button") else ""
        return f"{button}{how} {what} at screen ({s['x']}, {s['y']}){where}"
    if action == "drag":
        return f"drag from {what} at screen ({s['x']}, {s['y']}) to ({s['x2']}, {s['y2']}){where}"
    if action == "scroll":
        return f"scroll {s['direction']} {s['amount']} at screen ({s['x']}, {s['y']}){where}"
    if action == "type":
        return "type " + ("a password or number (ask the user)" if s.get("secret") else repr(s["text"]))
    if action == "edit":
        after = f" after {s['after']!r}" if s.get("after") else ""
        removed = f", in place of {s['removed']!r}" if s.get("removed") else ""
        return f"in the text of {what}, put {s['text']!r}{after}{removed}"
    return f"press {s['keys']}"


_STOPS = ("Blocked", "Error", "The user", "Dry run", "Guide mode", "Stopped", "Background mode")


def _app(title: str) -> str:
    """'주간보고.txt - 메모장' -> '메모장': the part of a window's title that stays when the document changes."""
    return re.split(r"\s+[-–—]\s+", title.strip())[-1].casefold()


def _app_name(title: str) -> str:
    return re.split(r"\s+[-–—]\s+", title.strip())[-1][:60]


def _same_window(a: str, b: str) -> bool:
    return not a or not b or _app(a) == _app(b)


def _in_window(want: str, title: str) -> bool:
    """Is a window titled `title` the one a step was learned in? One without a title is not known to be it: Edge's first screen
    has none, lay where Notepad had been and was clicked and typed into. A step that does not know its window goes anywhere."""
    return not want or bool(title) and _same_window(want, title)


def _find(s: dict, direct):
    """Where a recorded step's target is now: ("name", None), ("at", (x, y)) or ("", why not)."""
    want = s.get("window", "")
    at = direct.what_is_at(s["x"], s["y"])
    here = at is not None and _in_window(want, at.window)
    if s.get("name"):
        if here and at.kind == s.get("kind", at.kind) and (at.name == s["name"] or at.kind == "Document"):
            return "at", (s["x"], s["y"])  # (a document is named after its title, which changes)
        if not _in_window(want, direct.window_in_front()):
            return "", f"the window '{want}' is not in front"
        spot = direct.place_of(s["name"], s.get("kind", ""))
        return ("at", spot) if spot else ("", f"'{s['name']}' was not found, or several match")
    if here and (s["action"] == "scroll" or not at.name) or (at is None and _in_window(want, direct.window_in_front())):
        return "at", (s["x"], s["y"])
    return "", f"something else is there now ('{at.name or at.window if at else ''}')"


_CELL = re.compile(r"\$?[A-Z]{1,3}\$?\d{1,7}")


def _not_there(s: dict, direct) -> str:
    """Would what this step types or presses go elsewhere than when it was learned? "" when not, or when the step does not know (older ones)."""
    from .workapps import exe_of

    front = [w for w in (s.get("window"), s.get("came_from")) if w]
    now = direct.window_in_front() if front else ""
    if front and not any(_in_window(w, now) for w in front):
        if now:
            return f"'{_app_name(front[0])}' is not in front, '{_app_name(now)}' is"
        if not (s.get("app") and exe_of(direct._front_app()) == s["app"]):  # its own dialog without a title, then
            return f"'{_app_name(front[0])}' is not in front"
    if s.get("app"):
        exe = exe_of(direct._front_app())
        if exe and exe != s["app"]:
            return f"{s['app']} is not in front, {exe} is"
    if s.get("field"):
        name, kind = direct._focus_now() or ("", "")
        a, b = (re.sub(r"[\d\W_]+", "", w).casefold() for w in (s["field"], name))  # "제목 (3)" is the same field as "제목 (4)"
        if a and b and a != b and kind in ("Edit", "ComboBox") and not _CELL.search(name):
            return f"the cursor is in '{name[:60]}', not in '{s['field'][:60]}'"
    return ""


_ANSWERED = {"press_key", "press_element", "open_shortcut", "use_window"}  # the screen answers these: wait till it is still


def _focused(direct, most_s: float = 0.4) -> None:
    """A new window is there a moment before the place where typing goes."""
    end = time.monotonic() + most_s
    while direct._focus_now() is None and time.monotonic() < end:
        time.sleep(0.02)


def _tool(s: dict, direct, wait_s: float) -> str:
    from .hands import SAME_AGAIN

    name, given = str(s.get("tool")), s.get("given")
    if name not in SAME_AGAIN or not isinstance(given, dict):
        return f"Error: {name} cannot be done again"
    if name == "phone_do":
        from .phonehands import PhoneHands

        there = direct.__dict__.setdefault("_there", None) or PhoneHands(direct)
        direct._there = there
        return there.one(given["steps"][0])
    if name in ("press_element", "type_into"):
        given = {**given, "wait_s": wait_s}
    try:
        return str(getattr(direct, name)(**given))
    except TypeError as exc:
        return f"Error: {exc}"


def replay(steps: list[dict], direct, start: int = 1, wait_s: float = 3.0, begins=lambda i: None) -> str:
    """Do the steps again, from step `start`, through Triple's own tools (safety gate, Esc Esc, the overlay).
    Stops at a step it cannot do for certain and says how to go on. `begins` hears of every step just before it is done."""
    done = []
    total = len(steps)

    def stop(i: int, resume: bool = False) -> str:
        more = ""
        if resume:
            more = (f": look at the screen and do step {i} yourself"
                    + (f", then run_skill with start={i + 1} for the rest" if i < total else "")
                    + ". If it is not clear what to do, ask the user.")
        return "\n".join(done) + f"\nstopped at step {i}/{total}{more}"

    guard = getattr(getattr(direct, "rt", None), "guard", None)
    stops = getattr(guard, "stop_count", 0)
    for i, s in enumerate(steps, 1):
        if i < start:
            continue
        if guard is not None and hasattr(direct, "_look_for_stop"):
            direct._look_for_stop(direct.rt)
        if getattr(guard, "stop_count", 0) != stops:  # between two steps
            from .direct import STOPPED

            done.append(f"{i}. {STOPPED}")
            return stop(i)
        begins(i)
        action = s["action"]
        if s.get("secret"):
            done.append(f"{i}. a password or private number goes here: ask the user, Triple did not keep it")
            return stop(i) + (f"; after the user has typed it, run_skill with start={i + 1}" if i < total else "")
        if action == "edit":
            done.append(f"{i}. {_describe(s)}")
            return stop(i, resume=True)
        if action in ("type", "key") or s.get("app"):  # another window may have come up, and would get the words and the Enter
            deadline = time.monotonic() + wait_s
            while (why := _not_there(s, direct)) and time.monotonic() <= deadline:
                time.sleep(0.2)
            if why:
                done.append(f"{i}. {_describe(s)}: not done, {why}")
                return stop(i, resume=True)
        if action in ("click", "drag", "scroll"):
            deadline = time.monotonic() + wait_s
            while True:  # a window or a menu may still be opening
                how, spot = _find(s, direct)
                if how or time.monotonic() > deadline:
                    break
                time.sleep(0.3)
            if not how:
                done.append(f"{i}. {_describe(s)}: not done, {spot}")
                return stop(i, resume=True)
            if action == "click":
                simple = s.get("name") and not s.get("button") and s.get("clicks", 1) == 1 \
                    and _in_window(s.get("window", ""), direct.window_in_front())
                result = direct.press_element(s["name"]) if simple else "No name"
                if simple and result.startswith(("No ", "Error")):  # it was there a moment ago: is it still, or is that place another window's now?
                    how, spot = _find(s, direct)
                    if not how:
                        done.append(f"{i}. {_describe(s)}: not done, {spot}")
                        return stop(i, resume=True)
                if result.startswith(("No ", "More than one", "Accessibility", "Error")):
                    result = direct.click(*direct.screen_to_shot(*spot), button=s.get("button", "left"),
                                          clicks=s.get("clicks", 1))
            elif action == "drag":
                x2, y2 = s["x2"] + spot[0] - s["x"], s["y2"] + spot[1] - s["y"]
                result = direct.drag(*direct.screen_to_shot(*spot), *direct.screen_to_shot(x2, y2))
            else:
                result = direct.scroll(*direct.screen_to_shot(*spot), direction=s["direction"], amount=s["amount"])
        elif action == "type":
            result = direct.type_text(s["text"])
        elif action == "tool":  # a step Claude took, by name (triple.hands)
            result = _tool(s, direct, wait_s)
            if result.startswith(("No ", "More than one", "Accessibility", "started", "That is a password")):
                done.append(f"{i}. {_describe(s)}: {result}")
                return stop(i, resume=True)
        else:
            result = direct.press_key(s["keys"])
        done.append(f"{i}. {action}: {result}")
        if result.startswith(_STOPS):
            return stop(i)
        if action == "tool":
            if i < total and s["tool"] in _ANSWERED:
                direct.settle()
            elif i < total and s["tool"] == "open_app":
                _focused(direct)
        elif action != "type":
            direct.settle()
    return "\n".join(done) + f"\ndone: {total}/{total} steps"


# Keys that only move about in a text or change it: what the field ends up holding already has their effect.
_EDITING = {"backspace", "delete", "left", "right", "up", "down", "home", "end", "page_up", "page_down"}
_EDITING_SHORTCUTS = {"ctrl+a", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+y"}


def _edits(keys: str) -> bool:
    keys = keys.lower()
    return keys in _EDITING_SHORTCUTS or keys.split("+")[-1] in _EDITING and "alt" not in keys


class LiveRecorder:
    """Watches the user while Triple learns. The keyboard and mouse hooks call on_click, on_release, on_scroll,
    on_char and on_key, in order, on one thread.

    What a text field ends up holding is read from the field itself when the user leaves it (a click
    elsewhere, Tab, a shortcut, the end): Korean typed through the IME never reaches a keyboard hook as
    characters, and at the moment a key is pressed the window has not yet taken the keys before it. Line
    breaks typed with Enter are part of that text; in a one-line field Enter stays a key after the text (it
    submits). When the user goes on typing after Tab or a shortcut, the field is the one that has the focus,
    so a password reached with Tab is known as one. Ctrl+Alt+S ends learning."""

    STOP = "ctrl+alt+s"
    _TYPED = ("Edit", "Document", "ComboBox")
    DOUBLE_S = 0.5  # Windows' own default for a double-click
    DRAG_PX = 8

    def __init__(self, uia, on_stop=lambda: None, pause: float = 0.0) -> None:
        self.uia, self._on_stop = uia, on_stop
        self.pause = pause  # seconds given to the window to take a key before its field is read
        self.builder = StepBuilder()
        self._field = None  # (element, its value when the user went into it, where its steps start)
        self._chars = 0  # characters the keyboard hook saw in this field
        self._known = False  # the element that has the focus has been looked up
        self._secret = False  # what is typed now is a password, or it is not known not to be one
        self._pressed = None  # the click step of the mouse button that is down, or was last
        self._pressed_at = None
        self._ended = False
        self._look = False  # the focus may have moved by itself (Enter in a sign-in page)
        self._last_char = 0.0
        self._sent: str | None = None  # what the field held when Enter was pressed: a chat empties it then
        self._in = ""  # the window that had the keys last

    # text fields -------------------------------------------------------------------------------
    def _enter(self, element) -> None:
        self._known, self._chars, self._field = True, 0, None
        self._secret = element is not None and looks_like_password(element)
        if element is None or getattr(element, "kind", "") not in self._TYPED:
            return
        try:
            before = "" if self._secret else self.uia.value_of(element) or ""
        except Exception:  # noqa: BLE001
            return
        self._field = (element, before, len(self.builder.steps))

    def _place(self) -> dict:
        """Where a key goes. It is looked up a moment after the key, which may have closed the window or opened another: then both are kept."""
        try:
            now = str(self.uia.foreground_title() or "") if hasattr(self.uia, "foreground_title") else ""
        except Exception:  # noqa: BLE001 - not known
            now = ""
        before, self._in = self._in, now
        now, before = (w if not looks_secret(w) else "" for w in (now, before))
        place = {"window": now} if now else {}
        if now and before and not _same_window(before, now):
            place["came_from"] = before
        element = self._field[0] if self._field is not None else None
        name = " ".join(str(getattr(element, "name", "") or "").split())
        if now and name and getattr(element, "kind", "") in ("Edit", "ComboBox") and len(name) <= 80 and not looks_secret(name) and not _CELL.search(name):
            place["field"] = name
        return place

    def _enter_focused(self) -> None:
        """Typing goes on without a click first: into whatever has the focus."""
        find = getattr(self.uia, "describe_focused", None)
        if find is None:
            self._known = True
            return
        try:
            element = find()
        except Exception:  # noqa: BLE001
            element = None
        self._enter(element)
        self._secret = self._secret or element is None  # not known: it could be a password, so it is not kept

    def _check_password(self) -> None:
        """Pages move the focus by themselves, from the name to the password for one."""
        if self._secret or not hasattr(self.uia, "describe_focused"):
            return
        try:
            element = self.uia.describe_focused()
        except Exception:  # noqa: BLE001 - as it was
            return
        if element is not None and looks_like_password(element):
            self._leave_field()
            self._enter(element)

    def _leave_field(self) -> None:
        field, self._field, self._known, self._secret = self._field, None, False, False
        sent, self._sent = self._sent, None
        b = self.builder
        b._flush()
        if field is None:
            return
        element, before, mark = field
        if looks_like_password(element):
            return  # what was typed is already a secret step
        try:
            after = self.uia.value_of(element)
        except Exception:  # noqa: BLE001 - keep what the keyboard hook saw
            after = None
        if after is None:
            return
        if not after and sent:
            after = sent
        before, after = (v.replace("\r\n", "\n").replace("\r", "\n") for v in (before, after))
        in_field = b.steps[mark:]
        enters = [s for s in in_field if s["action"] == "key" and s["keys"] == "Return"]
        others = [s for s in in_field if s["action"] == "key" and s not in enters and not _edits(s["keys"])]
        pasted = [s for s in in_field if s["action"] == "key" and s["keys"] == "ctrl+v"]
        if pasted and not self._chars:  # only pasted: what the clipboard holds then, not what it held today
            b.steps[mark:] = [s for s in in_field if s["action"] == "key"]
            return
        wrote, multiline = _written(before, after, element)
        place = next((p for s in in_field if (p := {k: s[k] for k in ("window", "came_from", "field") if k in s})), {})
        wrote = [{**s, **place} if s["action"] in ("type", "key") and not s.get("secret") else s for s in wrote]
        b.steps[mark:] = wrote + ([] if multiline else enters) + others

    # the mouse ---------------------------------------------------------------------------------
    def _at(self, x: int, y: int):
        try:
            return self.uia.describe_at(x, y)
        except Exception:  # noqa: BLE001 - the place alone can still be replayed
            return None

    def on_click(self, x: int, y: int, button: str = "left", at: float | None = None) -> None:
        if self._ended:
            return
        last, before = self._pressed, self._pressed_at
        self._pressed_at = at
        if (last is not None and button == "left" and at is not None and before is not None
                and at - before <= self.DOUBLE_S and self.builder.steps and self.builder.steps[-1] is last
                and not self.builder._typing and _near(last, x, y, 4) and last.get("clicks", 1) < 3):
            last["clicks"] = last.get("clicks", 1) + 1
            return
        self._leave_field()
        element = self._at(x, y)
        self._pressed = None
        if getattr(element, "own", False):  # Triple's own window is not part of the task
            return
        self.builder.click(x, y, element, button)
        self._in = getattr(element, "window", "") or self._in
        if button == "left":
            self._pressed = self.builder.steps[-1]
            self._enter(element)
        if self._field is None and not self._secret:
            self._known = False  # a button can open a dialog with a field of its own

    def on_release(self, x: int, y: int) -> None:
        """The left button came up: somewhere else than it went down, it was a drag."""
        step = self._pressed
        if self._ended or step is None or step["action"] != "click" or _near(step, x, y, self.DRAG_PX):
            return
        step.pop("clicks", None)
        step.update(action="drag", x2=int(x), y2=int(y))

    def on_scroll(self, x: int, y: int, dx: int, dy: int) -> None:
        if self._ended or not (dx or dy):
            return
        direction = ("up" if dy > 0 else "down") if dy else ("right" if dx > 0 else "left")
        last = self.builder.steps[-1] if self.builder.steps else {}
        element = None
        if not (last.get("action") == "scroll" and last["direction"] == direction and _near(last, x, y, 40)):
            self._leave_field()
            element = self._at(x, y)
            if getattr(element, "own", False):
                return
        self.builder.scroll(x, y, direction, abs(int(dy or dx)), element)

    # the keyboard ------------------------------------------------------------------------------
    def on_char(self, ch: str) -> None:
        if self._ended:
            return
        now = time.monotonic()
        if not self._known:
            self._enter_focused()
        elif self._look or now - self._last_char > 0.7:
            if self._look and self._sent and self._emptied():  # the next message in the same box
                element = self._field[0]
                self._leave_field()
                self._enter(element)
                if self._field is not None:  # empty before this letter, which may be in it by now
                    self._field = (element, "", self._field[2])
            self._check_password()
        self._look, self._last_char = False, now
        self._chars += 1
        if not self.builder._typing:
            self.builder.where = self._place()
        self.builder.char(ch, password=self._secret)

    def on_key(self, name: str) -> None:
        if self._ended:
            return
        low = name.lower()
        if low == self.STOP:
            self._wait()
            self._leave_field()
            self._ended = True
            self._on_stop()
            return
        if low == "space":
            self.on_char(" ")
            return
        if low in ("tab", "shift+tab", "esc") or ("ctrl" in low or "alt" in low or "super" in low) and not _edits(low) \
                and low not in ("ctrl+c", "ctrl+b", "ctrl+i", "ctrl+u"):
            self._wait()
            self._leave_field()  # the key can move the focus: a dialog, the next field
        elif low == "enter":
            self._look = True
            if self._field is not None and not self._secret:
                try:
                    self._sent = self.uia.value_of(self._field[0]) or None
                except Exception:  # noqa: BLE001 - it does not say
                    self._sent = None
            self._known = self._known and self._field is not None
        elif not self._known and _edits(low):
            self._enter_focused()
        self.builder.where = self._place()
        self.builder.key(name)

    def _emptied(self) -> bool:
        try:
            if self._field is None:
                return False
            now = self.uia.value_of(self._field[0])
            return now is not None and len(now) < min(2, len(self._sent))
        except Exception:  # noqa: BLE001 - it does not say
            return False

    def _wait(self) -> None:
        if self.pause:
            time.sleep(self.pause)

    def finish(self) -> list[dict]:
        self._leave_field()
        return self.builder.finish()


def _written(before: str, after: str, element) -> tuple[list[dict], bool]:
    """The steps that turn a field's text `before` into `after`, and whether what was written has lines."""
    if before == after:
        return [], False
    head = len(os.path.commonprefix([before, after]))
    tail = len(os.path.commonprefix([before[head:][::-1], after[head:][::-1]]))
    text, removed = after[head:len(after) - tail], before[head:len(before) - tail]
    if not before:
        text = after.lstrip("\n") if "\n" in after else after
    keys = []
    if before and not removed and not tail:
        keys = ["ctrl+End"]  # added at the end
    elif before and not removed and not head:
        keys = ["ctrl+Home"]
    elif before and not head and not tail:
        keys, text = ["ctrl+a"], after  # all of it replaced
        if not after:
            keys = ["ctrl+a", "Delete"]
    multiline = "\n" in text
    if looks_secret(text) or _digits(text) or looks_secret(after) and not looks_secret(before):
        return [{"action": "type", "secret": True}], multiline
    if before and not keys:  # in the middle: the next text will differ, so Claude puts it in, not a blind replay
        near = before[max(0, head - 30):head]
        step = {"action": "edit", "text": text}
        if near and not looks_secret(near) and not _digits(near):
            step["after"] = near
        if removed and not looks_secret(removed) and not _digits(removed):
            step["removed"] = removed[:200]
        for key in ("name", "kind", "window"):
            if getattr(element, key, ""):
                step[key] = getattr(element, key)
        return [step], multiline
    return [{"action": "key", "keys": k} for k in keys] + ([{"action": "type", "text": text}] if text else []), multiline


_MODIFIER_KEYS = {"ctrl", "ctrl_l", "ctrl_r", "alt", "alt_l", "alt_r", "alt_gr", "shift", "shift_l", "shift_r",
                  "cmd", "cmd_l", "cmd_r"}


def key_event(char: str | None, vk: int | None, special: str | None, mods: set[str]):
    """One key from the hook: ("char", "a"), ("key", "ctrl+s") or None for a modifier alone. With Ctrl or
    Alt held, Windows hands over a control character, so the letter comes from the virtual-key code."""
    held = [name for m, name in (("ctrl", "ctrl"), ("alt", "alt"), ("cmd", "super")) if m in mods]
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
    """Start the Windows (pynput) mouse and keyboard hooks for a recorder; returns a function that stops them.

    Windows drops a hook that answers slowly, and asking an app what is under the pointer can be slow. So one
    thread of its own does that, in order; a click waits for it only briefly, to have the window as it was
    before the click reached it."""
    from concurrent.futures import ThreadPoolExecutor

    from pynput import keyboard, mouse

    mods: set[str] = set()
    alone = [False]  # the Windows key went down and nothing else since: it opens Start when it comes up
    worker = ThreadPoolExecutor(1, thread_name_prefix="triple-learn")

    def later(fn, *args, wait: float = 0.0) -> None:
        try:
            job = worker.submit(fn, *args)
            if wait:
                job.result(wait)
        except Exception:  # noqa: BLE001 - slow (it goes on in its thread), failed or stopped: never hold up the PC
            pass

    def on_click(x, y, button, pressed):
        if pressed and button in (mouse.Button.left, mouse.Button.right, mouse.Button.middle):
            later(recorder.on_click, int(x), int(y), button.name, time.monotonic(), wait=0.2)
        elif not pressed and button == mouse.Button.left:
            later(recorder.on_release, int(x), int(y))

    def on_scroll(x, y, dx, dy):
        later(recorder.on_scroll, int(x), int(y), int(dx), int(dy))

    def base(name: str) -> str:
        return {"ctrl_l": "ctrl", "ctrl_r": "ctrl", "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
                "shift_l": "shift", "shift_r": "shift", "cmd_l": "cmd", "cmd_r": "cmd"}.get(name, name)

    def on_press(key):
        special = getattr(key, "name", None)
        if special in _MODIFIER_KEYS:
            alone[0] = base(special) == "cmd"
            mods.add(base(special))
            return
        alone[0] = False
        event = key_event(getattr(key, "char", None), getattr(key, "vk", None), special, mods)
        if event is None:
            return
        kind, value = event
        later(recorder.on_char if kind == "char" else recorder.on_key, value)

    def on_release(key):
        special = getattr(key, "name", None)
        if special in _MODIFIER_KEYS:
            mods.discard(base(special))
            if base(special) == "cmd" and alone[0]:
                alone[0] = False
                later(recorder.on_key, "super")

    m = mouse.Listener(on_click=on_click, on_scroll=on_scroll)
    k = keyboard.Listener(on_press=on_press, on_release=on_release)
    m.start()
    k.start()

    def stop() -> None:
        m.stop()
        k.stop()
        later(lambda: None, wait=5.0)  # what was done just before is still being looked at
        worker.shutdown(wait=False)

    return stop
