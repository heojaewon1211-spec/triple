"""Timers, alarms and reminders (2.8.0): "10분 타이머", "3시에 약 먹으라고 알려줘", "매일 8시에 깨워줘". Set at once, without Claude, and Windows itself
rings at the time, also when Triple is closed by then.

Only what is to be said is one of these. What has to be looked up or done at that time ("내일 9시에 날씨 알려줘") is a planned task (triple.schedule).
"""

from __future__ import annotations

import datetime as dt
import re
import threading
import uuid
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json
from .schedule import _NUMBERS, _PARTS, describe, parse_when

MOST = 50
AHEAD = 5  # so many times of one that comes again are left with Windows
_changed = threading.Event()  # something was set or taken away in this program
_STAMP = "%Y-%m-%d %H:%M:%S"
_END = r"\s*(?:줘요|줘|주세요|주실래요|줄래요?|봐|요)?$"
_MORE = {"스무": 20, "서른": 30, "이십오": 25, "이십": 20, "십오": 15, "삼십": 30, "사십": 40, "오십": 50, "십": 10, "오": 5}  # "십 분", "삼십 초"
_N = r"(?:\d{1,3}|" + "|".join(sorted([*_NUMBERS, *_MORE], key=len, reverse=True)) + ")"
_SPAN = rf"(?=\S)(?:(?P<h>{_N})\s*시간\s*)?(?:(?P<half>반)|(?P<m>{_N})\s*분)?\s*(?:(?P<s>{_N})\s*초)?"
_TIMER = re.compile(rf"^(?:{_SPAN})\s*(?:짜리\s*)?(?:타이머|알람)(?:를|을)?\s*(?:좀\s*)?(?:맞춰|켜|설정해|시작해|걸어|재|돌려|해)?{_END}")
_TIMER2 = re.compile(rf"^(?:(?P<name>\S.{{0,20}}?)\s+)?타이머(?:를|을)?\s*(?:{_SPAN})(?:으로|로|만)?\s*(?:맞춰|켜|설정해|시작해|걸어|재|돌려|해)?{_END}")
_MEASURE = re.compile(rf"^(?:{_SPAN})\s*만\s*(?:좀\s*)?(?:재|잴|잰|세)(?:어)?\s?(?:줘요|줘|주세요|줄래|봐|게|다)?$")
_LATER = re.compile(rf"^(?:{_SPAN})\s*(?:뒤|후|이?따가?|있다가?)(?:에)?\s+(?P<what>.*\S)$")
_TELL = re.compile(rf"\s*(?:(?P<wake>깨워)|(?P<sure>(?:알람|알림|리마인더|리마인드)(?:을|를)?\s*(?:맞춰|해|울려|설정해|켜|걸어|보내|띄워|넣어))|알려|말해|얘기해|불러|(?P<told>(?<=[라다]고)\s*해)){_END}")
_LEFT = re.compile(r"^(?:지금\s*)?(?:(?P<name>\S.{0,20}?)\s+)?(?:타이머|알람|알림)(?:이|가|은|는)?\s*(?:(?:얼마나|몇\s?분|언제)\s*(?:남았|울려|끝나|울리)\S*(?:\s*(?:알려|말해)" + _END[:-1] + r")?)$")
_LIST = re.compile(r"^(?:맞춰\s?(?:둔|놓은|논)\s*|예약(?:한|된)\s*|설정(?:한|된)\s*)?(?P<of>타이머|알람|알림|리마인더)\s*(?:들\s*)?(?:목록|뭐\s*(?:있어|있지|있니|맞춰)\S*|몇\s?개\S*)(?:\s*(?:좀\s*)?(?:알려|보여|말해)" + _END[:-1] + r")?$")
_DROP = re.compile(r"^(?:(?P<which>\S.{0,40}?)\s+)?(?P<of>타이머|알람|알림|리마인더)(?:들)?(?:을|를)?\s*(?P<all>다|전부|모두)?\s*(?P<how>취소(?:해)?|지워|없애|꺼|삭제(?:해)?|해제(?:해)?|멈춰|중지(?:해)?|정지(?:해)?|종료(?:해)?|그만)" + _END)
# "7시 알람 8시로 바꿔줘", "알람 10분 미뤄줘"
_MOVE = re.compile(r"^(?:(?P<which>\S.{0,40}?)\s+)?(?P<of>타이머|알람|알림|리마인더)(?:을|를|은|는)?\s+(?P<to>\S.{0,30}?)(?:으로|로)\s*(?:좀\s*)?(?:바꿔|변경(?:해)?|옮겨|수정(?:해)?|미뤄|늦춰|당겨|앞당겨)" + _END)
_SHIFT = re.compile(rf"^(?:(?P<which>\S.{{0,40}}?)\s+)?(?P<of>타이머|알람|알림|리마인더)(?:을|를|은|는)?\s+{_SPAN}\s*(?:만\s*)?(?:더\s*)?(?:(?P<later>(?:뒤로\s*)?(?:미뤄|늦춰|늘려|연장(?:해)?))|(?:앞으로\s*)?(?:당겨|앞당겨|줄여)){_END}")
_ALARM = re.compile(r"^(?P<when>\S.*(?:시|분|반))(?:에)?\s*(?P<of>알람|리마인더)$")  # "5시 30분 알람"
_REACHED = re.compile(r"(?<=[시분반])(?:이|가)?\s*(?:되면|되거든|되는\s?대로)(?=\s|$)")  # "5시 되면"
_DAY = re.compile(r"(?:올해\s*|내년\s*)?(?:\d{1,2}\s*월\s*)?\d{1,2}\s*일|내일|모레|(?:이번\s?주|다음\s?주)?\s*[월화수목금토일]요일")  # and no hour
# What was told to be said, and no question that has to be answered then.
_QUOTED = re.compile(r"(?:라고|다고|자고|냐고|시간|할\s?거|하는\s?거|할\s?것|하는\s?것|해야\s?(?:돼|해|된다고|한다고))$")
_BEFORE = re.compile(r"전에?(?:\s|$)|되면|끝나면|오면|나오면|때(?:마다)?(?:\s|$)")


