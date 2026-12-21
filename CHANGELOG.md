# Changelog

## 0.1.2

- **Any Python 3.10 or newer:** `Setup-Venv.cmd` uses the Python you already have (3.11 first, then 3.12 to
  3.14, then 3.10) and installs 3.11 with winget only when there is none; a `.venv` made with a Python older
  than 3.10 is made again. The launchers and the pane no longer ask for a particular version.
- Tested on Python 3.10, 3.11, 3.12, 3.13 and 3.14 (Windows CI, and real speech recognition and the MCP
  server on 3.10 and 3.14); CI also runs `Setup-Venv.cmd` on Windows.

## 0.1.1

- **Windows installer (MSI):** `Triple-0.1.1-x64.msi` on the release page brings its own Python 3.11 with
  every extra, Start menu shortcuts (Triple (Preview), Triple Live, Triple Fastest, Triple Check), `triple`
  on PATH, and `TRIPLE_PYTHON` so the Claude app's plugin finds it in any folder. CI installs, runs and
  uninstalls it on every change.
- **New overlay design** ([sheet](docs/design/overlay-0.1.1.png)): a deeper ink, a sky-blue colour of its
  own for 듣는 중 (listening is no longer the same teal as acting), dividers in the status pill, a colour strip
  across the top of the confirmation card and the typing box, a field and key hints in the typing box, and
  rounder chips and notes.
- **Voice:** the answer to a bare "트리플" ("네?") is heard in 실행/백그라운드; "테리플", "트리펄",
  "트리프라" and a name glued to the next word ("트리플스크롤") count as calling Triple; a screen that cannot
  be read no longer stops the voice.
- **Plugin:** works without the `py` launcher (`mcp_launch.cmd`, and 설치된 Python finds the MSI's Python).
- **Docs:** a Korean getting-started guide ([docs/시작하기.md](docs/시작하기.md)) covering the MSI, the Claude
  desktop app and live mode with measured speed; `scripts/voice_check.py` tests listening with recordings.
- CI on Windows and Linux; every new version on `main` is released automatically.

## 0.1.0

- First version: Claude computer use on Windows with a live overlay, voice (`triple voice`), the Triple pane
  in the Claude app, an MCP server, dry run by default and a safety gate.
