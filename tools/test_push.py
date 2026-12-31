#!/usr/bin/env python3
"""One-off smoke test: render a 64x32 tile and push it to the TidByt.

Reads configuration from the repo's .env. Never prints the API token.
"""

from __future__ import annotations

import base64
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def make_tile() -> bytes:
    im = Image.new("RGB", (64, 32), "#081018")
    draw = ImageDraw.Draw(im)

    # Small "album cover" block so the test proves colour + scaling.
    draw.rectangle((2, 2, 13, 13), fill="#FFB347")
    draw.rectangle((4, 15, 11, 22), fill="#2BD9C3")
    draw.rectangle((2, 29, 61, 31), fill="#FFB347")

    draw.text((16, 3), "WiiM", fill="#E8F0F2", font=font(10))
    draw.text((16, 14), "ART", fill="#FFB347", font=font(10))
    draw.text((16, 24), datetime.now().strftime("%H:%M:%S"), fill="#7B8C93", font=font(7))

    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def main() -> int:
    env = load_dotenv(ROOT / ".env")
    device = env.get("TIDBYT_DEVICE_ID")
    token = env.get("TIDBYT_API_TOKEN")
    installation = env.get("TIDBYT_INSTALLATION_ID", "wiimnowplaying")

    missing = [name for name, value in (
        ("TIDBYT_DEVICE_ID", device),
        ("TIDBYT_API_TOKEN", token),
    ) if not value]
    if missing:
        print(f"Missing in .env: {', '.join(missing)}", file=sys.stderr)
        return 2

    png = make_tile()
    (ROOT / "preview.png").write_bytes(png)
    print(f"Rendered tile: {len(png)} bytes, 64x32 PNG")

    url = f"https://api.tidbyt.com/v0/devices/{device}/push"
    payload = {
        "image": base64.b64encode(png).decode("ascii"),
        "installationID": installation,
        "background": False,  # show immediately for the smoke test
    }
    headers = {"Authorization": f"Bearer {token}"}

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=20)
    except requests.RequestException as exc:
        print(f"Push failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"Push HTTP {resp.status_code}")
    if resp.status_code != 200:
        # Body is safe to show; it does not contain the token.
        print(resp.text[:500], file=sys.stderr)
        return 1

    try:
        info = requests.get(
            f"https://api.tidbyt.com/v0/devices/{device}",
            headers=headers,
            timeout=10,
        ).json()
        seen = int(info.get("lastSeen", 0))
        stamp = datetime.fromtimestamp(seen, tz=timezone.utc).isoformat()
        print(f"Device lastSeen: {stamp} (brightness {info.get('brightness')})")
    except (requests.RequestException, ValueError, TypeError) as exc:
        print(f"Push accepted; could not read device details: {type(exc).__name__}")

    print("Check the TidByt display — the tile should be visible now.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
