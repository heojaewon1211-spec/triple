"""Showing the user how, one step at a time: Triple points, the user presses, and the next step comes by itself (2.10.0). Nothing is pressed or typed by Triple."""

from __future__ import annotations

import re
import time

from .meanwhile import _CALLED

_AGAIN_S = 5.0  # the box is drawn anew so often: what it stands at may have moved
_QUIET_S = 1.5  # somebody who has not typed for so long is done with the field


_HOW = re.compile(r"(?:(?:는|은|ㄴ)\s?(?:법|방법)|어떻게\s\S.{0,20}(?:지|는지|는\s?지))(?:을|를|도)?\s*(?:좀\s*)?(?:화면(?:에|에서|으로)\s*)?(?:하나씩\s*|차근차근\s*|천천히\s*)?(?:알려|가르쳐|보여|안내해)\s?(?:줘요?|주세요|줄래|줄\s?수\s?있어)?$"
                  r"|(?:따라\s?(?:할|하)\s?수?\s?있게|(?:직접|내가|혼자)\s*(?:직접\s*)?(?:할|해\s?볼|눌러\s?볼|누를)\s?(?:게|테니(?:까)?|거니까))\S{0,2}\s*(?:좀\s*)?(?:알려|가르쳐|안내해|보여|짚어|가리켜)\s?(?:줘요?|주세요|만\s?줘)$"
                  r"|(?:어디(?:를|서|에서)?|뭘|무엇을|어떤\s?(?:걸|버튼을?))\s*(?:눌러|클릭해|들어가)(?:야)?\s?(?:해|하지|하나|되지|돼|될까|하는지\s*(?:알려\s?줘?|보여\s?줘?|가르쳐\s?줘?))(?:요|나요|줘|주세요)?$"
                  r"|(?:옆에서\s*)?(?:안내(?:만)?\s?해|짚어|가리켜)\s?(?:줘요?|주세요|만\s?줘)$|안내\s?모드(?:로)?(?:\s*(?:해|켜|바꿔|가자))?\s?(?:줘|주세요)?$", re.I)
_WENT = re.compile(r"(?:응|네|예|어|음|그래)?[\s,]*(?:(?:다\s?)?(?:했어|눌렀어|됐어|했는데|열었어|들어갔어|눌렀는데|적었어|썼어|골랐어)(?:요)?|(?:그\s?)?다음(?:은|엔|에는|으로)?(?:\s?(?:뭐야|뭐|뭘\s?해|어디|단계))?|그리고|이제|계속|안\s?보여(?:요)?|없어(?:요)?|없는데(?:요)?|어디(?:\s?(?:에\s?있어|에|야|있어))?(?:요)?)?", re.I)


def wanted(said: str) -> bool:
    """Do they want to be shown, rather than have it done?"""
    return bool(_HOW.search(_CALLED.sub("", " ".join(said.split())).strip(".!?~ ")))


def goes_on(said: str) -> bool:
    """In the middle of being shown: "눌렀어", "다음은?", "안 보여"."""
    return bool(_WENT.fullmatch(" ".join(said.split()).strip(".!?~ ")))


def _inside(x: float, y: float, rect, more: int = 6) -> bool:
    return rect[0] - more <= x <= rect[2] + more and rect[1] - more <= y <= rect[3] + more


def wait_for_the_user(guard, draw, where, title, value=None, focused=None, wait_s: float = 60.0, stopped=lambda: False, tick: float = 0.05) -> tuple[str, int]:
    """("pressed" | "filled" | "left" | "changed" | "gone" | "late" | "stopped", clicks beside it).

    draw(rect) shows it, where() tells where it is now (None: nowhere), title() the window in front. For a field: value() is what stands in it
    (None: nobody may know, a password) and focused() whether the cursor is in it."""
    since, rect = time.monotonic(), where()
    if rect is None:
        return "gone", 0
    end, first, drawn, looked = since + wait_s, title(), 0.0, since
    field = focused is not None
    was = value() if field else None
    last, at, entered, beside, lost = was, since, bool(field and focused()), 0, 0
    while True:
        now = time.monotonic()
        if stopped():
            return "stopped", beside
        for when, x, y in [p for p in list(guard.presses) if p[0] > since]:
            since = when
            if _inside(x, y, rect):
                if not field:
                    return "pressed", beside
                entered = True
            else:
                beside += 1
        if field and now - looked >= 0.2:
            looked, inside = now, focused()
            entered = entered or inside
            new = value()
            if new != last:
                last, at, entered = new, now, True
            if entered and new is not None and new != was and (not inside or now - at >= _QUIET_S):
                return "filled", beside
            if entered and not inside and (new is None or beside or now - at >= _QUIET_S):
                return "left", beside
        elif not field and now - looked >= 0.3:
            looked = now
            if title() != first:
                return "changed", beside
        if now - drawn >= _AGAIN_S:
            there = where() if drawn else rect
            lost = lost + 1 if there is None else 0
            if lost == 2:
                return "gone", beside
            if there is not None:
                rect = there
                draw(rect)
            drawn = now
        if now >= end:
            return "late", beside
        time.sleep(tick)
