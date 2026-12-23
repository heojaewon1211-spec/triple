"""1.4 part 2: records and going on, blanks, offers, "~하면", the phone, windows behind the user's own."""
import pytest

from triple import apps, phone, watchfor
from triple.learn import Skills, fill
from triple.memory import Memory
from triple.schedule import Schedules, describe, register_script, run_scheduled, schedule_task
from triple.steps import StepLog
from triple.watchfor import FileWatch, TextWatch, parse_watch, wait_and_run

from test_fast_paths import E, desk, home  # noqa: F401 - fixtures


# the record -------------------------------------------------------------------------------------------
def test_steps_are_recorded_without_the_text(desk):
    t, _, _, _ = desk(E("저장"))
    t.type_text("비밀 이야기")
    t.press_element("저장")
    t.press_element("없는 것")
    rows = t.steplog.all()[-3:]
    assert [r["action"] for r in rows] == ["type_text", "press_element", "press_element"]
    assert rows[0]["what"] == "(6자)" and [r["ok"] for r in rows] == [True, True, False]
    assert "비밀 이야기" not in t.steplog.path.read_text(encoding="utf-8")
    assert "do not do it again" in t.steplog.recent()


def test_a_dry_run_is_not_recorded(desk):
    t, _, _, _ = desk(live=False)
    before = len(t.steplog.all())
    t.click(1, 1)
    assert len(t.steplog.all()) == before


def test_the_record_stays_small_and_survives_a_broken_line(tmp_path, monkeypatch):
    import triple.steps as steps

    monkeypatch.setattr(steps, "TRIM_AT", 2000)
    monkeypatch.setattr(steps, "KEEP", 5)
    log = StepLog(tmp_path / "s.jsonl")
    for i in range(60):
        log.add("click", str(i), "OK")
    assert len(log.all()) < 30 and log.all()[-1]["what"] == "59"
    with open(log.path, "a", encoding="utf-8") as f:
        f.write("{broken\n")
    assert log.all()[-1]["what"] == "59"


def test_undo_only_what_can_be_undone(desk):
    t, uia, ex, _ = desk(E("제목", "Edit"), E("저장", rect=(200, 0, 300, 30)))
    uia.before = "앞 안녕"
    t.type_text("안녕")
    assert "the typed text: OK" == t.undo_last() and ex.calls[-1] == ("key", {"text": "BackSpace", "repeat": 2})
    assert t.undo_last().startswith("The last step cannot")
    t.type_text("안녕")
    uia.before = "사용자가 쓴 글"
    keys = len(ex.calls)
    assert "Error" in t.undo_last() and len(ex.calls) == keys  # never the user's own words
    held = {"now": "옛 제목"}
    uia.value_of = lambda e: held["now"]
    uia.set_value = lambda e, text: uia.invoked.append((e.name, text)) or held.update(now=text) or True
    t.type_into("제목", "새 제목")
    held["now"] = "새 제목 그리고 내 글"
    assert "Error" in t.undo_last() and held["now"] == "새 제목 그리고 내 글"
    held["now"] = "옛 제목"
    t.type_into("제목", "새 제목")
    assert t.undo_last().endswith("OK") and uia.invoked[-1] == ("제목", "옛 제목")
    t.type_text("안녕\n")
    assert t.undo_last().startswith("The last step cannot")
    t.type_text("안녕")
    t.press_element("저장")
    assert t.undo_last().startswith("The last step cannot")  # not the typing before the press


def test_an_expected_result_that_does_not_come_stops_the_steps(desk, monkeypatch):
    t, uia, ex, _ = desk(E("저장"))
    monkeypatch.setattr(t, "_expected", lambda text: text == "저장됨")
    said = t.do_steps([{"action": "press_element", "text": "저장", "expect": "저장됨"},
                       {"action": "press_element", "text": "저장", "expect": "보냄"}, {"action": "press_key", "keys": "Tab"}])
    assert "'보냄' did not come up" in said and "steps 3-3 were not done" in said and ex.calls == []


