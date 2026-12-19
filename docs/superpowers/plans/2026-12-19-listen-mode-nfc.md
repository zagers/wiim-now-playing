# Listen Mode NFC Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add two token-protected NFC tags that arm/disarm a microphone listening session which repeatedly identifies vinyl tracks and updates TidByt per song.

**Architecture:** Add an isolated `listen.py` module with thread-safe session state and a background worker that records 10s audio samples, fingerprints with `fpcalc`, identifies via AcoustID, resolves cover art through the existing cover helpers, and publishes `Track`s through the existing bridge render path. The bridge gives an armed listening session priority over manual vinyl and WiiM; web endpoints and settings expose the session using the existing token-protected UI patterns.

**Tech Stack:** Python stdlib (`subprocess`, `threading`, `tempfile`), existing `requests`, system `arecord` and `fpcalc`, AcoustID API, pytest.

**Spec:** `/Users/zagers/.opencode/plan/2026-12-19-listen-mode-nfc-plan.md`

## Global Constraints

- No auto-detect; microphone runs only while a listening session is armed.
- Exactly two user-facing NFC actions: Start listening and Stop listening.
- Start listening clears manual vinyl and takes over the display.
- Stop listening clears detected state and immediately falls back to WiiM/clock.
- While armed with no confident match, show a “Listening…” card.
- Re-sample repeatedly so every song on an album can be detected; defaults are `LISTEN_SECONDS=10` and `LISTEN_INTERVAL_SECONDS=20`.
- No audio, fingerprints, API keys, or secrets in logs or committed files.
- No new Python package dependencies; tests must not use a real mic or network.
- Web endpoints remain token-protected when `VINYL_TOKEN` is configured.
- `CLOCK_STYLE` remains live-applied; other settings changes still require `wiimart` restart.
- Run `.venv/bin/python -m pytest -q` locally before push/deploy.

## Review Focus

- A confident match arrives while manual vinyl is active: start-listening must have cleared vinyl; the detected track must win.
- Stop while a detected track is displayed: display must fall back immediately (clock in the normal idle case), not wait for idle grace.
- No confident match or transient recognition error: keep last detected track if any, otherwise keep “Listening…” card; never flash a wrong match.
- `VINYL_TOKEN` configured: every new listen endpoint and UI action must require it.
- Missing `arecord`, `fpcalc`, AcoustID key, or network: session records an error state but bridge keeps running and Stop still works.
- Settings secrets must be masked and blank must preserve existing secret values.

---

### Task 1: Add listen configuration keys

**Files:**
- Modify: `src/wiim_art/config.py`
- Modify: `src/wiim_art/settings.py`
- Modify: `.env.example`
- Test: `tests/test_config.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Consumes: existing `Config.load()` and `EnvSettingsStore` patterns.
- Produces: `Config.listen_enabled: bool`, `Config.acoustid_api_key: str | None`, `Config.listen_device: str`, `Config.listen_seconds: int`, `Config.listen_interval_seconds: int`; `KNOWN_KEYS` and `SECRET_KEYS` include the new keys.

- [ ] **Step 1: Write failing config tests**

Add tests that `Config.load()` returns `listen_enabled=False`, `acoustid_api_key=None`, `listen_device="default"`, `listen_seconds=10`, `listen_interval_seconds=20` when unset; parses `LISTEN_ENABLED=1`, `ACOUSTID_API_KEY=key`, `LISTEN_DEVICE=plughw:1,0`, `LISTEN_SECONDS=8`, `LISTEN_INTERVAL_SECONDS=30`; and clamps out-of-range numeric values to `5..20` and `5..120`.

- [ ] **Step 2: Run config tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_config.py -q`
Expected: FAIL because the new config fields do not exist.

- [ ] **Step 3: Implement config parsing**

Add constants `DEFAULT_LISTEN_DEVICE`, `DEFAULT_LISTEN_SECONDS`, `DEFAULT_LISTEN_INTERVAL_SECONDS`, `LISTEN_SECONDS_RANGE`, `LISTEN_INTERVAL_RANGE`; add fields to `Config` and parse them in `Config.load()` using the same dotenv/env precedence as existing values.

- [ ] **Step 4: Implement settings-store keys**

Add `LISTEN_ENABLED`, `ACOUSTID_API_KEY`, `LISTEN_DEVICE`, `LISTEN_SECONDS`, `LISTEN_INTERVAL_SECONDS` to `KNOWN_KEYS` and `ACOUSTID_API_KEY` to `SECRET_KEYS`.

- [ ] **Step 5: Add environment example lines**

Append documented commented examples for the five new keys to `.env.example`.

- [ ] **Step 6: Run tests for this task**

Run: `.venv/bin/python -m pytest tests/test_config.py tests/test_settings.py -q`
Expected: PASS, including blank `ACOUSTID_API_KEY` preserving an existing secret.

- [ ] **Step 7: Commit**

