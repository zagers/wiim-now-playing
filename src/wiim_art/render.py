from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path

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

FONT_CANDIDATES = [
    "/System/Library/Fonts/Geneva.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/LucidaGrande.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _font(size: int) -> ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except Exception:
                continue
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
        frames[0].save(buf, format="WEBP", lossless=True)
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


def _render_art_cards(track, cover: bytes | None) -> tuple[list[Image.Image], list[int]]:
    card = _cover_image(cover)
    if not track.is_playing:
        card = Image.blend(card, Image.new("RGB", card.size, BG), 0.5)
        draw = ImageDraw.Draw(card)
        # centered pause glyph
        draw.rectangle((26, 9, 29, 23), fill=TEXT)
        draw.rectangle((34, 9, 37, 23), fill=TEXT)
    return [card], [ART_DURATION_MS]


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
    sub_font = _font(10)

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


def render(track, cover: bytes | None, now: datetime | None = None, clock_style: str = "basic") -> bytes:
    if track is None:
        return render_idle(now or datetime.now(), clock_style=clock_style)
    if not (track.title or track.artist or track.album):
        return render_input(track.source or "Unknown")

    if track.source == "Listening" and not track.artist:
        art_frames, art_durations = [], []
    else:
        art_frames, art_durations = _render_art_cards(track, cover)
    wash_color = extract_color_wash(cover)
    text_frames, text_durations = _render_text_frames(track, bg_color=wash_color)

    all_frames = art_frames + text_frames
    durations = art_durations + text_durations

    return _webp_animated(all_frames, durations)


def _render_basic_clock(now: datetime) -> bytes:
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
    dx = (WIDTH - d_width) // 2
    dy = 21
    for ox in (0, 1):
        draw.text((dx + ox, dy), date_text, fill=(244, 246, 242), font=date_font)
    return _png(canvas)


def _draw_flip_card(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, text: str, font: ImageFont.ImageFont) -> None:
    top = (52, 56, 62)
    bottom = (24, 27, 31)
    border = (108, 114, 122)
    seam = (3, 4, 6)
    highlight = (140, 146, 154)

    # card frame + two-tone fill to make the flap halves obvious
    draw.rectangle((x, y, x + w - 1, y + h - 1), fill=bottom, outline=border)
    mid = y + h // 2
    draw.rectangle((x + 1, y + 1, x + w - 2, mid - 1), fill=top)
    draw.rectangle((x + 1, mid + 1, x + w - 2, y + h - 2), fill=bottom)
    draw.line((x + 1, y + 1, x + w - 2, y + 1), fill=highlight)
    draw.line((x + 1, y + h - 2, x + w - 2, y + h - 2), fill=(12, 13, 15))

    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = x + (w - tw) // 2 - bbox[0]
    ty = y + (h - th) // 2 - bbox[1] - 1
    # shadow then bright digit
    draw.text((tx + 1, ty + 1), text, fill=(0, 0, 0), font=font)
    draw.text((tx, ty), text, fill=(252, 248, 236), font=font)

    # split seam drawn OVER the digit so the split reads across the room
    draw.line((x + 1, mid, x + w - 2, mid), fill=seam)
    # side notches at the split
    for sx in (x, x + w - 1):
        draw.point((sx, mid), fill=(0, 0, 0))
        draw.point((sx, mid - 1), fill=border)
        draw.point((sx, mid + 1), fill=border)


def _render_flip_clock(now: datetime) -> bytes:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (7, 10, 14))
    draw = ImageDraw.Draw(canvas)

    hour = now.strftime("%I").lstrip("0") or "12"
    minute = now.strftime("%M")
    date_text = now.strftime("%a %b %d").upper()

    # cards
    card_w, card_h = 27, 20
    gap = 4
    total_w = card_w * 2 + gap
    x0 = (WIDTH - total_w) // 2
    y = 1
    font = _font(16)
    _draw_flip_card(draw, x0, y, card_w, card_h, hour, font)
    _draw_flip_card(draw, x0 + card_w + gap, y, card_w, card_h, minute, font)

    # tiny hinge dots between cards
    hinge_x = x0 + card_w + gap // 2
    for hy in (y + 7, y + 12):
        draw.point((hinge_x, hy), fill=(90, 94, 100))

    date_font = _font(8)
    d_width = int(date_font.getlength(date_text))
    dx = (WIDTH - d_width) // 2
    dy = 22
    # faux-bold + brighter for readability across the room
    for ox in (0, 1):
        draw.text((dx + ox, dy), date_text, fill=(244, 246, 242), font=date_font)
    return _png(canvas)


