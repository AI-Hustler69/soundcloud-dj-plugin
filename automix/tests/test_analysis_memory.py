"""The transient envelope is computed in parts to save memory; the result must not change."""
import librosa
import numpy as np

from automix import analysis
from automix.synth import SR, SynthSpec, synth_track


def test_envelope_in_parts_equals_the_whole(monkeypatch):
    y = synth_track(SynthSpec(174.0, "A", True, bars=4, seed=3)).astype(np.float32)
    y = y if y.ndim == 1 else y.mean(axis=1)
    whole = librosa.onset.onset_strength(y=y, sr=SR, hop_length=analysis.FINE_HOP, n_fft=1024, center=True)
    monkeypatch.setattr(analysis, "FLUX_PART", 1000)
    np.testing.assert_allclose(analysis.transient_envelope(y, SR), whole, atol=1e-4)
