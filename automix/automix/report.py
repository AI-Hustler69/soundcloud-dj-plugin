"""Tracklist, cue sheet and JSON report for a rendered mix."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict
from pathlib import Path

import numpy as np
import soundfile as sf

from .export import m3u8, rekordbox_xml
from .ffmpeg import AutomixError, ffmpeg_exe, run_ffmpeg
from .mixer import MixResult
from .stretch import SR, expand_home, ffmpeg_path

LICENSE_NOTE = (
    "Only mix files you are allowed to use. 'Free download' usually means personal use only: "
    "before publishing, streaming or monetising this mix, check every track's license and ask the artists when in doubt."
)


def ts(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    return f"{s // 3600:d}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def tracklist(result: MixResult) -> str:
    lines = [f"Automix at {result.bpm} BPM · {ts(result.duration)}", ""]
    for i, t in enumerate(result.tracks, 1):
        lic = f" · license: {t.license}" if t.license else ""
        key = t.camelot or "?"
        if t.camelot_uncertain:
            key += " uncertain" + (f", maybe {t.camelot_alternative}" if t.camelot_alternative else "")
        lines.append(f"{i:>2}. {ts(t.first_downbeat)}  {t.title}  [{key}; {t.bpm_original} BPM, {t.stretch_pct:+.1f} %]{lic}")
    lines.append("")
    for tr in result.transitions:
        off = ""
        if tr.measured_offset_ms is None and tr.beatless_chunks:
            off = ", beat alignment not measurable (no clear beat in the blend, e.g. a beatless intro)"
        if tr.measured_offset_ms is not None and tr.beatless_chunks:
            off = f", {tr.beatless_chunks * tr.chunk_bars} bars without a clear beat skipped"
        if tr.measured_offset_ms is not None:
            off = f", beat alignment {tr.measured_offset_ms:+.1f} ms" + off
            spread = [c for c in tr.chunk_offsets_ms if abs(c - tr.measured_offset_ms) > 5]
            if spread:
                off += f" (irregular passage: {', '.join(f'{c:+.0f}' for c in spread)} ms in some 4-bar parts)"
        lines.append(f"   {ts(tr.start)}–{ts(tr.end)}  {tr.from_title} → {tr.to_title}: {tr.bars}-bar blend, bass swap at {ts(tr.bass_swap)}, key {tr.key_relation}{off}")
    if result.samples:
        lines += ["", "Samples:"]
        for s in result.samples:
            what = f"{s.loop_bars}-bar loop" + (f", {s.stretch_pct:+.1f} %" if s.stretch_pct else "") if s.kind == "loop" else "one-shot"
            extra = f" ({'; '.join(s.notes)})" if s.notes else ""
            lines.append(f"   {ts(s.start)}–{ts(s.end)}  {s.title}: {what}, {s.gain_db:+.0f} dB, at {s.anchor}{extra}")
    m = result.master
    if m is not None:
        how = (f"target {m.target_lufs:g} LUFS (deepest gain reduction {m.max_reduction_db:.1f} dB)"
               if m.target_lufs is not None else "no limiter")
        lines += ["", f"Master: {m.lufs:.1f} LUFS, true peak {m.true_peak_db:.1f} dBTP, {how}."]
    if result.warnings:
        lines += ["", "Warnings:"] + [f" - {w}" for w in result.warnings]
    lines += ["", LICENSE_NOTE]
    return "\n".join(lines) + "\n"


def cue_sheet(result: MixResult, audio_name: str) -> str:
    kind = "MP3" if audio_name.lower().endswith(".mp3") else "WAVE"
    out = [f'FILE "{audio_name}" {kind}']
    for i, t in enumerate(result.tracks, 1):
        sec = max(0.0, t.first_downbeat if i > 1 else 0.0)
        frames = int(round(sec * 75))
        title = re.sub(r"\s+", " ", t.title).replace('"', "'")  # the format cannot escape quotes
        out += [f"  TRACK {i:02d} AUDIO", f'    TITLE "{title}"',
                f"    INDEX 01 {frames // 75 // 60:02d}:{frames // 75 % 60:02d}:{frames % 75:02d}"]
    return "\n".join(out) + "\n"


MP3_CEILING_DB = -1.0  # the decoded MP3 must stay under this true peak


def _mp3_true_peak(path: Path) -> float:
    from .master import CHUNK, true_peak_blocks

    def blocks(pipe):
        while raw := pipe.read(CHUNK * 8):  # 2 channels of 4 bytes
            yield np.frombuffer(raw, dtype=np.float32).reshape(-1, 2)

    # Read the decoded audio from a pipe: an hour of it would take 1.3 GB in memory.
    with subprocess.Popen([ffmpeg_exe(), "-v", "quiet", "-nostdin", "-i", ffmpeg_path(path), "-f", "f32le", "-ac", "2",
                           "-ar", str(SR), "-"], stdout=subprocess.PIPE) as p:
        tp = true_peak_blocks(blocks(p.stdout))
    if p.returncode != 0:
        raise AutomixError(f"ffmpeg could not read back the MP3 it wrote: {path}")
    return 20 * np.log10(tp) if tp > 0 else float("-inf")


def _encode_mp3(wav: Path, mp3_path: Path) -> float:
    """Encode at 320 kbps; the encoder can overshoot a limited master by 1-2 dB, so measure the decoded
    file and, if needed, encode once more with that much less gain. Returns the MP3's true peak in dBTP."""
    def encode(*extra: str) -> None:
        run_ffmpeg(["-y", "-i", ffmpeg_path(wav), *extra, "-c:a", "libmp3lame", "-b:a", "320k", ffmpeg_path(mp3_path)],
                   f"write {mp3_path}")

    encode()
    tp = _mp3_true_peak(mp3_path)
    if tp > MP3_CEILING_DB:
        encode("-af", f"volume={MP3_CEILING_DB - 0.2 - tp:.2f}dB")
        tp = _mp3_true_peak(mp3_path)
    return tp


