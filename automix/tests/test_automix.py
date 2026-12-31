"""Tests run on synthetic audio with known ground truth; no third-party audio, no network."""
from __future__ import annotations

import json
import warnings
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from automix.analysis import TrackAnalysis, analyze, fold_tempo
from automix.ffmpeg import AutomixError
from automix.keys import compatibility
from automix.mixer import TrackInput, order_crate, render_mix
from automix.report import cue_sheet, tracklist, ts, write_outputs
from automix.stretch import SR
from automix.synth import SynthSpec, synth_track

warnings.filterwarnings("ignore", category=UserWarning)


def _write(tmp_path, name, spec):
    p = tmp_path / f"{name}.wav"
    sf.write(p, synth_track(spec), SR)
    return str(p)


# ---------------------------------------------------------------- keys

def test_camelot_compatibility_rules():
    assert compatibility("8A", "8A") == "same"
    assert compatibility("8A", "9A") == "adjacent"
    assert compatibility("12A", "1A") == "adjacent"
    assert compatibility("8A", "8B") == "relative"
    assert compatibility("8A", "10A") == "energy_boost"
    assert compatibility("11B", "1B") == "energy_boost"
    assert compatibility("8A", "3B") == "clash"
    assert compatibility("", "8A") == "unknown"
    assert compatibility("13A", "8A") == "unknown"


def test_fold_tempo_into_dnb_range():
    assert fold_tempo(87.0, 160, 190) == 174.0
    assert fold_tempo(348.0, 160, 190) == 174.0
    assert fold_tempo(174.0, 160, 190) == 174.0


# ---------------------------------------------------------------- analysis

@pytest.mark.parametrize(
    "bpm,lead_in,root,minor,camelot",
    [
        (174.0, 0.37, "A", True, "8A"),
        (171.5, 1.10, "E", True, "9A"),
        (175.5, 0.00, "B", True, "10A"),  # downbeat at sample 0
        (185.0, 2.30, "F", True, "4A"),   # long leading silence
        (165.0, 0.05, "G", False, "9B"),
    ],
)
def test_analysis_tempo_and_downbeat(tmp_path, bpm, lead_in, root, minor, camelot):
    path = _write(tmp_path, "t", SynthSpec(bpm, root, minor, bars=32, lead_in=lead_in, seed=int(bpm)))
    a = analyze(path)
    assert a.bpm == pytest.approx(bpm, abs=0.05)
    assert a.first_downbeat == pytest.approx(lead_in, abs=0.003)  # within 3 ms
    assert a.bars >= 31


@pytest.mark.parametrize("bpm,lead_in", [(165.0, 0.40), (174.0, 1.00), (172.0, 0.00)])
def test_analysis_survives_distorted_jump_up_bass(tmp_path, bpm, lead_in):
    """Loud, saturated off-beat bass stabs must not pull the grid (regression: 165 read as 169.4)."""
    path = _write(tmp_path, "ju", SynthSpec(bpm, "F", True, bars=40, lead_in=lead_in, seed=int(bpm * 10), jumpup=True))
    a = analyze(path)
    assert a.bpm == pytest.approx(bpm, abs=0.05)
    assert a.first_downbeat == pytest.approx(lead_in, abs=0.004)


def test_analysis_key_estimate_majority(tmp_path):
    cases = [("A", True, "8A"), ("E", True, "9A"), ("C", False, "8B"), ("F#", True, "11A"), ("G", False, "9B"), ("A#", False, "6B")]
    hits = 0
    for i, (root, minor, code) in enumerate(cases):
        a = analyze(_write(tmp_path, f"k{i}", SynthSpec(174, root, minor, bars=32, seed=40 + i)))
        hits += a.camelot == code
    assert hits >= 5  # an estimate: metadata keys override it in the mixer


# ---------------------------------------------------------------- mixer

@pytest.fixture(scope="module")
def crate(tmp_path_factory):
    d = tmp_path_factory.mktemp("crate")
    specs = [
        ("One", SynthSpec(172.0, "A", True, bars=48, lead_in=0.20, seed=1), "8A"),
        ("Two", SynthSpec(174.0, "E", True, bars=48, lead_in=0.55, seed=2), "9A"),
        ("Three", SynthSpec(175.5, "B", True, bars=48, lead_in=0.00, seed=3), "10A"),
    ]
    tracks = []
    for title, spec, cam in specs:
        p = _write(d, title, spec)
        tracks.append(TrackInput(path=p, title=title, analysis=analyze(p), camelot=cam, license="cc-by"))
    return tracks


@pytest.fixture(scope="module")
def mix(crate):
    return render_mix(crate, bpm=None, transition_bars=16)


