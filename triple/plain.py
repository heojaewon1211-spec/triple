"""One way to say it for the many people use: "야 크롬 좀 켜 줄래?", "크롬 켜 주시겠어요", "please open chrome" are all "크롬 켜줘".

Only for finding out what Triple can do by itself (triple.reflex): Claude always gets the user's own words. What is not
surely the same is left as it was said. Pure text, no eyes: well under a millisecond.
"""

from __future__ import annotations

import re

from .assistant import called

# before the request, and changing nothing in it
_BEFORE = re.compile(r"^(?:(?:(?:헤이|야|저기|있잖아|혹시|음+|어+|그럼|자|그러면|일단|그리고|아|오케이|좋아|미안한데|실례지만|부탁인데)(?=[\s,.!~])"
                     r"|(?:헤이\s*)?트리플(?:아|야)?(?=[\s,.!~])|(?:이제|빨리|얼른|좀|당장|바로)(?=\s)|지금(?=\s+(?!화면|페이지|창|탭|앱|폼|양식|보이)))[\s,.!~]*)+")
_THANKS = re.compile(r"(?<=[줘요라용]|셈|봐)[\s,.!~]*(?:부탁(?:해|해요|드려요|드립니다|할게|할게요)?|고마워요?|감사(?:해요|합니다)?|땡큐|ㅎ+|ㅋ+|\^\^|pls|plz)[\s.!~]*$")
_PLEASE = re.compile(r"(?P<verb>[가-힣]*?(?P<last>[가-힣]))\s*(?:"
                     r"줄래요?|주실래요?|주시겠어요?|주시겠습니까|주겠어요?|주겠니|주시면\s?(?:돼|됩니|감사|고맙)\S*|주세요|주세용|주십시오|주셈|주라|줘라|줘용|줘염|줘욥|줘여|줭|죠|줘봐|줘봐요"
                     r"|줄\s?수\s?있(?:어요?|나요?|니|을까요?|습니까|으세요|으신가요)|주면\s?안\s?(?:돼|되|될까|되나)요?(?=\?)|봐\s?줘요?|봐\s?주세요|봐라?|봐요|줘요?)\?*$")
_STEM = re.compile(r"(?:열어|켜|닫아|꺼|눌러|클릭해|검색해|찾아|적어|써|입력해|틀어|재생해|멈춰|정지해|바꿔|전환해|들어가|이동해|내려|올려|줄여|키워|높여|낮춰|저장해|보여|띄워|실행해|종료해|끝내|채워|골라|선택해|체크해|붙여|붙여넣어"
                   r"|복사해|되돌려|취소해|인쇄해|확대해|축소해|돌아가|쳐|옮겨|추가해|만들어|최대화해|최소화해|캡처해)(?:라|요)?$")
_NAMED = {"열기": "열어줘", "켜기": "켜줘", "닫기": "닫아줘", "끄기": "꺼줘", "가기": "가줘", "열자": "열어줘", "켜자": "켜줘", "닫자": "닫아줘", "끄자": "꺼줘", "가자": "가줘"}
_OPEN_VOWELS = {0, 1, 4, 6, 9, 14}  # ㅏ ㅐ ㅓ ㅕ ㅘ ㅝ: how 열어, 켜, 해, 바꿔, 봐 end


_WORDS_IN_IT = re.compile(r"라고|적어|적고|써|쓰고|입력|타이핑|보내|답장|답글|댓글|[:\"'“”‘’]")  # it may hold the user's own words: those stay as they are
_FIRST_OPENS = re.compile(r"^\S.{0,20}?(?:열고|켜고|열어서|켜서|들어가서|가서)\s")
_OF_A_NAME = re.compile(r"(?:눌러|누르|클릭)")  # "지금 시작", "빨리 감기" are buttons
_FOR_THE_PAGE = re.compile(r"(?:적어|써|입력해|채워|넣어|보내|눌러|클릭해|골라|선택해|체크해|저장해|검색해|찾아)줘$")
_CALLED = re.compile(r"^(?:(?:헤이|야|저기|오케이)[\s,]+)?트리플(?:아|야)?[\s,.!~]+")


def without_call(text: str) -> str:
    """The sentence without what is only said to get attention, or to hurry: "야", "저기", "트리플아", "빨리"."""
    text = called(text) or text  # by the name the user gave it
    said = _BEFORE.sub("", text.strip())
    if said and said != text and (_WORDS_IN_IT.search(text) and not _FIRST_OPENS.match(said)
                                  or _OF_A_NAME.search(text) and re.match(r"(?:지금|바로|빨리|얼른|당장|이제)\s", _CALLED.sub("", text.strip()))):
        said = _CALLED.sub("", text.strip())  # "야 뭐해라고 적어줘": 야 is to be written
    return said or text


