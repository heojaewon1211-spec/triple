"""1.7.0: several Triples at once. Helpers do file work, the first one stays free for the user."""

import asyncio
import threading
import time

import pytest

from test_app import Session, make, until_ended  # noqa: F401
from triple import claims
from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd
from triple.config import Config
from triple.helpers import TOOLS


def given(*tasks):
    for i, t in enumerate(tasks):
        yield ToolUse("mcp__triple__give_to_helper", t, f"g{i}")
        yield ToolDone(f"g{i}", True, "Given. The user sees it and hears when it is done.")
    yield TextDelta("도우미에게 맡겼어요.")
    yield TurnEnd(True, "")


class Slow(Session):
    """Works until it is let go."""

    def __init__(self, *events):
        super().__init__([list(events)])
        self.go = threading.Event()

    def send(self, text, pictures=None, still_wanted=lambda: True):
        self.sent.append(text)
        yield ToolUse("mcp__triple__write_sheet", {"file": "문서/매출.xlsx"}, "w")
        while not self.go.wait(0.01) and not self.cut.is_set():
            pass
        if self.cut.is_set():
            yield TurnEnd(False, "stopped")
            return
        yield from self.turns.pop(0)


def crew_of(a, *helpers):
    line, slots = list(helpers), []
    a._crew._make = lambda slot, path: slots.append((slot, path.name)) or line.pop(0)
    return slots


def wait(until, s=5.0):
    end = time.monotonic() + s
    while not until() and time.monotonic() < end:
        time.sleep(0.01)
    assert until()


DONE = (TextDelta("매출.xlsx에 합계를 적었어요."), TurnEnd(True, ""))


def test_a_helper_works_while_the_user_goes_on_talking(make):  # noqa: F811
    a = make(list(given({"name": "매출 정리", "task": "매출.xlsx 합계"})), [TextDelta("네."), TurnEnd(True, "네.")],
             [TextDelta("그럼요."), TurnEnd(True, "그럼요.")])
    h = Slow(*DONE)
    slots = crew_of(a, h)
    a.send("매출 정리해줘")
    until_ended(a)
    wait(lambda: a._crew.all() and a._crew.all()[0]["step"])
    assert a.start()["crew"] == [{"id": 1, "name": "매출 정리", "state": "working", "step": "표에 쓰기: 매출.xlsx"}]
    assert slots == [(1, "helper-1.json")] and h.sent == ["매출.xlsx 합계"]
    a.send("오늘 무슨 요일이야?")  # the first Triple is free
    until_ended(a)
    h.go.set()
    wait(lambda: not a._crew.all())
    chat = a.open_chat(a._current)
    wait(lambda: "합계를 적었어요" in str(a.open_chat(a._current)["messages"][-1]))
    assert h.closed and chat["messages"]
    a.send("고마워")
    until_ended(a)
    assert "your helper '매출 정리' is done: 매출.xlsx에 합계를 적었어요." in a.sessions[0].sent[-1]


def test_two_at_once_the_third_waits_and_the_results_are_put_together(make):  # noqa: F811
    tasks = [{"name": f"일 {i}", "task": f"t{i}", "then": "세 결과를 한 표로"} for i in range(3)]
    a = make(list(given(*tasks)), [TextDelta("합쳤어요."), TurnEnd(True, "합쳤어요.")])
    hs = [Slow(*DONE) for _ in range(3)]
    slots = crew_of(a, *hs)
    a.send("세 파일을 정리해서 합쳐줘")
    until_ended(a)
    wait(lambda: hs[0].sent and hs[1].sent)
    assert [h["state"] for h in a._crew.all()] == ["working", "working", "waiting"] and not hs[2].sent
    hs[0].go.set()
    wait(lambda: hs[2].sent)
    assert sorted(slots) == [(1, "helper-1.json"), (1, "helper-1.json"), (2, "helper-2.json")]
    assert len(a.sessions[0].sent) == 1  # not before all of them are done
    hs[1].go.set()
    hs[2].go.set()
    wait(lambda: len(a.sessions[0].sent) == 2)
    assert a.sessions[0].sent[1].count("세 결과를 한 표로") == 1 and a.sessions[0].sent[1].count("is done") == 3


def test_one_helper_is_stopped_and_nothing_goes_on_from_it(make):  # noqa: F811
    a = make(list(given({"name": "가", "task": "a", "then": "합치기"}, {"name": "나", "task": "b"})))
    one, two = Slow(*DONE), Slow(*DONE)
    crew_of(a, one, two)
    a.send("둘 다 해줘")
    until_ended(a)
    wait(lambda: one.sent and two.sent)
    first = next(h for h in a._crew.all() if h["name"] == ("가" if one.sent == ["a"] else "나"))
    a.stop_helper(first["id"])
    wait(lambda: len(a._crew.all()) == 1)
    assert one.cut.is_set() and not two.cut.is_set()
    with pytest.raises(ValueError):
        a.set_mode(False)
    a.stop()  # 멈춰, with nothing else at work: the helpers stop
    wait(lambda: not a._crew.all())
    time.sleep(0.05)
    assert len(a.sessions[0].sent) == 1


def test_helpers_have_the_file_tools_only(monkeypatch):
    from triple.mcp_server import create_server

    monkeypatch.setenv("TRIPLE_APP", "1")
    names = {t.name for t in asyncio.run(create_server(Config(), task_tools=False).list_tools())}
    assert "give_to_helper" in names and "click" in names
    monkeypatch.setenv("TRIPLE_HELPER", "1")
    assert {t.name for t in asyncio.run(create_server(Config(), task_tools=False).list_tools())} == set(TOOLS)
    from triple.runtime import default_mode_path

    assert default_mode_path().name == "helper-1.json"


@pytest.fixture
def two(monkeypatch, tmp_path):
    monkeypatch.setattr(claims, "claims_path", lambda: tmp_path / "claims.json")
    monkeypatch.setenv("TRIPLE_APP", "1")

    def be(who):
        monkeypatch.setenv("TRIPLE_HELPER", who) if who else monkeypatch.delenv("TRIPLE_HELPER", raising=False)
    return be


def test_a_file_belongs_to_one_of_them(two, tmp_path):
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    two("1")
    assert claims.claim([a]) == "" and claims.claim([a]) == ""
    two("")
    assert claims.claim([b, a]) == "a.xlsx" and claims.claim([b]) == ""
    claims.free("helper-1")
    assert claims.claim([a]) == ""
    two("2")
    assert claims.claim([b]) == "b.xlsx"
    claims.free()
    assert claims.claim([b]) == ""


def test_one_question_at_a_time(two):
    said, go = [], threading.Event()

    def ask(name, wait_for):
        with claims.one_card(5):
            said.append(name)
            wait_for and wait_for.wait(3)
    t = threading.Thread(target=ask, args=("a", go))
    t.start()
    wait(lambda: said == ["a"])
    u = threading.Thread(target=ask, args=("b", None))
    u.start()
    time.sleep(0.25)
    assert said == ["a"]
    go.set()
    u.join(3)
    t.join(3)
    assert said == ["a", "b"]
