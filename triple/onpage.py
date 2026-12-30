"""A sentence and the window it is about: "이름 김민수, 전화번호 010-1234-5678, 남자, 약관 동의로 채우고 저장해줘" (2.7.2).

What is in front tells which words are the names of fields, of choices and of buttons, on any site and in any program:
nothing here knows one by name. As in triple.sentences all of it has to fit, or it is Claude's; only what comes after
the last thing that fits ("... 검색해서 제일 싼 걸 담아줘") is handed on, with the first part done.
"""

from __future__ import annotations

import re

from .sentences import _LEADS, _MANNER, _MORE_IN_IT, _TO_WORK_OUT, _VAGUE, _batchim, before_said, can_hold, not_what

FIELDS, TICKS, BUTTONS = {"Edit", "ComboBox"}, {"CheckBox", "RadioButton"}, {"Button", "SplitButton", "Hyperlink"}
# Different words for the same field or choice, as people say them and as pages write them.
_SAME = [set(words.split()) for words in (
    "이름 성명 성함 name fullname yourname", "전화 전화번호 휴대폰 휴대폰번호 휴대전화 휴대전화번호 핸드폰 핸드폰번호 연락처 폰번호 phone phonenumber mobile tel telephone",
    "이메일 메일 메일주소 이메일주소 email emailaddress e-mail", "생일 생년월일 birthday birthdate dateofbirth", "주소 배송지 address streetaddress",
    "받는사람 받는이 받는분 수신 수신인 수신자 to recipient recipients", "제목 subject title", "내용 본문 메시지 메세지 편지본문 메일본문 body message messagebody content",
    "직업 occupation job", "나이 연령 age", "회사 회사명 직장 company organization", "수량 개수 갯수 quantity qty", "색상 색 색깔 컬러 color colour", "크기 사이즈 size",
    "아이디 id userid username 사용자이름", "날짜 일자 date", "시간 시각 time", "인원 인원수 명수 guests people", "우편번호 zip zipcode postalcode", "도시 city", "나라 국가 country",
    "검색 검색창 검색어 검색칸 search", "비고 메모 note notes memo", "남 남자 남성 male man m", "여 여자 여성 female woman f", "예 네 yes y", "아니요 아니오 아뇨 no n")]
_AROUND = re.compile(r"[(\[（]\s*(필수|선택|required|optional)[^)\]）]*[)\]）]|\b(필수|required|optional)\b|[*:：•·\"“”'‘’]", re.I)
_ASKED = re.compile(r"\s*(을|를)?\s*(입력|선택|적어|작성)\s*(란|칸|하세요|해\s?주세요|하십시오)?\s*$|^(enter|type|select|choose)\s+(your\s+|a\s+|the\s+)?", re.I)
_JOSA = r"(?:은|는|이|가|을|를|에는|엔|에|란에|칸에|칸은|란은|:)"
_ON_WORDS = (r"(?:채우|적|쓰|써넣|입력\s?하|넣|고르|선택\s?하|체크\s?하|바꾸|설정\s?하|맞추)고(?:\s?나서)?"
             r"|(?:채워|적어|써|입력\s?해|넣어|골라|선택\s?해|체크\s?해|바꿔)서")
