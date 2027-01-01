"""Configuration: defaults, overridden by a TOML file, overridden by CLI flags."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from urllib.parse import urlsplit

if sys.version_info >= (3, 11):
    import tomllib
else:  # Python 3.10 has no tomllib: the same parser, as a package
    import tomli as tomllib


def default_config_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "triple" / "config.toml"
    return Path.home() / ".config" / "triple" / "config.toml"


# Sites that open by name ("트리플, 이메일 열어줘"). http/https only; add or replace under [shortcuts].
DEFAULT_SHORTCUTS = {
    "이메일": "https://mail.google.com",
    "지메일": "https://mail.google.com",
    "캘린더": "https://calendar.google.com",
    "구글 드라이브": "https://drive.google.com",
    "구글": "https://www.google.com",
    "네이버": "https://www.naver.com",
    "유튜브": "https://www.youtube.com",
    "깃허브": "https://github.com",
    "지도": "https://maps.google.com",
    "번역": "https://translate.google.com",
}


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
    shortcuts: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SHORTCUTS))
    # triple voice: local speech-to-text model and language, and whether replies are read aloud.
    voice_model: str = "small"
    voice_language: str = "ko"
    # Tell Whisper Triple's words (an example call, the site and app names) so it writes them right more often.
    voice_hint: bool = True
    # A small Whisper model checks "트리플" while you speak; talk not meant for Triple skips the big model.
    wake_gate: bool = True
    # The voice that reads replies: "windows" (on this PC) or "edge" (Microsoft's natural neural voice;
    # each sentence is sent to Microsoft to be spoken, so it is off unless chosen). voice_name picks an
    # Edge voice, e.g. "ko-KR-InJoonNeural"; empty is ko-KR-SunHiNeural.
    voice_engine: str = "windows"
    voice_name: str = ""
    wake_gate_model: str = "tiny"
    # Say when a newer Triple is out: one request to GitHub's latest-release API at most once a day.
    check_updates: bool = True
    voice_speak_replies: bool = True
    # Say a short "네." the moment a request is understood, before Claude's first words arrive.
    voice_ack: bool = True
    # triple voice starts listening all the time (answers when called "트리플"); false = hold-to-talk only.
    voice_always: bool = True
    # Live mode: toggle key, and how long after Triple spoke a follow-up
    # needs no "트리플".
    live_hotkey: str = "<ctrl>+<alt>+l"
    # Opens a box to type a request instead of saying it.
    type_hotkey: str = "<ctrl>+<alt>+t"
    live_window_seconds: float = 10.0
    # Quiet (ms) after which live listening takes a sentence as finished.
    live_end_ms: int = 540
    # Live: transcribe during the first live_early_ms of the closing pause, and end at once when the words
    # already read as a finished sentence (0 turns it off).
    live_early_ms: int = 260
    # How much sound Whisper works on at least, in seconds (30 is its own way: three times as slow on a CPU).
    voice_window_s: float = 7.0
    # While speaking: the words so far are transcribed about this often, so a registered site named
    # after "트리플" opens the moment it is heard (`triple voice` only; 0 turns it off).
    live_partial_ms: int = 400
    # The same on a GPU (NVIDIA), which can afford it more often; 0 keeps live_partial_ms.
    live_partial_gpu_ms: int = 250
    # 1.5.6: what can be taken back (open, switch, scroll) is done while the user is still speaking, as soon as
    # its verb is heard: "크롬 들어가서 이메일에 들어간 후 ...".
    early_actions: bool = True
    head_start: bool = True  # 1.7.0: the first steps are done while Claude is still writing the rest
    live_sees: bool = True  # 1.7.0: in a live talk Claude gets the screen with your words when it changed since the last time
    phone_asks: bool = True  # the user's own phone, connected with a code, may ask this PC for things
    keep_repeated: bool = True  # the same words done the same way twice: done at once from then on
    # 1.5.8: a small streaming model (about 133 MB, once) hears "크롬 들어가서" about a second sooner than Whisper. It
    # only opens exactly known names; Whisper's words decide at the end of the sentence.
    fast_ears: bool = True
    # A button whose exact name is on the screen is pressed the same way, after a short wait for "말고" or "마".
    # Never early: paying, deleting, sending, two buttons of one name.
    spoken_click: bool = True
    spoken_click_confirm_ms: int = 300
    # A button at the end of a sentence waits this long for the user to speak on: "로그인 눌러 줘." ... "아니 취소".
    spoken_click_hold_ms: int = 200
    # The Claude model the voice conversation runs on (a Claude Code alias): fast first.
    voice_claude_model: str = "haiku"
    # Talk while it works: a fast talker (voice_claude_model, no tools) answers at once while a worker
    # (duplex_worker_model, Triple's tools) acts in the background.
    voice_duplex: bool = True
    duplex_worker_model: str = "sonnet"
    # How much Claude thinks before answering: the talker little, the worker more (low .. max).
    voice_effort: str = "low"
    duplex_worker_effort: str = "medium"
    # Milliseconds between typed characters.
    type_delay_ms: float = 8.0
    # Send the screen with every voice request, so Claude can act without a screenshot round trip.
    voice_attach_screen: bool = True
    # Screenshots sent to Claude: "jpeg" (small, fast) or "png" (exact).
    screenshot_format: str = "jpeg"
    # Return the screen with every real action (click, type, key, scroll, drag), so Claude sees the result
    # without another screenshot call: one model turn less per step. Waits action_settle_ms first.
    action_screenshots: bool = True
    action_settle_ms: int = 300
    # 0.2.1: rather than a fixed pause, watch the screen until it stops changing (a live view), at most
    # this long; 0 goes back to the fixed action_settle_ms.
    action_settle_max_ms: int = 2000
    # 0.2.2: after an action send only what changed when it is a small part of the screen, and no picture
    # when nothing changed (less for Claude to read: faster answers). false sends the whole screen each time.
    action_changed_only: bool = True
    # 0.2.4: watch the screen this many times a second while Triple acts (as close to video as Claude can
    # use): Claude hears what changed while it was thinking, and recent_changes shows the key frames.
    # 0 turns it off.
    screen_watch_fps: float = 5.0
    # 1.5.6: a change of at least this share of the screen (another window, a page that finished loading, a popup) goes
    # along with the next answer to Claude as a new picture, where there would be none. 0: only its words.
    screen_watch_size: float = 0.05
    # 2.7.1: a slow PC is waited for longer and given less to do at a time. "auto" looks at the PC itself; "yes" or "no".
    slow_pc: str = "auto"
    # A tray icon while `triple voice` runs (Windows): live listening, settings, check, quit.
    tray: bool = True
    jpeg_quality: int = 80
    # How the real mouse moves to a target: instant | fast | normal | slow (visible, like a person).
    mouse_speed: str = "fast"
    # 1.4: before a click or press, read what is there; paying, deleting, sending and publishing ask on screen
    # even when Claude forgot to. The card waits this long (confirm_seconds when that is longer).
    confirm_final_presses: bool = True
    confirm_final_seconds: float = 10.0
    # 2.7: moving money and the pages and programs of banks. "never": Triple presses and types nothing there, the user
    # does. "ask": like any other press that cannot be taken back.
    bank_presses: str = "never"
    # Black out password fields in every screenshot Claude gets (Windows UI Automation).
    mask_passwords: bool = True
    # 2.9: the windows of banks are black too and their words are not told, until the user says yes to that on screen (not with bank_presses = "ask").
    mask_banks: bool = True
    # Private mode: when set (e.g. "notepad.exe"), Claude sees only that app's windows; the rest is black.
    private_app: str = ""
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
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))  # Notepad may put a BOM first
    except ValueError as exc:  # a mistake in the file, or not UTF-8: name the file
        raise ValueError(f"{path}: {exc}") from exc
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
        # your [shortcuts] add to the built-in sites; the same name replaces one
        values["shortcuts"] = {**DEFAULT_SHORTCUTS, **{str(k): str(v) for k, v in values["shortcuts"].items()}}
    cfg = replace(cfg, **values)
    validate(cfg)
    return cfg


def validate(cfg: Config) -> None:
    if cfg.voice_engine not in ("windows", "edge"):
        raise ValueError(f'voice_engine must be "windows" or "edge", got {cfg.voice_engine!r}')
    if cfg.effort not in _VALID_EFFORT:
        raise ValueError(f"effort must be one of {sorted(_VALID_EFFORT)}, got {cfg.effort!r}")
    if not 0 <= cfg.spoken_click_hold_ms <= 1000:
        raise ValueError("spoken_click_hold_ms must be between 0 and 1000")
    if not 0 <= cfg.spoken_click_confirm_ms <= 3000:
        raise ValueError("spoken_click_confirm_ms must be between 0 and 3000")
    if not 5 <= cfg.voice_window_s <= 30:
        raise ValueError("voice_window_s must be from 5 to 30")
    if not 0 <= cfg.screen_watch_size <= 1:
        raise ValueError("screen_watch_size must be between 0 and 1 (a share of the screen)")
    if cfg.max_steps < 1:
        raise ValueError("max_steps must be >= 1")
    if not 0 <= cfg.confirm_seconds <= 60:
        raise ValueError("confirm_seconds must be between 0 and 60")
    if not 0 <= cfg.confirm_final_seconds <= 60:
        raise ValueError("confirm_final_seconds must be between 0 and 60")
    if cfg.bank_presses not in ("never", "ask"):
        raise ValueError('bank_presses must be "never" or "ask"')
    if cfg.confirm_timeout_action not in ("cancel", "proceed"):
        raise ValueError('confirm_timeout_action must be "cancel" or "proceed"')
    if cfg.slow_pc not in ("auto", "yes", "no"):
        raise ValueError('slow_pc must be "auto", "yes" or "no"')
    if cfg.monitor < 1:
        raise ValueError("monitor must be >= 1 (1 = primary display)")
    if cfg.keep_tool_results < 0:
        raise ValueError("keep_tool_results must be >= 0")
    if not 640 <= cfg.screenshot_long_edge <= 2576:
        raise ValueError("screenshot_long_edge must be between 640 and 2576")
    for name in ("voice_effort", "duplex_worker_effort"):
        if getattr(cfg, name) not in _VALID_EFFORT:
            raise ValueError(f"{name} must be one of {sorted(_VALID_EFFORT)}")
    if not 250 <= cfg.live_end_ms <= 2000:
        raise ValueError("live_end_ms must be between 250 and 2000")
    if cfg.live_partial_gpu_ms and not 250 <= cfg.live_partial_gpu_ms <= 3000:
        raise ValueError("live_partial_gpu_ms must be 0, or from 250 to 3000")
    if cfg.live_partial_ms and not 400 <= cfg.live_partial_ms <= 3000:
        raise ValueError("live_partial_ms must be 0, or from 400 to 3000")
    if cfg.live_early_ms and not 100 <= cfg.live_early_ms <= cfg.live_end_ms - 60:
        raise ValueError("live_early_ms must be 0, or from 100 to 60 ms under live_end_ms")
    if not 0 <= cfg.type_delay_ms <= 100:
        raise ValueError("type_delay_ms must be between 0 and 100")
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


def fastest(cfg: Config) -> Config:
    """The Fastest preset: both agents on Haiku thinking little, the mouse jumps, typing and speech hurry."""
    return replace(cfg, voice_claude_model="haiku", duplex_worker_model="haiku", voice_effort="low",
                   duplex_worker_effort="low", mouse_speed="instant", voice_rate=max(cfg.voice_rate, 3),
                   type_delay_ms=min(cfg.type_delay_ms, 2.0), live_end_ms=min(cfg.live_end_ms, 420),
                   live_early_ms=min(cfg.live_early_ms, 220) if cfg.live_early_ms else 0)


def settings_template() -> str:
    """The commented settings file that ships with Triple (triple/config.example.toml)."""
    return (Path(__file__).with_name("config.example.toml")).read_text(encoding="utf-8")


def _commented(template: str) -> str:
    """Every setting turned off with a leading #, explanations kept: a new file changes nothing."""
    lines = []
    for line in template.splitlines():
        stripped = line.strip()
        lines.append(line if not stripped or stripped.startswith("#") else f"# {line}")
    return "\n".join(lines) + "\n"


