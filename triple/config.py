"""Configuration: defaults, overridden by a TOML file, overridden by CLI flags."""

from __future__ import annotations

import os
import sys
import tomllib
from urllib.parse import urlsplit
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
    # What happens when the countdown ends without a click: "cancel" (safe) or "proceed".
    confirm_timeout_action: str = "cancel"
    # Server-side context editing: once the prompt passes `context_trigger_tokens`, older tool
    # results (screenshots) are cleared, keeping the most recent `keep_tool_results`. 0 turns it off.
    keep_tool_results: int = 8
    context_trigger_tokens: int = 60000
    # Long edge of screenshots sent to the model (1080p is a good balance).
    screenshot_long_edge: int = 1920
    # Which display to see and control: 1 = primary, 2 = the next one, ... (see `triple doctor`).
    monitor: int = 1
    hotkey: str = "<ctrl>+<shift>+<space>"
    overlay: bool = True
    speak: bool = False
    # Voice inside the Claude app (triple mcp --voice): the listen tool, plus speak.
    voice: bool = False
    # Longest text the agent may type in one action.
    max_type_chars: int = 1000
    extra_instructions: str = ""
    allowed_apps: tuple[str, ...] = field(default_factory=tuple)
    # Sites `open_shortcut` may open, by name: {"깃허브": "https://github.com"}. http/https only.
    shortcuts: dict[str, str] = field(default_factory=dict)
    # triple voice: local speech-to-text model and language, and whether replies are read aloud.
    voice_model: str = "small"
    voice_language: str = "ko"
    voice_speak_replies: bool = True
    # Live mode (triple voice --always): toggle key, and how long after Triple spoke a follow-up
    # needs no "트리플".
    live_hotkey: str = "<ctrl>+<alt>+l"
    # Opens a box to type a request instead of saying it.
    type_hotkey: str = "<ctrl>+<alt>+t"
    live_window_seconds: float = 10.0
    # The Claude model the voice conversation runs on (a Claude Code alias): fast first.
    voice_claude_model: str = "haiku"
    # Talk while it works: a fast talker (voice_claude_model, no tools) answers at once while a worker
    # (duplex_worker_model, Triple's tools) acts in the background.
    voice_duplex: bool = True
    duplex_worker_model: str = "sonnet"
    # Send the screen with every voice request, so Claude can act without a screenshot round trip.
    voice_attach_screen: bool = True
    # Screenshots sent to Claude: "jpeg" (small, fast) or "png" (exact).
    screenshot_format: str = "jpeg"
    jpeg_quality: int = 80
    # How the real mouse moves to a target: instant | fast | normal | slow (visible, like a person).
    mouse_speed: str = "fast"
    # Windows voice speaking rate, -10 (slow) .. 10 (fast); a little above normal keeps up with the mouse.
    voice_rate: int = 1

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
    if "shortcuts" in values:
        if not isinstance(values["shortcuts"], dict):
            raise ValueError('shortcuts must be a table: [shortcuts] then lines like "name" = "https://..."')
        values["shortcuts"] = {str(k): str(v) for k, v in values["shortcuts"].items()}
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
    if cfg.confirm_timeout_action not in ("cancel", "proceed"):
        raise ValueError('confirm_timeout_action must be "cancel" or "proceed"')
    if cfg.monitor < 1:
        raise ValueError("monitor must be >= 1 (1 = primary display)")
    if cfg.keep_tool_results < 0:
        raise ValueError("keep_tool_results must be >= 0")
    if not 640 <= cfg.screenshot_long_edge <= 2576:
        raise ValueError("screenshot_long_edge must be between 640 and 2576")
    if cfg.screenshot_format not in ("jpeg", "png"):
        raise ValueError('screenshot_format must be "jpeg" or "png"')
    if not 30 <= cfg.jpeg_quality <= 95:
        raise ValueError("jpeg_quality must be between 30 and 95")
    if cfg.mouse_speed not in ("instant", "fast", "normal", "slow"):
        raise ValueError('mouse_speed must be "instant", "fast", "normal" or "slow"')
    if not -10 <= cfg.voice_rate <= 10:
        raise ValueError("voice_rate must be between -10 and 10")
    for name, url in cfg.shortcuts.items():
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"shortcut {name!r} must be an http(s) address with a host, got {url!r}")
