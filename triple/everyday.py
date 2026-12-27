"""Everyday requests with one meaning, that need nobody to look at the screen: which tab, how far down, the time, a file by its
name, how bright the screen is. Claude would take seconds for each; these take none."""

from __future__ import annotations

import re
import subprocess
import sys
import time

_DONE = r"\s?(?:줘요|줘|주세요|줄래|봐|요)?$"
_COUNT = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "첫": 1}
_TAB = re.compile(rf"^(?:(?P<n>\d|{'|'.join(_COUNT)})\s?번째|(?P<n2>[1-8])번|(?P<first>맨\s?(?:앞|처음|왼쪽)|처음)|(?P<last>맨\s?(?:뒤|끝|오른쪽)|마지막))\s*(?:에\s?있는\s*)?탭"
                  r"(?:으로|로|을|를)?\s*(?:가|이동해|바꿔|넘어가|열어|보여|눌러|선택해|전환해)?" + _DONE)
_TABS_CLOSED = re.compile(r"^탭(?:을|를)?\s*(?P<n>[2-5]|두|세|네|다섯)\s?개(?:만|를|을)?\s*닫아" + _DONE)
_FAR = re.compile(r"^(?:스크롤(?:을)?\s*)?(?:(?P<far>쭉|쭈욱|주욱|많이|한참|확)|(?P<near>살짝|한\s?칸만?|조금만))\s*(?:더\s*)?(?:스크롤(?:을)?\s*)?(?P<way>아래로|밑으로|위로)?\s*(?P<do>내려|올려|스크롤해)" + _DONE)
_PAGE = re.compile(r"^(?:페이지\s?(?P<key>다운|업)|한\s?(?:페이지|화면)(?:만)?\s*(?:더\s*)?(?P<do>내려|올려))(?:\s?해)?" + _DONE)
_CLOCK = re.compile(r"^(?:지금|현재)?\s*(?:시간|시각|몇\s?시)(?:이|은|가)?\s*(?:몇\s?시)?\s*(?:지금|몇\s?분)?\s*(?:이?야|이?지|인지|이?에요|예요|이?냐|인가요?|이?니)?\s*(?:좀\s*)?(?:알려|말해)?" + _DONE)
_DAY = re.compile(r"^(?:오늘)(?:은|이)?\s*(?:날짜(?:가|는)?\s*)?(?:며칠|몇\s?일|몇\s?월\s?며?몇?\s?[칠일]|무슨\s?요일|날짜|요일)(?:을|를|가|은|이)?\s*(?:이?야|이?지|인지|이?에요|예요|이?냐|인가요?|이?니|뭐야)?\s*(?:좀\s*)?(?:알려|말해)?" + _DONE)
_BRIGHT = re.compile(r"^(?:(?:화면|모니터|노트북|컴퓨터)\s*)*밝기(?:를)?\s*(?:(?:좀|조금만?|더|살짝만?|많이)\s*)*(?:(?P<n>\d{1,3})\s?(?:%|퍼센트|프로)?\s*(?:$|(?:으로|로)\s*(?:해|맞춰|줄여|낮춰|내려|올려|높여|키워|바꿔|설정해))|(?P<most>최대|제일\s?밝게|끝까지)(?:로|으로)?\s*(?:해|올려|높여|키워|맞춰)"
                     r"|(?P<up>올려|높여|키워|밝게\s?해)|(?P<down>낮춰|줄여|내려|어둡게\s?해))" + _DONE)
_BRIGHTER = re.compile(r"^(?:화면|모니터)(?:을|를|이)?\s*(?:좀\s*|더\s*)*(?:(?P<up>밝게)|(?P<down>어둡게))\s*(?:해|바꿔)" + _DONE)

