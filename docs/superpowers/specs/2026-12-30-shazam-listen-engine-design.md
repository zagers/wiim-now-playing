# Design: Shazam (shazamlite) Recognition Engine for Listen Mode

## Intent & Why
AudD requires a paid subscription ($5/mo) after a 14-day trial, and its public "test" token is subject to shared rate limits (`error_code: 901`). Shazam is the industry standard for acoustic snippet identification: it is 100% free forever, has no rate-limiting on typical vinyl playback, requires no API tokens, accounts, or credit cards, and was verified on the physical hardware to match turntable playback in ~2 seconds. The pure-Python `shazamlite` package provides a lightweight client that runs on Python 3.11+ without compiling Rust from source.

## Goals
- Replace AudD in `src/wiim_now_playing/listen.py` with `shazamlite`.
- Remove all API key configuration (`AUDD_API_KEY`) from `Config`, settings, web UI, and documentation: Listen mode works out of the box with zero third-party credentials.
- Preserve all existing lifecycle rules: manual arm/disarm via NFC (`/listen/start`, `/listen/stop`), `VINYL_TOKEN` requirement when `LISTEN_ENABLED=1`, bridge priority (`vinyl > listening > wiim > clock`), immediate wake, and placeholder rendering.
- Preserve per-generation thread isolation, non-blocking capture cancellation via `Popen`, and temporary WAV cleanup.
- Add `shazamlite>=0.1.0` to `pyproject.toml` dependencies.
- Update tests, `.env.example`, and `README.md`.

## Non-Goals
- Altering WiiM polling, clock styles, or Discogs vinyl picker behavior.
- Altering ALSA audio capture parameters or the ReSpeaker 2-Mics Pi HAT V2.0 driver setup.

## Configuration & Environment
- `LISTEN_ENABLED`: `0` or `1` (default `0`)
- `LISTEN_DEVICE`: ALSA capture device (e.g. `plughw:CARD=seeed2micvoicec,DEV=0`)
- `LISTEN_SECONDS`: sample length in seconds (default `10`, range 5–20)
- `LISTEN_INTERVAL_SECONDS`: interval between samples (default `20`, range 5–120)
- `VINYL_TOKEN`: required when `LISTEN_ENABLED=1` to protect the start/stop endpoints.