def test_mix_uses_median_tempo_and_keeps_order(mix):
    assert mix.bpm == pytest.approx(174.0)
    assert [t.title for t in mix.tracks] == ["One", "Two", "Three"]
    assert [t.stretch_pct for t in mix.tracks] == pytest.approx([1.16, 0.0, -0.85], abs=0.01)


def test_transitions_are_beat_aligned(mix):
    assert len(mix.transitions) == 2
    for tr in mix.transitions:
        assert tr.measured_offset_ms is not None
        assert abs(tr.measured_offset_ms) <= 3.0  # kicks land together
        assert tr.end - tr.start == pytest.approx(16 * 4 * 60 / 174.0, abs=1e-6)
        assert tr.bass_swap == pytest.approx(tr.start + 8 * 4 * 60 / 174.0, abs=1e-6)


def test_transitions_start_on_phrase_boundaries(mix):
    bar = 4 * 60 / 174.0
    for prev, tr in zip(mix.tracks, mix.transitions):
        bars_in = (tr.start - prev.first_downbeat) / bar
        assert bars_in == pytest.approx(round(bars_in), abs=1e-3)
        assert round(bars_in) % 8 == 0
        assert round(bars_in) >= 24  # plays most of the track, not cut after the intro


def test_key_relations_use_metadata(mix):
    assert [t.key_relation for t in mix.transitions] == ["adjacent", "adjacent"]
    assert all(t.camelot_source == "metadata" for t in mix.tracks)


def test_master_is_not_clipping_and_has_expected_length(mix):
    from automix.mixer import TRUE_PEAK_CEILING_DB, true_peak
    assert 20 * np.log10(true_peak(mix.audio)) <= TRUE_PEAK_CEILING_DB + 0.05
    assert float(np.max(np.abs(mix.audio))) > 0.6
    # 3 tracks of 48 bars, two 16-bar overlaps -> about 48*3 - 32 = 112 bars plus tails.
    assert 112 * 4 * 60 / 174.0 < mix.duration < 125 * 4 * 60 / 174.0


def test_bass_swap_avoids_double_bass(mix):
    """In the first half of a blend only the outgoing track's bass should play."""
    from scipy.signal import butter, sosfiltfilt

    lo = butter(4, 120, btype="lowpass", fs=SR, output="sos")
    low = sosfiltfilt(lo, mix.audio.mean(axis=1))
    tr = mix.transitions[0]
    bar = 4 * 60 / 174.0

    def rms(a, b):
        seg = low[int(a * SR) : int(b * SR)]
        return float(np.sqrt(np.mean(seg**2)))

    before = rms(tr.start - 4 * bar, tr.start)
    first_half = rms(tr.start + bar, tr.bass_swap - bar)
    # Without the swap two bass lines would add up (~+3 dB); allow a small tolerance.
    assert first_half < before * 1.25


def test_too_short_track_is_rejected(tmp_path):
    p = _write(tmp_path, "short", SynthSpec(174, "A", True, bars=16, seed=9))
    t = TrackInput(path=p, title="short", analysis=analyze(p))
    with pytest.raises(AutomixError, match="too short"):
        render_mix([t, t], transition_bars=16)


def test_invalid_transition_length(crate):
    with pytest.raises(ValueError):
        render_mix(crate, transition_bars=7)


def test_auto_order_by_bpm_and_key(crate):
    shuffled = [crate[2], crate[0], crate[1]]
    assert [t.title for t in order_crate(shuffled)] == ["One", "Two", "Three"]


# ---------------------------------------------------------------- outputs

def test_outputs_and_license_note(mix, tmp_path):
    files = write_outputs(mix, tmp_path / "mix", mp3=True)
    for key in ("wav", "mp3", "tracklist", "cue", "json", "rekordbox", "playlist"):
        assert Path(files[key]).exists()
    text = tracklist(mix)
    assert "license: cc-by" in text
    assert "personal use only" in text
    data = json.loads((tmp_path / "mix.json").read_text(encoding="utf-8"))
    assert data["bpm"] == pytest.approx(174.0)
    cue = cue_sheet(mix, "mix.mp3")
    assert cue.count("TRACK ") == 3 and 'FILE "mix.mp3" MP3' in cue


def test_exported_grids_and_cues_match_the_original_files(mix, crate):
    """The specs of the synthetic tracks give the true grid; every cue must be a downbeat of it."""
    import xml.etree.ElementTree as ET

    from automix.export import rekordbox_xml

    tracks = ET.fromstring(rekordbox_xml(mix, "Set")).find("COLLECTION")
    for track, (bpm, lead_in) in zip(tracks, [(172.0, 0.20), (174.0, 0.55), (175.5, 0.00)]):
        grid = track.find("TEMPO")
        beats = (lead_in - float(grid.get("Inizio"))) / (60 / bpm)
        assert beats == pytest.approx(round(beats), abs=0.015)  # 5 ms
        assert (int(grid.get("Battito")) - 1 + round(beats)) % 4 == 0
        for cue in track.iter("POSITION_MARK"):
            bars = (float(cue.get("Start")) - lead_in) / (240 / bpm)
            assert bars == pytest.approx(round(bars), abs=0.008), cue.get("Name")  # 11 ms, at the end of the file


