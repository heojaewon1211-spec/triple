import queue
import time

import pytest

from triple.claude_session import ClaudeSession
from types import SimpleNamespace

from triple.instant import match_instant
from triple.speech import PersistentSpeaker


# 1. one speech process for every sentence ------------------------------------------------
class Stdin:
    def __init__(self, proc):
        self.proc, self.data, self.closed = proc, "", False

    def write(self, s):
        self.data += s
        if self.proc.answer:
            for _ in range(s.count("\n")):
                self.proc.out.put("@done\n")

    def flush(self):
        pass

    def close(self):
        self.closed = True


class Stdout:
    def __init__(self, q):
        self.q = q

    def __iter__(self):
        while True:
            line = self.q.get()
            if line is None:
                return
            yield line


class SpeechProc:
    def __init__(self, args, answer=True):
        self.args, self.answer, self.out = args, answer, queue.Queue()
        self.stdin, self.stdout = Stdin(self), Stdout(self.out)
        self.killed = False

    def poll(self):
        return -9 if self.killed else None

    def kill(self):
        self.killed = True
        self.out.put(None)


def speaker(answer=True):
    procs = []

    def popen(args, **kw):
        procs.append(SpeechProc(args, answer))
        return procs[-1]

    return PersistentSpeaker(popen=popen), procs


def test_sentences_share_one_process():
    sp, procs = speaker()
    assert sp.say("첫 문장.", lambda: False) == "spoken"
    assert sp.say("둘째 문장.", lambda: False) == "spoken"
    assert len(procs) == 1 and procs[0].stdin.data == "첫 문장.\n둘째 문장.\n"


def test_text_stays_one_line_and_short():
    sp, procs = speaker()
    sp.say("줄\n바꿈\r있음 " + "가" * 300, lambda: False)
    line = procs[0].stdin.data
    assert line.count("\n") == 1 and "\r" not in line and len(line) <= 201


def test_empty_text_writes_nothing():
    sp, procs = speaker()
    assert "empty" in sp.say("  ", lambda: False) and procs == []


def test_stop_kills_and_the_next_sentence_starts_a_new_process():
    sp, procs = speaker(answer=False)
    start = time.monotonic()
    assert sp.say("길게.", lambda: time.monotonic() - start > 0.1) == "stopped"
    assert procs[0].killed and time.monotonic() - start < 0.5
    procs_before = len(procs)
    sp.say("다음.", lambda: time.monotonic() - start > 0.3)
    assert len(procs) == procs_before + 1


# 2. Claude starts before the first request ----------------------------------------------
def test_warm_starts_claude_once_before_the_first_request():
    started = []

    class P:
        def __init__(self, args):
            self.args = args
            self.stdin = type("S", (), {"write": lambda s, x: None, "flush": lambda s: None})()
            self.stdout = iter(['{"type":"result","subtype":"success","is_error":false,"result":""}\n'])
            self.stderr = iter([])

        def poll(self):
            return None

    s = ClaudeSession(lambda r: ["claude"], env={}, popen=lambda a, **k: started.append(P(a)) or started[-1])
    s.warm()
    list(s.send("hi"))
    assert len(started) == 1


# 3. instant commands --------------------------------------------------------------------
@pytest.mark.parametrize("text,action,params", [
    ("스크롤 내려", "scroll", {"direction": "down"}),
    ("스크롤 내려줘", "scroll", {"direction": "down"}),
    ("아래로 스크롤해줘", "scroll", {"direction": "down"}),
    ("스크롤 올려", "scroll", {"direction": "up"}),
    ("뒤로 가줘", "key", {"keys": "alt+Left"}),
    ("앞으로 가", "key", {"keys": "alt+Right"}),
    ("새로고침 해줘", "key", {"keys": "F5"}),
    ("새 탭", "key", {"keys": "ctrl+t"}),
    ("복사해", "key", {"keys": "ctrl+c"}),
    ("붙여넣기 해줘", "key", {"keys": "ctrl+v"}),
    ("전체 선택", "key", {"keys": "ctrl+a"}),
    ("되돌리기", "key", {"keys": "ctrl+z"}),
    ("엔터", "key", {"keys": "Return"}),
])
def test_instant_commands(text, action, params):
    hit = match_instant(text)
    assert hit is not None and hit[0] == action and hit[1] == params


