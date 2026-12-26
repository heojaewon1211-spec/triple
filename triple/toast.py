"""A Windows notification of Triple's own, with buttons that work while Triple runs. Windows itself holds it back in a film or a game."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable
from xml.sax.saxutils import escape, quoteattr

APP_ID = "Triple.App"
_alive: list = []  # the ones on the screen: gone with their object they would no longer answer


def xml(title: str, text: str, buttons: list[str]) -> str:
    acts = "".join(f"<action content={quoteattr(b)} arguments=\"{i}\" activationType=\"foreground\"/>" for i, b in enumerate(buttons[:3]))
    clean = "".join(c for c in text if c == "\n" or c >= " ")
    return (f"<toast launch=\"open\"><visual><binding template=\"ToastGeneric\"><text>{escape(title)}</text><text>{escape(clean[:400])}</text></binding></visual>"
            f"<actions>{acts}</actions></toast>")


def _named() -> None:
    """Windows shows the notification under this name and picture; no shortcut in the start menu is needed for it."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "Triple")
        winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(Path(__file__).with_name("appui") / "icon.png"))


def show(title: str, text: str, buttons: list[str] | None = None, pressed: Callable[[int | None], None] | None = None) -> bool:
    """`pressed` gets the number of the button, None for the notification itself. False: it could not be shown this way."""
    if sys.platform != "win32":
        return False
    try:
        from winrt.windows.data.xml.dom import XmlDocument
        from winrt.windows.ui.notifications import ToastActivatedEventArgs, ToastNotification, ToastNotificationManager

        _named()
        doc = XmlDocument()
        doc.load_xml(xml(title, text, buttons or []))
        toast = ToastNotification(doc)

        def activated(sender, args) -> None:
            try:
                said = ToastActivatedEventArgs._from(args).arguments if args is not None else ""
            except (AttributeError, TypeError, OSError):
                said = getattr(args, "arguments", "")
            if pressed is not None:
                pressed(int(said) if str(said).isdigit() else None)

        toast.add_activated(activated)
        _alive.append(toast)
        del _alive[:-10]
        ToastNotificationManager.create_toast_notifier_with_id(APP_ID).show(toast)
        return True
    except Exception as exc:  # noqa: BLE001 - the older way: no buttons
        print(f"[triple] notification: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        from .schedule import _toast

        _toast(text)
        return False
