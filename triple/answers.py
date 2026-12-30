"""Questions this PC answers itself (2.8.0): sums, dates, the battery, the room on the disk, whether the internet is there. Claude would take seconds
and some of the user's limit for each. Anything that is not wholly understood is Claude's."""

from __future__ import annotations

import datetime as dt
import re
import shutil
import sys
import time
from decimal import Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext
from pathlib import Path

from . import everyday

_ASK = r"\s*(?:은|는|이|가)?\s*(?:얼마(?:나)?\s?(?:야|지|예요|에요|죠|되지|돼|인지)?|몇\s?(?:이야|이지|이에요|이죠|이냐)?|계산(?:해|하면)?|뭐(?:야|지|예요)|답(?:이|은)?)?\s*(?:좀\s*)?(?:알려|말해|계산해)?\s*(?:줘요|줘|주세요|줄래|봐)?$"
_UNIT = {"억": 10 ** 8, "만": 10 ** 4, "천": 10 ** 3, "백": 10 ** 2}
_NUMBER = r"\d[\d,]*(?:\.\d+)?(?:\s*(?:억|천만|백만|만|천|백)(?:\s*\d[\d,]*(?:\.\d+)?\s*(?:천만|백만|만|천|백))*(?:\s*\d{1,4}(?![\d,]))?)?"
_SIGNS = [(r"더하기|플러스|\+", "+"), (r"빼기|마이너스|[-−–]", "-"), (r"곱하기|[*×✕xX]", "*"), (r"나누기|÷|/", "/")]
_TOKEN = re.compile(rf"\s*(?:(?P<n>{_NUMBER})\s*(?P<unit>원|달러|개|명|kg|km|cm|m|g|시간|분)?|(?P<op>더하기|플러스|빼기|마이너스|곱하기|나누기|[-+*×✕xX÷/−–])|(?P<open>\()|(?P<close>\)))(?:을|를|에서|에|의|로|으로)?(?=\s|\d|[-+*×✕xX÷/−–()=]|[은는이가](?:\s|$)|$)")
_OFF = re.compile(rf"^(?P<a>{_NUMBER})\s*(?P<unit>원|달러)?(?:에서|의|을|를|짜리)?\s*(?P<p>\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로)\s*(?P<how>할인|세일|깎|인상|더|올)\S*(?:\s*(?:된|한|받은)?\s*(?:가격|금액|값))?{_ASK}")
_OF = re.compile(rf"^(?P<a>{_NUMBER})\s*(?P<unit>원|달러|개|명)?(?:의|에서)?\s*(?P<p>\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로){_ASK}")
_OFF_FIRST = re.compile(rf"^(?P<p>\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로)\s*(?P<how>할인|세일)\S*\s*(?:얼마\S*\s*)?(?P<a>{_NUMBER})\s*(?P<unit>원|달러)?{_ASK}")
_BATTERY = re.compile(r"^(?:지금\s*)?(?:노트북\s*|컴퓨터\s*)?배터리(?:가|는|이)?\s*(?:지금\s*)?(?:얼마(?:나)?|몇\s?(?:%|퍼센트|프로))\s*(?:남\S*|있\S*|야|이야|예요|이지)?(?:\s*(?:알려|말해)\s?(?:줘|주세요))?$")
_DISK = re.compile(r"^(?:지금\s*)?(?:내\s*)?(?:컴퓨터\s*|노트북\s*|피시\s*|pc\s*)?(?:(?P<d>[a-z])\s?드라이브|디스크|하드|저장\s?공간|용량|드라이브)(?:\s*(?:용량|공간))?(?:이|가|은|는)?\s*(?:지금\s*)?(?:얼마(?:나)?|몇\s?기가)\s*(?:남\S*|있\S*|비\S*)(?:\s*(?:알려|말해)\s?(?:줘|주세요))?$", re.I)
_NET = re.compile(r"^(?:지금\s*)?(?:인터넷|와이파이)(?:이|가|은|는)?\s*(?:연결\s*)?(?:돼|되나|되니|됐어|됐나|되어\s?있어|돼\s?있어|돼있어|잘\s?돼|잘\s?되나)(?:요)?$")
_WEEK = "월화수목금토일"
_WHICH = r"\s*(?:이|은|가|는)?\s*(?:며칠|몇\s?일|무슨\s?요일|언제)\s*(?:이야|야|이지|지|이에요|예요|이죠|인지)?\s*(?:좀\s*)?(?:알려|말해)?\s*(?:줘|주세요)?$"
_OF_WEEK = re.compile(rf"^(?P<w>이번|다음|다다음|저번|지난)\s?주\s*(?P<d>[{_WEEK}])요일{_WHICH}")
_MONTH_DAY = r"(?:(?P<y>\d{4})년\s*)?(?P<m>\d{1,2})월\s*(?P<d>\d{1,2})일"
_WEEKDAY = re.compile(rf"^(?:올해\s*)?{_MONTH_DAY}{_WHICH}")
_DAY_OF = re.compile(rf"^(?P<w>이번|다음|다다음|저번|지난)\s?(?:달|월)\s*(?:(?P<d>\d{{1,2}})일|(?P<last>마지막\s?날|말일))\s*{_WHICH}")
_FAR = re.compile(rf"^(?:오늘(?:부터|로부터)?\s*)?(?P<n>\d{{1,4}})\s*(?P<u>일|주)\s*(?P<way>뒤|후|전){_WHICH}")
_UNTIL = re.compile(rf"^(?:앞으로\s*)?(?:{_MONTH_DAY}|(?P<name>크리스마스|성탄절|새해|연말|올해\s?끝))\s*까지\s*(?:며칠|몇\s?일|얼마나)\s*(?:남\S*|이야|야|있어\S*)?(?:\s*(?:알려|말해)\s?(?:줘|주세요))?$")


