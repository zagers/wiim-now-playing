# Development Journal

Running log of architectural decisions, hardware findings, debugging outcomes, and release state across sessions.

> **Public-repo rule:** Never record secrets, API keys, tokens, hostnames, IP addresses, personal filesystem paths, or device names here. Keep environment-specific values in the untracked `.env` file.

## Current Status

- **Branch:** `feat/shazam-listen-engine` (pushed to `origin`)
- **Last suite run:** `151 passed` (`.venv/bin/python -m pytest -q`)
- **Live validation (2026-12-30):**
  - Full-album recognition run (~25 min) with `LISTEN_INTERVAL_SECONDS=5` (cycle time with `LISTEN_SECONDS=12` is ~12.7s capture + ~17s recognition + sleep): identified all 10 tracks of a Neil Young album in order (`Out on the Weekend` → `Harvest` → `A Man Needs a Maid` → `Heart of Gold` → `Are You Ready for the Country` → `Old Man` → `There's a World` → `Alabama` → `The Needle and the Damage Done` → `Words (Between the Lines of Age)`), with one transient false positive self-corrected on the following cycle.
  - Capture levels remained healthy (peak 73–100%, RMS mostly 1,500–7,200); matches occurred both at lower RMS and at `peak=100.0%`, so clipping is not the limiting factor at these levels.
  - Second full-album run (~38 min) with a deliberately quiet acoustic album (`LISTEN_SECONDS=12`, `interval=5s`): nine distinct matches in album order (`Time Has Told Me` → `River Man` → `Three Hours` → `Way to Blue` → `'Cello Song` → `Thoughts of Mary Jane` → `Man in a Shed` → `Fruit Tree` → `Saturday Sun`), with no false positives; user reports one short song missed and considers recognition quality acceptable for now. Capture peak 66.7–100%, RMS 749–5,727; recognition 16.7–18.3s. Each distinct match was followed by a `Pushed` line ~1.1–1.3s later, and the user confirmed new songs appeared on the TidByt more rapidly — foreground track push verified live.
- **Deferred work:**
  - Feature issue #3: optional Apollo Automation BTN-1 physical controls (direct ESPHome `http_request` to token-protected endpoints for listen start/stop/now, dismiss detected track, clear, cycle clock style). Design spec written; implementation not started.
- **Active checks:**
  - PR from `feat/shazam-listen-engine` into `main` open for comprehensive code review; repository stays private until review, merge, and explicit go-ahead.
- **Upstream / blocked:**
  - Waiting for maintainer response on https://github.com/danielytuk/shazamlite/issues/1 before drafting or opening a PR.
- **Release gate:**
  - Merge `feat/shazam-listen-engine` to `main` (and verify tests on the merge result) before making the repository public. Do not make the repo public without explicit go-ahead.
- **Optional cleanup:**
  - Remove any unused `AUDD_API_KEY` entry left over in local `.env` files from the AudD phase.

## Standing Invariants & Design Decisions

- **WiiM display:** Full-bleed art + text cards, paused→clock after 60s, idle clock. No progress bar, no `LIVE` badge, no source badging.
- **Clocks:** `CLOCK_STYLE=basic|flip|nixie`; `nixie` uses 12-hour format with leading zero and keeps the date. `CLOCK_STYLE` applies immediately; other settings require restarting `wiim-now-playing` (no restart button in the web UI).
- **Vinyl override:** Wins over WiiM while active; `/clear` restores WiiM/clock. Stable NFC URLs: `/play?release_id=<DISCOGS_RELEASE_ID>&t=<VINYL_TOKEN>` and `/clear?t=<VINYL_TOKEN>`.
- **Web server & security:** Starts whenever `VINYL_PORT` is set, even without `DISCOGS_TOKEN`. `/settings` and settings APIs remain token-protected when `VINYL_TOKEN` is set. `LISTEN_ENABLED=1` requires `VINYL_TOKEN` even on loopback. `.env` writes are atomic, concurrency-safe, and `0600`.
- **Listen mode:** Manual only (no auto-detect); mic captures only while armed; exactly two NFC tags (start/stop). Start overrides manual vinyl; stop clears detected state and returns to normal display immediately. While armed with no match, show `"Listening…"`. Keep last detected track on transient recognition errors. No audio, fingerprints, or API keys in logs; temporary WAV files are always deleted.
- **Dependencies:** Stdlib + `requests` + `shazamlite` + system `arecord`. No Rust build, API keys, accounts, or subscriptions. Unit tests must never touch a real mic or network.
- **TidByt pushes:** Track changes push foreground (`background=False`) so new songs appear immediately; idle clock pushes remain background (`background=True`) so rotation and night mode are undisturbed. `TidbytClient.push_image()` keeps `background=True` as its default.

