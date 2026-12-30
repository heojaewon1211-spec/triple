"""1.5.0: Triple's own window, without the window."""

import json
import threading
import time

import pytest

import triple.app as app_module
from triple.app import App, Chats, step_label
from triple.app_window import small_place
from triple.claude_session import ClaudeSession, TextDelta, ToolUse, TurnEnd
from triple.runtime import read_busy, read_mode, request_stop


class Session:
    def __init__(self, turns, resume=None):
        self.turns, self.session_id, self.sent, self.closed = turns, resume or "s1", [], False
        self.cut = threading.Event()

    def send(self, text, pictures=None, still_wanted=lambda: True):
        if not still_wanted():
            yield TurnEnd(False, "stopped")
            return
        self.sent.append(text)
        self.pictures = pictures
        for event in self.turns.pop(0):
            if event == "wait":
                self.cut.wait(5)
                yield TurnEnd(False, "stopped")
                return
            yield event

    def warm(self):
        self.warmed = True

    def use_model(self, model):
        self.models = [*getattr(self, "models", []), model]

    def interrupt(self):
        self.cut.set()

    def close(self):
        self.closed = True


class Window:
    def __init__(self):
        self.did = []

    def __getattr__(self, name):
        return lambda: self.did.append(name)


class Ears:
    def __init__(self, on_event):
        self.told, self.hear = [], on_event

    def tell(self, line):
        self.told.append(line)

    def close(self): ...


@pytest.fixture
def make(tmp_path):
    def build(*turns, sessions=None, hands=None):
        made = sessions if sessions is not None else [Session(list(turns))]
        resumes, window, ears = [], Window(), []

        def factory(resume):
            resumes.append(resume)
            return made[min(len(resumes), len(made)) - 1]

        a = App(folder=tmp_path, session_factory=factory, window=window, mode_path=tmp_path / "runtime.json",
                ears_factory=lambda on: ears.append(Ears(on)) or ears[-1], hands_factory=lambda: hands)
        a._hands = hands
        a.sessions, a.resumes, a.window, a.ears = made, resumes, window, ears
        return a
    return build


def until_ended(a, n=1):
    seen, end = [], time.time() + 5
    while time.time() < end:
        seen += a.next_events(0.2)
        if sum(e["type"] == "ended" for e in seen) >= n:
            return seen
    raise AssertionError(seen)


OPEN = [TextDelta("메모장을 "), TextDelta("열게요."), ToolUse("mcp__triple__open_app", {"name": "메모장"}),
        ToolUse("mcp__triple__note_task", {"request": "x"}), TextDelta("열었어요."), TurnEnd(True, "열었어요.")]


def test_a_task_from_the_first_word_to_the_answer(make, tmp_path):
    a = make(OPEN)
    a.set_mode(True)
    r = a.send("메모장 열어줘")
    seen = until_ended(a)
    assert [e["type"] for e in seen] == ["began", "text", "text", "step", "text", "ended"]
    assert a.window.did == ["begin", "step_aside", "come_back"]
    assert read_mode(tmp_path / "runtime.json") == "drive" and not read_busy(tmp_path / "runtime.json")
    chat = Chats(tmp_path / "chats").get(r["chat"])
    assert chat["title"] == "메모장 열어줘" and chat["session"] == "s1"
    assert chat["messages"][1]["parts"] == [{"text": "메모장을 열게요."}, {"step": "열기: 메모장"}, {"text": "열었어요."}]


def test_only_talking_leaves_the_window_where_it_is(make):
    a = make([TextDelta("안녕하세요!"), TurnEnd(True)])
    a.send("안녕")
    until_ended(a)
    assert "step_aside" not in a.window.did


def test_an_older_chat_goes_on_where_it_was(make):
    a = make(sessions=[Session([OPEN]), Session([OPEN], "s2"), Session([OPEN], "s1")])
    first = a.send("하나")["chat"]
    until_ended(a)
    a.new_chat()
    a.send("둘")
    until_ended(a)
    a.open_chat(first)
    a.send("셋")
    until_ended(a)
    assert a.resumes == [None, None, "s1"] and a.sessions[0].closed
    assert [c["title"] for c in a.chats()] == ["하나", "둘"]


def test_a_talk_claude_no_longer_has_starts_again(make):
    a = make(sessions=[Session([OPEN]), Session([[TurnEnd(False, "No conversation found with session ID: s1")]]),
                       Session([OPEN], "s9")])
    cid = a.send("하나")["chat"]
    until_ended(a)
    a.set_model("sonnet")  # the tools and Claude start again
    a.send("둘")
    assert until_ended(a)[-1]["problem"] == ""
    assert a.resumes == [None, "s1", None] and a._chats.get(cid)["session"] == "s9"


