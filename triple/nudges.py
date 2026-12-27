"""What the assistant says without being asked (2.8.0), and when it keeps quiet.

A nudge is one short sentence with what can be done about it. triple.lookout finds them; here it is decided whether one is said
now, kept for later or only listed: quiet hours, a film or a call, so many a day and no more, and never again what the user does
not want to hear about. All on this PC (%APPDATA%\\triple\\nudges.json), without Claude.
"""

from __future__ import annotations

import datetime as dt
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json

# In general terms, never a list of programs: what is coming, who waits, what is over, what is stuck, what the user always does.
KINDS = {"soon": ("다가오는 일", "일정과 약속이 되기 전에 알려줘요"),
         "reply": ("답을 기다리는 글", "어느 앱이든 누가 물어보고 답이 없으면 알려줘요"),
         "done": ("끝난 일", "오래 걸린 다운로드와 작업이 끝나면 알려줘요"),
         "stuck": ("멈춘 일", "뒤에서 대답을 기다리는 창, 멈춘 프로그램, 하다 만 일을 알려줘요"),
         "habit": ("늘 하던 일", "늘 하던 때가 되면 먼저 물어봐요")}
START = {"on": False, "asked": False, "kinds": {k: True for k in KINDS}, "a_day": 8, "quiet": ["22:00", "08:00"],
         "phone": True, "aloud": False, "briefing": True, "look_up": False, "drafts": False, "auto": {"soon": False, "habit": False}}
IGNORED = 3  # not answered so many times in a row: it is only listed from then on
_KEEP = 60


def nudges_path() -> Path:
    return default_config_path().with_name("nudges.json")


@dataclass
class Nudge:
    kind: str
    key: str  # the same thing is said once
    text: str
    who: str = ""  # the program, the person or the task it is about: 이런 건 알리지 마 is about this
    acts: list[dict] = field(default_factory=list)  # {"label", "say": a request, or "do": something of the app's own, ...}
    until: float = 0.0  # no use any more after this
    now: bool = False  # it cannot wait for a better moment
    more: dict = field(default_factory=dict)  # for what is prepared before it is said
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    at: float = field(default_factory=time.time)
    state: str = "new"  # new, said, later, listed, done, no


def _of(row: dict) -> Nudge | None:
    try:
        return Nudge(**{k: v for k, v in row.items() if k in Nudge.__dataclass_fields__})
    except TypeError:
        return None


def _group(n: Nudge) -> str:
    who = re.sub(r"[\W\d_]+", "", n.who).casefold()
    return f"{n.kind}|{who}"


def in_quiet(quiet: list[str], now: dt.datetime) -> bool:
    """Is it night? ["22:00", "08:00"]; the same twice is never."""
    try:
        begin, end = (dt.datetime.strptime(q, "%H:%M").time() for q in quiet)
    except (ValueError, TypeError):
        return False
    t = now.time()
    return begin <= t < end if begin <= end else t >= begin or t < end


