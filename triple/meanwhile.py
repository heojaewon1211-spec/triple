"""What the user says while Triple works. Judged on this PC, at once: a question about the work or a nod does not break it off."""

from __future__ import annotations

import re

from .assistant import called

_CALLED = re.compile(r"^(야\s*)?트리플(아|야)?[\s,!.]*", re.I)
_HOLD = re.compile(r"(잠깐|잠시)(만)?(요|만요|기다려|기다려줘|기다려주세요|멈춰|멈춰줘|쉬어)?|기다려(봐|줘|주세요|봐요)?|(holdon|wait|pause)")
_GO_ON = re.compile(r"(이제|자)?(이어서|계속|마저|다시)(해|하자|해줘|해주세요|진행해|진행해줘|시작해|가|가자)?(요)?|(goon|continue|resume)")
_STOP = re.compile(r"(이제)?(그만|그만해|그만둬|그만하자|멈춰|중지|정지|취소|취소해|스톱|stop)(줘|요|주세요)?")
_STATUS = re.compile(r"(지금|아직|너|현재)*(뭐|뭘|무엇을|무슨일)(를|을)?(하|해|함|하고|하는)\S{0,8}"
                     r"|(지금|아직)*(어디|어디까지|얼마나|몇단계|몇개)(까지)?(했|됐|되|왔|남|하|진행)\S{0,6}"
                     r"|(지금|아직)*(다|거의다)?(됐|했|끝났|되가|돼가|되고있|하고있|멀었|남았)(어|나|니|냐|어요|나요)*|진행상황\S{0,6}|상태(가)?(어때)?|(whatareyoudoing|howfar|areyoudone)")
_NOD = re.compile(r"(응|어|음|그래|그렇지|좋아|좋네|오케이|ok|okay|ㅇㅇ|ㅇㅋ|ㅋ+|ㅎ+|알겠어|알았어|고마워|네|넹|예|굿|오|와|아하|잘하네|잘한다|맞아)+(요)?")
_CHANGES = re.compile(r"^(아니|아냐|아 아니|그거 말고|그게 아니|말고)|\S+\s*말고\s")


def kind_of(text: str) -> str:
    """hold, go on, stop, status, nod or change; "" is a new request."""
    text = _CALLED.sub("", (called(text) or text).strip())
    asked = "?" in text
    plain = re.sub(r"[^\w]", "", text).casefold()
    if not plain:
        return ""
    for kind, words in (("hold", _HOLD), ("go on", _GO_ON), ("stop", _STOP), ("status", _STATUS), ("nod", _NOD)):
        if words.fullmatch(plain) and not (asked and kind in ("stop", "nod")):
            return kind
    return "change" if _CHANGES.search(text) else ""


def how_far(steps: list[str], paused: bool, plan: str = "") -> str:
    """The answer to "지금 뭐 해?", from what is written down: Claude is not asked and goes on."""
    said = ("멈춰서 기다리고 있어요. " if paused else "") + (f"{plan}. " if plan else "")
    if not steps:
        return said + ("" if paused else "이제 막 시작했어요.")
    now = steps[-1]
    return f"{said}{'마지막으로 한 것은' if paused else '지금 하는 것은'} \"{now[:60]}\"이고, 지금까지 {len(steps)}단계 했어요.".strip()
