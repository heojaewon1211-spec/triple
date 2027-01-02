"""2.10.0: what had no test yet: the check of this PC, files that cannot be moved or put back, and how the window starts Claude."""
import errno
import os
import sys
from types import SimpleNamespace as NS

import pytest
from test_app import make  # noqa: F401 - a fixture

from triple import files, readiness
from triple.config import Config


# is everything there ------------------------------------------------------------------------------------------
@pytest.fixture
def pc(monkeypatch):
    """A PC on which all is well; each test breaks one thing."""
    monkeypatch.setitem(sys.modules, "faster_whisper", NS())
    monkeypatch.setitem(sys.modules, "sounddevice", NS(query_devices=lambda: [{"max_input_channels": 2}, {"max_input_channels": 0}]))
    monkeypatch.setitem(sys.modules, "tkinter", NS())
    monkeypatch.setattr("triple.claude_session.find_claude", lambda: "C:/claude.exe")
    monkeypatch.setattr("triple.claude_session.billing_risks", lambda home: [])
    monkeypatch.setattr("triple.screen.Screen", lambda **k: NS(geometry=NS(width=1920, height=1080, shot_size=(1280, 720)), close=lambda: None,
                                                              screenshot=lambda: __import__("PIL.Image", fromlist=["Image"]).new("RGB", (64, 64))))
    monkeypatch.setattr("triple.uia.make_uia", lambda *a, **k: object())
    return monkeypatch


def rows_of(got):
    return {r["id"]: r for r in got["checks"]}


def test_a_pc_where_all_is_there_is_ready(pc):
    got = readiness.readiness(readiness.default_checks(Config()))
    assert got["ready"] and got["passed"] == got["total"] == 8
    assert rows_of(got)["mic"]["detail"] == "1 input device(s)" and "1920x1080 -> 1280x720" in rows_of(got)["screen"]["detail"]


@pytest.mark.parametrize("which, breaks, ready", [
    ("mic", lambda m: m.setitem(sys.modules, "sounddevice", NS(query_devices=lambda: [])), False),
    ("voice", lambda m: m.setitem(sys.modules, "faster_whisper", None), False),
    ("claude", lambda m: m.setattr("triple.claude_session.find_claude", lambda: None), False),
    ("billing", lambda m: m.setattr("triple.claude_session.billing_risks", lambda home: ["ANTHROPIC_API_KEY in settings.json"]), False),
    ("overlay", lambda m: m.setitem(sys.modules, "tkinter", None), False),
    ("python", lambda m: m.setattr(sys, "version_info", (3, 9, 0)), False),
    ("uia", lambda m: m.setattr("triple.uia.make_uia", lambda *a, **k: None), True),  # it works without, less well
])
def test_what_is_missing_is_named_with_what_helps(pc, which, breaks, ready):
    checks = readiness.default_checks(Config())
    breaks(pc)
    got = readiness.readiness(checks)
    assert got["ready"] is ready and [r["id"] for r in got["checks"] if not r["ok"]] == [which] and rows_of(got)[which]["fix"]


def test_the_speed_test_times_what_is_there_and_goes_on_after_a_failure(pc):
    pc.setattr("triple.hearing.make_transcriber", lambda cfg: NS(load=lambda: None, transcribe=lambda pcm: "안녕"))
    steps = readiness.default_bench(Config())
    assert list(steps) == ["screenshot + JPEG", "voice detector, 2 s of audio", "Whisper, 2 s of audio"]
    rows = readiness.bench({**steps, "broken": lambda: 1 / 0, "after": lambda: None}, repeat=2)
    assert [r["ok"] for r in rows] == [True, True, True, False, True] and "ZeroDivisionError" in rows[3]["detail"] and rows[0]["runs"] == 2

    def no_model(cfg):
        raise ImportError("no voice")
    pc.setattr("triple.hearing.make_transcriber", no_model)
    assert "Whisper, 2 s of audio" not in readiness.default_bench(Config())


def test_the_answer_of_claude_is_timed_on_the_plan_only(pc):
    ran = []
    pc.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    pc.setattr("subprocess.run", lambda cmd, **k: ran.append((cmd, k)))
    readiness.default_bench(Config(), with_claude=True)["Claude talker, one short answer (your plan)"]()
    assert ran[0][0][:2] == ["C:/claude.exe", "-p"] and "ANTHROPIC_API_KEY" not in ran[0][1]["env"]


# files --------------------------------------------------------------------------------------------------------
@pytest.fixture
def other_drive(monkeypatch):
    def rename(a, b):
        raise OSError(errno.EXDEV, "another drive")
    monkeypatch.setattr(os, "rename", rename)


def test_to_another_drive_it_is_copied_and_then_taken_away(tmp_path, other_drive):
    a, d = tmp_path / "a.txt", tmp_path / "폴더"
    a.write_text("글", encoding="utf-8")
    d.mkdir()
    (d / "b.txt").write_text("둘", encoding="utf-8")
    files._move(a, tmp_path / "c.txt")
    files._move(d, tmp_path / "새 폴더")
    assert (tmp_path / "c.txt").read_text(encoding="utf-8") == "글" and not a.exists() and (tmp_path / "새 폴더" / "b.txt").exists() and not d.exists()


