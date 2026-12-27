"""What this PC can do.

On a slow PC a program needs ten seconds for its window, not two, and what Triple keeps ready costs more than it saves.
There it waits longer before it calls a thing missing, does less at a time and lets go of what is not in use.
"""

from __future__ import annotations

import os
import sys
import time
from functools import lru_cache

PATIENCE = 2.5  # times as long, on a slow PC; what comes sooner is still taken at once
_A_PIECE_S = 0.020  # a fixed piece of work: 5 ms on a PC of 2020, over 20 on a Celeron or with the power saver on


def memory_gb() -> float:
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32), *((n, ctypes.c_uint64) for n in (
                    "total", "free", "page", "page_free", "virtual", "virtual_free", "extended"))]

            s = Status(ctypes.sizeof(Status))
            return s.total / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else 16.0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (OSError, ValueError, AttributeError):
        return 16.0


def cores() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # Windows
        return os.cpu_count() or 4


def a_piece_s() -> float:
    """How long the fixed piece of work takes; the best of five, so that a busy moment does not count."""
    best = 9.0
    for _ in range(5):
        began, x = time.perf_counter(), 0
        for i in range(100_000):
            x += i & 7
        best = min(best, time.perf_counter() - began)
    return best


@lru_cache(maxsize=1)
def _found_slow() -> bool:
    return cores() <= 2 or memory_gb() < 6.5 or a_piece_s() > _A_PIECE_S


def is_slow(cfg=None) -> bool:
    """`slow_pc` in the settings: "yes", "no", or "auto": few cores, little memory, or a slow processor."""
    said = os.environ.get("TRIPLE_SLOW_PC") or getattr(cfg, "slow_pc", "auto")
    return said == "yes" if said in ("yes", "no") else _found_slow()


def patience(cfg=None) -> float:
    return PATIENCE if is_slow(cfg) else 1.0
