"""Live mode for `triple voice`: the mic stays open and Triple answers when it is called.

Everything here runs on this PC. A small energy-based voice detector cuts the stream into utterances;
Whisper turns them into text; the text decides whether Triple was addressed ("트리플, ...").
"""

from __future__ import annotations

import array
import math
import re
import threading
from collections import deque
from difflib import SequenceMatcher
from typing import Callable

from .assistant import called, maybe_called, name

_NAME = r"(?:(?:트리플|트리풀|트리블|트리펄|테리플|triple)(?:아|야)?|트리프라)"
_WAKE = re.compile(r"^\s*" + _NAME + r"(?=$|[\s,.!?~])[\s,.!?~]*(.*)$", re.IGNORECASE | re.DOTALL)
# Whisper sometimes glues the name to the next word ("트리플스크롤 내려"). That counts too, unless the next
# syllable is a particle: "트리플이 뭐야", "트리플을 설치해줘" talk about Triple, they do not call it.
_GLUED = re.compile(r"^\s*(?:트리플|트리풀|트리블|트리펄|테리플)(?![이은는을를가의도에와과랑하야아로만])([가-힣].*)$",
                    re.DOTALL)


def wake(text: str) -> str | None:
    """The request after the wake word, "" for a bare call, or None when Triple was not called."""
    m = _WAKE.match(text) or _GLUED.match(text)
    return called(text) if m is None else m.group(1).strip()


def _plain(text: str) -> str:
    return re.sub(r"[\s.,!?~。…'\"“”]+", "", text).lower()


def is_echo(text: str, recent: list[str]) -> bool:
    """True when `text` is Triple's own recent speech coming back through the microphone."""
    heard = _plain(text)
    if len(heard) < 4:  # "네", "좋아": short answers are the user's, even if Triple just said "네?"
        return False
    for sentence in recent:
        said = _plain(sentence)
        if not said:
            continue
        if (len(heard) >= 4 and heard in said) or (len(said) >= 4 and said in heard):
            return True
        if SequenceMatcher(None, heard, said).ratio() >= 0.75:
            return True
    return False


class OneAtATime:
    """Runs one job at a time; while one runs, only the newest waiting job is kept (older ones are dropped).

    For transcription: when speech keeps coming faster than Whisper, the newest utterance is the one that
    matters, and a backlog would delay a real request behind room noise.
    """

    def __init__(self, run_async: Callable[[Callable[[], None]], None]) -> None:
        import threading

        self._run_async = run_async
        self._lock = threading.Lock()
        self._running = False
        self._pending: Callable[[], None] | None = None

    def submit(self, fn: Callable[[], None]) -> None:
        with self._lock:
            if self._running:
                self._pending = fn
                return
            self._running = True
        self._run_async(lambda: self._drain(fn))

    def _drain(self, fn: Callable[[], None]) -> None:
        while fn is not None:
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 - one failed job must not stop the ones after it
                import sys

                print(f"[triple] {type(exc).__name__}: {exc}", file=sys.stderr)
            with self._lock:
                fn, self._pending = self._pending, None
                if fn is None:
                    self._running = False


