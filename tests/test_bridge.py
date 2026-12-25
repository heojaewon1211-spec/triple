"""triple bridge: the Triple pane's ears and voice, as JSON lines."""
import json

from triple.bridge import Bridge
from triple.config import Config


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class Speech:
    def __init__(self):
        self.said, self.cuts, self.busy = [], 0, False

    def say(self, s):
        self.said.append(s)

    def cut(self):
        self.cuts += 1

    def idle(self):
        return not self.busy


class Listener:
    def __init__(self):
        self.running = False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False


class Words:
    def __init__(self, text=""):
        self.text = text

    def transcribe(self, audio):
        return self.text


def bridge(text="", mode_path=None, **cfg):
    out, speech, listener, clock = [], Speech(), Listener(), Clock()
    b = Bridge(Config(**cfg), out.append, Words(text), speech, lambda on_start, on_utt: listener,
               run_async=lambda fn: fn(), clock=clock, capture=lambda timeout: b"\0" * 32000, mode_path=mode_path)
    return b, out, speech, listener, clock


def heard(out):
    return [e["text"] for e in out if e["event"] == "heard"]


def test_live_on_and_off():
    b, out, _, listener, _ = bridge()
    b.command("live on")
    assert listener.running and {"event": "state", "state": "live"} in out
    b.command("live off")
    assert not listener.running and out[-1] == {"event": "state", "state": "off"}


def test_a_called_request_is_handed_to_claude():
    b, out, *_ = bridge("트리플, 메모장 열어줘")
    b.on_utterance(b"x")
    assert heard(out) == ["메모장 열어줘"]


def test_uncalled_speech_is_ignored_outside_the_window():
    b, out, *_ = bridge("오늘 날씨 좋다")
    b.on_utterance(b"x")
    assert heard(out) == []


def test_follow_up_inside_the_window():
    b, out, _, _, clock = bridge("글자 크게 해줘")
    b.command("touch")
    clock.t += 5
    b.on_utterance(b"x")
    assert heard(out) == ["글자 크게 해줘"]


def test_triples_own_words_are_not_heard_as_requests():
    b, out, *_ = bridge("메모장을 열게요")
    b.command("say 메모장을 열게요.")
    b.on_utterance(b"x")
    assert heard(out) == []


def test_bare_call_answers():
    b, out, speech, *_ = bridge("트리플")
    b.on_utterance(b"x")
    assert speech.said[-1] == "네?" and heard(out) == []


def test_stop_word_always_stops():
    b, out, speech, *_ = bridge("멈춰!")
    b.on_utterance(b"x")
    assert {"event": "stop"} in out and speech.cuts >= 1


def test_speech_start_cuts_triples_voice():
    b, out, speech, *_ = bridge()
    b.on_start()
    assert speech.cuts == 1 and out[-1] == {"event": "state", "state": "listening"}


def test_say_and_cut():
    b, _, speech, *_ = bridge()
    b.command("say 안녕하세요.")
    b.command("cut")
    assert speech.said == ["안녕하세요."] and speech.cuts == 1


def test_one_voice_command_from_the_popup_needs_no_wake_word():
    b, out, *_ = bridge("계산기 열어줘")
    b.command("once")
    assert heard(out) == ["계산기 열어줘"]


def test_unknown_commands_are_reported_not_fatal():
    b, out, *_ = bridge()
    b.command("dance")
    assert out[-1]["event"] == "error"


def test_lines_are_json():
    lines = []
    from triple.bridge import json_emitter

    emit = json_emitter(lines.append)
    emit({"event": "heard", "text": "안녕"})
    assert json.loads(lines[0]) == {"event": "heard", "text": "안녕"}


class Pill:
    def __init__(self):
        self.states = []

    def set_state(self, s):
        self.states.append(s)

    def status(self, t):
        pass


def test_the_companion_shows_what_the_bridge_hears():
    out, speech, listener, clock, pill = [], Speech(), Listener(), Clock(), Pill()
    b = Bridge(Config(), out.append, Words("트리플, 메모장"), speech, lambda a, c: listener,
               run_async=lambda fn: fn(), clock=clock, overlay=pill)
    b.command("live on")
    b.on_start()
    b.on_utterance(b"x")
    assert pill.states[:3] == ["live", "listening", "transcribing"]


