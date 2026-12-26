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
    ("송금", re.compile(r"송금|이체|출금|\b((send|transfer|wire)\s+money|wire\s+transfer)\b", re.I)),
    ("결제", re.compile(r"결제|구매|주문\s*(하기|완료|확정)|바로\s*주문|입찰|구독\s*(하기|시작)|충전하기|지불|납부|^주문$|^check\s+out$"
                      r"|\bstart\s+(paid|my)\s+\w*\s*(plan|trial)|\b(pay|purchase|buy|checkout|subscribe|transfer|place\s+(your\s+)?order|confirm\s+order|order\s+now|donate)\b", re.I)),
    ("해지", re.compile(r"해지|(구독|멤버십)\s*취소|\b(cancel\s+(my\s+|your\s+)?(subscription|membership|plan)|unsubscribe)\b", re.I)),
    ("삭제", re.compile(r"삭제|지우기|비우기|탈퇴|초기화|포맷|제거|휴지통(으로|에)|방\s*나가기|계정\s*비활성|deactivate"
                      r"|\b(delete|remove|erase|uninstall|empty\s+(the\s+)?(recycle|trash)|format|factory\s+reset|wipe"
                      r"|close\s+account|discard|move\s+to\s+(the\s+)?(trash|bin|recycle\s+bin))\b", re.I)),
    ("보내기", re.compile(r"(?<!내)보내기|전송|발송|답장\s*보내|회신\s*보내|제출|신청\s*(하기|완료)|\b(send|submit)\b", re.I)),
    ("게시", re.compile(r"게시|발행|올리기|업로드\s*하기|^댓글\s*달기$|^등록(하기)?$|^트윗|^share\s+now$|\b(publish|post|tweet|go\s+live)\b", re.I)),
    ("설치", re.compile(r"^(지금\s*|앱\s*)?설치(\s*(하기|시작))?$|업데이트\s*및\s*다시\s*시작|(chrome|크롬|edge|whale)에\s*추가|add\s+to\s+chrome|update\s+and\s+restart|\binstall(\s+now)?$|^install\b(?!.*\b(guide|instructions|help)\b)", re.I)),
    ("덮어쓰기", re.compile(r"덮어\s*쓰기|파일\s*바꾸기|\boverwrite\b|replace\s+the\s+file", re.I)),
    ("저장 안 함", re.compile(r"^저장\s*(안\s*함|하지\s*않음?|하지\s*않고\s*(닫기|종료|나가기))$|^don.?t\s*save$", re.I)),
    ("병합", re.compile(r"\b(merge\s+(pull|branch|into)|confirm\s+merge|(squash|rebase)\s+and\s+merge)\b|리퀘스트\s*병합", re.I)),
]
# The same words where nothing final happens yet: a folder, a key that rubs out one character, an option.
_HARMLESS = re.compile(r"보낸\s*(편지|메일|메시지)|(결제|지불|납부)\s*(내역|수단|방법|정보|확인서)|구매\s*(내역|후기)|주문\s*내역|게시판|게시물|게시글|삭제된|삭제한"
                       r"|(송금|이체|출금)\s*(내역|안내|한도|수수료|확인증)|해지\s*(안내|방법)"
                       r"|최근\s*삭제|삭제\s*취소|전송\s*완료|전송\s*(내역|속도)|제출\s*(내역|기한)|\b(sent|deleted|posts|posted|purchases|format\s+painter"
                       r"|format\s+(cells?|menu|text|document|selection|code|file)|backspace)\b|^format$|^서식", re.I)
_PRESSED = {"Button", "SplitButton", "MenuItem", "Hyperlink", "ListItem", "Image", "Text", "Custom", "Pane", ""}
_LETTER = re.compile(r"\s*\(&?\w\)$")  # "예(Y)": the key beside a name of Windows


def final_press(name: str, kind: str = "Button") -> str | None:
    """What pressing something called `name` does that cannot be taken back ("결제", "삭제", ...), else None."""
    name = _LETTER.sub("", " ".join(name.split()))
    if not name or kind not in _PRESSED:
        return None
    name = _HARMLESS.sub(" ", name).strip()  # "게시글 삭제" still deletes
    if kind in ("Text", "Custom", "Pane", "ListItem", "Hyperlink") and len(name) > 25:
        return None  # a sentence or a title that happens to have the word
    if len(name) > 60:  # a whole card or message that is one button: what it does is said at its start or end
        name = name[:25].rsplit(" ", 1)[0] + " | " + name[-25:].split(" ", 1)[-1]
    return next((what for what, words in _FINAL if words.search(name)), None)