_PLACE = r"바탕\s?화면|다운로드|내\s?문서|문서|사진|음악|동영상"
_THERE = re.compile(rf"^(?P<place>{_PLACE})\s*(?:폴더)?\s*(?:에\s?서|안?에\s?있는|에|속|의|안에서)\s+(?P<what>\S.{{0,59}}?)(?:을|를)?\s*(?:열어|켜|띄워|보여)" + _DONE)
_A_FILE = re.compile(r"^(?P<what>\S.{0,59}?(?:\.[A-Za-z0-9]{2,5}|\s?파일))(?:을|를)?\s*(?:열어|켜|띄워|보여)" + _DONE)
_NEWEST = re.compile(r"^(?:방금|아까|최근(?:에)?|마지막(?:으로)?|제일\s?최근에?|가장\s?최근에?)\s*(?:다운로드(?:한|받은|\s받은|된)?|다운\s?받은|내려받은|받은)\s*(?:파일|거|것)(?:을|를)?\s*(?:열어|켜|띄워|보여)" + _DONE)
_POINTS = re.compile(r"(?:^|\s)(?:이|그|저|이거|그거|저거|아까|방금|어제|그제|지난\S*|아무|모든|새|첫|마지막|제일|가장|최근\S*|첨부\S*)(?:\s|$)|\s다$|번째|전부|모두|\S(?:고|서|면|거나)\s|\S(?:은|는|던|한|된|린|든|낸|쓴|온|본|준)\s+파일$|폴더$|^파일$")


_A_FOLDER = re.compile(r"^(?P<what>\S.{0,39}?)\s*폴더(?:를|을|로)?\s*(?:좀\s*)?(?:열어|켜|띄워|보여|들어가)" + _DONE)
_DRIVE = re.compile(r"^(?P<d>[a-z])\s?(?:드라이브|:)(?:를|을|로)?\s*(?:좀\s*)?(?:열어|켜|띄워|보여|들어가)" + _DONE, re.I)
_SIZED = re.compile(r"^(?P<name>\S.{0,19}?)\s*(?:창)?(?:을|를|은|는)?\s*(?:(?P<min>최소화|(?<=창)\s*작게|내려\s?놔|숨겨)|(?P<max>최대화|(?<=창)\s*크게|꽉\s?차게)|(?P<back>원래\s?크기로|이전\s?크기로))\s*(?:해|만들어|바꿔|돌려)?" + _DONE)
_NOT_A_PROGRAM = re.compile(r"^(?:이|그|저|지금|현재|모든|다른|옆|뒤)?\s*(?:창|화면|글자|글씨|폰트|소리|볼륨|음량|사진|그림|이미지|영상|동영상|표|칸|이거|그거|저거|이것|그것|더|좀|조금|전체)(?:을|를|이|가)?$|\s(?:글자|글씨|소리|사진|그림|크기|버튼)$")
_MUTE = re.compile(r"^(?:(?:소리|스피커|볼륨|컴퓨터\s*소리)(?:를|을)?\s*)?(?:(?P<off>음소거\s*(?:를\s*)?(?:풀어|해제(?:해)?|꺼|취소(?:해)?|끝내))|(?P<on>음소거\s*(?:를\s*)?(?:해|켜|걸어)?))" + _DONE)
_SOUND_OFF = re.compile(r"^(?:소리|스피커)(?:를|을)?\s*(?:꺼|없애|죽여)" + _DONE)
_SOUND_ON = re.compile(r"^(?:소리|스피커)(?:를|을)?\s*다시\s*켜" + _DONE)


def folder_named(said: str) -> str | None:
    """"여행" in "여행 폴더 열어줘", "D:" in "D드라이브 열어줘"."""
    drive = _DRIVE.match(said)
    if drive:
        return drive["d"].upper() + ":"
    hit = _A_FOLDER.match(said)
    if hit is None or re.fullmatch(_PLACE, hit["what"]) or re.search(r"[/\\]", hit["what"]):
        return None
    what = hit["what"].strip("\"'“”‘’ ")
    return None if _POINTS.search(what) or re.search(r"(?:에\s?서|에|안의?|속의?|는|은|던|된|한|상위|부모|공유|받은|보낸)$", what) else what


def window_sized(said: str) -> tuple[str, str] | None:
    """("크롬", "min") in "크롬 최소화해줘"; None for the window in front, or for what is no window."""
    hit = _SIZED.match(said)
    if hit is None or _NOT_A_PROGRAM.search(hit["name"]):
        return None
    return hit["name"], "min" if hit["min"] else "max" if hit["max"] else "back"


def mute(said: str) -> bool | None:
    """Is the sound to go off (True) or to come back (False)?"""
    hit = _MUTE.match(said)
    return False if _SOUND_ON.match(said) or hit and hit["off"] else True if hit or _SOUND_OFF.match(said) else None


