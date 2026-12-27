"""`triple bridge` as it is, with a voice from a file in place of the microphone and a silent loudspeaker (a CI machine
has neither). Whisper, the reactions and the words are Triple's own. "say <file>" arrives over UDP."""
import os
import socket
import sys
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FILM = Path(os.environ["TRIPLE_FILM"])
LOG = open(FILM / "ears.log", "a", encoding="utf-8", buffering=1)


def note(what: str) -> None:
    LOG.write(f"{time.time():.3f} {what}\n")


from triple import bridge, hearing, overlay, speech  # noqa: E402
from triple.config import load_config  # noqa: E402

overlay._exclude_from_capture = lambda widget_id: None  # the film shows it
SAY: list[tuple[str, bytes]] = []


def listen() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 47156))
    while True:
        name = s.recv(500).decode("utf-8")
        with wave.open(name) as w:
            SAY.append((name, w.readframes(w.getnframes())))


class Voice:
    def __init__(self, callback) -> None:
        self.callback, self.on = callback, False

    def start(self) -> None:
        self.on = True
        note("microphone open")
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        import numpy as np

        rng, now, name, begun, n = np.random.default_rng(2), b"", "", time.perf_counter(), 0
        while self.on:
            if not now and SAY:
                name, now = SAY.pop(0)
                note(f"voice start {Path(name).stem}")
            part, now2 = now[:3200], now[3200:]
            if part and not now2:
                note(f"voice end {Path(name).stem}")
            now = now2
            x = np.frombuffer(part.ljust(3200, b"\0"), dtype=np.int16) + rng.normal(0, 50, 1600)
            n += 1
            time.sleep(max(0.0, begun + n * 0.1 - time.perf_counter()))
            self.callback(x.clip(-32768, 32767).astype(np.int16).tobytes(), 1600, None, None)

    def stop(self) -> None:
        self.on = False

    close = stop


class Quiet:
    """Takes as long as the voice would."""

    def say(self, text, should_stop):
        note(f"answer start {text}")
        end = time.time() + 0.3 + 0.13 * len(text)
        while time.time() < end:
            if should_stop():
                note("answer cut")
                return "stopped"
            time.sleep(0.03)
        note("answer end")
        return "spoken"

    def warm(self): ...

    def set_rate(self, rate): ...

    def prepare(self, text): ...


hearing._default_stream = lambda rate: Voice
speech.make_speaker = lambda *a, **k: Quiet()
threading.Thread(target=listen, daemon=True).start()
sys.exit(bridge.run(load_config()))
