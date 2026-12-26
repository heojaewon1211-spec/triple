"""1.5.2: what is done without Claude (triple.hands)."""

import pytest

from triple.hands import Hands, NoCards, blanks_in, is_one_easy_thing, plain_words, steps_to_keep, words_for
from triple.learn import Skills, replay
from triple.reflex import Handoff, Reflex

OPEN = ("mcp__triple__open_app", {"name": "메모장"}, True, "opened 메모장")


def test_steps_in_one_call_are_kept_one_by_one():
    steps = steps_to_keep("새 문서 만들어줘", [OPEN, ("mcp__triple__screenshot", {}, True, ""), (
        "mcp__triple__do_steps", {"steps": [{"action": "press_element", "text": "파일", "expect": "새로 만들기"},
                                            {"action": "press_key", "keys": "ctrl+n"}]}, True, "1. OK")])
    assert [(s["tool"], s["given"]) for s in steps] == [
        ("open_app", {"name": "메모장"}), ("press_element", {"text": "파일"}), ("press_key", {"keys": "ctrl+n"})]


@pytest.mark.parametrize("request_, calls", [
    ("오늘 날씨 알려줘", [OPEN]),  # wants an answer
    ("메모장 열어줘", [OPEN, ("mcp__triple__click", {"x": 1, "y": 2}, True, "OK")]),  # a point is not the same again
    ("메일 보내줘", [OPEN, ("mcp__triple__confirm", {"action": "보내기"}, True, "approved")]),  # asked each time
    ("로그인해줘", [OPEN, ("mcp__triple__type_text", {"text": "password: hunter2"}, True, "OK")]),
    ("파일 열어줘", [("mcp__triple__open_app", {"name": "x"}, True, "No program called")]),
    ("저장해줘", [("mcp__triple__do_steps", {"steps": [{"action": "press_key", "keys": "a"}]}, True,
              "1. press_key: Blocked\nsteps 2-3 were not done")]),
    ("화면 봐", [("mcp__triple__screenshot", {}, True, "")]),
    ("메모장 열어줘", [("mcp__triple__open_app", {"name": "메모장"}, None, "")]),  # how it went is not known
])
def test_what_is_not_kept(request_, calls):
    assert steps_to_keep(request_, calls) == []


class Direct:
    def __init__(self, **answers):
        self.did, self.answers = [], answers
        self.cfg = type("C", (), {"shortcuts": {}})()
        self.apps = type("A", (), {"asked": lambda s, t: None})()
        guard = type("G", (), {"stop_count": 0, "reset": lambda s: None})()
        self.rt = type("R", (), {"guard": guard})()

    def _focus_now(self):
        return "edit"

    def __getattr__(self, name):
        if name.startswith("_") or name in ("new_request", "fits_here"):
            raise AttributeError(name)
        return lambda *a, **k: self.did.append((name, *a, *k.values())) or self.answers.get(name, "OK")


STEPS = [{"action": "tool", "tool": "open_app", "given": {"name": "메모장"}},
         {"action": "tool", "tool": "press_element", "given": {"text": "파일"}}]


def test_kept_steps_run_again_and_stop_where_it_differs():
    d = Direct()
    assert replay(STEPS, d).endswith("done: 2/2 steps")
    assert d.did == [("open_app", "메모장"), ("press_element", "파일", 3.0)]
    keys = [{"action": "tool", "tool": "press_key", "given": {"keys": k}} for k in ("ctrl+n", "ctrl+a")]
    d = Direct()
    replay(keys, d)
    assert d.did == [("press_key", "ctrl+n"), ("settle",), ("press_key", "ctrl+a")]  # the screen answers a key
    assert "stopped at step 2/2: look at the screen" in replay(STEPS, Direct(press_element="No element"))
    assert "stopped at step 1/1" in replay([{"action": "tool", "tool": "close", "given": {}}], Direct())


def hands(tmp_path, direct, asked=False):
    Skills(tmp_path / "s.json").save("메모장에서 파일 눌러줘", STEPS, said="메모장에서 파일 눌러줘")
    cards = NoCards()
    h = Hands(Reflex(direct, (0, 0), skills=lambda: Skills(tmp_path / "s.json")), cards)
    if asked:
        direct.press_element = lambda *a, **k: cards.confirm() or "The user declined: press 보내기"
        direct.run_skill = lambda n: replay(STEPS, direct)
    return h


