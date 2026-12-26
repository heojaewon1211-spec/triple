"""Instant commands for `triple voice`: a few everyday keys and scrolls run at once, without Claude.

Like the instant commands of other desktop agents: "스크롤 내려" should not wait seconds for a model.
They go through DirectTools, so the dry run, the safety gate, Esc Esc and the user-input pause all apply.
Only whole, simple utterances match; anything longer ("스크롤 내려서 로그인 눌러줘") goes to Claude.
"""

from __future__ import annotations

import re

from .direct import STOPPED

_ENDINGS = ("해줘요", "해줘", "줘요", "해요", "줘", "봐", "해", "요")

_DOWN = ("scroll", {"direction": "down"}, "스크롤 내림")
_UP = ("scroll", {"direction": "up"}, "스크롤 올림")
_COMMANDS: dict[str, tuple[str, dict, str]] = {
    "스크롤내려": _DOWN, "아래로스크롤": _DOWN, "내려": _DOWN,
    "스크롤올려": _UP, "위로스크롤": _UP, "올려": _UP,
    "뒤로가": ("key", {"keys": "alt+Left"}, "뒤로"), "뒤로": ("key", {"keys": "alt+Left"}, "뒤로"),
    "앞으로가": ("key", {"keys": "alt+Right"}, "앞으로"), "앞으로": ("key", {"keys": "alt+Right"}, "앞으로"),
    "새로고침": ("key", {"keys": "F5"}, "새로고침"),
    "새탭": ("key", {"keys": "ctrl+t"}, "새 탭"),
    "다음탭": ("key", {"keys": "ctrl+Tab"}, "다음 탭"), "이전탭": ("key", {"keys": "ctrl+shift+Tab"}, "이전 탭"),
    "복사": ("key", {"keys": "ctrl+c"}, "복사"),
    "붙여넣기": ("key", {"keys": "ctrl+v"}, "붙여넣기"),
    "전체선택": ("key", {"keys": "ctrl+a"}, "전체 선택"),
    "되돌리기": ("key", {"keys": "ctrl+z"}, "되돌리기"), "실행취소": ("key", {"keys": "ctrl+z"}, "되돌리기"),
    "탭닫아": ("key", {"keys": "ctrl+w"}, "탭 닫기"), "닫은탭다시열어": ("key", {"keys": "ctrl+shift+t"}, "닫은 탭 열기"),
    "확대": ("key", {"keys": "ctrl+equal"}, "확대"), "축소": ("key", {"keys": "ctrl+minus"}, "축소"),
    "맨위로": ("key", {"keys": "ctrl+Home"}, "맨 위로"), "맨아래로": ("key", {"keys": "ctrl+End"}, "맨 아래로"),
    "바탕화면보여": ("key", {"keys": "super+d"}, "바탕 화면"), "창최대화": ("key", {"keys": "super+Up"}, "창 최대화"),
    "화면캡처": ("key", {"keys": "super+shift+s"}, "화면 캡처"), "화면캡쳐": ("key", {"keys": "super+shift+s"}, "화면 캡처"),
    "소리키워": ("key", {"keys": "audiovolumeup", "repeat": 5}, "소리 크게"),
    "볼륨올려": ("key", {"keys": "audiovolumeup", "repeat": 5}, "소리 크게"),
    "소리줄여": ("key", {"keys": "audiovolumedown", "repeat": 5}, "소리 작게"),
    "볼륨내려": ("key", {"keys": "audiovolumedown", "repeat": 5}, "소리 작게"),
    "음소거": ("key", {"keys": "audiomute"}, "음소거"), "소리꺼": ("key", {"keys": "audiomute"}, "음소거"),
    "엔터": ("key", {"keys": "Return"}, "엔터"), "엔터쳐": ("key", {"keys": "Return"}, "엔터"),
    "저장": ("key", {"keys": "ctrl+s"}, "저장"), "일시정지": ("key", {"keys": "playpause"}, "재생/일시정지"),
    "잘라내기": ("key", {"keys": "ctrl+x"}, "잘라내기"), "다시실행": ("key", {"keys": "ctrl+y"}, "다시 실행"),
    "인쇄": ("key", {"keys": "ctrl+p"}, "인쇄"), "전체화면": ("key", {"keys": "F11"}, "전체 화면"),
    "창최소화": ("key", {"keys": "super+Down", "repeat": 2}, "창 최소화"), "창바꿔": ("key", {"keys": "alt+Tab"}, "창 바꾸기"),
    "다음곡": ("key", {"keys": "nexttrack"}, "다음 곡"), "이전곡": ("key", {"keys": "prevtrack"}, "이전 곡"),
}
for _same, _words in {  # other everyday words for the same
        "새탭": "새탭열어 새탭만들어 새탭띄워", "맨아래로": "맨아래로내려 맨아래로가 끝까지내려", "맨위로": "맨위로올려 맨위로가",
        "소리키워": "소리올려 소리높여 소리크게 볼륨키워 볼륨높여 볼륨크게", "뒤로": "뒤로가기 이전페이지로 이전페이지로가",
        "소리줄여": "소리내려 소리낮춰 소리작게 볼륨줄여 볼륨낮춰 볼륨작게", "다음탭": "다음탭으로 다음탭으로가",
        "이전탭": "이전탭으로 이전탭으로가", "다음곡": "다음노래 다음곡틀어 다음노래틀어", "이전곡": "이전노래 이전곡틀어 이전노래틀어",
        "화면캡처": "캡처 캡쳐", "창최대화": "창크게", "전체선택": "모두선택", "음소거": "소리음소거",
        "되돌리기": "되돌려", "닫은탭다시열어": "방금닫은탭다시열어 방금닫은탭열어 닫은탭열어", "인쇄": "프린트 출력",
        "전체화면": "전체화면으로 전체화면으로바꿔", "창바꿔": "다른창으로 다른창으로바꿔 다른창으로가 이전창으로 이전창으로가 창전환",
        "창최소화": "창내려 창작게", "화면캡쳐": "스크린샷 스크린샷찍어 화면캡처찍어"}.items():
    _COMMANDS.update(dict.fromkeys(_words.split(), _COMMANDS[_same]))
