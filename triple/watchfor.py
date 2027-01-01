""""~하면 해줘": schedules that wait for something instead of a time.

"다운로드 폴더에 PDF가 생기면" watches a folder, "화면에 '완료'가 뜨면" watches the windows on screen. Everything is
looked at on this PC; Claude is asked only once it has happened.
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

from .filelock import read_json, write_json
from .files import resolve

_FILE = re.compile(r"^(.+?)\s*(?:폴더)?에\s*(?:새\s*|새로운\s*)?(.+?)\s*(?:이|가)?\s*(?:생기면|들어오면|추가되면|저장되면|다운로드\s*되면)$")
_COMES = r"(?:뜨면|나오면|보이면|나타나면)$"
_NOUN = r"(?:글자|글씨|글|말|문구|문장|단어|메시지|알림|버튼|창)(?:이|가)?"
_TEXT = re.compile(r"^화면에\s*(?:(?:'(?P<q1>[^']+)'|\"(?P<q2>[^\"]+)\"|[“‘](?P<q3>[^”’]+)[”’])"
                   r"\s*(?:(?:이?라는)?\s*" + _NOUN + r"|이?라고|이|가)?"
                   r"|(?P<bare>[^\"“”‘]+?)\s*(?:이?라는\s*" + _NOUN + r"|이?라고|이|가)?)"
                   r"\s*" + _COMES)
_KINDS = {"파일": ("",), "pdf": (".pdf",), "피디에프": (".pdf",), "사진": (".jpg", ".jpeg", ".png", ".heic", ".webp", ".gif"),
          "그림": (".jpg", ".jpeg", ".png", ".webp", ".gif"), "엑셀": (".xlsx", ".xls", ".xlsm", ".csv"),
          "워드": (".docx", ".doc"), "한글": (".hwp", ".hwpx"), "압축": (".zip", ".7z", ".rar"), "zip": (".zip",),
          "영상": (".mp4", ".mov", ".mkv", ".avi"), "동영상": (".mp4", ".mov", ".mkv", ".avi"), "음악": (".mp3", ".m4a", ".wav", ".flac")}
_UNFINISHED = (".crdownload", ".part", ".partial", ".tmp", ".download")
MAX_RUNS_AN_HOUR = 12


def parse_watch(text: str, home: Path | None = None) -> dict | None:
    """{"kind": "watch", ...} for a sentence that ends in ~면, else None. ValueError when it is not clear."""
    text = " ".join(text.split()).rstrip(".")
    if not text.endswith("면"):
        return None
    m = _TEXT.match(text)
    if m:
        text = next(g for g in m.groups() if g).strip()
        if "'" in (m.group("bare") or ""):
            raise ValueError("기다릴 글자는 하나만 따옴표로 말해 주세요. 예: 화면에 '완료'가 뜨면")
        if len(text) < 2:
            raise ValueError("화면에서 찾을 글자를 두 글자 이상으로 말해 주세요.")
        return {"kind": "watch", "what": "text", "text": text}
    m = _FILE.match(text)
    if m:
        kind = re.sub(r"\s*파일$", "", m.group(2).strip()).strip().casefold() or "파일"
        if kind not in _KINDS:
            raise ValueError(f"'{m.group(2)}'이 어떤 파일인지 모르겠어요. 예: PDF, 사진, 엑셀, 파일")
        folder = resolve(m.group(1), home)
        if not folder.is_dir():
            raise ValueError(f"'{m.group(1)}' 폴더를 찾지 못했어요.")
        return {"kind": "watch", "what": "file", "folder": str(folder), "name": m.group(1).strip(),
                "endings": list(_KINDS[kind]), "said": m.group(2).strip()}
    raise ValueError("무엇을 기다릴지 모르겠어요. 예: '다운로드 폴더에 PDF가 생기면', '화면에 완료가 뜨면'")


def describe_watch(when: dict) -> str:
    return f"화면에 '{when['text']}' 뜨면" if when["what"] == "text" else f"{when['name']}에 새 {when['said']} 생기면"


def _files(when: dict) -> dict[str, tuple[int, float]] | None:
    """None when the folder cannot be read right now: that is not an empty folder."""
    found = {}
    try:
        entries = list(os.scandir(when["folder"]))
        there = {e.name.casefold() for e in entries}
        for e in entries:
            low = e.name.casefold()
            if low + ".part" in there:  # Firefox: an empty file holds the place until the real one is whole
                continue
            if e.is_file() and not low.startswith(("~", ".")) and not low.endswith(_UNFINISHED) \
                    and low.endswith(tuple(when["endings"])):
                st = e.stat()
                found[e.name] = (st.st_size, st.st_mtime)
    except OSError:
        return None
    return found


class FileWatch:
    AT_ONCE = 20
    PATIENCE = 30  # looks: files that come together are done together, but one that grows for ever holds up nothing

    def __init__(self, when: dict) -> None:
        self.when, self.later, self.waited = when, set(), 0
        self.again()

    def again(self) -> None:
        """What is there now is not new (also what the task itself has just made)."""
        now = _files(self.when)
        self.known, self.fresh = None if now is None else set(now), {}

    def after_run(self) -> list[str]:
        """Start afresh; the files that came while the task ran (its own, or the user's: nobody can tell)."""
        now, before = _files(self.when), self.known or set()
        self.known, self.fresh = None if now is None else set(now) - self.later, {}
        return sorted((self.known or set()) - before)

    def look(self) -> str:
        """The new files once they have stopped growing, else ""."""
        now = _files(self.when)
        if now is None:
            return ""
        if self.known is None:
            self.again()
            return ""
        new = {n: v for n, v in now.items() if n not in self.known}
        settled = [n for n, v in new.items() if self.fresh.get(n) == v]
        self.fresh = new
        self.known &= set(now)
        self.waited = self.waited + 1 if settled else 0
        if not settled or (len(settled) < len(new) and self.waited < self.PATIENCE):
            return ""
        batch = sorted(settled)[:self.AT_ONCE]
        self.waited, self.later = 0, set(new) - set(batch)  # the rest is the next run's
        self.known |= set(batch)
        return ", ".join(batch)


class TextWatch:
    """Counts the text: only when there is more of it than before has it come up."""

    def __init__(self, when: dict, texts) -> None:
        self.want, self.texts = re.sub(r"\s+", "", when["text"]).casefold(), texts
        try:
            self.again()
        except RuntimeError:  # it can never look here: said at once
            raise
        except Exception:  # noqa: BLE001 - not now: the first look that works is what it begins with
            self.before = None

    def _count(self) -> int:
        return sum(self.want in re.sub(r"\s+", "", t).casefold() for t in self.texts())

    def again(self) -> None:
        self.before = self._count()

    def look(self) -> str:
        now = self._count()
        came, self.before = self.before is not None and now > self.before, now
        return self.want if came else ""


def screen_texts() -> list[str]:
    from .uia import make_uia

    global _UIA
    if _UIA is None:
        _UIA = make_uia()
    if _UIA is None:
        raise RuntimeError("화면을 지켜보려면 Windows에서 windows 구성요소가 필요해요.")
    return _UIA.texts_on_screen()


_UIA = None


def wait_and_run(sid: int, store, happened, watch=None, pause_s: float = 0.0, sleep=time.sleep, clock=time.monotonic,
                 texts=screen_texts, left=None, only_tells=lambda item: False, state: Path | None = None) -> int:
    """Look until the schedule is gone. `happened(item, what)` does the task. Returns how often it did."""
    item = store.get(sid)
    if item is None:
        return 0
    when, made = item["when"], item.get("made")
    watch = watch or (FileWatch(when) if when["what"] == "file" else TextWatch(when, texts))
    pause_s = pause_s or (2.0 if when["what"] == "file" else 3.0)
    runs: list[float] = []
    done, kept = 0, None

    def keep() -> None:
        """What is known, for the next start: files that come while the PC is off are told, not lost."""
        nonlocal kept
        known = getattr(watch, "known", None)
        if state is None or known is None or known == kept:
            return
        kept = set(known)
        try:
            write_json(state, {"made": made, "known": sorted(known)}, None)
        except (OSError, ValueError):  # ValueError: a file name that is no text
            pass

    if state is not None and getattr(watch, "known", None) is not None:
        before = read_json(state, {})
        if "known" in before and before.get("made") == made and left is not None:
            away = sorted(watch.known - set(before.get("known", [])))
            if away:
                left(item, away, away=True)
    keep()
    while True:
        sleep(pause_s)
        item = store.get(sid)
        if item is None or item.get("made") != made:  # gone, or its number is another schedule's now
            if not store.gone(sid, made):
                continue
            if state is not None and item is None:
                state.unlink(missing_ok=True)
            return done
        runs = [t for t in runs if clock() - t < 3600]
        if len(runs) >= MAX_RUNS_AN_HOUR:  # something keeps making files: do not use the whole plan on it
            continue  # not looked at, so not forgotten: they are all in the next run
        try:
            what = watch.look()
        except Exception as exc:  # noqa: BLE001 - this look failed, the next one is in a moment: the user still waits to be told
            print(f"[triple] could not look ({type(exc).__name__}: {exc}), trying again", file=sys.stderr, flush=True)
            continue
        keep()
        if not what:
            continue
        runs.append(clock())
        happened(item, what)
        done += 1
        if when["what"] == "text":  # "뜨면 알려줘" is said once
            return done
        if only_tells(item):  # it makes no files: what came meanwhile is told next
            continue
        came = watch.after_run()
        keep()
        if came and left is not None:
            left(item, came)
