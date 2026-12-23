"""Direct tools: Triple's screen, input, overlay and safety gate, driven by Claude inside the Claude app.

Here the brain is Claude itself (Claude Code / the Claude desktop app, on the user's own Claude plan),
talking to Triple over MCP. No API key is needed. Every action still goes through Triple's safety gate,
stop/takeover guard and overlay, and runs as a dry run unless the server was started with --live.
"""

from __future__ import annotations

import functools
import re
import threading
import time
import webbrowser
from dataclasses import dataclass

from .actions import ActionError
from .config import Config
from .safety import SafetyGate, Verdict, approved_by, final_press, says_final
from .speech import MAX_SPEAK_CHARS, make_speaker

_POINTER_ACTIONS = {"left_click", "double_click", "triple_click", "right_click", "middle_click", "mouse_move",
                    "left_click_drag", "scroll", "left_mouse_down", "left_mouse_up"}

def _check_params(name: str, params: dict) -> str | None:
    from .actions import ActionError, check_keys

    try:
        if name in ("key", "hold_key") or (params.get("text") and name.endswith("click")):
            check_keys(str(params.get("text", "")))
        if name == "scroll" and params.get("scroll_direction", "down") not in ("up", "down", "left", "right"):
            return f"bad scroll_direction: {params.get('scroll_direction')!r}"
    except ActionError as exc:
        return str(exc)
    return None


def _within(inner, outer) -> bool:
    return (outer[0] <= inner[0] and outer[1] <= inner[1] and inner[2] <= outer[2] and inner[3] <= outer[3])


STOPPED = ("The user pressed Esc twice to stop. Stop now: do not take further actions, "
           "and ask the user what to do next.")

_BUTTONS = {
    ("left", 1): "left_click", ("left", 2): "double_click", ("left", 3): "triple_click",
    ("right", 1): "right_click", ("middle", 1): "middle_click",
}


@dataclass
class Runtime:
    screen: object
    executor: object
    overlay: object
    guard: object


def build_default_runtime(cfg: Config) -> Runtime:
    from .actions import MOUSE_SPEEDS, Executor
    from .guard import Guard
    from .overlay import make_overlay
    from .screen import Screen

    screen = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=cfg.monitor)
    guard = Guard()
    guard.start()
    executor = Executor(screen.geometry, on_inject=guard.mark_injected, should_stop=lambda: guard.stopped,
                        move_seconds=MOUSE_SPEEDS[cfg.mouse_speed], should_yield=guard.user_active,
                        type_delay=cfg.type_delay_ms / 1000)
    g = screen.geometry
    # stdin/stdout belong to MCP, so never fall back to console prompts here.
    overlay = make_overlay(cfg.overlay, g.left, g.top, g.width, g.height, interactive=False,
                           flight_seconds=MOUSE_SPEEDS[cfg.mouse_speed])
    return Runtime(screen, executor, overlay, guard)


