from wiim_now_playing.covers import (
    CoverCache,
    _deezer_cover,
    _itunes_cover,
    candidate_urls,
    fetch_cover,
    lookup_cover,
)


class FakeResponse:
    def __init__(self, status=200, chunks=(b"img",), content_type="image/jpeg"):
        self.status_code = status
        self.headers = {"Content-Type": content_type}
        self._chunks = chunks
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.closed = True

    def iter_content(self, size):
        return iter(self._chunks)


def test_cache_evicts_oldest():
    cache = CoverCache(max_items=2)
    cache.put(("a", "b", "c"), b"1")
    cache.put(("d", "e", "f"), b"2")
    cache.put(("g", "h", "i"), b"3")
    assert cache.get(("a", "b", "c")) is None
    assert cache.get(("g", "h", "i")) == b"3"


def test_candidate_urls_are_https_and_encoded():
    urls = candidate_urls("A & B", "C/D")
    assert all(u.startswith("https://") for u in urls)
    assert any("A%20%26%20B" in u for u in urls)


def test_fetch_cover_closes_response_on_non_200(monkeypatch):
    response = FakeResponse(status=404)
    monkeypatch.setattr("wiim_now_playing.covers.requests.get", lambda *a, **k: response)
    assert fetch_cover("https://example/cover.jpg") is None
    assert response.closed


def test_fetch_cover_closes_response_on_non_image(monkeypatch):
    response = FakeResponse(content_type="text/html")
    monkeypatch.setattr("wiim_now_playing.covers.requests.get", lambda *a, **k: response)
    assert fetch_cover("https://example/cover.jpg") is None
    assert response.closed


def test_fetch_cover_rejects_oversized_body(monkeypatch):
    response = FakeResponse(chunks=(b"x" * (1024 * 1024),) * 3)
    monkeypatch.setattr("wiim_now_playing.covers.requests.get", lambda *a, **k: response)
    assert fetch_cover("https://example/cover.jpg") is None
    assert response.closed


def test_itunes_cover_skips_mismatched_results():
    payload = {
        "results": [
            {
                "trackName": "Wrong Song",
                "artistName": "Someone Else",
                "artworkUrl100": "https://example/wrong.jpg",
            },
            {
                "trackName": "Right Song (Remastered 2011)",
                "artistName": "Right Artist",
                "artworkUrl100": "https://example/right.jpg",
            },
        ]
    }
    assert (
        _itunes_cover(payload, "Right Song", "Right Artist")
        == "https://example/right.jpg"
    )


def test_itunes_cover_rejects_unconfident_results():
    payload = {
        "results": [
            {
                "trackName": "Wrong Song",
                "artistName": "Someone Else",
                "artworkUrl100": "https://example/wrong.jpg",
            }
        ]
    }
    assert _itunes_cover(payload, "Right Song", "Right Artist") is None


def test_deezer_cover_matches_title_and_artist():
    payload = {
        "data": [
            {
                "title": "Wrong Song",
                "artist": {"name": "Someone Else"},
                "album": {"cover_big": "https://example/wrong.jpg"},
            },
            {
                "title": "Right Song",
                "artist": {"name": "Right Artist"},
                "album": {"cover_big": "https://example/right.jpg"},
            },
        ]
    }
    assert (
        _deezer_cover(payload, "Right Song", "Right Artist")
        == "https://example/right.jpg"
    )


def test_itunes_cover_ignores_accents():
    payload = {
        "results": [
            {
                "trackName": "Déjà Vu",
                "artistName": "Beyoncé",
                "artworkUrl100": "https://example/accents.jpg",
            }
        ]
    }
    assert _itunes_cover(payload, "Deja Vu", "Beyonce") == "https://example/accents.jpg"


def test_lookup_cover_closes_search_response_on_error(monkeypatch):
    response = FakeResponse(status=500)
    monkeypatch.setattr("wiim_now_playing.covers.requests.get", lambda *a, **k: response)
    assert lookup_cover("A", "B") is None
    assert response.closed
