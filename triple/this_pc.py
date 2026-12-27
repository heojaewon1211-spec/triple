"""What people ask about their own PC, answered from Windows itself: at once, and without Claude."""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import struct
import subprocess
import sys
import time

_MINE = r"(?:(?:지금|현재|내|이|우리|컴퓨터|노트북|데스크탑|데스크톱|피씨|피시|pc|시스템)(?:의|가|이|은|는)?\s*)*"
_THE_PC = r"(?:(?:지금|내|이|우리)\s*)*(?:컴퓨터|노트북|데스크탑|데스크톱|피씨|피시|pc|윈도우)"
_TELL = r"\s*(?:이?야|이?지|이?에요|예요|이?냐|인가요?|인지)?\s*(?:좀\s*)?(?:알려\s?줘|보여\s?줘|말해\s?줘|확인해\s?줘|봐\s?줘)?요?$"
_ASKED = {
    "slow": (rf"^{_THE_PC}(?:가|이|는|은)?\s*(?:지금\s*)?(?:왜|뭐\s?때문에|무엇\s?때문에|어째서)\s*(?:이렇게\s*|이리\s*|자꾸\s*|갑자기\s*)*(?:느려|느린|버벅|렉|끊겨|무거워|뜨거워|시끄러)\S*(?:\s*(?:거|건|것)\S*)?{_TELL}",
             rf"^{_THE_PC}(?:가|이)?\s*(?:너무|갑자기|자꾸|엄청|많이|좀)\s*(?:느려|버벅|렉|무거워)\S*$",
             rf"^{_MINE}(?:뭐가|무엇이|무슨\s?프로그램이|어떤\s?프로그램이|누가)\s*(?:제일|가장)?\s*(?:많이\s*)?(?:(?:메모리|램|cpu|씨피유)(?:를|을)?\s*)?(?:제일|가장)?\s*(?:많이\s*)?(?:잡아\s?먹|차지하|먹고|쓰고|쓰는|사용하)\S*(?:\s*(?:있\S*|거\S*|건\S*|중이\S*))?{_TELL}",
             rf"^{_MINE}(?:cpu|씨피유|시피유)(?:가|이|는|은|를|을)?\s*(?:사용량|사용률|점유율|얼마나|몇)\S*\s*(?:얼마나|얼마|몇\s?(?:%|퍼센트|프로)|써|쓰고|쓰는|돼|되|있|뭐)?\S*(?:\s*(?:돼|되|써|쓰|있)\S*)?{_TELL}"),
    "memory": (rf"^{_MINE}(?:메모리|램|ram)(?:가|이|는|은|를|을)?\s*(?:사용량|사용률|용량|상태|얼마나|얼마|몇\s?(?:기가|gb|%|퍼센트|프로))(?:가|이|는|은)?\s*(?:얼마나|얼마|몇\s?(?:기가|gb|%|퍼센트|프로)|남았|써|쓰고|쓰는|돼|되|있)?\S*(?:\s*(?:남았|있|써|쓰고|돼|되)\S*)?{_TELL}",),
    "version": (rf"^(?:지금|내|이|우리)?\s*(?:컴퓨터\s*|노트북\s*|pc\s*)?(?:윈도우|윈도우즈|windows)(?:가|이|는|은)?\s*(?:버전(?:이|은|가)?\s*(?:뭐|몇|어떻게\s?돼)?|몇\s?(?:버전)?|(?:10|11)(?:이야|야|인가)\s*(?:10|11)?)\S*{_TELL}",),
    "address": (rf"^{_MINE}(?:아이피|ip)\s*(?:주소)?(?:가|이|는|은|를|을)?\s*(?:뭐|몇|어떻게\s?돼)?\S*{_TELL}",),
    "wifi": (r"^(?:지금\s*|내\s*|현재\s*)*(?:무슨|어떤|어느)\s*와이파이(?:에|를|을)?\s*(?:연결|쓰|써|사용|잡|물려)\S*(?:\s*(?:돼|되|있|중)\S*)?" + _TELL,
             r"^(?:지금\s*|현재\s*)*(?:연결된\s*|쓰는\s*)?와이파이\s*(?:이름|명)(?:이|은|을)?\s*(?:뭐)?\S*" + _TELL),
    "since": (rf"^{_THE_PC}(?:를|을)?\s*(?:켠|켜진|킨)\s?지\s*(?:얼마나|몇\s?시간)\S*(?:\s*(?:됐|되었|지났)\S*)?{_TELL}", rf"^{_THE_PC}(?:를|을)?\s*언제\s*(?:켰|켜졌|킨)\S*(?:\s*거\S*)?{_TELL}"),
    "parts": (rf"^{_THE_PC}(?:의)?\s*(?:사양|스펙|성능|부품)(?:이|은|을)?\s*(?:어떻게\s?돼|어떻게\s?되|뭐|어때)?\S*{_TELL}",),
}
_ASKED = {what: [re.compile(p, re.I) for p in ways] for what, ways in _ASKED.items()}
_GB = 1024 ** 3


