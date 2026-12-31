"""Mastering: loudness measurement (BS.1770) and the true-peak limiter, on synthetic signals."""
from __future__ import annotations

import numpy as np
import pytest

from automix.master import integrated_lufs, limit, master, true_peak

SR = 44100


def _sine(freq, amp, seconds=5.0, stereo=True):
    t = np.arange(int(seconds * SR)) / SR
    s = amp * np.sin(2 * np.pi * freq * t)
    return np.stack([s, s if stereo else np.zeros_like(s)], axis=1)


def test_lufs_matches_bs1770_reference_points():
    # BS.1770: a 1 kHz sine at 0 dBFS in one channel reads -3.01 LKFS; in both channels 0 LKFS.
    assert integrated_lufs(_sine(1000, 0.1)) == pytest.approx(-20.0, abs=0.05)
    assert integrated_lufs(_sine(1000, 0.1, stereo=False)) == pytest.approx(-23.01, abs=0.05)
    # K-weighting: lows count less, highs more (values cross-checked with pyloudnorm, within 0.05 dB).
    assert integrated_lufs(_sine(100, 0.1)) == pytest.approx(-21.86, abs=0.1)
    assert integrated_lufs(_sine(10000, 0.1)) == pytest.approx(-16.69, abs=0.1)


def test_lufs_gates_silence():
    x = np.concatenate([_sine(1000, 0.1, 5), np.zeros((5 * SR, 2))])
    # silence is gated out, not averaged in (only blocks straddling the edge count, slightly lower)
    assert integrated_lufs(x) == pytest.approx(-20.0, abs=0.2)
    assert integrated_lufs(np.zeros((SR, 2))) == float("-inf")


def test_limiter_holds_the_true_peak_ceiling_including_inter_sample_peaks():
    rng = np.random.default_rng(1)
    x = rng.standard_normal((10 * SR, 2)) * 0.3
    x[::7001] *= 5  # isolated spikes
    # fs/4 sine at 45 degrees: sample peaks 0.707, true peaks 1.0 (x 1.5)
    n = np.arange(SR)
    x[:SR, 0] += 1.5 * np.sin(2 * np.pi * n / 4 + np.pi / 4)
    y, red = limit(x, ceiling_db=-1.0)
    assert 20 * np.log10(true_peak(y)) <= -1.0 + 0.05
    assert red > 6
    # quiet passages are untouched once the release has recovered
    quiet = np.full((2 * SR, 2), 0.01)
    y2, _ = limit(np.concatenate([x, quiet]), ceiling_db=-1.0)
    assert np.allclose(y2[-SR:], 0.01, atol=1e-6)


def test_limiter_leaves_quiet_audio_alone():
    x = _sine(440, 0.1)
    y, red = limit(x, ceiling_db=-1.0)
    assert red == 0.0 and np.array_equal(y, x)


def test_master_hits_loudness_and_ceiling():
    rng = np.random.default_rng(2)
    x = rng.standard_normal((20 * SR, 2)) * 0.05
    x[::5000] *= 6
    y, rep = master(x, target_lufs=-9.0, ceiling_db=-1.5)
    assert integrated_lufs(y) == pytest.approx(-9.0, abs=0.3)
    assert 20 * np.log10(true_peak(y)) <= -1.5 + 0.05
    assert rep.max_reduction_db > 0
    y2, rep2 = master(x, target_lufs=None, ceiling_db=-1.5)
    assert 20 * np.log10(true_peak(y2)) == pytest.approx(-1.5, abs=0.05) and rep2.max_reduction_db == 0.0


def test_master_does_not_crush_to_reach_an_impossible_target():
    from automix.master import MAX_REDUCTION_DB
    rng = np.random.default_rng(3)
    x = rng.standard_normal((10 * SR, 2)) * 0.01
    x[::4410] = 1.0  # sparse full-scale clicks over quiet noise: loud target needs huge reduction
    y, rep = master(x, target_lufs=-3.0, ceiling_db=-1.0)
    assert rep.max_reduction_db <= MAX_REDUCTION_DB + 0.5
    assert 20 * np.log10(true_peak(y)) <= -1.0 + 0.05


def test_master_handles_undefined_loudness_and_bad_samples():
    short = _sine(200, 0.05, seconds=0.3)  # shorter than one 400 ms loudness block
    y, rep = master(short, target_lufs=-9.0, ceiling_db=-1.5)
    assert rep.max_reduction_db == 0.0 and rep.target_lufs is None  # levelled by peak, not boosted 36 dB
    assert 20 * np.log10(true_peak(y)) == pytest.approx(-1.5, abs=0.05)
    silent, rep = master(np.zeros((SR, 2)))
    assert not silent.any() and rep.gain_db == 0.0
    bad = _sine(1000, 0.1, seconds=1)
    bad[100, 0] = np.nan
    with pytest.raises(ValueError):
        master(bad)