_FILLER = {"좀", "조금", "하나", "지금", "한번", "빨리", "페이지", "페이지를", "이", "여기서"}  # words that change nothing


# "안드로이드 스튜디오", "갤럭시 스토어" are programs: those words are the phone only with where it is.
THE_PHONE = r"(?:내\s*)?(?:(?:안드로이드\s*|갤럭시\s*|픽셀\s*)?(?:폰|휴대폰|핸드폰|스마트폰|휴대전화)(?:에서|에|의|으로|에다가?|은|는|을)?|(?:안드로이드|갤럭시|픽셀)(?:에서|에|의|로|에다가?))"
ON_THE_PHONE = re.compile(rf"(?:^|\s){THE_PHONE}(?=\s)")


def match_instant(text: str) -> tuple[str, dict, str] | None:
    """(action, params, label) for a whole simple command, else None."""
    plain = re.sub(r"[\s.,!?~。…]+", "", text)
    if plain not in _COMMANDS:
        words = [w for w in text.replace("한 번", " ").split() if w not in _FILLER]
        plain = re.sub(r"[\s.,!?~。…]+", "", " ".join(re.sub(r"(?<=\S)[을를]$", "", w) for w in words))
    if plain in _COMMANDS:
        return _COMMANDS[plain]
    for ending in _ENDINGS:
        if plain.endswith(ending) and plain[: -len(ending)] in _COMMANDS:
            return _COMMANDS[plain[: -len(ending)]]
    return None


# A sentence that forbids it starts nothing: "소리 키우지 마", "열지 말고 ...".
_NOT = re.compile(r"지\s*(?:마(?=$|[\s.,!~]|세|라|요|십|시)|말(?=$|[\s.,!~]|고|아|라|자))|(?:안|못)\s*(?:해|돼|되|하게)|(?:하|되|열|누르)면\s*안")


def forbids(text: str) -> bool:
    return bool(_NOT.search(text))


_PLEASE = r"\s*(?:줘요|줘|주세요|줄래|봐|요)?$"
_LOUD = re.compile(r"^(?:소리|볼륨|음량)(?:를|을)?(\d{1,3})(?:퍼센트|프로|%)?(으로|로)?(?:해|맞춰|설정해|바꿔|줄여|낮춰|내려|올려|높여|키워)?(?:줘요|줘|주세요|요)?$")
_BY = re.compile(r"(?:줄여|낮춰|내려|올려|높여|키워)")


def volume_in(text: str) -> int | None:
    """30 in "소리 30으로 줄여줘". "소리 30 줄여줘" may be by 30 or to 30: not here."""
    plain = _squash(text).replace("좀", "")
    hit = None if re.search(r"\d[.,]\d", text) else _LOUD.match(plain)
    if hit is None or (_BY.search(plain) and not hit.group(2)):
        return None
    return int(hit.group(1)) if int(hit.group(1)) <= 100 else None


