"""A head start (1.7.0): the first steps are done while Claude is still writing the rest of them.

Claude Code hands a tool over only when every word of it is written: for three steps and their closing words that is
about a second after the first step is known. So Triple's window reads along, does each step that is complete, and leaves
a note next to runtime.json; Triple's MCP server, asked for all the steps a moment later, goes on after them.

Only steps that name what they act on, and never the last one, which stays with the server: it looks at what came of it.
A step that needs the user's OK is not done here: the server asks, as always.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from .filelock import locked, read_json, write_json

EARLY = {"press_element": "pressed ", "type_into": "typed into ", "open_app": "opened "}  # and how each says that it is done
_FRESH_S = 60.0
_SAME_CALL_S = 0.3  # between two calls of Claude's there is always more: it has to see the answer to the first
_DECODER = json.JSONDecoder()


class Reader:
    """The steps in the stream of one answer, each as soon as it is written and another thing follows it."""

    def __init__(self) -> None:
        self._tools: dict[int, dict] = {}

    def feed(self, line: str) -> list[tuple[tuple[str, float], int, dict]]:
        """((id of the tool call, when it began), number of the step from 0, the step)"""
        if '"content_block_' not in line:
            return []
        try:
            ev = json.loads(line).get("event") or {}
        except (ValueError, AttributeError):
            return []
        kind, at = ev.get("type"), ev.get("index")
        if kind == "content_block_start":
            block = ev.get("content_block") or {}
            name = str(block.get("name", "")).rsplit("__", 1)[-1]
            self._tools.pop(at, None)
            if block.get("type") == "tool_use" and name in ("do_steps", "press_element", "phone_do"):
                self._tools[at] = {"id": (str(block.get("id") or ""), time.time()), "name": name, "text": "", "at": None, "n": 0}
            return []
        tool = self._tools.get(at)
        piece = (ev.get("delta") or {}).get("partial_json") if kind == "content_block_delta" else None
        if tool is None or not piece:
            return []
        tool["text"] += piece
        if tool["name"] == "phone_do":
            return self._app_there(tool)
        return self._one(tool) if tool["name"] == "press_element" else self._several(tool)

    @staticmethod
    def _app_there(tool: dict) -> list:
        """Opening an app on the phone, when that comes first: no harm in doing it twice, so nothing has to be noted down."""
        m = re.match(r'\s*\{\s*"steps"\s*:\s*\[\s*\{\s*"open"\s*:\s*("(?:[^"\\]|\\.)*")\s*\}', tool["text"])
        if m is None or tool["n"]:
            return []
        tool["n"] = 1
        return [(tool["id"], 0, {"open": json.loads(m[1])})]

    @staticmethod
    def _one(tool: dict) -> list:
        m = re.match(r'\s*\{\s*"text"\s*:\s*("(?:[^"\\]|\\.)*")\s*,', tool["text"])
        if m is None or tool["n"]:
            return []
        tool["n"] = 1
        return [(tool["id"], 0, {"action": "press_element", "text": json.loads(m[1])})]

    @staticmethod
    def _several(tool: dict) -> list:
        text, out = tool["text"], []
        if tool["at"] is None:
            m = re.search(r'"steps"\s*:\s*\[', text)
            if m is None:
                return []
            tool["at"] = m.end()
        while True:
            start = re.compile(r"[\s,]*").match(text, tool["at"]).end()
            try:
                step, end = _DECODER.raw_decode(text, start)
            except ValueError:
                return out
            if not re.match(r"\s*,", text[end:]):  # it may be the last one, or not all of it is there
                return out
            tool["at"] = end
            out.append((tool["id"], tool["n"], step))
            tool["n"] += 1


def _note(mode_path: Path | str) -> Path:
    return Path(mode_path).with_name("headstart.json")


class HeadStart:
    """The window's side: one for each request."""

    def __init__(self, mode_path, hands, go_on=lambda: True, on_done=lambda step: None, open_there=None) -> None:
        """`hands`: triple.hands.Hands. `go_on`: asked before each step. `on_done`: told of each step that is done.
        `open_there`: opens the app of that name on the phone."""
        self._open_there = open_there
        self._path, self._hands, self._go_on, self._on_done = _note(mode_path), hands, go_on, on_done
        self._tool, self._steps, self._over = ("", 0.0), [], True
        self._lock, self._worker, self._reader = threading.Lock(), None, Reader()

    def line(self, line: str) -> None:
        """One line of Claude Code's stream, at the moment it comes."""
        for tool, number, step in self._reader.feed(line):
            if "open" in step:
                if self._open_there is not None:
                    threading.Thread(target=self._open_there, args=(step["open"],), name="triple-phone-ahead", daemon=True).start()
                continue
            self.step(tool, number, step)

    def end(self) -> None:
        """The request is over: nothing more is begun."""
        with self._lock:
            self._tool, self._steps, self._over = ("", 0.0), [], True

    def step(self, tool: tuple[str, float], number: int, step: dict) -> None:
        with self._lock:
            if tool != self._tool:
                if number:  # its first step was not for here
                    return
                self._tool, self._steps, self._over = tool, [], False
                fresh = True
            else:
                fresh = False
            if self._over or not isinstance(step, dict) or step.get("action") not in EARLY or "or" in step:
                self._over = True
                return
            self._steps.append(step)
            worker = self._worker
            if worker is not None and worker.is_alive() and not fresh:
                return
            self._worker = threading.Thread(target=self._work, args=(tool, worker), name="triple-headstart", daemon=True)
            self._worker.start()

    def _next(self, tool, done: int):
        with self._lock:
            if self._tool != tool or done >= len(self._steps):
                return None
            return self._steps[done]

    def _work(self, tool, before) -> None:
        if before is not None:
            before.join(10)
        done = 0
        idle_until = time.monotonic() + 5
        try:
            while True:
                step = self._next(tool, done)
                if step is None:
                    with self._lock:
                        # the server has all the steps by now, or another answer began
                        if self._tool != tool or self._over or time.monotonic() > idle_until:
                            return
                    time.sleep(0.01)
                    continue
                if not self._go_on() or not self._do(tool, step, done):
                    with self._lock:
                        if self._tool == tool:
                            self._over = True
                    return
                done += 1
                idle_until = time.monotonic() + 5
                self._on_done(step)
        except (OSError, RuntimeError):  # no note, no head start: the server does all of it
            with self._lock:
                self._over = True

    def _do(self, tool: tuple[str, float], step: dict, number: int) -> bool:
        tool, began = tool
        words = self._hands.words() if number == 0 else None
        with locked(self._path):
            note = read_json(self._path, {})
            if not number and float(note.get("taken") or 0) > began - _SAME_CALL_S:
                return False  # the server has begun with a call just now, and it may be this one: nothing is done twice
            if not number:
                note = {"tool": tool, "done": [], "words": words}
            if note.get("tool") != tool or note.get("closed"):
                return False
            write_json(self._path, {**note, "running": True, "at": time.time()}, None)
        said = ""
        try:
            said = self._hands.step(step)
        finally:
            ok = said.startswith(EARLY[step["action"]])
            with locked(self._path):
                note = read_json(self._path, {})
                if note.get("tool") == tool:
                    done = note["done"] + ([[step, said]] if ok else [])
                    write_json(self._path, {**note, "running": False, "done": done, "at": time.time()}, None)
        return ok


