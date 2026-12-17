from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WIIM_HOST = "wiim.local"
DEFAULT_INSTALLATION_ID = "wiimart"
DEFAULT_POLL_SECONDS = 2.0
DEFAULT_CLOCK_STYLE = "basic"
CLOCK_STYLES = {"basic", "flip", "nixie"}


def load_dotenv(path: Path) -> dict[str, str]:
    """Parse simple KEY=VALUE lines, ignoring blanks and # comments."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        values[key] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class Config:
    wiim_host: str
    tidbyt_device_id: str
    tidbyt_token: str
    tidbyt_installation_id: str = DEFAULT_INSTALLATION_ID
    poll_seconds: float = DEFAULT_POLL_SECONDS
    clock_style: str = DEFAULT_CLOCK_STYLE
    discogs_token: str | None = None
    discogs_username: str | None = None
    vinyl_bind: str = "127.0.0.1"
    vinyl_port: int | None = None
    vinyl_token: str | None = None

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        if path is not None:
            env_path = path
        else:
            cwd_env = Path.cwd() / ".env"
            env_path = cwd_env if cwd_env.exists() else ROOT / ".env"
        values = load_dotenv(env_path)
        values.update(os.environ)

        for required in ("TIDBYT_API_TOKEN", "TIDBYT_DEVICE_ID"):
            if not values.get(required):
                raise ValueError(f"Missing required config: {required}")

        try:
            poll_seconds = float(values.get("POLL_SECONDS") or DEFAULT_POLL_SECONDS)
        except ValueError as exc:
            raise ValueError("POLL_SECONDS must be a number") from exc

        clock_style = (values.get("CLOCK_STYLE") or DEFAULT_CLOCK_STYLE).strip().lower()
        if clock_style not in CLOCK_STYLES:
            clock_style = DEFAULT_CLOCK_STYLE

        vinyl_port: int | None = None
        raw_port = (values.get("VINYL_PORT") or "").strip()
        if raw_port:
            try:
                parsed_port = int(raw_port)
            except ValueError:
                parsed_port = 0
            if 1 <= parsed_port <= 65535:
                vinyl_port = parsed_port

        discogs_token = (values.get("DISCOGS_TOKEN") or "").strip() or None
        discogs_username = (values.get("DISCOGS_USERNAME") or "").strip() or None
        vinyl_bind = (values.get("VINYL_BIND") or "127.0.0.1").strip() or "127.0.0.1"
        vinyl_token = (values.get("VINYL_TOKEN") or "").strip() or None

        return cls(
            wiim_host=values.get("WIIM_HOST") or DEFAULT_WIIM_HOST,
            tidbyt_device_id=values["TIDBYT_DEVICE_ID"],
            tidbyt_token=values["TIDBYT_API_TOKEN"],
            tidbyt_installation_id=(
                values.get("TIDBYT_INSTALLATION_ID") or DEFAULT_INSTALLATION_ID
            ),
            poll_seconds=max(2.0, poll_seconds),
            clock_style=clock_style,
            discogs_token=discogs_token,
            discogs_username=discogs_username,
            vinyl_bind=vinyl_bind,
            vinyl_port=vinyl_port,
            vinyl_token=vinyl_token,
        )
