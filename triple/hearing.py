"""Hearing the user for `triple voice`: hold-to-talk hotkey, microphone recording, local speech-to-text.

Everything runs on this computer. Recording keeps 16 kHz mono 16-bit PCM as bytes, so only the
optional `voice` extra (sounddevice, faster-whisper, numpy) is needed, and only when this is used.
"""

from __future__ import annotations

import array
import math
import re
import threading
import time
from typing import Callable

STOP_WORDS = {"멈춰", "멈춰줘", "그만", "그만해", "중지", "정지", "스톱", "stop"}

_MODIFIERS = {"ctrl", "shift", "alt", "super"}
# Windows virtual-key codes for the low-level keyboard filter.
_VK = {0x20: "space", 0x10: "shift", 0xA0: "shift", 0xA1: "shift", 0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",
       0x12: "alt", 0xA4: "alt", 0xA5: "alt", 0x5B: "super", 0x5C: "super", 0x0D: "enter", 0x09: "tab"}
_VK.update({vk: chr(vk).lower() for vk in list(range(0x30, 0x3A)) + list(range(0x41, 0x5B))})
_VK.update({0x70 + i: f"f{i + 1}" for i in range(24)})

_ALIASES = {"control": "ctrl", "cmd": "super", "win": "super", "windows": "super", "escape": "esc",
            "return": "enter", "option": "alt", "alt_gr": "alt"}


def is_stop(text: str) -> bool:
    """True when the whole utterance is a stop word, like "멈춰!"; "멈춰 있는 창 닫아줘" is a request."""
    return re.sub(r"[\s.,!?~。…]+", "", text).lower() in STOP_WORDS


def _key_name(name: str) -> str:
    name = name.strip().lower().strip("<>")
    for side in ("_l", "_r"):
        if name.endswith(side) and len(name) > 2:
            name = name[: -len(side)]
    return _ALIASES.get(name, name)


