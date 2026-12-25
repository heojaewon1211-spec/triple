"""1.5.8: missed schedules ask, Word files, the neural voice's parts."""
import datetime as dt

import pytest

from test_fast_paths import E, desk  # noqa: F401 - a fixture
from triple.schedule import Schedules, _tells_the_user, missed_at, run_scheduled, skip_missed, status

NOW = dt.datetime(2026, 12, 23, 9, 0)  # a Wednesday


def item(when, made=dt.datetime(2026, 12, 1)):
    return {"when": when, "made": int(made.timestamp() * 1e9)}


def test_what_is_missed():
    daily = {"kind": "daily", "time": "15:00"}
    assert missed_at(item(daily), NOW) == dt.datetime(2026, 12, 22, 15)
    assert missed_at(item(daily), dt.datetime(2026, 12, 23, 15, 10)) is None
    assert missed_at(item(daily, made=dt.datetime(2026, 12, 23, 8)), NOW) is None  # there was no time to miss yet
    assert missed_at(item({"kind": "weekly", "days": ["FRI"], "time": "08:00"}), NOW) == dt.datetime(2026, 12, 18, 8)
    assert missed_at(item({"kind": "once", "at": "2026-12-22 15:00"}), NOW) == dt.datetime(2026, 12, 22, 15)
    for never in ({"kind": "monthly", "day": 1, "time": "09:00"}, {"kind": "every", "minutes": 60}):
        assert missed_at(item(never), NOW) is None


def test_reminders_for_the_user_come_late_all_the_same():
    assert _tells_the_user("약 먹으라고 알려줘") and _tells_the_user("나한테 회의라고 말해줘")
    for other in ("엄마한테 늦는다고 알려줘", "단톡방에 알려줘", "메일로 알려줘", "파일 지우고 알려줘 그리고 꺼줘", "메일 보내줘"):
        assert not _tells_the_user(other)


class Hands:
    did = []

    def knows(self, task, goes_on=False):
        return True

    def do(self, task):
        self.did.append(task)
        return "했어요."

    def close(self): ...


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    Hands.did = []
    return Schedules(tmp_path / "s.json")


def test_a_missed_task_waits_for_the_user(store):
    sid = store.add("2026-12-22 15:00", "메일 보내줘", live=True, now=dt.datetime(2026, 12, 22, 9))
    told = []
    more = dict(store=store, notify=told.append, hands_factory=Hands, runner=lambda s: None, now=NOW)
    assert run_scheduled(sid, **more) == "" and Hands.did == []
    assert "지금 하기" in told[0] and status(store.get(sid)) == "놓침: 2026-12-22 15:00"
    assert run_scheduled(sid, asked=True, **more) == "했어요." and Hands.did == ["메일 보내줘"] and store.get(sid) is None


def test_in_time_it_runs_as_before(store):
    sid = store.add("2026-12-23 08:55", "메일 보내줘", live=True, now=dt.datetime(2026, 12, 22, 9))
    run_scheduled(sid, store=store, notify=lambda t: None, hands_factory=Hands, runner=lambda s: None, now=NOW)
    assert Hands.did == ["메일 보내줘"]


def test_skipping_a_missed_run(store):
    once = store.add("2026-12-22 15:00", "메일 보내줘", live=True, now=dt.datetime(2026, 12, 22, 9))
    daily = store.add("매일 15시", "메일 보내줘", live=True)
    for sid in (once, daily):
        skip_missed(sid, store=store, runner=lambda s: None)  # not missed: nothing happens
        assert store.get(sid)
        store.update(sid, missed="2026-12-22 15:00")
        skip_missed(sid, store=store, runner=lambda s: None)
    assert store.get(once) is None and status(store.get(daily)) == "실제"


