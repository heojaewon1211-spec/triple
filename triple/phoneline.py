"""The line the user's phone speaks on: what they ask of this PC from there, the files they send with it, and how it goes.

This PC waits at the phone (the phone never opens a connection), fetches what was asked, and tells it what is being done.
Only phones the user connected with a code are waited at (triple.android)."""

from __future__ import annotations

import base64
import binascii
import json
import mimetypes
import os
import re
import threading
import time
from collections import deque
from pathlib import Path

from .android import Phone, PhoneError, Phones
from .filelock import locked

NEWS_KEEPS = 24 * 3600  # what nobody asked for just now (a scheduled task is done) waits for the phone to come home
KEEPS = 600  # an answer the phone could not hear is said again for so long
WAITS = 25  # one question "did the user ask for something?" stays open this long
PIECE = 512 * 1024
MOST_FILES, MOST_BYTES = 30, 2 << 30
_AGAIN = (2, 5, 15, 30, 60)  # a phone that is not there is looked for less and less often
_DEVICES = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)


def safe_name(name: str) -> str:
    """A file name from the phone as a plain one of this folder: no path, nothing Windows takes for a device."""
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]', "_", str(name)).strip(" .")
    stem, dot, end = name.rpartition(".")
    name = (stem[:120] + dot + end[:12]) if stem else name[:120]
    name = name.strip(" .") or "file"
    return "_" + name if _DEVICES.match(name) else name


def inbox() -> Path:
    from .files import resolve

    return resolve("다운로드") / "Triple"


def free_path(folder: Path, name: str) -> Path:
    path, n = folder / name, 1
    while path.exists():
        n += 1
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
    return path


def fetch(link: Phone, file: dict, folder: Path) -> Path:
    """One file of the phone into `folder`, whole or not at all."""
    size = int(file.get("size") or 0)
    if size > MOST_BYTES:
        raise PhoneError("파일이 너무 커요 (2GB까지).")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PhoneError(f"파일을 저장하지 못했어요: {exc}") from exc
    part = free_path(folder, safe_name(file.get("name", "")) + ".part")
    try:
        with open(part, "xb") as out:
            while True:
                got = link.ask("take", 60, file=str(file["id"]), at=out.tell(), most=PIECE)
                data = base64.b64decode(str(got.get("data") or ""), validate=True)
                out.write(data)
                if out.tell() > MOST_BYTES:
                    raise PhoneError("파일이 너무 커요 (2GB까지).")
                if got.get("end"):
                    break
                if not data:
                    raise PhoneError("폰이 파일을 끝까지 보내지 못했어요.")
            if size and out.tell() != size:
                raise PhoneError("폰이 파일을 끝까지 보내지 못했어요.")
        path = free_path(folder, safe_name(file.get("name", "")))
        os.replace(part, path)
        return path
    except (OSError, KeyError, binascii.Error) as exc:
        raise PhoneError(f"파일을 저장하지 못했어요: {exc}") from exc
    finally:
        part.unlink(missing_ok=True)


def put(link: Phone, path: Path, task: str = "") -> str:
    """One file of this PC into the phone; where it stands there."""
    size, name = path.stat().st_size, path.name
    if size > MOST_BYTES:
        raise PhoneError(f"{name} is too large (2 GB at most)")
    kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
    key = f"{time.time_ns():x}"
    with open(path, "rb") as f:
        while True:
            at, data = f.tell(), f.read(PIECE)
            end = f.tell() >= size or not data
            got = link.ask("put", 60, task=task, file=key, name=name, kind=kind, at=at, data=base64.b64encode(data).decode(), end=end)
            if end:
                return str(got.get("saved") or name)


def _kept_path() -> Path:
    from .config import default_config_path

    return default_config_path().with_name("phone-news.json")


def _kept(change) -> None:
    """[{phone, at, what}]: news for a phone that was away, for a day."""
    path = _kept_path()
    with locked(path):
        try:
            rows = [r for r in json.loads(path.read_text(encoding="utf-8")) if time.time() - r["at"] < NEWS_KEEPS]
        except (OSError, ValueError, TypeError, KeyError):
            rows = []
        rows = change(rows)[-30:]
        if rows:
            path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        else:
            path.unlink(missing_ok=True)


def keep_for(phone: str, what: dict) -> None:
    try:
        _kept(lambda rows: [*rows, {"phone": phone, "at": time.time(), "what": what}])
    except (OSError, RuntimeError):
        pass


def kept_for(phone: str) -> list[dict]:
    """What this phone has not heard yet; it is not kept any longer."""
    if not _kept_path().exists():
        return []
    mine: list[dict] = []

    def take(rows: list[dict]) -> list[dict]:
        mine.extend(r["what"] for r in rows if r.get("phone") == phone)
        return [r for r in rows if r.get("phone") != phone]

    try:
        _kept(take)
    except (OSError, RuntimeError):
        return []
    return mine


def post(text: str, phones: Phones | None = None, make=Phone) -> int:
    """News on every connected phone, also while Triple's window is closed (a scheduled task). A phone that is away hears it when it is back:
    from the window, or before the next news. How many heard it now."""
    phones, heard = phones or Phones(), 0
    for row in phones.all():
        link = make(row, phones)
        news = [*kept_for(row["phone"]), {"state": "done", "text": text[:8000], "problem": "", "news": True, "nr": time.time_ns()}]
        try:
            while news:
                link.ask("tell", 10, **news[0])
                news.pop(0)
            heard += 1
        except PhoneError:
            for what in news:
                keep_for(row["phone"], what)
        finally:
            link.close()
    return heard


