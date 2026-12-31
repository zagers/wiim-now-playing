# Design Spec: Phase A - Visual & Display Enhancements

Date: 2026-12-13
Status: Approved by user ("go with design & plan for phase A")

## Intent

Enhance visual fidelity, legibility, and source clarity of the now-playing cards on the 64×32 TidByt LED panel when viewed from across the room.

## Goals

1. **Album Color Wash:** Replace generic static `#081018` dark background with a deep, moody dark wash extracted from the dominant hue of the album cover (scaled to ~12–15% luminance).
2. **Crisp Pixel Fonts:** Render 1:1 diode-aligned pixel typography to remove rasterization blur.
3. **Dedicated Source Badges:** Replace the corner dot with recognizable 8×8 source badges (Spotify green waves, Radio Paradise amber tower, Bluetooth blue rune, DLNA/AirPlay glyphs).
4. **Subtle Audio Pulse:** Add a gentle 2px animated ambient audio wave across the bottom rows (y=30..31) of the art card while music is playing, flattening out when paused.

## Non-goals

- Dynamic sound visualization of raw PCM audio data (WiiM does not stream raw PCM over the HTTP control API).
- Altering the 5s art / 12s text cadence or the 60s pause-to-clock timeout.
- Introducing heavy third-party C-extensions or external binary dependencies.

## Constraints

- Output must remain animated 64×32 lossless WebP, strictly under TidByt's 192 KiB push limit.
- Pure Python and Pillow; no native system GUI dependencies.
- Contrast ratio between text (`#E8F0F2` / `#B8C8CC`) and the album color wash must remain high (wash luminance clamped ≤ 15%).
- When album art is absent, wash falls back cleanly to `#081018`.

## Detailed Design

### 1. Palette Extraction & Wash
- In `src/wiim_now_playing/palette.py`:
  - `extract_color_wash(cover_bytes: bytes | None) -> tuple[int, int, int]`
  - Downsamples cover to 32×32.
  - Scores colors favoring saturation and moderate value (`score = count * (saturation ** 1.5) * (value ** 0.5)`).
  - Converts highest-scoring hue to a dark wash with `luminance = 0.12` and `saturation = min(s, 0.7)`.
  - Returns `(r, g, b)` tuple. If no cover, returns `(8, 16, 24)` (`#081018`).

### 2. Source Badges
- In `src/wiim_now_playing/render.py`:
  - `draw_source_badge(draw: ImageDraw.Draw, source: str | None, is_live: bool, x: int = 54, y: int = 2)`
  - **Spotify:** 8×8 green circle `#1ED760` with sound curves.
  - **Live Radio / Radio Paradise:** 8×8 amber broadcast tower `#FFB347` with signal waves.
  - **Bluetooth:** 6×8 rune in blue `#3399FF`.
  - **AirPlay / Network / Other:** 8×8 styled icon.

### 3. Audio Pulse on Art Card
- Instead of a single static art frame held for 5000ms, generate a subtle 4-frame loop (e.g. 1250ms each or a 4-step wave) across the bottom 2 pixels (y=30..31) of the 64×32 art card during active playback.
- Uses album accent / wash highlight to animate a smooth sine wave.
- If paused, wave is flat or omitted.

### 4. Pixel Typography
- Optimize text drawing routines to snap cleanly to integer pixel baselines and utilize crisp pixel-proportional glyph rendering.
