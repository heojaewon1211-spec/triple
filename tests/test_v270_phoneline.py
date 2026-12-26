"""2.7, part 5: asking the PC from the phone, and files both ways."""
import base64
import threading
import time

import pytest
from test_app import Session, make, until_ended  # noqa: F401
from test_v170_helpers import wait

from triple import phoneline as L
from triple.android import PhoneError, Phones
from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd
from triple.filelock import write_json
from triple.runtime import asked_on, note_phone


class Phone:
    """The phone's end: what the user asks there, and what it is told."""

    def __init__(self):
        self.line, self.files, self.told, self.got, self.done, self.gone, self.fails, self.deaf = [], {}, [], {}, [], False, 0, 0
        self.new = threading.Condition()

    def link(self, row, phones=None):
        return Link(self, row)

    def asks(self, **what):
        with self.new:
            self.line.append(what)
            self.new.notify_all()


class Link:
    def __init__(self, phone, row):
        self.p, self.row, self.off = phone, row, False

    def ask(self, do, seconds=15, **g):
        p = self.p
        if self.off or p.gone:
            raise PhoneError("gone")
        if do == "wait":
            with p.new:
                p.done += [g["done"]] if "done" in g else []
                p.line = [i for i in p.line if i["id"] != g.get("done")]
                if not p.line:
                    p.new.wait(0.2)
                return {"item": p.line[0]} if p.line else {}
        if do == "take":
            if p.fails:
                p.fails -= 1
                raise PhoneError("broke off")
            data = p.files[g["file"]]
            piece = data[g["at"]:g["at"] + g["most"]]
            return {"data": base64.b64encode(piece).decode(), "end": g["at"] + len(piece) >= len(data)}
        if do == "tell":
            if p.deaf:
                p.deaf -= 1
                raise PhoneError("not there just now")
            assert g.pop("nr")
            p.told.append(g)
        if do == "put":
            have = p.got.setdefault(g["name"], bytearray())
            assert len(have) == g["at"]
            have += base64.b64decode(g["data"])
            return {"saved": f"Download/Triple/{g['name']}"} if g["end"] else {}
        return {}

    def hang_up(self):
        self.off = True

    close = hang_up


@pytest.fixture
def there(tmp_path, monkeypatch):
    p = Phone()
    phones = Phones(tmp_path / "android.json")
    write_json(phones.path, [{"phone": "p1", "name": "Pixel", "token": "t", "address": "x", "key": "k"}])
    monkeypatch.setattr(L, "_AGAIN", (0.05,))
    p.phones, p.asked, p.stops = phones, [], []
    p.make = lambda: L.PhoneLine(lambda *a: p.asked.append(a), p.stops.append, phones, p.link, lambda: tmp_path / "in")
    p.pc = p.make()
    p.pc.look()
    yield p
    p.pc.close()


def test_asked_there_heard_here_once(there, tmp_path):
    there.asks(id=5, text=" 메모장 열어줘 ", fresh=True)
    wait(lambda: there.asked)
    wait(lambda: 5 in there.done)
    assert there.asked == [("p1", "메모장 열어줘", [], True)]
    there.asks(id=5, text="메모장 열어줘")  # it did not hear that it was taken
    there.asks(id=6, stop=True)
    wait(lambda: there.stops)
    assert len(there.asked) == 1 and there.stops == ["p1"]
    there.pc.close()
    there.asks(id=6, text="다시")
    there.pc = again = there.make()  # Triple was started anew: still not twice
    again.look()
    time.sleep(0.4)
    assert len(there.asked) == 1


