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
    "엔터": ("key", {"keys": "Return"}, "엔터"), "엔터쳐": ("key", {"keys": "Return"}, "엔터"),
}


def match_instant(text: str) -> tuple[str, dict, str] | None:
    """(action, params, label) for a whole simple command, else None."""
    plain = re.sub(r"[\s.,!?~。…]+", "", text)
    if plain in _COMMANDS:
        return _COMMANDS[plain]
    for ending in _ENDINGS:
        if plain.endswith(ending) and plain[: -len(ending)] in _COMMANDS:
            return _COMMANDS[plain[: -len(ending)]]
    return None


def make_instant_runner(direct, center: tuple[float, float]):
    """A callable for VoiceLoop.instant: runs a matched command through DirectTools, returns a short label."""
    def run(text: str) -> str | None:
        hit = match_instant(text)
        if hit is None:
            return None
        action, params, label = hit
        if action == "scroll":
            result = direct.scroll(center[0], center[1], params["direction"], 5)
        else:
            result = direct.press_key(params["keys"])
        if result.startswith("Dry run"):
            return f"{label} (미리보기)"
        if result == STOPPED or result.startswith(("Blocked", "The user declined", "Error")):
            return f"{label}: 하지 않았어요"
        return label
    return run
