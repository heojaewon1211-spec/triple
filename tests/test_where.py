"""/triple finds the Python that has Triple by itself: Triple notes where it runs (triple/where.py)."""
import importlib.util
from pathlib import Path

from triple.where import KEEP, known_pythons, remember_python


def _exe(folder: Path, name: str = "python.exe") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("")
    return folder / name


def test_last_used_first_and_deleted_ones_dropped(tmp_path):
    f = tmp_path / "triple" / "python.txt"
    a, b = _exe(tmp_path / "내 작업"), _exe(tmp_path / "b")
    remember_python(str(a), f)
    remember_python(str(b), f)
    assert known_pythons(f) == [str(b), str(a)]
    b.unlink()
    remember_python(str(a), f)
    assert known_pythons(f) == [str(a)]
    for i in range(KEEP + 3):
        remember_python(str(_exe(tmp_path / f"v{i}")), f)
    assert len(known_pythons(f)) == KEEP


def test_pythonw_is_noted_as_python(tmp_path):
    f = tmp_path / "python.txt"
    _exe(tmp_path / "v"), _exe(tmp_path / "v", "pythonw.exe")
    remember_python(str(tmp_path / "v" / "pythonw.exe"), f)
    assert known_pythons(f) == [str(tmp_path / "v" / "python.exe")]


def test_a_folder_that_cannot_be_written_does_not_stop_triple(tmp_path):
    (tmp_path / "file").write_text("")
    remember_python("python.exe", tmp_path / "file" / "python.txt")


def test_starting_triple_notes_its_python(tmp_path, capsys):
    import sys

    from triple.cli import main

    main(["schedule", "list"])
    assert known_pythons() == [sys.executable]


def test_the_launcher_reads_the_same_list(tmp_path, monkeypatch):
    path = Path(__file__).parents[1] / "plugins" / "triple" / "mcp_launch.py"
    spec = importlib.util.spec_from_file_location("mcp_launch", path)
    launch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launch)
    venv = _exe(tmp_path / "far away" / ".venv" / "Scripts")
    remember_python(str(venv), tmp_path / "triple" / "python.txt")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert str(venv) in launch.candidates() and launch.candidates()[-1] == __import__("sys").executable
