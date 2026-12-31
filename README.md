# wiim-now-playing

Show what a WiiM streamer is playing — cover art, title, artist, and album — on a
TidByt display, updated automatically for any music source (Radio Paradise, Spotify,
TIDAL, DLNA, and so on).

```
WiiM (local API)  ->  bridge  ->  TidByt push API  ->  TidByt display
```

The bridge polls the WiiM every 2 seconds, fetches the current cover, renders an
animated 64×32 WebP, and pushes it to a fixed TidByt installation named `wiimnowplaying`. It does
not need a Spotify login or any cloud music account. An optional local web UI lets you show
a record from your Discogs collection (with NFC tag support), edit settings, and arm a
microphone listen mode that identifies tracks using Shazam.

## Requirements

- Python 3.11+
- A WiiM / LinkPlay device reachable on the local network (WiiM Mini, Pro, Plus, Amp, etc.)
- A TidByt device and API token (TidByt app → Settings → General → Get API Key).
  The device ID is embedded in the token; the display name is not the ID.

## Setup

```sh
git clone <repo-url>
cd wiim-now-playing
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
TIDBYT_INSTALLATION_ID=wiimnowplaying
POLL_SECONDS=2
```

`.env` is gitignored and must stay mode `0600`. Never commit the token.

## Try it

```sh
# Render the current track to a preview file without touching the display
.venv/bin/wiim-now-playing --dry-run --preview preview.webp

# Render and push one frame now
.venv/bin/wiim-now-playing --once
```

`--dry-run` writes an image file so you can inspect the layout before pushing.
`--once` pushes to the `wiimnowplaying` installation immediately (interrupting the
rotation once), which is useful for setup checks.

## Run it continuously (macOS launchd)

macOS `launchd` agents cannot read directories like `~/Documents` without Full Disk Access permissions.
`make deploy` sets up the runtime in `~/Library/Application Support/wiim-now-playing` and configures the agent automatically:

```sh
make deploy
```

That command creates the runtime virtual environment, installs the package, copies `.env`,
installs the LaunchAgent plist, and starts the background agent.

Check status and logs:

```sh
launchctl print gui/$(id -u)/com.wiim-now-playing | head -30
tail -f ~/Library/Logs/wiim-now-playing.log
```

The app log (`~/Library/Logs/wiim-now-playing.log`) rotates automatically (1 MB, 3 backups).
Launchd stdout/stderr goes to `~/Library/Logs/wiim-now-playing.stderr.log`.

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

## Run it continuously (Raspberry Pi / Linux systemd)

The bridge itself is portable (WiiM over LAN, TidByt over HTTPS, plus an optional local
web UI and microphone capture). On a Raspberry Pi or other always-on Linux host, run it
as a `systemd` service. Requires Python 3.11+.

> **Clock note:** the clock renders local system time. Make sure the host timezone is
> set correctly (`timedatectl`), or set `Environment=TZ=Your/Timezone` in the service.
> An always-on host avoids the clock lag that can happen when a sleeping Mac misses
> minute updates.

Install dependencies. On Debian/Raspberry Pi OS, using system packages for Pillow and NumPy
avoids slow source builds on low-RAM armv7l devices:

```sh
sudo apt update
sudo apt install -y python3-pip python3-venv python3-pil python3-numpy fonts-dejavu-core libopenjp2-7 libopenblas0
# Optional, only for microphone listen mode:
sudo apt install -y alsa-utils
git clone https://github.com/zagers/wiim-now-playing.git ~/wiim-now-playing
cd ~/wiim-now-playing
python3 -m venv --system-site-packages .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install requests shazamlite
.venv/bin/pip install --no-deps .
```

Create `/home/<user>/wiim-now-playing/.env` (mode `0600`) with the same values as above, then
test:

```sh
chmod 600 .env
.venv/bin/wiim-now-playing --dry-run --preview /tmp/wiim-now-playing-preview.webp
.venv/bin/wiim-now-playing --once
```

Create `/etc/systemd/system/wiim-now-playing.service` (adjust `User` and paths):

