"""Mastering for the finished mix: loudness measurement, a true-peak limiter and the master stage.

- ``integrated_lufs``: integrated loudness after ITU-R BS.1770-4 (K-weighting, 400 ms blocks with
  75 % overlap, absolute gate at -70 LUFS and relative gate at -10 LU).
- ``limit``: an offline look-ahead brick-wall limiter. The gain is computed from a 4x oversampled
  peak envelope, so it also catches inter-sample peaks. Because the whole file is known, the look-ahead
  costs no latency: the attenuation needed at each sample is held over the look-ahead window and then
  averaged over the same window, which reaches full attenuation exactly at the peak (never after it).
  Release is linear in dB, computed with a running maximum (no per-sample Python loop).
  Works through the audio in chunks, so an hour-long set needs little more memory than the set itself.
- ``master``: gain to a target loudness, limit to a true-peak ceiling, one correction pass for the
  loudness the limiter took away, and a final true-peak check.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import lfilter, resample_poly

from .stretch import SR

TRUE_PEAK_CEILING_DB = -1.5  # dBTP; leaves room for the MP3 encoder's overshoot
DEFAULT_TARGET_LUFS = -9.0  # loud like a club mix, but well below the masters of the tracks (-4 to -8 LUFS)
OVERSAMPLE = 4
CHUNK = 1 << 20  # samples processed at a time (~24 s): keeps the float64 temporaries small
PEAK_PAD = 64  # context on both sides of a chunk; covers the resampling filter's support
MAX_REDUCTION_DB = 12.0  # deepest limiter gain reduction master() will use to reach the target


def _stereo(audio: np.ndarray) -> np.ndarray:
    return audio if audio.ndim == 2 else audio[:, None]


def _peak_envelope(audio: np.ndarray, oversample: int = OVERSAMPLE) -> np.ndarray:
    """Per input sample: the largest absolute value of the oversampled signal around it (all channels)."""
    x = _stereo(audio)
    env = np.abs(x).max(axis=1).astype(np.float64)
    if len(x):
        up = np.abs(resample_poly(x, oversample, 1, axis=0)).max(axis=1)
        # each input sample owns the oversampled points from itself up to the next sample
        env = np.maximum(env, up[: len(x) * oversample].reshape(len(x), oversample).max(axis=1))
    return env


def true_peak(audio: np.ndarray, oversample: int = OVERSAMPLE, chunk: int | None = None) -> float:
    """Inter-sample peak (linear) estimated by 4x polyphase oversampling, as in ITU-R BS.1770."""
    x, chunk = _stereo(audio), chunk or CHUNK
    return true_peak_blocks((x[i : i + chunk] for i in range(0, len(x), chunk)), oversample)


def true_peak_blocks(blocks, oversample: int = OVERSAMPLE) -> float:
    """``true_peak`` of audio that arrives in consecutive blocks."""
    peak, tail, ready = 0.0, None, 0  # tail: end of the audio so far; its first ``ready`` samples are measured
    for block in blocks:
        x = _stereo(block) if tail is None else np.concatenate([tail, _stereo(block)])
        end = len(x) - PEAK_PAD  # the last samples wait for the next block, which they depend on
        if end > ready:
            peak = max(peak, float(_peak_envelope(x, oversample)[ready:end].max()))
            keep = max(0, end - PEAK_PAD)
            tail, ready = x[keep:].copy(), end - keep
        else:
            tail = x.copy()
    if tail is not None and len(tail) > ready:
        peak = max(peak, float(_peak_envelope(tail, oversample)[ready:].max()))
    return peak


# ------------------------------------------------------------------------------------- loudness

def _k_weighting(sr: int):
    """The two BS.1770 pre-filter stages (shelf + high-pass), as (b, a) pairs for this sample rate."""
    # Coefficients derived from the analog prototypes (as in pyloudnorm / libebur128).
    f0, g, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = np.tan(np.pi * f0 / sr)
    vh = 10 ** (g / 20)
    vb = vh ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    b1 = [(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0]
    a1 = [1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
    f0, q = 38.13547087602444, 0.5003270373238773
    k = np.tan(np.pi * f0 / sr)
    a0 = 1 + k / q + k * k
    b2 = [1.0, -2.0, 1.0]
    a2 = [1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
    return (b1, a1), (b2, a2)


class _LoudnessMeter:
    """Integrated loudness of audio that arrives in blocks; keeps one energy value per 100 ms."""

    def __init__(self, sr: int = SR):
        self.stages = _k_weighting(sr)
        self.hop = int(round(0.1 * sr))
        self.state: list | None = None
        self.rest: np.ndarray | None = None  # K-weighted energy of an unfinished hop
        self.energy: list[np.ndarray] = []

    def push(self, block: np.ndarray) -> None:
        y = np.asarray(_stereo(block), dtype=np.float64)
        if self.state is None:
            self.state = [np.zeros((2, y.shape[1])) for _ in self.stages]
        for i, (b, a) in enumerate(self.stages):
            y, self.state[i] = lfilter(b, a, y, axis=0, zi=self.state[i])
        e = (y * y).sum(axis=1)  # channel weights are 1.0 for L and R
        if self.rest is not None:
            e = np.concatenate([self.rest, e])
        n = len(e) // self.hop
        self.energy.append(e[: n * self.hop].reshape(n, self.hop).sum(axis=1))
        self.rest = e[n * self.hop :].copy()

    def lufs(self) -> float:
        h = np.concatenate(self.energy) if self.energy else np.zeros(0)
        if len(h) < 4:
            return float("-inf")
        return _gated(sum(h[i : len(h) - 3 + i] for i in range(4)) / (4 * self.hop))  # 400 ms blocks, 75 % overlap


def integrated_lufs(audio: np.ndarray, sr: int = SR) -> float:
    """Integrated loudness in LUFS (ITU-R BS.1770-4, gated). -inf for silence."""
    x = _stereo(np.asarray(audio))
    meter = _LoudnessMeter(sr)
    for i in range(0, len(x), CHUNK):
        meter.push(x[i : i + CHUNK])
    return meter.lufs()


def _gated(z: np.ndarray) -> float:
    """Loudness of the block energies ``z`` after the absolute and the relative gate."""
    with np.errstate(divide="ignore"):
        lk = -0.691 + 10 * np.log10(z)
    z = z[lk > -70]
    if not len(z):
        return float("-inf")
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    with np.errstate(divide="ignore"):
        z = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z.mean()))


# --------------------------------------------------------------------------------------- limiter

def limit(audio: np.ndarray, ceiling_db: float = TRUE_PEAK_CEILING_DB, lookahead_ms: float = 1.5,
          release_db_per_s: float = 150.0, sr: int = SR) -> tuple[np.ndarray, float]:
    """Brick-wall limit ``audio`` so its true peak stays at or under ``ceiling_db``.

    Returns (limited audio, maximum gain reduction in dB).
    """
    x = _stereo(np.asarray(audio))
    y = np.empty(x.shape, dtype=x.dtype if np.issubdtype(x.dtype, np.floating) else np.float64)
    red = 0.0
    for i, part, r in _limited(x, 1.0, ceiling_db, lookahead_ms, release_db_per_s, sr):
        y[i : i + len(part)] = part
        red = max(red, r)
    return y, red


def _limited(x: np.ndarray, gain: float, ceiling_db: float, lookahead_ms: float = 1.5,
             release_db_per_s: float = 150.0, sr: int = SR, chunk: int | None = None):
    """Yield (start, limited chunk of ``x * gain``, deepest reduction in dB in it).

    The caller may write each chunk back into ``x``: everything later chunks need is kept here.
    """
    n, chunk = len(x), chunk or CHUNK
    ceiling = 10 ** (ceiling_db / 20)
    L = max(1, int(round(lookahead_ms * 1e-3 * sr)))
    r = release_db_per_s / sr
    smooth_ctx = L // 2 + 1
    ctx = smooth_ctx + L + PEAK_PAD  # samples a chunk needs on each side: smoothing, hold, oversampling
    before = x[:0]  # the untouched samples in front of the chunk
    last = 0.0  # release curve just before the part computed next
    for i in range(0, n, chunk):
        j = min(n, i + chunk)
        seg = np.concatenate([before, x[i : min(n, j + ctx)]]).astype(np.float64) * gain
        o = len(before)  # position of sample i in seg
        att = np.maximum(0.0, 20 * np.log10(np.maximum(_peak_envelope(seg), 1e-12) / ceiling))  # dB needed
        # 1) hold: every requirement spreads over +-(L-1) samples (the part before it is the look-ahead);
        held = maximum_filter1d(att, size=2 * L - 1, mode="nearest")
        # 2) release: after that it falls back linearly in dB (running max of held + r*k, minus r*k);
        a, b = max(0, o - smooth_ctx), min(len(seg), o + (j - i) + smooth_ctx)
        ramp = r * np.arange(1, b - a + 1)
        released = np.maximum(np.maximum.accumulate(held[a:b] + ramp), last) - ramp
        # 3) smooth: a centred L-sample average. Every point it averages lies within L/2 < L samples of the
        #    centre, so each was held at >= the centre's requirement: full depth is reached at the peak.
        smooth = uniform_filter1d(released, size=L, mode="nearest")
        need = att[o : o + (j - i)]
        out = seg[o : o + (j - i)] * (10 ** (-np.maximum(smooth[o - a : o - a + (j - i)], need) / 20))[:, None]
        next_a = max(0, j - smooth_ctx) - (i - o + a)  # where the next chunk's release curve starts, in ``released``
        last = float(released[next_a - 1]) if next_a > 0 else 0.0
        before = np.concatenate([before, x[i:j]])[-ctx:].copy()
        yield i, out, float(need.max())


@dataclass
class MasterReport:
    lufs: float
    true_peak_db: float
    gain_db: float  # make-up gain applied before the limiter
    max_reduction_db: float  # deepest limiter gain reduction
    target_lufs: float | None


def master(mix: np.ndarray, target_lufs: float | None = DEFAULT_TARGET_LUFS,
           ceiling_db: float = TRUE_PEAK_CEILING_DB, in_place: bool = False) -> tuple[np.ndarray, MasterReport]:
    """Level and limit the finished mix.

    With ``target_lufs=None`` the mix is only scaled so its true peak sits at the ceiling (no limiting).
    ``in_place`` writes the result into ``mix``, so a long set does not need to fit in memory twice.
    """
    x = _stereo(np.asarray(mix))
    if not np.issubdtype(x.dtype, np.floating):
        x = x.astype(np.float64)
    if not all(np.isfinite(x[i : i + CHUNK]).all() for i in range(0, len(x), CHUNK)):
        raise ValueError("master: the mix contains NaN or infinite samples")
    y = x if in_place else np.empty_like(x)
    peak = true_peak(x)
    if peak == 0.0:  # digital silence: nothing to level
        y[:] = x
        return y, MasterReport(float("-inf"), float("-inf"), 0.0, 0.0, target_lufs)
    loudness = integrated_lufs(x)
    if target_lufs is not None and not np.isfinite(loudness):
        target_lufs = None  # too short or below the -70 LUFS gate: loudness is undefined, level by peak only
    if target_lufs is None:
        g = 10 ** (ceiling_db / 20) / peak
        np.multiply(x, g, out=y)
        return y, MasterReport(integrated_lufs(y), 20 * np.log10(true_peak(y) or 1e-12), 20 * np.log10(g), 0.0, None)
    # The deepest reduction equals (true peak + gain - ceiling), so the cap is a cap on the gain.
    gain_max = ceiling_db - 20 * np.log10(peak) + MAX_REDUCTION_DB
    gain_db = min(target_lufs - loudness, gain_max)
    # The limiter takes some loudness away, more the harder it works: measure it, correct and limit again from
    # the original, a few times, but never push the limiter past MAX_REDUCTION_DB (that would only crush it).
    for _ in range(6):
        meter = _LoudnessMeter()
        for _, part, _ in _limited(x, 10 ** (gain_db / 20), ceiling_db):
            meter.push(part)
        miss = target_lufs - meter.lufs()
        if abs(miss) <= 0.1:
            break
        step = min(miss, gain_max - gain_db)
        if abs(step) <= 0.05:
            break
        gain_db += step
    red = 0.0
    for i, part, r in _limited(x, 10 ** (gain_db / 20), ceiling_db):
        y[i : i + len(part)] = part
        red = max(red, r)
    tp = true_peak(y)
    if tp > 10 ** (ceiling_db / 20):  # safety net: interpolation between envelope points
        y *= 10 ** (ceiling_db / 20) / tp
        tp = 10 ** (ceiling_db / 20)
    return y, MasterReport(round(integrated_lufs(y), 2), round(20 * np.log10(tp or 1e-12), 2),
                           round(gain_db, 2), round(red, 2), target_lufs)
