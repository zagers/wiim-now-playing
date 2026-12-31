# Env Settings UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add a token-protected browser settings page for editing all `.env` values, with immediate `CLOCK_STYLE` application and restart instructions for other changes.

**Architecture:** Add a focused `EnvSettingsStore` for safe `.env` reads/writes, then add `/settings` and `/api/settings` to the existing `VinylWebServer`. Wire clock-style changes into `Bridge` via a callback that updates the running value and wakes/pushes a refresh. Keep all existing WiiM/vinyl behavior unchanged.

**Tech Stack:** Python 3.11+, stdlib `http.server`, existing dataclasses, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-env-settings-ui-design.md`

## Global Constraints
- No new Python dependencies.
- No secrets in logs, error messages, HTML responses, or tests using real values.
- All web pages/APIs remain token-protected when `VINYL_TOKEN` is configured.
- `VINYL_BIND`/`VINYL_PORT` changes require restart; do not rebind the live server.
- `POLL_SECONDS` must be >= 2.0.
- `CLOCK_STYLE` must be one of `basic`, `flip`, `nixie`.
- Keep `TIDBYT_INSTALLATION_ID=wiimnowplaying` as default/pinned behavior; warn if changed, do not silently normalize.

## Review Focus
- Blank secret input: reasonable user expects “keep current value”, not erase token — pinned by Task 1 tests for secret-preserve behavior.
- `.env` contains comments/unknown keys: reasonable user expects they survive a save — pinned by Task 1 comment preservation tests.
- Partial/invalid form submit: reasonable user expects validation errors and no file write — pinned by Task 2 settings API validation tests.
- Token protection: reasonable user expects settings page/API unreachable without the LAN token — pinned by Task 2 auth tests.
- Clock style immediate: reasonable user expects selecting `flip`/`nixie` to update the display without restart — pinned by Task 3 bridge/web wiring tests.

---

### Task 1: Env settings store

**Files:**
- Create: `src/wiim_now_playing/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Consumes: `.env` plain KEY=VALUE format used by `wiim_now_playing.config.load_dotenv`.
- Produces: `EnvSettingsStore(path: Path)`, `read() -> dict[str, str]`, `update(values: dict[str, str]) -> dict[str, str]`; `read()` returns known keys with empty strings for missing values.

- [x] **Step 1: Write failing tests for read and update**

Write tests in `tests/test_settings.py`:
- `read()` returns all known keys from a temp `.env`, empty string for missing keys.
- `update()` changes existing keys in place, appends missing known keys, preserves comments/unknown lines, and leaves file with expected KEY=VALUE lines.
- `update()` with blank secret values (`TIDBYT_API_TOKEN`, `DISCOGS_TOKEN`, `VINYL_TOKEN`) keeps existing secret values.

- [x] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_settings.py -v`
Expected: FAIL with missing `wiim_now_playing.settings` module.

- [x] **Step 3: Implement `EnvSettingsStore`**

In `src/wiim_now_playing/settings.py`, define the known key order matching `.env.example`. Implement atomic write via temp file in the same directory plus `os.replace`. Secret blank values mean “keep existing”. Preserve non-known lines verbatim except update known keys when present.

- [x] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_settings.py -v`
Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/wiim_now_playing/settings.py tests/test_settings.py
git commit -m "feat: add env settings store"
```

---

### Task 2: Settings web page and API

**Files:**
- Modify: `src/wiim_now_playing/web.py`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: `EnvSettingsStore.read()/update()` from Task 1.
- Produces: `VinylWebServer(..., settings_store=None)` optional dependency; `GET /settings` HTML form; `GET /api/settings` JSON; `POST /api/settings` JSON save endpoint. `GET /settings` and both settings APIs require the same token as other routes.

- [x] **Step 1: Write failing tests for settings endpoints**

Add tests in `tests/test_web.py`:
- With token configured, `GET /settings` without token returns 403; `GET /settings?t=secret` returns HTML with all field names and password inputs for secrets.
- `GET /api/settings?t=secret` returns current values but returns secret fields as empty strings plus `*_set` booleans.
- `POST /api/settings?t=secret` with valid values saves, returns JSON `ok: true` and `restart_required: true`.
- `POST /api/settings?t=secret` with invalid `POLL_SECONDS`, invalid `CLOCK_STYLE`, missing device/token, or invalid `VINYL_PORT` returns 400 and does not write.
- When settings store is absent, settings routes return 404 or 503 JSON (choose one and pin test).

- [x] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_web.py -v`
Expected: FAIL because settings routes are missing.

