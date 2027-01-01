"""2.10.0: a learned task once for every row of a list (triple/rows.py)."""
import json
import time

import pytest
from test_fast_paths import E, desk  # noqa: F401 - a fixture
from test_v290_new import home  # noqa: F401 - a fixture

from triple import rows, sheets
from triple.learn import Skills
from triple.reflex import Reflex

openpyxl = pytest.importorskip("openpyxl")

STEPS = [{"action": "tool", "tool": "type_into", "given": {"field": "받는 사람", "text": "{이름}"}}, {"action": "tool", "tool": "type_into", "given": {"field": "내용", "text": "{이름}님, {날짜}에 만나요"}},
         {"action": "tool", "tool": "press_element", "given": {"text": "저장"}}]
SKILL = {"name": "초대 문자", "steps": STEPS, "blanks": {"이름": "김", "날짜": "1일"}}
PEOPLE = [["이름", "전화", "날짜"], ["김민수", "1", "3일"], ["이영희", "2", "4일"], ["박철수", "3", "5일"]]


def plan(table, **more):
    from pathlib import Path
    return rows.plan(SKILL, Path("명단.xlsx"), table, **more)


def test_the_columns_are_found_by_what_stands_above_them():
    job = plan(PEOPLE)
    assert [(r.number, r.values) for r in job.rows] == [(2, {"이름": "김민수", "날짜": "3일"}), (3, {"이름": "이영희", "날짜": "4일"}), (4, {"이름": "박철수", "날짜": "5일"})]
    job = plan([["송년회 명단"], [], ["번호", "고객 이름", "방문 날짜"], ["1", " 김  민수 ", "3일"]])  # a title above it; the names are longer
    assert job.columns == {"이름": "고객 이름", "날짜": "방문 날짜"} and job.rows[0].values == {"이름": "김 민수", "날짜": "3일"} and job.rows[0].number == 4
    job = plan([["성함", "언제"], ["김", "3일"]], columns={"이름": "성함", "날짜": "B"})
    assert job.rows[0].values == {"이름": "김", "날짜": "3일"}
    assert plan([["김", "3일"], ["이", "4일"]], columns={"이름": "A", "날짜": "B"}, rows="1-").rows[1].number == 2


@pytest.mark.parametrize("table,more,why", [
    ([["성함", "언제"], ["김", "3일"]], {}, "no column for 이름, 날짜.*성함"), ([["이름", "이름", "날짜"], ["a", "b", "c"]], {}, "more than one column"),
    (PEOPLE, {"columns": {"나이": "B"}}, "no blank 나이"), (PEOPLE, {"rows": "셋"}, "which rows"), (PEOPLE, {"rows": "9-"}, "no row to do"),
    ([["김", "3일"]], {"columns": {"이름": "A", "날짜": "B"}}, "where the list begins"), (PEOPLE, {"columns": {"이름": "날짜"}}, "same column"), ([], {}, "no column")])
def test_what_is_not_clear_is_said(table, more, why):
    with pytest.raises(ValueError, match=why):
        plan(table, **more)
    with pytest.raises(ValueError, match="no blanks"):
        rows.plan({**SKILL, "blanks": {}}, __import__("pathlib").Path("a.xlsx"), PEOPLE)


def test_the_same_row_twice_and_rows_with_holes_are_left_out():
    job = plan([*PEOPLE, ["김민수", "9", "3일"], ["", "", ""], ["최", "4", ""]], rows="2~7")
    assert [r.number for r in job.rows] == [2, 3, 4] and job.twice == [5] and job.lacking == [(7, "날짜")]
    said = rows.card(job, job.rows[1:], 1)
    assert "명단 2줄" in said and "이미 한 1줄" in said and "똑같은 1줄" in said and "칸이 빈 1줄" in said and "줄마다 다시" in said


