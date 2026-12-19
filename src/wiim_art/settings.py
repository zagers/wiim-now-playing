from __future__ import annotations

import os
from pathlib import Path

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
]
SECRET_KEYS = {"TIDBYT_API_TOKEN", "DISCOGS_TOKEN", "VINYL_TOKEN"}


class EnvSettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def read(self) -> dict[str, str]:
        values = {key: "" for key in KNOWN_KEYS}
        if not self.path.exists():
            return values
        for raw in self.path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key in values:
                values[key] = value.strip().strip('"').strip("'")
        return values

    def update(self, values: dict[str, str]) -> dict[str, str]:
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
                            lines.append(f"{key}={merged[key]}")
                            seen.add(key)
                        continue
                lines.append(raw)

        for key in KNOWN_KEYS:
            if key not in seen:
                lines.append(f"{key}={merged[key]}")

        text = "\n".join(lines)
        if lines:
            text += "\n"
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(text)
        os.replace(tmp, self.path)
        return merged
