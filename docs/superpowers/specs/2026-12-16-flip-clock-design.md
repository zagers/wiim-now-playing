# Flip Clock (Idle Display) Design

Date: 2026-12-16
Status: Approved (user approved in chat)

## Intent

Make the idle/paused-timeout clock feel like an 80s flip clock, while keeping the current simple digital clock available as an option.

## Goals

- Add a realistic static flip-clock look for the 64×32 idle clock (shown when idle, or when paused > 60s).
- Allow switching between `basic` (current) and `flip` clock styles via config.
- Keep the display readable across the room and consistent with existing clock behavior.

## Non-goals

- No animated flip motion (static render only; display updates once per minute).
- No changes to now-playing art/text cards, pause card, or push cadence.
- No new external font/image assets.

## Constraints

- 64×32 1-bit-friendly rendering, lossless PNG/WebP output, well under TidByt size limits.
- 12-hour time, no AM/PM, no leading zero for hour (`9:45`, `12:05`).
- Date remains visible below the clock (`WED DEC 16` style), muted.
- Default behavior unchanged (`basic`).

## Approach

- Add `CLOCK_STYLE` config (`basic` | `flip`, default `basic`, unknown falls back to `basic`).
- Keep `render_idle(now)` as the entry point; dispatch to basic or flip renderer based on style.
- Implement flip renderer with pure Pillow drawing: two card plates (hour, minute) with dark body, subtle top/bottom shading, warm off-white digits, and a horizontal split seam/gap line across each card to mimic a split-flap. Small gap between hour/minute cards (no colon).
- Pass configured clock style from `Bridge`/service into rendering.

Alternatives considered: (1) actual flip animation on minute change — cooler but requires non-looping animation semantics/timing changes; rejected for now. (2) bitmap/font asset — less flexible and adds asset management; rejected.

## Implementation Notes

- Files: `src/wiim_now_playing/config.py`, `src/wiim_now_playing/render.py`, `src/wiim_now_playing/service.py`, `README.md`, `.env.example`, tests (`tests/test_render.py`, `tests/test_config.py` / service as needed).
- Add tests that assert `flip` produces a 64×32 image and differs from `basic` for the same time; keep existing basic clock behavior.
- Verify with ` .venv/bin/python -m pytest -q` locally. Do not deploy to Pi unless requested.
