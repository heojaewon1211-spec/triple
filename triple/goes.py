"""What goes with a press that cannot be taken back (2.8.1): who gets it and what it says, the sum, or what was chosen to be deleted. The card shows
it before the press and the record keeps it after (triple.deeds). Found by how windows are built (fields and their names, chosen rows, lines with
money in them), never by which program it is; what is not found is not said."""

from __future__ import annotations

import re

from .memory import looks_secret
from .reading import lines_of
from .safety import enters_a_search
from .uia import looks_like_password

_END = r"(?![가-힣A-Za-z])"
_TO = re.compile(rf"^\W*(?:받는\s?(?:사람|이|분|곳)|수신(?:인|자|처)?|보낼\s?(?:사람|곳)|to|recipients?|send\s+to)(?:들)?{_END}(?!\s?do\b)", re.I)
_COPY = re.compile(rf"^\W*(?:숨은\s?참조|참조|b?cc){_END}", re.I)
_FROM = re.compile(rf"^\W*(?:보낸\s?(?:사람|이)|보내는\s?(?:사람|이)|발신(?:인|자)?|from){_END}", re.I)
_SUBJECT = re.compile(rf"^\W*(?:메일\s?)?(?:제목|건명|subject|title){_END}", re.I)
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# "민수에게 메시지 보내기", "#일반에 메시지 보내기", "Message @minsu": a chat's field says who reads it
_TALK_WITH = re.compile(r"^[^\w#@]{0,2}(?P<ko>[^\n]{1,40}?)\s?(?:님)?(?:에게|께|한테|에)\s*(?:새\s*)?(?:메시지|메세지|답장|댓글)|^(?:send\s+a\s+)?(?:message|reply)\s+(?:to\s+)?(?P<en>[@#]?[^\n.…]{1,40})$", re.I)
# "여기에 메시지 입력", "Message Body": the field is spoken about, nobody is named
_NOBODY = re.compile(r"^(?:여기|이\s?곳|아래|위|이\s?칸|(?:이\s?)?(?:채팅|대화|글|게시물|게시글|사진|메시지|메일)(?:방|창)?|(?:새\s?)(?:메시지|메일|대화|채팅)|받는\s?(?:사람|분|이)|상대(?:방)?"
                     r"|\W*(?:your\s+)?(?:message|body|text|content|contents|subject|input|here|field|box|area|all|optional|required|below|editor|compose|composer|thread|this)\b.*)$", re.I)
_SUM = re.compile(r"(?:[₩￦$€£¥]|US\$|\b(?:KRW|USD|EUR|JPY)\b)\s?\d[\d,]*(?:\.\d+)?|\d[\d.,]*\s?(?:[€£¥₩￦₫₹]|円|元|zł\b|kr\b)|\d[\d,]*(?:\.\d+)?\s?(?:만\s?|천\s?)?(?:원|달러|유로|엔|KRW\b|USD\b|EUR\b)(?!\s?(?:이상|미만|부터|할인|쿠폰|적립))")
_TO_PAY = re.compile(r"최종|결제\s?(?:할|예정|하실)?\s?금액|(?:총|합계)\s?결제|(?:보낼|보내는|이체(?:할)?|송금(?:할)?)\s?(?:금액|돈)|amount\s+(?:due|to\s+send)|to\s+pay|due\s+today|grand\s+total|order\s+total", re.I)
# Money that is not what is paid: what is left on the account, what comes off, what may be spent
_NOT_IT = re.compile(r"잔액|잔고|남은|한도|보유|할인|적립|포인트|쿠폰|수수료|환불|balance|available|limit|\bsaved?\b|discount|cash\s?back|points|refund|\bfee\b", re.I)
_TOTAL = re.compile(r"총|합계|\btotal\b", re.I)
_N, _OF = r"(\d[\d,]{0,8})", r"(?:개|건|통|장|명|편|곡|줄|행)"
_SO_MANY = re.compile(rf"{_N}\s?(?:/|of|out\s+of)\s?\d[\d,]*\s?{_OF}?\s?(?:\w+\s+)?(?:선택|selected\b)"  # "3 of 100 selected", "3/100개 선택"
                      rf"|{_N}\s?{_OF}(?:의)?\s?(?:\S{{1,6}}\s?)?(?:을|를|이|가)?\s?선택|{_N}\s+(?:\w+\s+)?(?:are\s+)?selected\b"
                      rf"|(?:선택(?:한|된|됨|함)?\s?(?:\S{{1,6}}\s?)?|\bselected(?:\s\w+)?\s?)[:(]\s?{_N}|선택(?:한|된|됨|함)\s?(?:\S{{1,6}}\s?)?{_N}\s?{_OF}", re.I)
