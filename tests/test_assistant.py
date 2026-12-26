"""2.8.0: the user's own assistant: its name and way of speaking, what it says by itself, the briefing."""

import datetime as dt
import json
import time

import pytest

from triple import assistant, briefing, lookout
from triple.live import looks_called, wake
from triple.lookout import Notice, Notices, Win, Windows
from triple.nudges import IGNORED, Nudge, Nudges, in_quiet
from triple.plain import without_call


# its name and how it speaks
@pytest.mark.parametrize("said, change", [
    ("네 이름은 이제 자비스야", {"name": "자비스"}), ("너 이름을 자비스로 바꿔줘", {"name": "자비스"}), ("이제부터 너는 봄이야", {"name": "봄"}),
    ("너를 자비스라고 부를게", {"name": "자비스"}), ("나를 대표님이라고 불러줘", {"call": "대표님"}), ("앞으로 나를 형이라고 불러", {"call": "형"}),
    ("반말로 해줘", {"tone": "friend"}), ("말 편하게 해", {"tone": "friend"}), ("존댓말로 해줘", {"tone": "polite"}), ("깍듯하게 말해줘", {"tone": "formal"}),
    ("원래 이름으로 돌아가줘", {"name": ""}), ("네 이름이 뭐야?", {}), ("넌 누구야", {})])
def test_said_about_itself(said, change):
    assert assistant.understood(said)[0] == change


@pytest.mark.parametrize("said", ["이 파일 이름을 보고서로 바꿔줘", "이름을 회의록으로 바꿔줘", "이름은 김민수, 전화번호는 010으로 채워줘", "이름은 김민수야", "크롬 열어줘", "반말로 번역해줘",
                                  "이 글 반말로 바꿔줘", "날 고양이라고 불러줘", "존댓말로 메일 써줘", "이 노래 제목이 뭐야"])
def test_not_about_itself(said):
    assert assistant.understood(said) is None


def test_it_answers_to_its_name():
    assert wake("자비스야 크롬 열어줘") is None
    assistant.change(name="자비스")
    assert wake("자비스야, 크롬 열어줘") == "크롬 열어줘" == wake("자비쓰 크롬 열어줘") == wake("트리플, 크롬 열어줘")
    assert wake("자비스") == "" and wake("자비스가 뭐야") is None and wake("서비스 센터 열어줘") is None and wake("자비가 없어") is None
    assert looks_called("자비쓰크롬") and not looks_called("오늘날씨어때")
    assert without_call("자비스야 메모장 열어줘") == "메모장 열어줘"
    assistant.change(name="하루")  # a word people say
    assert wake("하루야 메모장 열어줘") == "메모장 열어줘" == wake("하루, 메모장 열어줘") and wake("하루 종일 비가 와") is None
    assistant.change(name="")
    assert wake("하루야 메모장 열어줘") is None and assistant.name() == "트리플"


@pytest.mark.parametrize("bad", ["야", "크롬", "그만", "가", "비번은 1234!", "가나다라마바사아자차카"])
def test_names_that_would_always_be_heard(bad):
    with pytest.raises(ValueError):
        assistant.change(name=bad)
    assert assistant.who()["name"] == ""


@pytest.mark.parametrize("said, friend, formal", [
    ("했어요.", "했어.", "했습니다."), ("제가 할게요.", "내가 할게.", "제가 하겠습니다."), ("회의 10분 전이에요. 자료를 열까요?", "회의 10분 전이야. 자료를 열까?", "회의 10분 전입니다. 자료를 열까요?"),
    ("메일이 3개 있어요.", "메일이 3개 있어.", "메일이 3개 있습니다."), ("필요하면 말해 주세요.", "필요하면 말해 줘.", "필요하면 말해 주세요."), ("오늘은 일정이 없네요.", "오늘은 일정이 없네.", "오늘은 일정이 없네요.")])
def test_its_own_sentences_in_the_tone_of_the_user(said, friend, formal):
    assert assistant.in_tone(said, "friend") == friend and assistant.in_tone(said, "formal") == formal and assistant.in_tone(said, "polite") == said