def _open_in_editor(path: Path) -> None:
    if sys.platform == "win32":
        import subprocess

        subprocess.Popen(["notepad.exe", str(path)])
    else:
        import webbrowser

        webbrowser.open(path.as_uri())


def open_config(path: Path | None = None, opener=_open_in_editor) -> Path:
    """`triple config`: make the settings file if there is none (every setting explained, all off), open it."""
    path = Path(path) if path else default_config_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_commented(settings_template()), encoding="utf-8")
    opener(path)
    return path


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    raise ValueError(f"cannot save {value!r} from the settings window")


def save_settings(values: dict, path: Path | None = None) -> Path:
    """Change settings in config.toml in place (the settings window): a line `key = ...` or `# key = ...` gets
    the new value and keeps its comment; others go above the first [table]. Checked before it is written."""
    import re

    path = Path(path) if path else default_config_path()
    known = {f.name for f in fields(Config)}
    bad = sorted(set(values) - known)
    if bad:
        raise ValueError(f"unknown settings: {', '.join(bad)}")
    old = path.read_text(encoding="utf-8-sig") if path.exists() else _commented(settings_template())
    lines = old.splitlines()
    table = next((i for i, line in enumerate(lines) if line.strip().startswith("[")), len(lines))
    for key, value in values.items():
        new = f"{key} = {_toml_value(value)}"
        pattern = re.compile(rf"^#?\s*{re.escape(key)}\s*=\s*(\"(?:[^\"\\\\]|\\\\.)*\"|[^#]*?)(\s*#.*)?$")
        for i, line in enumerate(lines[:table]):
            m = pattern.match(line.strip())
            if m:
                comment = m.group(2) or ""
                lines[i] = new + comment
                break
        else:
            lines.insert(table, new)
            table += 1
    text = "\n".join(lines) + "\n"
    data = tomllib.loads(text)  # raises on broken TOML
    cfg = replace(Config(), **{k: v for k, v in data.items() if k in known and k not in ("shortcuts", "allowed_apps")})
    validate(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