def _value(text: str) -> Decimal:
    text = text.replace(",", "").replace(" ", "")
    if re.fullmatch(r"[\d.]+", text):
        return Decimal(text)
    total, part = Decimal(0), Decimal(0)
    for number, unit in re.findall(r"(\d+(?:\.\d+)?)?(천만|백만|억|만|천|백)?", text):
        if not number and not unit:
            continue
        one = Decimal(number or 1)
        if unit in ("억", "만"):
            total, part = total + (part + one if number else part or one) * _UNIT[unit], Decimal(0)
        elif unit in ("천만", "백만"):
            total += (part + one) * _UNIT[unit[0]] * 10 ** 4
            part = Decimal(0)
        else:
            part += one * _UNIT.get(unit, 1)
    return total + part


def _shown(value: Decimal) -> str:
    if abs(value) >= 10 ** 15:
        raise ValueError("no everyday sum")
    rounded = value.quantize(Decimal("0.0001")) if value != value.to_integral_value() else value
    text = f"{rounded:,f}"
    return ("약 " if rounded != value else "") + (text.rstrip("0").rstrip(".") if "." in text else text)


def _sum(tokens: list) -> Decimal:
    """+ - after * / as at school; `tokens` is used up."""
    def one() -> Decimal:
        t = tokens.pop(0)
        if t == "(":
            v = level()
            if tokens.pop(0) != ")":
                raise ValueError
            return v
        if t == "-":
            return -one()
        if not isinstance(t, Decimal):
            raise ValueError
        return t

    def product() -> Decimal:
        v = one()
        while tokens and tokens[0] in ("*", "/"):
            v = v * one() if tokens.pop(0) == "*" else v / one()
        return v

    def level() -> Decimal:
        v = product()
        while tokens and tokens[0] in ("+", "-"):
            v = v + product() if tokens.pop(0) == "+" else v - product()
        return v

    v = level()
    if tokens and tokens[0] != ")":
        raise ValueError
    return v


