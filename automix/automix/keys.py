"""Musical key detection and Camelot wheel helpers.

``detect_key`` combines three views of a track, because each one fails on its own:

- chroma of the harmonic part against the Krumhansl-Kessler key profiles (good on melodic tracks,
  wrong when a distorted bass fills the spectrum with its own overtones);
- the same on a drum-suppressed, per-frame normalised spectrum (every moment counts the same, so a
  few loud stabs do not decide);
- the note the bass plays most often below 150 Hz (club basslines sit on the tonic), with the
  constant part of each pitch removed, so a kick drum tuned to some other note does not win.

The Camelot mapping and compatibility rules mirror src/camelot.ts in the
soundcloud-dj-plugin repository.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

PITCHES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Krumhansl-Kessler key profiles.
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

# pitch class -> Camelot number
CAMELOT_MAJOR = {0: 8, 7: 9, 2: 10, 9: 11, 4: 12, 11: 1, 6: 2, 1: 3, 8: 4, 3: 5, 10: 6, 5: 7}
CAMELOT_MINOR = {9: 8, 4: 9, 11: 10, 6: 11, 1: 12, 8: 1, 3: 2, 10: 3, 5: 4, 0: 5, 7: 6, 2: 7}


def estimate_key(chroma_mean: np.ndarray) -> tuple[str, str, float]:
    """Return (key name, Camelot code, confidence 0..1) from a 12-bin mean chroma."""
    c = np.asarray(chroma_mean, dtype=float)
    if c.shape != (12,) or not np.any(c):
        return ("unknown", "", 0.0)
    scores = []
    for pc in range(12):
        for minor, prof in ((False, MAJOR_PROFILE), (True, MINOR_PROFILE)):
            r = np.corrcoef(c, np.roll(prof, pc))[0, 1]
            scores.append((r, pc, minor))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    r, pc, minor = best
    name = f"{PITCHES[pc]} {'minor' if minor else 'major'}"
    code = f"{(CAMELOT_MINOR if minor else CAMELOT_MAJOR)[pc]}{'A' if minor else 'B'}"
    confidence = float(np.clip((r - second[0]) * 5 + max(r, 0) * 0.5, 0, 1))
    return (name, code, confidence)


# How well a bass note (semitones above the tonic) fits a key: the tonic dominates, scale tones help
# a little, notes outside the scale count against the key.
BASS_FIT_MAJOR = np.array([1, -0.1, 0.2, -0.1, 0.3, 0.25, -0.1, 0.35, -0.1, 0.25, 0.1, 0.1])
BASS_FIT_MINOR = np.array([1, 0.25, 0.1, 0.35, -0.1, 0.2, -0.1, 0.35, 0.2, -0.1, 0.3, 0])
# Weights tuned on synthetic tracks only (see tests/test_keys.py); neighbouring values score the same.
W_CHROMA, W_CHROMA_EVEN, W_BASS, W_BASS_RAW, W_THIRD, MINOR_PRIOR = 0.25, 0.25, 1.25, 0.25, 0.2, 0.1
_KEY_SR = 11025
_BPO = 36  # three bins per semitone, so a track that is off concert pitch still folds correctly


@dataclass
class KeyEstimate:
    name: str = "unknown"  # "F minor"
    camelot: str = ""  # "4A"
    confidence: float = 0.0  # 0..1: about the share of synthetic test tracks this certain that were right
    alternative: str = ""  # Camelot code of the runner-up
    bass_root: str = ""  # most common bass note, "" when there is no bass


def _key_name(minor: int, pc: int) -> tuple[str, str]:
    return (f"{PITCHES[pc]} {'minor' if minor else 'major'}",
            f"{(CAMELOT_MINOR if minor else CAMELOT_MAJOR)[pc]}{'A' if minor else 'B'}")


def _tuning_offset(level: np.ndarray) -> int:
    """Which of the three bins per semitone the notes sit on: -1, 0 or +1 (level starts on a C)."""
    e = np.log1p(level / (level.max() + 1e-12) * 20)
    o = int(np.argmax([e[i::3].sum() for i in range(3)]))
    return o - 3 if o == 2 else o


def _pitch_classes(bins: np.ndarray, offset: int) -> np.ndarray:
    return np.floor((bins - offset) / 3 + 0.5).astype(int) % 12


def _profile_scores(chroma: np.ndarray) -> np.ndarray:
    """(2, 12) correlations with the major and minor profile on each tonic."""
    if chroma.std() < 1e-12:
        return np.zeros((2, 12))
    return np.array([[np.corrcoef(chroma, np.roll(p, k))[0, 1] for k in range(12)] for p in (MAJOR_PROFILE, MINOR_PROFILE)])


def _bass_scores(hist: np.ndarray) -> np.ndarray:
    return np.array([[(np.roll(f, k) * hist).sum() for k in range(12)] for f in (BASS_FIT_MAJOR, BASS_FIT_MINOR)])


def _bass_histogram(level: np.ndarray, offset: int) -> np.ndarray:
    """Share of the bass-playing frames in which each pitch class is the strongest low note."""
    top = level.max(axis=0)
    playing = top > 0.3 * np.percentile(top, 95)
    pc = _pitch_classes(level.argmax(axis=0), offset)
    hist = np.bincount(pc, weights=playing.astype(float), minlength=12)
    return hist / max(hist.sum(), 1e-12)


def detect_key(y: np.ndarray, sr: int) -> KeyEstimate:
    """Key of a mono signal, with a confidence and the runner-up."""
    import librosa
    from scipy.ndimage import median_filter

    if len(y) < sr or not np.any(np.abs(y) > 1e-5):
        return KeyEstimate()
    x = librosa.resample(np.asarray(y, dtype=np.float32), orig_sr=sr, target_sr=_KEY_SR)
    c1 = float(librosa.note_to_hz("C1"))
    spec = np.abs(librosa.cqt(x, sr=_KEY_SR, hop_length=256, fmin=c1, n_bins=234, bins_per_octave=_BPO))
    tune = _tuning_offset(np.log1p(spec / (np.percentile(spec, 99) + 1e-12) * 20).mean(axis=1))

    # Bass note per frame below 150 Hz; overtones an octave and a twelfth up vote for their fundamental.
    n = 78
    low = spec[:n] + 0.5 * spec[36 : 36 + n] + 0.33 * spec[57 : 57 + n]
    moving = np.maximum(low - np.percentile(low, 25, axis=1, keepdims=True), 0)
    if (moving**2).sum() < 0.1 * (low**2).sum():
        moving = low  # one held bass note: there is nothing but the constant part
    bass, bass_raw = _bass_histogram(moving, tune), _bass_histogram(low, tune)

    # Drum-suppressed spectrum from ~92 Hz up: long in time, narrow in pitch.
    first = 54
    tonal = median_filter(spec[first:], size=(1, 17))
    tonal = np.maximum(tonal - median_filter(tonal, size=(13, 1)), 0)
    level = tonal.sum(axis=0)
    weight = np.clip(np.sqrt(level / (np.percentile(level, 95) + 1e-12)), 0, 1)
    even = (tonal / (tonal.max(axis=0, keepdims=True) + 1e-12) * weight).mean(axis=1)
    chroma_even = np.bincount(_pitch_classes(first + np.arange(len(even)), tune), weights=even, minlength=12)

    # Classic chroma from C2 up of the harmonic part, loud passages first.
    harm = librosa.effects.harmonic(x, n_fft=2048, hop_length=512)
    hspec = np.abs(librosa.cqt(harm, sr=_KEY_SR, hop_length=512, fmin=2 * c1, n_bins=198, bins_per_octave=_BPO))
    energy = (hspec**2).sum(axis=0)
    mean = (hspec * energy).sum(axis=1) / (energy.sum() + 1e-12)
    pcs = _pitch_classes(np.arange(len(mean)), _tuning_offset(mean))
    chroma = np.bincount(pcs, weights=mean, minlength=12)
    upper = np.bincount(pcs[36:], weights=mean[36:], minlength=12)  # C3 up: the chords, for major or minor
    upper = upper / (upper.max() + 1e-12)

    s = (W_CHROMA * _profile_scores(chroma) + W_CHROMA_EVEN * _profile_scores(chroma_even)
         + W_BASS * _bass_scores(bass) + W_BASS_RAW * _bass_scores(bass_raw))
    third = W_THIRD * (np.roll(upper, -4) - np.roll(upper, -3))  # major minus minor third above each tonic
    s[0] += third
    s[1] += MINOR_PRIOR - third
    order = np.argsort(s, axis=None)[::-1]
    (minor, pc), (minor2, pc2) = (np.unravel_index(i, s.shape) for i in order[:2])
    margin = float(s[minor, pc] - s[minor2, pc2])
    name, camelot = _key_name(minor, pc)
    return KeyEstimate(name, camelot, _confidence(margin), _key_name(minor2, pc2)[1], PITCHES[int(bass.argmax())])


UNSURE_BELOW = 0.75  # below this, treat an estimated key as a guess and look at the runner-up


def _confidence(margin: float) -> float:
    """Logistic fit of "was right" against the winning margin on synthetic tracks; real music is harder, so capped."""
    return float(min(0.95, 1 / (1 + np.exp(-(0.3 + 6.5 * margin)))))


def parse_camelot(code: str) -> tuple[int, str] | None:
    code = code.strip().upper()
    if len(code) < 2 or code[-1] not in "AB" or not code[:-1].isdigit():
        return None
    n = int(code[:-1])
    return (n, code[-1]) if 1 <= n <= 12 else None


def compatibility(a: str, b: str) -> str:
    """same | adjacent | relative | energy_boost | clash | unknown"""
    pa, pb = parse_camelot(a), parse_camelot(b)
    if not pa or not pb:
        return "unknown"
    (na, la), (nb, lb) = pa, pb
    if na == nb and la == lb:
        return "same"
    if na == nb:
        return "relative"
    d = abs(na - nb) % 12
    d = min(d, 12 - d)
    if la == lb and d == 1:
        return "adjacent"
    if la == lb and ((na + 1) % 12) + 1 == nb:  # +2 on the wheel, wrapping 11->1, 12->2
        return "energy_boost"
    return "clash"
