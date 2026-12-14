# Now-playing layout: animated art/text cards

Date: 2026-12-13
Status: approved by the user ("go with A with status removed")

## Intent

The first version put a 32×32 cover on the left and three ~6px text lines on
the right of a 64×32 TidByt. At arm's length it was unreadable, and the
display is viewed from across the room. The layout must maximize legibility
on fixed 64×32 hardware.

## Goals

- Album art large enough to recognize at a distance.
- Title readable across a room; artist and album readable when they fit.
- Paused, idle, and non-network input states still obvious.
- One push per state change; the device animates locally.

## Non-goals

- Showing art and text simultaneously.
- A progress bar or elapsed time.
- A textual `LIVE` badge.
- Multiple installations or device-side app code.

## Constraints

- Display is 64×32; static layouts cannot show art plus three legible lines.
- TidByt push API accepts 64×32 PNG/WebP/GIF, animation supported, ≤192 KiB.
- Local Pillow (in the venv) can write animated WebP.
- Existing service behavior (debounce, cover retries, backoff, idle clock)
  stays.

## Approaches considered

1. **Animated flip (chosen).** Full-bleed art card alternating with a
   full-width text card. Art doubles in size; text gets 14px/9px and scrolls
   when too wide.
2. **Art always + one bottom ticker.** Keeps art visible but leaves one 8px
   row for title, artist, and album; still unreadable across a room.
3. **Static side-by-side, simplified.** Slightly larger text and no album;
   essentially the current failing layout.

## Decided design

- Renderer produces animated WebP frames:
  - **Art card (~5s):** cover cover-cropped to 64×32. Placeholder tile when no
    art. Paused: 50% dim plus a large pause glyph. A 4px corner dot carries
    state: amber for live radio, teal for a normal track, none when paused.
  - **Info card (~8s):** title at 14px, scrolling horizontally only when it
    does not fit; second line at 9px with `Artist · Album`, scrolling when
    needed; when paused, the second line reads `PAUSED`.
  - **Idle:** static full-screen clock in an 18–20px font plus weekday/date,
    regenerated when the minute changes (unchanged behavior).
  - **Input:** full-screen `PLAYING VIA <source>` (unchanged).
- Text scrolls with a short hold at the start and end; frame duration is
  chosen so one full pass finishes in about 6–8 seconds.
- The service pushes the animation once per state change. Remove the 30s
  progress refresh and `is_live`/progress drawing from the tile (the dot
  still uses `is_live`).
- `TidbytClient.push_png` is renamed or generalized to accept arbitrary image
  bytes (WebP), keeping the same payload shape.
- Tests cover: 64×32 WebP with >1 frame for a playing track; art/info frame
  content differences; scrolling only for long strings; paused dim/glyph and
  `PAUSED`; idle clock; input tile; service no longer repushes a playing
  track every 30s.

## Left to the builder

- Exact scroll speed, hold times, and frame count.
- Exact palette shades for the state dot.
- Whether to keep the old static PNG renderer behind a helper or replace it
  outright.
