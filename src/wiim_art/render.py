from __future__ import annotations

from datetime import datetime
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH, HEIGHT = 64, 32
BG = "#081018"
TEXT = "#E8F0F2"
MUTED = "#7B8C93"
ACCENT = "#FFB347"
COVER = 32
TEXT_X = 34
TEXT_W = WIDTH - TEXT_X - 1


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _fit(text: str, font: ImageFont.ImageFont, width: int) -> str:
    clean = " ".join(str(text or "").split())
    if not clean or font.getlength(clean) <= width:
        return clean
    suffix = ".."
    while clean and font.getlength(clean + suffix) > width:
        clean = clean[:-1]
    return clean.rstrip() + suffix if clean else ""


def _png(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _placeholder_cover() -> Image.Image:
    image = Image.new("RGB", (COVER, COVER), "#10242C")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, COVER - 1, COVER - 1), outline="#1E3A45")
    draw.rectangle((5, 5, 12, 12), fill="#FFB347")
    draw.rectangle((5, 17, 12, 24), fill="#2BD9C3")
    draw.rectangle((16, 9, 26, 11), fill="#7B8C93")
    draw.rectangle((16, 15, 22, 17), fill="#7B8C93")
    draw.rectangle((16, 21, 26, 23), fill="#7B8C93")
    return image


def _cover_image(cover: bytes | None) -> Image.Image:
    if cover:
        try:
            image = Image.open(BytesIO(cover)).convert("RGB")
            return ImageOps.fit(
                image, (COVER, COVER), method=Image.Resampling.LANCZOS
            )
        except (OSError, ValueError):
            pass
    return _placeholder_cover()


def _draw_cover(canvas: Image.Image, cover: bytes | None, paused: bool) -> None:
    image = _cover_image(cover)
    if paused:
        image = Image.blend(image, Image.new("RGB", image.size, BG), 0.5)
    canvas.paste(image, (0, 0))
    if paused:
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((11, 9, 14, 22), fill=TEXT)
        draw.rectangle((18, 9, 21, 22), fill=TEXT)


def _draw_status(
    canvas: Image.Image, track, y: int = 25, *, label: str | None = None
) -> None:
    draw = ImageDraw.Draw(canvas)
    font = _font(6)
    if label:
        draw.text((TEXT_X, y), label, fill=ACCENT, font=font)
        return
    if track.is_live:
        draw.ellipse((TEXT_X, y + 1, TEXT_X + 3, y + 4), fill=ACCENT)
        draw.text((TEXT_X + 5, y), "LIVE", fill=ACCENT, font=font)
        return
    if track.duration > 0:
        ratio = min(1.0, max(0.0, track.position / track.duration))
        draw.rectangle((TEXT_X, y + 2, WIDTH - 1, y + 2), fill="#1E3A45")
        filled = int((WIDTH - 1 - TEXT_X) * ratio)
        if filled:
            draw.rectangle((TEXT_X, y + 2, TEXT_X + filled, y + 2), fill=ACCENT)


def render(
    track, cover: bytes | None, now: datetime | None = None
) -> bytes:
    if track is None:
        return render_idle(now or datetime.now())
    if not (track.title or track.artist or track.album):
        return render_input(track.source or "Unknown")

    canvas = Image.new("RGB", (WIDTH, HEIGHT), BG)
    _draw_cover(canvas, cover, paused=not track.is_playing)

    draw = ImageDraw.Draw(canvas)
    title_font = _font(6)
    detail_font = _font(6)
    draw.text(
        (TEXT_X, 1),
        _fit(track.title, title_font, TEXT_W),
        fill=TEXT,
        font=title_font,
    )
    draw.text(
        (TEXT_X, 9),
        _fit(track.artist, detail_font, TEXT_W),
        fill=MUTED,
        font=detail_font,
    )
    draw.text(
        (TEXT_X, 17),
        _fit(track.album, detail_font, TEXT_W),
        fill=MUTED,
        font=detail_font,
    )
    if track.is_playing:
        _draw_status(canvas, track)
    else:
        _draw_status(canvas, track, label="PAUSED")
    return _png(canvas)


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
    text = _fit(source, source_font, 54)
    width = int(source_font.getlength(text))
    draw.text(((WIDTH - width) // 2, 15), text, fill=TEXT, font=source_font)
    draw.rectangle((0, HEIGHT - 2, WIDTH - 1, HEIGHT - 1), fill=ACCENT)
    return _png(canvas)
