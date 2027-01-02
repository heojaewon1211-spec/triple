"""How fast the mouse goes, changed with one word, also in the middle of a task: "천천히", "더 빨리", "원래 속도로" (2.10.0)."""

from __future__ import annotations

import re
from pathlib import Path

from .actions import MOUSE_SPEEDS
from .assistant import called
from .meanwhile import _CALLED
from .runtime import read_pace, write_pace

_ORDER = list(MOUSE_SPEEDS)  # instant, fast, normal, slow
_IT = r"(?:(?:마우스|커서|포인터|화살표)(?:를|을|가|는)?\s*(?:속도(?:를|을)?\s*)?)"
_MUCH = r"(?:(?P<most>제일|가장|최대한)|(?:좀|조금|조금만|더|좀더|조금더|너무|훨씬|아주|많이)\s*)*\s*"
_DO = r"(?:\s*(?:해|움직여|움직이게\s?해|가|눌러|클릭해|하자|바꿔)(?:\s?(?:줘요?|주세요|봐|라|요))?)?"
_SLOW = re.compile(rf"^{_IT}?{_MUCH}(?:천천히|느리게|느긋하게|slower|slow down){_DO}$", re.I)
_FAST = re.compile(rf"^{_IT}?{_MUCH}(?:빨리|빠르게|빨리빨리|faster|speed up){_DO}$", re.I)
_USUAL = re.compile(rf"^(?:{_IT}\s*(?:원래(?:대로)?|보통|처음)(?:\s*속도)?|(?:원래|보통|처음)\s*속도)(?:으로|로|처럼)?{_DO}$", re.I)
_TOO = re.compile(rf"^{_IT}(?:너무|좀|조금)?\s*(?:(?P<fast>빨라|빠르다|빠른데|빨라요|빨라서\s?안\s?보여)|(?P<slow>느려|느리다|느린데|느려요|답답해))(?:요)?$")


def asked(said: str, working: bool = False) -> str:
    """"slower", "faster", "slowest", "instant", "usual", or "" for anything else. Without a task "빨리 해줘" is about what was talked of."""
    said = " ".join(_CALLED.sub("", (called(said) or said).strip()).split()).strip(".!~ ")
    too = _TOO.match(said)
    if too:
        return "slower" if too["fast"] else "faster"
    if _USUAL.match(said):
        return "usual"
    for pattern, more, most in ((_SLOW, "slower", "slow"), (_FAST, "faster", "instant")):
        hit = pattern.match(said)
        if hit:
            if more == "faster" and not working and re.search(r"빨리\s*(?:해|가|하자)|빠르게\s*해", said) and not re.match(_IT, said):
                return ""
            return most if hit["most"] else more
    return ""


def now(usual: str, path: str | Path | None = None) -> str | None:
    """The speed asked for in words, while the setting is what it was then; None when nothing was asked."""
    kept = read_pace(path)
    return kept[0] if kept and kept[1] == usual and kept[0] in MOUSE_SPEEDS else None


def change(way: str, usual: str, path: str | Path | None = None) -> str:
    """Does it and says it. Both programs of Triple read it before their next movement."""
    if way == "usual":
        write_pace(None, usual, path)
        return "마우스를 원래 속도로 움직일게요."
    was = _ORDER.index(now(usual, path) or usual)
    to = _ORDER.index(way) if way in MOUSE_SPEEDS else max(0, min(len(_ORDER) - 1, was + (1 if way == "slower" else -1)))
    slower = way in ("slower", "slow")
    if to == was:
        return "이미 가장 천천히 움직이고 있어요." if slower else "이미 가장 빨리 움직이고 있어요."
    write_pace(_ORDER[to], usual, path)
    return f"마우스를 {'가장 ' if to in (0, len(_ORDER) - 1) else '더 '}{'천천히' if slower else '빨리'} 움직일게요. “원래 속도로”라고 하면 되돌려요."
