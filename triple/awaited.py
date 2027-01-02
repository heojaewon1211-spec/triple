""""이거 끝나면 알려줘", "민수한테 답장 오면 알려줘" (2.8.0): Triple keeps an eye on it and says so, without Claude and without a program of its own.

What is watched is told in general terms, never by the name of a program: what a window says when something is over, that a number of percent is gone,
that nothing moves any more, that a notification came.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .lookout import _WENT_WRONG

LONGEST_S = 12 * 3600
STILL_S = 90
QUIET_S = 8  # so long nothing moves before what was over from the start is called over
_TELL = r"\s*(?P<phone>(?:내\s*)?(?:폰|핸드폰|휴대폰)으로\s*)?(?:(?:바로|좀|나한테|나|저|꼭)\s*){0,2}(?:알려|말해|얘기해|불러|알림\s*(?:줘|해|보내))\s*(?:줘요|줘|주세요|줄래|봐)?$"
_DO = r"\s*(?P<then>\S.{0,70}?(?:줘요|줘|주세요|줄래|해|하자))$"
# "에러 나면 어떻게 해야 해", "설치 끝나면 재부팅해야 해?", "답장 오면 뭐라고 할지 생각해줘": asked now, nothing to wait for.
_ASKED_NOW = re.compile(r"(?:어떻게|어떡|왜|뭐|뭘|무엇|언제|어디|무슨|얼마|누구)\S*\s(?:.*\s)?\S*해$|(?:야|면|도|지)\s?(?:해|하지|돼|되지|될까|하나|되나|할까|않아)$|(?:뭐|뭘|무엇을|뭐라고|어떻게|어디로?|언제)\s*(?:해야\s*|답\S*\s*|말\S*\s*)?(?:할지|될지|하는지|되는지|할까)")
_THIS = r"이거|이것|저거|지금\s?(?:하는|하고\s?있는|도는|돌아가는)\s?(?:거|것|작업)|이\s?(?:작업|창|페이지|화면|프로그램|탭)|화면|여기"
# What goes on in a computer for a while: kinds of work, not programs.
_WORK = r"렌더링?|설치|업로드|올리는\s?거|변환|인코딩|빌드|컴파일|테스트|복사|이동|압축(?:\s?풀기)?|백업|업데이트|동기화|검사|분석|처리|로딩|불러오기|학습|저장|전송|인쇄|내보내기|작업|진행|계산|생성|대기열?|스캔"
# What a program does by itself and is then done, in whatever words: "영상 다 뽑히면", "사진 다 올라가면".
_BY_ITSELF = r"뽑히|만들어지|올라가|옮겨지|깔리|구워지|저장되|바꿔지|풀어지|보내지|불러와지|열리|그려지|돌아가고 나"
_OVER = re.compile(rf"^(?:(?:{_THIS})(?:이|가)?\s*)?(?:(?:(?:\S{{1,12}}\s+)?(?P<work>{_WORK})\s*(?:이|가|은|는)?\s*)?(?:다\s*)?(?:끝나|완료되|완료|되|멈추|마치)|(?:\S{{1,12}}\s+)?다\s*(?:{_BY_ITSELF}))면(?P<rest>.*)$")
_CHANGED = re.compile(rf"^(?:(?:{_THIS})(?:이|가)?\s*(?:바뀌|변하|달라지|움직이|갱신되)|(?:{_THIS}|(?:이|저)\s?(?:글|게시판|표|목록|방|채팅방|사이트))(?:에)?\s*(?:뭐(?:가)?\s*|새로?(?:운)?\s*|\S{{1,6}}(?:이|가)\s*){{0,3}}(?:올라오|추가되|생기|업데이트되|들어오))면(?P<rest>.*)$")
_SHOWN = re.compile(rf"^(?:(?:{_THIS})에\s*)?[\"'“‘](?P<words>[^\"'”’]{{1,40}})[\"'”’](?:이|가|라고|이라고)?\s*(?:뜨|나오|보이|나타나)면(?P<rest>.*)$")
_SHOWN_PLAIN = re.compile(rf"^(?:(?:{_THIS})에\s*)?(?P<words>[^\s\"']{{2,15}}?)(?:이라고|라고|이|가)?\s*(?:뜨|나오|나타나)면(?P<rest>.*)$")
_GONE = re.compile(rf"^(?:(?:{_THIS})에서?\s*)?[\"'“‘]?(?P<words>[^\s\"'”’]{{2,20}}?)[\"'”’]?(?:\s?(?:표시|글자|말|버튼))?(?:이|가)?\s*(?:없어지|사라지|풀리)면(?P<rest>.*)$")
_WRONG = re.compile(rf"^(?:(?:{_THIS})(?:에|에서)?\s*)?(?:혹시\s*)?(?:오류|에러|문제)(?:가|이)?\s*(?:나|생기|뜨|발생하|있으)면(?P<rest>.*)$")
_WHILE = re.compile(r"(?:(?:이|가|을|를)\s+)?(?P<end>언제\s?(?:다\s?)?(?:끝나|되)는지\s*)?(?:계속\s*|잘\s*)?(?:지켜\s?)?보(?:고)?\s?(?:있)?다가\s*")
_LOADED = re.compile(rf"^(?:(?:이|지금\s?받는)\s*)?(?:(?:다운로드|다운|내려받기|파일\s?받는\s?거|받는\s?거|받고\s?있는\s?거)\s*(?:이|가)?\s*(?:다\s*)?(?:끝나|완료되|완료|되|받아지)|(?:파일\s*(?:이|을)?\s*)?다\s*(?:다운\s?)?받(?:으|아지))면(?P<rest>.*)$")
_CAME = re.compile(rf"^(?:(?P<who>\S.{{0,20}}?)(?:한테서?|에게서?|께서?|의)?\s+)?(?P<what>답장|답|연락|문자|메일|이메일|메시지|카톡|톡|전화|알림|댓글)\s*(?:이|가)?\s*(?:오|도착하|들어오)면(?P<rest>.*)$")
_ENOUGH = re.compile(r"^(?:이제\s*)?(?:그만\s*(?:봐|지켜봐|기다려)|감시\s*(?:는\s*|좀\s*)?(?:그만\S*|취소\S*|멈춰)|(?:지켜보|기다리)(?:는|던)\s?(?:거|것)\s*(?:은\s*|를\s*|좀\s*)?(?:그만|취소)\S*|안\s?(?:지켜봐|기다려))\s*(?:도\s?(?:돼|되|괜찮아)|줘|주세요)?(?:요)?$")
_SAYS_OVER = re.compile(r"완료|끝났|끝남|마쳤|마침|성공|실패|오류|에러|중단(?:됨|되었|됐)|취소됨|\b(?:finished|completed?|done|success(?:ful(?:ly)?)?|succeeded|failed|failure|error|aborted)\b|(?<!\d)100\s?%", re.I)
_NOT_YET = re.compile(r"완료(?:하려면|되면|까지|할|예정|하기|하지|율|되지)|끝나|남음|남았|남은|예상|remaining|\bleft\b|\bto complete\b|not\s+(?:complete|done|finished)|\b0\s+(?:errors?|failed)", re.I)
# Said of something that is over, not only a word about it ("완료된 작업", "오류 신고").
_IS_OVER = re.compile(r"완료\s?(?:됐|되었|됨|했|하였|입니다|\s*[.!]?$)|끝났|끝남|마쳤|(?:성공|실패)(?:했|하였|함|입니다|\s*[.!]?$)|(?:중단|취소)(?:됐|되었|됨)|\b(?:finished|completed?|succeeded|successful(?:ly)?|failed|done|aborted)\b|(?<!\d)100\s?%", re.I)
_GOES_ON = re.compile(rf"(?:{_WORK}|다운로드|다운|내려받기|연결|실행|준비|확인|[가-힣]는)\s?중(?![가-힣]*[요간심])|잠시만|기다려|기다리|남은\s?시간|남음|남았|in progress|please wait|remaining|\bleft\b"
                      r"|\b(?:(?:up|down)?loading|installing|building|compiling|rendering|processing|copying|running|testing|converting|encoding|syncing|saving|exporting|preparing|waiting|pending)\b", re.I)
# Where a command window takes the next command, and what was typed there.
_PROMPT = re.compile(r"^(?:\([^)]{1,40}\)\s*)?(?:(?:PS\s+)?[A-Za-z]:\\[^<>|\"]*>|PS\s+[^<>|\"]{1,200}>|[\w.-]+@[\w.-]+:[^$#]{0,200}[$#]|[$>](?=\s|$)|>>>)(?P<ran>.*)$")
_PERCENT = re.compile(r"(?<![\d.])(\d{1,3})(?:\.\d+)?\s?%")
_PARTS = {".crdownload", ".part", ".partial", ".download", ".opdownload", ".!ut"}


def understand(said: str) -> dict | None:
    text = " ".join(said.split()).strip(" .!?~")
    if len(text) > 80 or "\n" in said:
        return None
    if _ENOUGH.match(text):
        return {"do": "enough"}
    text = _WHILE.sub(lambda m: " 끝나면 " if m["end"] else " ", text, count=1).strip()  # "이거 언제 끝나는지 보고 있다가 알려줘"
    for how, way in (("download", _LOADED), ("over", _OVER), ("wrong", _WRONG), ("change", _CHANGED), ("show", _SHOWN), ("notice", _CAME), ("gone", _GONE), ("show?", _SHOWN_PLAIN)):
        hit = way.match(text)
        if hit:
            got = hit.groupdict()
            tell, then = re.fullmatch(_TELL, got["rest"]), re.fullmatch(_DO, got["rest"])
            if not tell and not then or _ASKED_NOW.search(got["rest"].strip()) or then and "?" in said and not re.search(r"(?:줄래|줘|주세요)$", text):
                return None
            if how == "notice" and re.search(r"\S(?:고|서|면)\s|[을를]\s|^(?:새|다른|또)$", (got["who"] or "") + " ") and got["who"] not in ("새", "다른"):
                return None
            return {"do": how, "phone": bool(tell and tell["phone"]), "then": "" if tell else then["then"], "words": got.get("words") or "", "who": "" if got.get("who") in ("새", "다른", "또") else (got.get("who") or ""), "what": got.get("what") or "", "work": got.get("work") or ""}
    return None


def _bare(s: str) -> str:
    return re.sub(r"\s+", "", s).casefold()


def _core(title: str) -> str:
    """A title without what moves in it: "12% - 영상.mp4 - 편집기"."""
    return _bare(re.sub(r"\d+(?:\.\d+)?\s?%?|[^\w\s]", " ", title))


def _ready(lines: list[str]) -> bool:
    """A command window that waits for the next command: the last one is over, whether it said so or not."""
    last = next((t for t in reversed(lines) if t.strip()), "")
    hit = _PROMPT.match(last.strip())
    return bool(hit and not hit["ran"].strip())


def _last_run(lines: list[str]) -> list[str]:
    """What the last command of a command window wrote."""
    lines = [t.strip() for t in lines if t.strip()]
    at = max((n for n, t in enumerate(lines) if (hit := _PROMPT.match(t)) and hit["ran"].strip()), default=-1)
    return [t for t in lines[at + 1:] if not _PROMPT.match(t)]


def over_already(title: str, lines: list[str], flows: bool) -> str | None:
    """The words by which a window says that it is over, "" when it is without a word, None when it is not or nobody can tell.
    `flows`: one text from the top down, the newest last (a command window); in a page what goes on can stand anywhere."""
    ready = flows and _ready(lines)
    text = _last_run(lines) if flows else [title, *lines]
    at = next((n for n in range(len(text) - 1, -1, -1) if len(text[n]) <= 160 and _IS_OVER.search(text[n]) and not _NOT_YET.search(text[n]) and not _GOES_ON.search(text[n])), None)
    if ready:
        return text[at] if at is not None else ""
    if at is None:
        return None
    rest = [title, *text[at + 1:]] if flows else text
    if any(len(t) <= 160 and (_GOES_ON.search(t) or any(int(p) < 100 for p in _PERCENT.findall(t))) for t in rest):
        return None
    return text[at]


@dataclass
class Awaited:
    how: str
    about: str  # as it is shown
    phone: bool = False
    then: str = ""  # what is to be done then, in the user's words
    who: str = ""
    words: str = ""
    hwnd: int = 0
    title: str = ""
    lines: list[str] = field(default_factory=list)
    known: set = field(default_factory=set)
    began: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: "w" + uuid.uuid4().hex[:8])
    moved: float = 0.0
    moves: int = 0
    percent: int | None = None
    happened: tuple | None = None  # while Triple was busy
    already: str | None = None  # it said so before it was watched (over_already)
    ran: bool = False  # it did not wait for a command when this began

    def look(self, now: float, source) -> tuple[str, list[dict]] | None:
        """(what to say, its buttons) when it happened."""
        if self.happened:
            return self.happened
        return self._notice(source) if self.how == "notice" else self._download(source) if self.how == "download" else self._window(now, source)

    def _notice(self, source):
        for n in source.notices() or []:
            if n.id in self.known or "Triple" in (n.app, n.title):
                continue
            self.known.add(n.id)
            if _bare(self.who) in _bare(f"{n.title} {n.app} {n.body}"):
                body = " ".join(n.body.split())
                return f"{n.title or n.app}에게서 왔어요" + (f": \"{body[:80]}{'…' if len(body) > 80 else ''}\"" if body else "."), [{"label": "열기", "say": f"{n.app} 열어줘"}]
        return None

    def _download(self, source):
        coming, whole = source.downloads()
        if coming:
            return None
        new = sorted(set(whole) - self.known)
        name = new[-1] if new else ""
        if not name:
            return "받던 것이 멈췄어요. 새로 생긴 파일은 없어요.", []
        return f"다 받았어요: {name[:60]}", [{"label": "열기", "do": "open", "path": str(Path(source.folder()) / name)}, {"label": "폴더 보기", "do": "open", "path": str(source.folder())}]

    def _window(self, now: float, source):
        got, show = source.window(self.hwnd), [{"label": "보기", "do": "show", "hwnd": self.hwnd}]
        if got is None:
            return (f"'{self.title[:40]}' 창이 닫혔어요.", []) if self.how in ("over", "change") else ("보고 있던 창이 닫혀서 그만 지켜볼게요.", [])
        title, lines = got
        if self.how != "over" and _core(title) != _core(self.title) or self.how == "over" and _core(self.title) and not (set(re.findall(r"\w{2,}", title)) & set(re.findall(r"\w{2,}", self.title))):
            return None  # another tab, another document in it: not what is waited for
        text, flows = [title, *lines], bool(getattr(source, "flows", False))
        new = [t for t in text if t not in self.known]
        if self.how == "gone":
            return (f"'{self.words}' 표시가 없어졌어요.", show) if lines and not any(_bare(self.words) in _bare(t) for t in text) else None
        if self.how == "wrong":
            hit = next((t for t in new if len(t) <= 200 and _WENT_WRONG.search(t) and not _NOT_YET.search(t)), None)
            return (f"문제가 생긴 것 같아요: \"{hit[:80]}\"", show) if hit else None
        if self.how == "show":
            hit = next((t for t in new if _bare(self.words) in _bare(t)), None)
            return (f"나왔어요: \"{hit[:80]}\"", show) if hit else None
        if self.how == "change":
            told = [t for t in new if re.search(r"\w", re.sub(r"[\d:./\s%]+|오전|오후|AM|PM", "", t))]
            return (f"바뀌었어요: \"{told[0][:80]}\"", show) if told else None
        for t in new:
            if len(t) <= 160 and _SAYS_OVER.search(t) and not _NOT_YET.search(t):
                return f"끝났어요: \"{t[:80]}\"", show
        if self.ran and flows and _ready(lines):  # the next command can be typed: whatever it was, it is over
            said = _last_run(lines)
            return "끝났어요" + (f": \"{said[-1][:80]}\"" if said else "."), show
        percents = [int(p) for t in text if len(t) <= 160 for p in _PERCENT.findall(t) if int(p) <= 100]
        if text == [self.title, *self.lines] and now - self.moved >= (STILL_S if self.moves else QUIET_S) and (there := over_already(title, lines, flows)) is not None:
            return "이미 끝난 것 같아요" + (f": \"{there[:80]}\"" if there else "."), show
        if text != [self.title, *self.lines]:
            had, self.percent = self.percent, (max(percents) if percents else None)
            self.title, self.lines, self.moved, self.moves = title, lines, now, self.moves + 1
            if had is not None and self.percent is None:
                return f"끝난 것 같아요: '{title[:40]}'에서 진행 표시가 없어졌어요.", show
        elif self.moves >= 3 and now - self.moved > STILL_S:
            return f"'{title[:40]}'이(가) 더는 바뀌지 않아요. 끝났거나 멈춘 것 같아요.", show
        return None


class Eyes:
    """What is looked at: a window's text, the notifications, the downloads folder."""

    def __init__(self) -> None:
        self.uia = None
        self.flows = False  # what was read last is one text from the top down, as in a command window

    def front(self) -> int:
        from .apps import front_window, is_own, visible_windows

        hwnd = front_window()
        if not hwnd or not is_own(hwnd):
            return hwnd
        import ctypes

        return next((h for h in visible_windows() if not is_own(h) and not ctypes.windll.user32.IsIconic(ctypes.c_void_p(h))), 0)  # from the top down

    def window(self, hwnd: int) -> tuple[str, list[str]] | None:
        import ctypes

        from .reading import lines_of, of_a_text
        from .uia import make_uia

        user32 = ctypes.windll.user32
        if not user32.IsWindow(ctypes.c_void_p(hwnd)) or not user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            return None
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(ctypes.c_void_p(hwnd), title, 512)
        self.uia = self.uia or make_uia()
        lines: list[str] = []
        self.flows = False
        if self.uia is not None:
            self.uia.target = hwnd
            try:
                found = self.uia.text_in_front(4000)
                self.flows = isinstance(found, str)
                lines = of_a_text(found) if self.flows else lines_of(found)
            except Exception:  # noqa: BLE001 - busy, or it tells nothing: its title then
                pass
        return title.value, lines[-1500:]

    def notices(self):
        from .lookout import windows_notices

        return windows_notices()

    def folder(self) -> Path:
        from .files import _known

        return _known("Downloads")

    def downloads(self) -> tuple[list[str], list[str]]:
        try:
            files = [p for p in self.folder().iterdir() if p.is_file()]
        except (OSError, AttributeError):
            return [], []
        return [p.name for p in files if p.suffix.lower() in _PARTS], [p.name for p in files if p.suffix.lower() not in _PARTS and not p.name.startswith((".", "~$"))]