_MUSIC = re.compile(r"^(?:노래|음악|영상|동영상)(?:을|를)?(?:(다시)(?:틀어|재생해|켜)|(?:멈춰|정지해?|일시정지해?|꺼|중지해?))(?:줘요|줘|주세요|요)?$")


def music_in(text: str) -> bool | None:
    """False: pause what plays, True: go on. (What to play is Claude's.)"""
    hit = _MUSIC.match(_squash(text).replace("좀", ""))
    return None if hit is None else bool(hit.group(1))


_FOLDER = re.compile(r"^(다운로드|문서|내문서|바탕화면|사진|음악|동영상|비디오)폴더(?:를|을|로)?(?:열어|켜|보여|가|띄워)(?:줘요|줘|주세요|요)?$")
_PLACE = re.compile(r"^(내pc|내컴퓨터|휴지통)(?:를|을|으로|로)?(?:열어|켜|보여|가|띄워)(?:줘요|줘|주세요|요)?$")


def folder_in(text: str) -> str | None:
    plain = _squash(text).replace("좀", "")
    hit = _FOLDER.match(plain) or _PLACE.match(plain)
    return hit.group(1) if hit else None


_WINDOW = re.compile(r"^(.{1,20}?)\s*(?:창)?(?:으로|로)\s*(?:좀\s*)?(?:바꿔|가|전환해|넘어가|돌아가|이동해)" + _PLEASE)
_NOT_WINDOWS = re.compile(r"(?:모드|화면|페이지|위|아래|옆|앞|뒤|탭|글자|영어|한글|한국어|폰트|색|배경|말투|반말|존댓말|폴더|사이트)$|\d$")


def window_in(text: str) -> str | None:
    """"크롬" in "크롬으로 바꿔줘": a name; whether there is such a window is seen when it is done."""
    hit = _WINDOW.match(text.strip().rstrip(".!~ "))
    name = hit.group(1).strip() if hit else ""
    return name if name and not _NOT_WINDOWS.search(name) and len(name.split()) <= 3 else None


SEARCHES = {"구글": "https://www.google.com/search?q={}", "네이버": "https://search.naver.com/search.naver?query={}",
            "다음": "https://search.daum.net/search?q={}", "유튜브": "https://www.youtube.com/results?search_query={}",
            "위키백과": "https://ko.wikipedia.org/w/index.php?search={}", "쿠팡": "https://www.coupang.com/np/search?q={}"}
_ON_THE_WEB = ("인터넷", "웹", "새탭", "크롬", "엣지", "웨일", "파이어폭스")  # the browser itself: Google
_SEARCH = re.compile(r"^(?P<where>" + "|".join([*SEARCHES, "인터넷", "웹", r"새\s*탭", "크롬", "엣지", "웨일", "파이어폭스"]) +
                     r")\s*(?:에서|에다가?|에|으로|로)\s+(?P<what>\S.{0,59}?)\s*(?:좀\s*)?(?:검색|검색해)" + _PLEASE)
_MORE_THAN_WORDS = re.compile(r"\S(?:고|서|면)\s|그거|이거|저거|아까|방금|\n|(?:다음|그리고)\s")


def search_in(text: str) -> tuple[str, ...] | None:
    """("유튜브", "아이유") in "유튜브에서 아이유 검색해줘". Without a place it may be the page's own search: Claude's."""
    from .memory import looks_secret

    browser, inside = in_browser(" ".join(text.split()).rstrip(".!?~ "))
    if browser and _SEARCH.match(inside):  # "크롬에서 유튜브에서 아이유 검색해줘"
        found = search_in(inside)
        return (*found[:2], browser) if found else None
    hit = _SEARCH.match(" ".join(text.split()).rstrip(".!?~ "))
    if hit is None:
        return None
    what = hit["what"].strip().strip("\"'“”‘’")
    last = what[-2:-1]
    if "가" <= last <= "힣" and what[-1] == ("을" if (ord(last) - 0xAC00) % 28 else "를"):  # 여름을, 아이유를; not 가을
        what = what[:-1]
    if not what.strip() or _MORE_THAN_WORDS.search(what + " ") or looks_secret(what):
        return None
    where = hit["where"].replace(" ", "")
    if where == "다음" and not re.match(r"다음\s*에서", text.strip()):  # "다음에 ...": next time
        return None
    if where in _BROWSERS:
        return "구글", what.strip(), where  # in that one, not in the one Windows would take
    return ("구글" if where in _ON_THE_WEB else where), what.strip()


