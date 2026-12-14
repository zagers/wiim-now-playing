from datetime import datetime
from io import BytesIO

from PIL import Image

from wiim_art.render import render, render_idle, render_input
from wiim_art.wiim import Track


def test_render_is_64x32_png():
    track = Track(
        title="Looking Back",
        artist="Lord Huron",
        album="Another Glory",
        art_url=None,
        source="RadioParadise",
        is_playing=True,
        is_live=True,
        position=35,
        duration=0,
        track_id=None,
    )
    out = render(track, None)
    im = Image.open(BytesIO(out))
    assert im.size == (64, 32) and im.format == "PNG"


def test_idle_and_input_variants_render():
    for out in (render_idle(datetime(2026, 12, 13, 18, 35)), render_input("Bluetooth")):
        assert Image.open(BytesIO(out)).size == (64, 32)
