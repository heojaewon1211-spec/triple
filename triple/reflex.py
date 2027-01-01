"""Reflexes: simple spoken commands done at once on this PC, without Claude.

"메모장 열어줘", "저장 버튼 눌러줘", "크롬 열고 새 탭 열어줘", a learned task by its name. The whole sentence has to be
understood; one unclear word and all of it goes to Claude, as it was. Everything runs through DirectTools,
so the preview, the safety gate, the card before paying or deleting, Esc Esc and the pause all apply.
"""

from __future__ import annotations

import re
import time
from typing import Callable

from . import everyday, pdfs, pictures, rows, switches, trash
from .direct import STOPPED, exe_of
from .hands import _TO_SAVE
from .plain import KEY, for_the_page, named_key, plain, without_call
from .safety import BROWSERS
from .sentences import before_said, button_name
from .instant import (ON_THE_PHONE, _squash, close_in, find_shortcut, folder_in, forbids, in_browser, match_instant, music_in, out_there, search_in,
                      there_first, volume_in, window_in)

_FAILED = ("Blocked", "The user declined", "The user did not", "Error", "No ", "More than one", "Guide mode", "Background mode", "Accessibility",
           "That is a password")


_LEARNED = "배운 작업: "
_ANSWERS = {"예", "네", "아니요", "아니오", "확인", "취소", "저장", "저장하기", "yes", "no", "ok", "cancel", "save"}


class _Left(str):
    """The part of a sentence that is Claude's, after what was done here."""


class Handoff(str):
    """Not finished here: what Claude should be told instead of the sentence itself."""

    note: str = ""  # the part of it the user did not say
    learned: tuple[str, int] | None = None  # the learned task and its step whose button was not found


_SEARCH_FIRST = re.compile(r"^(?P<first>\S.{0,80}?\S\s*검색)\s*(?:하고(?:\s?나서)?|해서|한\s?(?:다음|뒤|후)에?)[,\s]+(?P<rest>\S.*)$", re.S)
_PLAYED = re.compile(r"^(?P<where>유튜브|네이버)\s*에서\s+(?P<what>\S.{0,60}?)(?:을|를)?\s*(?:틀어|재생해|들려)\s?(?:줘요?|주세요|봐)$")
_A_SEARCH = re.compile(r"^(?P<what>\S.{0,59}?)(?:을|를)?\s*(?:좀\s*)?검색\s?해\s?(?:줘요|줘|주세요|봐)?$")
_ASKS = re.compile(r"(?:줘요?|주세요|줄래|봐|봐줘)$")
# "크롬 켜고 끄는 방법 알려줘" asks how; "크롬 열고 싶어" is no order.
_NOT_TO_DO = re.compile(r"^(?:싶|있|보니|나니|나면|보면)|(?:방법|법|이유|차이|뜻|단축키)(?:을|를|이|은|는|도)?\s*(?:좀\s*)?(?:알려|설명|가르쳐|말해|찾아)|어떻게|왜\s|하는\s?거\s*(?:알려|가르쳐)")
_SEARCH_THERE = re.compile(r"^(?P<where>\S.{0,19}?)\s*(?:을|를|에|으로|로)?\s*(?:들어가서|들어가고|가서|열고|열어서|켜고|켜서|접속해서|실행하고|실행해서|에서)\s+(?P<what>\S.{0,59}?)(?:을|를)?\s*검색\s?해?\s?(?:줘요|줘|주세요|봐)?$")
# One piece of a sentence that goes on ("메모장 열고", "저장 누르고"), then the last one ("... 눌러줘").
_JOIN = re.compile(r"(들어가서|들어가고|띄우고|띄워서|열고|열어서|켜고|켜서|실행하고|실행해서|누르고|눌러서|클릭하고|클릭해서|쓰고|입력하고|적고|선택하고|선택해서|복사하고|내리고|올리고)"
                   r"(?:\s*나서)?[\s,.]+")