_LAST_WORDS = r"(?:(?:채워|적어|써|입력\s?해|넣어|골라|선택\s?해|체크\s?해|바꿔|설정\s?해|맞춰)(?:\s?(?:넣어|둬|놔))?\s?(?:줘요|줘|주세요|줄래)?)"
_HOW = r"(?P<how{0}>이라고|라고|으로|로)?\s*"
_BETWEEN = re.compile(rf"{_HOW.format('')}(?:{_ON_WORDS})[,\s]+|\s*,\s+(?:그리고\s+)?|\s+그리고\s+|\s*\n\s*")
_END = re.compile(rf"^(?P<body>.+?){_HOW.format('')}\s*{_LAST_WORDS}$", re.S)
_THEN = re.compile(rf"^(?P<body>.+?{_HOW.format('')}(?:{_ON_WORDS}))[,\s]+(?P<rest>(?:(?!{_ON_WORDS})[^,])+)$", re.S)
_PRESS = re.compile(r"^(?P<name>[^,.]{1,20}?)\s*(?:버튼)?\s*(?:을|를|좀)?\s*(?:눌러|클릭\s?해|해)\s?(?:줘요|줘|주세요)$")
_SET_TO = re.compile(r"^(?P<body>.+?)(?P<how>으로|로)\s*(?:해|부탁해)\s?(?:줘요|줘|주세요)$", re.S)
_BY_NAME = {"담아": "담기", "열어": "열기", "닫아": "닫기", "넣어": "넣기", "내려받아": "내려받기", "지워": "지우기", "해": ""}
_DOES = re.compile(rf"^(?P<what>[^,.\"']{{2,20}}?)\s*(?P<verb>{'|'.join(_BY_NAME)})\s?(?:줘요|줘|주세요)$")
# Done with one press; "번역해줘", "확인해줘", "예약해줘" may be more than the button of that name.
_ONE_PRESS = re.compile(r"(?:저장|삭제|취소|적용|새로고침|다운로드|좋아요|구독|팔로우|재생|정지|초기화|인쇄|시작|종료|계속|동의|거절|거부|수락|승인|차단|숨기기|고정|북마크|즐겨찾기|스크랩|찜)$")
_NOT_SENT = re.compile(r"[.,!]?\s*(?:아직\s?)?(?:제출|전송|저장|등록|보내|발송|누르)\S*(?:은|는)?\s?(?:하지\s?)?(?:마(?:세요)?|말고|말아\s?(?:줘|주세요))[.!~ ]*$")
_HERE = re.compile(r"^(?:여기(?:에서|서|에다가|에다|에)?|이\s?(?:사이트|페이지|화면|창|앱|양식|폼|표|칸)(?:에서|에|를|을)?|지금\s?(?:화면|페이지|창)(?:에서|에)|(?:양식|폼|빈칸)(?:에|을|를)?)\s+")
_SEARCH = re.compile(r"^(?P<words>.+?)(?:을|를)?\s*검색\s*(?:해\s?(?:줘요|줘|주세요|봐)$|(?:해서|하고(?:\s?나서)?|한\s?(?:다음|뒤|후)에?)[,\s]+(?P<rest>.+)$)", re.S)
_TICKED = re.compile(r"\s*(?:에|을|를|은|는|만|도)?\s*(?:체크|선택|클릭)?\s*$")
_OFF = re.compile(r"\s*(?:은|는|을|를)?\s*(?:체크\s*)?(?:해제|빼|끄|꺼)$")
_MAY_FIT = re.compile(rf"{_LAST_WORDS}[.!~ ]*$|(?:{_ON_WORDS})[,\s]|검색\s*(?:해|하고|한)")


# "kim@example.com한테 제목 회의, 내용 내일 봐요로 메일 보내줘": the same as "받는 사람 ..., 제목 ..., 내용 ...로 적어줘", and 보내기 after it.
_LETTER = re.compile(r"^(?P<body>.+?)(?:\s+|(?<=[\"'”’]))(?:새\s*)?(?:편지|이메일|메일|e-?mail|쪽지|메시지|메세지|답장)(?:을|를|도)?\s*(?:하나\s*)?(?P<do>써|적어|작성\s?해|보내)\s?(?:줘요|줘|주세요)$", re.I | re.S)
_TO = re.compile(r"^(?P<who>[\w.+-]+@[\w-]+(?:\.[\w-]+)+?)\s*(?:에게|한테|께|앞으로|으로|로)\s*,?\s+(?=\S)")
_NOUNS = [set(words.split()) for words in (
    "편지 메일 이메일 메시지 메세지 쪽지 답장 mail email message letter", "글 게시글 게시물 포스트 post", "일정 약속 이벤트 event appointment", "연락처 contact", "할일 작업 task todo",
    "메모 노트 note", "문의 문의글 ticket", "후기 리뷰 review", "댓글 comment")]


def _as_letter(text: str) -> tuple[str, bool]:
    """(the sentence as fields to fill, is it to be sent)."""
    letter, to = _LETTER.match(text), _TO.match(text)
    if letter is None:
        return text, False
    body = letter["body"]
    if to:
        rest = body[to.end():]
        body = f"받는 사람 {to['who']}, " + ("내용 " if rest[:1] in "\"'“‘" else "") + rest
    return body + " 적어줘", letter["do"] == "보내"


