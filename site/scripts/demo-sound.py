"""The film's sound, made from its own timetable: python3 demo-sound.py sounds.json out.wav"""
import json
import sys
import wave

import numpy as np

SR = 48000
film = json.load(open(sys.argv[1]))
N = int(film["DURATION"] * SR)
mix = np.zeros((N + SR * 3, 2))
rng = np.random.default_rng(3)


def put(at, sound, vol=1.0, pan=0.0):
    i = int(at * SR)
    if i < 0 or i >= N:
        return
    end = min(len(mix), i + len(sound))
    s = sound[: end - i] * vol
    mix[i:end, 0] += s * np.cos((pan + 1) * np.pi / 4) * 1.41
    mix[i:end, 1] += s * np.sin((pan + 1) * np.pi / 4) * 1.41


def ts(sec):
    return np.arange(int(sec * SR)) / SR


def tone(freq, sec, decay, partials=((1, 1.0), (2, 0.25), (3.98, 0.12))):
    t = ts(sec)
    s = sum(a * np.sin(2 * np.pi * freq * k * t) * np.exp(-t * decay * (0.7 + 0.5 * k)) for k, a in partials)
    return s * np.minimum(1, t / 0.003)


def noise(sec, low, high):
    """Noise between two frequencies."""
    n = int(sec * SR)
    f = np.fft.rfft(rng.standard_normal(n))
    hz = np.fft.rfftfreq(n, 1 / SR)
    f *= np.exp(-(((np.log(hz + 1) - np.log((low * high) ** 0.5)) / (np.log(high / low) / 2)) ** 2))
    s = np.fft.irfft(f, n)
    return s / (np.abs(s).max() + 1e-9)


def note(m):
    return 440 * 2 ** ((m - 69) / 12)


def play(kind, at):
    if kind == "key":
        t = ts(0.05)
        put(at, noise(0.05, 1500 + rng.uniform(0, 900), 5200) * np.exp(-t * 130), 0.11, rng.uniform(-0.3, 0.1))
        put(at, np.sin(2 * np.pi * 180 * t) * np.exp(-t * 110), 0.10)
    elif kind == "click":
        t = ts(0.06)
        put(at, noise(0.06, 2200, 6000) * np.exp(-t * 160), 0.26)
        put(at + 0.055, noise(0.06, 2800, 7000) * np.exp(-t * 200), 0.15)
    elif kind == "word":
        put(at, tone(note(79 + rng.integers(0, 3) * 2), 0.2, 26), 0.05)
    elif kind == "yes":
        put(at, tone(note(79), 0.5, 9), 0.2)
        put(at + 0.09, tone(note(84), 0.6, 8), 0.2)
    elif kind == "fly":
        t = ts(0.55)
        put(at, noise(0.55, 500, 2600) * np.sin(np.pi * t / 0.55) ** 2, 0.09)
    elif kind == "open":
        put(at, tone(note(67), 0.4, 13), 0.13)
        put(at + 0.05, tone(note(74), 0.4, 13), 0.10)
    elif kind == "pause":
        put(at, tone(note(76), 0.5, 9), 0.18)
        put(at + 0.1, tone(note(69), 0.7, 7), 0.18)
    elif kind == "go":
        put(at, tone(note(69), 0.5, 9), 0.15)
        put(at + 0.09, tone(note(76), 0.6, 8), 0.16)
    elif kind == "card":
        for i, m in enumerate((71, 78, 83)):
            put(at + i * 0.07, tone(note(m), 0.9, 6), 0.15)
    elif kind == "done":
        for i, m in enumerate((72, 76, 79, 84)):
            put(at + i * 0.06, tone(note(m), 1.0, 5), 0.12)
    elif kind == "whoosh":
        t = ts(0.8)
        put(at, noise(0.8, 250, 2200) * np.sin(np.pi * t / 0.8) ** 2, 0.2)
    elif kind == "lock":
        t = ts(0.3)
        put(at, np.sin(2 * np.pi * (70 + 60 * np.exp(-t * 40)) * t) * np.exp(-t * 16), 0.5)
        for i, m in enumerate((48, 60, 64, 67, 72, 79)):
            put(at + i * 0.025, tone(note(m), 2.4, 2.2), 0.11, (i - 2.5) / 5)


# a quiet bed: soft plucks, two bars a chord, 90 beats a minute
beat = 60 / 90
CHORDS = [(48, 64, 67, 71, 74), (45, 60, 64, 67, 71), (41, 57, 60, 64, 67), (43, 59, 62, 65, 69)]
WALK = (0, 2, 4, 1, 3, 2, 4, 3)
for k in range(int(28.4 / (beat / 2))):
    chord = CHORDS[(k // 16) % 4]
    at = k * beat / 2
    if k % 8 == 0:
        put(at, tone(note(chord[0]), 1.8, 2.4, ((1, 1.0), (2, 0.3))), 0.11)
    if k % 8 != 5:
        put(at, tone(note(chord[1:][WALK[k % 8] % 4]), 0.9, 6.5), 0.035 + 0.012 * (k % 4 == 0), 0.35 * (-1) ** k)

for at, kind in film["SOUNDS"]:
    play(kind, at)

# a small room
wet = np.zeros_like(mix)
for d, g in ((0.029, 0.20), (0.043, 0.16), (0.067, 0.12), (0.101, 0.08), (0.151, 0.05)):
    i = int(d * SR)
    wet[i:] += mix[:-i, ::-1] * g
out = (mix + wet)[:N]
fade = int(0.35 * SR)
out[-fade:] *= np.linspace(1, 0, fade)[:, None]
out = np.tanh(out * 1.5) / np.tanh(1.5)
out *= 0.8 / np.abs(out).max()
with wave.open(sys.argv[2], "wb") as w:
    w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
    w.writeframes((out * 32767).astype("<i2").tobytes())
