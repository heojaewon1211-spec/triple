"""Words that are heard wrongly again and again, put right once by the user ("그럼" -> "크롬"). On this PC only
(%APPDATA%\\triple\\misheard.json).

A wrong word is often an everyday one: "그럼" stays "그럼" unless what follows is what followed when it was put right, or
a word that opens or presses something.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json
from .memory import looks_secret

MOST = 200
_AFTER = r"(?:에서|에게|한테|에다가?|으로|로|에|을|를|이랑|랑|이|가|은|는|의|도|만|하고|과|와|야|아)"
_EVERYDAY = {"그럼", "그런", "그냥", "그래", "그리고", "그거", "이거", "저거", "그게", "이게", "여기", "거기", "저기", "이제", "지금", "다시",
             "한번", "오늘", "내일", "어제", "하나", "우리", "나는", "내가", "이런", "저런", "이번", "다음", "먼저", "빨리", "아까", "모두",
             "전부", "조금", "많이", "정말", "진짜", "제발", "어디", "무엇", "누가", "언제", "이름", "사람", "시간", "사진", "소리", "화면"}
# What decides whether anything is done at all is never taught.
_DECIDES = re.compile(r"아니|말고|마$|마세요|지\s?마|취소|멈춰|그만|잠깐|안\s?돼|정지|스톱|않")
_DOES = re.compile(r"^(?:들어\s?[가간]|열|연\b|켜|켠|실행|띄|접속|이동|누르|눌러|클릭|선택|검색|닫)")


def _path() -> Path:
    return default_config_path().with_name("misheard.json")


_kept: tuple[tuple, list[dict]] = ((), [])


def known() -> list[dict]:
    """[{"heard", "means", "then": [the words that followed]}]; read again only when the file is another one."""
    global _kept
    path = _path()
    try:
        s = path.stat()
        mark = (str(path), s.st_mtime_ns, s.st_size)
    except OSError:
        return []
    if _kept[0] != mark:
        rows = read_json(path, [])
        _kept = mark, [r for r in rows if isinstance(r, dict) and r.get("heard") and r.get("means")] if isinstance(rows, list) else []
    return _kept[1]


def _sound(text: str) -> str:
    return unicodedata.normalize("NFD", re.sub(r"\W", "", text))


def alike(a: str, b: str) -> bool:
    """Could one have been heard as the other? Else the user changed their mind."""
    a, b = _sound(a), _sound(b)
    return bool(a and b) and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.5


def _bare(a: str, b: str) -> tuple[str, str]:
    """Without the same ending on both: "김민쑤에게", "김민수에게"."""
    m = re.fullmatch(rf"(.{{2,}}?)({_AFTER})", a)
    if m and b.endswith(m.group(2)) and len(b) - len(m.group(2)) >= 2:
        return m.group(1), b[:-len(m.group(2))]
    return a, b


def differences(heard: str, meant: str) -> list[dict]:
    a, b = (re.sub(r"[.,!?~…\"']", " ", t).split() for t in (heard, meant))
    out = []
    for op, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "replace" or j - i > 3 or m - k > 3:
            continue
        pairs = list(zip(a[i:j], b[k:m])) if j - i == m - k else [(" ".join(a[i:j]), " ".join(b[k:m]))]
        for n, (x, y) in enumerate(pairs):
            x, y = _bare(x, y)
            after = a[i + n + 1] if len(pairs) > 1 and i + n + 1 < len(a) else a[j] if j < len(a) else ""
            if x != y and alike(x, y) and not _DECIDES.search(x) and not _DECIDES.search(y) and not looks_secret(x + " " + y):
                out.append({"heard": x, "means": y, "then": [after] if after else []})
    return out


def _keep(new: list[dict]) -> None:
    path = _path()
    with locked(path):
        rows = read_json(path, [])
        rows = rows if isinstance(rows, list) else []
        for n in new:
            old = next((r for r in rows if r.get("heard") == n["heard"]), None)
            same = old is not None and old.get("means") == n["means"]
            rows = [r for r in rows if r is not old and r.get("heard") != n["means"]]  # nor back again
            rows.append({**n, "then": list(dict.fromkeys([*(old.get("then", []) if same else []), *n["then"]]))[-10:]})
        write_json(path, rows[-MOST:], None)


def learn(heard: str, meant: str) -> list[dict]:
    """From a whole sentence and what it should have been."""
    new = differences(heard, meant)
    if new:
        _keep(new)
    return new


def teach(heard: str, means: str) -> None:
    """One word, as the user wrote it down."""
    heard, means = " ".join(heard.split()), " ".join(means.split())
    if len(re.sub(r"\W", "", heard)) < 2 or not means or heard == means or max(len(heard), len(means)) > 40:
        raise ValueError("들린 말은 두 글자 이상, 맞는 말은 다르게 적어 주세요.")
    if _DECIDES.search(heard) or _DECIDES.search(means):
        raise ValueError("멈춤이나 취소를 뜻하는 말은 바꿀 수 없어요.")
    _keep([{"heard": heard, "means": means, "then": []}])


def forget(heard: str) -> None:
    path = _path()
    with locked(path):
        write_json(path, [r for r in read_json(path, []) if r.get("heard") != heard], None)


def put_right(text: str) -> str:
    for r in known():
        if r["heard"] not in text:
            continue
        everyday, then = r["heard"] in _EVERYDAY, r.get("then", [])

        def right(m: re.Match, r=r) -> str:
            follows = m.string[m.end():].lstrip(" ,.")
            fits = not everyday or _DOES.match(follows) or any(follows.startswith(t[:2]) for t in then if t)
            return r["means"] + (m.group(1) or "") if fits else m.group(0)

        text = re.sub(rf"(?<![가-힣A-Za-z0-9]){re.escape(r['heard'])}({_AFTER})?(?![가-힣A-Za-z0-9])", right, text)
    return text


def meant_words(most: int = 12) -> list[str]:
    """For Whisper's prompt: what was meant, the newest first."""
    good = [r["means"] for r in reversed(known()) if 2 <= len(r["means"]) <= 12]
    return list(dict.fromkeys(good))[:most]
