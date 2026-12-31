# Directories

Your own marketplace already works. The awesome-claude-code and awesome-ai-plugins lists cover the whole plugin. Everything else here lists the SoundCloud server, so wait for SoundCloud's answer first (see [README](README.md)).

## Your own marketplace

Works without anyone's approval and is what the README uses. Auto-update is off by default for third-party marketplaces, so tell users to run `claude plugin update soundcloud-dj@soundcloud-dj-tools`.

## npm and the official MCP registry

[registry.modelcontextprotocol.io](https://registry.modelcontextprotocol.io) stores metadata only, so the server must be on npm first. `package.json` (`mcpName`) and `server.json` are ready. This covers the SoundCloud server only, not mixing or video.

Run this in a clean checkout of the tag `v0.6.0`:

```bash
npm ci
```

```bash
npm adduser
```

```bash
npm publish --access public
```

```bash
brew install mcp-publisher
```

Without Homebrew, download it from the [registry's releases](https://github.com/modelcontextprotocol/registry/releases).

```bash
mcp-publisher validate
```

```bash
mcp-publisher wait-for-npm server.json
```

```bash
mcp-publisher login github
```

```bash
mcp-publisher publish
```

The npm name `soundcloud-dj-mcp` was free on 31 December 2026. Afterwards mention `npx -y soundcloud-dj-mcp` in the README.

## Glama (*unconfirmed*)

Go to [glama.ai/mcp/servers](https://glama.ai/mcp/servers), *Add MCP Server*, and enter the repository URL. Start command if asked: `node dist/server.js` (it starts without keys). `glama.json` in the repository lets you claim the entry; its schema address is *unconfirmed*.

## punkpeye/awesome-mcp-servers

After the Glama listing exists, first put its badge into this repository's README and mention that in the pull request description; without the link back it is not merged. Then open a pull request to their `README.md`. Put this line under *Art & Culture* and use the real Glama address if it differs:

```text
- [AI-Hustler69/soundcloud-dj-plugin](https://github.com/AI-Hustler69/soundcloud-dj-plugin) [![AI-Hustler69/soundcloud-dj-plugin MCP server](https://glama.ai/mcp/servers/AI-Hustler69/soundcloud-dj-plugin/badges/score.svg)](https://glama.ai/mcp/servers/AI-Hustler69/soundcloud-dj-plugin) 📇 ☁️ 🍎 🪟 🐧 - Find SoundCloud tracks with artist-enabled free downloads, check licenses, and read BPM and Camelot key for DJ sets. Metadata and links only; needs your own SoundCloud API credentials. "Free download" usually means personal use only. Unofficial.
```

## hesreallyhim/awesome-claude-code

Only through the [web form](https://github.com/hesreallyhim/awesome-claude-code/issues/new?template=recommend-resource.yml), and **a person must fill it in**: submissions by bots or the command line are refused. The form says that a required sign-up or payment blocks a review, so lead with the parts that need no keys. Read every checkbox before ticking it.

- Display name: SoundCloud DJ Crate
- Category: Creative Media
- Link: `https://github.com/AI-Hustler69/soundcloud-dj-plugin`
- Author: AI-Hustler69, `https://github.com/AI-Hustler69`
- Description: Claude Code plugin that beat-matches local audio files into one mix and renders an audio-reactive video of it, with a demo that needs no music. A read-only SoundCloud MCP server finds tracks with artist-enabled downloads and orders them by BPM and Camelot key; that part needs the user's own API credentials. A SoundCloud free download usually covers personal use only.

## hashgraph-online/awesome-ai-plugins

A pull request, alphabetical under *Tools & Integrations*:

```text
- [SoundCloud DJ Crate](https://github.com/AI-Hustler69/soundcloud-dj-plugin) - Claude Code plugin that beat-matches local files into a mix, renders a video of it and, with your own API keys, orders artist-enabled SoundCloud downloads (usually personal use only) by BPM and Camelot key.
```

## mcpservers.org and mcp.so (forms, *unconfirmed*)

[mcpservers.org/submit](https://mcpservers.org/submit) and [mcp.so/submit](https://mcp.so/submit). Both reportedly offer a free, slower review; skip the paid option.

- Name: SoundCloud DJ Crate
- Category: Music / Media
- Short description: Find SoundCloud tracks whose artists enabled downloads, check licenses, BPM and Camelot key. Metadata and links only. Needs your own SoundCloud API credentials; "free download" usually means personal use only.

**Skip for now:** PulseMCP (submissions reportedly paused; it reads the MCP registry), Smithery (hosting reportedly ended in October 2026), and lists that need a minimum number of stars.

## Anthropic's plugin directory

Submissions go through [claude.ai/directory/manage](https://claude.ai/directory/manage). The GitHub repositories `claude-plugins-official` and `claude-plugins-community` no longer take third-party plugins. Sources: [submit](https://claude.com/docs/plugins/submit), [publish](https://code.claude.com/docs/en/plugins/publish), [checklist](https://claude.com/docs/plugins/pre-submission-checklist), [policy](https://support.claude.com/en/articles/13145358-anthropic-software-directory-policy).

**The local server is an obstacle.** The documentation says a plugin with a local MCP server is refused unless your organisation is *Verified*, which needs a paid plan and a domain you own. The **Validate** button shows this without submitting anything.

| Requirement | State |
|---|---|
| Paid Claude plan, GitHub connected with push access | you |
| Public repository | done |
| Square PNG icon, 512–2048 px, in `.claude-plugin/` | done. It is taken over **only once**, at the first save, so be happy with it first |
| README, LICENSE, version raised with every release | done |
| Privacy policy, support address, documentation link | done (`PRIVACY.md`, `plugin.json`) |
| A private way to report vulnerabilities | `SECURITY.md` is done; turn the GitHub setting on |
| At least three example prompts | done (README, "What to ask for") |
| `claude plugin validate . --profile directory --strict` | passes; it covers only part of their checks |
| Test access for reviewers | explain that search needs a paid SoundCloud plan; offer the demo |
| Verified organisation, for the local MCP server | you: *Help and appeals → Request verified* |
| Policy 3F: you own the API you connect to | open. Ask directory@anthropic.com |
| Name not mistaken for a known brand | likely held for review, see "Decide first" |
| Keys through `userConfig` instead of environment variables | likely held for review. The project deliberately uses environment variables only |
| Readable source instead of a minified bundle | likely held for review. The source is in `src/` |

**If they refuse the local server:** a separate plugin with only `dj-automix` and `dj-visuals` would avoid the server, the SoundCloud name and the API terms. That is a product decision and has not been prepared.

Reviewer note:

> The demo, mixing and video need no credentials: "Run the automix demo and make a 20-second video of it." The first run needs Python 3.11+, ffmpeg with the rubberband filter and about 500 MB of Python packages, installed after asking. Without keys the SoundCloud server returns only the title and artist of a public link; search, playlists, BPM, key, license and download status need the user's own keys. The demo audio is synthesised locally by code. No AI model generates images, video or audio. The MCP server is read-only, contacts only soundcloud.com, api.soundcloud.com and secure.soundcloud.com, and never downloads audio. SoundCloud offers keys with an Artist Pro subscription.
