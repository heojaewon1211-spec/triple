"""A helper of Triple's hears its commands on stdin. On Windows a library that looks at stdin while it is being loaded (numpy
does, with its Fortran runtime) waits until the read that is under way there has an end: the next command, however long that
takes. So the pipe is moved out of its way, and what looks at stdin finds nothing there."""
from __future__ import annotations

import os
import sys


def stdin_for_commands() -> None:
    """From here on sys.stdin is the pipe under another number, which nobody else knows; stdin itself is empty."""
    if sys.platform != "win32" or sys.stdin is None:
        return
    try:
        if sys.stdin.isatty():  # typed by hand
            return
        import ctypes
        import msvcrt

        old = sys.stdin
        mine = os.dup(old.fileno())
        nothing = os.open(os.devnull, os.O_RDONLY)
        os.dup2(nothing, 0)
        os.close(nothing)
        kernel = ctypes.WinDLL("kernel32")
        kernel.SetStdHandle.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        kernel.SetStdHandle(0xFFFFFFF6, msvcrt.get_osfhandle(0))  # a program without a console is not told by dup2
        sys.stdin = open(mine, encoding=old.encoding, errors=old.errors)
    except (OSError, ValueError):  # stays as it was
        pass
