import io
import json
import time

from triple.claude_session import (ClaudeSession, TextDelta, ToolUse, TurnEnd, claude_command,
                                   parse_events, plan_only_env, write_mcp_config)

BILLING_VARS = ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"]


def test_plan_only_env_strips_every_billing_override():
    env = {name: "x" for name in BILLING_VARS} | {"PATH": "/bin", "APPDATA": "C:/a"}
    assert plan_only_env(env) == {"PATH": "/bin", "APPDATA": "C:/a"}


def test_command_limits_tools_to_triple():
    cmd = claude_command("C:/t/mcp.json", None, prompt_file="C:/t/prompt.txt", claude="claude")
    assert cmd[:2] == ["claude", "-p"]
    assert cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd
    assert cmd[cmd.index("--mcp-config") + 1] == "C:/t/mcp.json"
    assert cmd[cmd.index("--allowedTools") + 1] == "mcp__triple"
    assert cmd[cmd.index("--input-format") + 1] == "stream-json"
    assert cmd[cmd.index("--output-format") + 1] == "stream-json"
    assert cmd[cmd.index("--system-prompt-file") + 1] == "C:/t/prompt.txt"
    assert "--continue" not in cmd
    assert "--continue" not in claude_command("m", "id", prompt_file="p", claude="claude")


def delta(text):
    return json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
                                                          "delta": {"type": "text_delta", "text": text}}})


def result(ok=True, text="끝"):
    return json.dumps({"type": "result", "subtype": "success" if ok else "error_during_execution",
                       "is_error": not ok, "result": text})


TOOL = json.dumps({"type": "assistant", "message": {"content": [
    {"type": "text", "text": "열게요"}, {"type": "tool_use", "name": "mcp__triple__click", "input": {}}]}})


def test_parse_events():
    assert parse_events(delta("안녕")) == [TextDelta("안녕")]
    assert parse_events(TOOL) == [ToolUse("mcp__triple__click")]
    assert parse_events(result()) == [TurnEnd(True, "끝")]
    assert parse_events(result(False, "boom")) == [TurnEnd(False, "boom")]
    assert parse_events("not json") == []
    assert parse_events(json.dumps({"type": "system", "subtype": "init"})) == []


class FakeProc:
    def __init__(self, args, lines, exit_code=0, stderr=""):
        self.args = args
        self.stdin = io.StringIO()
        self.stdout = io.StringIO("".join(line + "\n" for line in lines))
        self.stderr = io.StringIO(stderr)
        self.code = exit_code
        self.killed = False

    def poll(self):
        if self.killed:
            return -9
        return self.code if self.stdout.tell() == len(self.stdout.getvalue()) else None

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return self.poll()


def make_session(*scripts):
    procs, scripts = [], list(scripts)

    def popen(args, **kw):
        lines, code, err = scripts.pop(0)
        procs.append(FakeProc(args, lines, code, err))
        procs[-1].kw = kw
        return procs[-1]

    s = ClaudeSession(lambda resume_id: ["claude", "-p"] + (["--resume", resume_id] if resume_id else []),
                      env={"PATH": "/bin"}, popen=popen, kill_tree=lambda p: p.kill())
    return s, procs


def test_send_streams_until_turn_end_and_writes_user_message():
    s, procs = make_session(([delta("메모장을 "), delta("열게요."), TOOL, result()], 0, ""))
    events = list(s.send("메모장 열어줘"))
    assert events == [TextDelta("메모장을 "), TextDelta("열게요."), ToolUse("mcp__triple__click"), TurnEnd(True, "끝")]
    sent = json.loads(procs[0].stdin.getvalue().splitlines()[0])
    assert sent == {"type": "user", "message": {"role": "user", "content": "메모장 열어줘"}}
    assert procs[0].kw["env"] == {"PATH": "/bin"}


def test_process_exit_mid_turn_reports_error_with_stderr():
    s, _ = make_session(([delta("잠깐")], 1, "Invalid API key · Please run /login"))
    events = list(s.send("hi"))
    assert events[-1].ok is False and "login" in events[-1].text


def test_after_interrupt_next_send_resumes_the_conversation():
    s, procs = make_session(([INIT, result()], None, ""), ([result()], None, ""))  # a live process stays up
    list(s.send("first"))
    s.interrupt()
    assert procs[0].killed
    list(s.send("second"))
    assert procs[0].args == ["claude", "-p"] and procs[1].args == ["claude", "-p", "--resume", "sess-1"]


def test_interrupt_ends_a_running_send():
    s, procs = make_session(([delta("길게")], None, ""))  # never finishes on its own
    gen = s.send("x")
    assert next(gen) == TextDelta("길게")
    start = time.monotonic()
    s.interrupt()
    rest = list(gen)
    assert rest[-1] == TurnEnd(False, "stopped") and time.monotonic() - start < 1


def test_mcp_config(tmp_path):
    path = write_mcp_config(tmp_path / "m.json", live=False, speak=True, python="py")
    server = json.loads(open(path, encoding="utf-8").read())["mcpServers"]["triple"]
    assert server == {"command": "py", "args": ["-m", "triple", "mcp", "--no-task-tools", "--speak"]}
    live = json.loads(open(write_mcp_config(tmp_path / "l.json", live=True, speak=False, python="py"),
                           encoding="utf-8").read())["mcpServers"]["triple"]
    assert live["args"] == ["-m", "triple", "mcp", "--no-task-tools", "--live"]


