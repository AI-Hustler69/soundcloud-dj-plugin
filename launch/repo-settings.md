# Repository settings

On the repository page, click the gear next to *About*.

**Description** (GitHub's limit is reportedly 350 characters):

> Claude Code plugin for DJs: beat-match your own files into one mix and render a video of it, no API keys needed. With your own SoundCloud API keys it also finds tracks artists made free to download and orders sets by BPM and Camelot key. Never downloads or rips audio. "Free download" usually means personal use only.

**Topics** (20 is the maximum, and the repository already uses 20). Remove `anthropic`, `ai-agents` and `creative-commons`; add `automix`, `music-visualizer` and `audio-visualizer`. Result:

```text
automix audio-visualizer bpm camelot claude claude-code claude-code-plugin claude-plugin claude-skills dj dj-tools drum-and-bass harmonic-mixing mcp mcp-server model-context-protocol music-discovery music-visualizer soundcloud soundcloud-api
```

The same with the GitHub command line:

```bash
gh repo edit AI-Hustler69/soundcloud-dj-plugin --remove-topic anthropic,ai-agents,creative-commons --add-topic automix,music-visualizer,audio-visualizer
```

**Social preview** (*Settings → General → Social preview*): a PNG or JPG under 1 MB, best at 1280×640. A still from the demo works. Render one, then crop it to 2:1 and scale it to 1280×640:

```bash
python3 automix/dj.py visuals out/demo.mp3 --mix-json out/demo.json --duration 20 --stills 4 -o out/preview.mp4
```
