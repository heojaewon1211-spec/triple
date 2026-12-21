import pytest

from triple.config import load_config


# Task 1: config ------------------------------------------------------------------------
def test_shortcuts_load(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[shortcuts]\n"깃허브" = "https://github.com"\n', encoding="utf-8")
    from triple.config import DEFAULT_SHORTCUTS

    mine = load_config(p).shortcuts
    assert mine["깃허브"] == "https://github.com" and set(mine) == set(DEFAULT_SHORTCUTS)  # adds to the built-ins
    p.write_text('[shortcuts]\n"회사" = "https://example.com"\n', encoding="utf-8")
    assert load_config(p).shortcuts["회사"] == "https://example.com" and "이메일" in load_config(p).shortcuts


def test_ten_built_in_sites(tmp_path):
    sites = load_config(tmp_path / "missing.toml").shortcuts
    assert len(sites) == 10 and sites["이메일"].startswith("https://") and all(u.startswith("https://") for u in sites.values())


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


# Task 3: DirectTools.speak / open_shortcut ------------------------------------------------
from triple.config import Config  # noqa: E402
from triple.direct import STOPPED, DirectTools, Runtime  # noqa: E402
from triple.guard import Guard  # noqa: E402

from test_core import FakeScreen, RecordingOverlay  # noqa: E402

SITES = {"깃허브": "https://github.com", "GitHub": "https://github.com/heojaewon1211-spec"}


class FakeSpeaker:
    def __init__(self, result="spoken"):
        self.said = []
        self.result = result

    def say(self, text, should_stop):
        self.said.append(text)
        return self.result


def tools(live=True, speak=True, speaker=None, shortcuts=SITES):
    ov, guard, opened, statuses = RecordingOverlay(), Guard(), [], []
    ov.status = statuses.append
    speaker = speaker or FakeSpeaker()
    t = DirectTools(Config(live=live, speak=speak, shortcuts=shortcuts, confirm_seconds=0),
                    lambda c: Runtime(FakeScreen(), None, ov, guard),
                    speaker_factory=lambda: speaker, opener=opened.append)
    return t, speaker, opened, statuses, guard


def test_speak_off_says_how_to_turn_it_on():
    t, speaker, *_ = tools(speak=False)
    assert "--speak" in t.speak("안녕")
    assert speaker.said == []


def test_speak_dry_run_only_shows_text():
    t, speaker, _, statuses, _ = tools(live=False)
    assert "Dry run" in t.speak("작업을 시작합니다")
    assert speaker.said == []
    assert any("speak:" in s and "작업을 시작합니다" in s for s in statuses)


def test_speak_live_speaks():
    t, speaker, *_ = tools()
    assert t.speak("완료했어요") == "spoken"
    assert speaker.said == ["완료했어요"]


def test_speak_after_stop_reports_stopped():
    t, speaker, _, _, guard = tools()
    t.rt
    guard.request_stop()
    assert t.speak("안녕") == STOPPED
    assert speaker.said == []


def test_speech_cut_off_by_stop_reports_stopped():
    t, *_ = tools(speaker=FakeSpeaker(result="stopped"))
    assert t.speak("길게 말하기") == STOPPED


def test_open_shortcut_live_opens_registered_url():
    t, _, opened, *_ = tools()
    assert "opened" in t.open_shortcut("깃허브")
    assert opened == ["https://github.com"]


def test_open_shortcut_ignores_case_and_spaces():
    t, _, opened, *_ = tools()
    t.open_shortcut("  github ")
    assert opened == ["https://github.com/heojaewon1211-spec"]


def test_open_shortcut_unknown_name_lists_registered():
    t, _, opened, *_ = tools()
    out = t.open_shortcut("https://evil.example")
    assert opened == [] and "깃허브" in out


def test_open_shortcut_none_registered():
    t, _, opened, *_ = tools(shortcuts={})
    assert "no shortcuts" in t.open_shortcut("깃허브").lower() and opened == []


def test_open_shortcut_dry_run_opens_nothing():
    t, _, opened, statuses, _ = tools(live=False)
    assert "Dry run" in t.open_shortcut("깃허브")
    assert opened == [] and any("open:" in s for s in statuses)


def test_open_shortcut_after_stop_reports_stopped():
    t, _, opened, _, guard = tools()
    t.rt
    guard.request_stop()
    assert t.open_shortcut("깃허브") == STOPPED and opened == []


# Final review fixes -----------------------------------------------------------------------
@pytest.mark.parametrize("url", ["http://:80", "https://user@"])
def test_urls_without_a_host_rejected(tmp_path, url):
    p = tmp_path / "c.toml"
    p.write_text(f'[shortcuts]\nx = "{url}"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="shortcut"):
        load_config(p)


def test_shortcuts_must_be_a_table(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('shortcuts = "x"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="shortcuts"):
        load_config(p)


class PollingSpeaker:
    """Speaks until should_stop() is true, like WindowsSpeaker."""

    def __init__(self, during=None):
        self.during = during or (lambda: None)

    def say(self, text, should_stop):
        self.during()
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            if should_stop():
                return "stopped"
            time.sleep(0.01)
        return "spoken"


def test_stop_seen_by_a_parallel_call_still_stops_speech():
    holder = {}

    def user_stops_and_typing_clears_it():
        holder["guard"].request_stop()
        holder["guard"].reset()  # a parallel type_text noticed the stop first and cleared it

    t, _, _, _, guard = tools(speaker=PollingSpeaker(during=user_stops_and_typing_clears_it))
    holder["guard"] = guard
    assert t.speak("입력할게요") == STOPPED


def test_speech_leaves_the_stop_for_parallel_calls():
    holder = {}
    t, _, _, _, guard = tools(speaker=PollingSpeaker(during=lambda: holder["guard"].request_stop()))
    holder["guard"] = guard
    assert t.speak("입력할게요") == STOPPED
    assert guard.stopped  # a parallel wait/type_text must still see it