@pytest.mark.parametrize("text", ["메모장 열어줘", "스크롤 내려서 로그인 버튼 눌러줘", "창 닫아", "복사해서 메일로 보내줘", ""])
def test_not_instant(text):
    assert match_instant(text) is None


def test_instant_runner_goes_through_triples_tools():
    from triple.instant import make_instant_runner

    calls = []

    class Direct:
        cfg = SimpleNamespace(shortcuts={})
        apps = SimpleNamespace(asked=lambda text: None)

        def __init__(self, reply):
            self.reply = reply

        def scroll(self, x, y, direction, amount):
            calls.append(("scroll", x, y, direction, amount))
            return self.reply

        def press_key(self, keys, repeat=1):
            calls.append(("key", keys))
            return self.reply

    run = make_instant_runner(Direct("OK"), (960, 540))
    assert run("스크롤 내려") == "스크롤 내림" and calls[-1] == ("scroll", 960, 540, "down", 5)
    assert run("뒤로 가") == "뒤로" and calls[-1] == ("key", "alt+Left")
    assert run("메모장 열어줘") is None
    run_dry = make_instant_runner(Direct("Dry run: shown"), (0, 0))("새로고침")
    assert run_dry == "새로고침 (미리보기)"
    assert make_instant_runner(Direct("Blocked by Triple's safety gate"), (0, 0))("복사").endswith("하지 않았어요")
    from triple.direct import STOPPED
    assert make_instant_runner(Direct(STOPPED), (0, 0))("복사").endswith("하지 않았어요")


# speech and mouse in step ----------------------------------------------------------------
def test_warm_starts_the_voice_before_the_first_sentence():
    sp, procs = speaker()
    sp.warm()
    assert len(procs) == 1
    sp.say("안녕.", lambda: False)
    assert len(procs) == 1


def test_after_a_stop_the_next_voice_is_already_starting():
    sp, procs = speaker(answer=False)
    start = time.monotonic()
    sp.say("길게.", lambda: time.monotonic() - start > 0.05)
    deadline = time.monotonic() + 1
    while len(procs) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(procs) == 2 and not procs[1].killed  # warmed in the background, ready for the next sentence


def test_speaking_rate_goes_into_the_voice_script():
    procs = []
    sp = PersistentSpeaker(popen=lambda a, **k: procs.append(SpeechProc(a)) or procs[-1], rate=3)
    sp.say("빠르게.", lambda: False)
    assert "$s.Rate = 3" in procs[0].args[-1]
    with pytest.raises(ValueError):
        PersistentSpeaker(rate=11)


def test_cursor_flight_matches_the_mouse_speed():
    from triple.overlay import flight_frames

    assert flight_frames(0.0) == 3          # instant mouse: the dots still show where, briefly
    assert flight_frames(0.12) <= 7          # fast: lands with the real mouse
    assert flight_frames(0.7) > flight_frames(0.3) > flight_frames(0.12)


def test_everyday_words_around_a_simple_command():
    for said, keys in (("소리 좀 줄여줘", "audiovolumedown"), ("새 탭 하나 열어줘", "ctrl+t"), ("페이지 맨 아래로 내려줘", "ctrl+End"),
                       ("지금 볼륨을 조금 높여줘", "audiovolumeup"), ("저장해줘", "ctrl+s"), ("이 탭 닫아줘", "ctrl+w"),
                       ("다음 곡 틀어줘", "nexttrack")):
        assert match_instant(said)[1]["keys"] == keys, said
    for said in ("이 표를 저장하고 닫아줘", "소리 파일 하나 열어줘", "저장 폴더 열어줘", "탭 하나 닫고 저장해줘", "하나", "이 사진 확대 인쇄해줘"):
        assert match_instant(said) is None, said
