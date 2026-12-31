import json
import threading
from http.client import HTTPConnection
from pathlib import Path

from wiim_now_playing.listen import ListenState
from wiim_now_playing.settings import EnvSettingsStore

from wiim_now_playing.web import VinylWebServer
from wiim_now_playing.vinyl import VinylOverride
from wiim_now_playing.wiim import Track


class FakeListen:
    def __init__(self, state=None):
        self.state = state or ListenState()

    def enable(self):
        if self.state.enabled:
            return False
        self.state = ListenState(enabled=True, status="listening")
        return True

    def disable(self):
        was_enabled = self.state.enabled
        self.state = ListenState()
        return was_enabled

    def snapshot(self):
        return self.state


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


def _raw_request(port, method, path, body=None, headers=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    hdrs = dict(headers or {})
    payload = None
    if body is not None:
        payload = json.dumps(body)
        hdrs = {"Content-Type": "application/json", **hdrs}
    conn.request(method, path, body=payload, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read()
    result = resp.status, dict(resp.getheaders()), data
    conn.close()
    return result


def _request(port, method, path, body=None, headers=None):
    status, resp_headers, data = _raw_request(port, method, path, body, headers)
    return status, resp_headers.get("Content-Type"), data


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


def test_web_play_and_clear_disable_active_listen_mode():
    from wiim_now_playing.listen import ListenConfig, ListenSession
    vinyl = VinylOverride()
    session = ListenSession(ListenConfig(), recognizer=lambda c: None)
    server = VinylWebServer(
        vinyl, FakeDiscogs(), bind="127.0.0.1", port=0, token="secret",
        listen=session, listen_enabled=True,
    )
    server.start()
    try:
        port = server.port

        # Arm listen mode
        assert session.enable() is True
        assert session.snapshot().enabled is True

        # Playing a vinyl record should disable listen mode
        status, _, _ = _request(port, "POST", "/api/play", {"release_id": 249504}, headers={"X-Vinyl-Token": "secret"})
        assert status == 200
        assert session.snapshot().enabled is False

        # Re-arm and test /clear disables listen mode
        assert session.enable() is True
        assert session.snapshot().enabled is True
        status, _, _ = _request(port, "POST", "/api/clear?t=secret")
        assert status == 200
        assert session.snapshot().enabled is False
    finally:
        server.stop()



def test_web_responses_disable_caching_and_referrers():
    server = VinylWebServer(VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0, token="secret")
    server.start()
    try:
        status, headers, _ = _raw_request(server.port, "GET", "/api/status?t=secret")
        assert status == 200
        assert headers.get("Cache-Control") == "no-store"
        assert headers.get("Referrer-Policy") == "no-referrer"
        assert headers.get("X-Content-Type-Options") == "nosniff"
        assert headers.get("X-Frame-Options") == "DENY"

        status, headers, _ = _raw_request(server.port, "GET", "/?t=secret")
        assert status == 200
        assert headers.get("Cache-Control") == "no-store"
        assert headers.get("Referrer-Policy") == "no-referrer"
    finally:
        server.stop()


def test_web_rejects_cross_origin_post():
    vinyl = VinylOverride()
    server = VinylWebServer(vinyl, FakeDiscogs(), bind="127.0.0.1", port=0, token="secret")
    server.start()
    try:
        status, _, _ = _raw_request(
            server.port,
            "POST",
            "/api/play",
            {"release_id": 249504},
            headers={"X-Vinyl-Token": "secret", "Origin": "http://evil.example"},
        )
        assert status == 403
        assert vinyl.get() is None

        status, _, _ = _raw_request(
            server.port,
            "POST",
            "/api/play",
            {"release_id": 249504},
            headers={
                "X-Vinyl-Token": "secret",
                "Origin": f"http://127.0.0.1:{server.port}",
            },
        )
        assert status == 200
        assert vinyl.get().track_id == "discogs:249504"
    finally:
        server.stop()


def test_web_index_does_not_interpolate_thumb_into_html():
    server = VinylWebServer(VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0, token="secret")
    server.start()
    try:
        status, _, data = _request(server.port, "GET", "/?t=secret")
        assert status == 200
        assert b"${item.thumb" not in data
    finally:
        server.stop()


def test_web_listen_start_stop_routes(caplog):
    vinyl = VinylOverride()
    vinyl.set(Track("Vinyl", "Artist", "Album", None, "Vinyl", True, True, 0, 0, "discogs:1"))
    listen = FakeListen()
    server = VinylWebServer(
        vinyl, FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", listen=listen, listen_enabled=True,
    )
    server.start()
    try:
        port = server.port
        for method, path in (
            ("GET", "/listen/start"),
            ("GET", "/listen/stop"),
            ("POST", "/api/listen/start"),
            ("POST", "/api/listen/stop"),
        ):
            status, _, _ = _request(port, method, path)
            assert status == 403

        with caplog.at_level("INFO", logger="wiim_now_playing"):
            status, ctype, data = _request(port, "GET", "/listen/start?t=secret")
            assert any(r.message == "Listen start request" for r in caplog.records)
        assert status == 200
        assert "text/html" in (ctype or "")
        assert b"Listening mode on" in data
        assert vinyl.get() is None
        assert listen.snapshot().enabled is True

        # Repeated start is idempotent: an existing detection survives.
        detected = Track("Song", "Artist", "Album", None, "Detected", True, True, 0, 0, "mbid:1")
        listen.state = ListenState(enabled=True, status="matched", detected_track=detected)
        assert _request(port, "POST", "/api/listen/start?t=secret")[0] == 200
        assert listen.snapshot().detected_track is detected

        with caplog.at_level("INFO", logger="wiim_now_playing"):
            status, ctype, data = _request(port, "GET", "/listen/stop?t=secret")
            assert any(r.message == "Listen stop request" for r in caplog.records)
        assert status == 200
        assert "text/html" in (ctype or "")
        assert b"Listening stopped" in data
        assert listen.snapshot().enabled is False

        status, ctype, data = _request(port, "POST", "/api/listen/stop?t=secret")
        assert status == 200
        assert "application/json" in (ctype or "")
        assert json.loads(data)["ok"] is True
    finally:
        server.stop()


def test_web_listen_start_disabled_but_stop_always_works(caplog):
    listen = FakeListen(ListenState(enabled=True, status="matched"))
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", listen=listen, listen_enabled=False,
    )
    server.start()
    try:
        with caplog.at_level("INFO", logger="wiim_now_playing"):
            assert _request(server.port, "GET", "/listen/start?t=secret")[0] == 503
            assert any(
                "Listen start rejected" in r.message for r in caplog.records
            )
        assert _request(server.port, "POST", "/api/listen/start?t=secret")[0] == 503
        assert listen.snapshot().enabled is True
        assert _request(server.port, "POST", "/api/listen/stop?t=secret")[0] == 200
        assert listen.snapshot().enabled is False
    finally:
        server.stop()


def test_quiet_http_server_suppresses_disconnect_errors(monkeypatch):
    from wiim_now_playing.web import _QuietHTTPServer

    server = _QuietHTTPServer(("127.0.0.1", 0), lambda *args: None)
    try:
        calls = []
        monkeypatch.setattr(
            "http.server.ThreadingHTTPServer.handle_error",
            lambda self, req, addr: calls.append((req, addr)),
        )

        # ConnectionResetError should be suppressed silently
        try:
            raise ConnectionResetError("client reset")
        except ConnectionResetError:
            server.handle_error(None, ("127.0.0.1", 12345))
        assert calls == []

        # BrokenPipeError should be suppressed silently
        try:
            raise BrokenPipeError("pipe broken")
        except BrokenPipeError:
            server.handle_error(None, ("127.0.0.1", 12345))
        assert calls == []

        # Unexpected exceptions should be forwarded to the base handler
        try:
            raise ValueError("unexpected error")
        except ValueError:
            server.handle_error("fake_req", ("127.0.0.1", 12345))
        assert calls == [("fake_req", ("127.0.0.1", 12345))]
    finally:
        server.server_close()


def test_web_status_includes_listen_state():
    detected = Track("Song", "Artist", "Album", None, "Detected", True, True, 0, 0, "mbid:1")
    listen = FakeListen(
        ListenState(
            enabled=True,
            status="error",
            detected_track=detected,
            last_error="device busy",
        )
    )
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", listen=listen, listen_enabled=True,
    )
    server.start()
    try:
        status, _, data = _request(server.port, "GET", "/api/status?t=secret")
        assert status == 200
        payload = json.loads(data)
        assert payload["listen"] == {
            "enabled": True,
            "status": "error",
            "title": "Song",
            "artist": "Artist",
            "error": "device busy",
        }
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
        assert b'href="/settings"' in data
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

