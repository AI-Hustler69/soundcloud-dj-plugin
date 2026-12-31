---
name: dj-automix
description: Mix local audio files into one continuous, beat-matched DJ mix (time-stretch to one tempo, phrase-aligned transitions with a bass swap, optional samples such as loops, horns, vocals and risers placed on the grid, tracklist, cue sheet, Rekordbox XML and M3U8 playlist), or run a demo mix that needs no music and no API keys. Use when the user wants to auto-mix, beat-match or blend tracks they already have as files, turn a crate built with dj-crate into an actual mix, open the set in Rekordbox or other DJ software, or try the plugin out. Works only on files the user provides; never downloads anything.
---

# DJ automix (prototype)

Turn tracks the user **already has as local files** into a continuous mix with the bundled `automix` tool. No API keys are needed. Reply in the user's language.

## Hard rules

- Use **only files the user gives you** (paths they name, or files they upload). Never download, stream-rip or record audio from SoundCloud or anywhere else, and never suggest tools that do. If the user has no files yet, offer the demo (step 2), or point them to the track pages from `dj-crate`, where they can use SoundCloud's own Download button.
- Tell the user the result was checked by measurement, not by ear, and that they should listen before publishing.
- Always pass on the license note from the tracklist. "Free download" usually means personal use only, so a published mix needs every track's license to allow it.

## The command

