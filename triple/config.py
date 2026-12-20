"""Configuration: defaults, overridden by a TOML file, overridden by CLI flags."""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path


def default_config_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "triple" / "config.toml"
    return Path.home() / ".config" / "triple" / "config.toml"


@dataclass(frozen=True)
class Config:
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    max_tokens: int = 32000
    max_steps: int = 40
    # Dry run is the default: actions are drawn on the overlay but never sent.
    live: bool = False
    # Seconds the confirmation pill counts down before a consequential action.
    confirm_seconds: float = 4.0
    # Long edge of screenshots sent to the model (1080p is a good balance).
    screenshot_long_edge: int = 1920
    hotkey: str = "<ctrl>+<shift>+<space>"
    overlay: bool = True
    speak: bool = False
    # Longest text the agent may type in one action.
    max_type_chars: int = 1000
    extra_instructions: str = ""
    allowed_apps: tuple[str, ...] = field(default_factory=tuple)

    def with_overrides(self, **kwargs) -> "Config":
        clean = {k: v for k, v in kwargs.items() if v is not None}
        return replace(self, **clean)


_VALID_EFFORT = {"low", "medium", "high", "xhigh", "max"}


def load_config(path: Path | None = None) -> Config:
    path = path or default_config_path()
    cfg = Config()
    if not path.exists():
        return cfg
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    known = {f.name for f in fields(Config)}
    unknown = sorted(set(data) - known)
    if unknown:
        print(f"[triple] ignoring unknown config keys: {', '.join(unknown)}", file=sys.stderr)
    values = {k: v for k, v in data.items() if k in known}
    if "allowed_apps" in values:
        values["allowed_apps"] = tuple(values["allowed_apps"])
    cfg = replace(cfg, **values)
    validate(cfg)
    return cfg


def validate(cfg: Config) -> None:
    if cfg.effort not in _VALID_EFFORT:
        raise ValueError(f"effort must be one of {sorted(_VALID_EFFORT)}, got {cfg.effort!r}")
    if cfg.max_steps < 1:
        raise ValueError("max_steps must be >= 1")
    if not 0 <= cfg.confirm_seconds <= 60:
        raise ValueError("confirm_seconds must be between 0 and 60")
    if not 640 <= cfg.screenshot_long_edge <= 2576:
        raise ValueError("screenshot_long_edge must be between 640 and 2576")
