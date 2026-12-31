from __future__ import annotations

from typing import Any

import requests

from .wiim import Track

DISCOGS_API = "https://api.discogs.com"
USER_AGENT = "wiim-now-playing/0.1 +https://github.com/zagers/wiim-now-playing"


class DiscogsError(RuntimeError):
    """Raised when Discogs cannot be reached or returns unusable data."""


def _artist_name(payload: dict[str, Any]) -> str:
    artists = payload.get("artists")
    if not isinstance(artists, list) or not artists:
        return "Unknown Artist"
    parts: list[str] = []
    for index, item in enumerate(artists):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        # Discogs credits sometimes append "(2)" numbering; keep as-is for now.
        join = item.get("join")
        if index < len(artists) - 1 and isinstance(join, str) and join:
            parts.append(name + join)
        else:
            parts.append(name)
            if index < len(artists) - 1:
                parts.append(" ")
    artist = "".join(parts).strip()
    return artist or "Unknown Artist"


def _cover_url(payload: dict[str, Any]) -> str | None:
    images = payload.get("images")
    if not isinstance(images, list):
        return None
    first: str | None = None
    for item in images:
        if not isinstance(item, dict):
            continue
        uri = item.get("uri")
        if not isinstance(uri, str) or not uri.strip():
            continue
        uri = uri.strip()
        if first is None:
            first = uri
        if str(item.get("type") or "").lower() == "primary":
            return uri
    return first


def release_to_track(payload: dict[str, Any]) -> Track:
    release_id = payload.get("id")
    title = str(payload.get("title") or "Unknown Album").strip() or "Unknown Album"
    artist = _artist_name(payload)
    return Track(
        title=title,
        artist=artist,
        album=title,
        art_url=_cover_url(payload),
        source="Vinyl",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=f"discogs:{release_id}" if release_id is not None else None,
    )


class DiscogsClient:
    def __init__(
        self,
        token: str,
        username: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.token = token
        self.username = username
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": USER_AGENT,
            "Authorization": f"Discogs token={self.token}",
            "Accept": "application/json",
        }

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = path if path.startswith("http") else f"{DISCOGS_API}{path}"
        try:
            response = requests.get(
                url,
                headers=self._headers(),
                params=params,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise DiscogsError(f"Discogs request failed: {type(exc).__name__}") from None
        try:
            return response.json()
        except ValueError as exc:
            raise DiscogsError("Discogs returned invalid JSON") from None

    def get_release(self, release_id: int) -> Track:
        payload = self._get(f"/releases/{int(release_id)}")
        if not isinstance(payload, dict):
            raise DiscogsError("Discogs release payload was not an object")
        return release_to_track(payload)

    def search_collection(
        self,
        query: str,
        username: str | None = None,
        per_page: int = 100,
        max_pages: int = 20,
    ) -> list[dict[str, Any]]:
        user = username or self.username
        if not user:
            raise DiscogsError("Discogs username is required for collection search")
        q = str(query or "").strip()
        needle = q.casefold()
        page_size = max(1, min(int(per_page), 100))
        results: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            payload = self._get(
                f"/users/{user}/collection/folders/0/releases",
                params={"per_page": page_size, "page": page},
            )
            releases = payload.get("releases") if isinstance(payload, dict) else None
            if not isinstance(releases, list) or not releases:
                break
            for item in releases:
                if not isinstance(item, dict):
                    continue
                basic = item.get("basic_information")
                if not isinstance(basic, dict):
                    continue
                title = str(basic.get("title") or "").strip()
                artist = _artist_name(basic)
                year = basic.get("year")
                thumb = basic.get("thumb")
                haystack = f"{artist} {title}".casefold()
                if needle and needle not in haystack:
                    continue
                release_id = basic.get("id", item.get("id"))
                results.append(
                    {
                        "release_id": release_id,
                        "artist": artist,
                        "title": title,
                        "year": int(year) if isinstance(year, int) or (isinstance(year, str) and year.isdigit()) else year,
                        "thumb": thumb if isinstance(thumb, str) and thumb else None,
                    }
                )
            pagination = payload.get("pagination") if isinstance(payload, dict) else None
            total_pages = pagination.get("pages") if isinstance(pagination, dict) else None
            if isinstance(total_pages, int):
                if page >= total_pages:
                    break
            else:
                # no pagination info; stop when page is short
                if len(releases) < page_size:
                    break
        return results
