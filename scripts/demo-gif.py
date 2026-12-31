"""Build assets/demo.gif from the synthetic demo. Needs Pillow and ffmpeg.

    python3 automix/dj.py demo -o out/demo
    python3 automix/dj.py visuals out/demo.mp3 --mix-json out/demo.json --reel-auto --duration 30 \
        --title "SYNTHETIC DEMO" -o out/demo.mp4
    automix/.venv/bin/python scripts/demo-gif.py out/demo assets/demo.gif

Text slides show the real tracklist the demo wrote; the moving part is the real video.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 640, 360, 8
BG, DIM, TEXT, ACCENT = (13, 13, 18), (140, 140, 160), (235, 235, 245), (80, 230, 110)


def font(size, mono=False):
    names = ["DejaVuSansMono.ttf", "Menlo.ttc", "consola.ttf"] if mono else ["DejaVuSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def slide(step, heading, lines, mono, size):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((28, 24), step, font=font(15), fill=ACCENT)
    d.text((28, 46), heading, font=font(25), fill=TEXT)
    y = 104
    for line, colour in lines:
        d.text((28, y), line, font=font(size, mono), fill=colour)
        y += int(size * 1.75)
    return im


def main(base, out):
    text = Path(base + ".tracklist.txt").read_text(encoding="utf-8").splitlines()
    tracks = [ln.split(" · license")[0].strip() for ln in text if ln[:3].strip().rstrip(".").isdigit()]
    blends = [ln.strip() for ln in text if "beat alignment" in ln]
    mix = [(text[0], ACCENT)] + [(t, TEXT) for t in tracks] + [("", DIM)]
    for b in blends:
        times, rest = b.split("  ", 1)
        mix.append((f"{times}  blend, key {rest.split('key ')[1]}", DIM))
    master = next(ln for ln in text if ln.startswith("Master:")).split(", limited")[0]
    mix.append((master, DIM))
    slides = [
        (slide("1  ASK CLAUDE", "No music or API keys needed", [
            ("> Run the automix demo and make", TEXT), ("  a video of it.", TEXT), ("", DIM),
            ("Four synthetic drum & bass tracks,", DIM), ("made on your own computer.", DIM)], True, 19), 4.0),
        (slide("2  GET A MIX", "Beat-matched, with a tracklist", mix, True, 13), 8.0),
        (slide("3  GET A VIDEO", "Kick, snare and hats drive it", [
            ("Rendered locally. No AI images.", DIM)], True, 19), 2.0),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        n = 0
        for im, seconds in slides:
            for _ in range(int(seconds * FPS)):
                im.save(f"{tmp}/{n:04d}.png")
                n += 1
        run = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)
        # The first 16 seconds: --reel-auto puts the bass swap 8 bars (11 s) in.
        run("-ss", "0", "-t", "16", "-i", base + ".mp4", "-vf", f"fps={FPS},scale={W}:{H}:flags=area",
            "-start_number", str(n), f"{tmp}/%04d.png")
        run("-framerate", str(FPS), "-i", f"{tmp}/%04d.png", "-vf",
            "split[a][b];[a]palettegen=max_colors=48[p];[b][p]paletteuse=dither=none:diff_mode=rectangle", out)


if __name__ == "__main__":
    main(*sys.argv[1:3])
