"""Ahead: what can be done while the user is still speaking.

"크롬 들어가서 이메일에 들어간 후 ..." opens Chrome when "들어가서" is heard and the mail when "들어간 후" is heard.
The words so far are cut at their verbs into pieces, and the pieces are done in their order, each as soon as its verb
is there. Only what can be taken back is done early: opening, switching and scrolling; and a button whose exact name is
on the screen is pressed once the user goes on to something else. Never writing, sending, deleting or paying: those wait for the whole sentence.
When the whole sentence says something else, what was done is taken back.
"""

from __future__ import annotations

import re
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .instant import _squash, find_shortcut, folder_in, forbids, match_instant, mentions_shortcut, window_in

# One verb: how it goes on (열고), how it asks (열어), how it is over (연 다음에).
_VERBS = {
    "open": [("들어\\s?가고", "들어\\s?가", "들어\\s?간"), ("열고", "열어", "연"), ("켜고", "켜", "켠"),
             ("실행\\s?하고", "실행\\s?해", "실행\\s?한"), ("띄우고", "띄워", "띄운"), ("접속\\s?하고", "접속\\s?해", "접속\\s?한"),
             ("이동\\s?하고", "이동\\s?해", "이동\\s?한"), ("넘어\\s?가고", "넘어\\s?가", "넘어\\s?간"),
             ("(?<=[로에]\\s)가고", "(?<=[로에]\\s)가", "(?<=[로에]\\s)간")],
    "press": [("누르고", "눌러", "누른"), ("클릭\\s?하고", "클릭\\s?해", "클릭\\s?한"), ("선택\\s?하고", "선택\\s?해", "선택\\s?한")],
    "move": [("내리고", "내려", "내린"), ("올리고", "올려", "올린"), ("바꾸고", "바꿔", "바꾼")],
}
_GOES_ON = r"(?:\s?나서|\s?나면)?"
_ASKS = r"(?:서|\s?(?:줘요|줘|주세요|주시고|주고|줄래요?|둬|봐|가지고))?"
_OVER = r"\s?(?:후에?|다음에?|뒤에?)"
_END = r"(?=$|[\s,.!?~…])"
_NOT_YET = r"(?!\s(?:봤|본\s|볼\s|있|놓은|둔\s|싶))"  # "열어 봤어?", "열고 싶은데"
_VERB = re.compile("|".join(
    f"(?P<{kind}{i}>(?<![가-힣])(?:{on}{_GOES_ON}|{asks}{_ASKS}|{over}{_OVER}))" + _END + _NOT_YET
    for kind, forms in _VERBS.items() for i, (on, asks, over) in enumerate(forms)))
# What is said not to be done ends there: "크롬 열지 말고", "저장 말고", "로그인 누르지 마".
_CUT = re.compile(r"\S*지\s?(?:말고|마세요|마요|마|말아\S*|말자|않고)" + _END + r"|(?:^|(?<=\s))\S+(?:\s?버튼)?\s?말고" + _END)
_TAKES_BACK = re.compile(r"(?:^|(?<=[\s,.]))(?:아니야|아니요|아니|아냐|잠깐만?)" + _END)
_CANCELS = re.compile(r"^[\s,.]*취소(?:해\S*|할\S*)?[\s.!]*$")
_FIRST_WORDS_S = 1.5
_NOTHING_BUT_BACK = re.compile(r"[\s,.!?…~]*(?:(?:아니(?:다|야|요|에요)?|아|어|음|잠깐만?|잠시만|취소(?:해|할게|할래)?|하지\s?마|누르지\s?마|그만|됐어|말고|그거|그건|안\s?돼|(?:줘|요|세요))[\s,.!?…~]*)+")
_TURNS = re.compile(r"말고|지\s?마|아니|하지|취소|잠깐|안\s?돼|않")
_LEADS = re.compile(r"^(?:그리고\s?나서|그리고|그런\s?다음에?|그럼|그러면|그\s?다음에?|다음에|일단|우선|먼저|이제|자|음+|어+|저기|좀|빨리|"
                    r"한번|트리플[아,]*|내|제|나|거기서|여기서)(?:[\s,.]+)")
