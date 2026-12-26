"""The user's own assistant (2.8.0): the name it goes by, how it speaks and what it calls the user.

All of it is chosen by the user, in the window (비서) or by saying so: "네 이름은 이제 자비스야", "나를 대표님이라고 불러줘",
"반말로 해줘". It answers to that name as to "트리플". Kept on this PC only (%APPDATA%\\triple\\assistant.json).
"""

from __future__ import annotations

import os
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json
from .sentences import before_said

TRIPLE = "트리플"
TONES = {"polite": "다정한 존댓말", "formal": "깍듯한 존댓말", "friend": "친구 같은 반말"}
_TOLD = {"polite": "warm, polite Korean (해요체)", "formal": "formal, respectful Korean (합니다체)", "friend": "casual Korean between close friends (반말)"}
START = {"name": "", "call": "", "tone": "polite", "manner": ""}
_LONGEST = {"name": 10, "call": 12, "manner": 200}


def assistant_path() -> Path:
    return default_config_path().with_name("assistant.json")


_read: tuple = (None, None, START)  # path, its time stamp, what it says: asked at every word that is heard


def who() -> dict:
    """{"name", "call", "tone", "manner"}; what was never chosen is empty (and the tone polite)."""
    global _read
    path = assistant_path()
    try:
        there = os.stat(path)
        stamp = there.st_mtime_ns, there.st_ino, there.st_size  # two changes within one tick of Windows' clock
    except OSError:
        return dict(START)
    if _read[:2] != (path, stamp):
        kept = read_json(path, {})
        good = {k: v for k, v in kept.items() if k in START and isinstance(v, str)} if isinstance(kept, dict) else {}
        if good.get("tone") not in TONES:
            good.pop("tone", None)
        _read = (path, stamp, {**START, **good})
    return dict(_read[2])


def name() -> str:
    return who()["name"] or TRIPLE


# Words said to a PC all day: with one of them as its name it would answer all the time.
_NO_NAME = re.compile(r"^(?:야|저기|여기|거기|이거|그거|저거|지금|오늘|내일|어제|이제|그만|멈춰|정지|중지|취소|확인|저장|복사|붙여넣기|다음|이전|네|예|아니|아니요|응|"
                      r"컴퓨터|화면|크롬|창|탭|메일|검색|안녕|나|너|저|우리|엄마|아빠|뭐|왜|누구|stop|ok)$", re.I)


def change(**values) -> dict:
    """Keep what the user chose; says why when it cannot be ("" goes back to how it was)."""
    new = {}
    for key, value in values.items():
        if key not in START:
            raise ValueError("그런 설정은 없어요.")
        value = " ".join(str(value or "").split())
        if key == "tone":
            if value not in TONES:
                raise ValueError("말투는 다정한 존댓말, 깍듯한 존댓말, 반말 중에서 고를 수 있어요.")
        elif len(value) > _LONGEST[key]:
            raise ValueError(f"{_LONGEST[key]}자까지 쓸 수 있어요.")
        elif key == "name" and value:
            if value == TRIPLE or value.casefold() == "triple":
                value = ""
            elif _NO_NAME.match(value) or len(_plain(value)) < 2 or not re.fullmatch(r"[가-힣A-Za-z][가-힣A-Za-z\d ]*", value):
                raise ValueError(f"'{value}'은(는) 이름으로 쓰기 어려워요. 두 글자 이상이고 평소에 잘 안 하는 말이 좋아요.")
        new[key] = value
    from .memory import looks_secret

    if any(looks_secret(v) for v in new.values()):
        raise ValueError("비밀번호나 번호 같은 것은 적어 두지 않아요.")
    path = assistant_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with locked(path):
        kept = read_json(path, {})
        write_json(path, {**(kept if isinstance(kept, dict) else {}), **new})
    return who()


# called by its name ------------------------------------------------------------------------------------------
def _plain(text: str) -> str:
    return re.sub(r"[\s.,!?~…'\"“”]+", "", text).casefold()


def _near(heard: str, own: str) -> bool:
    """자비쓰 for 자비스: one sound off in a name of three syllables or more. Short names have to be heard as they are."""
    if heard == own:
        return True
    if len(own) < 3 or len(heard) != len(own):
        return False
    a, b = (unicodedata.normalize("NFD", w) for w in (heard, own))
    return a[0] == b[0] and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.8


def called(text: str, own: str | None = None) -> str | None:
    """What is asked after the name the user gave, "" for the name alone, None when it was not called by it."""
    own = _plain(who()["name"] if own is None else own)
    if not own:
        return None
    text = re.sub(r"^\s*(?:(?:헤이|야|저기|오케이|ok|hey)[\s,]+)?", "", text, flags=re.I)
    for m in re.finditer(r"(?=[\s,.!?~]|$)", text):
        head = _plain(text[:m.end()])
        if len(head) > len(own) + 2:
            break
        bare = re.sub(r"(?<=\S)(?:아|야|이야)$", "", head)
        exact = _near(head, own)
        if not exact and not _near(bare, own):
            continue
        rest = text[m.end():]
        if exact and len(own) < 3 and rest.strip() and rest.lstrip()[:1] not in ",.!?~":
            return None  # "하루 종일 ...": only "하루야 ..." or "하루, ..." calls 하루
        return rest.strip(" \t\n,.!?~") and rest.lstrip(" \t\n,.!?~").rstrip()
    return None