def test_claude_hears_who_it_is():
    assert assistant.for_claude() == ""
    assistant.change(name="자비스", call="대표님", tone="friend", manner="짧고 재치 있게")
    said = assistant.for_claude()
    assert all(w in said for w in ("자비스", "대표님", "반말", "짧고 재치 있게")) and assistant.calling("했어요.") == "대표님, 했어."
    with pytest.raises(ValueError):
        assistant.change(manner="비밀번호는 hunter22")


# when something is said
def _nudge(key="k", kind="reply", who="민수", **more):
    return Nudge(kind, key, "민수가 답을 기다려요.", who=who, **more)


@pytest.fixture
def nudges(tmp_path):
    n = Nudges(tmp_path / "nudges.json")
    n.set("on", True)
    return n


NOON = dt.datetime(2026, 12, 28, 12, 0)


def test_nothing_before_it_is_turned_on(tmp_path):
    assert Nudges(tmp_path / "n.json").take(_nudge(), NOON) == "no"


def test_once_and_so_many_a_day(nudges):
    assert nudges.take(_nudge("a"), NOON) == "now" and nudges.take(_nudge("a"), NOON) == "no"
    nudges.set("a_day", 3)
    assert [nudges.take(_nudge(k, who=k), NOON) for k in "bcde"] == ["now", "now", "listed", "listed"]
    assert nudges.take(_nudge("f", now=True), NOON) == "now"  # an appointment in ten minutes does not wait
    assert nudges.take(_nudge("g", who="g"), NOON + dt.timedelta(days=1)) == "now"


def test_kept_while_busy_and_said_together(nudges):
    assert nudges.take(_nudge("a", who="a"), NOON, busy=True) == "later" and nudges.take(_nudge("b", who="b"), NOON, away=True) == "later"
    assert nudges.take(_nudge("c", who="c", until=NOON.timestamp() + 60), NOON, busy=True) == "later"
    assert [n.key for n in nudges.kept(NOON + dt.timedelta(minutes=5))] == ["a", "b"] and nudges.kept(NOON) == []
    assert nudges.take(_nudge("n", who="n"), NOON.replace(hour=23)) == "later"  # at night


def test_what_the_user_does_not_want_to_hear(nudges):
    nudges.take(_nudge("a", who="쇼핑몰"), NOON)
    nudges.answered(nudges.today(NOON)[0].id, "never")
    assert nudges.take(_nudge("b", who="쇼핑몰"), NOON) == "no" and nudges.take(_nudge("c", who="민수"), NOON) == "now"
    nudges.unmute(nudges.muted()[0]["group"])
    assert nudges.take(_nudge("d", who="쇼핑몰"), NOON) == "now"
    nudges.set("reply", False)
    assert nudges.take(_nudge("e"), NOON) == "no"


def test_not_answered_again_and_again_is_only_listed(nudges):
    for i in range(IGNORED):
        assert nudges.take(_nudge(f"k{i}"), NOON) == "now"
        nudges.answered(nudges.today(NOON)[0].id, "ignored")
    assert nudges.take(_nudge("x"), NOON) == "listed"
    nudges.answered(nudges.today(NOON)[0].id, "did")
    assert nudges.take(_nudge("y"), NOON) == "now"


def test_a_file_someone_wrote_in(tmp_path):
    (tmp_path / "n.json").write_text(json.dumps({"settings": {"on": "yes", "quiet": 5}, "rows": [1, {"kind": "x"}]}), encoding="utf-8")
    n = Nudges(tmp_path / "n.json")
    assert n.settings()["on"] is False and n.settings()["quiet"] == ["22:00", "08:00"] and n.today() == []


@pytest.mark.parametrize("quiet, at, yes", [(["22:00", "08:00"], 23, True), (["22:00", "08:00"], 3, True), (["22:00", "08:00"], 12, False), (["09:00", "09:00"], 9, False), (["13:00", "14:00"], 13, True), (["x", "y"], 1, False)])
def test_the_quiet_hours(quiet, at, yes):
    assert in_quiet(quiet, NOON.replace(hour=at)) is yes


