"""Ears that write while the word is being said.

Whisper reads the whole sentence again for every look at it, so an early look comes over a second after the verb. A small
streaming model (sherpa-onnx with k2-fsa's Korean zipformer, Apache-2.0) knows it about 0.4 s after the verb, but it also
misses more names. So it is only used to open sooner what it heard as an exactly known name with a verb; Whisper goes on
beside it, and at the end of the sentence Whisper's words decide what stands (triple.ahead).
"""

from __future__ import annotations

import os
import queue
import re
import shutil
import struct
import sys
import threading
from pathlib import Path
from typing import Callable, Iterable

REPO = "k2-fsa/sherpa-onnx-streaming-zipformer-korean-2024-06-16"
REVISION = "84fd200583460a3adb7f68b8dd6a740359a775ff"
_PARTS = {k: f"{k}-epoch-99-avg-1.int8.onnx" for k in ("encoder", "decoder", "joiner")}
_FILES = [*_PARTS.values(), "tokens.txt", "bpe.model"]
SIZE_MB = 133
_VERBS = ("열고", "열어줘", "열어서", "들어가서", "켜줘", "켜고")
MAX_NAMES = 150
RATE = 16000


def _model_files(local: bool) -> dict[str, Path]:
    from huggingface_hub import hf_hub_download

    return {f: Path(hf_hub_download(REPO, f, revision=REVISION, local_files_only=local)) for f in _FILES}


def _varint(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        b = data[at]
        value, shift, at = value | (b & 127) << shift, shift + 7, at + 1
        if b < 128:
            return value, at


def _fields(data: bytes):
    """(number, value) of each field of a protobuf message."""
    at = 0
    while at < len(data):
        key, at = _varint(data, at)
        kind = key & 7
        if kind == 0:
            value, at = _varint(data, at)
        else:
            if kind == 2:
                size, at = _varint(data, at)
            elif kind in (1, 5):
                size = 8 if kind == 1 else 4
            else:
                raise ValueError("not a sentencepiece model")
            value, at = data[at:at + size], at + size
        yield key >> 3, value


def bpe_vocab(model: bytes) -> str:
    """The pieces and scores in a sentencepiece model, as sherpa-onnx wants them for the names."""
    lines = []
    for number, piece in _fields(model):
        if number == 1:
            parts = dict(_fields(piece))
            score = struct.unpack("<f", parts[2])[0] if 2 in parts else 0.0
            lines.append(f"{parts[1].decode('utf-8')}\t{score}\n")
    return "".join(lines)


def _hotwords(names: Iterable[str]) -> str:
    """Korean names only: the model has no other letters. Each with the verbs that open it."""
    good = [n for n in dict.fromkeys(str(x).strip() for x in names) if re.fullmatch(r"[가-힣]+(?: [가-힣]+)*", n)][:MAX_NAMES]
    return "\n".join([f"{n} {v}" for n in good for v in _VERBS] + good + ["트리플"]) + "\n"


def _short(path: Path) -> str:
    """The old 8.3 name of a file, which has no Korean letters in it; the same path where Windows keeps none."""
    import ctypes

    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024)
    return buf.value if 0 < n < 1024 else str(path)


def openable(paths: Iterable[Path], short: Callable[[Path], str] = _short, shared: Path | None = None) -> list[str]:
    """The same files by names sherpa-onnx can open. On Windows it reads no letters but English ones, and a file it cannot
    open ends the whole process: with a Korean user name nothing was heard at all (1.5.8)."""
    paths = list(paths)
    if all(str(p).isascii() for p in paths):
        return [str(p) for p in paths]
    names = [short(p) for p in paths]
    if all(n.isascii() for n in names):
        return names
    shared = shared or Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Triple" / "ears"
    if not str(shared).isascii():
        raise OSError("no folder without Korean letters for the faster ears")
    shared.mkdir(parents=True, exist_ok=True)
    out = []
    for p in paths:
        to = shared / p.name
        if p.suffix != ".onnx" or not to.exists() or to.stat().st_size != p.stat().st_size:
            shutil.copyfile(p, to)
        out.append(str(to))
    return out


