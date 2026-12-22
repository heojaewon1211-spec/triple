"""0.3.0: the settings window (tkinter): switches saved into config.toml, memory, schedules, learned tasks."""
import datetime as dt

import pytest

tk = pytest.importorskip("tkinter")


@pytest.fixture
def window(tmp_path, monkeypatch, request):
    import triple.config as config
    import triple.learn as learn
    import triple.schedule as schedule

    monkeypatch.setattr(config, "default_config_path", lambda: tmp_path / "config.toml")
    for mod in ("triple.settings_window",):
        monkeypatch.setattr(f"{mod}.load_config", lambda: config.load_config(tmp_path / "config.toml"))
        monkeypatch.setattr(f"{mod}.save_settings", lambda v: config.save_settings(v, tmp_path / "config.toml"))
    monkeypatch.setattr(schedule, "schedules_path", lambda: tmp_path / "schedules.json")
    monkeypatch.setattr(learn, "skills_path", lambda: tmp_path / "skills.json")
    monkeypatch.setattr("triple.settings_window.default_config_path", lambda: tmp_path / "config.toml")
    from triple.settings_window import SettingsWindow

    if "broken" in request.keywords:
        (tmp_path / "config.toml").write_text("live = maybe\n", encoding="utf-8")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    w = SettingsWindow(root)
    yield w
    root.destroy()


def test_switches_are_saved(window, tmp_path):
    from triple.config import load_config

    window.vars["live"].set(True)
    window.vars["screen_watch"].set(False)
    window.vars["edge_voice"].set(True)
    assert window.save() == {"live": True, "screen_watch_fps": 0.0, "voice_engine": "edge"}
    cfg = load_config(tmp_path / "config.toml")
    assert cfg.live and cfg.screen_watch_fps == 0 and cfg.voice_engine == "edge"
    assert window.save() == {}  # nothing changed since


def test_memory_tab_adds_refuses_secrets_and_deletes(window, monkeypatch):
    warned = []
    monkeypatch.setattr("triple.settings_window.messagebox.showwarning", lambda *a, **k: warned.append(a))
    window.fact_entry.insert(0, "메일은 지메일")
    window.add_fact()
    window.fact_entry.insert(0, "비밀번호는 abc123")
    window.add_fact()
    rows = [window.facts.item(i, "values")[1] for i in window.facts.get_children()]
    assert rows == ["메일은 지메일"] and len(warned) == 1
    window.facts.selection_set(window.facts.get_children()[0])
    window.forget_fact()
    assert window.facts.get_children() == ()


def test_schedule_tab_adds_and_removes(window, monkeypatch):
    calls = []
    monkeypatch.setattr("triple.schedule.sys.platform", "linux")  # no Task Scheduler here
    window.when_entry.insert(0, "매일 9시")
    window.task_entry.insert(0, "메일 정리해줘")
    window.add_schedule()
    rows = [window.sched.item(i, "values") for i in window.sched.get_children()]
    assert len(rows) == 1 and rows[0][1] == "매일 09:00" and rows[0][3] == "메일 정리해줘"
    window.sched.selection_set(window.sched.get_children()[0])
    window.remove_schedule()
    assert window.sched.get_children() == ()


def test_history_and_skills_tabs_show_what_is_kept(window):
    from triple.learn import Skills
    from triple.memory import Memory

    Memory().note_task("메모장에 장보기", "썼음")
    Skills().save("주간 보고", [{"action": "key", "keys": "ctrl+n"}])
    window.refresh_history()
    window.refresh_skills()
    assert window.history.item(window.history.get_children()[0], "values")[1] == "메모장에 장보기"
    assert window.skill_list.item(window.skill_list.get_children()[0], "values")[0] == "주간 보고"


@pytest.mark.broken
def test_a_mistake_in_the_file_still_opens_and_can_be_repaired(window, tmp_path):
    from triple.config import load_config

    assert "line 1" in window.problem
    window.vars["live"].set(True)
    window.save()
    assert load_config(tmp_path / "config.toml").live
    assert (tmp_path / "config-old.toml").read_text(encoding="utf-8") == "live = maybe\n"
    assert window.save() == {}
