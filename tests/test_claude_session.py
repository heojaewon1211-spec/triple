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
    cmd = claude_command("C:/t/mcp.json", resume=False, prompt_file="C:/t/prompt.txt", claude="claude")
    assert cmd[:2] == ["claude", "-p"]
    assert cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd
    assert cmd[cmd.index("--mcp-config") + 1] == "C:/t/mcp.json"
    assert cmd[cmd.index("--allowedTools") + 1] == "mcp__triple"
    assert cmd[cmd.index("--input-format") + 1] == "stream-json"
    assert cmd[cmd.index("--output-format") + 1] == "stream-json"
    assert cmd[cmd.index("--append-system-prompt-file") + 1] == "C:/t/prompt.txt"
    assert "--continue" not in cmd
    assert "--continue" in claude_command("m", resume=True, prompt_file="p", claude="claude")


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

    s = ClaudeSession(lambda resume: ["claude", "-p"] + (["--continue"] if resume else []),
                      env={"PATH": "/bin"}, popen=popen)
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
    s, procs = make_session(([result()], None, ""), ([result()], None, ""))  # a live process stays up
    list(s.send("first"))
    s.interrupt()
    assert procs[0].killed
    list(s.send("second"))
    assert procs[0].args == ["claude", "-p"] and procs[1].args == ["claude", "-p", "--continue"]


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
    assert server == {"command": "py", "args": ["-m", "triple", "mcp", "--speak"]}
    live = json.loads(open(write_mcp_config(tmp_path / "l.json", live=True, speak=False, python="py"),
                           encoding="utf-8").read())["mcpServers"]["triple"]
    assert live["args"] == ["-m", "triple", "mcp", "--live"]
