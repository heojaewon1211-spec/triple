"""Voice inside the Claude app: the MCP listen tool."""
import array
import threading
import time

from triple.config import Config
from triple.direct import STOPPED, DirectTools, Runtime
from triple.guard import Guard
from triple.live import capture_utterance
from test_core import FakeScreen, RecordingOverlay


def pcm(level, ms):
    n = 16000 * ms // 1000
    v = int(level * 32767)
    return array.array("h", [v if i % 2 else -v for i in range(n)]).tobytes()


class FeedingStream:
    """Plays a script of (level, ms) into the callback once started, like a microphone."""

    def __init__(self, callback, script):
        self.callback, self.script, self.closed = callback, script, False

    def start(self):
        def run():
            for level, ms in self.script:
                data = pcm(level, ms)
                for i in range(0, len(data), 3200):
                    if self.closed:
                        return
                    self.callback(data[i:i + 3200], 1600, None, None)
                    time.sleep(0.001)
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        pass

    def close(self):
        self.closed = True


def factory(script):
    return lambda cb: FeedingStream(cb, script)


def test_capture_returns_one_utterance():
    audio = capture_utterance(factory([(0.001, 600), (0.2, 400), (0.001, 700)]), timeout=3, should_stop=lambda: False)
    assert audio and len(audio) / 2 / 16000 > 0.5


def test_capture_times_out_in_silence():
    start = time.monotonic()
    assert capture_utterance(factory([(0.001, 5000)]), timeout=0.5, should_stop=lambda: False) is None
    assert time.monotonic() - start < 1.5


def test_capture_stops_on_esc_esc():
    flag = threading.Event()
    threading.Timer(0.2, flag.set).start()
    assert capture_utterance(factory([(0.001, 5000)]), timeout=5, should_stop=flag.is_set) == "stopped"


class Words:
    def __init__(self, text):
        self.text = text

    def transcribe(self, audio):
        return self.text


def tools(voice=True, script=((0.001, 600), (0.2, 400), (0.001, 700)), text="메모장 열어줘"):
    ov, guard = RecordingOverlay(), Guard()
    states = []
    ov.set_state = states.append
    t = DirectTools(Config(voice=voice), lambda c: Runtime(FakeScreen(), None, ov, guard),
                    stream_factory=factory(list(script)), transcriber=Words(text))
    return t, guard, states


def test_listen_returns_what_the_user_said():
    t, _, states = tools()
    assert t.listen(5) == "메모장 열어줘"
    assert "listening" in states and "transcribing" in states


def test_listen_reports_silence():
    t, *_ = tools(script=[(0.001, 3000)])
    assert "말" in t.listen(0.5)


def test_listen_is_off_unless_voice_is_on():
    t, *_ = tools(voice=False)
    assert "--voice" in t.listen(5)


def test_listen_after_esc_esc_reports_stopped():
    t, guard, _ = tools(script=[(0.001, 5000)])
    t.rt
    threading.Timer(0.2, guard.request_stop).start()
    assert t.listen(5) == STOPPED


def test_voice_tools_are_listed_with_voice_on():
    import asyncio

    from triple.mcp_server import create_server

    server = create_server(Config(voice=True), runtime_factory=lambda c: None,
                           direct_factory=lambda c: Runtime(FakeScreen(), None, RecordingOverlay(), Guard()))
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"listen", "speak"} <= names


def test_mcp_voice_flag_turns_on_listen_and_speak(tmp_path):
    import triple.cli as cli

    seen = {}
    old = cli.cmd_mcp
    cli.cmd_mcp = lambda a: seen.setdefault("cfg", cli._cfg_from_args(a)) and 0
    try:
        cli.main(["mcp", "--voice", "--config", str(tmp_path / "none.toml")])
    finally:
        cli.cmd_mcp = old
    assert seen["cfg"].voice is True and seen["cfg"].speak is True
