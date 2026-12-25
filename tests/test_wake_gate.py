"""0.2.1: a small model checks "트리플" while the user speaks; speech not for Triple skips the big model."""
from triple.live import LiveListener, WakeGate, looks_called


def sync(fn):
    fn()


class Vad:
    def __init__(self):
        self.events = []

    def feed(self, pcm):
        out, self.events = self.events, []
        return out


def listener(gate, heard, partials=None, early=None):
    vad = Vad()
    li = LiveListener(vad, lambda: None, heard.append, stream_factory=lambda cb: None,
                      early=early, partials=partials)
    li.gate = gate
    li.GATE_BYTES = 0  # these sounds are only names
    return li, vad


def push(li, vad, *events):
    vad.events = list(events)
    li._callback(b"", 0, None, None)


def test_what_counts_as_called():
    for text in ("트리플 메모장", "테리플", "트리프라 이메일", "triple open", "그만해 그만해", "멈춰"):
        assert looks_called(text), text
    for text in ("오늘 날씨 좋다", "점심 뭐 먹을까", ""):
        assert not looks_called(text), text


def test_speech_not_for_triple_skips_the_big_model():
    gate = WakeGate(lambda a: "오늘 날씨 정말 좋다", run_async=sync, counts_anyway=lambda: False)
    heard, ignored = [], []
    gate.on_ignored = lambda: ignored.append(1)
    li, vad = listener(gate, heard)
    push(li, vad, ("start",), ("partial", b"x" * 32000), ("end", b"x" * 64000))
    assert heard == [] and ignored == [1]


def test_a_call_goes_through():
    gate = WakeGate(lambda a: "트리플 메모장", run_async=sync, counts_anyway=lambda: False)
    heard = []
    li, vad = listener(gate, heard)
    push(li, vad, ("start",), ("partial", b"x"), ("end", b"xy"))
    assert heard == [b"xy"]


def test_short_speech_is_never_gated():
    """"멈춰" ends before the first check: it always reaches the big model."""
    gate = WakeGate(lambda a: "오늘 날씨", run_async=sync, counts_anyway=lambda: False)
    heard = []
    li, vad = listener(gate, heard)
    push(li, vad, ("start",), ("end", b"stop"))
    assert heard == [b"stop"]


def test_follow_ups_are_not_gated_while_they_count():
    gate = WakeGate(lambda a: "글자 크게 해줘", run_async=sync, counts_anyway=lambda: True)
    heard = []
    li, vad = listener(gate, heard)
    push(li, vad, ("start",), ("partial", b"x"), ("end", b"xy"))
    assert heard == [b"xy"]


def test_partials_and_the_early_guess_wait_for_the_check():
    fed, paused = [], []

    class P:
        def feed(self, audio):
            fed.append(audio)

        def rest(self): ...

        def end(self): ...

        def teller(self): ...

    class E:
        def pause(self, audio, seq, on_words=None):
            paused.append(audio)

        def resume(self):
            pass

    gate = WakeGate(lambda a: "오늘 날씨", run_async=sync, counts_anyway=lambda: False)
    li, vad = listener(gate, [], partials=P(), early=E())
    push(li, vad, ("start",), ("partial", b"a"), ("partial", b"ab"), ("pause", b"abc", 0), ("end", b"abcd"))
    assert fed == [] and paused == []
    gate2 = WakeGate(lambda a: "트리플 유튜브", run_async=sync, counts_anyway=lambda: False)
    li2, vad2 = listener(gate2, [], partials=P(), early=E())
    push(li2, vad2, ("start",), ("partial", b"a"), ("pause", b"ab", 0))
    assert fed == [b"a"] and paused == [b"ab"]


def test_a_new_utterance_starts_unjudged():
    texts = iter(["오늘 날씨", "트리플 메모장"])
    gate = WakeGate(lambda a: next(texts), run_async=sync, counts_anyway=lambda: False)
    heard = []
    li, vad = listener(gate, heard)
    push(li, vad, ("start",), ("partial", b"1"), ("end", b"11"))
    push(li, vad, ("start",), ("partial", b"2"), ("end", b"22"))
    assert heard == [b"22"]


def test_a_failing_small_model_never_blocks():
    def broken(audio):
        raise RuntimeError("model missing")

    gate = WakeGate(broken, run_async=sync, counts_anyway=lambda: False)
    heard = []
    li, vad = listener(gate, heard)
    push(li, vad, ("start",), ("partial", b"x"), ("end", b"xy"))
    assert heard == [b"xy"]


def test_the_bridge_gates_only_while_uncalled_speech_would_be_dropped(tmp_path):
    from triple.runtime import write_mode
    from tests.test_bridge import bridge

    path = tmp_path / "mode.json"
    write_mode("drive", path)
    b, out, speech, _, clock = bridge(mode_path=path)
    assert not b.uncalled_counts_now()  # acting, nobody called: gate
    b.transcriber.text = "트리플"
    b.on_utterance(b"x")  # a bare call: "네?"
    assert b.uncalled_counts_now()  # its answer must reach the big model
    clock.t += 60
    assert not b.uncalled_counts_now()
    write_mode("dry", path)
    b.command("touch")
    assert b.uncalled_counts_now()  # a preview's follow-up window


def test_no_gate_when_turned_off_or_without_partials():
    from triple.config import Config
    from triple.live import make_wake_gate

    assert make_wake_gate(Config(wake_gate=False), lambda: False, lambda: None) is None
    assert make_wake_gate(Config(live_partial_ms=0), lambda: False, lambda: None) is None
