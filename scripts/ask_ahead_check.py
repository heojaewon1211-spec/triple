"""How soon are the words known? For asking Claude before the last transcription is ready (1.7.0).

Natural Korean voices (Microsoft's, online) are played to Triple's own ears at their own speed. For each sentence: how long after
its last sound the final words are there, and whether the words heard while it was spoken were the same already, and how much
sooner. Nothing is done with them.

    python scripts/ask_ahead_check.py [--voices ...]
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as Bag

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
SENTENCES = (
    "다운로드 폴더에 있는 사진들 날짜별로 정리해 줘", "이 화면에서 제일 싼 상품 찾아서 눌러 줘", "내일 오후 세 시에 회의 일정 추가해 줘",
    "방금 온 메일 읽고 답장 초안 써 줘", "이 표에서 합계가 제일 큰 줄 색칠해 줘", "발표 자료 두 번째 장 제목 바꿔 줘",
    "지금 화면에 뭐가 보이는지 알려 줘", "이 신청서에 내 이름이랑 전화번호 적어 줘", "어제 만든 보고서 어디 있는지 찾아 줘",
    "장바구니에서 두 번째 물건만 빼 줘")


def main() -> int:
    import numpy as np

    from triple.config import Config
    from triple.hearing import make_transcriber
    from triple.live import Partials, make_live_listener
    from triple.speech import _edge_synth, decode_mp3

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voices", default="ko-KR-SunHiNeural,ko-KR-InJoonNeural")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    rng, cfg = np.random.default_rng(5), Config()
    ears = make_transcriber(cfg)
    ears.load()

    def squash(text: str) -> str:
        return re.sub(r"\W", "", text)

    late, sooner, same, rows = [], [], 0, 0
    for voice in args.voices.split(","):
        for text in SENTENCES:
            pcm, rate = decode_mp3(_edge_synth(text, voice, "+0%"))
            x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
            x = 0.5 * np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x)
            loud = np.nonzero(np.abs(x) > 300)[0]
            x = x[: loud[-1] + 1]
            last_sound = (8000 + len(x)) / 16000
            x = np.concatenate([np.zeros(8000), x, np.zeros(28000)])
            data = (x + rng.normal(0, 90, len(x))).clip(-32768, 32767).astype(np.int16).tobytes()
            feeds, heard, final, over = [], [], [], threading.Event()

            def end(audio):
                got = li.early.text_for(audio) if li.early is not None else None
                final.append((time.perf_counter(), got if got is not None else ears.transcribe(audio)))
                over.set()

            stream = Bag(start=lambda: None, stop=lambda: None, close=lambda: None)
            li = make_live_listener(cfg, ears.transcribe, lambda: None, lambda a: threading.Thread(target=end, args=(a,)).start(),
                                    echo=lambda: False, stream_factory=lambda cb: feeds.append(cb) or stream)
            li.partials = Partials(ears.quick, lambda t: heard.append((time.perf_counter(), t)))
            li.start()
            begun = time.perf_counter()
            for k in range(0, len(data) - 3199, 3200):
                time.sleep(max(0.0, begun + (k + 3200) / 32000 - time.perf_counter()))
                feeds[-1](data[k:k + 3200], 1600, None, None)
            over.wait(15)
            li.stop()
            if not final:
                print(f"    nothing heard: {text}")
                continue
            rows += 1
            at, words = final[0]
            late.append(at - begun - last_sound)
            before = [t for t, w in heard if t < at and squash(w) == squash(words)]
            if before:
                same += 1
                sooner.append(at - before[0])
            else:
                shown = [w for t, w in heard if t < at]
                print(f"    not the same: {words} | {shown[-1] if shown else '-'}")
    print(f"the words are there {statistics.median(late):.2f} s after the last sound; heard the same before in {same} of {rows}"
          + (f", {statistics.median(sooner):.2f} s sooner" if sooner else ""), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