def for_the_page(said: str) -> bool:
    """Is this plainer sentence sure enough for the fields and buttons of a page?"""
    return bool(_FOR_THE_PAGE.search(said))


def _asked_form(last: str) -> bool:
    """Can this be the end of a verb before 줘 (열어, 켜, 해)? 메모, 지도 cannot, nor anything with a 받침."""
    code = ord(last) - ord("가")
    return 0 <= code < 11172 and code % 28 == 0 and code // 28 % 21 in _OPEN_VOWELS


def plain(text: str) -> str:
    """The same request in its plainest words; `text` itself where nothing is certain."""
    said = " ".join(text.split())
    if not said or len(said) > 600:
        return text
    if not re.search(r"[가-힣]", said.split("'")[0].split('"')[0]):
        return _english(said) or text
    own = bool(_WORDS_IN_IT.search(said))
    said = without_call(said)
    if not own or "라고" in said:
        said = _THANKS.sub("", said)
    said = said.rstrip(" .!~,")
    asked = _PLEASE.search(said)
    if asked and _asked_form(asked["last"]):
        said = said[: asked.end("last")] + "줘"
    elif "?" not in said:
        for end, plainly in _NAMED.items():
            if said.endswith(" " + end):
                said = said[: -len(end)] + plainly
                break
        else:
            if _STEM.search(said):
                said = re.sub(r"(?:라|요)$", "", said) + "줘" if not said.endswith(("들어가", "돌아가", "내려", "올려")) else said + "줘"
    if not own:
        said = re.sub(r"\s좀(?=\s)", "", said)
        said = re.sub(r"\s(?:하나\s?더|한\s?번만?|얼른|빨리|바로)(?=\s\S+줘$)", "", said)
    return named_key(said) or said or text


# keys by their names -----------------------------------------------------------------------------------
_WITH = {"ctrl": "컨트롤 콘트롤 컨트럴 ctrl control", "alt": "알트 alt", "shift": "시프트 쉬프트 shift", "super": "윈도우 윈도우키 윈도 win windows"}
_NAMES = {"space": "스페이스 스페이스바 space spacebar", "Escape": "이스케이프 이에스씨 esc escape", "BackSpace": "백스페이스 backspace", "Delete": "딜리트키 델리트키 deletekey",
          "Return": "엔터 enter return", "Prior": "페이지업 pageup", "Next": "페이지다운 pagedown", "Up": "위쪽방향키 위방향키 위쪽화살표 위화살표", "Down": "아래쪽방향키 아래방향키 아래쪽화살표 아래화살표",
          "Left": "왼쪽방향키 왼쪽화살표", "Right": "오른쪽방향키 오른쪽화살표", "Tab": "탭키 tabkey", "Home": "홈키", "End": "엔드키"}
_ONLY_WITH = {"Tab": "탭 tab", "Home": "홈 home", "End": "엔드 end", "plus": "플러스 +", "minus": "마이너스 -", "Up": "위 위쪽", "Down": "아래 아래쪽", "Left": "왼쪽", "Right": "오른쪽",
              **{k: w for k, w in zip("abcdefghijklmnopqrstuvwxyz", "에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 제트".split())}}
_WITH, _NAMES, _ONLY_WITH = ({w: k for k, words in table.items() for w in words.split()} for table in (_WITH, _NAMES, _ONLY_WITH))
_ONLY_WITH |= {c: c for c in "abcdefghijklmnopqrstuvwxyz0123456789"} | {"시": "c", "브이": "v", "앨": "l", "젯": "z", "지드": "z"}
_KEY_SAID = re.compile(r"^(?P<keys>.{1,40}?)(?:\s*(?P<n>한|두|세|네|다섯|\d{1,2})\s?번)?\s*(?:키)?\s*(?:을|를)?\s*(?:눌러줘|쳐줘|입력해줘)?$", re.I)
_TIMES = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}
KEY = "키 누름 "  # what is made of a named key: "키 누름 ctrl+s 1"


def named_key(said: str) -> str | None:
    """"컨트롤 에스 눌러줘", "F5 눌러줘", "백스페이스 세 번": the key itself, not a button of that name."""
    hit = _KEY_SAID.match(said)
    if hit is None:
        return None
    parts = re.sub(r"(?<=\S)\+(?=\S)", " ", hit["keys"].casefold()).split()
    if len(parts) > 1 and parts[-1] in ("키", "버튼"):
        parts.pop()
    together = "".join(parts)
    held = []
    while parts and parts[0].removesuffix("키") in _WITH:
        held.append(_WITH[parts.pop(0).removesuffix("키")])
    last = "".join(parts)
    key = _NAMES.get(last) or (re.fullmatch(r"(?:f|에프)\s?([1-9]|1[0-2])", last) and "F" + re.sub(r"\D", "", last)) or (held and _ONLY_WITH.get(last)) \
        or (_NAMES.get(together) if not held else None)
    if not key or held and key in ("Return", "Delete"):  # they send or delete: with the card, by the button's name
        return None
    n = hit["n"]
    if not (said.endswith("줘") or n or held or re.fullmatch(r"F\d+|space|Escape|BackSpace", key)):  # "엔터", "홈": said alone they may be anything
        return None
    return f"{KEY}{'+'.join([*held, key])} {_TIMES.get(n) or min(int(n), 30) if n else 1}"


