# Live mode: hands-free listening for `triple voice`

Approved in conversation on 2026-12-20 ("라이브모드를 만들어", then "1 ①": answer only when called).

## Intent

Talk to Triple without holding a key, like Freefall's Live mode, but on the user's Claude plan only (no
realtime model, no API key). The mic stays open, speech is cut into utterances on this PC, and only speech
addressed to Triple becomes a request.

## Goals / non-goals / anti-goals

- Goals: `triple voice --always` or Ctrl+Shift+L toggles live listening; an utterance is a request when it
  starts with the wake word ("트리플", also as heard: 트리풀, 트리블, triple; vocative 트리플아/야) or comes
  within 10 s of Triple's last reply; "트리플" alone answers "네?" and opens that window; talking while
  Triple speaks stops the speech at once (barge-in); Triple's own voice coming back through the mic is not
  taken as a request; push-to-talk keeps working.
- Non-goals: full duplex with a realtime model; acting before the utterance ends; speaker identification.
- Anti-goals: sending audio anywhere (only the transcript of an addressed request goes to Claude); acting
  on background speech; weakening any existing safety behaviour.

## Approaches

1. **Chosen: local energy VAD + Whisper + wake word in the transcript.** No new dependency; the VAD only
   cuts utterances, Whisper's own VAD filter cleans them, the transcript decides.
2. Dedicated wake-word engine (openWakeWord/Porcupine): new models or keys, Korean "트리플" not available
   off the shelf.
3. Answer all speech (option ②): rejected by the user's choice.

## Design

- Energy VAD on 30 ms frames: an adaptive noise floor; speech starts after 150 ms above
  max(3 x floor, 0.02) and ends after 700 ms below; 300 ms of audio before the start is kept; utterances
  longer than 30 s are cut. While Triple is speaking the start level is max(6 x floor, 0.08), so only a
  clear voice barges in.
- Echo filter: a transcript that closely matches a sentence Triple spoke in the last 30 s is dropped.
- Conversation window: 10 s (`live_window_seconds`) after Triple last spoke or finished a request.
- Overlay: state `live` ("라이브") on the bottom pill while waiting; `listening` while an utterance runs.
- Config: `live_hotkey = "<ctrl>+<shift>+l"`, `live_window_seconds = 10`.
