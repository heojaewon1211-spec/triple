"""2.10.0: the commands of `triple` in a terminal: each does what it says and ends with the right number."""
import io
import json
import sys
from types import SimpleNamespace as NS

import pytest

from triple import cli


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr("triple.where.remember_python", lambda: None)
    monkeypatch.setattr("triple.logs.start_log", lambda name: None)


@pytest.fixture
def plans(tmp_path, monkeypatch):
    import triple.schedule as schedule

    monkeypatch.setattr(schedule, "schedules_path", lambda: tmp_path / "schedules.json", raising=False)
    kept = []
    monkeypatch.setattr(schedule, "schedule_task", lambda when, task, live=False: kept.append((when, task, live)) or f"OK #{len(kept)}")
    monkeypatch.setattr(schedule, "cancel_schedule", lambda n: n == 1)
    return NS(kept=kept, schedule=schedule)


def test_a_schedule_is_added_listed_and_removed(plans, capsys, monkeypatch):
    assert cli.main(["schedule", "add", "매일 9시", "메일", "정리해줘", "--live"]) == 0 and plans.kept == [("매일 9시", "메일 정리해줘", True)]
    assert cli.main(["schedule", "add", "매일 9시"]) == 2 and "usage" in capsys.readouterr().out and len(plans.kept) == 1
    assert cli.main(["schedule", "remove", "1"]) == 0 and cli.main(["schedule", "remove", "7"]) == 1 and cli.main(["schedule", "remove", "하나"]) == 1
    assert cli.main(["schedule"]) == 0

    def refuses(*a, **k):
        raise ValueError("언제인지 모르겠어요")
    monkeypatch.setattr(plans.schedule, "schedule_task", refuses)
    capsys.readouterr()
    assert cli.main(["schedule", "add", "언젠가", "일"]) == 1 and "언제인지" in capsys.readouterr().out


def test_a_scheduled_run_tells_whether_there_was_one(monkeypatch):
    asked = []
    monkeypatch.setattr("triple.schedule.run_scheduled", lambda n, asked_=None, **k: asked.append((n, k)) or (None if n == 9 else "done"), raising=False)
    assert cli.main(["scheduled", "3", "--now"]) == 0 and cli.main(["scheduled", "9"]) == 1
    assert asked == [(3, {"asked": True, "again": False}), (9, {"asked": False, "again": False})]


def test_the_phone_is_connected_tried_and_left(monkeypatch, capsys):
    import triple.phone as phone

    done = []
    monkeypatch.setattr(phone, "turn_off", lambda: done.append("off"))
    monkeypatch.setattr(phone, "send", lambda text: done.append(text) or len(done) < 3)
    monkeypatch.setattr("getpass.getpass", lambda ask: "123:abc")
    monkeypatch.setattr(phone, "set_up", lambda key: done.append(key) or "내 봇")
    assert cli.main(["phone", "off"]) == 0 and done == ["off"]
    assert cli.main(["phone", "test"]) == 0 and "보냈어요" in capsys.readouterr().out
    assert cli.main(["phone", "test"]) == 0 and "보내지 못했어요" in capsys.readouterr().out
    assert cli.main(["phone"]) == 0
    said = capsys.readouterr().out
    assert "내 봇" in said and "123:abc" not in said  # the key is never shown

    def wrong(key):
        raise ValueError("키가 아니에요")
    monkeypatch.setattr(phone, "set_up", wrong)
    assert cli.main(["phone"]) == 1 and "키가 아니에요" in capsys.readouterr().err


def test_the_speed_test_says_what_failed(monkeypatch, capsys):
    import triple.readiness as readiness

    rows = [{"step": "화면", "ok": True, "median_ms": 12.3, "max_ms": 20.0, "detail": ""}]
    monkeypatch.setattr(readiness, "default_bench", lambda cfg, with_claude=False: [with_claude])
    monkeypatch.setattr(readiness, "bench", lambda steps, repeat: rows)
    assert cli.main(["bench", "--repeat", "1"]) == 0 and "median" in capsys.readouterr().out
    assert cli.main(["bench", "--json"]) == 0 and json.loads(capsys.readouterr().out) == rows
    rows.append({"step": "음성", "ok": False, "detail": "모델이 없어요"})
    assert cli.main(["bench"]) == 1 and "FAIL  모델이 없어요" in capsys.readouterr().out


def test_the_settings_file_and_its_window(monkeypatch, capsys, tmp_path):
    opened = []
    monkeypatch.setattr("triple.config.open_config", lambda: opened.append("file") or tmp_path / "config.toml")
    monkeypatch.setattr("subprocess.Popen", lambda cmd, **k: opened.append(cmd))
    assert cli.main(["config", "--path"]) == 0 and capsys.readouterr().out.strip().endswith("config.toml") and not opened
    assert cli.main(["config", "--file"]) == 0 and opened == ["file"] and "restart" in capsys.readouterr().out
    assert cli.main(["config", "--detach"]) == 0 and opened[1][-3:] == ["-m", "triple", "config"]
    monkeypatch.setitem(sys.modules, "triple.settings_window", None)  # a Python without tkinter: the file instead
    assert cli.main(["config"]) == 0 and opened[2:] == ["file"]
    monkeypatch.setitem(sys.modules, "triple.settings_window", NS(open_window=lambda: 5))
    assert cli.main(["config"]) == 5


