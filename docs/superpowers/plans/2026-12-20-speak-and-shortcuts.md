# speak and open_shortcut Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add two MCP tools, `speak(text)` and `open_shortcut(name)`, that go through Triple's dry run and Esc Esc stop.

**Architecture:** A small `triple/speech.py` owns text-to-speech (Windows System.Speech through a killable
PowerShell process). `DirectTools` (`triple/direct.py`) gains `speak` and `open_shortcut`, with the speaker
and the URL opener injectable for tests. `Config` gains `shortcuts`; `triple mcp` gains `--speak`.

**Tech Stack:** Python 3.10+, stdlib only (`subprocess`, `webbrowser`, `urllib.parse`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-speak-and-shortcuts-design.md`

## Global Constraints

- No new required dependency; no API key.
- Speech off by default (`speak = False`); on with `speak = true` or `--speak`.
- Spoken text is cut to 200 characters; text reaches PowerShell on stdin, never on the command line.
- Shortcut URLs: scheme `http` or `https` with a host, validated in `load_config`/`validate`.
- Dry run: neither tool plays sound or opens anything. Stopped: both return `STOPPED`.
- Existing safety behavior and all 49 existing tests stay unchanged.

## Review Focus

- Text with quotes, `$(...)`, backticks or newlines must be spoken, not executed (stdin, Task 2).
- Shortcut names typed with different case or surrounding spaces ("GitHub ", "깃허브") still match (Task 3).
- `file:`, `javascript:` or host-less URLs in config fail at load, not at open time (Task 1).
- Empty or whitespace-only `speak` text spawns no process (Task 2).
- Esc Esc during speech ends it within ~50 ms and the call reports STOPPED (Tasks 2, 3).

---

### Task 1: Config `shortcuts` and `--speak`

**Files:**
- Modify: `triple/config.py`, `triple/cli.py`, `config.example.toml`
- Test: `tests/test_speak_shortcuts.py` (new)

**Interfaces:**
- Produces: `Config.shortcuts: dict[str, str]` (default empty); `validate(cfg)` raises `ValueError` naming the
  bad shortcut; CLI `--speak` sets `speak=True`.

- [ ] **Step 1: Write the failing tests**

```python
def test_shortcuts_load(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[shortcuts]\n"깃허브" = "https://github.com"\n', encoding="utf-8")
    assert load_config(p).shortcuts == {"깃허브": "https://github.com"}

@pytest.mark.parametrize("url", ["file:///C:/Windows", "javascript:alert(1)", "https://", "github.com"])
def test_bad_shortcut_urls_rejected(tmp_path, url):
    p = tmp_path / "c.toml"
    p.write_text(f'[shortcuts]\nx = "{url}"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="shortcut"):
        load_config(p)

def test_speak_flag():
    from triple.cli import main  # parse only: patch cmd_mcp
    ...  # assert _cfg_from_args(parsed ["mcp", "--speak"]).speak is True
```

- [ ] **Step 2: Run** `pytest tests/test_speak_shortcuts.py -v` — Expected: FAIL (no `shortcuts` field).
- [ ] **Step 3: Implement** `shortcuts: dict[str, str] = field(default_factory=dict)` on `Config`; in `validate`
  check each URL with `urllib.parse.urlsplit` (scheme in {"http","https"} and netloc); `common()` in `cli.py`
  adds `--speak` (store_true) and `_cfg_from_args` passes `speak=True if args.speak else None`. Add a commented
  `[shortcuts]` example and `speak = false` to `config.example.toml`.
- [ ] **Step 4: Run** `pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** `feat: add shortcuts config and --speak flag`

### Task 2: `triple/speech.py`

**Files:**
- Create: `triple/speech.py`
- Test: `tests/test_speak_shortcuts.py`

**Interfaces:**
- Produces: `class Speaker(Protocol): def say(self, text: str, should_stop: Callable[[], bool]) -> str`
  returning `"spoken"`, `"stopped"` or an error/unavailable message;
  `class WindowsSpeaker` with `__init__(self, popen=subprocess.Popen)`;
  `class UnavailableSpeaker` (`say` returns `"speech is not available on this system"`);
  `make_speaker() -> Speaker` (Windows → `WindowsSpeaker`, else `UnavailableSpeaker`); `MAX_SPEAK_CHARS = 200`.

- [ ] **Step 1: Write the failing tests** with a fake `popen` recording `args` and stdin bytes:
  - `test_text_goes_on_stdin_not_argv`: `say('a "b" $(rm x) `c`\nd', ...)` → the text appears in stdin bytes
    (UTF-8) and in no element of `args`; returns `"spoken"`.
  - `test_text_is_cut_to_200_chars`: 300 characters in → 200 written.
  - `test_empty_text_spawns_nothing`: `say("  ", ...)` → no process; returns a message containing `"empty"`.
  - `test_stop_kills_speech`: fake process never exits; `should_stop` turns True after 0.1 s → `kill()`
    called, returns `"stopped"`, elapsed < 0.5 s.
- [ ] **Step 2: Run** — Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `WindowsSpeaker.say` starts `powershell -NoProfile -NonInteractive -Command <SCRIPT>`
  with `stdin=PIPE`, writes the UTF-8 text and closes stdin, then polls every 0.05 s: `should_stop()` →
  `kill()` and return `"stopped"`; exit code 0 → `"spoken"`; else `"speech failed (exit N)"`. `SCRIPT` sets
  `[Console]::InputEncoding = UTF8`, reads `[Console]::In.ReadToEnd()`, creates
  `System.Speech.Synthesis.SpeechSynthesizer`, selects the first installed voice whose culture is `ko-KR` if any,
  and calls `Speak`.
- [ ] **Step 4: Run** `pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** `feat: add killable Windows text-to-speech`

### Task 3: `DirectTools.speak`, `DirectTools.open_shortcut` and the MCP tools

**Files:**
- Modify: `triple/direct.py`, `triple/mcp_server.py`, `scripts/mcp_check.py`, `README.md`
- Test: `tests/test_speak_shortcuts.py`, `tests/test_direct.py` (tool list)

**Interfaces:**
- Consumes: `Config.shortcuts`, `Config.speak`, `make_speaker()`, `Speaker.say`.
- Produces: `DirectTools(cfg, runtime_factory=..., speaker_factory=make_speaker, opener=webbrowser.open)`;
  `DirectTools.speak(text: str) -> str`; `DirectTools.open_shortcut(name: str) -> str`; MCP tools `speak`,
  `open_shortcut`.

- [ ] **Step 1: Write the failing tests** (reuse `make()` from `test_direct.py`, extended with fakes):
  - speak off → reply contains `"--speak"`, fake speaker not called.
  - speak on, dry run → speaker not called, overlay status contains `"speak:"`.
  - speak on, live → speaker called with the text; reply `"spoken"`.
  - stopped before the call → `STOPPED`, speaker not called.
  - open_shortcut live with `{"깃허브": "https://github.com"}`: `"깃허브"` and `" GitHub "`-style case/space
    variants (use `{"GitHub": ...}` and call `" github "`) → opener called once with the URL.
  - unknown name → opener not called; reply lists `"깃허브"`.
  - dry run → opener not called; reply contains `"Dry run"`.
  - stopped → `STOPPED`, opener not called.
  - `test_mcp_server_lists_direct_tools` expects `speak` and `open_shortcut` too.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.** Both methods start like `_act`: if `rt.guard.stopped` → reset and return `STOPPED`.
  `speak`: off → message naming `speak = true` and `--speak`; text cut to `MAX_SPEAK_CHARS`; status
  `speak: <text>` (≤90 chars); dry run → dry-run message; live → `wait_while_user_active` then
  `speaker.say(text, lambda: rt.guard.stopped)`, mapping `"stopped"` to `STOPPED` (after reset).
  `open_shortcut`: match `name.strip().casefold()` against keys the same way; unknown → `"No shortcut named …
  Registered: …"` (or that none are registered); status `open: <name>`; dry run → dry-run message; live →
  `wait_while_user_active`, stop check, `opener(url)`, return `"opened <url>"`. Register both in
  `create_server` with one-line docstrings. Add both to `mcp_check.py` (dry run expectations) and to the README
  tool list with the `[shortcuts]` example.
- [ ] **Step 4: Run** `pytest -q` and `xvfb-run -a python scripts/mcp_check.py` — Expected: all unit tests pass;
  the new mcp_check lines pass.
- [ ] **Step 5: Commit** `feat: add speak and open_shortcut MCP tools`
