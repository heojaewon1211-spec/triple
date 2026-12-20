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
from dataclasses import dataclass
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


@dataclass(frozen=True)
class TurnEnd:
    ok: bool
    text: str = ""


Event = TextDelta | ToolUse | TurnEnd


def plan_only_env(env: dict[str, str]) -> dict[str, str]:
    """The environment minus anything that would make Claude Code bill an API key or another provider."""
    return {k: v for k, v in env.items() if k not in BILLING_OVERRIDES}


def claude_command(mcp_config: str, resume: bool, prompt_file: str, claude: str | None = None) -> list[str]:
    exe = claude or shutil.which("claude") or "claude"
    cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--include-partial-messages", "--tools", "", "--strict-mcp-config", "--mcp-config", mcp_config,
           "--allowedTools", "mcp__triple", "--append-system-prompt-file", prompt_file]
    return cmd + (["--continue"] if resume else [])


def write_mcp_config(path: str | Path, live: bool, speak: bool, python: str | None = None) -> str:
    args = ["-m", "triple", "mcp"] + (["--live"] if live else []) + (["--speak"] if speak else [])
    data = {"mcpServers": {"triple": {"command": python or sys.executable, "args": args}}}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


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
        return [ToolUse(str(b.get("name", ""))) for b in content
                if isinstance(b, dict) and b.get("type") == "tool_use"]
    elif kind == "result":
        ok = not msg.get("is_error") and msg.get("subtype") == "success"
        return [TurnEnd(ok, str(msg.get("result") or ""))]
    return []


class ClaudeSession:
    def __init__(self, command_factory: Callable[[bool], list[str]], env: dict[str, str] | None = None,
                 popen=subprocess.Popen) -> None:
        self._command = command_factory
        self._env = plan_only_env(dict(os.environ) if env is None else env)
        self._popen = popen
        self._proc = None
        self._lines: queue.Queue = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=20)
        self._stderr_thread: threading.Thread | None = None
        self._started_once = False
        self._interrupted = threading.Event()
        self._lock = threading.Lock()

    def _start(self) -> None:
        extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
        proc = self._popen(self._command(self._started_once), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                           env=self._env, **extra)
        self._started_once = True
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

    def send(self, text: str) -> Iterator[Event]:
        """Send one user message and yield events until the turn ends, fails or is interrupted."""
        with self._lock:
            self._interrupted.clear()
            if self._proc is None or self._proc.poll() is not None:
                self._start()
            proc, lines = self._proc, self._lines
            try:
                proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}},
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
                yield TurnEnd(False, self._exit_message(proc))
                with self._lock:
                    if self._proc is proc:
                        self._proc = None
                return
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
        """Stop the running turn now. The next send() starts Claude Code again with --continue."""
        self._interrupted.set()
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.kill()

    def close(self) -> None:
        self.interrupt()