def asked(said: str) -> str:
    """Which of _ASKED it is, "" for none."""
    said = " ".join(said.split()).strip(" .!?~")
    return next((what for what, ways in _ASKED.items() if len(said) <= 40 and any(w.match(said) for w in ways)), "")


def _memory() -> tuple[float, float]:
    """(all of it, what is free), in GB."""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in "abcdefg")]

    s = Status(ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        raise OSError("Windows does not say")
    return s.a / _GB, s.b / _GB


def _running(raw: bytes, base: int) -> dict[int, tuple[str, int, int]]:
    """{process: (its program, the time it has worked in 100 ns, its own memory)} from Windows' list of all of them (64 bit)."""
    found, at = {}, 0
    while True:
        after, _, memory = struct.unpack_from("<IIQ", raw, at)
        user, kernel, length = struct.unpack_from("<QQH", raw, at + 40)
        where, pid = struct.unpack_from("<Q", raw, at + 64)[0], struct.unpack_from("<Q", raw, at + 80)[0]
        name = raw[where - base: where - base + length].decode("utf-16-le", "replace") if where >= base else ""
        if pid and name:
            found[pid] = (name, user + kernel, memory)
        if not after:
            return found
        at += after


def _all_running() -> dict[int, tuple[str, int, int]]:
    import ctypes

    size, need = 1 << 20, ctypes.c_ulong()
    for _ in range(6):
        room = ctypes.create_string_buffer(size)
        status = ctypes.windll.ntdll.NtQuerySystemInformation(5, room, size, ctypes.byref(need)) & 0xFFFFFFFF
        if status == 0:
            return _running(room.raw, ctypes.addressof(room))
        if status != 0xC0000004:  # not only too small
            break
        size = max(size * 2, need.value + 65536)
    raise OSError("Windows does not list what is running")


def busiest(before: dict, after: dict, seconds: float, processors: int) -> tuple[int, list[tuple[str, int, float]]]:
    """(how much of the processor works, [(program, its share of it, its memory in GB)], the heaviest first): all processes of a program together."""
    work: dict[str, int] = {}
    memory: dict[str, int] = {}
    for pid, (name, spent, own) in after.items():
        was = before.get(pid, (name, spent, 0))
        work[name] = work.get(name, 0) + (max(0, spent - was[1]) if was[0] == name else 0)
        memory[name] = memory.get(name, 0) + own
    whole = max(1e-9, seconds * 1e7 * max(1, processors))
    rows = [(name, round(100 * work[name] / whole), memory[name] / _GB) for name in after and work]
    rows.sort(key=lambda r: (r[1] + r[2] * 8, r[2]), reverse=True)
    return min(100, round(100 * sum(work.values()) / whole)), rows


def _called(exe: str) -> str:
    from .apps import ALIASES

    if exe.lower() in ("svchost.exe", "system", "dwm.exe", "msmpeng.exe", "memcompression", "memory compression", "searchindexer.exe", "tiworker.exe"):
        return {"dwm.exe": "윈도우 화면", "msmpeng.exe": "윈도우 백신", "searchindexer.exe": "윈도우 검색", "tiworker.exe": "윈도우 업데이트"}.get(exe.lower(), "윈도우")
    return next((key for key, (_, command) in ALIASES.items() if command.casefold() == exe.casefold()), re.sub(r"\.exe$", "", exe, flags=re.I))


def _slow() -> str:
    before, at = _all_running(), time.perf_counter()
    time.sleep(0.5)
    after, spent = _all_running(), time.perf_counter() - at
    load, rows = busiest(before, after, spent, os.cpu_count() or 1)
    whole, free = _memory()
    top = ", ".join(f"{_called(name)}({f'CPU {cpu}%, ' if cpu >= 1 else ''}메모리 {f'{gb:.1f}GB' if gb >= 1 else f'{gb * 1024:.0f}MB'})" for name, cpu, gb in rows[:3])
    used = round(100 * (whole - free) / whole)
    why = "메모리가 거의 찼어요." if used >= 88 else "CPU가 바빠요." if load >= 75 else "지금은 여유가 있어요."
    return f"{why} CPU {load}%, 메모리 {used}% 쓰는 중이고, 많이 쓰는 것은 {top}이에요."


def _version() -> tuple[str, int]:
    import winreg

    build = sys.getwindowsversion().build
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
        def value(name: str) -> str:
            try:
                return str(winreg.QueryValueEx(key, name)[0])
            except OSError:
                return ""

        name = value("ProductName") or f"Windows {platform.release()}"
        return (name.replace("Windows 10", "Windows 11") if build >= 22000 else name) + (f" {value('DisplayVersion')}" if value("DisplayVersion") else ""), build


def _own_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # nothing is sent: only which way it would go
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return ""


def _wifi() -> str:
    r = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=6, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for enc in ("utf-8", "cp949"):
        try:
            text = r.stdout.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = r.stdout.decode("cp949", "replace")
    hit = re.search(r"^\s*SSID\s*:\s*(\S.*?)\s*$", text, re.M)
    return hit[1] if hit else ""


def _long(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, hours, minutes = minutes // 1440, minutes % 1440 // 60, minutes % 60
    return " ".join([f"{days}일"] * bool(days) + [f"{hours}시간"] * bool(hours) + [f"{minutes}분"] * (not days and bool(minutes) or not (days or hours)))


def _since() -> str:
    import ctypes

    ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return f"컴퓨터를 켠 지 {_long(ctypes.windll.kernel32.GetTickCount64() / 1000)} 됐어요."


def _parts() -> str:
    import winreg

    def value(path: str, name: str) -> str:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                return " ".join(str(winreg.QueryValueEx(key, name)[0]).split())
        except OSError:
            return ""

    cpu = value(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString") or platform.processor()
    graphics = value(r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0000", "DriverDesc")
    disk = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    return "\n".join(["이 PC 사양이에요.", f"- CPU: {cpu} ({os.cpu_count()}스레드)", f"- 메모리: {_memory()[0]:.0f}GB", *([f"- 그래픽: {graphics}"] if graphics else []),
                      f"- 디스크: {disk.total / _GB:,.0f}GB 중 {disk.free / _GB:,.0f}GB 남음", f"- {_version()[0]}"])


def told(what: str) -> str:
    """The answer in a sentence, "" when Windows does not say."""
    if sys.platform != "win32":
        return ""
    from .answers import _ends_closed

    try:
        if what == "slow":
            return _slow()
        if what == "memory":
            whole, free = _memory()
            return f"메모리 {whole:.0f}GB 중 {whole - free:.1f}GB 쓰고 있고, {free:.1f}GB 남았어요."
        if what == "version":
            name, build = _version()
            return f"{name}{'이에요' if _ends_closed(name) else '예요'}. (빌드 {build})"
        if what == "address":
            own = _own_address()
            return f"이 PC의 주소는 {own}{'이에요' if _ends_closed(own) else '예요'}. (집이나 회사 안에서 쓰는 주소)" if own else "인터넷에 연결되어 있지 않아요."
        if what == "wifi":
            name = _wifi()
            return f"‘{name}’에 연결되어 있어요." if name else "와이파이에 연결되어 있지 않거나, 윈도우가 이름을 알려 주지 않아요."
        if what == "since":
            return _since()
        if what == "parts":
            return _parts()
    except (OSError, AttributeError, struct.error, subprocess.SubprocessError):
        pass
    return ""
