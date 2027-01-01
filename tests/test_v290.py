"""2.9.0: small things that were wrong, limits of a file, Claude's limit told before it is over, and one more try of a scheduled task."""
import datetime as dt
import json
import zipfile
from types import SimpleNamespace as NS

import pytest
from test_fast_paths import E, desk  # noqa: F401 - a fixture

from triple.answers import answer
from triple.claude_session import LimitNear, near_said, parse_events, resets_at
from triple.files import resolve
from triple.learn import LiveRecorder, Skills, replay
from triple.onpage import fit
from triple.unpacked import check

NOW = dt.datetime(2026, 12, 30, 9, 0)


@pytest.mark.parametrize("asked,want", [("다음 달 1일은 무슨 요일이야?", "금요일"), ("이번 달 31일은 무슨 요일이야?", "목요일"), ("다음 달 마지막 날은 무슨 요일이야?", "일요일"), ("지난달 1일이 무슨 요일이야?", "일요일")])
def test_a_day_of_another_month(asked, want):
    assert want in answer(asked, NOW)


def test_a_day_that_is_not_there():
    assert answer("다음 달 32일은 무슨 요일이야?", NOW) == ""


def test_a_timer_never_rings_early(tmp_path, monkeypatch):
    from triple.reminders import _STAMP, Reminders

    monkeypatch.setenv("APPDATA", str(tmp_path))
    r = Reminders(ring=NS(leave=lambda *a, **k: True, set=lambda *a, **k: True, take_away=lambda *a: None))
    at = dt.datetime.now() + dt.timedelta(seconds=3)
    row = r.add(at, "", timer=True)
    assert dt.datetime.strptime(row["at"], _STAMP) >= at.replace(microsecond=0) and dt.datetime.strptime(row["at"], _STAMP) >= at


def test_a_box_named_with_one_letter():
    things = [E("이름", "Edit", (0, 0, 9, 9)), E("남", "RadioButton", (0, 10, 9, 19), state="off"), E("여", "RadioButton", (10, 10, 19, 19), state="off"), E("저장", "Button", (0, 20, 9, 29))]
    for words in ("이름은 김민수, 여자로 채워줘", "이름은 김민수, 성별은 여자로 채워줘"):
        steps = fit(words, things)
        assert steps and ("tick", things[2], True) in steps


def test_the_link_in_a_line_of_a_menu(desk):  # noqa: F811
    t, uia, _, _ = desk(E("소식", "ListItem", (0, 0, 100, 30)), E("소식", "Hyperlink", (5, 5, 60, 25)))
    assert t.press_element("소식").startswith("pressed") and uia.invoked == ["소식"]
    t, uia, _, _ = desk(E("소식", "ListItem", (0, 0, 100, 30)), E("소식", "Hyperlink", (205, 5, 260, 25)))
    assert t.press_element("소식").startswith("More than one")


# files ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("end", [".xlsx", ".docx", ".pptx"])
def test_a_file_that_would_fill_the_memory_is_not_opened(tmp_path, end, monkeypatch):
    path = tmp_path / ("a" + end)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", b"0" * 3_000_000)
    monkeypatch.setattr("triple.unpacked.MOST", 2_000_000)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    from triple import documents, sheets, slides

    for ask in {".xlsx": [lambda: sheets.read(path), lambda: sheets._would_lose(path)], ".docx": [lambda: documents._open(path)], ".pptx": [lambda: slides._open(path)]}[end]:
        with pytest.raises(ValueError, match="fill the memory"):
            ask()


def test_an_ordinary_file_is_opened(tmp_path):
    path = tmp_path / "a.xlsx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("film", b"0" * 3_000_000)
    check(path)
    (tmp_path / "b").write_text("no zip")
    check(tmp_path / "b")


def test_a_path_with_a_letter_nobody_can_type(tmp_path):
    with pytest.raises(ValueError, match="no such letters"):
        resolve("문서/a\0b.txt", home=tmp_path)


