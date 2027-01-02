"""What Triple's own window does at once, without Claude.

An answer from Claude takes seconds, the work itself a fraction of one. So a simple sentence ("메모장 열어줘") is done
here (triple.reflex), and a task Claude has done once can be kept: the steps it took, by name, done again the next time
the same words come. Nothing here asks the user: a press that pays, deletes or sends goes to Claude, with its card.
"""

from __future__ import annotations

import copy
import json
import re

from .memory import looks_secret
from .overlay import BaseOverlay
from .safety import final_press, is_an_answer, normalize_combo

# Tools that mean the same the next time: they name what they act on. A point on the screen does not.
SAME_AGAIN = {"open_app": ("name",), "press_element": ("text",), "type_into": ("field", "text"), "type_text": ("text",),
              "press_key": ("keys",), "open_shortcut": ("name",), "use_window": ("title",), "wait_until": ("text",),
              "wait": (), "open_folder": ("name",), "search_web": ("site", "words"), "set_volume": ("percent",),
              "phone_do": ("steps",)}  # on the phone, one step at a time and only by name
ONLY_LOOKS = {"screenshot", "show_step", "zoom", "list_elements", "read_page", "find_element", "note_task", "show_status", "task_steps", "what_went_out",
               "recent_changes", "plan", "wait_for_change", "recall", "speak", "list_skills", "past_tasks", "phone_screen"}
_FAILED = ("Blocked", "Error", "The user", "Dry run", "Guide mode", "Stopped", "Background mode", "No ", "More than one",
           "Accessibility", "That is a password")
# These want an answer, not only the doing.
_ASKS = re.compile(r"\?|뭐|무엇|무슨|어때|언제|어디|누구|왜|얼마|몇|알려|설명|요약|정리해서 말|읽어|찾아|비교|확인|봐줘|보여|추천|골라")
MOST_STEPS = 20
_ONE_THING = re.compile(r"(열어|켜|꺼|닫아|내려|올려|눌러|클릭해|저장해|입력해|적어|써|줄여|키워|틀어|검색해|기억해|실행해|옮겨|바꿔|복사해)"
                        r"\s*(줘|줘요|주세요|봐|요)?$")
_CAREFUL = re.compile(r"보내|전송|결제|구매|주문|삭제|지워|지우|설치|게시|올려|제출|송금|이체|탈퇴|초기화|예약|전부|모두|정리")
_JOINED = re.compile(r"\S(?:고|서|면|다음|뒤에)\s|그리고|하고\s|각각|마다")
_ON_THE_SCREEN = re.compile(r"화면|여기|이거|이걸|눌러|클릭|버튼|창(?:을|이|에|\s|$)|검색창|입력해|스크롤|선택해|메뉴|페이지|채워|빈칸|신청서|양식|체크해|탭")


def is_one_easy_thing(text: str) -> bool:
    """One short everyday command that names its thing: a small, quick model does it as well (tried on twelve)."""
    text = text.strip().rstrip(".!~ ")
    return " " in text and len(text) <= 30 and bool(_ONE_THING.search(text)) and not _CAREFUL.search(text) and not _JOINED.search(text)


# What takes more than pressing and filling in: programs with a canvas, code, files, texts to be made up.
_HARDER = re.compile(r"피그마|캔바|포토샵|디자인|코드|코딩|프로그램 짜|vs\s?code|엑셀|워드|한글\s?(?:파일|문서)|파워포인트|\bppt\b|슬라이드|보고서|문서|"
                     r"파일|폴더|표(?:를|에|로)|편지|글을|초안|요약|번역|분석|비교|계획|모두|전부|각각|마다", re.I)


def is_a_screen_task(text: str) -> bool:
    """A short task on the screen as it is: Sonnet did twelve such tasks as well as Opus did, and began a third sooner."""
    text = text.strip()
    return len(text) <= 120 and "\n" not in text and wants_the_screen(text) and not _HARDER.search(text) and not _CAREFUL.search(text)


def wants_the_screen(text: str) -> bool:
    """Whether Claude would look first: then the picture goes along, and it can act at once."""
    return bool(_ON_THE_SCREEN.search(text))


