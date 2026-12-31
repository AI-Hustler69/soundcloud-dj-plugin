# SoundCloud DJ Crate

[![CI](https://github.com/AI-Hustler69/soundcloud-dj-plugin/actions/workflows/ci.yml/badge.svg)](https://github.com/AI-Hustler69/soundcloud-dj-plugin/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A Claude Code plugin for DJs. It finds SoundCloud tracks whose artists allow downloads, orders them by BPM and key, beat-matches **your own files** into one mix, and renders a video of it.

![A prompt, the tracklist of the finished mix, and the video, all from the built-in demo](assets/demo.gif)

**Install** (in Claude Code, then restart it):

```text
/plugin marketplace add AI-Hustler69/soundcloud-dj-plugin
/plugin install soundcloud-dj@soundcloud-dj-tools
```

**First prompt:**

```text
Run the automix demo and make a 20-second video of it.
```

**The demo, mixing and videos work without API keys.** Only searching SoundCloud needs your own keys:

| | Without keys | With [your SoundCloud API keys](#soundcloud-api-keys) |
|---|---|---|
| Demo mix from synthetic tracks | yes | yes |
| Mix your own audio files (`dj-automix`) | yes | yes |
| Video of a mix (`dj-visuals`) | yes | yes |
| Title and artist of a public track link | yes | yes |
| Search, playlists, BPM, key, license, download status (`dj-crate`) | no | yes |

It never downloads, records or rips audio, and never bypasses download gates. "Free download" on SoundCloud usually means **personal use only**. Not affiliated with or endorsed by SoundCloud.

## What you need

- [Claude Code](https://code.claude.com) and [Node.js](https://nodejs.org) 20 or newer.
- For mixing and videos: Python 3.11 or newer, and ffmpeg. Claude checks both on first use and tells you what is missing. The Python packages take about 500 MB and a few minutes the first time.

| System | ffmpeg |
|---|---|
| macOS | `brew install ffmpeg-full` (the plain `ffmpeg` formula lacks the `rubberband` filter that mixing needs) |
| Windows | `winget install Gyan.FFmpeg` |
| Debian, Ubuntu | `sudo apt install ffmpeg` |

You can run the same check yourself from a clone of this repository: `python3 automix/dj.py doctor` (`py -3 automix/dj.py doctor` on Windows). A clone has its own Python environment, so the packages show as missing there until you run the same command with `setup`, even if the plugin already works.

## What to ask for

- "Mix these files into one set: ~/Music/a.mp3, ~/Music/b.mp3, ~/Music/c.mp3."
- "Mix the folder ~/Music/house at 124 BPM with 32-bar blends, and put my horn sample on every transition."
- "Make a 30-second reel from the best drop, title 'DJ NAME'."
- "Build me a 60-minute melodic techno warm-up crate, 120–124 BPM, only free downloads." (needs API keys)
- "Which tracks in this playlist can I download, and under what license?" (needs API keys)

The plugin has four parts:

| Part | What it does |
|---|---|
| `dj-automix` skill (prototype) | Beat-matches local files into one mix: one tempo, phrase-aligned transitions with a bass swap, optional samples on the grid, a loudness-targeted master, a tracklist and a cue sheet. Also writes the set as an M3U8 playlist and as [Rekordbox XML](automix/README.md#open-the-set-in-rekordbox-or-other-dj-software) with beat grids and cue points (not yet tested in Rekordbox itself). |
| `dj-visuals` skill | Renders an audio-reactive video of a mix: 16:9, a 9:16 reel or a square. Kick, snare and hats each move something, and each title appears once its blend is over. No AI-generated images. |
| `dj-crate` skill | Finds candidates, checks download flags and licenses, orders the set by BPM and Camelot key and suggests transitions. |
| `soundcloud` MCP server | Four read-only tools on the official SoundCloud API, for Claude Code and [other MCP clients](#other-mcp-clients). |

The mixing and video tools, all their options and their limits are described in [`automix/README.md`](automix/README.md). Mixes are checked by measurement, not by ear, so **listen before you publish**.

## What this plugin does not do

These limits are deliberate and are enforced in code and tests:

- **It downloads nothing.** The server returns metadata and links only. It never calls SoundCloud's stream, preview or download endpoints. It never records, rips or converts a stream into a file.
- **It returns a download link only when the artist enabled downloads.** `download_url` is returned only when SoundCloud reports `downloadable: true`. The API sometimes includes a `download_url` for tracks that are not downloadable; the server drops it. The server never requests the link itself; you download from the track page with SoundCloud's own Download button.
- **It does not bypass gates.** "Free download" buttons that go to Hypeddit, ToneDen and similar follow/like/e-mail gates are reported as `gated: true`. They are never opened, followed or automated. If you want the track, open the gate yourself.
- **It does not scrape.** The only data sources are the official SoundCloud API with your own credentials and SoundCloud's documented oEmbed endpoint. No HTML pages are scraped.
- **It does not give legal advice.** License hints are a convenience. Read the [license note](#free-download-does-not-mean-free-to-use-in-public).

You are responsible for using the SoundCloud API under the [SoundCloud API Terms of Use](https://developers.soundcloud.com/docs/api/terms-of-use) and the [SoundCloud Terms of Use](https://soundcloud.com/terms-of-use). Don't share your credentials, and credit artists.

**Privacy:** no telemetry and no servers of its own; your audio never leaves your computer. See [PRIVACY.md](PRIVACY.md).

## SoundCloud API keys

**Read this before you pay for anything.** Searching SoundCloud needs an API app registered in your own name, and it may not be possible for you:

- **Artist Pro.** SoundCloud only lets accounts with an active Artist Pro subscription register API apps, one app per person.
- **DJ apps need approval.** In SoundCloud's API repository, a contributor answering for the team wrote that they "usually can't allow new DJ applications" easily ([#629](https://github.com/soundcloud/api/issues/629)); in [#634](https://github.com/soundcloud/api/issues/634) they described the concern as mixing and derivative works, and saw no problem with a read-only title and artist tool. Describe truthfully what you want to do, for example read-only search of track metadata for planning sets, with no streaming, mixing or downloading through the API. Ask SoundCloud before you subscribe.
- **AI.** The [API Terms of Use](https://developers.soundcloud.com/docs/api/terms-of-use) appear to restrict using content from the API as input to AI technology. This plugin passes track metadata (titles, BPM, keys, licenses) to the AI app you use. Whether the clause covers that has not been confirmed with SoundCloud. Read the current terms and decide for yourself.

If you have an app:

1. Open [soundcloud.com/you/apps](https://soundcloud.com/you/apps) and copy the **Client ID** and **Client Secret**.
2. Set them as environment variables. Never paste them into the chat or commit them.

   **macOS and Linux:** add these lines to `~/.zshrc` or `~/.bashrc`:

   ```bash
   export SOUNDCLOUD_CLIENT_ID="your-client-id"
   export SOUNDCLOUD_CLIENT_SECRET="your-client-secret"
   ```

   **Windows:** open *Edit environment variables for your account* from the Start menu and add `SOUNDCLOUD_CLIENT_ID` and `SOUNDCLOUD_CLIENT_SECRET`.

3. Open a **new** terminal and start Claude Code from it. Run `/mcp` to check that the `soundcloud` server is connected, then ask "Find free-download drum & bass tracks around 174 BPM".

Good to know: new apps may run on lower limits until SoundCloud reviews them, some developers report `invalid_client` errors on brand-new apps, and SoundCloud may revoke apps that stay unused. The server uses the Client Credentials flow and reuses its token for about an hour, because SoundCloud limits how many tokens an app may request.

## "Free download" does not mean free to use in public

A free download on SoundCloud usually only lets **you** have the file for **personal use**. Before you publish, stream or monetise a mix (SoundCloud, Mixcloud, YouTube, Twitch, a paid gig):

- check each track's license and description;
- `all-rights-reserved`: get the artist's permission, or rely on a platform licence;
- CC **NC** (NonCommercial): no monetised or commercial use;
- CC **ND** (NoDerivatives): a mix may count as an adaptation, so ask the artist;
- CC BY / no-rights-reserved: generally fine with credit;
- CC BY-SA: allowed with credit, but a mix that adapts the track must itself be shared under BY-SA, which is not possible if the same mix contains all-rights-reserved tracks.

The server's `license.public_mix` field is a hint, not legal advice.

## Other MCP clients

The MCP server also works in Claude Desktop, OpenAI Codex and other MCP clients. The mixing and video tools can be [run by hand](automix/README.md).

### Any client

`dist/server.js` is a self-contained bundle, so no `npm install` is needed:

```bash
git clone https://github.com/AI-Hustler69/soundcloud-dj-plugin.git soundcloud-dj
```

Register it with Claude Code:

```bash
claude mcp add soundcloud -- node "$PWD/soundcloud-dj/dist/server.js"
```

The server picks up the two [environment variables](#soundcloud-api-keys) from the shell that Claude Code was started in. Do not pass them with `-e NAME="$NAME"`: that writes the keys into a settings file as plain text.

Other clients, such as Claude Desktop, take a `claude_desktop_config.json` entry like this:

```json
{
  "mcpServers": {
    "soundcloud": {
      "command": "node",
      "args": ["/absolute/path/to/soundcloud-dj/dist/server.js"],
      "env": {
        "SOUNDCLOUD_CLIENT_ID": "your-client-id",
        "SOUNDCLOUD_CLIENT_SECRET": "your-client-secret"
      }
    }
  }
}
```

This file then holds your keys as plain text, so never share or commit it. Without the `env` part the server runs in [limited mode](#limited-mode-without-api-keys).

The package is also ready to publish on npm as `soundcloud-dj-mcp`. Once it is published, you can use `"command": "npx", "args": ["-y", "soundcloud-dj-mcp"]` instead of a local path.

### OpenAI Codex

The MCP server and the `dj-crate` skill also work in [OpenAI Codex](https://developers.openai.com/codex) (CLI and IDE extension). Codex has no equivalent of the one-command Claude plugin install, so add both parts by hand:

1. Clone the repository. The bundled `dist/server.js` needs no `npm install`:

   ```bash
   git clone https://github.com/AI-Hustler69/soundcloud-dj-plugin.git ~/soundcloud-dj-plugin
   ```

2. Register the server in `~/.codex/config.toml`. Use the absolute path, because `~` is not expanded there. `env_vars` forwards the variables from your shell, so the credentials stay out of the file:

   ```toml
   [mcp_servers.soundcloud]
   command = "node"
   args = ["/home/YOUR_USER/soundcloud-dj-plugin/dist/server.js"]
   env_vars = ["SOUNDCLOUD_CLIENT_ID", "SOUNDCLOUD_CLIENT_SECRET", "HTTPS_PROXY", "NO_PROXY"]
   ```

3. Install the skill. Codex uses the same `SKILL.md` format:

   ```bash
   mkdir -p ~/.codex/skills && cp -r ~/soundcloud-dj-plugin/skills/dj-crate ~/.codex/skills/
   ```

4. Restart Codex and check that the server is listed:

   ```bash
   codex mcp list
   ```

Then ask Codex, for example, "Build me a free-download drum & bass crate around 174 BPM". Without credentials the server runs in the [limited mode](#limited-mode-without-api-keys). To update later, run `git -C ~/soundcloud-dj-plugin pull` and copy the skill again.

> Checked with Codex CLI 0.166.0: it accepts this configuration and lists the server. Tool calls were not exercised inside Codex itself, because that needs an OpenAI login. The server speaks standard MCP over stdio, the same transport Claude Code uses.

## Limited mode without API keys

If the credentials are missing, the server still starts but uses only SoundCloud's public [oEmbed endpoint](https://developers.soundcloud.com/docs/oembed):

| Tool | Without keys |
|---|---|
| `resolve_url` | Works. Returns the type (from the oEmbed embed or the URL pattern), the id when the embed exposes it, the title and the author. |
| `get_track` | Works with a public URL only. Returns the title, artist and artwork. BPM, key, genre, license, download flag and links are **not available**. |
| `search_tracks` | Not available. Returns an explanatory error. |
| `get_playlist` | Not available. Returns an explanatory error. |

Finding downloadable tracks and checking their licenses requires the official API.

## Tools

All tools are read-only and return JSON.

### `search_tracks`

| Parameter | Type | Default | Notes |
|---|---|---|---|
| `query` | string | — | Free text. `query` and/or `genre` is required. |
| `genre` | string | — | Passed to the API `genres` filter; separate several genres with commas. |
| `bpm_min`, `bpm_max` | number | — | Inclusive range, always checked locally. Also sent to the API as `bpm[from]`/`bpm[to]`, except when `include_unknown_bpm` is true (the API filter would drop tracks without BPM). |
| `downloadable_only` | boolean | `true` | Keep only tracks with `downloadable: true`. The API has no such filter, so it is applied locally. |
| `include_free_download_links` | boolean | `false` | With `downloadable_only`, also keep tracks whose buy link is labelled "free download". These are often gated and are flagged as such. |
| `include_unknown_bpm` | boolean | `false` | With a BPM range, keep tracks that have no BPM. SoundCloud has BPM data for only some tracks. |
| `limit` | integer | `20` | 1–50. |

The tool scans at most 5 result pages of 200 tracks. It returns `results`, filter `stats` (scanned, kept, and how many were dropped and why), `more_available`, `notes` and a `license_reminder`. If a later page fails, for example because of a rate limit, you get the tracks found so far and a note.

Lists use short rows: `license` is a code explained once in `license_legend`, and notes about links are in `purchase_legend`. Use `get_track` for the full details of one track.

### `get_track`

Input: `track`, which can be a public URL, a numeric id or a URN such as `soundcloud:tracks:123`. Returns:

- `title`, `artist`, `genre`, `bpm`, `key_signature`, and `camelot` (for example `8A`);
- `duration` and `duration_ms`;
- `license`, with `code`, `label`, `public_mix` guidance and a `note`;
- `downloadable` and `download_url`. The URL is returned only when the track is downloadable. It is an OAuth-protected API link, so give users the track page instead;
- `purchase`, the buy or "free download" link. Its `kind` is `download_gate`, `file_host`, `store` or `other`, with `labelled_free` and `gated` flags. The server never opens this link;
- `free_download`: `soundcloud_download`, `external_link`, `gated_external_link` or `none`;
- `permalink_url` and `access`.

### `get_playlist`

Input: `playlist` (a URL, id or URN), `downloadable_only` (default `false`), `max_tracks` (default 100, maximum 500) and `offset` (default 0) to continue a long playlist. It returns short rows as in `search_tracks`, with blocked tracks listed rather than hidden, and a summary of the tracks checked in this call: how many are downloadable, have a free link, are gated, are not downloadable or are `blocked`, and how many the API did not return at all (`unavailable`, e.g. private or deleted). `truncated` is true when more tracks follow; `notes` then gives the next `offset`.

### `resolve_url`

Input: `url`, a public `soundcloud.com` or `on.soundcloud.com` link to a track, playlist or profile. Returns its `type`, `id`, `urn`, title and author. Links that are not on SoundCloud are rejected before any request is made.

## Known limitations

- **BPM and key are often missing.** SoundCloud returns `bpm` and `key_signature` only for tracks where analysis data exists, and many tracks have neither. The server-side BPM filter has also been unreliable in the past, which is why every result is checked again locally.
- **`download_url` is an API link, not a browser link.** It points to `api.soundcloud.com` and works only with an OAuth token, so clicking it in a browser fails even when you are signed in. The server returns it as metadata confirming the artist enabled downloads, and never requests it. To actually download, open the track page (`permalink_url`) and use SoundCloud's own Download button, which is there whenever downloads are enabled.
- **Proxies:** Node's built-in `fetch` ignores proxy variables, so when `HTTPS_PROXY` / `HTTP_PROXY` is set the server routes its requests through that proxy itself (honouring `NO_PROXY`). Only http(s) proxies work, not SOCKS. Node may print an "EnvHttpProxyAgent is experimental" warning to stderr; it is harmless.
- **Rate limits:** SoundCloud limits requests per minute, and new apps can get less. The server honours `429` with `Retry-After` or SoundCloud's `x-ratelimit-reset` header, waiting briefly once or twice before giving up. Searches scan at most 5 pages. A request without an answer is given up after 20 seconds.
- **Gate detection is a heuristic** based on a list of known gate domains. An unknown gate shows up as `kind: "other"`; the server still never follows it.
- **Not tested against the live API.** The tests use mocked responses modelled on SoundCloud's published spec. If something differs in practice, please open an issue.
- **Install size.** Claude Code installs the development packages of this repository too, about 140 MB. The server itself does not need them.
- The API surface was checked against SoundCloud's official OpenAPI spec (`soundcloud/api`, November 2026). If SoundCloud changes the API, open an issue.

## Works well with (optional)

[earshot](https://github.com/Leonxlnx/earshot) (MIT, third-party, installed separately) can meter a finished mix, for example its loudness, true peak and spectrum, and draw a picture of one transition for the agent to read. It does not verify beatmatching or taste. We have not tested the combination.

## Development

```bash
npm install
```

```bash
npm run build
```

```bash
npm test
```

```bash
npm run list-tools
```

- `npm run build` type-checks the code and bundles `src/` into `dist/server.js` with esbuild. Commit the rebuilt `dist/server.js` together with any source change.
- **Releasing:** Claude Code only delivers a plugin update when the version in `.claude-plugin/plugin.json` changes. Bump `package.json` (`npm version <x.y.z> --no-git-tag-version`), `.claude-plugin/plugin.json`, `server.json` (twice) and `SERVER_VERSION` in `src/config.ts` together, rebuild, and add the changes to [CHANGELOG.md](CHANGELOG.md); a test fails if the versions differ.
- `npm test` runs the vitest suite. Every test uses a scripted, mocked `fetch`, and a global setup makes any real network call fail. **No test calls the SoundCloud API.**
- `npm run list-tools` starts the bundled server over stdio, does the MCP handshake and prints the tools.
- `node scripts/smoke.mjs <tool> '<json-args>'` calls one tool against the **real** SoundCloud service, for example `node scripts/smoke.mjs get_track '{"track":"https://soundcloud.com/forss/flickermood"}'`. It is a manual check and is not part of `npm test`.
- automix has its own Python test suite on synthetic audio, see [`automix/README.md`](automix/README.md#tests).
- CI runs both suites on Linux, Windows and macOS, and then does what a newcomer does: setup, demo and video, in folders with spaces.
- `assets/demo.gif` is built from the synthetic demo by `scripts/demo-gif.py`.

Project layout:

```text
.claude-plugin/plugin.json       plugin manifest
.claude-plugin/marketplace.json  single-plugin marketplace (this repo)
.mcp.json                        starts dist/server.js with your env credentials
skills/dj-crate/SKILL.md         DJ crate workflow
skills/dj-automix/SKILL.md       mixes local files
skills/dj-visuals/SKILL.md       renders a video of a mix
automix/dj.py                    doctor, setup, demo, mix and visuals on every system
automix/                         Python tools (analysis, keys, stretch, mixer, master, export, visuals, tests)
server.json                      MCP registry entry
src/
  index.ts                       stdio entry point
  server.ts                      MCP tool registration (zod schemas)
  tools.ts                       tool logic (search paging, playlist walk, fallback)
  config.ts                      environment configuration
  soundcloud/auth.ts             OAuth 2.1 client credentials, token cache
  soundcloud/client.ts           read-only API client (URNs, 401/429 handling)
  soundcloud/oembed.ts           key-less oEmbed fallback
  soundcloud/urls.ts             URL / id / URN parsing and host checks
  tracks.ts                      track normalisation, purchase-link classification
  filters.ts                     downloadable / BPM filters
  licenses.ts                    license guidance
  camelot.ts                     key → Camelot conversion and compatibility
tests/                           vitest suites with mocked API responses
```

## License

[MIT](LICENSE). The code is MIT-licensed. The bundled `dist/server.js` also contains third-party packages under their own licenses (MIT, ISC, BSD-3-Clause), listed with full texts in [`dist/THIRD_PARTY_LICENSES.txt`](dist/THIRD_PARTY_LICENSES.txt). Content you find through SoundCloud stays under its creators' licenses.
