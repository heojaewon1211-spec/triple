import pytest

from triple.config import load_config


# Task 1: config ------------------------------------------------------------------------
def test_shortcuts_load(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[shortcuts]\n"깃허브" = "https://github.com"\n', encoding="utf-8")
    assert load_config(p).shortcuts == {"깃허브": "https://github.com"}


def test_shortcuts_default_empty(tmp_path):
    assert load_config(tmp_path / "missing.toml").shortcuts == {}


@pytest.mark.parametrize("url", ["file:///C:/Windows", "javascript:alert(1)", "https://", "github.com"])
def test_bad_shortcut_urls_rejected(tmp_path, url):
    p = tmp_path / "c.toml"
    p.write_text(f'[shortcuts]\nx = "{url}"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="shortcut"):
        load_config(p)


def test_speak_flag(tmp_path, monkeypatch):
    import triple.cli as cli

    seen = {}
    monkeypatch.setattr(cli, "cmd_mcp", lambda args: seen.setdefault("cfg", cli._cfg_from_args(args)) and 0)
    cli.main(["mcp", "--speak", "--config", str(tmp_path / "none.toml")])
    assert seen["cfg"].speak is True


def test_speak_off_by_default(tmp_path, monkeypatch):
    import triple.cli as cli

    seen = {}
    monkeypatch.setattr(cli, "cmd_mcp", lambda args: seen.setdefault("cfg", cli._cfg_from_args(args)) and 0)
    cli.main(["mcp", "--config", str(tmp_path / "none.toml")])
    assert seen["cfg"].speak is False


# Task 2: speech --------------------------------------------------------------------------
import time  # noqa: E402

from triple.speech import MAX_SPEAK_CHARS, UnavailableSpeaker, WindowsSpeaker  # noqa: E402


class FakeStdin:
    def __init__(self):
        self.data = b""
        self.closed = False

    def write(self, b):
        self.data += b

    def close(self):
        self.closed = True


class FakeProc:
    def __init__(self, args, finish_after=0.0, code=0, **kw):
        self.args = args
        self.kw = kw
        self.stdin = FakeStdin()
        self.code = code
        self.done_at = None if finish_after is None else time.monotonic() + finish_after
        self.killed = False

    def poll(self):
        if self.killed:
            return -9
        if self.done_at is not None and time.monotonic() >= self.done_at:
            return self.code
        return None

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return self.poll()


def fake_popen(store, **proc_kw):
    def popen(args, **kw):
        store.append(FakeProc(args, **proc_kw, **kw))
        return store[-1]
    return popen


def never_stop():
    return False


def test_text_goes_on_stdin_not_argv():
    procs = []
    text = 'a "b" $(rm x) `c`\nd'
    assert WindowsSpeaker(popen=fake_popen(procs)).say(text, never_stop) == "spoken"
    assert procs[0].stdin.data.decode("utf-8") == text
    assert procs[0].stdin.closed
    assert not any(text in str(a) or "rm x" in str(a) for a in procs[0].args)


def test_text_is_cut_to_200_chars():
    procs = []
    WindowsSpeaker(popen=fake_popen(procs)).say("가" * 300, never_stop)
    assert MAX_SPEAK_CHARS == 200
    assert procs[0].stdin.data.decode("utf-8") == "가" * 200


def test_empty_text_spawns_nothing():
    procs = []
    out = WindowsSpeaker(popen=fake_popen(procs)).say("   ", never_stop)
    assert procs == [] and "empty" in out


def test_stop_kills_speech():
    procs = []
    start = time.monotonic()
    out = WindowsSpeaker(popen=fake_popen(procs, finish_after=None)).say(
        "길게 말하기", lambda: time.monotonic() - start > 0.1)
    assert out == "stopped" and procs[0].killed
    assert time.monotonic() - start < 0.5


def test_failed_speech_reports_exit_code():
    procs = []
    out = WindowsSpeaker(popen=fake_popen(procs, code=1)).say("x", never_stop)
    assert "failed" in out and "1" in out


def test_unavailable_speaker():
    assert "not available" in UnavailableSpeaker().say("x", never_stop)