# blanks -----------------------------------------------------------------------------------------------
def test_a_learned_task_with_a_blank(desk):
    Skills().save("주간 보고", [{"action": "type", "text": "12월 16일 보고"}, {"action": "key", "keys": "Return"}])
    assert Skills().set_blank("주간 보고", "12월 16일", "날짜") == 1 and Skills().set_blank("주간 보고", "없음", "x") == 0
    skill = Skills().get("주간 보고")
    assert fill(skill, {"날짜": "오늘"})[0]["text"] == "오늘 보고"
    t, _, ex, _ = desk()
    assert "날짜" in t.run_skill("주간 보고") and ex.calls == []
    t.run_skill("주간 보고", values={"날짜": "12월 23일"})
    assert ex.calls[0] == ("type", {"text": "12월 23일 보고"})
    from triple.reflex import Reflex

    assert Reflex(t, (0, 0))("주간 보고 해줘") is None  # Claude asks for the date


# memory -----------------------------------------------------------------------------------------------
def test_facts_closest_to_the_task(tmp_path):
    m = Memory(tmp_path / "m.json")
    for f in ("메일은 지메일을 쓴다", "보고서는 바탕화면에 저장한다", "커피를 좋아한다"):
        m.remember(f)
    assert m.relevant("보고서 저장해줘")[0]["text"].startswith("보고서")
    assert m.relevant("xyz") == []


def test_a_request_on_three_days_is_offered_three_times(tmp_path):
    import json

    m = Memory(tmp_path / "m.json")
    tasks = [{"at": f"2026-12-{d} 09:00", "request": r, "result": ""} for d, r in
             ((20, "메일 정리해줘"), (20, "날씨 알려줘"), (20, "날씨 알려줘"), (21, "메일 정리 해줘."), (22, "메일 정리해줘"))]
    m.path.write_text(json.dumps({"facts": [], "tasks": tasks}), encoding="utf-8")
    assert m.suggestion(["메일 정리해줘"]) == ""  # already scheduled
    assert [m.suggestion() for _ in range(4)] == ["메일 정리해줘"] * 3 + [""]


# "~하면 해줘" ---------------------------------------------------------------------------------------------
def test_conditions_are_understood_or_refused(home):
    w = parse_watch("다운로드 폴더에 PDF가 생기면", home)
    assert w["folder"].endswith("Downloads") and w["endings"] == [".pdf"] and "생기면" in describe(w)
    assert parse_watch("다운로드에 새 사진이 들어오면", home)["endings"][0] == ".jpg"
    assert parse_watch("화면에 '완료'가 뜨면")["text"] == "완료" and parse_watch("화면에 설치 완료라고 나오면")["text"] == "설치 완료"
    for said in ("화면에 '완료'라는 글자가 뜨면", "화면에 완료라는 글자가 뜨면", "화면에 완료가 뜨면"):
        assert parse_watch(said)["text"] == "완료"
    for said in ("화면에 '완료' 글자가 뜨면", "화면에 '완료'라는 메시지가 뜨면", "화면에 '완료' 메시지가 나오면", "화면에 '완료' 창이 뜨면"):
        assert parse_watch(said)["text"] == "완료"
    for said, text in (("화면에 새 메시지가 뜨면", "새 메시지"), ("화면에 댓글이 뜨면", "댓글"), ("화면에 결제창이 뜨면", "결제창")):
        assert parse_watch(said)["text"] == text
    assert parse_watch("화면에 \"It's done\"이 뜨면")["text"] == "It's done"
    with pytest.raises(ValueError):
        parse_watch("화면에 '완료' 또는 '실패'가 뜨면")
    assert parse_watch("매일 9시") is None
    for bad in ("비가 오면", "다운로드에 꽃이 생기면", "없는곳에 파일이 생기면", "화면에 a가 뜨면"):
        with pytest.raises(ValueError):
            parse_watch(bad, home)


def test_a_new_file_counts_once_it_is_whole(home):
    d = home / "Downloads"
    w = FileWatch(parse_watch("다운로드에 PDF가 생기면", home))
    assert w.look() == ""
    (d / "new.pdf.crdownload").write_text("x")
    (d / "new.pdf").write_text("x")
    assert w.look() == ""
    (d / "new.pdf").write_text("xx")
    assert w.look() == "" and w.look() == "new.pdf" and w.look() == ""


