from wiim_now_playing.discogs import DiscogsClient, release_to_track


def test_release_to_track_maps_artist_title_cover():
    payload = {
        "id": 249504,
        "title": "Nevermind",
        "artists": [{"name": "Nirvana"}],
        "images": [
            {"type": "primary", "uri": "https://img/primary.jpg"},
            {"type": "secondary", "uri": "https://img/2.jpg"},
        ],
    }
    track = release_to_track(payload)
    assert track.title == "Nevermind"
    assert track.artist == "Nirvana"
    assert track.album == "Nevermind"
    assert track.art_url == "https://img/primary.jpg"
    assert track.source == "Vinyl"
    assert track.is_playing is True
    assert track.is_live is True
    assert track.position == 0
    assert track.duration == 0
    assert track.track_id == "discogs:249504"


def test_release_to_track_handles_artists_join_missing_image_and_artist():
    payload = {
        "id": 1,
        "title": "Collab",
        "artists": [
            {"name": "A", "join": " & "},
            {"name": "B"},
        ],
        "images": [],
    }
    track = release_to_track(payload)
    assert track.artist == "A & B"
    assert track.art_url is None

    no_artist = {"id": 2, "title": "Mystery", "artists": [], "images": []}
    track2 = release_to_track(no_artist)
    assert track2.artist == "Unknown Artist"


def test_get_release_fetches_and_maps(monkeypatch):
    calls = {}

    class Resp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "id": 1,
                "title": "Blue",
                "artists": [{"name": "Joni Mitchell"}],
                "images": [],
            }

    def fake_get(url, headers=None, params=None, timeout=None):
        calls["url"] = url
        calls["headers"] = headers
        calls["params"] = params
        calls["timeout"] = timeout
        return Resp()

    monkeypatch.setattr("wiim_now_playing.discogs.requests.get", fake_get)
    c = DiscogsClient(token="tok", username="myuser")
    track = c.get_release(1)

    assert track.album == "Blue"
    assert calls["url"].endswith("/releases/1")
    assert calls["params"] is None
    headers = {k.lower(): v for k, v in (calls["headers"] or {}).items()}
    assert "user-agent" in headers
    assert "wiim-now-playing" in headers["user-agent"]
    assert "authorization" in headers
    assert "tok" in headers["authorization"]


def test_search_collection_maps_results(monkeypatch):
    calls = {}

    class Resp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "releases": [
                    {
                        "id": 99,
                        "basic_information": {
                            "id": 123,
                            "title": "Nevermind",
                            "year": 1991,
                            "thumb": "https://img/thumb.jpg",
                            "artists": [{"name": "Nirvana"}],
                        },
                    }
                ]
            }

    def fake_get(url, headers=None, params=None, timeout=None):
        calls["url"] = url
        calls["params"] = params
        return Resp()

    monkeypatch.setattr("wiim_now_playing.discogs.requests.get", fake_get)
    c = DiscogsClient(token="tok", username="myuser")
    results = c.search_collection("never", username="myuser", per_page=10)

    assert calls["url"].endswith("/users/myuser/collection/folders/0/releases")
    assert calls["params"]["per_page"] == 10
    # query may be passed; we at least return mapped results
    assert results == [
        {
            "release_id": 123,
            "artist": "Nirvana",
            "title": "Nevermind",
            "year": 1991,
            "thumb": "https://img/thumb.jpg",
        }
    ]

def test_search_collection_paginates(monkeypatch):
    pages = {
        1: {
            "pagination": {"page": 1, "pages": 2},
            "releases": [
                {"basic_information": {"id": 1, "title": "Alpha", "year": 2000, "thumb": None, "artists": [{"name": "A"}]}}
            ],
        },
        2: {
            "pagination": {"page": 2, "pages": 2},
            "releases": [
                {"basic_information": {"id": 2, "title": "Nevermind", "year": 1991, "thumb": "t", "artists": [{"name": "Nirvana"}]}}
            ],
        },
    }
    calls = []

    class Resp:
        def __init__(self, payload):
            self._payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self._payload

    def fake_get(url, headers=None, params=None, timeout=None):
        calls.append(dict(params or {}))
        page = (params or {}).get("page", 1)
        return Resp(pages[page])

    monkeypatch.setattr("wiim_now_playing.discogs.requests.get", fake_get)
    c = DiscogsClient(token="tok", username="myuser")
    results = c.search_collection("never", per_page=1)

    assert [r["release_id"] for r in results] == [2]
    assert calls[0]["page"] == 1
    assert calls[1]["page"] == 2
