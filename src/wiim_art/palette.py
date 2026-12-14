from __future__ import annotations

import colorsys
from io import BytesIO

from PIL import Image

DEFAULT_BG = (8, 16, 24)


def extract_color_wash(cover_bytes: bytes | None) -> tuple[int, int, int]:
    """Extract a deep, moody dark background wash (10-15% luminance) from album art."""
    if not cover_bytes:
        return DEFAULT_BG

    try:
        im = Image.open(BytesIO(cover_bytes)).convert("RGB")
        im_small = im.resize((32, 32), Image.Resampling.LANCZOS)
        colors = im_small.getcolors(maxcolors=1024)
        if not colors:
            return DEFAULT_BG

        # Score colors favoring saturation and moderate brightness, scaled by frequency
        scored: list[tuple[float, tuple[int, int, int]]] = []
        for count, (r, g, b) in colors:
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            score = count * (s ** 1.5) * (v ** 0.5)
            if score > 0:
                scored.append((score, (r, g, b)))

        if not scored:
            return DEFAULT_BG

        scored.sort(key=lambda x: x[0], reverse=True)
        best_rgb = scored[0][1]

        # Convert dominant hue into a deep dark wash (12% luminance, capped saturation)
        h, s, _ = colorsys.rgb_to_hsv(
            best_rgb[0] / 255.0, best_rgb[1] / 255.0, best_rgb[2] / 255.0
        )
        wash_rgb = tuple(
            int(c * 255) for c in colorsys.hsv_to_rgb(h, min(s, 0.7), 0.12)
        )
        return wash_rgb  # type: ignore[return-value]
    except Exception:
        return DEFAULT_BG
