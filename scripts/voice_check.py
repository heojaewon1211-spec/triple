"""End-to-end check of Triple's ears with recorded speech, no microphone needed.

Each WAV file goes through the same pipeline as live listening in the Triple pane (`triple bridge`):
the voice detector, the early words during the pause, the words so far (sites opened mid-sentence),
local Whisper, the wake word, stop words and the follow-up rules. Nothing is clicked, typed or sent to
Claude; sites are "opened" into a list, not a browser.

    .\\.venv\\Scripts\\python scripts\\voice_check.py call.wav stop.wav
    .\\.venv\\Scripts\\python scripts\\voice_check.py --mode dry *.wav
    .\\.venv\\Scripts\\python scripts\\voice_check.py --expect "메모장 열어줘" call.wav

Record with Windows' Voice Recorder or any app, then convert to 16 kHz mono 16-bit, e.g.
`ffmpeg -i in.m4a -ac 1 -ar 16000 -sample_fmt s16 call.wav`. Leave about a second of quiet at each end.
"""

from __future__ import annotations

import argparse
import array
import random
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

from triple.bridge import Bridge
from triple.config import load_config
from triple.hearing import make_transcriber
from triple.live import Partials, make_live_listener, make_wake_gate
from triple.runtime import write_mode
from triple.speech import SpeechQueue

RATE = 16000
BLOCK = RATE // 10 * 2  # 100 ms of 16-bit samples, as the microphone delivers them


class WavStream:
    """Plays a recording into the listener as a microphone stream would, in real time."""

    def __init__(self, pcm: bytes, callback, speed: float = 1.0) -> None:
        self.pcm, self.callback, self.speed = pcm, callback, speed
        self.done = threading.Event()

    def start(self) -> None:
        def pump() -> None:
            for i in range(0, len(self.pcm), BLOCK):
                self.callback(self.pcm[i:i + BLOCK], BLOCK // 2, None, None)
                time.sleep(0.1 / self.speed)
            self.done.set()

        threading.Thread(target=pump, daemon=True).start()

    def stop(self) -> None:
        pass

    def close(self) -> None:
        pass


def read_wav(path: str, noise: int) -> bytes:
    with wave.open(path) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise SystemExit(f"{path}: need 16 kHz mono 16-bit (ffmpeg -i in -ac 1 -ar 16000 -sample_fmt s16 out.wav)")
        pcm = w.readframes(w.getnframes())
    if not noise:
        return pcm
    s = array.array("h")
    s.frombytes(pcm)  # a little room noise: digital silence is not what a microphone hears
    return array.array("h", [max(-32768, min(32767, v + random.randint(-noise, noise))) for v in s]).tobytes()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wavs", nargs="+")
    ap.add_argument("--mode", default="drive", choices=["dry", "drive", "guide", "background"],
                    help="the pane's mode while listening (drive: only '트리플, ...' counts; default)")
    ap.add_argument("--expect", action="append", default=[],
                    help="a request that must be heard (once per file, in order); exit 1 when it is not")
    ap.add_argument("--talk", action="store_true", help="the live talk of Triple's window: no name needed")
    ap.add_argument("--speed", type=float, default=2.0, help="playback speed (1 = real time)")
    ap.add_argument("--noise", type=int, default=60, help="room noise added to the recording (0 for none)")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    cfg = load_config(Path(args.config) if args.config else None)
    transcriber = make_transcriber(cfg)
    started = time.perf_counter()
    transcriber.load()
    print(f"Whisper {cfg.voice_model} ({cfg.voice_language}) ready on {transcriber.device} "
          f"in {time.perf_counter() - started:.1f}s")
    plain = transcriber.transcribe

    def timed(audio: bytes) -> str:
        t = time.perf_counter()
        text = plain(audio)
        big_runs.append(1)
        print(f"    words  {len(audio) / 2 / RATE:4.2f}s of speech -> {text!r}  ({time.perf_counter() - t:.2f}s)")
        return text

    transcriber.transcribe = timed
    mode_path = Path(tempfile.mkdtemp()) / "mode.json"
    write_mode(args.mode, mode_path)
    failures = 0
    gate_holder: list = []
    skipped: list = []
    big_runs: list = []
    for index, path in enumerate(args.wavs):
        events: list[dict] = []
        said: list[str] = []
        opened: list[str] = []
        current: dict = {}

        class Voice:
            def say(self, text, should_stop):
                said.append(text)
                return "done"

        def factory(callback):
            current["stream"] = WavStream(current["pcm"], callback, args.speed)
            return current["stream"]

        def listener(on_start, on_utterance):
            return make_live_listener(cfg, transcriber.transcribe, on_start, on_utterance,
                                      echo=lambda: False, stream_factory=factory)

        bridge = Bridge(cfg, events.append, transcriber, SpeechQueue(Voice()), listener,
                        mode_path=mode_path, opener=opened.append)
        if cfg.live_partial_ms and cfg.shortcuts:
            bridge.listener.partials = Partials(transcriber.transcribe, bridge.on_partial_text)
        if gate_holder:
            gate = gate_holder[0]
        else:
            gate = make_wake_gate(cfg, lambda: False, lambda: None)
            if gate is not None:
                gate.ready.wait(300)
                print(f"wake check: {cfg.wake_gate_model} model ready")
            gate_holder.append(gate)
        if gate is not None:
            gate.counts_anyway = bridge.uncalled_counts_now
            gate.on_ignored = lambda: (skipped.append(1), bridge._back())
        bridge.listener.gate = gate
        current["pcm"] = read_wav(path, args.noise)
        print(f"\n{Path(path).name}")
        bridge.command("talk on" if args.talk else "live on")
        current["stream"].done.wait()
        time.sleep(1.0)  # the end-of-speech pause and the last transcription
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and events and events[-1].get("state") == "transcribing":
            time.sleep(0.1)
        time.sleep(0.5)
        bridge.command("talk off" if args.talk else "live off")
        heard = [e["text"] for e in events if e.get("event") == "heard"]
        for e in events:
            if e.get("event") == "heard":
                print(f"  → Claude gets: {e['text']!r}")
            elif e.get("event") == "opened":
                print(f"  → site opened mid-sentence: {e['name']}{' (dry run)' if e['dry'] else ''}")
            elif e.get("event") == "stop":
                print("  → stop (as Esc Esc)")
            elif e.get("event") == "error":
                print(f"  ! {e['message']}")
        for s in said:
            print(f"  → Triple says: {s!r}")
        if not (heard or said or any(e.get("event") in ("stop", "opened") for e in events)):
            print("  → ignored (not addressed to Triple)")
        if index < len(args.expect):
            want = args.expect[index].strip(" .")
            ok = any(h.strip(" .") == want for h in heard)
            failures += not ok
            print(f"  {'PASS' if ok else 'FAIL'}  expected {want!r}")
    print(f"\nbig model runs: {len(big_runs)}; utterances skipped by the wake check: {len(skipped)}")
    if args.expect:
        print(f"\n{len(args.expect[:len(args.wavs)]) - failures}/{len(args.expect[:len(args.wavs)])} expected requests heard")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