def output_paths(out_base: str | Path, mp3: bool = True) -> dict[str, Path]:
    """The files a mix is written to. Only a typed .wav or .mp3 is cut off, so "My Mix vol. 2" keeps its name."""
    base = expand_home(out_base)
    name = base.stem if base.suffix.lower() in (".wav", ".mp3") else base.name
    if not name:
        raise AutomixError(f"-o needs a file name for the mix, for example: {base / 'mix'}")
    suffixes = {"wav": ".wav", "mp3": ".mp3", "tracklist": ".tracklist.txt", "cue": ".cue", "json": ".json",
                "rekordbox": ".rekordbox.xml", "playlist": ".playlist.m3u8"}
    return {k: base.parent / (name + s) for k, s in suffixes.items() if mp3 or k != "mp3"}


def write_outputs(result: MixResult, out_base: str | Path, mp3: bool = True) -> dict[str, str]:
    paths = output_paths(out_base, mp3)
    wav = paths["wav"]
    wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(wav, result.audio, SR, subtype="PCM_16")
    if mp3:
        mp3_tp = _encode_mp3(wav, paths["mp3"])
    for key, what, make in (("rekordbox", "Rekordbox file", lambda: rekordbox_xml(result, paths["cue"].stem)),
                            ("playlist", "M3U8 playlist", lambda: m3u8(result))):
        try:
            paths[key].write_bytes(make())
        except Exception as e:  # an extra: whatever goes wrong here must not cost the finished mix
            result.warnings.append(f"the {what} could not be written ({e}). The mix itself is complete.")
            del paths[key]
    paths["tracklist"].write_text(tracklist(result), encoding="utf-8")
    paths["cue"].write_text(cue_sheet(result, paths.get("mp3", wav).name), encoding="utf-8")
    paths["json"].write_text(json.dumps({
        "bpm": result.bpm, "duration": round(result.duration, 2),
        "master": None if result.master is None else {
            k: (float(v) if v is not None and np.isfinite(v) else None) for k, v in vars(result.master).items()},
        "tracks": [asdict(t) for t in result.tracks],
        "transitions": [asdict(t) for t in result.transitions],
        "samples": [asdict(s) for s in result.samples],
        "mp3_true_peak_db": round(mp3_tp, 2) if mp3 and np.isfinite(mp3_tp) else None,
        "warnings": result.warnings, "license_note": LICENSE_NOTE,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return {k: str(p) for k, p in paths.items()}