_OF_A_FORM = re.compile(r"편지|메일|답장|댓글|장바구니|담아|채우|채워|로그인|가입|양식|이름|전화번호|주소|생년월일|동의|고르|골라|표(?:에|를|의|에서)\s")


def may_need_the_screen(text: str) -> bool:
    """Fields and buttons are spoken of, though not the screen: nearly always it is the page in front."""
    return wants_the_screen(text) or bool(_OF_A_FORM.search(text))


_WHAT_IT_SAYS = re.compile(r"요약|번역|정리해|설명|읽어|무슨\s?(?:내용|말|뜻|얘기|이야기)|뭐라(?:고|는)|핵심|줄거리|(?:한|두|세|몇)\s?줄(?:로|만)|summar|translat|explain", re.I)
_THIS_ONE = re.compile(r"(?:이|요|여기|지금|현재|보고\s?있는|열려\s?있는|방금\s?연)\s*(?:웹\s?)?(?:페이지|글|기사|뉴스|문서|메일|이메일|사이트|내용|블로그|논문|댓글|후기|리뷰|표|화면|창)|화면|여기|^이거|this\s+(?:page|article|mail|email|text|document)", re.I)
_ELSEWHERE = re.compile(r"\.\w{2,4}(?:\s|$)|파일|폴더|드래그|선택한|복사한|클립보드|사진|그림|이미지|영상|열어|들어가|검색")


def asks_what_it_says(text: str) -> bool:
    """"이 페이지 요약해줘": about what is written in front, all of it, not about where to press."""
    return bool(_WHAT_IT_SAYS.search(text) and _THIS_ONE.search(text)) and not _ELSEWHERE.search(text)


def plain_words(text: str) -> str:
    """The page's own '배운 일 "보고" 해줘' as the user would say it."""
    named = re.fullmatch(r"배운 일 \"(.+)\" 해줘", text.strip())
    return f"{named.group(1)} 해줘" if named else text


_TO_SAVE = re.compile(r"저장\s*(?:안|하지)|don.?t\s*save", re.I)


def _name(tool: str) -> str:
    return tool.rsplit("__", 1)[-1]


_NEVER_BY_ITSELF = ({"delete"}, {"shift", "delete"}, {"ctrl", "enter"}, {"ctrl", "d"})


def _by_name(step: dict) -> bool:
    """Would this step on the phone find the same thing again?"""
    named = [step[k] for k in ("press", "into") if k in step]
    return not {"tap", "swipe"} & set(step) and all(isinstance(n, str) and n.strip() and not n.strip().isdigit() for n in named) and ("type" not in step or "into" in step)


def _final_step(tool: str, given: dict) -> bool:
    if tool == "phone_do":
        return any(_final_step("press_element", {"text": s["press"]}) for s in given.get("steps", []) if "press" in s) or any(s.get("enter") for s in given.get("steps", []))
    if tool == "press_element":
        name = str(given.get("text"))
        return bool(final_press(name)) or is_an_answer(name) and name.strip().casefold() not in _MAY_BE_ANYTHING
    return tool == "press_key" and normalize_combo(str(given.get("keys"))) in _NEVER_BY_ITSELF


_MAY_BE_ANYTHING = {"확인", "계속", "ok", "continue"}  # mostly harmless; where they were not, the user was asked


def pays_sends_or_deletes(steps: list[dict]) -> bool:
    return any(_final_step(str(s.get("tool")), s.get("given") or {}) for s in steps)


WAS_ASKED = "(the user was asked)"  # triple.direct says so


