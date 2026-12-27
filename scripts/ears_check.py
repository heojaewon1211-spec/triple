"""How fast and how right Triple's ears are, by how much sound Whisper is given at a time (30 s is its own way).

Speaks Korean requests with Microsoft's natural voices (so: online, `pip install -e ".[voice,edge]"`), adds a little room
noise, and transcribes each with every window. No microphone, nothing is done with the words.

    python scripts/ears_check.py [--windows 10,7] [--voices ko-KR-SunHiNeural,ko-KR-InJoonNeural]
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time

def main() -> int:
    import numpy as np

    from triple.config import Config
    from triple.hearing import make_transcriber
    from triple.live import wake
    from triple.mictest import SENTENCES, errors
    from triple.speech import _edge_synth, decode_mp3

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--windows", default="10,7")
    ap.add_argument("--voices", default="ko-KR-SunHiNeural,ko-KR-InJoonNeural")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    rng, clips = np.random.default_rng(1), []
    for voice in args.voices.split(","):
        for text in SENTENCES:
            pcm, rate = decode_mp3(_edge_synth(text, voice, "+0%"))
            x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
            x = np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x)
            x = 0.5 * x + rng.normal(0, 90, len(x))
            clips.append((text, x.clip(-32768, 32767).astype(np.int16).tobytes()))
    # Longer ones: two requests in one breath.
    clips += [(f"{a[0]} {b[0]}", a[1] + b[1]) for a, b in zip(clips[:20:2], clips[1:20:2])]
    ears = make_transcriber(Config())
    ears.load()
    ears.transcribe(clips[0][1])
    for window in (float(w) for w in args.windows.split(",")):
        wrong = letters = called = calls = whole = 0
        took, odd = [], []
        for text, pcm in clips:
            begun = time.perf_counter()
            got = ears.transcribe(pcm, window)
            took.append(time.perf_counter() - begun)
            e, n = errors(text, got)
            wrong, letters, whole = wrong + e, letters + n, whole + (e == 0)
            if text.startswith("트리플"):
                calls, called = calls + 1, called + (wake(got) is not None)
            if e:
                odd.append(f"{text} -> {got}")
        print(f"{window:g} s: median {statistics.median(took):.2f} s, slowest {max(took):.2f} s; wrong letters "
              f"{100 * wrong / letters:.1f}%; exactly right {whole}/{len(clips)}; called {called}/{calls}", flush=True)
        n = len(clips) - 10
        print(f"    of these the ten long ones ({min(len(c[1]) for c in clips[n:]) / 32000:.1f} to {max(len(c[1]) for c in clips[n:]) / 32000:.1f} s): "
              f"median {statistics.median(took[n:]):.2f} s, slowest {max(took[n:]):.2f} s", flush=True)
        for line in odd:
            print("    " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
