# Changelog

Versions follow [semantic versioning](https://semver.org). Before 1.0, a minor version can change behaviour.

## 0.7.0 (not released yet)

- Every mix also writes the set for DJ software: `mix.rekordbox.xml` with beat grids and memory cues at the mix points, and `mix.playlist.m3u8`. Both point to the original files. Not yet tested in Rekordbox itself.

## 0.6.0 (2026-12-31)

For people who try the plugin for the first time, and for sets that are not drum & bass.

### Added

- `automix/dj.py`: one command for `doctor`, `setup`, `demo`, `mix`, `analyze` and `visuals` that works the same on Windows, macOS and Linux. `doctor` says what is missing and how to install it. The skills run it first.
- The skills offer the demo mix when there is no music at hand, and say what works without API keys.
- `dj-visuals` skill and `visuals` command: an audio-reactive video of a mix as 16:9, a 9:16 reel or a square (developed as 0.5.0, which was never released).
- Crate files can carry `bpm`, for example from SoundCloud, to guide the beat detection.
- `get_playlist` has an `offset` to continue long playlists.
- CI on Linux, Windows and macOS, a plugin icon, `PRIVACY.md`, `SECURITY.md` and an MCP registry entry.

### Changed

- **Key detection** combines two key profiles with the most common bass note and reports how sure it is. On 120 difficult synthetic tracks that were not used for tuning, 104 keys are exactly right, against 43 before. It has not been measured on a labelled set of real music. Uncertain keys are marked in the tracklist with the runner-up.
- `search_tracks` and `get_playlist` return shorter rows, with license and link notes in one legend. `get_playlist` lists 100 tracks per call by default (was 200).
- Results are sent once, as compact JSON text, without the duplicate `structuredContent`.
- A link counts as a free download only if its title says so. A bare "Download" counts only on file hosts and download gates.
- An `-o` name keeps its dots ("My Mix vol. 2").

### Fixed

- **Tempo:** a house or techno track with the default settings got a plausible but wrong tempo (124 BPM read as 165). Tracks with a clear beat outside 160–190 BPM are now measured at their own tempo, with a warning.
- **Python 3.11** could not install the packages.
- **Windows:** printing a tracklist into a pipe crashed the mix command.
- **macOS:** the instructions named an ffmpeg without the filter that mixing needs. Homebrew's `ffmpeg-full` is now recommended and found without changing `PATH`.
- Mixing a long set needs far less memory.
- A mix can no longer overwrite one of its own input files.
- Short loops (1 bar at drum & bass tempos) repeat when `bars` is given.
- Mistakes in options, crate files and samples are found before the analysis and explained in one line, as are missing, broken, silent and too-short audio files.
- A last track shorter than the blend into it, very long intros and samples placed after the end of the mix are handled.
- **MCP server:** stalled connections end after 20 seconds, proxies written as `host:port` work, results found before a rate limit are kept, and network, proxy, login and server errors say what to do next.
- npm audit advisories in the dependencies.

## 0.4.0 (2026-11-17)

- Mastering to a loudness target (-9 LUFS) with a true-peak limiter; tracks are levelled by LUFS; the MP3 is checked after encoding.
- `--clash-bars` for shorter blends where keys clash.

## 0.3.0 (2026-11-15)

- Samples on the beat grid: tempo-synced loops and one-shots.

## 0.2.1 (2026-11-15)

- More robust beat grid on dense, distorted tracks.

## 0.2.0 (2026-11-14)

- `dj-automix` skill and the automix prototype.

## 0.1.1 (2026-11-04)

- Clearer errors without API keys; links without `https://` are accepted.

## 0.1.0 (2026-11-04)

- First version: SoundCloud MCP server and `dj-crate` skill.