_TRAILS = re.compile(r"\s*(?:으로|로|에다가?|에|을|를|좀)$")
_KIND_WORDS = re.compile(r"\s*(?:사이트|홈페이지|프로그램|앱|어플|창)$")
_BUTTON_WORDS = re.compile(r"\s*(?:버튼|메뉴|링크|탭|항목|아이콘|체크박스)$")
_IN = re.compile(r"^(.{1,20}?)에서\s+")
_YES = {"예", "네", "확인", "yes", "ok", "okay", "동의", "허용", "계속"}  # to what, the button does not say
_EASY_KEYS = {"다음 탭", "이전 탭", "새 탭", "창 바꾸기", "뒤로", "앞으로"}
_BACK_AGAIN = {"다음 탭": "ctrl+shift+Tab", "이전 탭": "ctrl+Tab", "뒤로": "alt+Right", "앞으로": "alt+Left",
               "창 바꾸기": "alt+Tab"}


@dataclass(frozen=True)
class Piece:
    kind: str     # open, press, move
    what: str     # the words before the verb, without what only leads or trails
    verb: str
    start: int
    end: int
    settled: bool  # more was said after it, or the verb cannot turn into its opposite any more


def _bare(words: str) -> str:
    words = words.strip(" ,.!?~…")
    while (m := _LEADS.match(words)):
        words = words[m.end():]
    return words.strip(" ,.!?~…\"'“”‘’")


def _name(words: str, also: re.Pattern) -> str:
    """이메일 in "이메일 사이트에", 로그인 in "로그인 버튼을"."""
    words = _TRAILS.sub("", words)
    return _TRAILS.sub("", also.sub("", words)).strip(" \"'“”‘’")


def pieces(text: str) -> list[Piece]:
    """What the words say to do, in order, without what they say not to do."""
    marks = [(m.start(), m.end(), "verb", m) for m in _VERB.finditer(text)]
    marks += [(m.start(), m.end(), "cut", m) for m in _CUT.finditer(text)]
    marks += [(m.start(), m.end(), "back", m) for m in _TAKES_BACK.finditer(text)]
    out: list[Piece] = []
    at = 0
    for start, end, sort, m in sorted(marks, key=lambda x: (x[0], x[1])):
        if start < at:
            continue
        if sort == "verb":
            verb = m.group()
            rest = text[end:].strip(" ,.!?~…")
            goes_on = re.search(r"(?:고|서|나서|나면|후에?|다음에?|뒤에?|줘요|줘|주세요)$", verb) is not None
            out.append(Piece(m.lastgroup.rstrip("0123456789"), _bare(text[at:start]), verb, at, end, goes_on or bool(rest)))
        elif sort == "back" and out:
            out.pop()
        at = end
    if out and _CANCELS.match(text[out[-1].end:]):
        out.pop()
    return out


@dataclass
class Done:
    """One thing done while the user was speaking."""

    key: str  # what it was done to
    label: str
    piece: Piece | None  # None: only named, no verb yet
    back: Callable[[], bool] | None = None
    waiting: bool = False  # started, its window not there yet


@dataclass
class Sentence:
    """What belongs to one sentence: the next one never changes it."""

    text: str = ""
    quick: str = ""  # from the faster ears (triple.fastears), which miss more: only for openings
    called: bool = False
    over: bool = False
    running: bool = False
    moving: bool = False  # the screen may still be changing from the last step
    stopped: bool = False
    done: list[Done] = field(default_factory=list)
    shown: set = field(default_factory=set)
    begun: float = 0.0
    heard: int = 0  # how many times the words so far were written down
    followed: dict = field(default_factory=dict)  # a button: when the user was first heard to go on after it
    said: str = ""  # all of it, also when it was not for Triple
    said_times: int = 0
    spent: bool = False  # it took back the button of the sentence before


