# wiimart

Show what the WiiM Mini is playing — cover art, title, artist, and album — on a
TidByt display, updated automatically for any source (Radio Paradise, Spotify,
TIDAL, DLNA, and so on).

```
WiiM Mini (local API)  ->  Mac bridge  ->  TidByt push API  ->  TidByt display
```

The bridge polls the WiiM every 2 seconds, fetches the current cover, renders a
64×32 PNG, and pushes it to a fixed TidByt installation named `wiimart`. It does
not need a Spotify login or any cloud music account.

## Requirements

- Python 3.12+
- A WiiM/LinkPlay device reachable on the LAN (tested with WiiM Mini
  `wiim.local`, firmware `Linkplay.4.6.833047`)
- A TidByt device and its API token (TidByt app → Settings → General → Get API
  Key). The device ID is embedded in the token; the display name is not the ID.

## Setup

```sh
cd /path/to/album-art
python3 -m venv .venv
.venv/bin/pip install ".[dev]"
cp .env.example .env
chmod 600 .env
```

Re-run `make deploy` (or `.venv/bin/pip install ".[dev]"`) after changing the
Python code; the service runs its own installed copy in
`~/Library/Application Support/wiimart`, not the working tree.

Edit `.env`:

```dotenv
WIIM_HOST=wiim.local
TIDBYT_DEVICE_ID=your-device-id
TIDBYT_API_TOKEN=your-api-token
TIDBYT_INSTALLATION_ID=wiimart
POLL_SECONDS=2
```

`.env` is gitignored and must stay mode `0600`. Never commit the token.

## Try it

```sh
# Render the current track to preview.png without touching the display
.venv/bin/wiimart --dry-run

# Render and push one frame now
.venv/bin/wiimart --once
```

`--dry-run` writes a 64×32 PNG so you can check the layout before pushing.
`--once` pushes to the `wiimart` installation immediately (interrupting the
rotation once), which is useful for setup checks.

## Run it continuously

macOS `launchd` agents cannot read `~/Documents` without Full Disk Access, so
`make deploy` installs the runtime in
`~/Library/Application Support/wiimart` and points the agent there. The repo
remains the source of truth.

```sh
make deploy
```

That command creates the runtime venv, installs the package, copies `.env`,
installs the plist, and starts the agent. Check status and logs:

```sh
launchctl print gui/$(id -u)/com.wiimart | head -30
tail -f ~/Library/Logs/wiimart.log
```

After changing `.env` (for example, rotating the token), copy it over and
restart:

```sh
make sync-env
```

After changing Python code, redeploy:

```sh
make deploy
```

Stop and remove the agent:

```sh
make uninstall-agent
```

## Pin the display

The first push creates an installation called `wiimart`. In the TidByt phone
app, open the TidByt device, find that installation, and pin it (or put it
alone in the rotation). The bridge keeps updating that installation in the
background, so night mode and other apps are not disturbed.

## Rotating the API key

The TidByt API key is long-lived and device-scoped. If you get a new one:

1. Put the new value in the repo's `.env`.
2. Run `make sync-env` to copy it to the runtime and restart the agent.
3. Confirm with `.venv/bin/wiimart --once` or `tail -f ~/Library/Logs/wiimart.log`.

No code changes are needed.

## How it behaves

- **Playing:** Alternates between a full-bleed 64×32 album art card (~5s) and a
  full-width text card (~8s) with a large 14px title and a 9px `Artist · Album`
  subtitle (each scrolling smoothly across the panel if wider than 64px). A 4px
  corner dot provides color cues: amber for live radio, teal for standard tracks.
- **Paused:** The art card dims 50% with centered pause bars; the text card
  displays `PAUSED` in place of the artist line.
- **Stopped:** after a 30-second grace period, a full-screen clock that updates each minute.
- **No metadata** (Bluetooth, line-in, optical): a `PLAYING VIA <source>` tile.
- **Missing art:** looks up the cover by title/artist on iTunes, then Deezer,
  accepting only confident matches and keeping a generic tile otherwise. A
  failed cover fetch is retried a few times for the same track.
- **WiiM or TidByt outage:** keeps the last image, backs off, and retries.

## Tests

```sh
.venv/bin/python -m pytest -q
```

## Troubleshooting

- `TidByt push failed: HTTP 401` — the token is wrong or expired. Get a fresh
  key from the app and update `.env`.
- `TidByt push failed: HTTP 400` — installation IDs must be alphanumeric.
  Keep `TIDBYT_INSTALLATION_ID=wiimart`.
- The device's `lastSeen` field may look stale in the TidByt API even while the
  display is online; trust the push result and the screen, not `lastSeen`.
- If the WiiM hostname changes, update `WIIM_HOST` (an IP address works too).
- If local HTTPS fails, the client retries plain HTTP on port 80.
- The log is append-only. If it grows large, truncate it with
  `: > ~/Library/Logs/wiimart.log` (the agent keeps writing to the same file).