def steps_to_keep(request: str, calls: list[tuple[str, dict, bool | None, str]]) -> list[dict]:
    """The steps of a task Claude just did that can be done again without it, [] when it is not that kind of task.
    `calls`: (tool, what it was given, whether it went well (None: not known), its answer)."""
    if _ASKS.search(request) or looks_secret(request):
        return []
    steps: list[dict] = []
    for tool, given, ok, said in calls:
        tool = _name(tool)
        if tool in ONLY_LOOKS:
            continue
        failed = ok is not True or said.startswith(_FAILED)
        if WAS_ASKED in said:
            return []  # it sent, paid or deleted: that is asked for each time
        if tool == "do_steps":
            if failed or "were not done" in said or not isinstance(given.get("steps"), list) \
                    or any(isinstance(s, dict) and "or" in s for s in given["steps"]):  # which of the two is not certain
                return []
            parts = [({k: v for k, v in s.items() if k not in ("action", "expect")}, str(s.get("action")))
                     for s in given["steps"] if isinstance(s, dict)]
        elif tool == "phone_do":
            its = given.get("steps")
            if failed or "were not done" in said or re.search(r"^\d+\. (?:Error|Blocked|The user|No |More than one|Stopped)", said, re.M) or not isinstance(its, list) \
                    or not all(isinstance(s, dict) and _by_name(s) for s in its):
                return []
            parts = [({"steps": [s]}, tool) for s in its]
        elif tool not in SAME_AGAIN:
            return []
        elif failed:
            continue  # Claude found another way after it
        else:
            parts = [(dict(given), tool)]
        for what, name in parts:
            if name == "wait_for_change":
                continue
            if name == "press_element" and _TO_SAVE.search(str(what.get("text"))):
                return []  # whether to save is asked each time
            if _final_step(name, what):
                return []  # it pays, sends or deletes, whatever the words of the request were
            need = SAME_AGAIN.get(name)
            if need is None or any(not str(what.get(k, "")).strip() for k in need) or looks_secret(json.dumps(
                    what, ensure_ascii=False)):
                return []
            steps.append({"action": "tool", "tool": name, "given": what})
    doing = [s for s in steps if s["tool"] not in ("wait", "wait_until", "use_window")]
    return steps if doing and len(steps) <= MOST_STEPS else []


def with_programs(steps: list[dict], rows: list[dict]) -> list[dict]:
    """Words and keys that Claude sent to whatever was in front get the name of that program from the record of steps (triple.steps), so that
    they go nowhere else when the task is done again. As they were when the record does not fit."""
    to_front = [s for s in steps if s.get("tool") in ("type_text", "press_key")]
    did = [r for r in rows if r.get("action") in ("type_text", "press_key") and r.get("ok")][-len(to_front):] if to_front else []
    if [r["action"] for r in did] != [s["tool"] for s in to_front]:
        return steps
    app = {id(s): str(r.get("app") or "").casefold() for s, r in zip(to_front, did)}
    return [{**s, "app": app[id(s)]} if app.get(id(s)) and not _to_windows(s) else s for s in steps]


def _to_windows(step: dict) -> bool:
    from .learn import _anywhere

    return step["tool"] == "press_key" and _anywhere(str(step["given"].get("keys", "")))


def pressed_instead(calls: list[tuple[str, dict, bool | None, str]], step: int, rest: list[dict]) -> str:
    """The name of the one button Claude pressed where step `step` of a learned task was stuck, "" when what it did
    was more or other than that. `rest`: the steps after it, which Claude ran or did the same way."""
    did: list[tuple[str, dict, str]] = []
    for tool, given, ok, said in calls:
        tool = _name(tool)
        if tool in ONLY_LOOKS:
            continue
        if ok is not True:
            return ""
        if tool == "do_steps":
            lines = re.findall(r"^\d+\. \w+: .*$", said, re.M)
            parts = given.get("steps")
            if "were not done" in said or not isinstance(parts, list) or len(lines) != len(parts) or any("or" in p for p in parts):
                return ""
            did += [(str(p.get("action")), {k: v for k, v in p.items() if k not in ("action", "expect")}, line.split(": ", 1)[1])
                    for p, line in zip(parts, lines)]
        else:
            did.append((tool, given, said))
    did = [d for d in did if d[0] not in ("wait", "wait_for_change") and not d[2].startswith(("No ", "More than one"))]
    pressed = re.match(r"pressed (.+) \(\w+\)", did[0][2]) if did and did[0][0] == "press_element" else None
    if pressed is None or any(d[2].startswith(_FAILED) for d in did):
        return ""
    after = did[1:]
    ran = len(after) == 1 and after[0][0] == "run_skill" and after[0][1].get("start") == step + 1 and "\ndone:" in after[0][2]
    same = [(d[0], d[1]) for d in after] == [(s.get("tool"), s.get("given")) for s in rest]
    name = pressed.group(1)
    return name if (ran or same) and not _TO_SAVE.search(name) and not looks_secret(name) else ""


