"""Try: how long after the verb is spoken does Triple know it, now and with a streaming model? Natural voices, played at
their own speed. For one measurement, not a part of the product."""
import asyncio, re, statistics as st, sys, threading, time, urllib.request
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from triple.ahead import pieces
from triple.config import Config
from triple.hearing import make_transcriber
from triple.live import Partials, make_live_listener
from triple.speech import decode_mp3
S = [("메모장 열고, 장보기 목록 적어 줘", "메모장"), ("크롬 들어가서 이메일 확인해 줘", "크롬"), ("유튜브 열어서 음악 틀어 줘", "유튜브"),
     ("계산기 켜고 삼십 곱하기 칠 해 줘", "계산기"), ("네이버 들어가서 오늘 날씨 찾아 줘", "네이버"), ("엑셀 켜고 합계 넣어 줘", "엑셀"),
     ("카카오톡 열어서 엄마한테 늦는다고 적어 줘", "카카오톡"), ("설정 열고 다크 모드로 바꿔 줘", "설정"), ("이메일 들어가서 안 읽은 메일 보여 줘", "이메일"),
     ("위키백과 들어가서 세종대왕 찾아 줘", "위키백과"), ("파워포인트 열고 새 발표 자료 만들어 줘", "파워포인트"), ("메모장 열어 줘", "메모장"),
     ("유튜브 켜 줘", "유튜브"), ("크롬 켜 줘", "크롬"),
     ("어제 메모장에 적은 거 기억나", None), ("크롬 열지 말고 엣지로 찾아 줘", None), ("오늘 저녁에 뭐 먹을까", None),
     ("아까 유튜브에서 본 영상 재밌더라", None), ("그 가게 몇 시에 여는지 알려 줘", None), ("문 열고 들어가서 앉아 있어", None)]
NAMES = sorted({n for _, n in S if n} | {"엣지", "구글", "지도", "캘린더", "번역", "깃허브", "워드", "인스타그램", "넷플릭스", "다운로드", "그림판", "트리플"})
VERBS = "열고 열어 줘 열어서 들어가서 켜 줘 켜고 눌러 줘".replace(" 줘", "~줘").split()
D = Path("zipf"); D.mkdir(exist_ok=True)
U = "https://huggingface.co/k2-fsa/sherpa-onnx-streaming-zipformer-korean-2024-06-16/resolve/main/"
F = {k: f"{k}-epoch-99-avg-1.int8.onnx" for k in ("encoder", "decoder", "joiner")}
for f in [*F.values(), "tokens.txt", "bpe.model"]:
    for i in range(5):
        try:
            if not (D / f).exists(): urllib.request.urlretrieve(U + f, D / f)
            break
        except Exception as e: print(f, e); time.sleep(8)
import sentencepiece, sherpa_onnx
sp = sentencepiece.SentencePieceProcessor(model_file=str(D / "bpe.model"))
(D / "bpe.vocab").write_text("".join(f"{sp.id_to_piece(i)}\t{sp.get_score(i)}\n" for i in range(sp.get_piece_size())), encoding="utf-8")
(D / "hot.txt").write_text("\n".join([f"{n} {v.replace('~', '')}" for n in NAMES for v in VERBS] + NAMES) + "\n", encoding="utf-8")
def rec(hot):
    kw = dict(modeling_unit="bpe", bpe_vocab=str(D / "bpe.vocab"), hotwords_file=str(D / "hot.txt"), hotwords_score=hot, decoding_method="modified_beam_search") if hot else {}
    return sherpa_onnx.OnlineRecognizer.from_transducer(tokens=str(D / "tokens.txt"), num_threads=1, **{k: str(D / v) for k, v in F.items()}, **kw)
def voice(text, name):
    import edge_tts
    async def go():
        a, w = b"", []
        async for c in edge_tts.Communicate(text, name, boundary="WordBoundary").stream():
            if c["type"] == "audio": a += c["data"]
            elif c["type"] == "WordBoundary": w.append((c["text"], c["offset"] / 1e7, (c["offset"] + c["duration"]) / 1e7))
        return a, w
    a, w = asyncio.run(go()); pcm, rate = decode_mp3(a); x = np.frombuffer(pcm, np.int16).astype(np.float32)
    return 0.5 * np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x), w
def opened(text):
    for p in pieces(text):
        if p.kind == "open":
            n = re.sub(r"\s", "", re.sub(r"(으로|로|에|을|를)$", "", p.what))
            n = n[3:] if n.startswith("트리플") else n
            if n in {re.sub(r"\s", "", y) for y in NAMES}: return n
    return None
rng = np.random.default_rng(3); clips = []
for v in ("ko-KR-SunHiNeural", "ko-KR-InJoonNeural", "ko-KR-HyunsuMultilingualNeural"):
    for t, n in S:
        try: x, w = voice(t, v)
        except Exception as e: print(v, t, e); continue
        x = np.concatenate([np.zeros(8000), x, np.zeros(16000)]); x += rng.normal(0, 90, len(x))
        end = .5 + (w[1][2] if n and len(w) > 1 else 0)
        clips.append((v[6:11], t, n, end, x.clip(-32768, 32767).astype(np.int16)))
print(len(clips), "clips; words", w[:3])
def show(name, res):
    ok = [d for d in res if d[2] is not None and d[3] == d[2]]; bad = [d for d in res if d[3] and d[3] != d[2]]
    d = [x[4] for x in ok]
    print(f"\n{name}: known {len(ok)}/{sum(x[2] is not None for x in res)}, wrong {len(bad)}; after the verb median {st.median(d):.2f} s, slowest {max(d):.2f}, in half a second {sum(x <= .5 for x in d)}")
    for x in res:
        if x[3] != x[2]: print("   ", x)
for hot in (0, 1.5, 2.5):
    r, res, cpu, sound = rec(hot), [], 0, 0
    for v, t, n, end, x in clips:
        s = r.create_stream(); got = at = None; g = ""
        for k in range(0, len(x), 1600):
            c = time.perf_counter(); s.accept_waveform(16000, x[k:k + 1600].astype(np.float32) / 32768)
            while r.is_ready(s): r.decode_stream(s)
            c = time.perf_counter() - c; cpu += c; g = r.get_result(s)
            if got is None and (got := opened(g)): at = round((k + 1600) / 16000 + c - end, 2)
        sound += len(x) / 16000; res.append((v, t, n, got, at, g))
    show(f"streaming, names {hot}", res); print(f"cpu {cpu / sound:.3f} of one core")
cfg = Config(); tr = make_transcriber(cfg); tr.load(); tr.transcribe(b"\0" * 32000); res = []
for v, t, n, end, x in clips:
    if v != "SunHi": continue
    got, t0, cb, last = [], [0.0], [], [""]
    class M:
        start = stop = close = lambda s: None
    def words(text):
        last[0] = text
        if not got and (o := opened(text)): got.append((o, round(time.perf_counter() - t0[0] - end, 2)))
    li = make_live_listener(cfg, tr.transcribe, lambda: None, lambda a: words(li.early.text_for(a) or tr.transcribe(a)), echo=lambda: False, stream_factory=lambda c: cb.append(c) or M())
    li.partials = Partials(tr.quick, words); li.start(); d = x.tobytes(); t0[0] = time.perf_counter()
    for k in range(0, len(d), 3200):
        time.sleep(max(0, t0[0] + (k + 3200) / 32000 - time.perf_counter())); threading.Thread(target=cb[0], args=(d[k:k + 3200], 1600, None, None)).run()
    time.sleep(1.5); res.append((v, t, n, *(got[0] if got else (None, None)), last[0]))
show("now (Whisper)", res)
