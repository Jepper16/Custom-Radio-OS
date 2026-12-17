"""AI-componist: schrijft en speelt steeds nieuwe muziek, op de radio zelf (geen internet, geen account).

Elk stuk krijgt een eigen toonsoort, tempo, akkoordenschema, melodie en een verzonnen titel. De
instrumenten worden ook berekend: elektrische piano, bas, drums en vinylruis (lofi) of zachte klanken
(ambient). Het is een componeerprogramma met regels voor harmonie en ritme (generatieve muziek), geen
groot neuraal muziekmodel: instrumentaal, zonder zang.

Gebruikt numpy; zonder numpy is de componist niet beschikbaar.
"""

import random
import wave

try:
    import numpy as np
except ImportError:  # pragma: no cover - op de radio is numpy er altijd
    np = None

SR = 22050          # alles wordt toch warm (laag-doorlatend) gemaakt; meer is niet nodig
STYLES = {"lofi": "Lofi", "ambient": "Ambient", "mix": "Lofi en ambient door elkaar"}
STYLE_ORDER = ["mix", "lofi", "ambient"]

CH = {"I": [0, 4, 7, 11], "ii": [2, 5, 9, 12], "iii": [4, 7, 11, 14], "IV": [5, 9, 12, 16],
      "V": [7, 11, 14, 17], "vi": [9, 12, 16, 19], "IVm": [5, 8, 12, 15]}
PROGS = [["ii", "V", "I", "I"], ["I", "vi", "ii", "V"], ["I", "iii", "IV", "IVm"], ["vi", "IV", "I", "V"],
         ["IV", "V", "iii", "vi"], ["I", "IV", "iii", "vi"]]
PENTA = [0, 2, 4, 7, 9]

# titels: 'Regen op het raam', 'Late trein naar Zwolle', 'Koffie om middernacht' ...
TITLE_A = ["Regen", "Koffie", "Neon", "Mist", "Zomerlicht", "Sneeuw", "Wolken", "Lantaarns", "Golven", "Sterren",
           "Herfstbladeren", "Fietsbellen", "Stilte", "Maanlicht", "Avondzon", "Treinen", "Kaarslicht", "Vinyl"]
TITLE_B = ["op het raam", "om middernacht", "in de stad", "boven de polder", "aan zee", "na de regen",
           "op zondag", "in de verte", "voor het slapen", "bij het station", "in de winter", "op het dak",
           "langs de gracht", "in het park", "om half acht", "zonder haast"]
TITLE_SOLO = ["Late trein naar Zwolle", "Thee en een boek", "Blauwe uur", "Langzaam wakker", "Laatste veerpont",
              "Zachte maandag", "Huis aan het water", "Lichtjes op de dijk", "Dromen in Delft", "Kamer met uitzicht"]


def available():
    return np is not None


def title(rng):
    if rng.random() < 0.2:
        return rng.choice(TITLE_SOLO)
    return f"{rng.choice(TITLE_A)} {rng.choice(TITLE_B)}"


def _midi(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


class _Bus:
    def __init__(self, n):
        self.L = np.zeros(n, dtype=np.float32)
        self.R = np.zeros(n, dtype=np.float32)

    def add(self, sig, t, gain=1.0, pan=0.0):
        i = int(t * SR)
        n = len(self.L)
        if i >= n or i < 0:
            return
        sig = sig[: n - i] * gain
        self.L[i:i + len(sig)] += sig * (1 - pan) * 0.7071
        self.R[i:i + len(sig)] += sig * (1 + pan) * 0.7071


def _t(n):
    return np.arange(n, dtype=np.float32) / SR


def _env(n, attack, decay):
    t = _t(n)
    return np.minimum(1, t / attack) * np.exp(-t / decay)


def _rhodes(m, length, decay=1.4):
    n = int(length * SR)
    t = _t(n)
    f = _midi(m)
    s = (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t) * np.exp(-t * 3)
         + 0.12 * np.sin(6 * np.pi * f * t) * np.exp(-t * 6))
    return s * _env(n, 0.004, decay) * (1 + 0.12 * np.sin(2 * np.pi * 4.8 * t))


def _pad(m, length):
    n = int(length * SR)
    t = _t(n)
    f = _midi(m)
    s = sum(np.sin(2 * np.pi * f * (1 + d) * t + p) for d, p in ((-0.003, 0), (0.0, 1.3), (0.004, 2.1)))
    a = np.minimum(1, t / (length * 0.35)) * np.minimum(1, (length - t) / (length * 0.4))
    return s / 3 * a


def _bass(m, length):
    n = int(length * SR)
    t = _t(n)
    f = _midi(m)
    return (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)) * _env(n, 0.008, length * 0.6)


def _kick():
    n = int(0.35 * SR)
    t = _t(n)
    f = 48 + 70 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def _snare(rng):
    n = int(0.22 * SR)
    t = _t(n)
    noise = rng.standard_normal(n).astype(np.float32)
    noise = noise - np.concatenate(([0], noise[:-1])) * 0.6
    return 0.55 * noise * np.exp(-t * 22) + 0.4 * np.sin(2 * np.pi * 185 * t) * np.exp(-t * 30)


def _hat(rng):
    n = int(0.05 * SR)
    noise = np.diff(rng.standard_normal(n).astype(np.float32), prepend=0)
    return noise * np.exp(-_t(n) * 90) * 0.18


def _lowpass(x, cutoff, order=2):
    """Warm maken: hoge tonen eraf (in het frequentiedomein, snel)."""
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    spec *= 1.0 / np.sqrt(1.0 + (f / cutoff) ** (2 * order))
    return np.fft.irfft(spec, n=len(x)).astype(np.float32)


