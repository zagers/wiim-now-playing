from __future__ import annotations

from datetime import datetime
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH, HEIGHT = 64, 32
BG = "#081018"
TEXT = "#E8F0F2"
MUTED = "#7B8C93"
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


def _render_art_card(track, cover: bytes | None) -> Image.Image:
    card = _cover_image(cover)
    if not track.is_playing:
        card = Image.blend(card, Image.new("RGB", card.size, BG), 0.5)
        draw = ImageDraw.Draw(card)
        # centered pause glyph
        draw.rectangle((26, 9, 29, 23), fill=TEXT)
        draw.rectangle((34, 9, 37, 23), fill=TEXT)
    else:
        # 4px corner dot
        dot_color = ACCENT if track.is_live else TEAL
        draw = ImageDraw.Draw(card)
        draw.ellipse((WIDTH - 6, 2, WIDTH - 3, 5), fill=dot_color)
    return card


def _generate_scroll_offsets(text_w: int, max_w: int = WIDTH - 4, base_step: int = 3) -> list[int]:
    start_x = 2
    if text_w <= max_w:
        return [start_x]
    min_x = start_x - (text_w - max_w)
    distance = start_x - min_x
    # Ensure scrolling finishes in at most MAX_SCROLL_FRAMES steps
    step = max(base_step, (distance + MAX_SCROLL_FRAMES - 1) // MAX_SCROLL_FRAMES)
    steps = []
    x = start_x
    while x > min_x:
        x = max(min_x, x - step)
        steps.append(x)
    hold_count = max(4, int(len(steps) * HOLD_RATIO))
    return ([start_x] * hold_count) + steps + ([min_x] * hold_count)


def _render_text_frames(track) -> tuple[list[Image.Image], list[int]]:
    title = str(track.title or "").strip()
    artist = str(track.artist or "").strip()
    album = str(track.album or "").strip()

    title_font = _font(14)
    sub_font = _font(9)

    title_w = int(title_font.getlength(title)) if title else 0
    title_offsets = _generate_scroll_offsets(title_w, WIDTH - 4, base_step=3)

    if not track.is_playing:
        sub_text = "PAUSED"
        sub_color = ACCENT
    else:
        parts = [p for p in (artist, album) if p]
        sub_text = " · ".join(parts) if parts else ""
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
        frame = Image.new("RGB", (WIDTH, HEIGHT), BG)
        draw = ImageDraw.Draw(frame)
        if title:
            draw.text((t_x, 2), title, fill=TEXT, font=title_font)
        if sub_text:
            draw.text((s_x, 19), sub_text, fill=sub_color, font=sub_font)
        frames.append(frame)

    if total_frames <= 1:
        # Static text card - single frame held for target duration
        durations = [TARGET_TEXT_DURATION_MS]
    else:
        # Dynamic duration per frame to hit ~TARGET_TEXT_DURATION_MS total
        frame_dur = max(MIN_FRAME_DURATION_MS, min(MAX_FRAME_DURATION_MS, TARGET_TEXT_DURATION_MS // total_frames))
        durations = [frame_dur] * total_frames

    return frames, durations


def render(track, cover: bytes | None, now: datetime | None = None) -> bytes:
    if track is None:
        return render_idle(now or datetime.now())
    if not (track.title or track.artist or track.album):
        return render_input(track.source or "Unknown")

    art_frame = _render_art_card(track, cover)
    text_frames, text_durations = _render_text_frames(track)

    all_frames = [art_frame] + text_frames
    durations = [ART_DURATION_MS] + text_durations

    return _webp_animated(all_frames, durations)


def render_idle(now: datetime) -> bytes:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, HEIGHT - 2, WIDTH - 1, HEIGHT - 1), fill="#10242C")
    time_text = now.strftime("%H:%M")
    time_font = _font(18)
    width = int(time_font.getlength(time_text))
    draw.text(
        ((WIDTH - width) // 2, 4),
        time_text,
        fill=TEXT,
        font=time_font,
    )
    date_text = now.strftime("%a %d").upper()
    date_font = _font(6)
    width = int(date_font.getlength(date_text))
    draw.text(
        ((WIDTH - width) // 2, 24),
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
