"""1.7.0: the first steps are done while Claude writes the rest, and never twice."""

import json
import threading
import time

import pytest

from test_app import make, until_ended  # noqa: F401
from triple import headstart as H
from triple.hands import is_a_screen_task

STEPS = [{"action": "press_element", "text": "파일"}, {"action": "type_into", "field": "이름", "text": "홍, \"길\" }"},
         {"action": "press_element", "text": "저장"}]


def events(tool: str, data: dict | str, name="mcp__triple__do_steps", size=7):
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)

    def line(ev):
        return json.dumps({"type": "stream_event", "event": ev}, ensure_ascii=False)
    yield line({"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": tool, "name": name}})
    for i in range(0, len(text), size):
        yield line({"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": text[i:i + size]}})


class Hands:
    one_monitor = True

    def __init__(self, answers=None, takes=0.0):
        self.done, self.answers, self.takes = [], answers or {}, takes

    def words(self):
        return ["파일", "이름"]

    def step(self, step):
        time.sleep(self.takes)
        self.done.append(step)
        name = step.get("text") if step["action"] == "press_element" else step.get("field")
        return self.answers.get(name, H.EARLY[step["action"]] + str(name))


def wait(until, s=3.0):
    end = time.monotonic() + s
    while not until() and time.monotonic() < end:
        time.sleep(0.005)
    assert until()


@pytest.mark.parametrize("size", [1, 3, 7, 1000])
def test_the_reader_gives_each_step_but_the_last(size):
    r, got = H.Reader(), []
    for line in events("t1", {"steps": STEPS, "say_after": "했어요"}, size=size):
        got += r.feed(line)
    assert [(n, s) for _, n, s in got] == list(enumerate(STEPS[:2]))


def test_a_single_press_is_known_when_more_follows_it():
    r = H.Reader()
    one = [x for line in events("t", {"text": "저장", "say_after": "네"}, "mcp__triple__press_element") for x in r.feed(line)]
    assert [s for _, _, s in one] == [{"action": "press_element", "text": "저장"}]
    alone = [x for line in events("u", {"text": "저장"}, "mcp__triple__press_element") for x in r.feed(line)]
    other = [x for line in events("v", {"steps": STEPS}, "mcp__triple__run_skill") for x in r.feed(line)]
    assert alone == other == []


def test_the_server_goes_on_after_what_is_done(tmp_path):
    hands, mode = Hands(), tmp_path / "runtime.json"
    head = H.HeadStart(mode, hands)
    for line in events("t1", {"steps": STEPS}):
        head.line(line)
    wait(lambda: len(hands.done) == 2)
    said, words = H.take(mode, STEPS)
    assert said == ["pressed 파일", "typed into 이름"] and words == {"파일", "이름"} and hands.done == STEPS[:2]
    assert H.went_on(said, STEPS, "1. press_element: pressed 저장") == \
        "1. press_element: pressed 파일\n2. type_into: typed into 이름\n3. press_element: pressed 저장"
    assert H.take(mode, STEPS) == ([], None)  # the same steps asked for again are done again


def test_the_server_waits_for_the_step_that_runs_and_no_more_are_begun(tmp_path):
    hands, mode = Hands(takes=0.25), tmp_path / "runtime.json"
    head = H.HeadStart(mode, hands)
    for line in events("t1", {"steps": STEPS}):
        head.line(line)
    wait(lambda: json.loads((tmp_path / "headstart.json").read_text("utf-8") or "{}").get("running")
         if (tmp_path / "headstart.json").exists() else False)
    said, _ = H.take(mode, STEPS)
    time.sleep(0.4)
    assert said == ["pressed 파일"] and hands.done == STEPS[:1]


def test_what_fails_or_needs_an_ok_is_left_to_the_server(tmp_path):
    hands, mode = Hands({"파일": "No element named like '파일'"}), tmp_path / "runtime.json"
    head = H.HeadStart(mode, hands)
    for line in events("t1", {"steps": STEPS}):
        head.line(line)
    wait(lambda: hands.done)
    time.sleep(0.05)
    assert H.take(mode, STEPS)[0] == [] and hands.done == STEPS[:1]


@pytest.mark.parametrize("first", [{"action": "click", "x": 1, "y": 2}, {"action": "press_key", "keys": "ctrl+w"},
                                   {**STEPS[0], "or": STEPS[2]}])
def test_only_named_steps_and_nothing_after_another_one(tmp_path, first):
    hands = Hands()
    head = H.HeadStart(tmp_path / "runtime.json", hands)
    for line in events("t1", {"steps": [first, *STEPS]}):
        head.line(line)
    time.sleep(0.05)
    assert hands.done == []


