# Triple

[![CI](https://github.com/heojaewon1211-spec/triple/actions/workflows/ci.yml/badge.svg)](https://github.com/heojaewon1211-spec/triple/actions/workflows/ci.yml)

**처음이라면:** [트리플 처음 시작하기 (한국어)](docs/시작하기.md) · [최신 릴리스 받기](https://github.com/heojaewon1211-spec/triple/releases/latest)

**Triple** lets Claude operate your Windows desktop while you watch. You give it a task; it looks at the
screen, clicks and types, and draws what it is doing on a live overlay. You stay in control the whole time.

It brings together three ideas, hence the name:

1. **A watch-it-work desktop experience**, in the style of OpenAI's Skydive: a global hotkey to start,
   an on-screen overlay that circles where it acts and can point things out, a short pause before
   consequential actions, Esc twice to stop, and your own mouse or keyboard always taking priority.
2. **Open-source agent design**, in the spirit of [Freefall](https://github.com/walidboulanouar/freefall)
   v0.3.0 (MIT): dry run by default, a rule-based safety gate, a confirmation pill with Cancel / Now,
   and an MCP server so other agents can drive it.
3. **Claude computer use**: the `computer_toolset_20260801` toolset on Claude Opus 5.5, with adaptive
   thinking, progress updates and server-side refusal fallback.

Triple is an independent project. It is not affiliated with OpenAI or the Freefall project, and it
contains no code from either.

What you get: voice in and out (`triple voice`, or inside the Claude app), a Triple pane beside the chat,
four modes (미리보기 dry run, 실행 drive, 백그라운드 background, 안내 guide), and all of it on your own Claude
plan, with no API key.

## Triple's own window (1.5.0)

`triple app`, or the **Triple** icon after installing the MSI: a simple chat window. Type or say what to do; every step
shows in the chat, and the chats are kept on this PC. It runs on your own Claude Code sign-in, never an API key, and
shares memory, schedules, learned tasks and settings with the pane in the Claude app.

While Triple works the window steps aside and is left out of Claude's screenshots; a bar at the top of the screen says
what is being done and has a stop button. The answer comes in a small window at the bottom right that does not take the
keyboard. Questions before paying, deleting or sending stay on the card at the top of the screen, which Claude cannot see.
The page is a local file in Windows' WebView2: no port is opened and nothing is loaded from the internet.

**라이브** beside the box (1.5.1) is a live talk: the microphone stays open, no "트리플" is needed, every answer is spoken,
and you can talk over it. While Triple acts on the screen only "트리플, ..." and stop words count. It ends with "대화 끝",
Esc, the X, or five minutes of silence. Speech is recognised on this PC; Claude gets the words, never the sound.

Simple sentences ("메모장 열어줘") are done at once, without Claude (1.5.2). Under a task Claude has just done, **다음부터 바로
하기** keeps its steps: the same words do them again without Claude, and Claude takes over where the screen differs. Paying,
deleting and sending are never done that way. Paste or drop pictures to ask about them; Ctrl+Alt+T brings the window up.

Since 1.5.3: **자동** picks Haiku for one easy command and Opus for the rest; a kept task also works with another word
("장보기에 계란 적어줘"); kept tasks are buttons on the first screen and can be put on a schedule, without Claude;
**되돌리기** takes the last typed text or moved files back; Ctrl+Alt+T brings the text you marked along.

Since 1.7.0 several Triples work at once: longer work on files (Excel, Word, Hangul, PowerPoint, many files) goes to up to two
**helpers**, each a Claude of its own with the file tools only, while the first one stays free for you and the screen. Each stands
above the chat with what it does and its own stop button; its answer comes into the chat, and the first Triple puts the parts
together. No two change one file, every write asks as before, and "멈춰" stops them when nothing else is at work. They use your
plan like any other talk. In a live talk the screen goes along with your words when it changed (settings: 라이브에서 화면 같이 보기),
the first steps are done while Claude is still writing the rest, and **자동** gives short tasks on the screen to Sonnet.

Since 1.5.5 a task ends with its last step, without waiting for one more answer from Claude. Since 1.5.4: searches, folders, other windows and "소리 30으로" are done at once too; "멈춰" stops Claude without closing it;
a learned task whose button has a new name offers to mend itself, and can be changed by hand (**고치기**); past talks can be
searched; a written Excel or PowerPoint file can be taken back; the settings show how long things took.

## An assistant that speaks first (2.8.0)

The page **비서** gives Triple a name, a tone and a name for you, and turns on what it may do by itself. Everything there is off at first.

- **It speaks first:** a question nobody answered in any program, an appointment, a finished download, a message of an error, a window that waits, a habit of
  yours. It looks at this PC only, without Claude, at most 8 times a day, and never at night or over a film, a game or a call.
- **It keeps an eye on things:** "이거 끝나면 알려줘", "다운로드 끝나면 압축 풀어줘", "민수한테 답장 오면 알려줘", "10분 타이머", "3시에 약 먹으라고 알려줘".
- **The day at a glance:** "오늘 뭐 있어?", "오늘 뭐 했지?". The calendar and the mail come from the connectors of your Claude account, read only, when you want that.
- **While you are away:** "나갔다 올게" sends what was done, and every question whether it may, to your connected phone.
- **What it may never do alone:** send, pay, delete. It asks each time, and since 2.8.1 its card says who gets it, what it says and what it costs. "오늘 뭐 보냈어?" tells it afterwards.

## The Triple pane inside Claude

Triple also lives inside the Claude app (Claude Code in the desktop app's Code tab, or the terminal), as a
pane beside the chat: turn live listening on or off, say one voice command, have replies read aloud, and
switch between 미리보기 (dry run), 실행 (drive) and 안내 (guide: it points and explains, never acts).
What you say goes into the chat as your own words; while Claude works, it joins the running turn.

```text
/plugin install triple --marketplace heojaewon1211-spec/triple
```

The plugin brings Triple's MCP server with it. `py -3` runs [`mcp_launch.py`](plugins/triple/mcp_launch.py),
which starts `triple mcp --voice` on the first Python that has Triple: `TRIPLE_PYTHON`, then `.venv` in the
project folder, then `.venv` in this repository, then `py -3` itself. So a `.venv` made with
`Setup-Venv.cmd` is found without anything else, or install Triple for the Windows Python launcher:

```powershell
py -3 -m pip install "triple[mcp,voice,windows] @ git+https://github.com/heojaewon1211-spec/triple"
```

Buttons, without typing anything:

- **Beside the prompt** (Code tab of the desktop app, or the terminal's fullscreen layout): 🎤 opens a small
  popup that listens for one request, shows what it heard, sends it to the chat and closes (Esc closes it
  too); ●/○ turns live listening on or off; ⚡ turns the fastest preset on or off; ∴ opens the Triple pane.
- **Above the prompt**, while live listening is on: a band says what Triple is doing, with **끄기**.
- **The Triple pane**: live on/off, 음성 명령, 답 읽기, ⚡ 가장 빠르게, and the modes.
- Commands: `/triple` (pane), `/triple-python` (choose the Python without the pane), `/triple-voice` (popup),
  `/triple-live`, `/triple-fast`, `/triple-mode`. `/triple` says when the pane cannot be drawn (e.g. no desktop
  window is attached) and the commands still work from the prompt.
- **⚡ 가장 빠르게** (remembered across sessions): Claude's replies in that chat go to Haiku thinking little
  (subagents keep their model), the end of a sentence is heard after 420 ms, the voice talks faster, and
  Triple's mouse jumps and types quickly from the next action on. Press it again to go back.

The first time, press **이 폴더의 .venv** (or **설치된 Python**) in the pane: it runs no Python before
you pick one, and runs it isolated (`-I`). The pane then runs `python -m triple bridge` for the microphone
and the voice. The MCP server starts in its own mode (`--live` or not) every session; switching to 실행 or
백그라운드 in the pane is confirmed once on screen before the first action. Saying "멈춰" stops running
actions as Esc twice does; in 실행 and 백그라운드 only requests that start with "트리플" reach Claude (and, after a bare "트리플" answered with "네?", the one sentence that answers it).

Working inside this repository's own folder, its `.mcp.json` starts a second `triple` server from
`.venv`. Keep one: turn one of them off with `/mcp`.

### Modes, accessibility and privacy

- **미리보기 (dry run)** shows, **실행 (drive)** moves the real mouse, **백그라운드 (background)** presses
  buttons through Windows UI Automation so your own pointer stays put, **안내 (guide)** only points and explains.
  Switch in the Triple pane; without it, `--live` means drive.
- `find_element`, `press_element` and `type_into` (with the `windows` extra) find buttons, links, menu items
  and text fields by name in the app in front: exact coordinates, or a press or text without touching your
  pointer or keyboard focus. An unclear name lists the candidates instead of guessing; password fields are
  never filled.
- Password fields in every visible window are blacked out in each screenshot Claude gets (`mask_passwords`);
  when Triple cannot tell where they are, Claude gets a black picture. The windows of banks are black as a whole and their words are not
  told until you say yes on screen, for ten minutes (`mask_banks`). `private_app = "notepad.exe"` shows
  Claude that app alone, and only while it is in front.

## Quick start (Windows)

After installing (below), double-click **`Triple.cmd`**: Triple listens all the time and answers when you
say **"트리플, ..."**. It shows what it would do but clicks nothing. **`Triple-Live.cmd`** really acts.

**`Triple-Fastest.cmd`** acts too, on the fastest settings: both agents on Claude Haiku thinking little, the
mouse jumps instead of gliding, quicker typing and speech, the end of a sentence heard after 420 ms
(`--fastest` on any command).

| Say or press | What happens |
| --- | --- |
| "트리플, 메모장 열고 안녕이라고 써줘" | Claude (your plan, no API key) does it while telling you what it does |
| "트리플, 스크롤 내려" | Instant: done at once, without Claude |
| "트리플, 설정 어디서 바꿔?" | Claude points: draws a box or an arrow on the screen |
| Talk while Triple speaks | It stops talking and listens |
| Ctrl+Shift+Space (hold) | Talk without saying "트리플" |
| Ctrl+Alt+T | Type a request instead of saying it |
| Ctrl+Alt+L | Turn always-listening on or off |
| "멈춰" or Esc twice | Stop everything |
| Move the mouse or type | Triple pauses and lets you work |
| "트리플, 보여줄게 배워", do it once, Ctrl+Alt+S | Learns the task; "트리플, (name) 해줘" does it again |
| "트리플, 매일 9시에 메일 정리해줘" | Runs it by itself then (Windows Task Scheduler, your plan) |
| "트리플, 앞으로 메일은 지메일로 해" | Remembers it, on this PC only |

### Talk while it works

`triple voice` runs two Claude agents at once, both on your plan: a fast **talker** (Haiku, no tools)
that answers every sentence right away, and a **worker** (Sonnet, Triple's tools) that operates the screen in
the background. So you can keep talking while it works:

- "트리플, 지금 뭐 해?" gets an answer from what the worker is doing, and the work goes on.
- "그거 말고 파란 버튼" changes the running task without starting over.
- "그만해" stops the task; "멈춰" or Esc twice stops everything.

`--single` (or `voice_duplex = false`) goes back to one Claude that talks and acts in turn.
`voice_claude_model` and `duplex_worker_model` choose the two models.

### How it answers quickly

- **"네." at once:** the moment a request is understood, Triple says a short "네." on this PC, before
  Claude's first words (`voice_ack = false` turns it off; in the Claude app it follows 답 읽기).
- **Words during the pause:** transcription starts 260 ms into the pause after you speak (220 ms with
  `--fastest`), and a sentence that already sounds finished ("…열어줘", "…주세요", "…몇 시야?") ends right
  then instead of waiting out the whole pause (`live_early_ms`, 0 turns it off).
- **Sites open the moment you name them** (`triple voice`): ten sites are built in (이메일, 지메일, 캘린더,
  구글 드라이브, 구글, 네이버, 유튜브, 깃허브, 지도, 번역). Say "트리플, 이메일 …" and the site opens as soon
  as the word is heard, while you are still talking (`live_partial_ms`, 0 turns it off). Since 1.5.6 whatever
  is said comes first is done first: opening, scrolling, easy keys and pressing a button that is on the screen
  (`early_actions`, `spoken_click`). Paying, deleting, sending and answers to a question still wait for the whole
  sentence and the confirmation; taking it back ("아니 취소") undoes what can be undone. Your own
  `[shortcuts]` in `config.toml` add to the ten or replace one. Opening follows the mode (미리보기 only shows).
  Works in the Claude app too (the live mode and 🎤 popup): in 실행 and 백그라운드 the site opens, in
  미리보기 and 안내 the pane only notes "이메일 열기 (미리보기)". With an NVIDIA GPU the words so far are
  transcribed every 250 ms instead of 400 ms (`live_partial_gpu_ms`).
- **The worker starts first:** the talker puts the task on its first line, so the worker sets off while
  the talker is still speaking.
- **Measured on your PC:** after each request the console prints one line, for example
  `[지연] 말 끝부터 · 글자 0.40s · 네 0.42s · 첫마디 1.30s · 작업 시작 1.10s · 첫 동작 2.60s`.
  A GPU (CUDA) makes 글자 several times faster than the CPU.

## Install

**Easiest:** download `Triple-<version>-x64.msi` from the [latest release](https://github.com/heojaewon1211-spec/triple/releases/latest)
and run it. It brings its own Python 3.11 with every extra, adds one **Triple** icon
(Start menu and desktop), puts `triple` on PATH and sets `TRIPLE_PYTHON`, which the Claude app's
plugin uses in any folder. `installer/build-msi.ps1` builds it; CI installs and uninstalls it on every change.

From source: requires Windows 10 2004 or later and **Python 3.10 or newer** (3.10 to 3.14 are tested; 3.11 is
the default in `.python-version`). Or double-click `Setup-Venv.cmd`: it makes `.venv` with the Python you already
have (3.11 first, then 3.12 to 3.14, then 3.10), installs Python 3.11 with winget only when there is none, makes
an old `.venv` again if its Python is older than 3.10, and installs everything below.

```powershell
git clone https://github.com/heojaewon1211-spec/triple.git
cd triple
py -3 -m venv .venv          # any Python 3.10 or newer; py -3.11 to pick one
.\.venv\Scripts\pip install -e ".[mcp,voice,windows]"
.\.venv\Scripts\triple doctor
```

## Use it inside Claude (no API key)

Triple can be driven by Claude in the Claude desktop app (Code tab) or Claude Code, on your own Claude
plan. The repo ships a [`.mcp.json`](.mcp.json) that registers Triple as an MCP server:

1. Install as above, then open this folder in a new Claude Code session and approve the `triple` server.
2. Ask, for example: *"트리플로 메모장 열어서 장보기 목록 써줘"*.

**Voice inside Claude:** the server runs with `--voice`, so Claude can also listen and speak. Type or say
(Win+H) *"트리플 음성 대화 시작"* once: Claude then answers aloud, calls `listen` for your next sentence
(speech-to-text on this PC), acts, and listens again, until you say *"대화 끝"*. Esc twice stops it.
Inside the Claude app it is one Claude taking turns; talking while it works (talker and worker at once)
and always-on listening are what `triple voice` adds.

Claude then uses Triple's tools (`screenshot`, `zoom`, `click`, `type_text`, `press_key`, `scroll`,
`drag`, `annotate`, `confirm`, ...). Each action still goes through the safety gate, the Esc Esc stop,
the takeover pause and the overlay. The server starts as a **dry run** every session; to let it really
act, pick 실행 in the Triple pane (confirmed once on screen), or add `"--live"` to `args` in `.mcp.json` and
restart the session.

## Voice: `triple voice`

Hold a key, say what you want, let go. Claude acts on the screen through Triple and answers out loud.
It runs on **your Claude plan through Claude Code's own sign-in: no API key**. Sign Claude Code in with
your Claude subscription (Pro or Max), not a Console API account. Triple removes `ANTHROPIC_API_KEY` and
every other billing override from Claude Code's environment, runs it in a private folder (no project
settings), leaves out Triple's own API-agent tools, and refuses to start while your Claude Code user
settings hold an `apiKeyHelper` or an API key in `env`.

```powershell
.\.venv\Scripts\pip install -e ".[mcp,voice,windows]"
claude                                  # once: sign in with your Claude plan, then quit
.\.venv\Scripts\triple voice           # dry run, always listening: Claude plans and shows, nothing is clicked
.\.venv\Scripts\triple voice --live    # really acts
```

| You do | Triple does |
| --- | --- |
| Hold Ctrl+Shift+Space and talk | Listens (bottom pill: 듣는 중); speech-to-text runs on this PC (Whisper `small`, Korean) |
| Let go | Sends what it heard to one long-running Claude Code session, which keeps the conversation |
| Talk while it answers or works | The reply goes quiet while you hold the key; a new request replaces the running one |
| Say "멈춰" / "그만", or press Esc twice | Stops the request and the speech |

### At once, without Claude

Everyday commands are done on this PC in a fraction of a second: opening a program ("메모장 열어줘"), pressing a button by
its name ("저장 버튼 눌러줘"), scrolling, tabs, volume, a learned task by its name, or several in one sentence ("크롬 열고 새 탭
열어줘"). When any part is not certain, Claude gets the whole sentence.

Tell Triple to wait for something: "다운로드 폴더에 PDF가 생기면 정리해줘", "화면에 '완료'가 뜨면 알려줘". For the results on your
phone, run `triple phone` once (your own Telegram bot; the texts go through Telegram).

### Live mode: no key to hold

`triple voice` keeps the microphone open from the start (`--push-to-talk` starts without it; **Ctrl+Alt+L** toggles it). Triple answers only
when it is called: start with **"트리플"** ("트리플, 메모장 열어줘", "트리플아 ..."). For 10 seconds after
Triple speaks or finishes, a follow-up needs no "트리플". Saying just "트리플" gets "네?" and opens that
window. Talk while Triple speaks and it stops talking at once.

- Speech is cut into sentences on this PC (a loudness detector that learns the room's noise), Whisper writes
  them down, and only a request that called Triple goes to Claude. Audio never leaves the PC.
- Triple ignores its own voice coming back through the speakers, and while it speaks only a clearly louder
  voice interrupts it. Headphones work best.
- Holding Ctrl+Shift+Space still works and needs no "트리플"; live listening pauses meanwhile.
- The microphone stays open while `triple voice` runs (Windows shows the microphone-in-use icon), so the
  first syllable after the key is never lost. Outside a request, only the last 0.3 s is held in memory;
  nothing is recorded or sent.
- **Instant commands** skip Claude and run at once, through the same dry run and safety gate:
  스크롤 내려/올려, 뒤로 가, 앞으로 가, 새로고침, 새 탭, 다음 탭, 이전 탭, 복사, 붙여넣기, 전체 선택,
  되돌리기, 엔터. Anything longer ("스크롤 내려서 로그인 눌러줘") goes to Claude.
- Your screen goes with each request you start by name, push-to-talk or typing (not with follow-ups),
  so Claude can act at once. Turn it off with `voice_attach_screen = false`.
- Claude Code and Triple's MCP server start together with `triple voice`, and replies are read by one
  voice process that stays open, so sentences follow each other without pauses.
- `live_hotkey` and `live_window_seconds` in the config change the toggle key and the follow-up window.

- The Claude Code session gets **only Triple's tools** (no shell, no file edits), and every action goes
  through Triple's dry run, safety gate, confirmation card and Esc Esc stop.
- The first start downloads the Whisper model (about 460 MB) once, and a small streaming model (133 MB,
  `fast_ears`, k2-fsa's Korean zipformer, Apache-2.0) that hears what to open sooner. `voice_model`, `voice_language` and
  `voice_speak_replies` in the config change the model, the language and whether replies are spoken.
- While you hold the hotkey, its Space is kept from the app in front (no stray spaces); Ctrl and Shift
  still reach Windows. If Ctrl+Shift switches your keyboard layout, set another `hotkey` in the config.
- The bottom pill is the conversation; the top pill, the agent's cursor and the confirmation card show
  what is being done on screen.

Without `triple voice`, you can also talk to Claude with Windows voice typing: press **Win+H** in the
Claude app's input box and speak. Triple adds two tools for the other direction, both dry runs unless the server runs with `--live`, and
both cut off by Esc twice:

- `speak(text)` reads a short update aloud (up to 200 characters) with Windows' built-in voice, Korean
  when installed. It is off until you set `speak = true` in the config or add `"--speak"` to `args` in
  `.mcp.json`.
- `open_shortcut(name)` opens a site you registered, so *"깃허브 열어줘"* goes straight there. Only
  names in the config are opened, and only http/https addresses are accepted:

```toml
[shortcuts]
"깃허브" = "https://github.com"
```

## An Android phone (2.7.0)

`android/` is a small app for a phone with Android 17, an APK of its own. Claude on the PC then reads the phone's screen and works on it.

1. On the phone, get **`Triple-Phone-<version>.apk`** from the [release](https://github.com/heojaewon1211-spec/triple/releases/latest), install it, open Triple
   and turn it on in Android's accessibility settings. If Android says "제한된 설정", open the app's info page and choose "제한된 설정 허용" from its ⋮ menu.
2. Press **PC 연결하기**. A code is shown, for three minutes and for one PC.
3. On the PC: **설정 → 휴대폰 연결**, type the code. Both have to be in the same Wi-Fi; if the phone is not found, type the address it shows.

The code itself is never sent, and the PC remembers the phone's key: another device at its address is refused. **연결 끊기** on either side ends it.
Then say it: "폰에서 카톡 열어줘", "폰 설정에서 블루투스 켜줘". The phone has to be on and unlocked. The app asks for the local network
(else Android 17 lets no PC through), and Android's Advanced Protection mode has to be off: it turns off apps like this one. Before anything is sent, paid, deleted or
installed Triple asks on the PC and on the phone; answer on either. Apps for money and passwords and password fields are left to you: the
phone refuses them by itself. While the PC works on the phone a ■ 멈춤 button is on its screen; "잠깐" and "멈춰" on the PC count too.

The other way round, "PC에 시키기" in the phone app asks the PC: write or dictate, press 보내기, and see what it does. The PC's Triple has to be
running. Share pictures or files to Triple from any app and they land in 다운로드/Triple on the PC; "이 파일 폰으로 보내줘" sends one to the phone.
Whoever holds the unlocked phone can ask this PC: disconnect a lost phone in the settings, or turn 폰에서 시키기 off.

Nothing goes through a server of ours, and the phone app asks for no Claude login: the PC does the thinking.

## Design and code programs (1.4.3)

**PowerPoint files, without clicking.** *"다운로드의 발표.pptx에서 2025를 2026으로 바꿔줘"*, *"트리플 소개 5장짜리 발표자료 만들어줘"*.
`read_slides` lists every shape with its number, place and words; `edit_slides` adds slides (16:9), changes words (they
keep their look), tables, notes, places, text boxes and pictures in one go. One card asks first and a copy of the file as
it was stays beside it. The file must be a `.pptx` and closed in PowerPoint. Animations, charts and SmartArt still need
clicking in PowerPoint. Open the result and look: words can run over their box.

**Word files, without clicking (1.5.8).** *"문서의 보고서.docx에서 12월 24일을 25일로 바꿔줘"*. `read_document` lists the paragraphs
and tables, `edit_document` changes words (they keep their look, also in tables, headers and text boxes), fills cells, adds
rows, tables and paragraphs. One card, a copy beside it, closed in Word, `.docx` only. Tracked changes and layout still need Word.

**Several steps in one sentence, without Claude (1.6.1).** "화면에서 시작을 누르고, 나오는 창에서 확인을 눌러줘", "마법사를 끝까지 넘겨줘", "이름은 김하나,
전화는 010-1234 적어줘". What is not certain goes to Claude as before. The same words done the same way twice are done at once from
then on (settings: 두 번 한 일은 바로 하기).

**Hangul files, without clicking (1.6.0).** The same two tools read and change `.hwpx`: words, cells, one more row, paragraphs.
No new tables and no new files (a new document is a `.docx`). An old `.hwp` is read (2.8.1), but to be changed it has to be saved as `.hwpx` in Hangul first. The
result was checked with another program's reader, not yet in Hangul itself: open it and look.

**PDFs (2.9.0).** "계약서.pdf랑 부록.pdf 합쳐줘", "계약서.pdf 1-3쪽만 뽑아줘", "계약서.pdf 한 장씩 나눠줘", "스캔.pdf 오른쪽으로 돌려줘", and with the Office or LibreOffice on this PC "보고서.docx PDF로 바꿔줘".
Always new files beside the old ones; "되돌려줘" right after takes them away again, as it does with the brightness, Wi-Fi, the dark look and moved windows.

**Photos, without a picture program (2.10.0).** "여행.jpg 절반으로 줄여줘", "a.png 가로 800으로 줄여줘", "a.jpg를 2MB 이하로 줄여줘", "a.png를 jpg로 바꿔줘", "a.jpg 오른쪽으로 돌려줘", "a.jpg 위치 정보 지워줘". The new picture stands beside the old one, which is not touched. HEIC and AVIF photos are read too, and become JPGs (2.10.1).

**A learned task for every row of a list (2.10.0).** Teach Triple a task once with blanks ({이름}, {날짜}), then have it done for each row of an Excel list with those columns, without Claude. One card first says what goes where and how many rows there are;
sending, paying and deleting are still asked about in every row. A row that was done is not done again, also after a stop.

**Shown, not done (2.10.0).** "엑셀에서 표 만드는 법 알려줘", "이제 뭘 눌러야 돼?": Triple points at the place, you press, and the next step comes by itself. Triple presses nothing.

**The mouse slower or faster (2.10.0).** "천천히", "더 빨리", "원래 속도로", also in the middle of a task.

**Files put into the window (2.10.0).** Drop documents, PDFs, lists or pictures on Triple's window and say what to do with them. The file stays where it is.

**A newer Triple (2.9.0).** The window says when one is out. "지금 설치" downloads it from this repository, compares its SHA-256 with the one GitHub tells, closes Triple, lets Windows Installer do it and opens Triple again. Nothing is
installed without that press. The SHA-256 finds a damaged or exchanged file; it comes from the same GitHub, so it is no protection should the repository itself be taken over.
For that there is a signature, made on the maintainer's own PC with a key that is never on GitHub: `scripts/update-key.ps1 -Make` once, its public line into `UPDATE_KEY` in
`triple/updates.py`, and `-Sign <version>` after each release. While `UPDATE_KEY` is empty only the SHA-256 is compared.

**A picture, the bin and this PC (2.8.1).** "스크린샷 찍어줘" keeps a picture of the screen in 사진 and on the clipboard. "방금 지운 파일 되돌려줘" brings back
what was deleted last. "컴퓨터 왜 이렇게 느려?" says what uses the processor and the memory now. All three at once, without Claude; for Claude they are
the tools `save_screen`, `recycle_bin` and `about_this_pc`.

**Figma, Canva and other canvases.** What is drawn there has no names Windows could tell. So Triple tells Claude the
program's keys (`t` for text, `r` for a rectangle ...), and for small things Claude zooms in and clicks in the enlarged
picture (`in_zoom`), which is exact to a pixel also on a 4K monitor. Changing words, moving, duplicating and exporting
suit this; drawing a whole design from nothing does not: connect Figma's or Canva's own connector to Claude for that.

**Code editors: VS Code, Cursor, JetBrains, Visual Studio, Notepad++.** *"main.py 120번째 줄 열어줘"* uses `open_code`.
Code goes in whole through the clipboard, because an editor that closes brackets and indents by itself would double them;
the clipboard gets its text back, and with a picture or files on it Triple does not touch it. A push, publish or deploy
picked from the list of commands asks on screen first. To write a lot of code, Claude Code on the files themselves is
better; Triple is for what needs the program.

## Use it with the Claude API

Sign in to the Claude API with `ant auth login`, or set `ANTHROPIC_API_KEY`.

```powershell
# Dry run (default): Claude plans and the overlay shows each action, but nothing is clicked.
triple run "Open Notepad and write a shopping list"

# Live: actually click and type.
triple run "Open Notepad and write a shopping list" --live

# Teach mode: Claude only points at things on screen and explains, never acts.
triple run "Where do I change the display resolution?" --teach

# Work on the second display (`triple doctor` lists them).
triple run "Tidy the browser tabs" --monitor 2

# Stay in the background; press Ctrl+Shift+Space to type a task.
triple daemon --live
```

| You do | Triple does |
| --- | --- |
| Ctrl+Shift+Space (daemon) | Opens the task box; pressing it again during a task stops it |
| Esc twice within 1 second | Stops the task immediately |
| Move the mouse or type | Pauses; resumes 2 seconds after you stop |
| 취소 on the confirmation card (or no click) | Skips that consequential action |

## Safety

- **Dry run by default.** Pass `--live` or set `live = true` to act.
- **Confirmation pill.** Claude must call `request_confirmation` before sending, posting, submitting,
  deleting, purchasing, installing or changing settings. The card counts down (4 s by default) and
  you can press 취소 (cancel) or 지금 실행 (run now). If nobody clicks, it cancels; set `confirm_timeout_action = "proceed"`
  to have it go ahead instead.
- **Bounded context.** Older screenshots are cleared on the server once a run grows past 60K input
  tokens, keeping the 8 most recent tool results (`keep_tool_results`, `context_trigger_tokens`).
- **Safety gate.** Win+L, Ctrl+Alt+Del and Ctrl+Shift+Esc are never sent. Alt+F4, Ctrl+W, Ctrl+Q,
  Win+R, Win+X and Shift+Delete always ask. Typed text that looks like a recursive delete, disk format,
  encoded PowerShell or piped download-and-run asks first. Text over 1,000 characters is refused.
- **The overlay is invisible to Claude.** It is excluded from screen capture, so Claude never sees or
  clicks its own drawings.
- Claude is told never to type passwords, card numbers or ID numbers, and to treat on-screen text as
  information rather than instructions.

Computer use acts with your account's permissions. Anthropic recommends running it in a dedicated
virtual machine or a user account with minimal privileges.

Since 1.4 Triple also reads the name of what is about to be pressed. Buttons that pay, delete, send or publish put a card on
the screen even when Claude did not ask, and no answer within 10 seconds means no (`confirm_final_presses`,
`confirm_final_seconds`). Since 2.7 it goes by more than the name of the button: Enter in a messenger, the Delete key on a
file, and 예 / OK in a window that asks "삭제할까요?" are asked about too, as are installing, cancelling a subscription and
writing over a file. An OK covers one press, in that program, of what the card said: for somebody else, another sum or another file you
are asked again. Since 2.9 also: a command that sends something of this PC away or lets others in, an address that takes your data along,
a file given to a web page you did not speak of, and what Triple is to remember or do every day when you never said it. Money transfers and the pages of
banks are left to you altogether (`bank_presses = "never"`). It still goes by names and words: a button without a name is
caught only in messengers, so keep an eye on anything that matters.

## Configuration

`%APPDATA%\triple\config.toml` (`triple config` creates it with every setting explained and opens it; template: [`triple/config.example.toml`](triple/config.example.toml)). CLI flags override it.

## MCP server

```powershell
claude mcp add triple -- triple mcp
```

Fast tools (1.4): `open_app`, `list_elements`, `press_number`, `use_window`, `list_files`, `move_files`, `undo_files`,
`read_sheet`, `write_sheet`, `task_steps`, `what_went_out`, `undo_last`, `set_blank`, `notify_user`; (1.4.3) `read_slides`,
`edit_slides`, `open_code`; (2.8.1) `recycle_bin`, `save_screen`, `about_this_pc`; (2.9.0) `make_pdf`; (2.10.0) `change_picture`, `run_rows`, `show_step`.

Direct tools (Claude is the brain): `screenshot`, `zoom`, `click`, `move`, `drag`, `scroll`,
`type_text`, `press_key`, `wait`, `wait_for_change`, `do_steps` (several actions in one call), `recent_changes` (what changed, with key frames), `wait_until` (until something appears), `annotate`, `highlight`, `arrow`, `confirm`, `show_status`, `speak`,
`open_shortcut`, and with `--voice` also `listen`. Task tools (Triple's own API
agent is the brain): `triple_run_task`, `triple_task_status`, `triple_stop`. Everything is a dry run
unless the server was started with `--live` (or a task passes `live=true`).

## Is this PC ready, and how fast is it?

```powershell
.\.venv\Scripts\triple doctor --json   # what is missing, with the fix (the Triple pane shows the first one)
.\.venv\Scripts\triple bench           # screenshot + JPEG, voice detection, Whisper on this PC
.\.venv\Scripts\triple bench --claude  # also one short answer from Claude (uses your plan)
```

## Check the voice with recordings

`scripts/voice_check.py` plays WAV files through the same pipeline as live listening in the Triple pane
(voice detection, early words, sites opened mid-sentence, local Whisper, wake word, stop words, follow-ups),
without a microphone, Claude or clicks. Record a few sentences, convert them to 16 kHz mono and run:

```powershell
ffmpeg -i call.m4a -ac 1 -ar 16000 -sample_fmt s16 call.wav
.\.venv\Scripts\python scripts\voice_check.py call.wav stop.wav --expect "메모장 열어줘"
```

It prints what Whisper wrote, what Claude would get, what Triple would say and which site it would open.
`scripts/mcp_check.py` does the same for the MCP server (dry run, every tool).

## Development

```powershell
.\.venv\Scripts\pip install -e ".[dev,mcp]"
.\.venv\Scripts\pytest
```

The plugin's pane has its own tests: `claude plugin test plugins/triple`.
CI (GitHub Actions) runs the tests on Windows (Python 3.10 to 3.14) and Linux (3.10 and 3.14), runs `Setup-Venv.cmd`, the MCP check, and builds
the wheel on every push and pull request.

## Release

1. Set the new version in `pyproject.toml` (and `plugins/triple/.claude-plugin/plugin.json`).
2. Merge to `main`. This publishes nothing.
3. On GitHub: Actions > Release > Run workflow, on `main`. It builds the installer, the wheel and the sdist,
   tags the commit `v<version>` and publishes a GitHub release with them attached, its notes starting
   with [the getting-started guide](docs/시작하기.md). A version that already has a release is left alone.
   (Pushing a `v*` tag by hand does the same.) Users can then install a fixed version:

```powershell
py -3 -m pip install "triple[mcp,voice,windows] @ git+https://github.com/heojaewon1211-spec/triple@v0.2.0"
```

## License

MIT