def test_a_report_is_written_and_opened_only_when_wanted(monkeypatch, capsys, tmp_path):
    made, opened = [], []
    monkeypatch.setattr("triple.report.write_report", lambda bench: made.append(bench) or tmp_path / "r.txt")
    monkeypatch.setattr("triple.config._open_in_editor", opened.append)
    assert cli.main(["report", "--no-open", "--no-bench"]) == 0 and made == [False] and not opened
    assert cli.main(["report"]) == 0 and made == [False, True] and opened == [tmp_path / "r.txt"] and "r.txt" in capsys.readouterr().out


def test_starting_with_windows(monkeypatch, capsys):
    import triple.autostart as autostart

    state = []
    monkeypatch.setattr(autostart, "set_on", lambda on, live=False: state.append((on, live)))
    monkeypatch.setattr(autostart, "is_on", lambda: bool(state) and state[-1][0])
    monkeypatch.setattr(autostart, "command", lambda live=False: "triple voice")
    monkeypatch.setattr(sys, "platform", "linux")
    assert cli.main(["autostart", "on"]) == 1 and not state
    monkeypatch.setattr(sys, "platform", "win32")
    assert cli.main(["autostart"]) == 0 and "off" in capsys.readouterr().out
    assert cli.main(["autostart", "on", "--live"]) == 0 and state == [(True, True)] and "on (triple voice)" in capsys.readouterr().out
    assert cli.main(["autostart", "off"]) == 0 and state[-1] == (False, False)


def test_the_window_the_bridge_and_the_tools_get_their_options(monkeypatch):
    import triple.app_window as app_window
    import triple.bridge as bridge

    got = []
    monkeypatch.setattr(app_window, "run", lambda hidden: got.append(hidden) or 0)
    monkeypatch.setattr(bridge, "run", lambda cfg: got.append(cfg.live) or 0)
    monkeypatch.setitem(sys.modules, "triple.mcp_server", NS(serve=lambda cfg, task_tools, own_mode: got.append((cfg.live, task_tools, own_mode))))
    for name in ("TRIPLE_APP", "TRIPLE_HELPER"):  # so both are as before when the test is over
        monkeypatch.setenv(name, "")
    assert cli.main(["app", "--hidden"]) == 0 and cli.main(["bridge", "--live"]) == 0 and cli.main(["mcp", "--no-task-tools"]) == 0
    assert got == [True, True, (False, False, False)]


def test_a_task_from_the_terminal_ends_with_its_number(monkeypatch, capsys):
    closed = []
    res = NS(status="done", summary="다 했어요", steps=2, actions=[1, 2, 3])
    agent = NS(run=lambda task: res)
    monkeypatch.setattr(cli, "build_runtime", lambda cfg, teach=False: (agent, NS(close=lambda: closed.append("guard")), NS(close=lambda: closed.append("overlay"))))
    assert cli.main(["run", "메모장 열어줘"]) == 0 and "다 했어요" in capsys.readouterr().out and closed == ["overlay", "guard"]
    res.status = "stopped"
    assert cli.main(["run", "메모장 열어줘"]) == 1

    def esc(task):
        raise KeyboardInterrupt
    agent.run = esc
    assert cli.main(["run", "메모장 열어줘"]) == 130 and closed == ["overlay", "guard"] * 3


def test_what_goes_wrong_without_a_console_is_shown_in_a_box(monkeypatch):
    shown = []
    monkeypatch.setattr(cli, "_error_box", shown.append)
    monkeypatch.setattr("triple.app_window.run", lambda hidden: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        cli.main(["app"])
    assert not shown  # a console shows it
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(ZeroDivisionError):
        cli.main(["app"])
    assert shown == ["ZeroDivisionError: division by zero"]


def test_the_check_as_data_and_of_the_monitors(monkeypatch, capsys):
    import triple.monitors as monitors
    import triple.readiness as readiness
    import triple.screen as screen

    monkeypatch.setattr(readiness, "default_checks", lambda cfg: [])
    monkeypatch.setattr(readiness, "readiness", lambda checks: {"ready": True})
    assert cli.main(["doctor", "--json"]) == 0 and json.loads(capsys.readouterr().out) == {"ready": True}
    monkeypatch.setattr(screen, "enable_dpi_awareness", lambda: None)
    for good in (True, False):
        monkeypatch.setattr(monitors, "check_monitors", lambda good=good: (good, ["1: ok"]))
        assert cli.main(["doctor", "--monitors"]) == (0 if good else 1) and "1: ok" in capsys.readouterr().out


def test_claude_code_asks_before_each_tool_of_the_morning(monkeypatch, capsys):
    monkeypatch.setattr("triple.briefing.hook", lambda text: f"<{text}>")
    monkeypatch.setattr(sys, "stdin", NS(buffer=io.BytesIO("메일".encode())))
    assert cli.main(["may-look"]) == 0 and capsys.readouterr().out.strip() == "<메일>"