_ENDS = {"들어가서": "열어줘", "들어가고": "열어줘", "띄우고": "열어줘", "띄워서": "열어줘", "열고": "열어줘", "열어서": "열어줘", "켜고": "켜줘", "켜서": "켜줘", "실행하고": "실행해줘", "실행해서": "실행해줘",
         "누르고": "눌러줘", "눌러서": "눌러줘", "클릭하고": "눌러줘", "클릭해서": "눌러줘", "쓰고": "써줘", "입력하고": "써줘",
         "적고": "써줘", "선택하고": "선택해줘", "선택해서": "선택해줘", "복사하고": "복사해줘", "내리고": "내려줘", "올리고": "올려줘"}
_WHAT_IS_MARKED = re.compile(r"^(?:이거|이것|이\s?글|이\s?부분|선택한\s?(?:거|것|글|부분|내용)|드래그한\s?(?:거|것|글|부분|내용))(?:을|를)?\s*(?:좀\s*)?(?:복사해|카피해)\s*(?:줘요|줘|주세요|봐)?$")
_PRESS = re.compile(r"^(.{1,40}?)\s*(?:버튼|메뉴|링크|탭)?\s*(?:을|를|좀)?\s*(?:눌러|클릭해)\s*(?:줘요|줘|주세요|요)?$")
_TYPE = re.compile(r"^(.{1,200})라고\s*(?:써|입력해|적어|타이핑해|쳐)\s*(?:줘요|줘|주세요|요)?$")
_QUOTED = re.compile(r"^[\"'“‘](.+)[\"'”’](?:이)?$")
_WHOLE_QUOTE = re.compile(r"^[\"'“‘][^\"'”’]+[\"'”’](?:이)?라고\s*\S+(?:\s*\S+)?$")
_SKILL = re.compile(r"(?:을|를|좀)?(?:다시)?(?:해줘요|해줘|해주세요|해|실행해줘|돌려줘|시작해줘)$")
# "그거 눌러줘" needs eyes; "엄마에게 간다라고 써줘" needs more than typing.
_POINTING = re.compile(r"그거|이거|저거|그걸|이걸|저걸|여기|저기|거기|번째|아까|방금|뭐|무엇|아무|전부|모두|(?:^|\s)다\s")
_TO_SOMEONE = re.compile(r"(에게|한테|께|에다가?|에|에서|으로)\s")


def _said_text(raw: str) -> str | None:
    """What to type in "안녕하세요라고 써줘". "고양이라고" may be 고양 or 고양이: not certain, so not here."""
    quoted = _QUOTED.match(raw.strip())
    if quoted:
        return quoted.group(1)
    text = raw.strip()
    if not text or _TO_SOMEONE.search(text) or _POINTING.search(text + " ") \
            or re.search(r"\S고\s", text):  # "... 닫고 ...": another command may be in there
        return None
    return before_said(text)


def _with_what_came(label: str, result: str) -> str:
    """The step with what the user cannot see by themselves: where the picture is, which files are back."""
    kind, _, rest = result.partition(" ")
    if kind == "saved":
        path, _, also = rest.partition(";")
        folder, name = re.split(r"[\\/]", path)[-2:]
        return f"{label}: {folder} 폴더의 ‘{name}’" + (" (바로 붙여넣을 수 있어요)" if also else "")
    if result.startswith("started ") and " not come" in result:
        return f"{label}: 시작했는데 창은 아직 안 떴어요"
    if result.startswith("put back "):
        names = [re.split(r"[\\/]", p)[-1] for p in result.partition(": ")[2].split("; ")]
        count = int(result.split()[2].rstrip(":"))
        return "되돌렸어요: " + ", ".join(names[:3]) + (f" 외 {count - 3}개" if count > 3 else "")
    return label


