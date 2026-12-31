# GitHub release 0.6.0

**Steps:** *Releases → Draft a new release* → tag `v0.6.0` on `main` → title `0.6.0: works on the first try` → paste the text below → *Publish release*.

---

A Claude Code plugin for DJs: it orders sets by BPM and key, beat-matches your own files into one mix, and renders a video of it.

**Try it without music or API keys**

```text
/plugin marketplace add AI-Hustler69/soundcloud-dj-plugin
/plugin install soundcloud-dj@soundcloud-dj-tools
```

Restart Claude Code, then: `Run the automix demo and make a 20-second video of it.`

**New**

- One check tells you what is missing and how to install it, on Windows, macOS and Linux.
- Videos: an audio-reactive clip of your mix for YouTube (16:9), as a reel (9:16) or a square.
- Better key detection, with a note when the tool is not sure. On 120 difficult synthetic tracks it finds 104 exact keys, against 43 before. It has not been measured on a labelled set of real music.
- House and techno tracks with a clear beat are now measured at their own tempo, with a warning. Setting `--bpm-range` is still safer.
- Long sets need far less memory.
- Mistakes are explained in one line before the mixing starts.

**Changed**

- `get_playlist` lists 100 tracks per call (was 200) and has an `offset`; list rows are shorter. This matters only if you call the MCP tools from your own scripts.

**Good to know**

- Searching SoundCloud needs your own SoundCloud API keys. SoundCloud currently asks for an Artist Pro subscription and has conditions for DJ apps. That part has only been tested against mocked responses, and SoundCloud's terms may restrict passing API data to an AI. Read the "SoundCloud API keys" section of the README before paying for anything.
- It never downloads or rips audio. "Free download" usually means personal use only: check each track's license before you publish a mix.
- Mixes are checked by measurement, not by ear. Listen before you publish.

Existing users: `claude plugin update soundcloud-dj@soundcloud-dj-tools`. Everything else is in the [changelog](https://github.com/AI-Hustler69/soundcloud-dj-plugin/blob/main/CHANGELOG.md).