def opener(sentence: str, things: list):
    """The one button that opens what the sentence fills in ("편지쓰기", "새 일정", "Compose"), when no such fields are there yet."""
    from .uia import Element

    text = _NOT_SENT.sub("", sentence.strip()).strip(" .!~")
    nouns = next((g for g in _NOUNS if any(re.search(rf"(?:^|\s|[\"'”’]){n}(?:을|를|도|에|\s|$)", text, re.I) for n in g)), None)
    if nouns is None or "?" in sentence:
        return None
    known = [Element(sorted(g, key=len)[-1], "Edit", (0, i, 1, i + 1)) for i, g in enumerate(_SAME)]
    body = _as_letter(text)[0]
    end = _END.match(body) or _THEN.match(body)
    asked = end and _parts(end["body"], "", known, [], known)
    if not asked or len(asked) < 2:
        return None
    noun = "|".join(sorted(nouns, key=len, reverse=True))
    new = re.compile(rf"(?:새|새로운|new|create|add|write)({noun})|({noun})(?:쓰기|작성|작성하기|추가|추가하기|등록|등록하기|만들기)|compose|작성|작성하기|쓰기|새로만들기|만들기", re.I)
    hits = [t for t in things if t.kind in BUTTONS and not t.hidden and t.enabled and new.fullmatch(re.sub(r"[\s+]+", "", t.name))]
    named = [t for t in hits if any(n in t.name.casefold() for n in nouns)] or hits
    return named[0] if len(named) == 1 else None


def may_fit(sentence: str) -> bool:
    """Is it worth a look at the window? A tenth of a second, for every sentence that fills in, chooses or searches."""
    text = _NOT_SENT.sub("", sentence.strip()).strip(" .!~")
    does = _DOES.match(text)
    return bool(_MAY_FIT.search(text) or _LETTER.match(text) or _SET_TO.match(text) or does and (does["verb"] != "해" or _ONE_PRESS.search(does["what"])))


def _key(name: str) -> str:
    name = _AROUND.sub(" ", name.casefold())
    return re.sub(r"\s+", "", _ASKED.sub("", name.strip()) or name)


def _group(key: str) -> set[str]:
    return next((g for g in _SAME if key in g), {key})


def is_a_field(word: str) -> bool:
    """Do people call a field by this word?"""
    return len(_group(_key(word))) > 1


def _the_one(said: str, things: list):
    """The thing that is called this, by the surest way that finds any; None when there is none, or several."""
    want = _key(said)
    if not want:
        return None
    names, same = [(t, _key(t.name)) for t in things], _group(want)
    for fits in (lambda k: k == want, lambda k: k in same,
                 lambda k: len(want) > 1 and (k.startswith(want) or k.endswith(want)),
                 lambda k: any(len(w) > 1 and (k.startswith(w) or k.endswith(w)) for w in same)):
        hits = [t for t, k in names if fits(k)]
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None


_SEX = ({"남", "남자", "남성", "male", "man", "m"}, {"여", "여자", "여성", "female", "woman", "f"})


def _choice(said: str, ticks: list):
    """A box or a round button by what is said of it: "약관 동의" is "[필수] 이용약관에 동의합니다"."""
    said = _TICKED.sub("", said)
    hit = _the_one(said, ticks)
    if hit is not None:
        return hit
    sex = next((s for s in _SEX if _key(said) in s), None)  # "여자" is the box "여"
    if sex:
        hits = [t for t in ticks if _key(t.name) in sex]
        return hits[0] if len(hits) == 1 else None
    parts = [re.sub(rf"{_JOSA}$", "", w) or w for w in said.split()]
    hits = [t for t in ticks if parts and all(len(p) > 1 and p.casefold() in _key(t.name) for p in parts)]
    return hits[0] if len(hits) == 1 else None


_NOT_WORDING = re.compile(r"알아서|적당|(?:을|를|좀)$")  # "내일 봐요" in a mail is what it says; "사과의 말을" is still to be written


def _value(words: str, how: str, wording: bool = False, in_a_list: bool = False) -> str | None:
    """What goes in, without the ending that belongs to the sentence; None when that cannot be told apart."""
    words = words.strip()
    quoted = re.fullmatch(r"[\"'“‘](.+)[\"'”’]", words, re.S)
    if quoted:
        return quoted[1]
    if how:
        sound = _batchim(words)
        if how == "로" and sound and (ord(words[-1]) - ord("가")) % 28 != 8 or how == "으로" and sound is False:
            words += how  # "종로": no ending after ㅇ
        elif how in ("이라고", "라고"):
            words = before_said(words + how[:-2]) or ""  # 고양이라고: 고양이, or 고양?
    if not words or not_what(words, how, wording) and not in_a_list or how in ("로", "으로") and _MANNER.search(words) or _VAGUE.search(words) or _MORE_IN_IT.search(words + " ") or (_NOT_WORDING if wording and " " in words else _TO_WORK_OUT).search(words):
        return None
    return words


_MARKED = re.compile(r"(?:은|는|이|가|에는|에|엔|칸에|란에|칸은|란은|:)$")
_OF_ITS_KIND = re.compile(r"[\d+(][\d\s().+\-/:년월일]*|\S+@\S+")
_ENDS_OPEN = re.compile(r"(?:로|고|며|랑|라고|하고)$")