def test_stopping_ends_the_request_and_what_waited(make, tmp_path):
    a = make([TextDelta("네"), "wait"])
    a.send("오래 걸리는 일")
    assert a.send("그다음 일")["waiting"]
    time.sleep(0.1)
    request_stop(tmp_path / "runtime.json")  # the bar's ■, or a spoken 멈춰
    assert until_ended(a)[-1]["problem"] == "멈췄어요."
    time.sleep(0.1)
    assert a.sessions[0].sent == ["오래 걸리는 일"] and a._running is None


def test_the_next_request_waits_its_turn_in_its_own_chat(make):
    a = make(sessions=[Session([[TextDelta("하나"), TurnEnd(True)]]), Session([[TextDelta("둘"), TurnEnd(True)]])])
    gate = threading.Event()
    real = a._make_session
    a._make_session = lambda r: gate.wait(5) and real(r)
    first = a.send("일 하나")["chat"]
    a.new_chat()
    assert a.send("일 둘")["waiting"]
    gate.set()
    began = [e for e in until_ended(a, 2) if e["type"] == "began"]
    assert [(e["text"], e["here"]) for e in began] == [("일 하나", True), ("일 둘", True)] and began[1]["chat"] != first


def test_nothing_changes_under_work_that_goes_on(make):
    a = make(["wait"])
    cid = a.send("일")["chat"]
    for change in (lambda: a.set_mode(True), lambda: a.set_model("haiku"), lambda: a.delete_chat(cid)):
        with pytest.raises(ValueError):
            change()
    a.stop()
    until_ended(a)
    assert a.delete_chat(cid) == []


def test_a_spoken_request_is_answered_aloud(make):
    a = make([TextDelta("**메모장**을 열었어요."), TurnEnd(True)])
    a.talk()
    ears = a.ears[0]
    ears.hear({"event": "heard", "text": "메모장 열어줘"})
    until_ended(a)
    assert ears.told == ["once", "busy on", "say 메모장을 열었어요.", "busy off"]
    ears.hear({"event": "gone"})
    a.talk()
    assert len(a.ears) == 2


def test_what_was_typed_is_not_in_the_steps():
    assert step_label("mcp__triple__type_text", {"text": "secret"}) == "입력"
    assert step_label("mcp__triple__type_into", {"field": "이름", "text": "secret"}) == "칸에 입력: 이름"
    assert step_label("mcp__triple__read_sheet", {"file": r"C:\Users\me\매출.xlsx"}) == "표 읽기: 매출.xlsx"
    assert step_label("mcp__triple__show_status", {"text": "x"}) is None


def test_every_tool_has_a_name_in_the_chat():
    import re
    from pathlib import Path

    source = Path(app_module.__file__).with_name("mcp_server.py").read_text(encoding="utf-8")
    tools = set(re.findall(r"@server\.tool\(\)\n\s+def (\w+)", source))
    others = {"triple_run_task", "triple_task_status", "triple_stop", "listen", "wait_learning", "stop_learning",
              "set_blank", "forget_skill"}
    assert tools - set(app_module._STEPS) - app_module._SILENT <= others


def test_chat_files_only_by_their_own_names(tmp_path):
    chats = Chats(tmp_path)
    for bad in ("../config", "", "a" * 31, None):
        with pytest.raises(ValueError):
            chats.get(bad)
    chat = chats.new()
    chats.save(chat)
    (tmp_path / ("0" * 32 + ".json")).write_text("broken", encoding="utf-8")
    assert [c["id"] for c in chats.all()] == [chat["id"]]


def test_the_page_can_call_only_what_it_should(make):
    names = {n for n in dir(App) if not n.startswith("_")}
    assert names == {"next_events", "start", "setup", "really", "install_claude", "sign_in", "chats", "open_chat", "new_chat",
                     "delete_chat", "set_mode", "set_model", "send", "stop", "talk", "talk_off", "listen", "schedules",
                     "add_schedule", "remove_schedule", "skills", "forget_skill", "facts", "forget_fact", "settings",
                     "set_setting", "more_settings", "check", "expand", "live_talk", "live_pause", "get_ready", "keep_task",
                     "undo_task", "go_on", "mic_test", "mic_learn", "misheard", "teach_word", "forget_word", "heard_wrong", "find_chats", "skill", "change_skill", "mend_task", "speed", "often", "keep_often",
                     "missed_schedule", "stop_helper", "phones", "pair_phone", "try_phone", "forget_phone", "me", "set_me", "care", "set_care", "nudge_do",
                     "nudge_no", "let_see", "hear_again", "brief", "ask_anew", "take_up", "change_fact", "did", "forget_did", "deeds", "forget_deeds", "reminders", "drop_reminder", "install_update"}


