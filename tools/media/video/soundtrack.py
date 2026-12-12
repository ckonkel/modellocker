"""Synthesise the video's soundtrack: a 120 bpm music bed plus sound effects placed on the frames in timeline.json.
Everything is generated here, so there is no third-party audio to license. Usage: python soundtrack.py out.wav"""
import json, sys, wave
from pathlib import Path
import numpy as np

T = json.loads((Path(__file__).parent / "timeline.json").read_text())
SR, FPS = 44100, T["fps"]
DUR = T["total"] / FPS
N = int(SR * DUR)
BEAT = 60 / T["bpm"]
rng = np.random.default_rng(7)


def sec(frame): return frame / FPS
def n_(d): return int(SR * d)
def dec(n, tau): return np.exp(-np.arange(n) / SR / tau)
def noise(d): return rng.standard_normal(n_(d))


def filt(x, lo=None, hi=None):
    """Gentle FFT band filter: highpass at lo, lowpass at hi (4th-order-ish slopes)."""
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR) + 1e-9
    if hi: X *= 1 / (1 + (f / hi) ** 4)
    if lo: X *= (f / lo) ** 4 / (1 + (f / lo) ** 4)
    return np.fft.irfft(X, len(x))


def sweep(f0, f1, d, tau):
    n = n_(d); fr = f0 * (f1 / f0) ** (np.arange(n) / n)
    return np.sin(2 * np.pi * np.cumsum(fr) / SR) * dec(n, tau)


def midi(m): return 440 * 2 ** ((m - 69) / 12)


# ---------- sound effects ----------
def whoosh(d=0.47, soft=False):
    n = n_(d); x = noise(d); out = np.zeros(n); k = 14
    for i in range(k):
        a, b = i * n // k, (i + 1) * n // k
        fc = 300 + 5200 * (i / k) ** 1.4 if i < k * .6 else 5500 - 3800 * ((i - k * .6) / (k * .4))
        out[a:b] = filt(x, fc / 2, fc * 2)[a:b]
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 2
    return out * env * (0.25 if soft else 0.45)


def mix(*xs):
    out = np.zeros(max(len(x) for x in xs))
    for x in xs: out[: len(x)] += x
    return out


def pop():
    return mix(sweep(950, 230, 0.13, 0.045) * 0.7, filt(noise(0.01), 2000) * dec(n_(0.01), 0.002) * 0.3)


def wink():
    return mix(sweep(700, 1500, 0.09, 0.035) * 0.55, np.sin(2 * np.pi * 2600 * np.arange(n_(0.04)) / SR) * dec(n_(0.04), 0.008) * 0.25)


def tick(): return np.sin(2 * np.pi * 1900 * np.arange(n_(0.05)) / SR) * dec(n_(0.05), 0.01) * 0.35


def click():
    x = filt(noise(0.03), 1500, 9000) * dec(n_(0.03), 0.004)
    return x * 0.6 + sweep(1400, 900, 0.03, 0.006) * 0.3


def thud():
    body = sweep(150, 48, 0.4, 0.13)
    return body * 0.9 + filt(noise(0.4), None, 1100) * dec(n_(0.4), 0.025) * 0.35


def stamp():
    x = thud() * 1.1
    knock = filt(noise(0.4), 500, 2500) * dec(n_(0.4), 0.04) * 0.45
    return np.tanh((x + knock) * 1.4) * 0.85


def sparkle(d=0.5):
    out = np.zeros(n_(d))
    for i in range(9):
        st = n_(i * 0.04 + rng.uniform(0, 0.02)); f = rng.uniform(2600, 6200); n = n_(0.12)
        s = np.sin(2 * np.pi * f * np.arange(n) / SR) * dec(n, 0.03) * (1 - i / 11)
        out[st:st + n] += s[: len(out) - st]
    return out * 0.13


def chime():
    out = np.zeros(n_(1.3))
    for i, m in enumerate((81, 88, 93)):           # A5 E6 A6
        st = n_(i * 0.07); n = n_(1.1); t = np.arange(n) / SR; f = midi(m)
        s = (np.sin(2 * np.pi * f * t) + .25 * np.sin(2 * np.pi * 2 * f * t) + .1 * np.sin(2 * np.pi * 3 * f * t)) * dec(n, 0.35)
        out[st:st + n] += s * 0.22
    return out


def buzz():
    n = n_(0.26); t = np.arange(n) / SR
    sq = np.sign(np.sin(2 * np.pi * 98 * t)) * ((t < .1) | (t > .14))
    return filt(sq, None, 1400) * dec(n, 0.12) * 0.3