class Nudges:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else nudges_path()

    def _load(self) -> dict:
        data = read_json(self.path, {})
        data = data if isinstance(data, dict) else {}
        kept = data.get("settings") if isinstance(data.get("settings"), dict) else {}
        settings = {**START, **{k: v for k, v in kept.items() if k in START and isinstance(v, type(START[k]))}}
        for key, start in (("kinds", dict.fromkeys(KINDS, True)), ("auto", START["auto"])):
            settings[key] = {k: bool(settings[key].get(k, v)) for k, v in start.items()}
        return {"settings": settings, "rows": [r for r in data.get("rows", []) if isinstance(r, dict)], "told": dict(data.get("told", {})),
                "days": dict(data.get("days", {})), "muted": list(data.get("muted", [])), "ignored": dict(data.get("ignored", {}))}

    def _change(self, do):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with locked(self.path):
            data = self._load()
            out = do(data)
            data["rows"] = data["rows"][-_KEEP:]
            data["told"] = dict(sorted(data["told"].items(), key=lambda kv: kv[1])[-400:])
            data["days"] = dict(sorted(data["days"].items())[-7:])
            write_json(self.path, data)
        return out

    # what the user chose ---------------------------------------------------------------------------------------
    def settings(self) -> dict:
        return self._load()["settings"]

    def set(self, key: str, value) -> dict:
        def do(data: dict) -> dict:
            s = data["settings"]
            if key in KINDS:
                s["kinds"][key] = bool(value)
            elif key.startswith("auto ") and key[5:] in START["auto"]:
                s["auto"][key[5:]] = bool(value)
            elif key == "a_day":
                s[key] = max(1, min(30, int(value)))
            elif key == "quiet":
                begin, end = value
                s[key] = [dt.datetime.strptime(str(v).strip(), "%H:%M").strftime("%H:%M") for v in (begin, end)]
            elif key in ("on", "asked", "phone", "aloud", "briefing", "look_up", "drafts"):
                s[key] = bool(value)
            else:
                raise ValueError("그런 설정은 없어요.")
            return s

        return self._change(do)

    def muted(self) -> list[dict]:
        return self._load()["muted"]

    def unmute(self, group: str) -> None:
        self._change(lambda data: data.update(muted=[m for m in data["muted"] if m["group"] != group],
                                              ignored={k: v for k, v in data["ignored"].items() if k != group}))

    # one after the other ---------------------------------------------------------------------------------------
    def take(self, n: Nudge, now: dt.datetime | None = None, busy: bool = False, away: bool = False) -> str:
        """"now": say it; "later": the user is busy or away, it is kept for then; "listed": only in the list of the day;
        "no": known already, not wanted, or of no use any more."""
        now = now or dt.datetime.now()

        def do(data: dict) -> str:
            s, group = data["settings"], _group(n)
            if (not s["on"] or not s["kinds"].get(n.kind, True) or n.key in data["told"] or any(m["group"] == group for m in data["muted"])
                    or n.until and n.until < now.timestamp()):
                return "no"
            day = now.strftime("%Y-%m-%d")
            if data["ignored"].get(group, 0) >= IGNORED or data["days"].get(day, 0) >= s["a_day"] and not n.now:
                how = "listed"
            elif away or (busy or in_quiet(s["quiet"], now)) and not n.now:
                how = "later"
            else:
                how = "now"
                data["days"][day] = data["days"].get(day, 0) + 1
            data["told"][n.key] = now.timestamp()
            data["rows"].append({**asdict(n), "at": now.timestamp(), "state": {"now": "said"}.get(how, how)})
            return how

        return self._change(do)

    def keep(self, n: Nudge) -> None:
        """What the user asked to be told: said in any case; its buttons work."""
        self._change(lambda data: data["rows"].append({**asdict(n), "at": time.time(), "state": "said"}))

    def kept(self, now: dt.datetime | None = None) -> list[Nudge]:
        """The user is back, or free again: what was kept for now, and still of use."""
        now = now or dt.datetime.now()

        def do(data: dict) -> list[Nudge]:
            out = []
            for r in data["rows"]:
                if r.get("state") == "later":
                    late = bool(r.get("until")) and r["until"] < now.timestamp()
                    r["state"] = "listed" if late else "said"
                    if not late and (n := _of(r)):
                        out.append(n)
            if out:
                day = now.strftime("%Y-%m-%d")
                data["days"][day] = data["days"].get(day, 0) + 1  # said together: once
            return out

        if not any(r.get("state") == "later" for r in self._load()["rows"]):
            return []
        return self._change(do)

    def today(self, now: dt.datetime | None = None) -> list[Nudge]:
        """The newest first; what was answered with no is gone."""
        since = (now or dt.datetime.now()).timestamp() - 24 * 3600
        rows = [n for r in self._load()["rows"] if (n := _of(r)) and n.at >= since and n.state != "no"]
        return rows[::-1]

    def amend(self, n: Nudge) -> None:
        """More can be done about it by now than when it was taken."""
        def do(data: dict) -> None:
            row = next((r for r in reversed(data["rows"]) if r.get("id") == n.id), None)
            if row is not None:
                row.update(text=n.text, acts=n.acts)

        self._change(do)

    def get(self, nid: str) -> Nudge | None:
        return next((n for r in reversed(self._load()["rows"]) if r.get("id") == nid and (n := _of(r))), None)

    def answered(self, nid: str, how: str) -> None:
        """"did": one of its buttons; "no": not now; "never": 이런 건 알리지 마; "ignored": nobody answered."""
        def do(data: dict) -> None:
            row = next((r for r in reversed(data["rows"]) if r.get("id") == nid), None)
            n = _of(row) if row else None
            if n is None:
                return
            group = _group(n)
            if how == "did":
                row["state"] = "done"
                data["ignored"].pop(group, None)
            elif how in ("no", "never"):
                row["state"] = "no"
                if how == "never":
                    if not any(m["group"] == group for m in data["muted"]):
                        data["muted"].append({"group": group, "kind": n.kind, "who": n.who})
                    for r in data["rows"]:
                        other = _of(r)
                        if other and _group(other) == group:
                            r["state"] = "no"
            elif row.get("state") == "said":
                row["state"] = "listed"
                data["ignored"][group] = data["ignored"].get(group, 0) + 1

        self._change(do)