# English ------------------------------------------------------------------------------------------------
_PLACES = {"youtube": "유튜브", "naver": "네이버", "google": "구글", "gmail": "지메일", "google maps": "지도", "maps": "지도", "google calendar": "캘린더", "calendar": "캘린더", "google drive": "구글 드라이브",
           "github": "깃허브", "google translate": "번역", "translate": "번역", "wikipedia": "위키백과", "coupang": "쿠팡", "settings": "설정", "file explorer": "탐색기", "explorer": "탐색기",
           "calculator": "계산기", "notepad": "메모장", "paint": "그림판", "task manager": "작업관리자", "chrome": "크롬", "edge": "엣지", "firefox": "파이어폭스", "my email": "이메일", "email": "이메일", "mail": "이메일",
           "recycle bin": "휴지통", "the browser": "브라우저", "browser": "브라우저", "a browser": "브라우저", "the internet": "브라우저", "the calculator": "계산기"}
_FOLDERS = {"downloads": "다운로드", "documents": "문서", "pictures": "사진", "photos": "사진", "music": "음악", "videos": "동영상", "desktop": "바탕화면"}
_NOT_IT = r"(?!(?:the )?(?:it|that|this|these|those|them|him|her|me|us|one|a|an|my|your|some|any|all|every\w*|first|second|third|last|next|other|same|sleep|work|bed|down|up|again)\b)"
_SAYS = [(re.compile(p, re.I), ko) for p, ko in (
    (r"(?:open |show |go to )?(?:the |my )?(?P<folder>downloads|documents|pictures|photos|music|videos|desktop) folder", "{folder} 폴더 열어줘"), (r"show (?:me )?(?:the |my )?desktop", "바탕화면 보여줘"),
    (r"(?:open|make|create)?\s*(?:a |another )?new tab", "새 탭 열어줘"), (r"(?:open|make|create)?\s*(?:a |another )?new window", "새 창 열어줘"), (r"(?:open )?(?:a |an )?(?:new )?(?:incognito|private)(?: window| tab)?", "시크릿 창 열어줘"),
    (r"close (?:this |the |that )?(?:current )?tab", "탭 닫아줘"), (r"(?:reopen|restore) (?:the )?(?:last |closed )*tab", "닫은 탭 다시 열어줘"), (r"next tab", "다음 탭으로 가줘"), (r"previous tab", "이전 탭으로 가줘"),
    (r"close (?:this |the |that )?(?:current )?(?:window|app|program)?", "창 닫아줘"), (r"(?:close|quit|exit) (?!the\b)" + _NOT_IT + r"(?P<place>[\w .+#-]{2,30})", "{place} 꺼줘"),
    (r"(?:minimi[sz]e)(?: (?:this|the|that))?(?: window)?", "창 최소화해줘"), (r"maximi[sz]e(?: (?:this|the|that))?(?: window)?", "창 최대화해줘"), (r"(?:go |make it )?full ?screen", "전체화면으로 해줘"),
    (r"(?:turn (?:the |up the )?)?(?:volume|sound) ?up|turn it up|louder", "소리 키워줘"), (r"(?:turn (?:the |down the )?)?(?:volume|sound) ?down|turn it down|quieter", "소리 줄여줘"),
    (r"(?:set |turn )?(?:the )?volume (?:to |at )?(?P<n>\d{1,3})(?: ?%| percent)?", "볼륨 {n}으로 해줘"), (r"(?:un)?mute(?: (?:it|the sound|the volume))?", "음소거 해줘"),
    (r"scroll down(?: a (?:bit|little))?|(?:go )?down a (?:bit|little)", "스크롤 내려줘"), (r"scroll up(?: a (?:bit|little))?|(?:go )?up a (?:bit|little)", "스크롤 올려줘"),
    (r"(?:go |scroll )?(?:all the way )?to the (?:very )?top", "맨 위로 가줘"), (r"(?:go |scroll )?(?:all the way )?to the (?:very )?bottom", "맨 아래로 가줘"),
    (r"(?:go |take me )?back(?: a page)?", "뒤로 가줘"), (r"(?:go )?forward(?: a page)?", "앞으로 가줘"), (r"(?:refresh|reload)(?: (?:it|this|the page|this page))?", "새로고침 해줘"),
    (r"copy(?: (?:it|this))?", "복사해줘"), (r"paste(?: (?:it|this|that))?(?: here)?", "붙여넣어줘"), (r"undo(?: (?:it|this|that))?", "되돌려줘"), (r"redo(?: (?:it|this|that))?", "다시 실행해줘"), (r"select all|select everything", "전체 선택해줘"),
    (r"save(?: (?:it|this|the file|this file))?", "저장해줘"), (r"print(?: (?:it|this|the page|this page))?", "인쇄해줘"), (r"zoom in", "확대해줘"), (r"zoom out", "축소해줘"), (r"take a screen ?shot|screenshot", "화면 캡처해줘"),
    (r"(?:play )?(?:the )?next (?:song|track)|skip(?: (?:this|the) song)?", "다음 곡 틀어줘"), (r"(?:play )?(?:the )?(?:previous|last) (?:song|track)", "이전 곡 틀어줘"), (r"(?:pause|stop)(?: the)? (?:music|song|video)", "노래 멈춰줘"),
    (r"(?:switch|change|go back) to (?:the )?" + _NOT_IT + r"(?P<place>[\w .+#-]{2,30})", "{place}로 바꿔줘"), (r"search (?P<site>youtube|google|naver|wikipedia|coupang) for (?P<what>.{1,60})", "{site}에서 {what} 검색해줘"),
    (r"search (?:for )?(?P<what>.{1,60}?) (?:on|in) (?P<site>youtube|google|naver|wikipedia|coupang)", "{site}에서 {what} 검색해줘"), (r"google " + _NOT_IT + r"(?P<what>.{1,60})", "구글에서 {what} 검색해줘"),
    (r"(?:press|hit) (?:the )?(?P<keys>(?:(?:ctrl|control|alt|shift|win|windows)[ +]+)+[a-z0-9]+|enter|return|escape|esc|space(?: ?bar)?|backspace|f\d{1,2}|page (?:up|down))(?: key)?", "{keys} 눌러줘"),
    (r"(?:press|click|click on|hit|push) (?:the )?" + _NOT_IT + r"(?P<name>[^,]{1,40}?)(?: button| link)?", "{name} 눌러줘"), (r"(?:type|write)(?: in)? (?:[\"“](?P<said>[^\"“”]{1,200})[\"”]|(?!(?:the|about|to|out|in|on|for|code|poem|email|down)\b)" + _NOT_IT + r"(?P<text>[^\"“”']{1,200}))", "'{text}'라고 써줘"),
    (r"(?:open|launch|start|run|go to|bring up|open up)(?: up)? (?:the |my )?" + _NOT_IT + r"(?P<place>[\w .+#-]{2,30}?)(?: app| program| website| site)?", "{place} 열어줘"))]
