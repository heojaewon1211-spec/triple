"""2.7: 되돌리기 takes back every file of a task, those of its helpers too."""
import threading

import pytest
from test_app import Session, make, until_ended  # noqa: F401
from test_v170_helpers import crew_of, given, wait

from triple import files
from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd
from triple.runtime import note_work, work_now


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Files, and which of the Triples writes now (each is a process of its own; here a thread)."""
    here = threading.local()
    monkeypatch.setattr(files, "work_now", lambda: work_now(here.mode))
    folder = tmp_path / "docs"
    folder.mkdir()
    n = iter(range(100))

    def write(name, text, mode):
        here.mode, path, copy = mode, folder / name, None
        if path.exists():
            copy = folder / f"{name} (이전 {next(n)})"
            copy.write_bytes(path.read_bytes())
        path.write_text(text)
        files.keep_write(path, copy)
    folder_read = lambda: {p.name: p.read_text() for p in sorted(folder.iterdir())}  # noqa: E731
    return folder, write, folder_read


class Writes(Session):
    def __init__(self, write, mode, *names, end="다 했어요."):
        super().__init__([])
        self.args, self.end, self.go = (write, mode, names), end, threading.Event()

    def send(self, text, pictures=None, still_wanted=lambda: True):
        write, mode, names = self.args
        for i, name in enumerate(names):
            yield ToolUse("mcp__triple__write_sheet", {"file": name}, f"w{i}")
            write(name, "new", mode)
            yield ToolDone(f"w{i}", True, "wrote")
        self.go.wait(5)
        yield TextDelta(self.end)
        yield TurnEnd(True, self.end)


def test_two_helpers_and_the_first_one_are_taken_back_together(make, home):  # noqa: F811
    folder, write, now = home
    for name in ("a.xlsx", "b.xlsx"):
        (folder / name).write_text("old")
    was = now()
    a = make(list(given({"name": "하나", "task": "a", "then": "합치기"}, {"name": "둘", "task": "b", "then": "합치기"})))
    helpers = [Writes(write, a._crew.mode_path(1), "a.xlsx"), Writes(write, a._crew.mode_path(2), "b.xlsx")]
    a._crew._make = lambda slot, path: helpers[slot - 1]  # each writes as itself, whichever starts first
    a.set_mode(True)
    a.send("둘을 고치고 합쳐줘")
    until_ended(a)
    a._undo, a._undo_work = "files", a._crew.all() and a._chats.get(a._current)["work"]
    with pytest.raises(ValueError, match="도우미가 아직"):
        a.undo_task()
    last = Writes(write, a._mode_path, "c.xlsx")
    last.go.set()
    a.sessions[0].send = last.send
    for h in helpers:
        h.go.set()
    assert until_ended(a)[-1]["undo"]
    assert now()["c.xlsx"] == "new" and now()["a.xlsx"] == "new"
    assert a.undo_task() == "파일 3개를 되돌렸어요." and now() == was
    assert work_now(a._mode_path) == ""  # what the Claude app writes later is not of it


@pytest.mark.parametrize("first", ["answer", "helper"])
def test_a_helper_alone_offers_it_too(make, home, first):  # noqa: F811
    """Whichever ends first, the later one offers it."""
    folder, write, now = home
    late = threading.Event()

    def answer():
        for e in given({"name": "하나", "task": "a"}):
            if isinstance(e, TurnEnd):
                late.wait(5)
            yield e
    a = make(answer())
    h = Writes(write, a._crew.mode_path(1), "a.xlsx", "b.xlsx")
    crew_of(a, h)
    a.set_mode(True)
    a.send("고쳐줘")
    seen = []

    def came(kind):
        wait(lambda: seen.extend(a.next_events(0.1)) or any(e["type"] == kind for e in seen))
        return [e["undo"] for e in seen if e["type"] == kind]
    if first == "answer":
        late.set()
        assert came("ended") == [False]
        h.go.set()
        assert came("helper") == [True]
    else:
        h.go.set()
        assert came("helper") == [False]
        late.set()
        assert came("ended") == [True]
    assert a.undo_task() == "파일 2개를 되돌렸어요." and now() == {}


@pytest.fixture
def one(home, tmp_path):
    folder, write, now = home
    mode = tmp_path / "m.json"
    return folder, lambda work, name, text="new": note_work(work, mode) or write(name, text, mode), now


def test_what_was_changed_since_stays_and_is_named(one):
    folder, write, now = one
    write("w", "a"), write("w", "b"), write("w", "c")
    (folder / "b").write_text("mine")
    assert files.undo_work("w") == (2, ["b"], []) and now() == {"b": "mine"}
    assert files.undo_work("w") == (0, [], [])


def test_another_task_in_between_does_not_matter(one):
    _, write, now = one
    write("w", "a"), write("x", "b"), write("w", "c")
    assert files.undo_work("w") == (2, [], []) and now() == {"b": "new"}
    assert files.wrote_for("x") and not files.wrote_for("w")


def test_written_twice_goes_back_to_the_first_and_an_open_one_waits(one, monkeypatch):
    folder, write, now = one
    (folder / "a").write_text("old")
    write("w", "a", "1"), write("w", "a", "2")
    monkeypatch.setattr(files, "in_office", lambda p: True)
    assert files.undo_work("w") == (0, [], ["a"]) and now()["a"] == "2"
    monkeypatch.setattr(files, "in_office", lambda p: False)
    assert files.undo_work("w") == (1, [], []) and now() == {"a": "old"}


def test_a_big_task_keeps_its_beginning(one):
    _, write, now = one
    for i in range(30):
        write("w", f"{i:02}")
    assert files.undo_work("w")[0] == 30 and now() == {}
    for i in range(25):
        write(f"t{i}", f"{i:02}")
    assert not files.wrote_for("t4") and files.wrote_for("t5")


def test_moved_and_then_written(one):
    folder, write, now = one
    (folder / "a").write_text("old")
    write("w", "z")
    files._move(folder / "a", folder / "b")
    files._keep([(folder / "a", folder / "b")], [])
    write("w", "b", "new")
    assert files.undo_work("w") == (3, [], []) and now() == {"a": "old"}