# what it notices
@pytest.mark.parametrize("title, body, yes", [
    ("김부장", "내일 오전 10시까지 견적서 보내주세요", True), ("엄마", "밥 먹었니?", True), ("지호", "언제 끝나", True), ("팀장", "이거 확인 부탁드려요", True), ("서연", "이거 어떻게 생각해?ㅋㅋ", True),
    ("수진", "주말에 뭐해", True), ("부장", "회의 자료 준비됐나", True), ("Anna", "Could you send me the file?", True), ("Tom", "Let me know when you are free", True),
    ("민수", "ㅋㅋㅋㅋ", False), ("쿠팡", "(광고) 지금 할인 받으실래요?", False), ("은행", "인증번호 [123456] 입력해 주세요", False), ("지호", "알겠습니다", False), ("앱", "업데이트가 있습니다. 설치해 주세요", False),
    ("친구", "나 이제 집에 가", False), ("수진", "사진 보냈어", False), ("Slack", "배포 완료되었습니다", False), ("", "", False)])
def test_does_somebody_want_an_answer(title, body, yes):
    assert lookout.asks(title, body) is yes


@pytest.mark.parametrize("text, at", [
    ("오늘 3시에 회의실에서 봐요", (28, 15, 0)), ("내일 오전 10시까지 보내주세요", (29, 10, 0)), ("12/30(수) 14:00 미팅입니다", (30, 14, 0)), ("3시 반에 출발하자", (28, 15, 30)), ("금요일 14:00 회의입니다", (1, 14, 0)),
    ("3시나 4시에 볼까", None), ("오늘 3시에 샀어", None), ("8시에 만나자고 했었지", None), ("그때 보자", None), ("(광고) 오늘 3시 시작 특가", None)])
def test_a_time_that_was_agreed_on(text, at):
    got = lookout.time_in(text, dt.datetime(2026, 12, 28, 9, 0))
    assert (got and (got.day, got.hour, got.minute)) == at


def _asked(now, body="견적서 언제 되나요?", title="김부장", nid="1", app="메신저"):
    return Notice(nid, app, title, body, now)


def test_a_question_that_nobody_answered():
    here = [_asked(1000.0)]
    look = Notices(lambda: here)
    assert look.look(1000.0) == [] and look.look(1200.0) == []
    said = look.look(1301.0)
    assert len(said) == 1 and said[0].kind == "reply" and "김부장이 답을 기다려요" in said[0].text and "보내지는 말고" in said[0].acts[0]["say"]
    assert look.look(1400.0) == []  # once


def test_not_when_it_was_read_or_the_program_was_in_front():
    here = [_asked(1000.0)]
    look = Notices(lambda: here)
    look.look(1000.0)
    here.clear()  # read: the program took it back
    assert look.look(1400.0) == []
    here.append(_asked(2000.0, nid="2"))
    assert look.look(2000.0, front="메신저") == [] and look.look(2400.0) == []


def test_what_cannot_wait():
    look = Notices(lambda: [_asked(1000.0, "급해요 지금 바로 전화 가능하세요?")])
    look.look(1000.0)
    assert look.look(1061.0)[0].now


def test_a_time_in_a_message_can_be_reminded_of():
    now = dt.datetime(2026, 12, 28, 9, 0).timestamp()
    n = Notices(lambda: [_asked(now, "오늘 3시에 회의실에서 봐요")]).look(now)[0]
    assert n.kind == "soon" and n.acts[0]["do"] == "remind" and n.acts[0]["at"] == "2026-12-28 14:30"


def test_windows_does_not_let_us_see():
    assert Notices(lambda: None).look(1.0) == []


def test_a_message_that_something_went_wrong():
    wins, says, read = [Win(1, "한글", "한글", dialog=True, front=True), Win(2, "저장", "엑셀", dialog=True)], {1: "파일을 열 수 없습니다. 파일이 손상되었습니다.\n확인", 2: "이름을 정하세요"}, []
    look = Windows(lambda: list(wins), lambda h: read.append(h) or says[h])
    assert look.look(0.0) == []
    said = look.look(10.0)
    assert len(said) == 1 and said[0].kind == "stuck" and "파일을 열 수 없습니다" in said[0].text and "누르지 마" in said[0].acts[0]["say"]
    assert look.look(300.0) == [] and read == [1, 2]  # read once, said once
    wins[:] = [Win(3, "보고서 - 메모장", "메모장")]  # an ordinary window about an error is none
    assert look.look(400.0) == [] and look.look(500.0) == [] and read == [1, 2]