```bash
git add src/wiim_art/config.py src/wiim_art/settings.py .env.example tests/test_config.py tests/test_settings.py
git commit -m "feat: add listen-mode configuration keys"
```

### Task 2: Build listen session and recognizer

**Files:**
- Create: `src/wiim_art/listen.py`
- Create: `tests/test_listen.py`

**Interfaces:**
- Consumes: Config values from Task 1 and `covers.lookup_cover`.
- Produces: `ListenConfig`, `ListenState`, `ListenSession.enable()`, `ListenSession.disable()`, `ListenSession.snapshot()`, `ListenSession.listen_once()`, `listening_track()`, `parse_acoustid()`, `recognize_once()`, `ListenError`.

- [ ] **Step 1: Write failing state tests**

Test that `listening_track()` is a `Track` with title `"Listening…"`, source `"Listening"`, `is_playing=True`; `ListenState()` is idle/disabled; `enable()` sets `enabled=True`, status `listening`, clears detected track; `disable()` sets `enabled=False`, status `idle`, clears detected track; snapshot returns a copy.

- [ ] **Step 2: Run state tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_listen.py -q`
Expected: FAIL because `wiim_art.listen` does not exist.

- [ ] **Step 3: Implement thread-safe session state**

Add `ListenConfig` dataclass, `ListenState` dataclass, `listening_track()`, and `ListenSession` with an `RLock`, `enable`/`disable`/`snapshot`, optional `recognizer`/`sleep`/`on_change` injectables, and one daemon worker thread started by `enable()` and stopped by `disable()`.

- [ ] **Step 4: Write failing AcoustID parsing tests**

Test `parse_acoustid()` ignores results with score below `0.6`, returns `RecognitionResult(title, artist, album, recording_id)` for a valid `recordings[0]` payload, and returns `None` for empty/malformed payloads.

- [ ] **Step 5: Run parsing tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_listen.py -q`
Expected: FAIL on `parse_acoustid`.

- [ ] **Step 6: Implement AcoustID parsing**

Add `RecognitionResult` and `parse_acoustid(payload, min_score=0.6)` handling `results[].score`, `recordings[]`, `artists[]`, and `releasegroups[]` defensively.

- [ ] **Step 7: Write failing recognition tests**

Test `recognize_once()` with mocked `subprocess.run`, `requests.get`, and cover lookup: it passes `client`/`token`/`meta` to AcoustID, builds a `Track` with source `"Detected"`, `is_playing=True`, `track_id="mbid:<id>"`, deletes the temporary WAV, returns `None` for no confident match, and raises `ListenError` when `ACOUSTID_API_KEY` is missing.

- [ ] **Step 8: Run recognition tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_listen.py -q`
Expected: FAIL on `recognize_once`.

- [ ] **Step 9: Implement recognition**

Use `TemporaryDirectory`, `arecord -q -D <device> -d <seconds> -f cd -t wav <path>`, `fpcalc -json <path>`, `requests.get` against `https://api.acoustid.org/v2/lookup`, existing `covers.lookup_cover`, and `parse_acoustid()`. Never log the temporary path, fingerprint, payload, or key.

- [ ] **Step 10: Write failing worker/error tests**

Test `listen_once()` keeps an existing detected track when the recognizer returns `None` or raises, changes track only on a new identity, calls `on_change` after a new detection, and records error status without crashing.

- [ ] **Step 11: Run worker/error tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_listen.py -q`
Expected: FAIL on `listen_once`.

- [ ] **Step 12: Implement worker update**

Add `listen_once()` using the injected recognizer, updating `detected_track`, status, `last_error`, and `on_change` as specified; worker loop calls it then waits on `stop_event.wait(interval)`.

- [ ] **Step 13: Run tests for this task**

Run: `.venv/bin/python -m pytest tests/test_listen.py -q`
Expected: PASS.

- [ ] **Step 14: Commit**

```bash
git add src/wiim_art/listen.py tests/test_listen.py
git commit -m "feat: add mic listening session and AcoustID recognition"
```

### Task 3: Give listening sessions priority in the bridge

**Files:**
- Modify: `src/wiim_art/service.py`
- Test: `tests/test_service.py`

**Interfaces:**
- Consumes: `ListenSession.snapshot()` and `listening_track()` from Task 2.
- Produces: `Bridge(..., listen=None)`; while enabled, detected track or `listening_track()` is rendered ahead of vinyl/WiiM.

- [ ] **Step 1: Write failing priority tests**

Test that an armed session with no detected track shows the Listening… placeholder even when manual vinyl and WiiM tracks exist; a detected track shows instead of the placeholder; a not-armed session preserves existing `manual vinyl > WiiM > clock` behavior.

- [ ] **Step 2: Run priority tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_service.py -q`
Expected: FAIL because `Bridge` does not accept `listen`.

- [ ] **Step 3: Implement listening priority**

