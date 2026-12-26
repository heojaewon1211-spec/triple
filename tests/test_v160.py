"""1.6.0: when Claude breaks off, letters that are not English, what Claude is told besides the user's words."""

import json

import pytest
from test_app import OPEN, Session, make, until_ended  # noqa: F401
from test_claude_session import make_session, result
from test_fast_paths import E, desk, reflex  # noqa: F401 - fixtures

from triple.app import GO_ON
from triple.claude_session import Retrying, TextDelta, ToolUse, TurnEnd, parse_events, trouble

CLICK = ToolUse("mcp__triple__click", {"x": 1, "y": 2}, "t1")
GONE = TurnEnd(False, "Claude Code stopped (exit 1).", died=True)


@pytest.mark.parametrize("said, kind", [
    ("Not logged in · Please run /login", "login"), ("Invalid API key · Please run /login", "login"),
    ("API Error: 401 OAuth token has expired", "login"),
    ("You've hit your session limit · resets 3pm (Asia/Seoul)", "limit"), ("Claude AI usage limit reached|1893456000", "limit"),
    ("API Error: 529 Overloaded", "busy"), ("API Error: Unable to connect to API (ENOTFOUND)", "offline"),
    ("Connection error.", "offline"), ("Request timed out.", "offline"), ("Prompt is too long", ""),
])
def test_what_went_wrong_is_said_in_plain_words(said, kind):
    got, words = trouble(TurnEnd(False, said))
    assert got == kind and (words == said if not kind else said not in words)


def test_when_the_limit_is_over_is_said():
    assert "3pm (Asia/Seoul)" in trouble(TurnEnd(False, "You've hit your limit · resets 3pm (Asia/Seoul)"))[1]
    assert "2030" not in (said := trouble(TurnEnd(False, "usage limit reached|1893456000"))[1]) and "1월 1일" in said


def test_an_end_without_an_answer_is_told_from_one_with():
    s, _ = make_session(([], 1, ""), ([result(False, "boom")], None, ""))
    end = list(s.send("hi"))[-1]
    assert end.died and trouble(end)[0] == "gone"
    assert not list(s.send("hi"))[-1].died


def test_claude_code_asking_again_is_heard():
    assert parse_events(json.dumps({"type": "system", "subtype": "api_retry", "attempt": 2, "max_retries": 10})) == [Retrying(2, 10)]


def test_claude_that_ended_before_it_did_anything_is_asked_once_more(make):  # noqa: F811
    a = make(sessions=[Session([[GONE], OPEN])])
    a.send("메모장 열어줘")
    assert until_ended(a)[-1]["problem"] == "" and len(a.sessions[0].sent) == 2


def test_it_is_not_asked_for_ever(make):  # noqa: F811
    a = make(sessions=[Session([[GONE], [GONE]])])
    a.send("메모장 열어줘")
    end = until_ended(a)[-1]
    assert end["trouble"] == "gone" and "꺼졌어요" in end["problem"] and len(a.sessions[0].sent) == 2


def test_what_broke_off_in_the_middle_goes_on_only_when_the_user_says_so(make):  # noqa: F811
    a = make(sessions=[Session([[CLICK, GONE], [CLICK, GONE], [TextDelta("다 했어요."), TurnEnd(True)]])])
    a.send("민수에게 메일 보내줘")
    assert until_ended(a)[-1]["trouble"] == "gone" and len(a.sessions[0].sent) == 1  # a click may have happened
    for _ in range(2):  # it breaks again: still about the first request
        a.go_on()
        until_ended(a)
        told = a.sessions[0].sent[-1]
        assert told.startswith(GO_ON) and "민수에게 메일 보내줘" in told and "Do not repeat" in told
    shown = a.open_chat(a.chats()[0]["id"])["messages"]
    assert [m["text"] for m in shown if m["role"] == "user"] == ["민수에게 메일 보내줘", GO_ON, GO_ON]
    with pytest.raises(ValueError):
        a.go_on()  # it is done


