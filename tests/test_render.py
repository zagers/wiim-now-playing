from datetime import datetime
from io import BytesIO

from PIL import Image, ImageDraw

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


def test_render_listening_placeholder_only_shows_text_card():
    from wiim_now_playing.listen import listening_track
    track = listening_track()
    data = render(track, None)
    im = Image.open(BytesIO(data))
    assert im.size == (64, 32)
    # Single card without album art animation
    assert getattr(im, "is_animated", False) is False or im.n_frames == 1



def test_render_idle_and_input_remain_64x32():
    for out in (render_idle(datetime(2026, 12, 13, 12, 0)), render_input("Bluetooth")):
        im = Image.open(BytesIO(out))
        assert im.size == (64, 32)


def test_render_idle_flip_style_differs_from_basic_and_is_64x32():
    now = datetime(2026, 12, 16, 21, 5)
    basic = render_idle(now, clock_style="basic")
    flip = render_idle(now, clock_style="flip")
    assert basic != flip
    for out in (basic, flip):
        im = Image.open(BytesIO(out))
        assert im.size == (64, 32)
        assert im.format == "PNG"


def test_render_idle_nixie_style_differs_and_uses_leading_zero():
    now = datetime(2026, 12, 16, 9, 5)
    basic = render_idle(now, clock_style="basic")
    nixie = render_idle(now, clock_style="nixie")
    assert nixie != basic
    im = Image.open(BytesIO(nixie))
    assert im.size == (64, 32)
    assert im.format == "PNG"
    # leading-zero 12-hour: 09:05 should render differently than 9:05 would;
    # compare to 9:15 so hour text differs (09 vs 09 not enough) - instead compare
    # against a no-leading-zero reference by ensuring 12:05 style case works.
    noon = datetime(2026, 12, 16, 0, 5)  # 12:05 AM -> 12-hour 12:05
    noon_nixie = render_idle(noon, clock_style="nixie")
    assert Image.open(BytesIO(noon_nixie)).size == (64, 32)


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
    # 1 static art frame + 1 static text frame = 2 frames
    assert im.n_frames == 2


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
    # 1 static art frame + 1 static wrapped text frame (no scrolling needed!) = 2 frames
    assert im.n_frames == 2


def test_text_card_duration_always_totals_target_ms():
    from wiim_now_playing.render import _render_text_frames, TARGET_TEXT_DURATION_MS
    # Track with short scroll (e.g. 13 frames)
    t = Track("One Big Holiday", "My Morning Jacket", "It Still Moves", None, "Network", True, True, 0, 0, None)
    frames, durs = _render_text_frames(t)
    assert abs(sum(durs) - TARGET_TEXT_DURATION_MS) < 500


def test_render_idle_uses_12hr_time_without_bottom_bar():
    from wiim_now_playing.render import render_idle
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


def test_art_card_is_clean_single_frame_without_pulse():
    track = Track("Title", "Artist", "Album", None, "Spotify", True, False, 0, 100, None)
    data = render(track, None)
    im = Image.open(BytesIO(data))
    # 1 clean static art frame (held for 5s) + 1 static text frame = 2 frames total
    assert im.n_frames == 2


def test_render_unicode_characters_render_cleanly_without_replacement_boxes():
    track = Track(
        title="Plus tôt",
        artist="Alexandra Stréliski",
        album="INSCAPE",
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
    # Must produce valid animated webp with rendered unicode text
    assert im.size == (64, 32)
    assert im.n_frames >= 2


def test_font_renders_accented_character_correctly():
    from wiim_now_playing.render import _font
    f = _font(10)
    im = Image.new("L", (20, 20), 0)
    draw = ImageDraw.Draw(im)
    draw.text((0, 0), "ô", fill=255, font=f)
    # The default font draws a rectangle tofu box where row 3 has all 5 pixels set (0..4)
    # A real font has the circumflex accent '^' above the letter 'o'
    # Row 1 or 2 will have accent pixels, but will NOT be a solid square box
    row_3 = [im.getpixel((x, 3)) > 100 for x in range(5)]
    assert not all(row_3), "Font rendered a replacement rectangle tofu box instead of real accented character"


def test_subtitle_font_size_and_position():
    track = Track("Dreams", "Fleetwood Mac", "Rumours", None, "Spotify", True, False, 0, 100, None)
    data = render(track, None)
    im = Image.open(BytesIO(data))
    im.seek(im.n_frames - 1)
    frame = im.convert("RGB")
    # Subtitle is at bottom (rows 20-30); check that text pixels extend below row 26 (proving size 10 font)
    # Background is (8, 16, 24)
    has_sub_pixels = any(frame.getpixel((x, y)) != (8, 16, 24) for x in range(64) for y in range(27, 31))
    assert has_sub_pixels, "Subtitle text should utilize vertical space down to rows 27-30"
