# wiimart

Show what a WiiM streamer is playing — cover art, title, artist, and album — on a
TidByt display, updated automatically for any music source (Radio Paradise, Spotify,
TIDAL, DLNA, and so on).

```
WiiM (local API)  ->  Mac bridge  ->  TidByt push API  ->  TidByt display
```

The bridge polls the WiiM every 2 seconds, fetches the current cover, renders an
animated 64×32 WebP, and pushes it to a fixed TidByt installation named `wiimart`. It does
not need a Spotify login or any cloud music account.

## Requirements

- Python 3.12+
- A WiiM / LinkPlay device reachable on the local network (WiiM Mini, Pro, Plus, Amp, etc.)
- A TidByt device and API token (TidByt app → Settings → General → Get API Key).
  The device ID is embedded in the token; the display name is not the ID.

## Setup

```sh
git clone <repo-url>
cd album-art
python3 -m venv .venv
.venv/bin/pip install ".[dev]"
cp .env.example .env
chmod 600 .env
```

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
# Render the current track to a preview file without touching the display
.venv/bin/wiimart --dry-run --preview preview.webp

# Render and push one frame now
.venv/bin/wiimart --once
```

`--dry-run` writes an image file so you can inspect the layout before pushing.
`--once` pushes to the `wiimart` installation immediately (interrupting the
rotation once), which is useful for setup checks.

## Run it continuously (macOS launchd)

macOS `launchd` agents cannot read directories like `~/Documents` without Full Disk Access permissions.
`make deploy` sets up the runtime in `~/Library/Application Support/wiimart` and configures the agent automatically:

```sh
make deploy
```

That command creates the runtime virtual environment, installs the package, copies `.env`,
installs the LaunchAgent plist, and starts the background agent.

Check status and logs:

```sh
launchctl print gui/$(id -u)/com.wiimart | head -30
tail -f ~/Library/Logs/wiimart.log
```

After changing `.env` (for example, rotating the token), sync and restart:

```sh
make sync-env
```

After updating code, redeploy:

```sh
make deploy
```

Stop and remove the agent:

```sh
make uninstall-agent
```

## Pin the display

The first push creates an installation called `wiimart`. In the TidByt phone
app, open your device, find that installation, and pin it (or keep it in the rotation).
The bridge updates that installation in the background, so night mode and
other apps are not disturbed.

## Rotating the API key

The TidByt API key is device-scoped and long-lived. If you get a new one:

1. Put the new value in `.env`.
2. Run `make sync-env` to copy it to the runtime and restart the agent.
3. Confirm with `tail -f ~/Library/Logs/wiimart.log`.

No code changes are needed.

## How it behaves

- **Playing:** Alternates between a full-bleed 64×32 album art card (~5s) and a
  full-width text card (~12s) with a 10px title (automatically word-wrapped into 2 static
  lines if needed, or smoothly scrolling if very long) and a bright secondary line with the
  artist/album. The art card features an active 2px ambient audio pulse wave along rows 30–31
  and dedicated pixel-art source badges (Spotify green arcs, radio broadcast tower, Bluetooth rune).
- **Album Color Wash:** The text card background automatically tints to a deep, moody dark wash
  extracted from the album's dominant hue, maintaining high contrast with the bright text.
- **Paused:** For the first 60 seconds of pause, the art card dims 50% with centered pause
  bars (wave goes flat) and the text card displays `PAUSED`. After 1 minute of silence, it automatically
  transitions to the clock.
- **Clock / Idle:** When stopped or paused for over 1 minute, displays a full-screen 12-hour
  clock (`HH:MM`) and date (`DAY MON DD`), updating once per minute on the minute.
- **No metadata** (Bluetooth, line-in, optical): Displays a `PLAYING VIA <source>` tile.
- **Missing art:** Looks up the cover by title/artist on iTunes, then Deezer,
  accepting only confident matches and keeping a generic tile otherwise. Failed fetches
  retry up to 4 times for the same track.
- **Network / Device outages:** Retains the last image, applies exponential backoff,
  and recovers automatically.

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
- If the WiiM hostname changes or mDNS resolution fails, set `WIIM_HOST` to its local IP address.
- If local HTTPS fails, the client retries plain HTTP on port 80.
- The log is append-only. If it grows large, truncate it with:
  `: > ~/Library/Logs/wiimart.log`