def _reckoned(said: str) -> str:
    for way in (_OFF, _OFF_FIRST, _OF):
        hit = way.match(said)
        if hit:
            a, p = _value(hit["a"]), Decimal(hit["p"])
            how = hit.groupdict().get("how")
            v = a * p / 100 if how is None else a * (100 - p) / 100 if how in ("할인", "세일", "깎") else a * (100 + p) / 100
            return f"{_shown(v)}{hit['unit'] or ''}"
    body = re.sub(r"=\s*$", "", said)
    tokens, at, units, wrote = [], 0, set(), False
    while at < len(body):
        hit = _TOKEN.match(body, at)
        if hit is None:
            break
        if hit["n"]:
            tokens.append(_value(hit["n"]))
            units |= {hit["unit"]} - {None}
        elif hit["op"]:
            tokens.append(next(sign for words, sign in _SIGNS if re.fullmatch(words, hit["op"])))
            wrote = True
        else:
            tokens.append(hit[0].strip()[0])
        at = hit.end()
    if not wrote or sum(isinstance(t, Decimal) for t in tokens) < 2 or not re.fullmatch(_ASK, body[at:]) or re.fullmatch(r"\d{2,4}(?:\s*[-/]\s*\d{1,4}){1,2}", body.strip()):  # a date, a phone number
        return ""
    if "/" in tokens and re.search(r"\d/\d", body) and not re.search(r"=|얼마|몇|계산", said):  # "24/7", "9/11", 1/2: as often no sum
        return ""
    v = _sum(list(tokens))
    return f"{_shown(v)}{units.pop() if len(units) == 1 and '/' not in tokens else ''}"


_WON = rf"(?P<a>{_NUMBER})\s*(?P<unit>원|달러|개|명|kg|km|cm|m|g)?"
_BY = r"(?P<b>\d[\d,]*(?:\.\d+)?)"
_SAID_SUMS = [("+", re.compile(rf"^{_WON}에(?:다가?)?\s*(?P<b>{_NUMBER})\s*(?:원|달러|개|명)?(?:을|를)?\s*더하면{_ASK}")), ("-", re.compile(rf"^{_WON}에서\s*(?P<b>{_NUMBER})\s*(?:원|달러|개|명)?(?:을|를)?\s*(?:빼면|쓰면){_ASK}")),
              ("*", re.compile(rf"^{_WON}(?:에|을|를|짜리)?\s*(?P<b>{_NUMBER})\s*(?:을|를)?\s*(?:곱하면|개(?:면|를?\s*사면)|배(?:면|는|은)?|번이면){_ASK}")),
              ("/", re.compile(rf"^{_WON}(?:을|를)?\s*{_BY}\s*(?:명|사람|개|등분)?(?:이서|으로|로|이|한테|에게)?\s*(?:똑같이\s*)?나누면{_ASK}")),
              ("/", re.compile(rf"^{_BY}\s*(?:명|사람)(?:이서|이|한테|에게)?\s*{_WON}(?:을|를)?\s*(?:똑같이\s*)?나누면{_ASK}"))]
_POWER_OF = re.compile(rf"^(?P<a>\d[\d,]*(?:\.\d+)?)의?\s*(?:(?P<n>\d{{1,3}})\s*제?곱|(?P<two>제곱)|(?P<three>세제곱)){_ASK}")
_ROOT = re.compile(rf"^(?:루트|제곱근)\s*(?P<a>\d[\d,]*(?:\.\d+)?){_ASK}")
# kind: {unit: how many of the first}; the words people use, the longer first
_UNITS = {"m": {"미터": "1", "킬로미터": "1000", "km": "1000", "센티미터": "0.01", "센티": "0.01", "센치": "0.01", "cm": "0.01", "밀리미터": "0.001", "mm": "0.001", "m": "1", "킬로": "1000", "키로": "1000", "마일": "1609.344", "야드": "0.9144", "피트": "0.3048", "인치": "0.0254"},
          "g": {"그램": "1", "g": "1", "킬로그램": "1000", "킬로": "1000", "키로": "1000", "kg": "1000", "톤": "1000000", "밀리그램": "0.001", "mg": "0.001", "파운드": "453.59237", "온스": "28.349523125", "근": "600", "돈": "3.75"},
          "m2": {"제곱미터": "1", "평방미터": "1", "m2": "1", "㎡": "1", "평": "3.3057851", "헥타르": "10000", "에이커": "4046.8564224", "제곱킬로미터": "1000000"},
          "s": {"초": "1", "분": "60", "시간": "3600", "일": "86400", "주일": "604800", "주": "604800"},
          "l": {"리터": "1", "l": "1", "밀리리터": "0.001", "ml": "0.001", "cc": "0.001", "갤런": "3.785411784"},
          "b": {"바이트": "1", "킬로바이트": "1024", "kb": "1024", "메가바이트": "1048576", "메가": "1048576", "mb": "1048576", "기가바이트": "1073741824", "기가": "1073741824", "gb": "1073741824", "테라바이트": "1099511627776", "테라": "1099511627776", "tb": "1099511627776"},
          "v": {"킬로미터퍼아워": "1", "km/h": "1", "마일퍼아워": "1.609344", "mph": "1.609344", "노트": "1.852"}}
