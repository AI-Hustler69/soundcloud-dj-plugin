# Security

**Report a vulnerability privately**: open the repository's [Security tab](https://github.com/AI-Hustler69/soundcloud-dj-plugin/security) and choose "Report a vulnerability". Please do not open a public issue for it, and never include real API keys.

Say which version you use (see `.claude-plugin/plugin.json`), what happens and how to reproduce it. This is a small project maintained in spare time, so there is no guaranteed response time. Fixes go into the newest version only.

Especially interesting:

- API keys or tokens appearing in output, logs, errors or requests to any host other than SoundCloud's;
- the server contacting a host other than `api.soundcloud.com`, `secure.soundcloud.com` or `soundcloud.com` (a proxy you configured aside);
- a `download_url` returned for a track that the artist did not make downloadable;
- a crafted crate file, audio file or API response that runs commands or writes outside the chosen output path.

If your SoundCloud keys leaked, replace them in your SoundCloud app settings first.
