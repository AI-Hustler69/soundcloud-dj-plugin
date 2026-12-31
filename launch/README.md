# Launch kit

Drafts and exact steps for the owner. Nothing here has been published. Researched on 31 December 2026; items marked *unconfirmed* come from search results because the page itself could not be opened.

| File | What |
|---|---|
| [release-notes-0.6.0.md](release-notes-0.6.0.md) | Text for the GitHub release |
| [repo-settings.md](repo-settings.md) | Description, topics, social preview |
| [directories.md](directories.md) | Where to submit, the texts, and Anthropic's requirements |
| [posts.md](posts.md) | r/ClaudeAI, r/DJs, and facts for Show HN |
| [reel.md](reel.md) | 30-second reel: script and render commands |

## Decide first

1. **SoundCloud's API terms.** Read the live [API Terms of Use](https://developers.soundcloud.com/docs/api/terms-of-use), especially the clauses on AI input, DJ apps and app names. Then ask SoundCloud in writing whether read-only metadata search from an AI assistant is acceptable (question below). Until there is an answer, promote the parts that need no API: demo, mixing, video.
2. **The name.** The terms reportedly do not allow "SoundCloud" in an app's name (*unconfirmed*), and Anthropic holds names that match a known brand for manual review. Suggested display name: **DJ Crate (for SoundCloud)**. Changing `displayName` is safe. Changing the plugin id `soundcloud-dj` breaks existing installs, and the id is permanent once listed in Anthropic's directory, so decide before submitting.

**Question for SoundCloud:**

> I maintain a free, open-source tool that lets a user search SoundCloud through the official API with their own credentials, from an AI assistant such as Claude Code. It returns metadata and links only (title, artist, BPM, key, license, whether the artist enabled downloads). It never streams, downloads or caches audio, and it does not train any model. A separate local tool in the same project mixes audio files the user already has; it does not use the API.
>
> 1. Is passing this metadata to an AI assistant allowed under the API Terms of Use?
> 2. Does this need approval as a DJ app, and may each user register their own app for it?
> 3. May the project name contain "for SoundCloud"?

## Order of steps

1. Merge the release branch after CI is green on all three systems.
2. [Repository settings](repo-settings.md).
3. In GitHub under *Settings → Code security*, turn on **Private vulnerability reporting**. `SECURITY.md` points to it.
4. Set the date in `CHANGELOG.md`, then publish the [GitHub release](release-notes-0.6.0.md).
5. Install the released plugin on a machine that has never had it, and run the first prompt from the README.
6. Post to r/ClaudeAI. Fix what people trip over before going on.
7. [Directories](directories.md): npm and the MCP registry, then Glama, then the lists.
8. r/DJs, after the moderators say yes. Show HN last, in your own words.
