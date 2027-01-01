"""What goes on around the user, looked at on this PC and without Claude (2.8.0): signals that are the same in every program.

- what every program tells through Windows' own notifications: somebody asks and nobody answered; a time that was agreed on
- a window that waits for an answer behind others, a program that does not respond, a percentage that stands still or is over
- a download that took a while; an appointment of today; what the user does at this time on other days

Each finds triple.nudges.Nudge; that module decides whether it is said. Nothing here presses, opens or answers anything.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from .nudges import Nudge

ASKED_FOR_S, URGENT_FOR_S = 5 * 60, 60  # so long a question stands before it is mentioned
WAITS_S, HANGS_S, STILL_S, LONG_S = 2 * 60, 45, 10 * 60, 60
BEFORE_MIN = 10
_COMING = {".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload", ".!ut"}


def _key(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode(), usedforsecurity=False).hexdigest()[:16]


def _short(text: str, most: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def _sees(word: str) -> str:
    """이 after a consonant, 가 after a vowel."""
    last = word.rstrip(" .)\"'”’")[-1:] or "가"
    latin = bool(re.search(r"(?:[lmnrLMNR]|[bckptBCKPT]|ng|[013678])$", word.rstrip(" .)\"'”’")))
    return "이" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 or latin else "가"


# words ------------------------------------------------------------------------------------------------------
_ADVERT = re.compile(r"\(\s*광고\s*\)|^\s*\[?광고\]?|수신\s*거부|무료\s*거부|할인|쿠폰|특가|세일|이벤트\s*참여|혜택|적립|unsubscribe|% off|coupon|promo", re.I)
_CODE = re.compile(r"인증\s*번호|인증\s*코드|보안\s*코드|비밀\s*번호|verification code|one-time|\botp\b|passcode", re.I)
_ASKS = re.compile(r"\?\s*(?:[ㅋㅎㅠㅜ~!.^]*)$|\?\s"
                   r"|(?:까|나|냐|니|[는은인던한된]가)요?\s*[ㅋㅎㅠㅜ~!.]*$(?<!니까)(?<!으니까)(?<!거니)(?<!하나)"
                   r"|(?:줘요?|주세요|주실래요?|주시겠어요?|줄래요?|주십시오|바랍니다|바라요|부탁\S{0,6}|해주시면\s*\S{1,8})\s*[ㅋㅎㅠㅜ~!.^]*$"
                   r"|(?:언제|어디|몇\s*시|얼마|누구|어때|어떠세요|뭐|뭘|무엇|가능한지|될지|되는지|괜찮은지)\S{0,6}\s*[~!.]*$"
                   r"|\b(?:could|can|would|will) you\b|\bplease\b|\blet me know\b|\bwhat do you think\b", re.I)
_NO_ASKING = re.compile(r"(?:감사합니다|고맙습니다|확인했습니다|알겠습니다|완료되었습니다|되었습니다|했습니다|입니다)\s*[~!.]*$|평가해\s*주세요|별점|리뷰|구독|업데이트|설치해\s*주세요|다시\s*시작해|확인하세요|눌러\s*주세요|로그인")
_URGENT = re.compile(r"급(?:해|합|한|하|히)|긴급|빨리|얼른|당장|지금\s*(?:바로|당장|어디|전화)|asap|urgent", re.I)
_DAY = (r"(?:(?:오늘|내일|모레|(?:이번|다음)\s*주\s*[월화수목금토일]요일|[월화수목금토일]요일|\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}/\d{1,2}(?:\s?\([월화수목금토일]\))?)\s*(?:에\s*)?)?")
_TIME = re.compile(_DAY + r"(?:오전|오후|아침|점심|저녁|밤|새벽)?\s*(?:\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|열한|열두)\s*시(?!간)(?:\s*(?:\d{1,2}\s*분|반))?"
                   "|" + _DAY + r"(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)")
_PART = re.compile(r"오전|오후|아침|점심|저녁|밤|새벽")
_PLAN = re.compile(r"만나|보자|봐요|봬|뵙|볼까|회의|미팅|약속|예약|출발|도착|모여|모임|시작|까지|마감|제출|수업|면접|진료|통화|전화|식사|점심|저녁|방문|meeting|call|deadline|due", re.I)


def asks(title: str, body: str) -> bool:
    """Does somebody want an answer? By how it is said, in no matter which program."""
    text = body.strip()
    if not text or _ADVERT.search(f"{title}\n{text}") or _CODE.search(text) or _NO_ASKING.search(text):
        return False
    return bool(_ASKS.search(text))


def time_in(text: str, now: dt.datetime) -> dt.datetime | None:
    """The time that is agreed on in "내일 3시에 회의실에서 봐요"; None when there is none, several, or it is no appointment."""
    from .schedule import parse_when

    if not _PLAN.search(text) or _ADVERT.search(text) or _CODE.search(text):
        return None
    found = [" ".join(m[0].split()) for m in _TIME.finditer(text)]
    if len(found) != 1:
        return None
    said = re.sub(r"(\d{1,2})/(\d{1,2})(?:\s?\([월화수목금토일]\))?", r"\1월 \2일", found[0])
    hour = re.search(r"(\d{1,2})\s*시|(한|두|세|네|다섯|여섯)\s*시", said)
    if hour and not _PART.search(said) and (hour[2] or 1 <= int(hour[1]) <= 6):
        said = said[:hour.start()] + "오후 " + said[hour.start():]  # nobody meets at three in the night
    try:
        when = parse_when(said, now)
    except ValueError:
        return None
    if when["kind"] == "once":
        return dt.datetime.strptime(when["at"], "%Y-%m-%d %H:%M")
    if when["kind"] not in ("daily", "weekly"):
        return None
    at = dt.datetime.combine(now.date(), dt.datetime.strptime(when["time"], "%H:%M").time())
    if when["kind"] == "daily":  # no day was said: today, or it is over
        return at if at > now else None
    days = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
    return next((d for i in range(8) if (d := at + dt.timedelta(days=i)) > now and days[d.weekday()] == when["days"][0]), None) if len(when["days"]) == 1 else None


# notifications of every program ------------------------------------------------------------------------------
@dataclass(frozen=True)
class Notice:
    id: str
    app: str
    title: str
    body: str
    at: float


class Notices:
    """Somebody asks and it stands there, not opened and not answered. Programs take a notification back when it was read."""

    def __init__(self, source=None) -> None:
        self.source, self.blind = source or windows_notices, False
        self.seen: dict[str, float] = {}
        self.over: set[str] = set()

    def look(self, now: float, front: str = "") -> list[Nudge]:
        notices = self.source()
        self.blind = notices is None  # the user can allow it in the settings of Windows
        if notices is None:
            return []
        here = {n.id for n in notices}
        self.seen = {k: v for k, v in self.seen.items() if k in here}
        self.over &= here
        out, asked = [], defaultdict(list)
        for n in notices:
            if n.app == "Triple" or n.title == "Triple":  # its own
                continue
            first = self.seen.setdefault(n.id, min(now, n.at or now))
            if n.id in self.over or now - n.at > 24 * 3600:
                continue
            if front and front == n.app.casefold():  # it is in front of the user
                self.over.add(n.id)
                continue
            when = dt.datetime.fromtimestamp(now)
            at = time_in(n.body, when)
            if at and at > when + dt.timedelta(minutes=20):
                self.over.add(n.id)
                before = 30 if at - when > dt.timedelta(minutes=50) else 10
                out.append(Nudge("soon", _key("told", n.app, n.title, n.body), f"{_who(n)}: \"{_short(n.body)}\" {before}분 전에 알려 드릴까요?", who=n.title or n.app,
                                 acts=[{"label": f"{before}분 전에 알려줘", "do": "remind", "at": (at - dt.timedelta(minutes=before)).strftime("%Y-%m-%d %H:%M"),
                                        "task": f"{at:%H:%M} {_who(n)}: {_short(n.body, 40)}, {before}분 전이라고 알려줘"}, _open(n.app)], until=at.timestamp()))
            elif asks(n.title, n.body):
                asked[(n.app, n.title)].append((n, first))
        for (app, title), those in asked.items():
            n, first = those[-1]
            urgent = any(_URGENT.search(x.body) for x, _ in those)
            if now - min(f for _, f in those) < (URGENT_FOR_S if urgent else ASKED_FOR_S):
                continue
            self.over |= {x.id for x, _ in those}
            out.append(Nudge("reply", _key("asked", app, title, n.body), f"{_who(n)}{_sees(_who(n))} 답을 기다려요: \"{_short(n.body)}\"", who=title or app, more={"app": app, "body": n.body},
                             acts=[{"label": "답장 써 보기", "say": f"{app}에서 '{title}'에게 온 마지막 글을 읽고 답장을 써 줘. 보내지는 말고 쓴 것만 보여줘."}, _open(app)], now=urgent))
        return out


def _who(n: Notice) -> str:
    return _short(n.title or n.app, 24)


def _open(app: str) -> dict:
    return {"label": "열기", "say": f"{app} 열어줘"}


_listener: list = []


def windows_notices() -> list[Notice] | None:
    """What stands in Windows' notification centre, of every program; None when Windows does not let us see it."""
    if sys.platform != "win32":
        return None
    import asyncio

    try:
        from winrt.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
        from winrt.windows.ui.notifications.management import UserNotificationListener, UserNotificationListenerAccessStatus
    except ImportError:
        return None

    async def go() -> list[Notice] | None:
        if not _listener:
            one = UserNotificationListener.current
            if one.get_access_status() != UserNotificationListenerAccessStatus.ALLOWED and await one.request_access_async() != UserNotificationListenerAccessStatus.ALLOWED:
                return None
            _listener.append(one)
        out = []
        for item in await _listener[0].get_notifications_async(NotificationKinds.TOAST):
            try:
                binding = item.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
                texts = [t.text for t in binding.get_text_elements()] if binding else []
                out.append(Notice(str(item.id), item.app_info.display_info.display_name, texts[0] if texts else "", " ".join(texts[1:]), item.creation_time.timestamp()))
            except (OSError, AttributeError, ValueError):  # a program that is gone, or one without words
                continue
        return out

    try:
        return asyncio.run(go())
    except (OSError, RuntimeError):
        _listener.clear()
        return None