---

## Log

### 2026-12-30 (late) — Quiet-album validation & deferred BTN-1 feature

- Second full-album live recognition test on a deliberately quiet acoustic record (`LISTEN_SECONDS=12`, `interval=5s`, ~38 min): nine distinct tracks identified in album order with no false positives; user reports only one short song missed and accepts current accuracy for now. Capture peak 66.7–100%, RMS 749–5,727; recognition 16.7–18.3s. Every distinct match was followed by a `Pushed` line ~1.1–1.3s later, and the user confirmed new songs appeared on the TidByt more rapidly — live confirmation of the foreground-push fix.
- Opened feature issue #3 for optional Apollo Automation BTN-1 physical controls (direct ESPHome `http_request` to token-protected endpoints; listen start/stop/now, dismiss detected track, clear, cycle clock style). Design spec drafted; implementation explicitly deferred.
- Full suite still green: `151 passed` (`.venv/bin/python -m pytest -q`) on `6aa147c`.

### 2026-12-30 — Foreground track push & reliable Shazam recognition

**Branch:** `feat/shazam-listen-engine` (`de12a8c` → `12b75a8`)

- **Keyless recognition with `shazamlite`** (`de12a8c`, `f435f14`, `1766c70`, `167ce18`):
  - Replaced AudD with pure-Python, keyless `shazamlite>=0.1.0` and removed API key requirements for listen mode.
  - Treated `shazamlite` `NoMatch` as a normal non-match rather than an error.
  - Updated service, web UI, settings, and docs for keyless Shazam listen mode.
- **Web server noise cleanup** (`cc29fbe`):
  - Added `_QuietHTTPServer` to suppress benign client-disconnect socket tracebacks.
- **Root-cause fix #1 — dropped high-frequency band in `shazamlite 0.1.0`** (`d8cd0f9`):
  - Found a bug in `shazamlite`'s `signature.py:331`: `elif 5500 < frequency_hz <= 5500:` (always false), which drops the entire `hz_3500_5500` peak band.
  - Auto-patched on import in `src/wiim_now_playing/listen.py` so `3500 < frequency_hz <= 5500` is restored, and switched to the `discovery` backend.
  - Filed upstream issue https://github.com/danielytuk/shazamlite/issues/1 with a deterministic synthetic repro (6s @16kHz noise, `default_rng(42)`, std 0.25 → `has 3500-5500: False`; one-line fix yields 185 peaks in that band). Holding off on a PR until the maintainer responds.
- **Root-cause fix #2 — mic clipping & ALSA tuning** (`2ae93ff`):
  - Added diagnostic logging for requests, capture peak/RMS levels, and recognition outcomes (no audio/fingerprints logged).
  - Discovered clipping at `peak=100.0%` / RMS `>16,000` caused universal `NoMatch`.
  - Disabling the codec HPF (`numid=36 0`) at PGA gain 92 also clipped.
  - Known-good ReSpeaker 2-Mic v2.0 mixer settings: `PGA Capture Volume` (`numid=34`) `92,92`, `ADC HPF Cut-off` (`numid=36`) `1` (persisted via `alsactl store`), codec reg `25 = 0x86` (2.5V MICBIAS via systemd drop-in). Typical healthy capture levels: peak ~70–97%, RMS ~3,000–6,000. HPF `1` did not hurt Shazam peaks.
