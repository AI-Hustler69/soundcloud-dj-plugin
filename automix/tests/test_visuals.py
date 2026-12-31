"""Visuals: drum detection, the mix plan, reel selection and an end-to-end render (synthetic audio only)."""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from automix.ffmpeg import AutomixError, ffmpeg_exe
from automix.visuals import (ANALYSIS_SR, RMAX, RSTEPS, Features, Plan, Renderer, TrackSpan, _bounded_map, _drawable,
                             _has_glyph, _hsv, _text_sprite, analyse, load_plan, pick_reel_window, render_visuals)

FPS = 30


def _tool(name):
    """ffmpeg or ffprobe from where automix finds it: Homebrew's ffmpeg-full is not on PATH."""
    exe = Path(ffmpeg_exe())
    beside = exe.with_name(name + exe.suffix)
    return str(beside) if beside.is_file() else name


SR = ANALYSIS_SR


def _drums(seconds=8.0, kick_every=0.6, snare_at=(1.3, 3.1, 5.2), hat_every=0.15):
    t = np.arange(int(seconds * SR)) / SR
    y = np.zeros_like(t)
    kicks = np.arange(0.3, seconds - 0.3, kick_every)
    for k in kicks:
        i = int(k * SR)
        n = int(0.25 * SR)
        tt = np.arange(n) / SR
        y[i : i + n] += 0.8 * np.sin(2 * np.pi * (55 + 60 * np.exp(-tt * 40)) * tt) * np.exp(-tt * 12)
    rng = np.random.default_rng(0)
    from scipy.signal import butter, sosfilt

    hp = butter(4, 7500, "highpass", fs=SR, output="sos")
    bp = butter(4, [1500, 4000], "bandpass", fs=SR, output="sos")
    snare_at = tuple(s for s in snare_at if s < seconds - 0.2)
    for s in snare_at:
        i, n = int(s * SR), int(0.15 * SR)
        y[i : i + n] += 0.9 * sosfilt(bp, rng.standard_normal(n)) * np.exp(-np.arange(n) / SR * 25)
    hats = np.arange(0.1, seconds - 0.1, hat_every)
    for h in hats:
        i, n = int(h * SR), int(0.03 * SR)
        y[i : i + n] += 0.3 * sosfilt(hp, rng.standard_normal(n)) * np.exp(-np.arange(n) / SR * 120)
    return y.astype(np.float32), kicks, np.array(snare_at), hats


def _peaks(env, thr=0.6):
    up = np.nonzero((env[1:] >= thr) & (env[:-1] < thr))[0] + 1
    return up / FPS


def test_kicks_snares_and_hats_are_told_apart():
    y, kicks, snares, hats = _drums()
    f = analyse(y, FPS)
    assert f.n == pytest.approx(len(y) / SR * FPS, abs=1)
    kp = _peaks(f.kick)
    # every kick is found within 2 frames, and the kick envelope does not fire on snares alone
    assert all(np.min(np.abs(kp - k)) <= 2 / FPS for k in kicks[1:])
    sp = f.snare_hits / FPS
    assert all(np.min(np.abs(sp - s)) <= 2 / FPS for s in snares)
    assert len(sp) <= len(snares) + 2
    hp = _peaks(f.hats, 0.5)
    assert len(hp) >= 0.6 * len(hats)


def test_quiet_audio_gives_calm_envelopes():
    y = (0.001 * np.random.default_rng(1).standard_normal(4 * SR)).astype(np.float32)
    f = analyse(y, FPS)
    assert f.energy.mean() < 1.2 and np.isfinite(f.kick).all()


def _mix_json(tmp_path):
    d = {"bpm": 174.0,
         "tracks": [{"title": "Alpha", "first_downbeat": 0.5}, {"title": "Beta", "first_downbeat": 20.0},
                    {"title": "Gamma", "first_downbeat": 45.0}],
         "transitions": [{"start": 20.0, "end": 25.0, "bass_swap": 22.5},
                         {"start": 45.0, "end": 50.0, "bass_swap": 47.5}]}
    p = tmp_path / "mix.json"
    p.write_text(json.dumps(d))
    return p


