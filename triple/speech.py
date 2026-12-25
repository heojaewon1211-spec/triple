"""Text-to-speech for the `speak` tool: local, no API key, and cut off at once by Esc Esc."""

from __future__ import annotations

import queue
import re
import subprocess
import sys
import threading
import time
from typing import Callable, Protocol

MAX_SPEAK_CHARS = 200

# The text arrives on stdin, so nothing the model writes is ever parsed as PowerShell.
_PS_SCRIPT = (
    "[Console]::InputEncoding = [Text.Encoding]::UTF8; "
    "$t = [Console]::In.ReadToEnd(); "
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'ko-KR' } | Select-Object -First 1; "
    "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
    "$s.Speak($t)"
)


class Speaker(Protocol):
    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        """Speak `text`; returns "spoken", "stopped" or a message saying what went wrong."""


class UnavailableSpeaker:
    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        return "speech is not available on this system"


class WindowsSpeaker:
    """Windows' built-in System.Speech voice, run in a PowerShell process we can kill."""

    def __init__(self, popen=subprocess.Popen) -> None:
        self._popen = popen

    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        text = text.strip()[:MAX_SPEAK_CHARS]
        if not text:
            return "nothing to say: the text is empty"
        extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
        try:
            proc = self._popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra,
            )
        except OSError as exc:
            return f"speech failed: {exc}"
        try:
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
        except OSError:
            pass  # the process already exited; its exit code says why
        while True:
            if should_stop():
                proc.kill()
                return "stopped"
            code = proc.poll()
            if code is not None:
                return "spoken" if code == 0 else f"speech failed (exit {code})"
            time.sleep(0.05)


# One long-lived voice process: no start-up gap between sentences. Lines in, "@done" out per line.
_PS_LOOP = (
    "[Console]::InputEncoding = [Text.Encoding]::UTF8; "
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = __RATE__; "
    "$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'ko-KR' } "
    "| Select-Object -First 1; "
    "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
    "while ($null -ne ($t = [Console]::In.ReadLine())) { if ($t.Trim()) { $s.Speak($t) }; "
    "[Console]::Out.WriteLine('@done'); [Console]::Out.Flush() }"
)


class PersistentSpeaker:
    """Windows System.Speech in one PowerShell process kept open, so sentences follow each other at once.

    Each sentence goes in as one stdin line (never on a command line); a stop kills the process, and the
    next sentence starts a fresh one.
    """

    def __init__(self, popen=subprocess.Popen, rate: int = 1) -> None:
        if not -10 <= int(rate) <= 10:
            raise ValueError("speaking rate must be between -10 and 10")
        self._popen = popen
        self._script = _PS_LOOP.replace("__RATE__", str(int(rate)))
        self._stale = False
        self._proc = None
        self._lines: queue.Queue | None = None
        self._lock = threading.Lock()

    def warm(self) -> None:
        """Start the voice now, so the first word of the next reply comes out at once."""
        with self._lock:
            self._ensure()

    def set_rate(self, rate: int) -> None:
        """A new speaking rate, from the next sentence on (the voice process restarts once)."""
        if not -10 <= int(rate) <= 10:
            raise ValueError("speaking rate must be between -10 and 10")
        with self._lock:
            self._script = _PS_LOOP.replace("__RATE__", str(int(rate)))
            self._stale = True

    def _ensure(self) -> None:
        if self._stale and self._proc is not None:
            try:
                self._proc.kill()
            except OSError:
                pass
            self._proc = None
        self._stale = False
        if self._proc is not None and self._proc.poll() is None:
            return
        extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
        proc = self._popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", self._script],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           text=True, encoding="utf-8", errors="replace", **extra)
        lines: queue.Queue = queue.Queue()

        def pump():
            try:
                for line in proc.stdout:
                    lines.put(line.strip())
            except (OSError, ValueError):
                pass
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()
        self._proc, self._lines = proc, lines

    def _drop(self, proc) -> None:
        with self._lock:
            if self._proc is proc:
                self._proc = None

    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        text = " ".join(text.split())[:MAX_SPEAK_CHARS]
        if not text:
            return "nothing to say: the text is empty"
        with self._lock:
            try:
                self._ensure()
                self._proc.stdin.write(text + "\n")
                self._proc.stdin.flush()
            except OSError as exc:
                self._proc = None
                return f"speech failed: {exc}"
            proc, lines = self._proc, self._lines
        while True:
            if should_stop():
                proc.kill()
                self._drop(proc)
                threading.Thread(target=self.warm, daemon=True).start()  # ready for the next reply
                return "stopped"
            try:
                line = lines.get(timeout=0.05)
            except queue.Empty:
                continue
            if line is None:
                self._drop(proc)
                return "speech failed (the voice process ended)"
            if line == "@done":
                return "spoken"


EDGE_VOICE = "ko-KR-SunHiNeural"