def test_web_index_includes_listen_controls():
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        listen=FakeListen(), listen_enabled=True,
    )
    server.start()
    try:
        status, _, data = _request(server.port, "GET", "/")
        assert status == 200
        assert b"Start listening" in data
        assert b"Stop listening" in data
        assert b"nfcListenStartUrl" in data
        assert b"nfcListenStopUrl" in data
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


def _valid_settings() -> dict:
    return {
        "WIIM_HOST": "wiim.local",
        "TIDBYT_DEVICE_ID": "device",
        "TIDBYT_API_TOKEN": "token",
        "TIDBYT_INSTALLATION_ID": "wiimnowplaying",
        "POLL_SECONDS": "2",
        "CLOCK_STYLE": "flip",
        "DISCOGS_TOKEN": "discogs",
        "DISCOGS_USERNAME": "user",
        "VINYL_BIND": "0.0.0.0",
        "VINYL_PORT": "8787",
        "VINYL_TOKEN": "vinyl",
        "LISTEN_ENABLED": "0",
        "LISTEN_DEVICE": "default",
        "LISTEN_SECONDS": "10",
        "LISTEN_INTERVAL_SECONDS": "20",
    }


def test_web_settings_rejects_lan_bind_without_vinyl_token(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("TIDBYT_DEVICE_ID=device\nTIDBYT_API_TOKEN=token\nCLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0, token="secret", settings_store=store
    )
    server.start()
    try:
        body = {**_valid_settings(), "VINYL_BIND": "0.0.0.0", "VINYL_TOKEN": ""}
        status, _, data = _request(
            server.port, "POST", "/api/settings?t=secret", body
        )
        assert status == 400
        assert "VINYL_TOKEN" in json.loads(data)["error"]
        assert store.read()["VINYL_BIND"] == ""
    finally:
        server.stop()


def test_web_settings_rejects_newlines_in_values(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("TIDBYT_DEVICE_ID=device\nTIDBYT_API_TOKEN=token\nCLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0, token="secret", settings_store=store
    )
    server.start()
    try:
        for sep in ("\n", "\r", "\v", "\f", "\u2028", "\u2029"):
            body = {**_valid_settings(), "WIIM_HOST": f"wiim.local{sep}INJECTED=1"}
            status, _, data = _request(
                server.port, "POST", "/api/settings?t=secret", body
            )
            assert status == 400
            assert "newline" in json.loads(data)["error"].lower()
    finally:
        server.stop()


def test_web_settings_rejects_listen_enabled_without_vinyl_token(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("TIDBYT_DEVICE_ID=device\nTIDBYT_API_TOKEN=token\nCLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0, token="secret", settings_store=store
    )
    server.start()
    try:
        body = {**_valid_settings(), "LISTEN_ENABLED": "1", "VINYL_TOKEN": ""}
        status, _, data = _request(
            server.port, "POST", "/api/settings?t=secret", body
        )
        assert status == 400
        assert "VINYL_TOKEN is required when LISTEN_ENABLED is on" in json.loads(data)["error"]
    finally:
        server.stop()




def test_web_index_links_settings_with_token(tmp_path: Path):
    server = VinylWebServer(
        VinylOverride(),
        FakeDiscogs(),
        bind="127.0.0.1",
        port=0,
        token="secret",
        settings_store=EnvSettingsStore(tmp_path / ".env"),
    )
    server.start()
    try:
        status, _, data = _request(server.port, "GET", "/?t=secret")
        assert status == 200
        assert b'href="/settings?t=secret"' in data

        status, _, data = _request(server.port, "GET", "/settings?t=secret")
        assert status == 200
        assert b'href="/?t=secret"' in data
    finally:
        server.stop()


def test_web_settings_page_and_api(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("TIDBYT_DEVICE_ID=device\nTIDBYT_API_TOKEN=token\nCLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0, token="secret", settings_store=store
    )
    server.start()
    try:
        port = server.port
        status, _, _ = _request(port, "GET", "/settings")
        assert status == 403
        status, ctype, data = _request(port, "GET", "/settings?t=secret")
        assert status == 200
        assert "text/html" in (ctype or "")
        for key in _valid_settings():
            assert key.encode() in data
        assert b'type="password"' in data
        assert b'id="listen-start"' in data
        assert b'id="listen-stop"' in data

        status, _, data = _request(port, "GET", "/api/settings?t=secret")
        assert status == 200
        payload = json.loads(data)
        assert payload["CLOCK_STYLE"] == "basic"
        assert payload["TIDBYT_API_TOKEN"] == ""
        assert payload["TIDBYT_API_TOKEN_set"] is True
        assert payload["VINYL_TOKEN_set"] is False

        status, _, data = _request(port, "POST", "/api/settings?t=secret", _valid_settings())
        assert status == 200
        payload = json.loads(data)
        assert payload["ok"] is True
        assert payload["restart_required"] is True
        assert store.read()["CLOCK_STYLE"] == "flip"
    finally:
        server.stop()


def test_web_settings_validation_rejects_bad_values_without_writing(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0, token="secret", settings_store=store
    )
    server.start()
    try:
        port = server.port
        bad_values = [
            {**_valid_settings(), "POLL_SECONDS": "1"},
            {**_valid_settings(), "POLL_SECONDS": "nan"},
            {**_valid_settings(), "POLL_SECONDS": "inf"},
            {**_valid_settings(), "POLL_SECONDS": "100000"},
            {**_valid_settings(), "CLOCK_STYLE": "bogus"},
            {**_valid_settings(), "TIDBYT_DEVICE_ID": ""},
            {**_valid_settings(), "TIDBYT_API_TOKEN": ""},
            {**_valid_settings(), "VINYL_PORT": "99999"},
            {**_valid_settings(), "LISTEN_SECONDS": "4"},
            {**_valid_settings(), "LISTEN_SECONDS": "21"},
            {**_valid_settings(), "LISTEN_INTERVAL_SECONDS": "4"},
            {**_valid_settings(), "LISTEN_INTERVAL_SECONDS": "121"},
            {**_valid_settings(), "LISTEN_ENABLED": "maybe"},
        ]
        for values in bad_values:
            status, _, data = _request(port, "POST", "/api/settings?t=secret", values)
            assert status == 400
            assert "error" in json.loads(data)
        assert store.read()["CLOCK_STYLE"] == "basic"
    finally:
        server.stop()


def test_web_settings_warns_when_installation_id_changes(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("TIDBYT_INSTALLATION_ID=wiimnowplaying\nCLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", settings_store=store,
    )
    server.start()
    try:
        values = {**_valid_settings(), "CLOCK_STYLE": "basic", "TIDBYT_INSTALLATION_ID": "custom"}
        status, _, data = _request(server.port, "POST", "/api/settings?t=secret", values)
        assert status == 200
        payload = json.loads(data)
        assert any("TIDBYT_INSTALLATION_ID" in w for w in payload["warnings"])
        assert store.read()["TIDBYT_INSTALLATION_ID"] == "custom"
    finally:
        server.stop()


def test_web_settings_clock_only_change_needs_no_restart(tmp_path: Path):
    env = tmp_path / ".env"
    values = _valid_settings()
    env.write_text("\n".join(f"{k}={v}" for k, v in {**values, "CLOCK_STYLE": "basic"}.items()) + "\n")
    applied = []
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", settings_store=EnvSettingsStore(env),
        on_clock_style=lambda style: applied.append(style) or True,
    )
    server.start()
    try:
        status, _, data = _request(server.port, "POST", "/api/settings?t=secret", values)
        assert status == 200
        payload = json.loads(data)
        assert applied == ["flip"]
        assert payload["clock_applied"] is True
        assert payload["restart_required"] is False
        assert payload["message"] == "Clock style applied immediately."
    finally:
        server.stop()


def test_web_settings_reports_failed_live_clock_apply(tmp_path: Path):
    env = tmp_path / ".env"
    values = _valid_settings()
    env.write_text("\n".join(f"{k}={v}" for k, v in {**values, "CLOCK_STYLE": "basic"}.items()) + "\n")

    def fail(style):
        raise RuntimeError("bridge unavailable")

    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", settings_store=EnvSettingsStore(env), on_clock_style=fail,
    )
    server.start()
    try:
        status, _, data = _request(server.port, "POST", "/api/settings?t=secret", values)
        assert status == 200
        payload = json.loads(data)
        assert payload["clock_applied"] is False
        assert payload["restart_required"] is True
        assert any("could not be applied live" in w for w in payload["warnings"])
        assert EnvSettingsStore(env).read()["CLOCK_STYLE"] == "flip"
    finally:
        server.stop()


def test_web_settings_returns_changes_and_target_path(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("WIIM_HOST=old.local\nTIDBYT_API_TOKEN=old-secret\n")
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", settings_store=EnvSettingsStore(env),
    )
    server.start()
    try:
        status, _, data = _request(server.port, "POST", "/api/settings?t=secret", _valid_settings())
        assert status == 200
        payload = json.loads(data)
        assert payload["path"] == str(env)
        assert payload["changes"]["WIIM_HOST"] == {"from": "old.local", "to": "wiim.local"}
        assert payload["changes"]["TIDBYT_API_TOKEN"] == {"changed": True}
        assert "old-secret" not in data.decode()
    finally:
        server.stop()


def test_web_settings_api_requires_token(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("\n".join(f"{k}={v}" for k, v in _valid_settings().items()) + "\n")
    store = EnvSettingsStore(env)
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", settings_store=store,
    )
    server.start()
    try:
        assert _request(server.port, "GET", "/api/settings")[0] == 403
        assert _request(server.port, "POST", "/api/settings", _valid_settings())[0] == 403
        assert store.read() == _valid_settings()
    finally:
        server.stop()


def test_web_settings_has_reveal_toggle(tmp_path: Path):
    server = VinylWebServer(
        VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0,
        token="secret", settings_store=EnvSettingsStore(tmp_path / ".env"),
    )
    server.start()
    try:
        status, _, data = _request(server.port, "GET", "/settings?t=secret")
        assert status == 200
        assert data.count(b'data-secret="1"') == 3
        assert b'id="reveal"' in data
        assert b'type="checkbox"' in data
    finally:
        server.stop()


def test_web_index_marks_search_disabled_without_discogs():
    server = VinylWebServer(VinylOverride(), None, bind="127.0.0.1", port=0)
    server.start()
    try:
        status, _, data = _request(server.port, "GET", "/")
        assert status == 200
        assert b"Discogs not configured" in data
        assert b'id="search" disabled' in data
    finally:
        server.stop()


def test_web_settings_routes_disabled_without_store():
    server = VinylWebServer(VinylOverride(), FakeDiscogs(), bind="127.0.0.1", port=0)
    server.start()
    try:
        port = server.port
        status, _, _ = _request(port, "GET", "/settings")
        assert status == 503
        status, _, _ = _request(port, "GET", "/api/settings")
        assert status == 503
        status, _, _ = _request(port, "POST", "/api/settings", _valid_settings())
        assert status == 503
    finally:
        server.stop()