def _apart(chunk: str, fields: list, ticks: list, things: list) -> list[str] | None:
    """"제목은 인사 내용은 잘 지내시죠" names two fields without a comma: [each]. None when it may be one or two ("제목 회의 내용 정리")."""
    words = list(re.finditer(r"[\"'“‘][^\"'”’]*[\"'”’]\S*|\S+", chunk))  # what is in quotes is one word
    bare = [re.sub(rf"{_JOSA}$", "", w.group()) or w.group() for w in words]
    labels = [t for t in things if t.kind == "Text"] if ticks else []

    def named(i: int, n: int, marked: bool):
        if any(w.group()[0] in "\"'“‘" for w in words[i:i + n]):
            return None
        want = _key("".join([w.group() for w in words[i:i + n - 1]] + [bare[i + n - 1]]))
        hits = [t for t in fields + labels if want and (_key(t.name) == want or _key(t.name) in _group(want))]
        return hits[0] if hits else _the_one(want, fields) if marked and len(want) > 1 else None

    first = next(((named(0, n, True), n) for n in (3, 2, 1) if len(words) > n and named(0, n, True)), None)
    if first is None:
        return [chunk]
    (now, i), at, out = first, 0, []
    i += 1  # one word at least is its value
    while i < len(words):
        for n in (2, 1):
            if i + n >= len(words):
                continue
            marked = bool(_MARKED.search(words[i + n - 1].group()))
            other = named(i, n, marked)
            if other is None or other is now:
                continue
            after = words[i + n].group()
            sure = marked or words[i - 1].group()[-1] in "\"'”’" or _OF_ITS_KIND.fullmatch(after) or other in labels and _choice(after, ticks) is not None
            wording = _group(_key(now.name)) & {"내용"}
            if not sure and (wording or other in labels):
                continue  # the words of a letter
            before = chunk[at:words[i].start()].strip()
            if not sure or wording and marked or _ENDS_OPEN.search(before):
                return None
            out.append(before)
            now, at, i = other, words[i].start(), i + n
            break
        i += 1
    return [*out, chunk[at:]]


_HOW_MANY = {"수량", "인원", "나이"}


def _part(chunk: str, how: str, fields: list, ticks: list, everything: list) -> tuple | None:
    """("fill", field, value) or ("tick", box, on) for one part of the sentence."""
    chunk = _LEADS.sub("", chunk.strip() + " ").strip(" ,")
    chunk = re.sub(r"^([^\s:=\"']{1,12}(?:\s[^\s:=\"']{1,8})?)\s*[:=]\s*(?=\S)", r"\1 ", chunk)
    words = chunk.split(" ")
    for n in (3, 2, 1):
        rest = " ".join(words[n:]).strip()
        if len(words) <= n or not rest:
            continue
        said = " ".join(words[:n])
        for name in dict.fromkeys((said, re.sub(rf"{_JOSA}$", "", said))):
            field = _the_one(name, fields) if name else None
            if field is not None:
                kin = _group(_key(field.name))
                more = re.match(r"(\S+?)(?:은|는|:)$", words[n])
                if more and "내용" not in kin and is_a_field(more[1]):
                    return None  # "받는 분 이름은 김민수": "이름은" is no part of the name
                value = _value(rest, how, bool(kin & {"제목", "내용"}), field.kind == "ComboBox" and bool(re.match(r"\d", rest)))
                if value and field.kind == "Edit" and _HOW_MANY & _group(_key(field.name)):
                    value = re.sub(r"(?<=\d)\s?(?:개|명|분|장|권|병|잔|박|살|세)$", "", value)
                return None if value is None or field.kind == "Edit" and not can_hold(_key(field.name), value) else ("fill", field, value)
    off = _OFF.search(chunk)
    said = chunk[:off.start()] if off else chunk
    box = _choice(said, ticks)
    if box is None and len(words) > 1:  # "성별은 남자": the name of the group first, which has to be there too
        group = re.sub(rf"{_JOSA}$", "", words[0])
        if _key(group) == "성별" or any(_key(t.name) in _group(_key(group)) for t in everything):
            box = _choice(" ".join(words[1:]), ticks)
    if box is None or box.state not in ("on", "off"):
        return None
    return ("tick", box, not off)