def _recorded(fn):
    """Keep the step in Triple's record (triple/steps.py): only the outermost, a press is not also a click."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        if getattr(self._depth, "n", 0):
            return fn(self, *args, **kwargs)
        self._depth.n = 1
        self._undo_next = None
        app = "" if self.cfg.private_app else self._front_app().replace("\\", "/").rsplit("/", 1)[-1]
        try:
            result = fn(self, *args, **kwargs)
        finally:
            self._depth.n = 0
        if not str(result).startswith("Dry run"):
            self._undo = self._undo_next
            name = fn.__name__
            if name in ("type_text", "type_into"):
                said = [args[0]] if name == "type_into" and args else []
                what = " ".join([*map(str, said), f"({len(str(args[-1] if args else ''))}자)"])
            elif name in ("move_files", "write_sheet"):
                what = str(args[0])[:80] if name == "write_sheet" and args else ""
            else:
                what = ", ".join(map(str, [*args, *(v for k, v in kwargs.items() if k != "wait_s")]))
            self.steplog.add(name, what, str(result), app)
        return result
    return wrapper


class DirectTools:
    def __init__(self, cfg: Config, runtime_factory=build_default_runtime,
                 speaker_factory=None, opener=webbrowser.open, stream_factory=None, transcriber=None,
                 mode_file=None, uia="auto") -> None:
        self.cfg = cfg
        self._factory = runtime_factory
        self._speaker_factory = speaker_factory or (lambda: make_speaker(cfg.voice_rate, cfg))
        self._speaker = None
        self._opener = opener
        self._mode_file = mode_file
        self._uia = uia
        self._stream_factory = stream_factory
        self._transcriber = transcriber
        self._rt: Runtime | None = None
        self._watcher = None
        self._last_look = time.monotonic()
        self.gate = SafetyGate(cfg.max_type_chars)
        self.log: list[str] = []
        self._approvals: list[tuple[str, float]] = []  # what the user just approved, and when
        self._numbered: dict | None = None  # the last list_elements: number -> what it stands for
        self._appmap = None
        self._apps = None
        self._undo = None  # (what, how) for the last step, when it can be taken back
        self._steplog = None
        self._depth = threading.local()
        self._background_now = False

    @property
    def rt(self) -> Runtime:
        if self._rt is None:
            self._rt = self._factory(self.cfg)
            self._rt.overlay.set_mode(self.cfg.live)
            self._watch_stop(self._rt)
            self._rt.overlay.set_state("working")
            self._rt.overlay.status("Claude와 연결됨")
        return self._rt

    def _watch_stop(self, rt) -> None:
        """A spoken 멈춰 (written by the voice bridge) stops actions the way Esc Esc does."""
        import threading
        import time as _time

        from .runtime import stop_requested_after

        if self._mode_file is None:
            return
        since = _time.time()

        def loop():
            nonlocal since
            while self._rt is rt:
                if stop_requested_after(since, self._mode_file):
                    since = _time.time()
                    rt.guard.request_stop()
                _time.sleep(0.1)

        threading.Thread(target=loop, name="triple-stop-file", daemon=True).start()

    def close(self) -> None:
        if self._rt is not None:
            self._rt.overlay.close()
            self._rt.guard.close()
            self._rt = None

    # observation ---------------------------------------------------------------
    # accessibility -------------------------------------------------------------------
    @property
    def uia(self):
        if self._uia == "auto":
            from .uia import make_uia

            self._uia = make_uia()
        return self._uia

    def _private(self, img, geo, region=None):
        """Mask what Claude must not see (see triple.uia.privacy_mask)."""
        from .uia import privacy_mask

        return privacy_mask(img, geo, self.cfg, self.uia)

    def settle(self) -> None:
        """After an action: watch until the screen stops changing (at most action_settle_max_ms)."""
        from .screen import settle

        cfg = self.cfg
        if cfg.action_settle_max_ms <= 0:
            time.sleep(cfg.action_settle_ms / 1000)
            return
        try:
            settle(self.rt.screen.signature, min_ms=min(60, cfg.action_settle_ms), max_ms=cfg.action_settle_max_ms)
        except Exception:  # noqa: BLE001 - no way to watch the screen: the fixed pause, as before
            time.sleep(cfg.action_settle_ms / 1000)

    _STEP_WAIT_S = 4.0  # a step waits this long for the button it names to appear
    _STEP_SETTLES = {"click", "press_key", "press_element", "press_number", "drag", "scroll"}  # the screen answers these
    _STOP_ANSWERS = ("Blocked", "Error", "The user declined", "No ", "More than one", "Guide mode")

    @property
    def steplog(self):
        if self._steplog is None:
            from .steps import StepLog

            self._steplog = StepLog()
        return self._steplog

    def undo_last(self) -> str:
        """Take the last step back when that is possible: typed text, a filled field, moved files."""
        if self._stopped():
            return STOPPED
        if self._undo is None:
            last = self.steplog.all()[-1:]
            return "The last step cannot be taken back" + (f" ({last[0]['action']} {last[0]['what']})" if last else "") + "."
        if not self.is_live():
            return "Dry run: nothing was taken back."
        what, how = self._undo
        self._undo = None
        return f"{what}: {how()}"

    # another window, another monitor, behind the user's own ------------------------------------------
    def use_window(self, title: str = "") -> str:
        """Work in the window whose title has `title`, on whichever monitor it is. In background mode it stays
        where it is, behind the user's own; otherwise it comes to the front."""
        from . import apps
        from .screen import list_monitors

        windows = {h: t for h, t in apps.visible_windows().items() if t != "Program Manager"}
        if self.cfg.private_app:
            return "Private mode: only the chosen app is shown."
        monitors = list_monitors()
        if not title.strip():
            if self.uia is not None:
                self.uia.target = 0
            return "Windows:\n" + "\n".join(f"{t} (monitor {self._monitor_of(h, monitors)})" for h, t in windows.items())
        want = title.strip().casefold()
        hits = [h for h, t in windows.items() if t.casefold() == want] or \
            [h for h, t in windows.items() if want in t.casefold()]
        if len(hits) != 1:
            return (f"No window titled like {title!r}." if not hits else "More than one matches; use the exact title: "
                    + "; ".join(windows[h] for h in hits[:8]))
        if self._stopped():
            return STOPPED
        hwnd, mode = hits[0], self.mode()
        number = self._monitor_of(hwnd, monitors)
        if mode == "background":
            if self.uia is None:
                return "Error: accessibility is needed for working in the background"
            self.uia.target = hwnd
            return (f"working in {windows[hwnd]!r} behind the user's own window: use list_elements, press_element, "
                    "press_number and type_into; pictures show the user's window, not this one")
        if mode != "drive":
            return f"Dry run: would switch to {windows[hwnd]!r} on monitor {number}."
        if self.uia is not None:
            self.uia.target = 0
        if self._wait_then_stopped(self.rt, self.rt.guard.stop_count):
            return STOPPED
        front = apps.bring_forward(hwnd)
        number = self._monitor_of(hwnd, monitors)  # again: a minimised window is on none until it is back
        if number != self.cfg.monitor:
            self._use_monitor(number)
        return (f"{windows[hwnd]!r} is in front" if front else f"Error: {windows[hwnd]!r} did not come to the front") + (
            f" (monitor {number}; coordinates are of this monitor now, take a screenshot)" if len(monitors) > 1 else "")

    @staticmethod
    def _monitor_of(hwnd: int, monitors: list[dict]) -> int:
        from .apps import window_center

        x, y = window_center(hwnd)
        for i, m in enumerate(monitors, 1):
            if m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]:
                return i
        return 1

    def _use_monitor(self, number: int) -> None:
        """Pictures, coordinates and the overlay follow to another monitor."""
        from dataclasses import replace

        from .actions import MOUSE_SPEEDS
        from .overlay import make_overlay
        from .screen import Screen

        rt = self.rt
        self.cfg = replace(self.cfg, monitor=number)
        rt.screen = Screen(long_edge=self.cfg.screenshot_long_edge, monitor_index=number)
        g = rt.executor.geo = rt.screen.geometry
        watcher, self._watcher = self._watcher, None
        if watcher is not None:
            watcher.stop()
        old, rt.overlay = rt.overlay, make_overlay(self.cfg.overlay, g.left, g.top, g.width, g.height, interactive=False,
                                                   flight_seconds=MOUSE_SPEEDS[self.cfg.mouse_speed])
        old.close()
        rt.overlay.set_mode(True)
        rt.overlay.set_state("working")
        self._numbered = None

    def _expected(self, text: str, seconds: float = 6.0) -> bool:
        """Did what the step was for come up?"""
        deadline = time.monotonic() + seconds
        while self.uia is not None and not self.rt.guard.stopped:
            try:
                if self._matches(text, deep=False):
                    return True
            except Exception:  # noqa: BLE001 - the window is changing
                pass
            if time.monotonic() > deadline:
                break
            time.sleep(0.1)
        return bool(self._read(text))

    def do_steps(self, steps: list) -> str:
        """Several actions in one call ("click the box, type, press Enter"): one model turn instead of one
        per action. Each step goes through the same safety gate and Esc Esc as on its own; the first step
        that is blocked, fails or is stopped ends the run. Between steps that change the screen, Triple
        waits until it settles, as a person would."""
        if not isinstance(steps, list) or not steps:
            return "Error: steps must be a non-empty list of actions"
        if len(steps) > 20:
            return "Error: at most 20 steps in one call"
        actions = {"click": self.click, "move": self.move, "drag": self.drag, "scroll": self.scroll,
                   "type_text": self.type_text, "press_key": self.press_key, "wait": self.wait,
                   "wait_for_change": lambda timeout_seconds=10: self.wait_for_change(timeout_seconds),
                   "press_element": lambda text: self.press_element(text, wait_s=self._STEP_WAIT_S),
                   "type_into": lambda field, text: self.type_into(field, text, wait_s=self._STEP_WAIT_S),
                   "press_number": self.press_number, "open_app": self.open_app}
        lines = []
        for i, step in enumerate(steps, 1):
            step = dict(step) if isinstance(step, dict) else {}
            name = step.pop("action", None)
            expect = str(step.pop("expect", "") or "")
            fn = actions.get(name)
            if fn is None:
                lines.append(f"{i}. {name}: Error: unknown action (use one of {', '.join(actions)})")
                break
            following = steps[i] if i < len(steps) and isinstance(steps[i], dict) else {}
            target = {"press_element": following.get("text"), "type_into": following.get("field")}.get(
                following.get("action"))
            own = step.get({"press_element": "text", "type_into": "field"}.get(name, ""))
            if target and own and self.uia is not None:
                self._look_ahead(str(own), str(target))
            # A named target that is not there yet shows by appearing that this step is done: no other wait.
            appears = bool(target and name in self._STEP_SETTLES and self.uia is not None
                           and not self._there(str(target)))
            try:
                result = fn(**step)
            except TypeError as exc:
                result = f"Error: {exc}"
            finally:
                self._ahead = {}  # the window may be another one after it
            lines.append(f"{i}. {name}: {result}")
            if expect and self.is_live() and not str(result).startswith(self._STOP_ANSWERS) and result != STOPPED \
                    and not self._expected(expect):
                result = f"Error: {expect!r} did not come up after it: look before going on"
                lines.append(f"   {result}")
            if result == STOPPED or str(result).startswith(self._STOP_ANSWERS):
                if i < len(steps):
                    lines.append(f"steps {i + 1}-{len(steps)} were not done")
                break
            if i < len(steps) and name in self._STEP_SETTLES and not appears and self.is_live():
                self.settle()
        return "\n".join(lines)

    def wait_for_change(self, timeout: float) -> str:
        """Wait until the screen changes, then settles: for a download, a reply, a page that loads."""
        from .screen import wait_for_change

        if self._stopped():
            return STOPPED
        timeout = max(0.5, min(float(timeout), 120.0))
        rt = self.rt
        started = rt.guard.stop_count
        changed, seconds = wait_for_change(rt.screen.signature, timeout,
                                           should_stop=lambda: rt.guard.stopped or rt.guard.stop_count != started)
        if rt.guard.stopped or rt.guard.stop_count != started:
            return STOPPED
        return (f"the screen changed and settled after {seconds:.1f}s" if changed
                else f"nothing changed in {timeout:.0f}s")

    # learning by being shown -------------------------------------------------------------------
    def screen_to_shot(self, x: float, y: float):
        return self.rt.screen.geometry.to_shot(x, y)

    def start_learning(self, name: str) -> str:
        """Watch the user do a task (clicks, drags, scrolling, typing, keys) until stop_learning or Ctrl+Alt+S."""
        from .learn import LiveRecorder, hook

        if self.uia is None:
            return "Learning needs Windows UI Automation (the windows extra); not available here."
        if getattr(self, "_learning", None):
            return f"Already learning '{self._learning['name']}': stop_learning first."
        name = " ".join(name.split())[:80]
        if not name:
            return "Give the task a name, e.g. 주간 보고."
        self._learning = {"name": name, "done": threading.Event()}
        recorder = LiveRecorder(self.uia, on_stop=lambda: self._learning and self._learning["done"].set(),
                                pause=0.06)
        self._learning["recorder"] = recorder
        self._learning["unhook"] = hook(recorder)
        self.rt.overlay.status(f"배우는 중: {name} · 끝내려면 Ctrl+Alt+S")
        return (f"Learning '{name}': the user does the task now; Ctrl+Alt+S (or stop_learning) ends it. "
                "Nothing typed into a password field is kept.")

    def stop_learning(self) -> str:
        from .learn import Skills, describe_steps

        learning = getattr(self, "_learning", None)
        if not learning:
            return "Not learning anything now."
        self._learning = None
        try:
            learning["unhook"]()
        except Exception:  # noqa: BLE001
            pass
        steps = learning["recorder"].finish()
        if not steps:
            self.rt.overlay.status("배운 것이 없어요")
            return "Nothing was done while learning; nothing saved."
        Skills().save(learning["name"], steps)
        self.rt.overlay.status(f"배웠어요: {learning['name']} ({len(steps)}단계)")
        return f"Saved '{learning['name']}' ({len(steps)} steps):\n{describe_steps(steps)}"

    def wait_learning(self, timeout: float | None = None) -> bool:
        learning = getattr(self, "_learning", None)
        return bool(learning and learning["done"].wait(timeout))

    # where a learned step's target is now (triple/learn.py asks) --------------------------------
    def what_is_at(self, x: int, y: int):
        try:
            return self.uia.describe_at(x, y) if self.uia is not None else None
        except Exception:  # noqa: BLE001 - nothing known there
            return None

    def window_in_front(self) -> str:
        try:
            return self.uia.foreground_title() if self.uia is not None else ""
        except Exception:  # noqa: BLE001
            return ""

    def place_of(self, name: str, kind: str = ""):
        """The centre (screen pixels) of the one element of the window in front with that name, else None."""
        if self.uia is None:
            return None
        hits = [e for e in self._matches(name) if e.name.strip() == name.strip()]
        hits = [e for e in hits if e.kind == kind] or hits
        return hits[0].center if len(hits) == 1 else None

    def run_skill(self, name: str, start: int = 1, values: dict | None = None) -> str:
        from .learn import Skills, fill, replay

        skill = Skills().get(name)
        if skill is None:
            return f"No learned task named {name!r}; list_skills shows them."
        if self._stopped():
            return STOPPED
        if not 1 <= int(start) <= len(skill["steps"]):
            return f"Error: start must be between 1 and {len(skill['steps'])}"
        missing = [b for b in skill.get("blanks", {}) if not str((values or {}).get(b, "")).strip()]
        if missing:
            return "Error: this task has blanks; ask the user, then call again with values: " + ", ".join(
                f"{b} (when shown: {skill['blanks'][b]!r})" for b in missing)
        return replay(fill(skill, values or {}), self, start=int(start))

    # watching the screen, like video ------------------------------------------------------------
    def watcher(self):
        """The screen watcher, started the first time it is wanted while Triple really acts."""
        if self._watcher is None and self.cfg.screen_watch_fps > 0 and self.is_live():
            from PIL import Image

            from .screen import Screen
            from .watch import ScreenWatcher

            cfg, holder = self.cfg, {}

            def screen():  # its own capture, made in its own thread (capture handles belong to one thread)
                if "s" not in holder:
                    holder["s"] = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=cfg.monitor)
                return holder["s"]

            def small():
                s = screen()
                w, h = s.geometry.shot_size
                return s._grab(s.monitor).convert("L").resize((max(1, w // 4), max(1, h // 4)), Image.BOX)

            self._watcher = ScreenWatcher(small, lambda: screen().screenshot(), scale=4,
                                          fps=cfg.screen_watch_fps).start()
        return self._watcher

    def take_note(self) -> str:
        """What changed on screen since Claude last looked (a popup, a page that finished loading)."""
        w = self.watcher()
        if w is None:
            return ""
        return w.note(w.events_since(self._last_look), time.monotonic())

    def looked(self) -> None:
        self._last_look = time.monotonic()

    def recent_changes(self, seconds: float = 30.0):
        """The changes of the last `seconds`, as text, and their key frames side by side (masked as every
        picture Claude gets)."""
        from .watch import filmstrip

        w = self.watcher()
        if w is None:
            return "Watching the screen is off (dry run, or screen_watch_fps = 0); use screenshot.", None
        now = time.monotonic()
        events = w.events_since(now - max(1.0, min(float(seconds), 300.0)))
        if not events:
            return f"Nothing changed on screen in the last {seconds:.0f}s.", None
        lines = []
        for i, e in enumerate(events[-6:], 1):
            x0, y0, x1, y1 = e.box
            done = f"settled after {e.settled_at - e.started_at:.1f}s" if e.settled_at else "still changing"
            lines.append(f"{i}. {now - e.started_at:.1f}s ago at ({x0}, {y0})-({x1}, {y1}), {done}")
        geo = self.rt.screen.geometry
        shown = events[-3:]
        for e in shown:
            e.frames = [self._private(f, geo) if f is not None else None for f in e.frames]
        strip = filmstrip(shown)
        self.looked()
        text = "Changes on screen (oldest first):\n" + "\n".join(lines)
        if strip is not None:
            text += (f"\nThe picture shows the last {len(shown)}, one row each: the screen when the change "
                     "started, and when it settled. Small pictures: call screenshot to act on coordinates.")
        return text, strip

    def wait_until(self, text: str, timeout: float = 15.0) -> str:
        """Wait until something named `text` appears in the window in front (a button, a message, a
        "download complete"), then say where; Esc Esc stops the wait."""
        if self.uia is None:
            return "Accessibility is not available here; use wait_for_change and screenshot."
        if self._stopped():
            return STOPPED
        rt = self.rt
        started, deadline = rt.guard.stop_count, time.monotonic() + max(0.5, min(float(timeout), 120.0))
        g = rt.screen.geometry
        while True:
            if rt.guard.stopped or rt.guard.stop_count != started:
                return STOPPED
            try:
                hits = self._matches(text)
            except Exception:  # noqa: BLE001 - the window is changing: look again
                hits = []
            if hits:
                e = hits[0]
                return f"{e.name} ({e.kind}) appeared at {g.to_shot(*e.center)}"
            if time.monotonic() > deadline:
                return f"Nothing named like {text!r} appeared in {timeout:.0f}s."
            time.sleep(0.3)

    def raw_screenshot(self):
        """The screen as it is, for comparing before and after an action only: never sent to Claude."""
        return self.rt.screen.screenshot()

    def screenshot(self):
        rt = self.rt
        return self._private(rt.screen.screenshot(), rt.screen.geometry)

    def zoom(self, x0: float, y0: float, x1: float, y1: float):
        rt = self.rt
        img = rt.screen.zoom([x0, y0, x1, y1])
        if not (self.cfg.private_app or (self.cfg.mask_passwords and self.uia is not None)):
            return img
        # Map the zoomed picture as its own little screen, so the same masks land in the right places.
        from .screen import Geometry

        g = rt.screen.geometry
        sx0, sy0 = g.to_screen(min(x0, x1), min(y0, y1))
        sx1, sy1 = g.to_screen(max(x0, x1), max(y0, y1))
        width = max(1, sx1 - sx0)
        return self._private(img, Geometry(sx0, sy0, width, max(1, sy1 - sy0), img.width / width))

    def _may_see(self) -> bool:
        """Private mode: only the chosen app, not even the names in another one."""
        from .uia import same_app

        return not self.cfg.private_app or same_app(self._front_app(), self.cfg.private_app)

    def _sync_target(self) -> None:
        """The window worked in behind the user's counts only in background mode."""
        uia = None if getattr(self, "_uia", "auto") == "auto" else self.uia
        if getattr(uia, "target", 0):
            from .runtime import read_mode

            if (read_mode(self._mode_file) if self._mode_file is not None else "") != "background":
                uia.target = 0

    def _stay_behind(self, act):
        """Do it in the window behind; if that window then comes to the front, the user's goes back there."""
        target = getattr(self.uia, "target", 0)
        if not target:
            return act()
        from . import apps

        front = apps.front_window()
        result = act()
        for _ in range(6):
            if front and front != target and apps.front_window() == target:
                apps.bring_forward(front)
                break
            time.sleep(0.03)
        return result

    # Two names looked up in one go ("press A, then B"): good for the press that follows at once, and only once.
    _AHEAD_S = 0.25
    _ahead: dict = {}
    _ahead_at = 0.0

    def _look_ahead(self, now: str, following: str) -> None:
        """A big window takes a while to search: look for this step's element and the next one's together."""
        self._ahead = {}
        a, b = now.strip(), following.strip()
        if not a or not b or not hasattr(self.uia, "elements_named"):
            return
        self._sync_target()
        try:
            found = self.uia.elements_named(a, b)
        except Exception:  # noqa: BLE001 - the window is changing: each is looked for on its own
            return
        if found is not None:
            self._ahead, self._ahead_at = {a.casefold(): found, b.casefold(): found}, time.monotonic()

    def _there(self, text: str) -> bool:
        """Is something of that name in the window in front right now? (No search down long lists.)"""
        try:
            return bool(self._matches(text, deep=False))
        except Exception:  # noqa: BLE001 - the window is changing
            return True  # not known: wait for the screen to settle as usual

    def _matches(self, text: str, deep: bool = True):
        from .uia import inside

        want = text.strip().casefold()
        self._sync_target()
        everything = self._ahead.pop(want, None) if self._ahead else None
        if everything is not None and time.monotonic() - self._ahead_at > self._AHEAD_S:
            everything = None
        if everything is None and want and hasattr(self.uia, "elements_named"):
            everything = self.uia.elements_named(text.strip())
        if everything is None:
            try:
                everything = self.uia.elements_in_foreground(max_elements=4000, budget_s=3.0)
            except TypeError:  # a backend without the wider search
                everything = self.uia.elements_in_foreground()
        found = [e for e in everything if want and want in e.name.casefold()]
        if deep and not found and want and hasattr(self.uia, "find_in_lists"):
            try:  # further down a long list (only the items on screen are exposed): look inside the lists
                found = self.uia.find_in_lists(text.strip())
            except Exception:  # noqa: BLE001 - nothing more to find
                found = []
        if self.cfg.private_app:  # private mode: nothing about other apps, not even names
            front = self.uia.foreground_app()
            found = [e for e in found if front and self._may_see() and inside(e.center, front[1])]
        return found

    _PRESSABLE = {"Button", "MenuItem", "Hyperlink", "CheckBox", "RadioButton", "TabItem", "ListItem",
                  "TreeItem", "SplitButton", "ComboBox", "MenuBar"}
    _TYPABLE = {"Edit", "Document", "ComboBox"}

    def _pick(self, text: str, kinds: set[str], wait_s: float = 0.0):
        """_pick_now, again and again for `wait_s` while nothing of that name is there yet."""
        if wait_s <= 0:
            return self._pick_now(text, kinds)
        deadline = time.monotonic() + wait_s
        started = self.rt.guard.stop_count
        while True:
            try:
                el, others = self._pick_now(text, kinds, deep=time.monotonic() >= deadline)
            except Exception:  # noqa: BLE001 - the window is changing: look again
                if time.monotonic() >= deadline:
                    raise
                el, others = None, []
            if el is not None or others or time.monotonic() >= deadline or self.rt.guard.stop_count != started:
                return el, others
            time.sleep(0.05)

    def _pick_now(self, text: str, kinds: set[str], deep: bool = True):
        """One clear target: an exact name among the right kinds, else a single partial match.
        Several candidates: (None, their names), so Claude asks or narrows instead of guessing."""
        hits = self._matches(text, deep=deep)
        fitting = [e for e in hits if e.kind in kinds] or hits
        exact = [e for e in fitting if e.name.strip().casefold() == text.strip().casefold()]
        pool = exact or fitting
        if len(pool) > 1 and len({e.name for e in pool}) == 1:
            # One field seen twice: "File name:" is a combo box with an edit of the same name inside it.
            inner = [e for e in pool if e.kind == "Edit"]
            if len(inner) == 1 and all(_within(inner[0].rect, e.rect) for e in pool):
                pool = inner
        if len(pool) == 1:
            return pool[0], []
        return None, [f"{e.name} ({e.kind})" for e in pool[:8]]

    def find_element(self, text: str) -> str:
        """Elements of the app in front whose name contains `text`, with their centre in screenshot pixels."""
        if self.uia is None:
            return "Accessibility is not available here (Windows with the windows extra only); use screenshot."
        g = self.rt.screen.geometry
        hits = self._matches(text)[:10]
        if not hits:
            read = self._read(text)
            if read:  # no names here (a game, a picture, a remote desktop): the words as they are drawn
                return "\n".join(f"{ln.text} (read from the picture) at {xy}" for ln, xy in read[:10])
            return f"No element named like {text!r} in the window in front."
        return "\n".join(f"{e.name} ({e.kind}) at {g.to_shot(*e.center)}" for e in hits)

    # the last look before a press that cannot be taken back ------------------------------------------
    APPROVED_FOR = 120.0

    def _front_app(self) -> str:
        try:
            front = self.uia.foreground_app() if self.uia is not None else None
            return front[0] if front else ""
        except Exception:  # noqa: BLE001
            return ""

    def _approve_final(self, name: str, kind: str) -> str | None:
        """Paying, deleting, sending, publishing: asked on screen unless the user just approved exactly that.
        None when it may go ahead, else the answer for Claude. Claude forgetting `confirm` changes nothing."""
        if not self.cfg.confirm_final_presses:
            return None
        what = final_press(name, kind)
        if what is None:
            return None
        now = time.monotonic()
        self._approvals = [(said, at) for said, at in self._approvals if now - at < self.APPROVED_FOR]
        for i, (said, _) in enumerate(self._approvals):
            if approved_by(what, said):
                del self._approvals[i]  # one approval, one press
                return None
        app = self._front_app().replace("\\", "/").rsplit("/", 1)[-1]
        card = f"“{name[:40]}” 버튼을 누를까요?\n{what}: 되돌릴 수 없어요" + (f" ({app})" if app else "")
        if self.rt.overlay.confirm(card, max(self.cfg.confirm_seconds, self.cfg.confirm_final_seconds), False):
            return None
        return f"The user declined: press {name} ({what}). Do not do this; ask the user instead."

    def _final_at(self, name: str, params: dict) -> str | None:
        """_approve_final for what a click lands on, or for the focused button when Enter or Space presses it."""
        if self.uia is None or not self.cfg.confirm_final_presses:
            return None
        try:
            if name in ("left_click", "double_click", "triple_click", "left_mouse_down"):
                spot = (self.rt.screen.geometry.to_screen(*params["coordinate"]) if params.get("coordinate")
                        else self.rt.executor.mouse.position)  # no place given: where the pointer is
                el = self.uia.describe_at(*spot)
            elif name in ("key", "hold_key") and str(params.get("text", "")).strip().lower() in ("return", "enter", "kp_enter", "space"):
                el = self.uia.describe_focused()
                if el is not None and el.kind not in ("Button", "SplitButton", "MenuItem", "Hyperlink"):
                    return None
            else:
                return None
        except Exception:  # noqa: BLE001 - nothing known there
            return None
        return self._approve_final(el.name, el.kind) if el is not None else None

    # the words on the picture ------------------------------------------------------------------------
    def _read(self, want: str | None = None) -> list:
        """[(line, its centre in screenshot pixels)] read from the masked picture of the screen."""
        from . import ocr

        try:
            w, h = self.rt.screen.geometry.shot_size
            img = self.zoom(0, 0, w, h)
            lines = ocr.read(img)
        except Exception:  # noqa: BLE001 - no picture, nothing read
            return []
        if want is not None:
            lines = ocr.matching(lines, want)
        return [(ln, (round(ln.center[0] * w / img.width), round(ln.center[1] * h / img.height))) for ln in lines]

    MAX_NUMBERED = 120

    def _window_id(self):
        """The window itself, whatever its title says by now."""
        try:
            return self.uia.foreground_handle()
        except Exception:  # noqa: BLE001 - its title then
            return self.window_in_front()

    def list_elements(self, read_text: bool = False) -> str:
        """Everything that can be pressed or filled in the window in front, numbered."""
        from .uia import inside, looks_like_password

        g = self.rt.screen.geometry
        rows, items = [], {}
        self._sync_target()
        if not self._may_see():
            return "Private mode: only the chosen app is shown, and it is not in front."
        app = self._front_app()
        if self.uia is not None:
            try:
                found = self.uia.elements_in_foreground()
            except Exception as exc:  # noqa: BLE001
                if getattr(self.uia, "target", 0):
                    return f"Error: {exc}; use_window chooses another"
                found = []
            if self.cfg.private_app:
                front = self.uia.foreground_app()
                found = [e for e in found if front and inside(e.center, front[1])]
            w, h = g.shot_size
            for e in found:
                if e.kind not in self._PRESSABLE | self._TYPABLE or getattr(e, "hidden", False):
                    continue
                x, y = g.to_shot(*e.center)
                if not (0 <= x < w and 0 <= y < h) or not (e.name.strip() or e.kind in self._TYPABLE):
                    continue
                if len(items) >= self.MAX_NUMBERED:
                    rows.append("... and more: use find_element with a name")
                    break
                n = len(items) + 1
                items[n] = e
                name = " ".join(e.name.split())[:60]
                rows.append(f"{n} {name or '(no name)'} ({'password field' if looks_like_password(e) else e.kind}) "
                            f"at ({x}, {y})")
        if read_text or len(items) < 4:
            for ln, xy in self._read():
                if len(items) >= self.MAX_NUMBERED:
                    break
                n = len(items) + 1
                items[n] = (ln.text, xy)
                rows.append(f"{n} {ln.text[:60]} (read from the picture) at {xy}")
        self._numbered = {"items": items, "window": self.window_in_front(), "app": app, "id": self._window_id()}
        if not items:
            return "Nothing with a name here; use screenshot."
        known = self.known_ways(app)
        return f"{self._numbered['window'] or 'window'}\n" + "\n".join(rows) + (f"\n{known}" if known else "")

    @_recorded
    def press_number(self, number: int) -> str:
        """Press number `number` of the last list_elements, if it is still what it was."""
        listed = self._numbered
        if not listed or int(number) not in listed["items"]:
            return "No such number: call list_elements first."
        self._sync_target()
        # The same window with another tab or document in it is not the same either ("*" only says: edited).
        if self._window_id() != listed["id"] or \
                self.window_in_front().lstrip("*●• ") != listed["window"].lstrip("*●• "):
            return "Error: another window is in front since list_elements; call it again."
        item = listed["items"][int(number)]
        if isinstance(item, tuple):  # words read from the picture: still there?
            text, (x, y) = item
            if not any(ln.text == text and abs(at[0] - x) < 12 and abs(at[1] - y) < 12 for ln, at in self._read(text)):
                return "Error: the screen changed since list_elements; call it again."
            refused = self._approve_final(text, "Text") if self.is_live() else None
            return refused or self.click(x, y)
        here = [e for e in self._matches(item.name, deep=False) if e.name == item.name and e.kind == item.kind] \
            if item.name else []
        near = [e for e in here if e.rect == item.rect] or (here if len(here) == 1 else [])
        if not near and item.name:
            return "Error: it is not there any more; call list_elements again."
        el = near[0] if near else item
        if el.kind == "ComboBox" and self.is_live() and self._approved_mode() == "background":
            return self._press(el)
        if el.kind in self._TYPABLE and self.is_live() and self._approved_mode() == "background":
            return "Error: in background mode fill it with type_into, by its name"
        if el.kind in self._TYPABLE:
            return self.click(*self.rt.screen.geometry.to_shot(*el.center))
        return self._press(el)

    # what was learned about each program -----------------------------------------------------------
    @property
    def appmap(self):
        if self._appmap is None:
            from .appmap import AppMap

            self._appmap = AppMap()
        return self._appmap

    def known_ways(self, app: str = "") -> str:
        """The ways through the program in front that worked before, for one do_steps."""
        ways = self.appmap.ways(app or self._front_app())
        return ("Ways that worked here before (send them in one do_steps): " + "; ".join(ways)) if ways else ""

    # programs ------------------------------------------------------------------------------------------
    @property
    def apps(self):
        if self._apps is None:
            from .apps import Apps

            self._apps = Apps()
        return self._apps

    @_recorded
    def open_app(self, name: str) -> str:
        """Start a program by its name and return once its window is in front."""
        from .apps import open_and_wait

        found = self.apps.find(name)
        if found is None:
            return f"No program called {name!r} in the Start menu, or more than one."
        shown, target = found
        rt = self.rt
        if self._stopped():
            return STOPPED
        mode = self.mode()
        if mode == "guide":
            return "Guide mode: show the user where to open it instead."
        rt.overlay.status(f"열기: {shown}")
        self.log.append("open_app")
        if mode == "dry":
            return f"Dry run: would open {shown}; nothing was opened."
        started = rt.guard.stop_count
        if self._wait_then_stopped(rt, started):
            return STOPPED
        try:
            title = open_and_wait(target, should_stop=lambda: rt.guard.stopped or rt.guard.stop_count != started)
        except OSError as exc:
            return f"Error: {shown} did not open: {exc}"
        if rt.guard.stopped or rt.guard.stop_count != started:
            return STOPPED
        if not title:
            return f"started {shown}; its window has not come yet (wait_until or screenshot)"
        known = self.known_ways()
        return f"opened {shown}: {title!r} is in front" + (f"\n{known}" if known else "")

    # files, without clicking ------------------------------------------------------------------------
    def list_files(self, folder: str, pattern: str = "*") -> str:
        from . import files

        try:
            return files.listing(folder, pattern)
        except (ValueError, OSError) as exc:
            return f"Error: {exc}"

    def _ask_for_batch(self, card: str, dry: str) -> str | None:
        """The common road of a job done without clicking: stop, mode, one card, the user's own input."""
        if self._stopped():
            return STOPPED
        mode = self.mode()
        if mode == "guide":
            return "Guide mode: tell the user how instead."
        if mode == "dry":
            return dry
        rt = self.rt
        started = rt.guard.stop_count
        if not rt.overlay.confirm(card, max(self.cfg.confirm_seconds, self.cfg.confirm_final_seconds), False):
            return "The user declined. Do not do this; ask the user instead."
        return STOPPED if rt.guard.stopped or rt.guard.stop_count != started else None

    @_recorded
    def move_files(self, moves: list) -> str:
        """Move or rename many files at once: checked as a whole, one card, never over a file, undoable."""
        from . import files

        try:
            todo = files.plan(moves)
        except (ValueError, OSError) as exc:
            return f"Error: {exc}"
        if not todo:
            return "Nothing to move: every file is already there."
        shown = "\n".join(f"{a.name} → {b.parent.name}/{b.name}" for a, b in todo[:3])
        more = f"\n외 {len(todo) - 3}개" if len(todo) > 3 else ""
        refused = self._ask_for_batch(f"파일 {len(todo)}개를 옮길까요?\n{shown}{more}",
                                      f"Dry run: would move {len(todo)} file(s); nothing was moved.\n{shown}{more}")
        if refused:
            return refused
        guard = self.rt.guard
        started = guard.stop_count
        self.log.append("move_files")
        before = files.last_batch()
        said = files.carry_out(todo, should_stop=lambda: guard.stopped or guard.stop_count != started)
        batch = files.last_batch()
        if batch and batch != before:
            self._undo_next = ("the moved files", lambda: files.undo(batch))
        return said

    def undo_files(self) -> str:
        from . import files

        if self._stopped():
            return STOPPED
        return files.undo() if self.is_live() else "Dry run: nothing was put back."

    # spreadsheets, without clicking ------------------------------------------------------------------
    def read_sheet(self, file: str, cells: str = "", sheet: str = "") -> str:
        from . import sheets

        try:
            return sheets.read(file, cells, sheet)
        except (ValueError, OSError, KeyError) as exc:
            return f"Error: {exc}"

    @_recorded
    def write_sheet(self, file: str, start: str, rows: list, sheet: str = "") -> str:
        from . import sheets

        try:
            job = sheets.plan(file, start, rows, sheet)
        except (ValueError, OSError, KeyError) as exc:
            return f"Error: {exc}"
        refused = self._ask_for_batch(job.card, f"Dry run: would write {job.cells} cell(s); nothing was written.")
        if refused:
            return refused
        self.log.append("write_sheet")
        try:
            return sheets.write(job)
        except (ValueError, OSError, KeyError) as exc:
            return f"Error: {exc}"

    @_recorded
    def press_element(self, text: str, wait_s: float = 0.0) -> str:
        """Press a named element through UI Automation: the pointer does not move."""
        if self.uia is None:
            return "Accessibility is not available here; click it instead."
        if self._stopped():
            return STOPPED
        mode = self.mode()
        if mode == "guide":
            return "Guide mode: point at it with highlight or arrow instead of pressing it."
        el, others = self._pick(text, self._PRESSABLE, wait_s)
        if el is None:
            if others:
                return "More than one matches; use the exact name: " + "; ".join(others)
            read = self._read(text) if mode == "drive" else []
            if len(read) == 1:  # a drawn button: press it with the pointer, by the words on it
                (line, xy), = read
                refused = self._approve_final(line.text, "Text")
                return refused or self.click(*xy)
            return f"No element named like {text!r} in the window in front."
        return self._press(el)

    def _press(self, el) -> str:
        if self._stopped():
            return STOPPED
        mode = self.mode()
        if mode == "guide":
            return "Guide mode: point at it with highlight or arrow instead of pressing it."
        rt = self.rt
        rt.overlay.mark(*el.center, label="left_click" if mode != "dry" else "dry run: left_click")
        if mode == "dry":
            return f"Dry run: would press {el.name} ({el.kind}); nothing was pressed."
        if self._wait_then_stopped(rt, rt.guard.stop_count):
            return STOPPED
        started = rt.guard.stop_count
        refused = self._approve_final(el.name, el.kind)
        if refused:
            return refused
        if self._wait_then_stopped(rt, started):
            return STOPPED
        app = "" if self.cfg.private_app else self._front_app()
        if not self._stay_behind(lambda: self.uia.invoke(el)):
            return f"Error: {el.name} cannot be pressed"
        self.appmap.pressed(app, el.name)
        return f"pressed {el.name} ({el.kind})"

    @_recorded
    def type_into(self, field: str, text: str, wait_s: float = 0.0) -> str:
        """Fill a named text field through UI Automation: the user's keyboard focus is not touched."""
        if self.uia is None:
            return "Accessibility is not available here; click the field and use type_text."
        if self._stopped():
            return STOPPED
        decision = self.gate.check("type", {"text": text})
        if decision.verdict is Verdict.BLOCK:
            return f"Blocked by Triple's safety gate: {decision.reason}. Do not try to work around it."
        mode = self.mode()
        if mode == "guide":
            return "Guide mode: point at the field instead of filling it."
        el, others = self._pick(field, self._TYPABLE, wait_s)
        if el is None:
            return ("More than one matches; use the exact name: " + "; ".join(others)) if others else \
                f"No field named like {field!r} in the window in front."
        from .uia import looks_like_password

        if looks_like_password(el):
            return "That is a password field: ask the user to type it themselves."
        rt = self.rt
        if decision.verdict is Verdict.CONFIRM:
            if not rt.overlay.confirm(decision.reason, self.cfg.confirm_seconds,
                                      self.cfg.confirm_timeout_action == "proceed" and not decision.grave
                                      and not says_final(decision.reason)):
                return f"The user declined: {decision.reason}. Do not do this; ask the user instead."
        rt.overlay.mark(*el.center, label="type" if mode != "dry" else "dry run: type")
        if mode == "dry":
            return f"Dry run: would type into {el.name}; nothing was typed."
        if self._wait_then_stopped(rt, rt.guard.stop_count):
            return STOPPED
        before = self.uia.value_of(el) if hasattr(self.uia, "value_of") else None
        if before is not None:
            self._undo_next = (f"{el.name} as it was", lambda: "OK" if self.uia.set_value(el, before) else
                               "Error: it could not be put back")
        return f"typed into {el.name}" if self._stay_behind(lambda: self.uia.set_value(el, text)) else f"Error: {el.name} takes no text"

    def mode(self) -> str:
        """dry, drive, guide or background: the Triple pane's choice, else the server's --live flag.

        Raising it to drive or background (from a file anything could write) is confirmed on screen once."""
        from .runtime import read_mode, write_mode

        base = "drive" if self.cfg.live else "dry"
        # Only a server that owns the shared mode file reads it (triple mcp, triple voice); else the flag decides.
        mode = (read_mode(self._mode_file) if self._mode_file is not None else None) or base
        if mode in ("drive", "background") and mode != getattr(self, "_approved", base):
            label = "실행" if mode == "drive" else "백그라운드"
            ok = self.rt.overlay.confirm(f"{label} 모드로 바꿀까요? 실제로 클릭하고 입력해요", self.cfg.confirm_seconds,
                                         False)
            if not ok:
                fallback = base if base != mode else "dry"
                write_mode(fallback, self._mode_file)
                self._approved = fallback
                return fallback
        self._approved = mode
        return mode

    def _apply_speed(self, rt) -> None:
        """The Triple pane's ⚡ switch: the fastest preset's mouse and typing, read before each action."""
        if self._mode_file is None:
            return
        from .actions import MOUSE_SPEEDS
        from .config import fastest
        from .runtime import read_fast

        cfg = fastest(self.cfg) if read_fast(self._mode_file) else self.cfg
        move = MOUSE_SPEEDS[cfg.mouse_speed]
        if hasattr(rt.executor, "move_seconds"):
            rt.executor.move_seconds = move
        if hasattr(rt.executor, "type_delay"):
            rt.executor.type_delay = cfg.type_delay_ms / 1000
        if hasattr(rt.overlay, "flight_seconds"):
            rt.overlay.flight_seconds = move

    def is_live(self) -> bool:
        return self.mode() in ("drive", "background")

    # actions ---------------------------------------------------------------------
    def _act(self, name: str, params: dict) -> str:
        rt = self.rt
        if rt.guard.stopped:
            rt.guard.reset()
            rt.overlay.set_state("stopped")
            rt.overlay.status("사용자가 멈췄어요")
            return STOPPED
        if name == "type":  # one kind of line break: each is Enter
            params = {**params, "text": str(params.get("text", "")).replace("\r\n", "\n").replace("\r", "\n")}
        problem = _check_params(name, params)
        if problem:  # the same answer a live run would give, also in a dry run
            return f"Error: {problem}"
        mode = self.mode()
        if mode == "guide":
            return ("Guide mode: the user wants to be shown, not to have it done. Point with highlight, arrow or "
                    "annotate and explain the step; do not act.")
        live = mode in ("drive", "background")
        rt.overlay.set_mode(live)
        rt.overlay.set_state("working")
        started = rt.guard.stop_count
        decision = self.gate.check(name, params)
        if decision.verdict is Verdict.BLOCK:
            return f"Blocked by Triple's safety gate: {decision.reason}. Do not try to work around it."
        if decision.verdict is Verdict.CONFIRM:
            proceed = self.cfg.confirm_timeout_action == "proceed" and not decision.grave and not says_final(decision.reason)
            if not rt.overlay.confirm(decision.reason, self.cfg.confirm_seconds, proceed):
                return f"The user declined: {decision.reason}. Do not do this; ask the user instead."

        coord = params.get("coordinate") or params.get("start_coordinate")
        if coord:
            label = name if live else f"dry run: {name}"
            rt.overlay.mark(*rt.screen.geometry.to_screen(*coord), label=label)
        self.log.append(name)
        if not live:
            return ("Dry run: shown on the user's screen but not executed, so the screen will not change. "
                    "Continue planning the next steps.")
        if self._wait_then_stopped(rt, started):
            return STOPPED
        refused = self._final_at(name, params)
        if not refused and name == "type" and "\n" in str(params.get("text", "")):
            if "\t" in params["text"] and self.uia is not None and self.cfg.confirm_final_presses and mode == "drive":
                return self._type_with_care(rt, params["text"])
            refused = self._final_at("key", {"text": "Return"})  # a line break is Enter
        if refused:
            return refused
        if self._wait_then_stopped(rt, started):  # the user may have used the mouse for the card
            return STOPPED
        if mode == "background" and (name in _POINTER_ACTIONS or name in ("type", "key", "hold_key")):
            return self._background(name, params)
        self._apply_speed(rt)
        try:
            return rt.executor.run(name, params)
        except ActionError as exc:
            if rt.guard.stopped:
                rt.guard.reset()
                return STOPPED
            return f"Error: {exc}"

    def _focus_now(self):
        try:
            el = self.uia.describe_focused()
        except Exception:  # noqa: BLE001 - not known
            return None
        return (el.name, el.kind) if el is not None else None

    def _type_with_care(self, rt, text: str) -> str:
        """Tabs move the focus: before each line break, look at what Enter would press now."""
        self._apply_speed(rt)
        for piece in re.findall(r"\n|[^\n]+", text):
            if piece == "\n":
                time.sleep(0.05)
                started = rt.guard.stop_count
                if self._wait_then_stopped(rt, started):
                    return STOPPED
                looked_at = self._focus_now()
                refused = self._final_at("key", {"text": "Return"})
                if refused:
                    return refused
                if self._wait_then_stopped(rt, started):  # the click on the card was the user's own
                    return STOPPED
                now = self._focus_now() or self._focus_now()
                if looked_at is not None and now != looked_at:
                    return "Error: the focus moved to something else while typing; look at the screen"
            try:
                rt.executor.run("type", {"text": piece})
            except ActionError as exc:
                if rt.guard.stopped:
                    rt.guard.reset()
                    return STOPPED
                return f"Error: {exc}"
        return "OK"

    def _background(self, name: str, params: dict) -> str:
        """Background mode: a click becomes a UI Automation press; anything else that needs the pointer
        is refused, so the user's own pointer never moves."""
        if getattr(self.uia, "target", 0):  # what is at a point on the screen is the user's own window
            return "Error: the chosen window is behind the user's: use press_element, press_number or type_into"
        if name in ("left_click", "double_click") and self.uia is not None:
            el = self.uia.element_at(*self.rt.screen.geometry.to_screen(*params["coordinate"]))
            if el is not None and self.uia.invoke(el):
                return f"OK (background: pressed {el.name or el.kind})"
            return "Error: nothing there can be pressed without the pointer; try press_element or 실행 (drive) mode."
        if name in ("type", "key", "hold_key"):
            return ("Background mode leaves the user's keyboard focus alone: use type_into(field, text) for text "
                    "and press_element for buttons, or ask the user to switch to 실행 (drive).")
        return ("Background mode keeps the user's pointer where it is: use press_element or type_into, or "
                "ask the user to switch to 실행 (drive).")

    @_recorded
    def click(self, x: float, y: float, button: str = "left", clicks: int = 1, modifiers: str = "") -> str:
        name = _BUTTONS.get((button, clicks))
        if name is None:
            return f"Error: unsupported button/clicks combination: {button} x{clicks}"
        params = {"coordinate": [x, y]}
        if modifiers:
            params["text"] = modifiers
        return self._act(name, params)

    def move(self, x: float, y: float) -> str:
        return self._act("mouse_move", {"coordinate": [x, y]})

    @_recorded
    def drag(self, x0: float, y0: float, x1: float, y1: float) -> str:
        return self._act("left_click_drag", {"start_coordinate": [x0, y0], "coordinate": [x1, y1]})

    @_recorded
    def scroll(self, x: float, y: float, direction: str = "down", amount: int = 3) -> str:
        return self._act("scroll", {"coordinate": [x, y], "scroll_direction": direction, "scroll_amount": amount})

    @_recorded
    def type_text(self, text: str) -> str:
        result = self._act("type", {"text": text})
        if result == "OK" and "\n" not in text and "\t" not in text and len(text) <= 100:
            def back() -> str:
                try:
                    there = self.uia.text_before_caret(len(text))
                except Exception:  # noqa: BLE001 - this field does not tell
                    there = None
                if there != text.replace("\r\n", "\n").replace("\r", "\n"):  # never the user's own words
                    return "Error: the cursor is not right after that text any more; the user can press ctrl+z"
                return self._act("key", {"text": "BackSpace", "repeat": len(text)})
            self._undo_next = ("the typed text", back)
        return result

    @_recorded
    def press_key(self, keys: str, repeat: int = 1) -> str:
        return self._act("key", {"text": keys, "repeat": repeat})

    def wait(self, seconds: float) -> str:
        return self._act("wait", {"duration": seconds})

    # talking to the user -----------------------------------------------------------
    def annotate(self, x: float, y: float, text: str) -> str:
        rt = self.rt
        rt.overlay.annotate(*rt.screen.geometry.to_screen(x, y), text[:200])
        return "shown"

    def highlight(self, x0: float, y0: float, x1: float, y1: float, text: str = "") -> str:
        rt = self.rt
        g = rt.screen.geometry
        rt.overlay.box(*g.to_screen(min(x0, x1), min(y0, y1)), *g.to_screen(max(x0, x1), max(y0, y1)), text[:120])
        return "shown"

    def arrow(self, x0: float, y0: float, x1: float, y1: float, text: str = "") -> str:
        rt = self.rt
        g = rt.screen.geometry
        rt.overlay.arrow(*g.to_screen(x0, y0), *g.to_screen(x1, y1), text[:120])
        return "shown"

    def confirm(self, action: str) -> str:
        # Silence never pays, deletes or sends, whatever confirm_timeout_action says.
        proceed = self.cfg.confirm_timeout_action == "proceed" and not says_final(action)
        if self.rt.overlay.confirm(action, self.cfg.confirm_seconds, proceed):
            self._approvals = [*self._approvals[-4:], (action, time.monotonic())]
            return "approved"
        return "declined: do not do this; ask the user what to do instead"

    def status(self, text: str) -> str:
        self.rt.overlay.status(text[:90])
        return "shown"

    def _approved_mode(self) -> str:
        return getattr(self, "_approved", "")

    def _wait_for_user(self, rt) -> None:
        """Hold the action while the user is using the mouse or keyboard; show that on the pill."""
        def paused():
            rt.overlay.set_state("paused")
            rt.overlay.status("직접 조작 중 - 손을 떼면 2초 뒤 이어서 해요")

        if self._approved_mode() == "background":
            return  # working behind the user's own window: they go on using the PC
        rt.guard.wait_while_user_active(on_pause=paused)
        if rt.overlay.state == "paused":
            rt.overlay.set_state("working")

    def _wait_then_stopped(self, rt, started: int) -> bool:
        """Wait out the user's own input, then report whether a stop came at any point since `started`.

        The stop counter catches an Esc Esc even if another part (the voice loop) already cleared the flag.
        """
        self._wait_for_user(rt)
        if rt.guard.stopped or rt.guard.stop_count != started:
            rt.guard.reset()
            rt.overlay.set_state("stopped")
            return True
        return False

    def _stopped(self) -> bool:
        rt = self.rt
        if rt.guard.stopped:
            rt.guard.reset()
            rt.overlay.set_state("stopped")
            rt.overlay.status("사용자가 멈췄어요")
            return True
        return False

    def speak(self, text: str) -> str:
        if not self.cfg.speak:
            return "Speech is off. The user can turn it on with speak = true in config or `triple mcp --speak`."
        if self._stopped():
            return STOPPED
        rt = self.rt
        text = text.strip()[:MAX_SPEAK_CHARS]
        rt.overlay.status(f"speak: {text}"[:90])
        if not self.is_live():
            return "Dry run: shown on the user's screen but not spoken."
        if self._wait_then_stopped(rt, rt.guard.stop_count):
            return STOPPED
        if self._speaker is None:
            self._speaker = self._speaker_factory()
        # Other tools may run in parallel and clear the stop flag first, so also watch the stop counter;
        # and leave the flag set, so parallel calls see the stop too (the next action clears it).
        started = rt.guard.stop_count
        result = self._speaker.say(text, lambda: rt.guard.stopped or rt.guard.stop_count != started)
        return STOPPED if result == "stopped" else result

    def preload_voice(self) -> None:
        """Load the speech-to-text model ahead of the first listen (first use downloads it)."""
        if self._transcriber is None:
            from .hearing import make_transcriber

            self._transcriber = make_transcriber(self.cfg)
        self._transcriber.load()

    def listen(self, timeout_seconds: float = 30) -> str:
        """Hear the user's next sentence on this PC and return it as text (voice inside the Claude app)."""
        if not self.cfg.voice:
            return "Listening is off. The user can turn it on by starting the server with `triple mcp --voice`."
        if self._stopped():
            return STOPPED
        rt = self.rt
        if self._stream_factory is None:
            try:
                from .hearing import _default_stream

                import sounddevice  # noqa: F401
            except ImportError:
                return 'Listening needs the voice extra: pip install -e ".[voice]"'
            self._stream_factory = _default_stream(16000)
        from .live import capture_utterance

        rt.overlay.set_state("listening")
        rt.overlay.status("듣는 중 - 말씀하세요")
        started = rt.guard.stop_count
        timeout = min(max(float(timeout_seconds), 1.0), 120.0)
        try:
            audio = capture_utterance(self._stream_factory, timeout,
                                      lambda: rt.guard.stopped or rt.guard.stop_count != started)
        except Exception as exc:  # noqa: BLE001 - no microphone, no permission
            rt.overlay.set_state("error")
            return f"Error: could not open the microphone ({exc}). Ask the user to check it."
        if audio == "stopped":
            rt.guard.reset()
            rt.overlay.set_state("stopped")
            return STOPPED
        if audio is None:
            rt.overlay.set_state("done")
            rt.overlay.status("조용해요")
            return "(아무 말도 없었어요. 다시 listen을 부르거나, 대화를 끝내세요.)"
        rt.overlay.set_state("transcribing")
        rt.overlay.status("받아 적는 중")
        if self._transcriber is None:
            self.preload_voice()
        text = self._transcriber.transcribe(audio).strip()
        rt.overlay.set_state("done")
        rt.overlay.status(f"“{text[:60]}”" if text else "못 알아들었어요")
        return text or "(못 알아들었어요. 다시 말해 달라고 하세요.)"

    @_recorded
    def open_shortcut(self, name: str) -> str:
        if self._stopped():
            return STOPPED
        shortcuts = self.cfg.shortcuts
        if not shortcuts:
            return ("No shortcuts are registered. The user can add them under [shortcuts] in Triple's "
                    "config; do not open sites any other way unless the user asks.")
        wanted = name.strip().casefold()
        match = next(((k, v) for k, v in shortcuts.items() if k.strip().casefold() == wanted), None)
        if match is None:
            return f"No shortcut named {name!r}. Registered: {', '.join(shortcuts)}."
        key, url = match
        rt = self.rt
        rt.overlay.status(f"open: {key}")
        self.log.append("open_shortcut")
        if not self.is_live():
            return f"Dry run: would open {key} ({url}); nothing was opened."
        if self._wait_then_stopped(rt, rt.guard.stop_count):
            return STOPPED
        self._opener(url)
        return f"opened {url}"
