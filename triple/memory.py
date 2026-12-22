"""Triple's memory, on this PC only (%APPDATA%\\triple\\memory.json): facts the user asked it to keep
("메일은 지메일을 쓴다") and the tasks it did. Claude gets a short summary when it starts, so later requests
can be short. Anything that looks like a secret (a password, a card or ID number) is refused.

Several processes may use it (the MCP server, `triple voice`, a scheduled run): every change reads the
file again and replaces it whole, so none overwrites another's work.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from .config import default_config_path

_SECRET = re.compile(
    r"(비밀\s*번호|패스워드|비번|암호|password|passwd|\bpw\b|\bpin\b)\s*(는|은|:|=|is)?\s*\S+"  # a password with a value
    r"|\b(?:\d[ -]?){13,19}\b"  # a card number
    r"|\b\d{6}\s*-\s*[1-4]\d{6}\b",  # a Korean resident number
    re.IGNORECASE)
_LOCK = threading.Lock()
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
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("facts", [])
                data.setdefault("tasks", [])
                return data
        except (OSError, ValueError):
            pass
        return {"facts": [], "tasks": []}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # facts -------------------------------------------------------------------------------------
    def remember(self, text: str) -> int:
        text = " ".join(str(text).split())[:MAX_FACT]
        if not text:
            raise ValueError("nothing to remember")
        if looks_secret(text):
            raise ValueError("that looks like a password, card or ID number: Triple does not keep those")
        with _LOCK:
            data = self._load()
            for fact in data["facts"]:
                if fact["text"] == text:
                    return fact["id"]
            new_id = max((f["id"] for f in data["facts"]), default=0) + 1
            data["facts"].append({"id": new_id, "text": text, "at": time.strftime("%Y-%m-%d %H:%M")})
            self._save(data)
            return new_id

    def facts(self, query: str = "") -> list[dict]:
        q = query.strip().casefold()
        return [f for f in self._load()["facts"] if q in f["text"].casefold()]

    def forget(self, fact_id: int) -> bool:
        with _LOCK:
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
        with _LOCK:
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
        with _LOCK:
            data = self._load()
            data["tasks"] = []
            self._save(data)

    # for Claude --------------------------------------------------------------------------------
    def summary(self, max_facts: int = 30, max_tasks: int = 8) -> str:
        data = self._load()
        if not data["facts"] and not data["tasks"]:
            return ""
        lines = ["What you know about this user (Triple's memory, kept on this PC; use recall/remember/forget):"]
        lines += [f"- {f['text']}" for f in data["facts"][-max_facts:]]
        if data["tasks"]:
            lines.append("Recent tasks:")
            lines += [f"- {t['at']}: {t['request']}" + (f" -> {t['result']}" if t["result"] else "")
                      for t in data["tasks"][-max_tasks:]]
        return "\n".join(lines)