def test_a_folder_out_of_reach_is_not_an_empty_one(home):
    d = home / "Downloads"
    w = FileWatch(parse_watch("다운로드에 PDF가 생기면", home))
    d.rename(home / "away")
    assert w.look() == ""
    (home / "away").rename(d)
    assert w.look() == "" and w.look() == ""


def test_files_that_come_during_a_run_are_named_not_run(home):
    d = home / "Downloads"
    w = FileWatch(parse_watch("다운로드에 PDF가 생기면", home))
    (d / "merged.pdf").write_text("x")
    assert w.after_run() == ["merged.pdf"] and w.look() == "" and w.look() == ""


def test_a_schedule_that_only_tells_misses_no_file(home):
    d = home / "Downloads"
    store = Schedules(home / "s.json")
    store._save([{"id": 1, "made": 1, "when": parse_watch("다운로드에 PDF가 생기면", home), "task": "알려줘"}])
    told, ticks = [], []

    def happened(item, what):
        told.append(what)
        (d / "new2.pdf").write_text("x") if len(told) == 1 else None

    def sleep(_):
        ticks.append(1)
        if len(ticks) == 1:
            (d / "new1.pdf").write_text("x")
        if len(ticks) > 8:
            store._save([])

    wait_and_run(1, store, happened, sleep=sleep, only_tells=lambda item: True)
    assert told == ["new1.pdf", "new2.pdf"]


def test_a_number_used_again_does_not_wake_the_old_watcher(home):
    store = Schedules(home / "s.json")
    store._save([{"id": 1, "made": 1, "when": {"kind": "watch", "what": "file"}, "task": "정리"}])

    class Never:
        look = staticmethod(lambda: "x")

    assert wait_and_run(1, store, pytest.fail, watch=Never(), sleep=lambda _: store.update(1, made=2)) == 0


def test_undo_touches_only_its_own_batch(desk, home, monkeypatch):
    from triple import files

    monkeypatch.setattr(files, "_known", lambda n: home / files._KOREAN.get(n, n) if n in files._KOREAN or n in files._KOREAN.values() else None)
    t, _, _, _ = desk()
    files.carry_out(files.plan([{"from": "다운로드/a.pdf", "to": "문서/a.pdf"}], home))  # yesterday
    monkeypatch.setattr(files, "_move", lambda *a: (_ for _ in ()).throw(OSError("in use")))
    t.move_files([{"from": "다운로드/b.pdf", "to": "문서/b.pdf"}])
    monkeypatch.undo()
    assert t.undo_last().startswith("The last step cannot") and (home / "Documents/a.pdf").exists()


def test_the_api_agent_asks_too():
    from test_core import FakeExecutor, FakeScreen, RecordingOverlay
    from triple.actions import ActionError
    from triple.agent import Agent
    from triple.config import Config
    from triple.guard import Guard
    from test_fast_paths import UIA

    ex, ov = FakeExecutor(), RecordingOverlay(approve=False)
    a = Agent(Config(live=True, confirm_seconds=0), None, FakeScreen(), ex, ov, Guard())
    a._checks()._uia = UIA(E("결제하기"))
    with pytest.raises(ActionError, match="declined"):
        a._computer("left_click", {"coordinate": [5, 5]})
    a.executor.mouse = type("M", (), {"position": (5, 5)})
    with pytest.raises(ActionError, match="declined"):
        a._computer("left_click", {})  # where the pointer is
    assert ex.calls == []


def test_esc_in_the_middle_of_careful_typing_ends_the_agent():
    from test_core import FakeExecutor, FakeScreen, RecordingOverlay
    from triple.actions import ActionError
    from triple.agent import Agent
    from triple.config import Config
    from triple.direct import STOPPED
    from triple.guard import Guard
    from test_fast_paths import UIA

    a = Agent(Config(live=True, confirm_seconds=0), None, FakeScreen(), FakeExecutor(), RecordingOverlay(), Guard())
    a._checks()._uia = UIA()
    a._checks()._type_with_care = lambda rt, text: STOPPED
    with pytest.raises(ActionError):
        a._computer("type", {"text": "a\tb\n"})
    assert a.guard.stopped


