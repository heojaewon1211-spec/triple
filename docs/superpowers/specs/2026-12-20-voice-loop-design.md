# triple voice: push-to-talk conversation on the user's Claude plan

Approved in conversation on 2026-12-20 ("1 예 2 승인 ... api키는 필요없고 모두 내가 돈을 낸 요금제에서만 사용량이
나가게 ... 스카이다이브와 최대한 똑같이").

## Intent

Talk to Triple the way Skydive-style desktop agents work: hold a hotkey, say what you want, let go; the
agent acts on screen through Triple's overlay and answers out loud. No API key: all model usage goes to
the user's paid Claude plan through Claude Code's own login.

## Goals / non-goals / anti-goals

- Goals: hold-to-talk; local speech-to-text (Korean); one long-lived Claude Code session so follow-ups keep
  context and there is no per-request start-up; replies spoken sentence by sentence as they stream; talking
  over the reply cuts it off; "멈춰" or Esc twice stops the current request.
- Match Skydive-style behaviour (hotkey to start, overlay shows where it acts, pause before consequential
  actions, Esc twice, user input wins), keep Triple's own name and look. Nothing from OpenAI's product is copied.
- Non-goals (first version): acting while the user is still talking (partial transcripts), full-duplex
  talk, wake word.
- Anti-goals: any path that bills an API key; giving the voice session tools beyond Triple's (no shell,
  no file edits); weakening dry run, Esc Esc, pause on user input, confirmation, blocked keys.

## Approaches

1. **Chosen: one persistent `claude -p --input-format stream-json --output-format stream-json` process**
   with Triple as its only MCP server. Low latency after the first turn; the MCP server and overlay start once.
2. `claude -p --continue` per utterance: simpler, but seconds of start-up and a new MCP server each time.
3. Claude API from Triple: needs an API key; ruled out by the user.

## Design

- `triple voice [--live] [--speak]`: wires recorder, transcriber, Claude session, speech and overlay.
  `--live` is passed on to the Triple MCP server; without it everything is a dry run.
- Plan-only billing: the Claude subprocess gets the parent environment minus `ANTHROPIC_API_KEY`,
  `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`,
  `CLAUDE_CODE_USE_FOUNDRY`. If Claude Code is not signed in, its error is shown and spoken.
- Claude command: `claude -p --input-format stream-json --output-format stream-json --verbose
  --include-partial-messages --tools "" --strict-mcp-config --mcp-config <file> --allowedTools mcp__triple
  --append-system-prompt <voice prompt>`; after an interrupt it is restarted with `--continue`.
- Voice prompt: answer in short spoken Korean sentences, act only through Triple's tools, say what you are
  about to do before consequential steps and call confirm, never read out secrets.
- Hold-to-talk: the configured `hotkey` (default Ctrl+Shift+Space). Press starts recording and cuts any reply
  being spoken; release stops recording. Under 0.3 s of audio is ignored.
- Speech-to-text: faster-whisper, model `small`, int8 on CPU, language `ko`; loaded on first use.
- Stop: a transcript that is only a stop word ("멈춰", "그만", "중지", "스톱", "stop") or Esc twice kills the
  running Claude turn and the speech. The Triple MCP server sees Esc twice on its own and stops actions.
- Replies: text deltas are split into sentences and spoken in order (Windows voice, as `speak`); spoken
  replies can be turned off with `voice_speak_replies = false`.
- Overlay: new states `listening` (듣는 중) and `transcribing` (받아 적는 중); the pill shows what was heard.
- Dependencies: optional extra `voice = ["faster-whisper>=1.0", "sounddevice>=0.4"]`.

## Left to the builder

Module layout, stream-json parsing details, sentence boundaries, exact prompt wording.