def test_a_late_window_does_not_do_what_the_server_has(tmp_path):
    hands, mode = Hands(), tmp_path / "runtime.json"
    head = H.HeadStart(mode, hands)
    held = threading.Event()
    head._go_on = lambda: held.wait(3)
    for line in events("t1", {"steps": STEPS}):
        head.line(line)
    assert H.take(mode, STEPS) == ([], None)
    held.set()
    time.sleep(0.1)
    assert hands.done == []


def test_other_steps_than_those_done_are_not_guessed_at(tmp_path):
    hands, mode = Hands(), tmp_path / "runtime.json"
    head = H.HeadStart(mode, hands)
    for line in events("t1", {"steps": STEPS}):
        head.line(line)
    wait(lambda: len(hands.done) == 2)
    time.sleep(0.05)
    with pytest.raises(H.Unclear):
        H.take(mode, STEPS[1:])


def test_the_end_of_the_request_ends_it(tmp_path):
    hands = Hands()
    head = H.HeadStart(tmp_path / "runtime.json", hands)
    lines = list(events("t1", {"steps": STEPS}, size=1000))
    head.line(lines[0])
    head.end()
    head._go_on = lambda: False
    head.line(lines[1])
    time.sleep(0.05)
    assert hands.done == []


@pytest.mark.parametrize("said, it_is", [("이 화면에서 파란 버튼 눌러줘", True), ("엑셀 표 색칠해줘", False), ("신청서 채워줘. 이름은 홍길동", True), ("엑셀 빈칸 채워줘", False),
                                         ("이 화면 보고 보고서 써줘", False), ("결제 버튼 눌러줘", False), ("왜 하늘은 파래?", False)])
def test_the_quicker_model_is_for_short_tasks_on_the_screen(said, it_is):
    assert is_a_screen_task(said) is it_is


# the screen goes along with what is said in a live talk --------------------------------------------------------
class Eyes:
    one_monitor, can_undo = True, False

    def __init__(self):
        self.shade, self.looks = 40, 0

    def look(self):
        import io

        from PIL import Image

        self.looks += 1
        out = io.BytesIO()
        Image.new("RGB", (320, 180), (self.shade,) * 3).save(out, format="JPEG")
        return out.getvalue()

    def names(self):
        return ""

    def __call__(self, text):
        return None

    def close(self): ...


def test_a_changed_screen_goes_along_once(make, monkeypatch):  # noqa: F811
    from triple.claude_session import TextDelta, TurnEnd
    from triple.config import Config

    a = make(*([TextDelta("네."), TurnEnd(True, "네.")] for _ in range(4)), hands=Eyes())
    monkeypatch.setattr(a, "_at_once", lambda chat, answer, text, spoken: text)
    a._live = True
    a.live_talk(True)
    had = []
    for shade in (40, 40, 200):
        a._hands.shade = shade
        a._heard({"event": "state", "state": "listening"})
        a._heard({"event": "heard", "text": "요즘 어떻게 지내"})
        until_ended(a)
        had.append(bool(a.sessions[0].pictures))
    assert had == [True, False, True]
    monkeypatch.setattr(a, "_cfg", lambda: Config(live_sees=False))
    a._hands.shade, looks = 90, a._hands.looks
    a._heard({"event": "state", "state": "listening"})
    a._heard({"event": "heard", "text": "그렇구나"})
    until_ended(a)
    assert a._hands.looks == looks and not a.sessions[0].pictures


@pytest.mark.parametrize("button, kept", [("삭제", False), ("보내기", False), ("결제하기", False), ("Send", False), ("저장", True),
                                          ("보낸 편지함", True)])
@pytest.mark.parametrize("many", [False, True])
def test_a_vague_request_never_teaches_a_final_press(button, kept, many):
    from triple.hands import pays_sends_or_deletes, steps_to_keep

    call = ("mcp__triple__press_element", {"text": button}, True, f"pressed {button} (Button)")
    if many:
        call = ("mcp__triple__do_steps", {"steps": [{"action": "press_element", "text": "파일"},
                                                    {"action": "press_element", "text": button}]}, True, "1. press_element: pressed")
    assert bool(steps_to_keep("그거 해줘", [call])) is kept
    assert pays_sends_or_deletes([{"tool": "press_element", "given": {"text": button}}]) is not kept


def test_what_was_written_down_before_is_not_kept_either(make):  # noqa: F811
    import json as j

    a = make()
    steps = [{"action": "tool", "tool": "press_element", "given": {"text": "삭제"}}]
    a._asked_path.write_text(j.dumps([{"said": "그거 해줘", "steps": steps}] * 3), encoding="utf-8")
    assert a.often() == [{"said": "그거 해줘", "times": 3, "can": False}]
    with pytest.raises(ValueError):
        a.keep_often("그거 해줘")