```ini
[Unit]
Description=WiiM album art -> TidByt bridge
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=<user>
WorkingDirectory=/home/<user>/wiim-now-playing
ExecStart=/home/<user>/wiim-now-playing/.venv/bin/wiim-now-playing
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
# Optional: keep the clock local without changing the system timezone
# Environment=TZ=Your/Timezone

[Install]
WantedBy=multi-user.target
```

Enable and check it:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now wiim-now-playing
sudo systemctl status wiim-now-playing --no-pager
journalctl -u wiim-now-playing -f
```

After updating code:

```sh
cd ~/wiim-now-playing
git pull
.venv/bin/pip install requests shazamlite
.venv/bin/pip install --no-deps .
sudo systemctl restart wiim-now-playing
```

If you move the bridge from the Mac to a Pi, disable the Mac LaunchAgent to avoid
double-pushing:

```sh
launchctl bootout gui/$(id -u)/com.wiim-now-playing 2>/dev/null || true
rm -f ~/Library/LaunchAgents/com.wiim-now-playing.plist
```

## Pin the display

The first push creates an installation called `wiimnowplaying` (the alphanumeric form of
the project name, since TidByt installation IDs cannot contain hyphens). If you already
have an existing installation pinned — for example `wiimart` from an earlier version —
keep its `TIDBYT_INSTALLATION_ID` in `.env` to avoid creating a second installation.
In the TidByt phone app, open your device, find the installation, and pin it (or keep it
in the rotation).
Track changes push immediately (foreground) so a newly detected song shows up
right away; idle clock updates push in the background, so night mode and other
apps are not disturbed while nothing is playing.

## Rotating the API key

The TidByt API key is device-scoped and long-lived. If you get a new one:

1. Put the new value in `.env`.
2. Run `make sync-env` to copy it to the runtime and restart the agent.
3. Confirm with `tail -f ~/Library/Logs/wiim-now-playing.log`.

No code changes are needed.

## How it behaves

- **Playing:** Alternates between a clean, full-bleed 64×32 album art card (~5s) and a
  full-width text card (~12s) with a 10px title (automatically word-wrapped into 2 static
  lines if needed, or smoothly scrolling if very long) and a bright secondary line with the
  artist/album.
- **Album Color Wash:** The text card background automatically tints to a deep, moody dark wash
  extracted from the album's dominant hue, maintaining high contrast with the bright text.
- **Paused:** For the first 60 seconds of pause, the art card dims 50% with centered pause
  bars and the text card displays `PAUSED`. After 1 minute of silence, it automatically
  transitions to the clock.
- **Clock / Idle:** When stopped or paused for over 1 minute, displays a full-screen 12-hour
  clock (`HH:MM`) and date (`DAY MON DD`), updating once per minute on the minute. Set
  `CLOCK_STYLE` in `.env` to `flip` (80s split-flap) or `nixie` (nixie-tube, 12-hour with
  leading zero); default: `basic`.
- **No metadata** (Bluetooth, line-in, optical): Displays a `PLAYING VIA <source>` tile.
- **Listen mode:** An armed listening session takes over the display: the detected
  song (or a “Listening…” card while no confident match exists) wins over manual vinyl
  and WiiM. Stopping the session immediately returns to normal WiiM/clock behavior.
- **Missing art:** Looks up the cover by title/artist on iTunes, then Deezer,
  accepting only confident matches and keeping a generic tile otherwise. Failed fetches
  retry up to 4 times for the same track.
- **Network / Device outages:** Retains the last image, applies exponential backoff,
  and recovers automatically.

## Vinyl / record player (Discogs)

You can show the record you're spinning on the TidByt (same layout as WiiM now-playing) by
selecting a release from your Discogs collection in a small local web page. The vinyl selection
overrides WiiM while it is active; clearing it returns to normal WiiM/clock behavior.

### 1. Configure

Add to `.env` (keep this file private):

```env
DISCOGS_TOKEN=your-discogs-personal-access-token
DISCOGS_USERNAME=your-discogs-username
VINYL_BIND=0.0.0.0
VINYL_PORT=8787
VINYL_TOKEN=choose-a-random-shared-secret
```

Notes:
- Create a Discogs personal access token in your Discogs account settings.
  `DISCOGS_USERNAME` is required for collection search.
- `VINYL_BIND` defaults to `127.0.0.1` (loopback only). Set `0.0.0.0` to reach the web UI
  from your phone on the LAN. **A LAN bind requires `VINYL_TOKEN`**: without a token, anyone
  on the same network could open the Settings page and edit `.env`, including your API keys.
- Generate a strong shared secret with
  `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