# What follows a word in Korean changes with its last letter: 우유를, 계란을.
_PARTICLES = ("이라고|라고", "을|를", "으로|로", "이랑|랑", "과|와", "은|는", "이|가")
# A new word that carries more than itself ("우유 적고 메일도 ...") or points at something is Claude's to understand.
_MORE = re.compile(r"\S(?:고|서|면|다음|뒤에)\s|그리고|하고\s|그거|이거|저거|아까|방금|어제|오늘|내일|\n"
                   # something to be written, not the words to type: "생일 축하 편지 적어줘"
                   r"|(?:편지|글|시|소설|목록|리스트|내용|메일|이메일|문장|인사말|보고서|요약|일기|코드|표|답장|소개|계획|아이디어)\s*$")


def typed_in(step: dict) -> tuple[dict, str] | None:
    """(the part of the step, its key) where the words stand that Triple types or searches for, on the PC or the phone."""
    given = step.get("given")
    if step.get("action") != "tool" or not isinstance(given, dict):
        return None
    if step["tool"] == "phone_do":
        given = given["steps"][0]
    key = {"type_text": "text", "type_into": "text", "search_web": "words", "phone_do": "search" if "search" in given else "type"}.get(step["tool"])
    return (given, key) if key and isinstance(given.get(key), str) else None


def same_with_other_words(before: list[dict], request: str, steps: list[dict]) -> tuple[str, list[dict], dict[str, str]] | None:
    """Was a request like this done the same way before, but for the words typed? "장보기에 우유 적어줘", then "장보기에 계란 적어줘": (what was said then,
    its steps with places for the words, the words then). `before`: [{"said", "steps"}], the oldest first."""
    from .learn import fill

    for row in reversed(before):
        then = row.get("steps") or []
        if row.get("said") == request or [s.get("tool") for s in then] != [s.get("tool") for s in steps]:
            continue
        open_, blanks = blanks_in(row["said"], then)
        values = words_for(row["said"], blanks, request) if blanks else None
        if values and values != blanks and fill({"steps": open_, "blanks": blanks}, values) == steps:
            return row["said"], open_, blanks
    return None