- **Root-cause fix #3 — 12-second app-style signature** (`36abe11`, `3653b9e`):
  - Tested `scan_windows` 2, 3, 6, and 10 as well as anti-aliased decimation against saved failing samples; none solved it reliably.
  - Switched to `Shazam(endpoint="discovery", max_time_seconds=12.0, scan_windows=1)`, matching both previously failing samples where shorter 3.1s windows missed one.
  - Validated on a full vinyl album playback (identified every track in sequence; recovered cleanly from one transient `HTTPStatusError`).
  - Cycle timing with `LISTEN_SECONDS=12`: ~12.7s capture + ~17s recognition + `LISTEN_INTERVAL_SECONDS`.
- **No upstream report needed for ShazamIO:**
  - Existing ShazamIO issues #143/#150 already cover the general symptom class; remaining misses observed during testing were setup/acoustic-dependent.
- **Foreground track push** (`6324393`, `12b75a8`):
  - Spec: `docs/superpowers/specs/2026-12-30-foreground-track-push-design.md`
  - Plan: `docs/superpowers/plans/2026-12-30-foreground-track-push.md`
  - Changed `Bridge._push(image, now, background=True)` so `_tick_track` pushes with `background=False` (immediate display) while `_tick_idle` stays `background=True`.
  - Documented foreground vs. background behavior in `README.md`.
  - Review follow-up (`12b75a8`): added `test_failed_foreground_push_retries_in_foreground` and `test_failed_foreground_cover_retry_keeps_track_pending` (mutation-verified against removing `_pending_key = key` on the error path).
  - Deferred minor: no separate `background=False` assertion specifically for the vinyl-override path since it shares `_tick_track`.

### 2026-12-29 — Listen mode PR #2, hardware bring-up, and AudD evaluation

**Branch:** `feat/listen-mode-nfc` → merged as PR #2 (`70de12a`); SPDX fix (`e4f3a57`)

- **Recognition engine evaluation:**
  - AcoustID (`fpcalc` exit code 3 fix `645f18a`) struggled with room-mic turntable audio.
  - Switched to AudD (`9886ce1`, `c388c7d`, `ebfd598`, `e7e547c`), later abandoned alongside SongRec PPA (missing `libgtk-3.so.0`), RapidAPI (limits/keys), and `shazamio` (Rust build failure on 32-bit ARMv7 Pi Zero 2 W).
- **ReSpeaker 2-Mics Pi HAT V2.0 discovery:**
  - Uses the **TLV320AIC3104** codec at I2C `0x18`, not the v1.0 WM8960.
  - Configured with a custom `respeaker-2mic-v2_0.dtbo` overlay and the in-tree `snd-soc-tlv320aic3x` kernel driver instead of `seeed-voicecard` DKMS.
  - Requires MICBIAS enabled (2.5V, codec reg `25 = 0x86`) via a systemd drop-in for reliable capture.
- **Hardening & security** (`223b119`, `ef464b5`, `3064795`, `9a91a80`):
  - Fixed thread lifecycle races, isolated worker generations, and terminated active `arecord` capture on abort.
  - Aborted in-flight recognition uploads when listen mode is disabled.
  - Required `VINYL_TOKEN` whenever `LISTEN_ENABLED=1`.
  - Coordinated vinyl override vs. listen mode and optimized placeholder rendering.
  - Hardened `.env` parsing/writing against injection, quotes, and Unicode line breaks; sanitized error messages.
  - Set lossless WebP and updated ReSpeaker v2 docs; removed AcoustID leftovers.
- **License metadata** (`e4f3a57`):
  - Modernized `pyproject.toml` to SPDX `license = "MIT"` and verified CI passed.

### 2026-12-27 — Public release prep

- `48dd346`: Audited and scrubbed repository files to prepare for public release (added MIT `LICENSE`, CI workflow `.github/workflows/tests.yml`, ensured no secrets/personal configs are tracked).

