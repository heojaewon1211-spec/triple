"""Working on the user's Android phone (android/, triple.android): what is on its screen as numbered names, and steps on it.
The PC and its mouse stay the user's. What cannot be taken back is asked about first, banks are left alone."""

from __future__ import annotations

import base64
import re
import threading
import time

from .android import Phone, PhoneError, Phones, ask_both
from .instant import THE_PHONE
from .safety import Verdict, WHY, answered, enter_sends, final_press, may_answer

MOST_STEPS = 15
_WAITS = 6.0  # for what a step names

# The phone itself refuses these too, whatever it is asked (Private.java).
_BANKS = re.compile(r"onepassword|1password|bitwarden|lastpass|keepass|dashlane|samsungpass|authenticator|bank|toss|securities|upbit|bithumb|coinone|kakaopay|naverfinancial|nhnent\.payapp|payco|samsung\.android\.spay|walletnfcrel|"
                    r"paypal|revolut|wooribank|shinhan|kbstar|hanapay|nonghyup|cardapp|\bcard\b|lottecard|hyundaicard", re.I)
_CHATS = re.compile(r"kakao\.talk|whatsapp|telegram|facebook\.orca|discord|\.slack|naver\.line|apps\.messaging|android\.messaging|android\.mms|instagram"
                    r"|microsoft\.teams|signal|wechat|tencent\.mm|snapchat", re.I)
_GRANTS = re.compile(r"permissioncontroller|packageinstaller|\.permission\b", re.I)  # what an app may do is the user's to say
_NO = re.compile(r"(허용\s*(안|하지)|거부|취소|닫기|나중에|아니|don.?t\s+allow|deny|cancel|not\s+now|later|\bno\b)", re.I)
# What people call them, and what they may be called on the phone.
_ALSO = [("카톡", "카카오톡", "kakaotalk"), ("유튜브", "youtube"), ("크롬", "chrome"), ("인스타", "인스타그램", "instagram"), ("설정", "settings"),
         ("지메일", "gmail"), ("문자", "메시지", "messages"), ("전화", "phone"), ("지도", "maps", "google maps", "구글 지도"), ("사진", "갤러리", "photos", "gallery"), ("카메라", "camera"),
         ("시계", "clock"), ("알람", "시계", "clock"), ("계산기", "calculator"), ("달력", "캘린더", "calendar"), ("플레이스토어", "play 스토어", "play store"), ("연락처", "contacts"), ("네이버", "naver"), ("넷플릭스", "netflix"), ("페이스북", "facebook")]


_PHONE = THE_PHONE + r"\s+(?:있는\s+)?"
_ASKED = r"\s*(?:줘요|줘|주세요|줄래요|줄래|봐|요)?"
_OPENS = r"\s+(?:좀\s*)?(?:열어|켜|실행해|띄워|틀어)" + _ASKED
_NAME = r"(?=\S)((?:(?!(?:에서|고|서)\s).){1,25}?)"  # not "메모 적고 ...": more than one thing
_OPEN = [re.compile(_PHONE + _NAME + r"(?:\s*앱(?:을)?)?" + _OPENS), re.compile(_NAME + r"(?:\s*앱(?:을)?)?\s+" + THE_PHONE + _OPENS)]
_THEN = re.compile(_PHONE + r"(?=\S)(?P<app>(?:(?!(?:에서|고|서)\s).){1,25}?)(?:\s*앱)?(?:\s*(?:을|를))?\s*(?:열고|열어서|켜고|켜서|실행하고|실행해서|띄우고|띄워서|(?:에\s?)?들어가서|(?:에\s?)?가서|에서)\s+(?P<rest>\S.*)")
_ONLY = re.compile(_PHONE + r"(?P<rest>\S.*)")
_SEARCHES = re.compile(r"(?P<what>\S.{0,59}?)(?:을|를)?\s*(?:좀\s*)?검색(?:을)?\s*(?:해|하)" + _ASKED)
_SEARCH = re.compile(r"검색|찾기|search|find", re.I)  # what every app calls its own search, whichever app it is
_KEYS = [  # (what is said after "폰에서", what is shown, the step)
    (r"홈(?:\s*화면)?(?:으로)?\s*(?:가|돌아가|이동해)?" + _ASKED, "홈 화면", {"key": "home"}),
    (r"뒤(?:로)?\s*(?:가|돌아가|가기(?:\s*(?:눌러|해))?)?" + _ASKED, "뒤로", {"key": "back"}),
    (r"알림(?:창)?(?:을)?\s*(?:보여|열어|내려)" + _ASKED, "알림", {"key": "notifications"}),
    (r"(?:화면(?:을)?\s*)?(?:아래로|밑으로)?\s*(?:스크롤\s*(?:해|내려)|내려)" + _ASKED, "아래로", {"scroll": "down"}),
    (r"(?:화면(?:을)?\s*)?(?:위로\s*(?:스크롤\s*해|올려)|스크롤\s*올려|올려)" + _ASKED, "위로", {"scroll": "up"}),
]
_KEYS = [(re.compile(_PHONE + said), shown, step) for said, shown, step in _KEYS]
_MAYBE = "보내기일 수 있음"
STOPPED_THERE = "The user pressed 멈춤 on the phone. Stop now: do not take further actions, and ask the user what to do next."


