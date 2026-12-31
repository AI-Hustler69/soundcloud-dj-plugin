# Posts

Rewrite them in your own voice and fill in the parts in [brackets]; you will be answering the comments. Check the live rules of each community first, because their pages could not be opened while preparing this. Say that you made it, ask nobody for votes, and post when you have a few hours to reply.

## r/ClaudeAI

Check: rules, flair (perhaps "Built with Claude"), and a possible karma minimum. Attach the reel or `assets/demo.gif`.

**Title:** I built a Claude Code plugin that beat-matches my tracks into a DJ mix and renders a video of it

> [One or two sentences of your own: why you wanted this.] So I built a plugin that goes from a folder of tracks to a mix you can listen to, together with Claude Code.
>
> You can try it without any music or API keys:
>
> ```
> /plugin marketplace add AI-Hustler69/soundcloud-dj-plugin
> /plugin install soundcloud-dj@soundcloud-dj-tools
> ```
>
> Restart, then: "Run the automix demo and make a 20-second video of it." It makes four synthetic drum & bass tracks on your machine and mixes them. You need Python 3.11+ and ffmpeg; it checks and tells you what is missing.
>
> What it does:
> - mixes your own files: one tempo, transitions on phrase boundaries, a bass swap in the middle, tracklist and cue sheet;
> - renders a video where kick, snare and hats each move something. It is numpy and ffmpeg, no generated images;
> - with your own SoundCloud API keys, finds tracks whose artists enabled downloads and orders them by BPM and key. SoundCloud currently wants a paid Artist Pro plan for keys and has conditions for DJ apps, so treat that part as optional.
>
> One design choice that may be useful for your own plugins: the tool reports measurements. Every transition comes back with its beat offset in milliseconds, so Claude has a number to report instead of guessing how the mix sounds.
>
> What it does not do: it never downloads or rips anything, and it has no taste. It picks mix points by phrase structure. "Free download" on SoundCloud usually means personal use only, so check licenses before you publish a mix.
>
> Free, MIT: https://github.com/AI-Hustler69/soundcloud-dj-plugin. I would like to hear where the setup fails for you, especially on Windows.

## r/DJs

One source lists this subreddit as restricted for self-promotion, so ask first. r/DnB is the weaker choice: a genre community, and the tool is not about one genre.

**Message to the moderators:**

> Hi, I made a free, open-source tool that beat-matches local files into a rough mix and writes a tracklist. No downloads, no sign-up, nothing for sale. May I post it to get feedback from DJs, and under which flair?

**Title:** I made a free tool that roughs out a mix from your own files, and I want DJs to tell me where it gets it wrong

> It takes tracks you already have, brings them to one tempo, lines up the downbeats and blends them with a bass swap on phrase boundaries. You get a mix, a tracklist with timestamps and a cue sheet. [Say how you use it yourself, or leave this out.]
>
> It is not a replacement for mixing. It does not know where the vocal is or when the floor needs a breather, and it assumes a steady 4/4 with a kick on the one. Live drums or tempo changes will trip it. It estimates keys, and says when it is not sure.
>
> It runs on your computer and does not download or rip anything. If you mix free downloads: they are usually for personal use only, so check with the artist before you upload the result.
>
> It is a plugin for Claude Code, so it needs that (paid), or you can run the Python tool on its own for free: https://github.com/AI-Hustler69/soundcloud-dj-plugin
>
> Question for you: when you plan a set, what decides the mix-out point for you? Right now it takes the last 8-bar phrase that leaves room for the blend, and I suspect that is too simple.

## Show HN

**Hacker News does not allow generated or AI-edited text**, in posts or comments (reported; read the [guidelines](https://news.ycombinator.com/newsguidelines.html) and [Show HN rules](https://news.ycombinator.com/showhn.html)). So there is no finished text here, only facts to write from. New accounts are reportedly blocked from Show HN.

**Title** (at most 80 characters): `Show HN: Beat-match local audio files into a DJ mix from Claude Code`

Facts you can use:

- Try it without keys or music: `python3 automix/dj.py setup`, then `demo`.
- Tempo and downbeats come from onset detection plus a fine fit of the grid on transients, then a second fit on the stretched audio. In the tests on synthetic tracks, downbeats are within 3 ms.
- Stretching: Rubber Band through ffmpeg. Loudness: BS.1770 with a true-peak limiter, written in numpy and scipy.
- Key detection: two key profiles plus a histogram of the bass note, because distorted basslines fool profile matching. 104 of 120 synthetic tracks right, against 43 before; not measured on a labelled set of real music.
- The video is numpy frames piped to ffmpeg.
- The MCP server is read-only and returns a download link only if the artist enabled downloads.
- Weak spots: assumes constant tempo and 4/4, and picks mix points by structure only. The SoundCloud part needs an Artist Pro plan and was tested only against mocked responses.
- License caveat: "free download" usually means personal use only.

Why you built it is the part only you can write, and the part people will reply to.