def maybe_called(plain: str) -> bool:
    """For the small model that listens first and writes names badly: a yes when it is anything like the name."""
    own = _plain(who()["name"])
    if not own:
        return False
    a, b = (unicodedata.normalize("NFD", w) for w in (plain[:len(own)], own))
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.6


# how it speaks -----------------------------------------------------------------------------------------------
def for_claude() -> str:
    """The lines for Claude's instructions, "" when nothing was chosen."""
    me = who()
    said = [f"Your name is {me['name']}: the user gave it to you, and Triple is the program you are part of." if me["name"] else "",
            f"Call the user \"{me['call']}\" where it is natural, not in every sentence." if me["call"] else "",
            f"Speak {_TOLD[me['tone']]}." if me["tone"] != "polite" or any((me["name"], me["call"], me["manner"])) else "",
            f"How the user wants you to be: {me['manner']}" if me["manner"] else ""]
    lines = " ".join(s for s in said if s)
    return f"You are the user's own assistant. {lines} This is only how you talk; every rule above stays." if lines else ""


_FRIEND = [(re.compile(p), w) for p, w in (
    (r"(?<![가-힣])제가(?![가-힣])", "내가"), (r"(?<![가-힣])저는(?![가-힣])", "나는"), (r"(?<![가-힣])저를(?![가-힣])", "나를"), (r"(?<![가-힣])제\s(?=이름)", "내 "),
    (r"주시겠어요(?=[.!?~\s]|$)", "줄래"), (r"주세요(?=[.!?~\s,]|$)", "줘"), (r"하세요(?=[.!?~\s,]|$)", "해"), (r"보세요(?=[.!?~\s,]|$)", "봐"), (r"거예요(?=[.!?~\s,]|$)", "거야"),
    (r"이에요(?=[.!?~\s,]|$)", "이야"), (r"[예에]요(?=[.!?~\s,]|$)", "야"), (r"죠(?=[.!?~\s,]|$)", "지"), (r"(?<![가-힣])네(?=[.,?!])", "응"), (r"(?<![가-힣])아니요(?=[.,!])", "아니"),
    (r"(?<=[가-힣])(?<!필)(?<!중)(?<!수)(?<!주)요(?=[.!?~]|$)", ""))]
_ENDS_SS = re.compile(r"([가-힣])어요(?=[.!~]|$)")


def _formal(text: str) -> str:
    def past(m: re.Match) -> str:  # 했어요 -> 했습니다, 있어요 -> 있습니다
        return m[1] + "습니다" if (ord(m[1]) - 0xAC00) % 28 in (18, 20) else m[0]

    def will(m: re.Match) -> str:  # 할게요 -> 하겠습니다
        code = ord(m[1]) - 0xAC00
        return chr(ord(m[1]) - 8) + "겠습니다" if code % 28 == 8 else m[0]

    text = _ENDS_SS.sub(past, text)
    text = re.sub(r"([가-힣])게요(?=[.!~]|$)", will, text)
    text = re.sub(r"(?:이에요|예요)(?=[.!~]|$)", "입니다", text)
    text = re.sub(r"(?<![가-힣])해요(?=[.!~]|$)|(?<=[가-힣])해요(?=[.!~]|$)", "합니다", text)
    return re.sub(r"돼요(?=[.!~]|$)", "됩니다", text)


def in_tone(text: str, tone: str | None = None) -> str:
    """Triple's own sentences (they are written in 해요체) as the user wants to be spoken to."""
    tone = tone or who()["tone"]
    if tone == "friend":
        for pattern, word in _FRIEND:
            text = pattern.sub(word, text)
        return re.sub(r"은\(는\)", "은(는)", text)
    return _formal(text) if tone == "formal" else text


def hello() -> str:
    me = who()
    asks = {"friend": "뭐 해 줄까?", "formal": "무엇을 도와드릴까요?"}.get(me["tone"], "무엇을 해드릴까요?")
    return (f"{me['call']}, " if me["call"] else "") + asks


def calling(text: str) -> str:
    """The same, with what it calls the user in front: "대표님, 회의 10분 전이에요."."""
    call = who()["call"]
    return (f"{call}, " if call else "") + in_tone(text)


