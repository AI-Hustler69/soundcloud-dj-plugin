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

1. **SoundCloud's API terms.** Read the live [API Terms of Use](https://developers.soundcloud.com/docs/api/terms-of-use) and look for clauses on AI input, DJ apps and app names. Then ask SoundCloud in writing whether read-only metadata search from an AI assistant is acceptable (question below). Until there is an answer, promote the parts that need no API (demo, mixing, video) and leave out the parts marked *search* below.
2. **The name.** The terms reportedly do not allow "SoundCloud" in an app's name (*unconfirmed*), and Anthropic holds names that match a known brand for manual review. Suggested display name: **DJ Crate (for SoundCloud)**. Changing `displayName` is safe. Changing the plugin id `soundcloud-dj` breaks existing installs, and the id is permanent once listed in Anthropic's directory, so decide before submitting.

**Question for SoundCloud:**

> I maintain a free, open-source tool that lets a user search SoundCloud through the official API with their own credentials, from an AI assistant such as Claude Code. It returns metadata and links only (title, artist, BPM, key, license, whether the artist enabled downloads). It never streams, downloads or caches audio, and it does not train any model. A separate local tool in the same project mixes audio files the user already has. It never calls the API and gets no audio from it, but the assistant can pass it the BPM, key, title and license text that the search returned.
>
> 1. Is passing this metadata to an AI assistant allowed under the API Terms of Use?
> 2. Does this need approval as a DJ app, and may each user register their own app for it? Is using the metadata for planning a mix acceptable?
> 3. May the project name contain "for SoundCloud"?

## Order of steps

1. On the release branch, replace "not released yet" in `CHANGELOG.md` with the date.
2. Test it as a newcomer: on a machine that has never had the plugin, install it from the branch and run the first prompt from the README.

   ```text
   /plugin marketplace add AI-Hustler69/soundcloud-dj-plugin#claude/launch-0.6.0
   ```

3. Merge the release branch into `main` once CI is green. **This is the release:** the marketplace serves `main`.
4. *Settings → Advanced Security → Private vulnerability reporting → Enable*. `SECURITY.md` points to it.
5. [Repository settings](repo-settings.md), then the [GitHub release](release-notes-0.6.0.md).
6. Post to r/ClaudeAI. Fix what people trip over before going on.
7. [Lists for the whole plugin](directories.md): awesome-claude-code and awesome-ai-plugins.
8. r/DJs, after the moderators say yes. Show HN last, in your own words.
9. *Search:* only after SoundCloud's answer: npm, MCP registry, Glama, punkpeye, mcpservers.org and mcp.so. They list the SoundCloud server, not the mixing.

This folder lives on its own branch, `claude/launch-kit`, so that it does not ship with the plugin. The repository is public, so the branch is too. Delete it when you no longer need it.