def path() -> Path:
    return default_config_path().with_name("reminders.json")


def _count(word: str | None) -> int:
    return 0 if not word else int(word) if word.isdigit() else _MORE.get(word) or _NUMBERS[word]


def _span(hit: re.Match) -> int:
    """Seconds in "1시간 30분", 0 when there is no length in it."""
    return _count(hit["h"]) * 3600 + (1800 if hit["half"] and hit["h"] else 0) + _count(hit["m"]) * 60 + _count(hit["s"])


def _long(seconds: float) -> str:
    seconds = max(0, round(seconds))
    h, m, s = seconds // 3600, seconds % 3600 // 60, seconds % 60
    return " ".join([f"{h}시간"] * bool(h) + [f"{m}분"] * bool(m) + [f"{s}초"] * (bool(s) and not h)) or "0초"


def _clock(at: dt.datetime, now: dt.datetime) -> str:
    days = (at.date() - now.date()).days
    day = {0: "오늘", 1: "내일", 2: "모레"}.get(days, f"{at.month}월 {at.day}일({'월화수목금토일'[at.weekday()]})")
    return f"{day} {'오전' if at.hour < 12 else '오후'} {at.hour % 12 or 12}시" + (f" {at.minute}분" if at.minute else "")


# Words of doing by their last syllable, and what stands before it there: 내려가, 나오, 챙기. Else 가, 오, 기 ... end a thing: 휴가, 비디오, 일기.
_DOES = {"가": "나아어와러라려해져녀겨여워가", "오": "나아어와러라려해져녀겨여", "보": "아어해러라려여와워펴", "주": "아어해러라려여와워춰켜", "두": "아어해러라려여와워춰켜",
         "내": "보끝꺼혼", "놓": "아어해러라려여와워춰켜", "시": "마모하계주가오보으", "이": "먹보붙줄울들높녹죽끓속기", "키": "시지삼일", "치": "고마외합펼다겹뭉망그",
         "지": "만던빠떨터", "나": "어떠만끝지태살", "타": "아어", "서": "어나", "자": "잠", "리": "돌올빌말틀알살늘날팔버내그뿌때드흐기놀걸"}
_DOES_ALONE = "가오내보주사타자끄쓰켜서떼매베세쉬뛰따파두대재"
_DOES_ALWAYS = "하우꾸르끄쓰뜨크"
_THINGS = re.compile(r"(?:일기|[이저다]번\s?주|다음\s?주|매주|소주|맥주|우주|공주|양주|전주|제주|광주)$")


def _does(stem: str) -> bool:
    """Is it something to do (전화하, 우유 사, 밖에 나가), not a thing (회의, 휴가)? For words whose last syllable is open."""
    word = stem.split()[-1]
    last, before = word[-1], word[-2:-1]
    if _THINGS.search(stem):
        return False
    if not before:
        return last in _DOES_ALONE
    closed = "가" <= before <= "힣" and (ord(before) - 0xAC00) % 28 != 0
    return last in _DOES_ALWAYS or before in _DOES.get(last, "") or last in "기추" and closed


