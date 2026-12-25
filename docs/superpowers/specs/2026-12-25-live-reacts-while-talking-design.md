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