_UNIT_WORD = "|".join(sorted({re.escape(u) for units in _UNITS.values() for u in units}, key=len, reverse=True))
_CONVERT = re.compile(rf"^(?P<a>{_NUMBER})\s*(?P<from>{_UNIT_WORD})(?:\s*(?P<a2>\d[\d,]*(?:\.\d+)?)\s*(?P<from2>{_UNIT_WORD}))?(?:은|는|이|가|을|를|면|이면|이라면)?\s*(?:몇\s*(?P<to>{_UNIT_WORD})|(?P<to2>{_UNIT_WORD})(?:로|으로)\s*(?:얼마|몇|바꾸면|바꿔|하면)?(?:\s*(?P<to3>{_UNIT_WORD}))?)"
                      r"\s*(?:이야|야|이지|지|이에요|예요|인지|이죠|죠|얼마야|돼|되지)?\s*(?:알려\s?줘|말해\s?줘)?$", re.I)
_HEAT = re.compile(r"^(?:(?P<unit>섭씨|화씨)\s*)?(?P<a>-?\d+(?:\.\d+)?)\s*도(?:는|은|가|를|면)?\s*(?P<to>섭씨|화씨)(?:로|론|으로)?\s*(?:몇\s*도|얼마)?\s*(?:야|이야|지|이지|예요|인지|죠)?$")


def _converted(said: str) -> str:
    hit = _HEAT.match(said)
    if hit and hit["unit"] != hit["to"]:
        a = Decimal(hit["a"])
        v = a * 9 / 5 + 32 if hit["to"] == "화씨" else (a - 32) * 5 / 9
        return f"{hit['to']} {_shown(v.quantize(Decimal('0.1')))}도"
    hit = _CONVERT.match(said)
    if hit is None:
        return ""
    to = (hit["to"] or hit["to3"] or hit["to2"]).lower()
    units = next((u for u in _UNITS.values() if hit["from"].lower() in u and to in u and (not hit["from2"] or hit["from2"].lower() in u)), None)
    if units is None:
        return ""
    whole = _value(hit["a"]) * Decimal(units[hit["from"].lower()]) + (_value(hit["a2"]) * Decimal(units[hit["from2"].lower()]) if hit["from2"] else 0)
    v = whole / Decimal(units[to])
    near = v.quantize(Decimal("0.01")) if abs(v) >= 1 else v.quantize(Decimal("0.0001"))
    return ("" if near == v else "약 ") + _shown(near) + (hit["to"] or hit["to3"] or hit["to2"])


def _said_sum(said: str) -> str:
    for sign, way in _SAID_SUMS:
        hit = way.match(said)
        if hit:
            a, b = _value(hit["a"]), _value(hit["b"])
            v = a + b if sign == "+" else a - b if sign == "-" else a * b if sign == "*" else a / b
            whole = v.quantize(Decimal(1)) if hit["unit"] == "원" else v  # nobody pays a part of a won
            return f"{'' if whole == v else '약 '}{_shown(whole)}{hit['unit'] or ''}"
    hit = _POWER_OF.match(said)
    if hit:
        n = 2 if hit["two"] else 3 if hit["three"] else int(hit["n"])
        return _shown(_value(hit["a"]) ** n) if n <= 60 else ""
    hit = _ROOT.match(said)
    return _shown(_value(hit["a"]).sqrt()) if hit else ""