def test_a_phone_number_is_read_as_it_is_seen(tmp_path):
    book = openpyxl.Workbook()
    ws = book.active
    for n, (value, how) in enumerate([(1012345678, "000-0000-0000"), (1012345678, '00000000000'), (212345678, "00\\-0000\\-0000"), (3000.0, "General"), (12, "#,##0"), (7, "000"), (0.5, "0%")], 1):
        ws.cell(n, 1, value).number_format = how
    book.save(tmp_path / "a.xlsx")
    assert [r[0] for r in sheets.table(tmp_path / "a.xlsx")] == ["010-1234-5678", "01012345678", "02-1234-5678", "3000", "12", "007", "0.5"]


@pytest.fixture
def work(desk, home, monkeypatch):  # noqa: F811
    book = openpyxl.Workbook()
    for row in PEOPLE:
        book.active.append(row)
    book.save(home.at / "명단.xlsx")
    monkeypatch.setattr("triple.learn.skills_path", lambda: home.at.parent / "skills.json", raising=False)
    Skills().save("초대 문자", STEPS, blanks=SKILL["blanks"])
    t, uia, ex, ov = desk(E("받는 사람", "Edit", (0, 0, 100, 30)), E("내용", "Edit", (0, 40, 100, 70)), E("저장", "Button", (0, 80, 100, 110)))
    t.settle = lambda *a, **k: None
    cards = []
    t._ask_user = lambda card, *a, **k: cards.append(card) or t.says_yes
    t.says_yes, t.cards, t.uia_, t.file = True, cards, uia, home.at / "명단.xlsx"
    return t


def typed(t):
    return [what[1] for what in t.uia_.invoked if isinstance(what, tuple) and what[0] == "내용"]


def test_every_row_once_with_one_card(work):
    said = work.run_rows("초대 문자", "명단.xlsx")
    assert said == "OK, done for 3 row(s) of 명단.xlsx" and len(work.cards) == 1 and "명단 3줄" in work.cards[0]
    assert typed(work) == ["김민수님, 3일에 만나요", "이영희님, 4일에 만나요", "박철수님, 5일에 만나요"] and work.uia_.invoked.count("저장") == 3
    assert work.run_rows("초대 문자", "명단.xlsx").startswith("Nothing to do: all 3") and len(typed(work)) == 3
    kept = rows.rows_path().read_text(encoding="utf-8")
    assert "김민수" not in kept and "명단" not in kept
    assert work.run_rows("초대 문자", "명단.xlsx", again=True).startswith("OK, done for 3") and len(work.cards) == 2  # again is asked again


def test_a_new_row_in_the_list_is_the_only_one_done(work):
    work.run_rows("초대 문자", "명단.xlsx")
    book = openpyxl.load_workbook(work.file)
    book.active.insert_rows(2)
    for i, v in enumerate(["최새롬", "9", "6일"], 1):
        book.active.cell(2, i, v)
    book.save(work.file)
    work.run_rows("초대 문자", "명단.xlsx")
    assert typed(work)[3:] == ["최새롬님, 6일에 만나요"] and "이미 한 3줄" in work.cards[1]


def test_no_is_no(work):
    work.says_yes = False
    assert "declined" in work.run_rows("초대 문자", "명단.xlsx") and not work.uia_.invoked


def test_it_stops_where_something_is_missing_and_goes_on_there(work):
    save = work.uia_.elements.pop()
    work._patience = 0.0
    said = work.run_rows("초대 문자", "명단.xlsx")
    assert said.startswith("0 of 3 row(s) done; stopped in row 2 (김민수) at step 3/3") and "go_on=4" in said
    work.uia_.elements.append(save)
    said = work.run_rows("초대 문자", "명단.xlsx")
    assert said.startswith("OK, done for 3") and len(work.cards) == 1  # the same request: one card
    assert len(typed(work)) == 3 and work.uia_.invoked.count("저장") == 3  # the words of the first row were not typed again


def test_claude_did_the_step_itself_or_the_row_is_left_out(work):
    save = work.uia_.elements.pop()
    work._patience = 0.0
    work.run_rows("초대 문자", "명단.xlsx")
    said = work.run_rows("초대 문자", "명단.xlsx", go_on=4)
    assert said.startswith("1 of 3") and "row 3" in said
    work.uia_.elements.append(save)
    assert work.run_rows("초대 문자", "명단.xlsx", go_on=0).startswith("OK, done for 1") and work.uia_.invoked.count("저장") == 1
    assert work.run_rows("초대 문자", "명단.xlsx", go_on=9).startswith("Nothing to do")


