from triple.config import Config, load_config


def test_voice_config_defaults():
    cfg = Config()
    assert (cfg.voice_model, cfg.voice_language, cfg.voice_speak_replies) == ("small", "ko", True)


def test_voice_config_from_toml(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('voice_model = "medium"\nvoice_language = "en"\nvoice_speak_replies = false\n', encoding="utf-8")
    cfg = load_config(p)
    assert (cfg.voice_model, cfg.voice_language, cfg.voice_speak_replies) == ("medium", "en", False)


# Task 5: the loop ------------------------------------------------------------------------
from triple.claude_session import TextDelta, ToolUse, TurnEnd  # noqa: E402
from triple.guard import Guard  # noqa: E402
from triple.overlay import BaseOverlay  # noqa: E402
from triple.voice import VoiceLoop  # noqa: E402


class FakeSession:
    def __init__(self, *turns):
        self.turns, self.sent, self.interrupts = list(turns), [], 0
        self.during = None

    def send(self, text, images=None):
        self.sent.append(text)
        self.images = getattr(self, "images", []) + [images]
        for ev in self.turns.pop(0) if self.turns else [TurnEnd(True, "")]:
            if self.during:
                self.during()
            yield ev

    def interrupt(self):
        self.interrupts += 1


class FakeRecorder:
    def __init__(self, seconds=1.0):
        self.seconds, self.started = seconds, 0
        self.level = 0.0

    def start(self):
        self.started += 1

    def stop(self):
        return b"\0\0" * int(16000 * self.seconds), self.seconds


class FakeTranscriber:
    def __init__(self, text):
        self.text = text

    def transcribe(self, audio):
        return self.text


class FakeSpeech:
    def __init__(self):
        self.said, self.cuts = [], 0

    def say(self, s):
        self.said.append(s)

    def cut(self):
        self.cuts += 1


class Pill(BaseOverlay):
    def __init__(self):
        self.states, self.texts = [], []

    def set_state(self, state):
        super().set_state(state)
        self.states.append(state)

    def status(self, text):
        self.texts.append(text)


def make_loop(text="메모장 열어줘", turns=(), seconds=1.0, speak=True):
    session, speech, pill, guard = FakeSession(*turns), FakeSpeech(), Pill(), Guard()
    loop = VoiceLoop(Config(voice_speak_replies=speak, voice_ack=False), session, FakeRecorder(seconds), FakeTranscriber(text),
                     speech, pill, guard, run_async=lambda fn: fn())
    return loop, session, speech, pill, guard


def test_hotkey_down_listens_and_cuts_speech():
    loop, _, speech, pill, _ = make_loop()
    loop.on_hotkey_down()
    assert pill.states[-1] == "listening" and speech.cuts == 1 and loop.recorder.started == 1


def test_too_short_recording_sends_nothing():
    loop, session, *_ = make_loop(seconds=0.1)
    loop.on_hotkey_down()
    loop.on_hotkey_up()
    assert session.sent == []


def test_blank_transcript_sends_nothing():
    loop, session, _, pill, _ = make_loop(text="  ")
    loop.on_hotkey_down()
    loop.on_hotkey_up()
    assert session.sent == [] and any("다시" in t for t in pill.texts)


def test_stop_word_interrupts_and_sends_nothing():
    loop, session, speech, pill, _ = make_loop(text="멈춰!")
    loop.on_hotkey_down()
    loop.on_hotkey_up()
    assert session.sent == [] and session.interrupts == 1 and speech.cuts >= 2 and pill.states[-1] == "stopped"


def test_request_is_sent_and_reply_spoken_in_sentences():
    turn = [TextDelta("메모장을 열"), TextDelta("게요. "), ToolUse("mcp__triple__click"), TextDelta("다 했어요."),
            TurnEnd(True, "메모장을 열게요. 다 했어요.")]
    loop, session, speech, pill, _ = make_loop(turns=[turn])
    loop.on_hotkey_down()
    loop.on_hotkey_up()
    assert session.sent == ["메모장 열어줘"]
    assert speech.said == ["메모장을 열게요.", "다 했어요."]
    assert "transcribing" in pill.states and "thinking" in pill.states and pill.states[-1] == "done"
    assert any("메모장 열어줘" in t for t in pill.texts)


def test_replies_not_spoken_when_turned_off():
    loop, _, speech, *_ = make_loop(turns=[[TextDelta("안녕하세요. "), TurnEnd(True, "")]], speak=False)
    loop.handle("안녕")
    assert speech.said == []


def test_failed_turn_shows_and_says_the_error():
    loop, _, speech, pill, _ = make_loop(turns=[[TurnEnd(False, "Invalid API key · Please run /login")]])
    loop.handle("안녕")
    assert pill.states[-1] == "error" and any("로그인" in s for s in speech.said)


def test_esc_esc_during_a_turn_interrupts_claude():
    loop, session, speech, pill, guard = make_loop(turns=[[TextDelta("하는 "), TextDelta("중. "), TurnEnd(True, "")]])
    session.during = guard.request_stop
    loop.handle("오래 걸리는 일")
    assert session.interrupts >= 1 and pill.states[-1] == "stopped" and not guard.stopped


def test_speaking_over_a_running_turn_replaces_it():
    loop, session, *_ = make_loop()
    loop._turn_running = True  # a previous turn is still going
    loop.handle("다른 거 해줘")
    assert session.interrupts == 1 and session.sent == ["다른 거 해줘"]


# Final review fixes -----------------------------------------------------------------------
import threading  # noqa: E402
import time  # noqa: E402


def test_what_claude_says_before_a_tool_is_spoken_before_the_tool_runs():
    order = []

    class OrderedSpeech(FakeSpeech):
        def say(self, s):
            order.append(("say", s))

    turn = [TextDelta("메모장을 열게요."), ToolUse("mcp__triple__click"), TextDelta("다 열었어요."), TurnEnd(True, "")]
    loop, session, _, pill, _ = make_loop(turns=[turn])
    loop.speech = OrderedSpeech()
    session.during = lambda: order.append(("event", None))
    loop.handle("메모장")
    says = [s for kind, s in order if kind == "say"]
    assert says == ["메모장을 열게요.", "다 열었어요."]
    first_say = order.index(("say", "메모장을 열게요."))
    assert first_say < 3  # spoken when the tool call arrives, not after the turn


def test_reply_is_muted_while_the_user_holds_the_key():
    turn = [TextDelta("말하는 중. "), TurnEnd(True, "")]
    loop, session, speech, *_ = make_loop(turns=[turn])
    session.during = lambda: loop.on_hotkey_down() if not loop.recorder.started else None
    loop.handle("x")
    assert speech.said == []


def test_esc_esc_while_idle_cuts_speech_and_is_not_kept():
    loop, session, speech, _, guard = make_loop(turns=[[TextDelta("네. "), TurnEnd(True, "")]])
    guard.request_stop()
    loop.poll_stop()
    assert speech.cuts == 1 and not guard.stopped
    loop.handle("다음 요청")
    assert session.sent == ["다음 요청"] and speech.said == ["네."]


def test_replacing_a_running_request_does_not_stall_or_lose_track():
    release = threading.Event()
    seen_running = []

    class Blocking(FakeSession):
        def send(self, text, images=None):
            self.sent.append(text)
            if text == "old":
                release.wait(5)
                yield TurnEnd(False, "stopped")
                return
            seen_running.append(loop._turn_running)
            yield TurnEnd(True, "")

        def interrupt(self):
            self.interrupts += 1
            release.set()

    loop, *_ = make_loop()
    loop.session = Blocking()
    t = threading.Thread(target=loop.handle, args=("old",))
    t.start()
    while not loop._turn_running:
        time.sleep(0.005)
    start = time.monotonic()
    loop.handle("new")
    t.join(2)
    assert time.monotonic() - start < 1
    assert seen_running == [True] and loop._turn_running is False


def test_missing_microphone_is_reported_not_fatal():
    loop, _, speech, pill, _ = make_loop()

    def broken():
        raise OSError("no input device")

    loop.recorder.start = broken
    loop.on_hotkey_down()  # must not raise into the keyboard hook
    assert pill.states[-1] == "error" and any("마이크" in s for s in speech.said)
    loop.on_hotkey_up()  # releasing after a failed start sends nothing
    assert loop.session.sent == []


# Live mode ------------------------------------------------------------------------------
class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def live_loop(text, turns=()):
    session, speech, pill, guard, clock = FakeSession(*turns), FakeSpeech(), Pill(), Guard(), Clock()
    loop = VoiceLoop(Config(live_window_seconds=10, voice_ack=False), session, FakeRecorder(), FakeTranscriber(text), speech, pill,
                     guard, run_async=lambda fn: fn(), clock=clock)
    loop.set_live(True)
    return loop, session, speech, pill, clock


def test_live_ignores_speech_that_does_not_call_triple():
    loop, session, *_ = live_loop("오늘 날씨 좋다")
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == []


def test_live_takes_a_request_that_calls_triple():
    loop, session, *_ = live_loop("트리플, 메모장 열어줘")
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["메모장 열어줘"]


def test_live_follow_up_inside_the_window_needs_no_wake_word():
    loop, session, _, _, clock = live_loop("트리플 메모장 열어줘", turns=[[TurnEnd(True, "")], [TurnEnd(True, "")]])
    loop.on_live_utterance(b"\0" * 32000)
    clock.t += 5
    loop.transcriber.text = "글자 크게 해줘"
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["메모장 열어줘", "글자 크게 해줘"]
    clock.t += 30
    loop.transcriber.text = "이건 혼잣말"
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["메모장 열어줘", "글자 크게 해줘"]


def test_bare_call_answers_and_opens_the_window():
    loop, session, speech, _, clock = live_loop("트리플!")
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == [] and speech.said == ["네?"]
    clock.t += 3
    loop.transcriber.text = "계산기 열어줘"
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["계산기 열어줘"]


def test_triples_own_voice_is_not_a_request():
    turn = [TextDelta("메모장을 열게요. "), TurnEnd(True, "")]
    loop, session, *_ = live_loop("트리플 메모장 열어줘", turns=[turn])
    loop.on_live_utterance(b"\0" * 32000)
    loop.transcriber.text = "메모장을 열게요"  # the speakers, heard by the mic, inside the window
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["메모장 열어줘"]


def test_talking_over_triple_cuts_its_speech():
    loop, _, speech, pill, _ = live_loop("x")
    loop.on_live_start()
    assert speech.cuts == 1 and pill.states[-1] == "listening"


def test_stop_word_in_the_window_stops():
    loop, session, speech, pill, clock = live_loop("트리플 메모장")
    loop.on_live_utterance(b"\0" * 32000)
    loop.transcriber.text = "멈춰"
    loop.on_live_utterance(b"\0" * 32000)
    assert session.interrupts >= 1 and pill.states[-1] == "stopped"


def test_turning_live_off():
    loop, _, _, pill, _ = live_loop("x")
    assert pill.states[-1] == "live"
    loop.set_live(False)
    assert loop.live is False and pill.states[-1] != "live"


class FakeListener:
    def __init__(self):
        self.running, self.starts, self.stops = False, 0, 0

    def start(self):
        self.running, self.starts = True, self.starts + 1

    def stop(self):
        self.running, self.stops = False, self.stops + 1


def test_live_switches_the_listener():
    loop, *_ = live_loop("x")
    li = FakeListener()
    loop.listener = li
    loop.set_live(False)
    loop.set_live(True)
    assert li.running and li.starts == 1 and li.stops == 1


def test_push_to_talk_pauses_live_listening_and_resumes_it():
    loop, session, *_ = live_loop("메모장 열어줘")
    li = FakeListener()
    loop.listener = li
    li.running = True
    loop.on_hotkey_down()
    assert not li.running
    loop.on_hotkey_up()
    assert li.running and session.sent == ["메모장 열어줘"]  # push-to-talk needs no wake word


# Live mode review fixes ------------------------------------------------------------------
def test_a_stopped_request_does_not_open_the_window():
    loop, session, *_ = live_loop("트리플 메모장 열어줘", turns=[[TurnEnd(False, "stopped")]])
    loop.on_live_utterance(b"\0" * 32000)
    loop.transcriber.text = "아 뭐야 이거"
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["메모장 열어줘"]


def test_stop_word_closes_the_window():
    loop, session, _, _, clock = live_loop("트리플 메모장", turns=[[TurnEnd(True, "")]])
    loop.on_live_utterance(b"\0" * 32000)
    loop.transcriber.text = "멈춰"
    loop.on_live_utterance(b"\0" * 32000)
    loop.transcriber.text = "혼잣말"
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["메모장"]


def test_uncalled_speech_during_a_running_request_is_ignored():
    loop, session, _, _, clock = live_loop("드라마 대사")
    loop.touch()
    loop._turn_running = True
    loop._last_request = ("메모장 열어줘", clock.t - 20)
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == [] and session.interrupts == 0


def test_a_request_split_by_a_pause_is_joined():
    loop, session, _, _, clock = live_loop("안녕이라고 써줘")
    loop.touch()
    loop._turn_running = True  # "트리플, 메모장 열고" is still being handled
    loop._last_request = ("메모장 열고", clock.t - 1)
    loop.on_live_utterance(b"\0" * 32000)
    assert session.interrupts == 1 and session.sent == ["메모장 열고 안녕이라고 써줘"]


def test_stop_word_works_outside_the_window_while_working():
    loop, session, _, pill, clock = live_loop("그만!")
    loop._turn_running = True
    clock.t += 100
    loop.on_live_utterance(b"\0" * 32000)
    assert session.interrupts >= 1 and pill.states[-1] == "stopped"


def test_recent_speech_is_safe_to_read_while_a_reply_streams():
    loop, *_ = live_loop("x")
    errors, done = [], threading.Event()

    def writer():
        for i in range(20000):
            loop._say(f"문장 {i}.")
        done.set()

    t = threading.Thread(target=writer)
    t.start()
    while not done.is_set():
        try:
            loop.recent_spoken()
        except RuntimeError as exc:
            errors.append(exc)
    t.join()
    assert errors == []


def test_instant_command_skips_claude():
    loop, session, _, pill, _ = live_loop("트리플, 스크롤 내려줘")
    done = []
    loop.instant = lambda text: done.append(text) or "스크롤 내림"
    loop.on_live_utterance(b"\0" * 32000)
    assert done == ["스크롤 내려줘"] and session.sent == []
    assert pill.texts[-1] == "스크롤 내림"


def test_not_an_instant_command_goes_to_claude():
    loop, session, *_ = live_loop("트리플, 메모장 열어줘")
    loop.instant = lambda text: None
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == ["메모장 열어줘"]


def test_instant_commands_wait_while_claude_works():
    loop, session, *_ = live_loop("트리플, 스크롤 내려")
    done = []
    loop.instant = lambda text: done.append(text) or "ok"
    loop._turn_running = True
    loop.on_live_utterance(b"\0" * 32000)
    assert done == [] and session.sent == ["스크롤 내려"]


def test_instant_commands_need_the_wake_word_in_live_mode():
    loop, session, *_ = live_loop("엔터", turns=[[TurnEnd(True, "")]])
    done = []
    loop.instant = lambda text: done.append(text) or "엔터"
    loop.touch()  # inside the follow-up window
    loop.on_live_utterance(b"\0" * 32000)
    assert done == [] and session.sent == ["엔터"]  # Claude judges it instead


def test_an_instant_command_counts_as_running():
    loop, session, *_ = live_loop("트리플, 스크롤 내려")
    seen = []
    loop.instant = lambda text: seen.append(loop._turn_running) or "스크롤 내림"
    loop.on_live_utterance(b"\0" * 32000)
    assert seen == [True] and loop._turn_running is False


def test_an_instant_command_does_not_reopen_the_window():
    loop, session, *_ = live_loop("트리플, 복사")
    loop.instant = lambda text: "복사" if "복사" in text else None
    loop.on_live_utterance(b"\0" * 32000)
    loop.transcriber.text = "혼잣말"
    loop.on_live_utterance(b"\0" * 32000)
    assert session.sent == []



def test_the_screen_goes_with_each_request():
    loop, session, *_ = make_loop()
    loop.screen_jpeg = lambda: b"jpg"
    loop.handle("메모장 열어줘")
    assert session.images == [[b"jpg"]]


def test_a_failed_screenshot_still_sends_the_request():
    loop, session, *_ = make_loop()

    def broken():
        raise OSError("capture failed")

    loop.screen_jpeg = broken
    loop.handle("메모장 열어줘")
    assert session.sent == ["메모장 열어줘"] and session.images == [None]


def test_typing_a_request_instead_of_saying_it():
    loop, session, _, pill, _ = make_loop()
    pill.ask_task = lambda: "메모장 열어줘"
    loop.type_request()
    assert session.sent == ["메모장 열어줘"]


def test_closing_the_typing_box_does_nothing():
    loop, session, _, pill, _ = make_loop()
    pill.ask_task = lambda: None
    loop.type_request()
    assert session.sent == []


def test_follow_ups_do_not_send_another_screenshot():
    loop, session, *_ = make_loop()
    loop.screen_jpeg = lambda: b"jpg"
    loop.handle("다음은 저장해줘", called=False)
    assert session.images == [None]


class BusyConductor:
    busy = True

    def __init__(self):
        self.heard = []

    def hear(self, text):
        self.heard.append(text)

    def stop_all(self):
        pass


def test_no_instant_command_while_the_worker_acts():
    loop, session, *_ = live_loop("트리플, 엔터")
    done = []
    loop.instant = lambda text: done.append(text) or "엔터"
    loop.conductor = BusyConductor()
    loop.on_live_utterance(b"\0" * 32000)
    assert done == [] and loop.conductor.heard == ["엔터"]


def test_background_talk_is_ignored_while_the_worker_acts():
    loop, session, _, _, clock = live_loop("그거 지워")
    loop.conductor = BusyConductor()
    loop.touch()
    loop._last_request = ("메일 정리", clock.t - 20)
    loop.on_live_utterance(b"\0" * 32000)
    assert loop.conductor.heard == []


def test_typing_without_an_overlay_says_why():
    loop, session, speech, pill, _ = make_loop()
    pill.ask_task = lambda: None
    pill.interactive = False
    loop.type_request()
    assert session.sent == [] and any("오버레이" in s for s in speech.said)