def test_mp3_is_kept_under_its_true_peak_ceiling(tmp_path):
    import soundfile as sf
    from automix.report import MP3_CEILING_DB, _encode_mp3, _mp3_true_peak
    rng = np.random.default_rng(4)
    x = rng.standard_normal((10 * SR, 2)) * 0.2
    y, _ = master(x, target_lufs=-6.0, ceiling_db=-1.5)  # hard-limited: the encoder overshoots this
    wav = tmp_path / "loud.wav"
    sf.write(wav, y, SR, subtype="PCM_16")
    tp = _encode_mp3(wav, tmp_path / "loud.mp3")
    assert tp <= MP3_CEILING_DB + 0.05
    assert _mp3_true_peak(tmp_path / "loud.mp3") == pytest.approx(tp, abs=0.01)


# ---------------------------------------------------------------- streaming equals the whole-file calculation

def _whole_file_lufs(x):
    """BS.1770 on full-length arrays: simple, but it needs many times the memory of the audio."""
    from scipy.signal import lfilter
    from automix.master import _k_weighting
    (b1, a1), (b2, a2) = _k_weighting(SR)
    y = lfilter(b2, a2, lfilter(b1, a1, x, axis=0), axis=0)
    block, hop = int(0.4 * SR), int(0.1 * SR)
    p = np.cumsum(np.vstack([np.zeros((1, 2)), y * y]), axis=0)
    starts = np.arange(0, len(y) - block + 1, hop)
    z = ((p[starts + block] - p[starts]) / block).sum(axis=1)
    lk = -0.691 + 10 * np.log10(z)
    z, lk = z[lk > -70], lk[lk > -70]
    z = z[lk > -0.691 + 10 * np.log10(z.mean()) - 10]
    return -0.691 + 10 * np.log10(z.mean())


def _whole_file_limit(x, ceiling_db):
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    from automix.master import _peak_envelope
    att = np.maximum(0.0, 20 * np.log10(np.maximum(_peak_envelope(x), 1e-12) / 10 ** (ceiling_db / 20)))
    L, r = int(round(1.5e-3 * SR)), 150.0 / SR
    k = np.arange(len(x)) * r
    released = np.maximum.accumulate(maximum_filter1d(att, 2 * L - 1, mode="nearest") + k) - k
    return x * 10 ** (-np.maximum(uniform_filter1d(released, L, mode="nearest"), att) / 20)[:, None]


@pytest.mark.parametrize("chunk", [50, 3001, 100_000])
def test_streaming_matches_the_whole_file_calculation(monkeypatch, chunk):
    from automix import master as m
    rng = np.random.default_rng(5)
    n = (2 if chunk == 50 else 5) * SR + 123
    x = rng.standard_normal((n, 2)) * 0.1 * (1.2 + np.sin(np.arange(n) / SR))[:, None]
    x[::9001] *= 8
    limited = np.concatenate([part.copy() for _, part, _ in m._limited(x, 1.0, -1.5, chunk=chunk)])
    assert np.max(np.abs(limited - _whole_file_limit(x, -1.5))) < 1e-9
    assert m.true_peak(x, chunk=chunk) == pytest.approx(float(m._peak_envelope(x).max()), abs=1e-12)
    monkeypatch.setattr(m, "CHUNK", chunk)
    assert m.integrated_lufs(x) == pytest.approx(_whole_file_lufs(x), abs=1e-6)


def test_master_in_place_gives_the_same_result(monkeypatch):
    from automix import master as m
    monkeypatch.setattr(m, "CHUNK", 10_000)
    rng = np.random.default_rng(6)
    x = (rng.standard_normal((5 * SR, 2)) * 0.05).astype(np.float32)
    x[::5000] *= 6
    y, rep = master(x)
    z, rep2 = master(x, in_place=True)
    assert z is x and np.array_equal(y, z) and rep == rep2
    assert y.dtype == np.float32


def test_master_works_in_a_fixed_amount_of_memory(monkeypatch):
    """An hour-long set used to need about 14 GB here; now a fixed working space is enough."""
    import tracemalloc
    monkeypatch.setattr("automix.master.CHUNK", 1 << 16)  # the working space is a multiple of this
    x = (np.random.default_rng(7).standard_normal((20 * SR, 2)) * 0.05).astype(np.float32)
    tracemalloc.start()
    master(x, in_place=True)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 25e6  # was 80 MB for these 20 seconds
