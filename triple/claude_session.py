"""A long-lived Claude Code session for `triple voice`, billed to the user's Claude plan.

Claude Code runs headless (`claude -p`) with stream-json in and out, so one process serves the whole
conversation: no start-up per request, and Triple's MCP server and overlay start once. It gets no
built-in tools and only Triple's MCP tools, and never an API key: its environment is stripped of every
variable that would bill anything other than the plan Claude Code is signed in with.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from .runtime import cut_claude, note_request

BILLING_OVERRIDES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                     "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolUse:
    name: str
    given: dict = field(default_factory=dict, compare=False)  # what the tool was called with
    id: str = field(default="", compare=False)


@dataclass(frozen=True)
class ToolDone:
    id: str
    ok: bool
    text: str = ""


@dataclass(frozen=True)
class TurnEnd:
    ok: bool
    text: str = ""
    died: bool = field(default=False, compare=False)  # Claude Code itself ended in the middle


@dataclass(frozen=True)
class Retrying:
    """Claude did not answer and Claude Code asks again by itself."""
    attempt: int
    most: int


@dataclass(frozen=True)
class StillStarting:
    """Triple's tools take long to start (a virus scanner reads them the first time): nothing is wrong yet."""


@dataclass(frozen=True)
class LimitNear:
    """The plan's limit is nearly used up; Claude still answers."""
    window: str  # "five_hour", "seven_day", ...
    used: float  # 0-1, 0 where it was not said
    resets: int  # seconds since 1970, 0 where it was not said


Event = TextDelta | ToolUse | ToolDone | TurnEnd | Retrying | StillStarting | LimitNear

NO_TOOLS = "Triple's tools did not start"

# What Claude Code says when a turn fails, in its own words -> what kind of trouble it is.
_TROUBLES = [
    ("tools", re.compile(rf"^{re.escape(NO_TOOLS)}")),
    ("login", re.compile(r"\blog ?in\b|logged (?:in|out)|authenticat|\b401\b|oauth|invalid api key", re.I)),
    ("limit", re.compile(r"(?:usage|session|weekly|daily|opus|sonnet|5-hour) limit|hit your .{0,30}limit|limit reached|out of (?:extra )?usage", re.I)),
    ("busy", re.compile(r"overloaded|\b(?:429|50[0234]|529)\b|rate.?limit|internal server error", re.I)),
    ("offline", re.compile(r"unable to connect|connection (?:error|refused|reset|closed)|fetch failed|ENOTFOUND|ECONN[A-Z]+|"
                           r"ENETUNREACH|EHOSTUNREACH|ETIMEDOUT|EAI_AGAIN|socket hang up|timed out", re.I)),
]
_SAID = {
    "tools": "Triple의 손과 눈이 켜지지 않아서 화면을 보거나 움직일 수 없어요. Triple을 껐다 켜고, 그래도 안 되면 다시 설치해 주세요.",
    "login": "Claude 로그인이 풀렸어요. 다시 로그인해 주세요.",
    "limit": "Claude 사용 한도를 다 썼어요.",
    "busy": "Claude가 지금 붐벼요. 잠시 뒤에 다시 해 주세요.",
    "offline": "인터넷이 끊겨서 Claude와 이어지지 않아요. 연결을 확인해 주세요.",
    "gone": "Claude Code가 중간에 꺼졌어요.",
}