def test_text_counts_when_there_is_more_of_it_than_before():
    seen = ["완료 목록"]
    w = TextWatch({"text": "완료"}, lambda: seen)
    assert not w.look()
    seen.append("설치 완 료")
    assert w.look() and not w.look()


def test_waiting_ends_with_the_schedule_and_does_not_run_away(home):
    store = Schedules(home / "s.json")
    store._save([{"id": 1, "when": {"kind": "watch", "what": "file"}, "task": "정리", "live": False}])

    class Always:
        def look(self):
            return "x.pdf"

        def after_run(self):
            pass

    turns = []

    def sleep(_):
        turns.append(1)
        if len(turns) > 50:
            store.remove(1)

    assert wait_and_run(1, store, lambda item, what: None, watch=Always(), sleep=sleep, clock=lambda: 0.0) \
        == watchfor.MAX_RUNS_AN_HOUR


def test_only_telling_asks_nobody_and_is_done_once(home):
    store, said, ran = Schedules(home / "s.json"), [], []
    runner = lambda script: ran.append(script) or type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})  # noqa: E731
    schedule_task("화면에 '완료'가 뜨면", "알려줘", runner=runner, store=store)
    assert "IgnoreNew" in ran[0] and "-Hours 0" in ran[0]
    run_scheduled(1, store=store, notify=said.append, runner=runner, home=home, what="완료",
                  session_factory=lambda *a: pytest.fail("Claude is not needed"))
    assert said == ["화면에 '완료' 떴어요."] and store.all() == []
    assert "-Hours 2" in register_script(1, {"kind": "daily", "time": "09:00"})


# the phone ----------------------------------------------------------------------------------------------
def test_the_phone_is_off_until_paired_and_gets_no_secrets():
    calls = []

    def call(token, method, **params):
        calls.append((method, params))
        return {"result": [{"message": {"chat": {"id": 7, "type": "private", "first_name": "나"}}}]}

    assert phone.send("끝", call) is False and calls == []
    with pytest.raises(ValueError):
        phone.set_up("아무거나", call)
    assert phone.set_up("123456789:" + "A" * 35, call) == "나" and phone.is_on()
    calls.clear()
    phone.send("비밀번호: hunter2", call)
    assert "hunter2" not in str(calls) and calls[0][1]["chat_id"] == 7
    phone.turn_off()
    assert not phone.is_on()


def test_an_error_never_shows_the_key(monkeypatch):
    token = "123456789:" + "A" * 35
    monkeypatch.setattr(phone.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError(token)))
    with pytest.raises(RuntimeError) as err:
        phone._call(token, "getUpdates")
    assert token not in str(err.value) and err.value.__suppress_context__


# windows --------------------------------------------------------------------------------------------------
@pytest.fixture
def two(desk, monkeypatch):
    import triple.screen

    monkeypatch.setattr(apps, "visible_windows", lambda: {11: "보고서 - Word", 22: "메모장"})
    monkeypatch.setattr(apps, "window_center", lambda h: (100, 100) if h == 11 else (2500, 100))
    monkeypatch.setattr(apps, "bring_forward", lambda h: True)
    monkeypatch.setattr(triple.screen, "list_monitors", lambda: [
        {"left": 0, "top": 0, "width": 1920, "height": 1080}, {"left": 1920, "top": 0, "width": 1920, "height": 1080}])
    return desk


def test_a_window_on_another_monitor(two):
    t, uia, _, _ = two()
    used = []
    t._use_monitor = used.append
    assert "메모장 (monitor 2)" in t.use_window()
    assert "monitor 2" in t.use_window("메모장") and used == [2]
    t.use_window("word")
    assert used == [2] and t.use_window("없음").startswith("No window")


