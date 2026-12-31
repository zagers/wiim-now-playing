# Design: AudD Music Recognition Backend for Listen Mode

## Intent & Why
AcoustID is architected for full digital file verification (CD rips/audio files) and does not support ambient room microphone snippet recognition. AudD is designed specifically for acoustic snippet recognition from microphones, and we validated on the Pi Zero 2 W that it identifies turntable/room audio in ~2 seconds over standard HTTP with zero extra system dependencies.

## Goals
- Replace AcoustID / `fpcalc` with AudD in `src/wiim_now_playing/listen.py`.
- Keep the existing manual Listen mode lifecycle, state machine, and NFC endpoints (`/listen/start`, `/listen/stop`, `GET` and `POST`) unchanged.
- Eliminate the external `fpcalc` system binary requirement.
- Capture a 7–10 second WAV file via `arecord`, POST to `https://api.audd.io/`, parse `result` (`title`, `artist`, `album`, and direct cover image URL from Spotify/Apple Music if available), and clean up the temporary file immediately.
- Preserve all existing privacy guarantees (no raw audio or API keys in logs; temporary WAV files deleted in all code paths).
- Update configuration keys: replace `ACOUSTID_API_KEY` and `ACOUSTID_USER_KEY` with `AUDD_API_KEY` (defaults to `"test"` if unset for instant out-of-the-box functionality).
- Update unit tests, docs, and `.env.example`.

## Non-Goals
- Modifying WiiM behavior, clock behavior, or Discogs vinyl overrides.
- Adding complex new Python dependencies or Rust-based packages.

## Approaches Considered
- **Approach 1: AudD (Selected)**: Direct HTTP multipart POST via existing standard library and `requests`. Returns track metadata and high-res cover art. No new libraries.
- **Approach 2: ACRCloud**: Requires custom HMAC-SHA1 headers and console project provisioning with no instant testing path.
- **Approach 3: Shazam / ShazamIO**: Required compiling Rust crates (`shazamio-core`), which failed with missing `cmake` and would struggle with Pi Zero memory constraints.

## Configuration & Environment
- `LISTEN_ENABLED`: `0` or `1` (default `0`)
- `AUDD_API_KEY`: AudD API token (default `"test"`)
- `LISTEN_DEVICE`: ALSA capture device (e.g. `plughw:CARD=seeed2micvoicec,DEV=0`)
- `LISTEN_SECONDS`: sample length in seconds (default `10`, range 5–20)
- `LISTEN_INTERVAL_SECONDS`: interval between samples (default `20`, range 5–120)