# windows ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Win:
    hwnd: int
    title: str
    app: str
    front: bool = False
    asks: bool = False  # it keeps the window it belongs to from going on until it is answered
    hangs: bool = False
    dialog: bool = False


_WENT_WRONG = re.compile(r"오류|에러|실패|(?:할|될|열|찾을|읽을|쓸|저장할|연결할|실행할)\s?수\s?없|하지 못|되지 않(?:았|습)|손상|부족합|거부|문제가 (?:발생|생)|\berrors?\b|fail(?:ed|ure)|cannot|can't|could\s?n[o']t|unable to|"
                         r"denied|not (?:found|responding|enough)|corrupt|exception|0x[0-9a-f]{6,8}\b", re.I)
WRONG_S = 8  # so long a message stands there before it is spoken about: read, and not just pressed away
_PERCENT = re.compile(r"(?<![\d.])(100|\d{1,2})(?:\.\d+)?\s?%")


class Windows:
    def __init__(self, source=None, read=None) -> None:
        self.source, self.read = source or all_windows, read or words_of
        self.texts: dict[int, str] = {}  # what a message says, read once
        self.since: dict[tuple[int, str], float] = {}
        self.said: set[tuple[int, str]] = set()
        self.going: dict[int, dict] = {}  # windows with a percentage in the title

    def _long(self, w: Win, what: str, is_so: bool, now: float, least: float) -> bool:
        key = (w.hwnd, what)
        if not is_so:
            self.since.pop(key, None)
            self.said.discard(key)
            return False
        if now - self.since.setdefault(key, now) < least or key in self.said:
            return False
        self.said.add(key)
        return True

    def look(self, now: float) -> list[Nudge]:
        out, wins = [], self.source()
        there = {w.hwnd for w in wins}
        self.texts = {h: t for h, t in self.texts.items() if h in there}
        for keep in (self.since, self.said):
            for key in [k for k in keep if k[0] not in there]:
                keep.pop(key) if isinstance(keep, dict) else keep.discard(key)
        for w in wins:
            what = _short(w.title or w.app, 40)
            if self._long(w, "says", w.dialog or w.asks, now, WRONG_S):
                text = self.texts.setdefault(w.hwnd, " ".join(self.read(w.hwnd).split()))
                if _WENT_WRONG.search(f"{w.title} {text}"):
                    self.said.add((w.hwnd, "asks"))  # not said again as a window that waits
                    out.append(Nudge("stuck", _key("wrong", w.app, w.title, text[:200]), f"{w.app}에 문제가 생긴 것 같아요: \"{_short(text or w.title, 70)}\" 어떻게 풀지 알아볼까요?", who=w.app,
                                     acts=[{"label": "알아보기", "say": f"화면에 뜬 {w.app}의 '{what}' 창을 읽고, 왜 이런지와 어떻게 풀지 쉬운 말로 알려줘. 창의 버튼은 누르지 마."}, {"label": "보기", "do": "show", "hwnd": w.hwnd}]))
            if self._long(w, "asks", w.asks and not w.front, now, WAITS_S):
                out.append(Nudge("stuck", _key("asks", w.hwnd, w.title, int(now // 3600)), f"{w.app}의 '{what}' 창이 뒤에서 대답을 기다려요.", who=w.app,
                                 acts=[{"label": "보기", "do": "show", "hwnd": w.hwnd}]))
            if self._long(w, "hangs", w.hangs, now, HANGS_S):
                out.append(Nudge("stuck", _key("hangs", w.hwnd, int(now // 3600)), f"{w.app}{_sees(w.app)} 응답이 없어요. 저장하지 않은 것이 있으면 조금 더 기다려 보세요.", who=w.app,
                                 acts=[{"label": "보기", "do": "show", "hwnd": w.hwnd}]))
            m = _PERCENT.search(w.title)
            if m:
                at, g = int(m[1]), self.going.get(w.hwnd)
                if g is None or at < g["at"]:
                    self.going[w.hwnd] = {"at": at, "from": now, "moved": now, "app": w.app, "title": _PERCENT.sub("", w.title).strip(" -–|:()[]"), "still": False, "steps": 0}
                elif at > g["at"]:
                    g.update(at=at, moved=now, still=False, steps=g["steps"] + 1)
                elif not g["still"] and g["steps"] and at < 100 and now - g["moved"] > STILL_S and not w.front:
                    g["still"] = True
                    out.append(Nudge("stuck", _key("still", w.hwnd, at), f"{g['app']}{_sees(g['app'])} {at}%에서 {round((now - g['moved']) / 60)}분째 그대로예요.", who=w.app,
                                     acts=[{"label": "보기", "do": "show", "hwnd": w.hwnd}]))
        fronts = {w.hwnd for w in wins if w.front}
        for hwnd in list(self.going):
            g = self.going[hwnd]
            title = next((w.title for w in wins if w.hwnd == hwnd), None)
            if title is not None and _PERCENT.search(title) and g["at"] < 100:
                continue
            del self.going[hwnd]
            if g["at"] >= 90 and g["steps"] >= 3 and now - g["from"] >= LONG_S and hwnd not in fronts:  # a page that is zoomed to 90% never moved
                out.append(Nudge("done", _key("over", hwnd, g["from"]), f"{g['app']}{_sees(g['app'])} 끝났어요" + (f": {_short(g['title'], 40)}" if g["title"] and g["title"] != g["app"] else "."), who=g["app"],
                                 acts=[{"label": "보기", "do": "show", "hwnd": hwnd}] if title is not None else []))
        return out


def all_windows() -> list[Win]:
    if sys.platform != "win32":
        return []
    import ctypes

    from .apps import front_window, is_own, program_of, visible_windows

    user32, front = ctypes.windll.user32, front_window()
    user32.GetWindow.restype = ctypes.c_void_p
    out, kind = [], ctypes.create_unicode_buffer(64)
    for hwnd, title in visible_windows().items():
        if is_own(hwnd):
            continue
        owner = user32.GetWindow(ctypes.c_void_p(hwnd), 4)
        waits = bool(owner) and not user32.IsWindowEnabled(ctypes.c_void_p(owner)) and bool(user32.IsWindowEnabled(ctypes.c_void_p(hwnd)))
        out.append(Win(hwnd, title, _called(program_of(hwnd), title), hwnd == front, waits, bool(user32.IsHungAppWindow(ctypes.c_void_p(hwnd))),
                       bool(user32.GetClassNameW(ctypes.c_void_p(hwnd), kind, 64)) and kind.value == "#32770"))  # Windows' own kind of message
    return out


def words_of(hwnd: int) -> str:
    """What a small window says."""
    from .uia import make_uia

    uia = make_uia()
    if uia is None:
        return ""
    uia.target = hwnd
    try:
        found = uia.text_in_front(300)
    except Exception:  # noqa: BLE001 - it is gone, or it hangs
        return ""
    return found[:2000] if isinstance(found, str) else " ".join(name for name, _, _ in found)[:2000]


class Room:
    """The drive Windows is on gets full: said once a week, before programs fail for it."""
    LEAST, SHARE = 10 * 1024 ** 3, 0.05

    def __init__(self, usage=None) -> None:
        import shutil

        self.usage, self.next = usage or (lambda: shutil.disk_usage(Path.home().anchor)), 0.0

    def look(self, now: float) -> list[Nudge]:
        if now < self.next:
            return []
        self.next = now + 3600
        try:
            d = self.usage()
        except OSError:
            return []
        if d.free >= min(self.LEAST, self.SHARE * d.total):
            return []
        return [Nudge("stuck", _key("room", int(now // (7 * 86400))), f"디스크에 {d.free / 1024 ** 3:.1f}GB밖에 안 남았어요. 무엇이 자리를 차지하는지 볼까요?", who="디스크",
                      acts=[{"label": "알아보기", "say": "내 컴퓨터 드라이브에서 자리를 많이 차지하는 폴더와 파일을 찾아서 큰 것부터 알려줘. 지우지는 마."}])]


_names: dict[str, str] = {}


def _called(exe: str, title: str) -> str:
    """What the program calls itself ("Microsoft Excel"), else the end of its title."""
    if exe not in _names:
        name = ""
        try:
            import ctypes

            version, size = ctypes.windll.version, 0
            size = version.GetFileVersionInfoSizeW(exe, None)
            data = ctypes.create_string_buffer(size)
            if size and version.GetFileVersionInfoW(exe, 0, size, data):
                at, length = ctypes.c_void_p(), ctypes.c_uint()
                if version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(at), ctypes.byref(length)) and length.value >= 4:
                    lang, page = (ctypes.c_ushort * 2).from_address(at.value)
                    if version.VerQueryValueW(data, f"\\StringFileInfo\\{lang:04x}{page:04x}\\FileDescription", ctypes.byref(at), ctypes.byref(length)) and length.value:
                        name = ctypes.wstring_at(at.value).strip()
        except (OSError, AttributeError, ValueError):
            pass
        _names[exe] = name if 0 < len(name) <= 40 else Path(exe).stem
    return _names[exe] or _short(re.split(r"\s[-–—]\s", title)[-1], 30)


# files ------------------------------------------------------------------------------------------------------
class Downloads:
    """A download that took longer than the user looks at it. Its unfinished file is what every browser leaves beside it."""

    def __init__(self, folder: Path | None = None) -> None:
        if folder is None:
            from .files import _known

            folder = _known("Downloads")
        self.folder, self.coming = folder, {}
        self.before: set[str] | None = None

    def look(self, now: float) -> list[Nudge]:
        try:
            files = {p.name: p for p in self.folder.iterdir() if p.is_file()}
        except (OSError, AttributeError):
            return []
        unfinished = {n for n, p in files.items() if p.suffix.lower() in _COMING}
        whole = {n for n in files if n not in unfinished and not n.startswith((".", "~$")) and n.lower() != "desktop.ini"}
        out = []
        if self.before is not None:
            gone = [n for n in self.coming if n not in unfinished]
            longest = max((now - self.coming[n] for n in gone), default=0.0)
            new = sorted(whole - self.before)
            if gone and new and longest >= LONG_S:
                name = new[-1]
                out.append(Nudge("done", _key("file", name, int(now)), f"다 받았어요: {_short(name, 50)}" + (f" 외 {len(new) - 1}개" if len(new) > 1 else ""), who="다운로드",
                                 acts=[{"label": "열기", "do": "open", "path": str(self.folder / name)}, {"label": "폴더 보기", "do": "open", "path": str(self.folder)}]))
        self.coming = {n: self.coming.get(n, now) for n in unfinished}
        self.before = whole
        return out


# times ------------------------------------------------------------------------------------------------------
def coming_up(events: list[dict], now: dt.datetime, find=None) -> list[Nudge]:
    """An appointment of today, ten minutes before: {"at": "15:00", "what": ..., "where": ...}. With the file that belongs to it."""
    out = []
    for e in events:
        try:
            at = dt.datetime.combine(now.date(), dt.datetime.strptime(str(e["at"]), "%H:%M").time())
        except (KeyError, ValueError):
            continue
        left = (at - now).total_seconds() / 60
        if not 0 < left <= BEFORE_MIN:
            continue
        what, where = _short(str(e.get("what") or "일정"), 40), _short(str(e.get("where") or ""), 60)
        acts = []
        link = re.search(r"https://[^\s\"'<>]+", str(e.get("where") or ""))
        if link:
            acts.append({"label": "들어가기", "do": "open", "path": link[0]})
        path = find(what) if find else None
        if path:
            acts.append({"label": f"'{_short(Path(path).name, 24)}' 열기", "do": "open", "path": str(path)})
        out.append(Nudge("soon", _key("event", now.date(), e["at"], what), f"{max(1, round(left))}분 뒤 {at:%H:%M} {what}" + (f" ({where})" if where and not link else ""),
                         who=what, acts=acts, until=at.timestamp() + 300, now=True))
    return out


_NO_HABIT = re.compile(r"^(?:응|네|아니|그만|멈춰|이어서|계속|다시|방금|아까|그거|이거|저거)|\?$|뭐|왜|어떻게")


def habit(asked: list[dict], now: dt.datetime, scheduled: list[str] = ()) -> Nudge | None:
    """The same request on three days or more at about this time (the same weekday, on workdays, or every day), and not yet today."""
    def plain(t: str) -> str:
        return re.sub(r"[\s.,!?~]+", "", t).casefold()

    groups: dict[str, list[tuple[dt.datetime, str]]] = defaultdict(list)
    for row in asked:
        try:
            at = dt.datetime.strptime(row["at"], "%Y-%m-%d %H:%M")
        except (KeyError, ValueError, TypeError):
            continue
        if now - at < dt.timedelta(days=35) and len(plain(row["said"])) >= 5 and not _NO_HABIT.search(row["said"].strip()):
            groups[plain(row["said"])].append((at, row["said"]))
    busy = {plain(t) for t in scheduled}
    for key, those in groups.items():
        if key in busy or any(at.date() == now.date() for at, _ in those):
            continue
        first = {}
        for at, _ in sorted(those):
            first.setdefault(at.date(), at)
        middle = median(at.hour * 60 + at.minute for at in first.values())
        days = sorted(d for d, at in first.items() if abs(at.hour * 60 + at.minute - middle) <= 45)
        if len(days) < 3 or not -10 <= now.hour * 60 + now.minute - middle <= 40:
            continue
        same = [d for d in days if d.weekday() == now.weekday()]
        recent = [d for d in days if (now.date() - d).days <= 7]
        if len(same) >= 3 and len(same) >= len(days) - 1:
            often, every = f"{'월화수목금토일'[now.weekday()]}요일마다", f"매주 {'월화수목금토일'[now.weekday()]}요일"
        elif len(recent) >= 3 and all(d.weekday() < 5 for d in days):
            if now.weekday() >= 5:
                continue
            often, every = "평일 이맘때", "평일"
        elif len(recent) >= 3:
            often, every = "매일 이맘때", "매일"
        else:
            continue
        said, clock = those[-1][1], f"{int(middle) // 60:02d}:{int(middle) % 60:02d}"
        return Nudge("habit", _key("habit", key, now.date()), f"{often} \"{_short(said, 40)}\"를 시키셨어요. 지금 할까요?", who=said,
                     acts=[{"label": "지금 하기", "say": said}, {"label": "앞으로 알아서 하기", "do": "every", "when": f"{every} {clock}", "task": said}],
                     until=now.timestamp() + 3600)
    return None


# is this a good moment? --------------------------------------------------------------------------------------
def occupied() -> bool:
    """A film, a game or slides over the whole screen, or a call: whatever uses the microphone, except Triple."""
    if sys.platform != "win32":
        return False
    import ctypes

    state = ctypes.c_int()
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value in (2, 3, 4):
        return True
    return covers_the_screen() or mic_in_use()


def covers_the_screen() -> bool:
    """The window in front lies over a whole monitor, the taskbar too, without a title bar: a film in a browser is not always told by Windows."""
    import ctypes
    from ctypes import wintypes

    from .apps import front_window, is_own

    class Monitor(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    user32, hwnd = ctypes.windll.user32, ctypes.c_void_p(front_window())
    if not hwnd or is_own(hwnd.value):
        return False
    name, rect, monitor = ctypes.create_unicode_buffer(64), wintypes.RECT(), Monitor(ctypes.sizeof(Monitor))
    user32.GetClassNameW(hwnd, name, 64)
    if name.value in ("Progman", "WorkerW", "Shell_TrayWnd") or name.value.startswith("Windows.UI.Core"):  # the desktop, the start menu, the lock screen
        return False
    user32.MonitorFromWindow.restype = ctypes.c_void_p
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)) or not user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromWindow(hwnd, 2)), ctypes.byref(monitor)):
        return False
    a, titled = monitor.all, user32.GetWindowLongW(hwnd, -16) & 0xC00000 == 0xC00000
    return not titled and rect.left <= a.left and rect.top <= a.top and rect.right >= a.right and rect.bottom >= a.bottom


def mic_in_use() -> bool:
    import winreg

    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    own = str(Path(sys.executable).parent).replace("\\", "#").casefold()

    def any_in(path: str) -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, i)
                    if name == "NonPackaged":
                        if any_in(path + "\\" + name):
                            return True
                        continue
                    if name.casefold().startswith(own):
                        continue
                    try:
                        with winreg.OpenKey(key, name) as app:
                            if winreg.QueryValueEx(app, "LastUsedTimeStart")[0] and winreg.QueryValueEx(app, "LastUsedTimeStop")[0] == 0:
                                return True
                    except OSError:
                        continue
        except OSError:
            pass
        return False

    return any_in(base)


def idle_s() -> float:
    """Seconds since the last key or move of the mouse."""
    if sys.platform != "win32":
        return 0.0
    import ctypes

    class Last(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("at", ctypes.c_uint)]

    last = Last(ctypes.sizeof(Last), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - last.at) & 0xFFFFFFFF) / 1000


def now_s() -> float:
    return time.time()