def near_said(near: LimitNear) -> str:
    """For the user, before the limit stops anything."""
    which = "이번 주 Claude 한도" if near.window.startswith("seven_day") else "지금 Claude 한도"
    used = f"를 {min(100, round(near.used * 100))}% 썼어요" if near.used else "를 거의 다 썼어요"
    t = time.localtime(near.resets) if near.resets else None
    again = f" {t.tm_mon}월 {t.tm_mday}일 {t.tm_hour}시 {t.tm_min:02d}분에 다시 차요." if t else ""
    return f"{which}{used}.{again} 하던 일은 이어서 해요. 아껴 두려면 Esc를 두 번 눌러 멈추세요. 배운 일과 “볼륨 줄여줘” 같은 말은 한도 없이 돼요."


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def resets_at(text: str, now: dt.datetime | None = None) -> dt.datetime | None:
    """When the limit is over, as a time of this PC; None where it was not said."""
    now = now or dt.datetime.now()
    stamp = re.search(r"\|(\d{10})\b", text)
    if stamp:
        return dt.datetime.fromtimestamp(int(stamp[1]))
    said = re.search(r"resets?\s+(?:at\s+)?(?:(?P<mon>[a-z]{3})[a-z]*\.?\s+(?P<d>\d{1,2})(?:,|\s+at)?\s+)?(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<half>am|pm)?\b", text, re.I)
    if not said or not said["half"] and not said["m"]:
        return None
    hour = int(said["h"]) % 12 + (12 if (said["half"] or "").lower() == "pm" else 0) if said["half"] else int(said["h"])
    try:
        at = now.replace(hour=hour, minute=int(said["m"] or 0), second=0, microsecond=0)
        if said["mon"]:
            at = at.replace(month=_MONTHS.index(said["mon"].lower()) + 1, day=int(said["d"]))
            return at.replace(year=at.year + 1) if at < now - dt.timedelta(days=60) else at
        return at if at > now else at + dt.timedelta(days=1)
    except ValueError:
        return None


def _when_again(text: str) -> str:
    """When the limit is over, as far as it was said: "resets 3pm (Asia/Seoul)", or a time stamp after a |."""
    stamp = re.search(r"\|(\d{10})\b", text)
    if stamp:
        t = time.localtime(int(stamp.group(1)))
        return f" {t.tm_mon}월 {t.tm_mday}일 {t.tm_hour}시 {t.tm_min:02d}분부터 다시 쓸 수 있어요."
    said = re.search(r"resets?\s+(?:at\s+)?([^\n|]{2,40})", text, re.I)
    return f" 다시 쓸 수 있는 때: {said.group(1).strip(' .')}" if said else ""


def trouble(end: TurnEnd) -> tuple[str, str]:
    """(login, limit, busy, offline, gone or "", what to tell the user) of a turn that failed."""
    kind = next((k for k, pattern in _TROUBLES if pattern.search(end.text)), "gone" if end.died else "")
    if not kind:
        return "", end.text or "Claude가 답하지 못했어요."
    why = end.text.partition(": ")[2].strip() if kind == "tools" else ""
    return kind, _SAID[kind] + (_when_again(end.text) if kind == "limit" else f"\n이유: {why}" if why else "")


def plan_only_env(env: dict[str, str]) -> dict[str, str]:
    """The environment minus anything that would make Claude Code bill an API key or another provider."""
    return {k: v for k, v in env.items() if k not in BILLING_OVERRIDES}


def _patient(env: dict[str, str]) -> dict[str, str]:
    """Claude Code gives up on tools after 30 s; the first start after an installation can take longer than that."""
    return {"MCP_TIMEOUT": str(TOOLS_WAIT_S * 1000), **env}


TOOLS_WAIT_S = 120
# The user's own hooks and modes are for their coding: in plan mode, or behind a hook that refuses, Triple could only talk.
OWN_SETTINGS = Path(__file__).with_name("claude-settings.json")


# The voice session acts only through Triple's direct tools. The task tools would start Triple's own
# Claude API agent (another bill, and live=True overrides a dry run), so they are refused here and the
# MCP server is started without them.
TASK_TOOLS = ("mcp__triple__triple_run_task", "mcp__triple__triple_task_status", "mcp__triple__triple_stop")


def find_claude() -> str | None:
    """Claude Code. The Claude app for Windows has a claude.exe too, in WindowsApps and often first on the PATH: started
    with our words it only opens its own window. Also found when it was installed after Triple started."""
    def of_the_app(path: str) -> bool:
        return "windowsapps" in path.lower()

    found = shutil.which("claude")
    if found and of_the_app(found):
        found = shutil.which("claude", path=os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep) if p and not of_the_app(p)))
    if found:
        return found
    places = [Path.home() / ".local" / "bin" / "claude.exe"]
    if os.environ.get("APPDATA"):
        places.append(Path(os.environ["APPDATA"]) / "npm" / "claude.cmd")
    return next((str(p) for p in places if p.is_file()), None)


