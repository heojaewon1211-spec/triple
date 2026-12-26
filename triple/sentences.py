"""Sentences of several steps that this PC understands by itself (1.6.1): "시작 누르고, 나오는 창에서 확인 눌러줘",
"이름은 김하나, 전화는 010-1234라고 적어줘", "끝까지 넘겨줘".

An answer from Claude takes one to two seconds, a press a tenth of one. As in triple.reflex the whole sentence has to be
understood: one part that is not, and all of it is Claude's.
"""

from __future__ import annotations

import re

_LEADS = re.compile(
    r"^(?:그리고\s?나서|그리고|그런\s?다음에?|그\s?다음에?(?:는|엔)?|다음으로|마지막으로|이제|먼저|우선|일단|좀|"
    r"(?:이|지금|현재)?\s?화면(?:에\s?(?:있는|보이는|나온|뜬)|에서|의)?(?:\s?목록(?:에서|의))?|목록에서|여기서|거기서|"
    r"(?:새로\s)?(?:나오는|나온|뜨는|뜬|열리는|열린)\s(?:안내\s?|확인\s?|새\s?)?(?:창|팝업|화면|페이지|메뉴)(?:에서|의)|그\s?(?:창|화면|페이지)(?:에서|의))"
    r"(?:[\s,]+)")
_BUTTON = r"\s*(?:버튼|메뉴|링크|탭|항목|아이콘)?\s*(?:을|를)?\s*(?:좀\s*)?"
_ON = r"(?:누르고(?:\s?나서|\s?나면)?|눌러서|누른\s?(?:다음에?|후에?|뒤에?)|(?:클릭|선택)\s?(?:하고(?:\s?나서|\s?나면)?|해서|한\s?(?:다음에?|후에?|뒤에?)))"
_LAST = r"(?:눌러|클릭\s?해|선택\s?해)\s?(?:줘요|줘|주세요|줄래요?|봐)?"
_NAME = r"(?P<name>[^,.!?]{1,40}?)"
_PRESS = re.compile(rf"^{_NAME}{_BUTTON}(?:{_ON}|{_LAST})(?=$|[\s,.!~])[\s,.!~]*")
_MAYBE = re.compile(r"^(?:(?:안내|확인|알림|경고|오류|광고|새|다른|작은|또|혹시|만약)\s){0,2}(?:창|팝업|메시지)(?:이|가)?\s?(?:나오면|뜨면|나타나면|있으면)\s(?P<rest>.+)$")
_OR_NOT = re.compile(r"^(?:안\s?(?:나오면|뜨면)|없으면|아니면)\s(?:그냥\s)?넘어가(?:고|서|줘|\s?주세요)?(?=$|[\s,.!~])[\s,.!~]*")
_IN_TAB = re.compile(r"^(?P<tab>[^,.!?]{1,20}?)\s?(?:탭|메뉴)에서\s(?P<name>.+)$")
_TURN = re.compile(r"^(?P<tab>[^,.!?]{1,20}?)\s?(?:탭|메뉴)(?:에서|의)\s(?P<name>[^,.!?]{1,30}?)(?:을|를)?\s?(?P<how>켜|꺼)\s?(?:줘요|줘|주세요)$")
_THROUGH = re.compile(r"^(?:(?:설치\s?|설정\s?)?(?:마법사|안내|단계)?(?:를|을)?\s?|(?:다음|계속)\s?(?:버튼)?(?:을|를|만)?\s?)"
                      r"(?:끝까지|마지막까지|끝날\s?때까지)\s(?:계속\s)?(?:넘겨|눌러|넘어가|진행\s?해)\s?(?:줘요|줘|주세요)?$")
_FIELD = r"[^\s,.!?]{1,12}(?:\s[^\s,.!?]{1,8})?"
_FILL = re.compile(rf"^(?P<field>{_FIELD}?)(?:은|는|에는|에)\s(?P<value>[^,]+?)$")
_FILL_END = re.compile(r"^(?P<all>.+?)(?P<how>(?:이라고|라고|으로|로)?)\s?(?:적어|써|입력\s?해|채워)\s?(?:줘요|줘|주세요)?[.!~ ]*$")
_NOT_SENT = re.compile(r"[.,]?\s*(?:제출|전송|저장|등록)(?:은|는)?\s?(?:하지\s?(?:마(?:세요)?|말고)|말고)[.!~ ]*$")
_VAGUE = re.compile(r"그거|이거|저거|그걸|이걸|저걸|여기|저기|거기|번째|아까|방금|뭐|무엇|아무|전부|모두|(?:^|\s)다(?:\s|$)|(?:^|\s)둘")
# What to write there has to be worked out first ("날짜는 오늘"), or the word carries more than itself ("회의를", "회의 좀").
_TO_WORK_OUT = re.compile(r"오늘|내일|모레|어제|지금|현재|날짜|알아서|적당|(?:^|\s)(?:내|제|우리|아무)\s|(?:을|를|좀)$")
_MORE_IN_IT = re.compile(r"\S(?:고|면|서|까지|지|거나|든지|는데|니까)\s|말고|아니라|아닌\s|대신|처럼|같은|제일|가장|맨\s")