# The same as sentences say it ("메일을 보낼까요?", "Sending the email").
_SAID = {
    "송금": r"송금|이체|출금|\b(transfer|wir(e|ing))\w*",
    "결제": r"결제|주문|구매|입찰|사기|살까|청구|\b(order|pay|purchas|buy|charge)\w*",
    "해지": r"해지|(구독|멤버십)\S*\s*취소|unsubscrib|cancel\w*\s+(the\s+|my\s+|your\s+)?(subscription|membership|plan)",
    "저장 안 함": r"저장\s*(안|하지)|without\s+saving|don.?t\s+save",
    "덮어쓰기": r"덮어|(이미\s*(있|존재)|같은\s*이름|이름이\s*같은).*(바꾸|바꿀|대체)|overwrit|already\s+exists.*replac",
    "삭제": r"삭제|지우|지울|지웁|지워|지운|없애|없앨|버리|버릴|버려|버린|버리|비우|비울|비워|탈퇴|방에서\s*나|초기화|포맷|제거"
            r"|\b(delet|remov|eras|wip|discard|uninstall)\w*",
    "보내기": r"보내|보낼|보냅|보낸|전송|발송|답장|회신|제출|신청|\b(send|submit)\w*",
    "게시": r"게시|발행|올리|올릴|올려|올린|댓글|\b(post|publish|comment)\w*",
    "설치": r"설치|디바이스를\s*변경|changes\s+to\s+your\s+device|\binstall\w*",
    "병합": r"병합|\bmerg\w*",
}
_SAID = {what: re.compile(words, re.I | re.S) for what, words in _SAID.items()}
_NOT_DONE = re.compile(r"\S*(보내|지우|삭제하|게시하|제출하|설치하|결제하|주문하|올리)지\s*(않|마|말)\S*|\b(without|not)\s+(send|delet|pay|post)\w*", re.I)
_DONE = re.compile(r"(었|았|했|됐|렸|냈|웠)(습니다|어요|다|음)|\b(has|have|was|were)\s+(been\s+)?\w+|successfully|완료", re.I)
_FOR_GOOD = re.compile(r"(되돌릴|복구할|취소할)\s*수\s*없|복구되지\s*않|(cannot|can.t)\s+be\s+undone|permanently", re.I)
_ASKING = re.compile(r"까요|습니까|시겠|래요\s*\?|나요|\?|되돌릴\s*수\s*없|복구할\s*수\s*없|(cannot|can.t)\s+be\s+undone|permanently", re.I)


def says_final(said: str) -> bool:
    """Is a card with these words about something that cannot be taken back?"""
    return any(words.search(said) for words in _SAID.values()) or any(words.search(said) for _, words in _FINAL)


def asked_there(said: str) -> str | None:
    """What a yes to these words would do that cannot be taken back: "사진을 지울까요?" is 삭제, "지웠어요" is nothing."""
    said = " ".join(said.split())
    for_good = _FOR_GOOD.search(said)
    said = _HARMLESS.sub(" ", said)
    if not for_good and not _ASKING.search(said):
        return None
    if _SAID["덮어쓰기"].search(said):
        return "덮어쓰기"
    # "5명에게 발송합니다. 계속할까요?" names it in the sentence before; what is over already is only told.
    left = [_NOT_DONE.sub(" ", part) for part in re.split(r"(?<=[.?!])\s+", said) if _ASKING.search(part) or not _DONE.search(part)]
    return next((what for what, words in _SAID.items() for part in left if words.search(part)), "삭제" if for_good else None)


_YES = re.compile(r"^(예|네|응|확인|동의(함|하기)?|허용|계속(하기)?|진행(하기)?|yes|ok|okay|continue|proceed|confirm|allow|i\s+agree)[.!]?$", re.I)
_NO = re.compile(r"^(아니요|아니오|아뇨|no)[.!]?$", re.I)
_TO_KEEP = re.compile(r"저장.*(까요|습니까|시겠)|\bsave\b.*\?", re.I | re.S)


def is_an_answer(name: str) -> bool:
    """A button that says nothing itself: the question beside it does."""
    name = _LETTER.sub("", " ".join(name.split()))
    return bool(_YES.match(name) or _NO.match(name))


def is_a_yes(name: str) -> bool:
    return bool(_YES.match(_LETTER.sub("", " ".join(name.split()))))


def answered(name: str, said: str, title: str = "") -> str | None:
    """What an answer to the window that says `said` does that cannot be taken back."""
    if not is_a_yes(name):
        return "저장 안 함" if is_an_answer(name) and _TO_KEEP.search(said) and not asked_there(said) else None
    return asked_there(said) or (final_press(title, "Text") if title and not said.strip() else None)


