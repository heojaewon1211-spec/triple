"""triple bridge: ears and voice for the Triple pane in the Claude app, over JSON lines.

The pane starts `python -m triple bridge` and talks to it on stdin/stdout:

    stdin (one command a line)      stdout (one JSON object a line)
    live on | live off              {"event": "state", "state": "live" | "off" | "listening" | "transcribing"}
    once                            {"event": "heard", "text": "..."}   a request for Claude
    say <sentence>                  {"event": "stop"}                   the user said 멈춰 / 그만
    cut                             {"event": "error", "message": "..."}
    touch                           {"event": "ready"}
    busy on | busy off              {"event": "acted", "text": "...", "label": "..."}  done here, without Claude
    talk on | off | pause | resume  {"event": "words", "text": "..."}  the words so far, while talking
                                    {"event": "level", "value": 0.4}, {"event": "speaking", "on": true}
                                    {"event": "hangup", "why": "said" | "quiet"}  the talk is over
    quit

Everything stays on this PC: the microphone, speech-to-text and the voice. Only the text of a request that
called Triple (or followed its reply within the window) is printed for the pane to send to Claude.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
from collections import deque
from typing import Callable

from .hearing import is_stop
from .instant import Early
from .live import is_echo, wake
from .runtime import default_mode_path, read_mode, request_stop

ECHO_MEMORY_SECONDS = 30
TALK_QUIET_SECONDS = 300  # a talk nobody speaks in ends: an open microphone is never left behind
_HANG_UP = re.compile(r"(이제 )?(대화|라이브|라이브 모드)( ?모드)?(를|는)? ?(끝|끝내|끝낼게|종료|종료해|꺼|끄자|끊어|끊을게)(줘|요)?")


def hangs_up(text: str) -> bool:
    """"대화 끝", "라이브 꺼줘": the user leaves the talk."""
    return bool(_HANG_UP.fullmatch(re.sub(r"[^\w\s]", "", text).strip()))


_SHOWN = {"live": "live", "listening": "listening", "transcribing": "transcribing", "off": "stopped",
          "idle": "stopped"}


def json_emitter(write: Callable[[str], None]) -> Callable[[dict], None]:
    lock = threading.Lock()

    def emit(event: dict) -> None:
        with lock:
            write(json.dumps(event, ensure_ascii=False))

    return emit


class Heard(bytes):
    """Captured audio whose words were already transcribed during the closing pause."""

    def __new__(cls, audio: bytes, text: str) -> "Heard":
        obj = super().__new__(cls, audio)
        obj.text = text
        return obj


def _spawn(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


class Bridge:
    def _emit(self, event: dict) -> None:
        if self.overlay is not None and event.get("event") == "state" and event.get("state") in _SHOWN:
            try:
                self.overlay.set_state(_SHOWN[event["state"]])
            except Exception:  # noqa: BLE001 - the companion is decoration
                pass
        self._raw_emit(event)

    def __init__(self, cfg, emit: Callable[[dict], None], transcriber, speech, listener_factory,
                 run_async: Callable[[Callable[[], None]], None] = _spawn, clock: Callable[[], float] = time.monotonic,
                 capture: Callable[[float], bytes | None] | None = None, overlay=None,
                 mode_path=None, opener=None, reflex=None) -> None:
        self.reflex = reflex  # simple commands done here, without Claude (triple.reflex)
        self._opener = opener
        self._early = Early()  # what was opened while the sentence being spoken now was still going on
        self._once_lock = threading.Lock()
        self._once_turn = 0  # goes up when the popup is closed: what was heard before is for nobody
        self.cfg = cfg
        self._base_cfg = cfg  # the ⚡ switch turns the fastest preset on over this and back
        self._raw_emit = emit
        self.emit = self._emit
        self.transcriber = transcriber
        self.speech = speech
        self.listener = listener_factory(self.on_start, self.on_utterance)
        self._run_async = run_async
        self._clock = clock
        self._capture = capture
        self.overlay = overlay  # Triple's companion beside the pointer, when there is a screen
        self.mode_path = mode_path  # the shared mode and stop file; None: touch no file
        self._active_at = float("-inf")
        self._called_at = float("-inf")  # a bare "트리플" just now: its answer is for Triple, even while acting
        self._spoken: deque[tuple[float, str]] = deque(maxlen=50)
        self._lock = threading.Lock()
        self.busy = False
        self.talking = False  # the live talk in Triple's window: no name needed while nothing is being done
        self._live = False  # listening for "트리플, ..." outside a talk
        self._talked_at = float("-inf")
        self._loud, self._speaking = 0.0, False
        self._acting = threading.Lock()  # one simple command at a time

    # commands from the pane -------------------------------------------------------------
    def command(self, line: str) -> bool:
        """Handle one stdin line; False means quit."""
        cmd, _, arg = line.strip().partition(" ")
        if cmd == "live":
            self.set_live(arg.strip() == "on")
        elif cmd == "talk":
            self.set_talk(arg.strip())
        elif cmd == "say":
            sentence = " ".join(arg.split())
            if sentence:
                with self._lock:
                    self._spoken.append((self._clock(), sentence))
                self.touch()
                self.speech.say(sentence)
        elif cmd == "fast":
            self.set_fast(arg.strip() == "on")
        elif cmd == "cut":
            self.speech.cut()
        elif cmd == "busy":  # Claude is at work: one actor at a time, so every sentence goes to Claude
            self.busy = arg.strip() == "on"
            if self.busy:
                self._new_request()
        elif cmd == "touch":
            self.touch()
        elif cmd == "once":
            if arg.strip() == "off":  # the popup was closed: what is heard now is for nobody
                self._once_turn += 1
            else:
                self._run_async(self._once)
        elif cmd == "quit":
            return False
        elif cmd:
            self.emit({"event": "error", "message": f"unknown command: {cmd}"})
        return True

    def set_fast(self, on: bool) -> None:
        """The ⚡ switch: hear the end of a sentence sooner and talk faster, or go back."""
        from .config import fastest

        self.cfg = fastest(self._base_cfg) if on else self._base_cfg
        vad = getattr(self.listener, "vad", None)
        if vad is not None and hasattr(vad, "set_timing"):
            vad.set_timing(self.cfg.live_end_ms, self.cfg.live_early_ms or None)
        set_rate = getattr(self.speech, "set_rate", None)
        if set_rate is not None:
            try:
                set_rate(self.cfg.voice_rate)
            except Exception as exc:  # noqa: BLE001 - the voice keeps its old rate
                self.emit({"event": "error", "message": f"voice rate: {exc}"})

    def set_talk(self, how: str) -> None:
        """The live talk: on, off, or the microphone closed for a while (pause, resume)."""
        if how in ("pause", "resume") and not self.talking:
            return
        self.talking = how != "off"
        self._talked_at = self._clock()
        if how == "off":
            self.speech.cut()
        want = how in ("on", "resume") or (how == "off" and self._live)
        try:
            if want != bool(getattr(self.listener, "running", False)):
                self.listener.start() if want else self.listener.stop()
        except Exception as exc:  # noqa: BLE001 - no microphone or no permission
            self.talking = False
            self.emit({"event": "error", "message": f"microphone: {exc}"})
            self.emit({"event": "state", "state": "off"})
            return
        self.emit({"event": "state", "state": "live" if want else "off"})

    def beat(self, level: float) -> None:
        """Ten times a second: how loud it is and whether Triple speaks, for the talk on the screen."""
        if not self.talking:
            self._speaking = False
            return
        speaking = not self.speech.idle()
        if speaking != self._speaking:
            self._speaking = speaking
            self._raw_emit({"event": "speaking", "on": speaking})
        level = round(min(max(float(level), 0.0), 1.0), 2)
        if level != self._loud:
            self._loud = level
            self._raw_emit({"event": "level", "value": level})
        if speaking or self.busy:
            self._talked_at = self._clock()
        elif self._clock() - self._talked_at > TALK_QUIET_SECONDS:
            self.set_talk("off")
            self.emit({"event": "hangup", "why": "quiet"})

    def set_live(self, on: bool) -> None:
        self._live = on
        if self.talking:  # the talk has the microphone; this holds once it is over
            return
        try:
            self.listener.start() if on else self.listener.stop()
        except Exception as exc:  # noqa: BLE001 - no microphone or no permission
            self.emit({"event": "error", "message": f"microphone: {exc}"})
            self.emit({"event": "state", "state": "off"})
            return
        self.emit({"event": "state", "state": "live" if on else "off"})

    def touch(self) -> None:
        self._active_at = self._clock()

    def uncalled_counts_now(self) -> bool:
        """Would speech without "트리플" be taken now? (Then the wake check must not skip it.)"""
        now = self._clock()
        if self.talking and not self.busy:
            return True
        if now - self._called_at <= self.cfg.live_window_seconds:
            return True
        acting = self.mode_path is not None and read_mode(self.mode_path) in ("drive", "background")
        return not acting and now - self._active_at <= self.cfg.live_window_seconds

    def _recent(self) -> list[str]:
        cutoff = self._clock() - ECHO_MEMORY_SECONDS
        with self._lock:
            return [s for t, s in self._spoken if t >= cutoff]

    # hearing ----------------------------------------------------------------------------
    def on_partial_text(self, text: str) -> None:
        """The words so far: a registered site named after "트리플" opens at once (only opening). In a
        preview or guide it is only shown, as everything else is."""
        if self.talking and not self.busy and text.strip() and not is_echo(text, self._recent()):
            self._raw_emit({"event": "words", "text": text.strip()})
        early = self._early
        if early.name is not None:
            return
        request = wake(text)
        if not request or is_echo(text, self._recent()) or is_stop(request):
            return
        if any(w in request for w in ("멈춰", "그만", "하지마", "취소")):
            return
        from .instant import mentions_shortcut

        name = mentions_shortcut(request, self.cfg.shortcuts)
        acting = self.mode_path is not None and read_mode(self.mode_path) in ("drive", "background")
        if name is None:
            from .apps import finished_opening

            app = self.reflex.direct.apps.asked(request) \
                if self.reflex is not None and acting and not self.busy and finished_opening(request) else None
            if app is None:
                return
            early.name = app[0]
            begun = threading.Event()
            self._run_async(lambda: self._open_early(early, begun))
            begun.wait(1)  # the end of the sentence must not overtake it
            return
        early.name = name
        if acting:
            try:
                if (self._opener or __import__("webbrowser").open)(self.cfg.shortcuts[name]) is False:
                    early.name = None  # no browser took it: the whole sentence decides
                    return
            except Exception as exc:  # noqa: BLE001 - nothing opened; Claude still gets the sentence
                early.name = None
                self.emit({"event": "error", "message": f"open {name}: {exc}"})
                return
        self.emit({"event": "opened", "name": name, "dry": not acting})

    def _open_early(self, early: Early, begun: threading.Event) -> None:
        name = early.name
        with self._acting:
            begun.set()
            self.reflex.direct.rt.guard.reset()
            from .direct import STOPPED

            getattr(self.reflex.direct, "new_request", lambda: None)()  # a stop from before is over
            result = self.reflex.direct.open_app(name)
            if result.startswith(("opened", "started")):
                early.waiting = result.startswith("started")
                self.emit({"event": "opened", "name": name, "dry": False})
            elif result == STOPPED:  # by the user: so is the rest of the sentence
                early.stopped = True
            else:
                early.name = None

    def on_start(self) -> None:
        self._early = Early()
        self._talked_at = self._clock()
        self.speech.cut()  # the user talks over Triple: it stops talking
        self.emit({"event": "state", "state": "listening"})

    def on_utterance(self, audio: bytes) -> None:
        self.emit({"event": "state", "state": "transcribing"})
        if not hasattr(self, "_transcribing"):
            from .live import OneAtATime

            self._transcribing = OneAtATime(self._run_async)
        early = self._early

        def transcribe():
            text = self._text(audio)
            self._run_async(lambda: self._decide(text, called_already=False, early=early))

        self._transcribing.submit(transcribe)

    def _once(self) -> None:
        """The pane's voice-command popup: one sentence, no wake word needed."""
        turn = self._once_turn
        if not self._once_lock.acquire(blocking=False):
            return  # it is listening already: one sentence is done once
        try:
            audio = self._listen_once()
        finally:
            self._once_lock.release()
        if not audio or audio == "stopped" or turn != self._once_turn:
            self.emit({"event": "state", "state": "idle"})
            return
        self.emit({"event": "state", "state": "transcribing"})
        text = self._text(audio)
        if turn != self._once_turn:
            self.emit({"event": "state", "state": "idle"})
            return
        self._decide(text, called_already=True, early=Early())

    def _listen_once(self):
        self.speech.cut()
        was_live = getattr(self.listener, "running", False)
        if was_live:  # one microphone stream at a time: live listening pauses meanwhile
            self.listener.stop()
        self.emit({"event": "state", "state": "listening"})
        try:
            return self._capture(15.0) if self._capture else None
        finally:
            if was_live:
                self.listener.start()

    def _new_request(self) -> None:
        if self.mode_path is not None:
            from .runtime import note_request

            try:
                note_request(self.mode_path)
            except (OSError, RuntimeError):
                pass

    def _text(self, audio: bytes) -> str:
        if isinstance(audio, Heard):
            return audio.text
        early = getattr(self.listener, "early", None)
        text = early.text_for(audio) if early is not None else None  # transcribed during the pause
        if text is not None:
            return text
        try:
            return self.transcriber.transcribe(audio).strip()
        except Exception as exc:  # noqa: BLE001
            self.emit({"event": "error", "message": f"speech-to-text: {exc}"})
            return ""

    def _back(self) -> None:
        self.emit({"event": "state", "state": "live" if getattr(self.listener, "running", False) else "idle"})

    def _decide(self, text: str, called_already: bool, early: Early | None = None) -> None:
        early = early or self._early
        if not text or (not called_already and is_echo(text, self._recent())):
            self._back()
            return
        request = (wake(text) or text) if called_already else wake(text)  # the popup needs no name
        if is_stop(text) or (request and is_stop(request)):
            self.speech.cut()
            self._active_at = self._called_at = float("-inf")
            if self.mode_path is not None:
                try:
                    request_stop(self.mode_path)  # the MCP server's actions stop too, as on Esc Esc
                except (OSError, RuntimeError):
                    pass
            self.emit({"event": "stop"})
            self._back()
            return
        if self.talking and hangs_up(request or text):
            self.set_talk("off")
            self.emit({"event": "hangup", "why": "said"})
            return
        if request is None and self.talking and not self.busy:
            request = text  # the user opened this talk: what is said in it is for Triple
        elif request is None:
            # Follow-ups without the wake word only while nothing really acts: in drive or background a
            # video or a call in the room must never steer the desktop. The one exception is the answer to
            # a bare "트리플" ("네?"): the user called Triple by name a moment ago, so that one sentence counts.
            acting = self.mode_path is not None and read_mode(self.mode_path) in ("drive", "background")
            answer = self._clock() - self._called_at <= self.cfg.live_window_seconds
            self._called_at = float("-inf")
            if not answer and (acting or self._clock() - self._active_at > self.cfg.live_window_seconds):
                self._back()
                return
            request = text
        else:
            self._called_at = float("-inf")
        if request == "":
            self.command("say 네?")
            self._called_at = self._clock()
            self._back()
            return
        waiting = False
        if early.name is not None:
            from .apps import only_opens
            from .instant import find_shortcut

            with self._acting:  # a program still opening: whether it did decides what is left
                opened, early.name, waiting = early.name, None, early.waiting
            if early.stopped:
                self._back()
                return
            if opened and (find_shortcut(request, self.cfg.shortcuts) == opened or only_opens(request, opened)):
                self._back()  # "이메일 열어줘": it is open already
                return
        else:
            opened = None
        if opened and waiting:
            request += f"\n(Triple already started {opened}; its window had not come yet. Do only what is left.)"
        elif self.reflex is not None and not self.busy and self._called_by_name(text, called_already or self.talking) and \
                self.mode_path is not None and read_mode(self.mode_path) in ("drive", "background"):
            from .reflex import Handoff

            try:
                with self._acting:
                    self.reflex.direct.rt.guard.reset()  # an Esc Esc from before this command is over
                    done = self.reflex(request, opened=opened)
            except Exception as exc:  # noqa: BLE001 - Claude gets the sentence instead
                print(f"[triple] reflex: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                done = None
            if isinstance(done, Handoff):
                request = str(done)
            elif done is not None:
                self.emit({"event": "acted", "text": request.split("\n")[0], "label": done})
                self._note(request)
                self._back()
                return
        self._new_request()
        self.emit({"event": "heard", "text": request})
        self._note(request.split("\n")[0])
        self._back()

    @staticmethod
    def _called_by_name(text: str, called_already: bool) -> bool:
        """Only a sentence that called Triple acts at once; a follow-up goes to Claude, who knows the talk."""
        return called_already or wake(text) is not None

    @staticmethod
    def _note(request: str) -> None:
        try:  # the user's request, in Triple's history (on this PC)
            from .memory import Memory

            Memory().note_task(request)
        except Exception:  # noqa: BLE001 - history is a convenience
            pass


def make_reflex(cfg, overlay):
    """Simple commands done here at once, with this process's own overlay, guard and safety gate."""
    if sys.platform != "win32":
        return None
    try:
        from .direct import DirectTools, build_default_runtime
        from .reflex import Reflex

        def runtime(c):
            rt = build_default_runtime(c.with_overrides(overlay=c.overlay and overlay is None))
            if overlay is not None:
                rt.overlay = overlay
            return rt

        direct = DirectTools(cfg, runtime, mode_file=default_mode_path())
        w, h = direct.rt.screen.geometry.shot_size
        direct.apps.load()
        direct.follow_monitors = False  # the overlay is the bridge's own
        return Reflex(direct, (w / 2, h / 2))
    except Exception as exc:  # noqa: BLE001 - every sentence goes to Claude then, as before
        print(f"[triple] no reflexes: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return None


def run(cfg) -> int:
    """`triple bridge`: wire the real microphone, Whisper and voice, then read commands from stdin."""
    # UTF-8 both ways whatever the Windows code page, and only \n ends a command (a \r in a sentence
    # Claude wrote must not become a command of its own).
    for stream, kw in ((sys.stdin, {"newline": "\n"}), (sys.stdout, {})):
        try:
            stream.reconfigure(encoding="utf-8", **kw)
        except (AttributeError, ValueError):
            pass
    emit = json_emitter(lambda line: (sys.stdout.write(line + "\n"), sys.stdout.flush()))
    try:
        from .hearing import _default_stream, make_transcriber
        from .live import EarlyEnd, EnergyVAD, capture_utterance, make_live_listener
        from .speech import SpeechQueue, make_speaker

        speaker = make_speaker(cfg.voice_rate, cfg)
        speech = SpeechQueue(speaker)
        transcriber = make_transcriber(cfg)
        factory = _default_stream(16000)

        def listener(on_start, on_utterance):
            return make_live_listener(cfg, transcriber.transcribe, on_start, on_utterance,
                                      echo=lambda: not speech.idle(), stream_factory=factory)

        def capture(timeout):
            # The popup's one sentence: transcribed during the closing pause, ended early once finished.
            now = bridge.cfg  # follows the ⚡ switch
            vad = EnergyVAD(end_ms=now.live_end_ms, early_ms=now.live_early_ms or None)
            early = EarlyEnd(transcriber.transcribe, vad) if vad.early_frames else None
            audio = capture_utterance(factory, timeout, lambda: False, vad=vad, early=early)
            if isinstance(audio, bytes) and early is not None:
                text = early.text_for(audio)
                if text is not None:
                    return Heard(audio, text)
            return audio

        overlay = None
        if cfg.overlay:
            from .overlay import make_overlay
            from .screen import Screen

            try:
                g = Screen(monitor_index=cfg.monitor).geometry
                overlay = make_overlay(True, g.left, g.top, g.width, g.height, interactive=False,
                                       pill_at="bottom")
            except Exception as exc:  # noqa: BLE001 - the companion is decoration: hearing goes on without it
                print(f"[triple] no overlay: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        bridge = Bridge(cfg, emit, transcriber, speech, listener,
                        capture=capture, overlay=overlay,
                        mode_path=default_mode_path(), reflex=make_reflex(cfg, overlay))

        def levels():
            n = 0
            while True:
                level = getattr(getattr(bridge.listener, "vad", None), "level", 0.0)
                if overlay is not None:
                    overlay.set_level(level)
                n += 1
                if n % 2 == 0:
                    bridge.beat(level if bridge.listener.running else 0.0)
                time.sleep(0.05)

        threading.Thread(target=levels, daemon=True).start()
        from .live import Partials, tune_partials

        if cfg.live_partial_ms and (cfg.shortcuts or bridge.reflex is not None):
            def attach(on_start, on_utterance):
                li = listener(on_start, on_utterance)
                li.partials = Partials(transcriber.transcribe, lambda t: bridge.on_partial_text(t))
                return li

            bridge.listener = attach(bridge.on_start, bridge.on_utterance)
        from .live import make_wake_gate

        bridge.listener.gate = make_wake_gate(cfg, bridge.uncalled_counts_now, bridge._back,
                                              notify=lambda message: emit({"event": "note", "message": message}))

        def load():
            from .hearing import load_with_notice

            try:  # the first time the model is downloaded: the pane says so, and when it is ready
                load_with_notice(transcriber, lambda message: emit({"event": "note", "message": message}))
            except Exception as exc:  # noqa: BLE001 - said already; hearing reports it again when used
                emit({"event": "error", "message": f"speech model: {exc}"})
                return
            tune_partials(bridge.listener, transcriber, cfg)
            from .updates import update_notice

            notice = update_notice(cfg)  # after the model: a newer Triple is worth a line in the pane
            if notice:
                emit({"event": "note", "message": notice})

        threading.Thread(target=load, daemon=True).start()
        if hasattr(speaker, "warm"):
            threading.Thread(target=speaker.warm, daemon=True).start()
    except Exception as exc:  # noqa: BLE001 - e.g. the voice extra is not installed
        emit({"event": "error", "message": f"{type(exc).__name__}: {exc}"})
        return 1
    emit({"event": "ready"})
    for line in sys.stdin:
        if not bridge.command(line):
            break
    bridge.set_live(False)
    return 0
