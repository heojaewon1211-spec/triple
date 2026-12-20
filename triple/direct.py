"""Direct tools: Triple's screen, input, overlay and safety gate, driven by Claude inside the Claude app.

Here the brain is Claude itself (Claude Code / the Claude desktop app, on the user's own Claude plan),
talking to Triple over MCP. No API key is needed. Every action still goes through Triple's safety gate,
stop/takeover guard and overlay, and runs as a dry run unless the server was started with --live.
"""

from __future__ import annotations

import webbrowser
from dataclasses import dataclass

from .actions import ActionError
from .config import Config
from .safety import SafetyGate, Verdict
from .speech import MAX_SPEAK_CHARS, make_speaker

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
                 mode_file=None) -> None:
        self.cfg = cfg
        self._factory = runtime_factory
        self._speaker_factory = speaker_factory or (lambda: make_speaker(cfg.voice_rate))
        self._speaker = None
        self._opener = opener
        self._mode_file = mode_file
        self._stream_factory = stream_factory
        self._transcriber = transcriber
        self._rt: Runtime | None = None
        self.gate = SafetyGate(cfg.max_type_chars)
        self.log: list[str] = []

    @property
    def rt(self) -> Runtime:
        if self._rt is None:
            self._rt = self._factory(self.cfg)
            self._rt.overlay.set_mode(self.cfg.live)
            self._rt.overlay.set_state("working")
            self._rt.overlay.status("Claude와 연결됨")
        return self._rt

    def close(self) -> None:
        if self._rt is not None:
            self._rt.overlay.close()
            self._rt.guard.close()
            self._rt = None

    # observation ---------------------------------------------------------------
    def screenshot(self):
        return self.rt.screen.screenshot()

    def zoom(self, x0: float, y0: float, x1: float, y1: float):
        return self.rt.screen.zoom([x0, y0, x1, y1])

    def mode(self) -> str:
        """dry, drive or guide: the Triple pane's choice if it made one, else the server's --live flag."""
        from .runtime import read_mode

        return read_mode(self._mode_file) or ("drive" if self.cfg.live else "dry")

    def is_live(self) -> bool:
        return self.mode() == "drive"

    # actions ---------------------------------------------------------------------
    def _act(self, name: str, params: dict) -> str:
        rt = self.rt
        if rt.guard.stopped:
            rt.guard.reset()
            rt.overlay.set_state("stopped")
            rt.overlay.status("사용자가 멈췄어요")
            return STOPPED
        mode = self.mode()
        if mode == "guide":
            return ("Guide mode: the user wants to be shown, not to have it done. Point with highlight, arrow or "
                    "annotate and explain the step; do not act.")
        live = mode == "drive"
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
        try:
            return rt.executor.run(name, params)
        except ActionError as exc:
            if rt.guard.stopped:
                rt.guard.reset()
                return STOPPED
            return f"Error: {exc}"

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
            from .hearing import Transcriber

            self._transcriber = Transcriber(self.cfg.voice_model, self.cfg.voice_language)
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