# learned tasks ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("odd", [5, None, {"name": "x"}, {"name": "x", "steps": 3}, {"name": "x", "steps": [{"action": "click"}]}, {"name": "x", "steps": [{"action": ["a"]}]}, {"name": 3, "steps": []},
                                 {"name": "x", "steps": [{"action": "click", "x": "1", "y": 2}]}, {"name": "x", "steps": [{"action": "type", "text": 5}]}, {"name": "x", "steps": [{"action": "tool", "tool": "wait", "given": 1}]}])
def test_odd_things_among_the_learned_tasks_are_passed_over(tmp_path, odd):
    good = {"name": "인사", "at": "", "steps": [{"action": "type", "text": "안녕"}]}
    path = tmp_path / "skills.json"
    path.write_text(json.dumps([odd, good]), encoding="utf-8")
    skills = Skills(path)
    assert skills.all() == [good] and skills.get("인사") == good and skills.get("x") is None


class Desk:
    """A learned task is done again here; `titles`: the window in front, one after the other."""
    def __init__(self, titles, focus=("", ""), app=""):
        self.titles, self.focus, self.app, self.did = list(titles), focus, app, []

    def window_in_front(self):
        return self.titles.pop(0) if len(self.titles) > 1 else self.titles[0]

    def _focus_now(self):
        return self.focus

    def _front_app(self):
        return self.app

    def type_text(self, text):
        self.did.append(text)
        return "OK"

    def press_key(self, keys):
        self.did.append(keys)
        return "OK"

    def settle(self, **_):
        pass


TYPE = {"action": "type", "text": "비밀 이야기", "window": "일기 - 메모장"}


def test_words_do_not_go_to_a_window_that_came_in_between():
    d = Desk(["카카오톡"])
    said = replay([TYPE, {"action": "key", "keys": "Return", "window": "일기 - 메모장"}], d, wait_s=0)
    assert d.did == [] and "stopped at step 1/2" in said and "'메모장' is not in front, '카카오톡' is" in said and "start=2" in said


def test_a_window_that_is_a_moment_late_is_waited_for():
    d = Desk(["카카오톡", "다른 글 - 메모장"])
    assert "done: 1/1" in replay([TYPE], d, wait_s=2) and d.did == ["비밀 이야기"]


def test_another_field_has_the_cursor():
    step = {**TYPE, "field": "제목 (3)"}
    assert "stopped" in replay([step], Desk(["새 글 - 메모장"], ("받는 사람", "Edit")), wait_s=0)
    assert "done" in replay([step], Desk(["새 글 - 메모장"], ("제목 (4)", "Edit")), wait_s=0)


def test_a_task_from_an_older_version_goes_as_before():
    d = Desk(["카카오톡"])
    assert "done: 2/2" in replay([{"action": "type", "text": "a"}, {"action": "key", "keys": "Return"}], d, wait_s=0) and d.did == ["a", "Return"]


def test_what_claude_did_goes_to_the_same_program_only():
    step = {"action": "tool", "tool": "type_text", "given": {"text": "안녕"}, "app": "notepad.exe"}
    assert "stopped" in replay([step], Desk(["x"], app="C:\\x\\KakaoTalk.exe"), wait_s=0)
    assert "done" in replay([step], Desk(["x"], app="C:\\x\\notepad.exe"), wait_s=0)


def test_the_window_is_kept_while_learning():
    where = ["글 - 메모장"]
    uia = NS(describe_at=lambda x, y: None, foreground_title=lambda: where[0], value_of=lambda e: None, describe_focused=lambda: E("", "Pane"))
    rec = LiveRecorder(uia)
    for ch in "hi":
        rec.on_char(ch)
    where[0] = "저장"
    rec.on_key("ctrl+s")
    rec.on_key("alt+tab")
    steps = rec.finish()
    assert steps[0]["window"] == "글 - 메모장" and steps[1]["window"] == "저장" and steps[1]["came_from"] == "글 - 메모장" and "window" not in steps[2]


