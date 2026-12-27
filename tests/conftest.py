import pytest


@pytest.fixture(autouse=True)
def _private_memory(tmp_path, monkeypatch):
    """Tests never write to the real memory file (%APPDATA%\\triple\\memory.json)."""
    import triple.memory as memory

    monkeypatch.setattr(memory, "memory_path", lambda: tmp_path / "memory.json")


@pytest.fixture(autouse=True)
def _nobodys_assistant(tmp_path, monkeypatch):
    """Nor to the name and the way of speaking the user chose, or what their assistant looks after."""
    import triple.assistant
    import triple.briefing
    import triple.care
    import triple.nudges
    import triple.reminders
    import triple.toast

    monkeypatch.setattr(triple.toast.Ring, "set", lambda *a, **k: False)  # nothing is left with the Windows of the machine
    monkeypatch.setattr(triple.toast.Ring, "take_away", lambda *a: None)

    monkeypatch.setattr(triple.assistant, "assistant_path", lambda: tmp_path / "assistant.json")
    for module, path in ((triple.nudges, "nudges_path"), (triple.briefing, "day_path"), (triple.care, "asked_path"), (triple.reminders, "path")):
        monkeypatch.setattr(module, path, lambda name=path: tmp_path / f"{name}.json")
    # Its clock looks at the real time: left running, it would ring and take away what the next tests write down.
    started, start = [], triple.care.Care.start
    monkeypatch.setattr(triple.care.Care, "start", lambda self: (started.append(self), start(self))[1])
    yield
    for care in started:
        care.close()


@pytest.fixture(autouse=True)
def _no_real_record(tmp_path, monkeypatch):
    """Nor to the record of what was sent, or to a phone that is really connected."""
    import triple.deeds
    import triple.phoneline

    monkeypatch.setattr(triple.deeds, "deeds_path", lambda: tmp_path / "own-deeds.jsonl")
    monkeypatch.setattr(triple.phoneline, "_kept_path", lambda: tmp_path / "phone-news.json")


@pytest.fixture(autouse=True)
def _nobody_elses_windows(monkeypatch):
    """No test closes a real window of the machine it runs on ("창 닫아줘" ended GitHub's own runner)."""
    import triple.apps

    monkeypatch.setattr(triple.apps, "close_window", lambda hwnd: False)


@pytest.fixture(autouse=True)
def _no_slow_pc(monkeypatch):
    """The waits are the same on every PC the tests run on."""
    monkeypatch.setenv("TRIPLE_SLOW_PC", "no")


@pytest.fixture(autouse=True)
def _private_pythons(tmp_path, monkeypatch):
    """Nor to the list of Pythons that have Triple (%APPDATA%\\triple\\python.txt)."""
    import triple.where as where

    monkeypatch.setattr(where, "pythons_path", lambda: tmp_path / "python.txt")


@pytest.fixture(autouse=True)
def _private_records(tmp_path, monkeypatch):
    """Nor to what Triple keeps about files it moved, its steps, learned tasks, programs and the phone."""
    import triple.appmap
    import triple.apps
    import triple.files
    import triple.learn
    import triple.phone
    import triple.steps

    for module, name in ((triple.files, "moves_path"), (triple.steps, "steps_path"), (triple.learn, "skills_path"),
                         (triple.appmap, "map_path"), (triple.apps, "apps_path"), (triple.phone, "phone_path")):
        folder = tmp_path / "records"
        monkeypatch.setattr(module, name, lambda file=f"{name}.json", folder=folder: folder / file)
    (tmp_path / "records").mkdir(exist_ok=True)