def test_a_line_that_looks_like_a_note_stays_the_users(make):  # noqa: F811
    a = make([TurnEnd(True)])
    said = "이렇게 적어줘\n(the window of 창문) 그리고 저장해줘"
    a.send(said)
    assert next(e for e in until_ended(a) if e["type"] == "began")["text"] == said


# what was heard wrongly -------------------------------------------------------------------------------------
@pytest.fixture
def words(tmp_path, monkeypatch):
    from triple import misheard

    monkeypatch.setattr(misheard, "_path", lambda: tmp_path / "misheard.json")
    return misheard


def test_a_word_put_right_once_is_right_the_next_time(words):
    assert words.learn("그럼 들어가서 이메일 확인해줘", "크롬 들어가서 이메일 확인해줘") == [{"heard": "그럼", "means": "크롬", "then": ["들어가서"]}]
    assert words.put_right("그럼 들어가서 날씨 찾아줘") == "크롬 들어가서 날씨 찾아줘"
    assert words.put_right("그럼 켜줘") == "크롬 켜줘"
    assert words.put_right("그럼 내일 보자") == "그럼 내일 보자" and words.put_right("그럼에도 열어") == "그럼에도 열어"


def test_a_name_is_right_with_every_ending(words):
    words.learn("김민쑤에게 메일 보내줘", "김민수에게 메일 보내줘")
    assert words.put_right("김민쑤한테 전화하고 김민쑤 찾아줘") == "김민수한테 전화하고 김민수 찾아줘"
    words.forget("김민쑤")
    assert words.put_right("김민쑤") == "김민쑤"


@pytest.mark.parametrize("heard, meant", [
    ("메모장 열어줘", "계산기 열어줘"),  # another wish, not another sound
    ("로그인 눌러줘", "로그인 누르지마"), ("멈처", "멈춰"), ("그럼 열어줘", "그럼 열어줘")])
def test_what_is_not_learned(words, heard, meant):
    assert words.learn(heard, meant) == [] and words.known() == []


def test_the_other_way_round_replaces_it(words):
    words.teach("그럼", "크롬")
    words.teach("크롬", "그럼")
    assert [(r["heard"], r["means"]) for r in words.known()] == [("크롬", "그럼")]
    with pytest.raises(ValueError):
        words.teach("취소", "추가")


def test_put_right_in_the_chat_it_is_done_as_it_was_meant(make, words):  # noqa: F811
    a = make([TurnEnd(True)], [TurnEnd(True)])
    a.talk()
    a.ears[0].hear({"event": "heard", "text": "그럼 들어가서 날씨 봐줘"})
    until_ended(a)
    assert a.heard_wrong("그럼 들어가서 날씨 봐줘", "크롬 들어가서 날씨 봐줘") == [{"heard": "그럼", "means": "크롬"}]
    until_ended(a)
    assert a.sessions[0].sent[-1].startswith("크롬 들어가서 날씨 봐줘\n(The user's last words were heard wrongly")
    said = a.open_chat(a.chats()[0]["id"])["messages"]
    assert said[0]["spoken"] and "spoken" not in said[2] and said[2]["text"] == "크롬 들어가서 날씨 봐줘"


# the microphone test ------------------------------------------------------------------------------------------
def test_reading_the_sentences_out(make, words):  # noqa: F811
    from triple.mictest import SENTENCES

    a = make()
    assert a.mic_test("start")["wanted"] == SENTENCES[0] and a.ears[0].told[-1] == "test on"
    a.ears[0].hear({"event": "tested", "text": "뭐라고", "seconds": 9})
    assert a.mic_test("again")["at"] == 0
    for s in SENTENCES:
        a.ears[0].hear({"event": "tested", "text": s.replace("크롬", "그럼"), "seconds": 0.8})
    last = a.next_events(0.1)[-1]
    assert last["result"] | {"version": ""} == {"said": 20, "right": 18, "letters": last["result"]["letters"], "seconds": 0.8,
                                                "version": "", "teach": 2}
    assert a.ears[0].told[-1] == "test off" and a.mic_learn() == [{"heard": "그럼", "means": "크롬"}]
    assert a.mic_test("stop")["before"][0]["right"] == 18 and not any(s.sent for s in a.sessions)