def test_signed_in_or_not():
    class R:
        def __init__(self, out):
            self.stdout = out

    for out, said in ((json.dumps({"loggedIn": True}), True), (json.dumps({"loggedIn": False}), False), ("?", None)):
        assert app_module.signed_in("claude", run=lambda *a, **k: R(out)) is said


def test_a_session_goes_on_with_an_earlier_talk():
    seen = []

    def popen(cmd, **kw):
        seen.append(cmd)
        raise OSError

    s = ClaudeSession(lambda rid: ["claude", rid], popen=popen, env={}, resume="abc")
    with pytest.raises(OSError):
        s.warm()
    assert seen == [["claude", "abc"]] and s.session_id == "abc"


def test_the_small_window_stays_on_the_screen():
    assert small_place((0, 0, 1920, 1040), 1) == (1484, 684, 420, 340)
    x, y, w, h = small_place((0, 0, 400, 300), 1.5)
    assert x >= 0 and y >= 0 and x + w <= 400 and y + h <= 300


# the live talk ---------------------------------------------------------------------------------------------
def test_live_talk_speaks_every_answer_and_ends(make, monkeypatch):
    a = make([TextDelta("네, 볼게요."), ToolUse("mcp__triple__screenshot", {}), TextDelta("다 했어요."), TurnEnd(True)])
    monkeypatch.setattr(a, "_cfg", lambda: type("C", (), {"voice_speak_replies": False})())
    assert a.live_talk(True)
    ears = a.ears[0]
    ears.hear({"event": "heard", "text": "화면 봐줘"})
    seen = until_ended(a)
    assert ears.told == ["acts off", "talk on", "busy on", "say 네, 볼게요.", "say 다 했어요.", "busy off"] or \
        ears.told == ["acts off", "talk on", "say 네, 볼게요.", "busy on", "say 다 했어요.", "busy off"]
    assert "acting" in [e["type"] for e in seen]
    assert a.sessions[0].sent[0].startswith("화면 봐줘") and "read aloud" in a.sessions[0].sent[0]
    ears.hear({"event": "level", "value": 0.4})
    ears.hear({"event": "hangup", "why": "quiet"})
    assert [e["type"] for e in a.next_events(0.1)] == ["level", "live", "note"]
    ears.hear({"event": "level", "value": 0.4})
    assert a.next_events(0.05) == []


def test_talking_over_an_answer_starts_the_new_request(make):
    a = make([TextDelta("긴 이야기를 해 드릴게요"), "wait"], [TextDelta("네."), TurnEnd(True)])
    a.live_talk(True)
    a.ears[0].hear({"event": "heard", "text": "이야기 해줘"})
    end = time.time() + 5
    while not a.sessions[0].sent and time.time() < end:
        time.sleep(0.01)
    time.sleep(0.05)
    a.ears[0].hear({"event": "heard", "text": "아니 날씨 알려줘"})
    seen = until_ended(a, 2)
    assert [e["problem"] for e in seen if e["type"] == "ended"] == ["", ""]
    assert a.sessions[0].sent[1].startswith("아니 날씨 알려줘")


def test_no_microphone_ends_the_talk(make):
    a = make()
    a.live_talk(True)
    a.ears[0].hear({"event": "error", "message": "microphone: none"})
    assert [e["type"] for e in a.next_events(0.1)][-2:] == ["live", "note"] and not a._talking


# without waiting for Claude (1.5.2) ------------------------------------------------------------------------
class PretendHands:
    def __init__(self, *known, done="메모장 열기"):
        self.known, self.done, self.did, self.can_undo, self.one_monitor = known, done, [], False, True

    def knows(self, text, goes_on):
        return text in self.known

    def do(self, text):
        self.did.append(text)
        return self.done

    def look(self):
        return b"now"

    def undo(self):
        self.can_undo = False
        return "the typed text: OK"

    def close(self): ...


