from types import SimpleNamespace

from wiim_art.config import Config
from wiim_art.covers import CoverCache
from wiim_art.service import Bridge, cover_for
from wiim_art.wiim import Track, WiimError


class FakeWiim:
    def __init__(self, track):
        self.track = track

    def get_state(self):
        return self.track


class FakeTidbyt:
    def __init__(self):
        self.pushed = []

    def push_png(self, png, background=True):
        self.pushed.append(png)


def _track(title="A"):
    return Track(
        title=title,
        artist="B",
        album="C",
        art_url=None,
        source="Network",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )


def _config():
    return SimpleNamespace(
        wiim_host="wiim.local",
        tidbyt_token="token",
        tidbyt_device_id="device",
        tidbyt_installation_id="wiimart",
        poll_seconds=2.0,
    )


def test_pushes_once_per_track():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    t = 0
    assert b.tick(now=t) is True
    assert b.tick(now=t + 3) is False
    t = 4
    b._wiim.track = _track("B")
    assert b.tick(now=t) is False  # debounce after the change
    assert b.tick(now=t + 1.6) is True
    assert len(tid.pushed) == 2


def test_debounces_track_change_for_late_art():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    b.tick(now=0)
    b._wiim.track = _track("B")
    assert b.tick(now=1.0) is False  # waiting for art
    assert b.tick(now=3.0) is True


def test_debounce_uses_track_change_not_last_push():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    assert b.tick(now=0) is True
    b._wiim.track = _track("B")  # arrives a minute after the last push
    assert b.tick(now=60.0) is False  # still waits for late art
    assert b.tick(now=61.0) is False
    assert b.tick(now=61.6) is True
    assert len(tid.pushed) == 2


def test_retries_cover_after_miss(monkeypatch):
    state = {"cover": None}
    monkeypatch.setattr(
        "wiim_art.service.cover_for", lambda track, covers: state["cover"]
    )
    tid = FakeTidbyt()
    b = Bridge(
        FakeWiim(_track("A")),
        tid,
        CoverCache(),
        renderer=lambda t, c: c or b"none",
    )
    assert b.tick(now=0) is True
    assert tid.pushed[-1] == b"none"
    state["cover"] = b"art"
    assert b.tick(now=5.0) is False  # retry not due yet
    assert b.tick(now=16.0) is True
    assert tid.pushed[-1] == b"art"


def test_idle_has_grace_period_then_clock():
    tid = FakeTidbyt()
    wiim = FakeWiim(_track("A"))
    b = Bridge(
        wiim,
        tid,
        None,
        renderer=lambda t, c: b"idle" if t is None else b"track",
    )
    assert b.tick(now=0) is True
    wiim.track = None
    assert b.tick(now=10.0) is False
    assert b.tick(now=40.0) is True
    assert tid.pushed[-1] == b"idle"


def test_skips_identical_frames_on_change():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: b"same")
    assert b.tick(now=0) is True
    b._wiim.track = _track("B")
    assert b.tick(now=60.0) is False
    assert len(tid.pushed) == 1


def test_refreshes_progress_bar_periodically(monkeypatch):
    monkeypatch.setattr("wiim_art.service.cover_for", lambda track, covers: b"cover")
    tid = FakeTidbyt()
    track = Track(
        title="A",
        artist="B",
        album="C",
        art_url=None,
        source="Spotify",
        is_playing=True,
        is_live=False,
        position=0,
        duration=200,
        track_id=None,
    )
    b = Bridge(
        FakeWiim(track),
        tid,
        CoverCache(),
        renderer=lambda t, c: f"{t.position}".encode(),
    )
    assert b.tick(now=0) is True
    assert b.tick(now=10) is False
    b._wiim.track = Track(**{**track.__dict__, "position": 40})
    assert b.tick(now=29) is False
    assert b.tick(now=31) is True
    assert tid.pushed[-1] == b"40"


def test_cover_for_prefers_art_url_over_cached_lookup(monkeypatch):
    cache = CoverCache()
    track = _track("A")
    cache.put(track.identity + ("",), b"lookup")
    monkeypatch.setattr("wiim_art.service.fetch_cover", lambda url, timeout=8.0: b"url")
    art_track = Track(**{**track.__dict__, "art_url": "https://example/cover.jpg"})
    assert cover_for(art_track, cache) == b"url"
    assert cover_for(art_track, cache) == b"url"


def test_cover_for_skips_lookup_when_url_fetch_fails(monkeypatch):
    called = []
    monkeypatch.setattr("wiim_art.service.fetch_cover", lambda url, timeout=8.0: None)
    monkeypatch.setattr(
        "wiim_art.service.lookup_cover", lambda *a, **k: called.append(a)
    )
    track = _track("A")
    art_track = Track(**{**track.__dict__, "art_url": "https://example/cover.jpg"})
    assert cover_for(art_track, CoverCache()) is None
    assert called == []


def test_dry_run_reports_unreachable_wiim(monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "load", staticmethod(_config))
    monkeypatch.setattr(
        "wiim_art.wiim.WiimClient.get_state",
        lambda self: (_ for _ in ()).throw(WiimError("offline")),
    )
    preview = tmp_path / "preview.png"
    from wiim_art.service import main

    assert main(["--dry-run", "--preview", str(preview)]) == 1
    assert not preview.exists()


def test_once_returns_nonzero_when_unreachable(monkeypatch):
    monkeypatch.setattr(Config, "load", staticmethod(_config))
    monkeypatch.setattr(
        "wiim_art.wiim.WiimClient.get_state",
        lambda self: (_ for _ in ()).throw(WiimError("offline")),
    )
    from wiim_art.service import main

    assert main(["--once"]) == 1
