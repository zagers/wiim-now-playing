from __future__ import annotations

import json
import ssl
from dataclasses import dataclass, replace
from urllib.error import URLError
from urllib.request import Request, urlopen

SOURCE_BY_MODE = {
    1: "AirPlay",
    2: "DLNA",
    31: "Spotify",
    32: "TIDAL",
    40: "Line In",
    41: "Bluetooth",
    43: "Optical",
}


class WiimError(RuntimeError):
    """Raised when the WiiM cannot be reached or returns unusable data."""


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    album: str
    art_url: str | None
    source: str | None
    is_playing: bool
    is_live: bool
    position: int
    duration: int
    track_id: str | None

    @property
    def identity(self) -> tuple[str, str, str]:
        return (self.title, self.artist, self.album)


def source_for_mode(mode: object) -> str:
    try:
        code = int(str(mode))
    except (TypeError, ValueError):
        return "Network"
    if 10 <= code <= 19:
        return "Network"
    return SOURCE_BY_MODE.get(code, "Network")


def _as_int(value: object) -> int:
    try:
        return max(0, int(float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _metadata(meta: object) -> dict[str, object]:
    if not isinstance(meta, dict):
        return {}
    data = meta.get("metaData", meta)
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return {}
    if not isinstance(data, dict):
        return {}
    return {str(key).strip(): value for key, value in data.items()}


def _art_url(meta: dict[str, object]) -> str | None:
    value = meta.get("albumArtURI")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def _decode_hex_text(value: object) -> str:
    """Decode WiiM hex-encoded metadata fields from getPlayerStatus.

    Some firmware/source combinations return Title/Artist/Album as hex-encoded
    UTF-8 bytes (e.g. "506C75732074C3B474" -> "Plus tôt"). Return an empty
    string when the value is missing or not valid hex-encoded UTF-8 text.
    """
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or len(text) % 2 != 0:
        return ""
    # Quick reject for obvious non-hex sentinel values like "un_known".
    if any(ch not in "0123456789abcdefABCDEF" for ch in text):
        return ""
    try:
        decoded = bytes.fromhex(text).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return ""
    # Reject control characters; allow normal printable/whitespace text.
    if any(ch.isalpha() for ch in decoded) is False and any(ch.isdigit() for ch in decoded) is False:
        # allow symbols-only strings only if they contain visible non-control chars
        if not decoded.strip():
            return ""
    if any(ord(ch) < 32 and ch not in "\t\n\r" for ch in decoded):
        return ""
    return decoded.strip()


def _status_text(status: dict[str, object], *keys: str) -> str:
    for key in keys:
        value = _decode_hex_text(status.get(key))
        if value:
            return value
    return ""


def parse_status(
    status: dict[str, object] | None, meta: dict[str, object] | None
) -> Track:
    status = status or {}
    md = _metadata(meta)
    duration = _as_int(status.get("totlen"))
    position = _as_int(status.get("curpos"))
    state = str(status.get("status") or "").lower()
    return Track(
        title=str(md.get("title") or "").strip()
        or _status_text(status, "Title", "title"),
        artist=str(md.get("artist") or "").strip()
        or _status_text(status, "Artist", "artist"),
        album=str(md.get("album") or "").strip()
        or _status_text(status, "Album", "album"),
        art_url=_art_url(md),
        source=source_for_mode(status.get("mode")),
        is_playing=state in ("play", "loading"),
        is_live=duration == 0,
        position=min(position, duration) if duration else position,
        duration=duration,
        track_id=str(md["trackId"]) if md.get("trackId") is not None else None,
    )


def parse_meta(
    meta: dict[str, object] | None, status: dict[str, object] | None = None
) -> Track | None:
    md = _metadata(meta)
    track = parse_status(status, md)
    has_meta_text = any(
        str(md.get(key) or "").strip() for key in ("title", "artist", "album")
    )
    has_any_text = any((track.title, track.artist, track.album))
    if not has_meta_text and not has_any_text:
        return None
    return track


def empty_track(source: str | None) -> Track:
    return Track(
        title="",
        artist="",
        album="",
        art_url=None,
        source=source or "Network",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )


class WiimClient:
    def __init__(self, host: str, timeout: float = 5.0) -> None:
        self.host = host.removeprefix("https://").removeprefix("http://").rstrip("/")
        self.timeout = timeout
        self._ssl = ssl._create_unverified_context()

    def _base_urls(self) -> list[str]:
        return [f"https://{self.host}", f"http://{self.host}"]

    def _get(self, command: str) -> dict[str, object]:
        last_error: Exception | None = None
        for base in self._base_urls():
            url = f"{base}/httpapi.asp?command={command}"
            try:
                request = Request(url, headers={"User-Agent": "wiim-art/0.1"})
                with urlopen(
                    request, timeout=self.timeout, context=self._ssl
                ) as response:
                    raw = response.read()
                if not raw.strip():
                    continue
                parsed = json.loads(raw.decode("utf-8", "replace"))
                if isinstance(parsed, dict):
                    return parsed
            except (OSError, URLError, ValueError) as exc:
                last_error = exc
        if last_error is not None:
            raise WiimError(f"WiiM request failed: {command}") from last_error
        return {}

    def get_state(self) -> Track | None:
        player = self._get("getPlayerStatus")
        state = str(player.get("status") or "").lower()
        if state not in ("play", "pause", "loading"):
            return None
        try:
            meta = self._get("getMetaInfo")
        except WiimError:
            meta = {}
        track = parse_meta(meta, player)
        if track is not None:
            return track
        return empty_track(source_for_mode(player.get("mode")))
