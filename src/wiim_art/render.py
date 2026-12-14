from __future__ import annotations

import math
from datetime import datetime
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .palette import extract_color_wash

WIDTH, HEIGHT = 64, 32
BG = "#081018"
TEXT = "#E8F0F2"
MUTED = "#B8C8CC"
ACCENT = "#FFB347"
TEAL = "#2BD9C3"

ART_DURATION_MS = 5000
TARGET_TEXT_DURATION_MS = 12000
MIN_FRAME_DURATION_MS = 150
MAX_FRAME_DURATION_MS = 300
HOLD_RATIO = 0.25
MAX_SCROLL_FRAMES = 40


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _png(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _webp_animated(frames: list[Image.Image], durations: list[int]) -> bytes:
    if not frames:
        return _png(Image.new("RGB", (WIDTH, HEIGHT), BG))
    if len(frames) == 1:
        buf = BytesIO()
        frames[0].save(buf, format="WEBP")
        return buf.getvalue()

    buf = BytesIO()
    frames[0].save(
        buf,
        format="WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        lossless=True,
        loop=0,
    )
    return buf.getvalue()


def _placeholder_cover() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), "#10242C")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, WIDTH - 1, HEIGHT - 1), outline="#1E3A45")
    # stylized vinyl / musical pattern
    draw.ellipse((WIDTH // 2 - 12, HEIGHT // 2 - 12, WIDTH // 2 + 12, HEIGHT // 2 + 12), outline="#1E3A45", width=2)
    draw.ellipse((WIDTH // 2 - 4, HEIGHT // 2 - 4, WIDTH // 2 + 4, HEIGHT // 2 + 4), fill=ACCENT)
    return image


def _cover_image(cover: bytes | None) -> Image.Image:
    if cover:
        try:
            image = Image.open(BytesIO(cover)).convert("RGB")
            return ImageOps.fit(image, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)
        except (OSError, ValueError):
            pass
    return _placeholder_cover()


def draw_source_badge(draw: ImageDraw.Draw, source: str | None, is_live: bool, x: int = 54, y: int = 2) -> None:
    src = str(source or "").lower()
    if "spotify" in src:
        # Spotify green circle (#1ED760) with sound arcs
        draw.ellipse((x, y, x + 7, y + 7), fill="#1ED760")
        draw.arc((x + 1, y + 1, x + 6, y + 4), 200, 340, fill="#000000", width=1)
        draw.arc((x + 2, y + 2, x + 5, y + 5), 200, 340, fill="#000000", width=1)
        draw.arc((x + 2, y + 3, x + 4, y + 6), 200, 340, fill="#000000", width=1)
    elif "bluetooth" in src:
        # Bluetooth rune in blue (#3399FF)
        blue = "#3399FF"
        draw.line((x + 3, y, x + 3, y + 7), fill=blue)
        draw.line((x + 3, y, x + 6, y + 3), fill=blue)
        draw.line((x + 6, y + 3, x + 1, y + 6), fill=blue)
        draw.line((x + 3, y + 7, x + 6, y + 4), fill=blue)
        draw.line((x + 6, y + 4, x + 1, y + 1), fill=blue)
    elif is_live or "radio" in src:
        # Broadcast tower in amber (#FFB347)
        draw.line((x + 3, y + 3, x + 3, y + 7), fill=ACCENT)
        draw.point((x + 3, y + 2), fill="#FFFFFF")
        draw.arc((x + 1, y, x + 5, y + 4), 210, 330, fill=ACCENT)
        draw.arc((x, y - 1, x + 6, y + 5), 210, 330, fill=ACCENT)
    else:
        # Generic track dot in teal (#2BD9C3)
        draw.ellipse((x + 2, y + 2, x + 5, y + 5), fill=TEAL)


def _render_art_cards(track, cover: bytes | None) -> tuple[list[Image.Image], list[int]]:
    base = _cover_image(cover)
    if not track.is_playing:
        card = Image.blend(base, Image.new("RGB", base.size, BG), 0.5)
        draw = ImageDraw.Draw(card)
        # centered pause glyph
        draw.rectangle((26, 9, 29, 23), fill=TEXT)
        draw.rectangle((34, 9, 37, 23), fill=TEXT)
        return [card], [ART_DURATION_MS]

    # Generate 10-frame ambient audio pulse across bottom 2 rows (y=30..31)
    frames: list[Image.Image] = []
    pulse_dur = ART_DURATION_MS // 10  # 500ms per step for a smoother wave
    durations = [pulse_dur] * 10

    for frame_idx in range(10):
        card = base.copy()
        draw = ImageDraw.Draw(card)
        # Draw source badge
        draw_source_badge(draw, track.source, track.is_live, x=54, y=2)
        # Dark baseline on bottom rows so wave troughs don't let light art bleed through
        draw.rectangle((0, 30, WIDTH - 1, 31), fill="#05080C")
        # Ambient wave
        phase = frame_idx * (2 * math.pi / 10)
        for px in range(WIDTH):
            val = (math.sin(px * 0.25 + phase) + 1) / 2.0  # 0.0 to 1.0
            if val > 0.6:
                draw.point((px, 30), fill=ACCENT)
                draw.point((px, 31), fill="#C08530")
            elif val > 0.2:
                draw.point((px, 31), fill="#805520")
        frames.append(card)

    return frames, durations


def _generate_scroll_offsets(text_w: int, max_w: int = WIDTH - 4, base_step: int = 3) -> list[int]:
    start_x = 2
    if text_w <= max_w:
        return [start_x]
    min_x = start_x - (text_w - max_w)
    distance = start_x - min_x
    step = max(base_step, (distance + MAX_SCROLL_FRAMES - 1) // MAX_SCROLL_FRAMES)
    steps = []
    x = start_x
    while x > min_x:
        x = max(min_x, x - step)
        steps.append(x)
    return [start_x] + steps


def _split_title(title: str, font: ImageFont.ImageFont, max_w: int = WIDTH - 4) -> list[str]:
    words = title.strip().split()
    if not words:
        return [""]
    if font.getlength(title) <= max_w:
        return [title]
    # Try 2 lines
    best_2line: list[str] | None = None
    min_imbalance = 999.0
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        w1 = font.getlength(l1)
        w2 = font.getlength(l2)
        if w1 <= max_w and w2 <= max_w:
            imbalance = abs(w1 - w2)
            if imbalance < min_imbalance:
                min_imbalance = imbalance
                best_2line = [l1, l2]
    if best_2line:
        return best_2line
    # If 2 lines can't fit statically, return single line to scroll
    return [title]


def _render_text_frames(track, bg_color: tuple[int, int, int] = (8, 16, 24)) -> tuple[list[Image.Image], list[int]]:
    title = str(track.title or "").strip()
    artist = str(track.artist or "").strip()
    album = str(track.album or "").strip()

    title_font = _font(10)
    sub_font = _font(8)

    title_lines = _split_title(title, title_font, max_w=WIDTH - 4)
    # If title didn't wrap into static lines, it will scroll
    if len(title_lines) == 1 and title_font.getlength(title_lines[0]) > WIDTH - 4:
        title_offsets = _generate_scroll_offsets(int(title_font.getlength(title)), WIDTH - 4, base_step=3)
        scrolling_title = True
    else:
        title_offsets = [2]
        scrolling_title = False

    if not track.is_playing:
        sub_text = "PAUSED"
        sub_color = ACCENT
    else:
        # Prefer artist + album if fits, else artist alone
        combined = f"{artist} · {album}" if (artist and album) else (artist or album)
        if combined and sub_font.getlength(combined) <= WIDTH - 4:
            sub_text = combined
        else:
            sub_text = artist or album
        sub_color = MUTED

    sub_w = int(sub_font.getlength(sub_text)) if sub_text else 0
    sub_offsets = _generate_scroll_offsets(sub_w, WIDTH - 4, base_step=2)

    total_frames = max(len(title_offsets), len(sub_offsets))
    if total_frames > len(title_offsets):
        title_offsets = title_offsets + [title_offsets[-1]] * (total_frames - len(title_offsets))
    if total_frames > len(sub_offsets):
        sub_offsets = sub_offsets + [sub_offsets[-1]] * (total_frames - len(sub_offsets))

    frames: list[Image.Image] = []
    for t_x, s_x in zip(title_offsets, sub_offsets):
        frame = Image.new("RGB", (WIDTH, HEIGHT), bg_color)
        draw = ImageDraw.Draw(frame)

        if len(title_lines) == 2:
            # 2 title lines at y=0, y=10; subtitle at y=21
            draw.text((2, 0), title_lines[0], fill=TEXT, font=title_font)
            draw.text((2, 10), title_lines[1], fill=TEXT, font=title_font)
            if sub_text:
                draw.text((s_x, 21), sub_text, fill=sub_color, font=sub_font)
        else:
            # 1 title line (static or scrolling) at y=4; subtitle at y=18
            x = t_x if scrolling_title else 2
            if title:
                draw.text((x, 4), title, fill=TEXT, font=title_font)
            if sub_text:
                draw.text((s_x, 18), sub_text, fill=sub_color, font=sub_font)

        frames.append(frame)

    if total_frames <= 1:
        # Static text card - held for full duration with 0 scrolling
        durations = [TARGET_TEXT_DURATION_MS]
    else:
        # Scrolling frames should move at a smooth readable speed (e.g. 180-220ms per step)
        step_dur = 200
        # Determine how many frames are scrolling steps vs static holds
        # The remaining time needed to reach TARGET_TEXT_DURATION_MS is distributed to the initial and final holds
        scroll_steps_count = sum(1 for i in range(1, total_frames) if title_offsets[i] != title_offsets[i - 1] or sub_offsets[i] != sub_offsets[i - 1])
        scrolling_time_ms = scroll_steps_count * step_dur
        remaining_hold_ms = max(1000, TARGET_TEXT_DURATION_MS - scrolling_time_ms)
        start_hold_ms = remaining_hold_ms // 2
        end_hold_ms = remaining_hold_ms - start_hold_ms

        durations = []
        for i in range(total_frames):
            if i == 0:
                durations.append(start_hold_ms)
            elif i == total_frames - 1:
                durations.append(end_hold_ms)
            else:
                durations.append(step_dur)

    return frames, durations


def render(track, cover: bytes | None, now: datetime | None = None) -> bytes:
    if track is None:
        return render_idle(now or datetime.now())
    if not (track.title or track.artist or track.album):
        return render_input(track.source or "Unknown")

    art_frames, art_durations = _render_art_cards(track, cover)
    wash_color = extract_color_wash(cover)
    text_frames, text_durations = _render_text_frames(track, bg_color=wash_color)

    all_frames = art_frames + text_frames
    durations = art_durations + text_durations

    return _webp_animated(all_frames, durations)


def render_idle(now: datetime) -> bytes:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(canvas)
    # 12-hour format without leading zero or AM/PM (e.g. "9:15" or "12:30")
    time_text = now.strftime("%I:%M").lstrip("0") or "12:00"
    time_font = _font(18)
    width = int(time_font.getlength(time_text))
    draw.text(
        ((WIDTH - width) // 2, 2),
        time_text,
        fill=TEXT,
        font=time_font,
    )
    # Clearer date string at 8px (e.g. "SUN DEC 13") with brighter color
    date_text = now.strftime("%a %b %d").upper()
    date_font = _font(8)
    d_width = int(date_font.getlength(date_text))
    draw.text(
        ((WIDTH - d_width) // 2, 21),
        date_text,
        fill=MUTED,
        font=date_font,
    )
    return _png(canvas)


def render_input(source: str) -> bytes:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(canvas)
    label_font = _font(6)
    draw.text((4, 6), "PLAYING VIA", fill=MUTED, font=label_font)
    draw.rectangle((4, 13, 8, 17), outline=ACCENT)
    source_font = _font(9)
    clean = " ".join(str(source or "Unknown").split())
    width = int(source_font.getlength(clean))
    draw.text(((WIDTH - width) // 2, 15), clean, fill=TEXT, font=source_font)
    draw.rectangle((0, HEIGHT - 2, WIDTH - 1, HEIGHT - 1), fill=ACCENT)
    return _png(canvas)
