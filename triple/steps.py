"""What Triple did, step by step, on this PC only (%APPDATA%\\triple\\steps.jsonl): to see it in the settings
window, and to go on after a failure instead of starting over. Typed text is kept as its length only."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .config import default_config_path
from .filelock import locked
from .memory import looks_secret

KEEP, TRIM_AT = 1000, 400_000
_BAD = ("Blocked", "Error", "The user", "No ", "More than one", "Background mode", "Guide mode", "That is a password")


def steps_path() -> Path:
    return default_config_path().with_name("steps.jsonl")


class StepLog:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else steps_path()

    def add(self, action: str, what: str, result: str, app: str = "") -> None:
        what, result = " ".join(what.split())[:120], " ".join(result.split())[:160]
        row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "action": action, "ok": not result.startswith(_BAD),
               "what": "***" if looks_secret(what) else what, "result": "***" if looks_secret(result) else result}
        if app:
            row["app"] = app
        try:
            with locked(self.path):
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                if self.path.stat().st_size > TRIM_AT:
                    self._write(self.all()[-KEEP:])
        except (OSError, RuntimeError):
            pass  # a record is a convenience: the step itself is done

    def _write(self, rows: list[dict]) -> None:
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        os.replace(tmp, self.path)

    def all(self) -> list[dict]:
        rows = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and "action" in row:
                    rows.append(row)
        except (OSError, UnicodeDecodeError):
            pass
        return rows

    def clear(self) -> None:
        with locked(self.path):
            self.path.unlink(missing_ok=True)

    def trouble(self, limit: int = 5) -> list[tuple[str, int, int]]:
        """[(program, failed, all)] of the recorded steps, the most failures first: where Triple does not do well.
        What the user declined or stopped is no failure."""
        count: dict[str, list[int]] = {}
        for r in self.all():
            app = str(r.get("app") or "")
            if app:
                n = count.setdefault(app, [0, 0])
                n[1] += 1
                n[0] += not r.get("ok", True) and not str(r.get("result", "")).startswith("The user")
        rows = sorted(((a, f, n) for a, (f, n) in count.items() if f), key=lambda x: (-x[1], x[0]))
        return rows[:limit]

    def recent(self, limit: int = 15) -> str:
        rows = self.all()[-limit:]
        if not rows:
            return "No steps recorded yet."
        lines = [f"{r['at']} {'ok  ' if r['ok'] else 'FAIL'} {r['action']} {r['what']}"
                 + ("" if r["ok"] else f": {r['result']}") for r in rows]
        if not rows[-1]["ok"]:
            lines.append("The last step failed. What came before it is done: do not do it again. Look at the screen, "
                         "do that step another way, then go on.")
        return "\n".join(lines)
