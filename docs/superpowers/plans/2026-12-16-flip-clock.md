# Flip Clock Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an 80s-style static flip-clock option for the idle/paused-timeout display, selectable via `CLOCK_STYLE`.

**Architecture:** Add `clock_style` config (`basic`/`flip`, default `basic`), thread it through service/bridge into rendering, and render a realistic split-flap card clock with Pillow when `flip` is selected.

**Tech Stack:** Python 3.11+, Pillow, pytest.

**Spec:** `docs/superpowers/specs/2026-12-16-flip-clock-design.md`

## Global Constraints

- Default unchanged: `basic`.
- 12-hour time, no AM/PM, no leading zero for hour.
- 64x32 output; keep under TidByt limits.
- No animation; updates once per minute as before.
- Unknown `CLOCK_STYLE` falls back to `basic`.

## Review Focus

- `flip` and `basic` both render for noon/midnight edge formatting (`12:xx`).
- Config fallback on unknown value.
- Existing render/service behavior unchanged when style not specified.

---

### Task 1: Config + style plumbing

**Files:**
- Modify: `src/wiim_now_playing/config.py`
- Modify: `src/wiim_now_playing/service.py`
- Modify: `.env.example`
- Test: `tests/test_config.py`

- [ ] Add `clock_style` to Config (default `basic`, normalized, unknown -> `basic`).
- [ ] Add failing config tests for default, explicit flip, unknown fallback.
- [ ] Pass `clock_style` into Bridge/renderer and expose in main/dry-run path.
- [ ] Run targeted tests.

### Task 2: Flip clock renderer

**Files:**
- Modify: `src/wiim_now_playing/render.py`
- Test: `tests/test_render.py`

- [ ] Add failing tests: `render_idle` accepts clock_style, flip differs from basic, flip is 64x32 PNG.
- [ ] Implement `_render_flip_clock(now)` with split-flap cards (dark plates, seam line, warm digits, date).
- [ ] Dispatch in `render_idle(now, clock_style="basic")` and thread `clock_style` through `render(...)`.
- [ ] Run render tests.

### Task 3: Docs + full verification

**Files:**
- Modify: `README.md`

- [ ] Document `CLOCK_STYLE=basic|flip` in README and .env example.
- [ ] Run `.venv/bin/python -m pytest -q`.
- [ ] Commit when requested/appropriate.