# Word -------------------------------------------------------------------------------------------------------
docx = pytest.importorskip("docx")
from triple import documents, files  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    folder = tmp_path / "Documents"
    folder.mkdir()
    d = docx.Document()
    d.add_heading("보고서", 1)
    p = d.add_paragraph("마감은 12월 ")
    p.add_run("2").bold = True
    p.add_run("4일").italic = True
    p.add_run("입니다. 12월 24일!")
    t = d.add_table(2, 2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text = "이름", "마감", "김"
    t.cell(1, 1).text = "12월 24일"
    d.add_paragraph("끝")
    d.sections[0].header.paragraphs[0].text = "초안 12월 24일"
    d.save(folder / "a.docx")
    return tmp_path


def change(home, *changes):
    return documents.write(documents.plan("문서/a.docx", list(changes), home))


def test_reading_shows_numbers_styles_and_tables(home):
    said = documents.read("문서/a.docx", home=home)
    assert "#1 [Heading 1] 보고서" in said and "#2 마감은 12월 24일입니다" in said and "김 | 12월 24일" in said and "#3 끝" in said
    assert "보고서" not in documents.read("문서/a.docx", "3", home=home)


def test_words_cut_into_pieces_are_replaced_everywhere_and_keep_their_look(home):
    assert change(home, {"replace": "12월 24일", "with": "12월 25일"}).startswith("4 change(s)")
    d = docx.Document(home / "Documents" / "a.docx")
    p = d.paragraphs[1]
    assert p.text == "마감은 12월 25일입니다. 12월 25일!" and d.tables[0].cell(1, 1).text == "12월 25일"
    assert d.sections[0].header.paragraphs[0].text == "초안 12월 25일" and len(p.runs) == 4


def test_numbers_stay_those_that_were_read(home):
    change(home, {"delete": 1}, {"paragraph": 3, "text": "맺음"}, {"add": "하나", "after": 2}, {"add": "둘", "after": 2, "style": "bullet"},
           {"table": 1, "row": ["이", "내일"]}, {"table": 1, "cell": [2, 1], "text": "박"}, {"new_table": [["가", "나"], ["1"]]})
    d = docx.Document(home / "Documents" / "a.docx")
    assert [p.text for p in d.paragraphs] == ["마감은 12월 24일입니다. 12월 24일!", "하나", "둘", "맺음"]
    assert [[c.text for c in r.cells] for r in d.tables[0].rows] == [["이름", "마감"], ["박", "12월 24일"], ["이", "내일"]]
    assert [[c.text for c in r.cells] for r in d.tables[1].rows] == [["가", "나"], ["1", ""]]


def test_a_wrong_change_saves_nothing_and_a_written_file_can_be_taken_back(home):
    file = home / "Documents" / "a.docx"
    before = file.read_bytes()
    for wrong in ({"replace": "없는 말", "with": "x"}, {"paragraph": 9, "text": "x"}, {"table": 2, "cell": [1, 1], "text": "x"},
                  {"add": "x", "style": "없는 모양"}, {"table": 1, "row": ["1", "2", "3"]}):
        with pytest.raises(ValueError):
            change(home, {"add": "먼저"}, wrong)
    assert file.read_bytes() == before and len(list(file.parent.iterdir())) == 1
    change(home, {"add": "더"})
    assert file.read_bytes() != before
    assert "put back" in files.undo() and file.read_bytes() == before


def test_open_in_word_or_not_word_is_refused(home):
    (home / "Documents" / "~$a.docx").write_text("")
    with pytest.raises(ValueError, match="open in Word"):
        change(home, {"add": "x"})
    with pytest.raises(ValueError, match="only .docx"):
        documents.plan("문서/a.hwp", [{"add": "x"}], home)
    assert files.in_office(home / "Documents" / "보고서초안입니다.docx") is False
    (home / "Documents" / "~$서초안입니다.docx").write_text("")  # Word leaves out the first two letters
    assert files.in_office(home / "Documents" / "보고서초안입니다.docx")


def test_a_new_document(home):
    documents.write(documents.plan("문서/new.docx", [{"add": "제목", "style": "title"}, {"add": "첫 줄"}], home))
    assert [p.text for p in docx.Document(home / "Documents" / "new.docx").paragraphs] == ["제목", "첫 줄"]


# the neural voice -------------------------------------------------------------------------------------------
def test_nothing_is_sent_when_the_neural_voice_cannot_play(monkeypatch):
    from triple import speech

    monkeypatch.setattr(speech.sys, "platform", "win32")
    monkeypatch.setattr(speech, "missing_for_edge", lambda: ["av"])
    cfg = type("C", (), {"voice_engine": "edge"})()
    assert isinstance(speech.make_speaker(1, cfg), speech.PersistentSpeaker)
    monkeypatch.setattr(speech, "missing_for_edge", lambda: [])
    assert isinstance(speech.make_speaker(1, cfg), speech.EdgeSpeaker)


# two of one name --------------------------------------------------------------------------------------------
HERE, THERE = (0, 0, 90, 30), (0, 200, 90, 230)


@pytest.mark.parametrize("two,goes,pressed", [
    ((E("역사 보기", "Hyperlink", HERE), E("역사 보기", "Hyperlink", THERE)), ["https://w/h", "https://w/h"], True),
    ((E("역사 보기", "Hyperlink", HERE), E("역사 보기", "Hyperlink", THERE)), ["https://w/h", "https://w/i"], False),
    ((E("역사 보기", "Hyperlink", HERE), E("역사 보기", "Hyperlink", THERE)), ["", ""], False),
    ((E("더보기", "Button", HERE), E("더보기", "Button", THERE)), ["", ""], False),
    ((E("더보기", "Button", HERE, hidden=True), E("더보기", "Button", THERE)), ["", ""], True),
])
def test_two_of_one_name_are_pressed_only_when_they_come_to_the_same(desk, two, goes, pressed):  # noqa: F811
    t, uia, _, _ = desk(*two)
    uia.leads_to = lambda e: goes[two.index(e)]
    assert t.press_element(two[0].name).startswith("pressed" if pressed else "More than one")
