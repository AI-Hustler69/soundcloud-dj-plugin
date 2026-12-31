"""The Rekordbox XML and the playlist, checked without rendering a mix."""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import pytest
import soundfile as sf

from automix import export
from automix.analysis import TrackAnalysis
from automix.export import has_lame_tag, location, m3u8, rekordbox_xml
from automix.ffmpeg import run_ffmpeg
from automix.mixer import MixResult, PlacedTrack, TrackInput, Transition

BAR = 240 / 175  # of the mix


def _result(paths, titles=("One", "Two"), uncertain=(False, False), bpm_exact=175.0, duration=90.4):
    """Two tracks, 170 and 175 BPM, mixed at 175. The second enters at bar 32 of the first, for 16 bars."""
    sources, placed = [], []
    for path, title, bpm, downbeat, start in zip(paths, titles, (170.0, 175.0), (1.0, 0.5), (0.0, 32 * BAR)):
        a = TrackAnalysis(path=str(path), duration=duration, bpm=bpm, first_downbeat=downbeat, beat_period=60 / bpm,
                          key="A minor", camelot="8A", key_confidence=0.9, bars=60)
        sources.append(TrackInput(str(path), title, a))
        placed.append(PlacedTrack(title, start - 1, start + 2, 99, bpm, 0.0, "8A", "x", "8A", "",
                                  camelot_uncertain=uncertain[len(placed)]))
    s = placed[1].first_downbeat
    tr = Transition(*titles, start=s, bass_swap=s + 8 * BAR, end=s + 16 * BAR, bars=16, key_relation="same")
    return MixResult(np.zeros((9, 2)), 175.0, placed, [tr], sources=sources, bpm_exact=bpm_exact)


@pytest.fixture
def files(tmp_path):
    out = [tmp_path / "a & b (50%) #1.wav", tmp_path / "Žluťoučký.wav"]
    for p in out:
        sf.write(p, np.zeros((4410, 2)), 44100)
    return out


def test_cues_are_in_the_time_of_the_original_file(files):
    one, two = list(ET.fromstring(rekordbox_xml(_result(files), "Set")).find("COLLECTION"))
    cues = {m.get("Name"): float(m.get("Start")) for m in one.iter("POSITION_MARK")}
    bar = 240 / 170  # the first file has its own tempo
    assert cues == pytest.approx({"Start": 1.0, "Mix out": 1 + 32 * bar, "Bass out": 1 + 40 * bar, "End": 1 + 48 * bar}, abs=6e-4)
    cues = {m.get("Name"): float(m.get("Start")) for m in two.iter("POSITION_MARK")}
    assert cues == pytest.approx({"Mix in": 0.5, "Bass in": 0.5 + 8 * BAR}, abs=6e-4)
    assert {m.get("Num") for m in two.iter("POSITION_MARK")} == {"-1"}  # memory cues: hot cue pads stay free


def test_cues_use_the_exact_tempo_and_stay_inside_the_file(files):
    def last(**kw):
        return float(list(ET.fromstring(rekordbox_xml(_result(files, **kw), "S")).iter("POSITION_MARK"))[3].get("Start"))

    assert last(bpm_exact=175.1) == pytest.approx(1 + (last() - 1) * 175.1 / 175, abs=2e-3)
    assert last(duration=60.0) == 60.0


@pytest.mark.parametrize("bpm,points", [(173.0, 1), (173.365, None)])
def test_a_tempo_with_more_decimals_does_not_drift(bpm, points):
    a = TrackAnalysis("x", 300, round(bpm, 2), 0.2, 60 / bpm, "", "", 1, bars=215)
    grid = export._grid(a, 0.0)
    assert points is None or len(grid) == points
    for bar in range(215):
        beat = a.downbeat(bar)
        start, _ = [g for g in grid if g[0] <= beat + 1e-6][-1]
        beats = (beat - start) / (60 / round(bpm, 2))
        assert abs(beats - round(beats)) * 60 / bpm < 0.0025


def test_the_beat_grid_starts_at_the_first_beat_of_the_file(files):
    grids = [t.attrib for t in ET.fromstring(rekordbox_xml(_result(files), "Set")).iter("TEMPO")]
    # 1.0 s is 2 beats (0.353 s each) and a rest: the first beat is the third of its bar.
    assert grids[0] == {"Inizio": f"{1 - 2 * 60 / 170:.3f}", "Bpm": "170.00", "Metro": "4/4", "Battito": "3"}
    assert grids[1] == {"Inizio": f"{0.5 - 60 / 175:.3f}", "Bpm": "175.00", "Metro": "4/4", "Battito": "4"}


def test_collection_and_playlist(files):
    root = ET.fromstring(rekordbox_xml(_result(files, uncertain=(False, True)), "Můj set"))
    one, two = root.find("COLLECTION")
    assert root.find("COLLECTION").get("Entries") == "2"
    assert (one.get("Name"), one.get("Kind"), one.get("TotalTime"), one.get("AverageBpm")) == ("One", "WAV File", "90", "170.00")
    assert one.get("Tonality") == "8A" and two.get("Tonality") is None  # an uncertain key is not passed on
    playlist = root.find("PLAYLISTS/NODE/NODE")
    assert (playlist.get("Name"), playlist.get("Entries")) == ("Můj set", "2")
    assert [t.get("Key") for t in playlist] == [one.get("TrackID"), two.get("TrackID")]


