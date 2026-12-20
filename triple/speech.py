"""Text-to-speech for the `speak` tool: local, no API key, and cut off at once by Esc Esc."""

from __future__ import annotations

import subprocess
import sys
import time
from typing import Callable, Protocol

MAX_SPEAK_CHARS = 200

# The text arrives on stdin, so nothing the model writes is ever parsed as PowerShell.
_PS_SCRIPT = (
    "[Console]::InputEncoding = [Text.Encoding]::UTF8; "
    "$t = [Console]::In.ReadToEnd(); "
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'ko-KR' } | Select-Object -First 1; "
    "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
    "$s.Speak($t)"
)


class Speaker(Protocol):
    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        """Speak `text`; returns "spoken", "stopped" or a message saying what went wrong."""


class UnavailableSpeaker:
    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        return "speech is not available on this system"


class WindowsSpeaker:
    """Windows' built-in System.Speech voice, run in a PowerShell process we can kill."""

    def __init__(self, popen=subprocess.Popen) -> None:
        self._popen = popen

    def say(self, text: str, should_stop: Callable[[], bool]) -> str:
        text = text.strip()[:MAX_SPEAK_CHARS]
        if not text:
            return "nothing to say: the text is empty"
        extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
        try:
            proc = self._popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra,
            )
        except OSError as exc:
            return f"speech failed: {exc}"
        try:
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
        except OSError:
            pass  # the process already exited; its exit code says why
        while True:
            if should_stop():
                proc.kill()
                return "stopped"
            code = proc.poll()
            if code is not None:
                return "spoken" if code == 0 else f"speech failed (exit {code})"
            time.sleep(0.05)


def make_speaker() -> Speaker:
    return WindowsSpeaker() if sys.platform == "win32" else UnavailableSpeaker()
