"""내 마이크 시험: the user reads twenty sentences, and sees how soon and how right Triple hears them on this PC.
Nothing is done with the words. Only the numbers are kept (mic-test.json in the app folder)."""

from __future__ import annotations

import array
import re
import statistics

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


def quiet_at_the_end(audio: bytes, rate: int = 16000) -> float:
    """Seconds after the last word that are in the sound: the user has waited that long already."""
    samples = array.array("h")
    samples.frombytes(audio[:len(audio) - len(audio) % 2])
    size = rate // 50
    loud = [sum(abs(s) for s in samples[i:i + size]) / size for i in range(0, len(samples) - size + 1, size)]
    if not loud:
        return 0.0
    speech = max(loud) * 0.08
    last = max(i for i, v in enumerate(loud) if v >= speech)
    return (len(loud) - 1 - last) * size / rate


class MicTest:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    @property
    def wanted(self) -> str | None:
        return SENTENCES[len(self.rows)] if len(self.rows) < len(SENTENCES) else None

    def heard(self, got: str, seconds: float) -> dict | None:
        want = self.wanted
        if want is None:
            return None
        wrong, letters = errors(want, got)
        self.rows.append({"want": want, "got": got, "right": wrong == 0, "wrong": min(wrong, letters), "letters": letters,
                          "seconds": round(seconds, 2)})
        return self.rows[-1]

    def again(self) -> None:
        if self.rows:
            self.rows.pop()

    def result(self) -> dict:
        n = len(self.rows)
        return {"said": n, "right": sum(r["right"] for r in self.rows),
                "letters": round(100 * (1 - sum(r["wrong"] for r in self.rows) / max(1, sum(r["letters"] for r in self.rows))), 1),
                "seconds": round(statistics.median(r["seconds"] for r in self.rows), 2) if n else None}
