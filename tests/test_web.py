import json
import threading
from http.client import HTTPConnection

from wiim_art.web import VinylWebServer
from wiim_art.vinyl import VinylOverride
from wiim_art.wiim import Track


class FakeDiscogs:
    def __init__(self):
        self.releases = {
            249504: Track("Nevermind", "Nirvana", "Nevermind", "https://img/cover.jpg", "Vinyl", True, True, 0, 0, "discogs:249504")
        }
        self.queries = []

    def get_release(self, release_id: int):
        return self.releases[int(release_id)]

    def search_collection(self, query: str, username=None, per_page: int = 25):
        self.queries.append((query, username, per_page))
        return [{"release_id": 249504, "artist": "Nirvana", "title": "Nevermind", "year": 1991, "thumb": "https://img/t.jpg"}]


def _request(port, method, path, body=None, headers=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    hdrs = headers or {}
    payload = None
    if body is not None:
        payload = json.dumps(body)
        hdrs = {"Content-Type": "application/json", **hdrs}
    conn.request(method, path, body=payload, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, resp.getheader("Content-Type"), data


def test_web_play_clear_and_status_endpoints():
    vinyl = VinylOverride()
    discogs = FakeDiscogs()
    server = VinylWebServer(vinyl, discogs, bind="127.0.0.1", port=0, token="secret")
    server.start()
    try:
        port = server.port
        status, ctype, data = _request(port, "GET", "/api/status?t=secret")
        assert status == 200
        assert json.loads(data)["active"] is False

        # missing token rejected
        status, _, _ = _request(port, "POST", "/api/play", {"release_id": 249504})
        assert status == 403

        status, _, data = _request(port, "POST", "/api/play", {"release_id": 249504}, headers={"X-Vinyl-Token": "secret"})
        assert status == 200
        assert vinyl.get().track_id == "discogs:249504"
        payload = json.loads(data)
        assert payload["ok"] is True

        status, _, data = _request(port, "GET", "/api/status?t=secret")
        assert json.loads(data)["active"] is True
        assert json.loads(data)["title"] == "Nevermind"

        # play via GET (NFC-friendly) returns mobile HTML
        status, ctype, data = _request(port, "GET", "/play?release_id=249504&t=secret")
        assert status == 200
        assert "text/html" in (ctype or "")
        assert b"Nevermind" in data
        assert b"Nirvana" in data
        assert b"249504" in data
        assert vinyl.get().track_id == "discogs:249504"

        # clear via GET with token (NFC-friendly) returns mobile HTML
        status, ctype, data = _request(port, "GET", "/clear?t=secret")
        assert status == 200
        assert "text/html" in (ctype or "")
        assert b"Cleared" in data
        assert vinyl.get() is None

        # POST clear returns JSON for API clients
        status, ctype, data = _request(port, "POST", "/api/clear?t=secret")
        assert status == 200
        assert "application/json" in (ctype or "")
        assert json.loads(data)["ok"] is True
    finally:
        server.stop()


def test_web_search_and_index():
    vinyl = VinylOverride()
    discogs = FakeDiscogs()
    server = VinylWebServer(vinyl, discogs, bind="127.0.0.1", port=0)
    server.start()
    try:
        port = server.port
        status, ctype, data = _request(port, "GET", "/")
        assert status == 200
        assert "text/html" in (ctype or "")
        assert b"Now Spinning" in data
        assert b"withToken('/api/status')" in data
        assert b"withToken('/api/search" in data
        assert b"Copy Play URL" in data
        assert b"Copy Clear URL" in data
        assert b"nfcPlayUrl" in data
        assert b"nfcClearUrl" in data

        status, ctype, data = _request(port, "GET", "/api/search?q=never")
        assert status == 200
        assert "application/json" in (ctype or "")
        results = json.loads(data)["results"]
        assert results[0]["release_id"] == 249504
    finally:
        server.stop()

def test_web_requires_token_for_index_and_reads_when_configured():
    vinyl = VinylOverride()
    discogs = FakeDiscogs()
    server = VinylWebServer(vinyl, discogs, bind="127.0.0.1", port=0, token="secret")
    server.start()
    try:
        port = server.port
        status, _, _ = _request(port, "GET", "/")
        assert status == 403
        status, _, _ = _request(port, "GET", "/api/status")
        assert status == 403
        status, _, _ = _request(port, "GET", "/api/search?q=never")
        assert status == 403

        status, _, _ = _request(port, "GET", "/?t=secret")
        assert status == 200
        status, _, _ = _request(port, "GET", "/api/status?t=secret")
        assert status == 200
        status, _, _ = _request(port, "GET", "/api/search?q=never&t=secret")
        assert status == 200
    finally:
        server.stop()
