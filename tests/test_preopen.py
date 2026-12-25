"""Mid-speech: a registered site opens the moment its name is heard after "트리플" (opening only)."""
import threading

from triple.config import Config
from triple.guard import Guard
from triple.instant import find_shortcut, make_open_runner
from triple.live import EarlyEnd, EnergyVAD, LiveListener, Partials
from triple.voice import VoiceLoop
from test_duplex import Pill, Session, Speech
from test_live import FakeStream, sound

SITES = {"이메일": "https://mail.example", "깃허브": "https://git.example"}


def test_find_shortcut():
    assert find_shortcut("이메일 열어줘", SITES) == "이메일"
    assert find_shortcut("이메일", SITES) == "이메일"
    assert find_shortcut("깃 허브로 가줘", SITES) == "깃허브"
    assert find_shortcut("메모장 열어줘", SITES) is None
    assert find_shortcut("이메일 열어줘", {}) is None


def test_open_runner_uses_triples_tool():
    calls = []

    class Direct:
        cfg = Config(shortcuts=SITES)
        apps = type("NoApps", (), {"asked": staticmethod(lambda text: None)})

        def open_shortcut(self, name):
            calls.append(name)
            return "opened https://mail.example"

    run = make_open_runner(Direct())
    assert run("이메일 열어줘") == "이메일 열었어요" and calls == ["이메일"]
    assert run("메모장 열어줘") is None


def test_vad_reports_partials_while_speaking_only():
    vad = EnergyVAD(partial_ms=300)
    ev = []
    for level, ms in [(0.001, 600), (0.2, 1000), (0.001, 800)]:
        pcm = sound(level, ms)
        for i in range(0, len(pcm), 960):
            ev += vad.feed(pcm[i:i + 960])
    kinds = [e[0] for e in ev]
    assert kinds.count("partial") >= 2 and kinds[0] == "start" and kinds[-1] == "end"
    assert all(len(b[1]) < len(ev[-1][1]) for b in ev if b[0] == "partial")


def test_partials_run_one_at_a_time_and_then_the_newest():
    got, gate = [], threading.Event()

    heard = []

    def slow(a):
        heard.append(a)
        gate.wait(2)
        return "트리플 이메일"

    p = Partials(slow, got.append, run_async=lambda fn: threading.Thread(target=fn, daemon=True).start())
    p.feed(b"a" * 20000)
    p.feed(b"b" * 20000)
    p.feed(b"c" * 20000)  # the newest has all the words: b is never worked on
    gate.set()
    for _ in range(100):
        if len(got) == 2:
            break
        threading.Event().wait(0.02)
    threading.Event().wait(0.05)
    assert got == ["트리플 이메일"] * 2 and heard == [b"a" * 20000, b"c" * 20000]


def test_words_that_come_after_the_sentence_ended_are_dropped():
    """They would open the same thing once more, as if the next sentence had said it."""
    got, jobs = [], []
    p = Partials(lambda a: "크롬 들어가서", got.append, run_async=jobs.append)
    p.feed(b"a")
    tell = p.teller()
    p.end()
    p.feed(b"b")
    jobs[0]()
    tell("크롬 들어가서")
    assert got == ["크롬 들어가서"]  # of the new sentence only


def test_a_pause_in_the_middle_gives_its_words_at_once():
    from triple.live import EarlyEnd

    class Vad:
        ended = []

        def request_end(self, seq):
            self.ended.append(seq)

    got, texts = [], iter(["크롬 들어가서", "크롬 열어줘"])
    e = EarlyEnd(lambda a: next(texts), Vad(), run_async=lambda fn: fn())
    e.pause(b"a", 1, got.append)
    e.pause(b"b", 2, got.append)
    assert got == ["크롬 들어가서"] and Vad.ended == [2]


def test_the_words_so_far_use_a_short_window_and_the_sentence_its_own():
    import numpy as np

    from triple.hearing import Transcriber

    seen = []

    class Model:
        def encode(self, features):
            seen.append(features.shape[-1])

        def transcribe(self, audio, **k):
            self.encode(np.zeros((80, 3000), dtype=np.float32))
            return [], None

    t = Transcriber(factory=lambda name: Model())
    t.quick(b"\0" * 32000)
    t.transcribe(b"\0" * 32000)
    t.quick(b"\0" * 32000 * 15)  # longer speech is never cut
    assert seen == [1000, 3000, 1600]


