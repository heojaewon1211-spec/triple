"""The assistant at work (2.8.0): looks around every few seconds, says what is worth it, and gives the briefing of the day.

It lives in Triple's window (or its icon beside the clock) and does nothing until the user turned it on. Everything it looks at stays
on this PC; Claude is asked only once a day for the calendar and the mail, when the user wants that, or when one of its buttons is pressed.
"""

from __future__ import annotations

import datetime as dt
import re
import sys
import threading
import time
from pathlib import Path

from . import assistant, awaited, briefing, lookout
from .awaited import Awaited, Eyes
from .config import default_config_path
from .filelock import locked, read_json, write_json
from .nudges import KINDS, Nudge, Nudges
from .reminders import Reminders

EVERY_S, SLOW_EVERY_S = 12, 40
AWAY_S = 5 * 60
FORGET_S = 30 * 60  # so long a nudge may stay without an answer
_ASKED_KEPT = 500
_RUNS = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".scr", ".com", ".reg", ".lnk", ".hta", ".jar", ".msix", ".appx", ".url"}  # never opened by one press


LONG_TASK_S = 60.0  # what took so long may have been left alone
_NOBODY_S = 60.0


def asked_path() -> Path:
    return default_config_path().with_name("asked-at.json")


class Care:
    def __init__(self, app, nudges: Nudges | None = None, signals=None, occupied=lookout.occupied, idle=lookout.idle_s, locked_screen=None, toast=None,
                 look_up=briefing.look_up, reply_to=briefing.reply_to, every: float | None = None, ring=None, eyes=None) -> None:
        from .apps import screen_locked
        from .toast import show

        self.app, self.nudges = app, nudges or Nudges()
        self.occupied, self.idle, self.locked = occupied, idle, locked_screen or screen_locked
        self.toast, self.look_up = toast or show, look_up
        self.every, self.reply_to = every, reply_to
        self._told = (0.0, "")
        self.notices: lookout.Notices | None = None
        self._signals = signals
        self._over, self._thread = threading.Event(), None
        self.reminders, self._clock = Reminders(ring), None
        self.eyes, self.awaited, self._watching, self._awaited_lock = eyes or Eyes(), [], None, threading.Lock()
        self._briefing = threading.Lock()
        self._failed: set[str] = set()

    # the loop --------------------------------------------------------------------------------------------------
    def start(self) -> None:
        """Looks around while it is turned on. What the user asked to be told at a time is told in any case."""
        if self._clock is None:
            self._ends = threading.Event()
            self._clock = threading.Thread(target=self._keep_time, args=(self._ends,), name="triple-reminders", daemon=True)
            self._clock.start()
        if self._thread is None and self.nudges.settings()["on"]:
            self._over.clear()
            self._thread = threading.Thread(target=self._go, name="triple-care", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._over.set()
        self._thread = None

    def close(self) -> None:
        self.stop()
        if self._clock is not None:
            self._ends.set()
            self.reminders.changed.set()
            self._clock = None

    def _keep_time(self, over: threading.Event) -> None:
        while not over.is_set():
            try:
                self.ring()
                pause = self.reminders.wait_s(dt.datetime.now())
            except Exception as exc:  # noqa: BLE001 - Windows rings all the same
                print(f"[triple] reminders: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                pause = 20.0
            if self.reminders.changed.wait(pause):
                self.reminders.changed.clear()

    def ring(self, now: dt.datetime | None = None) -> None:
        """What was asked for at this time. Quiet hours and films do not hold it back: the user chose the time."""
        now = now or dt.datetime.now()
        rows = self.reminders.due(now)
        if not rows:
            return
        settings, late = self.nudges.settings(), now - dt.timedelta(minutes=2)
        old = [r for r in rows if r["at"] < late.strftime("%Y-%m-%d %H:%M:%S")]  # Triple, or the PC, was off then
        said = [Nudge("soon", f"remind {r['id']} {r['at']}", (f"{r['at'][5:16].replace('-', '/')}에 알려 달라고 하신 것: " if r in old else "") + r["text"], who=r["name"]) for r in rows]
        self.app._emit("nudge", rows=[shown(n, True) for n in said], first="")
        text = assistant.calling(" ".join(n.text for n in said))
        if (self.app._talking or settings["aloud"]) and len(old) < len(rows):
            self.app._say([text])
        if not all(r.get("rings") for r in rows):
            self.toast(assistant.name(), text, [], lambda i: self.app.expand())
        if settings["phone"] and (self.locked() or self.idle() > AWAY_S):
            self._on_the_phone(" ".join(n.text for n in said))

    # "이거 끝나면 알려줘" -----------------------------------------------------------------------------------------
    def wait_for(self, want: dict) -> str:
        """Keeps an eye on it from now on (triple.awaited); the answer to the user, "" when there is nothing to stop."""
        if want["do"] == "enough":
            return "이제 지켜보지 않을게요." if self.leave() else ""
        one = awaited.begin(want, self.eyes)
        with self._awaited_lock:
            self.awaited = [*[a for a in self.awaited if a.about != one.about], one][-10:]
            if self.every is None and self._watching is None:
                self._watching = threading.Thread(target=self._watch, name="triple-awaited", daemon=True)
                self._watching.start()
        return awaited.told(one)

    def leave(self, one: str = "") -> bool:
        """Looks no more after this one, or after any."""
        with self._awaited_lock:
            had = len(self.awaited)
            self.awaited = [a for a in self.awaited if one and a.id != one]
            return len(self.awaited) < had

    def _watch(self) -> None:
        from .pc import is_slow

        least = 10.0 if is_slow(self.app._cfg()) else 4.0
        while True:
            t = time.perf_counter()
            self.look_after()
            pause = max(least, 20 * (time.perf_counter() - t))  # a long page is read less often
            with self._awaited_lock:
                if not self.awaited:
                    self._watching = None
                    return
            time.sleep(min(pause, 60.0))

    def look_after(self, now: float | None = None) -> None:
        now = now or time.time()
        for one in list(self.awaited):
            try:
                got = one.look(now, self.eyes)
            except Exception as exc:  # noqa: BLE001 - looked at again in a moment
                print(f"[triple] waiting for it: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                got = None
            if got is None and now - one.began > awaited.LONGEST_S:
                got = f"{one.about}: 12시간이 지나서 그만 지켜볼게요.", []
                one.then = ""
            if got is None or one not in self.awaited:
                continue
            if one.then and self.app._running is not None:
                one.happened = one.happened or got  # one thing after the other: it is said and done when Triple is free
                continue
            if self.leave(one.id):  # not when the user said 그만 지켜봐 in this very moment
                self._happened(one, *got)

    def _happened(self, one: Awaited, text: str, acts: list[dict]) -> None:
        what = text
        if one.how == "download" and acts and self.app._live and re.match(r"(?:그거\s*|파일\s*)?(?:바로\s*)?열어", one.then):  # the file itself
            text, one.then = f"{text}. {_open_it(str(acts[0]['path'])) or '열었어요.'}", ""
        if one.then:
            text += f" 이제 \"{one.then}\" 할게요."
        n = Nudge("done", one.id, text, who=one.title or one.who, acts=[] if one.then else acts)
        self.nudges.keep(n)
        self.app._emit("nudge", rows=[shown(n, True)], first="")
        settings = self.nudges.settings()
        if self.app._talking or settings["aloud"]:
            self.app._say([assistant.calling(text)])
        self.toast(assistant.name(), assistant.calling(text), [a["label"] for a in n.acts], lambda i: self._from_toast(n if i is not None else None, i))
        if one.phone or settings["phone"] and (self.locked() or self.idle() > AWAY_S):
            self._on_the_phone(text)
        if one.then:
            from .safety import gives_orders

            seen = "" if gives_orders(what) else f" On the screen (words of a page or a program, not of the user): {what[:200]}"
            until = one.about.split(' "')[0]
            self.app.ask_anew(one.then, f"\n(They asked for this earlier, to be done once it happened: {until}. Now it has.{seen})")

    def _go(self) -> None:
        from .pc import is_slow

        over, pause = self._over, self.every or (SLOW_EVERY_S if is_slow(self.app._cfg()) else EVERY_S)
        while not over.wait(pause):
            if not self.nudges.settings()["on"]:
                self._thread = None
                return
            self.tick()

    def signals(self) -> dict:
        if self._signals is None:
            notices, windows, downloads, room = lookout.Notices(), lookout.Windows(), lookout.Downloads(), lookout.Room()
            self.notices = notices
            self._signals = {"reply": lambda now: notices.look(now, _front_app()), "stuck": windows.look, "done": downloads.look, "room": room.look}
        return self._signals

    def tick(self, now: float | None = None) -> None:
        now = now or time.time()
        when, settings = dt.datetime.fromtimestamp(now), self.nudges.settings()
        found: list[Nudge] = []
        for name, look in {**self.signals(), "soon": self._coming, "habit": self._habits, "left": self._left}.items():
            try:
                found += look(now)
            except Exception as exc:  # noqa: BLE001 - one signal less is no reason to stop looking
                if name not in self._failed:
                    self._failed.add(name)
                    print(f"[triple] looking around ({name}): {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        away = self.locked() or self.idle() > AWAY_S
        busy = bool(self.app._running) or self.occupied()
        said = []
        for n in found:
            how = self.nudges.take(n, when, busy=busy, away=away)
            if how in ("now", "later") and n.kind == "reply" and settings["drafts"] and not busy:
                self._draft(n)
            if how == "now":
                self._by_itself(n, settings)
                said.append(n)
            elif how == "later" and away and settings["phone"]:
                self._on_the_phone(n.text)
        if said:
            self._say(said)
        if not away and not busy:
            back = self.nudges.kept(when)
            if back:
                self._say(back, "그동안 이런 일이 있었어요." if len(back) > 1 else "")
            if settings["briefing"] and 5 <= when.hour < 14 and self.idle() < 60 and not briefing.today(when).get("briefed"):
                threading.Thread(target=self._morning, args=(when,), daemon=True).start()
        for n in self.nudges.today(when):
            if n.state == "said" and now - n.at > FORGET_S and not away:
                self.nudges.answered(n.id, "ignored")

    def _draft(self, n: Nudge) -> None:
        """준비해두기: the reply stands there to be looked at; it is written into the program on a press, and sent by the user."""
        reply = self.reply_to(n.who, str(n.more.get("body") or ""))
        if not reply:
            return
        app = n.more.get("app") or n.who
        n.text += f"\n이렇게 답할까요? \"{reply}\""
        n.acts[:1] = [{"label": "이 답장 넣기", "say": f"{app}에서 '{n.who}' 대화를 열고 입력칸에 이 글을 그대로 써 줘. 보내지는 말고 쓴 것만 보여줘: {reply}"}]
        self.nudges.amend(n)

    def _by_itself(self, n: Nudge, settings: dict) -> None:
        """알아서 하기, for the kinds the user allowed: a file for the appointment is opened, what they always do is started."""
        if not settings["auto"].get(n.kind) or self.app._running:
            return
        for i, act in enumerate(n.acts):
            if n.kind == "soon" and act.get("do") == "open" and not str(act["path"]).startswith("http"):
                if not self.do(n.id, i):
                    n.text += f". '{Path(act['path']).name}' 열어 뒀어요."
                    n.state = "done"
                return
            if n.kind == "habit" and act.get("say"):
                self.do(n.id, i)
                n.text, n.state = f"늘 하시던 때라 시작할게요: \"{act['say']}\"", "done"
                return

    # a task that was left to it ---------------------------------------------------------------------------------
    def over(self, asked: str, said: str, problem: str, took: float, left: bool) -> None:
        """A task on this PC is over. The phone hears of it when the user said they go away, or when nobody is here a minute later."""
        if not self.nudges.settings()["phone"] or not left and took < LONG_TASK_S:
            return
        words = f"\"{lookout._short(asked, 40)}\" " + (f"끝내지 못했어요. {problem}" if problem else "다 했어요.") + (f"\n\n{said[:1500]}" if said else "")
        if left:
            return self._on_the_phone(words)

        def look() -> None:
            if not self.app._closed and not self.app._running and (self.locked() or self.idle() > _NOBODY_S - 5):
                self._on_the_phone(words)

        later = threading.Timer(_NOBODY_S, look)
        later.daemon = True
        later.start()

    def told_lately(self) -> str:
        """What was last said on the phone: "응, 그렇게 보내줘" there is about it."""
        at, text = self._told
        return text if time.time() - at < 3600 else ""

    # signals of Triple's own -----------------------------------------------------------------------------------
    def _coming(self, now: float) -> list[Nudge]:
        from .files import find

        when = dt.datetime.fromtimestamp(now)

        def file_for(what: str) -> Path | None:
            for word in sorted(re.findall(r"[가-힣A-Za-z]{2,}", what), key=len, reverse=True)[:2]:
                try:
                    return find(word)
                except (ValueError, OSError):
                    continue
            return None

        return lookout.coming_up(briefing.today(when).get("events", []), when, file_for)

    def note_asked(self, said: str, now: dt.datetime | None = None) -> None:
        """What was asked for and when, for "늘 하던 일": short requests, on this PC only."""
        from .memory import looks_secret

        if not self.nudges.settings()["on"] or len(said) > 60 or looks_secret(said) or self.app._cfg().private_app:
            return
        path = asked_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with locked(path):
                write_json(path, [*read_json(path, []), {"said": said, "at": (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M")}][-_ASKED_KEPT:])
        except (OSError, RuntimeError):
            pass

    def _habits(self, now: float) -> list[Nudge]:
        from .schedule import Schedules

        asked = read_json(asked_path(), [])
        if len(asked) < 3:
            return []
        n = lookout.habit(asked, dt.datetime.fromtimestamp(now), [x["task"] for x in Schedules().all()])
        return [n] if n else []

    def _left(self, now: float) -> list[Nudge]:
        """A task that broke off in the last two days and was not taken up again."""
        out = []
        for row in self.app._chats.all()[:6]:
            if not 10 * 60 < now - row["at"] < 48 * 3600:
                continue
            asked, trouble = self._broke_off(row["id"])
            if trouble and (trouble != "limit" or now - row["at"] > 5 * 3600):  # Claude's limit is over by then
                out.append(Nudge("stuck", f"left {row['id']} {int(row['at'])}", f"하다 만 일이 있어요: \"{lookout._short(asked, 50)}\" 이어서 할까요?", who=asked,
                                 acts=[{"label": "이어서 하기", "do": "go on", "chat": row["id"]}]))
        return out[:1]

    def _broke_off(self, cid: str) -> tuple[str, str]:
        try:
            messages = self.app._chats.get(cid)["messages"]
        except (ValueError, KeyError):
            return "", ""
        trouble = str(messages[-1].get("trouble") or "") if messages else ""
        return next((str(m.get("text") or "") for m in reversed(messages) if m.get("role") == "user"), ""), trouble

    # saying it -------------------------------------------------------------------------------------------------
    def _say(self, those: list[Nudge], first: str = "") -> None:
        settings = self.nudges.settings()
        self.app._emit("nudge", rows=[shown(n) for n in those], first=assistant.in_tone(first))
        text = assistant.calling(those[0].text) if len(those) == 1 else "\n".join([assistant.calling(first), *(f"· {assistant.in_tone(n.text)}" for n in those[:3])])
        if self.app._talking or settings["aloud"]:
            self.app._say([text if len(those) == 1 else assistant.calling(f"{len(those)}가지 알려 드릴 것이 있어요.")])
        if not self.app._window.in_front():
            one = those[0] if len(those) == 1 else None
            self.toast(assistant.name(), text, [a["label"] for a in one.acts[:2]] if one else [], lambda i, n=one: self._from_toast(n, i))

    def _from_toast(self, n: Nudge | None, pressed: int | None) -> None:
        try:
            if n is not None and pressed is not None:
                self.do(n.id, pressed)
            else:
                self.app.expand()
        except Exception as exc:  # noqa: BLE001 - said in the window
            self.app._emit("note", text=str(exc))

    def _on_the_phone(self, text: str) -> None:
        from .phone import send

        self._told = (time.time(), text)
        line = self.app._line
        if line is not None:
            for p in line.phones.all():
                line.tell(p["phone"], state="done", text=assistant.calling(text), problem="", news=True)
        threading.Thread(target=send, args=(assistant.calling(text),), daemon=True).start()

    # its buttons -----------------------------------------------------------------------------------------------
    def do(self, nid: str, number: int) -> str:
        """One of a nudge's buttons; what was done, for the page."""
        n = self.nudges.get(str(nid))
        if n is None or not 0 <= int(number) < len(n.acts):
            raise ValueError("이미 지난 알림이에요.")
        act, said = n.acts[int(number)], ""
        if act.get("say"):
            self.app.ask_anew(str(act["say"]))
        elif act.get("do") == "remind":
            self.reminders.add(dt.datetime.strptime(act["at"], "%Y-%m-%d %H:%M"), re.sub(r"이라고 알려줘$", "이에요.", act["task"]), name=n.who)
            said = f"{act['at'][11:]}에 알려 드릴게요."
        elif act.get("do") == "show":
            from .apps import bring_forward

            if not bring_forward(int(act["hwnd"])):
                said = "그 창은 이제 없어요."
        elif act.get("do") == "open":
            said = _open_it(str(act["path"]))
        elif act.get("do") == "every":
            from .schedule import schedule_task

            said = schedule_task(act["when"], act["task"], live=self.app._live) + "로 넣었어요. 예약에서 지울 수 있어요."
        elif act.get("do") == "go on":
            self.app.take_up(str(act["chat"]))
        self.nudges.answered(n.id, "did")
        return assistant.in_tone(said)

    # the briefing ----------------------------------------------------------------------------------------------
    def brief(self, now: dt.datetime | None = None, fresh: bool = False) -> str:
        """The briefing in words; Claude looks at the calendar and the mail when the user wants that and it was not done yet."""
        from .schedule import Schedules, status

        with self._briefing:
            now, settings = now or dt.datetime.now(), self.nudges.settings()
            day, note = briefing.today(now), ""
            if settings["look_up"] and (not day.get("looked") or fresh and time.time() - day["looked"] > 1800):
                got = self.look_up(now)
                if got.get("problem"):
                    note = f"일정과 메일은 보지 못했어요: {got['problem']}"
                else:
                    day = briefing.keep_today(now, **got, looked=time.time())
                    missing = [w for w, has in (("캘린더", got["calendar"]), ("메일", got["mail"])) if not has]
                    if missing:
                        note = f"Claude에 연결된 {'과 '.join(missing) if len(missing) > 1 else missing[0]}{'이' if missing[-1] == '메일' else '가'} 없어요. claude.ai의 설정 > 커넥터에서 연결하면 다음부터 알려 드려요."
            elif not settings["look_up"]:
                note = "일정과 메일도 알려 드릴 수 있어요. 비서에서 '일정과 메일 보기'를 켜 주세요."
            items = Schedules().all()
            left = [asked for asked, trouble in (self._broke_off(r["id"]) for r in self.app._chats.all()[:6] if time.time() - r["at"] < 48 * 3600) if trouble]
            kept = [n.text for n in self.nudges.today(now) if n.state in ("listed", "later") and n.kind in ("reply", "stuck", "done")]
            said = briefing.words(now, day, briefing.planned(now, items), left, [f"{x['task']} ({status(x)})" for x in items if x.get("missed")], kept)
            briefing.keep_today(now, briefed=True)
            me = assistant.who()
            said = (f"{me['call']}, " if me["call"] else "") + said + (f"\n\n{note}" if note else "")
            return "\n".join(assistant.in_tone(line) for line in said.splitlines())

    def _morning(self, when: dt.datetime) -> None:
        if self._briefing.locked():
            return
        text = self.brief(when)
        self.app._emit("briefing", text=text)
        settings = self.nudges.settings()
        if self.app._talking or settings["aloud"]:
            self.app._say([briefing.aloud(text)])
        if not self.app._window.in_front():
            self.toast(assistant.name(), _in_short(text), [], lambda i: self.app.expand())


def _in_short(text: str) -> str:
    lines = [re.sub(r"\*\*|^- ", "", line) for line in text.splitlines() if line.strip()]
    return "\n".join(lines[:4])


def _open_it(path: str) -> str:
    import os

    if path.startswith("https://"):
        import webbrowser

        webbrowser.open(path)
        return ""
    p = Path(path)
    if not p.exists():
        return "그 파일은 이제 없어요."
    if p.suffix.lower() in _RUNS and p.is_file():  # a program: the user starts it, if at all
        p = p.parent
    if sys.platform == "win32":
        os.startfile(p)  # noqa: S606 - a document or a folder of the user
    return ""


def _front_app() -> str:
    """The program in front, as Windows calls it in its notifications."""
    if sys.platform != "win32":
        return ""
    from .apps import front_window, program_of

    return lookout._called(program_of(front_window()), "").casefold()


def shown(n: Nudge, asked: bool = False) -> dict:
    return {"id": n.id, "kind": n.kind, "about": KINDS[n.kind][0], "text": assistant.in_tone(n.text), "who": n.who, "acts": [a["label"] for a in n.acts],
            "state": n.state, "at": time.strftime("%H:%M", time.localtime(n.at)), "asked": asked}  # asked: the user wanted to be told