def test_files_come_whole_with_plain_names(there, tmp_path):
    big = bytes(range(256)) * 5000
    there.files = {"f1": big, "f2": b"x"}
    there.fails = 1  # breaks off once: it is asked for again
    there.asks(id=1, text="정리해줘", files=[{"id": "f1", "name": "../../evil/사진.jpg", "size": len(big)}, {"id": "f2", "name": "con.txt", "size": 1}])
    wait(lambda: there.asked or there.told)
    assert there.told and "broke off" in there.told[0]["problem"] and not there.asked and not list((tmp_path / "in").glob("*"))
    there.asks(id=2, text="정리해줘", files=[{"id": "f1", "name": "../../evil/사진.jpg", "size": len(big)}, {"id": "f2", "name": "con.txt", "size": 1}])
    wait(lambda: there.asked)
    a, b = there.asked[0][2]
    assert a.parent == b.parent == tmp_path / "in" and a.read_bytes() == big and "사진.jpg" in a.name and b.name == "_con.txt"
    there.asks(id=3, text="", files=[{"id": "f2", "name": "con.txt", "size": 9}])  # less than it said
    wait(lambda: len(there.told) > 1)
    assert "끝까지" in there.told[1]["problem"] and len(list((tmp_path / "in").iterdir())) == 2


@pytest.mark.parametrize("name, plain", [("a.jpg", "a.jpg"), ("a/b\\c.txt", "a_b_c.txt"), ("..", "file"), ("", "file"), ("NUL", "_NUL"), ("com1.txt", "_com1.txt"), ("x" * 300 + ".png", "x" * 120 + ".png"),
                                         ("휴가 사진 (1).heic", "휴가 사진 (1).heic"), ("photo\u202egpj.exe", "photo_gpj.exe"), ("a:b.txt", "a_b.txt"), (".hidden", "hidden")])
def test_names(name, plain):
    assert L.safe_name(name) == plain


def test_a_phone_that_is_away_is_looked_for_and_a_forgotten_one_is_not(there):
    there.gone = True
    time.sleep(0.2)
    there.asks(id=1, text="가")
    there.gone = False
    wait(lambda: there.asked)
    there.phones.forget("p1")
    there.pc.look()
    there.asks(id=2, text="나")
    time.sleep(0.3)
    assert len(there.asked) == 1 and there.pc._links == {}


def test_of_several_steps_only_the_last_is_told(there):
    for i in range(30):
        there.pc.tell("p1", step=str(i))
    there.pc.tell("p1", state="done", text="끝")
    wait(lambda: any(t.get("state") for t in there.told))
    assert there.told[-1] == {"state": "done", "text": "끝"} and there.told[-2] == {"step": "29"}


def test_a_file_to_the_phone_in_pieces(there, tmp_path):
    f = tmp_path / "큰 파일.bin"
    f.write_bytes(b"ab" * 700_000)
    (tmp_path / "empty.txt").write_bytes(b"")
    link = there.link({"token": "t"})
    assert L.put(link, f) == "Download/Triple/큰 파일.bin" and bytes(there.got["큰 파일.bin"]) == f.read_bytes()
    assert L.put(link, tmp_path / "empty.txt") and there.got["empty.txt"] == b""


# in the app ---------------------------------------------------------------------------------------------------------
class Line:
    def __init__(self):
        self.told = []

    def tell(self, phone, **what):
        self.told.append(what)

    def look(self): ...
    def close(self): ...


def turn():
    yield ToolUse("mcp__triple__open_app", {"name": "메모장"}, "1")
    yield ToolDone("1", True, "OK")
    yield TextDelta("메모장을 열었어요.")
    yield TurnEnd(True, "")


def test_a_request_from_the_phone_has_a_talk_of_its_own_and_is_told_there(make):  # noqa: F811
    a = make(list(turn()), list(turn()))
    a._line = Line()
    a._ask_from_phone("p1", "이 메모를 자세히 봐줘", [])
    seen = until_ended(a)
    chat = next(e["chat"] for e in seen if e["type"] == "began")
    wait(lambda: a._line.told[-1].get("state") == "done")  # the page hears it first, then the phone
    assert a._current is None and a._line.told[0]["state"] == "working" and a._line.told[0]["practice"] is True
    assert a._line.told[-1] == {"state": "done", "text": "메모장을 열었어요.", "problem": ""}
    assert any("step" in t for t in a._line.told)
    a._ask_from_phone("p1", "그리고 이것도 자세히 봐줘", [])
    assert next(e["chat"] for e in until_ended(a) if e["type"] == "began") == chat
    wait(lambda: asked_on(a._mode_path) == "")  # over: at the PC it is asked at the PC again