def test_the_same_words_start_it(tmp_path):
    d = Direct()
    h = hands(tmp_path, d)
    assert h.knows("메모장에서 파일  눌러줘.", goes_on=True) and not h.knows("메모장에서 표 만들어줘", goes_on=False)
    assert "배운 작업" in h.do("메모장에서 파일 눌러줘") and d.did == [("run_skill", "메모장에서 파일 눌러줘")]


def test_what_needs_the_users_ok_goes_to_claude(tmp_path):
    done = hands(tmp_path, Direct(), asked=True).do("메모장에서 파일 눌러줘")
    assert isinstance(done, Handoff) and "needs the user's OK" in done


def test_one_bare_word_in_a_talk_is_claudes(tmp_path):
    h = hands(tmp_path, Direct())
    assert h.knows("올려줘", goes_on=False) and not h.knows("올려줘", goes_on=True)


def test_a_tools_answer_is_read_as_claude_code_sends_it():
    import json

    from triple.claude_session import ToolDone, parse_events

    def line(content, **more):
        return json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": content, **more}]}})

    for content in ('{"result":"No program called"}', "No program called",
                    [{"type": "text", "text": "No program called"}, {"type": "image"}]):
        (done,) = parse_events(line(content))
        assert isinstance(done, ToolDone) and (done.id, done.ok, done.text) == ("t1", True, "No program called")
    assert parse_events(line("x", is_error=True))[0].ok is False
    assert parse_events('{"type": "user", "message": {"content": "words"}}') == []


# the same sentence with other words (1.5.3) --------------------------------------------------------------------
MILK = [{"action": "tool", "tool": "open_app", "given": {"name": "메모장"}},
        {"action": "tool", "tool": "type_text", "given": {"text": "우유\n"}}]


def test_the_typed_word_may_be_another_one(tmp_path):
    said = "메모장에 우유를 적어줘"
    steps, blanks = blanks_in(said, MILK)
    assert blanks == {"쓸 말": "우유"} and steps[1]["given"]["text"] == "{쓸 말}\n" and MILK[1]["given"]["text"] == "우유\n"
    store = Skills(tmp_path / "s.json")
    store.save(said, steps, said=said, blanks=blanks)
    d = Direct()
    h = Hands(Reflex(d, (0, 0), skills=lambda: store), NoCards())
    assert h.knows("메모장에 계란 두 판을 적어줘", goes_on=True) and h.knows(said, goes_on=True)
    h.do("메모장에 계란을 적어줘.")
    assert d.did == [("run_skill", said, 1, {"쓸 말": "계란"})]
    from triple.learn import fill
    assert fill(store.get(said), {"쓸 말": "계란"})[1]["given"]["text"] == "계란\n"


@pytest.mark.parametrize("text", [
    "메모장에 계란을 지워줘", "일기장에 계란을 적어줘", "메모장에 생일 축하 편지를 적어줘", "메모장에 계란을 적고 저장하고 메일을 적어줘",
    "메모장에 아까 그거를 적어줘", "메모장에 비밀번호 hunter2를 적어줘", "메모장에 를 적어줘"])
def test_other_sentences_are_claudes(text):
    assert words_for("메모장에 우유를 적어줘", {"쓸 말": "우유"}, text) is None


def test_no_blank_for_a_word_that_is_used_elsewhere_too():
    twice = [*MILK, {"action": "tool", "tool": "press_element", "given": {"text": "우유"}}]
    assert blanks_in("메모장에 우유 적어줘", twice)[1] == {}
    assert blanks_in("메모장에 장볼 것 적어줘", MILK)[1] == {}  # Claude chose the words


@pytest.mark.parametrize("text, easy", [
    ("새 탭 하나 열어줘", True), ("소리 좀 줄여줘", True), ("저장해줘", False), ("메일 보내줘", False), ("파일 다 지워줘", False),
    ("크롬 열고 날씨 검색해줘", False), ("지난달 매출 분석해줘", False), ("인스타에 사진 올려줘", False), ("왜 안 돼?", False)])
def test_what_is_one_easy_thing(text, easy):
    assert is_one_easy_thing(text) is easy


def test_the_pages_own_words():
    assert plain_words('배운 일 "보고" 해줘') == "보고 해줘" and plain_words("보고 해줘") == "보고 해줘"
