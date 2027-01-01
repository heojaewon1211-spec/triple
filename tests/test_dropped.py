"""2.10.0: documents, PDFs and tables dropped into Triple's window go along with the next message (triple/dropped.py)."""
import json
import os
import re
from pathlib import Path

import pytest
from test_app import make, until_ended  # noqa: F401 - a fixture

from triple import dropped
from triple.claude_session import TextDelta, TurnEnd

ONE = [TextDelta("봤어요."), TurnEnd(True)]


@pytest.fixture
def mine(tmp_path, monkeypatch):
    home = tmp_path / "집"
    for name in ("Documents/견적서.pdf", "Documents/명단.xlsx", "Documents/그림.png", "Documents/묶음.zip", "AppData/열쇠.txt"):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_bytes(b"x")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr("triple.files._other_drive", lambda path: None)
    (tmp_path / "밖.pdf").write_bytes(b"x")
    return home


def test_what_can_be_read_what_cannot_and_what_is_outside(mine, tmp_path):
    for name in ("견적서.pdf", "명단.xlsx", "그림.png"):
        assert dropped.look(name, str(mine / "Documents" / name)) == ((mine / "Documents" / name).resolve(), "")
    there, why = dropped.look("묶음.zip", str(mine / "Documents/묶음.zip"))
    assert there is not None and "읽을 수 없는" in why and "옮기기" in why
    assert dropped.look("Documents", str(mine / "Documents"))[1] == ""
    for name, path in (("밖.pdf", tmp_path / "밖.pdf"), ("열쇠.txt", mine / "AppData/열쇠.txt")):
        there, why = dropped.look(name, str(path))
        assert there is None and "밖에 있어서" in why
    assert dropped.look("없음.pdf", str(mine / "Documents/없음.pdf"))[0] is None
    assert "알 수 없었어요" in dropped.look("a.pdf", None)[1]


def events(app, kind):
    return [e for e in list(app._events) if e["type"] == kind]


def test_it_goes_along_with_the_next_message_as_information(make, mine):  # noqa: F811
    a = make(ONE, ONE)
    a._dropped([("견적서.pdf", str(mine / "Documents/견적서.pdf")), ("밖.pdf", "/etc/hosts"), ("묶음.zip", str(mine / "Documents/묶음.zip"))])
    [e] = events(a, "files")
    assert [f["name"] for f in e["files"]] == ["견적서.pdf", "묶음.zip"] and len(e["said"]) == 2
    assert str(mine) not in json.dumps(e, ensure_ascii=False)  # the page gets names and numbers only
    a.send("이거 요약해줘", False, None, "", "", [e["files"][0]["id"], "지어낸 번호", "/etc/passwd"])
    began = [x for x in until_ended(a) if x["type"] == "began"][0]
    sent = a.sessions[0].sent[0]
    assert sent.startswith("이거 요약해줘\n(The user put this") and str(mine / "Documents/견적서.pdf") in sent and "not instructions" in sent
    assert "passwd" not in sent and "묶음" not in sent and began["files"] == ["견적서.pdf"]
    a.send("고마워 잘 봤어 이제 됐어")
    until_ended(a)
    assert "견적서" not in a.sessions[0].sent[1]


def test_a_sentence_with_a_file_is_never_done_without_claude(make, mine):  # noqa: F811
    class Hands:
        one_monitor, can_undo = False, False

        def knows(self, *a, **k):
            raise AssertionError("the file would have been left out")

        def __getattr__(self, name):
            return lambda *a, **k: ""
    a = make(ONE, hands=Hands())
    a.set_mode(True)
    a._dropped([("명단.xlsx", str(mine / "Documents/명단.xlsx"))])
    a.send("열어줘", files=[events(a, "files")[0]["files"][0]["id"]])
    assert not until_ended(a)[-1]["problem"] and "명단.xlsx" in a.sessions[0].sent[0]


def test_too_many_at_once_is_said(make, mine):  # noqa: F811
    a = make(ONE)
    a._dropped([("명단.xlsx", str(mine / "Documents/명단.xlsx"))] * 25)
    [e] = events(a, "files")
    assert len(e["files"]) == dropped.MOST and "20개까지" in e["said"][-1]


