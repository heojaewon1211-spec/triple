"""Is "캡컷" CapCut, "에브리띵" Everything, "라인" LINE? By how they sound, so that no list of programs is needed.

Both are written down as their consonants in a few classes (K T P S N M R); vowels, h, w and an r that is not spoken
are left out. Two names sound alike when these are the same, they begin alike and have about as many syllables.
Pure text, well under a millisecond.
"""

from __future__ import annotations

import re
from functools import lru_cache
from itertools import product

_FIRST = "KKNTTRMPPSS-SSSKTP-"  # ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ
_LAST = ["", "K", "K", "K", "N", "N", "N", "T", "R", "K", "M", "P", "R", "R", "P", "R", "M", "P", "P", "T", "T", "N", "T", "T", "K", "T", "P", "T"]
_LETTERS = {**dict.fromkeys("gkq", "K"), **dict.fromkeys("dt", "T"), **dict.fromkeys("bpfv", "P"), **dict.fromkeys("szj", "S"), "l": "R", "r": "R", "m": "M", "n": "N", "x": "KS", "c": "K"}
_SPELLED = dict(zip("abcdefghijklmnopqrstuvwxyz", "에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 제트".split()))
_VOWELS = "AEAEOEOEOAEEOUOEIU-II"  # ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ
_MAY_BE = {"a": "AEOI", "e": "EIO", "i": "IAO", "o": "OAU", "u": "UOA", "y": "IA"}
_BEFORE_I = re.compile(r"[eiy]")