class HoldHotkey:
    """Calls on_press when every key of `combo` is held, and on_release when any of them is let go."""

    def __init__(self, combo: str, on_press: Callable[[], None], on_release: Callable[[], None]) -> None:
        self.keys = {_key_name(k) for k in combo.split("+") if k.strip()}
        self._on_press, self._on_release = on_press, on_release
        self._down: set[str] = set()
        self._active = False
        self._listener = None

    def key_down(self, name: str) -> None:
        self._down.add(_key_name(name))
        if not self._active and self.keys <= self._down:
            self._active = True
            self._on_press()

    def key_up(self, name: str) -> None:
        key = _key_name(name)
        self._down.discard(key)
        if self._active and key in self.keys:
            self._active = False
            self._on_release()

    def should_suppress(self, name: str, down: bool) -> bool:
        """Whether a key event belongs to the hold and should not reach the app in front.

        Only the combo's non-modifier key is kept back (no stray spaces typed while talking); modifiers
        always pass, so the system never sees a stuck Ctrl or Shift.
        """
        key = _key_name(name)
        if key not in self.keys or key in _MODIFIERS:
            return False
        if not down:
            return self._active
        return (self.keys - {key}) <= self._down

    def _win32_filter(self, msg, data) -> bool:
        if data.flags & 0x10:  # LLKHF_INJECTED: Triple's own typing
            return True
        name = _VK.get(data.vkCode)
        down = msg in (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
        if name and self.should_suppress(name, down):
            (self.key_down if down else self.key_up)(name)
            self._listener.suppress_event()
        return True

    def start(self) -> None:
        import sys

        from pynput import keyboard

        def name_of(key) -> str | None:
            if isinstance(key, keyboard.Key):
                return key.name
            return getattr(key, "char", None)

        def handler(fn):
            def on_event(key, *rest):
                if rest and rest[0]:  # injected by a program (Triple itself), not the user
                    return
                name = name_of(key)
                if name:
                    fn(name)
            return on_event

        extra = {"win32_event_filter": self._win32_filter} if sys.platform == "win32" else {}
        self._listener = keyboard.Listener(on_press=handler(self.key_down), on_release=handler(self.key_up), **extra)
        self._listener.daemon = True
        self._listener.start()

    def close(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None


def _default_stream(rate: int):
    def factory(callback):
        import sounddevice

        return sounddevice.RawInputStream(samplerate=rate, channels=1, dtype="int16",
                                          blocksize=rate // 10, callback=callback)
    return factory


class Recorder:
    """Records the microphone while the hotkey is held. `level` (0..1) follows the voice for the overlay.

    With keep_open the stream stays open between presses and the last `pre_ms` before the key are kept, so
    the first syllable is never lost to the time it takes to open a microphone.
    """

    def __init__(self, rate: int = 16000, stream_factory=None, keep_open: bool = False, pre_ms: int = 300) -> None:
        self.rate = rate
        self._factory = stream_factory or _default_stream(rate)
        self._stream = None
        self._chunks: list[bytes] = []
        self._ring = bytearray()
        self._ring_max = rate * 2 * pre_ms // 1000
        self._collecting = False
        self._keep_open = keep_open
        self._lock = threading.Lock()
        self._open_lock = threading.Lock()
        self.level = 0.0

    def _callback(self, indata, frames, time_info, status) -> None:
        data = bytes(indata)
        samples = array.array("h")
        samples.frombytes(data[: len(data) - len(data) % 2])
        if samples:
            self.level = min(1.0, math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768)
        with self._lock:
            if self._collecting:
                self._chunks.append(data)
            elif self._keep_open:
                self._ring += data
                del self._ring[: max(0, len(self._ring) - self._ring_max)]

    def open(self) -> None:
        with self._open_lock:  # a press while the stream is still opening must not open a second one
            if self._stream is None:
                stream = self._factory(self._callback)
                stream.start()
                self._stream = stream

    def start(self) -> None:
        with self._lock:
            self._chunks = [bytes(self._ring)] if self._keep_open else []
            self._ring = bytearray()
            self._collecting = True
        self.level = 0.0
        try:
            self.open()
        except Exception:
            with self._lock:
                self._collecting, self._chunks = False, []
            raise

    def stop(self) -> tuple[bytes, float]:
        with self._lock:
            self._collecting = False
            audio, self._chunks = b"".join(self._chunks), []
        if not self._keep_open:
            self.close()
        self.level = 0.0
        return audio, len(audio) / 2 / self.rate

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()


def _pcm_to_float(audio: bytes):
    import numpy

    return numpy.frombuffer(audio, dtype=numpy.int16).astype(numpy.float32) / 32768.0


def whisper_device(cuda_devices: int) -> tuple[str, str]:
    """The GPU when there is one (several times faster), else int8 on the CPU."""
    return ("cuda", "float16") if cuda_devices > 0 else ("cpu", "int8")


# "틀어줘" at the end of a request is often written "틀어져": the most common mistake of all (seven of eleven).
_ASKED = re.compile(r"(?<=[어아해여려러켜겨춰꿔워내])져(?=(?:요)?[\s.,!?~…]*$)")

# "눌러 줘" once in fourteen times as "물러 줘".
_PRESS = re.compile(r"(?<![가-힣])물러(?=\s?(?:줘|주세요)(?:요)?[\s.,!?~…]*$)")
MOST_NAMES = 60


def names_to_hear(elements) -> list[str]:
    """What on the screen may be said in "... 눌러 줘": short names of what can be pressed and is in sight."""
    from .direct import DirectTools
    from .memory import looks_secret

    out = []
    for e in elements:
        name = " ".join(e.name.split())
        if e.kind in DirectTools._PRESSABLE and not e.hidden and 2 <= len(name) <= 12 and re.fullmatch(r"[가-힣]+(?: [가-힣]+){0,2}", name) \
                and not looks_secret(name):
            out.append(name)
    return list(dict.fromkeys(out))[:MOST_NAMES]


def hear_names(transcriber, elements) -> None:
    if transcriber is not None:
        transcriber.names = names_to_hear(elements)


# Phrases Whisper invents on noise or silence (subtitle credits of its training videos).
HALLUCINATIONS = ("시청해 주셔서 감사합니다", "시청해주셔서 감사합니다", "구독과 좋아요", "구독 좋아요",
                  "다음 영상에서 만나요", "자막 제공", "자막 by", "thank you for watching", "thanks for watching")


def _cpu_whisper(name: str):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="cpu", compute_type="int8")


def _whisper(name: str):
    from faster_whisper import WhisperModel

    try:
        import ctranslate2

        cuda = ctranslate2.get_cuda_device_count()
    except Exception:  # noqa: BLE001 - no CUDA build or driver
        cuda = 0
    device, compute = whisper_device(cuda)
    if device == "cpu":
        return _cpu_whisper(name)
    try:
        model = WhisperModel(name, device=device, compute_type=compute)
        import numpy

        # CUDA libraries load lazily: run once now so a missing cuBLAS/cuDNN shows up here, not later.
        list(model.transcribe(numpy.zeros(8000, dtype=numpy.float32), beam_size=1)[0])
        return model
    except Exception:  # noqa: BLE001 - no usable CUDA: the CPU it is
        return _cpu_whisper(name)


class Transcriber:
    """Local Whisper (faster-whisper). The model loads on first use; `small` is about 460 MB once."""

    def __init__(self, model: str = "small", language: str = "ko", factory=_whisper, to_audio=_pcm_to_float,
                 cpu_factory=_cpu_whisper, prompt: str | None = None, window_s: float = 30.0) -> None:
        self.window_s = window_s
        self.model_name, self.language = model, language
        self.prompt = prompt  # Triple's words, so Whisper writes "트리플" and app names right more often
        self.put_right: Callable[[str], str] = lambda text: text  # what the user corrected before
        self.names: list[str] = []  # what can be pressed on the screen now (set at the start of a sentence)
        self._factory, self._to_audio, self._cpu_factory = factory, to_audio, cpu_factory
        self._on_cpu = False
        self._window = 30.0
        self._model = None
        self._lock = threading.Lock()
        self._busy = threading.Lock()  # one transcription at a time: the early guess and the final one
        self.took = 0.0  # seconds, the last one

    def load(self) -> None:
        with self._lock:
            if self._model is None:
                self._model = self._factory(self.model_name)

    @property
    def device(self) -> str:
        """"cuda" when the model runs on the GPU, else "cpu" (also before it is loaded)."""
        if self._on_cpu:
            return "cpu"
        return str(getattr(getattr(self._model, "model", None), "device", "cpu"))

    ROOM_S = 2.5  # quiet after the last word: with 1 s of it Whisper went on talking by itself (8.5% wrong, once for 42 s)

    def transcribe(self, audio: bytes, window_s: float | None = None) -> str:
        """Whisper pads whatever it hears to 30 s and works on all of it; with a shorter window it is done sooner.
        Forty requests by two natural voices on a four core Windows PC (scripts/ears_check.py): 30 s took 2.78 s with 2.8%
        of the letters wrong, 10 s took 0.94 s with 3.3%. Later, with 90 requests: 10 s took 0.74 s with 1.9%, 7 s took 0.57 s with 2.1%."""
        self.load()
        with self._busy:
            self._window = max(window_s or self.window_s, len(audio) / 32000 + self.ROOM_S)
            began = time.monotonic()
            try:
                return self._transcribe(audio)
            finally:
                self.took = time.monotonic() - began

    def quick(self, audio: bytes) -> str:
        """The words so far."""
        text = self.transcribe(audio, min(self.window_s, 10.0))
        letters = sum(c.isalnum() for c in text)
        return "" if letters > 4 + 10 * len(audio) / 32000 else text  # more than anyone can say in that time: invented

    def _transcribe(self, audio: bytes) -> str:
        try:
            segments = self._run(audio)
        except Exception:  # noqa: BLE001 - e.g. a CUDA library that fails only now
            if self._on_cpu:
                raise
            with self._lock:
                self._model, self._on_cpu = self._cpu_factory(self.model_name), True
            segments = self._run(audio)
        text = " ".join(seg.text.strip() for seg in segments if self._real(seg))
        plain = text.replace(" ", "").lower()
        if any(h.replace(" ", "").lower() in plain for h in HALLUCINATIONS) and len(plain) < 40:
            return ""
        return self.put_right(_PRESS.sub("눌러", _ASKED.sub("줘", text)))

    def _run(self, audio: bytes) -> list:
        # beam 1 and no timestamps or carried-over context: one short utterance, as fast as possible.
        # Whisper's own VAD stays on: it turns coughs, typing and music into nothing, not invented words.
        self._shorten()
        segments, _info = self._model.transcribe(self._to_audio(audio), language=self.language, beam_size=1,
                                                 vad_filter=True, without_timestamps=True,
                                                 condition_on_previous_text=False, initial_prompt=self._told())
        return list(segments)

    def _told(self) -> str | None:
        """Triple's words and the names on the screen: with them 26 of 28 button names were written right, 15 without."""
        names = [n for n in self.names if self.prompt and n not in self.prompt]
        return f"{self.prompt[:-1]}, {', '.join(names)}." if names else self.prompt

    def _shorten(self) -> None:
        model, encode = self._model, getattr(self._model, "encode", None)
        if encode is None or getattr(encode, "_shortened", False):
            return

        def shorter(features):
            frames = int(self._window * 100)  # 10 ms each; the rest is only padding
            return encode(features[..., :frames] if frames < features.shape[-1] else features)

        shorter._shortened = True
        model.encode = shorter

    @staticmethod
    def _real(seg) -> bool:
        if not seg.text.strip():
            return False
        no_speech = getattr(seg, "no_speech_prob", 0.0) or 0.0
        logprob = getattr(seg, "avg_logprob", 0.0) or 0.0
        return not (no_speech > 0.6 and logprob < -1.0)


# The words Triple hears most. Measured on spoken Korean commands (scripts/voice_check.py, 0.2.0): with this
# prompt "트리플" was recognised in 12 of 14 requests instead of 9, request errors fell from 58% to 27%, and
# noise, silence and talk not meant for Triple still gave no call (Whisper's own voice filter stays on).
_VOCABULARY = ("메모장", "계산기", "탐색기", "설정", "크롬", "엣지", "카카오톡", "스크롤", "새 탭", "복사",
               "붙여넣기", "되돌리기", "새로고침")


_NOT_A_NAME = re.compile(r"(?:줘|줘요|주세요|해|하기|(?:열|적|하|쓰|누르|켜|보내|내리|올리)고|[어아해러여켜려]서|좀|까지|부터|다시|전부|모두|오늘|내일|지금)$")


def learned_words(most: int = 12) -> list[str]:
    """The short names in the user's own learned tasks ("장보기", "주간보고"), the newest first: words, not sentences,
    so that a noise does not turn into one of the tasks."""
    from .learn import Skills
    from .memory import looks_secret

    try:
        said = [str(s.get("said") or s["name"]) for s in reversed(Skills().all())]
    except Exception:  # noqa: BLE001 - nothing learned that can be read
        return []
    words = [re.sub(r"(?:에서|에다가?|으로|에|로|을|를)$", "", w) for text in said if not looks_secret(text) for w in text.split()]
    good = [w for w in words if 2 <= len(w) <= 8 and re.fullmatch(r"[가-힣A-Za-z]+", w) and not _NOT_A_NAME.search(w)]
    return list(dict.fromkeys(good))[:most]


def voice_prompt(cfg) -> str | None:
    """Whisper's initial prompt: an example call and the names Triple knows, your [shortcuts] included."""
    if not getattr(cfg, "voice_hint", True) or not str(cfg.voice_language).lower().startswith("ko"):
        return None
    from .assistant import name
    from .misheard import meant_words

    names = list(dict.fromkeys([*getattr(cfg, "shortcuts", {}), *meant_words(), *learned_words(), *_VOCABULARY]))
    return f"{name()}, 메모장 열어줘. " + ", ".join(names) + "."


def make_transcriber(cfg) -> "Transcriber":
    """The Transcriber as configured: model, language and Triple's words."""
    from .misheard import put_right

    made = Transcriber(cfg.voice_model, cfg.voice_language, prompt=voice_prompt(cfg),
                       window_s=cfg.voice_window_s)
    made.put_right = put_right
    return made


_MODEL_MB = {"tiny": 75, "base": 145, "small": 460, "medium": 1500, "large-v3": 3100, "turbo": 1600}


def model_cached(name: str) -> bool:
    """Is this Whisper model already on this PC (no download needed)?"""
    try:
        from faster_whisper.utils import download_model

        download_model(name, local_files_only=True)
        return True
    except Exception:  # noqa: BLE001 - not cached, or faster-whisper missing: loading will tell
        return False


def load_with_notice(transcriber, notify: Callable[[str], None], cached: Callable[[], bool] | None = None) -> None:
    """Load the model; the first time, say that it is being downloaded (it takes a minute or two)."""
    name = getattr(transcriber, "model_name", "small")
    first = not (cached or (lambda: model_cached(name)))()
    if first:
        size = _MODEL_MB.get(name)
        notify(f"음성 모델을 처음 받는 중이에요 ({f'약 {size}MB, ' if size else ''}처음 한 번만, 1~2분)…")
    try:
        transcriber.load()
    except Exception as exc:
        notify(f"음성 모델을 받지 못했어요: {exc}")
        raise
    if first:
        notify("음성 모델 준비됐어요.")
