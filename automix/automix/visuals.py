"""Audio-reactive visuals for a finished mix: a YouTube video of the whole set, or a vertical reel.

The look reacts to the drums separately, the way a VJ patches a "sender" on each instrument:
  kick  -> the centre orb swells and its rim glows
  snare -> a shockwave ring leaves the orb, plus a short flash
  hats  -> particles sparkle and speed up
  bass  -> drives the tunnel in the background
Each track of the mix gets its own colour (crossfaded during blends) and its title, taken from the
JSON report that ``automix mix`` writes next to the mix.

Everything is computed with numpy and encoded by ffmpeg; no GPU, no network, no third-party visuals.
Frames are rendered at a reduced internal size and scaled up by ffmpeg (the glow-heavy look hides it).
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from .ffmpeg import AutomixError, error_text, ffmpeg_exe, run_ffmpeg

FORMATS = {  # name: (output size, internal render size)
    "youtube": ((1920, 1080), (960, 540)),
    "reel": ((1080, 1920), (540, 960)),
    "square": ((1080, 1080), (540, 540)),
}
PALETTES = {  # hue sequence (0..1) cycled per track
    "neon": [0.55, 0.83, 0.33, 0.08, 0.72, 0.47, 0.95, 0.15],
    "ice": [0.55, 0.6, 0.5, 0.66, 0.52, 0.58],
    "fire": [0.02, 0.08, 0.95, 0.11, 0.0, 0.06],
    "toxic": [0.3, 0.22, 0.38, 0.45, 0.27],
}
ANALYSIS_SR = 22050


# ---------------------------------------------------------------------------------------- audio

def decode(path: str | Path, sr: int = ANALYSIS_SR, start: float = 0.0, duration: float | None = None) -> np.ndarray:
    """Mono float32 audio through ffmpeg (any format ffmpeg reads, including the audio of a video)."""
    if not Path(path).is_file():
        raise AutomixError(f"The audio file was not found: {path}")
    cmd = []
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if duration:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    raw = run_ffmpeg(cmd, f"read the audio of {path}").stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


@dataclass
class Features:
    fps: int
    kick: np.ndarray  # 0..1 per frame, fast attack, short decay
    snare: np.ndarray
    hats: np.ndarray
    bass: np.ndarray  # smoothed low-band level
    energy: np.ndarray  # smoothed overall level
    snare_hits: np.ndarray  # frame indices of snare onsets (for shockwaves)

    @property
    def n(self) -> int:
        return len(self.kick)


def _band_flux(logS: np.ndarray, freqs: np.ndarray, lo: float, hi: float) -> np.ndarray:
    sel = (freqs >= lo) & (freqs < hi)
    d = np.diff(logS[sel], axis=1, prepend=logS[sel][:, :1])
    return np.maximum(d, 0).mean(axis=0)


def _normalise(x: np.ndarray, fps: int, window_s: float = 8.0) -> np.ndarray:
    """Scale by a running local level so quiet and loud passages both react, then clip to 0..1."""
    from scipy.ndimage import uniform_filter1d

    local = uniform_filter1d(x, size=max(1, int(window_s * fps)), mode="nearest")
    ref = np.percentile(x, 98) if len(x) else 1.0
    return np.clip(x / (2.5 * np.maximum(local, 0.15 * ref) + 1e-9), 0, 1)


def _envelope(x: np.ndarray, fps: int, decay_s: float) -> np.ndarray:
    """Instant attack, exponential decay (a peak follower), like a VU meter with a fast release."""
    d = math.exp(-1.0 / (fps * decay_s))
    out = np.empty_like(x)
    v = 0.0
    for i, s in enumerate(x):
        v = s if s > v else v * d
        out[i] = v
    return out


def analyse(audio: np.ndarray, fps: int = 30, sr: int = ANALYSIS_SR) -> Features:
    """Per-frame drum envelopes from the mixed audio (no stems needed)."""
    import librosa
    from scipy.ndimage import uniform_filter1d

    hop = sr / fps
    n_frames = int(len(audio) / hop)
    if n_frames < 2:
        raise AutomixError("The audio is too short for a video.")
    # Resample the STFT grid onto exact video frames: compute with an integer hop, then interpolate.
    ihop = int(round(hop))
    S = np.abs(librosa.stft(audio, n_fft=2048, hop_length=ihop, center=True)) ** 2
    logS = np.log1p(1e3 * S / (S.max() + 1e-12))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    grid = np.arange(n_frames) * hop / ihop

    def at_frames(v: np.ndarray) -> np.ndarray:
        return np.interp(grid, np.arange(len(v)), v).astype(np.float32)

    kick = at_frames(_band_flux(logS, freqs, 35, 120))
    snare = at_frames(_band_flux(logS, freqs, 1200, 4500))
    hats = at_frames(_band_flux(logS, freqs, 7000, 14000))
    # the kick band also carries the bassline; subtract its slow part so only hits remain
    kick = np.maximum(0, kick - uniform_filter1d(kick, size=max(3, fps // 3), mode="nearest"))
    snare = np.maximum(0, snare - 0.6 * uniform_filter1d(snare, size=max(3, fps // 3), mode="nearest"))
    k, s, h = (_normalise(v, fps) for v in (kick, snare, hats))
    rms = at_frames(np.sqrt(S.mean(axis=0)))
    low = at_frames(np.sqrt(S[(freqs >= 30) & (freqs < 150)].mean(axis=0)))
    energy = uniform_filter1d(np.clip(rms / (np.percentile(rms, 95) + 1e-12), 0, 1.2), size=max(1, fps // 2))
    bass = uniform_filter1d(np.clip(low / (np.percentile(low, 95) + 1e-12), 0, 1.2), size=max(1, fps // 4))
    # snare onsets: frames where the raw snare value crosses a threshold from below, at least 1/6 s apart
    hits, last = [], -fps
    for i in range(1, len(s)):
        if s[i] >= 0.55 and s[i - 1] < 0.55 and i - last > fps // 6:
            hits.append(i)
            last = i
    return Features(fps, _envelope(k, fps, 0.12), _envelope(s, fps, 0.16), _envelope(h, fps, 0.07),
                    bass.astype(np.float32), energy.astype(np.float32), np.array(hits, dtype=int))


# ---------------------------------------------------------------------------------- the mix plan

@dataclass
class TrackSpan:
    title: str
    start: float  # mix seconds where it becomes the main track (its first downbeat)
    hue: float


@dataclass
class Plan:
    tracks: list[TrackSpan] = field(default_factory=list)
    blends: list[tuple[float, float]] = field(default_factory=list)  # (start, end) of each transition
    bpm: float | None = None
    bass_swaps: list[float] = field(default_factory=list)

    def colour_at(self, t: float) -> tuple[float, float, float]:
        """(hue_a, hue_b, mix) for time t: during a blend the colour moves from one track to the next."""
        if not self.tracks:
            return 0.55, 0.55, 0.0
        i = max(0, sum(1 for tr in self.tracks if tr.start <= t) - 1)
        for k, (a, b) in enumerate(self.blends):
            if a <= t < b and k + 1 < len(self.tracks):
                return self.tracks[k].hue, self.tracks[k + 1].hue, (t - a) / max(1e-6, b - a)
        return self.tracks[i].hue, self.tracks[i].hue, 0.0

    def title_at(self, t: float) -> tuple[str, float] | None:
        """Current title and seconds since it started, once its blend is over (or from the start)."""
        best = None
        for k, tr in enumerate(self.tracks):
            shown = tr.start if k == 0 else (self.blends[k - 1][1] if k - 1 < len(self.blends) else tr.start)
            if shown <= t:
                best = (tr.title, t - shown)
        return best


def load_plan(mix_json: str | Path | None, palette: str = "neon") -> Plan:
    """The plan from the report of ``automix mix``, or from a hand-written JSON of the same shape."""
    hues = PALETTES.get(palette, PALETTES["neon"])
    if not mix_json:
        return Plan(tracks=[TrackSpan("", 0.0, hues[0])])
    try:
        d = json.loads(Path(mix_json).read_text(encoding="utf-8-sig"))  # -sig: Windows editors may add a BOM
    except OSError as e:
        raise AutomixError(f"The mix JSON could not be opened: {mix_json} ({e.strerror}).") from e
    except UnicodeDecodeError as e:
        raise AutomixError(f"The mix JSON is not UTF-8 text. Save it again as UTF-8: {mix_json}") from e
    except json.JSONDecodeError as e:
        raise AutomixError(f"The mix JSON has a typing error at line {e.lineno}, column {e.colno}: {e.msg}.") from e
    rows = [d.get(key) or [] for key in ("tracks", "transitions")] if isinstance(d, dict) else [None, None]
    if not all(isinstance(r, list) and all(isinstance(x, dict) for x in r) for r in rows):
        raise AutomixError('The mix JSON must look like {"bpm": 174, "tracks": [{"title": "...", "first_downbeat": 0}], '
                           '"transitions": [{"start": 200, "end": 222}]}.')
    tracks, transitions = rows
    if tracks and transitions and len(transitions) != len(tracks) - 1:
        raise AutomixError(f"The mix JSON has {len(tracks)} tracks and {len(transitions)} transitions. List one transition "
                           f"for every change of track ({len(tracks) - 1}), or leave the transitions out.")

    def seconds(entry: dict, key: str, what: str) -> float:
        try:
            v = float(entry[key])
        except (KeyError, TypeError, ValueError):
            v = math.nan
        if not math.isfinite(v):
            raise AutomixError(f'The mix JSON needs "{key}" in seconds, for example 205.5, for {what}.')
        return v

    spans = [TrackSpan(" ".join(str(t.get("title") or "").split()),
                       seconds(t, "first_downbeat", f"track {i + 1}") if i else 0.0, hues[i % len(hues)])
             for i, t in enumerate(tracks)]
    blends = [(seconds(t, "start", f"transition {i + 1}"), seconds(t, "end", f"transition {i + 1}"))
              for i, t in enumerate(transitions)]
    swaps = [seconds(t, "bass_swap", f"transition {i + 1}")  # optional: only --reel-auto uses it
             for i, t in enumerate(transitions) if t.get("bass_swap") is not None]
    bpm = seconds(d, "bpm", "the mix") if d.get("bpm") else None
    return Plan(spans or [TrackSpan("", 0.0, hues[0])], blends, bpm, swaps)


def pick_reel_window(plan: Plan, feats: Features, duration: float) -> float:
    """Start time of the most energetic drop: a bass swap with the loudest following part.

    The reel starts 8 bars before the swap, so the build is in the clip. Without a plan, the loudest
    window with the most kick activity wins.
    """
    fps = feats.fps
    total = feats.n / fps

    def score(a: float, b: float) -> float:
        i, j = int(a * fps), int(min(total, b) * fps)
        return float(feats.energy[i:j].mean() + 0.5 * feats.kick[i:j].mean()) if j > i else -1.0

    if plan.bass_swaps and plan.bpm:
        lead = 8 * 240.0 / plan.bpm
        cands = [s for s in plan.bass_swaps if s - lead >= 0 and s - lead + duration <= total]
        if cands:
            best = max(cands, key=lambda s: score(s, s + duration - lead))
            return max(0.0, best - lead)
    step = max(1.0, duration / 4)
    starts = np.arange(0, max(0.0, total - duration) + 1e-9, step)
    return float(max(starts, key=lambda a: score(a, a + duration))) if len(starts) else 0.0


# ------------------------------------------------------------------------------------- renderer

def _hsv(h: float, s: float, v: float) -> np.ndarray:
    i = int(h * 6) % 6
    f = h * 6 - math.floor(h * 6)
    p, q, t = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
    return np.array([(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i], dtype=np.float32)


# In order of preference. The first ones cover Latin, Greek and Cyrillic; the others are there for Japanese,
# Chinese and Korean titles. Pillow looks up plain names in the font folders of the system.
_FONTS = {
    True: ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "NotoSans-Bold.ttf",
           "segoeuib.ttf"],
    False: ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "NotoSans-Regular.ttf",
            "segoeui.ttf"],
}
_FONTS_CJK = ["Arial Unicode.ttf", "NotoSansCJK-Bold.ttc", "NotoSansCJK-Regular.ttc", "YuGothB.ttc", "msgothic.ttc",
              "msyhbd.ttc", "malgunbd.ttf", "wqy-zenhei.ttc", "fonts-japanese-gothic.ttf"]
_FONT_DIRS = ["", "C:/Windows/Fonts/", "/Library/Fonts/", "/System/Library/Fonts/Supplemental/",
              "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/liberation/"]


@lru_cache(maxsize=256)
def _load_font(file: str | None, size: int):
    from PIL import ImageFont

    return ImageFont.truetype(file, size) if file else ImageFont.load_default(size)


@lru_cache(maxsize=None)
def _font_file(name: str) -> str | None:
    for d in _FONT_DIRS:
        try:
            _load_font(d + name, 20)
            return d + name
        except OSError:
            continue
    return None


@lru_cache(maxsize=4096)
def _has_glyph(file: str | None, ch: str) -> bool:
    if ch == " ":  # some fonts have a blank instead of an empty box
        return True
    font = _load_font(file, 20)
    return bytes(font.getmask(ch)) != bytes(font.getmask("\U0010ffff"))  # never a character: the font's empty box


def _drawable(text: str, bold: bool = True) -> tuple[str, str | None, str]:
    """(text, font file, what was left out): the text on one line, in the installed font that has most of its
    characters. A missing one becomes its plain form (a styled letter turns into a normal one) or is dropped,
    as emoji are, because it would show as an empty box."""
    text = " ".join(unicodedata.normalize("NFC", str(text or "")).split())
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" and not "\ufe00" <= ch <= "\ufe0f")
    best = None
    for name in _FONTS[bold] + _FONTS_CJK + [None]:
        file = _font_file(name) if name else None
        if name and not file:
            continue
        out, missing = [], []
        for ch in text:
            if missing and not out[-1] and unicodedata.category(ch)[0] == "M":
                out.append("")  # an accent or vowel sign goes with the letter it belongs to
                missing.append(ch)
                continue
            plain = ch if _has_glyph(file, ch) else "".join(
                p for p in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(p) and _has_glyph(file, p))
            out.append(plain)
            if not plain:
                missing.append(ch)
        if best is None or len(missing) < len(best[2]):
            best = (" ".join("".join(out).split()), file, "".join(missing))
        if not any(unicodedata.category(ch)[0] == "L" for ch in missing):  # only emoji and the like: good enough
            break
    return best


def _in_two(text: str, font, max_w: int) -> list[str] | None:
    """The text on two lines that fit, broken between artist and title if possible, else evenly."""
    for sep in (" - ", " – ", " — "):
        a, found, b = text.partition(sep)
        if found and max(font.getlength(a), font.getlength(b)) <= max_w:
            return [a, b]
    cuts = [(text[:i].strip(), text[i:].strip()) for i, ch in enumerate(text) if ch == " "]
    if not cuts:  # scripts without spaces
        cuts = [(text[:i], text[i:]) for i in range(1, len(text))]
    best = min(cuts, key=lambda c: max(map(font.getlength, c)), default=None)
    return list(best) if best and max(map(font.getlength, best)) <= max_w else None


def _shortened(text: str, font, max_w: int, lines: int) -> list[str]:
    """As many words as fit on the lines, with an ellipsis at the end."""
    out = []
    for left in range(lines, 0, -1):
        n = len(text)
        while n > 1 and font.getlength(text[:n].rstrip() + ("" if left > 1 else "...")) > max_w:
            n -= 1
        if left > 1:
            space = text.rfind(" ", 0, n + 1)
            n = space if space > 0 else n
        out.append(text[:n].strip() + ("" if left > 1 else "..."))
        text = text[n:].strip()
    return out


def _text_sprite(text: str, size: int, bold: bool = True, max_w: int | None = None, lines: int = 1,
                 align: str = "left") -> np.ndarray:
    """White text with a soft shadow as a float32 (h, w, 2) array: [:, :, 0] text, [:, :, 1] shadow.

    Text wider than ``max_w`` gets a smaller font, then a second line (if ``lines`` is 2), then an ellipsis."""
    from PIL import Image, ImageDraw, ImageFilter

    text, file, _ = _drawable(text, bold)
    if not text:
        return np.zeros((1, 1, 2), np.float32)
    font, rows = _load_font(file, size), [text]
    if max_w and font.getlength(text) > max_w:
        steps = [int(size * 0.92 ** i) for i in range(9)]  # down to about half
        fits = ([(z, [text]) for z in steps[1:5] if _load_font(file, z).getlength(text) <= max_w]
                or [(z, r) for z in steps if lines > 1 and (r := _in_two(text, _load_font(file, z), max_w))])
        size = fits[0][0] if fits else steps[8 if lines > 1 else 4]
        font = _load_font(file, size)
        rows = fits[0][1] if fits else _shortened(text, font, max_w, lines)
    text, gap = "\n".join(rows), size // 5
    l, t, r, b = ImageDraw.Draw(Image.new("L", (1, 1))).multiline_textbbox((0, 0), text, font=font, spacing=gap, align=align)
    pad = max(4, size // 4)
    w, h = int(r - l) + 2 * pad, int(b - t) + 2 * pad
    txt = Image.new("L", (max(1, w), max(1, h)), 0)
    ImageDraw.Draw(txt).multiline_text((pad - l, pad - t), text, font=font, fill=255, spacing=gap, align=align)
    shadow = txt.filter(ImageFilter.GaussianBlur(max(2, size // 8)))
    return np.stack([np.asarray(txt, np.float32) / 255, np.asarray(shadow, np.float32) / 255], axis=2)


RSTEPS = 2048  # resolution of the radial lookup tables (r from 0 to RMAX)
RMAX = 1.3
BAND = 20  # rows drawn at a time, a multiple of 4: small enough for the CPU cache (measured best of 4..40)
TONE_STEPS, TONE_MAX = 1 << 14, 3.0  # above TONE_MAX the tone curve is at 254 of 255 or more
_TONE = ((1.0 - np.exp(-1.9 * (np.arange(TONE_STEPS) + 0.5) * (TONE_MAX / TONE_STEPS))) * 255).astype(np.uint8)
# scaling the bloom up 4x: share of a pixel's own block and of the nearest neighbour block, per pixel in the block
_UPSCALE = [(np.float32(1 - f), np.float32(f)) for f in (0.375, 0.125, 0.125, 0.375)]


class Renderer:
    """Stateless frame renderer: everything that evolves (tunnel phase, particle travel, live shockwaves)
    is passed in, so frames can be rendered in any order or in parallel.

    Speed: every radially symmetric term (vignette, tunnel rings, orb, shockwaves, snare flash) is built
    as a 1-D profile over the radius each frame and looked up per pixel; the tunnel's spiral arms use
    the angle-sum identity on precomputed cos/sin tables. No transcendental function runs per pixel.
    Pixels are drawn in bands of a few rows, one colour channel at a time, into preallocated buffers that
    stay in the CPU cache, and the tone curve is a table that goes straight to 8 bits.
    """

    def __init__(self, w: int, h: int, seed: int = 7, header: str = ""):
        self.w, self.h = w, h
        s = min(w, h)
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        xs, ys = (x - w / 2) / s, (y - h / 2) / s
        r = np.sqrt(xs ** 2 + ys ** 2)
        th = np.arctan2(ys, xs)
        self.ridx = np.minimum((r / RMAX * (RSTEPS - 1)).astype(np.intp), RSTEPS - 1).ravel()
        b = 5.0 * th + 3.0 * np.log(r + 0.04)
        self.cosb, self.sinb = np.cos(b).ravel(), np.sin(b).ravel()
        self.rip = np.sin(12 * th).ravel()  # orb rim ripple pattern
        self.rr = np.linspace(0, RMAX, RSTEPS, dtype=np.float32)
        self.vign = np.clip(1.25 - 1.1 * self.rr, 0, 1) ** 1.5
        self.logr = np.log(self.rr + 0.04)
        rng = np.random.default_rng(seed)
        self.np = 700
        ang = rng.uniform(-math.pi, math.pi, self.np).astype(np.float32)
        self.p_cos, self.p_sin = np.cos(ang), np.sin(ang)
        self.p_rho0 = rng.uniform(0.0, 1.0, self.np).astype(np.float32)
        self.p_spd = rng.uniform(0.3, 1.0, self.np).astype(np.float32)
        self.p_tw = rng.uniform(0, 2 * math.pi, self.np).astype(np.float32)
        # the bloom only needs one pixel per 4x4 block: the same tables, thinned out
        self.bloom = w % 4 == 0 and h % 4 == 0
        g = np.arange(w * h).reshape(h, w)[1::4, 1::4].ravel()
        self.g_ridx, self.g_cosb, self.g_sinb, self.g_rip = (a[g] for a in (self.ridx, self.cosb, self.sinb, self.rip))
        # scales the rows of the bloom up 4x inside a band, by linear interpolation
        self.rows_up = np.zeros((BAND, BAND // 4 + 2), np.float32)
        for y in range(BAND):
            own, other = _UPSCALE[y % 4]
            self.rows_up[y, y // 4 + 1] = own
            self.rows_up[y, y // 4 + (0 if y % 4 < 2 else 2)] = other
        n = BAND * w
        self.buf = [np.empty(n, np.float32) for _ in range(3)]
        self.ibuf = [np.empty(n, np.intp) for _ in range(2)]
        self.ubuf = np.empty(n, np.uint8)
        self.sprites: dict[tuple, np.ndarray] = {}
        self.header = (_text_sprite(header, int(s * 0.045), max_w=int(w * 0.9), lines=2, align="center")
                       if header else None)

    def _sprite(self, key, text, size, bold=True, lines=1):
        if key not in self.sprites:
            self.sprites[key] = _text_sprite(text, size, bold, max_w=int(self.w * 0.86), lines=lines)
        return self.sprites[key]

    @staticmethod
    def _blit(img: np.ndarray, spr: np.ndarray, x: int, y: int, alpha: float, colour=(1.0, 1.0, 1.0)):
        if alpha <= 0.01:
            return
        h, w = spr.shape[:2]
        H, W = img.shape[:2]
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        s = spr[y0 - y : y1 - y, x0 - x : x1 - x]
        reg = img[y0:y1, x0:x1]
        reg *= 1 - 0.65 * alpha * s[..., 1:2]  # shadow darkens
        reg += alpha * s[..., 0:1] * np.asarray(colour, np.float32)

    def frame(self, t: float, phase: float, travel: float, k: float, sn: float, hh: float, bass: float,
              en: float, hue_a: float, hue_b: float, mix: float, wave_ages: list[float],
              title: tuple[str, float] | None, progress: float) -> np.ndarray:
        w, h = self.w, self.h
        ca, cb = _hsv(hue_a, 0.85, 1.0), _hsv(hue_b, 0.85, 1.0)
        c = ca * (1 - mix) + cb * mix
        c2 = _hsv((hue_a + 0.5) % 1 if mix < 0.5 else (hue_b + 0.5) % 1, 0.6, 1.0)
        rr = self.rr
        # --- radial profiles (1-D, cheap) ---
        tun_r = ((0.5 + 0.5 * np.cos(9.0 * self.logr - phase)) ** 2 * self.vign
                 * (0.22 + 0.9 * en + 0.45 * bass)).astype(np.float32)
        R = 0.16 * (1.0 + 0.42 * k)
        width = 0.010 + 0.022 * k
        rim = np.exp(-((rr - R) / width) ** 2) * (0.7 + 0.8 * k)
        fill = np.clip(1.0 - rr / R, 0, 1) ** 2 * (0.25 + 0.9 * k)
        waves = np.zeros_like(rr)
        for age in wave_ages:
            rad = 0.16 + age * 0.95
            waves += np.exp(-((rr - rad) / (0.006 + 0.02 * age)) ** 2) * (1 - age / 1.1) ** 2
        flash = 0.14 * sn * self.vign
        rim_c = 0.55 * c + 0.6 * k * c2 + 0.25
        prof = (rim[:, None] * rim_c + fill[:, None] * c + waves[:, None] * (0.8 * c + 0.35 * c2 + 0.15)
                + flash[:, None] * (0.5 + 0.5 * c)).astype(np.float32).T.copy()  # (3, RSTEPS)
        # orb rim ripples with the hats: shift the lookup radius a little by angle
        ripple = np.float32(0.012 * hh * (RSTEPS - 1) / RMAX) if hh > 0.05 else None
        # tunnel: radial rings x spiral arms (angle-sum identity, no per-pixel cos)
        q = 0.35 * phase
        qc, qs = np.float32(0.45 * math.cos(q)), np.float32(0.45 * math.sin(q))
        tun_c = (0.85 * c).astype(np.float32)
        p_at, p_w = self._particles(t, travel, hh)
        p_c = (0.55 + 0.45 * c2).astype(np.float32)
        glow = self._glow(prof, tun_r, ripple, qc, qs, tun_c, p_at, p_w, p_c) if self.bloom else None
        blits = self._texts(title, c)
        boxes = _text_boxes(blits, w, h)

        out = np.empty((h, w, 3), np.uint8)
        flat = out.reshape(-1, 3)
        for y0 in range(0, h, BAND):
            y1 = min(h, y0 + BAND)
            a0, a1 = y0 * w, y1 * w
            tun, tmp, ch = (b[: a1 - a0] for b in self.buf)
            idx, tone = (b[: a1 - a0] for b in self.ibuf)
            u = self.ubuf[: a1 - a0]
            np.multiply(self.cosb[a0:a1], qc, out=tun)
            np.multiply(self.sinb[a0:a1], qs, out=tmp)
            tun += tmp
            tun += np.float32(0.55)
            ridx = self.ridx[a0:a1]
            np.take(tun_r, ridx, out=tmp, mode="clip")
            tun *= tmp
            if ripple is not None:
                np.multiply(self.rip[a0:a1], ripple, out=tmp)
                np.copyto(idx, tmp, casting="unsafe")
                idx += ridx  # may leave the table: take(mode="clip") below clamps it
                ridx = idx
            lo, hi = np.searchsorted(p_at, (a0, a1))
            for j in range(3):
                np.multiply(tun, tun_c[j], out=ch)
                np.take(prof[j], ridx, out=tmp, mode="clip")
                ch += tmp
                ch[p_at[lo:hi] - a0] += p_w[lo:hi] * p_c[j]
                if glow is not None:
                    n = y1 - y0
                    ch += np.dot(self.rows_up[:n, : n // 4 + 2], glow[j, y0 // 4 : y1 // 4 + 2],
                                 out=tmp.reshape(n, w)).ravel()
                for (by0, by1, bx0, bx1), linear in boxes:  # text is blended in float, see below
                    r0, r1 = max(by0, y0), min(by1, y1)
                    if r1 > r0:
                        linear[r0 - by0 : r1 - by0, :, j] = ch.reshape(-1, w)[r0 - y0 : r1 - y0, bx0:bx1]
                ch *= np.float32(TONE_STEPS / TONE_MAX)
                np.copyto(tone, ch, casting="unsafe")
                np.take(_TONE, tone, out=u, mode="clip")
                flat[a0:a1, j] = u

        for (by0, by1, bx0, bx1), linear in boxes:
            img = 1.0 - np.exp(-1.9 * linear)
            for spr, x, y, alpha, col in blits:
                self._blit(img, spr, x - bx0, y - by0, alpha, col)
            out[by0:by1, bx0:bx1] = (np.clip(img, 0, 1) * 255).astype(np.uint8)
        out[h - max(2, h // 180) :, : int(w * progress)] = (np.clip(0.35 + 0.65 * c, 0, 1) * 255).astype(np.uint8)
        return out

    def _particles(self, t: float, travel: float, hh: float) -> tuple[np.ndarray, np.ndarray]:
        """A starfield flying outward, as sorted unique flat pixel indices and their brightness."""
        w, h = self.w, self.h
        s = min(w, h)
        rho = (self.p_rho0 + self.p_spd * travel) % 1.08 + 0.02
        px = (w / 2 + rho * self.p_cos * s * 0.9).astype(np.int32)
        py = (h / 2 + rho * self.p_sin * s * 0.9).astype(np.int32)
        ok = (px >= 1) & (px < w - 1) & (py >= 1) & (py < h - 1)
        bright = ((0.15 + 1.6 * hh) * (0.6 + 0.4 * np.sin(self.p_tw + 9 * t)) * np.clip(rho * 3, 0, 1))[ok]
        at = py[ok].astype(np.intp) * w + px[ok]
        half = 0.5 * bright
        at, inv = np.unique(np.concatenate([at, at + 1, at - 1, at + w, at - w]), return_inverse=True)
        weights = np.concatenate([bright, half, half, half, half])
        return at, np.bincount(inv, weights=weights, minlength=len(at)).astype(np.float32)

    def _glow(self, prof, tun_r, ripple, qc, qs, tun_c, p_at, p_w, p_c) -> np.ndarray:
        """Bloom for the neon look: a blurred quarter-size copy of the bright parts, scaled back up to the full
        width. (3, h / 4 + 2, w): one extra row above and below, for the scaling between rows."""
        from scipy.ndimage import gaussian_filter

        w, hs, ws = self.w, self.h // 4, self.w // 4
        idx = self.g_ridx
        tun = np.take(tun_r, idx) * (0.55 + self.g_cosb * qc + self.g_sinb * qs)
        if ripple is not None:
            idx = np.clip(idx + (ripple * self.g_rip).astype(np.intp), 0, RSTEPS - 1)
        picture = np.take(prof, idx, axis=1) + tun * tun_c[:, None] - np.float32(0.25)
        small = np.maximum(picture, 0)
        # particles are smaller than a 4x4 block, so add what each of their pixels contributes to its block
        block = p_at // w // 4 * ws + p_at % w // 4
        for j in range(3):
            light = np.maximum(picture[j, block] + p_w * p_c[j], 0) - small[j, block]
            small[j] += np.bincount(block, weights=light, minlength=hs * ws).astype(np.float32) / 16
        small = gaussian_filter(small.reshape(3, hs, ws) * np.float32(0.9), sigma=(0, 2, 2), mode="nearest", truncate=3)
        small = np.pad(small, ((0, 0), (1, 1), (1, 1)), mode="edge")
        glow = np.empty((3, hs + 2, w), np.float32)
        for i, (own, other) in enumerate(_UPSCALE):
            glow[:, :, i::4] = own * small[:, :, 1:-1] + other * (small[:, :, :-2] if i < 2 else small[:, :, 2:])
        return glow

    def _texts(self, title: tuple[str, float] | None, c: np.ndarray) -> list[tuple]:
        """What to write on this frame: (sprite, x, y, alpha, colour)."""
        w, h, s = self.w, self.h, min(self.w, self.h)
        blits = []
        if self.header is not None:
            blits.append((self.header, (w - self.header.shape[1]) // 2, int(0.04 * h), 0.9, 1.0))
        if title and title[0]:
            name, since = title
            name = name.upper()
            big = self._sprite(("big", name), name, int(s * 0.065), lines=2)
            small = self._sprite(("small", name), name, int(s * 0.032), bold=False)
            fade = min(1.0, since / 0.8) * (1.0 - min(1.0, max(0.0, since - 7.0) / 1.2))
            up = max(0, big.shape[0] - int(s * 0.11))  # a second line grows upwards, away from the small title
            blits.append((big, int(0.06 * w), int(0.78 * h) - up, fade, 0.75 + 0.25 * c))
            blits.append((small, int(0.04 * w), int(0.915 * h), 0.85 * (1 - fade) + 0.15, 1.0))
        return [b for b in blits if b[3] > 0.01]


def _text_boxes(blits: list[tuple], w: int, h: int) -> list[tuple[tuple[int, int, int, int], np.ndarray]]:
    """The picture areas under the text, (y0, y1, x0, x1) with a float buffer each. Boxes that share rows
    are merged, so overlapping texts are blended on top of each other."""
    boxes: list[tuple[int, int, int, int]] = []
    for y0, y1, x0, x1 in sorted((max(0, y), min(h, y + spr.shape[0]), max(0, x), min(w, x + spr.shape[1]))
                                 for spr, x, y, _, _ in blits):
        if y1 <= y0 or x1 <= x0:
            continue
        if boxes and y0 < boxes[-1][1]:
            b = boxes.pop()
            y0, y1, x0, x1 = b[0], max(b[1], y1), min(b[2], x0), max(b[3], x1)
        boxes.append((y0, y1, x0, x1))
    return [(b, np.empty((b[1] - b[0], b[3] - b[2], 3), np.float32)) for b in boxes]


# ------------------------------------------------------------------------------------ top level

@dataclass
class VisualsResult:
    path: str
    start: float
    duration: float
    frames: int
    size: tuple[int, int]
    stills: list[str]


BATCH = 15  # frames per job: 23 MB of picture at youtube size
_WORKER: dict = {}


def _worker_init(w: int, h: int, header: str) -> None:
    _WORKER["r"] = Renderer(w, h, header=header)


def _worker_render(jobs: list[tuple]) -> bytes:
    r = _WORKER["r"]
    return b"".join(r.frame(*job).tobytes() for job in jobs)


def _bounded_map(submit, batches: list, window: int):
    """Results in order with at most ``window`` batches in flight, so frames cannot pile up in memory when
    the encoder is slower than the drawing."""
    waiting: deque = deque()
    for b in batches:
        waiting.append(submit(_worker_render, b))
        if len(waiting) >= window:
            yield waiting.popleft().result()
    while waiting:
        yield waiting.popleft().result()


def _frame_jobs(plan: Plan, feats: Features, f0: int, nfr: int, total: float) -> list[tuple]:
    """Everything that evolves over time, integrated up front, so every frame is independent."""
    fps = feats.fps
    dt = 1.0 / fps
    sl = slice(f0, f0 + nfr)
    k, sn, hh = feats.kick[sl], feats.snare[sl], feats.hats[sl]
    bass, en = feats.bass[sl], feats.energy[sl]
    # tunnel phase and particle travel: integrals of their speeds over the *whole* mix up to each frame,
    # so a reel cut from the middle looks exactly like that part of the full video
    phase_all = np.cumsum(dt * (1.2 + 5.0 * feats.bass))
    travel_all = np.cumsum(dt * (0.05 + 0.25 * feats.energy + 0.9 * feats.hats))
    hits = feats.snare_hits
    jobs = []
    for i in range(nfr):
        g = f0 + i
        t = g * dt
        recent = hits[(hits <= g) & (hits > g - int(1.1 * fps))]
        ages = [float((g - hgt) * dt) for hgt in recent[-6:]]
        ha, hb, mx = plan.colour_at(t)
        jobs.append((t, float(phase_all[g]), float(travel_all[g]), float(k[i]), float(sn[i]), float(hh[i]),
                     float(bass[i]), float(en[i]), ha, hb, mx, ages, plan.title_at(t), (t / total) if total else 0.0))
    return jobs


def render_visuals(audio_path: str, out: str, fmt: str = "youtube", mix_json: str | None = None,
                   start: float | None = None, duration: float | None = None, reel_auto: bool = False,
                   fps: int = 30, palette: str = "neon", header: str = "", stills: int = 0,
                   preset: str = "superfast", crf: int | None = None, workers: int | None = None,
                   progress=None) -> VisualsResult:
    """Render the video. ``reel_auto`` picks the most energetic drop (needs ``duration``, default 30 s)."""
    import multiprocessing as mp
    import os
    from concurrent.futures import ProcessPoolExecutor
    from concurrent.futures.process import BrokenProcessPool

    if fmt not in FORMATS:
        raise AutomixError(f"The format must be one of {', '.join(FORMATS)}.")
    if fps < 1:
        raise AutomixError("--fps must be 1 or more; 30 is the usual value.")
    if duration is not None and duration <= 0:
        raise AutomixError("--duration must be more than 0 seconds.")
    ffmpeg = ffmpeg_exe()
    target = Path(out)
    if target.exists() and Path(audio_path).exists() and target.samefile(audio_path):
        raise AutomixError("The video would overwrite the audio file. Choose another name with -o.")
    if target.is_dir():
        raise AutomixError(f"{target} is a folder. Give the video a file name with -o, for example {target / 'video.mp4'}.")
    if Path(audio_path).is_dir():
        raise AutomixError(f"{audio_path} is a folder. Give the audio file of the mix.")
    if not target.suffix:
        raise AutomixError(f"The video needs a name that ends in .mp4, for example {target}.mp4")
    (ow, oh), (w, h) = FORMATS[fmt]
    plan = load_plan(mix_json, palette)
    feats = analyse(decode(audio_path), fps)
    total = feats.n / fps
    if reel_auto:
        duration = duration or 30.0
        start = pick_reel_window(plan, feats, duration)
    start = max(0.0, min(start or 0.0, total))
    duration = min(duration or total - start, total - start)
    f0, nfr = int(round(start * fps)), int(duration * fps)
    if nfr < 1:
        raise AutomixError(f"There is nothing to render: the audio is {total:.1f} s long and the video would start "
                           f"at {start:.1f} s. Choose an earlier --start or a longer --duration.")
    jobs = _frame_jobs(plan, feats, f0, nfr, total)

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise AutomixError(f"The folder {target.parent} could not be created ({e.strerror}). "
                           "Choose another place with -o.") from e
    part = target.with_name(f"{target.stem}.part{target.suffix}")  # renamed when finished: no broken video is left
    if crf is None:  # measured: superfast at 22 looks as good as veryfast at 20 for half the CPU, 20 % more bytes
        crf = 22 if preset in ("superfast", "ultrafast") else 20
    # HD players expect BT.709 colours; ffmpeg would convert with BT.601 and leave the file untagged
    vf = f"scale={ow}:{oh}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p"
    colour = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
           "-i", "-", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(audio_path),
           "-map", "0:v", "-map", "1:a", "-vf", vf, "-c:v", "libx264", "-preset", preset, "-crf", str(crf), *colour,
           "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", "-shortest", str(part)]
    workers = min(max(1, workers or (os.cpu_count() or 2) - 1), 61)  # 61: the most Windows allows
    lost = "".join(dict.fromkeys(ch for text in [header, *(tr.title for tr in plan.tracks)] for ch in _drawable(text)[2]))
    if lost:
        print(f"note: no font on this computer has these characters, so the video leaves them out: {lost}",
              file=sys.stderr, flush=True)
    batches = [jobs[a : a + BATCH] for a in range(0, nfr, BATCH)]
    still_at = sorted(set(np.linspace(nfr * 0.1, nfr * 0.9, stills).astype(int).tolist())) if stills else []
    still_paths: list[str] = []
    frame_bytes = w * h * 3
    done, stopped, finished, pool = 0, False, False, None
    with tempfile.TemporaryFile() as errors:  # a file, not a pipe: nobody has to empty it while frames are written
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errors)
        try:
            if workers > 1:  # "spawn": the same behaviour on Windows, macOS and Linux
                pool = ProcessPoolExecutor(workers, mp.get_context("spawn"), _worker_init, (w, h, header))
                results = _bounded_map(pool.submit, batches, workers + 2)
            else:
                _worker_init(w, h, header)
                results = map(_worker_render, batches)
            for data in results:
                try:
                    enc.stdin.write(data)
                except OSError:  # ffmpeg has stopped; its own message is read below
                    stopped = True
                    break
                for si in still_at:
                    if done <= si < done + len(data) // frame_bytes:
                        from PIL import Image

                        fr = np.frombuffer(data, np.uint8, count=frame_bytes, offset=(si - done) * frame_bytes)
                        p = str(target.with_suffix("")) + f"_still_{len(still_paths) + 1}.png"
                        try:
                            Image.fromarray(fr.reshape(h, w, 3)).resize((ow, oh), Image.LANCZOS).save(p)
                        except OSError as e:
                            raise AutomixError(f"The preview picture {p} could not be written ({e.strerror or e}).") from e
                        still_paths.append(p)
                done += len(data) // frame_bytes
                if progress:
                    progress(done, nfr)
            try:
                enc.stdin.close()
            except OSError:
                stopped = True
            rc = enc.wait()
            errors.seek(0)
            # ffmpeg may stop by itself on the last frames, when the audio ends a moment earlier
            if rc != 0 or (stopped and nfr - done > 2 * fps):
                first = b"\n".join(errors.read().splitlines()[:2])  # the cause; what follows are its consequences
                raise AutomixError("ffmpeg could not write the video: "
                                   + (error_text(first) or f"it stopped early with exit status {rc}"))
            finished = True
        except BrokenProcessPool as e:
            raise AutomixError("A drawing process stopped unexpectedly, often because the computer ran out of memory. "
                               "Close other programs or try --workers 1.") from e
        finally:
            if pool is not None:
                pool.shutdown(cancel_futures=True)
            if enc.poll() is None:  # we are leaving because of an error or Ctrl+C
                enc.kill()
                enc.wait()
            if not finished:
                part.unlink(missing_ok=True)
    try:
        part.replace(target)
    except OSError as e:
        raise AutomixError(f"The video is finished but could not be renamed to {target} (is that file open in a "
                           f"player?). You find it at {part}.") from e
    return VisualsResult(str(out), round(start, 3), round(duration, 3), nfr, (ow, oh), still_paths)


def _print_progress(i: int, n: int) -> None:
    if i == n or i % 900 < BATCH:
        print(f"  {100 * i / max(1, n):5.1f} %", file=sys.stderr, flush=True)
