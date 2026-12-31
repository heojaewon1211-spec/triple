"""2.9.0: with the maintainer's key in place, an installer that only GitHub vouches for is not put in."""
import base64
import hashlib
import io
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest
from test_v290_update import BODY, SUM, api

from triple import updates

# a key made for this test alone; its private half was thrown away
KEY = "qlqQoNU1s9bY+p8uy4Z/PKLGE93vd4jENkO7Uxkq+v9+RTTaFI3EiFGACU83vt+cKeO0BhgopdcWky4SJxoi7x1mRgjw9g/igG/QBPgwmR7EcWu8t1jfOyuFbTVC4FwhcHWcn54ETpbNLNzeTHZSPMSzO+3mL7PaSNtEK8aNsuACzhVboYk1oVFnox9n5SmDUiky3VPjmDr6Hf0PqrmUsQKpI9ec4+/g2IXM69DwFgo0BeOOo3nYPEYb+0FLOvOlF+PX1I775siVA3HQTuOhX9YJsRmpIipBl4xzh/rKQn37yVrN93Eirxq+IU1b4CwPYVPK1HQ+O7b9wszyYuzSp0n8RxM4EOpcsf1alPLu0m9M8kzg1YoexZiYyxmjXyylcN7Z2r/7zUmT7WS3dVyMvVk0ojEaEmPoLBiXEseHgh8ZHr6IN9d1VEnuzsuUuyuYpRt4qu9KRrBuc3V/MqLK5GEJLhbfRTyH1fw5iMwSzcsOhwgvGUNoUKWnd1mtjqf9"
SIG = "boIJ6s1NgISQkPfB9MqoSnV6O6qm9nDFWo5E0IsjM6Zj4HmjO1mchyDkinoi9jF6ingpXzuhiPMiTtaq9CzYFWLiZTZtHgbQYMLUzRLtvzNY/6ZgiUu4rTYkSWEfv21E2IxWCxnubp13GSab8AyguuzugTS6eFligYRdZRtuCj3/YjhmnKviG2Kjw1iBc8GqXYBslSATx/eYUaBNVEoYodKxKHzUQPg68tF4wygyf7BHBuQWQvqle78X7dTNJhPIRmRgEjgq3sLhl0LOL4fC7NjWM15yTsRCacVHPORchtFflGNlNey+N/e+T+BZ1UC3GEiW4yco5hu6LkMPOosUfSg12S8PGrRwSOKsiWJHX5oTsiynmqJGXrMucDBWrkvS6pgDiiCSXXSxsjwZH/yN6BSENihNsvO+pWkE8kn7fU2V4MTl/FbbkabpUzz+FJkcBUh2AJX2pOHdi+qjQyBvow0tZC3rbaHci/Xg5zvc02JNSMSZC6JLRiQw01/MF631"


def files(sig):
    def opened(url):
        if not url.endswith(".sig"):
            return io.BytesIO(BODY)
        if isinstance(sig, Exception):
            raise sig
        return io.BytesIO(sig.encode())
    return opened


def test_signed_by_the_maintainer(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "UPDATE_KEY", KEY)
    path, sha, version = updates.fetch_msi("2.9.0", api(), files(SIG + "\r\n"), to=tmp_path / "update")
    assert path.read_bytes() == BODY and (sha, version) == (SUM[7:], "9.1.0")


@pytest.mark.parametrize("sig, word", [
    ("", "서명"), ("x", "서명"), (SIG[:-8] + "AAAAAAA=", "서명"), (base64.b64encode(bytes(384)).decode(), "서명"), (base64.b64encode(b"\xff" * 384).decode(), "서명"),
    (urllib.error.HTTPError("u", 404, "", None, None), "아직"), (OSError("cut"), "잠시")],
    ids=["empty", "odd", "exchanged", "zeros", "too-large", "none-yet", "cut"])
def test_not_signed_nothing_comes(tmp_path, monkeypatch, sig, word):
    monkeypatch.setattr(updates, "UPDATE_KEY", KEY)
    with pytest.raises(ValueError, match=word):
        updates.fetch_msi("2.9.0", api(), files(sig), to=tmp_path / "update")
    assert not (tmp_path / "update").exists()


def test_a_signature_is_for_one_version_and_one_file():
    sha = SUM[7:]
    assert updates.signed("9.1.0", sha, SIG, KEY)
    assert not updates.signed("9.1.1", sha, SIG, KEY)
    assert not updates.signed("9.1.0", hashlib.sha256(b"other").hexdigest(), SIG, KEY)
    assert not updates.signed("9.1.0", sha, SIG, base64.b64encode(b"\xf1" * 384).decode())
    assert not updates.signed("9.1.0", sha, SIG, "") and not updates.signed("9.1.0", sha, SIG, "AQAB")  # no key, or one far too short


@pytest.mark.skipif(sys.platform != "win32", reason="Windows makes the key")
def test_the_script_makes_a_key_and_signs(tmp_path):
    msi, ps1 = tmp_path / "a.msi", Path(__file__).parents[1] / "scripts" / "update-key.ps1"
    msi.write_bytes(BODY)

    def run(*args, folder="keys", ok=True):
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), *args, "-Folder", str(tmp_path / folder), "-Out", str(tmp_path / folder)],
                           capture_output=True, text=True, errors="replace", timeout=120)
        assert (r.returncode == 0) is ok, r.stdout + r.stderr
        return next((line.split()[1] for line in r.stdout.splitlines() if line.startswith("PUBLIC ")), "")

    key = run("-Make")
    assert b"RSAKeyValue" not in (tmp_path / "keys" / "key.bin").read_bytes()
    run("-Make", ok=False)  # never a second one over it
    run("-Backup", str(tmp_path))
    assert run("-Restore", str(tmp_path / "triple-update-key.xml"), folder="new") == key
    for folder in ("keys", "new"):
        run("-Sign", "9.1.0", "-File", str(msi), folder=folder)
        assert updates.signed("9.1.0", SUM[7:], (tmp_path / folder / "Triple-9.1.0-x64.msi.sig").read_text(), key)
