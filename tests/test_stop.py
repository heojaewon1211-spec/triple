"""2.10.0: after Esc Esc (or "멈춰") nothing more happens, whatever tool is asked: once stopped before, once in the moment before it acts."""
import subprocess

import pytest
from test_fast_paths import E, desk  # noqa: F401 - desk is a fixture

from triple.direct import STOPPED
from triple.learn import Skills

ACTS = {
    "click": lambda t, home: t.click(50, 15),
    "drag": lambda t, home: t.drag(0, 0, 50, 15),
    "scroll": lambda t, home: t.scroll(50, 15),
    "type_text": lambda t, home: t.type_text("안녕"),
    "type_text with care": lambda t, home: t.type_text("안녕\n" * 30),
    "press_key": lambda t, home: t.press_key("ctrl+s"),
    "press_element": lambda t, home: t.press_element("확인"),
    "type_into": lambda t, home: t.type_into("제목", "안녕"),
    "choose": lambda t, home: t.type_into("나라", "한국"),
    "press_through": lambda t, home: t.press_through(),
    "do_steps": lambda t, home: t.do_steps([{"action": "press_element", "text": "확인"}, {"action": "type_text", "text": "안녕"}]),
    "open_app": lambda t, home: t.open_app("메모장"),
    "open_folder": lambda t, home: t.open_folder("문서"),
    "open_shortcut": lambda t, home: t.open_shortcut("유튜브"),
    "open_code": lambda t, home: t.open_code(str(home / "Documents" / "a.py")),
    "use_window": lambda t, home: t.use_window("메모장"),
    "close_program": lambda t, home: t.close_program("메모장"),
    "search_on_page": lambda t, home: t.search_on_page("마우스"),
    "move_files": lambda t, home: t.move_files([{"from": "문서/a.txt", "to": "문서/b.txt"}]),
    "undo_files": lambda t, home: t.undo_files(),
    "undo_last": lambda t, home: t.undo_last(),
    "write_sheet": lambda t, home: t.write_sheet("문서/a.csv", "A1", [["1", "2"]]),
    "change_picture": lambda t, home: t.change_picture(["사진/a.jpg"], "50%"),
    "make_pdf": lambda t, home: t.make_pdf("merge", ["문서/a.pdf", "문서/b.pdf"]),
    "speak": lambda t, home: t.speak("안녕"),
    "wait_until": lambda t, home: t.wait_until("없는 글", 1),
    "show_step": lambda t, home: t.show_step("확인", wait_s=1),
    "run_skill": lambda t, home: t.run_skill("보고"),
}


@pytest.fixture
def pc(desk, tmp_path, monkeypatch):  # noqa: F811
    home = tmp_path / "home"
    for d in ("Documents", "Pictures", "Desktop", "Downloads"):
        (home / d).mkdir(parents=True)
    for name in ("a.txt", "a.csv", "a.pdf", "b.pdf", "a.py"):
        (home / "Documents" / name).write_bytes(b"x,y\n")
    (home / "Pictures" / "a.jpg").write_bytes(b"x")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(a) or pytest.fail(f"started {a}"))
    monkeypatch.setattr("os.startfile", lambda *a: started.append(a), raising=False)
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: started.append(a) or True)
    t, uia, ex, ov = desk(E("확인"), E("제목", "Edit", (0, 40, 100, 60)), E("나라", "ComboBox", (0, 80, 100, 100)), speak=True)
    monkeypatch.setattr("triple.learn.skills_path", lambda: tmp_path / "skills.json")  # never the real one
    Skills().save("보고", [{"action": "key", "keys": "ctrl+n"}])
    monkeypatch.setattr(type(t), "_monitor_of", staticmethod(lambda *a: 1))
    monkeypatch.setattr("triple.apps.visible_windows", lambda: {7: "메모장"})
    monkeypatch.setattr("triple.screen.list_monitors", lambda: [])
    for does in ("bring_forward", "close_window"):
        monkeypatch.setattr(f"triple.apps.{does}", lambda *a, does=does: started.append(does) or True, raising=False)
    monkeypatch.setattr("triple.workapps.find_editor", lambda name="": ("vs code", "code.exe"))

    def files():
        return {p.relative_to(home).as_posix(): p.read_bytes() for p in home.rglob("*") if p.is_file()}

    was = files()
    return t, home, lambda: (ex.calls, uia.invoked, started, files() == was)


NOTHING = ([], [], [], True)


@pytest.mark.parametrize("what", ACTS)
def test_stopped_before_nothing_is_done(pc, what):
    t, home, happened = pc
    t.rt.guard.request_stop()
    said = str(ACTS[what](t, home))
    assert happened() == NOTHING and STOPPED in said, said


HANDS = ("click", "drag", "scroll", "type_text", "type_text with care", "press_key", "press_element", "type_into", "choose", "open_app", "open_folder", "open_shortcut",
         "open_code", "use_window", "speak", "do_steps")


@pytest.mark.parametrize("what", HANDS)
def test_stopped_in_the_moment_before_it_acts(pc, what, monkeypatch):
    """The stop comes while the user's own hand on the mouse is waited for."""
    t, home, happened = pc
    monkeypatch.setattr(t, "_wait_for_user", lambda rt: rt.guard.request_stop())
    said = str(ACTS[what](t, home))
    assert happened() == NOTHING and STOPPED in said, said