def test_in_drive_mode_only_the_wake_word_counts(tmp_path, monkeypatch):
    import triple.bridge as br

    monkeypatch.setattr(br, "read_mode", lambda *a: "drive")
    b, out, _, _, clock = bridge("그거 지워", mode_path=tmp_path / "runtime.json")
    b.command("touch")
    b.on_utterance(b"x")
    assert heard(out) == []


def test_a_spoken_stop_also_stops_the_actions(tmp_path, monkeypatch):
    import triple.bridge as br

    stops = []
    monkeypatch.setattr(br, "request_stop", lambda *a: stops.append(1))
    b, out, *_ = bridge("멈춰", mode_path=tmp_path / "runtime.json")
    b.on_utterance(b"x")
    assert stops == [1]


def test_a_voice_command_while_live_uses_one_microphone():
    b, out, _, listener, _ = bridge("계산기 열어줘")
    b.command("live on")
    seen = []
    b._capture = lambda timeout: seen.append(listener.running) or b"\0" * 32000
    b.command("once")
    assert seen == [False] and listener.running and heard(out) == ["계산기 열어줘"]


def test_the_popup_leaves_out_the_name_when_it_is_said_anyway():
    b, out, *_ = bridge("트리플 계산기 켜줘")
    b.command("once")
    assert heard(out) == ["계산기 켜줘"]
    b2, out2, *_ = bridge("계산기 켜줘")
    b2.command("once")
    assert heard(out2) == ["계산기 켜줘"]


class Sequence(Words):
    """Hears each text in turn: one per utterance."""

    def __init__(self, *texts):
        self.texts = list(texts)

    def transcribe(self, audio):
        return self.texts.pop(0)


def test_while_acting_the_answer_to_a_bare_call_is_heard(tmp_path):
    from triple.runtime import write_mode

    path = tmp_path / "mode.json"
    write_mode("drive", path)
    b, out, speech, _, clock = bridge(mode_path=path)
    b.transcriber = Sequence("트리플", "메모장 열어줘")
    b.on_utterance(b"x")
    assert speech.said[-1] == "네?"
    clock.t += 3
    b.on_utterance(b"x")  # the answer to "네?": called by name a moment ago, so it is for Triple
    assert heard(out) == ["메모장 열어줘"]


def test_while_acting_a_bare_call_admits_one_answer_only(tmp_path):
    from triple.runtime import write_mode

    path = tmp_path / "mode.json"
    write_mode("drive", path)
    b, out, _, _, clock = bridge(mode_path=path)
    b.transcriber = Sequence("트리플", "메모장 열어줘", "계산기 열어줘")
    for _ in range(3):
        b.on_utterance(b"x")
        clock.t += 2
    assert heard(out) == ["메모장 열어줘"]  # talk in the room after that does not steer the desktop


def test_while_acting_a_late_answer_to_a_bare_call_is_ignored(tmp_path):
    from triple.runtime import write_mode

    path = tmp_path / "mode.json"
    write_mode("drive", path)
    b, out, _, _, clock = bridge(mode_path=path)
    b.transcriber = Sequence("트리플", "메모장 열어줘")
    b.on_utterance(b"x")
    clock.t += 60
    b.on_utterance(b"x")
    assert heard(out) == []


def test_while_acting_uncalled_follow_ups_still_do_not_steer(tmp_path):
    from triple.runtime import write_mode

    path = tmp_path / "mode.json"
    write_mode("drive", path)
    b, out, _, _, clock = bridge("글자 크게 해줘", mode_path=path)
    b.command("touch")
    clock.t += 2
    b.on_utterance(b"x")
    assert heard(out) == []


