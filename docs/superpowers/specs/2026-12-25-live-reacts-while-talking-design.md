# 1.5.6: the live talk reacts and moves while you are still speaking

The user (2026-12-25): analyse the live talk of Skydive and of Freefall and make Triple's as much the same as possible:
how it reacts live and moves at once. Starts at 15:00 KST, together with their five steps (early safe actions, spoken click,
prewarmed worker, screen watch on the PC, fewer calls to Claude). No release unless they say so.

## What they do

Skydive: from press and hands-on articles found by search; openai.com could not be opened here, so this is second hand.

- Voice as audio and the desktop as live video go to one model; it often starts step one while the rest is being said.
- Speaking interrupts it and changes the direction mid-task; typing works too. Moving the mouse takes control. Esc Esc ends it.
- It stops for review before sending messages or deleting for good.
- OpenAI's voice model (GPT-Live) listens and speaks at once, says "mhm" or stays quiet, and hands slow work to another
  model while the talk goes on. That Skydive uses exactly this model is not confirmed.

Freefall (read from its source, MIT, commit 3e3ff81: src/freefall/live/agent.py, audio/early.py, server/session.py):

- One realtime model hears the user and gets frames: 1 a second while the user speaks or it acts, one per 3 s when idle, more
  for 2 s after an action, and only when the picture changed. A new voice wakes the frame sender at once.
- The prompt: "Act with tools as soon as the request is clear, even mid-sentence; harmless steps need no permission."
- Talking over it: running tool calls stop before their next line and answer "stopped: the user started talking over you";
  the voice still playing is dropped. A whole utterance that is only "stop" stops everything, and late tool calls are
  refused until the user speaks again. The same call id never runs twice.
- Long work goes to a planner ("delegate") while the talk goes on; a note comes when it ends.
- Speech to text starts after 250 ms of quiet, before the recording is closed; a sound after it throws the text away.
- The model is made ready while the user is still speaking.

## Triple now, and what is missing

| | They | Triple 1.5.5 |
|---|---|---|
| Acts mid-sentence | yes | only opens registered sites and programs, from the mic loop |
| New words while it works | change the running work | in the app's live talk not while it acts (`App._heard`: `not self._acting`) |
| Talk goes on while it works | yes | only in `triple voice` (duplex.Conductor), not in the app |
| Sees changes by itself | frames | only after its own actions, or when asked |
| Words so far | streamed audio | Whisper again every 0.8 s (0.45 s on a GPU) |

A realtime speech model needs an API key; the user wants only the Claude login. So the reflexes have to be on the PC and
Claude has to be prepared early. How near this comes is to be measured, not promised.

## To build on top of the five steps

1. All of it in the APP's live talk first, then in `triple voice`; one shared piece of code, not two.
2. Talked over while it acts: the hands stop before the next step at once, the voice is dropped, and the new words go into the
   same talk as a correction ("아니 그거 말고 ..." continues from where it is). "멈춰" alone ends everything, and tool
   calls that come late are refused until the next words. Noise or its own voice must not stop it: only recognised words do.
3. The hands' stop must come from the words so far, not from the end of the sentence.
4. Short sounds of attention ("네", "음") only when the answer is not there within about 0.7 s, never over the user.
5. The user's mouse still takes over at once, as now.
6. Moving first, then speaking: the first safe step starts before the spoken sentence.

## Measured before and after (same sentences, same PC)

From the end of the sentence, and from the word that makes it clear, to: the first movement, the first sound, the stop after
"멈춰", the change after "아니 ...". Wrong early actions out of at least 100 sentences, among them "하지 마", "말고", names inside
other words, and noise: none may press, type, send or delete.

## The user's own example (the main acceptance test)

"크롬 들어가서 이메일에 들어간 후 ...": Chrome opens as soon as "크롬 들어가서" is heard, the mail opens as soon as "이메일에 들어가" is
heard, both while the user is still speaking; the rest of the sentence goes on from there.

- A sentence is done piece by piece as its pieces become clear, in order, not only its first piece. A piece waits until the
  one before it is done (the mail opens in the Chrome that has just come up, not in the window before).