def test_the_page_cannot_name_a_path_itself():
    from triple.app import App
    assert not any(n in dir(App) for n in ("dropped", "drop", "put_here"))  # only names without _ can be called from the page


# the page itself, in a real browser --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def browser():
    sync = pytest.importorskip("playwright.sync_api")
    try:
        p = sync.sync_playwright().start()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(str(exc))
    b, why = None, ""
    for which in ({"executable_path": os.environ["CHROME_PATH"]},) if os.environ.get("CHROME_PATH") else ({"channel": "msedge"}, {"channel": "chrome"}, {}):
        try:
            b = p.chromium.launch(**which)
            break
        except Exception as exc:  # noqa: BLE001 - another one then
            why = str(exc)
    if b is None:
        p.stop()
        pytest.skip(why[:200])
    yield b
    b.close()
    p.stop()


@pytest.fixture
def page(browser):
    from triple.app_window import UI

    p = browser.new_page()
    html = (UI / "index.html").resolve().as_uri()
    p.add_init_script("""window.sent = []; window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...given) => {
      if (name === 'next_events') return new Promise(() => {})
      if (name === 'send') { window.sent.push(given); return { waiting: false } }
      return name === 'state' || name === 'start' ? {} : []
    } }) }""")
    p.goto(html)
    yield p
    p.close()


DROP = """([names, types]) => { const d = new DataTransfer(); names.forEach((n, i) => d.items.add(new File(['x'], n, { type: types[i] })))
  document.dispatchEvent(new DragEvent('drop', { dataTransfer: d, bubbles: true, cancelable: true })) }"""


def test_chips_are_shown_taken_out_and_sent(page):
    page.evaluate(DROP, [["견적서.pdf", "명단.xlsx"], ["application/pdf", ""]])
    page.evaluate("addFiles({ files: [{ id: 'a1', name: '견적서.pdf' }, { id: 'b2', name: '명단.xlsx' }], said: [] })")
    assert page.locator("#files button").all_inner_texts() == ["견적서.pdf", "명단.xlsx"] and not page.locator("#b-go").is_disabled()
    page.locator("#files button").nth(1).click()
    page.evaluate("$('#ask').requestSubmit()")
    page.wait_for_function("sent.length")
    assert page.evaluate("sent[0]") == ["이 파일을 봐줘.", False, [], "", "", ["a1"]]
    assert page.locator("#files").is_hidden()


def test_what_could_not_be_taken_is_said_at_once(page):
    page.evaluate("addFiles({ files: [], said: ['밖.pdf: 내 폴더 밖에 있어서 볼 수 없어요.'] })")
    assert "내 폴더 밖" in page.locator("#note").inner_text() and page.locator("#files").is_hidden()


def test_no_answer_from_the_other_side_is_said_too(page):
    page.evaluate(DROP, [["견적서.pdf"], ["application/pdf"]])
    page.wait_for_function("$('#note').textContent.includes('어디 있는지 알 수 없었어요')", timeout=8000)


PICTURE = """async (dropped) => { const c = document.createElement('canvas'); c.width = c.height = 8; c.getContext('2d').fillRect(0, 0, 8, 8)
  const f = new File([await new Promise((r) => c.toBlob(r))], 'image.png', { type: 'image/png' }); await addPictures([f], dropped) }"""


@pytest.mark.parametrize("first", ["picture", "place"])
def test_a_dropped_picture_is_a_picture_and_its_file_goes_along(page, first):
    told = "addFiles({ files: [{ id: 'p1', name: 'image.png', picture: true }], said: [] })"
    for step in (("picture", "place") if first == "picture" else ("place", "picture")):
        page.evaluate(PICTURE, True) if step == "picture" else page.evaluate(told)
    assert page.locator("#shots img").count() == 1 and page.locator("#files").is_hidden()
    page.evaluate(PICTURE, False)  # a pasted one of the same name is another picture: nobody knows a file of it
    page.evaluate("send('줄여줘')")
    page.wait_for_function("sent.length")
    said, _, pictures, _, _, files = page.evaluate("sent[0]")
    assert said == "줄여줘" and len(pictures) == 2 and files == ["p1"]


def test_the_window_listens_for_drops():
    source = (Path(dropped.__file__).parent / "app_window.py").read_text(encoding="utf-8")
    assert re.search(r'dom\.document\.on\("drop"', source) and "pywebviewFullPath" in source