# "이름은 영어로": in what way, not what. "있는 걸로": which one is not said.
_MANNER = re.compile(r"^(?:한글|영어|영문|한국어|일본어|중국어|한자|숫자|대문자|소문자|존댓말|반말|이모지|실명|본명|가명|별명|비공개|익명|랜덤|무작위|새|다른|같은|똑같|기본|원래|간단하?게?|짧게|길게)$|(?:걸|것|거|대로)$")
# How or where to write, or what kind of thing: "제목 다시 써줘", "제목 앞에 [공지] 넣어줘", "설명에 링크 넣어줘", "글꼴 굵게 바꿔줘".
_NOT_WHAT = re.compile(
    r"^(?:(?:앞|뒤|옆|끝|위|아래|밑|안|중간|가운데|사이|처음|마지막|맨\s?\S+)(?:에다가?|에|쪽\S*))(?:\s|$)"
    r"|^(?:링크|주소|사진|이미지|그림|표|글꼴|폰트|서체|색|색상|색깔|배경|크기|사이즈|테두리|그림자|느낌표|물음표|마침표|쉼표|이모지|이모티콘|서명|파일|첨부\S*|번호|목록|제목|내용|본문|글|글자|문구|문장|설명|맞춤법|오타|띄어쓰기|줄바꿈|줄|칸)$"
    r"|(?:^|\s)(?:\S+\s?배|절반|반)$|\s(?:계열|종류|스타일|느낌|정도|쪽|순서?|식)$|\S쯤$")
_HOW_TO = re.compile(r"^(?:좀|더|덜|다시|새로|또|나중에|이따가?|먼저|직접|잘|대충|자세히|조금|그대로|그냥|계속|자동으로|빨리|천천히|하나|여러)(?:\s|$)")
_LATER = re.compile(r"\d\s*(?:초|분|시간|일|주|달|개월|년)\s*(?:뒤|후|전|앞|더|일찍|늦게)$")  # "30분 뒤" is counted from something


def _manner(word: str) -> bool:
    """멋있게, 길게; not 갈게, which is said to somebody."""
    return len(word) > 1 and word.endswith("게") and (not _ends_in_l(word[-2]) or word.endswith(("길게", "늘게", "들게", "글게")))


def _ends_in_l(letter: str) -> bool:
    return "가" <= letter <= "힣" and (ord(letter) - ord("가")) % 28 == 8


def not_what(words: str, how: str | None, letter: bool = False) -> bool:
    """Do these words say how, where or what sort, not what to write? In quotes or with 라고 they are meant as they are.
    `letter`: the text of a mail or a note, which may well begin with "잘 지내시죠"."""
    if how in ("이라고", "라고") or not words:
        return False
    manner = _manner(words.split()[-1])
    return bool(manner or _NOT_WHAT.search(words) or _LATER.search(words) and not letter or _HOW_TO.search(words) and not (letter and " " in words))


# What a field of this kind can hold at all: "이메일은 회사 메일로" is to be looked up first.
_HOLDS = [(re.compile(r"이메일|메일주소|email|e-mail"), re.compile(r"\S@\S")), (re.compile(r"전화|휴대폰|핸드폰|phone|mobile|계좌|카드번호|우편번호|zip|postalcode"), re.compile(r"(?:\d[\s\-+().]*){4,}")),
          (re.compile(r"생년월일|생일|날짜|일자|birth|^date|수량|개수|갯수|인원|나이|연령|금액|가격|quantity|^qty|^age$|amount|price"), re.compile(r"\d"))]


def can_hold(field: str, value: str) -> bool:
    """May this be what the field of that name is for?"""
    field = re.sub(r"\s+", "", field.casefold())
    return all(what.search(value) for kind, what in _HOLDS if kind.search(field))


def button_name(said: str) -> str | None:
    """맞춤법 in "화면에서 맞춤법"; None when the words are more than a name, or a tab stands before it."""
    said = _strip(said)
    return None if _IN_TAB.match(said) else _clean(said)


def _strip(words: str) -> str:
    while (m := _LEADS.match(words)):
        words = words[m.end():]
    return words.strip(" ,")


def _clean(name: str) -> str | None:
    name = _strip(name).strip(" \"'“”‘’")
    return None if not name or _VAGUE.search(name) or _MORE_IN_IT.search(name + " ") else name


