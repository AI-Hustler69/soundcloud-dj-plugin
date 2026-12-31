"""Command line: python -m automix {analyze,mix,demo} ...

Works only on local audio files you supply. It never downloads anything.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import soundfile as sf

from .analysis import analyze
from .ffmpeg import AutomixError, ffmpeg_exe
from .keys import parse_camelot
from .master import DEFAULT_TARGET_LUFS
from .mixer import TrackInput, order_crate, render_mix
from .report import output_paths, tracklist, write_outputs
from .stretch import expand_home, probe_audio


def _load_crate(path: str) -> tuple[list[dict], list[dict]]:
    """Crate JSON, either a list of tracks or {"tracks": [...], "samples": [...]}.

    Track: {"path": "...", "title": "...", "camelot": "8A", "bpm": 174, "license": "cc-by"} (only "path" is
            required; "bpm" is a hint, e.g. the tempo SoundCloud shows).
    Sample: {"path": "...", "title": "...", "at": {"transition": 1, "bar": -4}, "gain_db": -3,
             "kind": "auto|loop|oneshot", "bars": 8, "loop_bars": 2, "align": "start|end", "snap": true}
    Relative paths are resolved against the crate file's folder.
    """
    crate = expand_home(path)
    try:
        data = json.loads(crate.read_text(encoding="utf-8-sig"))  # Windows editors may add a byte order mark
    except OSError as e:
        raise AutomixError(f"the crate file {crate} cannot be read: {e.strerror or e}.") from e
    except UnicodeDecodeError as e:
        raise AutomixError(f"the crate file {crate} is not saved as UTF-8 text.") from e
    except json.JSONDecodeError as e:
        hint = " In a JSON file, write Windows paths with / or with doubled \\\\." if "escape" in e.msg else ""
        raise AutomixError(f"the crate file {crate} is not valid JSON (line {e.lineno}, column {e.colno}: {e.msg}).{hint}") from e
    tracks, samples = (data.get("tracks"), data.get("samples") or []) if isinstance(data, dict) else (data, [])
    if not isinstance(tracks, list) or not tracks:
        raise AutomixError(f"the crate file {crate} needs a non-empty list of tracks.")
    if not isinstance(samples, list):
        raise AutomixError(f"\"samples\" in the crate file {crate} must be a list.")
    for what, items in (("track", tracks), ("sample", samples)):
        for n, it in enumerate(items, 1):
            if not isinstance(it, dict) or not isinstance(it.get("path"), str) or not it["path"].strip():
                raise AutomixError(f'{what} {n} in the crate file needs a "path", like {{"path": "C:/Music/one.mp3"}}.')
            if any(ord(c) < 32 for c in it["path"]):  # "D:\new\track.mp3" is valid JSON, but \n and \t are not letters
                raise AutomixError(f"{what} {n} in the crate file: the path is garbled by backslashes. "
                                   "In a JSON file, write Windows paths with / or with doubled \\\\.")
            p = expand_home(it["path"])
            it["path"] = str(p if p.is_absolute() else crate.parent / p)
            it["title"] = str(it.get("title") or p.stem)
            _check_fields(f"{what} {n} ({it['title']})", it, what)
    from .samples import check_anchor

    for n, s in enumerate(samples, 1):
        check_anchor(s.get("at"), [t["title"] for t in tracks], f"sample {n} ({s['title']})")
    return tracks, samples


def _title(path: str) -> str:
    """The file name; bytes in it that are not UTF-8 (old ZIP files) become "?", or no text file could hold them."""
    return Path(path).stem.encode("utf-8", "replace").decode("utf-8")


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _check_fields(who: str, it: dict, what: str) -> None:
    for key in [k for k, v in it.items() if v is None]:
        del it[key]  # null means "not known"
    if what == "track":
        if it.get("camelot") and not (isinstance(it["camelot"], str) and parse_camelot(it["camelot"])):
            raise AutomixError(f"{who}: \"camelot\" must look like \"8A\" or \"12B\", not {it['camelot']!r}. "
                               "Leave it out if the key is not known.")
        if "bpm" in it and (not _is_number(it["bpm"]) or it["bpm"] < 0):
            raise AutomixError(f"{who}: \"bpm\" must be a number, not {it['bpm']!r}. Leave it out if it is not known.")
        return
    if "gain_db" in it and not _is_number(it["gain_db"]):
        raise AutomixError(f"{who}: \"gain_db\" must be a number, not {it['gain_db']!r}.")
    for key, allowed in (("kind", ("auto", "loop", "oneshot")), ("align", ("start", "end"))):
        if key in it and it[key] not in allowed:
            raise AutomixError(f"{who}: \"{key}\" must be one of {', '.join(allowed)}, not {it[key]!r}.")
    for key in ("bars", "loop_bars"):
        if key in it and (not isinstance(it[key], int) or isinstance(it[key], bool) or it[key] < 1):
            raise AutomixError(f"{who}: \"{key}\" must be a whole number of 1 or more, not {it[key]!r}.")


def _check_files(paths: list[str]) -> None:
    for p in paths:
        if Path(p).is_dir():
            raise AutomixError(f"{Path(p).absolute()} is a folder. List the audio files in it, in play order.")
    missing = [str(Path(p).absolute()) for p in paths if not Path(p).is_file()]
    if missing:
        raise AutomixError("these files were not found: " + ", ".join(missing) if len(missing) > 1
                           else f"the file was not found: {missing[0]}")


def _check_bpm_range(lo: float, hi: float) -> None:
    if not 0 < lo < hi < math.inf:
        raise AutomixError(f"--bpm-range needs a low and a higher tempo, for example --bpm-range 120 135, not {lo:g} {hi:g}.")


def _check_mix_options(args) -> None:
    for name, v in (("--bars", args.bars), ("--clash-bars", args.clash_bars)):
        if v is not None and (v < 2 or v % 2):
            raise AutomixError(f"{name} must be an even number of 2 or more, for example 8 or 16, not {v}.")
    if args.bpm is not None and not 0 < args.bpm < math.inf:
        raise AutomixError(f"--bpm must be more than 0, not {args.bpm:g}.")
    if not -70 < args.lufs <= 0:
        raise AutomixError(f"--lufs must be between -70 and 0, for example -9 or -14, not {args.lufs:g}.")
    _check_bpm_range(*args.bpm_range)


def _check_output(out: str, mp3: bool, inputs: list[str]) -> None:
    """The result must not replace a file it is made from, and its folder must exist or be creatable."""
    if out.endswith(("/", os.sep)) or expand_home(out).is_dir():
        raise AutomixError(f"{out} is a folder. Give the mix a name with -o, for example {expand_home(out) / 'mix'}")
    paths = list(output_paths(out, mp3).values())
    bad = [c for c in '<>:"|?*' if c in paths[0].name]
    if sys.platform == "win32" and bad:  # a colon would even hide the mix inside another file, without an error
        raise AutomixError(f"Windows does not allow {' '.join(bad)} in a file name. Choose another name with -o.")
    for src in inputs:
        for dst in paths:
            if dst.exists() and dst.samefile(expand_home(src)):
                raise AutomixError(f"the output would overwrite your file {src}. Choose another name with -o.")
    try:
        paths[0].parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise AutomixError(f"the output folder {paths[0].parent} cannot be created: {e.strerror or e}.") from e
    if not os.access(paths[0].parent, os.W_OK):
        raise AutomixError(f"the output folder {paths[0].parent} is write-protected. Choose another one with -o.")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows pipes use a legacy code page that cannot print every title
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return _run(argv)
    except AutomixError as e:
        print(f"automix: {e}", file=sys.stderr)
        return 2


def _run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="automix", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="print tempo, downbeat and key for audio files")
    a.add_argument("files", nargs="+")
    a.add_argument("--bpm-range", nargs=2, type=float, default=(160, 190), metavar=("LO", "HI"))

    m = sub.add_parser("mix", help="beat-match and blend tracks into one continuous mix")
    src = m.add_mutually_exclusive_group(required=True)
    src.add_argument("--crate", help="crate JSON (order, titles, Camelot keys, licenses)")
    src.add_argument("--files", nargs="+", help="audio files in play order")
    m.add_argument("-o", "--out", default="out/mix", help="output path without extension")
    m.add_argument("--bpm", type=float, help="target tempo (default: median of the tracks)")
    m.add_argument("--bars", type=int, default=16, help="transition length in bars (even, default 16)")
    m.add_argument("--auto-order", action="store_true", help="reorder by BPM and Camelot compatibility")
    m.add_argument("--clash-bars", type=int, help="shorter blend (even) where keys clash, e.g. 8")
    m.add_argument("--lufs", type=float, default=DEFAULT_TARGET_LUFS,
                   help=f"master loudness target with a true-peak limiter (default {DEFAULT_TARGET_LUFS:g})")
    m.add_argument("--no-limiter", action="store_true", help="no limiter: only set the true peak to -1.5 dBTP")
    m.add_argument("--bpm-range", nargs=2, type=float, default=(160, 190), metavar=("LO", "HI"))
    m.add_argument("--no-mp3", action="store_true")

    v = sub.add_parser("visuals", help="render an audio-reactive video of a mix (YouTube set or vertical reel)")
    v.add_argument("audio", help="the mix (mp3/wav), or any audio file")
    v.add_argument("-o", "--out", required=True, help="output .mp4")
    v.add_argument("--mix-json", help="the JSON report of 'automix mix' (track titles, colours per track, drops)")
    v.add_argument("--format", default="youtube", choices=["youtube", "reel", "square"])
    v.add_argument("--start", type=float, help="start second (default 0)")
    v.add_argument("--duration", type=float, help="length in seconds (default: to the end; 30 for --reel-auto)")
    v.add_argument("--reel-auto", action="store_true", help="pick the most energetic drop (from the mix JSON)")
    v.add_argument("--title", default="", help="header text, e.g. 'DJ NAME - JUMP UP SESSION'")
    v.add_argument("--palette", default="neon", choices=["neon", "ice", "fire", "toxic"])
    v.add_argument("--fps", type=int, default=30)
    v.add_argument("--stills", type=int, default=0, help="also save N preview PNGs")
    v.add_argument("--workers", type=int, help="render processes (default: CPU cores - 1)")
    v.add_argument("--preset", default="superfast", help="x264 preset (default superfast; veryfast gives somewhat smaller files for about twice the encoding time)")

    d = sub.add_parser("demo", help="generate synthetic tracks and mix them (no third-party audio)")
    d.add_argument("-o", "--out", default="out/demo/mix")

    args = ap.parse_args(argv)

    if args.cmd == "visuals":
        from .visuals import _print_progress, render_visuals

        res = render_visuals(args.audio, args.out, fmt=args.format, mix_json=args.mix_json, start=args.start,
                             duration=args.duration, reel_auto=args.reel_auto, fps=args.fps, palette=args.palette,
                             header=args.title, stills=args.stills, workers=args.workers, preset=args.preset,
                             progress=_print_progress)
        print(json.dumps({"video": res.path, "start": res.start, "duration": res.duration, "size": res.size,
                          "frames": res.frames, "stills": res.stills}, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "analyze":
        _check_bpm_range(*args.bpm_range)
        _check_files(args.files)
        for f in args.files:
            print(json.dumps({k: v for k, v in analyze(f, tuple(args.bpm_range)).to_dict().items() if k != "bar_energy"}))
        return 0

    ffmpeg_exe(rubberband=True)  # says how to install it if it is missing
    if args.cmd == "demo":
        from .demo import build_demo

        _check_output(args.out, True, [])
        items = build_demo(output_paths(args.out)["wav"].parent)
        sample_items: list[dict] = []
        bpm_range = (160.0, 190.0)
        out, bars, bpm, auto, mp3 = args.out, 16, None, False, True
        inputs = [it["path"] for it in items]
    else:
        _check_mix_options(args)
        items, sample_items = _load_crate(args.crate) if args.crate else ([{"path": f, "title": _title(f)} for f in args.files], [])
        bpm_range = tuple(args.bpm_range)
        out, bars, bpm, auto, mp3 = args.out, args.bars, args.bpm, args.auto_order, not args.no_mp3
        inputs = [it["path"] for it in items + sample_items]
        _check_files(inputs)
    _check_output(out, mp3, inputs + ([args.crate] if getattr(args, "crate", None) else []))
    for f in dict.fromkeys(inputs):
        probe_audio(f)

    tracks = []
    for it in items:
        print(f"analysing {it['title']} …", file=sys.stderr)
        tracks.append(TrackInput(path=it["path"], title=it["title"],
                                 analysis=analyze(it["path"], bpm_range, bpm_hint=it.get("bpm") or None),
                                 camelot=it.get("camelot") or "", license=str(it.get("license") or "")))
    if auto:
        tracks = order_crate(tracks)
    print("rendering mix …", file=sys.stderr)
    from .samples import SampleInput

    samples = [SampleInput(path=s["path"], title=s["title"], at=s["at"],
                           gain_db=float(s.get("gain_db", -3.0)), kind=s.get("kind", "auto"), bars=s.get("bars"),
                           loop_bars=s.get("loop_bars"), align=s.get("align", "start"), snap=bool(s.get("snap", True)))
               for s in sample_items]
    clash = getattr(args, "clash_bars", None)
    lufs = None if getattr(args, "no_limiter", False) else getattr(args, "lufs", DEFAULT_TARGET_LUFS)
    result = render_mix(tracks, bpm=bpm, transition_bars=bars, samples=samples, clash_bars=clash, target_lufs=lufs)
    try:
        files = write_outputs(result, out, mp3=mp3)
    except (OSError, sf.SoundFileError) as e:
        raise AutomixError(f"the mix could not be written ({e}). Is the disk full, or one of the files open in a player?") from e
    print(tracklist(result))
    print(json.dumps(files, indent=2, ensure_ascii=False), flush=True)
    if args.cmd == "demo":
        video = str(Path(files["wav"]).with_suffix(".mp4"))
        print(f'Next: listen to {files["mp3"]}, or make a video of it with the visuals command: '
              f'visuals "{files["mp3"]}" --mix-json "{files["json"]}" -o "{video}"', file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
