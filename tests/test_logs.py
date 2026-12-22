"""0.2.3: what Triple says on the console also goes to a log file (needed when it runs with no console)."""
import io
import sys

from triple.logs import log_path, start_log, tail


def test_stderr_goes_to_the_log_with_times(tmp_path, monkeypatch):
    console = io.StringIO()
    monkeypatch.setattr(sys, "stderr", console)
    path = tmp_path / "triple.log"
    start_log("voice", path)
    print("[triple] 듣는 중", file=sys.stderr)
    sys.stderr.flush()
    text = path.read_text(encoding="utf-8")
    assert "듣는 중" in console.getvalue()  # still on the console
    assert "[triple] 듣는 중" in text and "voice" in text and text[:4].isdigit()  # a time first


def test_no_console_at_all_still_logs(tmp_path, monkeypatch):
    """pythonw (start with Windows, the tray): sys.stderr is None."""
    monkeypatch.setattr(sys, "stderr", None)
    path = tmp_path / "triple.log"
    start_log("voice", path)
    print("[triple] 오류: 마이크", file=sys.stderr)
    assert "오류: 마이크" in path.read_text(encoding="utf-8")


def test_the_log_stays_small(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    path = tmp_path / "triple.log"
    start_log("voice", path, max_bytes=2000)
    for i in range(400):
        print(f"[triple] line {i}", file=sys.stderr)
    assert path.stat().st_size <= 4000
    assert "line 399" in tail(path, 5)


def test_the_default_place():
    assert log_path().name == "triple.log"
