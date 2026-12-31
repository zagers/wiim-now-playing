import base64

from wiim_now_playing.tidbyt import TidbytClient


class FakeResponse:
    status_code = 200
    text = ""


def test_push_encodes_base64_and_installation(monkeypatch):
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, json=json, headers=headers)
        return FakeResponse()

    monkeypatch.setattr("requests.post", fake_post)
    TidbytClient("tok", "dev", "wiim-now-playing").push_image(b"RIFF....WEBP")
    assert sent["url"].endswith("/v0/devices/dev/push")
    assert base64.b64decode(sent["json"]["image"]) == b"RIFF....WEBP"
    assert sent["json"]["installationID"] == "wiim-now-playing"
    assert sent["json"]["background"] is True
    assert sent["headers"]["Authorization"] == "Bearer tok"


def test_push_raises_without_leaking_token(monkeypatch):
    class Bad(FakeResponse):
        status_code = 401
        text = "unauthorized"

    monkeypatch.setattr("requests.post", lambda *a, **k: Bad())
    try:
        TidbytClient("sekrit", "dev", "wiim-now-playing").push_png(b"x")
    except Exception as exc:
        assert "sekrit" not in str(exc)
    else:
        raise AssertionError("expected error")