# Final review fixes -----------------------------------------------------------------------
from triple.claude_session import billing_risks  # noqa: E402


def test_command_never_allows_task_tools():
    cmd = claude_command("m", None, "p", claude="claude")
    denied = cmd[cmd.index("--disallowedTools") + 1].split(",")
    assert {"mcp__triple__triple_run_task", "mcp__triple__triple_task_status",
            "mcp__triple__triple_stop"} <= set(denied)


def test_resume_uses_the_session_id_not_the_folders_last_conversation():
    assert "--continue" not in claude_command("m", "abc-123", "p", claude="claude")
    cmd = claude_command("m", "abc-123", "p", claude="claude")
    assert cmd[cmd.index("--resume") + 1] == "abc-123"
    assert "--resume" not in claude_command("m", None, "p", claude="claude")


def test_mcp_config_has_no_task_tools_and_keeps_options(tmp_path):
    path = write_mcp_config(tmp_path / "m.json", live=False, speak=False, python="py",
                            extra_args=["--config", "C:/c.toml", "--monitor", "2"])
    args = json.loads(open(path, encoding="utf-8").read())["mcpServers"]["triple"]["args"]
    assert args == ["-m", "triple", "mcp", "--no-task-tools", "--config", "C:/c.toml", "--monitor", "2"]


def session_with_ids(*scripts):
    procs, scripts = [], list(scripts)
    killed = []

    def popen(args, **kw):
        lines, code, err = scripts.pop(0)
        procs.append(FakeProc(args, lines, code, err))
        procs[-1].kw = kw
        return procs[-1]

    s = ClaudeSession(lambda resume_id: ["claude"] + (["--resume", resume_id] if resume_id else []),
                      env={}, popen=popen, cwd="C:/work", kill_tree=killed.append)
    return s, procs, killed


INIT = json.dumps({"type": "system", "subtype": "init", "session_id": "sess-1"})


def test_restart_resumes_the_same_session_in_a_private_folder():
    s, procs, _ = session_with_ids(([INIT, result()], None, ""), ([result()], None, ""))
    list(s.send("first"))
    s.interrupt()
    list(s.send("second"))
    assert procs[0].args == ["claude"] and procs[1].args == ["claude", "--resume", "sess-1"]
    assert procs[0].kw["cwd"] == "C:/work"


def test_interrupt_kills_the_whole_tree_and_closes_stdin():
    s, procs, killed = session_with_ids(([delta("x")], None, ""))
    gen = s.send("x")
    next(gen)
    s.interrupt()
    assert killed == [procs[0]] and procs[0].stdin.closed


class EndsOnInterrupt(io.StringIO):
    """stdout that ends as soon as the session is interrupted, like a killed process."""

    def __init__(self, session):
        super().__init__()
        self.session = session

    def __iter__(self):
        self.session.interrupt()
        return iter([])


def test_a_stop_is_reported_as_stopped_not_as_a_crash():
    for _ in range(30):
        holder = {}

        def popen(args, **kw):
            p = FakeProc(args, [], None, "")
            p.stdout = EndsOnInterrupt(holder["s"])
            return p

        holder["s"] = ClaudeSession(lambda r: ["claude"], env={}, popen=popen, kill_tree=lambda p: None)
        assert list(holder["s"].send("x"))[-1] == TurnEnd(False, "stopped")


def test_billing_risks(tmp_path):
    (tmp_path / ".claude").mkdir()
    settings = tmp_path / ".claude" / "settings.json"
    assert billing_risks(tmp_path) == []
    settings.write_text(json.dumps({"apiKeyHelper": "get-key.sh"}), encoding="utf-8")
    assert any("apiKeyHelper" in r for r in billing_risks(tmp_path))
    settings.write_text(json.dumps({"env": {"ANTHROPIC_API_KEY": "sk-x", "FOO": "1"}}), encoding="utf-8")
    assert any("ANTHROPIC_API_KEY" in r for r in billing_risks(tmp_path))
    settings.write_text(json.dumps({"env": {"FOO": "1"}, "model": "opus"}), encoding="utf-8")
    assert billing_risks(tmp_path) == []
    (tmp_path / ".claude" / "settings.local.json").write_text("{not json", encoding="utf-8")
    assert billing_risks(tmp_path) == []


def test_the_model_changes_from_one_answer_to_the_next_without_starting_again():
    s, procs = make_session(([INIT, result(), result(), result()], None, ""))
    s._starts_with = s._model = s._wanted = "opus"
    for model in ("haiku", "haiku", "opus"):
        s.use_model(model)
        list(s.send("x"))
    asked = [json.loads(line) for line in procs[0].stdin.getvalue().splitlines()]
    assert [a["request"]["model"] if a["type"] == "control_request" else "-" for a in asked] == ["haiku", "-", "-", "opus", "-"]
    assert len(procs) == 1
