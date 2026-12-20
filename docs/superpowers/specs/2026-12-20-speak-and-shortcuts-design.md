# Step 2: speak and open_shortcut MCP tools

Approved in conversation on 2026-12-20.

## Intent

The user drives Triple from the Claude app with no Claude API key, and wants to work by voice. Voice
input stays outside Triple (Windows voice typing, Win+H, in the Claude app's input box). Triple adds two
MCP tools so the conversation can go the other way and so common sites open in one step:

- `speak(text)`: read short progress updates aloud.
- `open_shortcut(name)`: open a site the user registered, e.g. "깃허브 열어줘" -> `open_shortcut("깃허브")`.

## Goals / non-goals / anti-goals

- Goals: local only, no API key, no new required dependency; both tools go through the same dry run and
  Esc Esc stop as every other action.
- Non-goals: voice input inside Triple (daemon voice was dropped: the daemon needs an API key);
  reading Claude's thinking aloud; launching programs.
- Anti-goals: any path that opens an arbitrary URL, a `file://` or other non-web scheme, or a URL taken
  from the screen; speech on by default.

## Approaches

1. **Chosen: two MCP tools in `DirectTools`, TTS through Windows' built-in System.Speech via PowerShell.**
   No new dependency, Korean voice (Heami) where installed, killable process so Esc Esc cuts it off.
2. pyttsx3: a new dependency for the same SAPI voice, harder to interrupt from another thread.
3. Daemon voice input with faster-whisper: dropped, since the daemon needs Claude API credentials.

## Design

### speak(text)

- Off by default. On with `speak = true` in config or `triple mcp --speak`.
- Off: returns that speech is off and how to turn it on; nothing is played.
- Dry run: shows `speak: <text>` on the overlay status, plays nothing.
- Stopped (Esc Esc): returns the usual STOPPED message.
- Live and on: text is cut to 200 characters, shown on the status line and spoken. Speaking blocks the
  call until done; a stop request kills the speech process within ~50 ms.
- Windows backend: `powershell -NoProfile -Command <script>`, text passed on stdin (never on the command
  line), prefers an installed ko-KR voice. Other platforms: returns that speech is not available.

### open_shortcut(name)

- Config gains `shortcuts: dict[str, str]`, from a `[shortcuts]` table, e.g. `깃허브 = "https://github.com"`.
- `load_config` validation: every URL must have scheme http or https and a host; otherwise it is an error.
- Name lookup: exact after trimming and case-folding. Unknown name: returns the registered names and
  opens nothing.
- Dry run: shows `open: <name>` on the overlay status and returns a dry-run message.
- Stopped: STOPPED message. Live: waits while the user is active (like other actions), then opens the URL
  in the default browser.

## Left to the builder

Module layout, the exact PowerShell script, message wording.
