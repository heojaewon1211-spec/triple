# triple voice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `triple voice`: hold a hotkey, speak Korean, and a long-lived Claude Code session on the user's plan acts through Triple and answers aloud.

**Architecture:** `triple/claude_session.py` runs and parses the persistent `claude -p` stream-json process.
`triple/hearing.py` holds hold-to-talk, recording and Whisper. `triple/speech.py` gains a sentence splitter
and an ordered speech queue. `triple/voice.py` is the loop that joins them with the overlay; `cli.py` adds
`triple voice`. Hardware and model pieces are injected so every part is testable without a mic or Claude.

**Tech Stack:** Python 3.10+, subprocess, threading, pynput, sounddevice, faster-whisper (optional extra), pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-voice-loop-design.md`

## Global Constraints

- Never pass an API key to Claude: strip `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`,
  `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY` from its environment.
- The voice session gets no built-in tools (`--tools ""`) and only Triple's MCP tools (`--allowedTools mcp__triple`).
- Dry run unless `--live`; Esc twice stops; existing safety untouched; all existing tests keep passing.
- New dependencies only in the optional `voice` extra; importing `triple` must not need them.

## Review Focus

- Claude exits (not signed in, crash): the loop reports it on the pill and aloud and stays usable (Task 2, 5).
- A turn is interrupted mid-stream: the next request restarts with `--continue` and keeps context (Task 2).
- Hotkey pressed while a reply is spoken: speech stops at once, recording starts (Task 5).
- Empty or too-short recordings and blank transcripts send nothing to Claude (Task 5).
- Stream lines that are not JSON or of unknown type are skipped, not fatal (Task 2).

---

### Task 1: Overlay states and config

**Files:** Modify `triple/overlay.py`, `triple/config.py`; Test `tests/test_overlay_design.py`, `tests/test_voice.py`

**Interfaces:** Produces `mode_style(live, "listening") == ("듣는 중", PALETTE["live"])`,
`mode_style(live, "transcribing") == ("받아 적는 중", PALETTE["live"])` (dry: `"미리보기"` colour rule does
not apply to these two: they describe the user's turn); `Config.voice_model: str = "small"`,
`Config.voice_language: str = "ko"`, `Config.voice_speak_replies: bool = True`.

- [ ] Tests: the two `mode_style` cases (live and dry), config defaults and TOML load. Run: FAIL.
- [ ] Implement; run `pytest -q`: PASS. Commit `feat: add listening and transcribing overlay states`.

### Task 2: `triple/claude_session.py`

**Interfaces:** Produces `plan_only_env(env: dict) -> dict`; `claude_command(mcp_config: str, resume: bool,
system_prompt: str) -> list[str]`; `parse_event(line: str) -> Event | None` where `Event` is
`TextDelta(text)`, `ToolUse(name)`, `TurnEnd(ok: bool, text: str)`; `class ClaudeSession(popen=subprocess.Popen,
command=..., env=...)` with `send(text) -> Iterator[Event]` (starts the process on first use, writes
`{"type":"user","message":{"role":"user","content":text}}`, yields until `TurnEnd`, yields
`TurnEnd(False, <stderr tail>)` if the process exits), `interrupt()` (kill; next `send` resumes),
`close()`; `write_mcp_config(path, live: bool, speak: bool) -> str`.

- [ ] Tests (fake Popen with scripted stdout lines): env stripping of all six names; command has `--tools ""`,
  `--strict-mcp-config`, `--allowedTools mcp__triple`, `--continue` only when resumed; stream parsing of
  `stream_event` text deltas, `assistant` tool_use blocks, `result`; junk lines skipped; process exit mid-turn
  gives `TurnEnd(False, ...)`; after `interrupt()` the next process gets `--continue`; message JSON on stdin;
  MCP config JSON runs `-m triple mcp` with `--live`/`--speak` only when asked. Run: FAIL.
- [ ] Implement; run `pytest -q`: PASS. Commit `feat: add persistent Claude Code session on the user's plan`.

### Task 3: Sentence splitting and speech queue (`triple/speech.py`)

**Interfaces:** Produces `class SentenceSplitter` with `feed(text) -> list[str]` and `flush() -> list[str]`
(boundaries: `. ! ? 。` followed by space/end, and newlines; trims; drops empty);
`class SpeechQueue(speaker, should_stop)` with `say(sentence)`, `cut()` (drop queued, stop current),
`idle() -> bool`, `close()`.

- [ ] Tests: Korean and English boundaries across chunked feeds; `flush` returns the tail; queue speaks in
  order; `cut()` stops the current sentence (fake speaker polling should_stop) and drops the rest. Run: FAIL.
- [ ] Implement; run `pytest -q`: PASS. Commit `feat: speak streamed replies sentence by sentence`.

### Task 4: `triple/hearing.py`

**Interfaces:** Produces `class HoldHotkey(combo: str, on_press, on_release)` with `key_down(key_name)`,
`key_up(key_name)` (pure state machine; `combo` like `"<ctrl>+<shift>+<space>"`; fires `on_press` once when
all keys are down, `on_release` when any is released) and `start()/close()` wiring pynput;
`class Recorder(rate=16000, stream_factory=...)` with `start()`, `stop() -> (samples: list[float] | array, seconds)`,
`level -> float`; `class Transcriber(model="small", language="ko", factory=...)` with `transcribe(audio) -> str`
(lazy model load); `STOP_WORDS` and `is_stop(text) -> bool`.

- [ ] Tests: hotkey fires once per hold, ignores partial combos, handles release order; stop words with
  punctuation/spaces ("멈춰!", " 그만 ") but not sentences containing them ("멈춰 있는 창 닫아줘");
  transcriber joins segments and loads the model once (fake factory). Run: FAIL.
- [ ] Implement; run `pytest -q`: PASS. Commit `feat: add hold-to-talk, recording and local speech-to-text`.

### Task 5: `triple/voice.py` loop and `triple voice`

**Interfaces:** Consumes all of the above. Produces `class VoiceLoop(cfg, session, recorder, transcriber,
speech, overlay, guard)` with `on_hotkey_down()`, `on_hotkey_up()`, `handle(text)` (runs one turn on a worker
thread), `stop()`; CLI `triple voice`; extra `voice` in `pyproject.toml`; README section.

- [ ] Tests (all fakes): hotkey down → overlay `listening` and `speech.cut()`; up with <0.3 s → nothing sent;
  blank transcript → nothing sent; stop word → `session.interrupt()` + `speech.cut()`, nothing sent; normal
  text → overlay shows it, session gets it, deltas are spoken in sentences, overlay `done` at `TurnEnd(True)`,
  `error` + spoken message at `TurnEnd(False)`; guard stop during a turn → `session.interrupt()`. Run: FAIL.
- [ ] Implement; run `pytest -q`: PASS; `triple voice --help` works. Commit `feat: add triple voice`.
