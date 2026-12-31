# AudD Music Recognition Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace AcoustID / `fpcalc` with AudD in the Listen mode recognition engine to enable fast, reliable live microphone song identification with direct album artwork.

**Architecture:** `arecord` captures 7–10 seconds of WAV audio from the ReSpeaker HAT, sends the audio via multipart HTTP POST to `https://api.audd.io/`, parses the title, artist, album, and direct cover art URL, and cleans up temporary files immediately. The existing manual start/stop state machine, NFC endpoints, and bridge priority rules remain unchanged.

**Tech Stack:** Python 3.11+, standard library (`subprocess`, `tempfile`, `dataclasses`), `requests`, pytest.

**Spec:** [docs/superpowers/specs/2026-12-29-audd-listen-mode-design.md](docs/superpowers/specs/2026-12-29-audd-listen-mode-design.md)

## Global Constraints

- Use only standard library plus existing `requests` (no new Python packages, no Rust builds, no `fpcalc` binary requirement).
- Zero raw audio, fingerprints, or API tokens printed to logs.
- Temporary WAV files must be cleaned up in all execution paths (success, failure, exception).
- Default `AUDD_API_KEY` to `"test"` so Listen mode works out of the box without requiring manual sign-up.
- Non-loopback `VINYL_BIND` security constraints and token protection remain intact.

## Review Focus

- Malformed AudD response (non-JSON, missing `status`, or missing `result` dictionary) handled gracefully without crashing session thread.
- AudD rate-limit or API error response logged by error code/message without exposing API keys.
- Direct artwork URL extraction safely handles missing nested keys (`spotify`, `apple_music`, `images`).
- Temporary audio file is deleted even if the HTTP request times out or raises an exception.
- Web settings UI correctly masks and saves `AUDD_API_KEY` as a secret key without leaking existing token.

---

### Task 1: Configuration & Settings Keys Update

**Files:**
- Modify: `src/wiim_now_playing/config.py`
- Modify: `src/wiim_now_playing/settings.py`
- Modify: `.env.example`
- Test: `tests/test_config.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces: `Config.audd_api_key: str` (defaults to `"test"`)
- Updates: `KNOWN_KEYS` and `SECRET_KEYS` in `settings.py` to contain `"AUDD_API_KEY"` instead of `"ACOUSTID_API_KEY"` and `"ACOUSTID_USER_KEY"`.

- [ ] **Step 1: Write failing tests in `tests/test_config.py` and `tests/test_settings.py`**

Add tests verifying `Config.audd_api_key` defaults to `"test"`, reads custom env value, and `settings.py` includes `AUDD_API_KEY` in `KNOWN_KEYS` and `SECRET_KEYS`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_config.py tests/test_settings.py`
Expected: FAIL due to missing `audd_api_key` attribute.

- [ ] **Step 3: Update `src/wiim_now_playing/config.py`, `src/wiim_now_playing/settings.py`, and `.env.example`**

Replace `acoustid_api_key` / `acoustid_user_key` with `audd_api_key` in `Config`, defaulting to `"test"`. Update `settings.py` keys and `.env.example`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_config.py tests/test_settings.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/config.py src/wiim_now_playing/settings.py .env.example tests/test_config.py tests/test_settings.py
git commit -m "feat(config): switch listen mode configuration keys from AcoustID to AudD"
```

---

### Task 2: AudD Recognition Engine in `src/wiim_now_playing/listen.py`

**Files:**
- Modify: `src/wiim_now_playing/listen.py`
- Test: `tests/test_listen.py`

**Interfaces:**
- Consumes: `Config.audd_api_key`, `Config.listen_device`, `Config.listen_seconds`
- Produces: `recognize_once(config: ListenConfig) -> Track | None`
- Produces: `parse_audd(payload: dict) -> RecognitionResult | None`

- [ ] **Step 1: Write failing tests in `tests/test_listen.py`**

Add tests for:
- `parse_audd()` handling success payload with direct Spotify artwork URL.
- `parse_audd()` handling success payload with Apple Music artwork URL.
- `parse_audd()` handling "not found" / empty `result`.
- `parse_audd()` handling error status and malformed payloads.
- `recognize_once()` capturing WAV, POSTing to `https://api.audd.io/`, deleting audio file, and returning `Track` with `art_url`.
- `recognize_once()` deleting temporary file on request exception or timeout.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_listen.py`
Expected: FAIL

- [ ] **Step 3: Implement AudD recognition in `src/wiim_now_playing/listen.py`**

- Update `ListenConfig` to have `api_key: str = "test"`.
- Implement `parse_audd(payload: dict) -> RecognitionResult | None`.
- In `recognize_once()`, capture audio via `_capture()`, open the WAV file, and POST to `AUDD_URL = "https://api.audd.io/"` with `data={"api_token": config.api_key, "return": "apple_music,spotify"}` and `files={"file": f}`.
- Remove `_fingerprint()` and `fpcalc` dependencies.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_listen.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/listen.py tests/test_listen.py
git commit -m "feat(listen): implement AudD music recognition engine with direct artwork support"
```

---

### Task 3: Service, Web Settings, and Documentation Updates

**Files:**
- Modify: `src/wiim_now_playing/service.py`
- Modify: `src/wiim_now_playing/web.py`
- Modify: `README.md`
- Test: `tests/test_web.py`
- Test: `tests/test_service.py`

**Interfaces:**
- Consumes: `Config.audd_api_key`, `ListenConfig`
- Produces: Updated Web UI settings form for `AUDD_API_KEY`

- [ ] **Step 1: Write failing tests in `tests/test_web.py` and `tests/test_service.py`**

Add tests asserting `/settings` includes `AUDD_API_KEY`, masks it as a secret, and `service.py` passes `config.audd_api_key` to `ListenConfig`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_web.py tests/test_service.py`
Expected: FAIL

- [ ] **Step 3: Update `src/wiim_now_playing/service.py`, `src/wiim_now_playing/web.py`, and `README.md`**

- Update `service.py` line 382 to pass `api_key=getattr(config, "audd_api_key", "test")`.
- Update `web.py` settings form HTML and JavaScript to include `AUDD_API_KEY`.
- Update `README.md` Listen mode setup section.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_web.py tests/test_service.py`
Expected: PASS

- [ ] **Step 5: Run full local test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: 100% PASS

- [ ] **Step 6: Commit**

```bash
git add src/wiim_now_playing/service.py src/wiim_now_playing/web.py README.md tests/test_web.py tests/test_service.py
git commit -m "feat(web,docs): update settings UI and documentation for AudD listen mode"
```

---

### Task 4: Pi Deployment & Live Verification

- [ ] **Step 1: Push `feat/listen-mode-nfc` branch to GitHub**
- [ ] **Step 2: Pull update on Pi (`git pull --ff-only origin feat/listen-mode-nfc` and `.venv/bin/pip install --no-deps .`)**
- [ ] **Step 3: Update `~/wiim-now-playing/.env` on the Pi (set `AUDD_API_KEY=test` or token)**
- [ ] **Step 4: Run `wiim-now-playing --verbose` in foreground, trigger `/listen/start`, play song, and verify TidByt switches to song title, artist, and cover art!**
- [ ] **Step 5: Trigger `/listen/stop`, verify TidByt immediately returns to clock/WiiM, and restart `wiim-now-playing.service`**