def _reverb(x, mix=0.3):
    y = x.copy()
    for d, g in ((0.031, 0.5), (0.047, 0.42), (0.061, 0.36), (0.083, 0.3), (0.113, 0.22)):
        k = int(d * SR)
        y[k:] += x[:-k] * g * mix
        y[2 * k:] += x[:-2 * k] * g * g * mix
    return y


def compose(style="lofi", seed=None, seconds=150):
    """Een nieuw stuk: (stereo float32 array, info-dict)."""
    if np is None:
        raise RuntimeError("numpy ontbreekt")
    r = random.Random(seed)
    if style == "mix":
        style = r.choice(["lofi", "lofi", "ambient"])
    rng = np.random.default_rng(r.randrange(2 ** 32))
    key = r.choice(range(48, 56))
    bpm = r.choice([72, 76, 80, 84, 88]) if style == "lofi" else r.choice([56, 60, 64])
    beat = 60.0 / bpm
    bar = beat * 4
    prog = r.choice(PROGS)
    bars = max(6, int(seconds / bar))
    n = int((bars * bar + 3) * SR)
    rhythm, keys = _Bus(n), _Bus(n)
    swing = 0.58 if style == "lofi" else 0.5
    mel_prev = key + 24 + r.choice(PENTA)
    for b in range(bars):
        t0 = b * bar
        chord = [key + 12 + x for x in CH[prog[b % 4]]]
        section = "intro" if b < 2 else ("outro" if b >= bars - 2 else ("B" if (b // 8) % 2 else "A"))
        if style == "lofi":
            for h in ([0, 1.5 * beat] if r.random() < 0.6 else [0, 2.5 * beat]):
                for k, m in enumerate(chord):
                    keys.add(_rhodes(m, bar * 0.9, 1.6), t0 + h + k * 0.012 + r.uniform(0, 0.006),
                             0.16 * r.uniform(0.8, 1.0), pan=(k - 1.5) * 0.25)
        else:
            for k, m in enumerate(chord):
                keys.add(_pad(m, bar * 1.05), t0, 0.2, pan=(k - 1.5) * 0.3)
        if section == "intro" and style == "lofi":
            continue
        root = key - 12 + CH[prog[b % 4]][0]
        if section != "outro":
            pattern = [0, 2 * beat] if r.random() < 0.5 else [0, 1.5 * beat, 2.5 * beat]
            for h in pattern:
                rhythm.add(_bass(root, beat * 1.2), t0 + h, 0.42 if style == "lofi" else 0.3)
        if style == "lofi" and section in ("A", "B"):
            for e in range(8):
                pos = (e // 2) * beat + (e % 2) * beat * swing
                rhythm.add(_hat(rng), t0 + pos, r.uniform(0.25, 0.45) * (1.0 if e % 2 == 0 else 0.7), pan=0.3)
            rhythm.add(_kick(), t0, 0.9)
            rhythm.add(_kick(), t0 + 2 * beat + (beat * swing if r.random() < 0.5 else 0), 0.8)
            for s_ in (1, 3):
                rhythm.add(_snare(rng), t0 + s_ * beat + 0.01, 0.45, pan=-0.1)
        if section == "B" or (style != "lofi" and section != "intro" and b % 2 == 1):
            steps = [0, 1, 1.5, 2.5, 3] if r.random() < 0.5 else [0, 0.5, 1.5, 2, 3, 3.5]
            for st in steps:
                if r.random() < 0.18:
                    continue
                choices = [key + 24 + o + p for o in (0, 12) for p in PENTA]
                choices.sort(key=lambda m: abs(m - mel_prev) + r.uniform(0, 4))
                m = choices[0] if r.random() < 0.7 else choices[1]
                mel_prev = m
                dur = beat * r.choice([0.5, 1, 1.5])
                sig = _rhodes(m, dur + 0.6, 0.7) if style == "lofi" else _pad(m, dur * 2)
                keys.add(sig, t0 + st * beat * (swing / 0.5 if st % 1 else 1), 0.14, pan=0.15)
    L = rhythm.L + _reverb(keys.L)
    R = rhythm.R + _reverb(keys.R)
    cut = 4200 if style == "lofi" else 3800
    L, R = _lowpass(L, cut), _lowpass(R, cut)
    if style == "lofi":
        crackle = np.zeros(n, dtype=np.float32)
        idx = rng.integers(0, n, size=int(n / SR * 6))
        crackle[idx] = rng.uniform(-0.3, 0.3, size=len(idx))
        hiss = rng.standard_normal(n).astype(np.float32) * 0.002
        L += crackle * 0.08 + hiss
        R += crackle * 0.08 + hiss
    f = int(3 * SR)
    fade = np.ones(n, dtype=np.float32)
    fade[-f:] = np.linspace(1, 0, f, dtype=np.float32)
    L, R = L * fade, R * fade
    peak = max(float(np.abs(L).max()), float(np.abs(R).max()), 1e-9)
    L, R = np.tanh(L / peak * 1.2) * 0.85, np.tanh(R / peak * 1.2) * 0.85
    info = {"title": title(r), "style": style, "bpm": bpm, "seconds": round(n / SR)}
    return np.stack([L, R], axis=1), info


def write(path, seed=None, style="lofi", seconds=150):
    """Een nieuw stuk maken en als wav bewaren. Geeft de info terug (titel, stijl, tempo, lengte)."""
    audio, info = compose(style, seed, seconds)
    data = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data)
    return dict(info, path=path)