def search_field(things: list) -> tuple:
    """(the one field to search in, its button or None), (None, None) when there is none or several."""
    boxes = [t for t in things if t.kind in FIELDS and t.enabled and not t.hidden and re.search(r"검색|search|찾기|\bfind\b", t.name, re.I)]
    if len(boxes) > 1:  # a combo box with an edit of the same name in it
        inner = [b for b in boxes if b.kind == "Edit"]
        boxes = inner if len(inner) == 1 and len({b.name for b in boxes}) == 1 else boxes
    go = [t for t in things if t.kind in BUTTONS and not t.hidden and _key(t.name) in ("검색", "search", "찾기", "go", "검색하기", "googlesearch", "google검색")]
    return (boxes[0], go[0] if len(go) == 1 else None) if len(boxes) == 1 else (None, None)


def fit(sentence: str, things: list) -> list[tuple] | None:
    """[("fill", field, value) | ("tick", box, on) | ("press", button) | ("search", field, words, button or None) | ("rest", words)]:
    the elements themselves; None when it is not certain."""
    from .instant import forbids

    text = _NOT_SENT.sub("", sentence.strip()).strip(" .!~")
    if not text or len(text) > 600 or "?" in sentence or forbids(re.sub(r"[\"'“‘].*?[\"'”’]", " ", text)):
        return None
    left = text != sentence.strip().strip(" .!~")  # "보내지는 마": nothing is pressed after it
    fields = [t for t in things if t.kind in FIELDS and t.name.strip() and not t.is_password and t.enabled]
    ticks = [t for t in things if t.kind in TICKS and t.name.strip()]
    buttons = [t for t in things if t.kind in BUTTONS and t.name.strip() and not t.hidden]
    here = _HERE.match(text)
    body, send = _as_letter(text[here.end():] if here else text)
    search = _SEARCH.match(body) if here else None
    if search and not _VAGUE.search(search["words"]) and not re.search(_ON_WORDS, search["words"]):
        field, button = search_field(things)
        if field is not None and (search["rest"] or not left):
            words = search["words"].strip().strip("\"'“”‘’")
            return [("search", field, words, button)] + ([("rest", search["rest"])] if search["rest"] else [])
        return None
    does = _DOES.match(body)
    if does and not left and (does["verb"] != "해" or _ONE_PRESS.search(does["what"])):  # "장바구니에 담아줘": the button "장바구니 담기"
        what = re.sub(r"(?:에|을|를|에다|에다가)?\s*$", "", does["what"])
        names = {_key(what + _BY_NAME[does["verb"]])} if does["verb"] != "해" else {_key(what), _key(what + "하기")}
        hits = [b for b in buttons if len(what) > 1 and _key(b.name) in names]
        if len(hits) == 1:
            return [("press", hits[0])]
    set_to = _SET_TO.match(body)
    if set_to:  # "생일은 2000년 3월 5일로 해줘"; "제목은 파란색으로 해줘" is about its looks
        steps = _parts(set_to["body"], set_to["how"], fields, ticks, things)
        return steps if steps and all(s[0] == "tick" or s[1].kind == "ComboBox" or re.search(r"\d|@", s[2]) for s in steps) else None
    end, then = _END.match(body), _THEN.match(body)
    steps = end and _parts(end["body"], end["how"] or "", fields, ticks, things)
    if steps:
        # Nothing goes out empty, or to a name that is still to be looked up.
        to = next((s[2] for s in steps if s[0] == "fill" and "받는사람" in _group(_key(s[1].name))), "")
        ready = send and len(steps) > 1 and re.search(r"\S@\S|\d{4}", to)
        button = _the_one("보내기", buttons) or _the_one("send", buttons) if ready else None
        return steps + ([] if not send or left else [("press", button)] if button is not None else [("rest", "보내줘")])
    steps = then and _parts(then["body"] + " ", "", fields, ticks, things)
    if not steps:
        return None
    press = _PRESS.match(then["rest"])
    button = _the_one(press["name"], buttons) if press else None
    return steps + [("press", button) if button is not None and not left else ("rest", then["rest"])]


def _parts(body: str, ending: str, fields: list, ticks: list, things: list) -> list[tuple] | None:
    at, parts = 0, []
    quotes = [m.span() for m in re.finditer(r"[\"'“‘][^\"'”’]*[\"'”’]", body)]
    for m in _BETWEEN.finditer(body):
        if not any(a < m.start() < b for a, b in quotes):
            parts.append((body[at:m.start()], m["how"] or ""))
            at = m.end()
    parts.append((body[at:], ending))
    apart = [(_apart(chunk, fields, ticks, things), how) for chunk, how in parts if chunk.strip()]
    if not all(chunks for chunks, _ in apart):
        return None
    steps = [_part(chunk, how if chunk is chunks[-1] else "", fields, ticks, things) for chunks, how in apart for chunk in chunks]
    return steps if steps and all(steps) and len({id(s[1]) for s in steps}) == len(steps) else None
