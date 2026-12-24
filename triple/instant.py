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
    "다음곡": ("key", {"keys": "nexttrack"}, "다음 곡"), "이전곡": ("key", {"keys": "prevtrack"}, "이전 곡"),
}
for _same, _words in {  # other everyday words for the same
        "새탭": "새탭열어 새탭만들어 새탭띄워", "맨아래로": "맨아래로내려 맨아래로가 끝까지내려", "맨위로": "맨위로올려 맨위로가",
        "소리키워": "소리올려 소리높여 소리크게 볼륨키워 볼륨높여 볼륨크게", "뒤로": "뒤로가기 이전페이지로 이전페이지로가",
        "소리줄여": "소리내려 소리낮춰 소리작게 볼륨줄여 볼륨낮춰 볼륨작게", "다음탭": "다음탭으로 다음탭으로가",
        "이전탭": "이전탭으로 이전탭으로가", "다음곡": "다음노래 다음곡틀어 다음노래틀어", "이전곡": "이전노래 이전곡틀어 이전노래틀어",
        "화면캡처": "캡처 캡쳐", "창최대화": "창크게", "전체선택": "모두선택", "음소거": "소리음소거"}.items():
    _COMMANDS.update(dict.fromkeys(_words.split(), _COMMANDS[_same]))
_FILLER = {"좀", "조금", "하나", "지금", "한번", "빨리", "페이지", "페이지를", "이", "여기서"}  # words that change nothing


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
        if result == STOPPED or result.startswith(("Blocked", "The user declined", "Error", "No ")):
            run.opened = name if run.stopped else None
            return f"{name}: 열지 않았어요"
        return f"{name} 열었어요"
    run.opened, run.stopped, run.waiting = None, False, False
    return run


def make_instant_runner(direct, center: tuple[float, float]):
    """A callable for VoiceLoop.instant and the bridge: does a simple command at once (see triple.reflex)."""
    from .reflex import Reflex

    return Reflex(direct, center)
