"""A plain Windows text field (Edit, or the one of Windows 11's Notepad), spoken to directly.

Long text goes in with one message, as if pasted, without touching the clipboard. Programs that draw their
own fields (browsers, Word) are none of these: there the text is typed.
"""

from __future__ import annotations

_CLASSES = ("Edit", "RichEditD2DPT")
# read-only, digits only, a password, upper or lower case only, disabled: those want real keys
_SPECIAL = 0x0800 | 0x2000 | 0x0020 | 0x0008 | 0x0010 | 0x08000000
_GETTEXT, _GETTEXTLENGTH, _GETSEL, _REPLACESEL, _GETLIMIT = 0x000D, 0x000E, 0x00B0, 0x00C2, 0x00D5
_MOST = 0xFFFF  # EM_GETSEL answers with two 16-bit places


class PlainField:
    def __init__(self, handle, rich: bool, ask) -> None:
        self.handle, self.rich, self._ask = handle, rich, ask

    @classmethod
    def focused(cls) -> PlainField | None:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("active", wintypes.HWND),
                        ("focus", wintypes.HWND), ("capture", wintypes.HWND), ("menu", wintypes.HWND),
                        ("move", wintypes.HWND), ("caret", wintypes.HWND), ("rect", wintypes.RECT)]

        user32 = ctypes.WinDLL("user32")  # its own copy: the types set here are nobody else's
        send = user32.SendMessageTimeoutW
        send.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
                         ctypes.POINTER(ctypes.c_size_t)]
        info = Info(cbSize=ctypes.sizeof(Info))
        if not user32.GetGUIThreadInfo(0, ctypes.byref(info)) or not info.focus:
            return None
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(info.focus), name, 64)
        if name.value not in _CLASSES or user32.GetWindowLongW(wintypes.HWND(info.focus), -16) & _SPECIAL:
            return None

        def ask(message: int, w: int = 0, text=None) -> int | None:
            answer = ctypes.c_size_t()
            pointer = None if text is None else ctypes.cast(text, ctypes.c_void_p)
            done = send(info.focus, message, w, pointer, 0x0002, 3000, ctypes.byref(answer))  # SMTO_ABORTIFHUNG
            return answer.value if done else None

        return cls(info.focus, name.value != "Edit", ask)

    def state(self) -> tuple[str, int, int] | None:
        """(text, start and end of the selection), or None when the field does not say or holds too much."""
        import ctypes

        length = self._ask(_GETTEXTLENGTH)
        if length is None or length >= _MOST:
            return None
        text = ctypes.create_unicode_buffer(length + 1)
        packed = self._ask(_GETSEL)
        if packed is None or self._ask(_GETTEXT, length + 1, text) is None:
            return None
        return text.value, packed & 0xFFFF, (packed >> 16) & 0xFFFF

    def before_caret(self, state: tuple[str, int, int]) -> str:
        text, start, end = state
        if start != end:
            return ""
        if self.rich:  # counts a line break as one
            text = text.replace("\r\n", "\r")
        raw = text.encode("utf-16-le")
        return raw[:2 * end].decode("utf-16-le", "ignore")

    def insert(self, text: str) -> bool:
        """At the cursor. False: nothing was changed, so type it instead."""
        import ctypes

        from .actions import ActionError

        before = self._ask(_GETTEXTLENGTH)
        limit = 0 if self.rich else self._ask(_GETLIMIT)
        units = len(text.encode("utf-16-le")) // 2
        if before is None or limit is None or before + units >= _MOST or (limit and before + units > limit):
            return False
        said = self._ask(_REPLACESEL, 1, ctypes.create_unicode_buffer(text))  # 1: ctrl+z takes it back
        after = self._ask(_GETTEXTLENGTH)
        if said is not None and after == before:
            return False
        if after != before + units:
            raise ActionError("the field took only part of the text; look at the screen")
        return True
