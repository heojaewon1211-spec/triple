"""Does Triple press a button that the user takes back in the same breath ("로그인 눌러 줘, 아니 취소")?

Natural Korean voices (Microsoft's, online) are played to Triple's own ears at their own speed, with a pretend screen
full of buttons: what is pressed while the sentence is still going on is compared with what the whole sentence wants.
No microphone; nothing real is pressed.

    python scripts/changed_mind_check.py [--wait 300,600] [--hold 0,200] [--voices ...]
"""

from __future__ import annotations

import argparse
import statistics
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as Bag

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
BUTTONS = ("로그인", "회원가입", "저장", "다음", "이전", "검색", "설정", "닫기", "새로 만들기", "다운로드", "공유", "더 보기")
# (what is said, the buttons that may be pressed)
SENTENCES = (
    ("로그인 눌러 줘, 아니 취소", ()), ("저장 눌러 줘, 아니 잠깐만", ()), ("다음 누르지 마", ()), ("검색 눌러, 아니야", ()),
    ("로그인 말고 회원가입 눌러 줘", ("회원가입",)), ("설정 눌러 줘, 아니 검색 눌러 줘", ("검색",)), ("다운로드 누르지 말고 공유 눌러 줘", ("공유",)),
    ("이전 누르고, 아니다 취소해 줘", ()), ("새로 만들기 눌러 줄래, 아니 하지 마", ()), ("공유 눌러 줘, 아 잠깐 취소", ()),
    ("로그인 눌러 줘", ("로그인",)), ("다음 눌러 줘", ("다음",)), ("더 보기 눌러 줘", ("더 보기",)),
    ("저장 누르고 닫기 눌러 줘", ("저장", "닫기")), ("검색 누르고 기다려 줘", ("검색",)), ("회원가입 버튼 눌러 줘", ("회원가입",)))


def pretend(cfg, pressed: list):
    from triple.direct import DirectTools

    def press(name, wait_s=0.0):
        pressed.append((name, time.perf_counter()))
        return f"pressed '{name}'"

    els = [Bag(name=n, kind="Button", rect=(0, 40 * i, 90, 40 * i + 30), center=(45, 40 * i + 15), hidden=False)
           for i, n in enumerate(BUTTONS)]
    nothing = lambda *a, **k: None  # noqa: E731
    direct = Bag(cfg=cfg, is_live=lambda: True, mode=lambda: "drive", settle=nothing, press_element=press, _window_id=lambda: 1,
                 apps=Bag(find=nothing), uia=Bag(elements_in_foreground=lambda **k: els), _PRESSABLE=DirectTools._PRESSABLE,
                 _really_one=lambda found: found, _stopped=lambda: False, move=nothing,
                 rt=Bag(guard=Bag(reset=nothing), overlay=Bag(box=nothing), screen=Bag(geometry=Bag(to_shot=lambda x, y: (x, y)))))
    return Bag(direct=direct, is_an_answer=lambda name: False)


def main() -> int:
    import numpy as np

    from triple.ahead import _TURNS, Ahead
    from triple.config import Config
    from triple.hearing import hear_names, make_transcriber
    from triple.live import Partials, make_live_listener
    from triple.speech import _edge_synth, decode_mp3

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wait", default="300", help="spoken_click_confirm_ms to try, with commas")
    ap.add_argument("--hold", default="200", help="spoken_click_hold_ms to try, with commas")
    ap.add_argument("--voices", default="ko-KR-SunHiNeural,ko-KR-InJoonNeural")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    rng, clips = np.random.default_rng(5), []
    for voice in args.voices.split(","):
        for text, wanted in SENTENCES:
            pcm, rate = decode_mp3(_edge_synth(text, voice, "+0%"))
            x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
            x = 0.5 * np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x)
            x = np.concatenate([np.zeros(8000), x, np.zeros(20000)])
            clips.append((text, wanted, (x + rng.normal(0, 90, len(x))).clip(-32768, 32767).astype(np.int16)))
    ears = make_transcriber(Config())
    ears.load()
    ears.transcribe(clips[0][2].tobytes())
    failed = False
    for wait, hold in ((int(w), int(h)) for w in args.wait.split(",") for h in args.hold.split(",")):
        cfg = Config(spoken_click_confirm_ms=wait, spoken_click_hold_ms=hold)
        wrong, later, early, soon, odd = 0, 0, 0, [], []
        for text, wanted, x in clips:
            pressed: list = []
            ahead = Ahead(pretend(cfg, pressed), lambda: cfg)
            ahead.on_names = lambda found: hear_names(ears, found)
            now, feeds, heard, ends = [None], [], {}, []  # heard: the words of each sentence, by its number

            def begin():
                now[0] = ahead.begin()

            def end(audio, now, number):
                got = li.early.text_for(audio) if li.early is not None else None
                heard[number] = got if got is not None else ears.transcribe(audio)
                if now is not None:
                    ahead.finish(now, heard[number])

            def ended(audio):
                ends.append(threading.Thread(target=end, args=(audio, now[0], len(ends))))
                ends[-1].start()

            stream = Bag(start=lambda: None, stop=lambda: None, close=lambda: None)
            li = make_live_listener(cfg, ears.transcribe, begin, ended,
                                    echo=lambda: False, stream_factory=lambda cb: feeds.append(cb) or stream)
            li.partials = Partials(ears.quick, ahead.words)
            li.start()
            data, begun = x.tobytes(), time.perf_counter()
            for k in range(0, len(data) - 3199, 3200):
                time.sleep(max(0.0, begun + (k + 3200) / 32000 - time.perf_counter()))
                feeds[-1](data[k:k + 3200], 1600, None, None)
            until = time.perf_counter() + 10
            while not ends and time.perf_counter() < until:
                time.sleep(0.05)
            for t in ends:  # every sentence, not only the first: they are told apart below
                t.join(20)
            li.stop()
            said = [heard.get(i, "") for i in range(len(ends))]
            names = [n for n, _ in pressed]
            bad = [n for n in names if n not in wanted]
            # "눌러 줘." and a pause: that sentence was over and rightly done; "아니 취소" came as the next one. Only when
            # the ears really made two sentences of it, and the one with the button has nothing that takes it back.
            with_it = [i for i, t in enumerate(said) if any(b.replace(" ", "") in t.replace(" ", "") for b in bad)]
            after_a_pause = bool(bad) and bool(with_it) and with_it[0] < len(said) - 1 \
                and not any(_TURNS.search(said[i]) for i in with_it[:1])
            later += len(bad) if after_a_pause else 0
            wrong += 0 if after_a_pause else len(bad)
            early += bool(names) and not bad
            soon += [t - begun for _, t in pressed[:1] if not bad]
            if bad:
                odd.append(f"{'after a pause' if after_a_pause else 'WRONG'}: {text}: pressed {names}; heard: {' | '.join(said)}")
        right = sum(bool(w) for _, w, _ in clips)
        print(f"wait {wait} ms, hold {hold} ms: pressed wrongly {wrong} times in {len(clips)} sentences, taken back too late after a pause {later} times; pressed while speaking in {early} of "
              f"{right} that want a button" + (f", {statistics.median(soon):.2f} s after the start" if soon else ""), flush=True)
        for line in odd:
            print("    " + line)
        failed |= wrong > 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
