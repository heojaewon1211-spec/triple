"""How fast and how right Triple's ears are, by how much sound Whisper is given at a time (30 s is its own way).

Speaks Korean requests with Microsoft's natural voices (so: online, `pip install -e ".[voice,edge]"`), adds a little room
noise, and transcribes each with every window. No microphone, nothing is done with the words.

    python scripts/ears_check.py [--windows 30,20,15,10] [--voices ko-KR-SunHiNeural,ko-KR-InJoonNeural]
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
import time

SENTENCES = ("트리플 메모장 열어줘", "트리플 크롬 들어가서 이메일 확인해줘", "트리플 유튜브에서 음악 틀어줘", "트리플 새 탭 열어줘",
             "트리플 스크롤 내려줘", "트리플 로그인 버튼 눌러줘", "트리플 다운로드 폴더 열어줘", "트리플 소리 30으로 줄여줘",
             "크롬 들어가서 이메일에 들어간 후 안 읽은 메일 보여줘", "설정 열고 다크 모드로 바꿔줘", "아니 취소해줘", "다음 단계 눌러줘",
             "카카오톡 열어서 엄마한테 늦는다고 적어줘", "엑셀 켜고 합계 넣어줘", "창 최소화해줘", "네이버에서 오늘 날씨 검색해줘",
             "저장하고 닫아줘", "멈춰", "맨 아래로 내려줘", "문서 폴더에서 보고서 찾아줘")


def errors(want: str, got: str) -> tuple[int, int]:
    """Wrong letters (spaces and marks do not count), and how many there are."""
    a, b = (re.sub(r"\W", "", t.replace("삼십", "30")) for t in (want, got))
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        before, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (x != y))
    return row[-1], len(a)


def main() -> int:
    import numpy as np

    from triple.config import Config
    from triple.hearing import make_transcriber
    from triple.live import wake
    from triple.speech import _edge_synth, decode_mp3

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--windows", default="30,20,15,10")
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
        for line in odd:
            print("    " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