def _day(at: dt.date, now: dt.date) -> str:
    return f"{f'{at.year}년 ' if at.year != now.year else ''}{at.month}월 {at.day}일 {_WEEK[at.weekday()]}요일"


_NEAR = re.compile(r"^(?P<d>그저께|어제|내일|모레|글피)(?:은|는|이|가)?\s*(?:며칠|몇\s?일|무슨\s?요일|몇\s?월\s?며칠)\s*(?:이야|야|이지|지|이었지|이었어|였지|이에요|예요|이죠|인지)?\s*(?:알려\s?줘|말해\s?줘)?$")
_MONTH_LEFT = re.compile(r"^(?P<w>이번\s?달|이달|올해)(?:은|이|도)?\s*(?:며칠|몇\s?일|얼마나)\s*남\S*$")


def _date(said: str, today: dt.date) -> str:
    hit = _NEAR.match(said)
    if hit:
        return _day(today + dt.timedelta(days={"그저께": -2, "어제": -1, "내일": 1, "모레": 2, "글피": 3}[hit["d"]]), today) + "이에요."
    hit = _MONTH_LEFT.match(said)
    if hit:
        end = dt.date(today.year, 12, 31) if hit["w"] == "올해" else (today.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        return f"{(end - today).days}일 남았어요." if end > today else "오늘이 마지막 날이에요."
    hit = _OF_WEEK.match(said)
    if hit:
        week = {"이번": 0, "다음": 1, "다다음": 2, "저번": -1, "지난": -1}[hit["w"]]
        return _day(today - dt.timedelta(days=today.weekday() - _WEEK.index(hit["d"]) - 7 * week), today) + "이에요."
    hit = _DAY_OF.match(said)
    if hit:
        month = today.year * 12 + today.month - 1 + {"이번": 0, "다음": 1, "다다음": 2, "저번": -1, "지난": -1}[hit["w"]]
        first = dt.date(month // 12, month % 12 + 1, 1)
        if hit["last"]:
            return _day((first + dt.timedelta(days=31)).replace(day=1) - dt.timedelta(days=1), today) + "이에요."
        return _day(first.replace(day=int(hit["d"])), today) + "이에요."
    hit = _FAR.match(said)
    if hit:
        days = int(hit["n"]) * (7 if hit["u"] == "주" else 1)
        return _day(today + dt.timedelta(days=-days if hit["way"] == "전" else days), today) + "이에요."
    hit = _WEEKDAY.match(said)
    if hit:
        return _day(dt.date(int(hit["y"] or today.year), int(hit["m"]), int(hit["d"])), today) + "이에요."
    hit = _UNTIL.match(said)
    if hit:
        name = hit["name"]
        month, day = (int(hit["m"]), int(hit["d"])) if not name else (12, 25) if name in ("크리스마스", "성탄절") else (1, 1) if name == "새해" else (12, 31)
        at = dt.date(int(hit["y"] or today.year), month, day)
        if at < today and not hit["y"]:
            at = dt.date(today.year + 1, month, day)
        left = (at - today).days
        return "오늘이에요." if left == 0 else f"{left}일 남았어요. {_day(at, today)}이에요." if left > 0 else f"{-left}일 지났어요."
    return ""


def _battery() -> str:
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("line", ctypes.c_byte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_byte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]

    s = Status()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) or s.percent == 255 or s.flag & 128:
        return "이 PC에는 배터리가 없어요."
    left = f" {s.left // 3600}시간 {s.left % 3600 // 60}분쯤 쓸 수 있어요." if s.line == 0 and 0 < s.left < 360000 else " 충전기가 꽂혀 있어요." if s.line == 1 else ""
    return f"배터리 {s.percent}% 남았어요.{left}"


def _disk(letter: str | None) -> str:
    root = f"{letter.upper()}:\\" if letter else Path.home().anchor
    try:
        d = shutil.disk_usage(root)
    except OSError:
        return f"{letter.upper()} 드라이브는 없어요." if letter else ""
    gb = 1024 ** 3
    return f"{root[:1] if root[1:2] == ':' else root} 드라이브 {d.total / gb:,.0f}GB 중 {d.free / gb:,.0f}GB 남았어요."


def _net() -> str:
    import ctypes

    flags = ctypes.c_ulong()
    return "네, 인터넷에 연결되어 있어요." if ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(flags), 0) else "아니요, 인터넷에 연결되어 있지 않아요."


