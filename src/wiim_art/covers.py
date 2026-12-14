from __future__ import annotations

from collections import OrderedDict
from urllib.parse import quote

import requests

MAX_COVER_BYTES = 2 * 1024 * 1024
USER_AGENT = "wiim-art/0.1"


def candidate_urls(title: str, artist: str) -> list[str]:
    term = quote(f"{artist} {title}".strip(), safe="")
    return [
        f"https://itunes.apple.com/search?term={term}&entity=song&limit=1",
        f"https://api.deezer.com/search?q={term}&limit=1",
    ]


def fetch_cover(url: str, timeout: float = 8.0) -> bytes | None:
    if not url.startswith(("http://", "https://")):
        return None
    try:
        response = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
            stream=True,
        )
        if response.status_code != 200:
            return None
        content_type = (response.headers.get("Content-Type") or "").lower()
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_content(64 * 1024):
            if not chunk:
                continue
            size += len(chunk)
            if size > MAX_COVER_BYTES:
                return None
            chunks.append(chunk)
        data = b"".join(chunks)
        if not data:
            return None
        if content_type and not content_type.startswith("image/"):
            return None
        return data
    except (requests.RequestException, ValueError, OSError):
        return None


def _itunes_cover(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    results = payload.get("results")
    if not isinstance(results, list) or not results:
        return None
    first = results[0]
    if not isinstance(first, dict):
        return None
    url = first.get("artworkUrl100")
    if not isinstance(url, str) or not url:
        return None
    return url.replace("100x100bb", "600x600bb")


def _deezer_cover(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if not isinstance(data, list) or not data:
        return None
    first = data[0]
    if not isinstance(first, dict):
        return None
    album = first.get("album")
    if not isinstance(album, dict):
        return None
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
            response = requests.get(
                url,
                timeout=timeout,
                headers={"User-Agent": USER_AGENT},
            )
            if response.status_code != 200:
                continue
            cover_url = extract(response.json())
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
        self._items: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()

    def get(self, key: tuple[str, str, str]) -> bytes | None:
        data = self._items.get(key)
        if data is not None:
            self._items.move_to_end(key)
        return data

    def put(self, key: tuple[str, str, str], data: bytes) -> None:
        self._items[key] = data
        self._items.move_to_end(key)
        while len(self._items) > self.max_items:
            self._items.popitem(last=False)