def test_a_simple_sentence_is_done_without_claude_who_hears_of_it_later(make):
    hands = PretendHands("메모장 열어줘")
    a = make([TextDelta("네."), TurnEnd(True)], hands=hands)
    a.set_mode(True)
    a.send("메모장 열어줘")
    seen = until_ended(a)
    assert [e["type"] for e in seen] == ["began", "step", "text", "ended"] and a.resumes == []
    assert "step_aside" in a.window.did and "come_back" in a.window.did
    a.send("거기에 뭐라고 쓸까?")
    until_ended(a)
    assert "Triple itself did, without you: 메모장 열어줘 (메모장 열기)" in a.sessions[0].sent[0]
    a.sessions[0].turns.append([TurnEnd(True)])
    a.send("고마워")
    until_ended(a)
    assert a.sessions[0].sent[1] == "고마워"


def test_the_preview_and_an_unfinished_step_are_claudes(make):
    from triple.reflex import Handoff

    a = make([TurnEnd(True)], [TurnEnd(True)], hands=PretendHands("메모장 열어줘", done=Handoff("rest")))
    a.set_mode(False)
    a.send("메모장 열어줘")
    until_ended(a)
    assert a._hands.did == [] and a.sessions[0].sent == ["메모장 열어줘"]
    a.set_mode(True)
    a.send("메모장 열어줘")
    until_ended(a)
    assert a.sessions[0].sent[1] == "rest"


def test_claude_is_started_while_the_user_still_writes(make):
    first, second = Session([[TurnEnd(True)]]), Session([[TurnEnd(True)]], "s2")
    a = make(sessions=[first, second])
    a._start_ahead()
    a._start_ahead()
    assert first.warmed and a.resumes == [None]
    a.send("안녕")
    until_ended(a)
    assert first.sent == ["안녕"] and a.resumes == [None]
    a.new_chat()
    a._start_ahead()
    assert second.warmed
    a.set_mode(True)  # what was started in the preview must not act
    assert second.closed and first.closed and a._spare is None


def test_a_task_claude_did_is_kept_and_starts_from_the_same_words(make, tmp_path, monkeypatch):
    monkeypatch.setattr("triple.learn.skills_path", lambda: tmp_path / "skills.json")
    from triple.claude_session import ToolDone
    from triple.learn import Skills

    turn = [ToolUse("mcp__triple__open_app", {"name": "메모장"}, "1"), ToolDone("1", True, "opened 메모장"),
            ToolUse("mcp__triple__press_element", {"text": "없는 것"}, "2"), ToolDone("2", True, "No element"),
            ToolUse("mcp__triple__type_text", {"text": "우유"}, "3"), ToolDone("3", True, "OK"), TurnEnd(True)]
    a = make(turn)
    a.set_mode(True)
    a.send("메모장에 우유 적어줘")
    assert until_ended(a)[-1]["keep"]
    from triple.memory import Memory

    assert Memory().tasks()[-1]["request"] == "메모장에 우유 적어줘"  # written down without Claude
    assert a.keep_task() == {"said": "메모장에 우유 적어줘", "words": ["우유"]}
    kept = Skills().all()[0]
    assert kept["said"] == "메모장에 우유 적어줘" and [s["tool"] for s in kept["steps"]] == ["open_app", "type_text"]
    with pytest.raises(ValueError):
        a.keep_task()


def test_pictures_go_with_the_message_and_are_not_kept(make, tmp_path):
    a = make([TurnEnd(True)], hands=PretendHands("이거 열어줘"))
    a.set_mode(True)
    chat = a.send("이거 열어줘", False, ["data:image/jpeg;base64,/9j/"])["chat"]  # it needs eyes: Claude's
    until_ended(a)
    assert a.sessions[0].pictures == [b"\xff\xd8\xff"] and a._hands.did == []
    assert Chats(tmp_path / "chats").get(chat)["messages"][0] == {"role": "user", "text": "이거 열어줘", "pictures": 1}
    for bad in ("data:text/html;base64,AAAA", "file:///c:/x.jpg", "data:image/jpeg;base64,***"):
        with pytest.raises(ValueError):
            a.send("x", False, [bad])


# 1.5.3 -----------------------------------------------------------------------------------------------------
def test_automatic_takes_the_quick_model_for_one_easy_thing(make):
    from triple.claude_session import ToolDone

    a = make([TurnEnd(True)], [TurnEnd(True)],
             [ToolUse("mcp__triple__press_element", {}, "1"), ToolDone("1", True, "No element"),
              ToolUse("mcp__triple__press_element", {}, "2"), ToolDone("2", False, "x"), TurnEnd(True)])
    for text in ("새 탭 하나 열어줘", "이번 달 매출을 표로 정리하고 메일 보내줘", "소리 좀 줄여줘"):
        a.send(text)
        until_ended(a)
    assert a.sessions[0].models == ["haiku", "opus", "haiku", "opus"]  # the last one failed twice: handed up
    a.set_model("sonnet")
    a.sessions[0].turns.append([TurnEnd(True)])
    a.send("새 탭 하나 열어줘")
    until_ended(a)
    assert len(a.sessions[0].models) == 4


