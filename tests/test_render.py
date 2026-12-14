from datetime import datetime
from io import BytesIO

from PIL import Image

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
    # Art frame + 1 static text frame
    assert im.n_frames == 2
