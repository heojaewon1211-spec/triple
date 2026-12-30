"""2.9.0: a newer Triple is put in from the window, only when asked and only when the file is the one GitHub tells."""
import hashlib
import io
import json
import shutil
import subprocess

import pytest
from test_app import make  # noqa: F401 - a fixture

from triple import updates
from triple.app import _older

BODY = b"MSI" * 700_000
SUM = "sha256:" + hashlib.sha256(BODY).hexdigest()


@pytest.fixture
def place(tmp_path):
    (tmp_path / "update").mkdir()
    return tmp_path / "update"


def api(tag="v9.1.0", digest=SUM, name="Triple-9.1.0-x64.msi", **more):
    return lambda url: json.dumps({"tag_name": tag, "assets": [{"name": "Triple-Phone-9.1.0.apk"}, {"name": name, "size": len(BODY), "digest": digest, **more}]})


def test_it_is_fetched_from_the_one_place_and_compared(place):
    asked, told = [], []
    (place / "Triple-1.0.0-x64.msi").write_bytes(b"old")
    path, sha, version = updates.fetch_msi("2.9.0", api(browser_download_url="https://evil.example/x.msi"), lambda url: asked.append(url) or io.BytesIO(BODY), told.append, place)
    assert asked == ["https://github.com/heojaewon1211-spec/triple/releases/download/v9.1.0/Triple-9.1.0-x64.msi"]
    assert version == "9.1.0" and sha == SUM[7:] and path.read_bytes() == BODY and told[-1] == 100
    assert [p.name for p in place.iterdir()] == ["Triple-9.1.0-x64.msi"]


@pytest.mark.parametrize("fetch,opened", [
    (api(), lambda url: io.BytesIO(BODY + b"x")), (api(digest="sha256:" + "0" * 64), lambda url: io.BytesIO(BODY)), (api(digest=None), None), (api(digest="md5:1"), None),
    (api(name="Triple-9.1.0-x64.exe"), None), (api(tag="v1.0.0"), None), (lambda url: "not json", None), (lambda url: (_ for _ in ()).throw(OSError()), None),
    (api(), lambda url: (_ for _ in ()).throw(OSError("cut")))])
def test_anything_odd_is_not_put_in(place, fetch, opened):
    with pytest.raises(ValueError):
        updates.fetch_msi("2.9.0", fetch, opened, to=place)
    assert list(place.iterdir()) == []


def test_only_github_may_answer(monkeypatch):
    class R(io.BytesIO):
        def geturl(self):
            return at
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: R(b"x"))
    for at, ok in (("https://release-assets.githubusercontent.com/x", True), ("https://github.com.evil.example/x", False), ("http://github.com/x", False)):
        if ok:
            assert updates._open("https://github.com/x").read() == b"x"
        else:
            with pytest.raises(OSError):
                updates._open("https://github.com/x")


def test_what_is_left_with_windows(tmp_path):
    did = []
    msi = tmp_path / "Triple's.msi"
    updates.install(msi, "ab" * 32, "9.1.0", popen=lambda args, **k: did.append((args, k)))
    (args, _), = did
    assert args[0].endswith("powershell.exe") and "Triple''s.msi" in args[-1] and "AB" * 32 in args[-1] and "/passive /norestart" in args[-1]
    assert "끝나지 않아서" in updates.came_of_it(tmp_path, "2.9.0") and updates.came_of_it(tmp_path, "2.9.0") == ""
    for code, words in (("1602", "허락하지 않아서"), ("1603", "코드 1603"), ("changed", "바뀌어서")):
        updates.install(msi, "ab" * 32, "9.1.0", popen=lambda *a, **k: None)
        (tmp_path / "code.txt").write_text(code + "\n")
        assert words in updates.came_of_it(tmp_path, "2.9.0")
    updates.install(msi, "ab" * 32, "9.1.0", popen=lambda *a, **k: None)
    assert "9.1.0(으)로 바꿨어요" in updates.came_of_it(tmp_path, "9.1.0")


@pytest.mark.skipif(not shutil.which("pwsh") and not shutil.which("powershell"), reason="no PowerShell here")
def test_the_script_can_be_read_by_powershell(tmp_path):
    shell = shutil.which("powershell") or shutil.which("pwsh")
    text = updates.script(tmp_path / "it's.msi", "ab" * 32, 1, r"C:\Program Files\Triple\python\pythonw.exe")
    r = subprocess.run([shell, "-NoProfile", "-Command", "[void][ScriptBlock]::Create([Console]::In.ReadToEnd()); 'fine'"], input=text, capture_output=True, text=True)
    assert "fine" in r.stdout, r.stderr


def test_the_window_offers_it_and_closes_only_when_nothing_is_being_done(make, monkeypatch, tmp_path):  # noqa: F811
    a = make()
    a = a[0] if isinstance(a, tuple) else a
    left, put = [], []
    monkeypatch.setattr(updates, "by_msi", lambda: True)
    monkeypatch.setattr(updates, "fetch_msi", lambda told=None: (tmp_path / "x.msi", "ab", "9.1.0"))
    monkeypatch.setattr(updates, "install", lambda *args: put.append(args))
    with pytest.raises(ValueError, match="MSI"):
        a.install_update()
    a._leave = lambda: left.append(1)
    monkeypatch.setattr("threading.Timer", lambda s, fn: type("T", (), {"start": lambda self: fn()})())
    a._running = {"id": "x"}
    with pytest.raises(ValueError):
        a.install_update()
    assert put == left == []
    a._running = None
    assert "9.1.0" in a.install_update() and put and left == [1]


def test_an_older_phone_is_told(monkeypatch):
    monkeypatch.setattr("triple.app.__version__", "2.9.0")
    assert "2.8.1" in _older("2.8.1") and _older("99.0.0") == _older("") == _older(None) == ""