def test_a_window_without_a_title_is_not_the_one_it_was_learned_in():
    """Notepad was closed and Edge's first screen, which has no title, lay where it had been."""
    class Closed(Desk):
        def __init__(self, at):
            super().__init__([""])
            self.at = at

        def what_is_at(self, x, y):
            return self.at

        def place_of(self, name, kind=""):
            return None

        def press_element(self, name):
            self.did.append(name)
            return "OK"

        def screen_to_shot(self, x, y):
            return x, y

        def click(self, x, y, **_):
            self.did.append("click")
            return "OK"

        def scroll(self, x, y, **_):
            self.did.append("scroll")
            return "OK"

    page = NS(kind="Document", name="Microsoft Edge", window="")
    named = {"action": "click", "x": 5, "y": 5, "name": "Text Editor", "kind": "Document", "window": "*제목 없음 - 메모장"}
    bare = {"action": "scroll", "x": 5, "y": 5, "direction": "down", "amount": 2, "window": "*제목 없음 - 메모장"}
    for step, at in ((named, page), (bare, NS(kind="Group", name="", window="")), (bare, None), (TYPE, page), ({"action": "key", "keys": "Return", "window": "일기 - 메모장"}, page)):
        d = Closed(at)
        assert "stopped at step 1/1" in replay([step], d, wait_s=0) and d.did == [], step


def test_a_dialog_without_a_title_of_the_same_program():
    step = {**TYPE, "app": "notepad.exe"}
    assert "done" in replay([step], Desk([""], app="C:\\x\\notepad.exe"), wait_s=0)
    assert "stopped" in replay([step], Desk([""], app="C:\\x\\msedge.exe"), wait_s=0)


# Claude's limit -------------------------------------------------------------------------------------------
def test_the_limit_is_told_before_it_is_over():
    line = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "resetsAt": 1798650000, "rateLimitType": "five_hour", "utilization": 0.91}}
    event, = parse_events(json.dumps(line))
    assert event == LimitNear("five_hour", 0.91, 1798650000) and "91%" in near_said(event) and "이번 주" in near_said(LimitNear("seven_day", 0, 0))
    for info in ({"status": "allowed"}, {}, None, "x"):
        assert parse_events(json.dumps({**line, "rate_limit_info": info})) == []


@pytest.mark.parametrize("text,want", [("limit reached|1798650000", dt.datetime.fromtimestamp(1798650000)), ("You've hit your limit · resets 3pm (Asia/Seoul)", dt.datetime(2026, 12, 30, 15)), ("resets 8:30am", dt.datetime(2026, 12, 31, 8, 30)),
                                       ("resets Jan 2, 3pm", dt.datetime(2027, 1, 2, 15)), ("resets at 12am", dt.datetime(2026, 12, 31, 0)), ("limit reached", None), ("resets soon", None)])
def test_when_the_limit_is_over(text, want):
    assert resets_at(text, NOW) == want


# a scheduled task that Claude could not do ------------------------------------------------------------------
@pytest.fixture
def failing(tmp_path, monkeypatch):
    from triple.claude_session import TurnEnd
    from triple.schedule import Schedules, run_scheduled

    monkeypatch.setenv("APPDATA", str(tmp_path))
    store, told, ran = Schedules(tmp_path / "s.json"), [], []
    sid = store.add("매일 9시", "뉴스 정리해줘", live=False)
    sid = sid["id"] if isinstance(sid, dict) else sid

    def go(text, during=lambda: None, **kw):
        def send(_text, *a, **k):
            sent.append(_text)
            during()
            yield TurnEnd(False, text)
        run_scheduled(sid, store=store, session_factory=lambda i, w: NS(send=send, close=lambda: None), notify=told.append, home=tmp_path,
                      runner=lambda s: ran.append(s) or NS(returncode=0, stdout="", stderr=""), now=NOW, **kw)
        return told[-1]
    sent = []
    go.ran, go.sent = ran, sent
    return go


def test_busy_or_offline_is_tried_once_more(failing):
    said = failing("API Error: 529 overloaded")
    assert "한 번 더 해 볼게요" in said and len(failing.ran) == 1 and "--again" in failing.ran[0] and " again'" in failing.ran[0]
    said = failing("API Error: 529 overloaded", again=True)  # and then it is over
    assert "한 번 더" not in said and "broke off" in failing.sent[-1] and "Unregister" in failing.ran[1] and len(failing.ran) == 2


