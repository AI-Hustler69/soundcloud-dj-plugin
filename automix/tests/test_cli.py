"""The command line: mistakes give one clear line and exit code 2, before any slow work. No rendering here."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import automix.__main__ as cli
from automix.analysis import TrackAnalysis
from automix.mixer import MixResult, PlacedTrack, Transition


@pytest.fixture
def wavs(tmp_path):
    for name in ("one", "two", "horn"):
        sf.write(tmp_path / f"{name}.wav", np.zeros((4410, 2)), 44100)
    return tmp_path


@pytest.fixture(autouse=True)
def no_slow_work(monkeypatch):
    def stop(*a, **k):
        raise AssertionError("the analysis started although the input is wrong")

    monkeypatch.setattr(cli, "analyze", stop)


def _crate(folder, data, **kw):
    p = folder / "crate.json"
    p.write_text(data if isinstance(data, str) else json.dumps(data), **{"encoding": "utf-8", **kw})
    return str(p)


def _fails(capsys, argv, *say):
    assert cli.main([str(a) for a in argv]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("automix: ") and err.count("\n") == 1  # one line, no traceback
    for s in say:
        assert s in err
    return err


# ---------------------------------------------------------------- mistakes in the crate

@pytest.mark.parametrize("data,say", [
    ('[{"path": "one.wav",}]', "not valid JSON (line 1"),
    ('[{"path": "C:\\Music\\one.wav"}]', "write Windows paths with /"),
    ([], "non-empty list of tracks"),
    ("5", "non-empty list of tracks"),
    ({"samples": []}, "non-empty list of tracks"),
    ([{"title": "One"}], 'track 1 in the crate file needs a "path"'),
    (["one.wav"], 'track 1 in the crate file needs a "path"'),
    ([{"path": "one.wav", "camelot": "Am"}], '"camelot" must look like'),
    ([{"path": "one.wav", "bpm": "fast"}], '"bpm" must be a number'),
    ([{"path": "one.wav"}, {"path": "gone.wav"}], "file was not found"),
    ({"tracks": [{"path": "one.wav"}], "samples": [{"path": "horn.wav"}]}, "sample 1 (horn) needs a position"),
    ({"tracks": [{"path": "one.wav"}], "samples": [{"path": "horn.wav", "at": {"transition": 1}}]}, "transition 1 does not exist"),
    ({"tracks": [{"path": "one.wav"}], "samples": [{"path": "gone.wav", "at": {"track": 1}}]}, "file was not found"),
    ({"tracks": [{"path": "one.wav"}], "samples": [{"path": "horn.wav", "at": {"track": 1}, "kind": "hit"}]}, "auto, loop, oneshot"),
    ({"tracks": [{"path": "one.wav"}], "samples": [{"path": "horn.wav", "at": {"track": 1}, "bars": 0}]}, "whole number"),
    ({"tracks": [{"path": "one.wav"}], "samples": [{"path": "horn.wav", "at": {"track": 1}, "gain_db": "-3"}]}, '"gain_db" must be a number'),
])
def test_crate_mistakes(wavs, capsys, data, say):
    _fails(capsys, ["mix", "--crate", _crate(wavs, data), "-o", wavs / "out/mix"], say)


def test_missing_crate(tmp_path, capsys):
    _fails(capsys, ["mix", "--crate", tmp_path / "none.json"], "none.json", "cannot be read")


def test_crate_accepts_a_byte_order_mark_home_paths_and_nulls(wavs, monkeypatch):
    monkeypatch.setenv("HOME", str(wavs))
    monkeypatch.setenv("USERPROFILE", str(wavs))
    crate = _crate(wavs, [{"path": "~/one.wav", "title": None, "camelot": None, "bpm": 174, "license": None}], encoding="utf-8-sig")
    tracks, samples = cli._load_crate(crate)
    assert tracks == [{"path": str(wavs / "one.wav"), "title": "one", "bpm": 174}] and samples == []


def test_a_name_that_starts_with_a_tilde_is_not_a_home_folder(wavs):
    crate = _crate(wavs, [{"path": "~one.wav"}])
    assert cli._load_crate(crate)[0][0]["path"] == str(wavs / "~one.wav")
    assert cli.output_paths("~mix")["wav"].name == "~mix.wav"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not allow a colon in a file name")
def test_a_colon_in_a_relative_name_is_not_a_network_protocol(wavs, monkeypatch):
    from automix.report import _encode_mp3
    from automix.stretch import load_stereo, probe_audio

    monkeypatch.chdir(wavs)
    (wavs / "one.wav").rename("Artist: One.wav")
    probe_audio("Artist: One.wav")
    assert len(load_stereo("Artist: One.wav")) == 4410
    _encode_mp3(Path("Artist: One.wav"), Path("Set: One.mp3"))
    assert (wavs / "Set: One.mp3").stat().st_size > 0


# ---------------------------------------------------------------- mistakes in the options

@pytest.mark.parametrize("extra,say", [
    (["--bars", "15"], "--bars must be an even number"),
    (["--clash-bars", "3"], "--clash-bars must be an even number"),
    (["--bpm", "0"], "--bpm must be more than 0"),
    (["--bpm-range", "190", "160"], "--bpm-range needs a low and a higher tempo"),
    (["--lufs", "9"], "--lufs must be between"),
])
def test_option_mistakes(wavs, capsys, extra, say):
    _fails(capsys, ["mix", "--files", wavs / "one.wav", wavs / "two.wav", "-o", wavs / "out/mix", *extra], say)


def test_missing_and_unreadable_audio(wavs, capsys):
    _fails(capsys, ["analyze", wavs / "gone.wav"], "gone.wav", "not found")
    (wavs / "broken.mp3").write_bytes(b"this is not audio" * 100)
    _fails(capsys, ["mix", "--files", wavs / "one.wav", wavs / "broken.mp3", "-o", wavs / "out/mix"],
           "could not read audio from", "broken.mp3")


def test_missing_ffmpeg_says_how_to_install_it(wavs, capsys, monkeypatch):
    monkeypatch.setattr("automix.ffmpeg.find_ffmpeg", lambda: (None, False))
    _fails(capsys, ["demo", "-o", wavs / "demo/mix"], "ffmpeg was not found", "nstall")
    assert not (wavs / "demo").exists()


def test_the_output_never_overwrites_an_input(wavs, capsys):
    one, two = wavs / "one.wav", wavs / "two.wav"
    before = one.read_bytes()
    _fails(capsys, ["mix", "--files", one, two, "-o", wavs / "one", "--no-mp3"], "would overwrite your file")
    (wavs / "sub").mkdir()
    _fails(capsys, ["mix", "--files", one, two, "-o", wavs / "sub" / ".." / "one.wav"], "would overwrite your file")
    crate = _crate(wavs, {"tracks": [{"path": "one.wav"}, {"path": "two.wav"}], "samples": [{"path": "horn.wav", "at": {"track": 1}}]})
    _fails(capsys, ["mix", "--crate", crate, "-o", wavs / "crate"], "crate.json")
    _fails(capsys, ["mix", "--crate", crate, "-o", wavs / "horn"], "horn.wav")
    assert one.read_bytes() == before


def test_an_output_that_cannot_work_is_refused(wavs, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(cli.os, "access", lambda *a, **k: False)
        with pytest.raises(cli.AutomixError, match="write-protected"):
            cli._check_output(str(wavs / "out/mix"), True, [])
    with monkeypatch.context() as m:
        m.setattr(sys, "platform", "win32")
        with pytest.raises(cli.AutomixError, match="Windows does not allow : in a file name"):
            cli._check_output(str(wavs / "Set: One"), True, [])


# ---------------------------------------------------------------- a good run, with the slow parts replaced

@pytest.fixture
def stubbed(monkeypatch):
    hints = []

    def analyze(path, bpm_range, bpm_hint=None):
        hints.append(bpm_hint)
        return TrackAnalysis(path=path, duration=60, bpm=174.0, first_downbeat=0, beat_period=60 / 174, key="A minor",
                             camelot="8A", key_confidence=0.9, bars=40, bar_energy=[1.0], warnings=["check the tempo"])

    def render(tracks, **kw):
        placed = [PlacedTrack(t.title, i * 30.0, i * 30.0, 60, 174.0, 0.0, "8A", "metadata", "8A", t.license) for i, t in enumerate(tracks)]
        return MixResult(np.zeros((4410, 2), dtype=np.float32), 174.0, placed,
                         [Transition(a.title, b.title, 30, 40, 50, 16, "same") for a, b in zip(placed, placed[1:])],
                         sources=tracks, bpm_exact=174.0)

    monkeypatch.setattr(cli, "analyze", analyze)
    monkeypatch.setattr(cli, "render_mix", render)
    return hints


def test_the_crate_tempo_is_passed_as_a_hint(wavs, stubbed, capsys):
    crate = _crate(wavs, [{"path": "one.wav", "bpm": 87}, {"path": "two.wav"}, {"path": "horn.wav", "bpm": 0}])
    assert cli.main(["mix", "--crate", crate, "-o", str(wavs / "out/mix"), "--no-mp3"]) == 0
    assert stubbed == [87, None, None]


def test_analyze_prints_warnings(wavs, stubbed, capsys):
    assert cli.main(["analyze", str(wavs / "one.wav")]) == 0
    row = json.loads(capsys.readouterr().out)
    assert row["warnings"] == ["check the tempo"] and "bar_energy" not in row


def test_the_tracklist_prints_on_a_legacy_windows_code_page(wavs, stubbed, monkeypatch):
    """A pipe on Windows uses cp1252 before Python 3.15, which has no arrow and no Cyrillic."""
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    crate = _crate(wavs, [{"path": "one.wav", "title": "Привет"}, {"path": "two.wav", "title": "Two"}])
    assert cli.main(["mix", "--crate", crate, "-o", str(wavs / "out/mix"), "--no-mp3"]) == 0
    sys.stdout.flush()
    assert "Привет → Two" in raw.getvalue().decode("utf-8")


def test_a_file_name_that_is_not_utf8_does_not_stop_the_tracklist():
    assert cli._title("caf\udce9.wav") == "caf?"
    assert cli._title("Привет.wav") == "Привет"


def test_a_file_that_cannot_be_written_is_explained(wavs, stubbed, monkeypatch, capsys):
    def locked(*a, **k):
        raise PermissionError(13, "Permission denied", "mix.wav")

    monkeypatch.setattr(cli, "write_outputs", locked)
    assert cli.main(["mix", "--files", str(wavs / "one.wav"), "-o", str(wavs / "out/mix")]) == 2
    assert "the mix could not be written" in capsys.readouterr().err


def test_demo_names_the_next_step_and_keeps_json_on_stdout(wavs, stubbed, monkeypatch, capsys):
    def build(folder):
        return [{"path": str(wavs / "one.wav"), "title": "Synth One"}]

    monkeypatch.setattr("automix.demo.build_demo", build)
    assert cli.main(["demo", "-o", str(wavs / "demo/mix")]) == 0
    out, err = capsys.readouterr()
    files = json.loads(out[out.index("{"):])
    assert files["mp3"].endswith("mix.mp3")
    last = err.strip().splitlines()[-1]
    assert last.startswith("Next:") and f'visuals "{files["mp3"]}" --mix-json "{files["json"]}"' in last


# ---------------------------------------------------------------- mistakes found by a newcomer test

def test_a_folder_instead_of_files_is_explained(wavs, capsys):
    _fails(capsys, ["mix", "--files", wavs, "-o", wavs / "m"], "is a folder", "List the audio files in it")
    _fails(capsys, ["visuals", wavs, "-o", wavs / "v.mp4"], "is a folder")


def test_backslashes_that_form_valid_escapes_are_explained(wavs, capsys):
    crate = _crate(wavs, r'[{"path": "D:\new\track.mp3"}]')  # valid JSON: \n and \t are control characters
    _fails(capsys, ["mix", "--crate", crate, "-o", wavs / "m"], "write Windows paths with /")


def test_output_names(wavs, capsys):
    one = wavs / "one.wav"
    _fails(capsys, ["mix", "--files", one, "-o", wavs], "is a folder", "Give the mix a name")
    _fails(capsys, ["mix", "--files", one, "-o", f"{wavs / 'new'}/"], "is a folder")
    _fails(capsys, ["visuals", one, "-o", wavs / "video"], "ends in .mp4")


def test_a_wrong_ffmpeg_variable_is_named(monkeypatch):
    from automix import ffmpeg

    monkeypatch.setenv("AUTOMIX_FFMPEG", "/wrong/ffmpeg")
    assert "AUTOMIX_FFMPEG points to /wrong/ffmpeg" in ffmpeg.not_found_text()
    monkeypatch.delenv("AUTOMIX_FFMPEG")
    assert ffmpeg.not_found_text() == "ffmpeg was not found"