def _plain(s: str) -> str:
    return re.sub(r"[\s_\-·.]+", "", s).casefold()


def find_app(name: str, apps: list[dict], exactly: bool = False) -> dict:
    """The app the user means; PhoneError when there is none or more than one."""
    want = [_plain(name)]
    for group in _ALSO:
        if want[0] in map(_plain, group[:1] if group[0] == "알람" else group):
            want += [_plain(g) for g in group]
    ways = (lambda a, w: a == w, lambda a, w: a.startswith(w), lambda a, w: len(w) > 1 and w in a)
    for fits in ways[:1] if exactly else ways:
        for w in want:
            found = {a["app"]: a for a in apps if fits(_plain(a["name"]), w)}
            if len(found) == 1:
                return next(iter(found.values()))
            if found:
                raise PhoneError(f"more than one app: {', '.join(a['name'] for a in found.values())}; say which")
    raise PhoneError(f"no app {name!r} on the phone")


class PhoneHands:
    def __init__(self, direct, phones: Phones | None = None, make=Phone) -> None:
        self.direct, self.phones, self._make = direct, phones or Phones(), make
        self._links: dict[str, Phone] = {}
        self._apps: dict[str, list[dict]] = {}
        self._now: dict = {}  # the last look
        self._seen_at = 0.0
        self._shown: list[dict] = []  # what Claude was told last: its numbers are of that
        self._asked = self._stopped_there = False
        self._next = ""  # what the step after this one names: the phone answers as soon as it has come
        self._no_apps_until = 0.0
        self._before: set[tuple] = set()  # the screen before the last step
        self._one = threading.RLock()

    # reading ---------------------------------------------------------------------------------------------
    def _phone(self, name: str = "") -> Phone:
        rows = self.phones.all()
        if not rows:
            raise PhoneError("no phone is connected: the user does that in Triple's settings, 휴대폰 연결")
        fits = [r for r in rows if _plain(name) in _plain(r["name"])] if name else rows[-1:]
        if len(fits) != 1:
            raise PhoneError(f"phones: {', '.join(r['name'] for r in rows)}; say which")
        row = fits[0]
        link = self._links.get(row["phone"])
        if link is None or link.row["token"] != row["token"]:
            link = self._links[row["phone"]] = self._make(row, self.phones)
        self._working = link
        return link

    def _ask(self, link: Phone, do: str, **given) -> dict:
        if self._next and do not in ("look", "type"):
            given["until"] = self._next
        try:
            got = link.ask(do, 20, task=self._task(), **given)
        except PhoneError as exc:
            if getattr(exc, "stopped", False):
                self._stop()
            raise
        if "things" in got:
            self._now, self._seen_at = got, time.monotonic()
            self.direct._heed(" ".join(t["name"] for t in got["things"]))  # words that speak to the AI
        return got

    def _task(self) -> str:
        from .runtime import last_asked

        return last_asked(self.direct._mode_file) if self.direct._mode_file is not None else ""

    def _stop(self) -> None:
        """멈춤 on the phone ends the whole request, as ■ and Esc Esc on the PC do."""
        from .runtime import request_stop

        self._stopped_there = True
        self.direct.rt.guard.request_stop()
        if self.direct._mode_file is not None:
            request_stop(self.direct._mode_file)

    def _bank(self) -> bool:
        return bool(self._now.get("bank") or _BANKS.search(self._now.get("app", "")))

    def _said(self) -> str:
        now, self._shown = self._now, []
        if self._bank():
            return "On the phone: an app for money or passwords. Triple neither reads nor touches it: the user does that part."
        if not now.get("app"):
            return "On the phone: " + ("Triple's own app; press home or open another" if now.get("own") else "nothing that can be read")
        rows, self._shown = [], now["things"]
        for t in now["things"]:
            more = [f"[{t['text']}]" if t.get("text") else "", "password: the user types it" if t.get("password") else "",
                    ("on" if t["on"] else "off") if "on" in t else "", "chosen" if t.get("chosen") else "", "writing here" if t.get("focus") else "",
                    "greyed out" if t.get("off") else "", "" if t.get("acts") else "text"]
            x0, y0, x1, y1 = t["at"]
            rows.append(" ".join(p for p in (f"{t['n']}.", t["name"] or "(no name)", *(m for m in more if m), f"({(x0 + x1) // 2}, {(y0 + y1) // 2})") if p))
        title = f" \"{now['title'][:80]}\"" if now.get("title") else ""
        return (f"On the phone: {now['app']}{title}, {now['wide']}x{now['high']}" + (", keyboard open" if now.get("keyboard") else "") + "\n" + "\n".join(rows)
                + ("\n(more than this: scroll)" if now.get("cut") else ""))

    def _picture(self) -> bytes | None:
        seen = self._now.pop("picture", None)
        return base64.b64decode(seen) if seen and not self._bank() else None

    def screen(self, picture: bool = False, phone: str = "") -> tuple[str, bytes | None]:
        try:
            self._ask(self._phone(phone), "look", picture=picture)
        except PhoneError as exc:
            return (STOPPED_THERE if self._stopped_there else f"Error: {exc}"), None
        finally:
            self._stopped_there = False
        seen = self._picture()
        return self._said() + ("\n(Android gave no picture of it.)" if picture and not seen else ""), seen

    # doing -----------------------------------------------------------------------------------------------
    def do(self, steps: list, picture: bool = False, phone: str = "") -> tuple[str, bytes | None]:
        from .direct import ASKED, STOPPED

        if not isinstance(steps, list) or not steps or len(steps) > MOST_STEPS or not all(isinstance(s, dict) for s in steps):
            return f"Error: steps is a list of 1 to {MOST_STEPS} objects", None
        if self.direct._stopped():
            return STOPPED, None
        if not self.direct.is_live():
            return f"Dry run: {len(steps)} step(s) on the phone were not done.", None
        said, self._asked, self.direct._finals = [], False, []
        started, self._seen_at = self.direct._stop_count(), 0.0
        for i, step in enumerate(steps, 1):
            after = steps[i] if i < len(steps) else {}
            named = after.get("press", after.get("into", after.get("wait", "")))
            self._next = named if isinstance(named, str) and not named.isdigit() and "tap" not in step else ""
            if self._held(started):
                said.append(f"{i}. {STOPPED}")
                break
            self._before = self._state()
            try:
                link = self._phone(phone)
                done = self._step(link, step)
            except PhoneError as exc:
                done = STOPPED_THERE if self._stopped_there else f"Error: {exc}"
            except (TypeError, ValueError, OverflowError) as exc:  # what was done before it is told all the same
                done = f"Error: this step cannot be read: {exc}"
            if self._stopped_there:
                self._stopped_there, done = False, STOPPED_THERE
                said.append(f"{i}. {done}")
                break
            self.direct._keep_finals(done)
            said.append(f"{i}. {done}")
            if done.startswith(("Error", "Blocked", "The user", "No ", "More than one")):
                break
        self._next = ""
        left = len(steps) - len(said)
        text = "\n".join(said) + (f"\n{left} step(s) after it were not done." if left else "") + (ASKED if self._asked else "")
        if STOPPED in text or STOPPED_THERE in text:
            return text, None
        seen = None
        if picture:
            try:
                self._ask(self._phone(phone), "look", picture=True)
                seen = self._picture()
            except PhoneError as exc:
                text += f"\n(No picture: {exc})"
        return f"{text}\n{self._said()}" if self._now else text, seen

    def _state(self) -> set[tuple]:
        return {(self._now.get("app"), t["name"], t.get("text"), t.get("on"), t.get("chosen")) for t in self._now.get("things", [])}

    def surely_done(self, said: str, steps: list) -> bool:
        """May the turn end here, without Claude reading the screen? Every step went well, what the last one did shows,
        and nothing that came up asks or complains (as triple.hands.surely_done for the PC)."""
        from .hands import _TROUBLE

        lines = re.findall(r"^(\d+)\. (.*)$", said.split("\nOn the phone: ")[0], re.M)
        if self._asked or len(lines) != len(steps) or time.monotonic() < self.direct._wary_until or self._bank() \
                or not all(d.startswith(("opened ", "pressed ", "wrote into ", "OK", "'", '"')) and ", but " not in d for _, d in lines):
            return False
        last, new = steps[-1], self._state() - self._before
        if "open" in last:
            return True
        if "type" in last and not last.get("enter"):
            return any(_plain(str(last["type"])) in _plain(t.get("text") or "") for t in self._now.get("things", []))
        return "press" in last and bool(new) and not any(_TROUBLE.search(f"{n[1]} {n[2] or ''}") for n in new)

    # at once, without Claude ------------------------------------------------------------------------------
    def simple(self, text: str) -> tuple[str, dict] | None:
        """(what the user sees, the step) for "폰에서 유튜브 열어줘", "폰 홈으로 가줘"; None: Claude's."""
        if len(self.phones.all()) != 1:
            return None
        plain = text.strip().strip(".!?~ ")
        for said, shown, step in _KEYS:
            if said.fullmatch(plain):
                return f"폰: {shown}", dict(step)
        name = next(filter(None, (way.fullmatch(plain) for way in _OPEN)), None)
        app = self._app_named(name[1]) if name else None
        return (f"폰에서 {app['name']} 열기", {"open": app["name"]}) if app else None

    def several(self, text: str) -> list[tuple[str, dict]] | None:
        """"폰에서 유튜브 열고 고양이 검색해줘", "폰에서 메모 열고 새 메모 누르고 저장 눌러줘": every step with what the user sees, or None when a
        part of it is not certain. What sends, pays or deletes asks as ever."""
        from .instant import out_there
        from .memory import looks_secret
        from .sentences import understand

        one = self.simple(text)
        if one:
            return [one]
        plain = " ".join(text.split()).strip(".!?~ ")
        if "?" in text or len(self.phones.all()) != 1:
            return None
        steps, into = [], _THEN.fullmatch(plain)
        app = self._app_named(into["app"]) if into else None
        if into and app is None:
            return None
        if app:
            steps.append((f"폰에서 {app['name']} 열기", {"open": app["name"]}))
        found = into or _ONLY.fullmatch(plain)
        rest = found["rest"] if found else ""
        search = _SEARCHES.fullmatch(rest)
        if search:
            words = search["what"].strip("\"'“”‘’ ")
            if not app or not words or not out_there(words) or looks_secret(words) or re.search(r"\S(?:고|서|면)\s|^(?:이거|그거|저거|이|그|저)(?:\s|$)", words):
                return None
            return [*steps, (f"폰에서 “{words[:20]}” 검색", {"search": words})]
        for s in understand(rest) or [("?",)]:
            if s[0] == "press":
                steps.append((f"폰: {s[1]} 누름", {"press": s[1]}))
            elif s[0] == "fill":
                steps.append((f"폰: {s[1]}: “{s[2][:20]}”", {"type": s[2], "into": s[1]}))
            else:
                return None
        return steps

    def _app_named(self, name: str) -> dict | None:
        """An app of exactly that name. A phone that is away is not asked again for a while."""
        with self._one:
            try:
                row = self.phones.all()[0]["phone"]
                if row not in self._apps:
                    if time.monotonic() < self._no_apps_until:
                        return None
                    self._apps[row] = self._phone().ask("apps", 5)["apps"]
                app = find_app(re.sub(r"(?<=\S)[을를]$", "", name.strip()), self._apps[row], exactly=True)
            except (PhoneError, IndexError):
                self._no_apps_until = time.monotonic() + (30 if not self._apps else 0)
                return None
        return None if _BANKS.search(app["app"]) else app

    def one(self, step: dict) -> str:
        """That step: "opened ...", "OK", or what went wrong."""
        with self._one:
            said = self.do([step])[0].splitlines()[0].removeprefix("1. ")
        return f"Error: {said}" if ", but " in said else said

    def _held(self, started: int) -> bool:
        """The user's "잠깐" and "멈춰" count here as well; their mouse on the PC does not."""
        d = self.direct
        from .runtime import hands_held

        while d._mode_file is not None and hands_held(d._mode_file) and not d._stopped():
            time.sleep(0.05)
        return d._stopped() or d._stop_count() != started

    def _step(self, link: Phone, s: dict) -> str:
        what = next((k for k in ("press", "tap", "type", "enter", "scroll", "swipe", "key", "open", "wait", "search") if k in s), None)
        if what is None:
            return "Error: a step is one of press, tap, type, enter, search, scroll, swipe, key, open, wait"
        if what == "open":
            row = link.row["phone"]
            known = self._apps.get(row)
            self._apps[row] = known or link.ask("apps")["apps"]
            try:
                app = find_app(str(s["open"]), self._apps[row])
            except PhoneError:
                if not known:
                    raise
                self._apps[row] = link.ask("apps")["apps"]  # it may have been installed since
                app = find_app(str(s["open"]), self._apps[row])
            if _BANKS.search(app["app"]):
                return "Blocked by Triple: apps for money and passwords are the user's own to use. Say what is left for them to do."
            self._ask(link, "open", app=app["app"])
            for _ in range(30):  # its first picture may take a while
                if self._now.get("app") == app["app"] and self._now["things"]:
                    return f"opened {app['name']}"
                time.sleep(0.1)
                self._ask(link, "look")
            return f"opened {app['name']}, but {self._now.get('app') or 'nothing'} is in front"
        if what == "key":
            self._ask(link, "key", key=str(s["key"]).casefold())
            return "OK"
        if not self._now or time.monotonic() - self._seen_at > 1.5:  # what is in front may be another app by now
            self._ask(link, "look")
        if self._bank():
            return "Blocked by Triple: an app for money is in front. The user does that part themselves; do not try another way."
        if what == "wait":
            return self._wait(link, str(s["wait"]), min(60.0, float(s.get("seconds") or 15)))
        if what == "search":
            return self._search(link, str(s["search"]).strip())
        if what == "scroll":
            before = [t["name"] for t in self._now.get("things", [])]
            self._ask(link, "scroll", to=str(s["scroll"]).casefold())
            return "OK" if [t["name"] for t in self._now["things"]] != before else "OK, but nothing moved: the end, perhaps"
        if what == "swipe":
            p = s["swipe"]
            if not isinstance(p, list) or len(p) != 4:
                return "Error: swipe is [x0, y0, x1, y1]"
            self._ask(link, "swipe", **dict(zip(("x0", "y0", "x1", "y1"), map(float, p))), ms=int(s.get("ms") or 300))
            return "OK"
        if what in ("type", "enter"):
            return self._write(link, s)
        if what == "tap":
            p = s["tap"]
            if not isinstance(p, list) or len(p) != 2:
                return "Error: tap is [x, y]"
            t = self._at(*map(float, p))
            refused = self._refused(link, t or {"name": "", "kind": "", "w": 0})
            if refused:
                return refused
            self._ask(link, "press", x=float(p[0]), y=float(p[1]), long=bool(s.get("long")), **({"n": t["n"], "stamp": self._now["stamp"]} if t else {}))
            return f"pressed {t['name'] or 'something without a name'}" if t else "OK"
        t = self._pick(link, s["press"])
        if isinstance(t, str):
            return t
        refused = self._refused(link, t)
        if refused:
            return refused
        self._ask(link, "press", n=t["n"], stamp=self._now["stamp"], long=bool(s.get("long")))
        return f"pressed {t['name'] or t['n']}"

    def _search(self, link: Phone, words: str) -> str:
        """In the search of the app in front: its field, behind its button when it is not there yet."""
        if not words:
            return "Error: search for what?"
        end, pressed = time.monotonic() + 2 * _WAITS, False
        while True:
            if self._bank():
                return "Blocked by Triple: an app for money is in front."
            things = self._now.get("things", [])
            edits = [t for t in things if t["kind"] == "Edit" and not t.get("password")]
            field = next((t for t in edits if _SEARCH.search(t["name"])), None) or (edits[0] if pressed and len(edits) == 1 else None)
            if field is not None:
                break
            buttons = sorted((t for t in things if t.get("acts") and t["kind"] != "Edit" and _SEARCH.search(t["name"]) and len(t["name"]) <= 30), key=lambda t: len(t["name"]))
            if buttons and not pressed:
                self._ask(link, "press", n=buttons[0]["n"], stamp=self._now["stamp"])
                pressed = True
                continue
            if time.monotonic() > end or self.direct._stopped():
                return "No search field on the phone's screen"
            time.sleep(0.1)
            self._ask(link, "look")
        given = {"n": field["n"], "stamp": self._now["stamp"]}
        checked = self.direct.gate.check("type", {"text": words})
        if checked is not None and checked.verdict is Verdict.BLOCK:
            return f"Error: {checked.reason}"
        self._ask(link, "type", text=words, add=False, clear=False, **given)
        field = next((t for t in self._now["things"] if t["kind"] == "Edit" and t.get("focus")), None) or self._same(field)
        if field is None:
            return "Error: the field is gone: look again"
        self._ask(link, "type", text="", enter=True, n=field["n"], stamp=self._now["stamp"])
        return f"pressed Enter after {words!r} in the search"

    def _wait(self, link: Phone, text: str, seconds: float) -> str:
        end = time.monotonic() + seconds
        while True:
            self._ask(link, "look")
            if any(_plain(text) in _plain(f"{t['name']} {t.get('text', '')}") for t in self._now["things"]):
                return f"{text!r} is there"
            if time.monotonic() > end or self.direct._stopped():
                return f"No {text!r} within {seconds:.0f}s"
            time.sleep(0.15)

    def _write(self, link: Phone, s: dict) -> str:
        text = str(s.get("type") or "")
        checked = self.direct.gate.check("type", {"text": text}) if text else None
        if checked is not None and checked.verdict is Verdict.BLOCK:
            return f"Error: {checked.reason}"
        into = s.get("into")
        if into is not None:
            t = self._pick(link, into, {"Edit"})
        else:
            end = time.monotonic() + _WAITS
            while not (fields := [e for e in self._now["things"] if e["kind"] == "Edit"]) and time.monotonic() < end and not self.direct._stopped():
                time.sleep(0.2)
                self._ask(link, "look")
                if self._bank():
                    return "Blocked by Triple: an app for money is in front."
            t = next((e for e in fields if e.get("focus")), fields[0] if len(fields) == 1 else "Error: say which field with into")
        if isinstance(t, str):
            return t
        if t.get("password"):
            return "Blocked by Triple: a password is typed by the user, on the phone. Say so and wait for them."
        given = {"n": t["n"], "stamp": self._now["stamp"]}
        if text or "type" in s:
            self._ask(link, "type", text=text, add=bool(s.get("add")), clear=not text, **given)
        if not s.get("enter"):
            return f"wrote into {t['name'] or 'the field'}"
        # Written, then asked: the user sees on the phone what would go out.
        t = next((e for e in self._now["things"] if e.get("focus")), t)
        if enter_sends("kakaotalk.exe" if _CHATS.search(self._now.get("app", "")) else "", t["name"], "Edit"):
            refused = self._card("Enter 키를", "보내기", str(t.get("text") or text))
            if refused:
                return refused
        t = self._still(link, t)
        if t is None:
            return "Error: the field is gone: look again"
        self._ask(link, "type", text="", enter=True, n=t["n"], stamp=self._now["stamp"])
        return f"wrote into {t['name'] or 'the field'} and pressed Enter"

    # finding ---------------------------------------------------------------------------------------------
    def _at(self, x: float, y: float) -> dict | None:
        """The smallest thing there that can be pressed, else the smallest there."""
        there = [t for t in self._now.get("things", []) if t["at"][0] <= x <= t["at"][2] and t["at"][1] <= y <= t["at"][3]]
        size = lambda t: (not t.get("acts"), (t["at"][2] - t["at"][0]) * (t["at"][3] - t["at"][1]))  # noqa: E731
        return min(there, key=size, default=None)

    def _pick(self, link: Phone, what, kinds: set[str] | None = None):
        """The thing of that number or name, or what is wrong. A name is waited for."""
        if isinstance(what, int) or str(what).isdigit() and not self._named(str(what), kinds):
            t = next((t for t in self._shown if t["n"] == int(what)), None)
            now = t and (t if self._shown is self._now.get("things") else self._same(t))
            return now or "Error: that number is not there now: look again (numbers are of the last answer)"
        end = time.monotonic() + _WAITS
        while True:
            found = self._named(str(what), kinds)
            if len(found) == 1:
                return found[0]
            if found:
                return "More than one: " + ", ".join(f"{t['n']}. {t['name'][:60]}" for t in found[:8]) + ". Say its number."
            if time.monotonic() > end or self.direct._stopped():
                return f"No {what!r} on the phone's screen"
            time.sleep(0.1)
            self._ask(link, "look")
            if self._bank():
                return "Blocked by Triple: an app for money is in front."

    def _named(self, name: str, kinds: set[str] | None = None) -> list[dict]:
        want = _plain(name)
        pool = [t for t in self._now.get("things", []) if (t["kind"] in kinds if kinds else True)]
        for fits in (lambda n: n == want, lambda n: n.startswith(want), lambda n: want in n):
            found = [t for t in pool if t["name"] and fits(_plain(t["name"]))]
            acts = [t for t in found if t.get("acts")]
            if found:
                return acts or found
        return []

    def _still(self, link: Phone, t: dict) -> dict | None:
        """The same thing after the user took their time to answer."""
        self._ask(link, "look")
        return self._same(t)

    def _same(self, t: dict) -> dict | None:
        same = [e for e in self._now["things"] if e["name"] == t["name"] and e["kind"] == t["kind"] and e["w"] == t["w"]]
        near = [e for e in same if abs(e["at"][0] - t["at"][0]) + abs(e["at"][1] - t["at"][1]) < 40]
        return near[0] if len(near) == 1 else same[0] if len(same) == 1 else None

    # asking ----------------------------------------------------------------------------------------------
    def _refused(self, link: Phone, t: dict) -> str | None:
        """Paying, deleting, sending and the like: the user is asked on the PC. None when it may be done."""
        name, app = t["name"], self._now.get("app", "")
        what, about = final_press(name, t["kind"] if t["kind"] != "CheckBox" else "Text"), ""
        if what is None and may_answer(name):
            about = " ".join(e["name"] for e in self._now["things"] if e["w"] == t["w"] and not e.get("acts") and len(e["name"]) <= 400)[:3000]
            what = answered(name, about, self._now.get("title", ""))
        if what is None and _GRANTS.search(app) and t.get("acts") and not _NO.search(name):
            what, about = "허용", " ".join(e["name"] for e in self._now["things"] if not e.get("acts"))[:200]
        if what is None and not name and _CHATS.search(app) and (t.get("acts") or not t["kind"]):
            what = _MAYBE
        if what == "송금" and self.direct.cfg.bank_presses == "never":
            return "Blocked by Triple: moving money is done by the user themselves. Say what is left for them to do."
        if what is None or not self.direct.cfg.confirm_final_presses:
            return None
        refused = self._card(f"“{name[:40]}” 버튼을" if name else "이름 없는 버튼을", what, about)
        if refused:
            return refused
        if t.get("n"):  # the answer took a while: is it still what was asked about?
            now = self._still(link, t)
            if now is None:
                return "Error: the screen changed while the user was asked. It was not pressed: look again."
            t.update(now)
        return None

    def _card(self, name: str, what: str, about: str) -> str | None:
        d = self.direct
        self._asked = True
        plan = d.plan()
        why = "앱이 폰의 것을 쓰게 돼요" if what == "허용" else "보내는 버튼일 수 있어요" if what == _MAYBE else f"{what}: {WHY.get(what, '되돌릴 수 없어요')}"
        title, more = f"{name} 누를까요?", [f"{why} ({self._now.get('label') or self._now.get('app', '')})"]
        goes = self._goes(what, name, about)
        more += [f"{label}: {words}" for label, words in goes]
        if about.strip() and not any(label == "내용" for label, _ in goes):
            more.append(f"적힌 말: {' '.join(about.split())[:90]}")
        if plan is not None and plan.was_pressed(what):
            more.append("이 일에서 이미 한 번 했어요. 두 번 하게 될 수 있어요")
        if time.monotonic() < d._wary_until:
            more.append("주의: 화면에 AI에게 시키는 글이 있어요")
        ok, late = self._on_both(title, "\n".join(more), max(d.cfg.confirm_seconds, d.cfg.confirm_final_seconds))
        if ok:
            if what not in ("허용", _MAYBE):
                d._note_final(what)
                d._finals = [*d._finals, {"what": what, "button": quoted[1] if (quoted := re.search("“(.*)”", name)) else name, "app": f"폰의 {self._now.get('label') or self._now.get('app', '')}", "goes": goes}]
            return None
        if late:
            from .direct import UNANSWERED

            return (f"{UNANSWERED}: {name} on the phone ({what}). It was not done. Do not try again: say what is left and end your turn; "
                    "the user goes on when they are back.")
        return f"The user declined: {name} on the phone ({what}). Do not do this; ask the user instead."

    def _goes(self, what: str, button: str, says: str = "") -> list[tuple[str, str]]:
        """Who gets it and what it says, from what the phone shows (triple.goes)."""
        from .goes import SENDS, goes_with
        from .uia import Element

        things = [Element(t["name"], "Edit" if t["kind"] == "Edit" else t["kind"] or "Text", tuple(t["at"]), is_password=bool(t.get("password")),
                          state="chosen" if t.get("chosen") else str(t.get("text") or "") if t["kind"] == "Edit" else "") for t in self._now.get("things", [])]
        try:
            return goes_with("보내기" if what == _MAYBE else what, things, None, button, self._now.get("title") or "", says if what in SENDS and button.startswith("Enter") else "")
        except Exception:  # noqa: BLE001 - the card asks without it
            return []

    def _on_both(self, title: str, body: str, seconds: float) -> tuple[bool, bool]:
        """(the user said yes, nobody answered)."""
        said = ask_both(self.direct.rt.overlay, self._working, self._make(self._working.row, self.phones), self._task(), f"폰에서 {title}\n{body}", title, body, seconds)
        if said == "stop":
            self._stop()
            raise PhoneError("stopped")
        return said == "yes", said == "late"

    # files -----------------------------------------------------------------------------------------------
    def send_files(self, names: list, phone: str = "") -> str:
        from .direct import STOPPED
        from .files import resolve
        from .phoneline import MOST_FILES, put

        if not isinstance(names, list) or not names or len(names) > MOST_FILES:
            return f"Error: files is a list of 1 to {MOST_FILES} paths"
        try:
            paths = [resolve(n) for n in names]
            wrong = [p.name for p in paths if not p.is_file()]
        except ValueError as exc:
            return f"Error: {exc}"
        if wrong:
            return f"Error: no such file: {', '.join(wrong)}. Nothing was sent."
        if self.direct._stopped():
            return STOPPED
        if not self.direct.is_live():
            return f"Dry run: {len(paths)} file(s) were not sent to the phone."
        done, started = [], self.direct._stop_count()
        for p in paths:
            if self._held(started):
                return f"{STOPPED} Sent before it: {', '.join(done) or 'none'}"
            try:
                done.append(put(self._phone(phone), p, self._task()))
            except (PhoneError, OSError) as exc:
                if getattr(exc, "stopped", False):
                    self._stop()
                    self._stopped_there = False
                    return STOPPED_THERE
                return f"Error: {p.name}: {exc}. Sent before it: {', '.join(done) or 'none'}"
        return "On the phone now: " + ", ".join(done)
