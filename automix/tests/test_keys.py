"""Key and tempo detection on synthetic tracks with known answers (see keygen.py)."""
from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf
from keygen import SR, key_track

from automix.analysis import analyze
from automix.ffmpeg import AutomixError
from automix.keys import UNSURE_BELOW, _confidence, _key_name, detect_key
from automix.synth import SynthSpec, synth_track


@pytest.mark.parametrize("style", ["jumpup", "neuro", "techno"])
def test_f_minor_with_a_distorted_bass(style):
    """Regression: key profiles alone read four real F minor jump-up tracks as 12A.

    The tonic must be right; without chords, major or minor may stay open, but then F minor has to
    be the runner-up.
    """
    k = detect_key(key_track(style, 5, True, seed=2), SR)
    assert k.bass_root == "F" and k.name.startswith("F ")
    assert k.camelot == "4A" or k.alternative == "4A"


def test_most_hard_tracks_are_right_and_confident_ones_almost_always():
    jobs = [("jumpup", 0, 1), ("jumpup", 8, 1), ("roller", 2, 1), ("roller", 7, 0), ("neuro", 9, 1),
            ("neuro", 4, 1), ("house", 5, 0), ("house", 11, 1), ("techno", 3, 1), ("techno", 6, 1)]
    results = [(detect_key(key_track(s, pc, bool(m), seed=3), SR), _key_name(m, pc)[1]) for s, pc, m in jobs]
    assert sum(k.camelot == want for k, want in results) >= 8
    assert sum(k.confidence >= UNSURE_BELOW and k.camelot != want for k, want in results) <= 1


def test_no_key_without_sound_and_confidence_stays_modest():
    assert detect_key(np.zeros(SR * 5, np.float32), SR).camelot == ""
    assert 0.5 < _confidence(0.0) < UNSURE_BELOW < _confidence(0.3) <= 0.95


def _file(tmp_path, spec):
    p = tmp_path / "t.wav"
    sf.write(p, synth_track(spec), SR)
    return p


def test_house_is_not_forced_into_the_drum_and_bass_range(tmp_path):
    a = analyze(_file(tmp_path, SynthSpec(124.0, "F", True, bars=16, lead_in=0.2, seed=3)))
    assert a.bpm == pytest.approx(124.0, abs=0.05)
    assert a.first_downbeat == pytest.approx(0.2, abs=0.004)
    assert any("--bpm-range" in w for w in a.warnings)


def test_a_wrong_range_or_bpm_is_reported_and_half_tempo_is_understood(tmp_path):
    p = _file(tmp_path, SynthSpec(174.0, "F", True, bars=16, lead_in=0.2, seed=3))
    assert any("beat grid is probably wrong" in w for w in analyze(p, (120, 135)).warnings)
    a = analyze(p, bpm_hint=87.0)
    assert a.bpm == pytest.approx(174.0, abs=0.05) and not a.warnings


def test_files_without_a_beat(tmp_path):
    p = tmp_path / "x.wav"
    sf.write(p, np.random.default_rng(0).normal(size=SR * 8) * 0.1, SR)
    assert any("no clear beat" in w for w in analyze(p).warnings)
    sf.write(p, np.zeros(SR * 8), SR)
    with pytest.raises(AutomixError, match="silent"):
        analyze(p)
    sf.write(p, np.ones(SR), SR)
    with pytest.raises(AutomixError, match="too short"):
        analyze(p)