class EnergyVAD:
    """Cuts 16-bit mono PCM into utterances by loudness against a learned noise floor.

    feed() returns ("start",) when speech begins and ("end", audio) when it ends. While `echo()` is true
    (Triple is speaking) only a clearly louder voice starts an utterance, so Triple's own voice from the
    speakers does not barge in on itself.

    With `early_ms`, a shorter pause first gives ("pause", audio, seq): the words so far can be transcribed
    while the pause runs on, and request_end(seq) ends the utterance at once (the sentence is finished).
    Speech that goes on gives ("resume",) and makes that seq stale.
    """

    def __init__(self, rate: int = 16000, frame_ms: int = 30, start_ms: int = 150, end_ms: int = 540,
                 pre_ms: int = 300, max_s: float = 30, calibrate_ms: int = 300, echo_start_ms: int = 400,
                 echo: Callable[[], bool] = lambda: False, early_ms: int | None = None,
                 partial_ms: int | None = None) -> None:
        self.frame_bytes = rate * frame_ms // 1000 * 2
        self.frame_ms = frame_ms
        self.start_frames = max(1, start_ms // frame_ms)
        # While Triple speaks, a barge-in must also last longer: a clap, a key or an echo peak is not one.
        self.echo_start_frames = max(self.start_frames, echo_start_ms // frame_ms)
        self.end_frames = max(1, end_ms // frame_ms)
        self.early_frames = max(1, early_ms // frame_ms) if early_ms else 0
        if self.early_frames >= self.end_frames:
            self.early_frames = 0
        self.partial_frames = max(2, partial_ms // frame_ms) if partial_ms else 0
        self._told = 0  # how much of this speech the last ("partial",) had
        self._given = 0  # how much of it `fresh` handed out
        self._pause_seq = 0
        self._paused = False
        self._end_seq = -1  # set from another thread by request_end
        self.max_frames = int(max_s * 1000 // frame_ms)
        self.calibrate_frames = calibrate_ms // frame_ms
        self.echo = echo
        self.floor = 0.005
        self.level = 0.0
        self._pending = b""
        self._pre: deque[bytes] = deque(maxlen=max(self.start_frames, pre_ms // frame_ms))
        self._loud = 0
        self._quiet = 0
        self._speech: list[bytes] | None = None
        self._seen = 0

    def set_timing(self, end_ms: int, early_ms: int | None) -> None:
        """Change the end-of-speech pause (and the early words) while listening: the ⚡ switch."""
        self.end_frames = max(1, end_ms // self.frame_ms)
        early = max(1, early_ms // self.frame_ms) if early_ms else 0
        self.early_frames = early if early < self.end_frames else 0

    def set_partial(self, partial_ms: int | None) -> None:
        """How often the words so far are reported (a GPU can afford it more often)."""
        self.partial_frames = max(2, partial_ms // self.frame_ms) if partial_ms else 0

    def fresh(self) -> bytes:
        """The sound of the speech going on now that was not handed out yet (on the audio thread)."""
        if self._speech is None:
            return b""
        new, self._given = b"".join(self._speech[self._given:]), len(self._speech)
        return new

    def request_end(self, seq: int) -> None:
        """End the utterance now, if the pause `seq` is still going on (safe from any thread)."""
        self._end_seq = seq

    def _threshold(self) -> float:
        if self.echo():
            return max(6 * self.floor, 0.08)
        return max(3 * self.floor, 0.02)

    @staticmethod
    def _level(frame: bytes) -> float:
        samples = array.array("h")
        samples.frombytes(frame)
        return math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768 if samples else 0.0

    def feed(self, pcm: bytes) -> list[tuple]:
        self._pending += pcm
        events: list[tuple] = []
        while len(self._pending) >= self.frame_bytes:
            frame, self._pending = self._pending[:self.frame_bytes], self._pending[self.frame_bytes:]
            events += self._frame(frame)
        return events

    def _frame(self, frame: bytes) -> list[tuple]:
        level = self._level(frame)
        self.level = level  # read by the overlay's listening rings
        self._seen += 1
        if self._seen <= self.calibrate_frames:  # learn the room before listening
            self.floor += (level - self.floor) * 0.3
            self._pre.append(frame)
            return []
        echo = self.echo()
        loud = level > self._threshold()
        needed = self.echo_start_frames if echo else self.start_frames
        if self._speech is None:
            # Follow the room: quickly down, slowly up, but never toward a sound that may be speech starting.
            if not loud:
                self.floor += (level - self.floor) * (0.2 if level < self.floor else 0.02)
            self._pre.append(frame)
            self._loud = self._loud + 1 if loud else 0
            if self._loud >= needed:
                self._speech, self._quiet, self._told, self._given = list(self._pre), 0, 0, 0
                self._pre.clear()
                return [("start",)]
            return []
        # In speech: the floor still creeps up very slowly, so a new steady noise ends on its own.
        self.floor += (level - self.floor) * 0.002
        self._speech.append(frame)
        self._quiet = 0 if loud else self._quiet + 1
        events: list[tuple] = []
        if (self.partial_frames and loud and not self._paused and len(self._speech) - self._told >= self.partial_frames
                and len(self._speech) >= self.start_frames + self.partial_frames):
            self._told = len(self._speech)
            events.append(("partial", b"".join(self._speech)))  # the words so far, while still speaking
        if loud and self._paused:  # the speaker went on: the guess made in the pause is stale
            self._paused, self._pause_seq = False, self._pause_seq + 1
            events.append(("resume",))
        ended_early = self._paused and self._end_seq == self._pause_seq
        if self._quiet >= self.end_frames or len(self._speech) >= self.max_frames or ended_early:
            audio, self._speech, self._loud = b"".join(self._speech), None, 0
            self._paused, self._pause_seq = False, self._pause_seq + 1
            return events + [("end", audio)]
        if self.early_frames and self._quiet == self.early_frames:
            self._paused = True
            events.append(("pause", b"".join(self._speech), self._pause_seq))
        return events


_FINISHED = re.compile(r"(?:줘|요|다|까|해|래|자|니|죠|라|봐|야)[\s.!?~…]*$|[.!?]\s*$")


def sounds_finished(text: str) -> bool:
    """Does this read as a whole Korean sentence ("...열어줘", "...주세요.", "...몇 시야?")?"""
    t = text.strip()
    return len(t.replace(" ", "")) >= 2 and bool(_FINISHED.search(t))


def _spawn_early(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, name="triple-early-words", daemon=True).start()


class EarlyEnd:
    """Transcribes the words during the closing pause, so they are ready when the utterance ends, and ends
    it at once when they already read as a finished sentence: up to a pause and a transcription sooner."""

    def __init__(self, transcribe: Callable[[bytes], str], vad, run_async: Callable[[Callable[[], None]], None]
                 = _spawn_early, finished: Callable[[str], bool] = sounds_finished) -> None:
        self._transcribe, self.vad, self._run_async, self._finished = transcribe, vad, run_async, finished
        self._lock = threading.Lock()
        self._job: dict | None = None

    def pause(self, audio: bytes, seq: int, on_words: Callable[[str], None] | None = None) -> None:
        """`on_words` gets the words when the sentence does not sound finished: what they ask for may be done now."""
        job = {"audio": audio, "done": threading.Event(), "text": None}
        with self._lock:
            self._job = job

        def guess() -> None:
            try:
                job["text"] = self._transcribe(audio).strip()
            except Exception:  # noqa: BLE001 - the normal transcription runs instead
                job["text"] = None
            finally:
                job["done"].set()
            if job["text"] and self._finished(job["text"]):
                self.vad.request_end(seq)
            elif job["text"] and on_words is not None:
                on_words(job["text"])

        self._run_async(guess)

    def resume(self) -> None:
        with self._lock:
            self._job = None

    def text_for(self, audio: bytes, timeout: float = 15.0) -> str | None:
        """The words of this utterance if the pause already transcribed them (once), else None."""
        with self._lock:
            job, self._job = self._job, None
        if job is None or not audio.startswith(job["audio"]):
            return None
        job["done"].wait(timeout)
        return job["text"]


class Partials:
    """The words so far, while the user is still speaking: one transcription at a time, then the newest sound that
    came meanwhile."""

    TOO_SLOW_S = 1.2  # more than this for one: the words come after the sentence, and the sentence waits for them

    def __init__(self, transcribe: Callable[[bytes], str], on_text: Callable[[str], None],
                 run_async: Callable[[Callable[[], None]], None] = _spawn_early,
                 took: Callable[[], float] = lambda: 0.0) -> None:
        """`took`: seconds that the last transcription took, of whichever kind."""
        self._transcribe, self._on_text, self._run_async, self._took = transcribe, on_text, run_async, took
        self._lock = threading.Lock()
        self._running = False
        self._next: bytes | None = None
        self._sentence = 0

    def feed(self, audio: bytes) -> None:
        if self._took() > self.TOO_SLOW_S:
            return
        with self._lock:
            self._next = audio
            if self._running:
                return
            self._running = True
        self._run_async(self._work)

    def _work(self) -> None:
        while True:
            with self._lock:
                audio, self._next = self._next, None
                if audio is None:
                    self._running = False
                    return
            tell = self.teller()
            try:
                tell(self._transcribe(audio).strip())
            except Exception:  # noqa: BLE001 - a preview is never worth an error
                pass

    def teller(self) -> Callable[[str], None]:
        """Passes words on, unless the sentence they belong to has ended meanwhile."""
        sentence = self._sentence

        def tell(text: str) -> None:
            if text and sentence == self._sentence:
                self._on_text(text)

        return tell

    def rest(self) -> None:
        """The user paused: nothing waits in line before the words of the pause."""
        with self._lock:
            self._next = None

    def end(self) -> None:
        with self._lock:
            self._sentence += 1
            self._next = None


_CALLED_START = ("트리", "테리", "프리플", "트리프", "트리풀", "트리블", "triple")
_STOP_WORDS = ("멈춰", "그만", "중지", "정지", "스톱", "stop")


def looks_called(text: str) -> bool:
    """A quick yes for the wake check: the name (as a small model may write it) or a stop word."""
    plain = re.sub(r"[\s.,!?~'\"]+", "", text).lower()
    if not plain:
        return False
    return (wake(text) is not None or any(k in plain[:8] for k in _CALLED_START)
            or any(w in plain for w in _STOP_WORDS) or maybe_called(plain))


class WakeGate:
    """While the user speaks, a small Whisper model checks whether Triple was called ("트리플, ..." or a
    stop word). If not, that speech skips the big model: no words so far, no early guess, no final
    transcription. Measured on spoken Korean: the tiny model caught 13 of 14 calls and none of 9 noises
    or remarks not for Triple, at about a quarter of the big model's time.

    Speech that ends before the first check (a short "멈춰", "트리플" alone) is never gated, nor is any
    speech while `counts_anyway()` (a follow-up would be heard now), nor anything when the check fails.
    """

    def __init__(self, transcribe: Callable[[bytes], str], run_async: Callable[[Callable[[], None]], None]
                 = _spawn_early, counts_anyway: Callable[[], bool] = lambda: False, wait: float = 0.6) -> None:
        self._transcribe, self._run_async = transcribe, run_async
        self.counts_anyway = counts_anyway
        self.on_ignored: Callable[[], None] = lambda: None
        self._wait = wait
        self._lock = threading.Lock()
        self._gen = 0
        self.verdict: bool | None = None  # None: not judged yet
        self._done: threading.Event | None = None

    get_ready: Callable[[], None] = staticmethod(lambda: None)  # loads its model, if that is still to be done

    def start(self) -> None:
        with self._lock:
            self._gen += 1
            self.verdict, self._done = None, None

    def check(self, audio: bytes) -> None:
        """Judge the words so far, once per utterance; not where any answer would do."""
        if self.counts_anyway():
            return
        with self._lock:
            if self._done is not None:
                return
            done, gen = threading.Event(), self._gen
            self._done = done

        def work() -> None:
            try:
                verdict = looks_called(self._transcribe(audio))
            except Exception:  # noqa: BLE001 - no small model: never block speech because of it
                verdict = True
            with self._lock:
                if gen == self._gen:
                    self.verdict = verdict
            done.set()

        self._run_async(work)

    def allows(self) -> bool:
        return self.verdict is not False or self.counts_anyway()

    def finish(self) -> bool:
        """At the end of an utterance: should the big model hear it?"""
        done = self._done
        if done is not None and not done.is_set():
            done.wait(self._wait)
        return self.allows()


def make_wake_gate(cfg, counts_anyway: Callable[[], bool], on_ignored: Callable[[], None],
                   notify: Callable[[str], None] | None = None, later: bool = False) -> WakeGate | None:
    """The wake check as configured, its small model loading in the background (until then nothing is
    gated); `later`: from its get_ready() on. None when `wake_gate = false` or without the words-so-far reports it listens to."""
    if not getattr(cfg, "wake_gate", True) or not cfg.live_partial_ms:
        return None
    from .hearing import Transcriber

    small = Transcriber(cfg.wake_gate_model, cfg.voice_language, prompt=f"{name()}, 메모장 열어줘.")
    loaded = threading.Event()

    def load() -> None:
        try:
            if notify is not None:  # the first time it is downloaded too (about 75 MB): say so
                from .hearing import load_with_notice

                load_with_notice(small, notify)
            else:
                small.load()
            loaded.set()
        except Exception:  # noqa: BLE001 - no small model (offline first run): nothing is gated
            pass

    begun = threading.Lock()

    def get_ready() -> None:
        if begun.acquire(blocking=False):  # once
            threading.Thread(target=load, name="triple-wake-model", daemon=True).start()

    if not later:
        get_ready()

    def transcribe(audio: bytes) -> str:
        if not loaded.is_set():
            raise RuntimeError("the wake model is not loaded yet")
        return small.transcribe(audio)

    gate = WakeGate(transcribe, counts_anyway=counts_anyway)
    gate.on_ignored = on_ignored
    gate.ready = loaded  # set once the small model is loaded
    gate.get_ready = get_ready
    return gate


class LiveListener:
    """Keeps the microphone open and hands each utterance to `on_utterance`, on the audio thread."""

    def __init__(self, vad: EnergyVAD, on_start: Callable[[], None], on_utterance: Callable[[bytes], None],
                 stream_factory=None, rate: int = 16000, early: EarlyEnd | None = None,
                 partials: Partials | None = None) -> None:
        self.vad = vad
        self.early = early
        self.partials = partials
        self._on_start, self._on_utterance = on_start, on_utterance
        if stream_factory is None:
            from .hearing import _default_stream

            stream_factory = _default_stream(rate)
        self._factory = stream_factory
        self._stream = None

    @property
    def running(self) -> bool:
        return self._stream is not None

    gate: WakeGate | None = None
    fast = None  # triple.fastears: hears a verb much sooner, for openings only
    GATE_BYTES = 48000  # 1.5 s: the small model needs the whole name

    def _callback(self, indata, frames, time_info, status) -> None:
        gate = self.gate
        for event in self.vad.feed(bytes(indata)):
            if event[0] == "start":
                if gate is not None:
                    gate.start()
                if self.fast is not None:
                    self.fast.begin()
                self._on_start()
            elif event[0] == "end":
                if self.fast is not None:
                    self.fast.end()
                if self.partials is not None:
                    self.partials.end()
                if gate is not None and not gate.finish():
                    gate.on_ignored()  # not for Triple: the big model never runs on it
                    continue
                self._on_utterance(event[1])
            elif event[0] == "partial":
                if gate is not None:
                    if len(event[1]) >= self.GATE_BYTES:
                        gate.check(event[1])
                    elif not gate.counts_anyway():
                        continue  # too short to tell whether Triple was called
                    if not gate.allows():
                        continue
                if self.partials is not None:
                    self.partials.feed(event[1])
            elif self.early is not None:
                if event[0] == "pause":
                    if gate is not None and not gate.allows():
                        continue
                    if self.partials is not None:
                        self.partials.rest()
                    self.early.pause(event[1], event[2], self.partials.teller() if self.partials is not None else None)
                else:
                    self.early.resume()
        if self.fast is not None:
            self.fast.feed(self.vad.fresh())

    def start(self) -> None:
        if self._stream is None:
            self._stream = self._factory(self._callback)
            self._stream.start()

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()


def make_live_listener(cfg, transcribe: Callable[[bytes], str], on_start: Callable[[], None],
                       on_utterance: Callable[[bytes], None], echo: Callable[[], bool],
                       stream_factory=None) -> LiveListener:
    """The live listener as configured: the end-of-speech pause and, unless off, the early words."""
    vad = EnergyVAD(end_ms=cfg.live_end_ms, echo=echo, early_ms=cfg.live_early_ms or None,
                    partial_ms=cfg.live_partial_ms or None)
    early = EarlyEnd(transcribe, vad) if vad.early_frames else None
    return LiveListener(vad, on_start, on_utterance, stream_factory=stream_factory, early=early)


def tune_partials(listener, transcriber, cfg) -> None:
    """After the model has loaded: on a GPU the words so far are reported more often."""
    vad = getattr(listener, "vad", None)
    if vad is not None and cfg.live_partial_ms and cfg.live_partial_gpu_ms and transcriber.device == "cuda":
        vad.set_partial(cfg.live_partial_gpu_ms)


def capture_utterance(stream_factory, timeout: float, should_stop: Callable[[], bool],
                      vad: EnergyVAD | None = None, max_wait: float = 60.0, early: EarlyEnd | None = None):
    """Open the mic until one utterance ends. Returns its audio, None after `timeout` without speech,
    or "stopped" when should_stop() turns true. Speech that started before the timeout is heard out."""
    import threading
    import time

    vad = vad or EnergyVAD()
    done = threading.Event()
    result: dict = {}

    def callback(indata, frames, time_info, status):
        if done.is_set():
            return
        for event in vad.feed(bytes(indata)):
            if event[0] == "end":
                result["audio"] = event[1]
                done.set()
            elif early is not None and event[0] == "pause":
                early.pause(event[1], event[2])
            elif early is not None and event[0] == "resume":
                early.resume()

    stream = stream_factory(callback)
    stream.start()
    try:
        start = time.monotonic()
        while not done.is_set():
            if should_stop():
                return "stopped"
            now = time.monotonic()
            speaking = vad._speech is not None
            if (now - start > timeout and not speaking) or now - start > max_wait:
                return None
            time.sleep(0.02)
        return result["audio"]
    finally:
        done.set()
        stream.stop()
        stream.close()
