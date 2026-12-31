---
name: dj-visuals
description: Make an audio-reactive video for a DJ mix - a YouTube video of the whole set (16:9), a vertical reel of the best drop (9:16) or a square clip - where the visuals react separately to kick, snare and hi-hats, each track has its own colour and its title appears once its blend is over. Use when the user wants a video, visualizer, reel, Instagram/TikTok clip or YouTube upload for a mix, especially one made with dj-automix. Works only on audio files the user provides.
---

# DJ visuals

Render a video for a mix the user **already has as a file**, with the `visuals` command of the bundled `automix` tool. Reply in the user's language.

## Hard rules

- Use only audio files the user gives you. Never download or rip audio.
- The video carries the music. Before the user publishes it (YouTube, Instagram, TikTok), pass on the license note: every track in the mix needs a license that allows it. "Free download" usually means personal use only.
- The look was checked on still frames, not by watching: tell the user to watch the result before posting.

## The command

One script runs everything, the same on Windows, macOS and Linux. It shares its Python environment with `dj-automix`. Below, `DJ` stands for:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/automix/dj.py" --data "${CLAUDE_PLUGIN_DATA}"
```

On Windows use `py -3` instead of `python3`, or `python` if `py` is missing. Python 3.11 or newer is needed (try `python3.13`, `python3.12` or `python3.11` if `python3` is older). Keep the quotes, because the folders can contain spaces.

## 1. Check first, every session

```bash
DJ doctor
```

It changes nothing and prints what to do under each `FIX` line.

- **Python packages missing:** tell the user it will download about 500 MB of Python packages into the plugin's own data folder and take a few minutes, then run `DJ setup`.
- **ffmpeg missing:** show the user the printed install command and ask before you run it. An ffmpeg without the rubberband filter is fine for videos, even if `doctor` says it is not ready to mix.
- **No SoundCloud API keys:** not needed here. Do not ask for them.

If the user has no mix yet and wants to see what this does, offer the demo: `DJ demo -o "/abs/path/out/demo"` builds and mixes four synthetic tracks, and `demo.mp3` with `demo.json` can then be rendered.

`setup` and `demo` can take several minutes. Run them in the background, or with a timeout of 10 minutes, and say that it takes a while.

## 2. Render

```bash
DJ visuals "/abs/path/mix.mp3" --mix-json "/abs/path/mix.json" -o "/abs/path/out/set_youtube.mp4" --title "DJ NAME - JUMP UP SESSION" --stills 4
```

Options:
- `--mix-json`: the JSON report `automix mix` wrote next to the mix. It gives track titles, one colour per track (crossfaded during blends) and the drops for `--reel-auto`. Without it the video still works, with no titles.
- `--format youtube | reel | square`: 1920x1080, 1080x1920 or 1080x1080. The default is `youtube`.
- `--reel-auto --duration 30`: picks the most energetic drop and starts 8 bars before it. Use it for reels unless the user names a moment. A manual moment is `--start 1190 --duration 30`, in seconds.
- `--title`: the header text (DJ name, event, session name). In a reel the header sits near the top edge, where Instagram and YouTube may cover it; for posting there, suggest leaving it out and adding a caption in the app.
- `--palette neon | ice | fire | toxic`.
- `--stills 4`: also saves 4 PNG frames, so you can look at the result without playing it.
- `--fps 30` (default), `--workers N` (default: CPU cores - 1), `--preset` (x264, default `superfast`; `veryfast` gives somewhat smaller files for about twice the encoding time).

For a whole set, run it in the background. It can take about as long as the set itself on a 4-core machine; more cores make it faster. While it renders, the file is called `NAME.part.mp4`. Render a 20-second test with `--stills` first so the user can approve the look and the title.

If the user has no mix JSON (a mix from other software), render without it. Offer to add titles if they give you a tracklist with timestamps: write a small JSON, `{"tracks": [{"title": "One", "first_downbeat": 0}, {"title": "Two", "first_downbeat": 180.5}]}`, with times in seconds. For colour blends add `"transitions": [{"start": s, "end": s}]`, exactly one per track change. `--reel-auto` also needs `bpm` and each `bass_swap`; without them use `--start`.

## 3. Check and report

- Look at the stills (open the PNGs). Check that the title is readable and not cut off, and that the frame is neither almost black nor blown out. If it is, adjust `--title` (the header), the title in the mix JSON (long ones are cut with "…") or the palette and re-render the test. Emoji are left out of titles.
- Tell the user where the MP4 and the stills are, the format and length, and for a reel where it starts in the mix and why (which drop).
- Pass on the license note.

## What reacts to what

| Sound | Visual |
|---|---|
| kick | the centre orb swells and its rim glows |
| snare | a shockwave ring leaves the orb, with a short flash |
| hi-hats | particles sparkle and fly faster; the orb rim ripples |
| bass and overall level | the tunnel in the background moves faster and gets brighter |

Drums are detected from the mixed audio (spectral flux in separate bands), so no stems are needed. Very dense or heavily distorted passages can blur the kick and snare apart.