def test_files_go_along_or_are_only_kept(make, tmp_path):  # noqa: F811
    from PIL import Image

    a = make(list(turn()))
    a._line = Line()
    pic, doc = tmp_path / "a.jpg", tmp_path / "b.pdf"
    Image.new("RGB", (3000, 2000), "red").save(pic)
    doc.write_bytes(b"%PDF")
    a._ask_from_phone("p1", "", [doc])
    assert a._running is None and "b.pdf" in a._line.told[0]["text"]
    a._ask_from_phone("p1", "이거 뭐야", [pic, doc])
    until_ended(a)
    said = a.sessions[0].sent[0] if hasattr(a.sessions[0], "sent") else a.sessions[0].asked[0]
    assert str(pic) in str(said) and str(doc) in str(said)


def test_the_card_goes_to_the_phone_when_asked_from_there(tmp_path, monkeypatch):
    from triple.config import Config
    from triple.direct import DirectTools

    t = DirectTools(Config())
    asked = []

    class Overlay:
        unanswered = False

        def confirm(self, *a):
            asked.append("pc")
            return True
    t._rt = type("R", (), {"overlay": Overlay(), "guard": None})()
    t._mode_file = tmp_path / "r.json"
    monkeypatch.setattr("triple.android.ask_both", lambda overlay, work, aside, task, card, title, body, seconds, proceed, after: asked.append((title, body, proceed)) or "late")
    monkeypatch.setattr("triple.android.Phones.all", lambda self: [{"phone": "p1", "token": "t", "address": "x:1", "key": "k"}])
    assert t._ask_user("보낼까요?\n되돌릴 수 없어요", 5, True) is True and asked == ["pc"]
    note_phone("p1", t._mode_file)
    assert t._ask_user("보낼까요?\n되돌릴 수 없어요", 5, True) is False
    assert asked[1] == ("보낼까요?", "되돌릴 수 없어요", False) and t._rt.overlay.unanswered


def test_an_answer_the_phone_could_not_hear_is_said_again(there):
    p, line = there, there.pc
    p.deaf = 2
    line.tell("p1", state="done", text="끝")
    wait(lambda: p.told == [{"state": "done", "text": "끝"}])


def test_a_folder_that_cannot_be_written_does_not_end_the_listening(there, monkeypatch):
    p, line = there, there.pc
    p.files["f1"] = b"x"

    class Full:
        def mkdir(self, **k):
            raise OSError("full")

    good, line._folder = line._folder, Full
    p.asks(id=1, text="", files=[{"id": "f1", "name": "a.txt", "size": 1}])
    wait(lambda: any("full" in t.get("problem", "") for t in p.told))
    line._folder = good
    p.asks(id=2, text="", files=[{"id": "f1", "name": "a.txt", "size": "?"}])
    wait(lambda: 2 in p.done)
    p.asks(id=3, text="", files=[{"id": "f1", "name": "a.txt", "size": 1}])
    wait(lambda: 3 in p.done)


def test_stopped_on_the_phone_before_its_turn(make):  # noqa: F811
    a = make()
    a._line = Line()
    a._running = {"id": "of the pc", "messages": [{"parts": []}]}
    a._ask_from_phone("p1", "메모장 열어서 적어줘", [])
    assert len(a._waiting) == 1 and "끝나면" in a._line.told[-1]["step"]
    a._stop_from_phone("p1")
    assert not a._waiting and a._line.told[-1]["state"] == "done" and not a._stopping
    a._ask_from_phone("p1", "메모장 열어서 적어줘", [])
    a._interrupt()  # 멈춤 on the PC: the phone does not wait for ever
    assert not a._waiting and a._line.told[-1]["state"] == "done"
    a._running = None


def test_what_waits_comes_even_when_the_talk_before_it_is_gone(make):  # noqa: F811
    from triple.app import Along

    a = make(list(turn()), list(turn()))
    a._line = Line()
    a._waiting.append(("deleted meanwhile", "이것도", False, Along([])))
    a._waiting.append(("phone", "폰에서 시킨 일이야", False, Along([], "", "", "", "p1")))
    a._ask_from_phone("p1", "첫 번째 일을 해줘", [])
    wait(lambda: sum(t.get("state") == "done" for t in a._line.told) == 2)
    assert not a._waiting
