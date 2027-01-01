"""What 2.10.0 brought."""

from __future__ import annotations

import time

import pytest
from test_app import make, until_ended  # noqa: F401 - a fixture
from test_fast_paths import desk  # noqa: F401 - a fixture

from triple import pace
from triple.claude_session import ToolUse
from triple.safety import SafetyGate, Verdict, risky_command

EMPTIED = ["> db.sqlite", "cat /dev/null > db.sqlite", "echo. > notes.txt", "Set-Content notes.txt ''", "Set-Content -Path a.txt -Value $null", "'' | Out-File a.txt", "dir && > db.sqlite",
           '"" > a.txt', "$null > a.txt", "echo '' > a.txt", "printf '' > a.txt", "Out-File -FilePath a.txt -InputObject ''", "sc a.txt ''", 'Set-Content -Value "" -Path a.txt -Encoding utf8',
           "New-Item a.txt -ItemType File -Force", "[IO.File]::WriteAllText('a.txt','')", "cd x; > a.log", "cat /dev/null >| a", "type nul > a.txt", ": > a", "cp /dev/null a.txt", "copy /y nul a.txt",
           "truncate -s 0 a.txt", "clc a.txt", "gci *.log | % { clc $_ }", "$null | Set-Content a.txt", "rem > a.txt", "tee a.txt < /dev/null", "dd if=/dev/null of=a.txt", '> "C:\\내 문서\\장부.xlsx"', "1> a.txt", "PS C:\\Users\\a> > a.txt",
           "C:\\a>echo.>notes.txt", "user@pc:~$ > db.sqlite", "sed -i d a.txt", "sed -i '1,$d' a.txt", "python -c \"open('a.txt','w').close()\"", "node -e \"fs.writeFileSync('a.txt','')\""]
KEPT = ["echo hi > new.txt", "python app.py > log.txt", "cat a.txt > b.txt", "echo a->b", "grep '>' file.py", "cmd > nul", "dir > nul 2>&1", "make &> log.txt", "echo hi >> new.txt", "echo '' >> a.txt",
        "> 인용한 글이에요", "> a.txt 파일을 보내 주세요", "a > b", "if x > 3:", "x => y", "Set-Content a.txt 'hello'", "Set-Content -Path a.txt -Value $text", "'hi' | Out-File a.txt", "Get-Process | Out-File a.txt",
        "New-Item a.txt", "New-Item folder -ItemType Directory -Force", "sort < a.txt > b.txt", "C:\\Users\\a>python app.py > log.txt", "make 2>/dev/null", "echo $x > a.txt", "설정 > 은행 창 가리기",
        "const f = () => a.txt", "cat <<EOF > a.txt\nhello\nEOF", "[IO.File]::WriteAllText('a.txt','hi')", "Add-Content a.txt ''", "sed -i 's/a/b/' a.txt", "python -c \"print(open('a.txt').read())\""]


@pytest.mark.parametrize("terminal", [False, True])
def test_a_command_that_empties_a_file_is_asked_first(terminal):
    assert [c for c in EMPTIED if risky_command(c, terminal) != "emptying a file"] == []
    assert [c for c in KEPT if risky_command(c, terminal)] == []


def test_in_a_terminal_a_bare_arrow_is_one_whatever_the_file_is_called():
    assert risky_command("> Makefile", True) == "emptying a file" and risky_command("> 한마디", False) is None
    assert SafetyGate().check("type", {"text": "> db.sqlite"}).verdict is Verdict.CONFIRM


# how fast the mouse goes, with one word ------------------------------------------------------------------
@pytest.mark.parametrize("said,way", [
    ("천천히", "slower"), ("더 천천히", "slower"), ("좀 더 천천히 해줘", "slower"), ("마우스 천천히 움직여줘", "slower"), ("마우스 너무 빨라", "slower"), ("트리플, 천천히 해", "slower"),
    ("빨리", "faster"), ("더 빨리", "faster"), ("마우스 좀 더 빠르게 해줘", "faster"), ("마우스가 느려", "faster"), ("제일 천천히", "slow"), ("가장 빠르게", "instant"),
    ("원래 속도로", "usual"), ("마우스 보통 속도로 해줘", "usual"), ("처음 속도로", "usual")])
def test_words_for_the_speed(said, way):
    assert pace.asked(said) == way and pace.asked(said, working=True) == way


@pytest.mark.parametrize("said", ["천천히 말해줘", "빨리 답장해줘", "천천히 읽어줘", "영상 빨리 감아줘", "빨리 메모장 열어줘", "소리 더 크게", "보통", "컴퓨터가 너무 느려", "마우스 사줘", "원래대로", "재생 속도 빠르게", "천천히 걷자는 노래 틀어줘"])
def test_what_only_sounds_like_it(said):
    assert pace.asked(said) == "" and pace.asked(said, working=True) == ""