def test_what_is_read_out_is_not_done(tmp_path):
    from test_bridge import bridge

    b, out, _, listener, _ = bridge("트리플 메모장 열어줘")
    b.command("test on")
    assert listener.running and b.uncalled_counts_now()
    b.on_start()
    b.on_partial_text("트리플 메모장 열어줘")
    b.on_quick_text("트리플 메모장 열어줘")
    b.on_utterance(b"\0\x20" * 16000 + b"\0\0" * 8000)
    told = [e for e in out if e["event"] not in ("state", "level")]
    assert [(e["event"], e["text"], e["seconds"]) for e in told] == [("tested", "트리플 메모장 열어줘", 0.5)]
    b.command("test off")
    assert not listener.running


# a Korean user name -------------------------------------------------------------------------------------------
def test_the_faster_ears_never_get_a_name_they_cannot_open(tmp_path):
    from triple.fastears import openable

    (tmp_path / "홍길동").mkdir()
    f = tmp_path / "홍길동" / "tokens.txt"
    f.write_text("가", encoding="utf-8")
    assert openable([f], short=lambda p: "C:/A~1/t.txt") == ["C:/A~1/t.txt"]
    got = openable([f], short=str, shared=tmp_path / "ears")
    assert got == [str(tmp_path / "ears" / "tokens.txt")] and (tmp_path / "ears" / "tokens.txt").read_text(encoding="utf-8") == "가"
    with pytest.raises(OSError):
        openable([f], short=str, shared=tmp_path / "귀")


# a locked screen ----------------------------------------------------------------------------------------------
def test_nothing_is_started_on_a_locked_screen(tmp_path, monkeypatch):
    import datetime as dt

    from test_v158 import Hands

    from triple.schedule import Schedules, run_scheduled, status

    monkeypatch.setenv("APPDATA", str(tmp_path))
    Hands.did, told, now = [], [], dt.datetime(2026, 12, 23, 15)
    store = Schedules(tmp_path / "s.json")
    sid = store.add("매일 15:00", "메일 보내줘", live=True, now=dt.datetime(2026, 12, 22, 9))
    more = dict(store=store, notify=told.append, hands_factory=Hands, runner=lambda s: None, now=now)
    assert run_scheduled(sid, locked_screen=lambda: True, **more) == "" and Hands.did == []
    assert "잠겨" in told[0] and status(store.get(sid)) == "놓침: 2026-12-23 15:00 (화면 잠김)"
    assert run_scheduled(sid, asked=True, locked_screen=lambda: True, **more) == "했어요."  # the user is there
    assert not store.get(sid).get("missed")
    assert run_scheduled(sid, locked_screen=lambda: False, **more) == "했어요." and len(Hands.did) == 2


# a button taken back in the same breath --------------------------------------------------------------------------
@pytest.mark.parametrize("said", ["로그인 눌러 줘, 아니 취소", "로그인 누르고, 아니다 취소해 줘", "로그인 눌러 줘, 아 잠깐 취소"])
def test_a_button_is_not_pressed_before_the_user_goes_on(tmp_path, reflex, said):  # noqa: F811
    from test_v156 import Talk

    t = Talk(tmp_path, reflex(E("로그인"))[0])
    early, late = t.say(said)
    assert early == [] and late == []


def test_it_is_pressed_when_the_user_goes_on(tmp_path, reflex):  # noqa: F811
    from test_v156 import Talk

    t = Talk(tmp_path, reflex(E("로그인"))[0])
    assert t.say("로그인 누르고 조금 기다려줘")[0] == ["누름 로그인"]
