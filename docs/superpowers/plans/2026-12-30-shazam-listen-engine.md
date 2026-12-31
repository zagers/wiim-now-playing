# Shazam (shazamlite) Listen Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Switch the Listen mode recognition engine to `shazamlite` so turntable acoustic recognition is 100% free forever without requiring any API keys or subscriptions.

**Architecture:** `arecord` captures 10 seconds of audio via `Popen` with non-blocking stop polling, writes to a temporary WAV file, passes it to `shazamlite.Shazam().recognize()`, extracts the matched track title, artist, and cover art URL, and removes the temporary file. `AUDD_API_KEY` is removed from configuration and UI since Shazam needs zero credentials.

**Tech Stack:** Python 3.11+, `shazamlite>=0.1.0`, standard library (`subprocess`, `tempfile`, `threading`), pytest.

**Spec:** [docs/superpowers/specs/2026-12-30-shazam-listen-engine-design.md](docs/superpowers/specs/2026-12-30-shazam-listen-engine-design.md)

## Global Constraints

- No API keys or accounts required for Listen mode.
- Temporary WAV files must be deleted in all execution paths (match, no match, exception, cancellation).
- `VINYL_TOKEN` is required whenever `LISTEN_ENABLED=1`.
- Clean error reporting: log sanitized warnings on failure without leaking local paths.

## Review Focus

- `shazamlite.Shazam().recognize()` returning `None` (unrecognized audio) leaves state in listening/matched mode without crashing.
- `recognize_once()` aborts immediately if `should_stop()` becomes true without calling Shazam.
- Missing cover art in Shazam match falls back cleanly to `art_url=None`.
- `pyproject.toml` lists `shazamlite>=0.1.0` in `dependencies`.
- Web UI `/settings` and `.env` stores no longer reference `AUDD_API_KEY`.

---

### Task 1: Configuration, Settings & Dependency Update

**Files:**
- Modify: `pyproject.toml`
- Modify: `src/wiim_now_playing/config.py`
- Modify: `src/wiim_now_playing/settings.py`
- Modify: `.env.example`
- Test: `tests/test_config.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Removes: `Config.audd_api_key`, `AUDD_API_KEY` from `KNOWN_KEYS` and `SECRET_KEYS`.
- Adds: `"shazamlite>=0.1.0"` to `pyproject.toml` dependencies.

- [ ] **Step 1: Write failing tests in `tests/test_config.py` and `tests/test_settings.py`**
- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Update `pyproject.toml`, `config.py`, `settings.py`, and `.env.example`**
- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git add pyproject.toml src/wiim_now_playing/config.py src/wiim_now_playing/settings.py .env.example tests/test_config.py tests/test_settings.py
git commit -m "feat(config): remove API key requirements for listen mode and add shazamlite dependency"
```

---

### Task 2: Implement Shazam Recognition Engine in `src/wiim_now_playing/listen.py`

**Files:**
- Modify: `src/wiim_now_playing/listen.py`
- Test: `tests/test_listen.py`

**Interfaces:**
- Produces: `recognize_once(config: ListenConfig, should_stop: Callable[[], bool] | None = None) -> Track | None`
- Updates: `ListenConfig` without `api_key`.

- [ ] **Step 1: Write failing tests in `tests/test_listen.py`**
- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Implement Shazam recognition using `shazamlite` in `src/wiim_now_playing/listen.py`**
- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/listen.py tests/test_listen.py
git commit -m "feat(listen): integrate shazamlite for keyless acoustic song recognition"
```

---

### Task 3: Service, Web UI & Documentation Updates

**Files:**
- Modify: `src/wiim_now_playing/service.py`
- Modify: `src/wiim_now_playing/web.py`
- Modify: `README.md`
- Test: `tests/test_service.py`
- Test: `tests/test_web.py`

- [ ] **Step 1: Write failing tests in `tests/test_web.py` and `tests/test_service.py`**
- [ ] **Step 2: Run tests to verify they fail**
- [ ] **Step 3: Update `service.py`, `web.py`, and `README.md`**
- [ ] **Step 4: Run tests to verify they pass**
- [ ] **Step 5: Run full local test suite**
- [ ] **Step 6: Commit**

```bash
git add src/wiim_now_playing/service.py src/wiim_now_playing/web.py README.md tests/test_service.py tests/test_web.py
git commit -m "feat(web,docs): update service, web UI, and documentation for keyless Shazam listen mode"
```
