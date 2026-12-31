# Animated Flipping Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign the now-playing renderer to emit an animated WebP alternating between a full-bleed 64×32 album art card and a full-width text card with a large scrolling title and subtitle, dropping the static layout, the progress bar, and the 30-second progress re-push.

**Architecture:** A new renderer module produces multi-frame animated WebP images using Pillow (`save(..., format="WEBP", save_all=True)`). The art card scales to 64×32 with a corner state dot; the info card renders the title at ~14px (scrolling if wider than 64px) and a combined artist/album line at ~9px (or `PAUSED`). The service is simplified to push only on track changes, idle minute transitions, and pause/resume — dropping the 30-second progress refresh timer.

**Tech Stack:** Python 3.14, Pillow (animated WebP writer), `requests`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-13-now-playing-layout-design.md`

## Global Constraints

- Images must remain exactly 64×32, format WebP, ≤192 KiB.
- One animated WebP pushed per track change / state transition; the device loops it locally.
- Keep idle clock (static 64×32, minute updates) and input tile (`PLAYING VIA <source>`).
- Drop `LIVE` text, drop progress bar, drop the 30s progress refresh loop.
- Corner state dot on art card: amber for live radio, teal for tracks, none when paused.
- Paused art: 50% dimmed with centered pause glyph.
- Paused text: subtitle line reads `PAUSED` instead of artist/album.
- All 34 existing tests must remain green or be updated to the new animated interface.

## Review Focus

- Animated WebP frame count and byte size must stay well within TidByt's 192 KiB limit (target: <25 KiB for ~10-20 frames).
- Short titles (≤64px) must stay static on the text card; long titles must scroll smoothly with a hold on the first and last positions.
- Empty/None album art must fall back to a full-bleed 64×32 placeholder tile rather than crashing or emitting a 32×32 canvas.
- Dropping the progress timer must not break track change detection, pause/resume detection, or the cover retry mechanism.
- The `push_image` client method must work seamlessly with WebP payloads (base64-encoded).

---

### Task 1: Animated WebP Renderer

**Files:**
- Modify: `src/wiim_now_playing/render.py`
- Modify: `tests/test_render.py`

**Interfaces:**
- Produces:
  - `render(track: Track | None, cover: bytes | None, now: datetime | None = None) -> bytes` returning animated WebP bytes (or static PNG/WebP for idle/input), exactly 64×32.
  - `render_idle(now: datetime) -> bytes`
  - `render_input(source: str) -> bytes`

- [ ] **Step 1: Write the failing tests for the animated layout**

```python
from io import BytesIO
from PIL import Image
from wiim_now_playing.render import render, render_idle, render_input
from wiim_now_playing.wiim import Track


def test_render_playing_track_emits_animated_webp():
    track = Track(
        title="Very Long Song Title That Will Definitely Need Scrolling Across The Screen",
        artist="Artist Name",
        album="Album Name",
        art_url=None,
        source="Network",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )
    data = render(track, None)
    assert len(data) <= 192 * 1024
    im = Image.open(BytesIO(data))
    assert im.size == (64, 32)
    assert im.format == "WEBP"
    assert getattr(im, "is_animated", False) is True
    assert im.n_frames >= 2


def test_render_paused_track_has_paused_subtitle():
    track = Track(
        title="Song",
        artist="Artist",
        album="Album",
        art_url=None,
        source="Spotify",
        is_playing=False,
        is_live=False,
        position=10,
        duration=200,
        track_id=None,
    )
    data = render(track, None)
    im = Image.open(BytesIO(data))
    assert im.size == (64, 32)
    assert im.format == "WEBP"
    assert getattr(im, "is_animated", False) is True