_A_BOX = re.compile(r"^\W*(?:(?:이\s?)?(?:항목|행|줄|메일|파일|대화|메시지)?(?:을|를)?\s?(?:선택|체크)(?:하기|함|됨|박스|\s?안\s?함)?|체크\s?박스|(?:select|check|choose)(?:ed|box)?(?:\s+(?:this|row|item|file|message|email|conversation|\d+))*)?\W*\d*$", re.I)
SENDS, PAYS, DELETES = ("보내기", "게시"), ("결제", "송금"), ("삭제",)
MOST = 60


def _plain(text: str) -> str:
    return " ".join(str(text or "").split())


def _cut(text: str, quoted: bool = False) -> str:
    text = _plain(text)
    if looks_secret(text):
        return "(가려 둔 글)"
    short = text if len(text) <= MOST else text[:MOST].rstrip() + "…"
    return (f"“{short}”" if quoted else short) + (f" ({len(text)}자)" if len(text) > MOST else "")


def _away(rect, at) -> float:
    """How far a thing is from the button."""
    if at is None:
        return -float(rect[1])  # the lowest in the window
    x, y = at
    return max(rect[0] - x, 0, x - rect[2]) + max(rect[1] - y, 0, y - rect[3])


def _names(names: list[str], most: int = 3, of: str = "개") -> str:
    names = list(dict.fromkeys(n for n in map(_plain, names) if n))
    shown = ", ".join(n if len(n) <= 40 else n[:40] + "…" for n in names[:most])
    return shown + (f" 외 {len(names) - most}{of}" if len(names) > most else "")


def _to_whom(things: list, label, at) -> str:
    """What stands in a field like 받는 사람, and the names beside it that were already taken: they belong to it down to the next named field."""
    marks = sorted((e for e in things if label.match(e.name)), key=lambda e: _away(e.rect, at))
    if not marks:
        return ""
    near = [e for e in marks if abs(e.rect[1] - marks[0].rect[1]) < 200 and abs(e.rect[0] - marks[0].rect[0]) < 700]
    top, low = min(e.rect[1] for e in near) - 12, max(e.rect[3] for e in near)
    others = [e.rect[1] for e in things if e.rect[1] >= low - 4 and any(r.match(e.name) for r in (_TO, _COPY, _FROM, _SUBJECT) if r is not label)]
    end = min([*others, low + 12 if not others else 10 ** 9])
    found = [e.state for e in near if e.kind in ("Edit", "ComboBox")]
    found += [e.name.split(":", 1)[1] for e in near if e.kind not in ("Edit", "ComboBox") and ":" in e.name]  # "받는사람: 김민수"
    for e in things:
        y = (e.rect[1] + e.rect[3]) / 2
        if e in near or not top <= y <= end or abs(e.rect[0] - near[0].rect[0]) > 900 or e.kind in ("Edit", "ComboBox", "Document"):
            continue
        mail = _MAIL.search(e.name)
        if mail or e.kind == "ListItem" and not any(r.match(e.name) for r in (_TO, _COPY, _FROM, _SUBJECT)):
            found.append(mail.group() if mail and len(e.name) > 40 else e.name)
    if not any(map(_plain, found)):  # "받는 분 | 김민수": only told, what stands to the right of it
        for mark in near:
            beside = sorted((e for e in things if e.kind == "Text" and e not in near and e.rect[0] >= mark.rect[2] - 4 and abs((e.rect[1] + e.rect[3]) - (mark.rect[1] + mark.rect[3])) < 16
                             and not any(r.match(e.name) for r in (_TO, _COPY, _FROM, _SUBJECT))), key=lambda e: e.rect[0])
            found += [e.name for e in beside[:1]]
    kept: list[str] = []
    for name in map(_plain, found):
        if name and not any(name in k or k in name for k in kept):
            kept.append(name)
    return _names(kept, of="명")


