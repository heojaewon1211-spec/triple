"""triple doctor --json and triple bench."""
import json

from triple.readiness import Check, bench, readiness


def test_readiness_reports_each_check_with_a_fix():
    def ok():
        return "3.12"

    def bad():
        raise RuntimeError("no input device")

    report = readiness([Check("python", "Python", ok, ""), Check("mic", "마이크", bad, "마이크를 연결하세요")])
    assert report["ready"] is False and report["passed"] == 1 and report["total"] == 2
    mic = next(c for c in report["checks"] if c["id"] == "mic")
    assert mic["ok"] is False and "no input device" in mic["detail"] and mic["fix"] == "마이크를 연결하세요"
    json.dumps(report, ensure_ascii=False)


def test_a_check_that_is_skipped_does_not_fail():
    report = readiness([Check("uia", "접근성", lambda: None, "", optional=True)])
    assert report["ready"] is True


def test_bench_times_each_step_and_keeps_going_after_a_failure():
    steps = {"fast": lambda: None, "broken": lambda: 1 / 0}
    rows = bench(steps, repeat=3)
    fast = next(r for r in rows if r["step"] == "fast")
    broken = next(r for r in rows if r["step"] == "broken")
    assert fast["ok"] and fast["median_ms"] >= 0 and fast["runs"] == 3
    assert broken["ok"] is False and "division" in broken["detail"]


def test_doctor_json_flag(tmp_path, monkeypatch, capsys):
    import triple.cli as cli
    import triple.readiness as r

    monkeypatch.setattr(r, "default_checks", lambda cfg: [Check("python", "Python", lambda: "ok", "")])
    assert cli.main(["doctor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ready"] is True
