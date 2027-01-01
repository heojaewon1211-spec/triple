"""All that is written in a window, in one go: is it all there, in order, and how long does it take?

    python scripts/reading_check.py --test-machine
"""

from __future__ import annotations

import http.server
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BAD: list[str] = []

ROWS = "".join(f"<tr><td>직원{i}<td>{i * 10}<td>{i * 20}<td>비고가 조금 길어서 두 줄로 넘어갈 수도 있는 칸 {i}</tr>" for i in range(1, 21))
PAGE = f"""<!doctype html><html lang=ko><meta charset=utf-8><title>긴 글</title><style>body{{font:18px sans-serif;width:700px;margin:24px}}td,th{{padding:4px 30px}}</style>
<h1>긴 글의 제목</h1><p>가격은 <b>12,000</b>원이고 <a href=#x>배송비</a>는 따로 <i>3,000</i>원입니다.</p>
<input type=password value=hunter2 aria-label=비밀번호>
<table border=1><tr><th>이름<th>1월<th>2월<th>비고</tr>{ROWS}</table>
<ul><li>첫째 항목<li>둘째 항목</ul>
{"".join(f"<p>{i}번째 문단입니다. 이 문단은 화면 아래쪽에 있어서 내려야 보이는 글이고, 읽는 데 빠진 것이 없는지 보려고 번호를 적어 두었습니다. 끝 {i}.</p>" for i in range(1, 301))}
<p>마지막 줄입니다.</p>""".encode()


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a):
        pass


def check(name: str, ok: bool, more="") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {name} {str(more)[:400]}", flush=True)
    if not ok:
        BAD.append(name)


def all_of(direct) -> tuple[str, int, float]:
    """(the text, calls, seconds) from the first line to the last, as Claude would."""
    out, start, calls, begun = "", 1, 0, time.perf_counter()
    while calls < 12:
        said = direct.read_page(start)
        calls += 1
        out += said.split("\n", 1)[-1] + "\n"
        if "go on with start=" not in said:
            break
        start = int(said.rsplit("start=", 1)[1].split()[0])
    return out, calls, time.perf_counter() - begun


def main() -> int:
    if "--test-machine" not in sys.argv:
        print("Only on a test machine: it opens and closes programs.")
        return 2
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime

    direct = DirectTools(Config(live=True, overlay=False), build_default_runtime)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for browser, exe in (("chrome", "chrome"), ("edge", "msedge")):
        subprocess.Popen(f'start "" {exe} --no-first-run --new-window http://127.0.0.1:{server.server_port}/', shell=True)
        end = time.monotonic() + 25
        while "긴 글" not in direct.window_in_front() and time.monotonic() < end:
            time.sleep(0.3)
        time.sleep(2)
        for _ in range(3):  # a window of the test machine's own may come up over it
            if "긴 글" in direct.window_in_front():
                break
            print("came in front:", direct.window_in_front(), "->", direct.use_window("긴 글"))
            time.sleep(1)
        begun = time.perf_counter()
        direct.read_page()
        first = time.perf_counter() - begun
        text, calls, took = all_of(direct)
        print(text[:900])
        check(f"{browser}: every paragraph", all(f"끝 {i}." in text for i in range(1, 301)) and "마지막 줄입니다." in text, f"{len(text)} letters in {calls} calls, {took * 1000:.0f} ms; the very first {first * 1000:.0f} ms")
        check(f"{browser}: a sentence in pieces is one line", "가격은 12,000원이고 배송비는 따로 3,000원입니다." in text)
        check(f"{browser}: rows of the table", "직원7 | 70 | 140 | 비고가" in text)
        check(f"{browser}: no password", "hunter2" not in text)
        check(f"{browser}: only what is asked about", "배송비" in direct.read_page(about="배송비") and len(direct.read_page(about="배송비")) < 700, direct.read_page(about="배송비"))
        begun = time.perf_counter()
        ahead = direct.text_ahead()
        check(f"{browser}: ahead of the request", len(ahead) > 5000, f"{len(ahead)} letters, {(time.perf_counter() - begun) * 1000:.0f} ms")
        direct.press_key("alt+f4")
        time.sleep(1.5)
    with tempfile.TemporaryDirectory() as folder:
        paper = Path(folder) / "메모.txt"
        paper.write_text("\n".join(f"{i}번째 줄 내용입니다" for i in range(1, 501)), encoding="utf-8")
        note = subprocess.Popen(["notepad.exe", str(paper)])
        end = time.monotonic() + 15
        while "메모" not in direct.window_in_front() and time.monotonic() < end:
            time.sleep(0.3)
        time.sleep(1)
        text, calls, took = all_of(direct)
        check("notepad: every line", all(f"{i}번째 줄" in text for i in range(1, 501)), f"{calls} calls, {took * 1000:.0f} ms, {direct.window_in_front()!r} {text[:200]!r} "
              f"{[(e.kind, e.rect, len(str(direct.uia.value_of(e)))) for e in direct.uia.elements_in_foreground() if e.kind in ('Edit', 'Document')]}")
        note.kill()
        subprocess.Popen(["explorer.exe", folder])
        time.sleep(4)
        text = direct.read_page()
        check("explorer: the file is named", "메모" in text, text[:300])
        direct.press_key("alt+f4")
    print("all right" if not BAD else "NOT RIGHT", BAD)
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