def _letter(things: list, at, title: str, says: str, read) -> list[tuple[str, str]]:
    fields = [e for e in things if e.kind == "Edit" and not looks_like_password(e) and not enters_a_search(e.name)]
    rows = [("받는 사람", _to_whom(things, _TO, at)), ("참조", _to_whom(things, _COPY, at))]
    subject = min((e for e in fields if _SUBJECT.match(e.name) and _plain(e.state)), key=lambda e: _away(e.rect, at), default=None)
    rest = sorted((e for e in fields if not any(r.match(e.name) for r in (_TO, _COPY, _FROM, _SUBJECT))), key=lambda e: _away(e.rect, at))
    full = [(e, _plain(e.state)) for e in rest if _plain(e.state)]
    a_letter = any(words for _, words in rows) or subject is not None
    if not says and not a_letter and len({e.name for e, _ in full if e.name.strip()}) >= 2:  # a form
        full.sort(key=lambda f: (f[0].rect[1], f[0].rect[0]))
        named = [(_plain(e.name)[:16], _cut(words)) for e, words in full if e.name.strip()]
        return named[:3] + ([("그 밖에", f"{len(named) - 3}칸 더")] if len(named) > 3 else [])
    body, said = (full[0][0] if full else rest[0] if rest else None), says or (full[0][1] if full else "")
    if not _plain(said) and read is not None:  # a field that does not say what it holds with the others, or a letter written as a document
        for e in [*rest[:1], *(e for e in things if e.kind == "Document")][:2]:
            said = _plain(read(e))
            if said:
                break
    if not rows[0][1]:
        with_whom = _TALK_WITH.match(_plain(body.name)) if body is not None else None
        with_whom = None if with_whom and _NOBODY.match(_plain(with_whom["ko"] or with_whom["en"])) else with_whom
        rows[0] = ("받는 곳", _plain(with_whom["ko"] or with_whom["en"])) if with_whom else ("창", _cut(title))
        picked = [e.name for e in things if e.kind in ("ListItem", "DataItem") and e.state == "chosen" and _plain(e.name)]
        if not with_whom and len(picked) == 1:  # the talk that is open, in the list beside it
            rows.append(("고른 것", _names(picked)))
    return [*rows, ("제목", _cut(subject.state) if subject is not None else ""), ("내용", _cut(said, quoted=True) if _plain(said) else "")]


def _sums(things: list, button: str) -> list[tuple[str, str]]:
    """The line on the screen that says how much, in its own words: the sum to pay, else a total, else the last one before the button."""
    if _SUM.search(button):
        return []  # it stands on the button
    lines = [line for line in lines_of([(e.name, "text", e.rect) for e in things if e.name.strip() and len(e.name) <= 200 and e.kind not in ("Document", "Window", "Pane")])
             if _SUM.search(line)]
    lines = [x for x in lines if _TO_PAY.search(x) or not _NOT_IT.search(x)]  # nothing is better than the balance
    if not lines:
        return []
    line = next((of[-1] for words in (_TO_PAY, _TOTAL) if (of := [x for x in lines if words.search(x)])), lines[-1])
    if len(line) > MOST:
        hit = list(_SUM.finditer(line))[-1]
        line = line[max(0, hit.end() - MOST):hit.end()].split(" ", 1)[-1] if hit.end() > MOST else line[:hit.end()]
    return [("화면의 금액", re.sub(r"(?<=[가-힣])(?=[₩￦$€£¥]|\d[\d,]*\s?원)", " ", line.replace(" | ", " ")))]


def _of_the_row(box, things: list) -> str:
    """What a box to tick stands for: its name, or when it is only called "선택" what stands beside it."""
    if not _A_BOX.match(box.name):
        return box.name
    y = (box.rect[1] + box.rect[3]) / 2
    beside = [e for e in things if e.kind in ("Text", "Hyperlink", "DataItem", "ListItem") and not _A_BOX.match(e.name) and e.rect[1] <= y <= e.rect[3] and e.rect[2] > box.rect[2]
              and e.rect[3] - e.rect[1] < 200]
    first = min(beside, key=lambda e: (max(e.rect[0], box.rect[2]), e.rect[2] - e.rect[0]), default=None)
    return first.name if first is not None else ""


