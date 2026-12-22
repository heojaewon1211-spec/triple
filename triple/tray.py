"""The tray icon for `triple voice` (Windows): live listening on or off, settings, the check, quit.

Uses the optional pystray package (in the `windows` extra). Without it there is simply no icon.
"""

from __future__ import annotations

import math
from typing import Callable

from PIL import Image, ImageDraw

_LIVE, _OFF, _INK = (43, 196, 180), (163, 152, 255), (20, 26, 36)


def tray_image(live: bool) -> Image.Image:
    """Triple's mark, three dots, on a dark round tile: teal while listening, violet when not."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, 61, 61), radius=14, fill=_INK)
    color = _LIVE if live else _OFF
    for i in range(3):
        a = -math.pi / 2 + i * 2 * math.pi / 3
        x, y = 32 + 13 * math.cos(a), 34 + 13 * math.sin(a)
        d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=color)
    return img


class Tray:
    def __init__(self, icon) -> None:
        self._icon = icon

    def refresh(self, live: bool) -> None:
        try:
            self._icon.icon = tray_image(live)
            self._icon.update_menu()
        except Exception:  # noqa: BLE001 - the icon is decoration
            pass

    def stop(self) -> None:
        try:
            self._icon.stop()
        except Exception:  # noqa: BLE001
            pass


def start_tray(is_live: Callable[[], bool], set_live: Callable[[bool], None], open_settings: Callable[[], None],
               run_check: Callable[[], None], quit: Callable[[], None],
               starts_with_windows: Callable[[], bool] | None = None,
               set_starts_with_windows: Callable[[bool], None] | None = None) -> Tray | None:
    """Show the tray icon; None when pystray is not installed or there is no tray."""
    try:
        import pystray
    except Exception:  # noqa: BLE001 - not installed: no icon
        return None
    if pystray is None:
        return None

    holder: dict = {}

    def toggle(icon, item) -> None:
        set_live(not is_live())
        if "tray" in holder:
            holder["tray"].refresh(is_live())

    def settings(icon, item) -> None:
        open_settings()

    def check(icon, item) -> None:
        run_check()

    def startup(icon, item) -> None:
        if set_starts_with_windows is not None and starts_with_windows is not None:
            set_starts_with_windows(not starts_with_windows())

    def leave(icon, item) -> None:
        quit()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("라이브 듣기", toggle, checked=lambda item: bool(is_live()), default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("설정", settings),
        pystray.MenuItem("점검", check),
        *([pystray.MenuItem("Windows 시작 시 켜기", startup, checked=lambda item: bool(starts_with_windows()))]
          if starts_with_windows is not None and set_starts_with_windows is not None else []),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("종료", leave),
    )
    try:
        icon = pystray.Icon("triple", tray_image(bool(is_live())), "Triple - 트리플", menu)
        icon.run_detached()
    except Exception:  # noqa: BLE001 - no notification area (a server, a remote session)
        return None
    holder["tray"] = Tray(icon)
    return holder["tray"]