def edge_rate(rate: int) -> str:
    """Windows' speaking rate (-10..10) as an Edge voice rate: each step is about 8% faster or slower."""
    return f"{int(rate) * 8:+d}%"


def _edge_synth(text: str, voice: str, rate: str) -> bytes:
    """MP3 of `text` from Microsoft Edge's online neural voices (the edge-tts package)."""
    import asyncio

    import edge_tts

    async def run() -> bytes:
        out = bytearray()
        async for chunk in edge_tts.Communicate(text, voice, rate=rate, connect_timeout=5,
                                                receive_timeout=15).stream():
            if chunk.get("type") == "audio":
                out += chunk["data"]
        return bytes(out)

    # Its own thread and event loop: the MCP server calls speak from inside a running loop, where
    # asyncio.run would refuse (and every sentence fell back to the Windows voice).
    box: dict = {}

    def worker() -> None:
        try:
            box["audio"] = asyncio.run(run())
        except BaseException as exc:  # noqa: BLE001 - handed to the caller
            box["error"] = exc

    t = threading.Thread(target=worker, name="triple-edge-voice", daemon=True)
    t.start()
    t.join(30)
    if "error" in box:
        raise box["error"]
    audio = box.get("audio", b"")
    if not audio:
        raise RuntimeError("the neural voice sent no audio")
    return audio


def decode_mp3(data: bytes) -> tuple[bytes, int]:
    """MP3 bytes to 16-bit mono PCM, with PyAV (already installed with faster-whisper)."""
    import io

    import av
    import numpy

    rate, resampler, parts = 24000, None, []
    with av.open(io.BytesIO(data)) as container:
        for frame in container.decode(audio=0):
            if resampler is None:  # the rate comes with the frames (the stream's own attribute is deprecated)
                rate = frame.sample_rate
                resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
            for out in resampler.resample(frame):
                parts.append(out.to_ndarray().reshape(-1))
        if resampler is not None:
            for out in resampler.resample(None):
                parts.append(out.to_ndarray().reshape(-1))
    pcm = numpy.concatenate(parts).astype(numpy.int16) if parts else numpy.zeros(0, numpy.int16)
    return pcm.tobytes(), rate


def _play_pcm(pcm: bytes, rate: int, should_stop: Callable[[], bool]) -> str:
    """Play 16-bit mono PCM on the default output, a tenth of a second at a time so a stop is at once."""
    import sounddevice

    step = rate // 10 * 2
    with sounddevice.RawOutputStream(samplerate=rate, channels=1, dtype="int16") as out:
        for i in range(0, len(pcm), step):
            if should_stop():
                out.abort()
                return "stopped"
            out.write(pcm[i:i + step])
    return "spoken"


class EdgeSpeaker:
    """Microsoft Edge's neural Korean voice: far more natural than Windows' own, but each sentence is sent
    to Microsoft to be spoken, so it is used only when chosen (`voice_engine = "edge"`). Offline, or on any
    error, that sentence is spoken by the Windows voice instead."""

    def __init__(self, fallback: Speaker, rate: int = 1, voice: str = EDGE_VOICE, synth=_edge_synth,
                 decode=decode_mp3, play=_play_pcm) -> None:
        self.fallback, self.voice = fallback, voice
        self._rate = edge_rate(rate)
        self._synth, self._decode, self._play = synth, decode, play
        self._lock = threading.Lock()
        self._ahead: dict[str, tuple[threading.Event, dict]] = {}  # sentences fetched before their turn
        self._kept: dict[str, tuple[bytes, int]] = {}  # short phrases said again and again ("네.")

    @staticmethod
    def _key(text: str) -> str:
        return " ".join(text.split())[:MAX_SPEAK_CHARS]

    def prepare(self, text: str) -> None:
        """Start fetching a queued sentence now, so it plays without a gap after the one before."""
        key = self._key(text)
        with self._lock:
            if not key or key in self._kept or key in self._ahead or len(self._ahead) > 8:
                return
            done, box = threading.Event(), {}
            self._ahead[key] = (done, box)

        def fetch() -> None:
            try:
                box["audio"] = self._decode(self._synth(key, self.voice, self._rate))
            except Exception as exc:  # noqa: BLE001 - said by the Windows voice when its turn comes
                box["error"] = exc
            done.set()

        threading.Thread(target=fetch, name="triple-edge-ahead", daemon=True).start()

    def _audio(self, key: str) -> tuple[bytes, int]:
        with self._lock:
            kept = self._kept.get(key)
            ahead = self._ahead.pop(key, None)
        if kept is not None:
            return kept
        if ahead is not None:
            done, box = ahead
            done.wait(30)
            if "audio" not in box:
                raise box.get("error") or RuntimeError("the neural voice did not answer")
            audio = box["audio"]
        else:
            audio = self._decode(self._synth(key, self.voice, self._rate))
        if len(key) <= 12:
            with self._lock:
                if len(self._kept) < 32:
                    self._kept[key] = audio
        return audio

    def warm(self) -> None:
        warm = getattr(self.fallback, "warm", None)
        if warm is not None:
            warm()

    def set_rate(self, rate: int) -> None:
        if not -10 <= int(rate) <= 10:
            raise ValueError("speaking rate must be between -10 and 10")
        with self._lock:
            self._rate = edge_rate(rate)
            self._ahead.clear()
            self._kept.clear()
        set_rate = getattr(self.fallback, "set_rate", None)
        if set_rate is not None:
            set_rate(rate)

    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        text = self._key(text)
        if not text:
            return "nothing to say: the text is empty"
        if should_stop():
            return "stopped"
        try:
            pcm, rate = self._audio(text)
        except Exception:  # noqa: BLE001 - offline, blocked or changed service: the Windows voice says it
            return self.fallback.say(text, should_stop)
        try:
            return self._play(pcm, rate, should_stop)
        except Exception:  # noqa: BLE001 - no output device for this stream: the Windows voice tries
            return self.fallback.say(text, should_stop)


