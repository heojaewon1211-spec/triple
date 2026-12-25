"""1.6.0: when Claude breaks off, letters that are not English, what Claude is told besides the user's words."""

import json

import pytest
from test_app import OPEN, Session, make, until_ended  # noqa: F401
from test_claude_session import make_session, result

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
