"""0.2.3: `triple report` puts what is needed to fix a problem on someone's PC into one file."""
from triple import __version__
from triple.report import build_report


def test_the_report_has_version_check_speed_settings_and_log(tmp_path):
    log = tmp_path / "triple.log"
    log.write_text("2026-12-22 10:00:00 voice: [triple] 오류: 마이크\n", encoding="utf-8")
    cfg = tmp_path / "config.toml"
    cfg.write_text('voice_model = "base"\n', encoding="utf-8")
    ran = []

    def run(args):
        ran.append(args)
        return f"output of {' '.join(args)}"

    text = build_report(run=run, log=log, config=cfg)
    for part in (f"Triple {__version__}", "Python", "triple doctor", "output of doctor", "triple bench", 'voice_model = "base"',
                 "오류: 마이크"):
        assert part in text, part
    assert ["doctor"] in ran and ["bench", "--repeat", "3"] in ran


def test_no_settings_file_or_log_is_said_plainly(tmp_path):
    text = build_report(run=lambda a: "", log=tmp_path / "none.log", config=tmp_path / "none.toml")
    assert "(no settings file: defaults)" in text and "(no log yet)" in text


def test_the_speed_test_can_be_left_out(tmp_path):
    ran = []
    text = build_report(run=lambda a: ran.append(a) or "x", log=tmp_path / "l", config=tmp_path / "c", bench=False)
    assert ["doctor"] in ran and not any(a[0] == "bench" for a in ran) and "(skipped)" in text