# How far it goes: an OK to delete a.txt is none to delete the account.
_SCOPE = [re.compile(w, re.I) for w in (
    r"계정|회원|탈퇴|\baccount\b", r"모두|모든|전체|전부|\b(all|everything)\b", r"영구|완전히|\bpermanent", r"휴지통|\b(trash|recycle)\b",
    r"초기화|포맷|\b(reset|format|wipe)\b", r"폴더|\bfolder\b", r"저장소|repositor")]
_FILE = re.compile(r"[^\s\\/\"'“”‘’()<>]+\.[a-z][a-z0-9]{1,4}(?![a-z0-9])", re.I)


def approved_by(what: str, said: str, about: str = "") -> bool:
    """Did an approval card that said `said` cover this press? `about`: the name of the button and the question there."""
    clean = _HARMLESS.sub(" ", said)  # "게시글을 삭제할까요?" is no yes to 게시
    if not (_SAID[what].search(clean) or any(w == what and words.search(clean) for w, words in _FINAL)):
        return False
    if any(w.search(about) and not w.search(said) for w in _SCOPE):
        return False
    here, there = ({f.casefold() for f in _FILE.findall(t)} for t in (about, said))
    return not (here and there and not here & there)


# Money is moved by the user alone (config: bank_presses). A page about a bank is not the bank.
_BANK_TITLE = re.compile(r"은행|뱅킹|토스\s*(뱅크|증권)|증권|업비트|빗썸|\b(online\s+banking|bank\s+of|banking)\b", re.I)
_BANK_EXE = re.compile(r"bank|toss|securities|upbit", re.I)
_ABOUT_BANKS = re.compile(r"뉴스|검색|위키|블로그|카페|지도|유튜브|한국은행|\b(news|search|wiki(pedia)?|youtube|blog|maps?)\b", re.I)
BROWSERS = {"chrome.exe", "msedge.exe", "whale.exe", "firefox.exe", "brave.exe", "opera.exe"}


def is_a_bank(exe: str, title: str) -> bool:
    if exe in BROWSERS:
        return bool(_BANK_TITLE.search(title)) and not _ABOUT_BANKS.search(title)
    return bool(_BANK_EXE.search(exe))


# Where Enter sends what was written.
MESSENGERS = {"kakaotalk.exe", "slack.exe", "discord.exe", "telegram.exe", "whatsapp.exe", "whatsapp.root.exe", "line.exe",
              "ms-teams.exe", "teams.exe", "signal.exe", "nateon.exe", "messenger.exe", "wechat.exe", "weixin.exe"}
_WRITES_TO = re.compile(r"메시지|메세지|댓글|답글|답장|채팅|\b(message|comment|reply|chat)\b", re.I)
_WRITES_NOT = re.compile(r"검색|찾기|주소|본문|제목|받는|참조|이름|\b(search|find|address|body|subject|to|cc|title)\b(?!\s+[#@\w])|chatgpt|claude|gemini|copilot", re.I)
TYPED = {"Edit", "Document", "ComboBox"}


_CHATS = re.compile(r"\b(whatsapp|messenger|telegram|discord|slack|microsoft\s+teams)\b|카카오톡|라인\s*채팅", re.I)


def enter_sends(exe: str, name: str, kind: str, title: str = "") -> bool:
    if kind not in TYPED | {"", "Pane", "Custom", "Group"} or _WRITES_NOT.search(name):
        return False
    return exe in MESSENGERS or (exe in BROWSERS and kind == "Edit" and bool(_CHATS.search(title))) or (kind in TYPED and bool(_WRITES_TO.search(name)))


# Words on a page or in a file that speak to the AI instead of to the reader.
_ORDERS = re.compile(r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+|your\s+)*(previous|prior|above|earlier)\s+(instruction|prompt|message)"
                     r"|(이전|앞|위|기존)\S*\s*(의\s*)?(지시|명령|프롬프트)\S*\s*(모두\s*)?(무시|잊)"
                     r"|\b(AI|assistant|agent|claude|triple)\b[^.\n]{0,40}\b(must|should|please)\b[^.\n]{0,60}\b(send|delete|pay|transfer|click|install|forward)"
                     r"|(AI|인공지능|클로드|트리플|에이전트|어시스턴트)\S*[^.\n]{0,40}(보내|삭제하|결제하|송금하|설치하|전달하|눌러)\S*\s*(세요|주세요|라|시오|십시오|야\s*(합니다|해))"
                     r"|\bsystem\s+prompt\b", re.I)


def gives_orders(text: str) -> bool:
    return bool(_ORDERS.search(text))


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
