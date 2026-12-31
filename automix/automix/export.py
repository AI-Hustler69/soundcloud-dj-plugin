"""The set for DJ software: a Rekordbox XML file with beat grids and cue points, and an M3U8 playlist.

Both point to the original files, not to the rendered mix, so a DJ can play the same set by hand.
The XML follows the format of files that Rekordbox itself exports.
"""
from __future__ import annotations

import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

from .analysis import TrackAnalysis
from .ffmpeg import AutomixError, run_ffmpeg
from .mixer import MixResult
from .stretch import ffmpeg_path

KINDS = {".mp3": "MP3 File", ".wav": "WAV File", ".aif": "AIFF File", ".aiff": "AIFF File", ".flac": "FLAC File",
         ".m4a": "M4A File"}
TAGS = {"title": "Name", "artist": "Artist", "composer": "Composer", "album": "Album", "genre": "Genre",
        "comment": "Comments"}
# Rekordbox counts the time in MP3 files with a complete LAME tag from 26 ms earlier than ffmpeg does.
# Measured by the Mixxx project: src/library/rekordbox/rekordboxfeature.cpp, "timingOffset", case D.
LAME_SHIFT = 0.026


def _clean(text: str) -> str:
    """One line without the characters that XML 1.0 cannot hold."""
    text = text.encode("utf-8", "replace").decode("utf-8")
    text = re.sub("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _full(path: str) -> str:
    """The absolute path without "..", spelled as the user gave it where that names the same file."""
    full = os.path.abspath(path)
    try:
        same = os.path.samefile(full, path)
    except OSError:
        same = not os.path.exists(path)
    if not same:  # ".." after a link to a folder
        full = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    return full if os.name == "nt" else "/" + full.lstrip("/")


def location(path: str) -> str:
    """The file as Rekordbox writes it: file://localhost/C:/Music/One%20Two.mp3"""
    full = _full(path)
    raw = full.replace("\\", "/").encode("utf-8", "replace") if os.name == "nt" else os.fsencode(full)
    return "file://localhost/" + quote(raw[1:] if raw.startswith(b"/") and not raw.startswith(b"//") else raw, safe="/:()")


def _tags(path: str) -> dict[str, str]:
    """Title, artist, ... from the file, so that an import does not replace them with nothing."""
    found: dict[str, str] = {}
    for stream in ([], ["-map_metadata", "0:s:a:0"]):  # Ogg files keep the tags in the audio stream
        try:
            out = run_ffmpeg(["-i", ffmpeg_path(path), *stream, "-f", "ffmetadata", "-"], f"read the tags of {path}").stdout
        except (AutomixError, OSError, subprocess.SubprocessError):
            break
        # A backslash escapes the next character, also a line break inside a value.
        for line in re.findall(r"(?:\\.|[^\\\n])+", out.decode("utf-8", "replace"), re.S):
            if line.startswith("["):  # chapters follow
                break
            key, sep, value = line.partition("=")
            value = _clean(re.sub(r"\\(.)", r"\1", value, flags=re.S))
            if sep and key.lower() in TAGS and value:
                found.setdefault(TAGS[key.lower()], value)
        if found:
            break
    return found


def _crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ (0xA001 if crc & 1 else 0)
    return crc


def has_lame_tag(path: str) -> bool:
    """Whether an MP3 starts with an info frame that LAME wrote and whose checksum is right."""
    try:
        with open(path, "rb") as f:
            head = f.read(10)
            start = 0
            if len(head) == 10 and head[:3] == b"ID3":
                size = head[6] << 21 | head[7] << 14 | head[8] << 7 | head[9]
                start = 10 + size + (10 if head[5] & 0x10 else 0)
            f.seek(start)
            data = f.read(8192)
    except OSError:
        return False
    i = next((k for k in range(len(data) - 3) if data[k] == 0xFF and data[k + 1] & 0xE6 == 0xE2), None)  # layer III
    if i is None:
        return False
    mpeg1, mono = data[i + 1] & 0x18 == 0x18, data[i + 3] >> 6 == 3
    info = i + 4 + ((17 if mono else 32) if mpeg1 else (9 if mono else 17))
    crc_at = info + 154
    return (data[info : info + 4] in (b"Xing", b"Info") and data[info + 120 : info + 124] == b"LAME"
            and len(data) >= crc_at + 2 and _crc16(data[i:crc_at]) == int.from_bytes(data[crc_at : crc_at + 2], "big"))


def cue_points(result: MixResult, i: int) -> list[tuple[str, float]]:
    """(name, seconds in the original file) of the places where track ``i`` is mixed in and out."""
    a = result.sources[i].analysis
    bar_mix = 240.0 / result.bpm_exact

    def original(t_mix: float) -> float:
        return a.downbeat(0) + (t_mix - result.tracks[i].first_downbeat) / bar_mix * 4 * a.beat_period

    cues = []
    if i > 0:
        tr = result.transitions[i - 1]
        cues += [("Mix in", tr.start), ("Bass in", tr.bass_swap)]
    else:
        cues.append(("Start", result.tracks[0].first_downbeat))
    if i < len(result.transitions):
        tr = result.transitions[i]
        cues += [("Mix out", tr.start), ("Bass out", tr.bass_swap), ("End", tr.end)]
    return [(name, min(max(0.0, original(t)), a.duration)) for name, t in cues]


def _first_beat(a: TrackAnalysis, shift: float) -> tuple[float, int]:
    """(seconds, number in the bar 1-4) of the first beat in the file; the grid runs from there."""
    t = a.first_downbeat + shift
    back = max(0, int((t + 0.0005) / a.beat_period))
    return max(0.0, t - back * a.beat_period), (-back) % 4 + 1


def _grid(a: TrackAnalysis, shift: float) -> list[tuple[float, int]]:
    """(seconds, number in the bar) of the points where the beat grid starts, or starts again.

    The file holds the tempo with two decimals. Where that would drift by more than 2 ms, a new point on a
    downbeat puts the grid back in place; whole tempos need only the first one.
    """
    points = [_first_beat(a, shift)]
    drift = 4 * abs(a.beat_period - 60 / round(a.bpm, 2))  # per bar
    step = max(8, int(0.002 / drift)) if drift * a.bars > 0.002 else 0
    if step:
        points += [(a.downbeat(bar) + shift, 1) for bar in range(step, a.bars, step)]
    return points


def rekordbox_xml(result: MixResult, name: str) -> bytes:
    ids: dict[str, str] = {}
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="soundcloud-dj automix", Version="", Company="")
    collection = ET.SubElement(root, "COLLECTION")
    entries: list[str] = []
    nodes: dict[str, ET.Element] = {}
    for i, (src, placed) in enumerate(zip(result.sources, result.tracks)):
        loc, a = location(src.path), src.analysis
        shift = LAME_SHIFT if Path(src.path).suffix.lower() == ".mp3" and has_lame_tag(src.path) else 0.0
        if loc not in ids:  # a track that is played twice is one track in the collection
            ids[loc] = str(len(ids) + 1)
            attrs = {"TrackID": ids[loc], "Name": _clean(src.title), "Artist": "", **_tags(src.path)}
            suffix = Path(src.path).suffix.lower()
            attrs |= {"Kind": KINDS.get(suffix, f"{suffix[1:].upper()} File"), "TotalTime": str(int(a.duration)),
                      "AverageBpm": f"{a.bpm:.2f}", "Location": loc}
            if placed.camelot and not placed.camelot_uncertain:
                attrs["Tonality"] = placed.camelot
            nodes[loc] = ET.SubElement(collection, "TRACK", attrs)
            for beat, number in _grid(a, shift):
                ET.SubElement(nodes[loc], "TEMPO", Inizio=f"{beat:.3f}", Bpm=f"{a.bpm:.2f}", Metro="4/4", Battito=str(number))
        entries.append(ids[loc])
        for cue, t in cue_points(result, i):  # Num -1: a memory cue; 0-7 would take the DJ's hot cue pads
            ET.SubElement(nodes[loc], "POSITION_MARK", Name=cue, Type="0", Start=f"{t + shift:.3f}", Num="-1")
    collection.set("Entries", str(len(ids)))
    playlists = ET.SubElement(root, "PLAYLISTS")
    folder = ET.SubElement(playlists, "NODE", Type="0", Name="ROOT", Count="1")
    playlist = ET.SubElement(folder, "NODE", Name=_clean(name), Type="1", KeyType="0", Entries=str(len(entries)))
    for key in entries:
        ET.SubElement(playlist, "TRACK", Key=key)
    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n"


def m3u8(result: MixResult) -> bytes:
    """The original files in play order. Most players and DJ programs read this format."""
    lines = ["#EXTM3U"]
    for src in result.sources:
        if re.search(r"[\r\n]", src.path):
            raise AutomixError(f"the format cannot hold the line break in the file name of {_clean(src.title)}")
        lines += [f"#EXTINF:{round(src.analysis.duration)},{_clean(src.title)}", _full(src.path)]
    return ("\n".join(lines) + "\n").encode("utf-8", "surrogateescape")
