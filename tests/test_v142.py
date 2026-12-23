"""1.4.2: what the reviews of 1.4.0 and 1.4.1 found."""
import datetime as dt
import json
import threading
import time
from types import SimpleNamespace

import pytest

from triple import apps, sheets
from triple.bridge import Early
from triple.direct import STOPPED
from triple.filelock import read_json
from triple.instant import find_shortcut, make_open_runner, mentions_shortcut
from triple.learn import LiveRecorder
from triple.reflex import Handoff
from triple.runtime import asked_after, note_request, read_mode, write_mode
from triple.schedule import Schedules, _period, cancel_schedule, run_scheduled, schedule_task
from triple.watchfor import FileWatch, wait_and_run

from test_fast_paths import E, bridge, desk, home, reflex  # noqa: F401 - fixtures
from test_learn import UIA
from test_schedule import FakeSession


# records ------------------------------------------------------------------------------------------------
def test_a_record_that_cannot_be_read_is_kept_not_emptied(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("[{broken", encoding="utf-8")
    assert read_json(p, []) == [] and not (tmp_path / "s.json.bad").exists()  # only looking changes nothing
    Schedules(p).add("매일 9시", "메일 정리")
    assert (tmp_path / "s.json.bad").read_text(encoding="utf-8") == "[{broken" and len(read_json(p, [])) == 1


def test_a_run_that_ends_leaves_the_schedule_with_its_number_alone(tmp_path):
    store = Schedules(tmp_path / "s.json")
    store._save([{"id": 1, "made": 2, "when": {}, "task": "새 예약"}])
    store.update(1, 1, failed="x")
    assert "failed" not in store.get(1) and not cancel_schedule(1, runner=lambda s: None, store=store, made=1)
    assert store.get(1) and store.remove(1, 2)


def test_a_schedule_windows_never_heard_of_is_not_kept(tmp_path):
    store = Schedules(tmp_path / "s.json")

    def runner(script):
        raise TimeoutError("slow")

    with pytest.raises(RuntimeError):
        schedule_task("매일 9시", "메일 정리", runner=runner, store=store)
    assert store.all() == []


def test_cancelling_ends_a_running_schedule(tmp_path):
    store = Schedules(tmp_path / "s.json")
    sid = store.add("매일 9시", "메일 정리")

    class Long(FakeSession):
        ended = threading.Event()

        def send(self, text):
            store.remove(sid)
            assert self.ended.wait(10)
            yield from ()

        def close(self):
            self.ended.set()

    out = run_scheduled(sid, store=store, session_factory=lambda i, w: Long("x"), notify=lambda t: None, home=tmp_path)
    assert Long.ended.is_set() and "취소" in str(out)


def test_a_missed_month_is_done_in_the_next_one():
    when = {"kind": "monthly", "day": 31, "time": "09:00"}
    made = int(dt.datetime(2026, 1, 1).timestamp() * 1e9)
    item = {"when": when, "made": made, "month": "2026-01"}
    assert _period(item, dt.datetime(2026, 3, 3, 9)) == "2026-02"
    item["month"] = "2026-02"
    assert _period(item, dt.datetime(2026, 3, 3, 9)) == "" and _period(item, dt.datetime(2026, 3, 31, 9)) == "2026-03"
    assert _period({"when": when, "made": int(dt.datetime(2026, 3, 1).timestamp() * 1e9)}, dt.datetime(2026, 3, 3)) == ""


# files that come ----------------------------------------------------------------------------------------
def test_more_than_twenty_files_are_all_done(tmp_path):
    w = FileWatch({"folder": str(tmp_path), "endings": [""], "kind": "watch", "what": "file"})
    for i in range(45):
        (tmp_path / f"f{i:02}.pdf").write_text("x")
    seen = []
    for _ in range(12):
        got = w.look()
        if got:
            seen += got.split(", ")
            assert w.after_run() == []
    assert sorted(seen) == [f"f{i:02}.pdf" for i in range(45)]


def test_a_download_is_waited_for_but_not_for_ever(tmp_path):
    w = FileWatch({"folder": str(tmp_path), "endings": [""], "kind": "watch", "what": "file"})
    (tmp_path / "a.zip").write_text("")
    (tmp_path / "a.zip.part").write_text("xx")
    assert not any(w.look() for _ in range(5))
    (tmp_path / "a.zip.part").replace(tmp_path / "a.zip")
    (tmp_path / "log.txt").write_text("")
    got = ""
    for i in range(60):
        (tmp_path / "log.txt").write_text("x" * i)  # grows for ever
        got = got or w.look()
    assert got == "a.zip"


def test_files_that_came_while_the_pc_was_off_are_told(home):
    d = home / "Downloads"
    store, told, state = Schedules(home / "s.json"), [], home / "watch-1.json"
    item = {"id": 1, "made": 7, "task": "정리", "when": {"kind": "watch", "what": "file", "folder": str(d), "endings": [""]}}

    def once():
        store._save([item])
        turns = []
        wait_and_run(1, store, lambda *a: None, sleep=lambda _: turns.append(1) or (len(turns) > 2 and store._save([])),
                     left=lambda found, names, away=False: told.append((names, away)), state=state)

    once()
    assert told == []
    state.write_text(json.dumps({"made": 7, "known": []}))
    (d / "밤.pdf").write_text("x")
    once()
    assert told and told[0][1] and "밤.pdf" in told[0][0]


# learning -----------------------------------------------------------------------------------------------
def test_a_chat_box_that_empties_on_enter_keeps_every_message():
    uia, rec = UIA(), None
    rec = LiveRecorder(uia)
    rec.on_click(100, 100)
    for text in ("안녕", "잘 지내?"):
        rec.on_char("x")
        uia.value = text
        rec.on_key("enter")
        uia.value = ""
    typed = [s["text"] for s in rec.finish() if s["action"] == "type"]
    assert typed == ["안녕", "잘 지내?"]


# sheets -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("between,enc", [(";", "utf-8"), ("\t", "cp949"), (",", "utf-8-sig")])
def test_a_csv_stays_the_kind_it_was(home, between, enc):
    p = home / "Downloads/x.csv"
    p.write_bytes(f"이름{between}값\n김{between}1\n".encode(enc))
    sheets.write(sheets.plan("다운로드/x.csv", "B2", [[7]], home=home))
    raw = p.read_bytes()
    assert raw.decode(enc).splitlines() == [f"이름{between}값", f"김{between}7"]
    assert raw.startswith(b"\xef\xbb\xbf") == (enc == "utf-8-sig")
    assert sheets.read("다운로드/x.csv", cells="B1:B2", home=home).splitlines()[-1].endswith("7")
    assert "김" not in sheets.read("다운로드/x.csv", cells="B1:B2", home=home)


# voice --------------------------------------------------------------------------------------------------
def test_the_longer_site_name_wins():
    sites = {"유튜브": "a", "유튜브 뮤직": "b"}
    assert find_shortcut("유튜브 뮤직 열어줘", sites) == "유튜브 뮤직"
    assert mentions_shortcut("유튜브", sites) is None and mentions_shortcut("유튜브 열", sites) == "유튜브"
    assert mentions_shortcut("유튜브 뮤직 열", sites) == "유튜브 뮤직"


def test_a_program_opens_early_only_when_the_verb_is_said():
    asked = []
    d = SimpleNamespace(cfg=SimpleNamespace(shortcuts={}), open_app=lambda n: asked.append(n) or f"started {n}",
                        apps=SimpleNamespace(asked=lambda t: ("크롬", "x")))
    run = make_open_runner(d)
    assert run("크롬 실행", mentioned=True) is None and asked == []
    assert run("크롬 실행해줘", mentioned=True) and asked == ["크롬"] and run.waiting


def test_each_sentence_keeps_its_own_early_open(tmp_path, reflex):
    r, t, _, _ = reflex()
    b, out = bridge(tmp_path, r)
    first = Early()
    first.name = "메모장"
    b.on_start()  # the next sentence begins before the first is decided
    b._decide("트리플 메모장 열어줘", called_already=False, early=first)
    assert t.opened == [] and not [e for e in out if e["event"] == "heard"]


def test_the_popup_hears_one_sentence_and_nothing_once_closed(tmp_path, reflex):
    r, t, _, _ = reflex()
    b, out = bridge(tmp_path, r)
    b._text = lambda audio: "메모장 열어줘"

    def capture(seconds):
        b.command("once")  # pressed again while it listens
        b.command("once off")
        return b"x"

    b._capture = capture
    b.command("once")
    assert t.opened == [] and not [e for e in out if e["event"] in ("heard", "acted")]


def test_a_program_whose_window_is_not_there_gets_no_typing(reflex):
    r, t, _, ex = reflex()
    t.open_app = lambda name: f"started {name}; its window has not come yet"
    done = r("메모장 열고 안녕하세요라고 써줘")
    assert isinstance(done, Handoff) and "메모장" in done and ex.calls == []


def test_a_stop_between_two_steps_ends_the_sentence(reflex):
    r, t, uia, ex = reflex(E("저장"))
    t.settle = lambda *a, **k: (t.rt.guard.request_stop(), t.rt.guard.reset())
    done = r("메모장 열고 저장 눌러줘")
    assert "멈췄어요" in done and not isinstance(done, Handoff) and uia.invoked == []


# stops --------------------------------------------------------------------------------------------------
def test_an_old_stop_does_not_hold_up_a_new_request(desk, tmp_path):
    t, _, ex, _ = desk()
    t._mode_file = tmp_path / "mode.json"
    write_mode("drive", t._mode_file)
    guard = t.rt.guard
    guard.request_stop()
    guard.stopped_at = time.time() - 5
    note_request(t._mode_file)
    assert t.type_text("hi") != STOPPED and read_mode(t._mode_file) == "drive"
    guard.request_stop()
    guard.stopped_at = time.time() + 1
    assert t.type_text("hi") == STOPPED and asked_after(0, t._mode_file)


# windows ------------------------------------------------------------------------------------------------
def test_a_window_that_stays_behind_is_not_called_in_front(monkeypatch):
    seen = [{1: "Word"}, {1: "Word", 2: "메모장"}]
    monkeypatch.setattr(apps, "visible_windows", lambda: seen.pop(0) if len(seen) > 1 else seen[0])
    monkeypatch.setattr(apps, "front_window", lambda: 1)
    monkeypatch.setattr(apps, "bring_forward", lambda h: False)
    monkeypatch.setattr(apps.time, "sleep", lambda s: None)
    assert apps.open_and_wait("x", start=lambda t: None) == ""


def test_a_point_outside_the_picture_is_refused(desk):
    t, _, ex, _ = desk()
    w, h = t.rt.screen.geometry.shot_size
    assert "use_window" in t.click(w + 300, 10) and ex.calls == []
    assert "Error" not in t.click(w - 1, h - 1)


def test_steps_already_done_are_told_when_one_breaks(desk, monkeypatch):
    t, _, _, _ = desk(E("저장"))
    monkeypatch.setattr(t, "press_key", lambda *a, **k: 1 / 0)
    said = t.do_steps([{"action": "press_element", "text": "저장"}, {"action": "press_key", "keys": "Tab"}])
    assert "pressed" in said and "ZeroDivisionError" in said


# the second review --------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,row", [("매출 현황; 12월\n이름,금액\n김,3\n", "김,5"), ('"이\n름"\t값\n가\t나\n김\t3\n', "김\t5")])
def test_a_title_line_does_not_decide_the_separator(home, text, row):
    p = home / "Downloads/x.csv"
    p.write_bytes(text.encode("utf-8"))
    sheets.write(sheets.plan("다운로드/x.csv", "B3", [[5]], home=home))
    assert p.read_bytes().decode("utf-8").splitlines()[-1] == row


def test_korean_in_a_plain_csv_is_marked_for_excel(home):
    p = home / "Downloads/x.csv"
    p.write_bytes(b"name,amt\nkim,3\n")
    sheets.write(sheets.plan("다운로드/x.csv", "A2", [["김"]], home=home))
    assert p.read_bytes().startswith(b"\xef\xbb\xbf")


def test_a_slow_copy_is_done_in_the_next_run(tmp_path):
    w = FileWatch({"folder": str(tmp_path), "endings": [""], "kind": "watch", "what": "file"})
    (tmp_path / "small.txt").write_text("x")
    for i in range(40):
        (tmp_path / "big.bin").write_text("x" * i)
        if w.look():
            break
    assert w.after_run() == []
    assert [g for g in (w.look() for _ in range(4)) if g] == ["big.bin"]


def test_a_list_that_cannot_be_read_does_not_cancel(tmp_path, monkeypatch):
    store = Schedules(tmp_path / "s.json")
    store._save([{"id": 1, "made": 5}])
    monkeypatch.setattr("pathlib.Path.read_bytes", lambda self: (_ for _ in ()).throw(PermissionError()))
    assert store.get(1) is None and not store.gone(1, 5)
    monkeypatch.undo()
    assert not store.gone(1, 5) and store.gone(1, 6)


def test_a_drawn_button_is_asked_about_once_and_only_on_its_words(desk, monkeypatch):
    import triple.ocr
    from triple.ocr import Line

    t, uia, ex, ov = desk()
    asked = []
    t.rt.overlay.confirm = lambda *a, **k: asked.append(a) or True
    monkeypatch.setattr(t, "_read", lambda want=None: [(Line("결제하기", (0, 0, 9, 9)), (300, 300))])
    monkeypatch.setattr(triple.ocr, "read", lambda img: [Line("결제하기", (0, 0, img.width, img.height))])
    t.press_element("결제하기")
    assert len(asked) == 1 and len(ex.calls) == 1
    t.click(300, 300)
    assert len(asked) == 2
    monkeypatch.setattr(triple.ocr, "read", lambda img: [Line("삭제", (900, 0, 990, 9))])
    t.click(300, 300)  # beside it
    assert len(asked) == 2


def test_names_that_do_nothing_final_are_not_asked_about():
    from triple.safety import approved_by, final_press

    for name in ("공유", "Share", "지불 방법", "납부 내역", "Check out what's new",
                 "John Smith: did you see the post about the new office layout and tell me, Unread, 3:05 PM"):
        assert final_press(name) is None, name
    assert final_press("Check out") == final_press("주문") == "결제" and final_press("댓글 달기") == "게시"
    assert final_press("Send " + "a very long message to everyone in the group " * 2) == "보내기"
    assert approved_by("결제", "치킨 2마리 주문") and approved_by("게시", "블로그에 댓글 달기")


def test_a_request_right_after_a_stop_is_done(tmp_path, reflex):
    r, t, _, _ = reflex()
    asked = []
    t.new_request = lambda: asked.append(1)
    b, out = bridge(tmp_path, r)
    b.on_partial_text("트리플 메모장 열어줘")
    assert asked and t.opened == ["메모장"]


def test_listening_again_works_while_the_last_command_runs(tmp_path, reflex):
    r, t, _, _ = reflex()
    b, out = bridge(tmp_path, r)
    heard = []
    b._capture = lambda s: heard.append(1) or b"x"
    b._text = lambda audio: "메모장 열어줘"
    b._decide = lambda *a, **k: b.command("once") if len(heard) < 2 else None
    b.command("once")
    assert len(heard) == 2


def test_cells_without_excel():
    from triple.sheets import _corners, _letters

    assert _corners("$B$2:AA9") == (2, 2, 27, 9) and _corners("B:C") == (2, None, 3, None) and _corners("d4") == (4, 4, 4, 4)
    assert [_letters(n) for n in (1, 26, 27, 703)] == ["A", "Z", "AA", "AAA"]
    with pytest.raises(ValueError):
        _corners("값")