def _chosen(things: list) -> list[tuple[str, str]]:
    rows = [e.name for e in things if e.kind in ("ListItem", "DataItem") and e.state == "chosen"]
    ticked = [] if rows else [e for e in things if e.kind == "CheckBox" and e.state == "on"]
    told = [int(next(n for n in hit.groups() if n).replace(",", "")) for e in things if len(e.name) <= 80 and e.kind != "Document" and (hit := _SO_MANY.search(e.name))]
    many = max(told, default=0)  # "3개 항목 선택함" at the foot of the window: more than the rows that can be seen
    return [("고른 것", _names(rows)), ("체크한 것", _names([_of_the_row(e, things) for e in ticked])), ("고른 수", f"{many}개" if many > max(len(set(rows)), len(ticked)) else "")]


def goes_with(what: str, things: list, rect=None, button: str = "", title: str = "", says: str = "", read=None) -> list[tuple[str, str]]:
    """[(what it is, the words)] for the card. `things`: what the window shows, with what its fields hold; `rect`: the button or the field;
    `says`: text that is about to be written and sent; `read`: gives all that a field holds."""
    things = [e for e in things if not e.hidden and not e.own]
    at = ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2) if rect else None
    rows: list[tuple[str, str]] = []
    if what in SENDS:
        rows = _letter(things, at, title, says, read)
    elif what in PAYS:
        rows = [*([("받는 사람", _to_whom(things, _TO, at))] if what == "송금" else []), *_sums(things, button)]
    elif what in DELETES:
        rows = _chosen(things)
    return [(label, words) for label, words in rows if words]


def same(before: list, now: list, page: bool = False) -> bool:
    """Is it still what was asked about? Of a line about money only the money counts, of a talk in a list only whose it is (its last words and the
    time change by themselves), and the title of a `page` not at all: it blinks when a message comes."""
    was, is_now = dict(before), dict(now)
    if {"받는 사람", "참조", "받는 곳", "고른 것", "체크한 것", "화면의 금액"} & (was.keys() - is_now.keys()):
        return False  # what the user said yes to is not there any more
    a_letter = "내용" in was or "창" in was

    def bare(label: str, words: str):
        if label == "화면의 금액":
            return _SUM.findall(words)
        if label == "고른 것" and a_letter:
            return words.split()[:1]
        return re.sub(r"[(\[]\d+\+?[)\]]\s*", "", words) if label == "창" else words

    return all(bare(k, is_now[k]) == bare(k, was[k]) for k in was if k in is_now and not (page and k == "창")) and not {"받는 사람", "참조"} & (is_now.keys() - was.keys())


_MONEY = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s?(억|천만|백만|만|천|백)?\s?(\d[\d,]*)?\s?(천|백)?\s?(?=[가-힣A-Za-z€£¥₩￦$]|$)|[₩￦$€£¥]\s?(\d[\d,]*(?:\.\d+)?)", re.I)
_TIMES = {"억": 10 ** 8, "천만": 10 ** 7, "백만": 10 ** 6, "만": 10 ** 4, "천": 1000, "백": 100, None: 1, "": 1}
_CALLED = re.compile(r"님$|씨$|선배님?$|선생님$|팀장님?$|부장님?$|과장님?$|대리님?$|사원$|교수님?$")


def _amounts(text: str) -> set[float]:
    """The sums in `text`, also as they are said: 5만원, 1만 2천원."""
    found = set()
    for n, unit, more, unit2, other in _MONEY.findall(text):
        if other:
            found.add(float(other.replace(",", "")))
        elif n:
            found.add(float(n.replace(",", "")) * _TIMES[unit or ""] + (float(more.replace(",", "")) * _TIMES[unit2 or ""] if more else 0))
    return found


