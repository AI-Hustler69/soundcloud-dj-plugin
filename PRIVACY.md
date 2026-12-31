# Privacy

This plugin has no servers of its own, no accounts, no analytics and no telemetry. Its author receives no data from you.

**What leaves your computer**

- **To SoundCloud** (`api.soundcloud.com`, `secure.soundcloud.com`, `soundcloud.com`), only when you use the SoundCloud tools: your search words, the links or ids you ask about and, if you set them, your own API client ID and secret to obtain an access token. SoundCloud's privacy policy applies.
- **To the AI app you use** (for example Claude Code): what the tools return (track titles, artists, BPM, keys, licenses, links) and what the mixing tool prints (file names, titles, measurements) becomes part of your conversation. That app's privacy policy applies.
- **To the Python package index and your package manager**, only when you agree to install the mixing tool's packages or ffmpeg: a normal download request.

If you set `HTTPS_PROXY` or `HTTP_PROXY`, the SoundCloud requests go through that proxy.

**What stays on your computer**

- Your audio files, mixes and videos. They are read and written locally and are never uploaded.
- Your API keys. They are read from environment variables, kept in memory, and never written to disk, logged or shown in tool results.
- The access token, kept in memory until the server stops.

**What is stored:** the Python environment in the plugin's data folder, and the mixes and videos in the folders you choose. Nothing else is kept between sessions. To remove the environment, delete the `automix-venv` folder there.

Questions: [open an issue](https://github.com/AI-Hustler69/soundcloud-dj-plugin/issues) (issues are public, so leave out personal details).
