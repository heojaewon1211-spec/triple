"""Safety gate: decides whether an action runs, needs the user's confirmation, or is blocked."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Verdict(Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    BLOCK = "block"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str = ""
    grave: bool = False  # silence is never a yes to this one


ALLOW = Decision(Verdict.ALLOW)

# Key combinations that are never sent (lock screen, secure attention, force quit).
_BLOCKED_COMBOS = {
    frozenset({"super", "l"}),
    frozenset({"ctrl", "alt", "delete"}),
    frozenset({"ctrl", "shift", "escape"}),
}

# Key combinations that close, quit or run things: always ask first.
_CONFIRM_COMBOS = {
    frozenset({"alt", "f4"}),
    frozenset({"ctrl", "w"}),
    frozenset({"ctrl", "q"}),
    frozenset({"ctrl", "shift", "w"}),
    frozenset({"super", "r"}),
    frozenset({"shift", "delete"}),
    frozenset({"super", "x"}),
}

_KEY_ALIASES = {
    "control": "ctrl",
    "cmd": "super",
    "win": "super",
    "windows": "super",
    "meta": "super",
    "del": "delete",
    "esc": "escape",
    "return": "enter",
    "option": "alt",
    "alt_gr": "alt",
    "altgr": "alt",
}

# Text that looks like a destructive or obfuscated shell command.
_DANGEROUS_TEXT = [
    (re.compile(r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r", re.I), "recursive force delete"),
    (re.compile(r"\bformat\s+[a-z]:", re.I), "disk formatting"),
    (re.compile(r"\bdiskpart\b", re.I), "disk formatting"),
    (re.compile(r"\bremove-item\b.*-recurse", re.I), "recursive delete"),
    (re.compile(r"\b(rd|rmdir)\s+/s", re.I), "recursive delete"),
    (re.compile(r"\bdel\s+/[a-z]*[sq]", re.I), "bulk delete"),
    (re.compile(r"-e(nc(odedcommand)?)?\s+[A-Za-z0-9+/=]{20,}", re.I), "encoded PowerShell"),
    (re.compile(r"(iwr|irm|invoke-webrequest|invoke-restmethod|curl|wget)\b[^|]*\|\s*(iex|invoke-expression|sh|bash|powershell)", re.I), "piped download-and-run"),
    (re.compile(r"\breg\s+delete\b", re.I), "registry delete"),
    (re.compile(r"\bvssadmin\b.*delete", re.I), "shadow copy delete"),
]


# Buttons whose press cannot be taken back: (what it does, the names that say so).
_FINAL = [
    ("결제", re.compile(r"결제|구매|주문\s*(하기|완료|확정)|바로\s*주문|송금|이체|입찰|구독\s*(하기|시작)|충전하기|지불|납부|^주문$|^check\s+out$"
                      r"|\b(pay|purchase|buy|checkout|subscribe|transfer|place\s+(your\s+)?order|confirm\s+order|order\s+now|donate)\b", re.I)),
    ("삭제", re.compile(r"삭제|지우기|비우기|탈퇴|초기화|포맷|제거|휴지통(으로|에)"
                      r"|\b(delete|remove|erase|uninstall|empty\s+(the\s+)?(recycle|trash)|format|factory\s+reset|wipe"
                      r"|close\s+account|discard|move\s+to\s+(the\s+)?(trash|bin|recycle\s+bin))\b", re.I)),
    ("보내기", re.compile(r"(?<!내)보내기|전송|발송|답장\s*보내|회신\s*보내|제출|신청\s*(하기|완료)|\b(send|submit)\b", re.I)),
    ("게시", re.compile(r"게시|발행|올리기|업로드\s*하기|^댓글\s*달기$|\b(publish|post|tweet|go\s+live)\b", re.I)),
]
# The same words where nothing final happens yet: a folder, a key that rubs out one character, an option.
_HARMLESS = re.compile(r"보낸\s*(편지|메일|메시지)|(결제|지불|납부)\s*(내역|수단|방법|정보|확인서)|구매\s*(내역|후기)|주문\s*내역|게시판|게시물|게시글|삭제된|삭제한"
                       r"|최근\s*삭제|전송\s*(내역|속도)|제출\s*(내역|기한)|\b(sent|deleted|posts|posted|purchases|format\s+painter"
                       r"|format\s+(cells?|menu|text|document|selection|code|file)|backspace)\b|^format$|^서식", re.I)
_PRESSED = {"Button", "SplitButton", "MenuItem", "Hyperlink", "ListItem", "Image", "Text", "Custom", "Pane", ""}


def final_press(name: str, kind: str = "Button") -> str | None:
    """What pressing something called `name` does that cannot be taken back ("결제", "삭제", ...), else None."""
    name = " ".join(name.split())
    if not name or kind not in _PRESSED:
        return None
    name = _HARMLESS.sub(" ", name).strip()  # "게시글 삭제" still deletes
    if kind in ("Text", "Custom", "Pane", "ListItem", "Hyperlink") and len(name) > 25:
        return None  # a sentence or a title that happens to have the word
    if len(name) > 60:  # a whole card or message that is one button: what it does is said at its start or end
        name = name[:25].rsplit(" ", 1)[0] + " | " + name[-25:].split(" ", 1)[-1]
    return next((what for what, words in _FINAL if words.search(name)), None)


# The same as sentences say it ("메일을 보낼까요?", "Sending the email").
_SAID = re.compile(r"보내|보낼|보냅|보낸|지우|지울|지웁|지워|지운|없애|없앨|버리|버릴|버려|버린|비우|비울|비워|올리|올릴|올려|올린"
                   r"|답장|신청|탈퇴|해지|초기화|포맷|주문|구매|결제|송금|이체|사기|살까|삭제|제출|게시|전송"
                   r"|\b(send|delet|remov|eras|post|publish|submit|pay|buy|purchas|order|transfer|wip)\w*", re.I)


def says_final(said: str) -> bool:
    """Is a card with these words about something that cannot be taken back?"""
    return bool(_SAID.search(said)) or any(words.search(said) for _, words in _FINAL)


_SAID_FINAL = {"결제": re.compile(r"주문|\border", re.I), "게시": re.compile(r"댓글|\bcomment", re.I)}


def approved_by(what: str, said: str) -> bool:
    """Did an approval card that said `said` cover this press?"""
    said = _HARMLESS.sub(" ", said)  # "게시글을 삭제할까요?" is no yes to 게시
    return any(w == what and words.search(said) for w, words in _FINAL) \
        or bool(what in _SAID_FINAL and _SAID_FINAL[what].search(said))  # "치킨 2마리 주문할까요?"


def _key(part: str) -> str:
    """One key the way the gate compares it: Super_L, super_r and win are all 'super'."""
    part = part.strip().lower()
    for side in ("_l", "_r"):
        if part.endswith(side) and len(part) > 2:
            part = part[: -len(side)]
    return _KEY_ALIASES.get(part, part)


def normalize_combo(text: str) -> frozenset[str]:
    return frozenset(_key(p) for p in text.split("+") if p.strip())


class SafetyGate:
    def __init__(self, max_type_chars: int = 1000) -> None:
        self.max_type_chars = max_type_chars

    def check(self, name: str, params: dict) -> Decision:
        # Keys pressed on their own, or held as modifiers of a click, scroll or drag: a blocked combination
        # inside a longer one (super+l+x, or a click with super+l) is still blocked.
        if name in ("key", "hold_key") or (name != "type" and params.get("text")):
            combo = normalize_combo(str(params.get("text", "")))
            if any(blocked <= combo for blocked in _BLOCKED_COMBOS):
                return Decision(Verdict.BLOCK, f"'{params.get('text')}' is never sent")
            if any(risky <= combo for risky in _CONFIRM_COMBOS):
                return Decision(Verdict.CONFIRM, f"press {params.get('text')}", grave="delete" in combo)
        if name == "type":
            text = str(params.get("text", ""))
            if len(text) > self.max_type_chars:
                return Decision(Verdict.BLOCK, f"text longer than {self.max_type_chars} characters")
            for pattern, label in _DANGEROUS_TEXT:
                if pattern.search(text):
                    return Decision(Verdict.CONFIRM, f"type text that looks like {label}", grave=True)
        return ALLOW