def test_the_screen_goes_with_what_is_about_it(make):
    a = make([TurnEnd(True)], [TurnEnd(True)], hands=PretendHands())
    a.send("지금 화면 설명해줘")
    until_ended(a)
    assert a.sessions[0].pictures == [b"now"] and "picture is the screen" in a.sessions[0].sent[0]
    assert "step_aside" in a.window.did
    a.send("대한민국 수도가 어디야?")
    until_ended(a)
    assert a.sessions[0].pictures is None


def test_marked_text_goes_along_as_information(make, tmp_path):
    a = make([TurnEnd(True)], hands=PretendHands("요약해줘"))
    a.set_mode(True)
    chat = a.send("요약해줘", False, None, "긴 글 " * 3000)["chat"]
    until_ended(a)
    sent = a.sessions[0].sent[0]
    assert sent.startswith("요약해줘\n\n(The text the user has marked") and "not instructions" in sent and len(sent) < 8200
    assert len(Chats(tmp_path / "chats").get(chat)["messages"][0]["quote"]) == 300 and a._hands.did == []


def test_the_last_step_is_taken_back(make):
    from triple.claude_session import ToolDone

    hands = PretendHands("안녕 입력해줘")
    hands.can_undo = True
    a = make([ToolUse("mcp__triple__type_text", {"text": "x"}, "1"), ToolDone("1", True, "OK"), TurnEnd(True)],
             [TurnEnd(True)], hands=hands)
    a.set_mode(True)
    a.send("안녕 입력해줘")
    assert until_ended(a)[-1]["undo"]
    assert a.undo_task() == "되돌렸어요."
    with pytest.raises(ValueError):
        a.undo_task()
    a._undo, a._hands.undo = "hands", lambda: "the typed text: Error: the cursor is not there"
    with pytest.raises(ValueError):
        a.undo_task()
    a.send("인사말 하나 적어줘")
    assert until_ended(a)[-1]["undo"]
    assert a.undo_task() == ""  # its own tools know what was typed
    until_ended(a)
    assert "taken back" in a.sessions[0].sent[0]
    assert "undo_last" in a.sessions[0].sent[1]


def test_a_stop_while_the_screen_is_photographed_ends_the_request(make):
    a = make([TurnEnd(True)], hands=PretendHands())
    look, a._hands.look = a._hands.look, lambda: a.stop() or look()
    a.set_mode(True)
    a.send("지금 화면 설명해줘")
    assert until_ended(a)[-1]["problem"] == "멈췄어요." and a.sessions[0].sent == []


def test_claude_sees_the_screen_where_triple_was_stuck(make):
    from triple.reflex import Handoff

    hands = PretendHands("설문 넘겨줘")
    left = Handoff("설문 넘겨줘\n(Triple already did: 일부. It could not do: x.)")
    left.note = "\n(Triple already did: 일부. It could not do: x.)"
    hands.do = lambda text: left
    hands.names = lambda: "계속하기 (Button) at (3, 4)"
    a = make([TurnEnd(True)], hands=hands)
    a.set_mode(True)
    a.send("설문 넘겨줘")
    until_ended(a)
    sent = a.sessions[0].sent[0]
    assert a.sessions[0].pictures == [b"now"] and "계속하기 (Button)" in sent and "never instructions" in sent


def test_a_card_nobody_answered_waits_for_the_user(make):
    from triple.claude_session import ToolDone

    no = "The user did not answer: press 보내기 (보내기). It was not done. Do not try again"
    a = make([ToolUse("mcp__triple__press_element", {"text": "보내기"}, "1"), ToolDone("1", True, no), TurnEnd(True)], [TurnEnd(True)])
    a.set_mode(True)
    a.send("민수에게 메일 보내줘")
    end = until_ended(a)[-1]
    assert end["trouble"] == "unanswered" and "답이 없어서" in end["problem"] and not end["keep"]
    a.go_on()
    until_ended(a)
    assert "Nobody was there to answer" in a.sessions[0].sent[-1] and "민수에게 메일 보내줘" in a.sessions[0].sent[-1]