- [x] **Step 3: Implement settings routes**

In `src/wiim_now_playing/web.py`:
- Add `settings_store` constructor argument.
- Add `SETTINGS_HTML` using the same dark mobile CSS style as `INDEX_HTML`, with labeled fields for every known key, grouped WiiM/TidByt, Clock, Discogs/Vinyl; secret fields use `type="password"` and helper text “leave blank to keep current value”.
- Add JS to load `/api/settings`, populate fields, submit JSON to `/api/settings`, and display validation/restart messages.
- Validate all values before `settings_store.update()`.
- Never return raw secret values from `GET /api/settings`; return non-secret values and boolean presence flags.

- [x] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_web.py -v`
Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/wiim_now_playing/web.py tests/test_web.py
git commit -m "feat: add web settings page and api"
```

---

### Task 3: Wire settings into service and apply clock immediately

**Files:**
- Modify: `src/wiim_now_playing/service.py`
- Test: `tests/test_service.py`

**Interfaces:**
- Consumes: `EnvSettingsStore` from Task 1 and `VinylWebServer(..., settings_store=...)` from Task 2.
- Produces: `Bridge.set_clock_style(style: str) -> None` that validates against `CLOCK_STYLES`, updates `self.clock_style`, clears `self._last_image`/`self._last_idle_minute`, and wakes the bridge.

- [x] **Step 1: Write failing tests for immediate clock style**

Add to `tests/test_service.py`:
- `Bridge.set_clock_style("flip")` sets `bridge.clock_style == "flip"` and causes the next `tick()` to push a new frame immediately (use a fake WiiM idle/None and renderer capturing clock style).
- Invalid style is ignored (or raises ValueError — pick one and pin test; recommended ignore for web safety after validation).
- Service wiring test: `VinylWebServer` receives a `settings_store`; when web settings change `CLOCK_STYLE`, bridge clock style updates. Prefer asserting via a small fake `on_clock_style` callback passed into the web server rather than starting a real service.

- [x] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_service.py -v`
Expected: FAIL because `set_clock_style` and wiring are missing.

- [x] **Step 3: Implement bridge clock callback and service wiring**

In `src/wiim_now_playing/service.py`:
- Add `set_clock_style(style: str) -> None` to `Bridge`.
- Pass `settings_store=EnvSettingsStore(env_path)` and `on_clock_style=bridge.set_clock_style` into `VinylWebServer`.
- Start web server whenever `VINYL_PORT` is set; when `DISCOGS_TOKEN` is missing, log a warning that Discogs search/play is disabled but settings remain available.
- Keep `--dry-run` behavior unchanged.

- [x] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_service.py -v`
Expected: PASS.

- [x] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS.

- [x] **Step 6: Commit**

```bash
git add src/wiim_now_playing/service.py tests/test_service.py
git commit -m "feat: apply clock settings immediately"
```

---

### Task 4: Link settings from Now Spinning and update docs

**Files:**
- Modify: `src/wiim_now_playing/web.py`
- Modify: `README.md`
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes: settings routes and bridge clock callback from Tasks 2–3.
- Produces: linked UI entry point; documented settings workflow.

- [x] **Step 1: Write failing test for settings link**

Add assertion to `tests/test_web.py::test_web_search_and_index` that `/` HTML contains `/settings?t=` or a settings link generated with token.

- [x] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_web.py -v`
Expected: FAIL because index has no settings link.

- [x] **Step 3: Add settings link and docs**

Add a small “Settings” link/button in the Now Spinning page that preserves `?t=<token>`. In README, document:
- Open `/?t=<token>` and tap **Settings**.
- Clock style applies immediately.
- Other changes require `sudo systemctl restart wiim-now-playing`.
- Secrets show as blank and leave blank to keep current value.

- [x] **Step 4: Run full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/wiim_now_playing/web.py tests/test_web.py README.md
git commit -m "feat: link settings page and document usage"
```
