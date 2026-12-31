"""Plan and render a beat-matched DJ mix from analysed tracks."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, correlate, sosfiltfilt

from .analysis import TrackAnalysis, _fit_downbeats
from .ffmpeg import AutomixError
from .keys import UNSURE_BELOW, compatibility
from .master import DEFAULT_TARGET_LUFS, TRUE_PEAK_CEILING_DB, MasterReport, integrated_lufs, master, true_peak  # noqa: F401
from .stretch import SR, load_stereo, time_stretch

CROSSOVER_HZ = 180.0
MAX_STRETCH = 0.08  # warn above +-8 %
TRACK_LUFS = -14.0  # every track is levelled to this before blending (the master sets the final loudness)


@dataclass
class TrackInput:
    path: str
    title: str
    analysis: TrackAnalysis
    camelot: str = ""  # from metadata (e.g. SoundCloud key_signature), overrides the estimate
    license: str = ""


@dataclass
class PlacedTrack:
    title: str
    start: float  # seconds in the mix where this track's audio begins
    first_downbeat: float  # seconds in the mix of its first downbeat
    end: float  # seconds in the mix where it is fully faded out
    bpm_original: float
    stretch_pct: float
    camelot: str
    camelot_source: str
    camelot_estimated: str
    license: str
    camelot_uncertain: bool = False  # estimated from the audio with low confidence
    camelot_alternative: str = ""  # the runner-up, given when uncertain


@dataclass
class Transition:
    from_title: str
    to_title: str
    start: float  # incoming track's first downbeat lands here
    bass_swap: float
    end: float
    bars: int
    key_relation: str
    measured_offset_ms: float | None = None  # median over 4-bar chunks of the overlap
    chunk_offsets_ms: list[float] = field(default_factory=list)
    beatless_chunks: int = 0  # parts (chunk_bars long) skipped because one side had no clear beat
    chunk_bars: int = 4  # length of the parts the alignment is measured in


@dataclass
class MixResult:
    audio: np.ndarray  # (n, 2)
    bpm: float
    tracks: list[PlacedTrack] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    samples: list = field(default_factory=list)  # PlacedSample
    master: MasterReport | None = None
    sources: list[TrackInput] = field(default_factory=list)  # the original files, same order as ``tracks``
    bpm_exact: float = 0.0  # ``bpm`` is rounded for display

    @property
    def duration(self) -> float:
        return len(self.audio) / SR


def _split(audio: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lo = butter(4, CROSSOVER_HZ, btype="lowpass", fs=SR, output="sos")
    hi = butter(4, CROSSOVER_HZ, btype="highpass", fs=SR, output="sos")
    return sosfiltfilt(lo, audio, axis=0), sosfiltfilt(hi, audio, axis=0)


def _rms_loud(audio: np.ndarray) -> float:
    mono = audio.mean(axis=1)
    frame = SR // 2
    n = len(mono) // frame
    if n == 0:
        return float(np.sqrt(np.mean(mono**2)) + 1e-9)
    r = np.sqrt((mono[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    return float(np.mean(np.sort(r)[n // 2 :]) + 1e-9)  # loudest half


def _eq_power(x: np.ndarray, rising: bool) -> np.ndarray:
    x = np.clip(x, 0, 1)
    return np.sin(x * np.pi / 2) if rising else np.cos(x * np.pi / 2)


def _ramp(idx: np.ndarray, a: int, b: int, rising: bool) -> np.ndarray:
    """Gain at the sample positions ``idx``: constant before a, equal-power ramp a..b, constant after."""
    x = (idx - a) / max(1, b - a)
    return _eq_power(x, rising)


BEAT_STRENGTH_MIN = 2.0  # on-beat transient energy vs. average, below this a passage counts as beatless


def _beat_strength(audio: np.ndarray, period: float) -> float:
    """How strongly transients sit on a beat grid of ``period`` (best phase), relative to average."""
    from .analysis import FINE_HOP, transient_envelope

    fl = transient_envelope(audio.mean(axis=1), SR)
    fps = SR / FINE_HOP
    n_beats = int((len(fl) / fps) // period) - 1
    if n_beats < 4 or fl.mean() <= 0:
        return 0.0
    beats = np.arange(n_beats) * period
    offs = np.arange(0, period, 0.002)
    pos = np.clip(((beats[None, :] + offs[:, None]) * fps).astype(int), 0, len(fl) - 1)
    return float(fl[pos].mean(axis=1).max() / fl.mean())


def _has_beat(t: TrackInput) -> bool:
    """Whether the analysed tempo is backed by a clear beat anywhere (looks at three 8-bar parts)."""
    audio = load_stereo(t.path)
    period = 60.0 / t.analysis.bpm
    n = min(len(audio), int(32 * period * SR))
    return any(_beat_strength(audio[i : i + n], period) >= BEAT_STRENGTH_MIN
               for i in (int(q * (len(audio) - n)) for q in (0.5, 0.25, 0.75)))


def _mix_tempo(tracks: list[TrackInput], warnings: list[str]) -> float:
    """Median tempo of the tracks; one without a clear beat has a guessed tempo and does not count."""
    if len(tracks) > 1:
        beat = [_has_beat(t) for t in tracks]
        if any(beat):
            warnings.extend(f"{t.title}: without a clear beat, its tempo ({t.analysis.bpm:g} BPM) is a guess, so it was "
                            "not used to choose the tempo of the mix." for t, ok in zip(tracks, beat) if not ok)
            tracks = [t for t, ok in zip(tracks, beat) if ok]
    return float(np.median([t.analysis.bpm for t in tracks]))


def _check_lengths(titles: list[str], nbars: list[int], trans: list[int], phrase_bars: int, slack: int = 0) -> None:
    """Raise an AutomixError when a track is more than ``slack`` bars too short for the blends around it."""
    advice = "Use shorter blends (a smaller --bars value) or leave this track out."
    last = len(titles) - 1
    for i, (title, n) in enumerate(zip(titles, nbars)):
        n_in = trans[i - 1] if i > 0 else 0
        n_out = trans[i] if i < last else 0
        if i < last and n + slack - n_out < phrase_bars:
            raise AutomixError(f"{title} ({max(0, n)} bars) is too short for a {n_out}-bar transition. {advice}")
        if 0 < i < last and _mix_out_bar(n + slack, n_out, phrase_bars) < n_in:
            # Its mix-out would start inside the incoming blend: three tracks would overlap.
            raise AutomixError(f"{title} ({n} bars) is too short for a {n_in}-bar blend in and a {n_out}-bar blend out. {advice}")
        if i == last and n + slack < n_in:
            raise AutomixError(f"{title} ({max(0, n)} bars) is too short for the {n_in}-bar blend into it. {advice}")


def _mix_out_bar(nbars: int, n_out: int, phrase_bars: int) -> int:
    """Last phrase boundary that leaves room for a blend of ``n_out`` bars."""
    return max(phrase_bars, ((nbars - n_out) // phrase_bars) * phrase_bars)


def _measure_offset_ms(a: np.ndarray, b: np.ndarray) -> float:
    """Lag (ms) that best aligns the broadband transients (kicks and snares) of two equal-length signals.

    Positive means b's beats land later than a's.
    """
    from .analysis import FINE_HOP, transient_envelope

    fa = transient_envelope(a.mean(axis=1), SR)
    fb = transient_envelope(b.mean(axis=1), SR)
    m = min(len(fa), len(fb))
    fa, fb = fa[:m] - fa[:m].mean(), fb[:m] - fb[:m].mean()
    fps = SR / FINE_HOP
    max_lag = int(0.05 * fps)
    c = correlate(fa, fb, mode="full", method="fft")
    mid = m - 1
    window = c[mid - max_lag : mid + max_lag + 1]
    return float(-(np.argmax(window) - max_lag) / fps * 1000)


def order_crate(tracks: list[TrackInput]) -> list[TrackInput]:
    """Order by BPM, then greedily prefer harmonically compatible neighbours."""
    rest = sorted(tracks, key=lambda t: t.analysis.bpm)
    out = [rest.pop(0)]
    rank = {"same": 0, "adjacent": 0, "relative": 1, "energy_boost": 2, "unknown": 3, "clash": 4}
    while rest:
        cur = out[-1]
        key_of = lambda t: t.camelot or t.analysis.camelot  # noqa: E731
        rest.sort(key=lambda t: (abs(t.analysis.bpm - cur.analysis.bpm) > 3, rank[compatibility(key_of(cur), key_of(t))], t.analysis.bpm))
        out.append(rest.pop(0))
    return out


def _transition(a: PlacedTrack, b: PlacedTrack, t_start: float, n_trans: int, period: float,
                a_audio: np.ndarray, b_audio: np.ndarray) -> Transition:
    """Describe the blend from ``a`` into ``b`` that starts at ``t_start``, with its measured beat alignment."""
    bar = 4 * period
    # Measure beat alignment over the whole overlap in 4-bar chunks; report the median,
    # so one irregular passage (e.g. an off-grid intro effect) does not dominate.
    ia0 = int(round((t_start - a.start) * SR))
    ib0 = int(round((t_start - b.start) * SR))
    if ib0 < 0:  # incoming downbeat at (or a hair before) sample 0: skip the first few samples of both
        ia0, ib0 = ia0 - ib0, 0
    chunk_bars = min(4, n_trans)  # short (clash) blends are measured too
    chunk = int(chunk_bars * bar * SR)
    chunks = []
    beatless = 0
    for c in range(n_trans // chunk_bars):
        ia, ib = ia0 + c * chunk, ib0 + c * chunk
        if ia + chunk <= len(a_audio) and ib + chunk <= len(b_audio):
            sa, sb = a_audio[ia : ia + chunk], b_audio[ib : ib + chunk]
            # Skip parts where either track has no clear beat (beatless intro, breakdown):
            # there is nothing to clash, and the measurement would only be noise.
            if _beat_strength(sa, period) < BEAT_STRENGTH_MIN or _beat_strength(sb, period) < BEAT_STRENGTH_MIN:
                beatless += 1
                continue
            chunks.append(round(_measure_offset_ms(sa, sb), 2))
    return Transition(
        from_title=a.title, to_title=b.title, start=t_start,
        bass_swap=t_start + n_trans // 2 * bar, end=t_start + n_trans * bar, bars=n_trans,
        key_relation=compatibility(a.camelot, b.camelot),
        measured_offset_ms=round(float(np.median(chunks)), 2) if chunks else None, chunk_offsets_ms=chunks,
        beatless_chunks=beatless, chunk_bars=chunk_bars,
    )


def render_mix(tracks: list[TrackInput], bpm: float | None = None, transition_bars: int = 16, phrase_bars: int = 8,
               target_rms: float = 0.18, samples: list | None = None, clash_bars: int | None = None,
               target_lufs: float | None = DEFAULT_TARGET_LUFS) -> MixResult:
    """Beat-matched mix of ``tracks`` in the given order.

    clash_bars: a shorter blend (even, >= 2) for transitions whose keys clash, so two clashing
        basslines overlap less (DJs cut quickly between clashing keys). None = same as transition_bars.
    target_lufs: integrated loudness of the master, reached with a true-peak limiter; None = no
        limiting, only scale the true peak to the ceiling.
    """
    if not tracks:
        raise ValueError("no tracks")
    if transition_bars < 2 or transition_bars % 2:
        raise ValueError("transition_bars must be an even number >= 2")
    if clash_bars is not None and (clash_bars < 2 or clash_bars % 2):
        raise ValueError("clash_bars must be an even number >= 2")
    # trans[i] = length in bars of the blend from track i into track i + 1.
    def _key(t):
        return t.camelot or t.analysis.camelot

    trans = [clash_bars if clash_bars and compatibility(_key(a), _key(b)) == "clash" else transition_bars
             for a, b in zip(tracks, tracks[1:])]
    titles = [t.title for t in tracks]
    # Find a track that is much too short before the slow part; the exact check follows on the stretched audio.
    _check_lengths(titles, [t.analysis.bars for t in tracks], trans, phrase_bars, slack=1)

    warnings: list[str] = [f"{t.title}: {w}" for t in tracks for w in t.analysis.warnings]
    target = bpm or _mix_tempo(tracks, warnings)
    period = 60.0 / target
    bar = 4 * period

    # 1) Stretch every track to the target tempo and re-measure its grid on the stretched audio.
    prepared = []
    for t in tracks:
        ratio = target / t.analysis.bpm
        if abs(ratio - 1) > MAX_STRETCH:
            warnings.append(f"{t.title}: tempo changed by {100 * (ratio - 1):+.1f} % (more than {MAX_STRETCH:.0%}); it may sound unnatural.")
        audio = time_stretch(load_stereo(t.path), ratio)
        # Match tracks by perceived loudness (BS.1770, gated) rather than RMS, so the level does not
        # jump at a blend between a dense master and a more open one; RMS only if LUFS is undefined.
        lufs = integrated_lufs(audio)
        if np.isfinite(lufs):
            audio *= 10 ** ((TRACK_LUFS - lufs) / 20)
        else:
            audio *= target_rms / _rms_loud(audio)
        expected = t.analysis.first_downbeat / ratio
        # Re-align the phase on the stretched audio (tempo is now exactly `period`): this
        # absorbs any time offset the stretcher introduces. It may report a later bar as
        # "first" if the stretch softens the very first kick, so keep the analysed bar numbering.
        first, per = _fit_downbeats(audio.mean(axis=1), SR, expected, period, window=0.02)
        first -= round((first - expected) / (4 * per)) * 4 * per
        nbars = int((len(audio) / SR - first) // (4 * per))
        prepared.append((t, ratio, audio, first, nbars))

    _check_lengths(titles, [p[4] for p in prepared], trans, phrase_bars)

    # 2) Lay out the timeline.
    placements = []  # [t, ratio, start_s, audio, first_downbeat_s, mix_out_bar]
    while prepared:
        t, ratio, audio, first, nbars = prepared.pop(0)
        i = len(placements)
        start = 0.0
        if i > 0:
            _, _, p_start, _, p_first, p_out = placements[-1]
            start = p_start + p_first + p_out * bar - first  # first downbeat on the previous track's mix-out bar
            if start < 0:
                # The part before the first downbeat is silent in the mix anyway: cut what does not fit.
                cut = min(len(audio), int(np.ceil(-start * SR)))
                audio = audio[cut:]
                first -= cut / SR
                start += cut / SR
        out_bar = _mix_out_bar(nbars, trans[i], phrase_bars) if i < len(trans) else nbars
        placements.append([t, ratio, start, audio, first, out_bar])

    # 3) Render with band-split, bass-swap transitions.
    ends = [start + first + (out_bar + trans[i]) * bar if i < len(trans) else start + len(audio) / SR
            for i, (_, _, start, audio, first, out_bar) in enumerate(placements)]
    total = int(np.ceil(max(ends) * SR)) + SR
    mix = np.zeros((total, 2), dtype=np.float32)

    transitions: list[Transition] = []
    placed: list[PlacedTrack] = []
    for i, (t, ratio, start, audio, first, out_bar) in enumerate(placements):
        s0 = int(round(start * SR))
        length = int(round(ends[i] * SR)) - s0
        # In parts of 30 s, filtered with a second of context on both sides (the filters settle within
        # milliseconds): the float64 bands of a whole track would take a gigabyte.
        for c0 in range(0, length, 30 * SR):
            c1 = min(length, c0 + 30 * SR)
            a0, a1 = max(0, c0 - SR), min(length, c1 + SR)
            seg = np.zeros((a1 - a0, 2))
            part = audio[a0:a1]
            seg[: len(part)] = part
            low, high = (band[c0 - a0 : c1 - a0] for band in _split(seg))
            idx = np.arange(c0, c1)
            g_low = np.ones(c1 - c0)
            g_high = np.ones(c1 - c0)
            # Incoming: highs rise over the first half, bass enters at the swap (1-bar ramp).
            if i > 0:
                half = trans[i - 1] // 2
                a = int(round(first * SR))
                g_high *= _ramp(idx, a, a + int(half * bar * SR), rising=True)
                g_low *= _ramp(idx, a + int(half * bar * SR), a + int((half + 1) * bar * SR), rising=True)
            # Outgoing: bass leaves at the swap, highs fall over the second half.
            if i < len(trans):
                half = trans[i] // 2
                m = int(round((first + out_bar * bar) * SR))
                g_low *= _ramp(idx, m + int(half * bar * SR), m + int((half + 1) * bar * SR), rising=False)
                g_high *= _ramp(idx, m + int(half * bar * SR), m + int(trans[i] * bar * SR), rising=False)
            mix[s0 + c0 : s0 + c1] += low * g_low[:, None] + high * g_high[:, None]

        uncertain = not t.camelot and t.analysis.key_confidence < UNSURE_BELOW
        placed.append(PlacedTrack(
            title=t.title, start=start, first_downbeat=start + first, end=ends[i], bpm_original=t.analysis.bpm,
            stretch_pct=round(100 * (ratio - 1), 2), camelot=_key(t),
            camelot_source="metadata" if t.camelot else f"estimated ({t.analysis.key_confidence:.0%} confidence)",
            camelot_estimated=t.analysis.camelot, license=t.license,
            camelot_uncertain=uncertain, camelot_alternative=t.analysis.key_alternative if uncertain else "",
        ))
        if i > 0:
            _, _, a_start, a_audio, a_first, a_out = placements[i - 1]
            transitions.append(_transition(placed[i - 1], placed[i], a_start + a_first + a_out * bar, trans[i - 1], period,
                                           a_audio, audio))
            placements[i - 1][3] = a_audio = None  # not needed any more: free it

    # 4) Samples (loops / one-shots) on top of the blended tracks, before mastering.
    placed_samples = []
    if samples:
        from .samples import render_samples

        mix, placed_samples = render_samples(mix, samples, target, placed, transitions, warnings)
        for ps in placed_samples:
            warnings.extend(f"sample {ps.title}: {n}" for n in ps.notes if "unnatural" in n or "cut" in n)

    # 5) Master: loudness target with a true-peak limiter (see master.py).
    mix, report = master(mix, target_lufs=target_lufs, in_place=True)
    if target_lufs is not None and report.lufs < target_lufs - 0.5:
        warnings.append(f"master: reached {report.lufs:.1f} LUFS, not {target_lufs:g}: louder would need more than "
                        f"{report.max_reduction_db:.0f} dB of limiting, which crushes the drums.")
    return MixResult(audio=mix, bpm=round(target, 2), tracks=placed, transitions=transitions,
                     warnings=warnings, samples=placed_samples, master=report, sources=tracks, bpm_exact=target)