def _sentence(what: str) -> str:
    """"약 먹으라고" as it is said then: "약 먹으세요."."""
    what = what.strip(" ,\"'“”‘’")
    hit = re.fullmatch(r"(.*?)(이라고|으라고|라고)", what)
    if hit and hit[1]:
        stem, how = hit[1].rstrip(), hit[2]
        last = ord(stem[-1]) - 0xAC00
        if how == "이라고":
            return f"{stem}이에요."
        if how == "으라고":
            return f"{stem}으세요."
        if 0 <= last < 11172:
            final = last % 28
            if final == 8:  # 만들라고: 만드세요
                return f"{stem[:-1]}{chr(ord(stem[-1]) - 8)}세요."
            if final == 0:
                return f"{stem}세요." if _does(stem) else f"{stem}예요."
        return f"{stem}."
    return f"{what} 알려 달라고 하셨어요."


_AT = re.compile(rf"(?<![\d:월일])\b(?P<h>\d{{1,2}})\s*시(?!간)")


def _when(text: str, now: dt.datetime) -> dict | None:
    """parse_when, for a reminder: "3시" is the next three o'clock somebody is awake at."""
    said = " ".join(text.split())
    for word, n in _NUMBERS.items():
        said = re.sub(rf"(?<![가-힣]){word}\s*(?=시(?!간))", str(n), said)
    at = _AT.search(said)
    plain = at is not None and not re.search(rf"(?:{_PARTS})(?:에)?\s*$", said[: at.start()]) and 1 <= int(at["h"]) <= 12
    again = bool(re.search(r"매일|날마다|매주|매달|매월|평일|주말|주중|마다", said))
    try:
        if not plain:
            when = _one_day(parse_when(said, now), again, now)
            if when["kind"] != "daily" or again:
                return when
            hhmm = dt.time.fromisoformat(when["time"])
            day = dt.datetime.combine(now.date(), hhmm)
            return {"kind": "once", "at": (day if day > now else day + dt.timedelta(days=1)).strftime("%Y-%m-%d %H:%M")}
        rest = (said[: at.start()] + said[at.end():]).strip()
        minute = re.match(r"\s*(?:(\d{1,2})\s*분|(반))", said[at.end():])
        hour, mi = int(at["h"]) % 12, int(minute[1]) if minute and minute[1] else 30 if minute else 0
        only = re.sub(r"\d{1,2}\s*분|반|에|쯤|정각|오늘", "", rest).strip() == ""
        if only and mi < 60:
            for day in range(3):
                for h in (hour, hour + 12):
                    t = dt.datetime.combine(now.date() + dt.timedelta(days=day), dt.time(h, mi))
                    if t > now and (h >= 6 or t - now < dt.timedelta(hours=1)):
                        return {"kind": "once", "at": t.strftime("%Y-%m-%d %H:%M")}
        part = "오후" if hour < 6 else "오전"  # 12시 is noon
        return _one_day(parse_when(said[: at.start()] + f"{part} " + said[at.start():], now), again, now)
    except ValueError:
        return None


def _one_day(when: dict, again: bool, now: dt.datetime) -> dict:
    """"금요일 9시" is the next Friday; every Friday only when that is said (매주, 마다)."""
    if when["kind"] != "weekly" or again or len(when["days"]) != 1:
        return when
    at = _next(when, now)
    return {"kind": "once", "at": at.strftime("%Y-%m-%d %H:%M")} if at else when


def _parts(body: str, now: dt.datetime) -> tuple[dict, str] | None:
    """(when, what) of "내일 9시에 회의 있다고", also the other way round."""
    words = body.split()
    for k in range(min(len(words), 7), 0, -1):
        for time_, rest in ((words[:k], words[k:]), (words[-k:], words[:-k])):
            when = _when(" ".join(time_), now) if re.search(r"[시분마다뒤후:]", " ".join(time_)) else None
            if when is not None and not re.search(r"\d\s*(?:시|분)(?!\S*고$)", " ".join(rest)):
                return when, " ".join(rest)
    for k in range(min(len(words), 4), 0, -1):  # a day without an hour: in the morning
        for time_, rest in ((words[:k], words[k:]), (words[-k:], words[:-k])):
            day = re.sub(r"에$", "", " ".join(time_))
            if _DAY.fullmatch(day) and not re.search(r"\d\s*(?:시|분)", " ".join(rest)):
                when = _when(day + " 오전 9시", now)
                if when is not None and when["kind"] == "once" and dt.datetime.strptime(when["at"], "%Y-%m-%d %H:%M") > now:
                    return when, " ".join(rest)
    return None


