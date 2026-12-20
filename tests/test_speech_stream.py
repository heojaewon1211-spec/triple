import threading
import time

from triple.speech import SentenceSplitter, SpeechQueue


def test_korean_sentences_across_chunks():
    s = SentenceSplitter()
    assert s.feed("메모장을 열") == []
    assert s.feed("게요. 다음은") == ["메모장을 열게요."]
    assert s.flush() == ["다음은"]
    assert s.flush() == []


def test_english_marks_and_newlines():
    s = SentenceSplitter()
    assert s.feed("Done! Next?") == ["Done!"]
    assert s.feed(" Line\nnext") == ["Next?", "Line"]
    assert s.flush() == ["next"]


def test_a_number_split_across_chunks_stays_whole():
    s = SentenceSplitter()
    assert s.feed("pi is 3.") == []
    assert s.feed("14 ok. ") == ["pi is 3.14 ok."]


def test_blank_pieces_are_dropped():
    s = SentenceSplitter()
    assert s.feed("\n\n  \n") == []
    assert s.flush() == []


class Recorder:
    def __init__(self, seconds=0.0):
        self.said, self.seconds, self.stopped = [], seconds, []

    def say(self, text, should_stop):
        self.said.append(text)
        end = time.monotonic() + self.seconds
        while time.monotonic() < end:
            if should_stop():
                self.stopped.append(text)
                return "stopped"
            time.sleep(0.005)
        return "spoken"


def wait_idle(q, timeout=2):
    end = time.monotonic() + timeout
    while not q.idle() and time.monotonic() < end:
        time.sleep(0.01)
    return q.idle()


def test_queue_speaks_in_order():
    sp = Recorder()
    q = SpeechQueue(sp)
    for t in ["하나.", "둘.", "셋."]:
        q.say(t)
    assert wait_idle(q)
    assert sp.said == ["하나.", "둘.", "셋."]
    q.close()


def test_cut_stops_current_and_drops_queued():
    sp = Recorder(seconds=0.5)
    q = SpeechQueue(sp)
    q.say("길게 말하는 문장.")
    q.say("나중 문장.")
    time.sleep(0.05)
    start = time.monotonic()
    q.cut()
    assert wait_idle(q)
    assert time.monotonic() - start < 0.3
    assert sp.stopped == ["길게 말하는 문장."] and "나중 문장." not in sp.said
    q.say("새 문장.")  # still usable after a cut
    assert wait_idle(q) and sp.said[-1] == "새 문장."
    q.close()


def test_outside_stop_signal_also_cuts():
    flag = threading.Event()
    sp = Recorder(seconds=0.5)
    q = SpeechQueue(sp, should_stop=flag.is_set)
    q.say("문장.")
    time.sleep(0.05)
    flag.set()
    assert wait_idle(q) and sp.stopped == ["문장."]
    q.close()