def test_plan_colours_and_titles_follow_the_mix(tmp_path):
    plan = load_plan(_mix_json(tmp_path))
    a, b, m = plan.colour_at(10.0)
    assert a == b and m == 0.0  # inside track 1
    a, b, m = plan.colour_at(22.5)
    assert a != b and m == pytest.approx(0.5)  # halfway through the first blend
    assert plan.title_at(10.0)[0] == "Alpha"
    assert plan.title_at(24.0)[0] == "Alpha"  # the new title appears when the blend is over
    t, since = plan.title_at(26.0)
    assert t == "Beta" and since == pytest.approx(1.0)
    assert load_plan(None).title_at(5.0) == ("", 5.0)


def test_a_hand_written_mix_json_is_forgiving(tmp_path):
    p = tmp_path / "m.json"
    d = {"tracks": [{"title": " One\nmore\tline "}, {"first_downbeat": "200.5"}],
         "transitions": [{"start": 200.5, "end": 222}]}  # no bpm, no bass_swap, no second title
    p.write_text(json.dumps(d), encoding="utf-8-sig")  # with a BOM, as Windows editors save it
    plan = load_plan(p)
    assert [t.title for t in plan.tracks] == ["One more line", ""]
    assert plan.tracks[1].start == 200.5 and plan.bass_swaps == [] and plan.bpm is None


@pytest.mark.parametrize("text,message", [
    ("[]", "must look like"),
    ('{"tracks": ["One"]}', "must look like"),
    ('{"tracks": [}', "line 1"),
    ('{"tracks": [{"title": "a"}, {"title": "b"}]}', '"first_downbeat" in seconds.*track 2'),
    ('{"tracks": [{}, {"first_downbeat": 9}, {"first_downbeat": 20}], "transitions": [{"start": 20, "end": 25}]}',
     "3 tracks and 1 transitions"),
    ('{"tracks": [{}, {"first_downbeat": 9}], "transitions": [{"start": "3:25", "end": 25}]}', '"start" in seconds'),
])
def test_a_wrong_mix_json_is_explained(tmp_path, text, message):
    p = tmp_path / "m.json"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(AutomixError, match=message):
        load_plan(p)


def test_mix_json_that_is_missing_or_not_utf8(tmp_path):
    with pytest.raises(AutomixError, match="could not be opened"):
        load_plan(tmp_path / "nope.json")
    (tmp_path / "m.json").write_text("{}", encoding="utf-16")
    with pytest.raises(AutomixError, match="UTF-8"):
        load_plan(tmp_path / "m.json")


@pytest.mark.parametrize("text", ["Short", "Artist - Title (Someone Remix) " * 2, "Artist - Title (Someone Remix) " * 9,
                                  "W" * 200])