def missing_for_edge() -> list[str]:
    """What the neural voice needs and is not installed. Looked at before any sentence is sent to Microsoft."""
    from importlib.util import find_spec

    return [package for module, package in (("edge_tts", "edge-tts"), ("av", "av"), ("numpy", "numpy"),
                                            ("sounddevice", "sounddevice")) if find_spec(module) is None]


def make_speaker(rate: int = 1, cfg=None) -> Speaker:
    """Windows' own voice, or with `voice_engine = "edge"` the neural voice in front of it."""
    if sys.platform != "win32":
        return UnavailableSpeaker()
    windows = PersistentSpeaker(rate=rate)
    if getattr(cfg, "voice_engine", "windows") == "edge":
        if missing := missing_for_edge():
            print(f"[triple] the neural voice needs {', '.join(missing)}: pip install -e \".[edge]\"; Windows' own voice speaks",
                  file=sys.stderr, flush=True)
            return windows
        return EdgeSpeaker(windows, rate=rate, voice=getattr(cfg, "voice_name", "") or EDGE_VOICE)
    return windows


_BOUNDARY = re.compile(r"[.!?。…]+(?=\s)|\n")


class SentenceSplitter:
    """Cuts streamed text into sentences so speech can start before the whole reply has arrived.

    A mark ends a sentence only once whitespace follows it, so "3." + "14" stays one number.
    """

    def __init__(self) -> None:
        self._buf = ""

    def feed(self, text: str) -> list[str]:
        self._buf += text
        out = []
        while (m := _BOUNDARY.search(self._buf)) is not None:
            piece = self._buf[:m.start()] if m.group() == "\n" else self._buf[:m.end()]
            self._buf = self._buf[m.end():]
            if piece.strip():
                out.append(piece.strip())
        return out

    def flush(self) -> list[str]:
        piece, self._buf = self._buf.strip(), ""
        return [piece] if piece else []


class SpeechQueue:
    """Speaks sentences one after another on its own thread. cut() silences it at once."""

    def __init__(self, speaker: Speaker, should_stop: Callable[[], bool] = lambda: False) -> None:
        self._speaker = speaker
        self._outside_stop = should_stop
        self._q: queue.Queue = queue.Queue()
        self._gen = 0
        self._pending = 0  # queued or being spoken
        self._lock = threading.Lock()
        self._closed = False
        self._thread = threading.Thread(target=self._work, name="triple-speech", daemon=True)
        self._thread.start()

    def say(self, sentence: str) -> None:
        with self._lock:
            self._pending += 1
            self._q.put((self._gen, sentence))
        prepare = getattr(self._speaker, "prepare", None)
        if prepare is not None:  # a voice that fetches audio starts now, not when the sentence's turn comes
            try:
                prepare(sentence)
            except Exception:  # noqa: BLE001 - it is fetched when its turn comes instead
                pass

    def cut(self) -> None:
        with self._lock:
            self._gen += 1
            while True:
                try:
                    item = self._q.get_nowait()
                except queue.Empty:
                    break
                if item is not None:
                    self._pending -= 1

    def idle(self) -> bool:
        with self._lock:
            return self._pending == 0

    def set_rate(self, rate: int) -> None:
        set_rate = getattr(self._speaker, "set_rate", None)
        if set_rate is not None:
            set_rate(rate)

    def close(self) -> None:
        self._closed = True
        self.cut()
        self._q.put(None)  # wakes the worker; not counted as pending

    def _work(self) -> None:
        while True:
            item = self._q.get()
            if item is None or self._closed:
                return
            gen, sentence = item
            try:
                if gen == self._gen:
                    self._speaker.say(sentence, lambda: gen != self._gen or self._outside_stop())
            finally:
                with self._lock:
                    self._pending -= 1
