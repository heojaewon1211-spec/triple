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


def test_partials_skip_while_busy_and_send_the_words():
    got, gate = [], threading.Event()

    def slow(a):
        gate.wait(2)
        return "트리플 이메일"

    p = Partials(slow, got.append, run_async=lambda fn: threading.Thread(target=fn, daemon=True).start())
    p.feed(b"a" * 20000)
    p.feed(b"b" * 20000)  # one at a time: dropped
    gate.set()
    for _ in range(100):
        if got:
            break
        threading.Event().wait(0.02)
    assert got == ["트리플 이메일"]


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