# said by the user --------------------------------------------------------------------------------------------
_YOU = r"(?:이제(?:부터)?|앞으로|오늘부터|지금부터)?\s*(?:너의|네|니|너|당신|비서)\s*"  # "이름을 회의록으로 바꿔줘" is about a file
_END = r"\s*(?:줘요?|주세요|줄래|라|봐|자|요)?[.!~\s]*$"
_NAMED = [re.compile(p) for p in (
    rf"^{_YOU}이름(?:은|을)\s*(?:이제(?:부터)?\s*|앞으로\s*)?(?P<as>[^\s,.!?]{{2,12}})$",
    rf"^{_YOU}이름(?:은|을)?\s*(?P<to>\S.{{0,11}}?)\s*(?:으로|로)\s*(?:바꿔|바꾸|정해|정하|정할게|바꿀게|해|하|할게|지어|지을게){_END}",
    r"^(?:이제(?:부터)?|앞으로|오늘부터|지금부터)\s*(?:너는|넌|네가|니가)\s*(?P<as>[^\s,.!?]{2,12})$",
    rf"^(?:이제(?:부터)?|앞으로)?\s*(?:너를|널|너는|넌)\s*(?:이제(?:부터)?|앞으로)?\s*(?P<quote>\S.{{0,11}}?)라고\s*부를(?:게|께|래)(?:요)?[.!~\s]*$")]
_CALL_ME = re.compile(r"^(?:이제(?:부터)?|앞으로|오늘부터|지금부터)?\s*(?:나를|나는|난|날|나|저를|저는|저|절)\s*(?:이제(?:부터)?|앞으로)?\s*(?P<quote>\S.{0,13}?)(?:라|이라)고\s*(?:불러|부르면\s*돼|해)" + _END)
_TONE = [("friend", re.compile(rf"^(?:이제(?:부터)?|앞으로)?\s*(?:우리\s*)?(?:나한테|저한테)?\s*(?:반말로?\s*(?:말|얘기|이야기|대답)?\s*(?:해|하|놔|써)?|말\s*(?:편하게|편히|놓고?|놔)\s*(?:해|하|말해)?|친구처럼\s*(?:말|얘기|대답)?\s*해){_END}")),
         ("formal", re.compile(rf"^(?:이제(?:부터)?|앞으로)?\s*(?:나한테|저한테)?\s*(?:깍듯하게|격식\s*있게|격식\s*차려서?|정중하게|공손하게)\s*(?:말|얘기|대답)?\s*(?:해|하){_END}")),
         ("polite", re.compile(rf"^(?:이제(?:부터)?|앞으로)?\s*(?:나한테|저한테)?\s*(?:다시\s*)?(?:존댓말|존대말|높임말|존대)(?:로|을)?\s*(?:말|얘기|대답)?\s*(?:해|하|써){_END}"))]
_WHO = re.compile(r"^(?:너|네|니|너의|당신)?\s*이름(?:이|은)?\s*(?:뭐|무엇|뭔)[가-힣]{0,4}[?.!~\s]*$|^(?:너|넌|너는)\s*(?:누구|뭐)(?:야|니|지|예요|세요)?[?.!~\s]*$")
_AS_BEFORE = re.compile(rf"^(?:{_YOU})?(?:원래|처음)\s*이름(?:으로|대로)\s*(?:돌아가|바꿔|돌려|해){_END}|^{_YOU}이름\s*(?:초기화|지워){_END}")


_MARKS = " \"'“”‘’"


def _batchim(word: str) -> bool:
    return bool(word) and "가" <= word[-1] <= "힣" and (ord(word[-1]) - 0xAC00) % 28 != 0


def _is(said: str) -> str | None:
    """The name in "자비스야", "봄이야", "자비스": 야 after a vowel, 이야 after a consonant."""
    m = re.fullmatch(r"(.+?)(?:이야|이에요|이다|이란다)", said)
    if m and _batchim(m[1]):
        return m[1]
    m = re.fullmatch(r"(.+?)(?:야|예요|다|란다)", said)
    return m[1] if m and not _batchim(m[1]) else None


def understood(text: str) -> tuple[dict, str] | None:
    """(what to change, what to answer) when these words are about the assistant itself, else None.

    ({}, "") never happens; a name that will not do answers why."""
    said = " ".join(text.split())
    if len(said) > 60:
        return None
    if _WHO.match(said):
        mine = name()
        return {}, in_tone(f"저는 {mine}{'이에요' if _batchim(mine) else '예요'}.")
    if _AS_BEFORE.match(said):
        return {"name": ""}, "다시 트리플이라고 불러 주세요."
    for tone, pattern in _TONE:
        if pattern.match(said):
            return {"tone": tone}, in_tone({"friend": "알겠어요. 이제 편하게 말할게요.", "formal": "알겠어요. 앞으로 깍듯하게 말할게요.",
                                            "polite": "네, 존댓말로 할게요."}[tone], tone)
    call = _CALL_ME.match(said)
    if call:
        me = before_said(said[call.start("quote"):said.index("라고", call.start("quote"))].strip(_MARKS))
        return ({"call": me}, f"네, 이제 {me}{'이' if _batchim(me) else ''}라고 부를게요.") if me else None
    for pattern in _NAMED:
        m = pattern.match(said.rstrip(" .!~"))
        if m is None:
            continue
        got = m.groupdict()
        new = _is(got["as"]) if got.get("as") else before_said(got["quote"].strip(_MARKS)) if got.get("quote") else (got.get("to") or "").strip(_MARKS)
        if not new or re.search(r"파일|폴더|문서|사진|이름", new):
            return None
        return {"name": new}, f"네, 이제 {new}{'이' if _batchim(new) else ''}라고 불러 주세요."
    return None