def make_recognizer(names: Iterable[str], folder: Path, files: Callable[[bool], dict] = _model_files):
    import sherpa_onnx

    got = files(False)
    folder.mkdir(parents=True, exist_ok=True)
    vocab, words = folder / "ears-vocab.txt", folder / "ears-names.txt"
    vocab.write_text(bpe_vocab(got["bpe.model"].read_bytes()), encoding="utf-8")
    words.write_text(_hotwords(names), encoding="utf-8")
    files_now = [got["tokens.txt"], vocab, words, *(got[v] for v in _PARTS.values())]
    tokens, vocab_at, words_at, *parts = openable(files_now) if sys.platform == "win32" else map(str, files_now)
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=tokens, num_threads=1, **dict(zip(_PARTS, parts)), modeling_unit="bpe",
        bpe_vocab=vocab_at, hotwords_file=words_at, hotwords_score=1.5, decoding_method="modified_beam_search")


class FastEars:
    """Gets the sound of a sentence as it comes, on the audio thread; writes on its own thread."""

    MAX_BEHIND = 50  # blocks: a PC that cannot keep up lets this sentence go, Whisper has it anyway

    def __init__(self, on_text: Callable[[str], None]) -> None:
        self._on_text = on_text
        self._recognizer = None
        self._queue: queue.Queue = queue.Queue()
        self._sentence = 0
        self._skip = False

    def use(self, recognizer) -> None:
        self._recognizer = recognizer
        threading.Thread(target=self._work, name="triple-fast-ears", daemon=True).start()

    def begin(self) -> None:
        self._sentence += 1
        self._skip = False

    def feed(self, pcm: bytes) -> None:
        if self._recognizer is None or self._skip or not pcm:
            return
        if self._queue.qsize() > self.MAX_BEHIND:
            self._skip = True
            return
        self._queue.put((self._sentence, pcm))

    def end(self) -> None:
        self._sentence += 1

    def _work(self) -> None:
        import numpy

        current, stream, told = -1, None, ""
        while True:
            sentence, pcm = self._queue.get()
            if sentence != self._sentence:
                continue  # that sentence is over
            try:
                if sentence != current:
                    current, stream, told = sentence, self._recognizer.create_stream(), ""
                stream.accept_waveform(RATE, numpy.frombuffer(pcm, numpy.int16).astype(numpy.float32) / 32768)
                while self._recognizer.is_ready(stream):
                    self._recognizer.decode_stream(stream)
                text = str(self._recognizer.get_result(stream)).strip()
                if text and text != told and sentence == self._sentence:
                    told = text
                    self._on_text(text)
            except Exception:  # noqa: BLE001 - a preview is never worth an error
                pass


def known_names(cfg) -> list[str]:
    """What can be opened by name: the user's sites, everyday programs, folders and what Start shows."""
    from .apps import ALIASES, Apps

    try:
        apps = Apps()
        apps.load()
        installed = [shown for shown, _ in (apps._names or {}).values()]
    except Exception:  # noqa: BLE001 - the everyday names still work
        installed = []
    return [*cfg.shortcuts, *ALIASES, "다운로드", "바탕화면", "문서", *installed]


def make_fast_ears(cfg, on_text: Callable[[str], None], notify: Callable[[str], None] = lambda text: None,
                   recognizer=make_recognizer, files=_model_files) -> FastEars | None:
    """None when turned off, not Korean, or not installed. The model loads in the background; until then, and when it
    cannot be had, everything is as without it."""
    from importlib.util import find_spec

    from .config import default_config_path

    if not (getattr(cfg, "fast_ears", True) and cfg.early_actions and cfg.live_partial_ms) \
            or not str(cfg.voice_language).lower().startswith("ko"):
        return None
    if recognizer is make_recognizer and find_spec("sherpa_onnx") is None:
        return None
    ears = FastEars(on_text)

    def load() -> None:
        try:
            files(True)
            first = False
        except Exception:  # noqa: BLE001 - not on this PC yet
            first = True
        try:
            if first:
                notify(f"더 빨리 알아듣는 모델을 처음 받는 중이에요 (약 {SIZE_MB}MB, 처음 한 번만)…")
            ears.use(recognizer(known_names(cfg), default_config_path().parent))
            if first:
                notify("이제 더 빨리 알아들어요.")
        except Exception as exc:  # noqa: BLE001 - offline, or a PC it does not run on
            if first:
                notify(f"더 빨리 알아듣는 모델을 받지 못했어요. 전처럼 들어요: {type(exc).__name__}")

    ears.loader = threading.Thread(target=load, name="triple-fast-ears-model", daemon=True)
    ears.loader.start()
    return ears