Everything runs through one script that behaves the same on Windows, macOS and Linux. Below, `DJ` stands for:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/automix/dj.py" --data "${CLAUDE_PLUGIN_DATA}"
```

- On Windows use `py -3` instead of `python3`, or `python` if `py` is missing. The rest is the same in Git Bash and PowerShell.
- Python 3.11 or newer is needed. If `python3` is older, try `python3.13`, `python3.12` or `python3.11` before asking the user to install one.
- Keep the quotes, because the folders can contain spaces. Run one command at a time.

## 1. Check first, every session

```bash
DJ doctor
```

It changes nothing. It prints one line per requirement, and under each `FIX` line what to do.

- **Ready to mix:** go on.
- **Python packages missing:** tell the user it will download about 500 MB of Python packages into the plugin's own data folder and take a few minutes, then run `DJ setup`. It ends with the same check.
- **ffmpeg missing or without rubberband:** show the user the install command that `doctor` printed for their system, and ask before you run it. After installing, the terminal and Claude Code may need a restart so that they see it. Then run `DJ doctor` again.
- **No SoundCloud API keys:** not a problem here. Do not ask for them.

If a command fails, pass on its message: it says what to do. Do not work around it with another tool. If a track is too short for the blends, offer a smaller `--bars` or leaving the track out.

`setup`, `demo` and `mix` can take several minutes. Run them in the background, or with a timeout of 10 minutes, and tell the user that it takes a while.

## 2. No music at hand? Offer the demo

If the user has named no files, or just wants to see what the plugin does, offer the demo. It builds four synthetic drum & bass tracks and mixes them:

```bash
DJ demo -o "/abs/path/out/demo"
```

Then report as in step 5 and offer to mix the user's own files or to make a video of the demo with `dj-visuals`.

## 3. Build the crate file

The tool takes files, not folders. If the user names a folder, list the audio files in it, show them and ask for the order, or offer `--auto-order`.

Write a crate JSON with the tracks **in play order**. Copy what you know from `dj-crate` / `get_track`; it overrides the tool's own estimates:

```json
[
  {"path": "/abs/path/one.mp3", "title": "Artist A - One", "bpm": 174, "camelot": "8A", "license": "cc-by"},
  {"path": "/abs/path/two.mp3", "title": "Artist B - Two", "bpm": 172, "camelot": "9A", "license": "cc-by-nc"}
]
```

- Only `path` is required. `bpm` tells the beat detection where to look, which settles half-time and double-time doubts. Leave out what you do not know; never guess it.
- On Windows write paths with forward slashes (`C:/Users/me/Music/one.mp3`), because a backslash has a special meaning in JSON.
- Without metadata you can skip the file and use `--files` (step 4).

### Samples (optional)

If the user has samples (loops, horns, vocal shots, impacts, risers), use the object form of the crate: `{"tracks": [...], "samples": [...]}`. Each sample has a `path` and an anchor `at`:

- `{"transition": 1}`, or `{"transition": 1, "bar": -8}` to start 8 bars before it;
- `{"track": "Title" or 2, "bar": 32}`. Use titles when `--auto-order` may reorder the tracks;
- `{"time": "05:12"}`, snapped to the nearest downbeat.

Further fields:
- `"align": "end"` lets a riser finish on the anchor;
- `"bars": 8` makes a loop repeat for 8 bars. Give it for 1-bar loops at drum & bass tempos too, because files under 1.5 s otherwise count as one-shots;
- `"gain_db": -6` sets the level (default −3);
- `"kind": "loop"` or `"oneshot"` overrides auto-detection.

Loops are stretched to the mix tempo; one-shots keep their tempo, and their attack lands on the beat.

If the user does not say where samples should go, propose positions that DJs typically use and say what you chose:
- a horn or impact on a transition's incoming downbeat or on a drop;
- a percussion loop over the 8 bars before a transition;
- a riser ending on a drop.

## 4. Mix

```bash
DJ mix --crate "/abs/path/crate.json" -o "/abs/path/out/mix"
```

Options:
- `--files a.mp3 b.mp3 ...` instead of `--crate`;
- `--bpm 174` for a fixed tempo (the default is the crate's median);
- `--bars 32` for longer blends (default 16; must be even);
- `--auto-order` to sort by BPM and Camelot;
- `--bpm-range 120 135` says which tempos to expect. The default 160–190 suits drum & bass; a track with a clear beat outside it is measured at its own tempo, with a warning. Set the range for house, techno and other genres;
- `--clash-bars 8` for a shorter blend where two keys clash (DJs cut quickly between clashing basslines). Use it whenever the order has a `clash` you cannot avoid;
- `--lufs -9` sets the master loudness (the default -9 LUFS suits a club mix); `--no-limiter` only sets the true peak.

The master is limited to that loudness under a -1.5 dBTP true-peak ceiling, and the MP3 is checked to stay under -1 dBTP after encoding.

Write the output next to the user's files or in their project, not inside `${CLAUDE_PLUGIN_ROOT}`, which is replaced on update.

## 5. Report back

Read the printed tracklist (also written to `mix.tracklist.txt`) and tell the user:

- where `mix.mp3`, `mix.wav`, `mix.cue` and `mix.json` are;
- that `mix.playlist.m3u8` and `mix.rekordbox.xml` (with beat grids and cue points) hold the same set of original tracks for DJ software. Add that the XML is not yet tested in Rekordbox, and that they should ask you for the steps and back up their library before importing it;
- the tracklist with timestamps, each track's tempo change in %, and the key relation of every transition (`adjacent`, `relative`, `clash`, …). If a key is marked as uncertain, say so and name the alternative it gives;
- the **measured beat alignment** per transition (median over 4-bar parts). Within about ±5 ms is tight. Larger values mean the beat grid of that track is unreliable, so suggest checking it. If the tracklist names an "irregular passage", only part of the blend is off (often an intro effect that is not on the beat): mention it so the user listens to that spot;
- the `Master:` line: loudness, true peak and the deepest limiter gain reduction. If a warning says the target was not reached, the tracks have sharp transients that more limiting would crush; say so;
- every warning (for example a tempo change above 8 %, or a tempo outside the expected range);
- every sample with its time, type (loop or one-shot), tempo change and anchor;
- the license note. It covers samples too: sample packs have their own licenses.

Then offer a video: the `dj-visuals` skill turns the mix (with its `mix.json`) into a YouTube video or a vertical reel of the best drop.

## Set for DJ software

If the user wants the set in Rekordbox, explain the import from the "Open the set in Rekordbox" section of `${CLAUDE_PLUGIN_ROOT}/automix/README.md`. Always say: back up the library first, because importing the XML can replace beat grids, cues, keys, titles and comments of tracks that are already there; check the grids before playing; the export has not been tested in Rekordbox itself. For other programs suggest `mix.playlist.m3u8`, which has the order but no cues.

## Limits to mention when relevant

- The tool assumes constant tempo, 4/4 and a kick on the downbeat. Tracks with tempo changes, half-time intros or no kick on "1" can get a wrong grid.
- Keys estimated from audio are estimates. They were tested on synthetic tracks only, and major/minor or relative-key mix-ups happen, so prefer metadata keys. When the order matters and there is no metadata, say that the keys are estimates.
- Mix points are chosen by phrase structure, not taste: it mixes out at the last 8-bar phrase that leaves room for the blend.