def test_hurry_is_about_the_mouse_only_during_a_task():
    assert pace.asked("빨리 해줘") == "" and pace.asked("빨리 해줘", working=True) == "faster" and pace.asked("마우스 빨리 해줘") == "faster"


def test_a_step_at_a_time_and_back(tmp_path):
    at = tmp_path / "runtime.json"
    assert pace.now("fast", at) is None
    assert "천천히" in pace.change("slower", "fast", at) and pace.now("fast", at) == "normal"
    assert "가장 천천히" in pace.change("slower", "fast", at) and pace.now("fast", at) == "slow"
    assert "이미" in pace.change("slower", "fast", at) and pace.now("fast", at) == "slow"
    assert pace.now("instant", at) is None  # another one was chosen in the settings since: that counts
    pace.change("instant", "fast", at)
    assert pace.now("fast", at) == "instant" and "이미" in pace.change("faster", "fast", at)
    pace.change("usual", "fast", at)
    assert pace.now("fast", at) is None


def test_both_programs_go_at_that_speed_from_the_next_movement_on(tmp_path):
    from types import SimpleNamespace as NS

    from triple.actions import MOUSE_SPEEDS
    from triple.config import Config, fastest
    from triple.direct import DirectTools

    at = tmp_path / "runtime.json"
    tools, hands = DirectTools(Config(), lambda cfg: None, mode_file=at, uia=None), DirectTools(fastest(Config()), lambda cfg: None, mode_file=at, uia=None)
    hands._usual_speed = "fast"
    rt = NS(executor=NS(move_seconds=9, type_delay=9), overlay=NS(flight_seconds=9))

    def goes(d):
        d._apply_speed(rt)
        return rt.executor.move_seconds, rt.overlay.flight_seconds
    assert goes(tools) == (MOUSE_SPEEDS["fast"],) * 2 and goes(hands) == (0.0, 0.0)
    pace.change("slower", "fast", at)
    assert goes(tools) == goes(hands) == (MOUSE_SPEEDS["normal"],) * 2
    pace.change("usual", "fast", at)
    assert goes(hands) == (0.0, 0.0)


def test_said_in_the_middle_of_a_task_the_task_goes_on(make, tmp_path):  # noqa: F811
    a = make([ToolUse("mcp__triple__open_app", {"name": "메모장"}), "wait"])
    a.set_mode(True)
    a.send("메모장 열고 글 써줘")
    end = time.time() + 5
    while not a._acting and time.time() < end:
        time.sleep(0.01)
    assert a.send("천천히") == {"waiting": False, "chat": a._running["id"], "meanwhile": True}
    assert pace.now("fast", tmp_path / "runtime.json") == "normal" and not a.sessions[0].cut.is_set()
    a.stop()
    seen = until_ended(a)
    assert any(e["type"] == "aside" and "천천히" in e["text"] for e in seen)
    a.send("원래 속도로")
    until_ended(a)
    assert pace.now("fast", tmp_path / "runtime.json") is None and len(a.sessions[0].sent) == 1  # Claude was not asked


@pytest.mark.parametrize("to, waits", [("ctrl+9", True), ("ctrl+Tab", True), ("ctrl+t", True), ("ctrl+c", False)])
def test_the_tab_just_gone_to_is_the_one_that_is_closed(desk, monkeypatch, to, waits):  # noqa: F811
    """Edge hands a key to the tab it is still showing: "마지막 탭" and "탭 닫아줘" in one breath closed the tab before."""
    import time

    t, _, ex, _ = desk()
    at, run = [], ex.run
    monkeypatch.setattr(ex, "run", lambda *a: at.append(time.monotonic()) or run(*a))
    assert t.press_key(to) == "OK" and t.press_key("ctrl+w") == "OK"
    assert (at[1] - at[0] >= 0.45) is waits and [c[1]["text"] for c in ex.calls] == [to, "ctrl+w"]


def test_what_was_just_typed_is_read_to_its_end(desk):  # noqa: F811
    """A program takes typed keys one by one: read 20 ms after typing, the note ended with "A" where "ABC" was typed."""
    import time

    t, uia, _, _ = desk()
    began = []

    def before(n):  # one more letter every 20 ms
        began.append(time.monotonic())
        return "가나다 ABC"[:int((time.monotonic() - began[0]) / 0.02)][-n:]
    uia.text_before_caret = before
    uia.text_in_front = lambda: before(99)
    assert t.type_text("가나다 ABC") == "OK" and t.read_page().endswith("가나다 ABC")
    asked = len(began)
    assert t.read_page().endswith("가나다 ABC") and len(began) == asked + 1  # once after typing, not at every look

    for there in (None, "자동으로 고친 말"):  # a field that does not tell is not waited for, one that writes it otherwise not for long
        uia.text_before_caret, uia.text_in_front = (lambda n, there=there: there), (lambda: "다른 글")
        t.type_text("가나다")
        at = time.monotonic()
        t.read_page()
        assert time.monotonic() - at < (0.3 if there is None else 1.5)