def test_a_request_misheard_as_a_statement_is_put_right():
    from types import SimpleNamespace as NS

    from triple.hearing import Transcriber
    from triple.live import sounds_finished

    for said, want in (("트리플, 유튜브에서 음악 틀어져.", "트리플, 유튜브에서 음악 틀어줘."), ("창 최소화해져", "창 최소화해줘"),
                       ("소리 줄여져요.", "소리 줄여줘요."), ("글자가 커져", "글자가 커져"),
                       ("틀어져 있는 그림 찾아줘", "틀어져 있는 그림 찾아줘")):
        t = Transcriber(factory=lambda name: NS(transcribe=lambda a, **k: ([NS(text=said)], None)))
        assert t.transcribe(b"\0" * 32000) == want
        assert sounds_finished(want) or want.endswith("커져")


def test_in_a_talk_the_first_words_come_within_the_first_half_second_or_so():
    vad = EnergyVAD(partial_ms=Config().live_partial_ms)
    pcm = sound(0.001, 600) + sound(0.2, 700)
    first = next(b for i in range(0, len(pcm), 960) for b in vad.feed(pcm[i:i + 960]) if b[0] == "partial")
    assert len(first[1]) / 32000 <= 0.6


def loop(live=True, sites=SITES):
    opened = []
    lp = VoiceLoop(Config(shortcuts=sites, voice_ack=False), Session(), None, None, Speech(), Pill(), Guard(),
                   run_async=lambda fn: fn())
    from triple.instant import mentions_shortcut

    def preopen(t, mentioned=False):
        name = mentions_shortcut(t, SITES)
        if name is None:
            return None
        opened.append(name)
        return "이메일 열었어요"

    lp.preopen = preopen
    lp.instant = lambda t, opened=None: None
    lp.conductor = type("C", (), {"busy": False, "hear": lambda self, t: opened.append(("hear", t)),
                                  "stop_all": lambda self: None})()
    return lp, opened


def test_the_site_opens_when_its_name_is_heard_and_only_once():
    lp, opened = loop()
    lp.on_live_start()
    lp.on_partial_text("트리플")
    assert opened == []
    lp.on_partial_text("트리플 이메")
    lp.on_partial_text("트리플 이메일")
    lp.on_partial_text("트리플 이메일 열어서")
    assert opened == ["이메일"]


def test_without_the_name_triple_never_acts_on_partials():
    lp, opened = loop()
    lp.on_live_start()
    lp.on_partial_text("이메일 열어줘")
    lp.on_partial_text("영상 속에서 이메일 이야기")
    assert opened == []


def test_the_final_sentence_does_not_open_it_twice_but_still_goes_to_claude():
    lp, opened = loop()
    lp.on_live_start()
    lp.on_partial_text("트리플 이메일")
    lp._decide_live("트리플 이메일 열어줘")
    assert opened == ["이메일"]  # opened once; "열어줘" alone needs nothing more
    lp.on_live_start()
    lp.on_partial_text("트리플 이메일")
    lp._decide_live("트리플 이메일 마지막 메일 읽어줘")
    assert opened.count("이메일") == 2 and ("hear", "이메일 마지막 메일 읽어줘") in opened


def test_a_new_utterance_may_open_again_and_echo_or_stop_do_not():
    lp, opened = loop()
    lp.on_live_start()
    lp.on_partial_text("트리플 이메일")
    lp.on_live_start()
    lp.on_partial_text("트리플 이메일")
    assert opened == ["이메일", "이메일"]
    lp, opened = loop()
    lp.on_live_start()
    lp._say("트리플 이메일 열게요")
    lp.on_partial_text("트리플 이메일 열게요")
    lp.on_partial_text("트리플 멈춰 이메일")
    assert opened == []


def test_more_words_than_anyone_can_say_were_invented(monkeypatch):
    from triple.hearing import Transcriber

    t = Transcriber(factory=lambda name: object())
    monkeypatch.setattr(t, "transcribe", lambda audio, window_s=30.0: "트리플 크롬 들어가서 이메일 열어줘")
    assert t.quick(b"\0" * 16000) == ""  # half a second
    assert t.quick(b"\0" * 32000 * 2) == "트리플 크롬 들어가서 이메일 열어줘"