_DONE = re.compile(r"^(?P<day>오늘|어제|그저께|방금|아까|최근에?)\s*(?:내가\s*|네가\s*|너(?:가|한테)\s*|트리플(?:이|한테)\s*)?(?:뭐|무엇을|무슨\s?일(?:을)?|뭘)\s*(?:했(?:어|지|나|니|더라)|시켰(?:어|지|더라|나)|해\s?줬(?:어|지))(?:요)?$"
                   r"|^(?P<day2>오늘|어제|그저께|최근에?)\s*(?:네가\s*|트리플이\s*)?(?:한\s?일|해\s?준\s?(?:일|것|거)|시킨\s?(?:일|것|거))(?:을|를|은|이)?\s*(?:좀\s*)?(?:뭐야|뭐지|알려\s?줘|보여\s?줘|정리해\s?줘|말해\s?줘|요약해\s?줘)?(?:요)?$")


def _done(said: str, today: dt.date) -> str:
    """"어제 뭐 했지?": what Triple did for the user, from its own memory."""
    hit = _DONE.match(said)
    if hit is None:
        return ""
    from .memory import Memory

    day = hit["day"] or hit["day2"]
    back = {"오늘": 0, "어제": 1, "그저께": 2}.get(day)
    rows = Memory().tasks()
    if back is not None:
        rows = [t for t in rows if t["at"].startswith((today - dt.timedelta(days=back)).isoformat())]
    rows = rows[-3:] if day in ("방금", "아까") else rows[-12:]
    if not rows:
        return f"{day} 한 일은 아직 없어요." if back is not None else "아직 한 일이 없어요."
    return "\n".join([f"{day if back is not None else '최근에'} 한 일이에요." if len(rows) > 1 else f"{day if back is not None else '최근에'} 한 일은 하나예요.",
                      *(f"- {t['at'][11:]} {t['request'][:80]}" for t in rows)])


def answer(asked: str, now: dt.datetime | None = None) -> str:
    """The answer in a sentence, "" when it is not one of these for certain."""
    said = " ".join(asked.split()).strip(" .!?~")
    if not said or len(said) > 60 or "\n" in asked:
        return ""
    told = everyday.clock(said, now.timetuple() if now else time.localtime())
    if told:
        return told + "."
    try:
        if re.search(r"\d", said):
            said = re.sub(r"(?<![\d가-힣.])(?<!\d\s)(?=[만천백]\s?(?:\d|원))", "1", said)  # "만 2천원"
            with localcontext() as c:
                c.prec = 30
                got = _converted(said) or _said_sum(said) or _reckoned(said)
            if got:
                return f"{got}{'이에요' if _ends_closed(got) else '예요'}."
        from .deeds import asked as deeds_of

        got = deeds_of(said, now) or _date(said, (now or dt.datetime.now()).date()) or _done(said, (now or dt.datetime.now()).date())
        if got:
            return got
    except (ValueError, IndexError, InvalidOperation, DivisionByZero, Overflow, OverflowError):
        return ""
    if sys.platform != "win32":
        return ""
    try:
        if _BATTERY.match(said):
            return _battery()
        from . import this_pc, trash

        what = this_pc.asked(said)
        if what:
            return this_pc.told(what)
        if trash.asked(said) == ("list", ""):
            return trash.told(trash.items())
        if (hit := _DISK.match(said)):
            return _disk(hit["d"])
        if _NET.match(said):
            return _net()
    except (OSError, AttributeError):
        pass
    return ""


def _ends_closed(text: str) -> bool:
    """이에요 after a sound that is closed (3: 삼), 예요 after an open one (2: 이)."""
    last = text[-1]
    if last.isdigit():
        if last == "0":
            return True
        return last in "13678"
    return "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0
