from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

from .config import load_dotenv

KNOWN_KEYS = [
    "WIIM_HOST",
    "TIDBYT_DEVICE_ID",
    "TIDBYT_API_TOKEN",
    "TIDBYT_INSTALLATION_ID",
    "POLL_SECONDS",
    "CLOCK_STYLE",
    "DISCOGS_TOKEN",
    "DISCOGS_USERNAME",
    "VINYL_BIND",
    "VINYL_PORT",
    "VINYL_TOKEN",
    "LISTEN_ENABLED",
    "AUDD_API_KEY",
    "LISTEN_DEVICE",
    "LISTEN_SECONDS",
    "LISTEN_INTERVAL_SECONDS",
]
SECRET_KEYS = {
    "TIDBYT_API_TOKEN",
    "DISCOGS_TOKEN",
    "VINYL_TOKEN",
    "AUDD_API_KEY",
}


def _format_env_value(value: str) -> str:
    needs_quotes = (
        "#" in value
        or value != value.strip()
        or value.startswith(('"', "'"))
        or "\\" in value
    )
    if needs_quotes:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


class EnvSettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def read(self) -> dict[str, str]:
        with self._lock:
            values = {key: "" for key in KNOWN_KEYS}
            for key, value in load_dotenv(self.path).items():
                if key in values:
                    values[key] = value
            return values

    def update(self, values: dict[str, str]) -> dict[str, str]:
        with self._lock:
            for k, v in values.items():
                if "\r" in str(v) or "\n" in str(v):
                    raise ValueError(f"Setting {k} cannot contain newlines")
            current = self.read()
            merged = dict(current)
            for key in KNOWN_KEYS:
                supplied = str(values.get(key, "") or "").strip()
                if key in SECRET_KEYS and not supplied:
                    merged[key] = current[key]
                else:
                    merged[key] = supplied

            lines: list[str] = []
            seen: set[str] = set()
            if self.path.exists():
                for raw in self.path.read_text().splitlines():
                    stripped = raw.strip()
                    if stripped and not stripped.startswith("#") and "=" in stripped:
                        key = stripped.split("=", 1)[0].strip()
                        if key in KNOWN_KEYS:
                            if key not in seen:
                                lines.append(f"{key}={_format_env_value(merged[key])}")
                                seen.add(key)
                            continue
                    lines.append(raw)

            for key in KNOWN_KEYS:
                if key not in seen:
                    lines.append(f"{key}={_format_env_value(merged[key])}")

            text = "\n".join(lines)
            if lines:
                text += "\n"

            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{self.path.name}.", suffix=".tmp", dir=str(self.path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(text)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(tmp_name, 0o600)
                os.replace(tmp_name, self.path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
                raise
            return merged
