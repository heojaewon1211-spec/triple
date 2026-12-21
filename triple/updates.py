"""Is a newer Triple out? One request to GitHub's latest-release API at most once a day, never in the way.

Nothing about this PC or its user is sent: a plain GET with a User-Agent naming Triple's version.
Offline, rate-limited or odd replies say nothing. `check_updates = false` turns it off.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Callable

from . import __version__
from .config import default_config_path

REPO = "heojaewon1211-spec/triple"
RELEASES = f"https://github.com/{REPO}/releases"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
DAY = 24 * 3600


def _numbers(version: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version.strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def newer(latest: str, current: str) -> bool:
    a, b = _numbers(latest), _numbers(current)
    return bool(a and b and a > b)


def _fetch(url: str) -> str:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": f"triple/{__version__}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310 - a fixed https URL
        return r.read(200_000).decode("utf-8")


def _state_path() -> Path:
    return default_config_path().with_name("update-check.json")


def update_notice(cfg, current: str = __version__, fetch: Callable[[str], str] = _fetch,
                  state: Path | None = None, now: float | None = None) -> str | None:
    """A short Korean sentence when a newer release is out, else None."""
    if not getattr(cfg, "check_updates", True):
        return None
    state = Path(state) if state else _state_path()
    now = time.time() if now is None else now
    seen: dict = {}
    try:
        seen = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if not (isinstance(seen, dict) and "at" in seen and 0 <= now - float(seen["at"]) < DAY):
        try:
            data = json.loads(fetch(API))
            seen = {"at": now, "tag": str(data.get("tag_name", "")), "url": str(data.get("html_url") or RELEASES)}
        except Exception:  # noqa: BLE001 - offline, rate-limited, not JSON: say nothing, try again next time
            return None
        try:
            state.parent.mkdir(parents=True, exist_ok=True)
            state.write_text(json.dumps(seen), encoding="utf-8")
        except OSError:
            pass
    tag = str(seen.get("tag", ""))
    if not newer(tag, current):
        return None
    return f"새 버전이 나왔어요: {tag.lstrip('v')} (지금 {current}). 받기: {seen.get('url') or RELEASES}"