Add `listen` to `Bridge.__init__`; factor the vinyl-clear reset into `_force_refresh()`; in `tick()`, if `listen.snapshot().enabled`, render `detected_track or listening_track()`; if the session was previously enabled and is now disabled, force refresh before falling through.

- [ ] **Step 4: Write failing fallback test**

Test that disabling an armed session with an idle WiiM forces an immediate clock frame without waiting `IDLE_GRACE_SECONDS`.

- [ ] **Step 5: Run fallback test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_service.py -q`
Expected: FAIL before the fallback reset is added.

- [ ] **Step 6: Implement immediate fallback**

Use `_force_refresh()` on the enabled→disabled transition in `tick()`.

- [ ] **Step 7: Run tests for this task**

Run: `.venv/bin/python -m pytest tests/test_service.py -q`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add src/wiim_art/service.py tests/test_service.py
git commit -m "feat: show listening sessions ahead of vinyl and WiiM"
```

### Task 4: Add web endpoints, status, and settings UI

**Files:**
- Modify: `src/wiim_art/web.py`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: `ListenSession` from Task 2 and `LISTEN_*` keys from Task 1.
- Produces: `GET /listen/start`, `GET /listen/stop`, `POST /api/listen/start`, `POST /api/listen/stop`; `/api/status` includes `listen`; `VinylWebServer(..., listen=None, listen_enabled=False)`.

- [ ] **Step 1: Write failing endpoint tests**

Test token protection for all four listen endpoints; idempotent start/stop; start clears manual vinyl; GET returns mobile HTML; POST returns JSON; disabled `listen_enabled` returns 503.

- [ ] **Step 2: Run endpoint tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_web.py -q`
Expected: FAIL on unknown routes/missing constructor args.

- [ ] **Step 3: Implement listen endpoints**

Add constructor args and handlers using the existing `_authorized`, `_page`, and `_on_change` patterns.

- [ ] **Step 4: Write failing status/UI tests**

Test `/api/status` includes `listen.enabled/status/title/artist/error`; index and settings pages include Listen buttons and NFC URL copy helpers; settings form includes the five new keys; settings validation rejects out-of-range `LISTEN_SECONDS` and `LISTEN_INTERVAL_SECONDS` and bad `LISTEN_ENABLED`.

- [ ] **Step 5: Run status/UI tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_web.py -q`
Expected: FAIL because UI/status/validation lack listen support.

- [ ] **Step 6: Implement status and UI**

Extend `/api/status`, INDEX_HTML, SETTINGS_HTML, `_valid_settings()` helper in tests, and `_validate_settings()` with new fields/buttons/URLs/validation.

- [ ] **Step 7: Run tests for this task**

Run: `.venv/bin/python -m pytest tests/test_web.py -q`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add src/wiim_art/web.py tests/test_web.py
git commit -m "feat: add token-protected listen web controls"
```

### Task 5: Wire listen mode into service startup and document it

**Files:**
- Modify: `src/wiim_art/service.py`
- Modify: `tests/test_service.py`
- Modify: `README.md`

**Interfaces:**
- Consumes: `ListenConfig`, `ListenSession`, and config fields from Tasks 1–4.
- Produces: `main()` creates one `ListenSession`, passes it to `Bridge` and `VinylWebServer`, and passes `listen_enabled` from config.

- [ ] **Step 1: Write failing wiring test**

Extend `test_main_starts_web_without_discogs_token` so config includes listen fields; assert the web server receives a `ListenSession`, `listen_enabled`, and a `ListenConfig` matching config; assert `Bridge` receives the same session.

- [ ] **Step 2: Run wiring test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_service.py -q`
Expected: FAIL because `main()` does not create or pass listen objects.

- [ ] **Step 3: Implement service wiring**

Create `ListenConfig` and `ListenSession` in `main()`, pass `listen=listen_session` to `Bridge`, and pass `listen`, `listen_enabled`, and listen config to `VinylWebServer`.

- [ ] **Step 4: Update README**

Document Pi packages, USB mic discovery, AcoustID key, five `.env` keys, two NFC URLs, behavior/priority, and “Listening…” card.

- [ ] **Step 5: Run tests for this task**

Run: `.venv/bin/python -m pytest tests/test_service.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/wiim_art/service.py tests/test_service.py README.md
git commit -m "feat: wire listen mode into service and document setup"
```

### Task 6: Final verification and whole-branch review

**Files:** none unless review findings require fixes.

- [ ] **Step 1: Run full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 2: Generate review package**

Run the plan's review-package script from merge base `569636a` to `HEAD`.

- [ ] **Step 3: Fresh whole-branch review**

Review the full branch against the spec, Global Constraints, Review Focus, and ledger rulings. Fix Critical/Important findings with RED→GREEN tests; ledger deferred minors.

- [ ] **Step 4: Finish branch**

Use `finishing-a-development-branch` only after review and green suite. Do not push until the user asks.
