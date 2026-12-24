"""A long-lived Claude Code session for `triple voice`, billed to the user's Claude plan.

Claude Code runs headless (`claude -p`) with stream-json in and out, so one process serves the whole
conversation: no start-up per request, and Triple's MCP server and overlay start once. It gets no
built-in tools and only Triple's MCP tools, and never an API key: its environment is stripped of every
variable that would bill anything other than the plan Claude Code is signed in with.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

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


Event = TextDelta | ToolUse | ToolDone | TurnEnd


def plan_only_env(env: dict[str, str]) -> dict[str, str]:
    """The environment minus anything that would make Claude Code bill an API key or another provider."""
    return {k: v for k, v in env.items() if k not in BILLING_OVERRIDES}


# The voice session acts only through Triple's direct tools. The task tools would start Triple's own
# Claude API agent (another bill, and live=True overrides a dry run), so they are refused here and the
# MCP server is started without them.
TASK_TOOLS = ("mcp__triple__triple_run_task", "mcp__triple__triple_task_status", "mcp__triple__triple_stop")


def claude_command(mcp_config: str | None, resume_id: str | None, prompt_file: str, claude: str | None = None,
                   model: str | None = None, effort: str | None = None) -> list[str]:
    """Headless Claude Code. With mcp_config None it has no tools at all (the duplex talker).

    The prompt file replaces Claude Code's long default system prompt (meant for coding): a short prompt
    gets the first word out sooner and uses less of the plan.
    """
    exe = claude or shutil.which("claude") or "claude"
    cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--include-partial-messages", "--tools", "", "--strict-mcp-config"]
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
    args = (["-m", "triple", "mcp", "--no-task-tools"] + (["--live"] if live else [])
            + (["--speak"] if speak else []) + list(extra_args))
    data = {"mcpServers": {"triple": {"command": python or sys.executable, "args": args}}}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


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
    else:
        proc.kill()


def _session_id(line: str) -> str | None:
    try:
        msg = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return None
    sid = msg.get("session_id") if isinstance(msg, dict) else None
    return sid if isinstance(sid, str) and sid else None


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
    return []


class ClaudeSession:
    def __init__(self, command_factory: Callable[[str | None], list[str]], env: dict[str, str] | None = None,
                 popen=subprocess.Popen, cwd: str | None = None, kill_tree=_kill_tree, resume: str | None = None,
                 model: str = "") -> None:
        self._command = command_factory
        self._cwd = cwd
        self._starts_with = self._model = self._wanted = model  # what the command names, what runs, what is wanted
        self._kill_tree = kill_tree
        self._session: str | None = resume  # an earlier talk to go on with
        self._env = plan_only_env(dict(os.environ) if env is None else env)
        self._popen = popen
        self._proc = None
        self._lines: queue.Queue = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=20)
        self._stderr_thread: threading.Thread | None = None
        self._started_once = resume is not None
        self._interrupted = threading.Event()
        self._lock = threading.Lock()

    @property
    def session_id(self) -> str | None:
        return self._session

    def _start(self) -> None:
        extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
        proc = self._popen(self._command(self._session if self._started_once else None), stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                           errors="replace", env=self._env, cwd=self._cwd, **extra)
        self._started_once = True
        self._model = self._starts_with
        self._proc, self._lines, self._stderr = proc, queue.Queue(), deque(maxlen=20)

        def pump(stream, sink):
            try:
                for line in stream:
                    sink(line)
            except (OSError, ValueError):
                pass

        lines = self._lines
        threading.Thread(target=lambda: (pump(proc.stdout, lines.put), lines.put(None)), daemon=True).start()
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

    def send(self, text: str, images: list[bytes] | None = None) -> Iterator[Event]:
        """Send one user message (with optional JPEG screenshots) and yield events until the turn ends."""
        content: str | list = text
        if images:
            import base64

            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(b).decode("ascii")}} for b in images]
            content.append({"type": "text", "text": text})
        with self._lock:
            self._interrupted.clear()
            if self._proc is None or self._proc.poll() is not None:
                self._start()
            self._switch()
            proc, lines = self._proc, self._lines
            try:
                proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": content}},
                                            ensure_ascii=False) + "\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                pass  # the process died; the reader reports it below
        while True:
            if self._interrupted.is_set():
                yield TurnEnd(False, "stopped")
                return
            try:
                line = lines.get(timeout=0.05)
            except queue.Empty:
                continue
            if line is None:
                stopped = self._interrupted.is_set()
                yield TurnEnd(False, "stopped" if stopped else self._exit_message(proc))
                with self._lock:
                    if self._proc is proc:
                        self._proc = None
                return
            self._session = _session_id(line) or self._session
            for event in parse_events(line):
                yield event
                if isinstance(event, TurnEnd):
                    return

    def _exit_message(self, proc) -> str:
        if self._stderr_thread:
            self._stderr_thread.join(0.5)
        tail = " ".join(s.strip() for s in self._stderr if s.strip())
        return tail[-300:] or f"Claude Code stopped (exit {proc.poll()})."

    def interrupt(self) -> None:
        """Stop the running turn now. The next send() starts Claude Code again and resumes this session."""
        self._interrupted.set()
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        if proc.poll() is None:
            self._kill_tree(proc)

    def close(self) -> None:
        self.interrupt()
