"""Direct tools: Triple's screen, input, overlay and safety gate, driven by Claude inside the Claude app.

Here the brain is Claude itself (Claude Code / the Claude desktop app, on the user's own Claude plan),
talking to Triple over MCP. No API key is needed. Every action still goes through Triple's safety gate,
stop/takeover guard and overlay, and runs as a dry run unless the server was started with --live.
"""

from __future__ import annotations

import threading
import time
import webbrowser
from dataclasses import dataclass

from .actions import ActionError
from .config import Config
from .safety import SafetyGate, Verdict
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

    _STEP_SETTLES = {"click", "press_key", "press_element", "drag", "scroll"}  # the screen answers these
    _STOP_ANSWERS = ("Blocked", "Error", "The user declined", "No ", "More than one", "Guide mode")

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
                   "press_element": self.press_element, "type_into": self.type_into}
        lines = []
        for i, step in enumerate(steps, 1):
            step = dict(step) if isinstance(step, dict) else {}
            name = step.pop("action", None)
            fn = actions.get(name)
            if fn is None:
                lines.append(f"{i}. {name}: Error: unknown action (use one of {', '.join(actions)})")
                break
            try:
                result = fn(**step)
            except TypeError as exc:
                result = f"Error: {exc}"
            lines.append(f"{i}. {name}: {result}")
            if result == STOPPED or str(result).startswith(self._STOP_ANSWERS):
                if i < len(steps):
                    lines.append(f"steps {i + 1}-{len(steps)} were not done")
                break
            if i < len(steps) and name in self._STEP_SETTLES and self.is_live():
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

    def run_skill(self, name: str, start: int = 1) -> str:
        from .learn import Skills, replay

        skill = Skills().get(name)
        if skill is None:
            return f"No learned task named {name!r}; list_skills shows them."
        if self._stopped():
            return STOPPED
        if not 1 <= int(start) <= len(skill["steps"]):
            return f"Error: start must be between 1 and {len(skill['steps'])}"
        return replay(skill["steps"], self, start=int(start))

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

    def _matches(self, text: str):
        from .uia import inside

        want = text.strip().casefold()
        try:
            everything = self.uia.elements_in_foreground(max_elements=4000, budget_s=3.0)
        except TypeError:  # a backend without the wider search
            everything = self.uia.elements_in_foreground()
        found = [e for e in everything if want and want in e.name.casefold()]
        if not found and want and hasattr(self.uia, "find_in_lists"):
            try:  # further down a long list (only the items on screen are exposed): look inside the lists
                found = self.uia.find_in_lists(text.strip())
            except Exception:  # noqa: BLE001 - nothing more to find
                found = []
        if self.cfg.private_app:  # private mode: nothing about other apps, not even names
            front = self.uia.foreground_app()
            found = [e for e in found if front and inside(e.center, front[1])]
        return found

    _PRESSABLE = {"Button", "MenuItem", "Hyperlink", "CheckBox", "RadioButton", "TabItem", "ListItem",
                  "TreeItem", "SplitButton", "ComboBox", "MenuBar"}
    _TYPABLE = {"Edit", "Document", "ComboBox"}

    def _pick(self, text: str, kinds: set[str]):
        """One clear target: an exact name among the right kinds, else a single partial match.
        Several candidates: (None, their names), so Claude asks or narrows instead of guessing."""
        hits = self._matches(text)
        fitting = [e for e in hits if e.kind in kinds] or hits
        exact = [e for e in fitting if e.name.strip().casefold() == text.strip().casefold()]
        pool = exact or fitting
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
            return f"No element named like {text!r} in the window in front."
        return "\n".join(f"{e.name} ({e.kind}) at {g.to_shot(*e.center)}" for e in hits)

    def press_element(self, text: str) -> str:
        """Press a named element through UI Automation: the pointer does not move."""
        if self.uia is None:
            return "Accessibility is not available here; click it instead."
        if self._stopped():
            return STOPPED
        mode = self.mode()
        if mode == "guide":
            return "Guide mode: point at it with highlight or arrow instead of pressing it."
        el, others = self._pick(text, self._PRESSABLE)
        if el is None:
            if not others:
                return f"No element named like {text!r} in the window in front."
            return "More than one matches; use the exact name: " + "; ".join(others)
        rt = self.rt
        rt.overlay.mark(*el.center, label="left_click" if mode != "dry" else "dry run: left_click")
        if mode == "dry":
            return f"Dry run: would press {el.name} ({el.kind}); nothing was pressed."
        if self._wait_then_stopped(rt, rt.guard.stop_count):
            return STOPPED
        return f"pressed {el.name} ({el.kind})" if self.uia.invoke(el) else f"Error: {el.name} cannot be pressed"

    def type_into(self, field: str, text: str) -> str:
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
        el, others = self._pick(field, self._TYPABLE)
        if el is None:
            return ("More than one matches; use the exact name: " + "; ".join(others)) if others else \
                f"No field named like {field!r} in the window in front."
        from .uia import looks_like_password

        if looks_like_password(el):
            return "That is a password field: ask the user to type it themselves."
        rt = self.rt
        if decision.verdict is Verdict.CONFIRM:
            if not rt.overlay.confirm(decision.reason, self.cfg.confirm_seconds,
                                      self.cfg.confirm_timeout_action == "proceed"):
                return f"The user declined: {decision.reason}. Do not do this; ask the user instead."
        rt.overlay.mark(*el.center, label="type" if mode != "dry" else "dry run: type")
        if mode == "dry":
            return f"Dry run: would type into {el.name}; nothing was typed."
        if self._wait_then_stopped(rt, rt.guard.stop_count):
            return STOPPED
        return f"typed into {el.name}" if self.uia.set_value(el, text) else f"Error: {el.name} takes no text"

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
            proceed = self.cfg.confirm_timeout_action == "proceed"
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

    def _background(self, name: str, params: dict) -> str:
        """Background mode: a click becomes a UI Automation press; anything else that needs the pointer
        is refused, so the user's own pointer never moves."""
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

    def drag(self, x0: float, y0: float, x1: float, y1: float) -> str:
        return self._act("left_click_drag", {"start_coordinate": [x0, y0], "coordinate": [x1, y1]})

    def scroll(self, x: float, y: float, direction: str = "down", amount: int = 3) -> str:
        return self._act("scroll", {"coordinate": [x, y], "scroll_direction": direction, "scroll_amount": amount})

    def type_text(self, text: str) -> str:
        return self._act("type", {"text": text})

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
        proceed = self.cfg.confirm_timeout_action == "proceed"
        if self.rt.overlay.confirm(action, self.cfg.confirm_seconds, proceed):
            return "approved"
        return "declined: do not do this; ask the user what to do instead"

    def status(self, text: str) -> str:
        self.rt.overlay.status(text[:90])
        return "shown"

    def _wait_for_user(self, rt) -> None:
        """Hold the action while the user is using the mouse or keyboard; show that on the pill."""
        def paused():
            rt.overlay.set_state("paused")
            rt.overlay.status("직접 조작 중 - 손을 떼면 2초 뒤 이어서 해요")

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