def test_a_copy_that_breaks_off_leaves_nothing_and_loses_nothing(tmp_path, other_drive, monkeypatch):
    a, c = tmp_path / "a.txt", tmp_path / "c.txt"
    a.write_text("글", encoding="utf-8")

    def full(src, dst):
        dst.write_text("반", encoding="utf-8")
        raise OSError(errno.ENOSPC, "no space")
    monkeypatch.setattr("shutil.copy2", full)
    with pytest.raises(OSError, match="no space"):
        files._move(a, c)
    assert a.read_text(encoding="utf-8") == "글" and not c.exists()


def test_an_original_that_cannot_be_removed_stays_the_only_one(tmp_path, other_drive, monkeypatch):
    a, c = tmp_path / "a.txt", tmp_path / "c.txt"
    a.write_text("글", encoding="utf-8")
    kept = type(a).unlink
    monkeypatch.setattr(type(a), "unlink", lambda self, missing_ok=False: kept(self, missing_ok=missing_ok) if self != a else (_ for _ in ()).throw(PermissionError("in use")))
    with pytest.raises(OSError, match="in use"):
        files._move(a, c)
    assert a.exists() and not c.exists()


def test_a_written_file_is_put_back_only_when_it_is_still_as_triple_left_it(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "in_office", lambda p: p.name == "open.docx")
    new, before = tmp_path / "a.docx", tmp_path / "a (전).docx"
    new.write_bytes(b"new"), before.write_bytes(b"old")
    mark = files._mark(new)
    new.write_bytes(b"changed by the user")
    assert "changed since" in files._undo_write(str(new), str(before), mark) and new.read_bytes() == b"changed by the user"
    assert files._undo_write(str(new), str(before), files._mark(new)) == "put back 1 file(s)" and new.read_bytes() == b"old" and not before.exists()
    assert "is not there any more" in files._undo_write(str(new), str(before), files._mark(new)) and new.exists()
    assert files._undo_write(str(new), "", files._mark(new)) == "put back 1 file(s)" and not new.exists()  # Triple had made it
    shut = tmp_path / "open.docx"
    shut.write_bytes(b"x")
    assert "close it first" in files._undo_write(str(shut), "", files._mark(shut)) and shut.exists()


def test_a_folder_is_found_by_its_name_when_there_is_only_one(tmp_path):
    for place in ("Documents/계약 2026", "Documents/a/사진", "Downloads/b/사진"):
        (tmp_path / place).mkdir(parents=True)
    assert files.find_folder("계약2026", tmp_path).name == "계약 2026"
    with pytest.raises(ValueError, match="more than one folder"):
        files.find_folder("사진", tmp_path)
    with pytest.raises(ValueError, match="no folder"):
        files.find_folder("없는 것", tmp_path)


# how the window starts Claude -----------------------------------------------------------------------------------
def test_claude_is_never_started_where_it_would_cost_extra(make, monkeypatch):  # noqa: F811
    a = make()
    monkeypatch.setattr("triple.app.find_claude", lambda: None)
    with pytest.raises(RuntimeError, match="Claude Code가 없어요"):
        a._claude(None)
    with pytest.raises(ValueError, match="아직 없어요"):
        a.sign_in()
    monkeypatch.setattr("triple.app.find_claude", lambda: "claude.exe")
    monkeypatch.setattr("triple.app.billing_risks", lambda home: ["apiKeyHelper"])
    with pytest.raises(RuntimeError, match="요금이 따로.*apiKeyHelper"):
        a._claude(None)


def test_what_claude_and_a_helper_are_told(make, monkeypatch, tmp_path):  # noqa: F811
    from triple import assistant
    from triple.memory import Memory

    a, started = make(), []
    monkeypatch.setattr("triple.app.find_claude", lambda: "claude.exe")
    monkeypatch.setattr("triple.app.billing_risks", lambda home: [])
    monkeypatch.setattr("triple.app.ClaudeSession", lambda command, **k: started.append((command("r1"), k)) or NS())
    assistant.change(manner="짧게 말한다")
    Memory().remember("메일은 지메일을 쓴다")
    a._claude("r0")
    told = (tmp_path / "app" / "prompt.txt").read_text(encoding="utf-8")
    assert "짧게 말한다" in told and "지메일" in told and "Mode: " in told and started[0][0][0] == "claude.exe" and started[0][1]["resume"] == "r0"
    a._helper_session(2, tmp_path / "h.json")
    told = (tmp_path / "app" / "helper-2.txt").read_text(encoding="utf-8")
    assert "지메일" in told and "짧게 말한다" not in told and started[1][1]["mode_path"] == tmp_path / "h.json"  # a helper does not talk with the user


def test_a_talk_is_deleted_but_not_while_it_works(make):  # noqa: F811
    a = make()
    chat = a._chats.new()
    chat["messages"].append({"role": "user", "text": "메모"})
    a._chats.save(chat)
    cid = chat["id"]
    a._running = {"id": cid}
    with pytest.raises(ValueError, match="지금 하고 있는"):
        a.delete_chat(cid)
    a._running = None
    assert cid not in [c["id"] for c in a.delete_chat(cid)]
