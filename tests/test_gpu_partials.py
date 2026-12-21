"""With a GPU the words so far come twice as often; the Claude app's bridge opens named sites mid-sentence too."""
from triple.bridge import Bridge
from triple.config import Config
from triple.hearing import Transcriber
from triple.live import EnergyVAD
from triple.runtime import write_mode

SITES = {"이메일": "https://mail.example"}


def test_partial_interval_can_change():
    vad = EnergyVAD(partial_ms=800)
    assert vad.partial_frames == 800 // 30
    vad.set_partial(450)
    assert vad.partial_frames == 450 // 30
    vad.set_partial(None)
    assert vad.partial_frames == 0


def test_the_transcriber_knows_its_device():
    class Inner:
        device = "cuda"

    class Model:
        model = Inner()

    t = Transcriber(factory=lambda name: Model())
    t.load()
    assert t.device == "cuda"
    t2 = Transcriber(factory=lambda name: object())
    t2.load()
    assert t2.device == "cpu"


class Speech:
    def say(self, s):
        pass

    def cut(self):
        pass

    def idle(self):
        return True


def bridge(tmp_path, mode):
    out, opened = [], []
    p = tmp_path / "runtime.json"
    if mode:
        write_mode(mode, p)
    b = Bridge(Config(shortcuts=SITES), out.append, None, Speech(), lambda a, c: None, run_async=lambda fn: fn(),
               mode_path=p, opener=opened.append)
    return b, out, opened


def test_the_bridge_opens_a_named_site_when_acting(tmp_path):
    b, out, opened = bridge(tmp_path, "drive")
    b.on_start()
    b.on_partial_text("트리플 이메일")
    b.on_partial_text("트리플 이메일 열어서")
    assert opened == ["https://mail.example"]
    assert {"event": "opened", "name": "이메일", "dry": False} in out


def test_a_preview_only_shows_and_the_name_is_needed(tmp_path):
    b, out, opened = bridge(tmp_path, None)  # no file: dry run
    b.on_start()
    b.on_partial_text("이메일 열어줘")
    assert opened == [] and not any(e.get("event") == "opened" for e in out)
    b.on_partial_text("트리플 이메일")
    assert opened == [] and {"event": "opened", "name": "이메일", "dry": True} in out


def test_the_final_sentence_is_not_sent_again_when_it_only_opened(tmp_path):
    b, out, opened = bridge(tmp_path, "drive")
    b.on_start()
    b.on_partial_text("트리플 이메일")
    b._decide("트리플 이메일 열어줘", called_already=False)
    assert not any(e.get("event") == "heard" for e in out)
    b.on_start()
    b.on_partial_text("트리플 이메일")
    b._decide("트리플 이메일 마지막 메일 읽어줘", called_already=False)
    assert [e["text"] for e in out if e.get("event") == "heard"] == ["이메일 마지막 메일 읽어줘"]