@dataclass
class Outcome:
    rest: str                 # what is still to be done, in the user's words ("" when all is done)
    labels: list[str]         # what was done early and stands
    undone: list[str]         # done early, not wanted, taken back
    left: list[str]           # not wanted, and could not be taken back
    stopped: bool = False
    waiting: str = ""
    taken_back: str = ""  # the button at its end that was not pressed: the user spoke on and took it back

    @property
    def note(self) -> str:
        """For Claude, with the whole sentence."""
        parts = []
        if self.labels:
            parts.append("Triple already did while the user was still speaking: " + ", ".join(self.labels)
                         + ". Do only what is left" + (f": {self.rest}" if self.rest else ""))
        if self.waiting:
            parts.append(f"the window of {self.waiting} had not come yet")
        if self.undone:
            parts.append("done too early and taken back: " + ", ".join(self.undone))
        if self.left:
            parts.append("done too early by Triple, not wanted by the user: " + ", ".join(self.left)
                         + "; put it right if it matters")
        return f"\n({'. '.join(parts)}.)" if parts else ""


def _spawn(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, name="triple-ahead", daemon=True).start()


class Ahead:
    """Used by Triple's window (triple.bridge) and `triple voice` alike."""

    NAMES_BUDGET_S = 0.5

    def __init__(self, reflex, cfg: Callable[[], object], run_async: Callable[[Callable[[], None]], None] = _spawn,
                 on_done: Callable[[Done, float], None] = lambda done, after: None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 hands: threading.Lock | None = None) -> None:
        self.reflex, self._cfg, self._run_async = reflex, cfg, run_async
        self._on_done, self._sleep, self._clock = on_done, sleep, clock
        self._held: Sentence | None = None  # its last button waits: the user may be speaking on
        self._lock = threading.Lock()
        self._hands = hands or threading.Lock()  # one thing at a time; the end of the sentence waits for it
        self.now = Sentence(begun=clock())
        self._names: tuple[object, list] | None = None  # (window, what has a name there)
        self.on_names: Callable[[list], None] = lambda elements: None  # the ears listen for what is there
        self.on_ready: Callable[[float], None] = lambda after: None  # what is on the screen is known
        self.in_the_way: Callable[[], bool] = lambda: False  # Triple's own window is in front
        self.step_aside: Callable[[], None] = lambda: None

    @property
    def direct(self):
        return self.reflex.direct

    # hearing -------------------------------------------------------------------------------------------
    def begin(self) -> Sentence:
        """The user begins to speak."""
        with self._lock:
            self.now.over = True
            self.now = Sentence(begun=self._clock())
            self._names = None
            now = self.now
        self.on_names([])
        if self._cfg().spoken_click:
            self._run_async(lambda: self._get_ready(now))
        return now

    def _get_ready(self, now: Sentence) -> None:
        if not self.in_the_way() and self._read_names():
            self.on_ready(self._clock() - now.begun)

    def words(self, text: str, called: bool = False, quick: bool = False) -> None:
        """The words so far (without "트리플"); `quick`: from the faster ears."""
        now = self.now
        with self._lock:
            if now.over or now.stopped:
                return
            if quick:
                now.quick = text
            else:
                now.text, now.called = text, called or now.called
                now.heard += 1
            if now.running:
                return  # it looks at the newest words by itself
            now.running = True
        self._run_async(lambda: self._go_on(now))

    def _go_on(self, now: Sentence) -> None:
        waited = None
        try:
            while True:
                with self._lock:
                    text, quick, heard = now.text, now.quick, now.heard
                    if now.over or now.stopped:
                        return
                if self._open_quickly(quick, now):
                    continue
                said, seen = pieces(text), self._clock()
                verbs = [d for d in now.done if d.piece is not None]
                if any(not self._same(d, p) for d, p in zip(verbs, said)):
                    return  # heard differently now: the whole sentence decides
                if len(verbs) > len(said):  # not that far yet: the faster ears were ahead of it
                    with self._lock:
                        if (now.text, now.quick) == (text, quick):
                            now.running = False
                            return
                    continue
                step = said[len(verbs)] if len(verbs) < len(said) else None
                todo = self._what(step, now) if step is not None else self._only_named(text, now)
                if todo is not None and todo["press"] and (not self._followed(step, text) or now.followed.setdefault((step.kind, step.what), heard) == heard):
                    todo = None  # shown, not pressed: "아니 취소" may still come, and the end of the sentence is near. The word after "누르고" is
                    # written down wrongly at times while it is being said, so it is heard twice: on a busy PC the clock alone was too short.
                if todo is not None and self._must_wait(step, todo) and waited != (step.kind, step.what):
                    self._sleep(max(self._cfg().spoken_click_confirm_ms / 1000 - (self._clock() - seen), 0))
                    waited = (step.kind, step.what)
                    if self._turned(step, now.text):
                        return  # "로그인 눌러 ... 하지": the whole sentence decides
                    continue
                if todo is None or not self._do(todo, step, now):
                    with self._lock:
                        if (now.text, now.quick) == (text, quick):
                            now.running = False
                            return
        finally:
            with self._lock:
                now.running = False

    def _open_quickly(self, text: str, now: Sentence) -> bool:
        """Open the next thing the faster ears heard: an exact name with a verb that cannot turn around any more."""
        if not text or not self._cfg().early_actions or not self._acting() or forbids(text) or _TURNS.search(text) \
                or _TURNS.search(now.text):
            return False
        said, verbs = pieces(text), [d for d in now.done if d.piece is not None]
        if len(verbs) >= len(said) or any(not self._same(d, p) for d, p in zip(verbs, said)):
            return False
        step = said[len(verbs)]
        if step.kind != "open" or not step.settled:
            return False
        todo = self._opens(step, step.what)
        exact = {_squash(n) for n in (step.what, _TRAILS.sub("", step.what), _name(step.what, _KIND_WORDS))}
        return todo is not None and todo["key"].split(":", 1)[1] in exact and self._do(todo, step, now)

    @staticmethod
    def _turned(step: Piece, text: str) -> bool:
        """Is it gone from the words, or followed by something that may turn it around?"""
        end = next((p.end for p in pieces(text) if (p.kind, p.what) == (step.kind, step.what)), None)
        return end is None or _TURNS.search(text[end:]) is not None

    @staticmethod
    def _followed(step: Piece, text: str) -> bool:
        """Did the user go on to something else? A press cannot be taken back, so it does not come before that (1.5.8
        pressed what was taken back in the same breath 7 times of 20)."""
        rest = text[step.end:]
        return len(re.sub(r"[^가-힣a-zA-Z0-9]", "", _bare(rest))) >= 2 and not _TURNS.search(rest)

    @staticmethod
    def _must_wait(step: Piece | None, todo: dict) -> bool:
        return step is not None and (todo["press"] or not step.settled)

    # what it is ----------------------------------------------------------------------------------------
    def _acting(self) -> bool:
        return self.direct.is_live() and self.direct.mode() == "drive"

    def _only_named(self, text: str, now: Sentence) -> dict | None:
        """A registered site named after "트리플" opens at its name."""
        if not now.called or now.done or not self._cfg().early_actions or forbids(text) or _TURNS.search(text) \
                or not self._acting():
            return None
        site = mentions_shortcut(text, self.direct.cfg.shortcuts)
        return None if site is None else self._open(site, "site", lambda: self.direct.open_shortcut(site))

    def _open(self, name: str, sort: str, act: Callable[[], str]) -> dict:
        return {"key": f"{sort}:{_squash(name)}", "label": f"{name} 열기", "act": act, "press": False, "sort": sort}

    def _what(self, p: Piece, now: Sentence) -> dict | None:
        """The thing and how to do it, or None when it is not certain or not to be done early."""
        d, words = self.direct, p.what
        inside = _IN.match(words)  # "크롬에서 이메일": Chrome is there already
        if inside and now.done and _squash(inside.group(1)) == now.done[-1].key.split(":", 1)[-1]:
            words = words[inside.end():]
        if p.kind in ("open", "move") and self._cfg().early_actions and self._acting():
            found = self._opens(p, words) if p.kind == "open" else self._moves(p, words)
            if found is not None:
                return found
        if p.kind in ("open", "press") and self._cfg().spoken_click:
            return self._press(_name(words, _BUTTON_WORDS), now)
        return None

    def _opens(self, p: Piece, words: str) -> dict | None:
        d = self.direct
        for name in dict.fromkeys((_TRAILS.sub("", words), _name(words, _KIND_WORDS))):
            if not name:
                continue
            site = find_shortcut(name, d.cfg.shortcuts)
            if site is not None:
                return self._open(site, "site", lambda: d.open_shortcut(site))
            app = d.apps.find(name)
            if app is not None:
                return self._open(app[0], "app", lambda: d.open_app(app[0]))
            folder = folder_in(name + " 열어") or folder_in(name + " 폴더 열어")
            if folder is not None and ("폴더" in words or folder_in(name + " 열어")):
                return self._open(folder, "folder", lambda: d.open_folder(folder))
        return None

    def _moves(self, p: Piece, words: str) -> dict | None:
        said = f"{words} {re.sub(r'(?:서|고|.주.*|줘.*)$', '', p.verb)}".strip()
        said = said if said.endswith(("내려", "올려", "바꿔")) else \
            f"{words} " + ("내려" if "내리" in p.verb or "내린" in p.verb else "올려" if "올리" in p.verb or "올린" in p.verb else "바꿔")
        hit = match_instant(said) if words else None  # "내려" alone may be anything
        if hit is not None and (hit[0] == "scroll" or hit[2] in _EASY_KEYS):
            action, params, label = hit
            if action == "scroll":
                return {"key": f"move:{label}", "label": label, "press": False, "sort": "scroll:" + params["direction"],
                        "act": lambda: self.reflex._scroll(params["direction"])}
            return {"key": f"move:{label}", "label": label, "press": False, "sort": "key:" + _BACK_AGAIN.get(label, ""),
                    "act": lambda: self.direct.press_key(params["keys"])}
        window = window_in(said)
        if window is not None:
            return {"key": f"window:{_squash(window)}", "label": f"{window} 창", "press": False, "sort": "app",
                    "act": lambda: self.direct.switch_window(window)}
        return None

    # buttons -------------------------------------------------------------------------------------------
    def _read_names(self) -> list:
        """What has a name in the window in front; nothing when reading it takes longer than its budget."""
        d = self.direct
        if d.uia is None or d.cfg.private_app:
            return []
        try:
            window, begun = d._window_id(), self._clock()
            kept = self._names
            if kept is not None and kept[0] == window:
                return kept[1]
            found = [e for e in d.uia.elements_in_foreground(budget_s=self.NAMES_BUDGET_S)
                     if e.name.strip() and not getattr(e, "hidden", False)]
            if self._clock() - begun > self.NAMES_BUDGET_S * 1.5:
                found = []
            self._names = (window, found)
            self.on_names(found)
            return found
        except Exception:  # noqa: BLE001 - the window is changing: this sentence goes the old way
            return []

    def _press(self, name: str, now: Sentence) -> dict | None:
        from .safety import final_press

        want, d = _squash(name), self.direct
        if not want or d.mode() == "background":
            return None
        if self.in_the_way():
            self.step_aside()
        self._settle(now)
        named = [e for e in self._read_names() if _squash(e.name) == want]
        fitting = d._really_one([e for e in named if e.kind in d._PRESSABLE])
        if want not in now.shown and (fitting or named):
            now.shown.add(want)
            for e in (fitting or named)[:6]:
                d.rt.overlay.box(*e.rect, text=e.name[:30], seconds=3.0)
            if len(fitting) == 1 and self._acting() and d.uia is not None:
                self._hover(fitting[0])
        if len(fitting) != 1 or not self._acting():
            return None
        el = fitting[0]
        if final_press(el.name, el.kind) or want in _YES or self.reflex.is_an_answer(el.name):
            return None
        return {"key": f"press:{want}", "label": f"{el.name.strip()} 누름", "press": True, "sort": "press",
                "act": lambda: d.press_element(el.name)}

    def _hover(self, el) -> None:
        d = self.direct
        try:
            if not d._stopped():
                d.move(*d.rt.screen.geometry.to_shot(*el.center))
        except Exception:  # noqa: BLE001 - only to show it
            pass

    # doing ---------------------------------------------------------------------------------------------
    def _do(self, todo: dict, step: Piece | None, now: Sentence, at_the_end: bool = False) -> bool:
        from .direct import STOPPED

        with self._hands:
            if now.over and not at_the_end:
                return False
            d = self.direct
            if not now.done:
                d.rt.guard.reset()
                getattr(d, "new_request", lambda: None)()  # a stop from before is over
            if self.in_the_way():
                self.step_aside()
            if todo["sort"] not in ("site", "app", "folder"):
                self._settle(now)
            before = self._windows()
            result = todo["act"]()
            if result == STOPPED:  # by the user: so is the rest of the sentence
                now.stopped = True
                return False
            if result.startswith(("opened", "started", "pressed", "OK")) or " is in front" in result:
                done = Done(todo["key"], todo["label"], step, self._way_back(todo["sort"], before),
                            result.startswith("started"))
                now.done.append(done)
                self._names = None
                now.moving = todo["sort"] in ("app", "folder", "press")
            else:
                return False
        self._on_done(done, self._clock() - now.begun)
        return True

    def _settle(self, now: Sentence) -> None:
        """The screen still changes from the last step: only what looks at it or acts in it waits."""
        if now.moving:
            now.moving = False
            self.direct.settle()
            self._names = None

    @staticmethod
    def _windows() -> tuple[dict, int]:
        from . import apps

        try:
            return apps.visible_windows(), apps.front_window()
        except Exception:  # noqa: BLE001
            return {}, 0

    def _way_back(self, sort: str, before: tuple[dict, int]) -> Callable[[], bool] | None:
        """How it is taken back, or None. Only what is surely ours is closed."""
        from . import apps

        d, (windows, front) = self.direct, before
        if sort.startswith("scroll:"):
            other = "up" if sort.endswith("down") else "down"
            return lambda: self.reflex._scroll(other).startswith("OK")
        if sort.startswith("key:"):
            keys = sort[4:]
            return (lambda: d.press_key(keys).startswith("OK")) if keys else None
        if sort == "press" or sys.platform != "win32" or not windows:  # (the desktop is always one; none: they were not told)
            return None

        def back() -> bool:
            until = self._clock() + (1.5 if sort == "site" else 0)
            while True:
                now, new = apps.visible_windows(), apps.front_window()
                if new not in windows and new in now:
                    return apps.close_window(new)
                if sort == "site" and now.get(new) != windows.get(new):  # its page is the tab in front
                    d.rt.executor.run("key", {"text": "ctrl+w"})
                    return True
                if self._clock() >= until:
                    return sort != "site" and bool(front) and (new == front or apps.bring_forward(front))
                time.sleep(0.05)

        return back

    # the whole sentence --------------------------------------------------------------------------------
    def _same(self, done: Done, p: Piece) -> bool:
        if done.piece is None:
            return False
        a, b = done.piece, p
        if a.kind == b.kind and _squash(a.what) == _squash(b.what):
            return True
        if a.kind != b.kind or done.key.startswith("press:"):
            return a.kind == b.kind and _squash(_name(b.what, _BUTTON_WORDS)) == done.key[6:]
        found = self._opens(b, b.what) if b.kind == "open" else self._moves(b, b.what)
        return found is not None and found["key"] == done.key

    def _press_last(self, now: Sentence, text: str) -> None:
        """The button the sentence ends with: it was found while it was spoken, and nothing takes it back now."""
        said, verbs = pieces(text), [d for d in now.done if d.piece is not None]
        if now.stopped or len(verbs) != len(now.done) or len(said) != len(verbs) + 1 or _bare(text[said[-1].end:]) \
                or any(not self._same(d, p) for d, p in zip(verbs, said)):
            return
        todo = self._what(said[-1], now)
        if todo is not None and todo["press"]:
            self._do(todo, said[-1], now, at_the_end=True)

    def overheard(self, text: str, now: Sentence | None = None) -> None:
        """All that was heard of a sentence, called by name or not: after "로그인 눌러 줘." nobody says "트리플" before "아니 취소"."""
        now = now or self.now
        if now is not None and text.strip():
            now.said, now.said_times = text.strip(), now.said_times + 1

    def taken_back(self, now: Sentence, text: str) -> str:
        """"로그인 눌러 줘." and after a breath "아니 취소": two sentences to the ears, one to the user. A press cannot be taken back, so a button
        at the end waits a moment for the user to speak on, and when they do, for their first words. The button's name when it is not wanted."""
        said = pieces(text)
        if not said or said[-1].kind != "press" or now.stopped or not self._acting():
            return ""
        self._held = now
        try:
            for _ in range(self._cfg().spoken_click_hold_ms // 20):
                if self.now is not now:
                    break
                self._sleep(0.02)
            newer = self.now
            for _ in range(0 if newer is now else int(_FIRST_WORDS_S / 0.03)):
                words, times = (newer.said, newer.said_times) if newer.said else (newer.text, newer.heard)
                if len(_squash(words)) >= 2:
                    if _TURNS.search(words[:12]):
                        newer.spent = True
                        return said[-1].what
                    if times > 1 or newer.over:
                        break  # something else: "저장 눌러 줘. 메모장 열어 줘"
                self._sleep(0.03)
            return ""
        finally:
            self._held = None

    def _only_takes_back(self, now: Sentence, text: str) -> bool:
        """"아니 취소" said right after a button: it was about that button, and nothing of it is left for Claude."""
        self.overheard(text, now)
        for _ in range(50):
            if self._held is None or self._held is now:
                break
            self._sleep(0.02)
        return now.spent and _NOTHING_BUT_BACK.fullmatch(text) is not None

    def finish(self, now: Sentence, text: str) -> Outcome:
        """The sentence is over and these are its words: what stands, what is taken back, what is left."""
        with self._lock:
            now.over = True
        if self._only_takes_back(now, text):
            return Outcome("", [], [], [], stopped=True)
        with self._hands:  # what was being done is done by now
            pass
        last = self.taken_back(now, text)
        if last:
            return Outcome("", [d.label for d in now.done], [], [], taken_back=last)
        self._press_last(now, text)
        if now.stopped:
            return Outcome("", [d.label for d in now.done], [], [], stopped=True)
        if not now.done:
            return Outcome(text, [], [], [])
        said, at, n, stands = pieces(text), 0, 0, []
        for d in now.done:
            if d.piece is None:  # only named: it stands while the sentence is still about it
                name = d.key.split(":", 1)[-1]
                first = said[0] if said else None
                if first is not None and first.kind == "open" and _squash(_name(first.what, _KIND_WORDS)) == name:
                    n, at = 1, first.end
                elif name not in _squash(text) or forbids(text) or _TURNS.search(text):
                    break
            elif n < len(said) and self._same(d, said[n]):
                at, n = said[n].end, n + 1
            else:
                break
            stands.append(d)
        unwanted, undone, left = now.done[len(stands):], [], []
        for d in reversed(unwanted):
            try:
                ok = d.back is not None and self._acting() and d.back()
            except Exception:  # noqa: BLE001
                ok = False
            (undone if ok else left).append(d.label)
        if unwanted and n < len(said):
            at = max(at, said[n].start)  # "크롬 열어 아니 엣지 열어줘": what is left is 엣지
        rest = _bare(text[at:]) if at else text
        if re.fullmatch(r"(?:줘|주세요|요|봐|좀)?", rest):
            rest = ""
        if unwanted and not said and (forbids(text) or _TURNS.search(text)):
            rest = ""  # "크롬 열지 마": nothing to do, and it is taken back
        if rest:
            self._settle(now)
        waiting = next((d.label.removesuffix(" 열기") for d in stands[-1:] if d.waiting), "")
        return Outcome(rest, [d.label for d in stands], undone, left, waiting=waiting)
