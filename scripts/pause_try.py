"""Try: how soon after the last sound are the words of the whole sentence there? For one measurement."""
import re, statistics as st, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
from ears_check import SENTENCES, errors
from triple.ahead import pieces
from triple.config import Config
from triple.fastears import make_fast_ears
from triple.hearing import make_transcriber
from triple.live import Partials, make_live_listener, sounds_finished
from triple.speech import _edge_synth, decode_mp3
clips, rng = [], np.random.default_rng(1)
for i, t in enumerate(SENTENCES):
    pcm, rate = decode_mp3(_edge_synth(t, ("ko-KR-SunHiNeural", "ko-KR-InJoonNeural")[i % 2], "+0%")); x = np.frombuffer(pcm, np.int16).astype(np.float32)
    x = np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x) * .5
    loud = np.flatnonzero(np.abs(x) > 500)[-1] / 16000
    x = np.concatenate([np.zeros(8000), x[:int(loud * 16000) + 800], np.zeros(28000)]); x += rng.normal(0, 90, len(x))
    clips.append((t, .5 + loud, x.clip(-32768, 32767).astype(np.int16)))
class W: start = stop = close = lambda s: None
cfg = Config(); tr = make_transcriber(cfg); tr.load(); tr.transcribe(b"\0" * 32000)
def run(name, fast_on, early_ms, only_at_verbs):
    res, cb, runs = [], [], [0]; li = part = None; verbs = [0]; sofar = [b""]
    def quick(a): runs[0] += 1; return tr.quick(a)
    def heard(text):
        n = len(pieces(text))
        if only_at_verbs and n > verbs[0]: verbs[0] = n; real.feed(b"".join(li.vad._speech or []))
    fast = make_fast_ears(cfg, heard) if fast_on else None
    if fast: fast.loader.join(); assert fast._recognizer
    for t, end, x in clips:
        out = []; verbs[0] = 0
        li = make_live_listener(cfg, tr.transcribe, lambda: None, lambda a: out.append((li.early.text_for(a) or tr.transcribe(a), time.perf_counter())), echo=lambda: False, stream_factory=lambda c: cb.append(c) or W())
        li.vad.set_timing(cfg.live_end_ms, early_ms); real = Partials(quick, lambda t: None); li.partials, li.fast = real, fast
        if only_at_verbs: li.vad.set_partial(None)
        li.start(); d = x.tobytes(); t0 = time.perf_counter()
        for k in range(0, len(d), 3200):
            time.sleep(max(0, t0 + (k + 3200) / 32000 - time.perf_counter())); cb[-1](d[k:k + 3200], 1600, None, None)
            if out: break
        time.sleep(.3); res.append((t, out[0][0] if out else "", out[0][1] - t0 - end if out else 9, len(out)))
    w = [errors(a, b) for a, b, *_ in res]; d = [r[2] for r in res]
    print(f"{name}: whole sentence median {st.median(d):.2f} s, mean {st.mean(d):.2f}, slowest {max(d):.2f}; exactly right {sum(e == 0 for e, _ in w)}/{len(w)}, wrong letters {100 * sum(e for e, _ in w) / sum(n for _, n in w):.1f}%; early looks {runs[0]}; delays {[round(v, 2) for v in d]}", flush=True)
run("now (1.5.7)", False, cfg.live_early_ms, False)
run("fast ears", True, cfg.live_early_ms, False)
run("fast ears, Whisper looks at verbs", True, cfg.live_early_ms, True)
run("the same, pause 150", True, 150, True)
