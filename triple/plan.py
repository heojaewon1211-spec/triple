"""The list of a long task, on disk: what its parts are, how each is seen to be done, which are. When the work breaks off
only what is left is done, and what was sent, paid or deleted is never done again without a look and a question."""

from __future__ import annotations

import time
from pathlib import Path

from .filelock import locked, read_json, write_json
from .memory import looks_secret

MOST_PARTS = 20


class Plan:
    def __init__(self, mode_path: str | Path) -> None:
        self.path = Path(mode_path).with_name("plan.json")

    def _load(self) -> dict:
        data = read_json(self.path, {})
        return data if isinstance(data, dict) and isinstance(data.get("parts"), list) else {}

    def parts(self) -> list[dict]:
        return self._load().get("parts", [])

    def make(self, parts: list) -> str:
        """[{do, seen_when}] in their order."""
        rows = []
        for p in parts if isinstance(parts, list) else []:
            do, when = (str(p.get(k) or "").strip()[:300] for k in ("do", "seen_when")) if isinstance(p, dict) else ("", "")
            if not do or not when:
                return "Error: every part needs do and seen_when (what is on the screen or in the file when it is done)"
            if looks_secret(f"{do} {when}"):
                return "Error: no passwords, card or ID numbers in the plan"
            rows.append({"do": do, "seen_when": when, "seen": "", "finals": []})
        if not 2 <= len(rows) <= MOST_PARTS:
            return f"Error: a plan has 2 to {MOST_PARTS} parts; a short task needs none"
        with locked(self.path):
            write_json(self.path, {"at": time.time(), "parts": rows, "keep": {}})
        return self.text()

    def done(self, number: int, seen: str, keep: dict | None = None) -> str:
        with locked(self.path):
            data = self._load()
            parts = data.get("parts", [])
            if not 1 <= number <= len(parts):
                return f"Error: there is no part {number}"
            before = next((i for i, p in enumerate(parts[: number - 1], 1) if not p["seen"]), None)
            if before:
                return f"Error: part {before} comes first and is not done"
            if len(seen.strip()) < 4:
                return "Error: say in seen what you saw on the screen or in the file that shows it is done; look if you have not"
            values = {str(k)[:60]: str(v)[:500] for k, v in (keep or {}).items()}
            if looks_secret(" ".join([seen, *values, *values.values()])):
                return "Error: no passwords, card or ID numbers in the plan"
            parts[number - 1]["seen"] = seen.strip()[:300]
            data["keep"] = {**data.get("keep", {}), **values}
            write_json(self.path, data)
        return self.text()

    def pressed(self, what: str) -> None:
        """Something that cannot be taken back was done in the part being worked on."""
        if not self.path.exists():
            return
        with locked(self.path):
            data = self._load()
            now = next((p for p in data.get("parts", []) if not p["seen"]), None)
            if now is not None:
                now["finals"] = [*now["finals"], what][-10:]
                write_json(self.path, data)

    def was_pressed(self, what: str) -> bool:
        now = next((p for p in self.parts() if not p["seen"]), None)
        return bool(now and what in now["finals"])

    def left(self) -> bool:
        return any(not p["seen"] for p in self.parts())

    def where(self) -> str:
        """For the user: "3개 중 2번째: 메일 쓰기"."""
        parts = self.parts()
        at = next((i for i, p in enumerate(parts) if not p["seen"]), None)
        return "" if at is None else f"{len(parts)}개 중 {at + 1}번째: {parts[at]['do'][:50]}"

    def text(self) -> str:
        """For Claude."""
        data = self._load()
        rows = []
        for i, p in enumerate(data.get("parts", []), 1):
            state = f"done, seen: {p['seen']}" if p["seen"] else f"to do, done when: {p['seen_when']}"
            if p["finals"] and not p["seen"]:
                state += f"; ALREADY PRESSED in it: {', '.join(p['finals'])} - look whether it went through; if you cannot tell, ask the user, never do it again on your own"
            rows.append(f"{i}. {p['do']} [{state}]")
        if data.get("keep"):
            rows.append("values: " + "; ".join(f"{k} = {v}" for k, v in data["keep"].items()))
        return "\n".join(rows)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