def test_the_bridge_still_hears_when_the_screen_cannot_be_read(monkeypatch, capsys):
    """The companion overlay is decoration: no screen (locked session, no display) must not cost the voice."""
    import io
    import sys

    import triple.bridge as br
    import triple.hearing as hearing
    import triple.screen as screen

    class NoScreen:
        def __init__(self, *a, **k):
            raise RuntimeError("no display")

    class Ears:
        device = "cpu"

        def __init__(self, *a, **k):
            pass

        def load(self):
            pass

        def transcribe(self, audio):
            return ""

    monkeypatch.setattr(screen, "Screen", NoScreen)
    monkeypatch.setattr(hearing, "Transcriber", Ears)
    monkeypatch.setattr(sys, "stdin", io.StringIO("quit\n"))
    assert br.run(Config(live_partial_ms=0)) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {"event": "ready"} in events


# the live talk in Triple's own window ------------------------------------------------------------------
def test_in_a_talk_no_name_is_needed(tmp_path):
    from triple.runtime import write_mode

    write_mode("drive", tmp_path / "r.json")
    b, out, speech, listener, clock = bridge("오늘 할 일 알려줘", tmp_path / "r.json")
    b.command("talk on")
    assert listener.running
    clock.t += 100
    b.on_utterance(b"\0" * 320)
    assert heard(out) == ["오늘 할 일 알려줘"]
    b.command("talk off")
    b.on_utterance(b"\0" * 320)
    assert len(heard(out)) == 1 and not listener.running


def test_words_in_a_talk_count_while_triple_acts(tmp_path):
    """1.5.6: "아니, 그거 말고" changes what is being done; "응 좋아" does not."""
    from triple.runtime import hands_held, write_mode

    mode = tmp_path / "r.json"
    write_mode("drive", mode)
    b, out, *_ = bridge("아니 그거 말고 두 번째 거", mode)
    b.command("talk on")
    b.command("busy on")
    assert b.uncalled_counts_now()
    b.on_partial_text("응 좋아")
    assert not hands_held(mode)
    b.on_partial_text("아니 그거")
    assert hands_held(mode)  # the next step waits until the sentence is understood
    b.on_utterance(b"\0" * 320)
    assert heard(out) == ["아니 그거 말고 두 번째 거"]
    b.transcriber.text = "응 좋아"
    b.on_utterance(b"\0" * 320)
    assert len(heard(out)) == 1
    b.on_partial_text("멈춰")
    assert {"event": "stop"} in out and not hands_held(mode)


def test_outside_a_talk_the_name_is_still_needed_while_triple_acts(tmp_path):
    from triple.runtime import write_mode

    write_mode("drive", tmp_path / "r.json")
    b, out, *_ = bridge("아까 그 드라마 봤어", tmp_path / "r.json")
    b.command("busy on")
    assert not b.uncalled_counts_now()
    b.on_utterance(b"\0" * 320)
    assert heard(out) == []


def test_a_talk_ends_by_word_and_by_silence():
    from triple.bridge import TALK_QUIET_SECONDS, hangs_up

    b, out, speech, listener, clock = bridge("대화 끝")
    b.command("talk on")
    b.on_utterance(b"\0" * 320)
    assert out[-1] == {"event": "hangup", "why": "said"} and not b.talking and not listener.running
    b.command("talk on")
    speech.busy = True
    b.beat(0.5)
    assert out[-2:] == [{"event": "speaking", "on": True}, {"event": "level", "value": 0.5}]
    speech.busy = False
    clock.t += TALK_QUIET_SECONDS + 1
    b.beat(0.0)
    assert out[-1] == {"event": "hangup", "why": "quiet"} and not listener.running
    assert all(map(hangs_up, ("대화 끝", "라이브 꺼줘", "이제 대화 종료해줘.", "라이브 모드 끝낼게")))
    assert not any(map(hangs_up, ("대화 내용 요약해줘", "끝", "방송 라이브 켜줘", "라이브 방송 찾아줘")))


def test_listening_for_the_name_goes_on_after_a_talk():
    b, out, speech, listener, clock = bridge()
    b.command("live on")
    b.command("talk on")
    b.command("talk pause")
    assert not listener.running and b.talking
    b.command("talk resume")
    b.command("talk off")
    assert listener.running