class Reflex:
    def __init__(self, direct, center: tuple[float, float], skills: Callable[[], object] | None = None) -> None:
        self.direct, self.center = direct, center
        self._skills = skills
        self.there = None  # the user's phone (triple.phonehands)

    def _kept(self, piece: str) -> tuple[str, dict] | None:
        """A task kept from Claude (triple.hands) that these words start, and what stands in its blanks now."""
        from .hands import words_for

        try:
            known = [s for s in self._all_skills() if s.get("said")]
        except Exception:  # noqa: BLE001
            return None
        for s in reversed(known):  # the newest first
            if s.get("blanks"):
                values = words_for(s["said"], s["blanks"], piece)
                if values is not None:
                    return s["name"], values
            elif _squash(s["said"]) == _squash(piece):
                return s["name"], {}
        return None

    def _all_skills(self) -> list[dict]:
        if self._skills is None:
            from .learn import Skills

            self._skills = Skills
        return self._skills().all()

    def _skill_named(self, piece: str) -> str | None:
        try:
            names = [s["name"] for s in self._all_skills() if not s.get("blanks")]  # a blank: Claude asks
        except Exception:  # noqa: BLE001 - nothing learned that can be read
            return None
        said = _squash(piece)
        bare = _SKILL.sub("", said)
        hits = [n for n in names if _squash(n) in (said, bare)]
        return hits[0] if len(hits) == 1 and bare != said else None

    def _one(self, piece: str) -> tuple[str, Callable[[], str]] | None:
        """(what the user sees, the action) for one piece, else None."""
        d = self.direct
        if forbids(piece):
            return None
        each = rows.asked(piece, [s["name"] for s in self._all_skills() if s.get("blanks")]) if ".xls" in piece or ".csv" in piece or ".tsv" in piece else None
        if each is not None:
            return f"명단 줄마다: {each[0]}", lambda: d.run_rows(*each, most_s=float("inf"))
        kept = self._kept(piece)
        if kept is not None:
            name, values = kept
            return _LEARNED + name, lambda: d.run_skill(name, 1, values) if values else d.run_skill(name)
        skill = self._skill_named(piece)  # the user's own names first
        if skill is not None:
            return _LEARNED + skill, lambda: d.run_skill(skill)
        key = piece if piece.startswith(KEY) else named_key(piece)
        if key:  # "컨트롤 에스 눌러줘": no button of that name
            keys, times = key.removeprefix(KEY).rsplit(" ", 1)
            return f"{keys} 누름", lambda: self._key(keys, int(times))
        site = find_shortcut(piece, d.cfg.shortcuts)
        if site is not None:
            return f"{site} 열기", lambda: d.open_shortcut(site)
        browser, inside = in_browser(piece)  # "크롬에서 유튜브 열어줘"
        there = find_shortcut(inside, d.cfg.shortcuts) if browser else None
        if there is not None:
            return f"{browser}에서 {there} 열기", lambda: d.open_shortcut(there, browser)
        hit = match_instant(piece)
        if hit is not None:
            action, params, label = hit
            if action == "scroll":
                return label, lambda: self._scroll(params["direction"])
            if params.get("only") == "browser" and exe_of(d._front_app()) not in BROWSERS:
                return None  # ctrl+d deletes in Explorer
            if params["keys"] == "ctrl+s" and exe_of(getattr(d, "_front_app", str)()) in BROWSERS:
                there = self._on_page("저장해줘")  # the page's own button; the key would save the page as a file
                if there:
                    return there[0]
            return label, lambda: self._key(params["keys"], params.get("repeat", 1))
        now = self._everyday(piece)
        if now is not None:
            return now
        close = close_in(piece)
        if close is not None:
            return f"{close or '창'} 닫기", lambda: d.close_program(close)
        app = d.apps.asked(re.sub(r"\s*(?:에|으로|로)?\s*(?:들어가|접속해|이동해|띄워|틀어)\s?(?:줘요|줘|주세요|봐)?$", " 열어줘", piece))
        if app is not None:
            there = self._on_page(f"{app[0]} 눌러줘") if app[1].startswith("ms-settings:") and "윈도우" not in piece else None  # "알림 설정" of the page in front
            if there:
                return there[0]
            return f"{app[0]} 열기", lambda: d.open_app(app[0])
        found = search_in(piece)
        if found is not None:
            return f"{found[0]}에서 “{found[1][:20]}” 검색", lambda: d.search_web(*found)
        loud = volume_in(piece)
        if loud is not None:
            return f"소리 {loud}", lambda: d.set_volume(loud)
        play = music_in(piece)
        if play is not None:
            return "이어서 재생" if play else "재생 멈춤", lambda: d.play_music(play)
        folder = folder_in(piece)
        if folder is not None:
            return f"{folder} 열기", lambda: d.open_folder(folder)
        window = window_in(piece)
        if window is not None:
            return f"{window} 창", lambda: d.switch_window(window)
        typed = _TYPE.match(piece)
        if typed is not None:
            text = _said_text(typed.group(1))
            return (f"“{text[:20]}” 입력", lambda: d.type_text(text)) if text else None
        press = _PRESS.match(piece)
        if press is not None and not _POINTING.search(press.group(1) + " "):
            name = button_name(press.group(1))
            return (f"{name} 누름", lambda: self._press(name)) if name else None
        return None

    def _copy_marked(self) -> str:
        """"이거 복사해줘": what is marked; when nothing is, Claude looks what is meant."""
        try:
            marked = self.direct.uia.selected_text()
        except Exception:  # noqa: BLE001 - it does not tell
            marked = ""
        return self._key("ctrl+c", 1) if marked.strip() else "No text is marked"

    def _everyday(self, piece: str) -> tuple[str, Callable[[], str]] | None:
        d, said = self.direct, " ".join(piece.split()).strip(".!?~ ")
        in_tabs = exe_of(getattr(d, "_front_app", str)()) in BROWSERS
        key, shut, far, page = everyday.tab(said), everyday.tabs_closed(said), everyday.how_far(said), everyday.page_key(said)
        if in_tabs and key:
            return "맨 뒤 탭" if key == "ctrl+9" else f"{key[-1]}번째 탭", lambda: self._key(key, 1)
        if in_tabs and shut:
            return f"탭 {shut}개 닫기", lambda: self._key("ctrl+w", shut)
        if far:
            return "스크롤 " + ("올림" if far[0] == "up" else "내림"), lambda: self._scroll(*far)
        if page:
            return "한 화면 " + ("아래로" if page == "Page_Down" else "위로"), lambda: self._key(page, 1)
        if _WHAT_IS_MARKED.match(said):
            return "선택한 것 복사", self._copy_marked
        told = everyday.clock(said)
        if told:
            return told, lambda: "OK"
        paper = pdfs.asked(said)
        if paper is not None:
            what = {"merge": "PDF 합치기", "extract": "PDF 쪽 뽑기", "split": "PDF 나누기", "rotate": "PDF 돌리기", "to_pdf": "PDF로 바꾸기"}[paper["kind"]]
            return what, lambda: d.make_pdf(**paper)
        photo = pictures.asked(said)
        if photo is not None:
            return "사진 바꾸기", lambda: d.change_picture(**photo)
        light = everyday.bright(said)
        if light is not None:
            return "화면 밝기", lambda: d.set_brightness(light)
        switch = switches.radio(said)
        if switch is not None:
            what = "와이파이" if switch[0] == "wifi" else "블루투스"
            if switch[1] is None:
                told = d.switch_radio(*switch)
                return (f"{what}가 {'켜져' if told.endswith('on') else '꺼져'} 있어요", lambda: "OK") if " is " in told else None
            return f"{what} {'켜기' if switch[1] else '끄기'}", lambda: d.switch_radio(*switch)
        dark = switches.dark(said)
        if dark is not None:
            there = self._on_page(piece) if "윈도우" not in said and "컴퓨터" not in said else None  # a program's own switch comes first
            return there[0] if there else ("다크 모드" if dark else "밝은 모드", lambda: d.dark_mode(dark))
        power = switches.power(said)
        if power:
            return switches.POWER[power], lambda: d.power(power)
        pair = switches.beside(said)
        if pair is not None:
            return "창 나란히 놓기", lambda: d.side_by_side(*pair)
        new = switches.folder(said)
        if new is not None and (new[0] or exe_of(getattr(d, "_front_app", str)()) == "explorer.exe"):
            return (f"{new[1]} 폴더 만들기", lambda: d.make_folder(new[1], new[0])) if new[0] else ("새 폴더", lambda: self._key("ctrl+shift+n", 1))
        picture = switches.picture(said)
        if picture is not None:
            return ("창 찍기" if picture else "화면 찍기"), lambda: d.save_screen(picture)
        gone = trash.asked(said)
        if gone is not None and gone[0] != "list":
            how, what = gone
            if how == "last" and what in ("거", "것", "걸", "게") and exe_of(getattr(d, "_front_app", str)()) != "explorer.exe":
                return None  # it may be words in a program
            return ("방금 지운 것 되돌리기" if how == "last" else f"{what[:20]} 되돌리기"), lambda: d.recycle_bin("last" if how == "last" else what)
        sized = everyday.window_sized(said)
        if sized is not None:
            return f"{sized[0]} 창 {'최소화' if sized[1] == 'min' else '최대화' if sized[1] == 'max' else '되돌리기'}", lambda: d.window_state(*sized)
        muted = everyday.mute(said)
        if muted is not None:
            return ("소리 끄기" if muted else "소리 다시 켜기"), lambda: d.mute(muted)
        folder = everyday.folder_named(said)
        if folder is not None:
            return f"{folder} 폴더 열기", lambda: d.open_folder(folder)
        wanted = everyday.file_named(said)
        if wanted is not None:
            return f"{wanted[1] or '방금 받은 파일'} 열기", lambda: d.open_file(wanted[1], wanted[0])
        return None

    def _to_a_tab(self, keys: str) -> str:
        """Chrome now and then loses the key while a page takes the focus: pressed once more, only where surely nothing changed."""
        d = self.direct
        look, title = (d._look_of(d.rt), d._title()) if d.is_live() else (None, "")
        result = d.press_key(keys)
        if look is None or not result.startswith("OK"):
            return result
        end = time.monotonic() + 0.6
        while time.monotonic() < end:
            if d._title() != title or d._look_of(d.rt) != look:
                return result
            time.sleep(0.05)
        return d.press_key(keys)

    def _key(self, keys: str, repeat: int) -> str:
        if keys == "ctrl+z" and self.direct.undoes_the_pc():  # the light, a window, ...: no program has it to take back
            result = self.direct.undo_last()
            return result if "Error" not in result else "Error: " + result.partition("Error: ")[2]
        if keys in ("ctrl+Tab", "ctrl+shift+Tab") and repeat == 1:
            return self._to_a_tab(keys)
        if keys != "ctrl+w":
            return self.direct.press_key(keys, repeat)
        self.direct._said_themselves = ("key", keys)
        try:
            return self.direct.press_key(keys, repeat)
        finally:
            self.direct._said_themselves = ()

    def is_an_answer(self, name: str) -> bool:
        """Would pressing it answer a window that asks whether to save?"""
        return bool(_TO_SAVE.search(name)) or (_squash(name) in _ANSWERS and self.direct.asks_to_save())

    def _press(self, name: str) -> str:
        """A window that asks whether to save is the user's to answer, with Claude's card at most."""
        if self.is_an_answer(name):
            return "No press here: the window asks whether to save; ask the user which"
        return self.direct.press_element(name, wait_s=self._wait)

    def _scroll(self, direction: str, much: int = 5) -> str:
        front = getattr(self.direct, "scroll_front", None)
        return front(direction, much, self.center) if front else self.direct.scroll(*self.center, direction, much)

    def _stops(self) -> int:
        try:
            return self.direct.rt.guard.stop_count
        except AttributeError:
            return 0

    _wait = 0.0

    def plan(self, text: str) -> list[tuple[str, Callable[[], str]]] | None:
        """Every piece of the sentence, or None when any of it is not a simple command."""
        if len(text) > 2000 or re.search(r"\s{40}", text):
            return None  # pasted, not said: Claude reads it. The patterns below would take half a minute for a table full of blanks
        whole = text.strip().strip(".!?~ ")
        if ON_THE_PHONE.search(text):
            learned = self._one(whole) if self._kept(whole) else None
            return [learned] if learned else self._on_the_phone(text)
        bare = text if self._skill_named(whole) or self._kept(whole) else without_call(text)
        steps, said = self._simple(bare), plain(text)  # "야 크롬 좀 켜 줄래?", "please open chrome"
        if steps is None and said != text:
            steps = self._simple(said)
        if steps is None:
            steps = self._on_page(text) or self._understood(text) or self._beginning(bare)
        if steps is None and said != text:
            steps = for_the_page(said) and (self._on_page(said) or self._understood(said)) or self._beginning(said)
        return steps or self._a_search(said)

    def _a_search(self, said: str) -> list[tuple[str, Callable[[], str]]] | None:
        """"오늘 날씨 검색해줘": in the search field of what is in front, else on the web."""
        from .memory import looks_secret

        hit = _A_SEARCH.match(" ".join(said.split()).strip(".!?~ "))
        words = hit["what"].strip().strip("\"'“”‘’") if hit else ""
        if not words or forbids(said) or not out_there(words) or _POINTING.search(words + " ") or _TO_SOMEONE.search(words + " ") or re.search(r"\S(?:고|서|면)\s", words) \
                or looks_secret(words) or re.search(r"\d{3,4}-\d{4}|@|^(?:오늘|내일|모레|이번\s?주|다음\s?주)\s.*(?:일정|약속|할\s?일|회의)$", words):  # their own
            return None
        return [(f"“{words[:20]}” 검색", lambda: self.direct.search_somewhere(words))]

    def _beginning(self, text: str) -> list[tuple[str, Callable[[], str]]] | None:
        """"유튜브에서 아이유 검색해서 제일 긴 거 틀어줘": what only opens or searches is done at once, the rest is Claude's, with the
        screen as it is then."""
        sentence = text.strip().strip(".!~ ")
        if "?" in sentence or forbids(sentence) or not _ASKS.search(sentence):
            return None
        sentence, first, rest = there_first(sentence), None, ""
        found, played = _SEARCH_FIRST.match(sentence), _PLAYED.match(sentence)
        if played and not found and not _JOIN.search(played["what"]) and out_there(played["what"]):  # the results are there, which of them is Claude's
            first, rest = self._simple(f"{played['where']}에서 {played['what']} 검색해줘"), played["what"] + " 틀어줘"
        elif found:
            first, rest = self._simple(found["first"] + "해줘"), found["rest"]
        else:
            m = _JOIN.search(sentence)
            if m and _ENDS[m.group(1)] in ("열어줘", "켜줘", "실행해줘"):
                one = self._one(sentence[: m.start()].strip() + " " + _ENDS[m.group(1)])
                first, rest = [one] if one else None, sentence[m.end():]
        if not first or not rest.strip() or _NOT_TO_DO.search(rest):
            return None

        def handed() -> str:
            getattr(self.direct, "_page_awaited", lambda: None)()
            return _Left(rest.strip())

        return [*first, (rest.strip(), handed)]

    _fitted: tuple = ("", 0.0, None)

    def _on_page(self, text: str) -> list[tuple[str, Callable[[], str]]] | None:
        """Fields, choices and buttons that are in the window in front, by their names there."""
        fits, now = getattr(self.direct, "fits_here", None), time.monotonic()
        if fits is None:
            return None
        if self._fitted[0] != text or now - self._fitted[1] > 1.0:  # asked twice: can it be done here, and then do it
            try:
                self._fitted = text, now, fits(text)
            except Exception:  # noqa: BLE001 - the window is changing
                self._fitted = text, now, None
        steps, d = self._fitted[2], self.direct
        if not steps:
            return None
        acts, does, names = [], [], []
        for kind, *what in steps:
            if kind == "fill":
                does.append({"action": "type_into", "field": what[0].name, "text": what[1]})
                names.append(f"{what[0].name} “{what[1][:20]}”")
            elif kind == "tick":
                names.append(f"{what[0].name} {'선택' if what[1] else '해제'}")
                if (what[0].state == "on") != what[1]:
                    does.append({"action": "press_element", "text": what[0].name})
        if names:
            acts.append((", ".join(names), lambda: d.do_steps(does) if does else "OK"))
        for kind, *what in steps:
            if kind == "press":
                acts.append((f"{what[0].name} 누름", lambda b=what[0]: self._press(b.name)))
            elif kind == "search":
                acts.append((f"“{what[1][:20]}” 검색", lambda w=what: d.search_here(*w)))
            elif kind == "rest":
                acts.append((what[0], lambda w=what[0]: _Left(w)))
            elif kind == "open":
                acts += [(f"{what[0].name} 누름", lambda b=what[0]: self._press(b.name)), ("나온 칸 채움", lambda: self._opened(text))]
        return acts

    def _opened(self, text: str) -> str:
        """The fields that come up after "편지쓰기", as soon as they are there."""
        end, stops = time.monotonic() + 3.0, self._stops()
        while self._stops() == stops:
            self._fitted = "", 0.0, None
            acts = self._on_page(text)
            if acts and not (self._fitted[2] and self._fitted[2][0][0] == "open"):
                for _, act in acts:
                    result = act()
                    if isinstance(result, _Left) or result == STOPPED or result.startswith(_FAILED) or "\nsteps " in result:
                        break
                return result
            if time.monotonic() > end:
                return _Left(text)
            time.sleep(0.05)
        return STOPPED

    def _on_the_phone(self, text: str) -> list[tuple[str, Callable[[], str]]] | None:
        if self.there is None:
            from .phonehands import PhoneHands

            self.there = PhoneHands(self.direct)
        steps = None if forbids(text) else self.there.several(text)
        return [(shown, lambda step=step: self.there.one(step)) for shown, step in steps] if steps else None

    def _understood(self, text: str) -> list[tuple[str, Callable[[], str]]] | None:
        """Several presses, fields to fill, a wizard to its end (triple.sentences)."""
        from .sentences import understand

        steps = understand(text)
        if steps is None:
            return None
        fields = [s[1] for s in steps if s[0] == "fill"]
        return [self._act_of(s, fields) for s in steps]

    def _act_of(self, step: tuple, fields: list[str]) -> tuple[str, Callable[[], str]]:
        kind, d = step[0], self.direct
        if kind == "through":
            return "끝까지 넘기기", d.press_through
        name = step[1]
        if kind == "fill":
            return f"{name}: “{step[2][:20]}”", lambda: self._fill(name, step[2], fields)
        if kind == "maybe":
            return f"{name} (나오면) 누름", lambda: self._maybe(name, step[2])
        return f"{name} 누름", lambda: self._press(name)

    def _fill(self, name: str, value: str, fields: list[str]) -> str:
        """Nothing is written before every field the sentence names is known to be there."""
        d = self.direct
        if name == fields[0] and d.uia is not None:
            lacks = [f for f in fields if d._pick(f, d._TYPABLE, 0.0)[0] is None]
            if lacks:
                return f"No field named like {lacks[0]!r} in the window in front."
        return d.type_into(name, value)

    def _maybe(self, name: str, then: str) -> str:
        """Press it when it comes up; when what is wanted next comes instead, or nothing for two seconds, go on."""
        d, stops, end = self.direct, self._stops(), time.monotonic() + 2.0
        there = d._there(then)
        while True:
            if d._pick(name, d._PRESSABLE, 0.0)[0] is not None:
                return self._press(name)
            if self._stops() != stops:
                return STOPPED
            if time.monotonic() > end or not there and d._there(then):
                d.settle()  # both may come at once
                return self._press(name) if d._pick(name, d._PRESSABLE, 0.0)[0] is not None else "OK, it did not come up"
            time.sleep(0.05)

    def _simple(self, text: str) -> list[tuple[str, Callable[[], str]]] | None:
        sentence = text.strip().strip(".!?~ ")
        if forbids(sentence):
            return None
        sentence = there_first(sentence)
        from .memory import looks_secret

        apart = _SEARCH_THERE.match(sentence)
        if apart and search_in(sentence) is None:  # "무신사 들어가서 반팔 검색해줘": any site, any program that has a search field
            words = apart["what"].strip().strip("\"'“”‘’")
            first = self._one(apart["where"].strip() + " 열어줘")
            if first is not None and words and not _POINTING.search(words + " ") and not re.search(r"\S(?:고|서|면)\s", words) \
                    and not looks_secret(words):
                return [first, (f"“{words[:20]}” 검색", lambda: self.direct.search_on_page(words))]
            return None
        if not _JOIN.search(sentence) or _WHOLE_QUOTE.match(sentence) or self._skill_named(sentence) \
                or self._kept(sentence):
            whole = self._one(sentence)
            return [whole] if whole is not None else None
        pieces, rest = [], sentence
        while True:
            m = _JOIN.search(rest)
            if m is None or not rest[m.end():].strip():
                break
            pieces.append(rest[: m.start()] + " " + _ENDS[m.group(1)] if m.start() else "")
            rest = rest[m.end():]
        pieces.append(rest)
        if not 1 < len(pieces) <= 6:
            return None
        done = [self._one(p.strip()) if p.strip() else None for p in pieces]
        return done if all(done) else None

    def __call__(self, text: str, opened: str | None = None) -> str | None:
        """Do it: the words to show, a Handoff when Claude must finish, None when it is Claude's from the start.
        `opened`: a site or program already opened while the sentence was being spoken."""
        getattr(self.direct, "new_request", lambda: None)()
        stops = self._stops()
        steps = self.plan(text)
        if steps is None:
            return None
        labels = []
        if opened and steps[0][0] == f"{opened} 열기":
            labels.append(steps[0][0])
            steps = steps[1:]
        for i, (label, act) in enumerate(steps):
            self._wait = 4.0 if labels else 0.0  # after another step the button may still be coming
            result = act() if self._stops() == stops else STOPPED
            if self._stops() != stops:  # Esc Esc or 멈춰, also between two steps
                return " → ".join([*labels, f"{label}: 멈췄어요"])
            if result == STOPPED or result.startswith(("Blocked", "The user declined", "The user did not", "Guide mode")):
                return " → ".join([*labels, f"{label}: 하지 않았어요"])
            stopped = "\nstopped at step" in result  # a learned task that could not go on
            if stopped and (STOPPED in result or "The user declined" in result or "The user did not" in result):  # the user ended it: so it ends
                return " → ".join([*labels, f"{label}: 멈췄어요"])
            if result == "Error: the recycle bin is empty":
                return " → ".join([*labels, "휴지통이 비어 있어요"])
            if isinstance(result, _Left):
                note = f"\n(Triple already did: {', '.join(labels)}. Left for you: {str(result)!r}. The screen is as it is after that.)"
                left = Handoff(text + note)
                left.note = note
                return left
            half = result.startswith("Error: the user is typing") or "took only part" in result
            slow = result.startswith("started") and i + 1 < len(steps)  # its window is not in front: nothing goes in yet
            if result.startswith(_FAILED) or stopped or slow:
                if not labels and not stopped and not half and not slow:
                    return None  # nothing happened: Claude gets the sentence as it was
                did = ", ".join(labels) or ("its first part, perhaps some of the text" if half else label if slow else "일부")
                note = (f"\n(Triple already did: {did}. It could not do: {label} - {result[-600:]}. "
                        "Look at the screen and do only what is left.)")
                left = Handoff(text + note)
                left.note = note
                at = re.search(r"stopped at step (\d+)/\d+: look", result) if len(steps) == 1 else None
                if at and label.startswith(_LEARNED):
                    left.learned = label.removeprefix(_LEARNED), int(at.group(1))
                return left
            labels.append(f"{label} (미리보기)" if result.startswith("Dry run") else _with_what_came(label, result))
            if i + 1 < len(steps) and not result.startswith("Dry run"):
                self.direct.settle()
        return " → ".join(labels)