- `VINYL_TOKEN` protects all pages and actions. When set, the web UI passes it through
  automatically if opened with `?t=...`, and NFC URLs must include it. The server speaks
  plain HTTP on your LAN, so the token travels unencrypted and is stored in cleartext in
  NFC tags and browser history; use this on a trusted home network only.

### 2. Run / restart

Run `wiim-now-playing` as usual (or restart the Pi service). When configured, it logs:

```text
Web control: http://0.0.0.0:8787
```

Open `http://<pi-lan-ip>:8787/` on your phone (same Wi-Fi), search your collection, and tap
**Show**. Tap **Clear / Back to WiiM** when you're done.

### 3. NFC tags (optional)

Once the web picker works, you can add NFC tags (e.g. NTAG213/215 stickers) to sleeves:

- **Play tag URL:** `http://<pi-lan-ip>:8787/play?release_id=<DISCOGS_RELEASE_ID>&t=<VINYL_TOKEN>`
- **Clear tag URL:** `http://<pi-lan-ip>:8787/clear?t=<VINYL_TOKEN>`

Write the URL to a tag with an app like NFC Tools (iOS/Android). Use a stable Pi IP/hostname.
Your phone must be on the same LAN. The picker also shows the URL format as a reminder.

### 4. Browser settings

Open `http://<pi-lan-ip>:8787/?t=<VINYL_TOKEN>` on your phone and tap **Settings**
(the link keeps the token). This page edits the same values as `.env`:

- **CLOCK_STYLE** (`basic`, `flip`, `nixie`) applies immediately — the display refreshes without a restart.
- All other changes are saved to `.env` and show “Saved to .env — restart wiim-now-playing to apply.”
  On the Pi, run `sudo systemctl restart wiim-now-playing`.
- Secret fields (`TIDBYT_API_TOKEN`, `DISCOGS_TOKEN`, `VINYL_TOKEN`) are masked and appear blank.
  Leave a secret blank to keep its current value.
- Comments and unknown lines in `.env` are preserved. Invalid values are rejected without saving.

The web server starts whenever `VINYL_PORT` is set, even if `DISCOGS_TOKEN` is missing, so you can
use this page to repair the configuration. Search and play stay disabled until Discogs is configured.

## Listen mode (microphone)

Tap an NFC tag to arm a listening session; the bridge samples the microphone every so often,
identifies each song with Shazam, and pushes a TidByt card with album art for it. This is meant for a record
player: leave one tag near the turntable to start, and one to stop. There is **no always-on
detection** — the microphone is only used while a session is armed.

### 1. Pi packages and microphone

```sh
sudo apt install -y alsa-utils
arecord -l          # list capture devices; note the card/device numbers
```

`arecord` captures audio directly from your microphone or HAT. Set `LISTEN_DEVICE` to the ALSA
device shown by `arecord -l`, for example `plughw:CARD=seeed2micvoicec,DEV=0` or `plughw:1,0`.

#### ReSpeaker 2-Mics Pi HAT V2.0 Setup

The ReSpeaker 2-Mics Pi HAT V2.0 uses a Texas Instruments TLV320AIC3104 codec at I2C address `0x18`,
supported by the kernel's in-tree `snd-soc-tlv320aic3x` driver.

1. **Install device-tree overlay**:
   ```sh
   sudo apt install -y device-tree-compiler i2c-tools
   curl -sLO https://raw.githubusercontent.com/Seeed-Studio/seeed-linux-dtoverlays/master/overlays/rpi/respeaker-2mic-v2_0-overlay.dts
   dtc -@ -I dts -O dtb -o respeaker-2mic-v2_0.dtbo respeaker-2mic-v2_0-overlay.dts
   sudo cp respeaker-2mic-v2_0.dtbo /boot/firmware/overlays/
   echo "dtoverlay=respeaker-2mic-v2_0" | sudo tee -a /boot/firmware/config.txt
   sudo reboot
   ```