def claude_command(mcp_config: str | None, resume_id: str | None, prompt_file: str, claude: str | None = None,
                   model: str | None = None, effort: str | None = None) -> list[str]:
    """Headless Claude Code. With mcp_config None it has no tools at all (the duplex talker).

    The prompt file replaces Claude Code's long default system prompt (meant for coding): a short prompt
    gets the first word out sooner and uses less of the plan.
    """
    exe = claude or find_claude() or "claude"
    cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--include-partial-messages", "--tools", "", "--strict-mcp-config", "--permission-mode", "default",
           "--settings", str(OWN_SETTINGS)]
    if mcp_config is not None:
        cmd += ["--mcp-config", mcp_config, "--allowedTools", "mcp__triple",
                "--disallowedTools", ",".join(TASK_TOOLS)]
    cmd += ["--system-prompt-file", prompt_file]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    # Resume this session by id: --continue would pick the folder's latest conversation, maybe not ours.
    return cmd + (["--resume", resume_id] if resume_id else [])


def write_mcp_config(path: str | Path, live: bool, speak: bool, python: str | None = None,
                     extra_args: list[str] | tuple[str, ...] = ()) -> str:
    # As this process: an installed Triple never takes modules from the user's own Python folders, where an older
    # Triple or another version of a library may be. Without this the window works and Claude has no tools.
    args = ((["-I"] if sys.flags.isolated else []) + ["-m", "triple", "mcp", "--no-task-tools"] + (["--live"] if live else [])
            + (["--speak"] if speak else []) + list(extra_args))
    data = {"mcpServers": {"triple": {"command": python or sys.executable, "args": args}}}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def try_tools(mcp_config: str | Path, seconds: float = 60.0) -> int:
    """Start Triple's tools as Claude Code does and ask for their names: how many there are, or why there are none."""
    server = json.loads(Path(mcp_config).read_text(encoding="utf-8"))["mcpServers"]["triple"]
    proc = subprocess.Popen([server["command"], *server["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                            env={**os.environ, **server.get("env", {}), "TRIPLE_TRY": "1"}, cwd=str(Path(mcp_config).parent),
                            creationflags=0x08000000 if sys.platform == "win32" else 0)
    said, errors = queue.Queue(), deque(maxlen=20)

    def read(stream, sink, end=None):
        try:
            for line in stream:
                sink(line)
        except (OSError, ValueError):
            pass
        if end is not None:
            end(None)

    reader = threading.Thread(target=read, args=(proc.stderr, errors.append), daemon=True)
    reader.start()
    threading.Thread(target=read, args=(proc.stdout, said.put, said.put), daemon=True).start()
    until = time.monotonic() + seconds

    def ask(number: int, method: str, params: dict) -> dict:
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}) + "\n")
        proc.stdin.flush()
        while True:
            line = said.get(timeout=max(0.01, until - time.monotonic()))
            if line is None:
                raise OSError("ended")
            try:
                answer = json.loads(line)
            except ValueError:
                continue
            if isinstance(answer, dict) and answer.get("id") == number:
                return answer.get("result") or {}

    try:
        ask(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "triple", "version": "1"}})
        proc.stdin.write('{"jsonrpc": "2.0", "method": "notifications/initialized"}\n')
        return len(ask(2, "tools/list", {}).get("tools") or [])
    except queue.Empty:
        raise RuntimeError(f"no answer within {seconds:.0f} seconds") from None
    except (OSError, ValueError):
        reader.join(2)
        last = next((line.strip() for line in reversed(errors) if line.strip()), "")
        raise RuntimeError(last[:300] or f"it ended at once (exit {proc.poll()})") from None
    finally:
        _kill_tree(proc)


def _tools_state(line: str) -> str | None:
    """At the start of a turn Claude Code says which tools it has: "connected", "failed", ... , "" when Triple's are
    not among them. None: this line does not say."""
    if '"init"' not in line:
        return None
    try:
        msg = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(msg, dict) or msg.get("subtype") != "init" or not isinstance(msg.get("mcp_servers"), list):
        return None
    return next((str(s.get("status") or "") for s in msg["mcp_servers"] if isinstance(s, dict) and s.get("name") == "triple"), "")


