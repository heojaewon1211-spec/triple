"""Is a newer Triple out? One request to GitHub's latest-release API at most once a day, never in the way.

Nothing about this PC or its user is sent: a plain GET with a User-Agent naming Triple's version.
Offline, rate-limited or odd replies say nothing. `check_updates = false` turns it off.

2.9.0: `fetch_msi` and `install` put it in, only when the user presses the button for it. The installer comes from this one
repository, and its SHA-256 has to be the one GitHub tells for it. That finds a damaged or exchanged download, but not somebody
who has taken over the repository itself, because both come from there. For that there is UPDATE_KEY: the other half of it is only
on the maintainer's PC, never on GitHub, and signs version and SHA-256 of each installer (scripts/update-key.ps1).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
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


# putting it in ------------------------------------------------------------------------------------------------------
_MOST = 700_000_000  # bytes; 2.8.1 has 161 million
_HOSTS = ("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")

# The public half (an RSA modulus of 3072 bits, base64) that scripts/update-key.ps1 -Make shows. "": there is no key yet, and only the
# SHA-256 is compared. Once a version with a key is out, everything after it has to be signed with the same one.
UPDATE_KEY = ""


def signed(version: str, sha: str, signature: str, key: str | None = None) -> bool:
    """Is `signature` (base64) the maintainer's own for this version and this SHA-256? RSA, PKCS #1 v1.5, SHA-256: what Windows makes by itself."""
    try:
        n = int.from_bytes(base64.b64decode(UPDATE_KEY if key is None else key, validate=True), "big")
        given = base64.b64decode("".join(signature.split()), validate=True)
    except ValueError:
        return False
    size = (n.bit_length() + 7) // 8
    if size < 384 or len(given) != size or (number := int.from_bytes(given, "big")) >= n:
        return False
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(f"Triple {version} {sha}".encode()).digest()
    wanted = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return hmac.compare_digest(pow(number, 65537, n).to_bytes(size, "big"), wanted)


def folder() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "triple" / "update"