_BROWSERS = ("크롬", "엣지", "웨일", "파이어폭스")
_IN_BROWSER = re.compile(rf"^(?:구글\s*)?({'|'.join(_BROWSERS)})(?:\s*브라우저)?\s*(?:에서|으로|로|에)\s+(\S.*)$")


def in_browser(text: str) -> tuple[str, str]:
    """("크롬", "유튜브 열어줘") in "크롬에서 유튜브 열어줘"; ("", text) when none is named."""
    hit = _IN_BROWSER.match(text.strip())
    return (hit.group(1), hit.group(2)) if hit else ("", text)


_OPEN_ENDINGS = ("열어줘요", "열어줘", "열어요", "열어", "켜줘", "켜", "가줘", "가", "이동해줘", "이동해", "보여줘", "보여")
_PARTICLES = ("으로", "로", "을", "를", "좀")


def _squash(text: str) -> str:
    return re.sub(r"[\s.,!?~。…]+", "", text).casefold()


def find_shortcut(text: str, shortcuts: dict) -> str | None:
    """The registered site named in `text` ("이메일 열어줘", "깃 허브로 가줘"), else None.

    Only opening: the name, with at most a particle and an opening verb, nothing else."""
    plain = _squash(text)
    for name in sorted(shortcuts, key=lambda n: -len(_squash(n))):  # 유튜브 뮤직 before 유튜브
        key = _squash(name)
        if not key or not plain.startswith(key):
            continue
        rest = plain[len(key):]
        for particle in _PARTICLES:
            if rest.startswith(particle):
                rest = rest[len(particle):]
                break
        if rest == "" or rest in _OPEN_ENDINGS:
            return name
    return None


def mentions_shortcut(text: str, shortcuts: dict) -> str | None:
    """The registered site whose name appears anywhere in `text` (heard mid-sentence)."""
    plain = _squash(text)
    keys = {_squash(n): n for n in shortcuts if _squash(n)}
    for key in sorted(keys, key=len, reverse=True):
        at = plain.find(key)
        if at < 0:
            continue
        said = plain[at:]
        if any(k != key and k.startswith(said) for k in keys):
            return None  # it may still become the longer name
        return keys[key]
    return None


class Early:
    """What was opened before a sentence ended. Each sentence has its own: the next one never clears it."""

    def __init__(self) -> None:
        self.name: str | None = None
        self.stopped = False  # Esc Esc while it was opening: the sentence is over
        self.waiting = False  # started, but its window had not come yet


def make_open_runner(direct):
    """A callable that opens a registered site through DirectTools (its dry run, gate and stop apply)."""
    def run(text: str, mentioned: bool = False) -> str | None:
        run.stopped = run.waiting = False
        getattr(direct, "new_request", lambda: None)()  # a stop from before this sentence is over
        if ON_THE_PHONE.search(text):  # "폰에서 유튜브 열어줘": not here
            return None
        shortcuts = direct.cfg.shortcuts
        name = mentions_shortcut(text, shortcuts) if mentioned else find_shortcut(text, shortcuts)
        if name is None:
            from .apps import finished_opening

            app = direct.apps.asked(text) if not mentioned or finished_opening(text) else None  # a program needs its verb too: "메모장 열어"
            if app is None:
                return None
            name, result = app[0], direct.open_app(app[0])
            run.stopped = result == STOPPED  # by the user: so is the rest of the sentence
            run.opened = name if result.startswith(("opened", "started")) or result == STOPPED else None
            run.waiting = result.startswith("started")
            if result.startswith("Dry run"):
                return f"{name} 열기 (미리보기)"
            return f"{name} 열었어요" if result.startswith(("opened", "started")) else f"{name}: 열지 않았어요"
        run.opened = name
        result = direct.open_shortcut(name)
        run.stopped = result == STOPPED
        if result.startswith("Dry run"):
            return f"{name} 열기 (미리보기)"
        if result == STOPPED or result.startswith(("Blocked", "The user declined", "The user did not", "Error", "No ")):
            run.opened = name if run.stopped else None
            return f"{name}: 열지 않았어요"
        return f"{name} 열었어요"
    run.opened, run.stopped, run.waiting = None, False, False
    return run


def make_instant_runner(direct, center: tuple[float, float]):
    """A callable for VoiceLoop.instant and the bridge: does a simple command at once (see triple.reflex)."""
    from .reflex import Reflex

    return Reflex(direct, center)