def begin(want: dict, eyes) -> Awaited:
    one = _begin(want, eyes)
    one.then = want.get("then", "")
    if one.then:
        one.about = f"{one.about.removesuffix(' 알리기')} \"{one.then}\" 하기"
    return one


def _begin(want: dict, eyes) -> Awaited:
    """Starts to look; ValueError with what to tell the user when there is nothing to look at."""
    if want["do"] == "download":
        coming, whole = eyes.downloads()
        if not coming:
            raise ValueError("지금 받고 있는 파일이 보이지 않아요.")
        return Awaited("download", "다운로드 끝나면 알리기", want["phone"], known=set(whole))
    if want["do"] == "notice":
        here = eyes.notices()
        if here is None:
            raise ValueError("Windows가 알림을 보여주지 않아서 알 수 없어요. 비서 화면의 '설정 열기'에서 알림 액세스를 허용해 주세요.")
        return Awaited("notice", f"{want['who'] + ' ' if want['who'] else ''}{want['what']} 오면 알리기", want["phone"], who=want["who"], known={n.id for n in here})
    hwnd = eyes.front()
    got = eyes.window(hwnd) if hwnd else None
    if got is None:
        raise ValueError("지켜볼 창이 없어요. 창을 앞에 두고 다시 말해 주세요.")
    title, lines = got
    how, there = want["do"], any(_bare(want["words"]) in _bare(t) for t in (title, *lines)) if want["words"] else False
    if how == "show?":  # said without quotes: what is there already is to change
        how = "change" if there else "show"
    if how == "gone" and not there:
        raise ValueError(f"'{want['words']}'은(는) 지금 화면에 안 보여요.")
    if how == "show" and there:
        raise ValueError(f"'{want['words']}'은(는) 이미 화면에 있어요.")
    what = _when(how, want["words"])
    one = Awaited(how, f"'{title[:30]}' {what} 알리기", want["phone"], words=want["words"], hwnd=hwnd, title=title, lines=lines, known={title, *lines}, moved=time.time())
    if want["do"] == "over":
        percents = [int(p) for t in (title, *lines) if len(t) <= 160 for p in _PERCENT.findall(t) if int(p) <= 100]
        one.percent = max(percents) if percents else None
        flows = bool(getattr(eyes, "flows", False))
        one.already, one.ran = over_already(title, lines, flows), not _ready(lines)
    return one


def _when(how: str, words: str) -> str:
    return {"over": "끝나면", "change": "바뀌면", "show": f"'{words}' 나오면", "gone": f"'{words}' 없어지면", "wrong": "문제가 생기면"}[how]


def told(one: Awaited) -> str:
    """The answer to the user, who sees from it what is watched."""
    after = f"\"{one.then}\" 할게요." if one.then else f"{'폰으로 ' if one.phone else ''}알려 드릴게요."
    if one.how in ("download", "notice"):
        what = one.about.removesuffix(" 알리기").split(' "')[0]
        return f"네, {what} {after}"
    if one.already is not None:
        there = f"창에는 이미 \"{one.already[:60]}\"라고 나와 있어요" if one.already else "창은 이미 끝난 것 같아요"
        return f"'{one.title[:30]}' {there}. 잠깐 더 보고 {after}"
    return f"네, '{one.title[:30]}' 창을 지켜보다가 {_when(one.how, one.words)} {after}"
