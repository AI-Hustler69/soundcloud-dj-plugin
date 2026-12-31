# automix (prototype)

Beat-matched DJ mixes from **local audio files you are allowed to use**, for example tracks you downloaded with the artist's own Download button after building a crate with this plugin's `dj-crate` skill. In Claude Code the `dj-automix` and `dj-visuals` skills run it for you; this page covers running it by hand. No API keys are needed.

automix **never downloads anything** and never touches streams. It works only on files you give it.

## What it does

1. **Analyses** every track: tempo, a sample-accurate beat/downbeat grid, an estimate of the musical key (Camelot) with a confidence, and energy per bar.
2. **Beat-matches**: time-stretches every track to one tempo (the median of the crate, or `--bpm`) with [Rubber Band](https://breakfastquay.com/rubberband/) through ffmpeg, preserving pitch, then re-measures the grid on the stretched audio.
3. **Plans** transitions on phrase boundaries (every 8 bars): the incoming track's first downbeat lands on the outgoing track's mix-out downbeat, with 16 bars of overlap by default.
4. **Blends** like a DJ with a bass swap: the incoming highs rise over the first half, the bass lines swap at the midpoint (never two bass lines at once), and the outgoing highs fade over the second half.
5. **Exports** `mix.mp3` / `mix.wav`, a tracklist with timestamps, a `.cue` sheet, the set for [Rekordbox and other DJ software](#open-the-set-in-rekordbox-or-other-dj-software) and a JSON report. The report includes the measured beat alignment of every transition (median over 4-bar parts), BPM and stretch per track, key relations and licenses.

## Install

You need Python 3.11 or newer and ffmpeg with the `rubberband` filter: `brew install ffmpeg-full` on macOS (the plain `ffmpeg` formula lacks it), `winget install Gyan.FFmpeg` on Windows, `sudo apt install ffmpeg` on Debian and Ubuntu.

`dj.py` is the one command for everything. Run it from this `automix/` folder. **On Windows, write `py -3` instead of `python3`.**

Check what is there and what is missing:

```bash
python3 dj.py doctor
```

Create the Python environment and install the packages (about 500 MB, a few minutes):

```bash
python3 dj.py setup
```

If ffmpeg is somewhere unusual, set `AUTOMIX_FFMPEG` to its full path.

## Use

Try it without any music. This generates four synthetic DnB tracks and mixes them:

```bash
python3 dj.py demo -o out/demo
```

Mix your own files in play order:

```bash
python3 dj.py mix --files a.mp3 b.mp3 c.mp3 -o out/mymix
```

Or use a crate file. Only `path` is required; the rest can be copied from the plugin's `get_track` output. `camelot` overrides the audio estimate, and `bpm` tells the beat detection where to look. On Windows write paths with forward slashes (`C:/Users/me/one.mp3`):

```json
[
  {"path": "tracks/one.mp3", "title": "Artist A - One", "bpm": 174, "camelot": "8A", "license": "cc-by"},
  {"path": "tracks/two.mp3", "title": "Artist B - Two", "camelot": "9A", "license": "cc-by-nc"}
]
```

```bash
python3 dj.py mix --crate crate.json -o out/mymix --bars 16
```

### Open the set in Rekordbox or other DJ software

Every mix also writes two files that point to your **original** tracks, so you can play the same set yourself:

- `mymix.rekordbox.xml` for Rekordbox: a playlist in play order, with tempo, beat grid, key and memory cues for each track (`Mix in`, `Bass in`, `Mix out`, `Bass out`, `End`). The first track has `Start` instead of the mix-in cues, and the last one has no mix-out cues. A key that is marked as uncertain is left out.
- `mymix.playlist.m3u8`: the playlist alone, without cues, for programs that read this common format.

To import the XML in Rekordbox (menu names can differ between versions):

1. In *Preferences → Advanced → Database*, choose the file under *rekordbox xml*.
2. In *Preferences → View → Layout*, tick *rekordbox xml*, so that it shows in the tree on the left.
3. Open it in the tree and drag the playlist to *Playlists*.

**Back up your Rekordbox library first.** For tracks that are already in it, the import can replace your own beat grids, cues, key, and details such as title, artist, genre and comments (the file holds those from the tags of your audio files). In that case import only the `.m3u8` (*File → Import → Import Playlist*).

Check the beat grid of each track before you play. The files were checked against XML files that Rekordbox wrote and with an independent reader, but **not yet in Rekordbox itself**. MP3 files with a complete LAME tag get a 26 ms correction that the Mixxx project measured. Both files contain the full paths of your music, so they stop working when you move it, and you may not want to share them.

Options:
- `--bpm 174` fixes the target tempo.
- `--bars 32` sets a longer blend.
- `--auto-order` sorts the crate by BPM and Camelot compatibility.
- `--bpm-range 120 135` says which tempos to expect. The default is 160–190 (drum & bass). A track with a clear beat outside the default range is measured at its own tempo, with a warning.
- `--clash-bars 8` gives transitions between clashing keys a shorter blend.
- `--lufs -9` sets the master loudness (default -9 LUFS); `--no-limiter` turns the limiter off and only sets the true peak to -1.5 dBTP.
- `--no-mp3` writes only the WAV.
- `--data DIR`, before the command (`dj.py --data DIR mix ...`), keeps the Python environment in another folder. The plugin's skills use it.

The master: every track is levelled by integrated loudness (ITU-R BS.1770) before blending, the mix is
brought to the loudness target with a look-ahead true-peak limiter (ceiling -1.5 dBTP, at most 12 dB of
gain reduction; the tracklist warns if the result ends more than 0.5 LU below the target), and the MP3 is decoded and measured after
encoding and re-encoded quieter if it would go over -1 dBTP.

To inspect tracks without mixing:

```bash
python3 dj.py analyze a.mp3 b.mp3
```

## Samples (loops and one-shots)

Put samples on top of the mix (horns, vocal shots, impacts, percussion loops, risers) by giving the crate an object form with a `samples` list:

```json
{
  "tracks": [
    {"path": "tracks/one.mp3", "title": "Artist A - One", "camelot": "12A"},
    {"path": "tracks/two.mp3", "title": "Artist B - Two"}
  ],
  "samples": [
    {"path": "samples/horn.wav", "at": {"transition": 1}, "gain_db": -4},
    {"path": "samples/perc_172.wav", "at": {"transition": 1, "bar": -8}, "bars": 8, "gain_db": -8},
    {"path": "samples/riser.wav", "at": {"track": 2, "bar": 32}, "align": "end"},
    {"path": "samples/vocal.wav", "at": {"time": "05:12"}}
  ]
}
```

**Where it lands (`at`):**
- `{"transition": N, "bar": B}`: the N-th transition's incoming downbeat, plus B bars. B may be negative.
- `{"track": N or "title", "bar": B}`: bar B of a track. N is 1-based in the final play order, so with `--auto-order` refer to tracks by title.
- `{"time": "mm:ss"}`: a mix time, snapped to the nearest downbeat (`"snap": false` keeps it exact).
- `"align": "end"` makes the sample *finish* at the anchor, which suits risers into a drop.

**Loop or one-shot:** this is detected automatically. Force it with `"kind": "loop"` or `"kind": "oneshot"`.
- **Loops:** a file whose length is within 6 % of 1/2/4/8/16 bars at the mix tempo (half- or double-time loops included). A file under 1.5 s, such as a 1-bar loop above 160 BPM, counts as a loop only if you give `bars`, `loop_bars` or `"kind": "loop"`. It is time-stretched to the mix tempo and repeated for `bars` bars (default: one pass). `loop_bars` overrides the detected loop length. Loops should start exactly on their first downbeat, as most sample-pack loops do.
- **One-shots:** everything else, played at the original tempo. The sound's attack (not the start of the file) lands on the beat, so a little silence before the hit is fine.

**Level:** `gain_db` sets it (default −3 dB). Samples are summed before the master limiter.

The tracklist lists every sample with its time, type, tempo change and anchor. The same licensing rules apply to samples: use only packs whose license allows them in a published mix.

## Video for a mix

`visuals` renders an audio-reactive MP4 of a mix: the whole set for YouTube, a vertical reel or a square clip.

```bash
python3 dj.py visuals out/mymix.mp3 --mix-json out/mymix.json -o out/mymix_youtube.mp4 --title "DJ NAME - SESSION" --stills 4
```

```bash
python3 dj.py visuals out/mymix.mp3 --mix-json out/mymix.json --format reel --reel-auto --duration 30 -o out/mymix_reel.mp4
```

- **Drums from the mixed audio:** kick (35–120 Hz), snare (1.2–4.5 kHz) and hats (7–14 kHz) are taken as spectral flux in their own bands, normalised to the local level so breakdowns and drops both react. No stems are needed.
- **What reacts:**
  - kick: the orb swells;
  - snare: shockwave rings and a flash;
  - hats: particles and a rim ripple;
  - bass and level: the tunnel.
- **From the mix JSON:** each track's colour (crossfaded over its blend), its title (shown once its blend is over) and the drops. `--reel-auto` starts 8 bars before the bass swap with the most energy after it.
- **Options:** `--format youtube|reel|square`, `--start`/`--duration`, `--palette neon|ice|fire|toxic`, `--fps`, `--workers` (default: CPU cores - 1), `--preset` (x264).
- **Speed:** frames are drawn in parallel processes at half size and scaled up by ffmpeg, so more CPU cores make it faster. Expect a whole set to take on the order of its own length on a 4-core machine; try `--duration 20` first.
- **File size:** roughly 4 GB per hour at the YouTube size (calculated from short clips). `--preset veryfast` gives somewhat smaller files for about twice the encoding time.
- **Titles:** long titles get up to two lines, then "…". To shorten one, edit it in the mix JSON. Emoji are left out.
- **Without automix:** you can write the mix JSON by hand: `{"tracks": [{"title": "One", "first_downbeat": 0}, {"title": "Two", "first_downbeat": 180.5}]}`, times in seconds. `transitions` is optional; if you list it, give one entry per track change.
- **While rendering** the file is called `NAME.part.mp4`.

## Tests

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m pytest -q tests
```

On Windows the interpreter is `.venv\Scripts\python.exe`. The tests use synthetic tracks with known tempo, downbeat and key (no third-party audio, no network). They check:
- tempo within ±0.05 BPM and downbeat within 3 ms, including a downbeat at sample 0 and long leading silence;
- key estimates, including tracks with a distorted bass and noise;
- transitions aligned within 3 ms and starting on phrase boundaries;
- the bass swap actually preventing double bass;
- no clipping, the exported beat grid and cue points against the known grid of the original files, and that the outputs and the license note are written.

## Limits (prototype)

- **Constant tempo, 4/4, a kick on the downbeat** are assumed (true for most DnB, house and techno). Tracks with tempo changes, half-time intros or no kick on "1" can get a wrong grid.
- **Key detection is an estimate.** It combines two key profiles with the most common bass note. On 120 difficult synthetic tracks that were not used for tuning it named the exact key for 104, against 43 for the method used up to 0.5.0 (`tests/bench_keys.py 2 3`). It has **not been measured on a labelled set of real music**. Uncertain keys are marked in the tracklist with the runner-up. Pass `camelot` from metadata when you have it.
- **Samples are placed where you say.** It does not choose sample positions itself, and does not duck or EQ the tracks under a sample.
- **Mix points are chosen by structure, not taste.** It blends from the last 8-bar phrase that leaves room for the transition. It does not judge energy, vocals or the "right moment" like a DJ.
- **Tempo:** every track is stretched to one tempo, and stretches beyond ±8 % are flagged.
- **No listening test was possible here.** Alignment and the bass swap are verified by measurement. Listen before you publish.

## Licensing

You are responsible for having the right to use each file. "Free download" usually means **personal use only**. Before you publish, stream or monetise a mix, check every track's license and ask the artists when in doubt. The tracklist repeats this note and lists each track's license when you provide it.