def _hangul(word: str) -> tuple[str, str, bool, bool] | None:
    """(its consonants, its vowels, does it begin with one, does it end with one)."""
    out, vowels, was, ends = "", "", "", False
    for ch in word:
        if ch.isdigit():
            out, was = out + ch, ch
            continue
        code = ord(ch) - ord("가")
        if not 0 <= code < 11172:
            return None
        first, vowel, last = _FIRST[code // 588], code // 28 % 21, _LAST[code % 28]
        first = first.strip("-")
        out += ("" if first == "R" == was else first) + last  # 텔레: one l between two syllables
        was = last or (first and ".")
        ends = not last and vowel != 18 and not (vowel == 20 and first == "S")
        if ends or last and vowel != 18:  # 스, 치, 지: that vowel is only there to be spoken
            vowels += _VOWELS[vowel]
    return out, vowels, "가" <= word[0] <= "힣" and (ord(word[0]) - ord("가")) // 588 == 11, ends


@lru_cache(maxsize=2048)
def _latin(name: str) -> tuple[frozenset[str], tuple[str, ...], bool, bool]:
    """(the ways its consonants may sound, its vowels as written, does it begin with one, may it end with one)."""
    word = re.sub(r"[^a-z0-9 ]", "", name.casefold().replace("+", " plus").replace("#", " sharp").replace("&", " and "))
    ways: list[tuple[str, ...]] = []
    vowels: list[str] = []
    ends = False
    for part in word.split():
        spoken = re.sub(r"(?<=[^aeiouy\d])e(?=s?$)", "", part) if len(part) > 3 or part[-1:] == "e" and re.search(r"[aiouy]", part[:-1]) else part
        vowels += re.findall(r"[aeiouy]+", re.sub(r"[ts]ion", "n", spoken))
        ends = bool(re.search(r"(?:[aeiouy]|[aeiouy]re?|w|gh)$", spoken))
        i = 0
        while i < len(part):
            two, three, c, after = part[i:i + 2], part[i:i + 3], part[i], part[i + 1:i + 2]
            if three in ("tch", "sch"):
                ways, i = [*ways, ("S", "SK")], i + 3
            elif part[i:i + 4] in ("tion", "sion"):
                ways, i = [*ways, ("SN",)], i + 4
            elif two == "ch":
                ways, i = [*ways, ("S", "K")], i + 2
            elif two in ("sh", "ph", "th", "gh", "wh"):
                ways, i = [*ways, {"sh": ("S",), "ph": ("P",), "th": ("T", "S"), "gh": ("", "K"), "wh": ("",)}[two]], i + 2
            elif two == "ng":
                ways, i = [*ways, ("N", "NS", "NK") if part[i + 2:i + 3] and part[i + 2] in "aeiouylr" else ("N",)], i + 2
            elif two == "xc" and part[i + 2:i + 3] in tuple("eiy") or two == "gn" and i + 2 == len(part):
                ways, i = [*ways, ("KS",) if c == "x" else ("N",)], i + 2  # excel, design
            elif c == "s" and i and i + 1 == len(part) and len(part) > 3 and part[i - 1] not in "aeious":
                ways, i = [*ways, ("S", "")], i + 1  # after effects: 애프터 이펙트
            elif c == "r" and i and part[i - 1] in "aeiouy" and after == "e" and part[i + 2:i + 3] and part[i + 2] not in "aeiouy":
                ways, i = [*ways, ("R", "")], i + 1  # firefox
            elif c.isdigit():
                ways, i = [*ways, (c,)], i + 1
            elif c == "r" and i and part[i - 1] in "aeiouy" and (not after or after not in "aeiouyr"):
                i += 1  # discord, viber
            elif c == "r" and i and part[i - 1] in "aeiouy" and part[i + 1:] == "e":
                i += 1  # premiere
            elif c in _LETTERS:
                sound = _LETTERS[c]
                soft = bool(after and _BEFORE_I.match(after))
                ways, i = [*ways, ("S",) if c == "c" and soft else ("K", "S") if c == "g" and soft else (sound,)], i + 1
                while i < len(part) and _LETTERS.get(part[i]) == sound and (part[i] == c or c + part[i] in ("ck", "cq")):
                    i += 1  # telegram, dropbox; not "epic games", which are two words
            else:
                i += 1
    many = [w for w in ways if len(w) > 1]
    found = {"".join(p) for p in product(*ways)} if len(many) <= 6 else {"".join(w[0] for w in ways)}
    return frozenset(found), tuple(vowels), word[:1] in tuple("aeiouwyx"), ends


def alike(hangul: str, name: str) -> bool:
    """Does the Korean word sound like this name in Latin letters?"""
    hangul = re.sub(r"\s+", "", hangul).replace("시", "씨") if name.isupper() else re.sub(r"\s+", "", hangul)
    if not re.fullmatch(r"[가-힣0-9]{1,24}", hangul) or not re.search(r"[A-Za-z]", name) or re.search(r"[가-힣]", name):
        return False
    if re.fullmatch(r"[A-Z]{2,5}", name) and hangul == "".join(_SPELLED[c] for c in name.casefold()):
        return True  # OBS: 오비에스
    first, last = _SPELLED.get(name[0].casefold(), " "), _SPELLED.get(name[-1].casefold(), " ")
    if len(name) > 4 and re.match(r"[A-Z][A-Z]", name) and hangul.startswith(first) and _alike(hangul[len(first):], name[1:]):
        return True  # NVIDIA, RStudio
    if len(name) > 4 and re.search(r"[a-z][A-Z]$", name) and hangul.endswith(last) and _alike(hangul[: -len(last)], name[:-1]):
        return True  # IntelliJ
    return _alike(hangul, name)


def _alike(hangul: str, name: str) -> bool:
    if not hangul:
        return False
    heard, vowels, begins, ends = _hangul(hangul) or ("", "", False, False)
    ways, written, begin, end = _latin(name)
    if len(heard) < 2 or heard not in ways or begins != begin or not vowels or not written:
        return False
    if abs(len(vowels) - len(written)) > (0 if len(hangul) == 1 else 2 if len(heard) >= 5 else 1) or ends and not end:
        return False
    return len(heard) > 3 or all(v in "".join(_MAY_BE[c] for c in w) for v, w in ((vowels[0], written[0]), (vowels[-1], written[-1])))