def tab(said: str) -> str | None:
    """The key for "세 번째 탭으로 가줘"."""
    hit = _TAB.match(said)
    if hit is None or said.endswith("탭") and not hit["n2"] and not hit["n"]:
        return None
    if hit["first"]:
        return "ctrl+1"
    if hit["last"]:
        return "ctrl+9"
    n = hit["n"] or hit["n2"]
    n = _COUNT.get(n) or int(n)
    return f"ctrl+{n}" if 1 <= n <= 8 else None


def tabs_closed(said: str) -> int | None:
    hit = _TABS_CLOSED.match(said)
    return (_COUNT.get(hit["n"]) or int(hit["n"])) if hit else None


def how_far(said: str) -> tuple[str, int] | None:
    """("down", 15) in "쭉 내려줘"."""
    hit = _FAR.match(said)
    if hit is None or hit["do"] == "스크롤해" and not hit["way"]:
        return None
    return ("up" if hit["way"] == "위로" or not hit["way"] and hit["do"] == "올려" else "down"), 15 if hit["far"] else 2


def page_key(said: str) -> str | None:
    hit = _PAGE.match(said)
    return None if hit is None else "Page_Down" if hit["key"] == "다운" or hit["do"] == "내려" else "Page_Up"


def clock(said: str, now: time.struct_time | None = None) -> str | None:
    """What a look at the clock answers."""
    now = now or time.localtime()
    if _CLOCK.match(said) and re.search(r"몇\s?시|시간|시각", said) and said.strip() not in ("시간", "시각"):
        return f"{'오전' if now.tm_hour < 12 else '오후'} {now.tm_hour % 12 or 12}시 {f'{now.tm_min}분' if now.tm_min else '정각'}이에요"
    if _DAY.match(said):
        return f"{now.tm_year}년 {now.tm_mon}월 {now.tm_mday}일 {'월화수목금토일'[now.tm_wday]}요일이에요"
    return None


def bright(said: str) -> int | str | None:
    """70 in "밝기 70으로 해줘", "+" and "-" in "화면 밝게 해줘"."""
    hit = _BRIGHT.match(said) or _BRIGHTER.match(said)
    if hit is None:
        return None
    got = hit.groupdict()
    if got.get("n"):
        return int(got["n"]) if int(got["n"]) <= 100 else None
    return 100 if got.get("most") else "+" if got.get("up") else "-"


def _brightness() -> int:
    """How bright the laptop's own screen is, asked in this process: a PC without one is told apart at once."""
    if sys.platform != "win32":
        raise OSError("the brightness is for Windows")
    try:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        screens = comtypes.client.CoGetObject("winmgmts:root/WMI", dynamic=True).InstancesOf("WmiMonitorBrightness")
        return int(next(iter(screens)).CurrentBrightness)
    except Exception as exc:  # noqa: BLE001 - "Not supported" on a monitor with a cable
        raise OSError(f"this screen's brightness cannot be set from Windows ({type(exc).__name__})") from None


def set_brightness(to: int | str) -> int:
    """The light of a laptop's own screen (Windows' WMI; a monitor on a cable has none). Raises OSError where it cannot."""
    now = _brightness()
    level = to if isinstance(to, int) else max(5, min(100, now + (20 if to == "+" else -20)))
    script = ("$ErrorActionPreference='Stop'; Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
              f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=[uint32]0; Brightness=[byte]{level}}} | Out-Null; {level}")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=8,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise OSError("Windows did not answer") from None
    if r.returncode or not r.stdout.strip().isdigit():
        raise OSError("this screen's brightness cannot be set from Windows")
    return int(r.stdout)


def file_named(said: str) -> tuple[str, str] | None:
    """(folder, name) in "다운로드 폴더에서 계약서 열어줘" and "보고서.pdf 열어줘"; ("다운로드", "") for the newest that came."""
    if _NEWEST.match(said):
        return "다운로드", ""
    hit = _THERE.match(said)
    place = re.sub(r"\s", "", hit["place"]).removeprefix("내") if hit else ""
    hit = hit or _A_FILE.match(said)
    if hit is None or _POINTS.search(hit["what"].strip()) or "/" in hit["what"] or re.search(r"\.(?:com|net|org|kr|io|gg|me|tv|ai|co|dev|app)$", hit["what"], re.I):
        return None
    name = re.sub(r"\s*(?:이라는|라는)?\s?파일$|\s+좀$", "", hit["what"]).strip().strip("\"'“”‘’")
    return (place, name) if name else None