def billing_risks(home: str | Path) -> list[str]:
    """Claude Code user settings that could bill an API key or another provider instead of the plan."""
    risks = []
    for name in ("settings.json", "settings.local.json"):
        path = Path(home) / ".claude" / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if data.get("apiKeyHelper"):
            risks.append(f"{path}: apiKeyHelper")
        env = data.get("env") if isinstance(data.get("env"), dict) else {}
        risks += [f"{path}: env {k}" for k in env if k in BILLING_OVERRIDES]
    return risks


def _kill_tree(proc) -> None:
    """Kill Claude Code and everything it started (on Windows `claude` is often a .cmd shim over node)."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=0x08000000)
        from .held import let_go_after_a_kill

        let_go_after_a_kill()  # its tools may have been holding ctrl for a click
    else:
        proc.kill()


def _session_id(line: str) -> str | None:
    try:
        msg = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return None
    sid = msg.get("session_id") if isinstance(msg, dict) else None
    return sid if isinstance(sid, str) and sid else None


def _ends_a_turn(line: str) -> bool:
    return bool(re.search(r'"type":\s*"result"', line)) and any(isinstance(e, TurnEnd) for e in parse_events(line))


def _first_text(content) -> str:
    text = content if isinstance(content, str) else next(
        (str(c.get("text") or "") for c in content or [] if isinstance(c, dict) and c.get("type") == "text"), "")
    if text.startswith('{"result":'):  # a tool that only answers in words comes wrapped
        try:
            return str(json.loads(text)["result"])
        except (ValueError, KeyError, TypeError):
            pass
    return text


def parse_events(line: str) -> list[Event]:
    """Events from one stream-json line; anything unknown or malformed yields nothing."""
    try:
        msg = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(msg, dict):
        return []
    kind = msg.get("type")
    if kind == "stream_event":
        ev = msg.get("event") or {}
        d = ev.get("delta") or {}
        if ev.get("type") == "content_block_delta" and d.get("type") == "text_delta" and d.get("text"):
            return [TextDelta(d["text"])]
    elif kind == "assistant":
        content = (msg.get("message") or {}).get("content") or []
        return [ToolUse(str(b.get("name", "")), b["input"] if isinstance(b.get("input"), dict) else {},
                        str(b.get("id") or "")) for b in content
                if isinstance(b, dict) and b.get("type") == "tool_use"]
    elif kind == "user":
        content = (msg.get("message") or {}).get("content")
        return [ToolDone(str(b.get("tool_use_id") or ""), not b.get("is_error"), _first_text(b.get("content")))
                for b in (content if isinstance(content, list) else [])
                if isinstance(b, dict) and b.get("type") == "tool_result"]
    elif kind == "result":
        ok = not msg.get("is_error") and msg.get("subtype") == "success"
        return [TurnEnd(ok, str(msg.get("result") or ""))]
    elif kind == "rate_limit_event":
        info = msg.get("rate_limit_info")
        if isinstance(info, dict) and info.get("status") == "allowed_warning":
            used, resets = info.get("utilization") or info.get("surpassedThreshold"), info.get("resetsAt")
            return [LimitNear(str(info.get("rateLimitType") or ""), float(used) if isinstance(used, (int, float)) and 0 < used <= 1.5 else 0.0,
                              int(resets) if isinstance(resets, (int, float)) and resets > 0 else 0)]
    elif kind == "system" and msg.get("subtype") == "api_retry":
        attempt, most = msg.get("attempt"), msg.get("max_retries")
        return [Retrying(attempt if isinstance(attempt, int) else 1, most if isinstance(most, int) else 0)]
    return []


class ClaudeSession:
    CUT_WAIT_S = 2.0  # a stopped turn that has not ended by then: Claude Code is closed, as it always was before

    def __init__(self, command_factory: Callable[[str | None], list[str]], env: dict[str, str] | None = None,
                 popen=subprocess.Popen, cwd: str | None = None, kill_tree=_kill_tree, resume: str | None = None,
                 model: str = "", mode_path: str | Path | None = None) -> None:
        """`mode_path`: the file through which this Claude's own tools are told to stop (triple.runtime)."""
        self._command = command_factory
        self._cwd = cwd
        self._starts_with = self._model = self._wanted = model  # what the command names, what runs, what is wanted
        self._kill_tree = kill_tree
        self._session: str | None = resume  # an earlier talk to go on with
        self._env = _patient(plan_only_env(dict(os.environ))) if env is None else plan_only_env(env)
        self._popen = popen
        self._mcp: str | None = None  # the file that says how Triple's tools are started; None: this Claude has none
        self._proc = None
        self._lines: queue.Queue = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=20)
        self._stderr_thread: threading.Thread | None = None
        self._started_once = resume is not None
        self._interrupted = threading.Event()
        self._lock = threading.Lock()
        self._mode_path = mode_path
        self._flow = threading.Lock()  # which turn the lines that come belong to
        self._over = threading.Event()  # no turn is running in Claude Code
        self._over.set()
        self.watch: Callable[[str], None] | None = None  # each line of the turn that runs, at the moment it comes

    @property
    def session_id(self) -> str | None:
        return self._session

    def _start(self) -> None:
        extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
        command = self._command(self._session if self._started_once else None)
        self._mcp = command[command.index("--mcp-config") + 1] if "--mcp-config" in command else None
        proc = self._popen(command, stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                           errors="replace", env=self._env, cwd=self._cwd, **extra)
        self._started_once = True
        self._model = self._starts_with
        self._proc, self._lines, self._stderr = proc, queue.Queue(), deque(maxlen=20)
        self._over = over = threading.Event()
        over.set()

        def pump(stream, sink):
            try:
                for line in stream:
                    sink(line)
            except (OSError, ValueError):
                pass

        def sort_in(line: str | None) -> None:
            watch = None
            with self._flow:
                if self._proc is proc and self._lines is not None:
                    self._lines.put(line)
                    watch = self.watch
                elif line is not None:  # what is left of a turn that was stopped: nobody hears it
                    self._session = _session_id(line) or self._session
                if line is None or _ends_a_turn(line):
                    over.set()
            if watch is not None and line is not None:
                try:
                    watch(line)
                except Exception as exc:  # noqa: BLE001 - only a head start: the turn itself goes on
                    print(f"[triple] head start: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

        lines = self._lines
        threading.Thread(target=lambda: (pump(proc.stdout, sort_in), sort_in(None), lines.put(None)), daemon=True).start()
        self._stderr_thread = threading.Thread(target=pump, args=(proc.stderr, self._stderr.append), daemon=True)
        self._stderr_thread.start()

    def use_model(self, model: str) -> None:
        """From the next answer on, without starting again (the talk stays)."""
        with self._lock:
            self._wanted = model
            if self._proc is not None and self._proc.poll() is None:
                self._switch()

    def _switch(self) -> None:
        if self._wanted and self._wanted != self._model:
            try:
                self._proc.stdin.write(json.dumps({"type": "control_request", "request_id": f"model-{self._wanted}",
                                                   "request": {"subtype": "set_model", "model": self._wanted}}) + "\n")
                self._proc.stdin.flush()
                self._model = self._wanted
            except (OSError, ValueError):
                pass  # it ended; the next start says so

    def warm(self) -> None:
        """Start Claude Code (and with it Triple's MCP server) now, so the first request doesn't wait."""
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._start()

    def send(self, text: str, images: list[bytes] | None = None, still_wanted=lambda: True) -> Iterator[Event]:
        """Send one user message (with optional JPEG screenshots) and yield events until the turn ends.
        `still_wanted`: asked once nothing before this message can stop it any more; a stop that came just before
        would otherwise be taken for one of the turn before."""
        content: str | list = text
        if images:
            import base64

            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(b).decode("ascii")}} for b in images]
            content.append({"type": "text", "text": text})
        if not self._over.wait(self.CUT_WAIT_S):  # the turn before was stopped and still goes on
            self._end()
        if self._mode_path is not None:
            note_request(self._mode_path)  # the stop before it is over
        message = json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False) + "\n"
        talk, once_more = (self._session, self._started_once), False
        with self._lock:
            self._interrupted.clear()
            if not still_wanted():
                if self._mode_path is not None:
                    cut_claude(self._mode_path)
                yield TurnEnd(False, "stopped")
                return
            proc, lines = self._put(message)
        asked = time.monotonic()
        begun: float | None = asked  # None: Claude Code said that it is ready, or the user knows it takes long
        while True:
            if self._interrupted.is_set():
                yield TurnEnd(False, "stopped")
                return
            try:
                line = lines.get(timeout=0.05)
            except queue.Empty:
                if begun is not None and self._mcp is not None and time.monotonic() - begun > self.LONG_START_S:
                    begun = None
                    yield StillStarting()
                continue
            if line is None:
                stopped = self._interrupted.is_set()
                end = TurnEnd(False, "stopped") if stopped else TurnEnd(False, self._exit_message(proc), died=True)
                with self._lock:
                    if self._proc is proc:
                        self._proc = None
                yield end
                return
            state = _tools_state(line) if self._mcp is not None else None
            if state is not None:
                begun = None
                if state not in ("connected", "pending"):  # it would only answer that it cannot see the screen
                    self._end(proc)
                    self._session, self._started_once = talk
                    waited = time.monotonic() - asked
                    if once_more or waited > TOOLS_WAIT_S / 2:  # not for minutes once more
                        why = f"{waited:.0f}초를 기다려도 켜지지 않았어요." if waited > TOOLS_WAIT_S / 2 else self._why(state)
                        yield TurnEnd(False, f"{NO_TOOLS}: {why}")
                        return
                    once_more, begun = True, time.monotonic()
                    print(f"[triple] the tools: {state or 'missing'}; starting Claude Code again", file=sys.stderr, flush=True)
                    with self._lock:
                        if not self._interrupted.is_set():
                            proc, lines = self._put(message)
                    continue
            self._session = _session_id(line) or self._session
            for event in parse_events(line):
                yield event
                if isinstance(event, TurnEnd):
                    return

    LONG_START_S = 8.0

    def _put(self, message: str) -> tuple:
        """The message goes to Claude Code, started when it does not run (with the lock held)."""
        if self._proc is None or self._proc.poll() is not None:
            self._start()
        self._switch()
        with self._flow:
            if self._lines is None:  # the turn before was stopped: nothing of it is in the new one
                self._lines = queue.Queue()
            self._over.clear()
        proc, lines = self._proc, self._lines
        try:
            proc.stdin.write(message)
            proc.stdin.flush()
        except (OSError, ValueError):
            pass  # the process died; the reader reports it
        return proc, lines

    def _why(self, state: str) -> str:
        if not state:
            return "Claude Code의 설정이나 회사 정책이 Triple의 도구를 막고 있어요."
        try:
            try_tools(self._mcp, 30)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            why = str(exc) or type(exc).__name__
        else:
            why = "Claude Code와 이어지지 않았어요."  # alone they start
        print(f"[triple] the tools: {why}", file=sys.stderr, flush=True)
        return why

    def _exit_message(self, proc) -> str:
        if self._stderr_thread:
            self._stderr_thread.join(0.5)
        tail = " ".join(s.strip() for s in self._stderr if s.strip())
        return tail[-300:] or f"Claude Code stopped (exit {proc.poll()})."

    def interrupt(self) -> None:
        """Stop the running turn and its hands now. Claude Code stays up, so the next words are answered at once;
        only one that does not end its turn in time is closed (the next send() starts it again and goes on)."""
        self._interrupted.set()
        if self._mode_path is not None:
            cut_claude(self._mode_path)
        with self._lock:
            proc = self._proc
            with self._flow:
                self._lines, over = None, self._over
                if proc is None or over.is_set():
                    return
            try:
                proc.stdin.write(json.dumps({"type": "control_request", "request_id": f"stop-{time.monotonic_ns()}",
                                             "request": {"subtype": "interrupt"}}) + "\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                pass  # it ended by itself

        def see_it_end() -> None:
            if not over.wait(self.CUT_WAIT_S):
                self._end(proc)

        threading.Thread(target=see_it_end, name="triple-claude-stop", daemon=True).start()

    def _end(self, only=None) -> None:
        """Close Claude Code and everything it started (`only`: unless another one runs by now)."""
        with self._lock:
            proc = self._proc
            if proc is None or (only is not None and proc is not only):
                return
            self._proc = None
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        if proc.poll() is None:
            self._kill_tree(proc)
        self._over.set()

    def close(self) -> None:
        self._interrupted.set()
        self._end()
