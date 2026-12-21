"""The Claude app's ⚡ button: the fastest preset switched on and off while Triple runs."""
from triple.bridge import Bridge
from triple.config import Config, fastest
from triple.direct import DirectTools, Runtime
from triple.guard import Guard
from triple.live import EnergyVAD
from triple.runtime import read_fast, read_mode, reset_mode, write_fast, write_mode
from test_core import FakeScreen, RecordingOverlay


def test_fast_is_off_until_written_and_survives_a_mode_reset(tmp_path):
    p = tmp_path / "runtime.json"
    assert read_fast(p) is False
    write_fast(True, p)
    write_mode("drive", p)
    assert read_fast(p) is True and read_mode(p) == "drive"
    reset_mode(False, p)  # a new server start resets the mode, never the speed
    assert read_fast(p) is True and read_mode(p) == "dry"
    write_fast(False, p)
    assert read_fast(p) is False


class Exec:
    def __init__(self):
        self.move_seconds, self.type_delay, self.seen = 0.12, 0.008, []

    def run(self, name, params):
        self.seen.append((self.move_seconds, self.type_delay))
        return "OK"


def test_each_action_follows_the_switch(tmp_path):
    p = tmp_path / "runtime.json"
    ex, ov = Exec(), RecordingOverlay()
    ov.flight_seconds = 0.12
    t = DirectTools(Config(live=True, confirm_seconds=0), lambda c: Runtime(FakeScreen(), ex, ov, Guard()),
                    mode_file=p)
    reset_mode(True, p)
    t.press_key("enter")
    write_fast(True, p)
    t.press_key("enter")
    assert ov.flight_seconds == 0.0
    write_fast(False, p)
    t.press_key("enter")
    fast = fastest(Config())
    assert ex.seen == [(0.12, 0.008), (0.0, fast.type_delay_ms / 1000), (0.12, 0.008)]
    assert ov.flight_seconds == 0.12


def test_without_the_shared_file_nothing_changes(tmp_path):
    ex = Exec()
    t = DirectTools(Config(live=True, confirm_seconds=0), lambda c: Runtime(FakeScreen(), ex, RecordingOverlay(), Guard()))
    t.press_key("enter")
    assert ex.seen == [(0.12, 0.008)]


class Speech:
    def __init__(self):
        self.rates = []

    def say(self, s):
        pass

    def cut(self):
        pass

    def idle(self):
        return True

    def set_rate(self, r):
        self.rates.append(r)


class Listener:
    def __init__(self):
        self.vad = EnergyVAD(end_ms=540, early_ms=260)
        self.running = False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False


def test_the_bridge_hears_and_talks_faster_when_asked():
    speech, listener, out = Speech(), Listener(), []
    b = Bridge(Config(), out.append, None, speech, lambda on_start, on_utt: listener, run_async=lambda fn: fn())
    b.command("fast on")
    assert b.cfg.live_end_ms == 420 and b.cfg.live_early_ms == 220
    assert listener.vad.end_frames == 420 // 30 and listener.vad.early_frames == 220 // 30
    assert speech.rates == [fastest(Config()).voice_rate]
    b.command("fast off")
    assert b.cfg.live_end_ms == 540 and listener.vad.end_frames == 540 // 30
    assert speech.rates[-1] == Config().voice_rate
    assert not any(e.get("event") == "error" for e in out)


def test_vad_timing_can_change_while_listening():
    vad = EnergyVAD(end_ms=540, early_ms=260)
    vad.set_timing(420, 220)
    assert (vad.end_frames, vad.early_frames) == (14, 7)
    vad.set_timing(420, None)
    assert vad.early_frames == 0


def test_a_new_speaking_rate_restarts_the_voice_once():
    from test_parity import speaker

    sp, procs = speaker()
    assert sp.say("하나.", lambda: False) == "spoken"
    sp.set_rate(3)
    assert sp.say("둘.", lambda: False) == "spoken"
    assert sp.say("셋.", lambda: False) == "spoken"
    assert len(procs) == 2
    assert "$s.Rate = 3;" in procs[1].args[-1] and procs[0].killed
    assert procs[1].stdin.data == "둘.\n셋.\n"
