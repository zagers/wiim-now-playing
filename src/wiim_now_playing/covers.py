from __future__ import annotations

import re
import unicodedata
from collections import OrderedDict
from urllib.parse import quote

import requests

MAX_COVER_BYTES = 2 * 1024 * 1024
USER_AGENT = "wiim-now-playing/0.1"
VERSION_MARKERS = (
    "remaster",
    "deluxe",
    "explicit",
    "feat",
    "anniversary",
    "edition",
)


def candidate_urls(title: str, artist: str) -> list[str]:
    term = quote(f"{artist} {title}".strip(), safe="")
    return [
        f"https://itunes.apple.com/search?term={term}&entity=song&limit=5",
        f"https://api.deezer.com/search?q={term}&limit=5",
    ]


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _normalize(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", _strip_accents(str(value or "")).casefold())


def _normalize_title(value: object) -> str:
    """Normalize case/accents and drop release suffixes such as "(Remastered)"."""

    def drop_version(match: re.Match[str]) -> str:
        text = match.group(0).casefold()
        return " " if any(word in text for word in VERSION_MARKERS) else match.group(0)

    stripped = re.sub(r"[\(\[][^\)\]]*[\)\]]", drop_version, str(value or ""))
    return _normalize(stripped)


def _confident(
    candidate_title: object, candidate_artist: object, title: str, artist: str
) -> bool:
    title_norm = _normalize_title(title)
    if not title_norm or _normalize_title(candidate_title) != title_norm:
        return False
    artist_norm = _normalize(artist)
    if not artist_norm:
        return True
    return _normalize(candidate_artist) == artist_norm


def fetch_cover(url: str, timeout: float = 8.0) -> bytes | None:
    if not url.startswith(("http://", "https://")):
        return None
    try:
        with requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
            stream=True,
        ) as response:
            if response.status_code != 200:
                return None
            content_type = (response.headers.get("Content-Type") or "").lower()
            if content_type and not content_type.startswith("image/"):
                return None
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_content(64 * 1024):
                if not chunk:
                    continue
                size += len(chunk)
                if size > MAX_COVER_BYTES:
                    return None
                chunks.append(chunk)
            return b"".join(chunks) or None
    except (requests.RequestException, ValueError, OSError):
        return None


def _itunes_cover(payload: object, title: str, artist: str) -> str | None:
    if not isinstance(payload, dict):
        return None
    results = payload.get("results")
    if not isinstance(results, list):
        return None
    for item in results:
        if not isinstance(item, dict):
            continue
        if not _confident(item.get("trackName"), item.get("artistName"), title, artist):
            continue
        url = item.get("artworkUrl100")
        if isinstance(url, str) and url:
            return url.replace("100x100bb", "600x600bb")
    return None


def _deezer_cover(payload: object, title: str, artist: str) -> str | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if not isinstance(data, list):
        return None
    for item in data:
        if not isinstance(item, dict):
            continue
        album = item.get("album")
        item_artist = item.get("artist")
        artist_name = item_artist.get("name") if isinstance(item_artist, dict) else None
        if not _confident(item.get("title"), artist_name, title, artist):
            continue
        if not isinstance(album, dict):
            continue
        for key in ("cover_big", "cover_medium", "cover"):
            url = album.get(key)
            if isinstance(url, str) and url:
                return url
    return None


def lookup_cover(title: str, artist: str, timeout: float = 8.0) -> bytes | None:
    if not title.strip():
        return None
    extractors = (_itunes_cover, _deezer_cover)
    for url, extract in zip(candidate_urls(title, artist), extractors):
        try:
            with requests.get(
                url,
                timeout=timeout,
                headers={"User-Agent": USER_AGENT},
            ) as response:
                if response.status_code != 200:
                    continue
                cover_url = extract(response.json(), title, artist)
        except (requests.RequestException, ValueError, OSError):
            continue
        if cover_url:
            data = fetch_cover(cover_url, timeout=timeout)
            if data:
                return data
    return None


class CoverCache:
    def __init__(self, max_items: int = 32) -> None:
        self.max_items = max(1, max_items)
        self._items: OrderedDict[tuple[str, ...], bytes] = OrderedDict()

    def get(self, key: tuple[str, ...]) -> bytes | None:
        data = self._items.get(key)
        if data is not None:
            self._items.move_to_end(key)
        return data

    def put(self, key: tuple[str, ...], data: bytes) -> None:
        self._items[key] = data
        self._items.move_to_end(key)
        while len(self._items) > self.max_items:
            self._items.popitem(last=False)