def by_msi() -> bool:
    """Was this Triple put in by its installer? Only that one is exchanged this way."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"Software\Triple") as key:
            return Path(sys.executable).resolve().is_relative_to(Path(winreg.QueryValueEx(key, "InstallDir")[0]).resolve())
    except (OSError, ValueError):
        return False


def ready(state: Path | None = None, current: str = __version__) -> str:
    """The newer version that was seen last, "" for none."""
    try:
        tag = str(json.loads((Path(state) if state else _state_path()).read_text(encoding="utf-8")).get("tag", ""))
    except (OSError, ValueError, AttributeError):
        return ""
    return tag.lstrip("v") if newer(tag, current) else ""


def _open(url: str):
    import urllib.request
    from urllib.parse import urlsplit

    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": f"triple/{__version__}"}), timeout=30)  # noqa: S310 - checked by the caller
    at = urlsplit(r.geturl())
    if at.scheme != "https" or at.hostname not in _HOSTS:
        r.close()
        raise OSError(f"it leads to {at.hostname}")
    return r


def fetch_msi(current: str = __version__, fetch: Callable[[str], str] = _fetch, opened=_open, told: Callable[[int], None] = lambda percent: None, to: Path | None = None) -> tuple[Path, str, str]:
    """(the installer, its SHA-256, its version), downloaded and compared. ValueError, in Korean, when it is not put in."""
    try:
        data = json.loads(fetch(API))
        tag, assets = str(data["tag_name"]), list(data["assets"])
    except Exception:  # noqa: BLE001 - offline, rate-limited, not JSON
        raise ValueError("GitHub에 닿지 않아요. 인터넷을 확인하고 다시 눌러 주세요.") from None
    version = tag.lstrip("v")
    if not newer(tag, current):
        raise ValueError(f"지금 {current}이 가장 새 버전이에요.")
    name = f"Triple-{version}-x64.msi"
    asset = next((a for a in assets if isinstance(a, dict) and a.get("name") == name), None)
    digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str((asset or {}).get("digest") or ""))
    if asset is None or digest is None:
        raise ValueError(f"{version}의 설치 파일을 확인할 수 없어서 받지 않았어요. 직접 받기: {RELEASES}")
    if UPDATE_KEY:
        try:
            with opened(f"https://github.com/{REPO}/releases/download/{tag}/{name}.sig") as r:
                signature = r.read(4096).decode("ascii", "replace")
        except OSError as exc:
            if getattr(exc, "code", 0) != 404:
                raise ValueError("서명을 받지 못했어요. 잠시 뒤에 다시 눌러 주세요.") from None
            raise ValueError(f"{version}에 아직 만든 사람의 서명이 없어서 설치하지 않았어요. 나중에 다시 눌러 주세요.") from None
        if not signed(version, digest[1], signature):
            raise ValueError(f"{version}의 서명이 만든 사람의 것이 아니에요. 설치하지 않았어요. GitHub 저장소를 누가 바꿨을 수 있어요.")
    size, got, done, shown = int(asset.get("size") or 0), hashlib.sha256(), 0, -1
    place = Path(to) if to else folder()
    place.mkdir(parents=True, exist_ok=True)
    for old in [*place.glob("Triple-*.msi"), *place.glob("Triple-*.part")]:  # of an earlier time
        old.unlink(missing_ok=True)
    part, path = place / (name + ".part"), place / name
    try:
        with opened(f"https://github.com/{REPO}/releases/download/{tag}/{name}") as r, part.open("wb") as f:
            while block := r.read(1 << 20):
                done += len(block)
                if done > _MOST:
                    raise OSError("it is far too large")
                got.update(block)
                f.write(block)
                percent = min(100, done * 100 // size) if size else 0
                if percent // 10 > shown:
                    shown = percent // 10
                    told(shown * 10)
        if got.hexdigest() != digest[1]:
            raise ValueError("받은 파일이 GitHub에 올라온 것과 달라서 지웠어요. 설치하지 않았어요.")
        part.replace(path)
    except OSError as exc:
        raise ValueError(f"설치 파일을 받지 못했어요 ({type(exc).__name__}). 잠시 뒤에 다시 눌러 주세요.") from None
    finally:
        part.unlink(missing_ok=True)
    return path, digest[1], version


def _quoted(text) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def script(msi: Path, sha: str, pid: int, start: str) -> str:
    """What is done after Triple has closed: compare again, let Windows Installer do it (it asks for the administrator), open Triple again."""
    code = _quoted(msi.with_name("code.txt"))
    return (f"$m={_quoted(msi)}; $c='changed'; Wait-Process -Id {int(pid)} -Timeout 60 -ErrorAction SilentlyContinue; "
            "$s=[IO.File]::OpenRead($m); $h=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($s)).Replace('-',''); $s.Close(); "  # Get-FileHash is not found when PowerShell 7 began it
            f"if ($h -eq {_quoted(sha.upper())}) {{ "
            f"$p = Start-Process msiexec.exe -ArgumentList ('/i \"' + $m + '\" /passive /norestart /l \"' + {_quoted(msi.with_name('install.log'))} + '\"') -PassThru -Wait; $c = $p.ExitCode }}; "
            f"Set-Content -LiteralPath {code} -Value $c -Encoding ascii; "
            "Remove-Item -LiteralPath $m -Force -ErrorAction SilentlyContinue; "
            f"Start-Process -FilePath {_quoted(start)} -ArgumentList '-I -m triple app'")


def install(msi: Path, sha: str, version: str, popen=subprocess.Popen) -> None:
    """Leave the rest with a hidden PowerShell that outlives Triple. The caller closes the window next."""
    msi.with_name("wanted.json").write_text(json.dumps({"version": version, "from": __version__}), encoding="utf-8")
    start = Path(sys.executable).with_name("pythonw.exe")
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    popen([str(system / "WindowsPowerShell" / "v1.0" / "powershell.exe"), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command",
           script(msi, sha, os.getpid(), str(start))], cwd=str(system),  # not in Triple's folder, which is being exchanged
          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True)


def came_of_it(place: Path | None = None, current: str = __version__) -> str:
    """Once, at the first start afterwards: did it work?"""
    note = (Path(place) if place else folder()) / "wanted.json"
    try:
        wanted = str(json.loads(note.read_text(encoding="utf-8"))["version"])
        note.unlink()
    except (OSError, ValueError, LookupError, TypeError):
        return ""
    try:
        code = note.with_name("code.txt").read_text(encoding="ascii").strip()
        note.with_name("code.txt").unlink()
    except (OSError, ValueError):
        code = ""
    if newer(wanted, current):
        why = {"1602": "허락하지 않아서", "1618": "윈도우가 다른 프로그램을 설치하고 있어서", "changed": "받은 파일이 그 사이에 바뀌어서"}.get(code, "끝나지 않아서" + (f"(윈도우 코드 {code})" if code else ""))
        return f"{wanted} 설치가 {why} {current} 그대로예요. 다시 하려면 알림의 '지금 설치'를 눌러 주세요."
    return f"{current}(으)로 바꿨어요. 설정, 기억, 배운 일은 그대로예요."
