import asyncio

from triple.config import Config
from triple.direct import STOPPED, DirectTools, Runtime
from triple.guard import Guard

from test_core import FakeScreen, RecordingOverlay


class Exec:
    def __init__(self):
        self.calls = []

    def run(self, name, params):
        self.calls.append((name, params))
        return "OK"


def make(live=True, approve=True, **cfg):
    ex, ov, guard = Exec(), RecordingOverlay(approve), Guard()
    marks = []
    ov.mark = lambda x, y, label="", **k: marks.append((x, y, label))
    tools = DirectTools(Config(live=live, confirm_seconds=0, **cfg),
                        lambda c: Runtime(FakeScreen(), ex, ov, guard))
    return tools, ex, ov, guard, marks


def test_click_maps_to_toolset_member():
    t, ex, *_ = make()
    assert t.click(10, 20) == "OK"
    assert t.click(10, 20, clicks=2) == "OK"
    assert t.click(1, 1, button="right", modifiers="shift") == "OK"
    assert [c[0] for c in ex.calls] == ["left_click", "double_click", "right_click"]
    assert ex.calls[2][1] == {"coordinate": [1, 1], "text": "shift"}


def test_dry_run_draws_but_does_not_execute():
    t, ex, _, _, marks = make(live=False)
    assert "Dry run" in t.click(5, 6)
    assert ex.calls == [] and marks == [(5, 6, "dry run: left_click")]


def test_blocked_key_never_runs():
    t, ex, *_ = make()
    assert "Blocked" in t.press_key("super+l")
    assert ex.calls == []


def test_risky_key_asks_and_respects_decline():
    t, ex, ov, *_ = make(approve=False)
    assert "declined" in t.press_key("alt+F4")
    assert ex.calls == [] and ov.confirms


def test_stop_is_reported_once_then_cleared():
    t, ex, _, guard, _ = make()
    t.rt  # build the runtime
    guard.request_stop()
    assert t.type_text("hi") == STOPPED
    assert t.type_text("hi") == STOPPED and ex.calls == []  # sent together with the first: stopped as well
    t.new_request()
    assert t.type_text("hi") == "OK"


def test_confirm_tool():
    t, *_ = make(approve=True)
    assert t.confirm("send the email") == "approved"
    t2, *_ = make(approve=False)
    assert t2.confirm("send the email").startswith("declined")


def test_bad_click_combo():
    t, ex, *_ = make()
    assert t.click(1, 1, button="right", clicks=2).startswith("Error")


def test_mcp_server_lists_direct_tools():
    from triple.mcp_server import create_server

    ex, ov, guard = Exec(), RecordingOverlay(), Guard()
    server = create_server(Config(), runtime_factory=lambda c: None,
                           direct_factory=lambda c: Runtime(FakeScreen(), ex, ov, guard))
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"screenshot", "zoom", "click", "type_text", "press_key", "scroll", "drag",
            "annotate", "confirm", "triple_run_task", "speak", "open_shortcut"} <= names


def test_mcp_server_without_task_tools():
    from triple.mcp_server import create_server

    ex, ov, guard = Exec(), RecordingOverlay(), Guard()
    server = create_server(Config(), runtime_factory=lambda c: None,
                           direct_factory=lambda c: Runtime(FakeScreen(), ex, ov, guard), task_tools=False)
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert "click" in names and not names & {"triple_run_task", "triple_task_status", "triple_stop"}


def test_no_task_tools_flag():
    import triple.cli as cli

    seen = {}
    cli.cmd_mcp, old = (lambda a: seen.setdefault("a", a) and 0), cli.cmd_mcp
    try:
        cli.main(["mcp", "--no-task-tools"])
    finally:
        cli.cmd_mcp = old
    assert seen["a"].no_task_tools is True


def test_esc_esc_during_the_user_pause_cancels_even_if_another_part_resets_the_flag():
    import threading
    import time

    t, ex, ov, guard, _ = make()
    t.rt
    guard._last_user_input = time.monotonic()  # the user is moving the mouse: the action waits

    def user_stops_then_voice_loop_resets():
        time.sleep(0.2)
        guard.request_stop()
        guard.reset()

    threading.Thread(target=user_stops_then_voice_loop_resets).start()
    assert t.press_key("Return") == STOPPED
    assert ex.calls == []