def riser(d=1.0):
    n = n_(d); out = np.zeros(n); x = noise(d); k = 16
    for i in range(k):
        a, b = i * n // k, (i + 1) * n // k
        fc = 400 * 12 ** (i / k); out[a:b] = filt(x, fc / 1.6, fc * 1.6)[a:b]
    tone = sweep(220, 1300, d, 99) * 0.25
    env = np.linspace(0, 1, n) ** 2.2; env[-n_(0.03):] *= np.linspace(1, 0, n_(0.03))
    return (out * 0.5 + tone) * env * 0.5


def key():
    n = n_(0.02)
    return filt(noise(0.02), 2500, 9000) * dec(n, 0.003) * rng.uniform(0.12, 0.22)


def lock():
    """a padlock snapping shut: a bright latch click, then the body's lower clunk"""
    latch = mix(filt(noise(0.04), 2500, 9000) * dec(n_(0.04), 0.005) * 0.8,
                np.sin(2 * np.pi * 3300 * np.arange(n_(0.08)) / SR) * dec(n_(0.08), 0.015) * 0.35)
    out = np.zeros(n_(0.35)); out[: len(latch)] += latch
    clunk = mix(sweep(420, 180, 0.12, 0.03) * 0.6, filt(noise(0.12), 300, 1800) * dec(n_(0.12), 0.02) * 0.5)
    a = n_(0.055); out[a:a + len(clunk)] += clunk
    return np.tanh(out * 1.6) * 0.8


SFX = {"lock": lock, "whoosh": whoosh, "whoosh_soft": lambda: whoosh(soft=True), "pop": pop, "tick": tick, "click": click,
       "thud": thud, "stamp": stamp, "sparkle": sparkle, "chime": chime, "buzz": buzz, "riser": riser, "wink": wink}

# ---------- music ----------
L, R = np.zeros(N + SR), np.zeros(N + SR)
fx = np.zeros(N + SR)


def put(buf, sig, t0, g=1.0):
    a = n_(t0); buf[a:a + len(sig)] += sig[: max(0, len(buf) - a)] * g


def tone(f, d, harm, tau=None, att=0.005, detune=0.0):
    n = n_(d); t = np.arange(n) / SR; s = np.zeros(n)
    for k, a in enumerate(harm, 1):
        s += a * np.sin(2 * np.pi * f * k * (1 + detune) * t + 0.3 * np.sin(2 * np.pi * 5 * t) * (k == 1) * 0.02)
    env = np.minimum(1, t / att) if att else 1
    if tau: env = env * dec(n, tau)
    return s * env


CHORDS = [(45, (57, 60, 64, 67)), (41, (53, 57, 60, 64)), (48, (55, 60, 64, 67)), (43, (55, 59, 62, 67))]
s_hook, s_lib, s_fit, s_end = (sec(T["scenes"][k]) for k in ("hook", "lib", "fit", "end"))
PAD = (1, .45, .22, .12, .06)

# pad: one chord per 4 s, swelling in, then a held final chord
t = 0.0; i = 0
while t < s_end:
    root, notes = CHORDS[3] if t + 8 * BEAT >= s_end - 0.01 else CHORDS[i % 4]   # end the run on G, so the close resolves to Am
    d = min(4 * 2 * BEAT, s_end - t) + 0.6
    n = n_(d); env = np.minimum(1, np.arange(n) / SR / 0.35) * np.minimum(1, (n - np.arange(n)) / SR / 0.5)
    for m in notes:
        put(L, tone(midi(m), d, PAD, detune=-0.0015) * env, t, 0.05)
        put(R, tone(midi(m), d, PAD, detune=+0.0015) * env, t, 0.05)
    t += 8 * BEAT; i += 1
for m in (45, 57, 60, 64, 67, 71):                     # Am9 to close
    s = tone(midi(m), DUR - s_end + 0.6, PAD, tau=1.6, att=0.02)
    put(L, s, s_end, 0.06); put(R, s, s_end, 0.06)
put(L, chime() * 0.8, s_end + 0.15); put(R, chime() * 0.8, s_end + 0.15)
swell = np.minimum(1, np.arange(len(L)) / SR / 1.4); L *= swell; R *= swell