class PhoneLine:
    """`on_ask(phone, text, files, fresh)` and `on_stop(phone)` when the user asks for something on a phone."""

    def __init__(self, on_ask, on_stop, phones: Phones | None = None, make=Phone, folder=inbox) -> None:
        self._on_ask, self._on_stop, self._make, self._folder = on_ask, on_stop, make, folder
        self.phones = phones or Phones()
        self._lock = threading.Lock()
        self._links: dict[str, tuple[str, Phone]] = {}  # who is waited at, with which token
        self._news: dict[str, deque] = {}
        self._something, self._over = threading.Condition(self._lock), threading.Event()
        self._telling = False

    def look(self) -> None:
        """Waits at every phone that is connected, and at none that was forgotten."""
        rows = {r["phone"]: r for r in self.phones.all()}
        with self._lock:
            if self._over.is_set():
                return
            gone = [link for p, (token, link) in self._links.items() if p not in rows or rows[p]["token"] != token]
            self._links = {p: v for p, v in self._links.items() if v[1] not in gone}
            for p, row in rows.items():
                if p not in self._links:
                    link = self._make(row, self.phones)
                    self._links[p] = (row["token"], link)
                    threading.Thread(target=self._wait_at, args=(p, link), name="triple-phone-line", daemon=True).start()
            if self._links and not self._telling:
                self._telling = True
                threading.Thread(target=self._tell_all, name="triple-phone-news", daemon=True).start()
        for link in gone:
            link.hang_up()

    def close(self) -> None:
        self._over.set()
        with self._lock:
            links, self._links = [v[1] for v in self._links.values()], {}
            self._something.notify_all()
        for link in links:
            link.hang_up()

    def _is_on(self, phone: str, link: Phone) -> bool:
        with self._lock:
            return not self._over.is_set() and self._links.get(phone, ("", None))[1] is link

    # what they ask --------------------------------------------------------------------------------------------
    def _wait_at(self, phone: str, link: Phone) -> None:
        missed, done, first = 0, None, True  # the first time the phone hears that nothing of before is going on here
        while self._is_on(phone, link):
            try:
                got = link.ask("wait", WAITS + 10, up=WAITS, **({"done": done} if done else {}), **({"first": True} if first else {}))
                missed, done, first = 0, None, False
                for news in kept_for(phone):
                    self.tell(phone, **news)
                item = got.get("item")
                if isinstance(item, dict) and self._is_on(phone, link):
                    done = self._take(phone, link, item)
            except PhoneError:
                if self._over.wait(_AGAIN[min(missed, len(_AGAIN) - 1)]):
                    break
                missed += 1
        link.close()

    def _take(self, phone: str, link: Phone, item: dict):
        number = item.get("id")
        if not isinstance(number, int) or number <= self.phones.heard(phone):
            return number  # it was asked for already: never done twice
        saved: list[Path] = []
        try:
            for f in list(item.get("files") or [])[:MOST_FILES]:
                saved.append(fetch(link, f, self._folder()))
        except (PhoneError, OSError, ValueError, TypeError, AttributeError) as exc:  # said there; this PC goes on listening
            self._heard(phone, number)
            self.tell(phone, state="done", problem=str(exc) if isinstance(exc, PhoneError) else f"파일을 저장하지 못했어요: {exc}")
            return number
        self._heard(phone, number)  # before it is done: better not at all than twice
        try:
            if item.get("stop"):
                self._on_stop(phone)
            else:
                self._on_ask(phone, str(item.get("text") or "").strip()[:20000], saved, bool(item.get("fresh")))
        except Exception as exc:  # noqa: BLE001 - said on the phone
            self.tell(phone, state="done", problem=str(exc))
        return number

    def _heard(self, phone: str, number: int) -> None:
        try:
            self.phones.heard(phone, number)
        except (OSError, RuntimeError):  # it cannot be kept: `done` tells the phone all the same
            pass

    # what is said to them ---------------------------------------------------------------------------------------
    def tell(self, phone: str, **what) -> None:
        """Said when the phone can hear it, in order; of several steps only the last. An answer is tried again for a while."""
        with self._lock:
            if phone not in self._links:
                return
            line = self._news.setdefault(phone, deque(maxlen=50))
            if "step" in what and line and "step" in line[-1][1]:
                line.pop()
            line.append((time.monotonic(), {**what, "nr": time.time_ns()}))
            self._something.notify_all()

    def _tell_all(self) -> None:
        links: dict[str, Phone] = {}  # its own: the other one is waiting
        later: dict[str, tuple[float, int]] = {}  # phones that did not hear it: when they are tried again, and how often they were
        while True:
            with self._lock:
                while not self._over.is_set():
                    now = time.monotonic()
                    due = {p: later.get(p, (0.0, 0))[0] - now for p, line in self._news.items() if line}
                    if due and min(due.values()) <= 0:
                        break
                    self._something.wait(min(due.values()) if due else None)
                if self._over.is_set():
                    break
                phone = min(due, key=due.get)
                at, what = self._news[phone].popleft()
            row = next((r for r in self.phones.all() if r["phone"] == phone), None)
            if row is None:
                continue
            link = links.get(phone)
            if link is None or link.row["token"] != row["token"]:
                link = links[phone] = self._make(row, self.phones)
            try:
                link.ask("tell", 10, **what)
                later.pop(phone, None)
            except PhoneError:  # it is away; the talk stands on the PC as well
                tried = later.get(phone, (0.0, 0))[1]
                later[phone] = (time.monotonic() + _AGAIN[min(tried, len(_AGAIN) - 1)], tried + 1)
                with self._lock:
                    line = self._news[phone]
                    again = "step" not in what and time.monotonic() - at < KEEPS and len(line) < (line.maxlen or 0)
                    if again:
                        line.appendleft((at, what))
                if not again and what.get("news"):
                    keep_for(phone, what)
        for link in links.values():
            link.close()