def test_background_work_does_not_wait_for_the_user_or_take_the_front(two, tmp_path, monkeypatch):
    from triple.runtime import write_mode

    t, uia, _, _ = two(E("저장"))
    monkeypatch.setattr(apps, "bring_forward", lambda h: pytest.fail("the user's window stays in front"))
    t._mode_file, t._approved = tmp_path / "mode.json", "background"
    write_mode("background", t._mode_file)
    assert "behind the user's own" in t.use_window("메모장") and uia.target == 22
    t.rt.guard.wait_while_user_active = lambda on_pause=None: pytest.fail("waited for the user")
    assert t.press_element("저장").startswith("pressed")
    t.list_elements()
    assert t.click(5, 5).startswith("Error: the chosen window is behind")
    write_mode("drive", t._mode_file)
    t.list_elements()
    assert uia.target == 0


def test_two_steps_are_one_look(desk):
    t, uia, _, _ = desk(E("파일"), E("저장", rect=(200, 0, 300, 30)), E("닫기", rect=(400, 0, 500, 30)))
    looks = []

    def named(*texts, limit=4000):
        looks.append(texts)
        return [e for e in uia.elements if any(x in e.name for x in texts)]

    uia.elements_named = named
    said = t.do_steps([{"action": "press_element", "text": x} for x in ("파일", "저장", "닫기")])
    assert uia.invoked == ["파일", "저장", "닫기"], said
    assert looks == [("파일", "저장"), ("저장", "닫기"), ("닫기",)]


def test_a_busy_folder_loses_no_file(home):
    from triple import watchfor

    d = home / "Downloads"
    store = Schedules(home / "s.json")
    store._save([{"id": 1, "made": 1, "when": parse_watch("다운로드에 PDF가 생기면", home), "task": "정리"}])
    seen, now = [], [0.0]

    def sleep(_):
        now[0] += 100
        n = int(now[0] // 250)
        new = d / f"f{n:03}.pdf"
        new.write_text("x") if n < 30 and not new.exists() else None
        if now[0] > 9000:
            store._save([])

    wait_and_run(1, store, lambda item, what: seen.append(what), sleep=sleep, clock=lambda: now[0])
    assert len(seen) > watchfor.MAX_RUNS_AN_HOUR  # and all that came while it waited
    assert {f"f{n:03}.pdf" for n in range(1, 30)} <= set(", ".join(seen).split(", "))


def test_programs_with_trouble_are_counted(tmp_path):
    from triple.steps import StepLog

    log = StepLog(tmp_path / "s.jsonl")
    for app, result in (("a.exe", "OK"), ("a.exe", "Error: x"), ("b.exe", "Error: x"), ("b.exe", "Error: y"),
                        ("c.exe", "The user declined: x"), ("", "Error")):
        log.add("press_element", "저장", result, app)
    assert log.trouble() == [("b.exe", 2, 2), ("a.exe", 1, 2)]


def test_the_monitor_check_tells_a_wrong_place():
    from PIL import Image

    from triple.monitors import check_monitors
    from triple.screen import Geometry

    mons = [{"left": 0, "top": 0, "width": 1000, "height": 800}, {"left": -1000, "top": -100, "width": 1000, "height": 800}]

    class Screen:
        def __init__(self, monitor_index):
            m = mons[monitor_index - 1]
            self.geometry = Geometry(m["left"], m["top"], m["width"], m["height"], 0.5)

        def screenshot(self):
            return Image.new("RGB", self.geometry.shot_size)

    class Mouse:
        position = (7, 7)

    mouse = Mouse()
    good, lines = check_monitors(mouse, Screen, mons, sleep=lambda s: None)
    assert good and mouse.position == (7, 7) and len(lines) == 2

    class Stuck:  # Windows keeps the pointer on the first monitor
        at = (7, 7)
        position = property(lambda self: self.at, lambda self, p: setattr(self, "at", (max(0, p[0]), max(0, p[1]))))

    good, lines = check_monitors(Stuck(), Screen, mons, sleep=lambda s: None)
    assert not good and lines[0].startswith("  ok") and "FAIL monitor 2" in lines[1]