def test_a_track_played_twice_is_one_track_in_the_collection(files):
    root = ET.fromstring(rekordbox_xml(_result([files[0], files[0]]), "Set"))
    assert len(root.find("COLLECTION")) == 1 and len(root.find("COLLECTION")[0].findall("POSITION_MARK")) == 6
    assert [t.get("Key") for t in root.find("PLAYLISTS/NODE/NODE")] == ["1", "1"]


def test_locations(files, monkeypatch):
    for p in files:
        url = location(str(p))
        assert url.startswith("file://localhost/") and " " not in url and "#" not in url and "&" not in url
        back = unquote(url[len("file://localhost/"):])
        assert Path(back if os.name == "nt" else "/" + back) == p
    monkeypatch.setattr(export.os, "name", "nt")
    monkeypatch.setattr(export.os.path, "abspath", lambda p: p)
    assert location("C:\\My Music\\Ž.mp3") == "file://localhost/C:/My%20Music/%C5%BD.mp3"


def test_titles_with_characters_that_xml_cannot_hold(files):
    xml = rekordbox_xml(_result(files, titles=('Bad\x07 <"&>\nTwo', "caf\udce9")), "Set\x00")
    assert [t.get("Name") for t in ET.fromstring(xml).find("COLLECTION")] == ['Bad <"&> Two', "caf?"]


def test_the_playlist(files):
    lines = m3u8(_result(files, titles=("One\nmore", "Two"))).decode("utf-8").splitlines()
    assert lines == ["#EXTM3U", "#EXTINF:90,One more", str(files[0]), "#EXTINF:90,Two", str(files[1])]


@pytest.fixture
def mp3(tmp_path):
    path = tmp_path / "t.mp3"
    run_ffmpeg(["-f", "lavfi", "-i", "sine=duration=1", "-ac", "2", "-metadata", "title=Real = title", "-metadata",
                "artist=Someone", str(path)], "write a test file")
    return path


def test_tags_of_the_file_are_kept(mp3, files):
    one, two = ET.fromstring(rekordbox_xml(_result([mp3, files[1]]), "Set")).find("COLLECTION")
    assert (one.get("Name"), one.get("Artist")) == ("Real = title", "Someone")
    assert (two.get("Name"), two.get("Artist")) == ("Two", "")  # no tags: the title of the crate


def test_files_with_a_complete_lame_tag_are_shifted(mp3):
    """ffmpeg writes "Lavc" where LAME writes its name; the checksum follows 34 bytes later."""
    assert not has_lame_tag(str(mp3))
    def times():
        root = ET.fromstring(rekordbox_xml(_result([mp3, mp3]), "S"))
        return [float(m.get("Start") or m.get("Inizio")) for tag in ("TEMPO", "POSITION_MARK") for m in root.iter(tag)]

    before = times()
    data = bytearray(mp3.read_bytes())
    info = data.index(b"Info") if b"Info" in data else data.index(b"Xing")
    data[info + 120 : info + 129] = b"LAME3.100"
    mp3.write_bytes(data)
    assert not has_lame_tag(str(mp3))  # the checksum is wrong now
    frame = info - 36
    data[info + 154 : info + 156] = export._crc16(bytes(data[frame : info + 154])).to_bytes(2, "big")
    mp3.write_bytes(data)
    assert has_lame_tag(str(mp3))
    assert np.subtract(times(), before) == pytest.approx(0.026, abs=1.1e-3)


@pytest.mark.parametrize("ending", ["mp3", "flac", "ogg"])
def test_tags_with_line_breaks_and_backslashes(tmp_path, ending):
    path = str(tmp_path / f"t.{ending}")
    codec = ["-c:a", "flac"] if ending == "ogg" else []
    run_ffmpeg(["-f", "lavfi", "-i", "sine=duration=1", *codec, "-metadata", "comment=one\r\n[two] a=b; #c",
                "-metadata", "title=ends with \\", "-metadata", "artist=Real", path], "write a test file")
    assert export._tags(path) == {"Name": "ends with \\", "Artist": "Real", "Comments": "one [two] a=b; #c"}


@pytest.mark.skipif(os.name == "nt", reason="needs links and POSIX paths")
def test_paths_through_a_linked_folder(tmp_path):
    (tmp_path / "real/sub").mkdir(parents=True)
    sf.write(tmp_path / "real/x.wav", np.zeros((9, 2)), 44100)
    (tmp_path / "link").symlink_to(tmp_path / "real/sub")
    assert Path(export._full(str(tmp_path / "link/../x.wav"))).samefile(tmp_path / "real/x.wav")
    assert export._full(str(tmp_path / "link")) == str(tmp_path / "link")  # not resolved without need
    assert export._full("/" + str(tmp_path / "real/x.wav")) == str(tmp_path / "real/x.wav")


def test_a_failed_export_does_not_cost_the_mix(files, tmp_path):
    from automix.report import write_outputs

    result = _result(files)
    result.audio = np.zeros((4410, 2), dtype=np.float32)
    (tmp_path / "m.rekordbox.xml").mkdir()
    out = write_outputs(result, tmp_path / "m", mp3=False)
    assert "rekordbox" not in out and Path(out["json"]).exists() and Path(out["playlist"]).exists()
    assert "The mix itself is complete" in Path(out["tracklist"]).read_text(encoding="utf-8")


def test_a_line_break_in_a_file_name_is_refused_by_the_playlist():
    with pytest.raises(export.AutomixError, match="line break"):
        m3u8(_result(["a\nb.wav", "c.wav"]))


def test_checksum_against_the_published_check_value():
    assert export._crc16(b"123456789") == 0xBB3D  # CRC-16/ARC
