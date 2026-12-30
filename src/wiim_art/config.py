from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WIIM_HOST = "wiim.local"
DEFAULT_INSTALLATION_ID = "wiimart"
DEFAULT_POLL_SECONDS = 2.0
DEFAULT_CLOCK_STYLE = "basic"
CLOCK_STYLES = {"basic", "flip", "nixie"}
DEFAULT_LISTEN_DEVICE = "default"
DEFAULT_AUDD_API_KEY = "test"
DEFAULT_LISTEN_SECONDS = 10
DEFAULT_LISTEN_INTERVAL_SECONDS = 20
LISTEN_SECONDS_RANGE = (5, 20)
LISTEN_INTERVAL_RANGE = (5, 120)
TRUE_VALUES = {"1", "true", "yes", "on"}


def is_loopback_bind(bind: str) -> bool:
    """Return whether a bind address refers to the local loopback interface."""

    host = bind.strip().lower().strip("[]")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def parse_env_value(raw: str) -> str:
    """Strip an unquoted inline # comment and surrounding quotes."""

    value = raw.strip()
    if value.startswith('"'):
        out: list[str] = []
        index = 1
        while index < len(value):
            char = value[index]
            if char == "\\" and index + 1 < len(value) and value[index + 1] in ('"', "\\"):
                out.append(value[index + 1])
                index += 2
                continue
            if char == '"':
                break
            out.append(char)
            index += 1
        return "".join(out)
    if value.startswith("'"):
        closing = value.find("'", 1)
        return value[1:closing] if closing != -1 else value[1:]
    return value.split("#", 1)[0].strip()


def _env_bool(value: object) -> bool:
    return str(value or "").strip().casefold() in TRUE_VALUES


def _bounded_int(value: object, default: int, bounds: tuple[int, int]) -> int:
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return max(bounds[0], min(parsed, bounds[1]))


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
        values[key] = parse_env_value(value)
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
    listen_enabled: bool = False
    audd_api_key: str = DEFAULT_AUDD_API_KEY
    listen_device: str = DEFAULT_LISTEN_DEVICE
    listen_seconds: int = DEFAULT_LISTEN_SECONDS
    listen_interval_seconds: int = DEFAULT_LISTEN_INTERVAL_SECONDS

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
        listen_enabled = _env_bool(values.get("LISTEN_ENABLED"))
        audd_api_key = (
            (values.get("AUDD_API_KEY") or DEFAULT_AUDD_API_KEY).strip()
            or DEFAULT_AUDD_API_KEY
        )
        listen_device = (
            (values.get("LISTEN_DEVICE") or DEFAULT_LISTEN_DEVICE).strip()
            or DEFAULT_LISTEN_DEVICE
        )
        listen_seconds = _bounded_int(
            values.get("LISTEN_SECONDS") or DEFAULT_LISTEN_SECONDS,
            DEFAULT_LISTEN_SECONDS,
            LISTEN_SECONDS_RANGE,
        )
        listen_interval_seconds = _bounded_int(
            values.get("LISTEN_INTERVAL_SECONDS") or DEFAULT_LISTEN_INTERVAL_SECONDS,
            DEFAULT_LISTEN_INTERVAL_SECONDS,
            LISTEN_INTERVAL_RANGE,
        )

        if vinyl_port and not is_loopback_bind(vinyl_bind) and not vinyl_token:
            raise ValueError("VINYL_TOKEN is required when VINYL_BIND is not loopback")
        if listen_enabled and not vinyl_token:
            raise ValueError("VINYL_TOKEN is required when LISTEN_ENABLED is on")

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
            listen_enabled=listen_enabled,
            audd_api_key=audd_api_key,
            listen_device=listen_device,
            listen_seconds=listen_seconds,
            listen_interval_seconds=listen_interval_seconds,
        )