def test_timestamp_format():
    assert ts(0) == "00:00"
    assert ts(75.4) == "01:15"
    assert ts(3725) == "1:02:05"


def test_true_peak_catches_inter_sample_overs():
    from automix.mixer import true_peak
    # A sine at fs/4 sampled at 45 degrees: every sample is 0.707, the waveform peaks at 1.0 between them.
    n = np.arange(4096)
    x = np.sin(2 * np.pi * n / 4 + np.pi / 4)
    stereo = np.stack([x, x], axis=1) * 0.9
    assert np.max(np.abs(stereo)) == pytest.approx(0.9 * 0.7071, abs=1e-3)
    assert true_peak(stereo) == pytest.approx(0.9, abs=0.02)
    # chunked and unchunked agree
    assert true_peak(stereo, chunk=1000) == pytest.approx(true_peak(stereo), abs=1e-6)


def test_master_stays_under_true_peak_ceiling(mix):
    from automix.mixer import TRUE_PEAK_CEILING_DB, true_peak
    tp_db = 20 * np.log10(true_peak(mix.audio))
    assert TRUE_PEAK_CEILING_DB - 0.3 <= tp_db <= TRUE_PEAK_CEILING_DB + 0.05


def test_master_reaches_the_loudness_target(mix):
    from automix.master import DEFAULT_TARGET_LUFS, integrated_lufs
    assert mix.master.target_lufs == DEFAULT_TARGET_LUFS
    from automix.master import MAX_REDUCTION_DB
    lufs = integrated_lufs(mix.audio)
    assert mix.master.lufs == pytest.approx(lufs, abs=0.05)
    # Either the target is met, or the limiter stopped at its cap and the mix says so.
    if abs(lufs - DEFAULT_TARGET_LUFS) > 0.3:
        assert mix.master.max_reduction_db == pytest.approx(MAX_REDUCTION_DB, abs=0.1)
        assert lufs < DEFAULT_TARGET_LUFS
        assert any(w.startswith("master: reached") for w in mix.warnings)
    assert lufs > -12  # the synthetic crate's sharp clicks still get within a few LU


def test_clash_bars_shortens_only_clashing_blends(crate):
    from dataclasses import replace
    # One -> Two adjacent (8A -> 9A); make Two -> Three a clash (9A -> 3A).
    tracks = [crate[0], crate[1], replace(crate[2], camelot="3A")]
    res = render_mix(tracks, transition_bars=16, clash_bars=8, target_lufs=None)
    assert [t.key_relation for t in res.transitions] == ["adjacent", "clash"]
    assert [t.bars for t in res.transitions] == [16, 8]
    bar = 240 / res.bpm
    assert res.transitions[1].end - res.transitions[1].start == pytest.approx(8 * bar, abs=1e-6)
    with pytest.raises(ValueError):
        render_mix(tracks, clash_bars=5)


def test_short_middle_track_cannot_overlap_three_tracks(crate):
    from dataclasses import replace
    # Two is cut to 16 bars: a 16-bar blend in and an 8-bar clash blend out cannot both fit.
    tracks = [crate[0], crate[1], replace(crate[2], camelot="3A")]
    import automix.mixer as mx
    real_stretch = mx.time_stretch
    try:
        calls = []

        def cut_second(audio, ratio):  # only the middle track is cut, to 22 bars
            out = real_stretch(audio, ratio)
            calls.append(1)
            return out[: int(22 * 240 / 174 * mx.SR)] if len(calls) == 2 else out

        mx.time_stretch = cut_second
        with pytest.raises(AutomixError, match="blend in"):
            render_mix(tracks, transition_bars=16, clash_bars=8, target_lufs=None)
    finally:
        mx.time_stretch = real_stretch


def test_short_clash_blends_are_still_measured(crate):
    from dataclasses import replace
    tracks = [crate[0], replace(crate[1], camelot="3A")]
    res = render_mix(tracks, transition_bars=16, clash_bars=2, target_lufs=None)
    tr = res.transitions[0]
    assert tr.bars == 2 and tr.chunk_bars == 2
    assert tr.measured_offset_ms is not None and abs(tr.measured_offset_ms) < 5


# ---------------------------------------------------------------- mixer rules, with hand-made analyses (fast)

