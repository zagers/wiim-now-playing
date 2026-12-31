# Phase A Visual & Display Enhancements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Phase A visual upgrades: dynamic album cover color wash for the text card, recognizable 8×8 source badges (Spotify, Radio, Bluetooth, AirPlay), and a subtle 2px animated ambient audio wave on the art card.

**Architecture:** Add a new `palette.py` module to extract an ultra-dark, high-contrast background wash from cover art. Extend `render.py` to draw custom pixel-art source badges instead of the single corner dot, and render a gentle 4-step ambient wave across the bottom 2 rows of the art card while audio is playing.

**Tech Stack:** Python 3.14, Pillow, `colorsys`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-13-visual-enhancements-phase-a.md`

## Global Constraints

- Images must remain exactly 64×32 lossless WebP, strictly ≤192 KiB.
- Wash background luminance must stay dark (10–15% luminance) so `#E8F0F2` and `#B8C8CC` text always remains crisp and high-contrast.
- Absent or monochrome art must fall back cleanly to `#081018` without crashing.
- Paused tracks must freeze/flatten the audio pulse and dim the badge.
- All existing 42 tests must remain green or be updated to the new visual elements.

## Review Focus

- Color wash calculation must never throw on empty, corrupt, or 1×1 grayscale images.
- The 4-frame pulse on the art card must loop cleanly and not cause noticeable frame size explosion.
- Source badges must be cleanly distinguishable at 8×8 pixels on a real LED matrix.

---

### Task 1: Palette Color Wash Extraction

**Files:**
- Create: `src/wiim_now_playing/palette.py`
- Test: `tests/test_palette.py`

**Interfaces:**
- Produces:
  - `extract_color_wash(cover_bytes: bytes | None) -> tuple[int, int, int]`

- [ ] **Step 1: Write failing tests in `tests/test_palette.py`**

```python
from io import BytesIO
from PIL import Image
from wiim_now_playing.palette import extract_color_wash


def test_extract_color_wash_defaults_on_none():
    assert extract_color_wash(None) == (8, 16, 24)


def test_extract_color_wash_produces_dark_tint_from_vibrant_cover():
    # Solid bright red image (255, 0, 0)
    im = Image.new("RGB", (64, 64), (255, 0, 0))
    buf = BytesIO()
    im.save(buf, format="PNG")
    r, g, b = extract_color_wash(buf.getvalue())
    # Should be dark red (r > g and r > b, but max channel <= 45 for deep dark wash)
    assert r > g and r > b
    assert max(r, g, b) <= 45
```

- [ ] **Step 2: Run test to verify failure**

Run: `.venv/bin/python -m pytest tests/test_palette.py -v`
Expected: FAIL with ModuleNotFoundError.

- [ ] **Step 3: Implement `src/wiim_now_playing/palette.py`**

Downsample image, score colors favoring saturation, and convert dominant hue via `colorsys` to a dark background wash (luminance ~0.12).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_palette.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/palette.py tests/test_palette.py
git commit -m "feat: add cover color wash extractor"
```

---

### Task 2: Source Badges and Ambient Audio Pulse

**Files:**
- Modify: `src/wiim_now_playing/render.py`
- Test: `tests/test_render.py`

**Interfaces:**
- Consumes: `extract_color_wash` from `src/wiim_now_playing/palette.py`.
- Produces:
  - Updated `_render_art_card(track, cover: bytes | None) -> list[Image.Image]` generating multi-frame ambient pulse across rows 30–31 when playing.
  - `draw_source_badge(draw: ImageDraw.Draw, source: str | None, is_live: bool, x: int, y: int)` drawing custom 8×8 icons for Spotify, Radio, Bluetooth, and Network.
  - `_render_text_frames` using `extract_color_wash` as background instead of static `BG`.

- [ ] **Step 1: Write failing tests in `tests/test_render.py`**

Verify that:
- Text frames use the extracted dark wash color as background.
- Playing art card contains multi-frame ambient wave frames.
- Source badge pixels match expected source types (e.g. Spotify green, radio amber).

- [ ] **Step 2: Run test to verify failure**

Run: `.venv/bin/python -m pytest tests/test_render.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement badges, pulse, and wash background in `src/wiim_now_playing/render.py`**

- [ ] **Step 4: Run full test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS (all tests pass).

- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/render.py tests/test_render.py
git commit -m "feat: add source badges, audio pulse, and dynamic album color wash"
```

---

### Task 3: Deploy, Live Verification, and Update Documentation

**Files:**
- Modify: `README.md`
- Deploy: `make deploy`

- [ ] **Step 1: Update README.md with Phase A visual features**
- [ ] **Step 2: Deploy to local launchd runtime via `make deploy`**
- [ ] **Step 3: Verify live push to TidByt and check logs**
- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs: document Phase A visual enhancements"
```
