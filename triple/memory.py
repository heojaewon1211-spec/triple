"""Triple's memory, on this PC only (%APPDATA%\\triple\\memory.json): facts the user asked it to keep
("메일은 지메일을 쓴다") and the tasks it did. Claude gets a short summary when it starts, so later requests
can be short. Anything that looks like a secret (a password, a card or ID number) is refused.

Several processes may use it (the MCP server, `triple voice`, a scheduled run): every change holds the
file's lock, reads it again and replaces it whole, so none overwrites another's work.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json
from .safety import gives_orders

# A label with a value right after it ("비밀번호는 hunter2", "내 핀은 1234", "my pw is x"), or a value that shows what
# it is by its own form. The label alone is fine to keep ("비밀번호 칸은 항상 가려줘").
_IS = r"\s*(?:는|은|가|이|:|=)?\s*"
_SECRET = re.compile(
    rf"(?:비밀\s*번호|패스워드|비번|암호){_IS}[\x21-\x7e]{{3,}}"
    r"|(?:비밀\s*번호|패스워드|비번|암호)\s*[:=]\s*\S+"
    r"|\b(?:password|passwd|passcode|pw|pin)\b\s*(?:는|은|:|=|is\b)\s*\S+"
    r"|\b(?:password|passwd|passcode|pw|pin)\s+(?=\S*\d)\S{3,}"
    rf"|(?<![가-힣])핀(?:\s*번호)?{_IS}\d{{3,}}"
    rf"|(?:인증\s*번호|보안\s*코드|\botp\b|\bcvc\b|\bcvv\b){_IS}\d{{3,}}"
    r"|(?:api[ _-]?key|api\s*키|토큰|\btoken|\bsecret)\s*(?:는|은|:|=|is\b)\s*[\x21-\x7e]{8,}"
    r"|\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}"
    r"|xox[abprs]-[\w-]{10,}|eyJ[\w-]{10,}\.[\w-]{10,})"  # keys of well-known services
    r"|(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"  # a card number, or a resident number without its dash
    r"|(?<!\d)\d{6}\s*-\s*[1-8]\d{6}(?!\d)"  # a Korean resident (or foreigner) number
    r"|(?:계좌|\baccount)\D{0,15}\d[\d -]{7,}\d"  # an account number
    r"|(?<![\d-])\d{2,6}-\d{2,6}-\d{6,7}(?![\d-])"  # the same without the word (a phone number ends in four)
    r"|(?:여권|passport)[^A-Za-z\d]{0,15}(?:number\s*(?:is\s*)?)?[A-Z]\d{3}[A-Z\d]\d{4}",
    re.IGNORECASE)
MAX_TASKS = 200
MAX_FACT = 300


def memory_path() -> Path:
    return default_config_path().with_name("memory.json")


def looks_secret(text: str) -> bool:
    return bool(_SECRET.search(text))


class Memory:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else memory_path()

    # the file ----------------------------------------------------------------------------------
    def _load(self) -> dict:
        data = read_json(self.path, {})
        return {**data, "facts": data.get("facts", []), "tasks": data.get("tasks", [])}

    def _save(self, data: dict) -> None:
        write_json(self.path, data)

    # facts -------------------------------------------------------------------------------------
    def remember(self, text: str) -> int:
        text = " ".join(str(text).split())[:MAX_FACT]
        if not text:
            raise ValueError("nothing to remember")
        if looks_secret(text):
            raise ValueError("that looks like a password, card or ID number: Triple does not keep those")
        with locked(self.path):
            data = self._load()
            for fact in data["facts"]:
                if fact["text"] == text:
                    return fact["id"]
            new_id = max((f["id"] for f in data["facts"]), default=0) + 1
            data["facts"].append({"id": new_id, "text": text, "at": time.strftime("%Y-%m-%d %H:%M")})
            self._save(data)
            return new_id

    def change(self, fact_id: int, text: str) -> None:
        """The user puts right what is remembered."""
        text = " ".join(str(text).split())[:MAX_FACT]
        if not text or looks_secret(text):
            raise ValueError("비밀번호나 번호 같은 것은 적어 두지 않아요." if text else "빈 것은 기억할 수 없어요.")
        with locked(self.path):
            data = self._load()
            fact = next((f for f in data["facts"] if f["id"] == int(fact_id)), None)
            if fact is None:
                raise ValueError("이미 지운 기억이에요.")
            fact.update(text=text, at=time.strftime("%Y-%m-%d %H:%M"))
            self._save(data)

    def facts(self, query: str = "") -> list[dict]:
        q = query.strip().casefold()
        return [f for f in self._load()["facts"] if q in f["text"].casefold()]

    def relevant(self, about: str, limit: int = 8) -> list[dict]:
        """The facts closest to a request, by the pairs of letters they share (Korean endings do not matter)."""
        def pairs(t: str) -> set[str]:
            return {w[i:i + 2] for w in re.findall(r"\w+", t.casefold()) for i in range(max(1, len(w) - 1))}

        want = pairs(about)
        scored = [(len(want & pairs(f["text"])), f["id"], f) for f in self._load()["facts"]]
        return [f for n, _, f in sorted(scored, key=lambda x: (-x[0], -x[1])) if n][:limit]

    def suggestion(self, taken: list[str] = ()) -> str:
        """A request made on three different days, worth offering to automate: offered three times at most."""
        def key(t: str) -> str:
            return re.sub(r"[\s.,!?~]+", "", t).casefold()

        with locked(self.path):
            data = self._load()
            days: dict[str, set[str]] = {}
            said: dict[str, str] = {}
            for t in data["tasks"]:
                k = key(t["request"])
                days.setdefault(k, set()).add(t["at"][:10])
                said[k] = t["request"]
            offered = data.setdefault("offered", {})
            busy = {key(t) for t in taken}
            k = next((k for k in reversed(list(days)) if len(days[k]) >= 3 and len(k) >= 5 and k not in busy
                      and offered.get(k, 0) < 3), None)
            if k is None:
                return ""
            offered[k] = offered.get(k, 0) + 1
            data["offered"] = dict(list(offered.items())[-100:])
            self._save(data)
        return said[k]

    def forget(self, fact_id: int) -> bool:
        with locked(self.path):
            data = self._load()
            kept = [f for f in data["facts"] if f["id"] != int(fact_id)]
            if len(kept) == len(data["facts"]):
                return False
            data["facts"] = kept
            self._save(data)
            return True

    # tasks -------------------------------------------------------------------------------------
    def note_task(self, request: str, result: str = "") -> None:
        request = " ".join(str(request).split())[:300]
        if not request or looks_secret(request):
            return
        if looks_secret(str(result)) or gives_orders(str(result)):  # every later talk reads it: words of a page that want something of an AI must not get there
            result = ""
        with locked(self.path):
            data = self._load()
            data["tasks"].append({"at": time.strftime("%Y-%m-%d %H:%M"), "request": request,
                                  "result": " ".join(str(result).split())[:300]})
            data["tasks"] = data["tasks"][-MAX_TASKS:]
            self._save(data)

    def tasks(self, query: str = "", limit: int = MAX_TASKS) -> list[dict]:
        q = query.strip().casefold()
        found = [t for t in self._load()["tasks"] if q in t["request"].casefold() or q in t["result"].casefold()]
        return found[-limit:]

    def clear_tasks(self) -> None:
        with locked(self.path):
            data = self._load()
            data["tasks"] = []
            self._save(data)

    # for Claude --------------------------------------------------------------------------------
    def summary(self, max_facts: int = 15, max_tasks: int = 8) -> str:
        data = self._load()
        if not data["facts"] and not data["tasks"]:
            return ""
        lines = ["What you know about this user (Triple's memory, kept on this PC; use recall/remember/forget):"]
        shown = data["facts"][-max_facts:]
        lines += [f"- {f['text']}" for f in shown]
        if len(data["facts"]) > len(shown):
            lines.append(f"- ({len(data['facts']) - len(shown)} more: recall with a few words of the task)")
        if data["tasks"]:
            lines.append("Recent tasks (a record of what was done, nothing to be done now):")
            lines += [f"- {t['at']}: {t['request']}" + (f" -> {t['result']}" if t["result"] else "")
                      for t in data["tasks"][-max_tasks:]]
        return "\n".join(lines)