def _named(name: str, said: str) -> bool:
    """Does `said` speak of it? "민수에게" does of 김민수, "report"  of report.xlsx; of an address only the address or what stands before its @."""
    name, flat = _plain(name).casefold().rstrip("…"), re.sub(r"\s+", "", said)
    mail = _MAIL.search(name)
    words = [w for w in re.split(r"[^\w.@+-]+", name.replace(mail.group(), " ") if mail else name) if w]
    keys = [mail.group(), mail.group().split("@")[0]] if mail else []
    for w in words:
        w = _CALLED.sub("", w.strip(".-+@")) or w
        keys += [w, w.rsplit(".", 1)[0]] + ([w[1:]] if re.fullmatch(r"[가-힣]{3}", w) else [])
    return any(len(k) >= 2 and (re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", said) if k.isascii() else k in flat) for k in keys) or bool(name) and len(name) == 1 and name in said


def _all_named(words: str, said: str, more: str = "") -> bool:
    """Is each of "a, b 외 3개" in it, or how many they are?"""
    beyond = re.search(r" 외 (\d+)(개|명)$", words)
    names = [n for n in (words[:beyond.start()] if beyond else words).split(", ") if n.strip()]
    many = len(names) + int(beyond.group(1)) if beyond else len(names)
    told = re.search(r"(\d+)", more)
    many = int(told.group(1)) if told else many
    if re.search(rf"(?<!\d){many}\s?(개|명|건|통|장|곳|분|files?|items?|people|mails?)", said) and (many > 1 or not beyond):
        return True
    return not beyond and not more and all(_named(n, said) for n in names)


_WHOM = re.compile(r"(?<!님)(?:에게|께|한테|앞으로|님|씨)(?![가-힣]*\s*(?:없이))|(?<!바)(?<!그대)(?<!이대)(?<!새)(?<!따)(?<!별도)(?<!그걸)(?<!이걸)(?<!이 걸)(?:으로|로)\s|@|\d\s*(?:명|분|곳|건|개|통|people|persons)|모두|전체|전원|단체|여러|"
                   r"\b(?:all|every\w*|both)\b|\bto\s+(?!(?:send|reply|post|submit|publish|share|pay|buy|order|delete|go|do|proceed|continue)\b)\w", re.I)
_ONLY_THIS = re.compile(r"(?:정말|진짜|이제|지금|그럼|바로|영구적으로|완전히|really|now|permanently|please|do you want me to|shall i|should i|ok(?:ay)? to|can i)\s*|"
                        r"(?:이|그|저|해당|선택한|선택된|선택|고른|체크한|this|these|that|the|selected|chosen)\s*|(?:것들?|거|걸|건|항목들?|파일들?|it|them|items?|files?)(?:을|를|은|는)?\s*", re.I)


_DELETING = re.compile(r"(?:삭제|지우|지울|지워|제거|없앨|버릴|버려)[가-힣]*(?:\s+(?:할까요|될까요|드릴까요|하시겠어요|하겠습니까|괜찮을까요|되나요|돼요))?|\b(?:delet|remov|eras)\w*", re.I)


def leaves_open(what: str, said: str) -> bool:
    """A question that says what is to be done and not to whom, how much or which: "메일을 보낼까요?", "결제할까요?", "이 파일을 지울까요?"."""
    said = " ".join(_plain(said).split())
    if what in DELETES:
        return not _ONLY_THIS.sub("", _DELETING.sub(" ", said)).strip(" ,.:?!\"'“”")
    return not _WHOM.search(said + " ") and not (what in PAYS and re.search(r"\d|[만천백]\s*원", said))


def covers(said: str, goes: list, button: str = "", messenger: bool = False) -> bool:
    """Does a yes to `said` hold for what goes with the press: for everybody who gets it, for the sum and for what is chosen? A yes to "민수에게 보낼까요?" is none to
    send it to somebody else, and a yes to "보낼까요?" alone is none to anybody the user was not told of."""
    said, rows = _plain(said).casefold(), dict(goes)
    for label in ("받는 사람", "참조", "받는 곳"):
        if label in rows and not _all_named(rows[label], said):
            return False
    if messenger and not {"받는 사람", "받는 곳"} & rows.keys() and (whom := rows.get("고른 것") or rows.get("창")) and not _all_named(whom.split(", ")[0], said):
        return False
    a_letter = {"내용", "창", "받는 사람", "받는 곳"} & rows.keys()
    for label in ("고른 것", "체크한 것"):
        if label in rows and not a_letter and not _all_named(rows[label], said, rows.get("고른 수", "")):
            return False
    due = [float(re.sub(r"[^\d.]", "", m).strip(".") or 0) * (10 ** 4 if "만" in m else 1000 if "천" in m else 1) for m in _SUM.findall(f"{rows.get('화면의 금액', '')} {button}")]
    return not due or bool(_amounts(said) & set(due))