def _draw_nixie_tube(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, digit: str, font: ImageFont.ImageFont) -> None:
    # dark glass tube with warm glow
    glass = (34, 16, 14)
    glass_top = (52, 22, 18)
    border = (150, 72, 56)
    # tube body (leave bottom rows for a visible base/plug)
    draw.rectangle((x, y + 1, x + w - 1, y + h - 3), fill=glass, outline=border)
    draw.rectangle((x + 1, y + 2, x + w - 2, y + h // 2), fill=glass_top)
    # subtle top highlight to define glass edge
    draw.line((x + 2, y + 1, x + w - 3, y + 1), fill=(185, 95, 75))
    # rounded-ish top corners
    draw.point((x, y + 1), fill=(7, 6, 5))
    draw.point((x + w - 1, y + 1), fill=(7, 6, 5))
    draw.point((x, y + h - 3), fill=(7, 6, 5))
    draw.point((x + w - 1, y + h - 3), fill=(7, 6, 5))

    # visible base/plug so tubes read clearly from across the room
    base_top = y + h - 2
    base_bottom = y + h
    draw.rectangle((x + 1, base_top, x + w - 2, base_bottom), fill=(58, 48, 40), outline=(100, 84, 66))
    draw.line((x + 2, base_top, x + w - 3, base_top), fill=(130, 112, 90))
    # two pins
    for px in (x + 3, x + w - 4):
        draw.line((px, base_bottom - 1, px, base_bottom), fill=(190, 170, 140))

    inner_top = y + 2
    inner_bottom = y + h - 4
    inner_h = inner_bottom - inner_top + 1
    cx = x + w / 2
    cy = inner_top + inner_h / 2

    # deep red nixie glow
    glow = (120, 18, 12)
    mid = (235, 55, 28)
    hot = (255, 120, 80)
    for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        draw.text((cx + ox, cy + oy), digit, fill=glow, font=font, anchor="mm")
    draw.text((cx, cy), digit, fill=mid, font=font, anchor="mm")
    # hot core highlight
    draw.text((cx, cy), digit, fill=hot, font=font, anchor="mm")


def _render_nixie_clock(now: datetime) -> bytes:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (10, 8, 7))
    draw = ImageDraw.Draw(canvas)

    # 12-hour with leading zero for nixie display
    hour = now.strftime("%I")  # "01"-"12"
    minute = now.strftime("%M")
    date_text = now.strftime("%a %b %d").upper()
    digits = [hour[0], hour[1], minute[0], minute[1]]

    # layout: 4 tubes + colon gap (wider tubes so digits don't look cramped/left-biased)
    tube_w, tube_h = 13, 21
    gap = 1
    colon_w = 3
    total_w = tube_w * 4 + gap * 3 + colon_w
    x0 = (WIDTH - total_w) // 2
    y = 0
    font = _font(13)

    positions = [
        x0,
        x0 + tube_w + gap,
        x0 + tube_w * 2 + gap * 2 + colon_w,
        x0 + tube_w * 3 + gap * 3 + colon_w,
    ]
    for digit, x in zip(digits, positions):
        _draw_nixie_tube(draw, x, y, tube_w, tube_h, digit, font)

    # colon dots (glowing red)
    cx = x0 + tube_w * 2 + gap + colon_w // 2
    for cy in (y + 7, y + 13):
        draw.rectangle((cx - 1, cy - 1, cx + 1, cy + 1), fill=(120, 18, 12))
        draw.point((cx, cy), fill=(255, 90, 55))

    date_font = _font(8)
    d_width = int(date_font.getlength(date_text))
    dx = (WIDTH - d_width) // 2
    dy = 23
    for ox in (0, 1):
        draw.text((dx + ox, dy), date_text, fill=(244, 236, 228), font=date_font)
    return _png(canvas)


def render_idle(now: datetime, clock_style: str = "basic") -> bytes:
    style = str(clock_style).lower()
    if style == "flip":
        return _render_flip_clock(now)
    if style == "nixie":
        return _render_nixie_clock(now)
    return _render_basic_clock(now)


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
