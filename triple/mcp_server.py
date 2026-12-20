"""MCP server over stdio, so other agents (Claude Code, Claude Desktop) can drive Triple.

Register with:  claude mcp add triple -- triple mcp
"""

from __future__ import annotations

import io
import itertools
import threading
from dataclasses import replace

from .config import Config

try:  # mcp 2.x
    from mcp.server.mcpserver import Image, MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server, Image  # type: ignore[no-redef]


class TaskRunner:
    """Runs one task at a time in the background and remembers results."""

    def __init__(self, cfg: Config, runtime_factory) -> None:
        self.cfg = cfg
        self._factory = runtime_factory
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self.tasks: dict[int, dict] = {}
        self._guard = None

    def busy(self) -> bool:
        return any(t["status"] == "running" for t in self.tasks.values())

    def start(self, task: str, live: bool) -> int:
        with self._lock:
            if self.busy():
                raise RuntimeError("another task is still running; call triple_stop or wait")
            task_id = next(self._ids)
            self.tasks[task_id] = {"task": task, "status": "running", "summary": "", "live": live}
        cfg = replace(self.cfg, live=live)

        def work():
            agent = guard = overlay = None
            try:
                agent, guard, overlay = self._factory(cfg)
                self._guard = guard
                res = agent.run(task)
                self.tasks[task_id].update(status=res.status, summary=res.summary, steps=res.steps)
            except Exception as exc:  # noqa: BLE001 - reported through task status
                self.tasks[task_id].update(status="error", summary=str(exc))
            finally:
                self._guard = None
                if overlay:
                    overlay.close()
                if guard:
                    guard.close()

        threading.Thread(target=work, daemon=True, name=f"triple-task-{task_id}").start()
        return task_id

    def stop(self) -> bool:
        guard = self._guard
        if guard is None:
            return False
        guard.request_stop()
        return True


def create_server(cfg: Config, runtime_factory=None):
    if runtime_factory is None:
        from .cli import build_runtime

        def runtime_factory(c):
            return build_runtime(c)

    runner = TaskRunner(cfg, runtime_factory)
    server = _Server("triple", instructions=(
        "Triple operates this Windows desktop with Claude computer use. Start a task with "
        "triple_run_task, then poll triple_task_status. Tasks are dry runs unless live=true."
    ))

    @server.tool()
    def triple_observe() -> Image:
        """Take a screenshot of the primary display."""
        from .screen import Screen

        buf = io.BytesIO()
        Screen(cfg.screenshot_long_edge, cfg.monitor).screenshot().save(buf, format="PNG")
        return Image(data=buf.getvalue(), format="png")

    @server.tool()
    def triple_run_task(task: str, live: bool = False) -> str:
        """Start a desktop task in the background. live=false (default) only shows the planned actions."""
        task_id = runner.start(task, live)
        return f"started task {task_id} ({'live' if live else 'dry run'})"

    @server.tool()
    def triple_task_status(task_id: int) -> str:
        """Report a task's status: running, done, stopped, refused, max_steps or error."""
        t = runner.tasks.get(task_id)
        if not t:
            return f"no task {task_id}"
        return f"{t['status']}: {t['summary']}".strip()

    @server.tool()
    def triple_stop() -> str:
        """Stop the running task."""
        return "stopping" if runner.stop() else "nothing is running"

    server._triple_runner = runner  # for tests
    return server


def serve(cfg: Config) -> None:
    create_server(cfg).run("stdio")
