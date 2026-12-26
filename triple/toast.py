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


_AGAIN = "".join(f'<selection id="{n}" content="{n}분 뒤에"/>' for n in (5, 10, 30, 60))


def alarm_xml(title: str, text: str, loud: bool) -> str:
    """One that stays until it is answered. "다시 알림" is done by Windows, whether Triple runs or not."""
    clean = "".join(c for c in text if c == "\n" or c >= " ")
    sound = '<audio src="ms-winsoundevent:Notification.Looping.Alarm" loop="true"/>' if loud else '<audio src="ms-winsoundevent:Notification.Reminder"/>'
    return (f"<toast scenario=\"{'alarm' if loud else 'reminder'}\" launch=\"open\"><visual><binding template=\"ToastGeneric\"><text>{escape(title)}</text><text>{escape(clean[:400])}</text></binding></visual>"
            f'<actions><input id="again" type="selection" defaultInput="5">{_AGAIN}</input><action activationType="system" arguments="snooze" hint-inputId="again" content="다시 알림"/>'
            f'<action activationType="system" arguments="dismiss" content="확인"/></actions>{sound}</toast>')


class Ring:
    """Leaves a notification with Windows for a time: it comes then, also when Triple is closed. False: Triple has to say it itself."""

    GROUP = "remind"

    def _notifier(self):
        from winrt.windows.ui.notifications import ToastNotificationManager

        _named()
        return ToastNotificationManager.create_toast_notifier_with_id(APP_ID)

    def set(self, key: str, at, text: str, loud: bool) -> bool:
        if sys.platform != "win32":
            return False
        try:
            from winrt.windows.data.xml.dom import XmlDocument
            from winrt.windows.ui.notifications import ScheduledToastNotification

            from .assistant import calling, name

            doc = XmlDocument()
            doc.load_xml(alarm_xml(name(), calling(text), loud))
            toast = ScheduledToastNotification(doc, at.astimezone())
            toast.tag, toast.group = key, self.GROUP
            self._notifier().add_to_schedule(toast)
            return True
        except Exception as exc:  # noqa: BLE001 - notifications are off, or an older Windows
            print(f"[triple] alarm: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            return False

    def take_away(self, key: str) -> None:
        if sys.platform != "win32":
            return
        try:
            notifier = self._notifier()
            for toast in list(notifier.get_scheduled_toast_notifications()):
                if toast.group == self.GROUP and toast.tag == key:
                    notifier.remove_from_schedule(toast)
        except Exception as exc:  # noqa: BLE001
            print(f"[triple] alarm: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    def waiting(self) -> list[tuple[str, float]]:
        """(which, when) of all that is left with Windows."""
        return [(t.tag, t.delivery_time.timestamp()) for t in self._notifier().get_scheduled_toast_notifications() if t.group == self.GROUP]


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