def test_nothing_is_done_twice_by_itself(failing):
    from triple.deeds import Deeds

    assert "스스로 다시 하지 않아요" in failing("overloaded", during=lambda: Deeds().add("보내기", "보내기")) and failing.ran == []


def test_a_limit_far_away_or_a_mistake_is_not_tried_again(failing):
    assert "스스로 다시" in failing("You've hit your weekly limit") and "한 번 더" not in failing("Not logged in: log in") and failing.ran == []


# "휴대폰 번호" is a field, and a date that did not arrive ----------------------------------------------------
@pytest.mark.parametrize("said,there", [("휴대폰 번호 010-1234-5678로 채워줘", False), ("이름 김민수, 휴대폰 번호 010-1234-5678, 남으로 채워줘", False), ("폰 번호는 010으로 적어줘", False), ("핸드폰 케이스 검색해줘", False), ("휴대폰 연락처 010-1로 해줘", False),
                                        ("폰에서 유튜브 열어줘", True), ("폰 연락처 보여줘", True), ("폰에서 번호 010-1에 문자 보내줘", True), ("내 폰 알림 보여줘", True)])
def test_a_phone_number_is_no_phone(said, there):
    from triple.instant import ON_THE_PHONE

    assert bool(ON_THE_PHONE.search(said)) == there


def date_field(desk, loses=0, names=lambda n: True, tells=True):
    """A date field in the American order; the first `loses` words typed into it get lost, `names(n)`: does it tell its parts the n-th time?"""
    t, uia, act, _ = desk(E("날짜", "Group", (0, 0, 90, 9)))
    now, at, asked = {"month": 0, "day": 0, "year": 0}, [None], [0]
    parts = [(E(k, "Spinner", (n, 0, n + 1, 9)), most) for n, (k, most) in enumerate((("month", 12), ("day", 31), ("year", 275760)))]
    lost = [loses]

    def each(el):
        asked[0] += 1
        return parts if names(asked[0]) else [(p, 0) for p, _ in parts]

    def typed(kind, given, *a, **k):
        if lost[0]:
            lost[0] -= 1
        else:
            now[at[0]] = int(given["text"])
        return "OK"
    uia.parts, uia.focus = each, lambda p: at.__setitem__(0, p.name) or True
    uia.number_of = lambda p: float(now[p.name]) if tells else None
    t._act = typed
    return t, now


@pytest.mark.parametrize("how", [{}, {"loses": 1}, {"names": lambda n: n > 1}, {"names": lambda n: n > 2}, {"tells": False}])
def test_a_date_arrives(desk, how):  # noqa: F811
    t, now = date_field(desk, **how)
    assert t.type_into("날짜", "2026-12-31") == "typed into 날짜" and now == {"month": 12, "day": 31, "year": 2026}


def test_a_date_that_does_not_arrive_is_said(desk):  # noqa: F811
    t, now = date_field(desk, loses=99)
    assert t.type_into("날짜", "2026-12-31").startswith("Error: 날짜 did not take it: it shows 0 for 12")
    t, now = date_field(desk, names=lambda n: False)
    assert "no names" in t.type_into("날짜", "2026-12-31")


@pytest.mark.parametrize("text,before,shows,want", [
    ("2026-12-31", "", ["", "2026-12-31"], ""), ("2026-12-31", "", [""], "not"), ("2026-12-31", "2020-01-01", ["2020-01-01", "2022-02-02"], "not"),  # what it held, told late
    ("2026-12-31", "2026-12-31", ["2022-02-02"], "not"), ("2026-12-31", "2026-12-31", ["2026-12-31"], ""), ("01012345678", "", ["010-1234-5678"], ""), ("안녕", "", ["", "안녕"], ""), ("안녕", "안녕", ["x"], "")])
def test_is_it_in_the_field(monkeypatch, text, before, shows, want):
    from triple.uia import WindowsUIA

    uia, left = WindowsUIA(auto=NS()), list(shows)
    monkeypatch.setattr(uia, "_of_a_page", lambda c: True)
    monkeypatch.setattr(uia, "value_of", lambda e: left.pop(0) if len(left) > 1 else left[0])
    assert uia.after_set(E("날짜", "Edit", (0, 0, 9, 9)), text, before) == want