class Unclear(Exception):
    """The window may have done some of the steps, and which ones is not known."""


def take(mode_path, steps: list, wait_s: float = 12.0) -> tuple[list[str], set[str] | None]:
    """The server's side: (the answers of the first steps, which are done; the names that were there before them).
    From here on the window does no more of them. Unclear: better to look than to press something twice."""
    if mode_path is None or not isinstance(steps, list):
        return [], None
    path, until, taken = _note(mode_path), time.monotonic() + wait_s, {"taken": time.time()}
    try:
        while True:
            with locked(path):
                note = read_json(path, {})
                if not note.get("tool") or time.time() - float(note.get("at") or 0) > _FRESH_S:
                    write_json(path, taken, None)
                    return [], None
                if not note.get("running"):
                    write_json(path, taken, None)
                    break
                if not note.get("closed"):
                    write_json(path, {**note, "closed": True}, None)
            if time.monotonic() > until:
                raise Unclear("the window is still at work on the first of them")
            time.sleep(0.01)
    except (OSError, RuntimeError) as exc:
        raise Unclear(str(exc)) from None
    done = note.get("done") or []
    if [step for step, _ in done] != steps[:len(done)]:
        raise Unclear("done already: " + "; ".join(answer for _, answer in done))
    words = note.get("words")
    return [str(answer) for _, answer in done], set(words) if isinstance(words, list) else None


def went_on(said: list[str], steps: list, rest: str) -> str:
    """The answer of do_steps for all the steps, from what was done early and the answer for the rest of them."""
    n = len(said)
    lines = [f"{i}. {s.get('action')}: {a}" for i, (s, a) in enumerate(zip(steps, said), 1)]
    rest = re.sub(r"^(\d+)\. ", lambda m: f"{int(m[1]) + n}. ", rest, flags=re.M)
    rest = re.sub(r"^steps (\d+)-(\d+) were", lambda m: f"steps {int(m[1]) + n}-{int(m[2]) + n} were", rest, flags=re.M)
    return "\n".join([*lines, rest] if rest else lines)