def test_ended_in_the_middle_of_a_step_it_is_asked_whether_that_was_done(work, monkeypatch):
    real = work.press_element

    def dies(*a, **k):
        real(*a, **k)
        raise KeyboardInterrupt
    monkeypatch.setattr(work, "press_element", dies)
    with pytest.raises(KeyboardInterrupt):
        work.run_rows("초대 문자", "명단.xlsx")
    monkeypatch.setattr(work, "press_element", real)
    said = work.run_rows("초대 문자", "명단.xlsx")
    assert said.startswith("Error: row 2 (김민수) was broken off in step 3/3") and "저장" in said and work.uia_.invoked.count("저장") == 1
    assert work.run_rows("초대 문자", "명단.xlsx", go_on=4).startswith("OK, done for 3") and work.uia_.invoked.count("저장") == 3


def test_a_stop_ends_all_of_it(work, monkeypatch):
    real = work.type_into

    def stops(field, text, **k):
        if text == "이영희":
            work.rt.guard.request_stop()
        return real(field, text, **k)
    monkeypatch.setattr(work, "type_into", stops)
    said = work.run_rows("초대 문자", "명단.xlsx")
    assert said.startswith("1 of 3") and "go_on" not in said and work.uia_.invoked.count("저장") == 1


def test_a_new_request_gets_a_new_card_and_a_long_list_goes_on_without_one(work, tmp_path):
    from triple.runtime import note_request

    work._mode_file = tmp_path / "runtime.json"
    work.mode = lambda: "drive"
    assert work.run_rows("초대 문자", "명단.xlsx", most_s=-1).startswith("1 row(s) done, 2 to go") and len(work.cards) == 1
    assert work.run_rows("초대 문자", "명단.xlsx", most_s=-1).startswith("1 row(s) done, 1 to go") and len(work.cards) == 1
    time.sleep(0.01)
    note_request(work._mode_file, "이어서 해줘")
    assert work.run_rows("초대 문자", "명단.xlsx").startswith("OK, done for 1") and len(work.cards) == 2


def test_sending_is_asked_about_in_every_row(work, monkeypatch):
    steps = json.loads(json.dumps(STEPS).replace(json.dumps("저장"), json.dumps("보내기")))
    Skills().save("초대 문자", steps, blanks=SKILL["blanks"])
    work.uia_.elements[2] = E("보내기", "Button", (0, 80, 100, 110))
    assert work.run_rows("초대 문자", "명단.xlsx").startswith("OK, done for 3") and len(work.cards) == 4 and all("보내" in c for c in work.cards[1:])


def test_in_the_preview_nothing_is_done_and_nothing_is_written_down(desk, work):  # noqa: F811
    work.mode = lambda: "dry"
    said = work.run_rows("초대 문자", "명단.xlsx")
    assert said.startswith("Dry run: would do") and not work.uia_.invoked and not rows.rows_path().exists()


@pytest.mark.parametrize("said,want", [
    ("명단.xlsx 줄마다 초대 문자 해줘", True), ("초대 문자 명단.xlsx로 한 줄씩 해줘", True), ("명단.xlsx에 있는 사람마다 초대문자 해 줘", True), ("초대 문자를 명단.xlsx 모두에게", True),
    ("명단.xlsx 열어줘", False), ("명단.xlsx 줄마다 요약해줘", False), ("초대 문자 해줘", False)])
def test_said_in_one_sentence(said, want):
    assert rows.asked(said, ["초대 문자", "주간 보고"]) == (("초대 문자", "명단.xlsx") if want else None)


def test_by_word_without_claude(work):
    label, do = Reflex(work, (0, 0))._one("명단.xlsx 줄마다 초대 문자 해줘")
    assert label == "명단 줄마다: 초대 문자" and do().startswith("OK, done for 3")