def _known(tmp_path, title, bars, lead_in=0.0, bpm=174.0, audio=None, **fields):
    """A short synthetic track whose analysis is written down instead of measured."""
    if audio is None:
        audio = synth_track(SynthSpec(bpm, "A", True, bars=bars, lead_in=lead_in, seed=len(title)))
    p = tmp_path / f"{title}.wav"
    sf.write(p, audio, SR)
    a = TrackAnalysis(path=str(p), duration=len(audio) / SR, bpm=bpm, first_downbeat=lead_in, beat_period=60 / bpm,
                      key="A minor", camelot="8A", key_confidence=0.9, bars=bars)
    return TrackInput(path=str(p), title=title, analysis=replace(a, **fields))


def test_a_last_track_shorter_than_the_blend_is_rejected(tmp_path):
    tracks = [_known(tmp_path, "Long", 18), _known(tmp_path, "Outro", 5)]
    with pytest.raises(AutomixError, match=r"Outro \(5 bars\) is too short for the 8-bar blend into it"):
        render_mix(tracks, transition_bars=8)


def test_a_track_that_is_much_too_short_is_found_before_any_audio_work(tmp_path, monkeypatch):
    tracks = [_known(tmp_path, "Long", 18), _known(tmp_path, "Outro", 5)]
    monkeypatch.setattr("automix.mixer.load_stereo", lambda p: pytest.fail("audio was read"))
    with pytest.raises(AutomixError, match="too short"):
        render_mix(tracks, transition_bars=8)


def test_an_intro_longer_than_the_previous_track_is_cut(tmp_path):
    """Used to stop with 'negative placement'."""
    late = _known(tmp_path, "Late", 10, lead_in=20.0)
    res = render_mix([_known(tmp_path, "Opener", 12), late], transition_bars=4, target_lufs=None)
    bar = 240 / 174
    assert res.tracks[1].start == pytest.approx(0, abs=1 / SR)
    assert res.tracks[1].first_downbeat == pytest.approx(8 * bar, abs=0.003)
    assert abs(res.transitions[0].measured_offset_ms) <= 3
    assert not any("shifted" in w for w in res.warnings)


def test_a_track_without_a_beat_does_not_set_the_tempo(tmp_path):
    t = np.arange(30 * SR) / SR
    pad = _known(tmp_path, "Pad", 20, bpm=160.0, audio=0.3 * np.sin(2 * np.pi * 220 * t))
    res = render_mix([_known(tmp_path, "Drums", 12), pad], transition_bars=4, target_lufs=None)
    assert res.bpm == 174.0
    assert [w for w in res.warnings if w.startswith("Pad: without a clear beat")]
    assert not [w for w in res.warnings if w.startswith("Drums")]


def test_analysis_warnings_and_uncertain_keys_reach_the_tracklist(tmp_path):
    a = _known(tmp_path, "Guess", 12, key_confidence=0.3, key_alternative="8B", warnings=["the tempo may be wrong."])
    b = _known(tmp_path, "Known", 8, key_confidence=0.3, key_alternative="8B")
    b.camelot = "9A"  # metadata: certain, whatever the estimate says
    res = render_mix([a, b], bpm=174.0, transition_bars=4, target_lufs=None)
    text = tracklist(res)
    assert "Guess  [8A uncertain, maybe 8B; 174.0 BPM" in text
    assert "Known  [9A; 174.0 BPM" in text
    assert "Guess: the tempo may be wrong." in text
    assert (res.tracks[0].camelot_uncertain, res.tracks[1].camelot_uncertain) == (True, False)


def test_rendering_in_parts_leaves_no_seams(tmp_path):
    """The band split runs in 30 s parts; outside a blend the two bands must add up to the track itself."""
    t = _known(tmp_path, "Solo", 26)
    res = render_mix([t], target_lufs=None)
    src, _ = sf.read(t.path)  # float64: a float32 dot product over a million samples is not exact on every CPU
    got = res.audio[: len(src), 0].astype(np.float64)
    gain = float(np.dot(got, src) / np.dot(src, src))
    assert len(src) > 35 * SR
    assert np.max(np.abs(got - gain * src)[SR:-SR]) < 1e-5


# ---------------------------------------------------------------- output names and cue sheet

def test_output_names_keep_their_dots(tmp_path):
    from automix.report import output_paths
    assert output_paths(tmp_path / "My Mix vol. 2")["wav"].name == "My Mix vol. 2.wav"
    assert output_paths(tmp_path / "set 2026.12.31")["tracklist"].name == "set 2026.12.31.tracklist.txt"
    assert output_paths(tmp_path / "mix.MP3")["mp3"].name == "mix.mp3"  # only a real audio ending is cut off
    assert "mp3" not in output_paths(tmp_path / "mix", mp3=False)


def test_cue_sheet_names_the_file_type_and_has_no_inner_quotes(mix):
    odd = replace(mix, tracks=[replace(mix.tracks[0], title='A "q" B')])
    cue = cue_sheet(odd, "mix.wav")
    assert cue.startswith('FILE "mix.wav" WAVE\n')
    assert "TITLE \"A 'q' B\"" in cue