def understand(said: str, now: dt.datetime | None = None) -> dict | None:
    """{"do": "add" | "left" | "list" | "drop", ...}, or None: not certainly one of these."""
    now = now or dt.datetime.now()
    text = " ".join(said.split()).strip(" .!?~")
    if len(text) > 100 or "\n" in said:
        return None
    for way in (_TIMER, _TIMER2, _MEASURE):
        hit = way.match(text)
        if hit and _span(hit):
            name = (hit.groupdict().get("name") or "").strip()
            return {"do": "add", "timer": True, "name": name, "at": now + dt.timedelta(seconds=_span(hit)),
                    "text": f"{name} {_long(_span(hit))} 지났어요!".strip()}
    if _LIST.match(text):
        return {"do": "list", "of": _LIST.match(text)["of"]}
    if _LEFT.match(text):
        return {"do": "left", "name": _LEFT.match(text)["name"] or ""}
    shift = _SHIFT.match(text)
    if shift and _span(shift):
        return {"do": "move", "of": shift["of"], "which": shift["which"] or "", "by": _span(shift) * (1 if shift["later"] else -1)}
    hit = _MOVE.match(text)
    if hit:
        to = _when(hit["to"], now)
        if to is not None and to["kind"] == "once":
            return {"do": "move", "of": hit["of"], "which": hit["which"] or "", "to": dt.datetime.strptime(to["at"], "%Y-%m-%d %H:%M"),
                    "day": bool(re.search(r"내일|모레|요일|\d\s*일", hit["to"])),
                    "half": bool(re.search(r"오전|오후|아침|저녁|밤|새벽|낮|정오|자정|1[3-9]\s?[:시]|2[0-3]\s?[:시]", hit["to"]))}
    hit = _ALARM.match(text)
    if hit and _when(hit["when"], now):
        text += " 맞춰줘"
    hit = _DROP.match(text)
    if hit and not (hit["of"] == "알림" and hit["how"].startswith(("꺼", "해제", "중지", "정지"))):  # that is about Windows' own notifications
        return {"do": "drop", "of": hit["of"], "which": hit["which"] or "", "all": bool(hit["all"]) or hit["which"] in ("모든", "전체")}
    tell = _TELL.search(text)
    if tell is None or "?" in said:
        return None
    body = _REACHED.sub("에", text[: tell.start()].strip())
    if tell["told"] and re.search(r"(?:한테|에게|께|보고|더러)(?:서)?(?:\s|$)", body):
        return None  # "10분 뒤에 민수한테 오라고 해줘": that is for 민수
    later = _LATER.match(body + " ·")
    if later and _span(later):
        when, what = now + dt.timedelta(seconds=_span(later)), later["what"].strip(" ·")
        every = None
    else:
        found = _parts(body, now)
        if found is None or _BEFORE.search(found[1]):
            return None
        kind, what = found
        every = kind if kind["kind"] != "once" else None
        when = dt.datetime.strptime(kind["at"], "%Y-%m-%d %H:%M") if every is None else _next(every, now)
    what = re.sub(r"^(?:나(?:를|한테|에게)?|저(?:를|한테|에게)?|좀)\s+|\s+(?:나(?:를|한테)?|저(?:를|한테)?|좀)$", "", what).strip()
    if what in ("나", "나를", "날", "저", "저를", "좀"):
        what = ""
    if what and not tell["wake"] and not tell["sure"] and not _QUOTED.search(what) or when is None or when <= now:
        return None
    if tell["wake"]:
        say = "일어날 시간이에요!" + (f" {_sentence(what)}" if what else "")
    else:
        say = _sentence(re.sub(r"(?:을|를)$", "", what)) if what else "말씀하신 시간이에요."
    return {"do": "add", "timer": False, "name": what, "at": when, "every": every, "text": say, "wake": bool(tell["wake"])}


