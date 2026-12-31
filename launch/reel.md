# 30-second reel

One file for Instagram Reels and YouTube Shorts: 1080×1920, 30 fps. All audio is synthetic, made by `automix/automix/synth.py`, so there is no rights question. Do not use a SoundCloud "free download" here: that usually covers personal use only.

## Render

Run from the repository folder (`py -3` instead of `python3` on Windows).

```bash
python3 automix/dj.py demo -o out/demo
```

```bash
python3 automix/dj.py visuals out/demo.mp3 --mix-json out/demo.json --format reel --reel-auto --duration 30 --title "MIXED BY CLAUDE CODE" --stills 4 -o out/reel.mp4
```

The clip starts 8 bars before a bass swap, so the swap comes at about 11 seconds.

## Captions

Add them in the Instagram or YouTube editor, or in any video editor. Keep them in the upper middle of the picture: apps cover roughly the top 14 % and the bottom 35 %.

| Time | On screen |
|---|---|
| 0–3 s | I asked Claude to mix four tracks |
| 3–7 s | Same tempo. Downbeats lined up. |
| 7–11 s | Wait for the bass swap… |
| 11–15 s | *(no text: let the swap land)* |
| 15–20 s | Kick, snare and hats drive the picture |
| 20–25 s | Your own files. Nothing is downloaded. |
| 25–30 s | Free and open source. Link in bio. |

No voice-over is needed.

## Post text

> Four synthetic tracks, one prompt, one mix. Free, open-source Claude Code plugin for DJs. It works on files you already have and never downloads or rips anything. "Free download" usually means personal use only, so check the license before you post a mix.
>
> github.com/AI-Hustler69/soundcloud-dj-plugin

## Check before posting

- Watch it once with sound. The tool was checked on still frames and by measurement, not by watching or listening.
- With your own music instead: use your own productions, or tracks with written permission or a CC BY or CC0 license, with credit.