- "들어가서 / 들어간 후 / 들어가고 / 들어가" mean open, like "열고 / 켜고" (triple/reflex.py `_JOIN` and `_ENDS` do not know them yet).
- "이메일 / 메일" is the user's own: a registered site, else a remembered fact ("메일은 지메일을 쓴다"), else a button or tab of that
  name in the window in front; not known: Claude, which asks once and remembers. Never a guess.
- What was done already is told to Claude with the rest, so nothing is done twice.
- "크롬 들어가지 말고", "크롬 들어가면 안 돼", "크롬 들어가서 뭐 하는 거야?" open nothing, or what was opened is taken back.
- Reading and opening go ahead; writing or sending the mail waits for the whole sentence, and sending for the card.
- Measured: from the end of each piece to its window, on a PC with and without a GPU.

## As general as possible (the user, 2026-12-25); playing games is taken as out of scope

- No list of apps or sites decides what works: names come from what is there (Start menu, open windows, the buttons, fields,
  tabs and links of the window in front, registered sites, learned tasks). The user's e-mail example is only one case.
- One rule for verbs and endings ("들어가서", "켜고", "누른 다음에", "가 가지고"), not whole sentences written down one by one.
- Where a window gives no names (a drawn page, a remote desktop), the words read from the screen on this PC are used, only
  shown until the sentence is over; what is still unknown goes to Claude as before.
- Tested on kinds, not on favourites: a browser page, a classic Windows program, a modern Windows app, an Electron app, File
  Explorer, an Office program; with sentences not used while building it.

## The user's five steps (their text, shortened; in this order, tests with each, no release)

1. Safe actions from the words so far (`on_partial_text`): what is done without Claude and can be taken back (open an app, folder,
   window; switch windows; scroll; open a search). Never typing, a click that changes something, sending, deleting, paying,
   buying, transferring. When the final sentence differs: take back what was done early, then do the final sentence.
2. Spoken click: when speech starts, read the names in the front window (buttons, fields, tabs, menu items) within a time budget
   into a cache; over budget: skipped for that request. A name heard exactly (only spaces and particles ignored): a frame in the
   overlay and the mouse over it. Name + verb (눌러, 클릭, 열어, 선택; for a field "에 ~ 써/입력"): done after a short wait (300 ms) in which
   "말고, 마, 아니, 하지, 취소" cancels it. Never early: what safety.py calls risky, two of one name (both only shown), preview
   and guide mode (only shown). A button pressed early is not pressed again for the rest of the sentence.
3. Look and think ahead: when speech starts, a screenshot and the names; when enough words are there (a setting) the worker gets
   "준비만: 아직 행동하지 말고 화면을 보고 계획만 세워". While it prepares only screenshot, zoom, list_elements work. At the end the final
   sentence goes into the same running turn; when it differs: "앞의 준비는 무시하고 이 문장대로".
4. The PC watches the screen (low resolution); only at a change that matters (another window, loading over, a popup) a new
   screenshot goes to the worker. No change: nothing is sent. Interval and sensitivity are settings. No more calls to Claude.
5. Fewer calls to Claude: what went to Claude is logged; the settings window shows repeated short requests that could be done at
   once and adds them with one press.

Common: config.toml early_actions, spoken_click, spoken_click_confirm_ms, prewarm_worker, screen_watch, also in the settings window.
[지연] line: "먼저 동작 Xs", "말중 클릭 Xs", "준비 시작 Xs". Tests: "로그인 눌러줘" (clicked at the verb), "로그인 누르지 마" / "저장 말고 취소 눌러"
(save not pressed), two "확인" (no click), "보내기 눌러" (the card), preview (no click), "메일 보내지 마" (nothing sent), names over
budget (as before), the preparing worker tries to click (blocked).

## Step 3 as built (2026-12-25)

The names on the screen are read when speech begins ("준비 시작"). The message to Claude ("준비만") is not sent: measured with the real
Claude on the pretend desktop, eight runs each, four tasks: 3.34 s and 3.49 s without it, 3.79 s with a head start of 2.5 s,
3.36 s with Claude completely ready. It costs one turn of the plan per sentence and saves nothing, so there is no `prewarm_worker`.
