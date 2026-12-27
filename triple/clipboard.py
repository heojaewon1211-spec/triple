"""The Windows clipboard, borrowed for a moment: text goes in whole, then the user's own text is put back."""

from __future__ import annotations

import sys
import time

_TEXT, _PICTURES_AND_FILES = 13, (2, 8, 14, 15, 17)  # CF_UNICODETEXT; bitmaps, metafile, files


class Busy(Exception):
    """Another program holds the clipboard, or something is on it that could not be put back."""


def _api():
    import ctypes
    from ctypes import wintypes as w

    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    for fn, args, res in ((user.OpenClipboard, [w.HWND], w.BOOL), (user.CloseClipboard, [], w.BOOL),
                          (user.EmptyClipboard, [], w.BOOL), (user.GetClipboardData, [w.UINT], w.HANDLE),
                          (user.SetClipboardData, [w.UINT, w.HANDLE], w.HANDLE), (user.CountClipboardFormats, [], ctypes.c_int),
                          (user.IsClipboardFormatAvailable, [w.UINT], w.BOOL), (user.GetClipboardSequenceNumber, [], w.DWORD),
                          (user.RegisterClipboardFormatW, [w.LPCWSTR], w.UINT),
                          (kernel.GlobalAlloc, [w.UINT, ctypes.c_size_t], w.HGLOBAL), (kernel.GlobalFree, [w.HGLOBAL], w.HGLOBAL),
                          (kernel.GlobalLock, [w.HGLOBAL], ctypes.c_void_p), (kernel.GlobalUnlock, [w.HGLOBAL], w.BOOL)):
        fn.argtypes, fn.restype = args, res
    return ctypes, user, kernel


class Clipboard:
    def __init__(self) -> None:
        self._ct, self._user, self._kernel = _api()

    def _open(self) -> None:
        for _ in range(20):
            if self._user.OpenClipboard(None):
                return
            time.sleep(0.02)
        raise Busy("another program is using the clipboard")

    def sequence(self) -> int:
        return self._user.GetClipboardSequenceNumber()

    def text(self) -> str | None:
        """The user's text; None when it is empty. Busy when it holds a picture or files: those cannot be put back."""
        self._open()
        try:
            if any(self._user.IsClipboardFormatAvailable(f) for f in _PICTURES_AND_FILES):
                raise Busy("the user has a picture, cells or files on the clipboard")
            if not self._user.IsClipboardFormatAvailable(_TEXT):
                if self._user.CountClipboardFormats():
                    raise Busy("the user has something on the clipboard that is not text")
                return None
            handle = self._user.GetClipboardData(_TEXT)
            at = self._kernel.GlobalLock(handle) if handle else None
            if not at:
                raise Busy("the clipboard cannot be read")
            try:
                return self._ct.wstring_at(at)
            finally:
                self._kernel.GlobalUnlock(handle)
        finally:
            self._user.CloseClipboard()

    def put(self, text: str | None) -> None:
        """Not kept in the clipboard history (win+v) nor sent to the user's other PCs."""
        self._open()
        try:
            self._user.EmptyClipboard()
            if text is None:
                return
            for name in ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
                         "CanUploadToCloudClipboard"):
                self._set(self._user.RegisterClipboardFormatW(name), b"\0\0\0\0")
            self._set(_TEXT, text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le", "surrogatepass") + b"\0\0")
        finally:
            self._user.CloseClipboard()

    def _set(self, kind: int, raw: bytes) -> None:
        block = self._kernel.GlobalAlloc(0x0002, len(raw))
        at = self._kernel.GlobalLock(block) if block else None
        if not at:
            raise Busy("no room on the clipboard")
        self._ct.memmove(at, raw, len(raw))
        self._kernel.GlobalUnlock(block)
        if not self._user.SetClipboardData(kind, block):
            self._kernel.GlobalFree(block)
            raise Busy("the clipboard did not take the text")


def put_picture(img) -> None:
    """A picture on the clipboard, to be put into a chat, a document or a mail with ctrl+v."""
    import io

    raw = io.BytesIO()
    img.convert("RGB").save(raw, "BMP")
    board = Clipboard()
    board._open()
    try:
        board._user.EmptyClipboard()
        board._set(8, raw.getvalue()[14:])  # CF_DIB: a .bmp without the head of the file
    finally:
        board._user.CloseClipboard()


def paste(text: str, press, clipboard=None, wait_s: float = 0.35) -> None:
    """Put `text` where the cursor is with ctrl+v (`press`), then give the user their own text back."""
    if clipboard is None:
        if sys.platform != "win32":
            raise Busy("only on Windows")
        clipboard = Clipboard()
    before = clipboard.text()
    clipboard.put(text)
    ours = clipboard.sequence()
    try:
        press()
        time.sleep(wait_s)  # the program reads it when it gets to the key
    finally:
        if clipboard.sequence() == ours:  # else the user has copied something since: that stays
            clipboard.put(before)