### 2026-12-19 — Env settings UI, PR #1, and initial listen mode

**PR #1:** `feat/vinyl-discogs-picker` merged into `main` (`569636a`)

- **Web settings UI & API** (`cec0e40` → `9ffdb1b`):
  - Spec & plan: `docs/superpowers/specs/2026-12-19-env-settings-ui-design.md`, `docs/superpowers/plans/2026-12-19-env-settings-ui.md`
  - Added `.env` settings store, `/settings` web UI, and token-protected API.
  - Applied clock style changes immediately without restarting; reported apply/restart status honestly for all other keys.
  - Hardened `.env` writes to be atomic, private (`0600`), and concurrency-safe with strict validation.
- **Initial listen mode prototype** (`048c1d6` → `b50a552`):
  - Added listen config keys, mic capture session, AcoustID recognition, display precedence (listen > vinyl > WiiM > clock), and token-protected listen web controls.

### 2026-12-16 to 2026-12-18 — Clocks & Discogs vinyl picker

- **Idle clock styles** (`a70ed03`, `24b5da5`):
  - Added `flip` clock style (`docs/superpowers/specs/2026-12-16-flip-clock-design.md`, `docs/superpowers/plans/2026-12-16-flip-clock.md`).
  - Added `nixie` tube clock style (12-hour with leading zero, date preserved).
- **Discogs vinyl override & web picker** (`6e48186` → `f6b021c`):
  - Added Discogs client, vinyl override store, bridge precedence over WiiM, and local web picker.
  - Added pagination for Discogs collection search (`d0e09b0`).
  - Required `VINYL_TOKEN` for the web UI and read endpoints, and passed it from picker requests (`d1e6bbc`, `be4298e`).
  - Added NFC URL copy buttons (`3b2c1c2`), faster clear, and mobile-friendly NFC result pages (`f6b021c`).

### 2026-12-14 — Raspberry Pi compatibility & operations

- Lowered Python requirement to 3.11 for Raspberry Pi OS compatibility (`282f1e5`).
- Added systemd deployment instructions (`05f3c40`).
- Added rotating log file support (`a555882`).
- Added fallback decoding for hex-encoded WiiM status metadata (`6794aa6`).

### 2026-12-13 — Initial bridge, animated layout, and rendering polish

- **Core bridge** (`159189a` → `0abe64b`, `e4f54e3`):
  - Scaffolded TidByt smoke test, WiiM metadata client, cover fetching with lookup fallback, 64×32 renderer, TidByt push client, polling bridge with debounce, and launchd service.
  - Hardened debounce, cover retries, lookup matching, and HTTP cleanup (`a051892`, `7588a88`).
- **Animated full-bleed layout** (`99d7b57` → `0ec54ba`):
  - Specs & plans: `docs/superpowers/specs/2026-12-13-now-playing-layout-design.md`, `docs/superpowers/plans/2026-12-13-animated-flipping-layout.md`.
  - Replaced static card + progress timer with animated full-bleed art and scrolling text cards.
  - Tuned text card hold to 12s with adaptive scroll pacing and smart multi-line wrapping.
  - Switched animated WebP encoding to lossless to eliminate text artifacts and capped scroll frames under 192KB.
  - Added 60s paused→clock transition, 12-hour clock, removed bottom bar, and brightened secondary text.
- **Phase A visual enhancements (tried & simplified)** (`4925eb5` → `9cc020f`):
  - Spec & plan: `docs/superpowers/specs/2026-12-13-visual-enhancements-phase-a.md`, `docs/superpowers/plans/2026-12-13-visual-enhancements-phase-a.md`.
  - Added cover color wash extractor, source badges, and audio pulse; ultimately removed audio pulse and source badges for a cleaner full-bleed art card (`b783e8a`).
  - Loaded system TrueType fonts for full Unicode/accented character rendering (`880a262`) and bumped subtitle size (`0bc13f1`).