_BEFORE_EN = re.compile(r"^(?:(?:hey|ok|okay|hi|so|now|just|triple|please|pls|quickly|and|then|can you|could you|would you|will you|can you please|could you please|i want you to|i'd like you to|let's|lets)[\s,!]+)+", re.I)
_AFTER_EN = re.compile(r"[\s,]*(?:please|pls|for me|now|right now|thanks|thank you|thx)$", re.I)
_AND = re.compile(r"\s*(?:,\s*(?:and\s+)?(?:then\s+)?|\s+and\s+(?:then\s+)?|\s+then\s+)(?=(?:open|launch|start|go|search|type|write|press|click|hit|close|scroll|play|google|save|copy|paste)\b)", re.I)
_THEN = {"열어줘": "열고", "눌러줘": "누르고", "써줘": "쓰고"}


def _english(said: str) -> str | None:
    if re.search(r"\b(?:don'?t|do not|never|without|how|why|what|which|when|if)\b", said, re.I):
        return None
    said = _BEFORE_EN.sub("", said.rstrip(" .!?~"))
    while _AFTER_EN.search(said):
        said = _AFTER_EN.sub("", said)
    pieces = []
    for piece in _AND.split(said):
        for how, korean in _SAYS:
            hit = how.fullmatch(piece.strip())
            if hit:
                got = {k: v.strip() for k, v in hit.groupdict().items() if v}
                if "said" in got:
                    got["text"] = got.pop("said")
                if "place" in got or "site" in got:
                    at = "place" if "place" in got else "site"
                    got[at] = _PLACES.get(got[at].casefold(), got[at])
                if "folder" in got:
                    got["folder"] = _FOLDERS[got["folder"].casefold()]
                made = korean.format(**got)
                pieces.append(named_key(made) or made if "keys" in got else made)
                break
        else:
            return None
    if len(pieces) == 1:
        return pieces[0]
    joined = []
    for piece in pieces[:-1]:
        end = next((e for e in _THEN if piece.endswith(e)), None)
        if end is None:
            return None
        joined.append(piece[: -len(end)] + _THEN[end])
    return " ".join([*joined, pieces[-1]])
