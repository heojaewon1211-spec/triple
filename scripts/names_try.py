"""Try: do the names on the screen, told to Whisper, make it write button names right? For one measurement."""
import re, statistics, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
from ears_check import errors
from triple.config import Config
from triple.hearing import make_transcriber
from triple.speech import _edge_synth, decode_mp3
WIKI = "대문|사용자 토론|계정 만들기|로그인|문서|토론|읽기|편집|역사 보기|도구|찾기|최근 바뀜|임의 문서로|도움말|기부 안내|주시하기".split("|")
MAIL = "편지쓰기|받은편지함|별표편지함|다시 알림 항목|보낸편지함|임시보관함|더보기|장보기|주간 보고|라벨 추가|모두 읽음 표시|환경설정|답장|전달|보관 처리|스팸 신고".split("|")
SAY = [(n + " 눌러 줘", WIKI) for n in ("역사 보기", "계정 만들기", "임의 문서로", "최근 바뀜", "편집", "주시하기", "토론")] + \
      [(n + " 눌러 줘", MAIL) for n in ("장보기", "별표편지함", "임시보관함", "라벨 추가", "주간 보고", "보낸편지함", "답장")]
OTHER = [(t, s) for t, s in zip(("메모장 열고 우유 사기라고 적어 줘", "오늘 날씨 어때", "유튜브 들어가서 음악 틀어 줘", "스크롤 내려 줘", "아니 취소해 줘",
         "엄마한테 늦는다고 보내 줘", "이 글 요약해 줘", "다운로드 폴더 열어 줘"), [WIKI, MAIL] * 4)]
rng, clips = np.random.default_rng(1), []
for v in ("ko-KR-SunHiNeural", "ko-KR-InJoonNeural"):
    for text, screen in SAY + OTHER:
        pcm, rate = decode_mp3(_edge_synth(text, v, "+0%")); x = np.frombuffer(pcm, np.int16).astype(np.float32)
        x = np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x); x = .5 * x + rng.normal(0, 90, len(x))
        clips.append((text, screen, x.clip(-32768, 32767).astype(np.int16).tobytes()))
noise = [(rng.normal(0, a, 32000)).clip(-32768, 32767).astype(np.int16).tobytes() for a in (60, 300, 900, 2500)]
ears = make_transcriber(Config()); ears.load(); ears.transcribe(clips[0][2]); base = ears.prompt
MORE = "홈|알림|설정|프로필|내 정보|고객 센터|공지사항|이벤트|장바구니|주문 내역|배송 조회|인기 상품|검색|메뉴|카테고리|전체 보기|파일|보기|삽입|서식|다운로드|공유|즐겨찾기|닫기|새로 만들기|정렬|사진|동영상|링크 복사|인쇄".split("|")
def crowd(s, n, first):
    r = np.random.default_rng(len(s[0])); a = [*s, *(WIKI if s is MAIL else MAIL), *MORE][:n]; r.shuffle(a); return ", ".join(a)
for name, make in (("words + 30 names", lambda s: base[:-1] + ", " + crowd(s, 30, 0) + "."), ("words + 60 names", lambda s: base[:-1] + ", " + crowd(s, 60, 0) + "."),
                   ("60 names", lambda s: "트리플, 메모장 열어줘. " + crowd(s, 60, 0) + "."), ("30 names", lambda s: "트리플, 메모장 열어줘. " + crowd(s, 30, 0) + ".")):
    for part, sort in ((SAY, "buttons"), (OTHER, "other")):
        texts = {t for t, _ in part}; wrong = right = n = 0; took, odd = [], []
        for t, s, pcm in clips:
            if t not in texts: continue
            ears.prompt = make(s); b = time.perf_counter(); got = ears.transcribe(pcm); took.append(time.perf_counter() - b)
            e, k = errors(t, got); wrong += e; n += k; right += e == 0
            if e: odd.append(f"{t} -> {got}")
        print(f"{name}, {sort}: exactly right {right}/{len(took)}, wrong letters {100 * wrong / n:.1f}%, median {statistics.median(took):.2f} s"); [print("   ", o) for o in odd]
    ears.prompt = make(WIKI); print("  noise ->", [ears.transcribe(x) for x in noise])
