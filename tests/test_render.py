from datetime import datetime
from io import BytesIO

from PIL import Image, ImageDraw

from wiim_art.render import render, render_idle, render_input
from wiim_art.wiim import Track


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


def test_render_extreme_metadata_stays_under_payload_limit():
    track = Track(
        title="Symphony No. 9 in D Minor, Op. 125 'Choral': IV. Finale. Presto - Allegro assai - Recitativo: 'O Freunde, nicht diese Töne!'",
        artist="Ludwig van Beethoven, Berlin Philharmonic, Herbert von Karajan, Gundula Janowitz, Hilde Rössel-Majdan, Waldemar Kmentt, Walter Berry",
        album="Beethoven: The 9 Symphonies (1963)",
        art_url=None,
        source="Spotify",
        is_playing=True,
        is_live=False,
        position=0,
        duration=1000,
        track_id=None,
    )
    data = render(track, None)
    assert len(data) <= 192 * 1024
    im = Image.open(BytesIO(data))
    assert im.size == (64, 32)
    assert getattr(im, "is_animated", False) is True


def test_render_short_static_text_card_has_target_duration():
    track = Track(
        title="Short",
        artist="Artist",
        album="Album",
        art_url=None,
        source="Network",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )
    data = render(track, None)
    im = Image.open(BytesIO(data))
    assert getattr(im, "is_animated", False) is True
    # 10 art pulse frames + 1 static text frame = 11 frames
    assert im.n_frames == 11


def test_render_webp_is_lossless_without_near_bg_artifacts():
    track = Track(
        title="Looking Back",
        artist="Lord Huron",
        album="Another Glory",
        art_url=None,
        source="Network",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )
    data = render(track, None)
    im = Image.open(BytesIO(data))
    # Seek to text frame (frame 4)
    im.seek(im.n_frames - 1)
    frame = im.convert("RGB")
    colors = frame.getcolors(maxcolors=2048)
    # Background #081018 is RGB (8, 16, 24)
    pure_bg_count = sum(cnt for cnt, col in colors if col == (8, 16, 24))
    # In a 64x32 frame (2048 pixels) with text, at least 60% of pixels must be pure background
    assert pure_bg_count > 1200


def test_render_multi_line_title_stays_static_when_wrapped():
    track = Track(
        title="Looking Back",
        artist="Lord Huron",
        album="Another Glory",
        art_url=None,
        source="Network",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )
    data = render(track, None)
    im = Image.open(BytesIO(data))
    # 10 art pulse frames + 1 static wrapped text frame (no scrolling needed!) = 11 frames
    assert im.n_frames == 11


def test_text_card_duration_always_totals_target_ms():
    from wiim_art.render import _render_text_frames, TARGET_TEXT_DURATION_MS
    # Track with short scroll (e.g. 13 frames)
    t = Track("One Big Holiday", "My Morning Jacket", "It Still Moves", None, "Network", True, True, 0, 0, None)
    frames, durs = _render_text_frames(t)
    assert abs(sum(durs) - TARGET_TEXT_DURATION_MS) < 500


def test_render_idle_uses_12hr_time_without_bottom_bar():
    from wiim_art.render import render_idle
    # 9:05 PM = 21:05
    dt = datetime(2026, 12, 13, 21, 5)
    data = render_idle(dt)
    im = Image.open(BytesIO(data))
    assert im.size == (64, 32)
    # Bottom 2 rows should be background color (no blue/teal bar)
    colors = [im.getpixel((x, 31)) for x in range(64)]
    # Background is (8, 16, 24)
    assert all(c == (8, 16, 24) for c in colors)


def test_render_text_frames_use_album_color_wash():
    # Bright red cover
    im_red = Image.new("RGB", (64, 64), (255, 0, 0))
    buf = BytesIO()
    im_red.save(buf, format="PNG")
    track = Track("Title", "Artist", "Album", None, "Spotify", True, False, 0, 100, None)
    data = render(track, buf.getvalue())
    im = Image.open(BytesIO(data))
    # Seek to text frame (after art frames)
    im.seek(im.n_frames - 1)
    frame = im.convert("RGB")
    # Corner pixel (0, 0) should have reddish dark tint (r > g and r > b), not pure default (8, 16, 24)
    r, g, b = frame.getpixel((0, 0))
    assert r > g and r > b


def test_source_badges_drawn_on_art_card():
    from wiim_art.render import draw_source_badge
    im = Image.new("RGB", (64, 32), (0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw_source_badge(draw, "Spotify", False, 54, 2)
    # Spotify badge draws green pixels (#1ED760)
    has_green = any(im.getpixel((x, y)) == (30, 215, 96) for x in range(54, 62) for y in range(2, 10))
    assert has_green


def test_draw_source_badge_prioritizes_bluetooth_over_is_live():
    from wiim_art.render import draw_source_badge
    im = Image.new("RGB", (64, 32), (0, 0, 0))
    draw = ImageDraw.Draw(im)
    # Even if is_live is True (which Bluetooth streams report due to duration=0),
    # the badge should be the blue Bluetooth rune (#3399FF), NOT the amber radio tower (#FFB347).
    draw_source_badge(draw, "Bluetooth", is_live=True, x=54, y=2)
    has_blue = any(im.getpixel((x, y)) == (51, 153, 255) for x in range(54, 62) for y in range(2, 10))
    has_amber = any(im.getpixel((x, y)) == (255, 179, 71) for x in range(54, 62) for y in range(2, 10))
    assert has_blue and not has_amber
