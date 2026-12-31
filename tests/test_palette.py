from io import BytesIO

from PIL import Image

from wiim_now_playing.palette import extract_color_wash


def test_extract_color_wash_defaults_on_none():
    assert extract_color_wash(None) == (8, 16, 24)


def test_extract_color_wash_produces_dark_tint_from_vibrant_cover():
    im = Image.new("RGB", (64, 64), (255, 0, 0))
    buf = BytesIO()
    im.save(buf, format="PNG")
    r, g, b = extract_color_wash(buf.getvalue())
    assert r > g and r > b
    assert max(r, g, b) <= 45


def test_extract_color_wash_handles_corrupt_or_monochrome_bytes():
    assert extract_color_wash(b"not-an-image") == (8, 16, 24)
    im = Image.new("L", (10, 10), 128)
    buf = BytesIO()
    im.save(buf, format="PNG")
    assert extract_color_wash(buf.getvalue()) == (8, 16, 24)