2. **Tune ALSA capture gain & filters**:
   ```sh
   # Set ADC High-Pass Filter to eliminate DC bias and 60Hz hum
   amixer -c seeed2micvoicec cset numid=36 1
   # Set PGA capture volume to 92 (non-clipping, ~46 dB)
   amixer -c seeed2micvoicec cset numid=34 92
   amixer -c seeed2micvoicec cset numid=35 on
   sudo alsactl store
   ```
3. **Persist 2.5V MICBIAS on boot**:
   ```sh
   sudo mkdir -p /etc/systemd/system/wiim-now-playing.service.d
   sudo tee /etc/systemd/system/wiim-now-playing.service.d/micbias.conf << 'EOF'
   [Service]
   ExecStartPre=+/usr/sbin/i2cset -y -f 1 0x18 25 0x86
   EOF
   sudo systemctl daemon-reload
   ```

### 2. Configure `.env`

Listen mode is powered by Shazam and requires **no API keys, no accounts, and no subscriptions**.

```env
LISTEN_ENABLED=1
LISTEN_DEVICE=default
LISTEN_SECONDS=10
LISTEN_INTERVAL_SECONDS=20
VINYL_PORT=8787
VINYL_TOKEN=choose-a-random-shared-secret
```

- `LISTEN_DEVICE` is the ALSA device from `arecord -l`, e.g. `plughw:CARD=seeed2micvoicec,DEV=0` or `plughw:1,0`.
- `LISTEN_SECONDS` is the sample length (5–20, default 10). `LISTEN_INTERVAL_SECONDS` is the
  gap between samples (5–120, default 20), so one full recognition cycle takes their sum
  (~30 seconds by default).
- `VINYL_TOKEN` is required whenever `LISTEN_ENABLED=1` (protects `/listen/start` and `/listen/stop`).

Keep `.env` mode `0600` and private. Restart `wiim-now-playing` after changing these values
(`sudo systemctl restart wiim-now-playing` on the Pi, or `make sync-env` on macOS).
`LISTEN_ENABLED=0` (the default) makes the start endpoints return HTTP 503; the stop endpoints
always work so an armed session can be disarmed.

### 3. NFC tags / UI

With `VINYL_PORT` and `VINYL_TOKEN` set, two more URLs are available:

- **Start tag:** `http://<pi-lan-ip>:8787/listen/start?t=<VINYL_TOKEN>`
- **Stop tag:** `http://<pi-lan-ip>:8787/listen/stop?t=<VINYL_TOKEN>`

The web page and Settings page each have **Start listening** / **Stop listening** buttons and
copy helpers for these URLs. Start clears the manual vinyl selection, arms the session, and shows
a “Listening…” card until a confident match arrives; repeated ~10-second samples catch each
song on the album. Stop disarms the session, clears the detected track, and falls straight back
to WiiM/clock. Transient recognition errors keep the last detected song (or “Listening…”) and
never flash an unconfirmed match. Audio samples are temporary and deleted after each lookup; no audio or fingerprints are logged.

## Tests

```sh
.venv/bin/python -m pytest -q
```

## License

MIT — see [LICENSE](LICENSE).

## Troubleshooting

- `TidByt push failed: HTTP 401` — the token is wrong or expired. Get a fresh
  key from the app and update `.env`.
- `TidByt push failed: HTTP 400` — installation IDs must be alphanumeric.
  Keep `TIDBYT_INSTALLATION_ID=wiimnowplaying`.
- The device's `lastSeen` field may look stale in the TidByt API even while the
  display is online; trust the push result and the screen, not `lastSeen`.
- If the WiiM hostname changes or mDNS resolution fails, set `WIIM_HOST` to its local IP address.
- If local HTTPS fails, the client retries plain HTTP on port 80.
- App logs rotate automatically when using `--log-file` (1 MB x 3 backups). For the macOS
  launchd install this is `~/Library/Logs/wiim-now-playing.log` (with `wiim-now-playing.log.1` etc. as
  older backups); launchd stderr is in `~/Library/Logs/wiim-now-playing.stderr.log`. On Pi/systemd,
  use `journalctl -u wiim-now-playing`.