def _next(every: dict, after: dt.datetime) -> dt.datetime | None:
    if every["kind"] == "every":
        return after.replace(microsecond=0) + dt.timedelta(minutes=every["minutes"])
    h, m = map(int, every["time"].split(":"))
    for n in range(0, 367):
        at = dt.datetime.combine(after.date() + dt.timedelta(days=n), dt.time(h, m))
        if at <= after:
            continue
        if every["kind"] == "daily" or every["kind"] == "weekly" and ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")[at.weekday()] in every["days"]:
            return at
        if every["kind"] == "monthly":
            last = (at.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
            if at.day == min(every["day"], last.day):
                return at
    return None


class Reminders:
    """What is set, on this PC (%APPDATA%\\triple\\reminders.json); `ring` leaves them with Windows (triple.toast)."""

    def __init__(self, ring=None) -> None:
        if ring is None:
            from .toast import Ring

            ring = Ring()
        self.ring, self.changed = ring, _changed

    def all(self) -> list[dict]:
        return sorted((r for r in read_json(path(), []) if isinstance(r, dict) and {"id", "at", "text"} <= set(r)), key=lambda r: r["at"])

    def _write(self, change) -> None:
        path().parent.mkdir(parents=True, exist_ok=True)
        with locked(path()):
            write_json(path(), change(read_json(path(), [])))
        self.changed.set()

    def add(self, at: dt.datetime, text: str, every: dict | None = None, timer: bool = False, name: str = "", wake: bool = False) -> dict:
        from .memory import looks_secret

        if looks_secret(text):
            raise ValueError("비밀번호나 카드 번호 같은 것은 적어 두지 않아요.")
        if len(self.all()) >= MOST:
            raise ValueError(f"알림이 이미 {MOST}개예요. 필요 없는 것을 지워 주세요.")
        if at.microsecond:  # kept in whole seconds: never before its time
            at = at.replace(microsecond=0) + dt.timedelta(seconds=1)
        row = {"id": uuid.uuid4().hex[:12], "at": at.strftime(_STAMP), "text": text[:200], "every": every, "timer": timer, "name": name[:60], "wake": wake}
        row["rings"] = self._ring(row, at)
        self._write(lambda rows: [*rows, row])
        return row

    def _ring(self, row: dict, at: dt.datetime | None) -> bool:
        ok, times = True, 0
        while at is not None and times < (AHEAD if row["every"] else 1):
            ok = self.ring.set(row["id"], at, row["text"], loud=row["timer"] or row["wake"]) and ok
            at, times = _next(row["every"], at) if row["every"] else None, times + 1
        return ok

    def drop(self, ids: list[str]) -> None:
        for one in ids:
            self.ring.take_away(one)
        self._write(lambda rows: [r for r in rows if r.get("id") not in ids])

    def due(self, now: dt.datetime) -> list[dict]:
        """What is to be said now. One that comes again is set for its next time."""
        rows = [r for r in self.all() if r["at"] <= now.strftime(_STAMP)]
        if not rows:
            return []
        anew = {}
        for r in rows:
            if r.get("every"):
                at = _next(r["every"], now)
                self.ring.take_away(r["id"])
                anew[r["id"]] = {**r, "at": at.strftime(_STAMP), "rings": self._ring(r, at)} if at else None
        gone = {r["id"] for r in rows}
        self._write(lambda known: [n for r in known if (n := anew.get(r.get("id")) if r.get("id") in gone else r)])
        return rows

    def wait_s(self, now: dt.datetime, most: float = 20.0) -> float:
        """Until the next one, or so long that one another program of Triple's set is seen in time."""
        rows = self.all()
        return min(most, max(0.05, (dt.datetime.strptime(rows[0]["at"], _STAMP) - now).total_seconds())) if rows else most

    # in words --------------------------------------------------------------------------------------------------
    def told(self, row: dict, now: dt.datetime | None = None) -> str:
        now = now or dt.datetime.now()
        at = dt.datetime.strptime(row["at"], _STAMP)
        if row["timer"]:
            return f"{(row['name'] + ' ') if row['name'] else ''}타이머 {_long((at - now).total_seconds())} 남음"
        return (describe(row["every"]) if row["every"] else _clock(at, now)) + f": {row['name'] or ('깨우기' if row['wake'] else '알림')}"

    def do(self, want: dict, now: dt.datetime | None = None) -> str:
        """What `understand` made of the words; the answer for the user."""
        now = now or dt.datetime.now()
        if want["do"] == "add":
            row = self.add(want["at"], want["text"], want.get("every"), want["timer"], want["name"], want.get("wake", False))
            if want["timer"]:
                return f"{(want['name'] + ' ') if want['name'] else ''}타이머 {_long((want['at'] - now).total_seconds())} 시작했어요."
            soon = (want["at"] - now).total_seconds()
            when = describe(row["every"]) if row["every"] else _clock(want["at"], now) if soon > 3 * 3600 or soon % 60 > 1 and soon > 3600 else f"{_long(soon)} 뒤({_clock(want['at'], now).split(' ', 1)[1]})"
            return f"{when}에 {'깨워' if want.get('wake') else '알려'} 드릴게요."
        rows = self.all()
        if want["do"] == "left":
            rows = [r for r in rows if r["timer"] or not any(x["timer"] for x in rows)]
            rows = [r for r in rows if want["name"] in r["name"]] or rows
            if rows and rows[0]["timer"]:
                return ", ".join(self.told(r, now).removesuffix("남음").rstrip() for r in rows[:4]) + " 남았어요."
            return (", ".join(self.told(r, now) for r in rows[:4]) + "이에요.") if rows else "맞춰 둔 것이 없어요."
        if want["do"] == "list":
            return ("맞춰 둔 것: " + ", ".join(self.told(r, now) for r in rows[:8])) if rows else "맞춰 둔 것이 없어요."
        kind = [r for r in rows if r["timer"]] if want["of"] == "타이머" else [r for r in rows if not r["timer"]] or rows if want["of"] == "알람" else rows
        chosen = kind
        want = {"all": False, **want}
        if want["which"] and not want["all"]:
            bare = re.sub(r"\s+|에$", "", want["which"])
            chosen = [r for r in kind if bare in re.sub(r"\s+", "", f"{r['name']} {r['text']} {self.told(r, now)}") or bare == _bare_time(r["at"])]
        if not chosen:
            return "그런 알림은 없어요." if want["which"] else "맞춰 둔 것이 없어요."
        if len(chosen) > 1 and not want["all"]:
            return "여러 개예요. 어느 것인지 말해 주세요: " + ", ".join(self.told(r, now) for r in chosen[:6])
        if want["do"] == "move":
            return self._move(chosen[0], want, now)
        said = self.told(chosen[0], now) if len(chosen) == 1 else f"{len(chosen)}개"
        self.drop([r["id"] for r in chosen])
        return f"취소했어요: {said}"


    def _move(self, row: dict, want: dict, now: dt.datetime) -> str:
        """The same one at another time. One that comes again keeps its days."""
        was = dt.datetime.strptime(row["at"], _STAMP)
        at, every = was + dt.timedelta(seconds=want["by"]) if "by" in want else want["to"], row.get("every")
        if "to" in want and not want["half"] and (at.hour < 12) != (was.hour < 12):  # "7시 알람 8시로": of the morning, both
            at += dt.timedelta(hours=12) if at.hour < 12 else dt.timedelta(hours=-12)
            if at <= now and not want["day"]:
                at += dt.timedelta(days=1)
        if "to" in want and not want["day"] and not every and was.date() > now.date():
            at = dt.datetime.combine(was.date(), at.time())  # "7시 알람" of tomorrow stays tomorrow
        if every:
            if "time" not in every or "to" in want and want["day"]:
                return "되풀이되는 알림이라, 취소하고 새로 말해 주세요."
            every = {**every, "time": at.strftime("%H:%M")}
            at = _next(every, now)
        if at is None or at <= now:
            return "이미 지난 시간이에요."
        self.drop([row["id"]])
        text = f"{row['name']} 타이머가 끝났어요!".strip() if row["timer"] else row["text"]
        new = self.add(at, text, every, row["timer"], row["name"], row.get("wake", False))
        return f"바꿨어요: {self.told(new, now)}"


def _bare_time(at: str) -> str:
    h, m = int(at[11:13]), int(at[14:16])
    return f"{h % 12 or 12}시" + (f"{m}분" if m else "")


def set_by_words(its: Reminders, when: str, text: str, now: dt.datetime | None = None) -> str:
    """For Claude, which knows what is to be said: the time in words."""
    now = now or dt.datetime.now()
    text = " ".join(text.split())
    if not text:
        raise ValueError("text: what is to be said then?")
    later = _LATER.match(" ".join(when.split()) + " ·")
    if later and _span(later) and later["what"] == "·":
        at, every = now + dt.timedelta(seconds=_span(later)), None
    else:
        got = _when(when, now) or parse_when(when, now)  # says what was not understood
        every = got if got["kind"] != "once" else None
        at = _next(every, now) if every else dt.datetime.strptime(got["at"], "%Y-%m-%d %H:%M")
    if at is None or at <= now:
        raise ValueError("이미 지난 시간이에요.")
    row = its.add(at, text, every, name=text)
    return f"set: {its.told(row, now)}"