def test_a_drive_that_gets_full():
    from types import SimpleNamespace

    from triple.lookout import Room

    gb, free = 1024 ** 3, [100]
    room = Room(lambda: SimpleNamespace(total=500 * gb, free=free[0] * gb))
    assert room.look(0.0) == []
    free[0] = 3
    assert room.look(10.0) == []  # once an hour is enough
    said = room.look(4000.0)
    assert "3.0GB밖에" in said[0].text and "지우지는 마" in said[0].acts[0]["say"] and room.look(8000.0)[0].key == said[0].key


def test_windows_that_wait_hang_stand_still_or_are_done():
    wins = [Win(1, "저장하시겠습니까?", "한글", asks=True), Win(2, "보고서", "엑셀", hangs=True)]
    look = Windows(lambda: list(wins))
    assert look.look(0.0) == []
    assert [n.kind for n in look.look(50.0)] == ["stuck"] and "응답이 없어요" in Windows(lambda: wins).source()[1].app + "응답이 없어요"
    said = look.look(121.0)
    assert len(said) == 1 and "대답을 기다려요" in said[0].text and look.look(200.0) == []
    wins[:] = [Win(3, "45% 인코딩 중", "변환기")]
    look.look(300.0)
    for i, p in enumerate((60, 80, 95)):
        wins[:] = [Win(3, f"{p}% 인코딩 중", "변환기")]
        look.look(320.0 + i * 20)
    wins[:] = [Win(3, "인코딩 완료", "변환기")]
    assert "변환기가 끝났어요" in look.look(400.0)[0].text
    wins[:] = [Win(4, "10% 복사", "탐색기")]
    look.look(500.0)
    wins[:] = [Win(4, "20% 복사", "탐색기")]
    look.look(510.0)
    assert "20%에서" in look.look(1200.0)[0].text


def test_a_zoomed_page_is_not_a_task():
    wins = [Win(5, "문서 90%", "보기")]
    look = Windows(lambda: list(wins))
    for t in (0.0, 700.0, 1400.0):
        assert look.look(t) == []
    wins[:] = [Win(5, "문서", "보기")]
    assert look.look(1500.0) == []


def test_a_download_that_took_a_while(tmp_path):
    look = lookout.Downloads(tmp_path)
    (tmp_path / "old.pdf").write_text("x")
    assert look.look(0.0) == []
    (tmp_path / "a.crdownload").write_text("x")
    assert look.look(10.0) == []
    (tmp_path / "a.crdownload").rename(tmp_path / "설계도.zip")
    assert "설계도.zip" in look.look(200.0)[0].text and look.look(210.0) == []
    (tmp_path / "b.crdownload").write_text("x")
    look.look(300.0)
    (tmp_path / "b.crdownload").rename(tmp_path / "quick.pdf")
    assert look.look(310.0) == []  # the user saw that


def test_an_appointment_in_ten_minutes(tmp_path):
    now = dt.datetime(2026, 12, 28, 14, 51)
    n, = lookout.coming_up([{"at": "15:00", "what": "예산 회의", "where": "https://meet.example/abc"}, {"at": "17:00", "what": "치과"}, {"at": "", "what": "휴가"}], now, lambda what: tmp_path / "예산안.xlsx")
    assert n.now and n.text == "9분 뒤 15:00 예산 회의" and [a["label"] for a in n.acts] == ["들어가기", "'예산안.xlsx' 열기"]


def test_what_the_user_always_does():
    now = dt.datetime(2026, 12, 28, 9, 8)
    weekly = [{"said": "주간 보고서 열어줘", "at": f"2026-12-{d:02d} 09:1{d % 5}"} for d in (7, 14, 21)]
    n = lookout.habit(weekly, now)
    assert "월요일마다" in n.text and n.acts[1]["when"] == "매주 월요일 09:12"
    assert lookout.habit(weekly, now + dt.timedelta(days=1)) is None and lookout.habit(weekly, now.replace(hour=15)) is None
    assert lookout.habit([*weekly, {"said": "주간 보고서 열어줘", "at": "2026-12-28 08:50"}], now) is None  # done already
    assert lookout.habit(weekly, now, ["주간 보고서 열어줘"]) is None and lookout.habit(weekly[:2], now) is None
    assert "평일" in lookout.habit([{"said": "메일 확인해줘", "at": f"2026-12-{d} 09:05"} for d in (22, 23, 24, 25)], now).text


