"""Synthetic club tracks that are hard for key detection, with a known key.

Unlike automix/synth.py (steady tonic drone, clean chords), these have what fools a key detector on
real tracks: distorted or FM basslines full of overtones, a kick tuned to some other note, a snare
with a pitch, almost no chords, an off-key horn hit, noise, and tuning up to 35 cents off.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfilt

SR = 44100
STYLES = ("jumpup", "roller", "neuro", "house", "techno")
_BPM = dict(jumpup=174, roller=174, neuro=172, house=124, techno=132)
_TONIC_SHARE = dict(jumpup=0.62, roller=0.55, neuro=0.6, house=0.5, techno=0.7)
_DRIVE = dict(jumpup=6, roller=1.2, neuro=9, house=1.5, techno=3)
_BASS_LEVEL = dict(jumpup=0.7, roller=0.4, neuro=0.6, house=0.4, techno=0.35)
_BASS_LENGTH = dict(jumpup=3, roller=7, neuro=4, house=2, techno=2)  # 16th notes
_CHORD_LEVEL = dict(jumpup=0.05, roller=0.12, neuro=0.03, house=0.16, techno=0.04)
_NOISE_LEVEL = dict(jumpup=0.02, roller=0.015, neuro=0.04, house=0.01, techno=0.03)


def _fade(n: int, attack: float = 0.004, release: float = 0.02) -> np.ndarray:
    e = np.ones(n)
    a, r = min(int(attack * SR), n // 3), min(int(release * SR), n // 3)
    e[:a] = np.linspace(0, 1, a)
    e[-r:] = np.linspace(1, 0, r)
    return e


def _sines(freq: float, t: np.ndarray, harmonics: int, slope: float = 1.0) -> np.ndarray:
    return sum(np.sin(2 * np.pi * freq * h * t) / h**slope for h in range(1, harmonics))


def key_track(style: str, pc: int, minor: bool, seed: int, bars: int = 24) -> np.ndarray:
    """Mono float32 track in the key with tonic ``pc`` (0 = C)."""
    g = np.random.default_rng(seed * 1000 + pc * 2 + int(minor))
    step = 60 / (_BPM[style] + g.uniform(-2, 2)) / 4
    n = int((bars * 16 * step + 0.5) * SR)
    out = np.zeros(n)
    tuning = 2 ** (g.uniform(-35, 35) / 1200)
    four = style in ("house", "techno")
    scale = [0, 2, 3, 5, 7, 8, 10] if minor else [0, 2, 4, 5, 7, 9, 11]

    def freq(semitones: int, octave: int) -> float:
        return 32.703 * 2 ** (octave - 1 + (pc + semitones) / 12) * tuning

    def add(sig: np.ndarray, at_step: float, gain: float) -> None:
        i = int(at_step * step * SR)
        if i < n:
            out[i : i + len(sig)] += sig[: n - i] * gain

    t = np.arange(int(0.28 * SR)) / SR
    kick = np.sin(2 * np.pi * np.cumsum(g.uniform(42, 58) + 130 * np.exp(-t / 0.025)) / SR) * np.exp(-t / 0.09)
    t = np.arange(int(0.2 * SR)) / SR
    snare_hz = g.uniform(170, 240)
    snare = 0.5 * g.standard_normal(len(t)) * np.exp(-t / 0.05) + 0.6 * np.sin(2 * np.pi * snare_hz * t) * np.exp(-t / 0.06)
    t = np.arange(int(0.04 * SR)) / SR
    hat = np.diff(g.standard_normal(len(t)), prepend=0) * np.exp(-t / 0.012)

    # A two-bar riff: mostly the tonic, the rest from the scale (plus the flat second of jump up and neuro).
    others = [scale[2], 7, 10 if minor else 9, scale[3], 8 if minor else 11]
    if minor and style in ("jumpup", "neuro"):
        others.append(1)
    count = (6 if style == "house" else 8) * (1 if style == "roller" else 2)
    free = [p for p in range(32) if not (four and p % 4 == 0)]
    riff = sorted(int(p) for p in g.choice(free, size=count, replace=False))
    notes = [0 if g.random() < _TONIC_SHARE[style] else int(g.choice(others)) for _ in riff]
    notes[0] = 0
    octave = (2 if freq(0, 2) < 85 else 1) if style == "house" else (1 if freq(0, 1) > 41 else 2)

    chords = [0, 0, scale[5], scale[3]] if g.random() < 0.5 else [0, 0, 0, scale[6]]
    band = butter(2, [600, 6000], btype="band", fs=SR, output="sos")
    out += sosfilt(band, g.standard_normal(n)) * _NOISE_LEVEL[style]
    horn_hz = 261.6 * 2 ** (int(g.integers(0, 12)) / 12)
    for b in range(bars):
        for s in (0, 4, 8, 12) if four else (0, 10):
            add(kick, b * 16 + s, 0.9)
        for s in (4, 12):
            add(snare, b * 16 + s, 0.55)
        for s in range(2, 16, 4) if four else range(0, 16, 2):
            add(hat, b * 16 + s, 0.12)
        if b < 4 or b >= bars - 3:
            continue
        if b % 4 == 3:
            t = np.arange(int(3 * step * SR)) / SR
            add(_sines(horn_hz, t, 7) * _fade(len(t)), b * 16 + 8, 0.1)
        i = scale.index(chords[(b // 2) % 4])
        triad = [scale[(i + k) % 7] + 12 * ((i + k) // 7) for k in (0, 2, 4)]
        t = np.arange(int((14 if style == "roller" else 2) * step * SR)) / SR
        chord = sum(_sines(freq(d, 4), t, 4, 1.5) for d in triad) * _fade(len(t), 0.01, 0.05)
        for s in (0,) if style == "roller" else (3, 7, 11):
            add(chord, b * 16 + s, _CHORD_LEVEL[style])
    for b in range(4, bars - 3, 2):
        for k, (pos, note) in enumerate(zip(riff, notes)):
            gap = (riff[k + 1] if k + 1 < len(riff) else 32) - pos
            t = np.arange(int(min(gap, _BASS_LENGTH[style]) * step * 0.95 * SR)) / SR
            f = freq(note, octave)
            if style == "jumpup":  # FM growl, some notes with a pitch drop
                bend = 1 + 0.35 * np.exp(-t / 0.018) * (g.random() < 0.4)
                ph = 2 * np.pi * np.cumsum(f * bend) / SR
                x = np.sin(ph + 2.5 * np.sin(ph * int(g.integers(1, 4))) * (0.5 + 0.5 * np.sin(np.pi * t / step))) + 0.6 * np.sin(ph)
            elif style == "neuro":  # detuned reese plus sub
                x = _sines(f * 0.996, t, 14) + _sines(f * 1.004, t, 14) + 0.8 * np.sin(2 * np.pi * f * t)
            else:
                x = _sines(f, t, 6, 1.7) if style == "roller" else _sines(f, t, 8)
            add(np.tanh(_DRIVE[style] * x * 0.5) * _fade(len(t)), b * 16 + pos, _BASS_LEVEL[style])
    out = np.tanh(1.3 * out / np.percentile(np.abs(out), 99.5))
    return (out / np.abs(out).max() * 0.89).astype(np.float32)