# arpeggio (8ths) from the hook, bass + drums from the library scene, claps from the fit scene
step = BEAT / 2; t = s_hook; j = 0
while t < s_end - 0.01:
    root, notes = CHORDS[3] if t >= s_end - 8 * BEAT else CHORDS[int(t // (8 * BEAT)) % 4]
    m = notes[[0, 1, 2, 3, 2, 1, 2, 3][j % 8]] + 12
    s = tone(midi(m), 0.3, (1, 0, .11, 0, .04), tau=0.12)
    put(L if j % 2 else R, s, t, 0.07); put(R if j % 2 else L, s, t, 0.03)
    t += step; j += 1
kicks = []
t = s_lib
while t < s_end - 0.01:
    root, _ = CHORDS[int(t // (8 * BEAT)) % 4]
    b = np.tanh(tone(midi(root - 12), 0.45, (1, .5, .2), tau=0.22) * 1.6)
    put(L, b, t, 0.14); put(R, b, t, 0.14)
    k = sweep(155, 44, 0.38, 0.14); put(L, k, t, 0.42); put(R, k, t, 0.42); kicks.append(t)
    beat_no = round((t - s_lib) / BEAT)
    if t >= s_fit and beat_no % 2 == 1:
        c = np.zeros(n_(0.2))
        for o in (0, 0.012, 0.024): c[n_(o):] += (filt(noise(0.2), 900, 4000) * dec(n_(0.2), 0.05))[: n_(0.2) - n_(o)]
        put(L, c, t, 0.06); put(R, c, t, 0.06)
    t += BEAT
t = s_hook + BEAT / 2
while t < s_end - 0.01:
    h = filt(noise(0.05), 7000) * dec(n_(0.05), 0.015)
    g = 0.05 if t >= s_lib else 0.025
    put(L, h, t, g * 1.2); put(R, h, t, g * 0.8)
    t += BEAT
# into the end: a snare roll over the last bar, then one big downbeat, and the arp keeps ringing over the close
t = s_end - 4 * BEAT; k = 0
while t < s_end - 0.01:
    g = 0.03 + 0.09 * (t - (s_end - 4 * BEAT)) / (4 * BEAT)
    sn = filt(noise(0.12), 1200, 6000) * dec(n_(0.12), 0.04)
    put(L, sn, t, g); put(R, sn, t, g)
    t += BEAT / 4 if t >= s_end - 2 * BEAT else BEAT / 2; k += 1
boom = sweep(110, 32, 1.4, 0.5); put(L, boom, s_end, 0.5); put(R, boom, s_end, 0.5)
crash = filt(noise(2.4), 3500) * dec(n_(2.4), 0.7); put(L, crash, s_end, 0.09); put(R, crash[::-1][::-1] * 0.9, s_end + 0.004, 0.09)
b = np.tanh(tone(midi(33), 2.0, (1, .5, .2), tau=0.8) * 1.4); put(L, b, s_end, 0.13); put(R, b, s_end, 0.13)
t = s_end; j = 0
while t < s_end + 8 * BEAT:
    m = (57, 60, 64, 67, 71, 67, 64, 60)[j % 8] + 12
    g = 0.06 * (1 - (t - s_end) / (8 * BEAT))
    s = tone(midi(m), 0.4, (1, 0, .11, 0, .04), tau=0.18)
    put(L if j % 2 else R, s, t, g); put(R if j % 2 else L, s, t, g * 0.4)
    t += BEAT / 2; j += 1

# sidechain: duck the bed under each kick
duck = np.ones(len(L))
for k in kicks:
    a = n_(k); n = n_(BEAT); duck[a:a + n] = np.minimum(duck[a:a + n], 1 - 0.5 * dec(n, 0.09)[: len(duck) - a])
L *= duck; R *= duck

# ---------- effects on their frames ----------
for frame, name, g in T["sfx"]:
    put(fx, SFX[name](), sec(frame), g)
a, b = T.get("typing", [0, 0])
for fr in range(a, b, 2):
    put(fx, key(), sec(fr) + rng.uniform(0, 0.012))

L = L[:N] + fx[:N]; R = R[:N] + fx[:N]
fade = np.ones(N); fade[-n_(1.2):] = np.linspace(1, 0, n_(1.2)) ** 1.5
L *= fade; R *= fade
peak = max(np.abs(L).max(), np.abs(R).max())
L, R = (np.tanh(1.3 * x / peak) / np.tanh(1.3) * 0.89 for x in (L, R))
pcm = (np.stack([L, R], 1) * 32767).astype("<i2")
with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
print(f"wrote {sys.argv[1]}: {DUR:.1f}s, {len(T['sfx'])} effects")
