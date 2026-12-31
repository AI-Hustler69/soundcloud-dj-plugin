# Privacy

This plugin has no servers of its own, no accounts, no analytics and no telemetry. Its author receives no data from you.

**What leaves your computer**

- **To SoundCloud** (`api.soundcloud.com`, `secure.soundcloud.com`, `soundcloud.com`), only when you use the SoundCloud tools: your search words, the links or ids you ask about and, if you set them, your own API client ID and secret to obtain an access token. SoundCloud's privacy policy applies.
- **To the AI app you use** (for example Claude Code): what the tools return (track titles, artists, BPM, keys, licenses, links) and what the mixing tool prints (file names and paths, titles, measurements) and the preview pictures that Claude opens to check a video become part of your conversation. That app's privacy policy applies.
- **To package registries**, as normal download requests: npm when Claude Code installs the plugin, and the Python package index and your package manager when you agree to install the mixing tool's packages or ffmpeg.

If you set `HTTPS_PROXY` or `HTTP_PROXY`, the SoundCloud requests go through that proxy.

**What stays on your computer**

- Your audio and video files. They are read and written locally and are never uploaded.
- Your API keys. They are read from environment variables, kept in memory, and never written to disk, logged or shown in tool results.
- The access token, kept in memory until the server stops.

**What is stored:** the Python environment in the plugin's data folder, and the mixes and videos in the folders you choose. Next to each mix there is a playlist and a Rekordbox file that contain the full paths of your music and its tags, so look at them before you share them. To remove the environment, delete the `automix-venv` folder there. Like any installation, pip and npm keep downloaded packages in their own caches.

Questions: [open an issue](https://github.com/AI-Hustler69/soundcloud-dj-plugin/issues) (issues are public, so leave out personal details).