def blanks_in(request: str, steps: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """The words of the request that Triple typed as they stand may be others the next time:
    "장보기에 우유 적어줘" also does "장보기에 계란 적어줘". (the steps with places for them, {place: the word then})"""
    blanks: dict[str, str] = {}
    out = copy.deepcopy(steps)
    for s in out:
        place = typed_in(s)
        if place is None:
            continue
        part, key = place
        word = part[key].strip()
        elsewhere = any(word in str(o["given"]) for o in steps if o["given"] != s["given"] or o["tool"] != s["tool"])
        if len(blanks) >= 2 or elsewhere or not word or re.search(r"[{}\n]", word) or word in blanks.values() \
                or len(re.findall(rf"(?<!\S)[\"'“‘]?{re.escape(word)}", request)) != 1 or request.count(word) != 1:
            continue
        name = "쓸 말" if not blanks else "쓸 말 2"
        blanks[name] = word
        part[key] = part[key].replace(word, "{" + name + "}")
    return out, blanks


def words_for(said: str, blanks: dict[str, str], text: str) -> dict[str, str] | None:
    """What stands in the blanks when `text` is the kept sentence with other words, else None."""
    def plain(s: str) -> str:
        return " ".join(s.split()).strip(".!?~ ")

    places = sorted(blanks.items(), key=lambda kv: said.find(kv[1]))
    pattern, rest = "", plain(said)
    for i, (_, word) in enumerate(places):
        before, found, rest = rest.partition(word)
        if not found:
            return None
        pattern += re.escape(before) + f"(?P<w{i}>\\S(?:.{{0,60}}?\\S)?)"
        if i == len(places) - 1:
            rest = re.sub(r"^((?:을|를)?)\s+좀(?=\s)", r"\1", rest)
        particle = next((p for p in _PARTICLES if re.match(rf"(?:{p})(?:\s|$)", rest)), None)
        if particle:
            rest = re.sub(rf"^(?:{particle})", "", rest)
            pattern += f"(?:{particle})"
        pattern += r"(?:\s+좀(?=\s))?"  # "계란 좀 적어줘": it softens the asking, it is not to be typed
    hit = re.fullmatch(pattern + re.escape(rest), plain(text))
    if hit is None:
        return None
    values = {name: hit[f"w{i}"] for i, (name, _) in enumerate(places)}
    if any(v != blanks[k] and v == "좀" or v != blanks[k] and (_MORE.search(v + " ") or looks_secret(v)) for k, v in values.items()):
        return None
    return values


# The task is over with these steps ------------------------------------------------------------------------
TOLD = "(Done. The user has been told your say_after, and your turn is over.)"
TOLD_STILL = "(Done, and nothing changed on the screen. The user has been told both, and your turn is over.)"
STILL = "화면에 달라진 것은 보이지 않았어요."
SAY_AFTER = """
say_after: when this finishes the whole request, the short sentence you would end with, in the user's language
(e.g. "신청서 세 칸을 적었어요. 제출은 누르지 않았어요."). When it went as it should the user gets it at once and your
turn is over; otherwise you see the screen as usual and go on. Say only what was done ("저장 버튼을 눌렀어요"), not what
came of it, unless the last step has an "expect" that shows it. After a click by its point or a key an "expect" is
needed. Leave say_after out when the user wants something read, found or checked, or when more may be left to do."""
# After these the answer itself says that it is done; after any other last step only its "expect" does.
_SURE_BY_ITSELF = {"type_into": "typed into", "press_element": "pressed", "set_volume": "the volume is",
                   "open_app": "opened", "open_folder": "opened"}
_BY_POINT = {"click", "drag", "move", "scroll", "type_text", "press_key", "press_number"}
_TROUBLE = re.compile(r"오류|실패|경고|다시 시도|재시도|취소|확인|필수|입력해|입력하세요|선택해|선택하세요|로그인|비밀번호|올바르|"
                      r"할 수 없|하지 못|않습니다|error|fail|retry|try again|cancel|warning|\bok\b|required|invalid|"
                      r"sign in|log in|can.?t|cannot|unable", re.I)


def surely_done(raw: str, count: int, new: set[str], came_up: bool, led_there: bool = False) -> bool:
    """May the turn end here, without Claude looking at the screen? `raw`: the answer of do_steps with `count` steps,
    `new`: the words in the window that were not there before, `came_up`: the last step's "expect" was not there before
    and is now, `led_there`: what the last step names was not there before (so a click by its point before it was right).
    A question or a complaint that came up is Claude's to read."""
    said = re.findall(r"^\d+\. (\w+): (.*)$", raw, re.M)
    if not said or len(said) != count or any(w in raw for w in ("were not done", "Error", "Instead:")) \
            or any(s.startswith((*_FAILED, "started")) for _, s in said):
        return False
    name, answer = said[-1]
    if not came_up and (not answer.startswith(_SURE_BY_ITSELF.get(name, "\0")) or any(n in _BY_POINT for n, _ in said) and not led_there):
        return False
    return name in ("set_volume", "open_app", "open_folder") or not any(_TROUBLE.search(w) for w in new)


def last_words(answer: str, say: str) -> str:
    """What to tell the user now that Claude's turn ended with this tool, "" when it goes on."""
    say = say.strip()
    still = answer.endswith(TOLD_STILL)
    return (f"{say} {STILL}" if still else say) if say and (still or answer.endswith(TOLD)) else ""


class NoCards(BaseOverlay):
    """Shows nothing (Claude's tools have the bar) and answers no question: what needs one is Claude's."""

    interactive = False

    def __init__(self) -> None:
        self.asked = False

    def status(self, text: str) -> None: ...

    def confirm(self, *args, **kwargs) -> bool:
        self.asked = True
        return False


class Hands:
    def __init__(self, reflex, overlay: NoCards) -> None:
        self._reflex, self._overlay = reflex, overlay

    def knows(self, text: str, goes_on: bool) -> bool:
        """Can this whole sentence be done here? In a talk that goes on, one bare word ("올려줘") is Claude's:
        it knows what the talk is about."""
        if goes_on and " " not in text.strip():
            return False
        return self._reflex.plan(plain_words(text)) is not None

    def do(self, text: str) -> str | None:
        """As triple.reflex: what was done, a Handoff for Claude, or None when nothing happened."""
        from .reflex import Handoff

        self._overlay.asked = False
        self._reflex.direct.rt.guard.reset()  # the Enter that sent this is not the user taking over
        done = self._reflex(plain_words(text))
        if self._overlay.asked and not isinstance(done, Handoff):
            return Handoff(f"{text}\n(Triple did what it could and stopped before a step that needs the user's OK: "
                           f"{done}. Look at the screen and do only what is left; the card will ask.)")
        return done

    def words(self) -> list[str] | None:
        """Every name in the window in front, None when that is not known."""
        found = self._reflex.direct.words_in_front()
        return None if found is None else sorted(found)

    def step(self, step: dict) -> str:
        """One step of Claude's do_steps, as its own tool would do it, but nothing that needs the user's OK."""
        self._overlay.asked = False
        return re.sub(r"^1\. \w+: ", "", self._reflex.direct.do_steps([step]))

    def open_there(self, name: str) -> str:
        """An app on the phone, before Claude has written what comes after it. Only when there is no question which phone."""
        self._reflex._on_the_phone("")
        there = self._reflex.there
        return there.one({"open": name}) if len(there.phones.all()) == 1 else ""

    def undo(self) -> str:
        """The last step done here, taken back when that can be done."""
        self._reflex.direct.rt.guard.reset()
        return self._reflex.direct.undo_last()

    @property
    def one_monitor(self) -> bool:
        try:
            from .screen import list_monitors

            return len(list_monitors()) == 1
        except Exception:  # noqa: BLE001 - not known
            return False

    @property
    def can_undo(self) -> bool:
        return self._reflex.direct._undo is not None

    def look(self) -> bytes:
        """The screen now as a JPEG, as Claude's own screenshot shows it (passwords covered)."""
        import io

        from .screen import Screen

        direct, out = self._reflex.direct, io.BytesIO()
        direct.fit_the_screen()  # what is pressed next goes by this picture
        screen = Screen(long_edge=direct.cfg.screenshot_long_edge, monitor_index=direct.cfg.monitor)
        try:  # a capture belongs to the thread that made it
            img = direct._private(screen.screenshot(), screen.geometry)
        finally:
            screen.close()
        img.convert("RGB").save(out, format="JPEG", quality=direct.cfg.jpeg_quality)
        return out.getvalue()

    def names(self) -> str:
        """The buttons and fields of the window in front, a line each, "" when there are none."""
        return self._reflex.direct.names_in_front()

    def text(self) -> str:
        """All that is written there, for a request about it."""
        return self._reflex.direct.text_ahead()

    def close(self) -> None:
        self._reflex.direct.close()


def make_hands(cfg, mode_file) -> Hands | None:
    """For the mode 실제 조작 only: Triple's window asks for nothing in the preview."""
    import sys

    if sys.platform != "win32":
        return None
    from .config import fastest
    from .direct import DirectTools, build_default_runtime
    from .reflex import Reflex

    overlay = NoCards()

    def runtime(c):
        rt = build_default_runtime(c.with_overrides(overlay=False))
        rt.overlay = overlay
        return rt

    direct = DirectTools(fastest(cfg).with_overrides(live=True), runtime, mode_file=mode_file)
    direct._usual_speed = cfg.mouse_speed
    direct.follow_monitors = False
    direct.own_mode = True  # asked for nothing in the preview
    w, h = direct.rt.screen.geometry.shot_size
    direct.apps.load()
    return Hands(Reflex(direct, (w / 2, h / 2)), overlay)