def test_render_idle_and_input_remain_64x32():
    for out in (render_idle(datetime(2026, 12, 13, 12, 0)), render_input("Bluetooth")):
        im = Image.open(BytesIO(out))
        assert im.size == (64, 32)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_render.py -v`
Expected: FAIL (emits static PNG, not animated WebP).

- [ ] **Step 3: Implement animated WebP generation in `src/wiim_now_playing/render.py`**

- Art frame (64×32): cover cover-cropped with `ImageOps.fit` to 64×32. State dot in top-right or bottom-right corner: 4×4 amber (`#FFB347`) for live, teal (`#2BD9C3`) for non-live. Paused: dim 50% with `#081018`, draw 2 white pause bars in center, omit state dot.
- Text frames (64×32):
  - Line 1 (y=2): Title in font size 14. If title length > 60px, scroll by stepping x from 2 down to `62 - text_width` in 2-3px increments, with 3-frame hold at start and end. If fits, static 1 frame.
  - Line 2 (y=18): `Artist · Album` in font size 9 (or `PAUSED` in accent if not playing). If wider than 60px, scroll similarly.
- Combine art card (held for ~5000ms duration) and text scroll frames (each ~150-250ms duration) into an animated WebP using Pillow `image.save(buf, format="WEBP", save_all=True, append_images=..., duration=..., loop=0)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_render.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/render.py tests/test_render.py
git commit -m "feat: render animated full-bleed art and scrolling text cards"
```

---

### Task 2: Update TidByt Push Client & Service State Machine

**Files:**
- Modify: `src/wiim_now_playing/tidbyt.py`
- Modify: `src/wiim_now_playing/service.py`
- Modify: `tests/test_tidbyt.py`
- Modify: `tests/test_service.py`

**Interfaces:**
- `TidbytClient`: add alias `push_image(image_bytes: bytes, background: bool = True)` (or keep `push_png` as alias for backward compatibility).
- `Bridge`: remove `PROGRESS_REFRESH_SECONDS` and progress re-push logic; only push when track key changes, cover missing retry is due, or idle minute transitions.

- [ ] **Step 1: Write failing tests in `tests/test_service.py` and `tests/test_tidbyt.py`**

- In `test_service.py`: replace progress bar tests with tests verifying that track position updates do NOT trigger a repush (since the animation loops locally on the device).
- In `test_tidbyt.py`: verify `push_image` sends base64 WebP payload.

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv/bin/python -m pytest tests/test_service.py tests/test_tidbyt.py -v`
Expected: FAIL.

- [ ] **Step 3: Update `service.py` and `tidbyt.py`**

- Remove `PROGRESS_REFRESH_SECONDS` and `_last_progress_at` from `Bridge`.
- Ensure `tick()` only pushes when:
  1. Idle clock minute changes.
  2. Track changes (`title`, `artist`, `album`, `is_playing`, `is_live`, or `art_url`).
  3. Cover retry is due.
- Update `TidbytClient` method signature/docstring to `push_image` and preserve `push_png` as an alias.

- [ ] **Step 4: Run full test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/service.py src/wiim_now_playing/tidbyt.py tests/test_service.py tests/test_tidbyt.py
git commit -m "refactor: simplify bridge service to push on state changes without progress timer"
```

---

### Task 3: Deploy and Live Hardware Verification

**Files:**
- Modify: `README.md`
- Touch/Deploy: `make deploy`

- [ ] **Step 1: Update README.md with the new card behavior**

Update descriptions of display behavior:
- Alternates between full-bleed 64×32 cover art and full-width scrolling text.
- Dot color cues: amber for live, teal for tracks.
- Paused behavior: dimmed cover + pause glyph / `PAUSED` subtitle.
- Pushes once per track change as an animated WebP.

- [ ] **Step 2: Run preview and verify live output**

Run: `.venv/bin/wiim-now-playing --dry-run --preview preview.webp`
Verify that `preview.webp` is generated and animated.

- [ ] **Step 3: Re-deploy launchd agent**

Run: `make deploy`
Inspect logs with `tail -n 20 ~/Library/Logs/wiim-now-playing.log`.
Verify the agent starts up and successfully pushes an animated frame to the TidByt device.

- [ ] **Step 4: Commit and finalize**

```bash
git add README.md
git commit -m "docs: document animated flip layout in README"
```