# the briefing
@pytest.mark.parametrize("tool, yes", [
    ("mcp__claude_ai_Gmail__search_threads", True), ("mcp__claude_ai_Gmail__gmail_read_message", True), ("mcp__x__listCalendarEvents", True), ("mcp__x__list_labels", True),
    ("mcp__x__send_message", False), ("mcp__x__get_and_delete", False), ("mcp__x__label_message", False), ("mcp__x__suggest_time", False), ("mcp__x__create_draft", False), ("mcp__x__download_attachment", False),
    ("mcp__triple__read_sheet", False), ("Bash", False), ("", False)])
def test_the_look_only_reads(tool, yes):
    assert briefing.may_look(tool) is yes
    assert json.loads(briefing.hook(json.dumps({"tool_name": tool})))["hookSpecificOutput"]["permissionDecision"] == ("allow" if yes else "deny")


def test_a_broken_question_is_refused():
    assert '"deny"' in briefing.hook("not json") and '"deny"' in briefing.hook("[]")


def test_what_claude_saw_is_taken_over_only_in_its_form():
    got = briefing.understood('Here: {"calendar": true, "mail": true, "events": [{"at": "15:00", "what": "회의", "where": ""}, {"at": "soon", "what": "휴가"}, 5], '
                              '"mails": [{"from": "은행", "about": "비밀번호는 hunter22", "answer": true}, {"from": "김부장", "about": "견적서", "answer": "yes"}]}')
    assert [e["what"] for e in got["events"]] == ["휴가", "회의"] and got["mails"] == [{"from": "김부장", "about": "견적서", "answer": False}]
    assert "problem" in briefing.understood("sorry") and "problem" in briefing.understood("{broken}")


def test_the_words_of_the_briefing():
    now = dt.datetime(2026, 12, 28, 8, 30)
    said = briefing.words(now, {"calendar": True, "events": [{"at": "08:00", "what": "조회", "where": ""}, {"at": "15:00", "what": "회의", "where": "3층"}],
                                "mails": [{"from": "김부장", "about": "견적서 요청", "answer": True}]}, [("09:00", "메일 정리")], ["표 만들기"])
    assert "15:00 회의 (3층)" in said and "조회" not in said and "김부장: 견적서 요청 (답장 필요)" in said and "09:00 메일 정리" in said and "표 만들기" in said
    assert "*" not in briefing.aloud(said) and "챙길 것이 없어요" in briefing.words(now, {})


@pytest.mark.parametrize("said, yes", [("브리핑 해줘", True), ("오늘 일정 알려줘", True), ("오늘 뭐 있어?", True), ("오늘 할 일 알려줘", True), ("오늘 일정 캘린더에 적어줘", False), ("오늘 뉴스 브리핑해줘", False), ("오늘 뭐 먹지", False)])
def test_asked_for_the_briefing(said, yes):
    assert briefing.asked_for(said) is yes


def test_the_look_starts_claude_so_that_it_can_only_read(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing, "default_config_path", lambda: tmp_path / "config.toml")
    monkeypatch.setattr("triple.claude_session.billing_risks", lambda home: [])
    seen = {}

    def run(cmd, **kw):
        seen.update(cmd=cmd, **kw)

        class Done:
            stdout = json.dumps({"type": "result", "subtype": "success", "result": '{"calendar": true, "mail": false, "events": [], "mails": []}'})
        return Done

    assert briefing.look_up(NOON, "claude", run) == {"calendar": True, "mail": False, "events": [], "mails": []}
    settings = json.loads((tmp_path / "looks" / "settings.json").read_text(encoding="utf-8"))
    assert "may-look" in settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"] and settings["hooks"]["PreToolUse"][0]["matcher"] == ".*"
    assert seen["cmd"][seen["cmd"].index("--tools") + 1] == "" and "--allowedTools" not in seen["cmd"] and "bypassPermissions" not in seen["cmd"] and "ANTHROPIC_API_KEY" not in seen["env"]
