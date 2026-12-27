"""`triple bridge` as it is installed, with a pretend microphone that says Korean sentences for hours."""
import json, os, random, sys, tempfile, threading, time
os.environ["APPDATA"] = tempfile.mkdtemp()
import numpy as np
from triple import hearing
from triple.speech import _edge_synth, decode_mp3
from triple.mictest import SENTENCES
rng, clips = np.random.default_rng(1), []
for voice in ("ko-KR-SunHiNeural", "ko-KR-InJoonNeural"):
    for text in SENTENCES:
        pcm, rate = decode_mp3(_edge_synth(text, voice, "+0%")); x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        x = np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x); clips.append((text, 0.5 * x))
print(json.dumps({"event": "clips", "n": len(clips)}), flush=True)
BEGAN, SPOKEN = time.time(), []
class Mic:
    def __init__(self, callback): self.cb, self.on = callback, False
    def start(self): self.on = True; threading.Thread(target=self.run, daemon=True).start()
    def stop(self): self.on = False
    def close(self): self.on = False
    def run(self):
        size, at, now, quiet = 480, 0, None, 100; t = time.perf_counter()
        while self.on:
            if now is None:
                block = np.zeros(size); quiet -= 1
                if quiet <= 0: text, now = random.choice(clips); at = 0; SPOKEN.append((time.time() - BEGAN, text)); open("spoken.json", "w", encoding="utf-8").write(json.dumps(SPOKEN)) if len(SPOKEN) % 5 == 0 else None
            else:
                block = now[at:at + size]; at += size
                if len(block) < size: block = np.pad(block, (0, size - len(block))); now = None; quiet = random.randrange(150, 500)
            self.cb((block + rng.normal(0, 90, size)).clip(-32768, 32767).astype(np.int16).tobytes(), size, None, None)
            t += size / 16000; time.sleep(max(0, t - time.perf_counter()))
hearing._default_stream = lambda rate: (lambda callback: Mic(callback))
sys.argv = ["triple", "bridge"]
from triple.cli import main
sys.exit(main())