def test_long_titles_stay_inside_the_picture_and_readable(text):
    size, max_w = 35, 464
    one = _text_sprite("Short", size, max_w=max_w, lines=2)
    spr = _text_sprite(text, size, max_w=max_w, lines=2)
    assert spr.shape[1] <= max_w + 2 * (size // 4) + 2
    assert spr.shape[0] <= 2.6 * one.shape[0]  # two lines at most
    ink = np.flatnonzero(spr[:, :, 0].max(axis=1) > 0.5)
    assert ink[-1] - ink[0] >= (12 if text == "Short" else 0.55 * size)


def test_characters_without_a_glyph_are_left_out_not_drawn_as_boxes():
    text, file, lost = _drawable("Drift\n\U0001f525 \ufe0f(Remix)\u200d")
    assert text == "Drift (Remix)" and lost == "\U0001f525"
    assert _has_glyph(file, "A") and not _has_glyph(file, "\U0001f525")
    assert _drawable("P\u0159\u00edli\u0161")[0] in ("P\u0159\u00edli\u0161", "Prilis")  # Czech, or its plain form
    assert _text_sprite("\U0001f525", 35).max() == 0  # nothing left to draw: no crash


def test_a_missing_letter_takes_its_vowel_signs_along(monkeypatch):
    monkeypatch.setattr("automix.visuals._has_glyph", lambda file, ch: ch in " Mix\u0e31\u0e35")
    assert _drawable("\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35 Mix")[0] == "Mix"  # Thai signs without their letters


def test_a_font_without_an_empty_box_keeps_the_spaces(monkeypatch):
    class Blank:
        def getmask(self, ch):
            return b"" if ch in " \U0010ffff" else ch.encode()

    monkeypatch.setattr("automix.visuals._load_font", lambda file, size: Blank())
    assert _has_glyph("blank-notdef.ttf", " ") and _has_glyph("blank-notdef.ttf", "A")


def test_reel_window_starts_eight_bars_before_the_strongest_drop():
    plan = Plan(tracks=[TrackSpan("a", 0, 0.1)], bpm=174.0, bass_swaps=[30.0, 60.0])
    n = 100 * FPS
    energy = np.full(n, 0.3, np.float32)
    energy[60 * FPS : 80 * FPS] = 1.0  # the drop at 60 s is the big one
    z = np.zeros(n, np.float32)
    f = Features(FPS, z, z, z, z, energy, np.array([], int))
    start = pick_reel_window(plan, f, 20.0)
    assert start == pytest.approx(60.0 - 8 * 240 / 174, abs=1e-6)
    # without a plan, the loudest window wins
    s2 = pick_reel_window(Plan(), f, 20.0)
    assert 55.0 <= s2 <= 65.0


def test_frame_reacts_to_the_kick_and_is_deterministic():
    r = Renderer(160, 96)
    args = dict(t=1.0, phase=2.0, travel=0.5, sn=0.0, hh=0.2, bass=0.5, en=0.5, hue_a=0.5, hue_b=0.5, mix=0.0,
                wave_ages=[], title=None, progress=0.3)
    calm = r.frame(k=0.0, **args)
    hit = r.frame(k=1.0, **args)
    assert calm.shape == (96, 160, 3) and calm.dtype == np.uint8
    centre = (slice(30, 66), slice(62, 98))
    assert hit[centre].mean() > calm[centre].mean() + 10
    assert np.array_equal(r.frame(k=0.0, **args), calm)  # no hidden state


def _plain_frame(r, t, phase, travel, k, sn, hh, bass, en, hue_a, hue_b, mix, wave_ages, title, progress):
    """The look written down plainly, whole picture at a time in float: what Renderer.frame must match."""
    from scipy.ndimage import gaussian_filter, map_coordinates

    w, h, s, rr = r.w, r.h, min(r.w, r.h), r.rr
    c = _hsv(hue_a, 0.85, 1.0) * (1 - mix) + _hsv(hue_b, 0.85, 1.0) * mix
    c2 = _hsv(((hue_a if mix < 0.5 else hue_b) + 0.5) % 1, 0.6, 1.0)
    # orb, shockwaves and flash over the radius
    radius = 0.16 * (1 + 0.42 * k)
    prof = np.outer(np.exp(-((rr - radius) / (0.010 + 0.022 * k)) ** 2) * (0.7 + 0.8 * k), 0.55 * c + 0.6 * k * c2 + 0.25)
    prof += np.outer(np.clip(1 - rr / radius, 0, 1) ** 2 * (0.25 + 0.9 * k), c)
    for age in wave_ages:
        ring = np.exp(-((rr - 0.16 - age * 0.95) / (0.006 + 0.02 * age)) ** 2) * (1 - age / 1.1) ** 2
        prof += np.outer(ring, 0.8 * c + 0.35 * c2 + 0.15)
    prof += np.outer(0.14 * sn * r.vign, 0.5 + 0.5 * c)
    shift = (0.012 * hh * (RSTEPS - 1) / RMAX * r.rip).astype(int) if hh > 0.05 else 0
    img = prof[np.clip(r.ridx + shift, 0, RSTEPS - 1)]
    # tunnel
    rings = (0.5 + 0.5 * np.cos(9 * r.logr - phase)) ** 2 * r.vign * (0.22 + 0.9 * en + 0.45 * bass)
    arms = 0.55 + 0.45 * (r.cosb * math.cos(0.35 * phase) + r.sinb * math.sin(0.35 * phase))
    img = (img + np.outer(rings[r.ridx] * arms, 0.85 * c)).reshape(h, w, 3)
    big = img.copy()
    # particles, each a small cross
    rho = (r.p_rho0 + r.p_spd * travel) % 1.08 + 0.02
    bright = (0.15 + 1.6 * hh) * (0.6 + 0.4 * np.sin(r.p_tw + 9 * t)) * np.clip(rho * 3, 0, 1)
    for x, y, b in zip((w / 2 + rho * r.p_cos * s * 0.9).astype(int), (h / 2 + rho * r.p_sin * s * 0.9).astype(int), bright):
        if 1 <= x < w - 1 and 1 <= y < h - 1:
            for dx, dy, weight in ((0, 0, 1), (1, 0, 0.5), (-1, 0, 0.5), (0, 1, 0.5), (0, -1, 0.5)):
                img[y + dy, x + dx] += b * weight * (0.55 + 0.45 * c2)
    # bloom
    def bright(x):
        return np.maximum(x - 0.25, 0) * 0.9

    small = bright(big[1::4, 1::4])
    block = small.repeat(4, axis=0).repeat(4, axis=1)
    sparks = bright(big[1::4, 1::4].repeat(4, axis=0).repeat(4, axis=1) + (img - big)) - block
    small = small + sparks.reshape(h // 4, 4, w // 4, 4, 3).mean(axis=(1, 3))
    small = gaussian_filter(small, (2, 2, 0), mode="nearest", truncate=3)
    at = np.meshgrid((np.arange(h) - 1.5) / 4, (np.arange(w) - 1.5) / 4, indexing="ij")
    glow = np.stack([map_coordinates(small[:, :, j], at, order=1, mode="nearest") for j in range(3)], axis=2)
    img = 1 - np.exp(-1.9 * (img + glow))
    for spr, x, y, alpha, colour in r._texts(title, c):
        r._blit(img, spr, x, y, alpha, colour)
    img[h - max(2, h // 180) :, : int(w * progress)] = 0.35 + 0.65 * c
    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


@pytest.mark.parametrize("w,h", [(160, 96), (96, 160), (120, 120)])
def test_the_fast_renderer_matches_the_plain_look(w, h):
    r = Renderer(w, h, header="DJ TEST")
    u = np.random.default_rng(3).uniform
    for i in range(8):
        args = dict(t=u(0, 3000), phase=u(0, 9000), travel=u(0, 900), k=u() * (i % 4 > 0), sn=u(), hh=[0, 0.03, u(), 1][i % 4],
                    bass=u(0, 1.2), en=u(0, 1.2), hue_a=u(), hue_b=u(), mix=u() * (i % 2), wave_ages=list(u(0, 1.1, i % 5)),
                    title=[None, ("Some title", u(0, 10))][i % 2], progress=u())
        diff = np.abs(r.frame(**args).astype(int) - _plain_frame(r, **args))
        assert diff.max() <= 1, f"frame {i}: off by {diff.max()} of 255"


def test_a_bright_particle_has_a_round_halo_without_steps():
    r = Renderer(160, 96)
    r.p_rho0, r.p_spd = np.array([0.5], np.float32), np.zeros(1, np.float32)
    r.p_cos, r.p_sin, r.p_tw = (np.array([v], np.float32) for v in (1.0, 0.0, math.pi / 2))
    prof, tun_r = np.zeros((3, RSTEPS), np.float32), np.zeros(RSTEPS, np.float32)
    at, weight = r._particles(0.0, 0.0, 1.0)
    glow = r._glow(prof, tun_r, None, 0, 0, np.zeros(3), at, weight * 4, np.ones(3, np.float32))[0]
    peak = glow.max()
    assert peak > 0
    assert np.abs(np.diff(glow, axis=1)).max() < 0.12 * peak  # a box blur jumps by the full height at its edge
    y, x = np.unravel_index(glow.argmax(), glow.shape)
    assert glow[y, x + 12] > 1.5 * glow[y + 3, x + 12] > 0  # weaker in the corner than on the side: round


@pytest.mark.parametrize("workers", [1, 2])
def test_render_reel_end_to_end(tmp_path, workers):
    y, *_ = _drums(seconds=2.5)
    wav = tmp_path / "mix.wav"
    sf.write(wav, np.stack([y, y], 1), SR)
    out = tmp_path / "reel.mp4"
    res = render_visuals(str(wav), str(out), fmt="reel", header="TEST", stills=2, workers=workers,
                         start=0.5, duration=1.5)
    assert res.frames == 45 and res.size == (1080, 1920) and len(res.stills) == 2
    probe = subprocess.run([_tool("ffprobe"), "-v", "error", "-show_entries", "stream=codec_type,width,height,color_space,color_range",
                            "-show_entries", "format=duration", "-of", "json", str(out)],
                           capture_output=True, text=True, check=True)
    info = json.loads(probe.stdout)
    v = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    assert (v["width"], v["height"]) == (1080, 1920)
    assert (v["color_space"], v["color_range"]) == ("bt709", "tv")
    assert any(s["codec_type"] == "audio" for s in info["streams"])
    assert float(info["format"]["duration"]) == pytest.approx(1.5, abs=0.15)


def _wav(tmp_path, seconds=2.0):
    wav = tmp_path / "a.wav"
    sf.write(wav, _drums(seconds=seconds)[0], SR)
    return str(wav)


@pytest.mark.parametrize("options,message", [
    ({"fmt": "cinema"}, "format must be one of"),
    ({"start": 99.0}, "audio is 2.0 s long"),
    ({"fps": 0}, "--fps"),
    ({"duration": -5}, "--duration"),
])
def test_bad_arguments_are_explained(tmp_path, options, message):
    with pytest.raises(AutomixError, match=message):
        render_visuals(_wav(tmp_path), str(tmp_path / "x.mp4"), workers=1, **options)


def test_the_video_has_the_colours_that_were_drawn(tmp_path, monkeypatch):
    green = np.full((540, 540, 3), (64, 255, 38), np.uint8)
    monkeypatch.setattr(Renderer, "frame", lambda self, *job: green)
    out = tmp_path / "x.mp4"
    render_visuals(_wav(tmp_path), str(out), fmt="square", workers=1, duration=0.2)
    # decode the way a player does: BT.709, as the file says
    rgb = subprocess.run([_tool("ffmpeg"), "-v", "error", "-i", str(out), "-frames:v", "1", "-vf",
                          "scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    pixel = np.frombuffer(rgb, np.uint8).reshape(1080, 1080, 3)[540, 540].astype(int)
    assert np.abs(pixel - (64, 255, 38)).max() <= 4, pixel


def test_a_missing_or_unreadable_audio_file_is_named(tmp_path):
    with pytest.raises(AutomixError, match="not found.*nope.wav"):
        render_visuals(str(tmp_path / "nope.wav"), str(tmp_path / "x.mp4"))
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"this is not audio")
    with pytest.raises(AutomixError, match="could not read the audio.*bad.wav"):
        render_visuals(str(bad), str(tmp_path / "x.mp4"))


def test_the_audio_file_is_never_the_output(tmp_path):
    wav = _wav(tmp_path)
    before = open(wav, "rb").read()
    with pytest.raises(AutomixError, match="overwrite"):
        render_visuals(wav, wav, workers=1)
    assert open(wav, "rb").read() == before


def test_places_that_cannot_be_written_are_named(tmp_path):
    wav = _wav(tmp_path)
    (tmp_path / "folder").mkdir()
    with pytest.raises(AutomixError, match="is a folder"):
        render_visuals(wav, str(tmp_path / "folder"), workers=1)
    with pytest.raises(AutomixError, match="could not be created"):
        render_visuals(wav, str(tmp_path / "a.wav" / "x.mp4"), workers=1)
    (tmp_path / "x_still_1.png").mkdir()
    with pytest.raises(AutomixError, match="x_still_1.png could not be written"):
        render_visuals(wav, str(tmp_path / "x.mp4"), fmt="square", workers=1, duration=0.2, stills=1)
    assert not list(tmp_path.glob("*.mp4"))


def test_an_encoder_error_shows_its_reason_and_keeps_the_old_video(tmp_path):
    out = tmp_path / "x.mp4"
    out.write_bytes(b"older video")
    with pytest.raises(AutomixError, match="could not write the video.*nope"):
        render_visuals(_wav(tmp_path), str(out), fmt="square", preset="nope", workers=1)
    assert out.read_bytes() == b"older video"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.wav", "x.mp4"]


def test_frames_do_not_pile_up_while_the_encoder_is_slow():
    running, most = set(), 0

    class Job:
        def __init__(self, batch):
            self.batch = batch

        def result(self):
            running.discard(self.batch)
            return self.batch

    def submit(_fn, batch):
        nonlocal most
        running.add(batch)
        most = max(most, len(running))
        return Job(batch)

    assert list(_bounded_map(submit, list(range(50)), 4)) == list(range(50))
    assert most == 4
