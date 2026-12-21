"""Safety gate: decides whether an action runs, needs the user's confirmation, or is blocked."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Verdict(Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    BLOCK = "block"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str = ""


ALLOW = Decision(Verdict.ALLOW)

# Key combinations that are never sent (lock screen, secure attention, force quit).
_BLOCKED_COMBOS = {
    frozenset({"super", "l"}),
    frozenset({"ctrl", "alt", "delete"}),
    frozenset({"ctrl", "shift", "escape"}),
}

# Key combinations that close, quit or run things: always ask first.
_CONFIRM_COMBOS = {
    frozenset({"alt", "f4"}),
    frozenset({"ctrl", "w"}),
    frozenset({"ctrl", "q"}),
    frozenset({"ctrl", "shift", "w"}),
    frozenset({"super", "r"}),
    frozenset({"shift", "delete"}),
    frozenset({"super", "x"}),
}

_KEY_ALIASES = {
    "control": "ctrl",
    "cmd": "super",
    "win": "super",
    "windows": "super",
    "meta": "super",
    "del": "delete",
    "esc": "escape",
    "return": "enter",
    "option": "alt",
    "alt_gr": "alt",
    "altgr": "alt",
}

# Text that looks like a destructive or obfuscated shell command.
_DANGEROUS_TEXT = [
    (re.compile(r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r", re.I), "recursive force delete"),
    (re.compile(r"\bformat\s+[a-z]:", re.I), "disk formatting"),
    (re.compile(r"\bdiskpart\b", re.I), "disk formatting"),
    (re.compile(r"\bremove-item\b.*-recurse", re.I), "recursive delete"),
    (re.compile(r"\b(rd|rmdir)\s+/s", re.I), "recursive delete"),
    (re.compile(r"\bdel\s+/[a-z]*[sq]", re.I), "bulk delete"),
    (re.compile(r"-e(nc(odedcommand)?)?\s+[A-Za-z0-9+/=]{20,}", re.I), "encoded PowerShell"),
    (re.compile(r"(iwr|irm|invoke-webrequest|invoke-restmethod|curl|wget)\b[^|]*\|\s*(iex|invoke-expression|sh|bash|powershell)", re.I), "piped download-and-run"),
    (re.compile(r"\breg\s+delete\b", re.I), "registry delete"),
    (re.compile(r"\bvssadmin\b.*delete", re.I), "shadow copy delete"),
]


def _key(part: str) -> str:
    """One key the way the gate compares it: Super_L, super_r and win are all 'super'."""
    part = part.strip().lower()
    for side in ("_l", "_r"):
        if part.endswith(side) and len(part) > 2:
            part = part[: -len(side)]
    return _KEY_ALIASES.get(part, part)


def normalize_combo(text: str) -> frozenset[str]:
    return frozenset(_key(p) for p in text.split("+") if p.strip())


class SafetyGate:
    def __init__(self, max_type_chars: int = 1000) -> None:
        self.max_type_chars = max_type_chars

    def check(self, name: str, params: dict) -> Decision:
        # Keys pressed on their own, or held as modifiers of a click, scroll or drag: a blocked combination
        # inside a longer one (super+l+x, or a click with super+l) is still blocked.
        if name in ("key", "hold_key") or (name != "type" and params.get("text")):
            combo = normalize_combo(str(params.get("text", "")))
            if any(blocked <= combo for blocked in _BLOCKED_COMBOS):
                return Decision(Verdict.BLOCK, f"'{params.get('text')}' is never sent")
            if any(risky <= combo for risky in _CONFIRM_COMBOS):
                return Decision(Verdict.CONFIRM, f"press {params.get('text')}")
        if name == "type":
            text = str(params.get("text", ""))
            if len(text) > self.max_type_chars:
                return Decision(Verdict.BLOCK, f"text longer than {self.max_type_chars} characters")
            for pattern, label in _DANGEROUS_TEXT:
                if pattern.search(text):
                    return Decision(Verdict.CONFIRM, f"type text that looks like {label}")
        return ALLOW