def _batchim(word: str) -> bool | None:
    last = word[-1]
    return (ord(last) - ord("가")) % 28 != 0 if "가" <= last <= "힣" else None


# Words that end in 이 themselves (고양이, 목걸이, 쌍둥이, 떡볶이, 철수의 동생 영숙이): "고양이라고" may be 고양 or 고양이.
_OWN_I = re.compile(r"(고양|호랑|가랑|원숭|부엉|거북|[렁팽챙벵둥쟁망팡덩퉁송종걸놀높길넓깊먹린은긴쓴잡떨볶말닫걷돋받맞꽂벌살들앗듬발뚝룩냉괭돌순석철숙])$")


def before_said(text: str) -> str | None:
    """What is said in "우유 사기라고", "노트북이라고": `text` is all before 라고. None when that is not certain."""
    text = text.strip()
    if not text.endswith("이") or len(text) < 2:
        return None if text in ("", "이") or _batchim(text) else text  # 받침 + 라고 is not how it is said: misheard
    word = text[:-1]
    return text if _batchim(word) is False else None if _OWN_I.search(word) else word


def _another_field(value: str) -> bool:
    """"안녕하세요 내용은 잘 지내시죠" after 제목: two fields in one."""
    from .onpage import is_a_field

    return any(is_a_field(m[1]) for m in re.finditer(r"(?:^|\s)(\S+?)(?:은|는|:)\s", value))


def _fields(sentence: str) -> list[tuple] | None:
    """"이름은 김하나, 전화는 010이라고 적어줘": each field with what goes in. What is not certain is not here."""
    body = _NOT_SENT.sub("", sentence).strip()
    m = _FILL_END.match(_strip(body))
    if m is None:
        return None
    parts, how = re.split(r",\s+", m["all"]), m["how"]
    out = []
    for i, part in enumerate(parts):
        hit = _FILL.match(_strip(part))
        if hit is None:
            return None
        field, value = hit["field"].strip(), hit["value"].strip()
        field = re.sub(r"\s?(?:칸|란|항목)$", "", field)
        last = i == len(parts) - 1
        quoted = re.fullmatch(r"[\"'“‘](.+)[\"'”’]", value)
        if quoted:
            value = quoted[1]
        elif last and how:
            sound = _batchim(value)
            if how in ("이라고", "라고"):
                value = before_said(value + how[:-2])
            elif how == "으로" and sound is not True:
                value = None
            if value is None:
                return None
        elif last and len(parts) == 1:
            return None  # "메모장에 우유 적어줘": a program, not a field
        if not field or not value or _VAGUE.search(field) or _MORE_IN_IT.search(value + " ") or _VAGUE.search(value) \
                or not quoted and (not_what(value, how if last else None) or _another_field(value) or _TO_WORK_OUT.search(value) or how in ("로", "으로") and _MANNER.search(value)) or not can_hold(field, value):
            return None
        out.append(("fill", field, value))
    return out if len({f for _, f, _ in out}) == len(out) else None


def understand(sentence: str) -> list[tuple] | None:
    """[("press", name) | ("maybe", name, the next one's name) | ("tab", name) | ("fill", field, value) | ("through",)],
    or None when a part of the sentence is not certain."""
    from .instant import forbids

    text = " ".join(sentence.split()).strip(" .!?~")
    if not text or len(text) > 200 or "?" in sentence:
        return None
    if _THROUGH.match(_strip(text)):
        return [("through",)]
    filled = _fields(text)
    if filled is not None:
        return filled
    if forbids(text):
        return None
    turn = _TURN.match(_strip(text))
    if turn:
        tab, name = _clean(turn["tab"]), _clean(turn["name"])
        return [("tab", tab), ("press", f"{name} {'켜기' if turn['how'] == '켜' else '끄기'}")] if tab and name else None
    steps: list[tuple] = []
    rest = text
    while (rest := _strip(rest)):
        gate = _MAYBE.match(rest)
        if gate:
            rest = _strip(gate["rest"])
        m = _PRESS.match(rest)
        if m is None or len(steps) >= 8:
            return None
        said, rest = m["name"], rest[m.end():]
        if gate:
            rest = _strip(rest)
            other = _OR_NOT.match(rest)
            rest = rest[other.end():] if other else rest
        inside = _IN_TAB.match(_strip(said))
        if inside and not gate:
            tab, said = _clean(inside["tab"]), inside["name"]
            if tab is None:
                return None
            steps.append(("tab", tab))
        name = _clean(said)
        if name is None:
            return None
        steps.append(("maybe" if gate else "press", name))
    for i, s in enumerate(steps):
        if s[0] == "maybe":
            if i + 1 == len(steps):
                return None  # whether it came or not: Claude looks
            steps[i] = (*s, steps[i + 1][1])
    return steps or None
